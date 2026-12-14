"""Create a source-only RAG archive. Never recurse into user data or runtimes."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = {
    'documents_dir': 'documents', 'data_dir': 'data', 'model_path': 'models/bge-m3-Q8_0.gguf',
    'llama_server_path': 'runtime/llama/llama-server.exe', 'node_path': 'runtime/node/node.exe',
    'embedding_port': 18090, 'gpu_layers': 0, 'startup_timeout': 180, 'request_timeout': 120,
    'top_k': 5, 'min_score': 0.3, 'retrieval_profile': 'structured'
}
ROOT_FILES = ['README_RU.md', 'README_EN.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'VALIDATION.md',
              'requirements.txt', '.gitignore', 'rag_cli.py',
              '01_INSTALL.bat', '02_CHUNK_DOCUMENTS.bat', '03_BUILD_INDEX.bat',
              '04_SEARCH.bat', '05_REBUILD_ALL.bat', '06_CHECK.bat']
PATTERNS = ['rag/*.py', 'retrieval/src/*.ts', 'retrieval/lib/*.js', 'retrieval/*.cjs',
            'retrieval/package.json', 'retrieval/tsconfig.json', 'scripts/*.py',
            'scripts/*.ps1', 'scripts/*.json', 'scripts/*.bat', 'scripts/*.cjs',
            'tests/*.py', 'tests/*.cjs', 'examples/connect_llm.py', 'examples/sample.md']


def package(destination):
    payload = {}
    paths = [ROOT / file for file in ROOT_FILES]
    for pattern in PATTERNS:
        paths.extend(ROOT.glob(pattern))
    for path in sorted(set(paths)):
        if not path.is_file() or path.is_symlink():
            raise ValueError(f'Missing file or disallowed symlink: {path.name}')
        payload[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    payload['config.json'] = (json.dumps(DEFAULT_CONFIG, indent=2)+'\n').encode()
    for directory in ('documents', 'data', 'logs', 'models', 'runtime'):
        payload[directory+'/.gitkeep'] = b''
    manifest = {name: hashlib.sha256(data).hexdigest() for name,data in sorted(payload.items())}
    payload['SOURCE_MANIFEST.json'] = json.dumps(manifest, indent=2).encode()
    destination = Path(destination).resolve()
    if destination.suffix.lower() != '.zip':
        raise ValueError('Destination must be a .zip file')
    with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(payload.items()):
            archive.writestr('RAG/'+name, data)
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip():
            raise ValueError('Archive CRC verification failed')
    checksum = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix('.zip.sha256').write_text(checksum+'  '+destination.name+'\n', encoding='ascii')
    print(f'{destination.name}: {len(payload)} files, {destination.stat().st_size} bytes, SHA256 {checksum}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', nargs='?', default=str(ROOT.parent/'RAG.zip'))
    package(parser.parse_args().destination)
