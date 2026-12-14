"""Stage extraction, preserve table-aware chunking, and publish an atomic SQLite index."""
import contextlib
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from . import chunk, indexer
from .config import MODEL_ID
from .embedding import EmbeddingServer
from .extract_document import extract

FORMATS = {'.pdf', '.docx', '.txt', '.md'}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def atomic_json(path, value):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temp, path)


@contextlib.contextmanager
def build_lock(cfg):
    cfg['data_dir'].mkdir(parents=True, exist_ok=True)
    lock = cfg['data_dir'] / '.build.lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise RuntimeError('Another build is running. After a crash, remove data/.build.lock only after confirming the old build has stopped.')
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)


def source_files(cfg):
    folder = cfg['documents_dir']
    if not folder.is_dir():
        raise FileNotFoundError(f'Documents folder not found: {folder}')
    files = sorted(p for p in folder.rglob('*') if p.is_file() and p.suffix.lower() in FORMATS)
    if not files:
        raise ValueError('No PDF, DOCX, TXT or MD files in documents/. The previous index is unchanged.')
    for file in files:
        if not file.resolve().is_relative_to(folder.resolve()):
            raise ValueError(f'Symlinks outside documents/ are not supported: {file.name}')
    return files


def prepare(cfg):
    files = source_files(cfg)
    runs = cfg['data_dir'] / 'runs'
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='batch-', dir=runs))
    manifest = {'files': [], 'warnings': [], 'chunks': 0}
    for number, file in enumerate(files, 1):
        name = file.relative_to(cfg['documents_dir']).as_posix()
        print(f'[{number}/{len(files)}] {name}', flush=True)
        before = digest(file)
        key = hashlib.sha256(name.encode()).hexdigest()[:20]
        if file.suffix.lower() == '.pdf':
            from .extract_pdf import extract_pdf
            doc = extract_pdf(file, run / 'review' / key)
            doc['source_file'] = name
            # Never silently publish a PDF made entirely of scanned/blank pages.
            if not any(p['text'].strip() for p in doc['pages']):
                raise ValueError(f'{name}: no text layer. Run OCR externally and retry.')
            if doc['scan_pages'] or doc['complex_table_pages']:
                manifest['warnings'].append({'file': name, 'scan_pages': doc['scan_pages'],
                                             'complex_table_pages': doc['complex_table_pages']})
        else:
            pages = extract(file)
            if sum(len(p['text']) for p in pages) > 2_000_000:
                raise ValueError(f'{name}: maximum text size is 2 million characters')
            doc = {'source_file': name, 'pages': [{'page_number': p['page'], 'text': p['text']} for p in pages]}
        if before != digest(file):
            raise ValueError(f'{name} changed during extraction; retry')
        parts = chunk.pack_chunks(chunk.load_document_blocks(doc), name)
        if not parts:
            raise ValueError(f'{name}: no chunks extracted')
        atomic_json(run / f'{key}.json', doc)
        atomic_json(run / f'{key}.chunks.json', parts)
        manifest['files'].append({'source': name, 'sha256': before, 'chunks_file': f'{key}.chunks.json'})
        manifest['chunks'] += len(parts)
    atomic_json(run / 'manifest.json', manifest)
    atomic_json(cfg['data_dir'] / 'prepared.json', {'run': run.name})
    print(f"Prepared {manifest['chunks']} chunks from {len(files)} documents.", flush=True)
    if manifest['warnings']:
        print(f'WARNING: review scan/table warnings in {run / "manifest.json"}', flush=True)
    return run


def build_index(cfg):
    pointer = json.loads((cfg['data_dir'] / 'prepared.json').read_text(encoding='utf-8'))
    run = (cfg['data_dir'] / 'runs' / pointer['run']).resolve()
    if not run.is_relative_to((cfg['data_dir'] / 'runs').resolve()):
        raise ValueError('Invalid prepared run path')
    manifest = json.loads((run / 'manifest.json').read_text(encoding='utf-8'))
    current = {p.relative_to(cfg['documents_dir']).as_posix(): digest(p) for p in source_files(cfg)}
    if current != {f['source']: f['sha256'] for f in manifest['files']}:
        raise ValueError('Documents changed after chunking. Run 02_CHUNK_DOCUMENTS.bat again.')
    target = cfg['data_dir'] / 'index.sqlite'
    fd, temp_name = tempfile.mkstemp(prefix='index-', suffix='.sqlite', dir=cfg['data_dir'])
    os.close(fd)
    temp = Path(temp_name)
    try:
        with contextlib.closing(sqlite3.connect(temp)) as db:
            if target.exists():
                with contextlib.closing(sqlite3.connect(target.as_uri() + '?mode=ro', uri=True)) as old:
                    old.backup(db)
            indexer.init_database(db)
            db.execute('CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            old_id = db.execute("SELECT value FROM metadata WHERE key='model_id'").fetchone()
            if target.exists() and (not old_id or old_id[0] != MODEL_ID):
                raise ValueError('Index uses another model. Move data/index.sqlite aside and rebuild.')
            with EmbeddingServer(cfg) as server:
                for entry in manifest['files']:
                    indexer.index_file(db, run / entry['chunks_file'], server.embed)
            keep = set(current)
            with db:
                for (name,) in db.execute('SELECT source_file FROM indexed_documents').fetchall():
                    if name not in keep:
                        db.execute('DELETE FROM chunks WHERE source_file=?', (name,))
                        db.execute('DELETE FROM indexed_documents WHERE source_file=?', (name,))
                db.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)', ('model_id', MODEL_ID))
                db.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)', ('run', run.name))
            count = db.execute('SELECT count(*) FROM chunks').fetchone()[0]
            if not count:
                raise ValueError('Refusing to publish an empty index')
        # Readers open short-lived SQLite connections; no partial index is visible.
        os.replace(temp, target)
        print(f'Index ready: {count} chunks. {target}', flush=True)
    finally:
        temp.unlink(missing_ok=True)
