import datetime
import os
from typing import List, Tuple
from io import StringIO

import pandas as pd
import requests
from bs4 import BeautifulSoup
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font


SOURCE_URL = "https://szgmu.ru/priem2025/spec/stage1/html/stom_dog_agr.php"


def _fetch_html(url: str) -> str:
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    return response.text


def _ensure_output_dir(output_dir: str) -> None:
    if not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)


def _normalize_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _extract_headers(table_tag) -> List[str]:
    thead = table_tag.find("thead")
    if not thead:
        raise ValueError("В таблице отсутствует thead")
    ths = thead.find_all("th")
    if not ths:
        raise ValueError("В thead отсутствуют th")

    headers: List[str] = []
    for th in ths:
        # Convert <br> to spaces for header text
        text = th.get_text(separator=" ", strip=True)
        headers.append(_normalize_text(text))

    # Первая ячейка заголовка пуста (категория в rowspan). Игнорируем её.
    if headers and headers[0] == "":
        headers = headers[1:]
    return headers


def _parse_table_rows(table_tag) -> List[List[str]]:
    tbody = table_tag.find("tbody")
    if not tbody:
        raise ValueError("В таблице отсутствует tbody")

    records: List[List[str]] = []
    current_category = ""

    for tr in tbody.find_all("tr"):
        tds = tr.find_all("td")
        if not tds:
            continue

        # If this row starts a new category block, the first td has a large rowspan and text
        if tds[0].has_attr("rowspan") or "bottom_line" in tds[0].get("class", []):
            current_category = _normalize_text(tds[0].get_text(separator=" ", strip=True))
            data_cells = tds[1:]  # пропускаем категорию
        else:
            data_cells = tds

        row_values = [_normalize_text(td.get_text(separator=" ", strip=True)) for td in data_cells]
        records.append(row_values)

    return records


def _build_dataframe_from_table(html: str) -> pd.DataFrame:
    """Надёжно парсим таблицу через pandas.read_html (устойчиво к кривому HTML)."""
    tables = pd.read_html(StringIO(html))
    if not tables:
        # fallback на bs4 при полном провале
        soup = BeautifulSoup(html, "lxml")
        table_tag = soup.find("table")
        if not table_tag:
            raise ValueError("Таблица на странице не найдена")
        headers = _extract_headers(table_tag)
        rows = _parse_table_rows(table_tag)
        return pd.DataFrame(rows, columns=headers)

    df = tables[0].copy()

    # Убираем первую колонку категории, если она присутствует
    if len(df.columns) >= 11:
        first_col_name = str(df.columns[0])
        if first_col_name.strip() == "" or first_col_name.lower().startswith("unnamed"):
            df = df.iloc[:, 1:]
        else:
            # Если первая колонка не похожа на номер (№ п/п), отбросим её эвристически
            if not ("№" in first_col_name or first_col_name.strip().startswith("№")):
                df = df.iloc[:, 1:]

    # Normalize column names to expected Russian headers
    expected = [
        "№ п/п",
        "Уникальный код поступающего",
        "Сумма баллов",
        "Балл по химии (физиологии человека)",
        "Балл по биологии (анатомии человека)",
        "Балл по русскому языку",
        "Балл за инд. дост.",
        "Преимущ. право",
        "Заключен договор",
        "Приоритет",
    ]

    # Some headers may contain double spaces or minor diffs; map by startswith heuristics
    rename_map = {}
    for col in list(df.columns):
        normalized = _normalize_text(str(col))
        if normalized.startswith("№"):
            rename_map[col] = "№ п/п"
        elif normalized.startswith("Уникальный код"):
            rename_map[col] = "Уникальный код поступающего"
        elif normalized.startswith("Сумма"):
            rename_map[col] = "Сумма баллов"
        elif normalized.startswith("Балл по химии"):
            rename_map[col] = "Балл по химии (физиологии человека)"
        elif normalized.startswith("Балл по биологии"):
            rename_map[col] = "Балл по биологии (анатомии человека)"
        elif normalized.startswith("Балл по русскому"):
            rename_map[col] = "Балл по русскому языку"
        elif normalized.startswith("Балл за инд"):
            rename_map[col] = "Балл за инд. дост."
        elif normalized.startswith("Преимущ"):
            rename_map[col] = "Преимущ. право"
        elif normalized.startswith("Заключен"):
            rename_map[col] = "Заключен договор"
        elif normalized.startswith("Приоритет"):
            rename_map[col] = "Приоритет"

    if rename_map:
        df = df.rename(columns=rename_map)

    # Reorder columns if we have all expected ones
    existing_expected = [c for c in expected if c in df.columns]
    df = df[existing_expected + [c for c in df.columns if c not in existing_expected]]

    # Convert numeric columns where applicable
    for num_col in [
        "№ п/п",
        "Уникальный код поступающего",
        "Сумма баллов",
        "Балл по химии (физиологии человека)",
        "Балл по биологии (анатомии человека)",
        "Балл по русскому языку",
        "Балл за инд. дост.",
        "Приоритет",
    ]:
        if num_col in df.columns:
            # guard: column may already be numeric; convert safely
            series = df[num_col]
            if series.dtype == object:
                series = series.astype(str).str.replace(" ", "", regex=False)
            df[num_col] = pd.to_numeric(series, errors="coerce").astype("Int64")

    return df


def fetch_and_export_excel(
    url: str = SOURCE_URL,
    output_dir: str = os.path.dirname(__file__),
    filename_prefix: str = "vyz_data",
) -> Tuple[str, List[str]]:
    """
    Загружает HTML по URL, парсит таблицу и сохраняет её в один Excel-файл (один лист).

    Возвращает кортеж (excel_path, sheet_names).
    """
    html = _fetch_html(url)
    df = _build_dataframe_from_table(html)

    _ensure_output_dir(output_dir)

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    excel_filename = f"{filename_prefix}_{timestamp}.xlsx"
    excel_path = os.path.join(output_dir, excel_filename)

    sheet_name = "Стоматология_Договор"
    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)

    # Apply basic formatting for readability
    try:
        _apply_excel_formatting(excel_path, sheet_name, df)
    except Exception:
        # Formatting is best-effort; ignore errors to keep main flow working
        pass

    return excel_path, [sheet_name]


if __name__ == "__main__":
    path, sheets = fetch_and_export_excel()
    print(f"Excel сохранен: {path}\nЛисты: {', '.join(sheets)}")


def _apply_excel_formatting(excel_path: str, sheet_name: str, df: pd.DataFrame) -> None:
    wb = load_workbook(excel_path)
    ws = wb[sheet_name]

    # Freeze header row
    ws.freeze_panes = "A2"

    # Header style (with line breaks like on the site)
    header_font = Font(bold=True)
    for cell in ws[1]:
        cell.font = header_font
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")

    # Increase header row height so wrapped text is fully visible
    ws.row_dimensions[1].height = 40

    # Insert line breaks in header cells to match screenshot
    header_texts_with_breaks = {
        "Уникальный код поступающего": "Уникальный код\nпоступающего",
        "Сумма баллов": "Сумма\nбаллов",
        "Балл по химии (физиологии человека)": "Балл по химии\n(физиологии человека)",
        "Балл по биологии (анатомии человека)": "Балл по биологии\n(анатомии человека)",
        "Балл по русскому языку": "Балл\nпо русскому языку",
        "Балл за инд. дост.": "Балл\nза инд. дост.",
        "Преимущ. право": "Преимущ.\nправо",
        "Заключен договор": "Заключен\nдоговор",
    }
    for col_idx in range(1, ws.max_column + 1):
        header_text = ws.cell(row=1, column=col_idx).value
        if header_text in header_texts_with_breaks:
            ws.cell(row=1, column=col_idx).value = header_texts_with_breaks[header_text]

    # Column widths based on max content length
    for col_idx, column_name in enumerate(df.columns, start=1):
        max_len = max(
            [len(str(column_name))]
            + [len(str(val)) for val in df[column_name].astype(str).tolist()]
        )
        # Base width from content
        width = max(10, int(max_len * 1.2) + 3)
        ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = width

    # Ensure minimum widths for long headers to avoid truncation
    min_widths = {
        "№ п/п": 6,
        "Уникальный код поступающего": 24,
        "Сумма баллов": 14,
        "Балл по химии (физиологии человека)": 30,
        "Балл по биологии (анатомии человека)": 30,
        "Балл по русскому языку": 22,
        "Балл за инд. дост.": 16,
        "Преимущ. право": 16,
        "Заключен договор": 18,
        "Приоритет": 12,
    }
    for col_idx in range(1, ws.max_column + 1):
        header_text = ws.cell(row=1, column=col_idx).value
        letter = ws.cell(row=1, column=col_idx).column_letter
        if header_text in min_widths:
            ws.column_dimensions[letter].width = max(
                ws.column_dimensions[letter].width or 0, min_widths[header_text]
            )

    # Align numeric columns to center
    numeric_columns = {
        "№ п/п",
        "Уникальный код поступающего",
        "Сумма баллов",
        "Балл по химии (физиологии человека)",
        "Балл по биологии (анатомии человека)",
        "Балл по русскому языку",
        "Балл за инд. дост.",
        "Приоритет",
    }
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for cell in row:
            header_text = ws.cell(row=1, column=cell.column).value
            if header_text in numeric_columns:
                cell.alignment = Alignment(horizontal="center")

    # Center boolean text columns as well
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for cell in row:
            header_text = ws.cell(row=1, column=cell.column).value
            if header_text in {"Преимущ. право", "Заключен договор"}:
                cell.alignment = Alignment(horizontal="center")

    # Category column left-aligned
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        cell = row[0]
        cell.alignment = Alignment(horizontal="left")

    wb.save(excel_path)

