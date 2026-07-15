#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 D — 전달체계 정책 단절점의 개입 시계열(ITS) 분석.

설계서 4장 모듈 D 구현:
  D-2 (계량④): 서금원 월별 공급 시계열(2015.1~2026.6)에 두 개의 정책 단절점을
      두고 분절회귀(segmented regression) ITS를 추정한다.
        · 2023.3  소액생계비대출 도입 (전달체계에 초저신용 접점 신설)
        · 2025.2  소액생계비 공급 확대(1천억→2천억) 및 정책서민금융 11.8조 계획
      모형: Y_t = β0 + β1·t + β2·D1 + β3·(t-t1)·D1 + β4·D2 + β5·(t-t2)·D2
             + 월 더미(계절성) + ε_t,  Newey-West HAC 표준오차(lag 12).
  D-1 (시차 DiD): 통합지원센터 50곳 개소연월은 보도자료 전수 수집으로 자체 구축
      완료(2_수정데이터/kinfa_center_opening_dates.utf8.csv — 처치 시점 확보).
      결과변수(지역별 이용실적)가 정보공개청구 회신 대기 중이라 본 스크립트에서는
      기술적 연관(접근성-CGI 상관)만 보고하고, DiD 는 자료 도착 후 수행한다.

출력: 15_its_results.csv, charts/its_supply_break.*
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "4_분석결과"
CH_SVG = OUT / "charts"
CH_PNG = OUT / "charts_docx"

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

BREAK1 = 202303  # 소액생계비대출 도입
BREAK2 = 202502  # 공급 확대


def prep_series(product: str) -> pd.DataFrame:
    ts = pd.read_csv(OUT / "02_kinfa_supply_timeseries.csv")
    s = ts[ts["product"] == product].copy().sort_values("year_month")
    s["date"] = pd.to_datetime(s["year_month"].astype(str), format="%Y%m")
    s = s.reset_index(drop=True)
    s["t"] = np.arange(len(s))
    s["month"] = s["date"].dt.month
    for i, brk in enumerate([BREAK1, BREAK2], start=1):
        d = (s["year_month"] >= brk).astype(int)
        s[f"D{i}"] = d
        t_at = s.loc[s["year_month"] >= brk, "t"].min()
        s[f"tD{i}"] = (s["t"] - t_at).clip(lower=0) * d
    return s


def fit_its(s: pd.DataFrame, yvar: str):
    import statsmodels.formula.api as smf

    f = f"{yvar} ~ t + D1 + tD1 + D2 + tD2 + C(month)"
    m = smf.ols(f, data=s).fit(cov_type="HAC", cov_kwds={"maxlags": 12})
    return m


def main():
    rows = []
    fig, axes = plt.subplots(2, 1, figsize=(10, 7.5), sharex=True)
    for ax, (prod, label) in zip(axes, [("미소금융", "미소금융 월별 공급건수"),
                                        ("근로자햇살론", "근로자햇살론 월별 공급건수")]):
        s = prep_series(prod)
        s["y"] = s["support_count"] / 1000.0  # 천 건
        m = fit_its(s, "y")
        for term, desc in [("t", "기저 추세(월)"),
                           ("D1", "2023.3 소액생계비 도입 — 수준 변화"),
                           ("tD1", "2023.3 이후 추세 변화"),
                           ("D2", "2025.2 공급 확대 — 수준 변화"),
                           ("tD2", "2025.2 이후 추세 변화")]:
            rows.append({
                "series": prod, "term": term, "desc": desc,
                "coef_thousand": round(m.params[term], 3),
                "std_err": round(m.bse[term], 3),
                "p_value": round(m.pvalues[term], 4),
                "n_obs": int(m.nobs), "adj_r2": round(m.rsquared_adj, 3),
            })
        s["fitted"] = m.fittedvalues
        ax.plot(s["date"], s["y"], color="#888", lw=0.9, label="관측(천 건)")
        ax.plot(s["date"], s["fitted"], color="#C44E52", lw=1.6, label="ITS 적합")
        for brk, txt in [(BREAK1, "소액생계비 도입\n(2023.3)"), (BREAK2, "공급 확대\n(2025.2)")]:
            xd = pd.to_datetime(str(brk), format="%Y%m")
            ax.axvline(xd, color="#4C72B0", ls="--", lw=1)
            ax.annotate(txt, (xd, ax.get_ylim()[1] * 0.02), fontsize=8, color="#4C72B0")
        ax.set_title(f"{label} — 분절회귀 ITS (월 더미 계절성, HAC lag12)")
        ax.set_ylabel("천 건")
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(CH_SVG / "its_supply_break.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "its_supply_break.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    res = pd.DataFrame(rows)
    res.to_csv(OUT / "15_its_results.csv", index=False, encoding="utf-8-sig")
    print(res.to_string(index=False))

    # D-1 대체: 접근성-CGI 기술적 연관
    panel = pd.read_csv(OUT / "04_regional_demand_supply_panel.csv")
    from scipy import stats

    r, p = stats.spearmanr(panel["access_points_per_100k_proxy"], panel["cgi_score_0_100"])
    pd.DataFrame([{
        "analysis": "D-1 대체(기술적 연관)",
        "spearman_rho_access_vs_cgi": round(r, 3), "p_value": round(p, 4),
        "note": "개소연월 50곳 자체 구축 완료(kinfa_center_opening_dates.utf8.csv) — 결과변수(지역별 이용실적) 회신 대기로 시차 DiD는 후속 수행. 본 값은 기술적 연관이며 인과 주장 아님",
    }]).to_csv(OUT / "15b_access_cgi_association.csv", index=False, encoding="utf-8-sig")
    print(f"\nD-1 대체: 접근성-CGI Spearman rho={r:.3f} (p={p:.4f})")
    print("모듈 D 완료.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
