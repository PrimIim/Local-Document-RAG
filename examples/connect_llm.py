r"""Usage: runtime\python\python.exe examples\connect_llm.py "question"
Set LLM_BASE_URL, LLM_MODEL; optionally LLM_API_KEY. Default endpoint is local.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rag import RAG, build_messages


def main():
    question = ' '.join(sys.argv[1:]).strip() or input('Question: ').strip()
    with RAG(os.environ.get('RAG_CONFIG')) as rag:
        sources = rag.search(question)
    if not sources:
        print('No evidence found. LLM request was not sent.')
        return
    base = os.environ.get('LLM_BASE_URL', 'http://127.0.0.1:8080/v1').rstrip('/')
    model = os.environ.get('LLM_MODEL', 'local-model')
    headers = {'Content-Type': 'application/json'}
    if os.environ.get('LLM_API_KEY'):
        headers['Authorization'] = 'Bearer ' + os.environ['LLM_API_KEY']
    payload = {'model': model, 'messages': build_messages(question, sources), 'temperature': 0.1, 'max_tokens': 1024}
    request = urllib.request.Request(base + '/chat/completions', json.dumps(payload).encode('utf-8'), headers)
    with urllib.request.urlopen(request, timeout=180) as response:
        result = json.load(response)
    print(result['choices'][0]['message']['content'])
    print('\nRetrieved sources:')
    for i, source in enumerate(sources, 1):
        print(f"[{i}] {source['sourceFile']} (pages {source['pageStart']}-{source['pageEnd']})")


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'ERROR: {error}', file=sys.stderr)
        sys.exit(1)
