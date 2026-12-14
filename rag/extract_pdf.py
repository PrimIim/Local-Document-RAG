"""
Извлечение текста и таблиц из PDF для Local Document RAG от PrimlimStudio.

ВЕРСИЯ 2 — с детекцией трёх типов ситуаций на странице:

1. ОБЫЧНЫЙ ТЕКСТ — извлекается как есть.

2. ПРОСТАЯ ТАБЛИЦА (строки-столбцы, мало пустых ячеек) —
   превращается в Markdown-таблицу и подставляется в текст рядом
   с заголовками колонок. Хорошо работает для типовых регламентных
   таблиц ("стадия — результат — сумма").

3. ЛОЖНОЕ СРАБАТЫВАНИЕ (оглавление, список из 1-2 колонок, которые
   pdfplumber принял за таблицу) — таблицей не считается вообще,
   остаётся обычным текстом без пометки "[Таблица]". Это не баг —
   оглавление действительно выглядит как таблица по границам линий,
   но как источник информации для RAG бесполезно и не должно
   засорять индекс лишними пометками.

4. СЛОЖНАЯ / РАЗВАЛИВШАЯСЯ ТАБЛИЦА (много колонок, много пустых
   ячеек — типично для форм с объединёнными и многострочными
   заголовками) — сюда НЕ подставляется мусорный Markdown с
   десятками пустых "| |": такой текст активно вредит поиску,
   потому что забивает эмбеддинг шумом вместо смысла. Вместо этого:
     - для страницы сохраняется резервный текст (простое построчное
       извлечение слов без попытки собрать сетку) — хуже структуры,
       но без мусора;
     - сама страница рендерится в PNG-картинку и складывается в
       папку review/ — для дальнейшей ручной проверки или обработки
       более тяжёлым инструментом (unstructured+hi_res, или разбор
       изображения моделью), который здесь не запускается
       автоматически, чтобы не тащить тяжёлые зависимости туда,
       где для 70-90% документов они не нужны.

Что получаете на выходе:
  <output>/<файл>.json         — извлечённый текст, постранично
  <output>/review/<файл>_p<N>.png  — картинки сложных страниц
  <output>/_summary.json       — сводка по всей папке
  <output>/_review_report.json — только сложные страницы, отдельным
                                  списком, чтобы не искать их вручную

УСТАНОВКА:
    pip install pdfplumber

ЗАПУСК:
    python extract_pdf.py <папка_с_pdf> <папка_для_результатов>
"""

import json
import re
import sys
from pathlib import Path
from datetime import datetime, timezone

import pdfplumber


# Если на странице извлеклось меньше символов текста — вероятно, скан.
SCAN_THRESHOLD_CHARS = 50

# Порог доли пустых ячеек, начиная с которого таблицу считаем
# "развалившейся" и не пытаемся впихнуть её как Markdown.
GARBLED_EMPTY_RATIO = 0.45
# Число колонок, начиная с которого мелкая сетка форм считается
# подозрительной (простые таблицы регламентов обычно уже ýже).
GARBLED_MIN_COLS = 6

# Доля 4-грамм содержимого "таблицы", уже присутствующих в обычном
# постраничном тексте (page.extract_text()). Если высокая — значит,
# найденные pdfplumber линии не образуют настоящую таблицу с данными,
# а являются артефактом вёрстки (в исходном Word-документе таблицы
# часто используются для контроля отступов текста и списков, а не
# для табличных данных). Это оказалось надёжнее эвристик по числу
# колонок и доле пустых ячеек — на реальном документе разница между
# ложным срабатыванием и настоящей сложной таблицей была 95% против 8%.
LAYOUT_ARTIFACT_OVERLAP = 0.6
MIN_NGRAM_WORDS = 4

# Разрешение рендера страниц, уходящих на ручную проверку.
REVIEW_IMAGE_RESOLUTION = 150

# Настройки детектора двухколоночной вёрстки (см. detect_column_gutter).
COLUMN_ZONE_LEFT = 0.30       # ищем разрыв только в средней трети ширины
COLUMN_ZONE_RIGHT = 0.70
COLUMN_MIN_QUALIFYING_LINES = 6   # столько "широких" строк нужно минимум
COLUMN_MIN_GUTTER_FRACTION = 0.4  # разрыв должен быть на этой доле строк
COLUMN_MIN_GUTTER_WIDTH = 0.015   # минимальная ширина разрыва (доля ширины)
COLUMN_WIDE_LINE_FRACTION = 0.55  # строка должна тянуться хотя бы настолько


def detect_column_gutter(page):
    """
    Определяет x-координату разрыва между двумя колонками, если он есть.
    Возвращает None для одноколоночных страниц.

    Почему это нужно: pdfplumber по умолчанию читает слова слева направо
    по Y-координате без понимания колонок. На двухколоночной странице
    (типично для документов technical manuals) это сваливает две независимые статьи
    в один текст построчно — "Статья 17 ... Статья 18 ..." через слово,
    хотя по смыслу это два разных, не связанных друг с другом абзаца.

    Метод: смотрим только на строки, которые тянутся почти на всю ширину
    страницы (иначе при одноколоночном, но разреженном тексте случайно
    находится "пустой" промежуток, не имеющий отношения к колонкам —
    так и было в первой версии этой функции). Настоящий разрыв между
    колонками должен повторяться на большинстве таких широких строк,
    а не быть случайным совпадением на одной-двух.
    """
    words = page.extract_words()
    if len(words) < 20:
        return None

    page_width = page.width

    lines = {}
    for w in words:
        y_key = round(w['top'] / 3) * 3  # допуск на дрожание базовой линии
        lines.setdefault(y_key, []).append(w)

    wide_lines = []
    for ws in lines.values():
        x_min = min(w['x0'] for w in ws)
        x_max = max(w['x1'] for w in ws)
        if (x_max - x_min) > page_width * COLUMN_WIDE_LINE_FRACTION:
            wide_lines.append(ws)

    if len(wide_lines) < COLUMN_MIN_QUALIFYING_LINES:
        return None  # недостаточно широких строк, чтобы надёжно судить

    zone_left = page_width * COLUMN_ZONE_LEFT
    zone_right = page_width * COLUMN_ZONE_RIGHT
    step = page_width * 0.01

    gutter_hits = {}
    x = zone_left
    while x <= zone_right:
        count = sum(1 for ws in wide_lines if not any(w['x0'] < x < w['x1'] for w in ws))
        gutter_hits[x] = count
        x += step

    threshold = len(wide_lines) * COLUMN_MIN_GUTTER_FRACTION
    candidates = [x for x, cnt in gutter_hits.items() if cnt >= threshold]
    if not candidates:
        return None

    groups = []
    current = [candidates[0]]
    for c in candidates[1:]:
        if c - current[-1] <= step * 1.5:
            current.append(c)
        else:
            groups.append(current)
            current = [c]
    groups.append(current)

    best = max(groups, key=lambda g: g[-1] - g[0])
    if (best[-1] - best[0]) < page_width * COLUMN_MIN_GUTTER_WIDTH:
        return None

    return (best[0] + best[-1]) / 2


def extract_page_text(page):
    """
    Извлекает обычный текст страницы, учитывая возможную двухколоночную
    вёрстку. Если разрыв между колонками найден — читает сначала левую
    колонку целиком (сверху вниз), потом правую, вместо построчного
    чтения поперёк обеих сразу.
    """
    gutter = detect_column_gutter(page)
    if gutter is None:
        return page.extract_text() or ""

    left = page.crop((0, 0, gutter, page.height))
    right = page.crop((gutter, 0, page.width, page.height))
    left_text = (left.extract_text() or "").strip()
    right_text = (right.extract_text() or "").strip()

    if not left_text and not right_text:
        return page.extract_text() or ""  # подстраховка на случай сбоя обрезки

    return (left_text + "\n\n" + right_text).strip()


def clean_cell(cell) -> str:
    return (cell or "").strip().replace("\n", " ")


def table_shape(table: list) -> dict:
    """Считает метрики таблицы: число колонок и долю пустых ячеек в теле."""
    if not table or not table[0]:
        return {"n_cols": 0, "empty_ratio": 1.0, "n_rows": 0}

    header = table[0]
    n_cols = len(header)
    body = table[1:]

    total_cells = 0
    empty_cells = 0
    for row in body:
        for cell in row:
            total_cells += 1
            if not clean_cell(cell):
                empty_cells += 1

    empty_ratio = (empty_cells / total_cells) if total_cells else 0.0
    return {"n_cols": n_cols, "empty_ratio": empty_ratio, "n_rows": len(body)}


def _normalize_words(text: str) -> list:
    return re.sub(r"\s+", " ", text).strip().lower().split()


def _ngrams(words: list, n: int) -> set:
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def is_layout_artifact(table: list, page_raw_text: str) -> bool:
    """
    Проверяет, не является ли найденная "таблица" артефактом вёрстки:
    если почти всё её содержимое уже присутствует в обычном постраничном
    тексте (как непрерывные фразы, а не отдельные слова), значит линии,
    которые нашёл pdfplumber, не ограничивают настоящие ячейки с данными —
    это просто разметка отступов в исходном документе. Такую "таблицу"
    незачем куда-либо помещать: её содержимое уже есть в raw_text.
    """
    cells_text = []
    for row in table:
        for cell in row:
            c = clean_cell(cell)
            if c:
                cells_text.append(c)
    table_words = _normalize_words(" ".join(cells_text))
    if len(table_words) < MIN_NGRAM_WORDS:
        return False  # слишком мало текста, чтобы судить — не рискуем

    table_ngrams = _ngrams(table_words, MIN_NGRAM_WORDS)
    if not table_ngrams:
        return False

    raw_words = _normalize_words(page_raw_text)
    raw_ngrams = _ngrams(raw_words, MIN_NGRAM_WORDS)

    found = sum(1 for g in table_ngrams if g in raw_ngrams)
    overlap = found / len(table_ngrams)
    return overlap >= LAYOUT_ARTIFACT_OVERLAP


def classify_table(shape: dict, table: list = None, page_raw_text: str = "") -> str:
    """
    Относит таблицу к одной из категорий:
      'toc_like'         — похоже на оглавление/список из 1-2 колонок
      'layout_artifact'  — ВЫГЛЯДИТ как сложная развалившаяся таблица
                           (много колонок, много пустых ячеек), НО её
                           содержимое почти целиком совпадает с обычным
                           текстом страницы — значит, найденные линии не
                           ограничивают настоящие данные, это разметка
                           отступов в исходном документе. Проверяется
                           ТОЛЬКО для уже подозрительных по форме таблиц:
                           простую таблицу с 3 колонками эта проверка не
                           трогает, даже если её текст тоже читается
                           связно — так и должно быть для нормальных
                           таблиц, это не признак артефакта.
      'garbled'          — подозрительная форма (много колонок, много
                           пустых ячеек), И при этом её содержимое НЕ
                           дублирует обычный текст — значит, только
                           табличное извлечение донесло эти данные,
                           это настоящая сложная таблица.
      'ok'               — обычная таблица, извлекается нормально.
    """
    if shape["n_cols"] <= 2 and shape["n_rows"] <= 6:
        return "toc_like"

    looks_complex = (
        shape["n_cols"] >= GARBLED_MIN_COLS
        and shape["empty_ratio"] >= GARBLED_EMPTY_RATIO
    )
    if not looks_complex:
        return "ok"

    # Форма подозрительная — решаем, реальная это таблица или артефакт вёрстки.
    if table is not None and page_raw_text:
        if is_layout_artifact(table, page_raw_text):
            return "layout_artifact"

    return "garbled"


def table_to_markdown(table: list) -> str:
    """Преобразует таблицу pdfplumber в Markdown. Только для категории 'ok'."""
    rows = [[clean_cell(c) for c in row] for row in table]
    header = rows[0]
    body = rows[1:]

    if not any(header):
        return ""

    lines = ["| " + " | ".join(header) + " |"]
    lines.append("| " + " | ".join(["---"] * len(header)) + " |")
    for row in body:
        padded = row + [""] * (len(header) - len(row))
        lines.append("| " + " | ".join(padded[: len(header)]) + " |")

    return "\n".join(lines)


def fallback_table_text(page, bbox) -> str:
    """
    Резервное извлечение для сложных таблиц: просто текст внутри области
    таблицы, без попытки собрать сетку. Хуже структуры, но без мусора
    из десятков пустых "| |", который сильнее вредит поиску, чем помогает.
    """
    try:
        cropped = page.crop(bbox)
        text = cropped.extract_text() or ""
        return text.strip()
    except Exception:
        return ""


def extract_page(page, page_number: int, pdf_stem: str, review_dir: Path) -> dict:
    """Извлекает текст и таблицы с одной страницы PDF."""
    raw_text = extract_page_text(page)
    tables = page.find_tables()

    ok_blocks = []
    fallback_blocks = []
    complex_table_info = []
    toc_like_count = 0
    layout_artifact_count = 0

    for idx, t in enumerate(tables, start=1):
        try:
            data = t.extract()
        except Exception:
            continue

        shape = table_shape(data)
        category = classify_table(shape, data, raw_text)

        if category == "layout_artifact":
            # Линии в документе есть, но содержимое уже целиком в raw_text —
            # это разметка отступов, а не данные. Ничего не добавляем,
            # чтобы не дублировать текст и не гонять страницу на проверку зря.
            layout_artifact_count += 1
            continue

        if category == "toc_like":
            toc_like_count += 1
            continue  # не считаем таблицей вообще, текст уже есть в raw_text

        if category == "ok":
            md = table_to_markdown(data)
            if md:
                ok_blocks.append((idx, md))
            continue

        # category == "garbled"
        fb_text = fallback_table_text(page, t.bbox)
        if fb_text:
            fallback_blocks.append((idx, fb_text))

        image_rel_path = None
        try:
            review_dir.mkdir(parents=True, exist_ok=True)
            img = page.to_image(resolution=REVIEW_IMAGE_RESOLUTION)
            image_name = f"{pdf_stem}_p{page_number}.png"
            img.save(str(review_dir / image_name))
            image_rel_path = f"review/{image_name}"
        except Exception:
            pass  # рендер — не критичная часть, страница всё равно попадёт в отчёт

        complex_table_info.append({
            "table_index": idx,
            "n_cols": shape["n_cols"],
            "empty_ratio": round(shape["empty_ratio"], 2),
            "review_image": image_rel_path,
        })

    combined_parts = []
    if raw_text.strip():
        combined_parts.append(raw_text.strip())
    for idx, md in ok_blocks:
        combined_parts.append(f"\n[Таблица {idx} на странице {page_number}]\n{md}")
    for idx, text in fallback_blocks:
        combined_parts.append(
            f"\n[Сложная таблица {idx} на странице {page_number} — "
            f"структура не восстановлена, текст без разметки, "
            f"требуется проверка]\n{text}"
        )

    combined_text = "\n\n".join(combined_parts)

    return {
        "page_number": page_number,
        "text": combined_text,
        "char_count": len(raw_text.strip()),
        "ok_table_count": len(ok_blocks),
        "toc_like_count": toc_like_count,
        "layout_artifact_count": layout_artifact_count,
        "complex_tables": complex_table_info,
        "likely_scan": len(raw_text.strip()) < SCAN_THRESHOLD_CHARS,
    }


def extract_pdf(pdf_path: Path, review_dir: Path) -> dict:
    """Извлекает все страницы одного PDF-файла."""
    pages_data = []
    scan_pages = []
    complex_pages = []

    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            page_result = extract_page(page, i, pdf_path.stem, review_dir)
            pages_data.append(page_result)
            if page_result["likely_scan"]:
                scan_pages.append(i)
            if page_result["complex_tables"]:
                complex_pages.append(i)

    return {
        "source_file": pdf_path.name,
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "page_count": len(pages_data),
        "scan_pages": scan_pages,
        "complex_table_pages": complex_pages,
        "ok_tables_total": sum(p["ok_table_count"] for p in pages_data),
        "pages": pages_data,
    }


def process_folder(input_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    review_dir = output_dir / "review"

    pdf_files = sorted(input_dir.glob("*.pdf"))
    if not pdf_files:
        print(f"В папке {input_dir} не найдено PDF-файлов.")
        return

    print(f"Найдено файлов: {len(pdf_files)}\n")

    summary = {
        "total_files": len(pdf_files),
        "total_pages": 0,
        "total_ok_tables": 0,
        "total_complex_table_pages": 0,
        "files_with_scan_pages": [],
        "failed_files": [],
    }
    review_report = []  # только сложные страницы, отдельным плоским списком

    for i, pdf_path in enumerate(pdf_files, start=1):
        print(f"[{i}/{len(pdf_files)}] {pdf_path.name} ...", end=" ", flush=True)
        try:
            result = extract_pdf(pdf_path, review_dir)
        except Exception as e:
            print(f"ОШИБКА: {e}")
            summary["failed_files"].append({"file": pdf_path.name, "error": str(e)})
            continue

        out_path = output_dir / (pdf_path.stem + ".json")
        out_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        summary["total_pages"] += result["page_count"]
        summary["total_ok_tables"] += result["ok_tables_total"]
        summary["total_complex_table_pages"] += len(result["complex_table_pages"])
        if result["scan_pages"]:
            summary["files_with_scan_pages"].append(
                {"file": pdf_path.name, "pages": result["scan_pages"]}
            )

        for p in result["pages"]:
            if p["complex_tables"]:
                review_report.append({
                    "file": pdf_path.name,
                    "page_number": p["page_number"],
                    "tables": p["complex_tables"],
                })

        complex_flag = (
            f", сложных таблиц на страницах: {len(result['complex_table_pages'])}"
            if result["complex_table_pages"] else ""
        )
        scan_flag = (
            f", подозрение на скан: {result['scan_pages']}"
            if result["scan_pages"] else ""
        )
        print(f"страниц: {result['page_count']}{complex_flag}{scan_flag}")

    summary_path = output_dir / "_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    review_path = output_dir / "_review_report.json"
    review_path.write_text(
        json.dumps(review_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n--- Итог ---")
    ok_count = summary["total_files"] - len(summary["failed_files"])
    print(f"Обработано файлов: {ok_count} из {summary['total_files']}")
    print(f"Всего страниц: {summary['total_pages']}")
    print(f"Нормальных таблиц извлечено: {summary['total_ok_tables']}")
    print(f"Страниц со сложными таблицами (требуют проверки): {summary['total_complex_table_pages']}")
    print(f"Файлов с подозрением на сканы: {len(summary['files_with_scan_pages'])}")
    print(f"Файлов с ошибками: {len(summary['failed_files'])}")
    print(f"\nСводка: {summary_path}")
    print(f"Список страниц на проверку: {review_path}")
    if summary["total_complex_table_pages"] > 0:
        print(f"Картинки сложных страниц: {review_dir}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Использование: python extract_pdf.py <папка_с_pdf> <папка_для_результатов>")
        sys.exit(1)

    input_dir = Path(sys.argv[1])
    output_dir = Path(sys.argv[2])

    if not input_dir.is_dir():
        print(f"Папка не найдена: {input_dir}")
        sys.exit(1)

    process_folder(input_dir, output_dir)
