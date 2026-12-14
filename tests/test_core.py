import contextlib
import io
import json
import sqlite3
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from rag import build_messages
from rag.api import cosine, decode_vector
from rag.chunk import load_document_blocks, pack_chunks
from rag.config import load_config
from rag.extract_document import extract
from rag.pipeline import build_index, prepare, build_lock


def make_pdf(path, text='The Aurora library opens at 09:00 and closes at 18:00 on weekdays.'):
    stream = f'BT /F1 12 Tf 60 750 Td ({text}) Tj ET'.encode('ascii')
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream']
    data = b'%PDF-1.4\n'
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += str(i).encode() + b' 0 obj\n' + obj + b'\nendobj\n'
    xref = len(data)
    data += b'xref\n0 6\n0000000000 65535 f \n'
    data += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
    data += f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
    path.write_bytes(data)


def make_docx(path):
    xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
    xml += '<w:p><w:r><w:t>Equipment storage guide.</w:t></w:r></w:p><w:tbl>'
    for cells in [('Parameter', 'Value'), ('Humidity', '70 percent'), ('Temperature', '20 degrees')]:
        xml += '<w:tr>' + ''.join('<w:tc><w:p><w:r><w:t>'+s+'</w:t></w:r></w:p></w:tc>' for s in cells) + '</w:tr>'
    xml += '</w:tbl></w:body></w:document>'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('word/document.xml', xml)


class FakeServer:
    def __init__(self, cfg):
        pass
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    def embed(self, texts):
        return [[1.0] + [0.0]*1023 for _ in texts]


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='rag-test-')
        self.root = Path(self.tmp.name)
        self.cfg = load_config()
        self.cfg.update(root=self.root, documents_dir=self.root/'documents', data_dir=self.root/'data')
        self.cfg['documents_dir'].mkdir()
        self.cfg['data_dir'].mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_tables_and_page_span(self):
        table = '[Таблица 1]\n' + '| column | value |\n'*200
        doc = {'pages': [{'page_number': 1, 'text': 'Heading'}, {'page_number': 2,
            'text': 'A sufficiently long paragraph continuing the short heading from the previous page.\n\n'+table}]}
        chunks = pack_chunks(load_document_blocks(doc), 'guide.pdf')
        self.assertEqual((chunks[0]['page_start'],chunks[0]['page_end']), (1,2))
        self.assertEqual(sum(c['contains_table'] for c in chunks),1)
        self.assertEqual(next(c for c in chunks if c['contains_table'])['text'],table.strip())

    def test_all_formats_and_name_collisions(self):
        folder = self.cfg['documents_dir']
        (folder/'guide.txt').write_text('Text document. '*50, encoding='utf-8')
        (folder/'guide.md').write_text('# Markdown\n\nText document. '*30, encoding='utf-8')
        make_docx(folder/'guide.docx')
        make_pdf(folder/'guide.pdf')
        run = prepare(self.cfg)
        manifest = json.loads((run/'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(len(manifest['files']),4)
        self.assertEqual(len({f['chunks_file'] for f in manifest['files']}),4)
        item = next(f for f in manifest['files'] if f['source'].endswith('.docx'))
        parts = json.loads((run/item['chunks_file']).read_text(encoding='utf-8'))
        self.assertTrue(any(c['contains_table'] and '70 percent' in c['text'] for c in parts))
        self.assertTrue(all(c['page_start']==0 for c in parts))

    def test_incremental_delete_and_atomic_failure(self):
        folder = self.cfg['documents_dir']
        (folder/'one.txt').write_text('Original document content.', encoding='utf-8')
        (folder/'two.txt').write_text('Second document content.', encoding='utf-8')
        with patch('rag.pipeline.EmbeddingServer', FakeServer):
            prepare(self.cfg); build_index(self.cfg)
            prepare(self.cfg); build_index(self.cfg)
            with contextlib.closing(sqlite3.connect(self.cfg['data_dir']/'index.sqlite')) as db:
                self.assertEqual(db.execute('SELECT max(version) FROM chunks').fetchone()[0],1)
            before = (self.cfg['data_dir']/'index.sqlite').read_bytes()
            (folder/'one.txt').write_text('Changed document content.', encoding='utf-8')
            prepare(self.cfg)
            with patch.object(FakeServer, 'embed', side_effect=RuntimeError('test interruption')):
                with self.assertRaises(RuntimeError): build_index(self.cfg)
            self.assertEqual((self.cfg['data_dir']/'index.sqlite').read_bytes(),before)
            (folder/'two.txt').unlink()
            prepare(self.cfg); build_index(self.cfg)
            with contextlib.closing(sqlite3.connect(self.cfg['data_dir']/'index.sqlite')) as db:
                self.assertEqual(db.execute('SELECT source_file,version FROM chunks').fetchall(),[('one.txt',2)])

    def test_stale_chunks_empty_folder_and_lock(self):
        with self.assertRaises(ValueError): prepare(self.cfg)
        file = self.cfg['documents_dir']/'one.txt'
        file.write_text('Some content',encoding='utf-8')
        prepare(self.cfg)
        file.write_text('Changed content',encoding='utf-8')
        with self.assertRaises(ValueError): build_index(self.cfg)
        with build_lock(self.cfg):
            with self.assertRaises(RuntimeError):
                with build_lock(self.cfg): pass
        self.assertFalse((self.cfg['data_dir']/'.build.lock').exists())

    def test_blank_pdf_rejected(self):
        make_pdf(self.cfg['documents_dir']/'empty.pdf', '')
        with self.assertRaises(ValueError): prepare(self.cfg)

    def test_vectors_and_context(self):
        with self.assertRaises(ValueError): cosine([1],[1,2])
        with self.assertRaises(ValueError): decode_vector(b'123')
        with self.assertRaises(ValueError): decode_vector(struct.pack('<f',float('nan')))
        self.assertEqual(cosine([1,0],[1,0]),1)
        source={'sourceFile':'guide.pdf','pageStart':1,'pageEnd':2,'text':'Use dry storage.'}
        messages=build_messages('How to store?', [source])
        evidence=json.loads(messages[1]['content'])['evidence']
        self.assertEqual(evidence[0]['source'],1)
        self.assertEqual(evidence[0]['pageEnd'],2)
        self.assertEqual(json.loads(build_messages('q',[source],1)[1]['content'])['evidence'],[])


if __name__ == '__main__':
    unittest.main()
