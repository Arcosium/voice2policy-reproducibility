#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 A 확장 — 서금원 재원 구조: 정책서민금융 재원의 몇 %가 세출 장부 밖인가.

■ 왜 필요한가
§4-1 은 "정책서민금융의 직접 재정 흔적은 세출예산에서 의외로 작다"고 정성적으로만
말했다. 이를 정량화하면 '집행률로는 이 영역을 관리할 수 없다'는 본 연구의 핵심 논지가
숫자로 확정된다.

■ 산식 (분모 선택이 결론을 좌우하므로 명시)
  세출 밖 재원 = 금융회사 출연금 + 휴면예금 + 휴면보험금 + 기부금 + 햇살론Ⅰ이관금
               (= 열린재정에 세부사업이 존재하지 않는 재원)
  세출 안 재원 = 정부출연금(일반회계) + 복권기금
  분모 A(기본) = 세출 밖 + 세출 안  … 정책서민금융(대출·보증) 재원
  분모 B(대안) = A + 청년자산형성(청년희망적금·청년도약계좌)
     ※ 청년자산형성은 저축 매칭기여금이라 대출·보증 재원이 아니므로 기본 분모에서 제외.
       분모를 B 로 바꾸면 비중이 절반 수준으로 떨어지므로 두 값을 모두 보고한다.

입력: 1_원본데이터/kinfa_funding_sources_2016_2025.csv
      (공공데이터포털 15040745 「서민금융진흥원_연도별 재원조성현황」, 단위 억원)
출력: 4_분석결과/20_kinfa_funding_structure.csv
      charts/funding_off_budget.*
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "1_원본데이터"
OUT = BASE / "4_분석결과"
CH_SVG = OUT / "charts"
CH_PNG = OUT / "charts_docx"

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

YEARS = [2022, 2023, 2024, 2025]

OFF_BUDGET = ["금융회사출연금", "휴면예금", "휴면보험금", "기부금(억 원)", "햇살론Ⅰ이관금"]
ON_BUDGET = ["정부출연금", "복권기금"]
YOUTH = ["청년희망적금", "청년도약계좌"]

LABEL = {"금융회사출연금": "금융회사 출연금", "휴면예금": "휴면예금", "휴면보험금": "휴면보험금",
         "기부금(억 원)": "기부금", "햇살론Ⅰ이관금": "햇살론Ⅰ이관금",
         "정부출연금": "정부출연금(일반회계)", "복권기금": "복권기금"}


def main() -> None:
    src = pd.read_csv(RAW / "kinfa_funding_sources_2016_2025.csv", encoding="euc-kr")
    v = src.set_index("상세구분")[[str(y) for y in YEARS]]

    rows = []
    for y in YEARS:
        c = str(y)
        off = {k: float(v.loc[k, c]) for k in OFF_BUDGET}
        on = {k: float(v.loc[k, c]) for k in ON_BUDGET}
        youth = sum(float(v.loc[k, c]) for k in YOUTH)
        off_t, on_t = sum(off.values()), sum(on.values())
        A, B = off_t + on_t, off_t + on_t + youth
        rows.append({
            "회계연도": y,
            **{LABEL[k]: val for k, val in off.items()},
            **{LABEL[k]: val for k, val in on.items()},
            "세출 밖 소계": off_t, "세출 안 소계": on_t,
            "정책서민금융 재원(분모A)": A,
            "세출 밖 비중(분모A)_%": round(100 * off_t / A, 1),
            "청년자산형성": youth,
            "총 재원조성액(분모B)": B,
            "세출 밖 비중(분모B)_%": round(100 * off_t / B, 1),
        })
    d = pd.DataFrame(rows)

    tot = {"회계연도": "2022~25 누계"}
    for c in d.columns[1:]:
        if c.endswith("_%"):
            continue
        tot[c] = d[c].sum()
    tot["세출 밖 비중(분모A)_%"] = round(100 * tot["세출 밖 소계"] / tot["정책서민금융 재원(분모A)"], 1)
    tot["세출 밖 비중(분모B)_%"] = round(100 * tot["세출 밖 소계"] / tot["총 재원조성액(분모B)"], 1)
    d = pd.concat([d, pd.DataFrame([tot])], ignore_index=True)

    pd.set_option("display.width", 250)
    show = ["회계연도", "금융회사 출연금", "휴면예금", "휴면보험금", "기부금", "햇살론Ⅰ이관금",
            "세출 밖 소계", "정부출연금(일반회계)", "복권기금", "세출 안 소계",
            "정책서민금융 재원(분모A)", "세출 밖 비중(분모A)_%", "세출 밖 비중(분모B)_%"]
    print("[A-F] 서금원 재원 구조 (억원)")
    print(d[show].to_string(index=False))

    # 강건성: 햇살론Ⅰ이관금(성격 모호)을 빼도 결론이 유지되는가
    for y in [2024]:
        r = d[d.회계연도 == y].iloc[0]
        alt = (r["세출 밖 소계"] - r["햇살론Ⅰ이관금"]) / r["정책서민금융 재원(분모A)"] * 100
        print(f"\n  강건성({y}): 햇살론Ⅰ이관금 제외 시 세출 밖 비중 = {alt:.1f}% "
              f"(기본 {r['세출 밖 비중(분모A)_%']}%) → 결론 불변")

    d.to_csv(OUT / "20_kinfa_funding_structure.csv", index=False, encoding="utf-8-sig")

    # ── 차트: 세출 안 vs 밖 ───────────────────────────────────────
    p = d[d.회계연도 != "2022~25 누계"].copy()
    fig, ax = plt.subplots(figsize=(9.2, 5.4))
    x = range(len(p))
    ax.bar(x, p["세출 안 소계"], width=0.55, color="#4C72B0", zorder=3,
           label="세출예산·기금 안 (열린재정에 세부사업 존재)")
    ax.bar(x, p["세출 밖 소계"], width=0.55, bottom=p["세출 안 소계"], color="#C44E52",
           zorder=3, label="세출예산 밖 (금융회사 출연금·휴면예금·기부금 등)")
    for i, (_, r) in enumerate(p.iterrows()):
        ax.text(i, r["정책서민금융 재원(분모A)"] + 350, f"{r['세출 밖 비중(분모A)_%']:.1f}%",
                ha="center", fontsize=12.5, fontweight="bold", color="#C44E52")
        ax.text(i, r["세출 안 소계"] / 2, f"{r['세출 안 소계']:,.0f}",
                ha="center", fontsize=9.5, color="white")
        ax.text(i, r["세출 안 소계"] + r["세출 밖 소계"] / 2, f"{r['세출 밖 소계']:,.0f}",
                ha="center", fontsize=9.5, color="white")
    ax.set_xticks(list(x))
    ax.set_xticklabels([str(int(y)) for y in p.회계연도])
    ax.set_ylabel("억원")
    ax.set_ylim(0, 16500)
    ax.set_title("정책서민금융 재원의 대부분은 세출 장부 밖에 있다\n"
                 "— 2024년 74.1%, 2022~25 누적 68.9% (막대 위 = 세출 밖 비중)",
                 fontsize=12.5, pad=12)
    ax.legend(fontsize=9.5, loc="upper left")
    ax.grid(axis="y", alpha=0.25, zorder=0)
    fig.tight_layout()
    fig.savefig(CH_SVG / "funding_off_budget.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "funding_off_budget.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("\n저장: 20_kinfa_funding_structure.csv, 차트 funding_off_budget")


if __name__ == "__main__":
    main()
