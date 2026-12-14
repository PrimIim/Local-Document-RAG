import argparse
import json
import sys

from rag import RAG, build_messages
from rag.config import load_config
from rag.embedding import EmbeddingServer
from rag.pipeline import build_index, build_lock, prepare


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='Local Document RAG by PrimlimStudio')
    parser.add_argument('--config', help='Path to config.json (paths are relative to that file)')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('chunk', 'index', 'build', 'doctor'):
        commands.add_parser(name)
    for name in ('search', 'context'):
        search = commands.add_parser(name)
        search.add_argument('question', nargs='?')
        search.add_argument('--top-k', type=int)
        search.add_argument('--json', action='store_true')
    args = parser.parse_args()
    cfg = load_config(args.config)
    if args.command in ('chunk', 'index', 'build'):
        with build_lock(cfg):
            if args.command in ('chunk', 'build'):
                prepare(cfg)
            if args.command in ('index', 'build'):
                build_index(cfg)
        return
    if args.command == 'doctor':
        import pdfplumber
        with RAG(args.config) as rag:
            assert rag.bridge('expand', query='test') == 'test'
        with EmbeddingServer(cfg) as server:
            vector = server.embed(['Local RAG installation check.'])[0]
        print(f'OK: PDF parser {pdfplumber.__version__}; retrieval runtime; BGE-M3 vector {len(vector)}D')
        return
    with RAG(args.config) as rag:
        def answer(question):
            sources = rag.search(question, args.top_k)
            if args.command == 'context':
                print(json.dumps({'sources': sources, 'messages': build_messages(question, sources)}, ensure_ascii=False, indent=2))
            elif args.json:
                print(json.dumps(sources, ensure_ascii=False, indent=2))
            elif not sources:
                print('No matching sources / Подходящие источники не найдены')
            else:
                for i, source in enumerate(sources, 1):
                    pages = f"{source['pageStart']}-{source['pageEnd']}" if source['pageStart'] else 'n/a'
                    print(f"\n[{i}] {source['sourceFile']} | pages {pages} | cosine {source['distance']:.4f}\n{source['text']}")
        if args.question:
            answer(args.question)
        else:
            while True:
                try:
                    question = input('Question / Вопрос (Enter = exit): ').strip()
                except EOFError:
                    break
                if not question:
                    break
                answer(question)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as error:
        print(f'ERROR: {error}', file=sys.stderr)
        sys.exit(1)
