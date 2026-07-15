#!/usr/bin/env python3
"""Finance contest public-data downloader.

Usage:
  python3 data/finance_contest/scripts/download_public_data.py

The script reads project-root .env automatically. File downloads work without an
API key. OpenAPI datasets are skipped unless their service key is set. Daily
OpenAPI snapshots are not fetched more than once per local date.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ROOT.parents[1]
RAW = ROOT / "1_원본데이터"
PROCESSED = ROOT / "2_수정데이터"
RAW.mkdir(parents=True, exist_ok=True)
PROCESSED.mkdir(parents=True, exist_ok=True)


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv(PROJECT_ROOT / ".env")
SERVICE_KEY = os.environ.get("DATA_GO_KR_SERVICE_KEY", "").strip()
BOKJIRO_SERVICE_KEY = os.environ.get("BOKJIRO_WELFARE_SERVICE_KEY", SERVICE_KEY).strip()
LOCAL_GOV_SERVICE_KEY = os.environ.get("LOCAL_GOV_WELFARE_SERVICE_KEY", BOKJIRO_SERVICE_KEY).strip()
KINFA_RESULT_API_BASE = os.environ.get(
    "KINFA_RESULT_API_BASE",
    "https://apis.data.go.kr/1160100/service/GetKinfaResultInfoService",
).rstrip("/")
KINFA_PRODUCT_API_BASE = os.environ.get(
    "KINFA_PRODUCT_API_BASE",
    "https://apis.data.go.kr/1160100/service/GetSmallLoanFinanceInstituteInfoService",
).rstrip("/")
BOKJIRO_WELFARE_API_BASE = os.environ.get(
    "BOKJIRO_WELFARE_API_BASE",
    "https://apis.data.go.kr/B554287/NationalWelfareInformationsV001",
).rstrip("/")
LOCAL_GOV_WELFARE_API_BASE = os.environ.get(
    "LOCAL_GOV_WELFARE_API_BASE",
    "https://apis.data.go.kr/B554287/LocalGovernmentWelfareInformations",
).rstrip("/")

FILE_DATASETS = [
    {
        "name": "mohw_basic_livelihood_recipients_by_sido_20241231.csv",
        "url": "https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId=FILE_000000003628607&fileDetailSn=1&insertDataPrcus=N",
        "encoding": "cp949",
    },
    {
        "name": "ssis_welfare_monthly_recipients_by_sido_20241231.csv",
        "url": "https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId=FILE_000000003222838&fileDetailSn=1&insertDataPrcus=N",
        "encoding": "cp949",
    },
    {
        "name": "ssis_welfare_benefit_payments_by_sido_20241231.csv",
        "url": "https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId=FILE_000000003182134&fileDetailSn=1&insertDataPrcus=N",
        "encoding": "cp949",
    },
]


def save_bytes(url: str, out: Path) -> bytes:
    with urlopen(url, timeout=60) as r:
        payload = r.read()
    out.write_bytes(payload)
    print(f"saved {out} ({len(payload)} bytes)")
    return payload


def convert_to_utf8(raw_path: Path, encoding: str) -> None:
    processed_path = PROCESSED / f"{raw_path.stem}.utf8.csv"
    text = raw_path.read_bytes().decode(encoding)
    processed_path.write_text(text, encoding="utf-8", newline="")
    print(f"saved {processed_path}")


def fetch_file_datasets() -> None:
    for item in FILE_DATASETS:
        raw_path = RAW / item["name"]
        save_bytes(item["url"], raw_path)
        convert_to_utf8(raw_path, item["encoding"])


def daily_path(stem: str, suffix: str) -> Path:
    return RAW / f"{stem}_{date.today().isoformat()}{suffix}"


def fetch_openapi(
    label: str,
    url: str,
    params: dict[str, str | int],
    out_stem: str,
    service_key: str,
    suffix: str = ".xml",
) -> None:
    if not service_key:
        print(f"skipped {label}: service key is not set")
        return

    dated_out = daily_path(out_stem, suffix)
    latest_out = RAW / f"{out_stem}.latest{suffix}"
    if dated_out.exists():
        print(f"skipped {label}: already downloaded today ({dated_out.name})")
        if not latest_out.exists():
            shutil.copyfile(dated_out, latest_out)
        return

    query = {"pageNo": 1, "numOfRows": 1000, **params}
    # data.go.kr may issue either decoded or already-percent-encoded keys.
    # Keep percent escapes intact while still encoding ordinary unsafe chars.
    full_url = url + "?serviceKey=" + quote(service_key, safe="%") + "&" + urlencode(query)
    try:
        save_bytes(full_url, dated_out)
        shutil.copyfile(dated_out, latest_out)
    except HTTPError as exc:
        print(f"skipped {label}: HTTP {exc.code}")
    except URLError as exc:
        print(f"skipped {label}: {exc.reason}")


def normalize_items(items: object) -> list[dict]:
    if not items:
        return []
    if isinstance(items, dict):
        item = items.get("item", [])
    else:
        item = items
    if isinstance(item, list):
        return [row for row in item if isinstance(row, dict)]
    if isinstance(item, dict):
        return [item]
    return []


def write_items_csv(items: list[dict], dated_path: Path, latest_path: Path) -> None:
    if not items:
        return
    fields = sorted({key for row in items for key in row})
    for path in (dated_path, latest_path):
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(items)
    print(f"saved {latest_path} ({len(items)} rows)")


def fetch_paginated_openapi_json(
    label: str,
    url: str,
    params: dict[str, str | int],
    out_stem: str,
    service_key: str,
    num_rows: int = 1000,
) -> None:
    if not service_key:
        print(f"skipped {label}: service key is not set")
        return

    dated_out = daily_path(out_stem, ".json")
    latest_out = RAW / f"{out_stem}.latest.json"
    dated_csv = PROCESSED / f"{out_stem}_{date.today().isoformat()}.csv"
    latest_csv = PROCESSED / f"{out_stem}.latest.csv"
    if dated_out.exists():
        print(f"skipped {label}: already downloaded today ({dated_out.name})")
        if not latest_out.exists():
            shutil.copyfile(dated_out, latest_out)
        if not latest_csv.exists():
            payload = json.loads(dated_out.read_text(encoding="utf-8"))
            body = payload.get("response", {}).get("body", {})
            write_items_csv(normalize_items(body.get("items")), dated_csv, latest_csv)
        return

    all_items: list[dict] = []
    total_count = 0
    page_no = 1
    header: dict = {}
    while True:
        query = {"pageNo": page_no, "numOfRows": num_rows, "resultType": "json", **params}
        full_url = url + "?serviceKey=" + quote(service_key, safe="%") + "&" + urlencode(query)
        try:
            payload = json.loads(urlopen(full_url, timeout=60).read().decode("utf-8", errors="replace"))
        except HTTPError as exc:
            print(f"skipped {label}: HTTP {exc.code}")
            return
        except URLError as exc:
            print(f"skipped {label}: {exc.reason}")
            return

        response = payload.get("response", {}) if isinstance(payload, dict) else {}
        header = response.get("header", {})
        body = response.get("body", {})
        total_count = int(body.get("totalCount") or 0)
        all_items.extend(normalize_items(body.get("items")))

        if len(all_items) >= total_count or not total_count:
            break
        page_no += 1

    output = {
        "response": {
            "header": header,
            "body": {
                "numOfRows": num_rows,
                "pageNo": 1,
                "totalCount": total_count,
                "items": {"item": all_items},
            },
        }
    }
    dated_out.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copyfile(dated_out, latest_out)
    write_items_csv(all_items, dated_csv, latest_csv)
    print(f"saved {dated_out} ({len(all_items)} items)")


def main() -> None:
    fetch_file_datasets()

    # 금융위원회_서민금융지원실적정보, data.go.kr dataset 15094801.
    fetch_openapi(
        "fsc_kinfa_microcredit_result",
        f"{KINFA_RESULT_API_BASE}/getMicroCreditInfo",
        {"beginBasYm": "201501", "endBasYm": "202612", "resultType": "json"},
        "fsc_kinfa_microcredit_result_201501_202612",
        SERVICE_KEY,
        suffix=".json",
    )
    fetch_openapi(
        "fsc_kinfa_sunshine_loan_result",
        f"{KINFA_RESULT_API_BASE}/getSunshineLoanInfo",
        {"beginBasYm": "201501", "endBasYm": "202612", "resultType": "json"},
        "fsc_kinfa_sunshine_loan_result_201501_202612",
        SERVICE_KEY,
        suffix=".json",
    )
    fetch_paginated_openapi_json(
        "fsc_kinfa_ordinary_finance_products",
        f"{KINFA_PRODUCT_API_BASE}/getOrdinaryFinanceInfo",
        {},
        "fsc_kinfa_ordinary_finance_products",
        SERVICE_KEY,
    )

    # 복지로 중앙부처 복지서비스 목록. 공공데이터포털 문서상 최대 500건이고 현재 총 460건입니다.
    fetch_openapi(
        "bokjiro_national_welfare_list",
        f"{BOKJIRO_WELFARE_API_BASE}/NationalWelfarelistV001",
        {"callTp": "L", "numOfRows": 500, "srchKeyCode": "003"},
        "bokjiro_national_welfare_list",
        BOKJIRO_SERVICE_KEY,
    )

    # 복지로 지자체 복지서비스 목록. 현재 총 4600건이라 1일 1회 전체 목록 요청으로 저장합니다.
    fetch_openapi(
        "bokjiro_local_government_welfare_list",
        f"{LOCAL_GOV_WELFARE_API_BASE}/LcgvWelfarelist",
        {"numOfRows": 5000},
        "bokjiro_local_government_welfare_list",
        LOCAL_GOV_SERVICE_KEY,
    )


if __name__ == "__main__":
    main()
