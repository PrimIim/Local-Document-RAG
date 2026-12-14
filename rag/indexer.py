"""Incremental document indexing, called by the standalone atomic build pipeline."""
import hashlib
import json
import math
import struct

def init_database(db):
    db.execute('PRAGMA busy_timeout=5000')
    db.execute('''CREATE TABLE IF NOT EXISTS chunks (
        id INTEGER PRIMARY KEY, source_file TEXT NOT NULL, chunk_index INTEGER NOT NULL,
        page_start INTEGER NOT NULL, page_end INTEGER NOT NULL, contains_table INTEGER NOT NULL,
        text TEXT NOT NULL, embedding BLOB NOT NULL, UNIQUE(source_file,chunk_index))''')
    columns={r[1] for r in db.execute('PRAGMA table_info(chunks)')}
    for name, declaration in [('version','INTEGER NOT NULL DEFAULT 1'),('effective_date',"TEXT NOT NULL DEFAULT ''")]:
        if name not in columns: db.execute(f'ALTER TABLE chunks ADD COLUMN {name} {declaration}')
    db.execute('CREATE TABLE IF NOT EXISTS indexed_documents(source_file TEXT PRIMARY KEY, hash TEXT NOT NULL, version INTEGER NOT NULL)')
    db.commit()

def index_file(db, file, embed):
    data=file.read_bytes()
    chunks=json.loads(data)
    if not chunks: raise ValueError(f'{file.name}: пустой документ; старая версия сохранена')
    name=chunks[0]['source_file']
    if any(c['source_file']!=name or not c['text'].strip() for c in chunks): raise ValueError('Смешанные источники или пустые фрагменты')
    if len({c['chunk_index'] for c in chunks})!=len(chunks): raise ValueError('Повторяются номера фрагментов')
    digest=hashlib.sha256(data).hexdigest()
    old=db.execute('SELECT hash,version FROM indexed_documents WHERE source_file=?',(name,)).fetchone()
    if old and old[0]==digest:
        print(f'{file.name}: без изменений'); return
    version=old[1]+1 if old else 1
    ready=[]
    dimension=None
    for start in range(0,len(chunks),16):
        batch=chunks[start:start+16]
        vectors=embed([c['text'] for c in batch])
        if len(vectors) != len(batch): raise ValueError('Embedding count does not match chunk count')
        for c,v in zip(batch,vectors):
            if not v or not all(type(x) in (int,float) and math.isfinite(x) for x in v) or not any(v):
                raise ValueError('Invalid embedding vector')
            if dimension is not None and dimension!=len(v): raise ValueError('Изменилась размерность модели')
            dimension=len(v)
            ready.append((name,c['chunk_index'],c['page_start'],c['page_end'],int(c.get('contains_table',False)),c['text'],struct.pack(f'<{len(v)}f',*v),version,str(c.get('effective_date',''))))
    # No delete/partial commit until ALL new vectors have been computed.
    with db:
        db.execute('DELETE FROM chunks WHERE source_file=?',(name,))
        db.executemany('INSERT INTO chunks(source_file,chunk_index,page_start,page_end,contains_table,text,embedding,version,effective_date) VALUES(?,?,?,?,?,?,?,?,?)',ready)
        db.execute('INSERT INTO indexed_documents VALUES(?,?,?) ON CONFLICT(source_file) DO UPDATE SET hash=excluded.hash,version=excluded.version',(name,digest,version))
    print(f'{file.name}: версия {version}, {len(ready)} фрагментов')

