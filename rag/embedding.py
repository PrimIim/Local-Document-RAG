"""Local BGE-M3 lifecycle. Only stop a process started by this instance."""
import hashlib
import json
import math
import subprocess
import time
import urllib.error
import urllib.request

from .config import MODEL_ALIAS, MODEL_SHA256


class EmbeddingServer:
    def __init__(self, cfg):
        self.cfg = cfg
        self.process = None
        self.log = None
        self.base = f"http://127.0.0.1:{cfg['embedding_port']}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self, route, payload=None, timeout=None):
        body = None if payload is None else json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(self.base + route, body, {'Content-Type': 'application/json'})
        try:
            with self.opener.open(req, timeout=timeout or self.cfg['request_timeout']) as res:
                return json.load(res)
        except urllib.error.HTTPError as error:
            detail = error.read(2048).decode('utf-8', errors='replace')
            raise RuntimeError(f'Embedding HTTP {error.code}: {detail}') from error

    def status(self):
        req = urllib.request.Request(self.base + '/health')
        try:
            with self.opener.open(req, timeout=5) as res:
                if json.load(res).get('status') != 'ok':
                    raise RuntimeError('Embedding port is occupied by a different service')
            return 'ready'
        except urllib.error.HTTPError as error:
            if error.code == 503:
                return 'loading'
            raise RuntimeError('Embedding port is occupied; change embedding_port') from error
        except urllib.error.URLError as error:
            if isinstance(error.reason, ConnectionRefusedError):
                return 'offline'
            raise

    def start(self):
        state = self.status()
        if state == 'offline':
            model, exe = self.cfg['model_path'], self.cfg['llama_server_path']
            if not model.is_file() or not exe.is_file():
                raise FileNotFoundError('Model/runtime missing. Run 01_INSTALL.bat first.')
            with model.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            if digest != MODEL_SHA256:
                raise ValueError('BGE-M3 checksum mismatch. Restore the model with 01_INSTALL.bat.')
            log_dir = self.cfg['root'] / 'logs'
            log_dir.mkdir(parents=True, exist_ok=True)
            self.log = (log_dir / 'embeddings.log').open('ab')
            args = [str(exe), '--model', str(model), '--alias', MODEL_ALIAS,
                    '--host', '127.0.0.1', '--port', str(self.cfg['embedding_port']),
                    '--embedding', '--pooling', 'cls', '--ctx-size', '8192',
                    '--batch-size', '8192', '--ubatch-size', '8192',
                    '--n-gpu-layers', str(self.cfg['gpu_layers']), '--parallel', '1', '--no-webui']
            try:
                self.process = subprocess.Popen(args, cwd=exe.parent, stdin=subprocess.DEVNULL,
                    stdout=self.log, stderr=self.log,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except BaseException:
                self.close()
                raise
        try:
            deadline = time.monotonic() + self.cfg['startup_timeout']
            while state != 'ready':
                if self.process and self.process.poll() is not None:
                    raise RuntimeError('BGE-M3 exited. See logs/embeddings.log')
                if time.monotonic() >= deadline:
                    raise TimeoutError('BGE-M3 startup timed out. See logs/embeddings.log')
                time.sleep(0.25)
                state = self.status()
            models = self.request('/v1/models', timeout=5)
            if not any(item.get('id') == MODEL_ALIAS for item in models.get('data', [])):
                raise RuntimeError('Another model uses this port. Change embedding_port in config.json.')
            return self
        except BaseException:
            self.close()
            raise

    def embed(self, texts):
        # One chunk per request avoids overflowing the encoder batch context.
        result = []
        for text in texts:
            data = self.request('/v1/embeddings', {'input': [text], 'model': MODEL_ALIAS})
            items = data.get('data', [])
            if len(items) != 1:
                raise ValueError('Embedding server returned an incorrect number of vectors')
            vector = items[0].get('embedding')
            if (not isinstance(vector, list) or len(vector) != 1024 or
                not all(type(v) in (int, float) and math.isfinite(v) for v in vector) or not any(vector)):
                raise ValueError('Expected a finite, non-zero, 1024-dimensional BGE-M3 vector')
            result.append(vector)
        return result

    def close(self):
        if self.process:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
            self.process = None
        if self.log:
            self.log.close()
            self.log = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *args):
        self.close()
