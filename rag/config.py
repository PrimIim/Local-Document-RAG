import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_SHA256 = '950f4a8e5e19477a6d3c26d2f162233c20002c601f75e4b002e3239997821167'
MODEL_ALIAS = 'local-bge-m3-q8'
MODEL_ID = 'bge-m3-Q8_0:' + MODEL_SHA256 + ':cls:8192'


def load_config(path=None):
    file = Path(path).resolve() if path else ROOT / 'config.json'
    cfg = json.loads(file.read_text(encoding='utf-8-sig'))
    for key in ('documents_dir', 'data_dir', 'model_path', 'llama_server_path', 'node_path'):
        cfg[key] = (file.parent / cfg[key]).resolve()
    for key in ('embedding_port', 'startup_timeout', 'request_timeout', 'top_k'):
        if type(cfg[key]) is not int or cfg[key] <= 0:
            raise ValueError(f'{key} must be a positive integer')
    if cfg['embedding_port'] > 65535 or cfg['top_k'] > 12:
        raise ValueError('Port must be <=65535; top_k must be <=12')
    if not 0 <= cfg['min_score'] <= 1:
        raise ValueError('min_score must be between 0 and 1')
    if cfg['retrieval_profile'] not in ('structured', 'generic'):
        raise ValueError('retrieval_profile must be structured or generic')
    cfg['root'] = file.parent
    return cfg
