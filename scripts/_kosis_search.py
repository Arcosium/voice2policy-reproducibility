import json
import sys
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parents[1]
ENV = BASE.parents[1] / ".env"
key = ""
for line in ENV.read_text(encoding="utf-8", errors="replace").splitlines():
    if line.startswith("KOSIS_API_KEY="):
        key = line.split("=", 1)[1].strip()

url = "https://kosis.kr/openapi/statisticsList.do"
for term in ["종사상지위별 취업자", "시도별 자영업자", "취업자 종사상지위"]:
    r = requests.get(url, params={
        "method": "getList", "apiKey": key, "vwCd": "MT_ZTITLE",
        "parentListId": "", "format": "json", "jsonVD": "Y", "searchNm": term,
    }, timeout=60)
    try:
        d = r.json()
    except Exception:
        print(f"[{term}] 파싱 실패: {r.text[:150]}")
        continue
    if isinstance(d, dict) and d.get("err"):
        print(f"[{term}] {d.get('errMsg')}")
        continue
    print(f"\n[{term}] {len(d)}건")
    for row in d[:12]:
        print(f"   org={row.get('ORG_ID')} tbl={row.get('TBL_ID')}  {row.get('TBL_NM')}")
