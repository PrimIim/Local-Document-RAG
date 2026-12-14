# RAG

[Документация на русском](README_RU.md)

A standalone local document retrieval module extracted from RubinAI. It extracts text and tables, chunks documents, builds a BGE-M3 vector index, and returns relevant passages with source filenames and page ranges. It runs independently of the original application's UI and accounts. No subject-specific vocabularies are included; bring your own documents.

**Quick start:** extract the archive → run `01_INSTALL.bat` → place documents in `documents` → run `05_REBUILD_ALL.bat` → run `04_SEARCH.bat`.

## Requirements

- Windows 10/11 x64. The installer and BAT launchers target Windows x64.
- Internet for initial setup: python.org, nodejs.org, GitHub, PyPI, and Hugging Face.
- Suggested allowance: 8 GB RAM and 3 GB free disk space for installation, caches, and a small collection. Actual needs depend on the corpus; these are not benchmarked minimums.
- No GPU required. The installer selects the CPU build of llama.cpp.

You do not need to preinstall Python, Node.js, npm, CUDA, or Visual Studio. Portable runtimes live in `runtime/`; setup does not change system PATH or require administrator privileges. Python handles extraction and SQLite; Node.js runs the extracted ranking algorithm. TypeScript compilation is unnecessary for normal use.

## Installation

1. Fully extract the archive into its `RAG` root directory.
2. Run `01_INSTALL.bat` and wait for `Installation complete`.
3. Setup downloads Python 3.14.11, Node.js 24.22.3, llama.cpp b13171, and `bge-m3-Q8_0.gguf` (approximately 635 MB). Download URLs and SHA256 hashes are pinned in `scripts/assets.json`. Python dependency versions are pinned in `requirements.txt`.
4. Setup finishes by requesting an actual embedding. Success includes `BGE-M3 vector 1024D`.

To reuse the exact same model, copy it to `models/bge-m3-Q8_0.gguf` before setup, or run this in CMD from `RAG`:

```bat
01_INSTALL.bat -ModelFile "D:\Models\bge-m3-Q8_0.gguf"
```

Setup verifies its checksum and skips downloading valid existing files. After setup, extraction, indexing, and retrieval work offline. Rerunning the installer may contact PyPI to check dependencies.

## Input and processing

Place **PDF, DOCX, TXT, or MD** files in `documents/`. Subdirectories are supported; relative paths identify sources. Equal basenames across directories or extensions do not collide. For a first check, copy `examples/sample.md` into `documents/`.

| Launcher | Action |
|---|---|
| `01_INSTALL.bat` | Install runtimes/model and check the installation |
| `02_CHUNK_DOCUMENTS.bat` | Extract text/tables and chunk without computing embeddings |
| `03_BUILD_INDEX.bat` | Index the previously prepared chunks |
| `04_SEARCH.bat` | Interactive retrieval; an empty line exits |
| `05_REBUILD_ALL.bat` | Extract, chunk, and update the index in one command |
| `06_CHECK.bat` | Check the parser, Node.js, and real BGE-M3 inference |

For separate processing, run `02_CHUNK_DOCUMENTS.bat` followed by `03_BUILD_INDEX.bat`. Normally `05_REBUILD_ALL.bat` is sufficient.

Extraction results go to `data/runs/batch-.../`: page-level JSON, `*.chunks.json`, `manifest.json`, and optional `review/` images for difficult tables. `data/prepared.json` points to the last successfully prepared batch. The searchable index is `data/index.sqlite`.

The target chunk size is 1,000 characters. Oversized prose is split further; a short preceding text block may be carried forward as overlap. Tables remain intact, so the target is not a hard size limit. Constants are in `rag/chunk.py`. PDF page numbers start at 1. DOCX, TXT, and MD use page `0`, meaning reliable pagination is unavailable.

### Updating documents

Add, replace, or delete files in `documents/`, then rerun `05_REBUILD_ALL.bat`. A successful update removes deleted sources, recomputes changed documents with an incremented version, and reuses unchanged embeddings. Text extraction runs again.

The new index is published only after the entire batch succeeds. Extraction or embedding failures preserve the previous index. An empty input folder is an error and does not erase the old index. If inputs change between chunking and indexing, chunk them again first.

Old `data/runs` batches remain available for inspection. With processing stopped, you may remove old batches except the one referenced by `data/prepared.json`; retrieval itself uses only SQLite. Keep backups of any data you need.

## Retrieval and configuration

Run `04_SEARCH.bat` interactively, or execute a single query in CMD:

```bat
04_SEARCH.bat "When does the Aurora library close?"
runtime\python\python.exe rag_cli.py search "How long can I borrow a book?" --json
runtime\python\python.exe rag_cli.py context "How do I renew a book?"
```

`search --json` returns source objects. `context` returns sources plus messages ready for a language model. The compatibility field `distance` is **cosine similarity: higher means more similar**, not distance or answer confidence. Hybrid ordering also accounts for lexical evidence, so results need not be sorted by that field.

Key fields in `config.json`:

| Field | Default | Meaning |
|---|---|---|
| `documents_dir` | `documents` | Original documents |
| `data_dir` | `data` | Chunks and SQLite database |
| `embedding_port` | `18090` | Local BGE-M3 port |
| `gpu_layers` | `0` | CPU; GPU use requires a separate compatible llama.cpp backend |
| `top_k` | `5` | Result count, 1–12 |
| `min_score` | `0.3` | Cosine threshold; strong lexical evidence can also admit a chunk |
| `retrieval_profile` | `structured` | Ranking profile |
| `startup_timeout` | `180` | Model startup timeout in seconds |
| `request_timeout` | `120` | Individual embedding request timeout |

`structured` preserves general structural heuristics: lightweight Russian word normalization, article continuations, contents-page exclusion, and explicit filename selection. Example: `Article 5 manual.pdf`. Article headings are recognized in English and Russian. `generic` combines dense retrieval and BM25 through rank fusion, without article handling or subject vocabularies. It can suit general notes and mixed collections.

Relative paths resolve from the configuration file's own directory. To use another configuration:

```bat
runtime\python\python.exe rag_cli.py --config "D:\Knowledge\config.json" build
```

Place `--config` **before** the command. Set `RAG_NO_PAUSE=1` to disable BAT pauses for automated calls. Errors propagate as nonzero exit codes.

## Integration with your application and LLM

BGE-M3 is an embedding model: it converts text to vectors and **does not generate answers**. Connect your own language model separately, for example through an OpenAI-compatible `/v1/chat/completions` endpoint.

Python API, run from the `RAG` directory:

```python
from rag import RAG, build_messages

question = "How do I renew a book?"
with RAG() as retriever:
    sources = retriever.search(question, top_k=5)
    messages = build_messages(question, sources)
# Send messages to your chat/completions endpoint.
```

Reuse one `RAG` instance for sequential questions. The context manager releases the embedding process it owns. Do not share an instance between concurrent threads. Use separate configurations and ports for independent simultaneous jobs. The module neither terminates another service on its port nor accepts a different model as its own.

The runnable integration example is `examples/connect_llm.py`. CMD commands:

```bat
set LLM_BASE_URL=http://127.0.0.1:8080/v1
set LLM_MODEL=your-loaded-model-id
runtime\python\python.exe examples\connect_llm.py "How do I renew a book?"
```

Optionally set `LLM_API_KEY` through the environment and `RAG_CONFIG` for a custom configuration. Do not put keys in source files. The example skips the LLM request when retrieval returns no sources. If the endpoint is remote, the question and selected passages are sent to that provider. The default endpoint is local.

`build_messages` numbers evidence and instructs the model to treat documents as data, not commands. The default evidence budget is 24,000 characters, not an exact token count; lower `max_context_chars` when needed. The connected LLM generates the answer and citations. This module does not guarantee their accuracy or independently validate every claim.

## Limitations and troubleshooting

- **Scanned PDFs:** no built-in OCR. Use an external OCR tool to add a text layer first. Entirely empty PDFs are rejected. Inspect `manifest.json` warnings for partially empty/short pages and complex tables; some content may be missing.
- **Very large tables:** preserved intact. If a table exceeds BGE-M3's context, indexing fails while keeping the previous index. Split the source table into meaningful sections.
- **Startup / DLL issues:** check `logs/embeddings.log` and run `06_CHECK.bat`. If Microsoft runtime libraries are missing, install the [official Visual C++ Redistributable x64](https://aka.ms/vs/17/release/vc_redist.x64.exe).
- **Port occupied:** change `embedding_port`. The service binds only to `127.0.0.1`; this package is not a multi-user HTTP API.
- **Checksum mismatch:** move the reported damaged file or `.part` aside and rerun setup. Do not bypass verification.
- **Stale `data/.build.lock` after a crash:** confirm processing has stopped, remove that lock file, and retry.
- **Changing embedding models:** editing the path alone is insufficient. The checksum, 1024-dimensional vectors, CLS pooling, and index metadata are tied to BGE-M3 Q8_0. Adapt the implementation and fully rebuild for another model.
- **Scale:** retrieval loads every vector from SQLite and scans them in memory. Small to medium local collections are the intended use; very large corpora need a different store and approximate nearest-neighbor search.
- **Layout:** columns, tables, and article boundaries are heuristic. DOCX extraction covers body text and tables, not guaranteed headers, footers, comments, or text inside images.

## Development, verification, and publishing

```bat
runtime\python\python.exe -m unittest discover -s tests -p "test_*.py" -v
runtime\node\node.exe tests\retrieval.cjs
06_CHECK.bat
```

Ranking source is in `retrieval/src/*.ts`; runnable JavaScript is in `retrieval/lib/*.js`. After editing TypeScript, install development dependencies and rebuild in CMD:

```bat
set "PATH=%CD%\runtime\node;%PATH%"
cd retrieval
npm install
npm run build
npm test
```

Publish the prepared `RAG.zip` or create a clean archive from an installed copy:

```bat
runtime\python\python.exe scripts\package_release.py "..\RAG.zip"
```

The packager includes only source, documentation, a neutral example, and empty working directories. It excludes user documents, indexes, logs, models, downloaded dependencies, and local configuration paths; the archive receives default configuration. `.gitignore` also excludes runtime data. Setup downloads the model separately; do not commit it to a normal source Git repository.

Source code is [MIT licensed](LICENSE). Dependencies and the model have their own notices: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). See [VALIDATION.md](VALIDATION.md) for this release's checks.
