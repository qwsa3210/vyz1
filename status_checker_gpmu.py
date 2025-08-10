from __future__ import annotations

from typing import List, Dict, Any, Tuple

import requests
from bs4 import BeautifulSoup


DEFAULT_URL = (
    "https://sc-online.gpmu.org/exchange/rlists/tmp/31.05.03_Stomatologija__"
    "(po_dogovoram_ob_okazanii_platnyh_obrazovatel'nyh_uslug)_PO.HTML"
)


def _fetch_html(url: str) -> str:
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.text


def _normalize(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _parse_table(html: str) -> List[Dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    # Extract headers
    header_cells: List[str] = []
    thead = table.find("thead")
    if thead:
        header_cells = [
            _normalize(th.get_text(separator=" ", strip=True)) for th in thead.find_all("th")
        ]
    else:
        # fallback: first row as header
        first_tr = table.find("tr")
        if first_tr:
            header_cells = [
                _normalize(th.get_text(separator=" ", strip=True)) for th in first_tr.find_all(["th", "td"])
            ]

    def find_idx(starts_with: List[str]) -> int | None:
        for i, h in enumerate(header_cells):
            for s in starts_with:
                if h.startswith(s):
                    return i
        return None

    # HEADERLESS FALLBACK: page has no thead; parse as flat groups of 24 cells
    if not header_cells:
        all_tds = table.find_all("td")
        texts_all = [_normalize(td.get_text(separator=" ", strip=True)) for td in all_tds]

        ROW_SIZE = 24

        # Find offset that maximizes "code-like" values at index 14 in first 200 rows
        def looks_code(s: str) -> bool:
            s2 = s.replace(" ", "")
            return s2.isdigit() and 6 <= len(s2) <= 8

        best_off = 0
        best_hits = -1
        max_rows_check = min(200, len(texts_all) // ROW_SIZE)
        for off in range(ROW_SIZE):
            hits = 0
            for r in range(max_rows_check):
                base = off + r * ROW_SIZE
                if base + 14 < len(texts_all) and looks_code(texts_all[base + 14]):
                    hits += 1
            if hits > best_hits:
                best_hits = hits
                best_off = off

        rows: List[Dict[str, Any]] = []
        total_rows = (len(texts_all) - best_off) // ROW_SIZE
        for r in range(total_rows):
            chunk = texts_all[best_off + r * ROW_SIZE : best_off + (r + 1) * ROW_SIZE]
            if len(chunk) != ROW_SIZE:
                continue

            def to_int(s: str) -> int | None:
                s2 = s.replace(" ", "").strip()
                if not s2 or not s2.isdigit():
                    return None
                return int(s2)

            pos = to_int(chunk[13])
            code = to_int(chunk[14])
            contract_yes = ("✓" in chunk[10])
            if code is None:
                continue
            rows.append({"pos": pos, "code": code, "contract": contract_yes})

        return rows

    # With headers path
    idx_num = find_idx(["№", "N"]) or 0
    idx_code = find_idx(["Уникальный код", "Уникальный код поступающего"]) or 1
    idx_contract = None
    for i, h in enumerate(header_cells):
        hl = h.lower()
        if "договор" in hl and ("утверж" in hl or "утвержден" in hl):
            idx_contract = i
            break

    rows: List[Dict[str, Any]] = []
    body_trs = table.find("tbody").find_all("tr") if table.find("tbody") else table.find_all("tr")[1:]

    for tr in body_trs:
        tds = tr.find_all("td")
        if not tds:
            continue
        texts = [_normalize(td.get_text(separator=" ", strip=True)) for td in tds]
        if header_cells and len(texts) < len(header_cells):
            texts += [""] * (len(header_cells) - len(texts))

        def get(idx: int) -> str:
            if idx < 0 or idx >= len(texts):
                return ""
            return texts[idx]

        contract_cell = get(idx_contract) if idx_contract is not None else ""
        contract_yes = ("✓" in contract_cell)

        def to_int(s: str) -> int | None:
            s2 = s.replace(" ", "").strip()
            if not s2 or not s2.isdigit():
                return None
            return int(s2)

        row = {
            "pos": to_int(get(idx_num)),
            "code": to_int(get(idx_code)),
            "contract": contract_yes,
        }
        rows.append(row)

    return rows


def get_position_and_contracts_before_gpmu(
    target_code: int,
    url: str = DEFAULT_URL,
) -> Tuple[int | None, int, bool | None]:
    html = _fetch_html(url)

    # Primary strategy: iterate TR rows, detect data rows by numeric pos+code, and
    # read "Договор утвержден" as the 15th cell (index 14) with a check mark.
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    rows_compiled: List[Dict[str, Any]] = []
    if table:
        trs = table.find_all("tr")

        def to_int(s: str) -> int | None:
            s2 = s.replace(" ", "").strip()
            return int(s2) if s2.isdigit() else None

        for tr in trs:
            tds = tr.find_all("td")
            if len(tds) < 15:
                continue
            vals = [_normalize(td.get_text(separator=" ", strip=True)) for td in tds]
            pos = to_int(vals[0])
            code = to_int(vals[1])
            if pos is None or code is None:
                continue
            contract_yes = ("✓" in vals[14])
            rows_compiled.append({"pos": pos, "code": code, "contract": contract_yes})

    if rows_compiled:
        target_code = int(target_code)
        position_value = None
        own_contract: bool | None = None
        for rec in rows_compiled:
            if rec["code"] == target_code:
                position_value = rec["pos"]
                own_contract = bool(rec["contract"])
                break
        if position_value is None:
            return None, 0, None

        contracts_before = sum(
            1 for rec in rows_compiled if rec["pos"] < position_value and rec["contract"]
        )
        return int(position_value), int(contracts_before), own_contract

    # Fallback to generic table parsing
    rows = _parse_table(html)
    if not rows:
        return None, 0, None

    target_code = int(target_code)
    position_value = None
    own_contract: bool | None = None
    for idx, rec in enumerate(rows, start=1):
        code = rec.get("code")
        if code == target_code:
            position_value = rec.get("pos") or idx
            own_contract = bool(rec.get("contract"))
            break

    if position_value is None:
        return None, 0, None

    contracts_before = 0
    for idx, rec in enumerate(rows, start=1):
        ordinal = rec.get("pos") or idx
        if ordinal < position_value and bool(rec.get("contract")):
            contracts_before += 1

    return int(position_value), int(contracts_before), own_contract


if __name__ == "__main__":
    import sys
    code = 3863206
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        code = int(sys.argv[1])
    pos, cnt, flag = get_position_and_contracts_before_gpmu(code)
    print(
        f"Код: {code}\nПозиция: {pos}, заключили до него: {cnt}, договор у кода: {'Да' if flag else 'Нет'}"
    )

