from __future__ import annotations

from typing import Dict, Any, List, Tuple

import requests
from bs4 import BeautifulSoup


LIST_URL = "https://abit.1spbgmu.ru/hod-priema/spiski-postupayushih/"


def _get_csrf_and_cookies(session: requests.Session) -> str:
    resp = session.get(LIST_URL, timeout=60)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    token_tag = soup.find("input", {"name": "csrfmiddlewaretoken"})
    if not token_tag or not token_tag.get("value"):
        raise RuntimeError("Не удалось получить CSRF токен")
    return token_tag["value"]


def fetch_spbgmu_html(
    recruitment: str = "ВПО-2025",
    faculty: str = "Стоматологический факультет",
    profile: str = "Стоматология",
    place_kind: str = "Контракт",
) -> str:
    session = requests.Session()
    token = _get_csrf_and_cookies(session)

    payload = {
        "csrfmiddlewaretoken": token,
        "srecruitment": recruitment,
        "sfaculty_name": faculty,
        "sedprofile_name": profile,
        "splacekindname": place_kind,
    }

    headers = {
        "referer": LIST_URL,
        "origin": "https://abit.1spbgmu.ru",
    }

    resp = session.post(LIST_URL, data=payload, headers=headers, timeout=60)
    resp.raise_for_status()
    return resp.text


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


def _parse_flat_table(html: str) -> List[Dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    # Determine header-based layout
    header_cells = [
        " ".join(th.get_text(separator=" ", strip=True).replace("\xa0", " ").split())
        for th in (table.find("thead").find_all("th") if table.find("thead") else [])
    ]
    # Build index map by fuzzy matching
    def find_idx(starts: List[str]) -> int | None:
        for i, h in enumerate(header_cells):
            for s in starts:
                if h.startswith(s):
                    return i
        return None

    col_idx_map = {
        "num": find_idx(["№"]),
        "code": find_idx(["Уникальный код"]),
        "sum": find_idx(["Сумма"]),
        "chem": find_idx(["Балл по химии"]),
        "bio": find_idx(["Балл по биологии"]),
        "rus": find_idx(["Балл по русскому"]),
        "ind": find_idx(["Балл за инд"]),
        "pref": find_idx(["Преимущ"]),
        "contract": find_idx(["Заключен", "Договор"]),
        "prio": find_idx(["Приоритет"]),
    }

    row_size = len(header_cells) if header_cells else 11  # на сайте часто 11-й пустой столбец

    all_tds = table.find_all("td")
    if not all_tds:
        return []

    texts_all = [td.get_text(separator=" ", strip=True) for td in all_tds]

    # Detect offset so that code column lands at its header index
    possible_offsets = range(0, min(row_size, 20))
    offset_found = 0
    code_idx = col_idx_map["code"] if col_idx_map["code"] is not None else 1
    num_idx = col_idx_map["num"] if col_idx_map["num"] is not None else 0

    def looks_int(s: str) -> bool:
        s2 = s.replace(" ", "")
        return s2.isdigit()

    for off in possible_offsets:
        if len(texts_all) <= off + max(code_idx, num_idx):
            continue
        if looks_int(texts_all[off + num_idx]) and looks_int(texts_all[off + code_idx]):
            offset_found = off
            break

    data_texts = texts_all[offset_found:]

    # If table has an extra trailing blank column, keep row_size as header count
    # but if data does not align, fall back to 10
    if len(data_texts) % row_size == 0:
        pass
    elif len(data_texts) % 10 == 0:
        row_size = 10

    total_full_rows = len(data_texts) // row_size

    rows: List[Dict[str, Any]] = []
    for r in range(total_full_rows):
        chunk = data_texts[r * row_size : (r + 1) * row_size]
        if len(chunk) != row_size:
            continue

        def get_val(idx_name: str) -> str:
            idx = col_idx_map[idx_name]
            if idx is None or idx >= len(chunk):
                return ""
            return chunk[idx]

        rec: Dict[str, Any] = {
            EXPECTED_HEADERS[0]: _to_int(get_val("num")),
            EXPECTED_HEADERS[1]: _to_int(get_val("code")),
            EXPECTED_HEADERS[2]: _to_int(get_val("sum")),
            EXPECTED_HEADERS[3]: _to_int(get_val("chem")),
            EXPECTED_HEADERS[4]: _to_int(get_val("bio")),
            EXPECTED_HEADERS[5]: _to_int(get_val("rus")),
            EXPECTED_HEADERS[6]: _to_int(get_val("ind")),
            EXPECTED_HEADERS[7]: get_val("pref"),
            EXPECTED_HEADERS[8]: get_val("contract"),
            EXPECTED_HEADERS[9]: _to_int(get_val("prio")),
        }
        rows.append(rec)

    return rows


def get_position_and_contracts_before_spbgmu(
    target_code: int,
) -> Tuple[int | None, int]:
    html = fetch_spbgmu_html()
    rows = _parse_flat_table(html)
    if not rows:
        return None, 0

    target_code = int(target_code)
    position_value = None
    contracts_before = 0
    own_contract: str | None = None

    for idx, rec in enumerate(rows, start=1):
        code = rec.get("Уникальный код поступающего")
        if position_value is None and code == target_code:
            position_value = rec.get("№ п/п") or idx
            own_contract = str(rec.get("Заключен договор") or "").strip()
            break

    if position_value is None:
        return None, 0

    for rec in rows:
        ordinal = rec.get("№ п/п") or (rows.index(rec) + 1)
        contract_str = str(rec.get("Заключен договор") or "").strip().lower()
        is_yes = (contract_str == "да") or ("да" in contract_str)
        if ordinal < position_value and is_yes:
            contracts_before += 1

    return int(position_value), int(contracts_before)


def get_position_contracts_and_flag_spbgmu(
    target_code: int,
) -> Tuple[int | None, int, str | None]:
    html = fetch_spbgmu_html()
    rows = _parse_flat_table(html)
    if not rows:
        return None, 0, None

    target_code = int(target_code)
    position_value = None
    contracts_before = 0
    own_contract: str | None = None

    for idx, rec in enumerate(rows, start=1):
        code = rec.get("Уникальный код поступающего")
        if position_value is None and code == target_code:
            position_value = rec.get("№ п/п") or idx
            own_contract = str(rec.get("Заключен договор") or "").strip()
            break

    if position_value is None:
        return None, 0, None

    for rec in rows:
        ordinal = rec.get("№ п/п") or (rows.index(rec) + 1)
        contract_str = str(rec.get("Заключен договор") or "").strip().lower()
        is_yes = (contract_str == "да") or ("да" in contract_str)
        if ordinal < position_value and is_yes:
            contracts_before += 1

    return int(position_value), int(contracts_before), own_contract


if __name__ == "__main__":
    pos, cnt = get_position_and_contracts_before_spbgmu(3863206)
    print(f"Позиция: {pos}, заключили до него: {cnt}")

