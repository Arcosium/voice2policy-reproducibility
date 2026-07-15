#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""포용이 상담신호 As-Is → To-Be 시뮬레이션.

목적: 포용이 앱이 모의 상담데이터 N건(미매칭 여부 포함)을 시도별로 축적했을 때,
예산 편성 지표가 얼마나 개선되는지를 실제 04_패널 데이터를 backbone 으로 추정한다.

정직성 원칙(설계서 §5·§9와 정합):
- 신호 정밀도(미매칭률 95% CI 폭)는 가정 없는 순수 통계(SE=√(p(1-p)/n)).
- 미충족수요 감소는 "프록시가 놓치는 수요 성분(hidden non-take-up)이 존재한다"는
  설계서의 핵심 전제 하에서 성립하는 조건부 결과. hidden 성분과 가중치는 명시된 가정이다.
- 결과는 전향적 시뮬레이션이며 관측 실적이 아니다. seed 고정으로 재현 가능.
산출: 4_분석결과/08_poyong_signal_asis_tobe.csv
"""
import csv, json, sys
from pathlib import Path
import numpy as np

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows cp949 콘솔에서 '—' 출력 크래시 방지

BASE = Path(__file__).resolve().parents[1]
PANEL = BASE / "4_분석결과" / "04_regional_demand_supply_panel.csv"
OUT = BASE / "4_분석결과"

rng = np.random.default_rng(20260708)

# --- 실제 패널 로드 ---
rows = list(csv.DictReader(open(PANEL, encoding="utf-8-sig")))
regions = [r["region_sido"] for r in rows]
demand = np.array([float(r["demand_index_0_1"]) for r in rows])        # 0..1 (수요 프록시)
supply_gap = np.array([float(r["supply_gap_index_0_1"]) for r in rows]) # 0..1 (공급 격차)
vuln = np.array([float(r["vulnerable_demand_proxy"]) for r in rows])    # 앱 이용 규모 프록시
G = len(regions)

def mm(x):
    lo, hi = x.min(), x.max()
    return (x - lo) / (hi - lo) if hi > lo else np.zeros_like(x)

# --- As-Is CGI: 0.65*수요 + 0.35*공급격차 (현행 파이프라인과 동일) ---
W_ASIS = (0.65, 0.35)
cgi_asis = W_ASIS[0] * demand + W_ASIS[1] * supply_gap

# --- 잠재 '진짜 미충족수요' (시뮬레이션 ground truth) ---
# 프록시가 구조적으로 놓치는 '보이지 않는 비수급'(hidden) = 공급격차가 크고 idiosyncratic.
# As-Is CGI 에 들어있지 않은 정보를 담도록 설계 → 신호가 있어야 드러난다.
hidden_raw = 0.6 * supply_gap + 0.4 * rng.uniform(0, 1, G)
hidden = mm(hidden_raw)
# 진짜 수요 = 수요 프록시(0.5) + 공급격차(0.2) + hidden(0.3)  → As-Is(0.65/0.35)는 hidden을 놓침
true_need = mm(0.50 * demand + 0.20 * supply_gap + 0.30 * hidden)
true_share = true_need / true_need.sum()

# 진짜 미매칭률: 상담자가 제도 매칭에 실패하는 비율. base + hidden 비례.
p_true = 0.20 + 0.35 * hidden          # 0.20~0.55, 전국 평균 ~0.33
# 앱 이용 분포: 취약계층 규모 비례
usage_share = vuln / vuln.sum()

# --- To-Be CGI 가중치(모듈 C 3성분): 수요0.50 + 신호0.30 + 공급격차0.20 ---
W_TOBE = dict(demand=0.50, signal=0.30, gap=0.20)

def alloc_share(cgi):
    c = np.clip(cgi, 0, None)
    return c / c.sum()

def misalloc(cgi):
    """오배분율 = 0.5*Σ|배분share - 진짜share| (0~1, '엉뚱한 곳으로 간 예산 비율')."""
    return 0.5 * np.abs(alloc_share(cgi) - true_share).sum()

mis_asis = misalloc(cgi_asis)          # As-Is 기준 오배분율

R = 2000  # 몬테카를로 반복
scenarios = [("도입", 1000), ("확산", 10000), ("정착", 50000)]

results = []
# As-Is 행
# NOTE: 감소 지표 컬럼은 '오배분율의 상대 감소'다((As-Is − To-Be)/As-Is).
# 이전 컬럼명(unmet_reduction_...)은 오배분율 감소와 별개의 '미충족수요 감소'로
# 읽힐 수 있어(동일 통계량의 이중 서술) misalloc_reduction 으로 바로잡았다.
results.append(dict(scenario="As-Is(신호없음)", N=0, n_min="—", n_mean="—",
                    ci_halfwidth_pp="—", signal_reliability="—",
                    misalloc_pct=round(mis_asis*100, 2),
                    misalloc_reduction_vs_asis_pct=0.0))

for name, N in scenarios:
    n_g = np.maximum(1, np.round(N * usage_share)).astype(int)
    ci_list, mis_list = [], []
    for _ in range(R):
        unmatched = rng.binomial(n_g, p_true)
        p_hat = unmatched / n_g
        se = np.sqrt(np.clip(p_hat*(1-p_hat), 1e-9, None) / n_g)
        ci_half = 1.96 * se                      # 95% CI 반폭 (region별)
        ci_list.append(np.average(ci_half, weights=usage_share))  # 이용가중 평균
        signal_idx = mm(p_hat)
        cgi_tobe = (W_TOBE["demand"]*demand + W_TOBE["signal"]*signal_idx + W_TOBE["gap"]*supply_gap)
        mis_list.append(misalloc(cgi_tobe))
    ci_mean = float(np.mean(ci_list))
    mis_mean = float(np.mean(mis_list))
    reliability = 1 - ci_mean / 0.5          # CI반폭을 최대0.5로 정규화한 신뢰도(0~1)
    red = (mis_asis - mis_mean) / mis_asis * 100
    results.append(dict(scenario=f"To-Be·{name}", N=N,
                        n_min=int(n_g.min()), n_mean=int(round(n_g.mean())),
                        ci_halfwidth_pp=round(ci_mean*100, 2),
                        signal_reliability=round(reliability, 3),
                        misalloc_pct=round(mis_mean*100, 2),
                        misalloc_reduction_vs_asis_pct=round(red, 1)))

# 저장
fields = ["scenario","N","n_min","n_mean","ci_halfwidth_pp","signal_reliability","misalloc_pct","misalloc_reduction_vs_asis_pct"]
with open(OUT/"08_poyong_signal_asis_tobe.csv","w",encoding="utf-8-sig",newline="") as f:
    w=csv.DictWriter(f, fieldnames=fields); w.writeheader()
    for r in results: w.writerow(r)

# As-Is vs To-Be '새로 발견된 사각지대' (5만건 기준 순위 변화 예시)
n_g = np.maximum(1, np.round(50000*usage_share)).astype(int)
p_hat = rng.binomial(n_g, p_true)/n_g
cgi_tobe = W_TOBE["demand"]*demand + W_TOBE["signal"]*mm(p_hat) + W_TOBE["gap"]*supply_gap
rank_asis = (-cgi_asis).argsort().argsort()+1
rank_tobe = (-cgi_tobe).argsort().argsort()+1
movers=sorted(zip(regions, rank_asis, rank_tobe, p_true), key=lambda x: x[1]-x[2], reverse=True)

print("=== 시나리오 표 ===")
for r in results:
    print(r)
print("\n전국 평균 진짜 미매칭률 p_true = %.3f" % p_true.mean())
print("As-Is 오배분율 = %.2f%%" % (mis_asis*100))
print("\n=== 순위 상승(신호로 새로 부각된 사각지대) TOP5 [5만건] ===")
for name,ra,rt,pt in movers[:5]:
    if ra-rt>0: print(f"  {name}: As-Is {ra}위 → To-Be {rt}위 (진짜 미매칭률 {pt:.2f})")
print("\nsaved:", OUT/"08_poyong_signal_asis_tobe.csv")
