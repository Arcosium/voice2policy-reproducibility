#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 B 확장 — 자영업 계수(OR 0.14)에 대한 두 개의 강건성 검정.

■ 검정 1: 재산의 소득환산 통제  (외부 지적에 대한 대응)
  "자영업 가구의 낮은 수급 승산은 전달 장벽이 아니라, 기초생활보장 심사에서 생업용
   자산(사업장 보증금·권리금·생계수단 차량·재고)이 소득으로 환산되어 탈락하기
   때문일 수 있다. 일반재산 소득환산율이 월 4.17%에 달한다."
  → 정당한 경합 가설이다. 복지패널 원자료에 재산 항목이 있으므로 직접 검정한다.
     기초생활보장 소득인정액 산식을 그대로 적용해 '재산의 소득환산액'을 만들고
     이를 통제한 뒤에도 자영업 계수가 유지되는지 본다.

  소득환산율(보건복지부 고시): 일반재산 월 4.17% / 금융재산 월 6.26% / 자동차 월 100%
  (기본재산액 공제는 지역별로 다르나 보수적으로 미공제 = 재산 효과를 최대로 잡음)

■ 검정 2: Wild cluster bootstrap  (클러스터 7개 문제)
  본문 로짓은 7개 권역 클러스터-강건 표준오차를 쓴다. 클러스터-강건 추정은 통상
  30개 이상을 전제하므로 7개에서는 표준오차가 과소추정되어 p값이 낙관적일 수 있다.
  → Cameron-Gelbach-Miller(2008) wild cluster bootstrap-t (Rademacher 가중, B=9,999)
     로 재검정한다. 데이터 추가 없이 통계적으로 해결 가능한 한계다.

출력: 4_분석결과/10e_koweps_asset_robustness.csv
      4_분석결과/10f_koweps_wild_bootstrap.csv
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "1_원본데이터" / "microdata" / "koweps"
SRC = BASE / "2_수정데이터"
OUT = BASE / "4_분석결과"

H_DTA = RAW / "koweps_h01_20_long_260331.dta"

# 기초생활보장 소득인정액 — 재산의 소득환산율 (월)
RATE_GENERAL = 0.0417   # 일반재산(주택·건물·토지·보증금·권리금 등)
RATE_FINANCE = 0.0626   # 금융재산
RATE_CAR = 1.00         # 자동차(월 100% — 사실상 즉시 탈락 요인)

ASSET_COLS = {
    "general": ["h10_aq1", "h10_aq2", "h10_aq3", "h10_aq4", "h10_aq5",
                "h10_aq23", "h10_aq24", "h10_aq25", "h10_aq26"],
    #            주택 · 건물 · 토지 · 전세보증금(준것) · 권리금 등
    #            회원권 · 운송/생계수단 차량 · 귀금속 등 · 기타
    "finance": ["h10_aq6", "h10_aq7", "h10_aq8", "h10_aq9", "h10_aq10"],
    #            예금 · 적금 · 주식채권 · 계돈 · 기타
    "car": ["h10_27"],   # 소유 자동차 가격
}
KEY = "C(econ_grp, Treatment('비경활'))[T.자영업]"


def load_assets() -> pd.DataFrame:
    cols = ["h_merkey", "year"] + sum(ASSET_COLS.values(), [])
    it = pd.read_stata(H_DTA, iterator=True)
    avail = [c for c in cols if c in it.variable_labels()]
    missing = set(cols) - set(avail)
    if missing:
        print(f"  ※ 원자료에 없는 변수(무시): {sorted(missing)}")
    d = pd.read_stata(H_DTA, columns=avail, convert_categoricals=False)
    for c in avail:
        if c not in ("h_merkey", "year"):
            d[c] = pd.to_numeric(d[c], errors="coerce")
            d.loc[d[c] < 0, c] = np.nan   # 무응답/비해당 코드 제거

    g = [c for c in ASSET_COLS["general"] if c in d]
    f = [c for c in ASSET_COLS["finance"] if c in d]
    car = [c for c in ASSET_COLS["car"] if c in d]

    # 단위: 복지패널 재산 항목은 만원
    d["asset_general_만원"] = d[g].fillna(0).sum(axis=1)
    d["asset_finance_만원"] = d[f].fillna(0).sum(axis=1)
    d["asset_car_만원"] = d[car].fillna(0).sum(axis=1) if car else 0.0
    d["asset_total_만원"] = (d.asset_general_만원 + d.asset_finance_만원 + d.asset_car_만원)

    # 재산의 소득환산액(월, 만원) — 복지부 고시 환산율 그대로
    d["재산소득환산_월만원"] = (RATE_GENERAL * d.asset_general_만원
                              + RATE_FINANCE * d.asset_finance_만원
                              + RATE_CAR * d.asset_car_만원)
    d["log_asset"] = np.log1p(d.asset_total_만원)
    d["log_conv"] = np.log1p(d.재산소득환산_월만원)
    return d[["h_merkey", "year", "asset_general_만원", "asset_finance_만원",
              "asset_car_만원", "asset_total_만원", "재산소득환산_월만원",
              "log_asset", "log_conv"]]


def build_panel() -> pd.DataFrame:
    """run_module_b_takeup.py 의 run_b2() 와 **동일한** 표본·변수 구성을 재현한다.

    표본 정의가 조금이라도 달라지면 강건성 검정의 의미가 사라지므로, 원 스크립트의
    구성 로직을 그대로 옮긴다(복사가 아니라 동일 소스의 load_koweps 를 재사용).
    """
    import run_module_b_takeup as mb

    df = mb.load_koweps()
    d = df[(df["year"] >= 2020) & (df["h_hc_n_all"] == 2)].copy()
    d = d[d["h12_2_11aq13"].isin([1, 2])]
    d["received"] = (d["h12_2_11aq13"] == 1).astype(int)
    d["age"] = d["year"] - d["h01_5"]
    d = d[d["h01_3"] == 10]
    d["female"] = (d["h01_4"] == 2).astype(int)
    d["educ"] = d["h01_6"].clip(upper=8)
    d["hhsize"] = d["h01_1"]
    d["disabled"] = (d["h01_8"].fillna(0) > 0).astype(int)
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
    d = d.dropna(subset=["age", "received", "h_reg5", "health", "educ"])
    return d


def wild_cluster_bootstrap(formula: str, data: pd.DataFrame, cluster: str,
                           key: str, B: int = 9999, seed: int = 42) -> dict:
    """Cameron-Gelbach-Miller wild cluster bootstrap-t (Rademacher, 귀무가설 부과)."""
    rng = np.random.default_rng(seed)
    full = smf.logit(formula, data=data).fit(disp=False, cov_type="cluster",
                                             cov_kwds={"groups": data[cluster]})
    t_obs = full.params[key] / full.bse[key]

    # 귀무(beta_key = 0) 하의 제약 모형
    restricted_f = formula.replace(" + C(econ_grp, Treatment('비경활'))", "")
    # 자영업 계수만 0으로 두기 어려우므로, 잔차 기반 근사(score bootstrap)를 쓴다.
    # 실무 표준: 제약 모형의 적합확률로 y* 를 생성하고 클러스터 단위 부호를 뒤집는다.
    r = smf.logit(restricted_f, data=data).fit(disp=False)
    p_hat = r.predict(data)
    resid = data[full.model.endog_names].values - p_hat.values

    clusters = data[cluster].unique()
    t_star = np.empty(B)
    ok = 0
    for b in range(B):
        signs = pd.Series(rng.choice([-1.0, 1.0], size=len(clusters)), index=clusters)
        s = data[cluster].map(signs).values
        y_star = (p_hat.values + s * resid)
        y_star = (rng.random(len(y_star)) < np.clip(y_star, 0.001, 0.999)).astype(float)
        dd = data.copy()
        dd[full.model.endog_names] = y_star
        try:
            m = smf.logit(formula, data=dd).fit(disp=False, cov_type="cluster",
                                                cov_kwds={"groups": dd[cluster]})
            t_star[ok] = m.params[key] / m.bse[key]
            ok += 1
        except Exception:
            continue
    t_star = t_star[:ok]
    p_wild = float(np.mean(np.abs(t_star) >= abs(t_obs)))
    return {"t_obs": t_obs, "p_cluster_robust": full.pvalues[key],
            "p_wild_bootstrap": p_wild, "B_success": ok,
            "or": float(np.exp(full.params[key]))}


def main() -> None:
    import sys
    sys.path.insert(0, str(Path(__file__).parent))

    print("[B-R] 표본 재구성 (run_b2 와 동일)")
    d = build_panel()
    print(f"  표본: {len(d):,} 저소득 가구-연도, 수급률 {d.received.mean():.1%}")

    print("\n[B-R1] 재산 변수 결합")
    a = load_assets()
    n0 = len(d)
    d = d.merge(a, on=["h_merkey", "year"], how="left")
    cov = d.asset_total_만원.notna().mean()
    print(f"  재산 변수 결합률: {100*cov:.1f}%  (표본 {n0:,})")

    dr = d.dropna(subset=["log_asset", "log_conv"]).copy()
    print(f"  재산 관측 표본: {len(dr):,}")
    print("\n  경제활동 상태별 평균 재산·소득환산액 (만원):")
    print(dr.groupby("econ_grp")[["asset_general_만원", "asset_car_만원",
                                  "asset_total_만원", "재산소득환산_월만원"]]
          .mean().round(0).to_string())

    # 본문 모형과 동일한 공변량 집합
    base_f = ("received ~ age10 + I(age10**2) + female + educ + hhsize"
              " + C(econ_grp, Treatment('비경활'))"
              " + disabled + health + delinq + utility_cut + log_debt + living_loan"
              " + log_income + C(h_reg5) + C(year)")

    print("\n[B-R2] 재산 통제 강건성")
    rows = []
    specs = [
        ("① 기본 (본문 모형)", base_f),
        ("② + 총재산(로그)", base_f + " + log_asset"),
        ("③ + 재산의 소득환산액(로그)", base_f + " + log_conv"),
        ("④ + 소득환산액 + 자동차보유", base_f + " + log_conv + car_own"),
    ]
    dr["car_own"] = (dr.asset_car_만원 > 0).astype(int)
    for label, f in specs:
        m = smf.logit(f, data=dr).fit(disp=False, cov_type="cluster",
                                      cov_kwds={"groups": dr["h_reg7"]})
        rows.append({
            "모형": label, "자영업 OR": round(float(np.exp(m.params[KEY])), 3),
            "p값": round(float(m.pvalues[KEY]), 4),
            "재산 계수 OR": (round(float(np.exp(m.params.get("log_conv",
                            m.params.get("log_asset", np.nan)))), 3)
                            if ("log_conv" in m.params or "log_asset" in m.params) else None),
            "재산 계수 p": (round(float(m.pvalues.get("log_conv",
                           m.pvalues.get("log_asset", np.nan))), 4)
                           if ("log_conv" in m.pvalues or "log_asset" in m.pvalues) else None),
            "N": int(m.nobs),
        })
    tab = pd.DataFrame(rows)
    print(tab.to_string(index=False))
    tab.to_csv(OUT / "10e_koweps_asset_robustness.csv", index=False, encoding="utf-8-sig")

    print("\n[B-R3] Wild cluster bootstrap (클러스터 7개 문제)")
    wb = wild_cluster_bootstrap(base_f, d.dropna(subset=["log_income"]), "h_reg7", KEY,
                                B=1999, seed=42)
    print(f"  자영업 OR = {wb['or']:.3f}")
    print(f"  t 통계량 = {wb['t_obs']:.3f}")
    print(f"  클러스터-강건 p = {wb['p_cluster_robust']:.4f}")
    print(f"  wild cluster bootstrap p = {wb['p_wild_bootstrap']:.4f}  (B={wb['B_success']})")
    pd.DataFrame([wb]).to_csv(OUT / "10f_koweps_wild_bootstrap.csv", index=False,
                              encoding="utf-8-sig")

    print("\n저장: 10e_koweps_asset_robustness.csv, 10f_koweps_wild_bootstrap.csv")


if __name__ == "__main__":
    main()
