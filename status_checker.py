from __future__ import annotations

from typing import Tuple, List, Dict, Any

import requests
from bs4 import BeautifulSoup


DEFAULT_URL = "https://szgmu.ru/priem2025/spec/stage1/html/stom_dog.php"


def _fetch_html(url: str) -> str:
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    return response.text


EXPECTED_HEADERS = [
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


def _to_int(value: Any) -> int | None:
    try:
        txt = str(value).replace("\xa0", " ").replace(" ", "").strip()
        if txt in {"", "-", "None", "nan"}:
            return None
        return int(txt)
    except Exception:
        return None


def _parse_rows_bs4(html: str) -> List[Dict[str, Any]]:
    """
    Надёжный парсинг «плоской» таблицы, где все <td> могут идти подряд без нормальных <tr>.
    Берём все <td> в таблице, находим первую категорическую ячейку (rowspan/bottom_line) и после неё
    группируем каждые 10 ячеек в одну запись.
    """
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    all_tds = table.find_all("td")
    if not all_tds:
        return []

    # Найти индекс первой категорической ячейки (обычно содержит текст с количеством мест)
    start_index = 1  # по факту на странице после первой категории идут данные
    for i, td in enumerate(all_tds[:5]):
        td_classes = td.get("class") or []
        if td.has_attr("rowspan") or ("bottom_line" in td_classes):
            start_index = i + 1
            break

    data_cells = all_tds[start_index:]

    # Иногда в конце таблицы есть хвостовые ячейки, не кратные 10 — игнорируем их
    row_size = 10
    total_full_rows = len(data_cells) // row_size

    rows: List[Dict[str, Any]] = []
    for r in range(total_full_rows):
        chunk = data_cells[r * row_size : (r + 1) * row_size]
        texts = [td.get_text(separator=" ", strip=True) for td in chunk]
        if len(texts) != row_size:
            continue
        rec: Dict[str, Any] = {
            EXPECTED_HEADERS[0]: _to_int(texts[0]),
            EXPECTED_HEADERS[1]: _to_int(texts[1]),
            EXPECTED_HEADERS[2]: _to_int(texts[2]),
            EXPECTED_HEADERS[3]: _to_int(texts[3]),
            EXPECTED_HEADERS[4]: _to_int(texts[4]),
            EXPECTED_HEADERS[5]: _to_int(texts[5]),
            EXPECTED_HEADERS[6]: _to_int(texts[6]),
            EXPECTED_HEADERS[7]: texts[7],
            EXPECTED_HEADERS[8]: texts[8],
            EXPECTED_HEADERS[9]: _to_int(texts[9]),
        }
        rows.append(rec)

    return rows


def get_position_and_contracts_before(
    target_code: int,
    url: str = DEFAULT_URL,
) -> Tuple[int | None, int]:
    """Return (position, contracts_before).

    If the code is not found, returns (None, 0).
    """
    html = _fetch_html(url)
    rows = _parse_rows_bs4(html)
    if not rows:
        return None, 0

    target_code = int(target_code)
    position_value = None
    contracts_before = 0

    for idx, rec in enumerate(rows, start=1):
        code = rec.get("Уникальный код поступающего")
        if position_value is None and code == target_code:
            # position: prefer numbered column else index
            position_value = rec.get("№ п/п") or idx
            break

    if position_value is None:
        return None, 0

    # Count contracts before position
    for rec in rows:
        pos = rec.get("№ п/п")
        ordinal = pos if pos is not None else rows.index(rec) + 1
        if ordinal < position_value and str(rec.get("Заключен договор")).strip() == "Да":
            contracts_before += 1

    return int(position_value), int(contracts_before)


if __name__ == "__main__":
    pos, cnt = get_position_and_contracts_before(3863206)
    print(f"Позиция: {pos}, заключили до него: {cnt}")

