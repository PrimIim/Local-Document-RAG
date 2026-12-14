# Release validation / Проверка сборки

Checked on Windows x64, 2026-12-14. This is a functional check, not a retrieval-quality benchmark on a large corpus.

Проверено на Windows x64, 14 декабря 2026 года. Это функциональная проверка, а не измерение качества на большом корпусе.

| Check / Проверка | Result / Результат |
|---|---|
| Portable installation / Переносимая установка | Python 3.14.11, Node.js 24.22.3, llama.cpp b13171 downloaded from publishers; pinned checksums verified |
| Existing model installation / Установка имеющейся модели | Local BGE-M3 Q8_0 copied through `-ModelFile`; SHA256 matched the publisher's file |
| Idempotent setup / Повторная установка | Passed; existing components/model reused |
| CPU inference / Реальные эмбеддинги на CPU | Passed; finite non-zero 1024-dimensional vectors |
| Real end-to-end / Полный цикл с настоящей моделью | PDF, DOCX, TXT, MD → extraction → chunks → SQLite → retrieval |
| Languages and profiles / Языки и режимы | Russian/English queries; `structured` and `generic` both retrieved the expected passages |
| Paths / Пути | Custom configuration under a directory containing spaces and Cyrillic characters |
| Python tests / Тесты Python | 6 tests: formats and equal basenames; table integrity and cross-page metadata; unchanged/versioned indexing, deletion and rollback; stale input and build lock; empty PDF; invalid vectors and context budget |
| Retrieval regression / Регрессия ранжирования | Explicit files/articles, missing articles, contents exclusion, continuation recovery, duplicates, generic rank fusion |
| TypeScript | Type checking passed; emitted JavaScript used in tests |
| LLM integration / Подключение LLM | Runnable example exercised against a local mock OpenAI-compatible chat endpoint with real retrieved passages |
| BAT launcher / Запуск BAT | `06_CHECK.bat` completed successfully without interactive pause |

The model's HTTP download path is configured with the publisher URL and SHA256. The 635 MB model was reused locally for these installation checks; a fresh complete model download was not repeated. The example's chat endpoint was a mock: no real generative LLM quality claim is made. GPU operation, OCR, non-Windows installation, and large-corpus performance were not validated.

Модель для проверки установки использована из локальной копии; повторное полное скачивание 635 МБ не выполнялось. URL загрузки и SHA256 закреплены. Пример генерации проверен с тестовым HTTP-сервером: качество ответов отдельной языковой модели здесь не оценивалось. GPU, OCR, установка вне Windows и производительность на больших базах не проверялись.

The published source archive excludes downloaded runtimes/model, input documents, SQLite databases, and logs. A source SHA256 manifest is included in the archive; an archive SHA256 file is provided alongside it.

Публичный архив не содержит скачанных компонентов и модели, исходных документов, SQLite и журналов. Внутри находится SHA256-манифест исходников; рядом с архивом — его контрольная сумма.
