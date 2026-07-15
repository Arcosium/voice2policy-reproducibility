#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 B 확장 — 햇살론15 도달률 산출 (공란 해소) 및 전 상품 도달률 순위.

■ 왜 비어 있었나
서금원 지원실적 OpenAPI(15094801)에는 근로자햇살론(08001)·햇살론유스(08002)만 있고
햇살론15 계열이 없다. 금융위 「정책서민금융 공급 실적」은 금액만 공표한다. 공공데이터
15105248 「햇살론15 소득구간별 지원현황」(연도별 건수·금액)은 폐기되었다.
→ 자격 가구가 가장 큰 상품(689만)의 도달률이 공란으로 남아 있었다.

■ 어디서 찾았나
**전국은행연합회 「은행 사회공헌활동 보고서」(연도별)**. 햇살론15는 은행권 전용 상품
(13~15개 은행 취급)이라 은행연합회 집계가 사실상 전수다.
  2022년 145,423건 / 2023년 138,621건 / 2024년 147,020건 / 2025년 170,383건

■ 교차검증 (독립 3경로)
  ① 은행연합회 2023년: 138,621건 / 13,086억
  ② 국정감사 자료(김남근 의원실, 서민금융진흥원 제출 「최근 5년간 햇살론 대출 공급액
     현황」): 2019년 3,807억(52,682건) → 2023년 13,086억(138,621건) — 건수·금액 일치
  ③ NABO 「포용적 금융 실현을 위한 정책서민금융 및 채무조정제도 분석」(2026.5,
     자료출처 서민금융진흥원): 2023년 13,086억 — 금액 일치
  ④ 자체 정합성: 2020년판의 누적(20만건/13,797억) − 2019년(52,682건/3,807억)
     = 147,318건 / 9,990억 → 2020년 단독치와 맞물림

■ 지표 정의 안전성
햇살론15는 1인 1건 원칙(기존 잔액 보유 시 추가 이용 불가)이라 건수 ≈ 인원이다.
따라서 다른 상품(건수 기반)과 도달률 정의가 깨지지 않는다.

입력: 2_수정데이터/hessalloan15_supply_2019_2025.utf8.csv
      4_분석결과/09b_eligibility_trend.csv, 19_microcredit_split_actual.csv,
      02_kinfa_supply_timeseries.csv
출력: 4_분석결과/22_takeup_all_products.csv
      charts/takeup_ranking.*
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "2_수정데이터"
OUT = BASE / "4_분석결과"
CH_SVG = OUT / "charts"
CH_PNG = OUT / "charts_docx"

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False


def supply_table() -> pd.DataFrame:
    """상품별 연도별 공급 건수 (전 출처 통합)."""
    h15 = pd.read_csv(SRC / "hessalloan15_supply_2019_2025.utf8.csv")
    h15 = h15[["연도", "공급건수", "정밀도"]].rename(columns={"공급건수": "공급_건"})
    h15["상품"] = "햇살론15"
    h15["출처"] = "전국은행연합회 은행 사회공헌활동 보고서"

    ts = pd.read_csv(OUT / "02_kinfa_supply_timeseries.csv")
    ts["연도"] = ts.year_month // 100
    api = (ts[ts["product"].isin(["근로자햇살론", "햇살론유스"])]
           .groupby(["연도", "product"], as_index=False).support_count.sum()
           .rename(columns={"product": "상품", "support_count": "공급_건"}))
    api["정밀도"] = "정확"
    api["출처"] = "서금원 지원실적 OpenAPI (15094801)"

    sp = pd.read_csv(OUT / "19_microcredit_split_actual.csv")
    miso = sp[["연도", "미소금융_실측_건"]].rename(columns={"미소금융_실측_건": "공급_건"})
    miso["상품"] = "미소금융"
    miso["정밀도"] = "정확"
    miso["출처"] = "공공데이터 15040887 (미소금융 지원현황)"
    small = sp[["연도", "소액생계비_파생_건"]].rename(columns={"소액생계비_파생_건": "공급_건"})
    small["상품"] = "소액생계비"
    small["정밀도"] = "파생(직접취급−미소금융, 금액으로 교차검증)"
    small["출처"] = "서금원 API − 공공데이터 15040887"
    small = small[small.연도 >= 2023]

    return pd.concat([h15, api, miso, small], ignore_index=True).dropna(subset=["공급_건"])


def main() -> None:
    sup = supply_table()
    elig = pd.read_csv(OUT / "09b_eligibility_trend.csv").set_index("year")

    rows = []
    for _, r in sup.iterrows():
        y, prod = int(r.연도), r.상품
        if y not in elig.index or prod not in elig.columns:
            continue
        base = float(elig.loc[y, prod])
        rows.append({
            "연도": y, "상품": prod, "공급_건": int(r.공급_건), "자격가구_C안": int(base),
            "도달률_pct": round(100 * r.공급_건 / base, 2),
            "미충족_자격가구": int(base - r.공급_건),
            "공급 출처": r.출처, "정밀도": r.정밀도,
        })
    d = pd.DataFrame(rows).sort_values(["연도", "도달률_pct"])
    d.to_csv(OUT / "22_takeup_all_products.csv", index=False, encoding="utf-8-sig")

    print("[B-H] 햇살론15 도달률 (공란 해소)")
    print(d[d.상품 == "햇살론15"][["연도", "공급_건", "자격가구_C안", "도달률_pct",
                                  "미충족_자격가구", "정밀도"]].to_string(index=False))

    print("\n[B-H2] 2024년 전 상품 도달률 순위")
    d24 = d[d.연도 == 2024].sort_values("도달률_pct")
    print(d24[["상품", "공급_건", "자격가구_C안", "도달률_pct", "미충족_자격가구"]]
          .to_string(index=False))
    print(f"\n  미충족 자격가구 총계(2024, 중복 가능): {d24.미충족_자격가구.sum():,}가구")

    # ── 차트: 도달률(막대) × 미충족 규모(점) ──────────────────────
    p = d24.sort_values("도달률_pct")
    fig, ax = plt.subplots(figsize=(9.6, 5.6))
    x = np.arange(len(p))
    bars = ax.bar(x, p.도달률_pct, width=0.5, color="#4C72B0", zorder=3, label="도달률 (좌축)")
    for i, v in zip(x, p.도달률_pct):
        ax.text(i, v + 0.35, f"{v:.1f}%", ha="center", fontsize=11, fontweight="bold",
                color="#2F4F7F")
    ax.set_xticks(x)
    ax.set_xticklabels(p.상품, fontsize=10.5)
    ax.set_ylabel("도달률 (%)", color="#2F4F7F")
    ax.set_ylim(0, 15)
    ax.grid(axis="y", alpha=0.25, zorder=0)

    ax2 = ax.twinx()
    ax2.plot(x, p.미충족_자격가구 / 1e4, "o--", color="#C44E52", lw=2, ms=9,
             zorder=5, label="미충족 자격가구 (우축)")
    for i, v in zip(x, p.미충족_자격가구):
        ax2.text(i, v / 1e4 + 22, f"{v/1e4:.0f}만", ha="center", fontsize=10,
                 color="#C44E52", fontweight="bold")
    ax2.set_ylabel("미충족 자격가구 (만 가구)", color="#C44E52")
    ax2.set_ylim(0, 820)

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=9.5)
    ax.set_title("자격 인구가 가장 큰 상품이 도달률도 가장 낮다 (2024)\n"
                 "햇살론15 — 도달률 2.1%, 미충족 자격가구 674만",
                 fontsize=12.5, pad=12)
    fig.tight_layout()
    fig.savefig(CH_SVG / "takeup_ranking.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "takeup_ranking.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("\n저장: 22_takeup_all_products.csv, 차트 takeup_ranking")


if __name__ == "__main__":
    main()
