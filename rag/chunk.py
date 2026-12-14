"""
Нарезка извлечённого текста на фрагменты для построения эмбеддингов.

Вход: JSON-файлы, созданные extract_pdf.py (по одному на документ).
Выход: JSON с фрагментами — источник, диапазон страниц, наличие таблицы,
сам текст. Это сырьё для следующего шага (эмбеддинги + векторный поиск).

СТРАТЕГИЯ

1. Все страницы документа объединяются в ОДИН непрерывный поток блоков,
   а не режутся по отдельности на каждой странице. Иначе абзац, который
   в PDF перенесён со страницы на страницу, попадёт в разные фрагменты
   и потеряет смысл при поиске.

2. Поток делится на блоки двумя типами: обычный абзац текста и целая
   таблица. extract_pdf.py всегда склеивает части двойным переводом
   строки — разбиение по нему как раз восстанавливает исходные смысловые
   единицы: то, что было отдельным абзацем или отдельной таблицей там,
   остаётся отдельным блоком здесь.

3. Таблица НИКОГДА не разрезается на части, даже если она крупнее
   целевого размера фрагмента. Лучше один честный фрагмент побольше,
   чем таблица, разорванная пополам между двумя разными фрагментами —
   именно так терялась связь между заголовком колонки и её значением.

4. Блоки жадно упаковываются во фрагменты до целевого размера. Между
   соседними текстовыми фрагментами добавляется небольшое перекрытие
   (последний абзац предыдущего фрагмента) — так поиск не теряет связь
   на границе, если нужная мысль стоит прямо на стыке. После таблицы
   перекрытие не делается: повторять её целиком в следующем фрагменте
   дорого и не нужно.

5. У каждого фрагмента сохраняются: файл-источник, диапазон страниц,
   наличие таблицы. Диапазон страниц — то, что позволит потом показать
   пользователю, из какого места документа взят ответ.

УСТАНОВКА: не требуется — только стандартная библиотека Python.

ЗАПУСК:
    python chunk.py <папка_с_json_от_extract_pdf> <папка_для_фрагментов>
"""

import json
import re
import sys
from pathlib import Path


# Целевой размер фрагмента в символах. При эвристике ~2.5 символа на
# токен (используется и в остальном проекте, см. server/llm/prompt.ts)
# это примерно 320-400 токенов — фрагмент, который помещает в себя
# законченную мысль, но не настолько велик, чтобы размыть попадание
# при поиске.
TARGET_CHUNK_CHARS = 1000

# Перекрытие между соседними текстовыми фрагментами.
OVERLAP_CHARS = 150

# Абзацы короче этого — обычно короткие заголовки или обрывки после
# извлечения. Сами по себе фрагментом не становятся, приклеиваются
# к соседнему тексту, чтобы не засорять индекс бессмысленными огрызками.
MIN_STANDALONE_CHARS = 40

# Если блок текста (не таблица) превышает целевой размер больше чем
# в полтора раза — значит, в исходном документе между смысловыми
# абзацами нет пустой строки (плотный юридический текст, оглавление
# без пропусков и т.п.). Обнаружено на реальных документах: цельные
# страницы без единого пустого перевода строки превращались в фрагменты
# по 5-6 тысяч символов, что размывает точность поиска. Такой блок
# режем дополнительно — сначала по одиночным переводам строк, если
# и это не помогло (redко) — по границам предложений.
MAX_BLOCK_CHARS = int(TARGET_CHUNK_CHARS * 1.5)


def is_table_block(text: str) -> bool:
    return text.startswith('[Таблица') or text.startswith('[Сложная таблица')


def split_oversized_block(text: str, max_chars: int) -> list:
    """
    Дробит слишком длинный НЕ табличный блок на части ближе к целевому
    размеру. Таблицы сюда не попадают — они и так никогда не делятся.

    Порядок попыток, от бережного к грубому:
      1. По одиночным переводам строк — так извлечённый текст обычно
         сохраняет границы визуальных строк, это безопаснее всего.
      2. Если после этого отдельная "строка" всё ещё огромна (редкий
         случай) — по границам предложений внутри неё.
      3. Если и предложение само по себе гигантское — жёстко режем по
         ближайшему пробелу возле целевого размера, лишь бы не резать
         посреди слова.
    """
    if len(text) <= max_chars:
        return [text]

    lines = [ln for ln in text.split('\n') if ln.strip()]
    pieces = []
    current = []
    current_len = 0

    def flush_current():
        if current:
            pieces.append(' '.join(current))

    for line in lines:
        if len(line) > max_chars:
            flush_current()
            current, current_len = [], 0
            pieces.extend(_split_by_sentences(line, max_chars))
            continue

        if current_len + len(line) > TARGET_CHUNK_CHARS and current:
            flush_current()
            current, current_len = [], 0

        current.append(line)
        current_len += len(line)

    flush_current()
    return pieces if pieces else [text]


def _split_by_sentences(text: str, max_chars: int) -> list:
    """Запасной уровень дробления — по границам предложений, а если и
    предложение слишком длинное — жёстко по пробелу возле лимита."""
    sentences = re.split(r'(?<=[.!?])\s+', text)
    pieces = []
    current = []
    current_len = 0

    for s in sentences:
        if len(s) > max_chars:
            if current:
                pieces.append(' '.join(current))
                current, current_len = [], 0
            # Крайний случай: одно предложение больше лимита целиком —
            # режем жёстко по ближайшему пробелу, чтобы не рвать слово.
            start = 0
            while start < len(s):
                cut = min(start + TARGET_CHUNK_CHARS, len(s))
                if cut < len(s):
                    space = s.rfind(' ', start, cut)
                    if space > start:
                        cut = space
                pieces.append(s[start:cut].strip())
                start = cut
            continue

        if current_len + len(s) > TARGET_CHUNK_CHARS and current:
            pieces.append(' '.join(current))
            current, current_len = [], 0

        current.append(s)
        current_len += len(s)

    if current:
        pieces.append(' '.join(current))
    return pieces


def load_document_blocks(doc: dict) -> list:
    """
    Возвращает единый список блоков всего документа (не по страницам
    отдельно), каждый — с номером страницы, к которой относится.
    """
    blocks = []
    pending_short = None  # короткий абзац, ждущий приклеивания к следующему

    for page in doc.get("pages", []):
        page_number = page["page_number"]
        text = page.get("text", "")
        if not text.strip():
            continue

        # extract_pdf.py склеивает части документа двойным переводом
        # строки — разбиение по нему восстанавливает исходные блоки.
        raw_parts = re.split(r'\n{2,}', text)

        for part in raw_parts:
            part = part.strip()
            if not part:
                continue

            if is_table_block(part):
                # Перед таблицей выгружаем всё, что копилось короткого.
                if pending_short:
                    blocks.append({**pending_short, "is_table": False})
                    pending_short = None
                blocks.append({"text": part, "page": page_number, "is_table": True})
                continue

            if pending_short:
                part = pending_short["text"] + "\n" + part
                page_for_block = pending_short["page"]
                pending_short = None
            else:
                page_for_block = page_number

            if len(part) < MIN_STANDALONE_CHARS:
                pending_short = {"text": part, "page": page_for_block, "page_end": page_number}
                continue

            for piece in split_oversized_block(part, MAX_BLOCK_CHARS):
                blocks.append({"text": piece, "page": page_for_block, "page_end": page_number, "is_table": False})

    if pending_short:
        blocks.append({**pending_short, "is_table": False})

    return blocks


def pack_chunks(blocks: list, source_file: str) -> list:
    """Жадно упаковывает блоки одного документа во фрагменты целевого размера."""
    chunks = []
    current_parts = []   # список (text, page)
    current_len = 0
    overlap_carry = None  # (text, page) — последний текстовый блок предыдущего фрагмента

    def flush():
        nonlocal current_parts, current_len
        if not current_parts:
            return
        text = "\n\n".join(p for p, _, _ in current_parts)
        pages = [pg for _, start, end in current_parts for pg in (start, end)]
        chunks.append({
            "source_file": source_file,
            "chunk_index": len(chunks),
            "page_start": min(pages),
            "page_end": max(pages),
            "char_count": len(text),
            "contains_table": any(is_table_block(p) for p, _, _ in current_parts),
            "text": text,
        })
        current_parts = []
        current_len = 0

    for block in blocks:
        text, page, is_table = block["text"], block["page"], block["is_table"]
        page_end = block.get("page_end", page)

        if is_table:
            # Таблица не дробится. Если не помещается — закрываем текущий
            # фрагмент и кладём таблицу в свой собственный, даже если он
            # выйдет крупнее целевого размера.
            if current_len + len(text) > TARGET_CHUNK_CHARS and current_parts:
                flush()
            current_parts.append((text, page, page_end))
            current_len += len(text)
            flush()
            overlap_carry = None  # после таблицы перекрытие не делаем
            continue

        if current_len + len(text) > TARGET_CHUNK_CHARS and current_parts:
            flush()
            if overlap_carry and len(overlap_carry[0]) <= OVERLAP_CHARS * 3:
                current_parts.append(overlap_carry)
                current_len += len(overlap_carry[0])

        current_parts.append((text, page, page_end))
        current_len += len(text)
        overlap_carry = (text, page, page_end)

    flush()
    return chunks


def process_file(json_path: Path, output_dir: Path) -> dict:
    doc = json.loads(json_path.read_text(encoding="utf-8"))
    source_file = doc.get("source_file", json_path.stem)

    blocks = load_document_blocks(doc)
    chunks = pack_chunks(blocks, source_file)

    out_path = output_dir / (json_path.stem + ".chunks.json")
    out_path.write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    table_chunks = sum(1 for c in chunks if c["contains_table"])
    sizes = [c["char_count"] for c in chunks]

    return {
        "file": source_file,
        "chunk_count": len(chunks),
        "table_chunks": table_chunks,
        "avg_chars": round(sum(sizes) / len(sizes)) if sizes else 0,
        "min_chars": min(sizes) if sizes else 0,
        "max_chars": max(sizes) if sizes else 0,
    }


def process_folder(input_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    json_files = sorted(
        f for f in input_dir.glob("*.json")
        if not f.name.startswith("_")  # пропускаем _summary.json и _review_report.json
    )
    if not json_files:
        print(f"В папке {input_dir} не найдено файлов *.json (кроме служебных).")
        return

    print(f"Найдено документов: {len(json_files)}\n")

    report = []
    for i, jf in enumerate(json_files, start=1):
        print(f"[{i}/{len(json_files)}] {jf.name} ...", end=" ", flush=True)
        try:
            stat = process_file(jf, output_dir)
        except Exception as e:
            print(f"ОШИБКА: {e}")
            continue
        report.append(stat)
        print(
            f"фрагментов: {stat['chunk_count']} "
            f"(с таблицей: {stat['table_chunks']}, "
            f"средний размер: {stat['avg_chars']} симв.)"
        )

    total_chunks = sum(r["chunk_count"] for r in report)
    summary_path = output_dir / "_chunks_summary.json"
    summary_path.write_text(
        json.dumps({"total_documents": len(report), "total_chunks": total_chunks, "files": report},
                    ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print("\n--- Итог ---")
    print(f"Документов обработано: {len(report)}")
    print(f"Всего фрагментов: {total_chunks}")
    print(f"Сводка: {summary_path}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Использование: python chunk.py <папка_с_json> <папка_для_фрагментов>")
        sys.exit(1)

    input_dir = Path(sys.argv[1])
    output_dir = Path(sys.argv[2])

    if not input_dir.is_dir():
        print(f"Папка не найдена: {input_dir}")
        sys.exit(1)

    process_folder(input_dir, output_dir)
