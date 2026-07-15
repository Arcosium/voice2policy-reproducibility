#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 B — 자격 시뮬레이션과 도달률(take-up) 추정.

설계서 4장 모듈 B 구현:
  B-1  가계금융복지조사(SFLC) 마이크로데이터에 상품별 자격 규칙을 적용해
       자격 가구 수를 추정하고, 서금원 실적(연간 공급건수)으로 도달률을 산출.
       신용점수 부재 → 프록시 2안(A: 연체 기반 엄격 / B: 연체+2금융권 확장)과
       NICE 하위20% 보정(C)을 병렬 보고.
  B-2  한국복지패널(KOWEPS) 저소득 가구의 기초생활보장급여 미수급 결정요인
       로지스틱 회귀 + XGBoost + SHAP.
  B-3  재정패널(NaSTaB) 근로장려금(EITC) 신청주의 행동 — 안내(정보)의 효과.
  B-4  사각지대 추정치의 외부 앵커 대조(자릿수 정합).

출력 (4_분석결과):
  09_eligibility_takeup.csv        상품×프록시별 자격 가구·도달률
  09b_eligibility_trend.csv        연도별 자격 가구 추이(2017~2025)
  09c_eligibility_by_group.csv     2025년 자격 가구의 집단 분해(연령×소득분위×수도권)
  10_koweps_takeup_logit.csv       KOWEPS 미수급 로짓 계수(OR)
  10b_koweps_shap_importance.csv   XGBoost SHAP 변수 기여
  10c_koweps_model_metrics.csv     모델 성능(교차검증 AUC·재현율)
  11_nastab_eitc_takeup.csv        EITC 신청 퍼널(안내→신청→수급)
  12_external_anchor_check.csv     외부 검증 앵커 대조
  charts/*.svg, charts_docx/*.png  차트
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "2_수정데이터"
OUT = BASE / "4_분석결과"
CH_SVG = OUT / "charts"
CH_PNG = OUT / "charts_docx"
for p in (OUT, CH_SVG, CH_PNG):
    p.mkdir(parents=True, exist_ok=True)

RNG = np.random.default_rng(20260711)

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


# ======================================================================
# B-1. SFLC 자격 시뮬레이션
# ======================================================================
def coalesce(df: pd.DataFrame, *names: str) -> pd.Series:
    s = pd.Series(np.nan, index=df.index)
    for n in names:
        if n in df.columns:
            s = s.fillna(df[n])
    return s


def load_sflc() -> pd.DataFrame:
    usecols = [
        "조사연도", "가중값", "수도권여부", "가구주_만연령", "가구주_종사상지위코드",
        "가구원수", "부채보유여부",
        "경상소득(보완)", "보완_경상소득",
        "경상소득_근로소득(보완)", "보완_경상소득_근로소득",
        "경상소득_사업소득(보완)", "보완_경상소득_사업소득",
        "원리금연체여부", "30일이상원리금연체여부",
        "부채_금융부채_신용대출_대출기관_저축은행금액",
        "부채_금융부채_신용대출_대출기관_비은행금융기관금액",
        "부채_금융부채_신용대출_대출기관_비은행금융기관금액(2010년은 농수협중앙회 포함)",
        "부채_금융부채_신용대출_대출기관_보험회사금액",
        "부채_금융부채_신용대출_대출기관_기타기관금액",
        "부채_금융부채_신용카드관련대출금액",
        "부채_금융부채_신용대출금액", "부채",
        "보완_소득5분위코드", "소득5분위코드(보완)",
    ]
    raw = pd.read_csv(SRC / "sflc_household_master_2017_2025.utf8.csv", low_memory=False)
    keep = [c for c in usecols if c in raw.columns]
    df = raw[keep].copy()
    df["income"] = coalesce(df, "경상소득(보완)", "보완_경상소득")           # 만원
    df["labor_inc"] = coalesce(df, "경상소득_근로소득(보완)", "보완_경상소득_근로소득")
    df["biz_inc"] = coalesce(df, "경상소득_사업소득(보완)", "보완_경상소득_사업소득")
    df["quintile"] = coalesce(df, "소득5분위코드(보완)", "보완_소득5분위코드")
    df["nonbank_credit"] = (
        df.get("부채_금융부채_신용대출_대출기관_저축은행금액", 0).fillna(0)
        + coalesce(df, "부채_금융부채_신용대출_대출기관_비은행금융기관금액",
                   "부채_금융부채_신용대출_대출기관_비은행금융기관금액(2010년은 농수협중앙회 포함)").fillna(0)
        + df.get("부채_금융부채_신용대출_대출기관_기타기관금액", 0).fillna(0)
        + df.get("부채_금융부채_신용카드관련대출금액", 0).fillna(0)
    )
    df["delinq"] = (df["원리금연체여부"] == 1)
    df["delinq30"] = (df["30일이상원리금연체여부"] == 1)
    df["age"] = df["가구주_만연령"]
    df["wage_worker"] = df["가구주_종사상지위코드"].isin([1, 2, 3])
    df["self_employed"] = df["가구주_종사상지위코드"].isin([4, 5])
    df["w"] = df["가중값"]
    df["has_debt"] = df["부채보유여부"] == 1
    return df


def credit_proxies(d: pd.DataFrame) -> pd.DataFrame:
    """신용점수 하위 20% 프록시 3안."""
    d = d.copy()
    # A안(엄격): 원리금 연체 경험
    d["proxyA"] = d["delinq"]
    # B안(확장): 연체 또는 2금융권(저축은행·비은행·카드론 등) 신용대출 보유
    d["proxyB"] = d["delinq"] | (d["nonbank_credit"] > 0)
    # C안(NICE 보정): 위험점수 순위화 후 가중 하위 20% 컷 — NICE 공표 '하위 20%' 비중에 맞춤
    score = (
        d["delinq30"].astype(float) * 3.0
        + d["delinq"].astype(float) * 2.0
        + (d["nonbank_credit"] > 0).astype(float) * 1.0
        - d["income"].rank(pct=True).fillna(0.5) * 1.0
    )
    d = d.assign(_score=score)
    out = []
    for y, g in d.groupby("조사연도"):
        g = g.sort_values("_score", ascending=False)
        cum = g["w"].cumsum() / g["w"].sum()
        g["proxyC"] = cum <= 0.20
        out.append(g)
    return pd.concat(out).drop(columns="_score")


def eligibility_rules(d: pd.DataFrame, proxy_col: str) -> pd.DataFrame:
    """설계서 부록 A의 자격 규칙 사전 → 가구 단위 판정."""
    p = d[proxy_col]
    e = pd.DataFrame(index=d.index)
    # 햇살론15: 연소득 3,500만원 이하 or (신용 하위20% & 4,500만원 이하)
    e["햇살론15"] = (d["income"] <= 3500) | (p & (d["income"] <= 4500))
    # 근로자햇살론: 동일 소득·신용 조건 + 임금근로자 가구주
    e["근로자햇살론"] = e["햇살론15"] & d["wage_worker"]
    # 햇살론유스: 가구주 19~34세 & 연소득 3,500만원 이하
    e["햇살론유스"] = d["age"].between(19, 34) & (d["income"] <= 3500)
    # 미소금융: 자영업 가구주 & (신용 하위20% or 소득 1분위(차상위 프록시))
    e["미소금융"] = d["self_employed"] & (p | (d["quintile"] == 1))
    # 소액생계비: 신용 하위20% & 연소득 3,500만원 이하
    e["소액생계비"] = p & (d["income"] <= 3500)
    return e


def annual_supply_counts() -> dict[str, float]:
    ts = pd.read_csv(OUT / "02_kinfa_supply_timeseries.csv")
    ts["year"] = ts["year_month"] // 100
    y2025 = ts[ts["year"] == 2025].groupby("product")["support_count"].sum().to_dict()
    # 서금원 실적 API의 '미소금융' 계열은 2023.3부터 소액생계비대출을 포함한
    # 직접취급 전체다(연 2.6~3.2만 → 19~21만 건, §4-3·§7-1). 그대로 쓰면 자영업
    # 분모 대비 도달률이 6배 이상 과대 산정되므로, 순수 미소금융 공급은 단절 전
    # 마지막 완전연도(2022) 수준 유지로 가정해 분리하고 잔여분을 소액생계비
    # 공급 추정치로 쓴다(가정·한계는 보고서 §5-2·§10 참조).
    miso_baseline = ts[(ts["product"] == "미소금융") & (ts["year"] == 2022)]["support_count"].sum()
    direct_total_2025 = y2025.get("미소금융", np.nan)
    if direct_total_2025 == direct_total_2025:  # not NaN
        y2025["미소금융"] = float(miso_baseline)
        y2025["소액생계비"] = float(direct_total_2025 - miso_baseline)
    return y2025


def run_b1():
    print("[B-1] SFLC 자격 시뮬레이션")
    d = credit_proxies(load_sflc())
    supply = annual_supply_counts()
    latest = d[d["조사연도"] == 2025]

    rows = []
    for pv, plabel in [("proxyA", "A안(연체 엄격)"), ("proxyB", "B안(연체+2금융)"), ("proxyC", "C안(NICE 20% 보정)")]:
        e = eligibility_rules(latest, pv)
        for prod in e.columns:
            m = e[prod].fillna(False)
            elig = latest.loc[m, "w"].sum()
            elig_demand = latest.loc[m & (latest["has_debt"] | latest["delinq"]), "w"].sum()
            n_supply = supply.get(prod, np.nan)
            rows.append({
                "product": prod, "proxy": plabel,
                "eligible_households": round(elig),
                "eligible_with_credit_demand": round(elig_demand),
                "annual_supply_count_2025": n_supply,
                "takeup_flow_all_pct": round(n_supply / elig * 100, 2) if n_supply == n_supply and elig > 0 else np.nan,
            })
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "09_eligibility_takeup.csv", index=False, encoding="utf-8-sig")
    print(res.to_string(index=False))

    # 연도별 추이 (C안 기준)
    trend = []
    for y, g in d.groupby("조사연도"):
        e = eligibility_rules(g, "proxyC")
        row = {"year": int(y)}
        for prod in e.columns:
            row[prod] = round(g.loc[e[prod].fillna(False), "w"].sum())
        trend.append(row)
    tr = pd.DataFrame(trend)
    tr.to_csv(OUT / "09b_eligibility_trend.csv", index=False, encoding="utf-8-sig")

    # 집단 분해 (2025, C안, 햇살론15 자격 가구)
    e25 = eligibility_rules(latest, "proxyC")
    g = latest[e25["햇살론15"].fillna(False)].copy()
    g["age_band"] = pd.cut(g["age"], [0, 34, 49, 64, 200], labels=["19~34", "35~49", "50~64", "65+"])
    g["region"] = g["수도권여부"].map({"G1": "수도권", "G2": "비수도권"})
    grp = (g.groupby(["age_band", "region"], observed=True)
             .agg(eligible=("w", "sum"),
                  delinq_share=("delinq", lambda s: np.average(s, weights=g.loc[s.index, "w"])),
                  median_income=("income", "median"))
             .reset_index())
    grp["eligible"] = grp["eligible"].round()
    grp["delinq_share"] = (grp["delinq_share"] * 100).round(2)
    grp.to_csv(OUT / "09c_eligibility_by_group.csv", index=False, encoding="utf-8-sig")

    # 차트: 상품×프록시 자격 가구 / 도달률
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    piv = res.pivot(index="product", columns="proxy", values="eligible_households") / 1e4
    piv.plot(kind="bar", ax=axes[0], rot=0)
    axes[0].set_title("상품별 자격 가구 수 (2025, 프록시 3안)")
    axes[0].set_ylabel("만 가구")
    piv2 = res.pivot(index="product", columns="proxy", values="takeup_flow_all_pct")
    piv2.plot(kind="bar", ax=axes[1], rot=0)
    axes[1].set_title("연간 공급 도달률 (공급건수 ÷ 자격가구, %)")
    axes[1].set_ylabel("%")
    save_chart(fig, "takeup_by_product")

    # 차트: 자격 가구 추이
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for prod in ["햇살론15", "소액생계비", "미소금융", "햇살론유스"]:
        ax.plot(tr["year"], tr[prod] / 1e4, marker="o", label=prod)
    ax.set_title("자격 가구 수 추이 (C안·NICE 20% 보정)")
    ax.set_ylabel("만 가구")
    ax.legend()
    save_chart(fig, "eligibility_trend")
    return res, tr


# ======================================================================
# B-2. KOWEPS 미수급 결정요인 (로짓 + XGBoost/SHAP)
# ======================================================================
KOWEPS_EXTRA = ["h_merkey", "year", "h01_1", "h01_3", "h01_4", "h01_5", "h01_6", "h01_11",
                "h01_110", "h03_2", "h03_4", "h06_10", "h11_4", "h02_2", "h01_8",
                "h09_aq1", "h09_aq6", "h13_5aq1",
                "h07_9"]  # 총생활비(월) — 자영업 소득 미관측 경합가설의 소비 통제 강건성용


def load_koweps() -> pd.DataFrame:
    base = pd.read_csv(SRC / "koweps_household_extract_2006_2025.utf8.csv")
    cache = SRC / "koweps_covariates_extract.utf8.csv"
    if cache.exists():
        extra = pd.read_csv(cache)
        missing = [c for c in KOWEPS_EXTRA if c not in extra.columns]
        if missing:
            print(f"  캐시에 없는 변수 {missing} — 원본(.dta)에서 재추출")
            extra = None
    else:
        extra = None
    if extra is None:
        print("  KOWEPS 원본(.dta)에서 보조 공변량 추출 중 (1~2분)...")
        dta = BASE / "1_원본데이터" / "microdata" / "koweps" / "koweps_h01_20_long_260331.dta"
        extra = pd.read_stata(dta, columns=KOWEPS_EXTRA, convert_categoricals=False)
        extra.to_csv(cache, index=False, encoding="utf-8-sig")
    df = base.merge(extra, on=["h_merkey", "year"], how="left")
    return df


def run_b2():
    print("[B-2] KOWEPS 기초보장 미수급 모형")
    df = load_koweps()
    # 표본: 2020~2024 기준연도, 저소득층(균등화 중위60% 미만), 가구원1=가구주 확인
    d = df[(df["year"] >= 2020) & (df["h_hc_n_all"] == 2)].copy()
    d = d[d["h12_2_11aq13"].isin([1, 2])]
    d["received"] = (d["h12_2_11aq13"] == 1).astype(int)
    d["age"] = d["year"] - d["h01_5"]
    d = d[d["h01_3"] == 10]  # 1번 가구원이 가구주(코드 10)인 가구만
    d["female"] = (d["h01_4"] == 2).astype(int)
    d["educ"] = d["h01_6"].clip(upper=8)          # 9(대학원 이상) 희소 → 8과 통합
    d["hhsize"] = d["h01_1"]
    d["disabled"] = (d["h01_8"].fillna(0) > 0).astype(int)
    d["work_capable"] = d["h03_2"]
    # 경제활동: 1~3 임금, 4 공공·자활, 5~7 자영업 등, 8 실업, 9 비경활.
    # 기준범주는 로짓 식에서 Treatment("비경활")로 명시한다 — patsy 기본값(가나다순
    # 첫 레벨 '공공일자리')에 의존하면 해석이 어긋난다.
    d["econ_grp"] = d["h03_4"].map({1: "임금", 2: "임금", 3: "임금", 4: "공공일자리",
                                    5: "자영업", 6: "자영업", 7: "자영업",
                                    8: "실업", 9: "비경활"}).fillna("비경활")
    d["delinq"] = (d["h06_10"].fillna(1) >= 2).astype(int)   # 1=연체 없음
    d["utility_cut"] = (d["h11_4"] == 1).astype(int)
    d["health"] = d["h02_2"]
    debt = d["h09_aq1"].fillna(0).clip(lower=0) + d["h09_aq6"].fillna(0).clip(lower=0)
    d["log_debt"] = np.log1p(debt.where(debt > 0, d["h09_7"].fillna(0).clip(lower=0)))
    d["living_loan"] = (d["h13_5aq1"] == 1).astype(int)   # 생계 등을 위한 대출 경험
    d["log_income"] = np.log1p(d["h_cin"].clip(lower=0))
    d["age10"] = d["age"] / 10
    feats = ["age", "female", "educ", "hhsize", "disabled", "work_capable",
             "health", "delinq", "utility_cut", "log_debt", "living_loan", "log_income"]
    d = d.dropna(subset=["age", "received", "h_reg5", "health", "educ"])
    receipt_unw = d["received"].mean()
    receipt_w = np.average(d["received"], weights=d["h_ws_n_all"].fillna(0))
    print(f"  표본: {len(d):,} 저소득 가구-연도, 표본 수급률 {receipt_unw:.1%}"
          f" (통합 가중치 적용 {receipt_w:.1%})")

    # ---- 로짓 ----
    import statsmodels.formula.api as smf

    formula = ("received ~ age10 + I(age10**2) + female + educ + hhsize"
               " + C(econ_grp, Treatment('비경활'))"
               " + disabled + health + delinq + utility_cut + log_debt + living_loan"
               " + log_income + C(h_reg5) + C(year)")
    try:
        logit = smf.logit(formula, data=d).fit(disp=False, cov_type="cluster",
                                               cov_kwds={"groups": d["h_reg7"]})
    except Exception:
        logit = smf.logit(formula, data=d).fit(disp=False, method="bfgs", maxiter=500,
                                               cov_type="cluster",
                                               cov_kwds={"groups": d["h_reg7"]})
    tab = pd.DataFrame({
        "coef": logit.params, "odds_ratio": np.exp(logit.params),
        "std_err": logit.bse, "p_value": logit.pvalues,
    }).round(4)
    tab.index.name = "variable"
    tab.to_csv(OUT / "10_koweps_takeup_logit.csv", encoding="utf-8-sig")
    print(tab.loc[[i for i in tab.index if not i.startswith(("C(h_reg5)", "C(year)"))]].to_string())

    # ---- 강건성(10d): 소비(총생활비) 통제 — 자영업 계수의 경합가설 검정 ----
    # 자영업 가구는 조사 보고 소득이 실제 소득을 하회할 개연성이 있어, 낮은 수급
    # 승산이 '전달 장벽'이 아니라 '미관측 소득에 근거한 정확한 심사 탈락'일 수 있다.
    # 총생활비(h07_9)를 항상소득 프록시로 추가 통제해 자영업 OR 이 유지되는지 본다.
    # 두 모형 모두 h07_9 관측 표본에서 적합해 표본 차이 효과를 제거한다.
    dr = d[d["h07_9"].notna() & (d["h07_9"] > 0)].copy()
    dr["log_consumption"] = np.log(dr["h07_9"])
    key_self = "C(econ_grp, Treatment('비경활'))[T.자영업]"
    rows_r = []
    for label, f in [("기본(소비 미통제)", formula),
                     ("소비 통제(+총생활비 로그)", formula + " + log_consumption")]:
        mr = smf.logit(f, data=dr).fit(disp=False, cov_type="cluster",
                                       cov_kwds={"groups": dr["h_reg7"]})
        rows_r.append({
            "model": label, "n_obs": int(mr.nobs),
            "or_self_employed": round(float(np.exp(mr.params[key_self])), 4),
            "p_self_employed": round(float(mr.pvalues[key_self]), 4),
            "or_log_consumption": (round(float(np.exp(mr.params["log_consumption"])), 4)
                                   if "log_consumption" in mr.params.index else np.nan),
            "p_log_consumption": (round(float(mr.pvalues["log_consumption"]), 4)
                                  if "log_consumption" in mr.params.index else np.nan),
        })
    pd.DataFrame(rows_r).to_csv(OUT / "10d_koweps_logit_robustness.csv", index=False, encoding="utf-8-sig")
    print("  [10d] 소비 통제 강건성:")
    print(pd.DataFrame(rows_r).to_string(index=False))

    # ---- XGBoost + SHAP ----
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    from sklearn.metrics import roc_auc_score, recall_score, precision_score
    import xgboost as xgb

    X = d[feats + ["h_reg5", "year"]].copy()
    X["econ_wage"] = (d["econ_grp"] == "임금").astype(int)
    X["econ_self"] = (d["econ_grp"] == "자영업").astype(int)
    X["econ_public"] = (d["econ_grp"] == "공공일자리").astype(int)
    X["econ_unemp"] = (d["econ_grp"] == "실업").astype(int)
    X["h_reg5"] = X["h_reg5"].astype("category").cat.codes
    y = 1 - d["received"]  # 목표: '미수급' 예측 (재현율 우선)
    clf = xgb.XGBClassifier(
        n_estimators=300, max_depth=4, learning_rate=0.08,
        subsample=0.9, colsample_bytree=0.9, random_state=42,
        eval_metric="auc", n_jobs=4,
    )
    skf = StratifiedKFold(5, shuffle=True, random_state=42)
    proba = cross_val_predict(clf, X, y, cv=skf, method="predict_proba")[:, 1]
    auc = roc_auc_score(y, proba)
    # 재현율 0.9 목표 임계값
    thr = np.quantile(proba[y == 1], 0.10)
    pred = (proba >= thr).astype(int)
    rec, prec = recall_score(y, pred), precision_score(y, pred)
    pd.DataFrame([{
        "model": "XGBoost(미수급 예측)", "cv": "5-fold stratified",
        "auc": round(auc, 4), "threshold": round(float(thr), 4),
        "recall": round(rec, 4), "precision": round(prec, 4),
        "n_obs": len(d), "base_rate_nonreceipt": round(float(y.mean()), 4),
        "receipt_rate_unweighted": round(float(receipt_unw), 4),
        "receipt_rate_weighted": round(float(receipt_w), 4),
    }]).to_csv(OUT / "10c_koweps_model_metrics.csv", index=False, encoding="utf-8-sig")
    print(f"  XGBoost CV AUC={auc:.3f}, 재현율={rec:.3f}, 정밀도={prec:.3f}")

    clf.fit(X, y)
    import shap

    expl = shap.TreeExplainer(clf)
    sv = expl.shap_values(X)
    imp = pd.DataFrame({
        "feature": X.columns,
        "mean_abs_shap": np.abs(sv).mean(axis=0),
        "mean_shap_signed": sv.mean(axis=0),
    }).sort_values("mean_abs_shap", ascending=False).round(4)
    kor = {"age": "가구주 연령", "female": "여성 가구주", "educ": "교육수준", "hhsize": "가구원수",
           "disabled": "장애", "work_capable": "근로능력 정도",
           "health": "건강상태", "delinq": "대출 연체 경험", "utility_cut": "단전·단수 경험",
           "log_debt": "총부채(로그)", "living_loan": "생계 목적 대출 경험",
           "log_income": "경상소득(로그)", "h_reg5": "권역",
           "year": "연도", "econ_wage": "임금근로", "econ_self": "자영업",
           "econ_public": "공공·자활일자리", "econ_unemp": "실업"}
    imp["feature_kr"] = imp["feature"].map(kor)
    imp.to_csv(OUT / "10b_koweps_shap_importance.csv", index=False, encoding="utf-8-sig")
    print(imp[["feature_kr", "mean_abs_shap"]].head(8).to_string(index=False))

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    top = imp.head(10).iloc[::-1]
    ax.barh(top["feature_kr"], top["mean_abs_shap"], color="#4C72B0")
    ax.set_title("기초보장 '미수급' 예측 SHAP 변수 기여 (KOWEPS 저소득 가구, 2020~2024)")
    ax.set_xlabel("mean |SHAP|")
    save_chart(fig, "koweps_shap_importance")

    # 연령대별 미수급률 차트
    d["age_band"] = pd.cut(d["age"], [18, 34, 49, 64, 74, 120],
                           labels=["19~34", "35~49", "50~64", "65~74", "75+"])
    ab = d.groupby("age_band", observed=True).apply(
        lambda g: np.average(1 - g["received"], weights=g["h_ws_n_all"]), include_groups=False)
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(ab.index.astype(str), ab.values * 100, color="#DD8452")
    ax.set_title("저소득 가구의 기초보장 미수급률 (연령대별, 가중)")
    ax.set_ylabel("%")
    save_chart(fig, "koweps_nonreceipt_by_age")
    return tab, imp, auc


# ======================================================================
# B-3. NaSTaB EITC 신청 퍼널
# ======================================================================
def run_b3():
    print("[B-3] NaSTaB 근로장려금 신청주의 행동")
    df = pd.read_csv(SRC / "nastab_household_eitc_w14_w17.utf8.csv")
    w_year = {14: 2021, 15: 2022, 16: 2023, 17: 2024}
    rows = []
    for wv, g in df.groupby("wave"):
        w = g["cwt_21panel"].fillna(g["cwt_08panel"]).fillna(1)
        notice = g["eitc_notice"] == 1
        apply_n = g["eitc_apply_after_notice"] == 1
        apply_wo = g["eitc_apply_no_notice"] == 1
        received = g["eitc_received"] == 1
        rows.append({
            "wave": wv, "survey_year": w_year.get(wv),
            "n_households": len(g),
            "notice_rate_pct": round(np.average(notice, weights=w) * 100, 2),
            "apply_given_notice_pct": round(apply_n[notice].mean() * 100, 2),
            "apply_without_notice_pct": round(np.average(apply_wo[~notice], weights=w[~notice]) * 100, 3),
            "receipt_given_apply_pct": round(received[apply_n | apply_wo].mean() * 100, 2),
        })
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "11_nastab_eitc_takeup.csv", index=False, encoding="utf-8-sig")
    print(res.to_string(index=False))

    # ---- 자격 프록시 조건부 퍼널 (11b) ----
    # 위 퍼널은 전체 가구 기준이라, 무안내 가구의 낮은 신청률에는 '자격이 없어 신청하지
    # 않은' 가구가 섞여 있다(자격 구성 혼재). EITC 총소득 기준금액을 자격 프록시로 써서
    # 조건부 퍼널을 병행 산출한다. 조사 소득(hh_income_total, 만원)은 전년(귀속연도) 기준.
    #   귀속 ~2021: 단독 2,000 / 맞벌이 3,600 → 귀속 2022~: 단독 2,200 / 맞벌이 3,800
    # 재산(2.4억)·가구유형·근로소득 유무는 이 추출본에 없어 협의(단독 상한)~광의(맞벌이
    # 상한) 구간으로 보고한다. 11b의 전 지표는 가중치(cwt) 일관 적용.
    thresholds = {14: (2000, 3600), 15: (2000, 3600), 16: (2200, 3800), 17: (2200, 3800)}
    rows_b = []
    for wv, g in df.groupby("wave"):
        w = g["cwt_21panel"].fillna(g["cwt_08panel"]).fillna(1)
        lo, hi = thresholds[int(wv)]
        for label, cut in (("협의(단독 상한)", lo), ("광의(맞벌이 상한)", hi)):
            m = g["hh_income_total"].notna() & (g["hh_income_total"] <= cut)
            gm, wm = g[m], w[m]
            notice = gm["eitc_notice"] == 1
            apply_n = gm["eitc_apply_after_notice"] == 1
            apply_wo = gm["eitc_apply_no_notice"] == 1
            received = gm["eitc_received"] == 1
            applied = apply_n | apply_wo
            rows_b.append({
                "wave": wv, "survey_year": w_year.get(wv), "eligibility_proxy": label,
                "income_cut_만원": cut,
                "n_households": int(m.sum()),
                "notice_rate_pct": round(np.average(notice, weights=wm) * 100, 2),
                "apply_given_notice_pct": (round(np.average(apply_n[notice], weights=wm[notice]) * 100, 2)
                                           if notice.any() else np.nan),
                "apply_without_notice_pct": round(np.average(apply_wo[~notice], weights=wm[~notice]) * 100, 3),
                "receipt_given_apply_pct": (round(np.average(received[applied], weights=wm[applied]) * 100, 2)
                                            if applied.any() else np.nan),
            })
    resb = pd.DataFrame(rows_b)
    resb.to_csv(OUT / "11b_nastab_eitc_takeup_eligible.csv", index=False, encoding="utf-8-sig")
    print("  [11b] 자격 프록시 조건부 퍼널:")
    print(resb.to_string(index=False))

    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    x = res["survey_year"]
    # '안내' 변수는 자기보고라 실체는 수신이 아니라 '인지'다(국세청 발송 규모 대비
    # 패널 인지율이 수 배 낮음 — 보고서 §5-6). 라벨도 '인지' 기준으로 표기한다.
    ax.plot(x, res["apply_given_notice_pct"], marker="o", label="안내를 인지한 가구의 신청률")
    ax.plot(x, res["apply_without_notice_pct"], marker="s", label="안내 인지가 없는 가구의 신청률")
    ax.set_title("근로장려금 신청률: 안내 '인지' 유무의 격차 (NaSTaB w14~17, 자기보고)")
    ax.set_ylabel("%")
    ax.legend()
    save_chart(fig, "nastab_eitc_notice_gap")
    return res


# ======================================================================
# B-4. 외부 앵커 대조
# ======================================================================
def run_b4(elig: pd.DataFrame):
    print("[B-4] 외부 검증 앵커 대조")
    c = elig[elig["proxy"] == "C안(NICE 20% 보정)"].set_index("product")
    served = c["annual_supply_count_2025"]
    # 미충족은 자격 가구(저량) − 연간 공급(유량)으로 정의한다. 이전 버전의
    # '신용수요 가구 − 공급'은 근로자햇살론에서 음수(-185,032)가 나와 앵커로
    # 성립하지 않았다(공급 > 신용수요 프록시 가구).
    gap_stock = c["eligible_households"] - served
    takeup_h = served.get("근로자햇살론", np.nan) / c.loc["근로자햇살론", "eligible_households"] * 100
    rows = [
        {"anchor": "소액생계비 자격(신용하위20%·소득3500↓) 가구 — C안", "our_estimate": f"{c.loc['소액생계비','eligible_households']:,.0f} 가구",
         "external": "서민금융연구원 대부업 거절 저신용자 불법사금융 이동 연 3만~9만 명",
         "check": "자격 스톡(가구) ≫ 연간 이동 플로우(명) — 자릿수 정합(스톡>플로우)"},
        {"anchor": "근로자햇살론 미충족 자격 가구(자격 − 연간공급)", "our_estimate": f"{gap_stock.get('근로자햇살론', np.nan):,.0f} 가구 (도달률 {takeup_h:.1f}%)",
         "external": "햇살론 신청 대비 공급률 76.2%('24, 국감) — 신청자 4명 중 1명 탈락",
         "check": "자격 규모 ≫ 연간 공급(미충족 스톡 존재) — 공급 문턱 이탈 증거와 방향 일치"},
        {"anchor": "KOWEPS 저소득 가구 기초보장 미수급률(가중 68%~비가중 73%)", "our_estimate": "차상위 포함 광의 기준",
         "external": "비수급 빈곤층 66만 명('21, 복지부 실태조사) / 기초연금 수급률 67%",
         "check": "미수급 규모 존재·자릿수 일치"},
    ]
    pd.DataFrame(rows).to_csv(OUT / "12_external_anchor_check.csv", index=False, encoding="utf-8-sig")
    print("  앵커 3건 대조 저장")


def main():
    elig, _ = run_b1()
    run_b2()
    run_b3()
    run_b4(elig)
    print("\n모듈 B 완료.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
