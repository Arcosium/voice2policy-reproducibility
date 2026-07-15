#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 C 확장 — 사각지대 지수(CGI)의 공간 구조와 2×2 매트릭스.

설계서 4장 모듈 C 구현(확장):
  C-1  Moran's I 전역 공간 자기상관 검정 (17개 시도 인접행렬, 순열검정)
  C-2  LISA(국지 모란) 사분면 — 사각지대의 지리적 군집(High-High) 식별
  C-3  공급접근성 × CGI 2×2 매트릭스 — '접근성만 보면 우수, 도달 관점에선 사각'
       (설계서의 집행률×도달률 매트릭스를, 세부사업 집행 데이터 미확보에 따라
        접근성×CGI로 대체 — 해석 수위 조정)

입력: 4_분석결과/04_regional_demand_supply_panel.csv, 05_cgi_rankings.csv
출력: 13_moran_lisa.csv, 14_quadrant_matrix.csv, charts/*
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

# 17개 시도 행정 인접(제주-전남은 해상 연결로 처리 — Cliff & Ord 관행)
ADJ = {
    "서울특별시": ["경기도", "인천광역시"],
    "부산광역시": ["울산광역시", "경상남도"],
    "대구광역시": ["경상북도", "경상남도"],
    "인천광역시": ["서울특별시", "경기도"],
    "광주광역시": ["전라남도"],
    "대전광역시": ["충청남도", "충청북도", "세종특별자치시"],
    "울산광역시": ["부산광역시", "경상남도", "경상북도"],
    "세종특별자치시": ["대전광역시", "충청남도", "충청북도"],
    "경기도": ["서울특별시", "인천광역시", "강원특별자치도", "충청남도", "충청북도"],
    "강원특별자치도": ["경기도", "충청북도", "경상북도"],
    "충청북도": ["경기도", "강원특별자치도", "충청남도", "세종특별자치시", "대전광역시", "경상북도", "전북특별자치도"],
    "충청남도": ["경기도", "충청북도", "세종특별자치시", "대전광역시", "전북특별자치도"],
    "전북특별자치도": ["충청남도", "충청북도", "경상북도", "경상남도", "전라남도"],
    "전라남도": ["전북특별자치도", "광주광역시", "경상남도", "제주특별자치도"],
    "경상북도": ["강원특별자치도", "충청북도", "전북특별자치도", "경상남도", "대구광역시", "울산광역시"],
    "경상남도": ["부산광역시", "울산광역시", "대구광역시", "경상북도", "전북특별자치도", "전라남도"],
    "제주특별자치도": ["전라남도"],
}


def norm_name(s: str) -> str:
    alias = {"강원도": "강원특별자치도", "전라북도": "전북특별자치도", "제주도": "제주특별자치도"}
    return alias.get(s, s)


def build_w(regions: list[str]) -> np.ndarray:
    n = len(regions)
    W = np.zeros((n, n))
    idx = {r: i for i, r in enumerate(regions)}
    for r, nbrs in ADJ.items():
        if r not in idx:
            continue
        for nb in nbrs:
            if nb in idx:
                W[idx[r], idx[nb]] = 1.0
    # 행 표준화
    rs = W.sum(axis=1, keepdims=True)
    rs[rs == 0] = 1
    return W / rs


def morans_i(x: np.ndarray, W: np.ndarray, n_perm: int = 9999, seed: int = 42):
    z = x - x.mean()
    n = len(x)
    s0 = W.sum()
    I = (n / s0) * (z @ W @ z) / (z @ z)
    rng = np.random.default_rng(seed)
    perm = np.empty(n_perm)
    for k in range(n_perm):
        zp = rng.permutation(z)
        perm[k] = (n / s0) * (zp @ W @ zp) / (zp @ zp)
    p = (np.sum(perm >= I) + 1) / (n_perm + 1) if I > perm.mean() else (np.sum(perm <= I) + 1) / (n_perm + 1)
    return I, p, perm.mean()


def lisa(x: np.ndarray, W: np.ndarray, n_perm: int = 9999, seed: int = 42):
    z = (x - x.mean()) / x.std()
    lag = W @ z
    Ii = z * lag
    rng = np.random.default_rng(seed)
    n = len(x)
    ps = np.zeros(n)
    for i in range(n):
        others = np.delete(np.arange(n), i)
        sim = np.empty(n_perm)
        wi = W[i, others]
        for k in range(n_perm):
            zp = rng.permutation(z[others])
            sim[k] = z[i] * (wi @ zp)
        ps[i] = (np.sum(np.abs(sim) >= abs(Ii[i])) + 1) / (n_perm + 1)
    quad = np.where((z > 0) & (lag > 0), "High-High",
             np.where((z < 0) & (lag < 0), "Low-Low",
             np.where((z > 0) & (lag <= 0), "High-Low", "Low-High")))
    return Ii, ps, quad, lag


def fdr_bh(p: np.ndarray) -> np.ndarray:
    """Benjamini-Hochberg 보정 p값.

    LISA 는 17개 시도를 동시에 검정하므로 미보정 p값을 그대로 쓰면
    우연히 유의해지는 지역이 나온다(family-wise error). 국지 군집 주장은
    반드시 다중비교 보정 후에 해야 한다 — Anselin(1995), Caldas de Castro
    & Singer(2006) 권고.
    """
    p = np.asarray(p, dtype=float)
    n = len(p)
    order = np.argsort(p)
    ranked = p[order] * n / (np.arange(n) + 1)
    # 단조성 강제(뒤에서부터 누적 최소값)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(n)
    out[order] = np.clip(ranked, 0, 1)
    return out


def cgi_weight_moran_sensitivity(panel: pd.DataFrame, W: np.ndarray) -> pd.DataFrame:
    """CGI 가중치를 바꿔가며 전역 Moran's I 를 재검정한다.

    목적은 '유의해지는 가중치를 찾아 채택하는 것'이 아니라 그 반대다.
    수요지수(I=0.245, p=0.044)는 공간 군집이 뚜렷하고 공급부족지수
    (I=-0.151, p=0.313)는 공간 구조가 없으므로, 수요 비중을 올리면
    CGI 의 Moran p값은 기계적으로 내려간다. 즉 p값은 가중치의 함수이며,
    p값을 기준으로 가중치를 고르면 그것은 명세 탐색(specification search)
    이다. 본 표는 그 의존성을 투명하게 공개하기 위한 것이고, 본문 CGI 는
    분석 착수 시점에 정한 (0.65, 0.35) 를 그대로 유지한다 — 보고서 §6-4.
    """
    d = panel["demand_index_0_1"].values.astype(float)
    s = panel["supply_gap_index_0_1"].values.astype(float)
    regions = panel["region_sido"].tolist()
    rows = []
    for wd in [0.50, 0.60, 0.65, 0.70, 0.80, 0.90, 1.00]:
        cgi = 100 * (wd * d + (1 - wd) * s)
        I, p, _ = morans_i(cgi, W)
        # 같은 가중치에서 LISA 국지 군집이 다중비교 보정 후 살아남는지도 함께 본다.
        # 전역 p 는 가중치로 움직일 수 있지만 국지 군집은 그렇지 않다는 것이 핵심.
        _, ps, _, _ = lisa(cgi, W)
        padj = fdr_bh(ps)
        survivors = [regions[i] for i in np.where(padj < 0.05)[0]]
        rows.append({
            "수요지수_가중치": wd,
            "공급부족지수_가중치": round(1 - wd, 2),
            "morans_I": round(I, 4),
            "p_value_perm": round(p, 4),
            "유의(5%)": p < 0.05,
            "유의(10%)": p < 0.10,
            "LISA_FDR5%_생존지역수": len(survivors),
            "LISA_FDR5%_생존지역": ",".join(survivors) if survivors else "없음",
            "본문_채택": wd == 0.65,
        })
    return pd.DataFrame(rows)


def main():
    panel = pd.read_csv(OUT / "04_regional_demand_supply_panel.csv")
    panel["region_sido"] = panel["region_sido"].map(norm_name)
    regions = panel["region_sido"].tolist()
    W = build_w(regions)
    assert (W.sum(axis=1) > 0).all(), "인접행렬에 고립 지역 존재"

    print("[C-1] Moran's I 전역 검정")
    rows = []
    for var, label in [("cgi_score_0_100", "CGI(사각지대 지수)"),
                       ("demand_index_0_1", "수요 지수"),
                       ("supply_gap_index_0_1", "공급부족 지수"),
                       ("access_points_per_100k_proxy", "접근성(10만명당 접근점)")]:
        I, p, e = morans_i(panel[var].values.astype(float), W)
        rows.append({"variable": label, "morans_I": round(I, 4), "expected_I": round(e, 4),
                     "p_value_perm": round(p, 4), "n_perm": 9999})
        print(f"  {label}: I={I:.4f}, p={p:.4f}")

    print("[C-2] LISA 국지 군집 (17개 동시검정 → BH-FDR 보정)")
    x = panel["cgi_score_0_100"].values.astype(float)
    Ii, ps, quad, lag = lisa(x, W)
    p_adj = fdr_bh(ps)
    li = pd.DataFrame({
        "region_sido": regions, "cgi": x.round(2), "spatial_lag_cgi_z": lag.round(3),
        "local_I": Ii.round(3), "p_value": ps.round(4), "quadrant": quad,
        "significant_10pct": ps < 0.10,
        "p_value_fdr_bh": p_adj.round(4),
        "significant_fdr_5pct": p_adj < 0.05,
    }).sort_values("local_I", ascending=False)
    n_raw = int((ps < 0.05).sum())
    n_adj = int((p_adj < 0.05).sum())
    print(f"  미보정 5% 유의: {n_raw}개 지역 → BH-FDR 보정 후: {n_adj}개 지역")

    print("[C-2b] CGI 가중치별 전역 Moran's I 민감도 (p-해킹 방지용 투명 공개)")
    wsens = cgi_weight_moran_sensitivity(panel, W)
    print(wsens.to_string(index=False))

    print("[C-3] 접근성 × CGI 2×2 매트릭스")
    med_acc = panel["access_points_per_100k_proxy"].median()
    med_cgi = panel["cgi_score_0_100"].median()
    q = panel.copy()
    q["access_high"] = q["access_points_per_100k_proxy"] >= med_acc
    q["cgi_high"] = q["cgi_score_0_100"] >= med_cgi
    q["quadrant"] = np.select(
        [q.access_high & q.cgi_high, q.access_high & ~q.cgi_high,
         ~q.access_high & q.cgi_high, ~q.access_high & ~q.cgi_high],
        ["접근성高·사각지대大 (전달 비효율)", "접근성高·사각지대小 (양호)",
         "접근성低·사각지대大 (최우선 개입)", "접근성低·사각지대小 (관찰)"],
        default="기타")
    # 경계 민감성 플래그: 중위수 분할 특성상 컷 근처(±5%) 지역은 접근점 1~2개
    # 증감으로 사분면이 바뀔 수 있다(예: 경북이 접근성 중위값 그 자체, 전북과의
    # 차이 0.007). 해석 시 주의하도록 명시 컬럼으로 남긴다 — 보고서 §6-3.
    q["boundary_sensitive"] = (
        ((q["access_points_per_100k_proxy"] - med_acc).abs() / med_acc < 0.05)
        | ((q["cgi_score_0_100"] - med_cgi).abs() / med_cgi < 0.05)
    )
    quad_out = q[["region_sido", "access_points_per_100k_proxy", "cgi_score_0_100",
                  "vulnerable_demand_proxy", "quadrant", "boundary_sensitive"]].sort_values("cgi_score_0_100", ascending=False)

    pd.DataFrame(rows).to_csv(OUT / "13_moran_global.csv", index=False, encoding="utf-8-sig")
    li.to_csv(OUT / "13_moran_lisa.csv", index=False, encoding="utf-8-sig")
    wsens.to_csv(OUT / "13b_cgi_weight_moran_sensitivity.csv", index=False, encoding="utf-8-sig")
    quad_out.to_csv(OUT / "14_quadrant_matrix.csv", index=False, encoding="utf-8-sig")
    print(li.head(6).to_string(index=False))
    print(quad_out.groupby("quadrant")["region_sido"].apply(list).to_string())

    # 차트: 모란 산점도
    z = (x - x.mean()) / x.std()
    fig, ax = plt.subplots(figsize=(7, 6))
    colors = {"High-High": "#C44E52", "Low-Low": "#4C72B0", "High-Low": "#DD8452", "Low-High": "#55A868"}
    for i, r in enumerate(regions):
        ax.scatter(z[i], lag[i], c=colors[quad[i]], s=60)
        ax.annotate(r.replace("특별자치", "").replace("광역시", "").replace("특별시", "").replace("도", "")
                    if len(r) > 4 else r, (z[i], lag[i]), fontsize=8, xytext=(4, 3), textcoords="offset points")
    ax.axhline(0, color="gray", lw=0.6)
    ax.axvline(0, color="gray", lw=0.6)
    ax.set_xlabel("CGI (표준화)")
    ax.set_ylabel("인접지역 평균 CGI (공간시차)")
    I0 = rows[0]["morans_I"]; p0 = rows[0]["p_value_perm"]
    ax.set_title(f"CGI 모란 산점도 — Moran's I={I0:.3f} (순열 p={p0:.3f})")
    fig.savefig(CH_SVG / "moran_scatter.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "moran_scatter.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # 차트: 2×2 매트릭스
    fig, ax = plt.subplots(figsize=(7.5, 6))
    qc = {"접근성高·사각지대大 (전달 비효율)": "#C44E52", "접근성高·사각지대小 (양호)": "#55A868",
          "접근성低·사각지대大 (최우선 개입)": "#8172B2", "접근성低·사각지대小 (관찰)": "#64B5CD"}
    for _, r in q.iterrows():
        ax.scatter(r["access_points_per_100k_proxy"], r["cgi_score_0_100"],
                   c=qc[r["quadrant"]], s=np.sqrt(r["vulnerable_demand_proxy"]) / 8, alpha=0.85)
        nm = r["region_sido"].replace("특별자치", "").replace("광역시", "").replace("특별시", "")
        ax.annotate(nm, (r["access_points_per_100k_proxy"], r["cgi_score_0_100"]),
                    fontsize=8, xytext=(5, 3), textcoords="offset points")
    ax.axvline(med_acc, color="gray", ls="--", lw=0.8)
    ax.axhline(med_cgi, color="gray", ls="--", lw=0.8)
    ax.set_xlabel("공급 접근성 (수요 10만명당 접근점 수)")
    ax.set_ylabel("CGI (사각지대 지수)")
    ax.set_title("공급 접근성 × 사각지대 2×2 매트릭스 (원 크기=취약수요 규모)")
    handles = [plt.Line2D([0], [0], marker="o", color="w", markerfacecolor=c, markersize=8, label=k)
               for k, c in qc.items()]
    ax.legend(handles=handles, fontsize=8, loc="upper right")
    fig.savefig(CH_SVG / "quadrant_matrix.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "quadrant_matrix.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("차트 저장: moran_scatter, quadrant_matrix")
    print("모듈 C 확장 완료.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
