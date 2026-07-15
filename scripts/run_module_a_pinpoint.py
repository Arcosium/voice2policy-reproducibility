#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 A 핀포인트 — 서민금융 '재원 세부사업'의 집행률 × 그 재원이 만든 상품의 도달률.

■ 왜 좁히는가
기존 §2-2 의 집행률 97.6% 는 관련 사업 521개(주거급여·장애인지원 등 예산사업 포함)
전체의 가중평균이고, 도달률은 기금·보증 구조의 서민금융 상품에서 나온다. 모집단이
달라 "같은 사업의 이중 측정"이 아니라는 비판이 성립한다. 이를 데이터로 해소하려면
비교 범위를 '같은 돈'으로 좁혀야 한다.

■ 핵심 바스켓 — 복권기금 '서민금융 활성화 지원'(단위사업 6346)
  세부사업 6346-328 '서민금융 활성화 지원'      → 근로자햇살론 (보증재원 출연)
  세부사업 6346-329 '청년·대학생 소액금융 지원' → 햇살론유스   (보증재원 출연)
  이 단위사업의 세부사업은 위 둘이 전부이고, 둘 다 본 연구가 도달률을 측정한 상품의
  재원이다. 즉 집행률과 도달률이 문자 그대로 '같은 돈'의 두 장부다.

  ※ 재원↔상품 대응은 정부 문서로 직접 확인했다. 「2024년도 복권기금사업 성과평가
     보고서」p.624 는 6346-328 의 성과지표를 "근로자햇살론 회수성과" 등으로 명시하고,
     p.629 는 6346-329 를 "햇살론유스" 사업으로 서술한다. (초기 분석에서 이 사업을
     미소금융·소액생계비 재원으로 잘못 매핑했으나 원문 확인으로 정정)

■ 미소금융·소액생계비는 이 바스켓에 없다 — 그리고 그것이 발견이다
  두 상품은 휴면예금(자활지원계정) 재원이라 세출예산·기금 세부사업에 항목이 없다.
  도달률이 가장 낮은 상품일수록(미소금융 4.0%, 소액생계비 6.8%) 세출 장부에서 아예
  보이지 않는다는 사실 자체가, 집행률로는 이 정책 영역을 관리할 수 없다는 §4-1 의
  발견을 재확인한다.

■ 미소금융/소액생계비 분리 — 가정 제거(실측 확보)
  서금원 실적 API(15094801)의 '미소금융' 계열은 2023.3 부터 소액생계비를 포함한
  직접취급 전체다. 종전에는 '순수 미소금융 = 2022년 수준 고정'으로 가정 분리했으나,
  공공데이터포털 15040887 「서민금융진흥원_미소금융 지원현황」에서 순수 미소금융
  연도별 실측치를 확보해 가정을 제거했다.
    검증: 2022년(소액생계비 도입 전) API 25,784건 − 미소금융 실측 25,776건 = 8건(0.03%)
          → 잔여가 0 에 수렴하므로 두 데이터가 동일 기준임이 확인된다.
    소액생계비(파생) = API 직접취급 전체 − 미소금융 실측

입력: 2_수정데이터/openfiscal_settlement_execution_rate_2022_2024.csv
      2_수정데이터/bokgwon_subactivity_settlement_2022_2025.utf8.csv  (복권위 공표 자료)
      1_원본데이터/kinfa_microcredit_annual_20241231.csv               (공공데이터 15040887)
      4_분석결과/02_kinfa_supply_timeseries.csv, 09b_eligibility_trend.csv
출력: 17_pinpoint_execution_takeup.csv, 17b_funding_product_map.csv,
      17c_execution_rate_discrimination.csv, 18_execution_takeup_index.csv,
      19_microcredit_split_actual.csv
      charts/pinpoint_execution_takeup.*, charts/execution_takeup_index.*
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "2_수정데이터"
RAW = BASE / "1_원본데이터"
OUT = BASE / "4_분석결과"
CH_SVG = OUT / "charts"
CH_PNG = OUT / "charts_docx"

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

CORE_PRODUCTS = ["근로자햇살론", "햇살론유스"]      # 핵심 바스켓이 재원인 상품
OFF_BUDGET = ["미소금융", "소액생계비"]              # 휴면예금 재원 — 세출 장부 밖


def core_execution() -> pd.DataFrame:
    """복권기금 세부사업(내역사업) 단위 집행 — 복권위원회 공표 자료."""
    d = pd.read_csv(SRC / "bokgwon_subactivity_settlement_2022_2025.utf8.csv")
    d["예산현액_억원"] = (d.예산현액_백만원 / 100).round(1)
    d["집행액_억원"] = (d.집행액_백만원 / 100).round(1)
    d["집행률_pct"] = (100 * d.집행액_백만원 / d.예산현액_백만원).round(2)
    return d


def microcredit_split() -> pd.DataFrame:
    """미소금융 실측 + 소액생계비 파생(= 직접취급 전체 − 미소금융). 가정 없음."""
    miso = pd.read_csv(RAW / "kinfa_microcredit_annual_20241231.csv", encoding="euc-kr")
    miso = miso.rename(columns={"년도": "연도", "건수(건)": "미소금융_실측_건",
                                "금액(억 원)": "미소금융_금액_억원"})[
        ["연도", "미소금융_실측_건", "미소금융_금액_억원"]]

    ts = pd.read_csv(OUT / "02_kinfa_supply_timeseries.csv")
    ts["연도"] = ts.year_month // 100
    direct = (ts[ts["product"] == "미소금융"].groupby("연도").support_count.sum()
              .rename("직접취급_전체_건").reset_index())

    d = direct.merge(miso, on="연도", how="left")
    d["소액생계비_파생_건"] = d.직접취급_전체_건 - d.미소금융_실측_건
    d["검증_잔여"] = np.where(d.연도 <= 2022, d.소액생계비_파생_건, np.nan)
    return d[(d.연도 >= 2019) & (d.연도 <= 2025)]


def annual_takeup(split: pd.DataFrame) -> pd.DataFrame:
    ts = pd.read_csv(OUT / "02_kinfa_supply_timeseries.csv")
    ts["연도"] = ts.year_month // 100
    supply = ts.pivot_table(index="연도", columns="product", values="support_count", aggfunc="sum")
    elig = pd.read_csv(OUT / "09b_eligibility_trend.csv").set_index("year")
    sp = split.set_index("연도")

    rows = []
    for y in range(2022, 2026):
        cnt = {
            "근로자햇살론": float(supply.loc[y].get("근로자햇살론", np.nan)),
            "햇살론유스": float(supply.loc[y].get("햇살론유스", np.nan)),
            "미소금융": float(sp.loc[y, "미소금융_실측_건"]) if y in sp.index else np.nan,
            "소액생계비": (float(sp.loc[y, "소액생계비_파생_건"])
                        if y in sp.index and y >= 2023 else np.nan),
        }
        for prod, c in cnt.items():
            if not np.isfinite(c):
                continue
            base = float(elig.loc[y, prod])
            rows.append({
                "연도": y, "상품": prod,
                "재원": ("복권기금 세부사업(핵심 바스켓)" if prod in CORE_PRODUCTS
                        else "휴면예금 — 세출 장부 밖"),
                "공급_건": int(c), "자격가구_C안": int(base),
                "도달률_pct": round(100 * c / base, 2),
            })
    return pd.DataFrame(rows)


def discrimination_table(st: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for y in sorted(st.FSCL_YY.unique()):
        r = st[st.FSCL_YY == y].execution_rate.astype(float)
        rows.append({
            "회계연도": int(y), "전체 세부사업 수": len(r),
            "집행률 ≥99.99% 비중": f"{100 * (r >= 0.9999).mean():.1f}%",
            "집행률 ≥95% 비중": f"{100 * (r >= 0.95).mean():.1f}%",
            "중위 집행률": f"{100 * r.median():.2f}%",
            "사분위범위(IQR)": f"{100 * (r.quantile(.75) - r.quantile(.25)):.2f}%p",
        })
    return pd.DataFrame(rows)


def main() -> None:
    for p in (OUT, CH_SVG, CH_PNG):
        p.mkdir(exist_ok=True)

    print("[A-P1] 핵심 바스켓 — 복권기금 세부사업 단위 집행 (복권위 공표)")
    ex = core_execution()
    print(ex[["회계연도", "세부사업", "대응상품", "예산현액_억원", "집행액_억원", "집행률_pct"]]
          .to_string(index=False))

    print("\n[A-P2] 미소금융/소액생계비 분리 — 실측(가정 제거)")
    split = microcredit_split()
    print(split.to_string(index=False))
    v22 = split.loc[split.연도 == 2022, "소액생계비_파생_건"].iloc[0]
    print(f"  ★ 검증: 2022년(소액생계비 도입 전) 잔여 = {int(v22)}건 → 0 에 수렴, 동일 기준 확인")

    print("\n[A-P3] 연도별 도달률")
    tk = annual_takeup(split)
    print(tk.pivot(index="연도", columns="상품", values="도달률_pct").to_string())

    st = pd.read_csv(SRC / "openfiscal_settlement_execution_rate_2022_2024.csv")
    print("\n[A-P4] 집행률 지표의 변별력 (전국 세부사업 전수)")
    disc = discrimination_table(st)
    print(disc.to_string(index=False))

    # ── 핀포인트 대조표: 세부사업 ↔ 상품 1:1 ──────────────────────
    pin = ex.merge(tk, left_on=["회계연도", "대응상품"], right_on=["연도", "상품"], how="left")
    pin = pin[["회계연도", "세부사업코드", "세부사업", "예산현액_억원", "집행률_pct",
               "대응상품", "공급_건", "자격가구_C안", "도달률_pct"]]
    pin["집행률_도달률_격차_pp"] = (pin.집행률_pct - pin.도달률_pct).round(2)
    pin.to_csv(OUT / "17_pinpoint_execution_takeup.csv", index=False, encoding="utf-8-sig")
    print("\n[A-P5] 핀포인트 1:1 대조표")
    print(pin[pin.회계연도 <= 2024].to_string(index=False))

    ex.to_csv(OUT / "17b_funding_product_map.csv", index=False, encoding="utf-8-sig")
    disc.to_csv(OUT / "17c_execution_rate_discrimination.csv", index=False, encoding="utf-8-sig")
    split.to_csv(OUT / "19_microcredit_split_actual.csv", index=False, encoding="utf-8-sig")

    # ── 지수 (2022 = 100) ─────────────────────────────────────────
    idx_rows = []
    for prod in CORE_PRODUCTS + OFF_BUDGET:
        g = tk[tk.상품 == prod].set_index("연도")["도달률_pct"]
        if 2022 not in g.index:
            continue
        for y, v in g.items():
            idx_rows.append({"연도": int(y), "지표": f"도달률 — {prod}", "값": v,
                             "지수_2022=100": round(100 * v / g.loc[2022], 1)})
    eb = (ex[ex.회계연도 <= 2024].groupby("회계연도")
          .apply(lambda d: 100 * d.집행액_백만원.sum() / d.예산현액_백만원.sum(),
                 include_groups=False))
    for y, v in eb.items():
        idx_rows.append({"연도": int(y), "지표": "집행률 — 복권기금 재원 세부사업(2개)",
                         "값": round(v, 2), "지수_2022=100": round(100 * v / eb.loc[2022], 1)})
    idx = pd.DataFrame(idx_rows).sort_values(["지표", "연도"])
    idx.to_csv(OUT / "18_execution_takeup_index.csv", index=False, encoding="utf-8-sig")
    print(f"\n  집행률 바스켓 3년 표준편차: {eb.std():.4f}%p")

    # ── 차트 1: 핀포인트 (세부사업 ↔ 상품 1:1) ────────────────────
    p24 = pin[pin.회계연도 == 2024].copy()
    fig, ax = plt.subplots(figsize=(9.6, 5.6))
    x = np.arange(len(p24))
    ax.bar(x - 0.19, p24.집행률_pct, width=0.36, color="#C44E52", zorder=3,
           label="재원 세부사업의 집행률 (복권기금 결산)")
    ax.bar(x + 0.19, p24.도달률_pct, width=0.36, color="#4C72B0", zorder=3,
           label="그 재원이 만든 상품의 도달률 (모듈 B)")
    for i, r in enumerate(p24.itertuples()):
        ax.text(i - 0.19, r.집행률_pct + 1.8, f"{r.집행률_pct:.1f}%", ha="center",
                fontsize=11, fontweight="bold", color="#C44E52")
        ax.text(i + 0.19, r.도달률_pct + 1.8, f"{r.도달률_pct:.1f}%", ha="center",
                fontsize=11, fontweight="bold", color="#4C72B0")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{r.세부사업}\n({r.예산현액_억원:,.1f}억)  →  {r.대응상품}"
                        for r in p24.itertuples()], fontsize=9.5)
    ax.set_ylim(0, 118)
    ax.set_ylabel("%")
    ax.set_title("[핀포인트] 같은 돈, 두 개의 장부 — 복권기금 재원 세부사업 (2024)\n"
                 "집행 장부는 만점, 도달 장부는 한 자릿수", fontsize=12.5, pad=12)
    ax.legend(loc="upper center", fontsize=9.5, framealpha=0.95, ncol=2)
    ax.grid(axis="y", alpha=0.25, zorder=0)
    fig.tight_layout()
    fig.savefig(CH_SVG / "pinpoint_execution_takeup.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "pinpoint_execution_takeup.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # ── 차트 2: 지수 추이 ─────────────────────────────────────────
    fig, ax = plt.subplots(figsize=(9.4, 5.4))
    piv = idx.pivot(index="연도", columns="지표", values="지수_2022=100")
    for col in piv.columns:
        is_exec = col.startswith("집행률")
        s = piv[col].dropna()
        ax.plot(s.index, s.values, marker="o", lw=3.2 if is_exec else 1.9,
                color="#C44E52" if is_exec else None, ls="--" if is_exec else "-",
                label=col, zorder=5 if is_exec else 3)
    ax.axhline(100, color="#999", lw=0.8, zorder=1)
    ax.set_xticks(sorted(piv.index))
    ax.set_ylabel("지수 (2022 = 100)")
    ax.set_title("집행률 지수는 완전히 평탄, 도달률 지수는 상품별로 갈린다\n"
                 "— 분산이 0인 지표는 성과를 변별하지 못한다", fontsize=12.5, pad=12)
    ax.annotate("집행률: 결산 공표 기준(2024년까지)\n미소금융: 실측 공표 2024년까지",
                xy=(2024, 100), xytext=(2023.35, 86), fontsize=8.5, color="#666",
                arrowprops=dict(arrowstyle="-", color="#999", lw=0.8, alpha=0.6))
    ax.legend(fontsize=8.5, loc="lower left")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(CH_SVG / "execution_takeup_index.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "execution_takeup_index.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    print("\n저장: 17, 17b, 17c, 18, 19 + 차트 2종")


if __name__ == "__main__":
    main()
