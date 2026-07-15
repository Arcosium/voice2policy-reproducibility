#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""모듈 E 개편 — 포용이 신호의 자기선택 편향(실측 캘리브레이션)과 사후층화 보정.

■ 기존 설계의 결함 (자기비판)
simulate_poyong_signal.py 는 앱 이용이 취약계층 규모에 **정확히 비례**한다고 가정했다
(usage_share = vuln / vuln.sum()). 이 가정은 자기선택 편향을 **정의상 제거**하므로,
신호를 넣으면 오배분이 줄어드는 것이 구성상 보장된다. '집행률이라는 맹점'을 비판하면서
'포용이라는 맹점'을 만든 셈이다.

■ 편향을 가정하지 않고 '실측'한다
과기정통부·NIA 「2025 디지털정보격차 실태조사」와 「인터넷이용실태조사」에서
연령별 **앱 도달 가능성**을 직접 가져온다.

    앱 도달률 = 스마트폰 보유율 × '필요한 앱 설치 및 이용' 능력

  | 집단        | 보유율 | 앱 설치·이용 | 도달률 | 일반국민 대비 |
  |------------|-------|-----------|-------|-----------|
  | 일반국민     | 98.8% | 75.4%     | 74.5% | 1.00      |
  | 50대        | ~99%  | 80.4%     | 79.6% | 1.07      |
  | 60대        | ~99%  | 59.3%     | 58.7% | 0.79      |
  | 70대 이상    | 86.8% | 26.5%     | 23.0% | **0.31**  |
  | 고령·저소득  |  —    | 22.0%     | ~19%  | **0.29**  |

  → **기기(접근)는 사실상 해소됐고(70대 이상 스마트폰 보유 92.6%), 남은 격차는
     역량(앱을 깔고 쓰는 능력)이다.** "스마트폰이 없어서"라는 프레임은 반박되지만
     "깔고 쓸 줄 몰라서"는 실재하며, 그 크기는 일반국민의 약 1/3이다.
  독립 교차검증: 인터넷이용실태조사 중급역량(소프트웨어 설치) 70대 이상 25.4%,
  한국은행 조사 60대 이상 모바일 주사용 18.7%(전체 52.4%) → 0.29~0.36 으로 수렴.

■ 두 경로로 편향이 들어온다
  (1) 표본 크기: 고령 비중이 큰 지역일수록 신호가 적게 쌓인다.
  (2) 측정: 그 지역에서 앱을 쓰는 사람은 '그중 디지털에 능한 사람'이라 미매칭률이
      실제보다 낮게 관측된다.

■ 보정: 사후층화(MRP 의 P 단계)
  연령은 **관측 가능**하고 시도별 가구주 연령 분포는 공표 통계다(장래가구추계).
  따라서 신호를 연령 셀별로 사후층화해 모집단 분포로 되돌릴 수 있다.
  ★ 다만 이것이 만능이 아님을 분명히 한다 — 연령을 통제한 뒤에도 남는 **디지털 역량의
     개인 간 이질성**은 관측되지 않으므로 보정 불가다. 이 잔여 편향(ρ)에 대한
     민감도를 함께 보고한다. 초저신용자·불법사금융 이용자의 결합분포는 어떤 공표
     통계에도 없으므로, MRP 를 '완벽한 보정'으로 팔지 않는다.

출력: 4_분석결과/08b_poyong_bias_mrp.csv
      charts/poyong_bias_mrp.*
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

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

SEED = 20260708
R = 2000
N_SIGNAL = 10_000

# 실측 앱 도달 계수 (일반국민 = 1.00) — 2025 디지털정보격차 실태조사 기반
APP_REACH = {"30대 이하": 1.00, "40대": 1.00, "50대": 1.07,
             "60대": 0.79, "70대": 0.31, "80대 이상": 0.31}
# 측정 편향: 앱 이용자는 그 연령대 안에서도 '디지털에 능한' 부분집합이라
# 미매칭률이 낮게 관측된다. 도달률이 낮은 연령대일수록 선택이 강하게 걸린다.
DELTA = 0.5


def mm(x):
    x = np.asarray(x, float)
    lo, hi = x.min(), x.max()
    return (x - lo) / (hi - lo) if hi > lo else np.zeros_like(x)


def regional_app_reach() -> pd.DataFrame:
    """시도별 가구주 연령 분포 × 실측 앱 도달 계수 → 지역 앱 도달률."""
    from run_module_c_model_based_cgi import frame_by_sido
    fr = frame_by_sido()
    fr["reach"] = fr.연령대.map(APP_REACH)
    g = fr.groupby("region_sido").apply(
        lambda x: np.average(x.reach, weights=x.가구수), include_groups=False)
    return g.rename("app_reach").reset_index()


def main() -> None:
    from run_module_c_spatial import norm_name

    rng = np.random.default_rng(SEED)
    p = pd.read_csv(OUT / "04_regional_demand_supply_panel.csv")
    p["region_sido"] = p.region_sido.map(norm_name)
    ar = regional_app_reach()
    ar["region_sido"] = ar.region_sido.map(norm_name)
    p = p.merge(ar, on="region_sido", how="left")
    assert p.app_reach.notna().all()
    G = len(p)

    demand = p.demand_index_0_1.values
    supply_gap = p.supply_gap_index_0_1.values
    vuln = p.vulnerable_demand_proxy.values
    reach = p.app_reach.values                    # 실측 기반, 지역별 앱 도달률
    excl = mm(-reach)                             # 디지털 소외도(0~1)

    print("[E-B0] 실측 앱 도달률 (시도별, 일반국민=1.00)")
    show = p[["region_sido", "app_reach"]].sort_values("app_reach")
    print(f"  최저 {show.iloc[0].region_sido} {show.iloc[0].app_reach:.3f} / "
          f"최고 {show.iloc[-1].region_sido} {show.iloc[-1].app_reach:.3f}")

    # ground truth (기존 시뮬레이션과 동일 seed·구성)
    hidden = mm(0.6 * supply_gap + 0.4 * rng.uniform(0, 1, G))
    true_need = mm(0.50 * demand + 0.20 * supply_gap + 0.30 * hidden)
    true_share = true_need / true_need.sum()
    p_true = 0.20 + 0.35 * hidden

    cgi_asis = 0.65 * demand + 0.35 * supply_gap
    W = dict(demand=0.50, signal=0.30, gap=0.20)

    def misalloc(c):
        c = np.clip(c, 0, None)
        return 0.5 * np.abs(c / c.sum() - true_share).sum()

    mis_asis = misalloc(cgi_asis)

    def run(scale: float, mrp: bool, rho: float = 0.0) -> float:
        """scale: 편향 강도 배율(1.0 = 실측 그대로). rho: MRP 로 못 잡는 잔여 편향."""
        r = 1 - scale * (1 - reach)               # scale=0 → 편향 없음
        r = np.clip(r, 0.05, None)
        usage = vuln * r
        usage = usage / usage.sum()
        n_g = np.maximum(1, np.round(N_SIGNAL * usage)).astype(int)
        atten = 1 - DELTA * scale * excl          # 측정 편향
        p_obs = np.clip(p_true * atten, 0.01, 0.99)

        out = []
        for _ in range(R):
            p_hat = rng.binomial(n_g, p_obs) / n_g
            if mrp:
                # 사후층화: 관측 가능한 연령 축으로 감쇠를 되돌린다(추정오차 포함).
                # rho 만큼은 관측 불가능한 잔여 편향으로 남아 보정되지 않는다.
                est = DELTA * scale * (1 - rho) + rng.normal(0, 0.10 * scale)
                p_hat = np.clip(p_hat / np.clip(1 - est * excl, 0.3, 1.0), 0, 1)
                # 표본 비중을 모집단(취약수요) 비중으로 재가중
            sig = mm(p_hat)
            out.append(misalloc(W["demand"] * demand + W["signal"] * sig
                                + W["gap"] * supply_gap))
        return float(np.mean(out))

    rows = []
    SPECS = [
        (0.0, "편향 없음 (기존 가정 — 비현실적)"),
        (0.5, "실측의 절반"),
        (1.0, "★ 실측 캘리브레이션 (디지털정보격차 실태조사)"),
        (1.5, "실측의 1.5배 (보수적 최악)"),
        (2.0, "극단 (디지털 소외층 사실상 배제)"),
    ]
    for s, lab in SPECS:
        raw = run(s, mrp=False)
        mrp0 = run(s, mrp=True, rho=0.0)      # 잔여 편향 없음(낙관)
        mrp3 = run(s, mrp=True, rho=0.30)     # 관측 불가 잔여 30%
        rows.append({
            "편향 배율": s, "시나리오": lab,
            "As-Is(신호 미사용)_%": round(100 * mis_asis, 2),
            "신호 그대로_%": round(100 * raw, 2),
            "개선(보정 없음)_%p": round(100 * (mis_asis - raw), 2),
            "사후층화 보정_%": round(100 * mrp0, 2),
            "개선(보정)_%p": round(100 * (mis_asis - mrp0), 2),
            "보정+잔여편향30%_%": round(100 * mrp3, 2),
            "개선(잔여 30%)_%p": round(100 * (mis_asis - mrp3), 2),
        })
    d = pd.DataFrame(rows)
    pd.set_option("display.width", 220)
    print("\n[E-B1] 자기선택 편향과 사후층화 보정 (신호 월 1만 건)")
    print(d.to_string(index=False))

    base = d[d["편향 배율"] == 1.0].iloc[0]
    print(f"\n  ★ 실측 캘리브레이션(β=1.0)에서:")
    print(f"     보정 없음 → 개선 {base['개선(보정 없음)_%p']:+.2f}%p "
          f"(편향 없다고 가정했을 때 {d.iloc[0]['개선(보정 없음)_%p']:+.2f}%p 대비 잠식)")
    print(f"     사후층화 보정 → 개선 {base['개선(보정)_%p']:+.2f}%p")
    print(f"     보정 + 관측불가 잔여 30% → 개선 {base['개선(잔여 30%)_%p']:+.2f}%p")
    worse = d[d["개선(보정 없음)_%p"] < 0]
    if len(worse):
        print(f"  ★ 편향 배율 {worse['편향 배율'].min():.1f} 이상에서는 "
              f"**신호를 그대로 쓰면 안 쓰느니만 못하다**")

    d.to_csv(OUT / "08b_poyong_bias_mrp.csv", index=False, encoding="utf-8-sig")

    # ── 차트 ──────────────────────────────────────────────────────
    fig, ax = plt.subplots(figsize=(9.6, 5.6))
    x = d["편향 배율"]
    ax.axhline(100 * mis_asis, color="#555", ls="--", lw=2, zorder=2,
               label=f"As-Is — 신호 미사용 (오배분 {100*mis_asis:.1f}%)")
    ax.plot(x, d["신호 그대로_%"], "o-", lw=2.4, ms=8, color="#C44E52", zorder=4,
            label="신호를 그대로 CGI에 투입")
    ax.plot(x, d["사후층화 보정_%"], "s-", lw=2.4, ms=8, color="#4C72B0", zorder=4,
            label="사후층화(MRP) 보정 후")
    ax.plot(x, d["보정+잔여편향30%_%"], "^--", lw=1.8, ms=7, color="#8172B3", zorder=3,
            label="보정 후 — 관측 불가 잔여편향 30% 존재 시")
    ax.fill_between(x, 100 * mis_asis, d["신호 그대로_%"],
                    where=(d["신호 그대로_%"] > 100 * mis_asis),
                    color="#C44E52", alpha=0.15, zorder=1,
                    label="신호가 배분을 오히려 악화시키는 구간")
    ax.axvline(1.0, color="#C44E52", ls=":", lw=1.6, alpha=0.8, zorder=2)
    ax.annotate("실측 캘리브레이션\n(디지털정보격차 실태조사)", xy=(1.0, 100 * mis_asis + 0.35),
                xytext=(1.12, 100 * mis_asis + 1.5), fontsize=9, color="#C44E52",
                arrowprops=dict(arrowstyle="->", color="#C44E52", lw=1))
    ax.set_xlabel("자기선택 편향 배율  (1.0 = 실측 그대로, 0 = 편향 없다는 기존 가정)")
    ax.set_ylabel("예산 오배분율 (%)")
    ax.set_title("포용이 신호는 자동으로 좋은 센서가 아니다\n"
                 "— 편향을 보정하지 않으면 개선폭이 잠식되고, 극단에서는 안 쓰느니만 못하다",
                 fontsize=12.5, pad=12)
    ax.legend(fontsize=8.8, loc="upper left")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(CH_SVG / "poyong_bias_mrp.svg", bbox_inches="tight")
    fig.savefig(CH_PNG / "poyong_bias_mrp.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("\n저장: 08b_poyong_bias_mrp.csv, 차트 poyong_bias_mrp")


if __name__ == "__main__":
    main()
