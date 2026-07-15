#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 C 개편 — 모형 기반 수요지수(model-based CGI).

■ 왜 바꾸는가 (외부 지적, 그리고 타당하다)
  "예산은 단순 인구 규모(CGI)로 배분하라 하고, 타겟팅은 개인 행태 변수(XGBoost)로 하라
   하면, 거시 배분 공식과 미시 집행 공식이 완전히 단절된다. CGI 산식 자체에 모형이
   찾아낸 고위험군(자영업·중장년)의 지역별 밀도가 들어가야 한다."

  기존 CGI 의 수요지수 = 기초생활수급자 + 차상위·한부모 + 독거노인 + 1인가구×0.25 의
  단순 합성이었다. 이는 '취약계층 규모'일 뿐, 모듈 B 가 식별한 **미수급 위험**과 무관하다.
  즉 CGI 는 "사람이 많은 곳"을 가리켰지 "못 받는 사람이 많은 곳"을 가리키지 않았다.

■ 무엇으로 바꾸는가 — 소지역 추정(사후층화)
  1. 모듈 B 로짓으로 셀별 미수급 확률을 예측한다.
       cell = 가구주 연령대(6) × 자영업 여부(2) × 1인가구 여부(2)  = 24 셀
  2. 시도별 사후층화 프레임을 만든다(전부 공표 통계).
       · 시도 × 가구주 연령 × 가구원수 : KOSIS 장래가구추계 DT_1BZ0506
       · 시도 × 자영업(비임금근로자) 비율 : KOSIS 지역별고용조사 DT_1ES3A07S
  3. 시도별 **예측 미수급 가구 수** = Σ_cell (시도 가구수_cell × P(미수급|cell))
  4. 이 값을 CGI 의 수요지수로 쓴다.

  이것이 곧 MRP(다층모형 + 사후층화)의 사후층화 단계다 — §8-2에서 포용이 신호 보정에
  쓰겠다고 제안한 바로 그 기법을, 여기서 먼저 CGI 에 적용해 실증한다.

■ 정직한 한계
  · 세종특별자치시는 지역별고용조사(시군구 단위)에 없어 자영업 비율을 전국 평균으로 대입.
  · 로짓은 권역(7) 고정효과까지만 있어 시도 단위 미관측 이질성은 셀 확률에 반영되지 않는다.
  · 사후층화 프레임은 '전체 가구'이고 로짓 표본은 '저소득 가구'다. 따라서 산출값은
    '해당 지역 가구 구성이 주어졌을 때의 상대적 미수급 위험 밀도'이며 절대 가구 수가 아니다.
    CGI 는 순위 지표이므로 이 상대성으로 충분하다.

출력: 4_분석결과/23_model_based_demand_index.csv
      4_분석결과/23b_cgi_comparison.csv
      charts/cgi_model_based.*
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "2_수정데이터"
OUT = BASE / "4_분석결과"
CH_SVG = OUT / "charts"
CH_PNG = OUT / "charts_docx"
sys.path.insert(0, str(Path(__file__).parent))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

AGE_BINS = [(30, "30대 이하"), (40, "40대"), (50, "50대"),
            (60, "60대"), (70, "70대"), (80, "80대 이상")]
CGI_W = (0.65, 0.35)


def mm(x):
    x = np.asarray(x, dtype=float)
    lo, hi = x.min(), x.max()
    return (x - lo) / (hi - lo) if hi > lo else np.zeros_like(x)


def fit_logit():
    """모듈 B 와 동일 표본·모형. 셀 예측용."""
    from run_module_b_logit_robustness import build_panel
    d = build_panel()
    d["self_emp"] = (d.econ_grp == "자영업").astype(int)
    d["single"] = (d.hhsize == 1).astype(int)
    f = ("received ~ age10 + I(age10**2) + self_emp + single + female + educ"
         " + disabled + health + log_income + C(h_reg5) + C(year)")
    m = smf.logit(f, data=d).fit(disp=False, cov_type="cluster",
                                 cov_kwds={"groups": d["h_reg7"]})
    return m, d


def cell_probs(m, d) -> pd.DataFrame:
    """24개 셀의 '미수급 확률' = 1 − P(수급). 나머지 공변량은 표본 평균에 고정."""
    base = {c: d[c].mean() for c in ["female", "educ", "disabled", "health", "log_income"]}
    rows = []
    for age, alab in AGE_BINS:
        for se in (0, 1):
            for sg in (0, 1):
                x = dict(base, age10=age / 10, self_emp=se, single=sg,
                         h_reg5=d.h_reg5.mode()[0], year=d.year.max())
                p_recv = float(m.predict(pd.DataFrame([x]))[0])
                rows.append({"연령대": alab, "자영업": se, "1인가구": sg,
                             "미수급확률": round(1 - p_recv, 4)})
    return pd.DataFrame(rows)


def frame_by_sido() -> pd.DataFrame:
    """사후층화 프레임: 시도 × 가구주 연령대 × 1인가구 여부 × 자영업 여부."""
    h = pd.read_csv(SRC / "kosis_projected_households_by_householder_age_size_sido_"
                          "DT_1BZ0506_2000_2052.csv", low_memory=False)
    h = h[(h.PRD_DE == 2026) & (h.C1_NM != "전국") & (h.C2_NM != "합계")].copy()
    h["가구수"] = pd.to_numeric(h.DT, errors="coerce")

    def age_lab(s):
        s = str(s)
        if "29" in s or "19" in s or "20" in s:
            return "30대 이하"
        for a, lab in [(30, "30대 이하"), (40, "40대"), (50, "50대"),
                       (60, "60대"), (70, "70대"), (80, "80대 이상")]:
            if str(a)[:2] in s:
                return lab
        return None

    h["연령대"] = h.C2_NM.map(age_lab)
    h = h.dropna(subset=["연령대"])
    h["1인가구"] = (h.ITM_NM == "1인").astype(int)
    h = h[h.ITM_NM != "계"]

    # ★ 지역명 표준화 — 장래가구추계는 구명칭('강원도','전라북도'), 지역별고용조사는
    #   현행 명칭('강원특별자치도','전북특별자치도')을 쓴다. 명시적 사전으로 통일하지
    #   않으면 2개 시도가 조용히 결측된다(§3-2 표 4-1의 7번과 동일한 함정).
    from run_module_c_spatial import norm_name

    g = (h.groupby(["C1_NM", "연령대", "1인가구"], as_index=False)
           .가구수.sum().rename(columns={"C1_NM": "region_sido"}))
    g["region_sido"] = g.region_sido.map(norm_name)

    se = pd.read_csv(SRC / "kosis_selfemployed_by_sido.utf8.csv")
    se["region_sido"] = se.region_sido.map(norm_name)
    nat = se.비임금근로자_비율.mean()
    se = se[["region_sido", "비임금근로자_비율"]]
    g = g.merge(se, on="region_sido", how="left")
    miss = g[g.비임금근로자_비율.isna()].region_sido.unique()
    if len(miss):
        print(f"  ※ 자영업 비율 결측(전국 평균 {nat:.3f} 대입): {list(miss)}")
    g["비임금근로자_비율"] = g.비임금근로자_비율.fillna(nat)

    # 자영업 축을 확률적으로 쪼갠다(지역 자영업 비율을 가구주에 적용)
    a = g.copy(); a["자영업"] = 1; a["가구수"] = g.가구수 * g.비임금근로자_비율
    b = g.copy(); b["자영업"] = 0; b["가구수"] = g.가구수 * (1 - g.비임금근로자_비율)
    return pd.concat([a, b], ignore_index=True)[
        ["region_sido", "연령대", "1인가구", "자영업", "가구수"]]


def main() -> None:
    print("[C-M1] 모듈 B 로짓 재적합 (셀 예측용)")
    m, d = fit_logit()
    cp = cell_probs(m, d)
    print("  셀별 미수급 확률 (일부):")
    print(cp.pivot_table(index="연령대", columns=["자영업", "1인가구"],
                         values="미수급확률").to_string())

    print("\n[C-M2] 시도별 사후층화 프레임")
    fr = frame_by_sido()
    print(f"  셀 수: {len(fr):,} (시도×연령대×1인가구×자영업)")

    print("\n[C-M3] 소지역 추정 — 시도별 예측 미수급 위험 밀도")
    j = fr.merge(cp, on=["연령대", "1인가구", "자영업"], how="left")
    j["예측_미수급가구"] = j.가구수 * j.미수급확률
    reg = (j.groupby("region_sido", as_index=False)
             .agg(예측_미수급가구=("예측_미수급가구", "sum"), 총가구=("가구수", "sum")))
    reg["미수급위험률"] = (reg.예측_미수급가구 / reg.총가구).round(4)

    from run_module_c_spatial import norm_name as _nn
    panel = pd.read_csv(OUT / "04_regional_demand_supply_panel.csv")
    panel["region_sido"] = panel.region_sido.map(_nn)
    reg["region_sido"] = reg.region_sido.map(_nn)
    reg = reg.merge(panel[["region_sido", "vulnerable_demand_proxy",
                           "supply_gap_index_0_1", "cgi_score_0_100"]],
                    on="region_sido", how="inner")
    assert len(reg) == 17, f"시도 결측: {len(reg)}개만 결합됨"
    reg["demand_model_0_1"] = mm(reg.예측_미수급가구)
    reg["demand_proxy_0_1"] = mm(reg.vulnerable_demand_proxy)
    reg["CGI_모형기반"] = (100 * (CGI_W[0] * reg.demand_model_0_1
                              + CGI_W[1] * reg.supply_gap_index_0_1)).round(2)
    reg = reg.rename(columns={"cgi_score_0_100": "CGI_기존"})
    reg["순위_기존"] = reg.CGI_기존.rank(ascending=False).astype(int)
    reg["순위_모형"] = reg.CGI_모형기반.rank(ascending=False).astype(int)
    reg["순위변동"] = reg.순위_기존 - reg.순위_모형

    out = reg[["region_sido", "예측_미수급가구", "미수급위험률", "vulnerable_demand_proxy",
               "CGI_기존", "CGI_모형기반", "순위_기존", "순위_모형", "순위변동"]] \
        .sort_values("CGI_모형기반", ascending=False)
    print(out.to_string(index=False))
    out.to_csv(OUT / "23_model_based_demand_index.csv", index=False, encoding="utf-8-sig")

    corr = reg[["demand_proxy_0_1", "demand_model_0_1"]].corr().iloc[0, 1]
    print(f"\n  기존 수요프록시 ↔ 모형기반 수요지수 상관: {corr:.3f}")
    moved = out[out.순위변동.abs() >= 3]
    print(f"  순위 3계단 이상 이동: {len(moved)}개 시도")
    if len(moved):
        print(moved[["region_sido", "순위_기존", "순위_모형", "순위변동"]].to_string(index=False))

    # 공간 자기상관 재검정
    from run_module_c_spatial import build_w, morans_i, norm_name, lisa, fdr_bh
    rr = reg.copy()
    rr["region_sido"] = rr.region_sido.map(norm_name)
    W = build_w(rr.region_sido.tolist())
    rows = []
    for col, lab in [("CGI_기존", "CGI (기존 — 취약수요 프록시)"),
                     ("CGI_모형기반", "CGI (모형 기반 — 예측 미수급 위험)")]:
        I, p, _ = morans_i(rr[col].values.astype(float), W)
        _, ps, _, _ = lisa(rr[col].values.astype(float), W)
        adj = fdr_bh(ps)
        rows.append({"지수": lab, "Moran's I": round(I, 4), "순열 p값": round(p, 4),
                     "유의(5%)": p < 0.05,
                     "LISA FDR 생존": int((adj < 0.05).sum())})
    cmp = pd.DataFrame(rows)
    print("\n[C-M4] 공간 자기상관 재검정")
    print(cmp.to_string(index=False))
    cmp.to_csv(OUT / "23b_cgi_comparison.csv", index=False, encoding="utf-8-sig")

    # ── 차트 ──────────────────────────────────────────────────────
    s = out.sort_values("CGI_모형기반", ascending=True)
    fig, ax = plt.subplots(figsize=(9.6, 6.4))
    y = np.arange(len(s))
    ax.barh(y - 0.2, s.CGI_기존, height=0.38, color="#B0B7C3", zorder=3,
            label="기존 CGI (취약계층 '규모')")
    ax.barh(y + 0.2, s.CGI_모형기반, height=0.38, color="#C44E52", zorder=3,
            label="모형 기반 CGI (예측 '미수급 위험')")
    ax.set_yticks(y)
    ax.set_yticklabels(s.region_sido, fontsize=9.5)
    ax.set_xlabel("CGI")
    ax.set_title("CGI를 '취약계층 규모'에서 '모형이 예측한 미수급 위험'으로 교체\n"
                 "— 거시 예산 배분 공식과 미시 타겟팅 모형을 같은 축으로 연결한다",
                 fontsize=12.5, pad=12)
    ax.legend(fontsize=9.5, loc="lower right")
    ax.grid(axis="x", alpha=0.25, zorder=0)
    fig.tight_layout()
    fig.savefig(CH_SVG / "cgi_model_based.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "cgi_model_based.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("\n저장: 23_model_based_demand_index.csv, 23b_cgi_comparison.csv, 차트 cgi_model_based")


if __name__ == "__main__":
    main()
