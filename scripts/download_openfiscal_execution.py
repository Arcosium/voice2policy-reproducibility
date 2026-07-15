#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""열린재정 세부사업 '집행·결산' 다운로더 + 집행률 산출.

확인된 SERVICE (2026-07-12, 상세화면 Acol AJAX 역공학으로 요청주소 확보):
    ExpenditureBudgetInit      편성: 세부사업(ACTV_NM) 단위, FSCL_YY 필수
    ExpendituresSettlement     결산: 세부사업 단위(2007~2024). 예산현액(ANEXP_BDG_CAMT),
                               지출액(EP_AMT), 불용액(DUSEAMT) 포함 → 연간 집행률 산출
    VWFOEM                     월별 지출집행상황: 단위사업 단위(2015~진행연도),
                               FSCL_YY + OFFC_CD 필수. 예산현액·월지출(EP_AMT)·
                               누적지출(THISM_AGGR_EP_AMT) → 연중 집행 진도율 산출

출력:
    1_원본데이터/openfiscal_expenditure_budget_init_full_{year}.json
    1_원본데이터/openfiscal_expenditure_settlement_full_{year}.json
    1_원본데이터/openfiscal_expenditure_execution_monthly_{year}.json
    2_수정데이터/openfiscal_settlement_execution_rate_{first}_{last}.csv   (결산 집행률, 세부사업)
    2_수정데이터/openfiscal_monthly_execution_progress_{first}_{last}.csv  (월별 누적 집행 진도, 단위사업)
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

# API가 일부 금액을 '180527*******' 식으로 마스킹해 JSON이 깨지는 사례 방어:
# 따옴표 없는 숫자+별표 토큰을 null 로 치환한다.
MASKED_NUM = re.compile(r":\s*(\d*\*+[\d*]*)\s*([,}\]])")

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parents[1]
RAW = BASE / "1_원본데이터"
DEST = BASE / "2_수정데이터"
RAW.mkdir(parents=True, exist_ok=True)
DEST.mkdir(parents=True, exist_ok=True)


def load_env(p: Path):
    for line in p.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


load_env(ROOT / ".env")

KEY = os.environ["OPENFISCAL_API_KEY"]
API_HOST = "https://openapi.openfiscaldata.go.kr"

BUDGET_SERVICE = "ExpenditureBudgetInit"
SETTLE_SERVICE = "ExpendituresSettlement"
EXEC_SERVICE = "VWFOEM"

BUDGET_YEARS = [2024, 2025, 2026]
SETTLE_YEARS = [2022, 2023, 2024]
EXEC_YEARS = [2024, 2025, 2026]


def fetch_all(service: str, params: dict, page_size: int = 1000) -> list[dict]:
    all_rows: list[dict] = []
    page = 1
    while True:
        qs = {"Key": KEY, "Type": "json", "pIndex": page, "pSize": page_size}
        qs.update(params)
        url = f"{API_HOST}/{service}?{urllib.parse.urlencode(qs)}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read().decode("utf-8")
        payload = json.loads(body)
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError:
                payload = json.loads(MASKED_NUM.sub(r":null\2", payload))
        node = payload.get(service)
        if not node:
            code = payload.get("RESULT", {}).get("CODE")
            if code in ("INFO-200",):  # 데이터 없음
                return all_rows
            raise RuntimeError(f"{service} {params} 응답 오류: {payload.get('RESULT')}")
        total = node[0]["head"][0]["list_total_count"]
        rows = node[1].get("row", [])
        all_rows.extend(rows)
        if len(all_rows) >= total or not rows:
            break
        page += 1
    return all_rows


def to_f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def main():
    print("[1/4] 편성 (ExpenditureBudgetInit)")
    for y in BUDGET_YEARS:
        out = RAW / f"openfiscal_expenditure_budget_init_full_{y}.json"
        if out.exists():
            print(f"  {out.name}: 존재 — 건너뜀")
            continue
        rows = fetch_all(BUDGET_SERVICE, {"FSCL_YY": y})
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {out.name}: {len(rows):,}행")

    print("[2/4] 결산 (ExpendituresSettlement)")
    offc_codes: dict[str, str] = {}
    for y in SETTLE_YEARS:
        out = RAW / f"openfiscal_expenditure_settlement_full_{y}.json"
        if out.exists():
            rows = json.loads(out.read_text(encoding="utf-8"))
            print(f"  {out.name}: 존재 ({len(rows):,}행)")
        else:
            rows = fetch_all(SETTLE_SERVICE, {"FSCL_YY": y})
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  {out.name}: {len(rows):,}행")
        for r in rows:
            if r.get("OFFC_CD"):
                offc_codes[r["OFFC_CD"]] = r.get("OFFC_NM") or ""
    print(f"  소관 코드 {len(offc_codes)}개 수확")

    print("[3/4] 월별 집행 (VWFOEM, 소관 루프)")
    for y in EXEC_YEARS:
        out = RAW / f"openfiscal_expenditure_execution_monthly_{y}.json"
        if out.exists():
            print(f"  {out.name}: 존재 — 건너뜀")
            continue
        rows_y: list[dict] = []
        for cd in sorted(offc_codes):
            try:
                rows_y.extend(fetch_all(EXEC_SERVICE, {"FSCL_YY": y, "OFFC_CD": cd}))
            except RuntimeError as e:
                print(f"    {y}/{cd} 실패: {e}")
        out.write_text(json.dumps(rows_y, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {out.name}: {len(rows_y):,}행")

    print("[4/4] 집행률 CSV 산출")
    # (a) 결산 기반 연간 집행률 — 세부사업 단위
    out = DEST / f"openfiscal_settlement_execution_rate_{SETTLE_YEARS[0]}_{SETTLE_YEARS[-1]}.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["FSCL_YY", "OFFC_NM", "FSCL_NM", "FLD_NM", "SECT_NM", "PGM_NM", "ACTV_NM",
                    "budget_current_krw", "expenditure_krw", "carryover_krw", "unused_krw",
                    "execution_rate"])
        n = 0
        for y in SETTLE_YEARS:
            p = RAW / f"openfiscal_expenditure_settlement_full_{y}.json"
            if not p.exists():
                continue
            for r in json.loads(p.read_text(encoding="utf-8")):
                bdg = to_f(r.get("ANEXP_BDG_CAMT"))
                ep = to_f(r.get("EP_AMT"))
                rate = round(ep / bdg, 4) if bdg > 0 else ""
                w.writerow([r.get("FSCL_YY"), r.get("OFFC_NM"), r.get("FSCL_NM"),
                            r.get("FLD_NM"), r.get("SECT_NM"), r.get("PGM_NM"), r.get("ACTV_NM"),
                            r.get("ANEXP_BDG_CAMT"), r.get("EP_AMT"),
                            r.get("NEXT_YY_BFWAMT"), r.get("DUSEAMT"), rate])
                n += 1
    print(f"  {out.name}: {n:,}행")

    # (b) 월별 누적 집행 진도 — 단위사업 단위
    out = DEST / f"openfiscal_monthly_execution_progress_{EXEC_YEARS[0]}_{EXEC_YEARS[-1]}.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["FSCL_YY", "EXE_M", "OFFC_NM", "FSCL_NM", "FLD_NM", "SECT_NM", "PGM_NM",
                    "ACTV_NM", "budget_current_krw", "month_expenditure_krw",
                    "cum_expenditure_krw", "cum_execution_rate"])
        n = 0
        for y in EXEC_YEARS:
            p = RAW / f"openfiscal_expenditure_execution_monthly_{y}.json"
            if not p.exists():
                continue
            for r in json.loads(p.read_text(encoding="utf-8")):
                bdg = to_f(r.get("ANEXP_BDG_CAMT"))
                cum = to_f(r.get("THISM_AGGR_EP_AMT"))
                rate = round(cum / bdg, 4) if bdg > 0 else ""
                w.writerow([r.get("FSCL_YY"), r.get("EXE_M"), r.get("OFFC_NM"), r.get("FSCL_NM"),
                            r.get("FLD_NM"), r.get("SECT_NM"), r.get("PGM_NM"), r.get("ACTV_NM"),
                            r.get("ANEXP_BDG_CAMT"), r.get("EP_AMT"),
                            r.get("THISM_AGGR_EP_AMT"), rate])
                n += 1
    print(f"  {out.name}: {n:,}행")
    print("완료.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
