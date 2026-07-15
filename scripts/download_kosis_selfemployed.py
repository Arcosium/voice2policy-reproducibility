#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KOSIS 지역별고용조사 — 시군구/종사상지위별 취업자 → 시도별 자영업자 비율.

용도: 모형 기반 수요지수(§6-1 개편). 로짓/XGBoost 가 식별한 고위험군(자영업·중장년)의
지역별 밀도를 CGI 수요지수에 편입하려면 시도 × 종사상지위 분포가 필요하다.
KOSIS 에는 시도 단위 종사상지위 표가 없고 **시군구 단위(DT_1ES3A07S)만** 있으므로,
시군구를 시도로 집계해 만든다.

출력: 1_원본데이터/kosis_selfemployed_by_sigungu_DT_1ES3A07S.json
      2_수정데이터/kosis_selfemployed_by_sido.utf8.csv
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import requests

BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "1_원본데이터"
SRC = BASE / "2_수정데이터"
ENV = BASE.parents[1] / ".env"

ORG, TBL = "101", "DT_1ES3A07S"

# ★ 이름이 아니라 KOSIS 지역코드 앞 2자리로 매핑한다.
#   시군구명에는 시도 접두가 없고('가평군', '고양시'), 게다가 '광주시'(경기도)와
#   '광주 광산구'(광주광역시)가 함께 존재한다. 이름 접두 매칭은 §3-2 표 4-1의 7번과
#   똑같은 오매핑을 일으키므로 절대 쓰지 않는다.
SIDO_BY_CODE = {
    "11": "서울특별시", "21": "부산광역시", "22": "대구광역시", "23": "인천광역시",
    "24": "광주광역시", "25": "대전광역시", "26": "울산광역시", "29": "세종특별자치시",
    "31": "경기도", "32": "강원특별자치도", "33": "충청북도", "34": "충청남도",
    "35": "전북특별자치도", "36": "전라남도", "37": "경상북도", "38": "경상남도",
    "39": "제주특별자치도",
}


def key() -> str:
    for line in ENV.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("KOSIS_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("KOSIS_API_KEY 없음")


def to_sido(code: str) -> str | None:
    """KOSIS 지역코드 → 시도 법정명. 매핑에 없는 코드는 조용히 넘기지 않고 None."""
    return SIDO_BY_CODE.get(str(code).strip()[:2])


def main() -> None:
    url = "https://kosis.kr/openapi/Param/statisticsParameterData.do"
    r = requests.get(url, params={
        "method": "getList", "apiKey": key(), "itmId": "ALL", "objL1": "ALL",
        "objL2": "ALL", "format": "json", "jsonVD": "Y", "prdSe": "H",
        "startPrdDe": "2024", "endPrdDe": "2025", "orgId": ORG, "tblId": TBL,
    }, timeout=120)
    data = r.json()
    if isinstance(data, dict) and data.get("err"):
        raise SystemExit(f"KOSIS 오류: {data.get('errMsg')}")
    (RAW / f"kosis_selfemployed_by_sigungu_{TBL}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  원본 {len(data)}행 저장 ({data[0].get('TBL_NM')})")

    d = pd.DataFrame(data)
    print("  종사상지위 축(ITM 또는 C2):", sorted(d.ITM_NM.unique())[:10])
    print("  C2 값:", sorted(d.C2_NM.dropna().unique())[:10] if "C2_NM" in d else "—")

    latest = sorted(d.PRD_DE.unique())[-1]
    d = d[d.PRD_DE == latest].copy()
    d["시도"] = d.C1.map(to_sido)
    unmapped = d[d.시도.isna()].C1_NM.unique()
    if len(unmapped):
        print(f"  ※ 매핑 탈락(집계행 등): {list(unmapped)[:6]}")
    d = d.dropna(subset=["시도"])
    d["값"] = pd.to_numeric(d.DT, errors="coerce")

    # 종사상지위 축: '비임금근로자' = 자영업자 + 무급가족종사자
    piv = d.pivot_table(index="시도", columns="C2_NM", values="값", aggfunc="sum")
    print(f"  종사상지위 축: {list(piv.columns)}")
    nonwage = piv["비임금근로자"]
    total = piv["계"]
    out = pd.DataFrame({
        "region_sido": nonwage.index,
        "비임금근로자_천명": nonwage.values.round(1),   # 자영업자 + 무급가족종사자
        "취업자_천명": total.values.round(1),
        "비임금근로자_비율": (nonwage / total).values.round(4),
        "기준시점": latest,
        "출처": "KOSIS 지역별고용조사 DT_1ES3A07S (시군구/종사상지위별 취업자) — 시도 집계",
    }).sort_values("비임금근로자_비율", ascending=False)
    out.to_csv(SRC / "kosis_selfemployed_by_sido.utf8.csv", index=False, encoding="utf-8-sig")

    # 항등식 검증: 시도 합계 = 전국 취업자
    print(f"\n  ★ 항등식 검증: 시도 합계 취업자 {total.sum():,.1f}천명 "
          f"(전국 공표 약 28,900천명대와 대조)")
    print(f"\n  시도별 비임금근로자(자영업자+무급가족) 비율 ({latest}):")
    print(out[["region_sido", "비임금근로자_천명", "취업자_천명", "비임금근로자_비율"]]
          .to_string(index=False))


if __name__ == "__main__":
    main()
