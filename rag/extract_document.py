"""Local parser worker. No file contents are sent to external services."""
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_TEXT = 2_000_000

def extract(path):
    suffix = path.suffix.lower()
    if suffix in ('.txt', '.md'):
        data = path.read_bytes()
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('cp1251')
        return [{'page': 0, 'text': text}]
    if suffix == '.docx':
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > 100_000_000:
                raise ValueError('Слишком большой распакованный DOCX')
            data = z.read('word/document.xml')
        if b'<!DOCTYPE' in data or b'<!ENTITY' in data:
            raise ValueError('Неподдерживаемый XML в DOCX')
        root = ET.fromstring(data)
        ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        # Preserve row/cell boundaries in tables; DOCX has no reliable page numbers.
        body = root.find('w:body', ns)
        parts = []
        for child in body:
            if child.tag.endswith('}tbl'):
                table_rows = []
                for row in child.findall('w:tr', ns):
                    table_rows.append(' | '.join(' '.join(t.text or '' for t in cell.findall('.//w:t', ns)) for cell in row.findall('w:tc', ns)))
                parts.append('[Таблица DOCX]\n' + '\n'.join(table_rows))
            else:
                parts.append(''.join(t.text or '' for t in child.findall('.//w:t', ns)))
        return [{'page': 0, 'text': '\n\n'.join(parts)}]
    raise ValueError('This parser accepts DOCX, TXT and MD; use the PDF pipeline for PDF files.')

if __name__ == '__main__':
    try:
        pages = extract(Path(sys.argv[1]))
        if sum(len(p['text']) for p in pages) > MAX_TEXT:
            raise ValueError('Слишком много текста (максимум 2 млн символов)')
        if not any(p['text'].strip() for p in pages):
            raise ValueError('В документе не найден текст')
        print(json.dumps({'pages': pages}, ensure_ascii=True))
    except Exception as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=True))
        sys.exit(1)
