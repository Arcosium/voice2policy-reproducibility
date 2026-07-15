#!/usr/bin/env python3
"""Download KOSIS tables used by the finance-contest dataset bundle.

The script reads KOSIS_API_KEY from the project-root .env file. Table axes are
parsed from saved KOSIS statHtmlContent metadata files so the OpenAPI calls can
be reproduced without hand-maintaining item codes.
"""
from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ROOT.parents[1]
RAW = ROOT / "1_원본데이터"
PROCESSED = ROOT / "2_수정데이터"
METADATA = ROOT / "3_메타데이터"
RAW.mkdir(parents=True, exist_ok=True)
PROCESSED.mkdir(parents=True, exist_ok=True)

KOSIS_PARAM_API = "https://kosis.kr/openapi/Param/statisticsParameterData.do"

TABLES = [
    {
        "org_id": "101",
        "tbl_id": "DT_1HDAAD01",
        "stem": "kosis_household_assets_debts_by_characteristics_DT_1HDAAD01_2017_2025",
        "metadata": "kosis_DT_1HDAAD01_stat_content.html",
        "splits": [("2017", "2025")],
    },
    {
        "org_id": "101",
        "tbl_id": "DT_1BZ0506",
        "stem": "kosis_projected_households_by_householder_age_size_sido_DT_1BZ0506_2000_2052",
        "metadata": "kosis_DT_1BZ0506_projected_households_by_household_size_sido_stat_content.html",
        "splits": [("2000", "2020"), ("2021", "2040"), ("2041", "2052")],
    },
    {
        "org_id": "117",
        "tbl_id": "DT_11714_N001",
        "stem": "kosis_basic_livelihood_recipients_total_sido_DT_11714_N001_2001_2024",
        "metadata": "kosis_DT_11714_N001_basic_livelihood_total_sido_stat_content.html",
        "splits": [("2001", "2024")],
    },
    {
        "org_id": "452",
        "tbl_id": "DT_452001_B002",
        "stem": "kosis_near_poverty_single_parent_recipients_by_qualification_sido_DT_452001_B002_2019_2024",
        "metadata": "kosis_DT_452001_B002_near_poverty_single_parent_sido_stat_content.html",
        "splits": [("2019", "2024")],
    },
]


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def parse_stat_info(metadata_file: str) -> dict:
    html = (METADATA / metadata_file).read_text(encoding="utf-8", errors="replace")
    match = re.search(r"var g_jsonStatInfo\s*=\s*'(.+?)';", html, re.S)
    if not match:
        raise RuntimeError(f"KOSIS stat metadata not found: {metadata_file}")
    return json.loads(match.group(1))


def build_params(table: dict, info: dict, start: str, end: str, api_key: str) -> dict[str, str]:
    period_info = info.get("periodInfo", {})
    period_type = "Y" if period_info.get("startY") or period_info.get("endY") else "M"
    items = [item["itmId"] for item in info.get("itemInfo", {}).get("itmList", [])]

    params = {
        "method": "getList",
        "apiKey": api_key,
        "orgId": table["org_id"],
        "tblId": table["tbl_id"],
        "format": "json",
        "jsonVD": "Y",
        "prdSe": period_type,
        "startPrdDe": start,
        "endPrdDe": end,
        "itmId": "+".join(items),
    }
    for idx, class_info in enumerate(info.get("classInfoList", []), start=1):
        codes = [item["itmId"] for item in class_info.get("itmList", [])]
        params[f"objL{idx}"] = "+".join(codes)
    return params


def fetch_rows(table: dict, info: dict, api_key: str) -> list[dict]:
    rows: list[dict] = []
    for start, end in table["splits"]:
        params = build_params(table, info, start, end, api_key)
        url = KOSIS_PARAM_API + "?" + urlencode(params, safe="+")
        data = urlopen(url, timeout=180).read().decode("utf-8", errors="replace")
        payload = json.loads(data)
        if isinstance(payload, dict) and payload.get("err"):
            raise RuntimeError(f"{table['tbl_id']} {start}-{end}: {payload}")
        if not isinstance(payload, list):
            raise RuntimeError(f"{table['tbl_id']} unexpected payload: {type(payload)}")
        rows.extend(payload)

        if len(table["splits"]) > 1:
            split_path = RAW / f"{table['stem']}_{start}_{end}.json"
            split_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return rows


def write_outputs(table: dict, rows: list[dict]) -> None:
    raw_path = RAW / f"{table['stem']}.json"
    csv_path = PROCESSED / f"{table['stem']}.csv"
    raw_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    preferred = ["PRD_DE", "PRD_SE", "TBL_ID", "TBL_NM", "ITM_ID", "ITM_NM", "DT", "UNIT_NM", "LST_CHN_DE"]
    fields = [key for key in preferred if any(key in row for row in rows)]
    fields += sorted({key for row in rows for key in row if key not in fields})
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"saved {csv_path} ({len(rows)} rows)")


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.environ.get("KOSIS_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("KOSIS_API_KEY is not set")

    for table in TABLES:
        info = parse_stat_info(table["metadata"])
        rows = fetch_rows(table, info, api_key)
        write_outputs(table, rows)


if __name__ == "__main__":
    main()
