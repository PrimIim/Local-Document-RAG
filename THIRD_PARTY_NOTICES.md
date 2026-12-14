# Third-party components

The MIT license in this repository covers the extracted module and its standalone additions. It does not replace third-party licenses. The public source archive does not bundle third-party binaries or model weights; the installer obtains them from their publishers.

| Component | Purpose | Publisher / license information |
|---|---|---|
| BGE-M3 Q8_0 GGUF | 1024-dimensional dense embeddings | [GPUStack model repository, MIT](https://huggingface.co/gpustack/bge-m3-GGUF), based on [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) |
| llama.cpp | Local embedding inference | [ggml-org/llama.cpp license](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE), MIT; additional bundled notices apply |
| CPython | Document/index runtime | [Python license](https://docs.python.org/3/license.html), PSF and included third-party notices |
| Node.js | JavaScript retrieval runtime | [Node.js license](https://github.com/nodejs/node/blob/main/LICENSE), MIT and included third-party notices |
| pdfplumber | PDF extraction and table analysis | [pdfplumber license](https://github.com/jsvine/pdfplumber/blob/stable/LICENSE.txt), MIT |
| TypeScript | Optional development-time compilation | [TypeScript license](https://github.com/microsoft/TypeScript/blob/main/LICENSE.txt), Apache-2.0 |

Python transitive dependencies are listed in `requirements.txt`: pdfminer.six, Pillow, pypdfium2/PDFium, charset-normalizer, cryptography, cffi, and pycparser. pip bootstraps their installation. Their individual license files remain in the installed distributions under `runtime/python/Lib/site-packages`, including `*.dist-info/licenses` where supplied. Runtime archives also retain their included notices.

If you distribute a separate offline bundle containing downloaded runtimes or model weights, preserve the publishers' applicable licenses and notices as well. Model source and checksum are recorded in `scripts/assets.json`.

The original application's document collection, databases, account code, and UI are not part of this source distribution. Original RAG extraction, chunking, and ranking code has been adapted into this standalone package; structural retrieval remains available without subject-specific rules.
