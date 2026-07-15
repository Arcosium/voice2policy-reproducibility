#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 B 보강 — 미수급 결정요인 분산분해 + 몬테카를로 숨은성분 민감도.

목적(정직 프레이밍):
 (1) KOWEPS 기초보장 수급 로짓(§5-4, run_module_b_takeup.run_b2와 동일 프레임)의
     설명 변동을 '자격·필요' 블록 vs '전달체계·행태' 블록으로 분해한다.
     중첩 McFadden pseudo-R2(양방향 증분) + 순서무관 Shapley 배분 + MZ 잠재 R2.
     → 몬테카를로 기준진실의 '숨은 성분 0.30'이 임의값이 아니라 데이터가
       지지하는 (오히려 보수적인) 값임을 보이는 calibration anchor. '증명'이 아님:
       관측된 전달변수 R2와 미관측 숨은수요 가중치는 개념이 다른 양임을 명시.
 (2) simulate_poyong_signal 의 숨은성분 가중치 0.30 을 0.20~0.55 로 민감도 스윕.
     정밀도(±%p)는 가정무관 불변, 오배분 개선폭만 조건부로 변함을 확인.

산출(4_분석결과):
  24_variance_decomposition.csv
  25_montecarlo_hidden_sensitivity.csv
"""
from __future__ import annotations
import warnings
from pathlib import Path
import numpy as np, pandas as pd, csv
import statsmodels.formula.api as smf
warnings.filterwarnings("ignore")

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "2_수정데이터"
OUT = BASE / "4_분석결과"

# ====================================================================
# (1) 분산분해 — run_b2 프레임 재현
# ====================================================================
def build_frame() -> pd.DataFrame:
    base = pd.read_csv(SRC / "koweps_household_extract_2006_2025.utf8.csv")
    extra = pd.read_csv(SRC / "koweps_covariates_extract.utf8.csv")
    df = base.merge(extra, on=["h_merkey", "year"], how="left")
    d = df[(df["year"] >= 2020) & (df["h_hc_n_all"] == 2)].copy()
    d = d[d["h12_2_11aq13"].isin([1, 2])]
    d["received"] = (d["h12_2_11aq13"] == 1).astype(int)
    d["age"] = d["year"] - d["h01_5"]
    d = d[d["h01_3"] == 10]
    d["female"] = (d["h01_4"] == 2).astype(int)
    d["educ"] = d["h01_6"].clip(upper=8)
    d["hhsize"] = d["h01_1"]
    d["disabled"] = (d["h01_8"].fillna(0) > 0).astype(int)
    d["work_capable"] = d["h03_2"]
    d["econ_grp"] = d["h03_4"].map({1: "임금", 2: "임금", 3: "임금", 4: "공공일자리",
                                    5: "자영업", 6: "자영업", 7: "자영업",
                                    8: "실업", 9: "비경활"}).fillna("비경활")
    d["delinq"] = (d["h06_10"].fillna(1) >= 2).astype(int)
    d["utility_cut"] = (d["h11_4"] == 1).astype(int)
    d["health"] = d["h02_2"]
    debt = d["h09_aq1"].fillna(0).clip(lower=0) + d["h09_aq6"].fillna(0).clip(lower=0)
    d["log_debt"] = np.log1p(debt.where(debt > 0, d["h09_7"].fillna(0).clip(lower=0)))
    d["living_loan"] = (d["h13_5aq1"] == 1).astype(int)
    d["log_income"] = np.log1p(d["h_cin"].clip(lower=0))
    d["age10"] = d["age"] / 10
    return d.dropna(subset=["age", "received", "h_reg5", "health", "educ"])

CTRL = ["C(year)"]
ELIG = ["log_income", "hhsize", "age10", "I(age10**2)", "female", "disabled", "health"]
DEL_NARROW = ["C(econ_grp, Treatment('비경활'))", "C(h_reg5)"]
DEL_BROAD = DEL_NARROW + ["delinq", "utility_cut", "living_loan", "work_capable"]

def run_decomp(d: pd.DataFrame) -> pd.DataFrame:
    def r2(terms):
        f = "received ~ " + " + ".join(CTRL + terms) if (CTRL + terms) else "received ~ 1"
        m = smf.logit(f, data=d).fit(disp=False, maxiter=200)
        return 1 - m.llf / m.llnull
    r2_ctrl = r2([])
    rows = []
    for name, DEL in [("협의(자영업+지역)", DEL_NARROW), ("광의(+행태변수)", DEL_BROAD)]:
        r2_E, r2_D, r2_ED = r2(ELIG), r2(DEL), r2(ELIG + DEL)
        sh_D = 0.5 * (r2_D - r2_ctrl) + 0.5 * (r2_ED - r2_E)
        sh_E = 0.5 * (r2_E - r2_ctrl) + 0.5 * (r2_ED - r2_D)
        tot = sh_D + sh_E
        rows.append(dict(
            delivery_def=name,
            r2_controls=round(r2_ctrl, 4), r2_eligibility_only=round(r2_E, 4),
            r2_delivery_only=round(r2_D, 4), r2_full=round(r2_ED, 4),
            incr_delivery_last=round(r2_ED - r2_E, 4),
            incr_eligibility_last=round(r2_ED - r2_D, 4),
            shapley_eligibility_share_pct=round(sh_E / tot * 100, 1),
            shapley_delivery_share_pct=round(sh_D / tot * 100, 1),
        ))
    # McKelvey-Zavoina 잠재 R2 (광의 전체 모형)
    import patsy
    f = "received ~ " + " + ".join(CTRL + ELIG + DEL_BROAD)
    m = smf.logit(f, data=d).fit(disp=False, maxiter=200)
    _, X = patsy.dmatrices(f, d, return_type="dataframe")
    xb = np.asarray(X) @ m.params.values
    mz = float(np.var(xb) / (np.var(xb) + np.pi**2 / 3))
    for r in rows:
        r["mz_latent_r2_full"] = round(mz, 3)
        r["n_obs"] = int(len(d))
    return pd.DataFrame(rows)

# ====================================================================
# (2) 몬테카를로 숨은성분 민감도 (simulate_poyong_signal 로직 재현)
# ====================================================================
def run_mc_sensitivity() -> pd.DataFrame:
    PANEL = OUT / "04_regional_demand_supply_panel.csv"
    rows = list(csv.DictReader(open(PANEL, encoding="utf-8-sig")))
    demand = np.array([float(r["demand_index_0_1"]) for r in rows])
    supply_gap = np.array([float(r["supply_gap_index_0_1"]) for r in rows])
    vuln = np.array([float(r["vulnerable_demand_proxy"]) for r in rows])
    G = len(rows)
    def mm(x):
        lo, hi = x.min(), x.max()
        return (x - lo) / (hi - lo) if hi > lo else np.zeros_like(x)
    W_TOBE = dict(demand=0.50, signal=0.30, gap=0.20)
    def alloc_share(cgi):
        c = np.clip(cgi, 0, None); return c / c.sum()
    out = []
    for w_h in [0.20, 0.30, 0.40, 0.55]:
        # 숨은성분 가중치만 스윕, 수요:공급격차 비율(5:2) 유지해 합=1 정규화
        w_d = (1 - w_h) * 5 / 7
        w_g = (1 - w_h) * 2 / 7
        rng = np.random.default_rng(20260708)  # seed 고정(원 스크립트와 동일)
        hidden = mm(0.6 * supply_gap + 0.4 * rng.uniform(0, 1, G))
        true_need = mm(w_d * demand + w_g * supply_gap + w_h * hidden)
        true_share = true_need / true_need.sum()
        p_true = 0.20 + 0.35 * hidden                 # 정밀도는 여기서만 결정 → 가정무관
        usage_share = vuln / vuln.sum()
        def misalloc(cgi):
            return 0.5 * np.abs(alloc_share(cgi) - true_share).sum()
        mis_asis = misalloc(0.65 * demand + 0.35 * supply_gap)
        N = 10000                                     # '확산' 시나리오
        n_g = np.maximum(1, np.round(N * usage_share)).astype(int)
        ci_list, mis_list = [], []
        for _ in range(2000):
            unmatched = rng.binomial(n_g, p_true)
            p_hat = unmatched / n_g
            se = np.sqrt(np.clip(p_hat * (1 - p_hat), 1e-9, None) / n_g)
            ci_list.append(np.average(1.96 * se, weights=usage_share))
            cgi_tobe = W_TOBE["demand"] * demand + W_TOBE["signal"] * mm(p_hat) + W_TOBE["gap"] * supply_gap
            mis_list.append(misalloc(cgi_tobe))
        mis_tobe = float(np.mean(mis_list))
        out.append(dict(
            hidden_weight=w_h, demand_weight=round(w_d, 3), gap_weight=round(w_g, 3),
            misalloc_asis_pct=round(mis_asis * 100, 2),
            misalloc_tobe_pct=round(mis_tobe * 100, 2),
            misalloc_reduction_pp=round((mis_asis - mis_tobe) * 100, 2),
            misalloc_reduction_rel_pct=round((mis_asis - mis_tobe) / mis_asis * 100, 1),
            ci_halfwidth_pp=round(float(np.mean(ci_list)) * 100, 2),
        ))
    return pd.DataFrame(out)

if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    d = build_frame()
    print(f"[분산분해] N={len(d):,} 가구-연도, 수급률 {d['received'].mean():.1%}")
    dec = run_decomp(d)
    dec.to_csv(OUT / "24_variance_decomposition.csv", index=False, encoding="utf-8-sig")
    print(dec.to_string(index=False))
    print("\n[몬테카를로 숨은성분 민감도]")
    mc = run_mc_sensitivity()
    mc.to_csv(OUT / "25_montecarlo_hidden_sensitivity.csv", index=False, encoding="utf-8-sig")
    print(mc.to_string(index=False))
    print("\nsaved: 24_variance_decomposition.csv, 25_montecarlo_hidden_sensitivity.csv")
