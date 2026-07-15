#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 A 확장 — 열린재정 결산 기반 집행률과 도달률의 대조.

설계서 원안(H1: '집행률로 본 성과와 도달률로 본 성과는 다르다')의 직접 검증:
  A-1  결산(ExpendituresSettlement, 2022~2024) 세부사업 집행률 분포 — 전체 vs
       포용·서민금융 관련 사업(키워드 + 위양성 제외, run_contest_analysis 규칙 재사용)
  A-2  서민금융 고유 사업(금융위원회 소관 등)의 집행률 표
  A-3  '집행률 vs 도달률' 대조 — 같은 정책 영역이 공급 장부(집행률)로는 성공,
       도달 관점(모듈 B 도달률)으로는 사각으로 갈리는 것을 한 그림으로

입력: 2_수정데이터/openfiscal_settlement_execution_rate_2022_2024.csv
      2_수정데이터/openfiscal_expenditure_program_budget_policy_keywords_2024_2026.csv
      4_분석결과/09_eligibility_takeup.csv
출력: 16_execution_rate_related.csv, 16b_execution_rate_summary.csv,
      charts/execution_vs_takeup.*, charts/execution_rate_dist.*
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "2_수정데이터"
OUT = BASE / "4_분석결과"
CH_SVG = OUT / "charts"
CH_PNG = OUT / "charts_docx"

sys.path.insert(0, str(Path(__file__).parent))
from run_contest_analysis import classify_budget_program  # 위양성 제외 규칙 재사용

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False


def save_chart(fig, name: str):
    fig.savefig(CH_SVG / f"{name}.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / f"{name}.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  차트 저장: {name}")


def load_related_activities() -> set[tuple[str, str]]:
    """키워드 패널에서 위양성 제외 후 '관련 사업' (PGM_NM, ACTV_NM) 키 집합."""
    kw = pd.read_csv(SRC / "openfiscal_expenditure_program_budget_policy_keywords_2024_2026.csv",
                     dtype=str).fillna("")
    keep = kw[kw.apply(lambda r: classify_budget_program(r.to_dict()) is None, axis=1)]
    return set(zip(keep["PGM_NM"], keep["ACTV_NM"]))


def main():
    st = pd.read_csv(SRC / "openfiscal_settlement_execution_rate_2022_2024.csv")
    st = st[pd.to_numeric(st["budget_current_krw"], errors="coerce") > 0].copy()
    st["execution_rate"] = pd.to_numeric(st["execution_rate"], errors="coerce")
    st = st.dropna(subset=["execution_rate"])
    related_keys = load_related_activities()
    st["related"] = [
        (p, a) in related_keys for p, a in zip(st["PGM_NM"].fillna(""), st["ACTV_NM"].fillna(""))
    ]
    print(f"결산 세부사업: {len(st):,}행, 관련 사업 매칭: {st['related'].sum():,}행")

    # A-1 요약: 연도×(전체/관련) 가중 집행률(지출합/예산현액합)·중위·95%이상 비중
    rows = []
    for (y, rel), g in st.groupby(["FSCL_YY", "related"]):
        rows.append({
            "year": y, "group": "관련(포용·서민금융)" if rel else "전체(기타)",
            "n_programs": len(g),
            "weighted_exec_rate": round(g["expenditure_krw"].sum() / g["budget_current_krw"].sum(), 4),
            "median_exec_rate": round(g["execution_rate"].median(), 4),
            "share_ge_95pct": round((g["execution_rate"] >= 0.95).mean(), 4),
            "share_lt_80pct": round((g["execution_rate"] < 0.80).mean(), 4),
        })
    summary = pd.DataFrame(rows).sort_values(["year", "group"])
    summary.to_csv(OUT / "16b_execution_rate_summary.csv", index=False, encoding="utf-8-sig")
    print(summary.to_string(index=False))

    # A-2 관련 사업 상세 (2024)
    rel24 = st[(st["FSCL_YY"] == 2024) & st["related"]].copy()
    rel24["budget_억원"] = (rel24["budget_current_krw"] / 1e8).round(1)
    rel24 = rel24.sort_values("budget_억원", ascending=False)
    cols = ["OFFC_NM", "PGM_NM", "ACTV_NM", "budget_억원", "execution_rate"]
    rel24[cols].to_csv(OUT / "16_execution_rate_related.csv", index=False, encoding="utf-8-sig")
    print("\n관련 사업 집행률 상위(예산 기준 top10, 2024):")
    print(rel24[cols].head(10).to_string(index=False))

    # A-3 집행률 vs 도달률 대조 차트
    takeup = pd.read_csv(OUT / "09_eligibility_takeup.csv")
    tc = takeup[(takeup["proxy"].str.startswith("C안")) & takeup["takeup_flow_all_pct"].notna()]
    w24 = summary[(summary["year"] == 2024) & (summary["group"] == "관련(포용·서민금융)")]
    exec_pct = float(w24["weighted_exec_rate"].iloc[0]) * 100

    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    labels = ["관련 세부사업\n가중 집행률(2024 결산)"] + [
        f"{p}\n연간 도달률" for p in tc["product"]]
    vals = [exec_pct] + tc["takeup_flow_all_pct"].tolist()
    colors = ["#4C72B0"] + ["#C44E52"] * len(tc)
    bars = ax.bar(labels, vals, color=colors)
    for b, v in zip(bars, vals):
        ax.annotate(f"{v:.1f}%", (b.get_x() + b.get_width() / 2, v), ha="center",
                    va="bottom", fontsize=10, fontweight="bold")
    ax.set_ylabel("%")
    # 집행률(예산사업)과 도달률(서민금융 상품)은 같은 광의 정책군의 서로 다른
    # 부분집합에서 산출된 지표다 — '동일 사업 이중 측정'으로 읽히지 않게 제목에 명시.
    ax.set_title("같은 광의 정책군, 두 개의 렌즈 — 집행률(예산사업) vs 도달률(서민금융)")
    save_chart(fig, "execution_vs_takeup")

    # 집행률 분포 비교
    fig, ax = plt.subplots(figsize=(8, 4.2))
    s24 = st[st["FSCL_YY"] == 2024]
    bins = np.linspace(0, 1.1, 34)
    ax.hist(s24.loc[~s24["related"], "execution_rate"].clip(0, 1.1), bins=bins, density=True,
            alpha=0.55, label="전체(기타) 세부사업", color="#999999")
    ax.hist(s24.loc[s24["related"], "execution_rate"].clip(0, 1.1), bins=bins, density=True,
            alpha=0.65, label="관련(포용·서민금융) 사업", color="#4C72B0")
    ax.set_xlabel("집행률(지출액 ÷ 예산현액, 2024 결산)")
    ax.set_ylabel("밀도")
    ax.set_title("세부사업 집행률 분포 — 관련 사업은 집행 장부상 최상위권")
    ax.legend()
    save_chart(fig, "execution_rate_dist")
    print("모듈 A 확장 완료.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
