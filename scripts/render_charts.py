#!/usr/bin/env python3
"""Render analysis charts (SVG for charts/, PNG for charts_docx/) from analysis CSVs.

run_contest_analysis.py 가 CSV 산출 후 자동 호출한다. 단독 실행도 가능:
    python3 scripts/render_charts.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "4_분석결과"
PROCESSED = BASE / "2_수정데이터"
CHARTS_SVG = OUT / "charts"
CHARTS_PNG = OUT / "charts_docx"

# 팔레트 (dataviz 검증 통과: CVD ΔE 37.7, amber 는 저대비라 직접 레이블 동반)
BLUE = "#2a78d6"
BLUE_DARK = "#104281"
RED = "#e34948"
AMBER = "#eda100"
INK = "#0b0b0b"
INK_2 = "#52514e"
GRID = "#e5e7eb"

def _korean_font_family() -> str:
    """설치된 한글 지원 폰트 중 사용 가능한 첫 패밀리를 고른다.

    (matplotlib 은 .ttc 컬렉션에서 첫 face 만 등록하므로 KR face 가 없을 수 있음)
    """
    from matplotlib import font_manager as fm

    available = {f.name for f in fm.fontManager.ttflist}
    for cand in ("Noto Sans CJK KR", "Noto Sans CJK JP", "NanumGothic", "Malgun Gothic"):
        if cand in available:
            return cand
    return "sans-serif"


plt.rcParams.update(
    {
        "font.family": _korean_font_family(),
        "axes.unicode_minus": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK_2,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "text.color": INK,
        "svg.fonttype": "none",
    }
)


def read_csv_rows(name: str) -> list[dict[str, str]]:
    with (OUT / name).open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(fig: plt.Figure, stem: str) -> None:
    CHARTS_SVG.mkdir(parents=True, exist_ok=True)
    CHARTS_PNG.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS_SVG / f"{stem}.svg", format="svg", bbox_inches="tight", pad_inches=0.25)
    fig.savefig(CHARTS_PNG / f"{stem}.png", format="png", dpi=160, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)


def style_axes(ax: plt.Axes, xgrid: bool = True) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if xgrid:
        ax.xaxis.grid(True, color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)


def hbar(
    stem: str,
    title: str,
    labels: list[str],
    values: list[float],
    value_fmt,
    xlabel: str,
    subtitle: str | None = None,
) -> None:
    fig, ax = plt.subplots(figsize=(9.0, 0.42 * len(labels) + 1.7))
    y = range(len(labels))[::-1]
    ax.barh(list(y), values, height=0.62, color=BLUE, zorder=3)
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels, fontsize=10.5)
    ax.set_xlabel(xlabel, fontsize=10)
    # F6(a): 값 레이블이 우측에서 잘리지 않도록 x축에 여유를 준다.
    vmax = max(values) if values else 1.0
    ax.set_xlim(0, vmax * 1.22)
    for yi, v in zip(y, values):
        ax.text(v + vmax * 0.015, yi, value_fmt(v), va="center", ha="left", fontsize=9.5, color=INK_2)
    ax.set_title(title, fontsize=14, fontweight="bold", loc="left", pad=30 if subtitle else 10)
    if subtitle:
        ax.text(0, 1.03, subtitle, transform=ax.transAxes, fontsize=9, color=INK_2, va="bottom")
    style_axes(ax)
    save(fig, stem)


def chart_budget() -> None:
    rows = [r for r in read_csv_rows("01_supply_budget_by_year.csv") if r["year"] == "2026"]
    rows.sort(key=lambda r: -float(r["related_budget_억원"]))
    top = [r for r in rows if float(r["related_budget_억원"]) > 0][:10]
    hbar(
        "budget_2026_top_ministries",
        "2026 포용 관련 예산 상위 부처",
        [r["ministry"] for r in top],
        [float(r["related_budget_억원"]) for r in top],
        lambda v: f"{v:,.0f}억",
        "위양성 제외 후 관련 예산 (억원)",
        subtitle="열린재정 정책 키워드 검색 결과에서 여유자금 예치·행정경비 등 위양성 제외 후 집계",
    )


def chart_kinfa_annual() -> None:
    rows = read_csv_rows("02_kinfa_supply_timeseries.csv")
    annual: dict[str, float] = {}
    for r in rows:
        year = str(r["year_month"])[:4]
        annual[year] = annual.get(year, 0.0) + int(r["support_amount_krw"])
    years = sorted(annual)
    vals = [annual[y] / 1e12 for y in years]  # 조원
    fig, ax = plt.subplots(figsize=(9.0, 4.6))
    colors = [BLUE_DARK if annual[y] == max(annual.values()) else BLUE for y in years]
    ax.bar(years, vals, width=0.62, color=colors, zorder=3)
    # F6(c): y축 눈금 표시
    ax.yaxis.set_major_locator(MaxNLocator(5))
    ax.set_ylabel("연간 공급액 (조원)", fontsize=10)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    # 최고점(피크) 직접 레이블
    peak_year = max(years, key=lambda y: annual[y])
    peak_val = annual[peak_year] / 1e12
    ax.annotate(
        f"최고 {peak_val:.2f}조 ({peak_year})",
        xy=(years.index(peak_year), peak_val),
        xytext=(0, 8),
        textcoords="offset points",
        ha="center",
        fontsize=9.5,
        fontweight="bold",
        color=INK,
    )
    # 2026 부분연도 주석
    if "2026" in years:
        i = years.index("2026")
        ax.annotate(
            "1~6월",
            xy=(i, annual["2026"] / 1e12),
            xytext=(0, 6),
            textcoords="offset points",
            ha="center",
            fontsize=9,
            color=INK_2,
        )
        labels = [y if y != "2026" else "2026*" for y in years]
        ax.set_xticks(range(len(years)))
        ax.set_xticklabels(labels, fontsize=9.5)
        ax.text(0, -0.16, "* 2026년은 6월까지의 부분연도 실적", transform=ax.transAxes, fontsize=9, color=INK_2)
    ax.set_ylim(0, max(vals) * 1.18)
    ax.set_title("서민금융(미소금융·햇살론) 연도별 공급액", fontsize=14, fontweight="bold", loc="left", pad=30)
    ax.text(0, 1.03, "금융위원회 서민금융지원실적 OpenAPI, 2015.1~2026.6 누적", transform=ax.transAxes, fontsize=9, color=INK_2, va="bottom")
    save(fig, "kinfa_annual_amount")


def chart_cgi_top10() -> None:
    rows = read_csv_rows("05_cgi_rankings.csv")[:10]
    hbar(
        "cgi_top10",
        "Coverage Gap Index 상위 10개 시도",
        [r["region_sido"] for r in rows],
        [float(r["cgi_score_0_100"]) for r in rows],
        lambda v: f"{v:.1f}",
        "CGI (0-100) = 100 × (0.65×수요지수 + 0.35×공급부족지수)",
    )


def cgi_band(score: float) -> tuple[str, str]:
    if score >= 45:
        return "우선 개입 (CGI ≥ 45)", RED
    if score >= 33:
        return "관찰 강화 (33 ≤ CGI < 45)", AMBER
    return "상시 관리 (CGI < 33)", BLUE


def chart_scatter() -> None:
    rows = read_csv_rows("04_regional_demand_supply_panel.csv")
    fig, ax = plt.subplots(figsize=(9.4, 6.2))
    seen_bands: set[str] = set()
    pts = []
    for r in rows:
        x = float(r["vulnerable_demand_proxy"]) / 10000  # 만명
        y = float(r["access_points_per_100k_proxy"])
        band, color = cgi_band(float(r["cgi_score_0_100"]))
        label = band if band not in seen_bands else None
        seen_bands.add(band)
        ax.scatter(x, y, s=64, color=color, edgecolors="white", linewidths=1.2, zorder=3, label=label)
        pts.append((x, y, r["region_sido"]))
    # F6(b): 지역 레이블 겹침 방지 — 가까운 점들의 레이블을 위/아래로 분산
    xr = max(p[0] for p in pts) - min(p[0] for p in pts)
    yr = max(p[1] for p in pts) - min(p[1] for p in pts)
    placed: list[tuple[float, float]] = []
    for x, y, name in sorted(pts, key=lambda p: (p[0], p[1])):
        dx, dy, ha = xr * 0.012, 0.0, "left"
        for i in range(1, 6):
            cand = (x + dx, y + dy)
            if all(abs(cand[0] - px) > xr * 0.055 or abs(cand[1] - py) > yr * 0.045 for px, py in placed):
                break
            dy = (yr * 0.05) * ((i + 1) // 2) * (1 if i % 2 else -1)
        placed.append((x + dx, y + dy))
        ax.annotate(name.replace("특별자치도", "").replace("특별자치시", "").replace("광역시", "").replace("특별시", ""),
                    xy=(x, y), xytext=(x + dx, y + dy), fontsize=9, color=INK, va="center", ha=ha)
    # F6(b): 양 축 눈금·레이블
    ax.xaxis.set_major_locator(MaxNLocator(6))
    ax.yaxis.set_major_locator(MaxNLocator(6))
    ax.tick_params(labelsize=9.5)
    ax.set_xlabel("취약 수요 프록시 (만 명, 상한 추정치)", fontsize=10)
    ax.set_ylabel("수요 프록시 10만 명당 접근점 수", fontsize=10)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_xlim(left=-xr * 0.04)
    # F6(b): 3색 의미 범례
    handles, labels_ = ax.get_legend_handles_labels()
    severity = ["우선 개입", "관찰 강화", "상시 관리"]
    order = sorted(range(len(labels_)), key=lambda i: next(k for k, s_ in enumerate(severity) if labels_[i].startswith(s_)))
    ax.legend([handles[i] for i in order], [labels_[i] for i in order], title="CGI 구간", fontsize=9, title_fontsize=9,
              loc="upper right", frameon=True, edgecolor=GRID)
    ymax = max(p[1] for p in pts)
    ax.set_ylim(0, ymax * 1.12)
    ax.set_title("지역별 수요 규모와 서민금융 접근성", fontsize=14, fontweight="bold", loc="left", pad=30)
    ax.text(0, 1.03, "우측 하단(수요 大·접근성 低)일수록 사각지대 가능성", transform=ax.transAxes, fontsize=9, color=INK_2, va="bottom")
    fig.tight_layout()
    save(fig, "demand_access_scatter")


def chart_low_access() -> None:
    rows = read_csv_rows("04_regional_demand_supply_panel.csv")
    rows.sort(key=lambda r: float(r["access_points_per_100k_proxy"]))
    low = rows[:10]
    hbar(
        "low_access_density",
        "수요 프록시 10만 명당 접근점이 낮은 지역",
        [f"{r['region_sido']} (CGI {float(r['cgi_score_0_100']):.1f})" for r in low],
        [float(r["access_points_per_100k_proxy"]) for r in low],
        lambda v: f"{v:.2f}",
        "접근점 수 / 수요 프록시 10만 명",
    )


def chart_reallocation() -> None:
    rows = read_csv_rows("06_reallocation_simulation.csv")
    amount_col = next(c for c in rows[0] if c.startswith("example_allocation"))
    # F6(d): 배분 비중(=배분액과 동일 순서) 내림차순 정렬
    rows.sort(key=lambda r: -float(r["recommended_pool_share_pct"]))
    top = rows[:10]
    hbar(
        "reallocation_top10",
        "재배분 시뮬레이션 상위 10개 시도 (배분 비중 기준)",
        [r["region_sido"] for r in top],
        [float(r["recommended_pool_share_pct"]) for r in top],
        lambda v: f"{v:.1f}%",
        "권고 배분 비중 (%) — 가중치: CGI × 수요 프록시",
        subtitle="금액 환산은 가정(풀 = 위양성 제외 후 2026 관련 예산의 10%)하의 예시값 — 06 CSV 참조",
    )


def chart_center_timeline() -> None:
    """서민금융통합지원센터 누적 개소 연혁 (자체 구축 개소연월 데이터).

    범례의 확정/추정 건수는 CSV의 `개소연월_확정여부` 컬럼에서 산출한다(하드코딩 금지).
    누적 곡선은 '현재 운영 명부' 기준이라 폐쇄·이전 이력은 반영되지 않는다 —
    진흥원 연혁상 50개소 달성(2020.1)과 명부 누적치가 어긋날 수 있어 각주로 명시한다.
    """
    path = PROCESSED / "kinfa_center_opening_dates.utf8.csv"
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    rows.sort(key=lambda r: r["개소연월"])
    xs = [float(r["개소연월"][:4]) + (float(r["개소연월"][5:7]) - 0.5) / 12 for r in rows]
    ys = list(range(1, len(rows) + 1))
    confirmed = [str(r["개소연월_확정여부"]).startswith("확정") for r in rows]
    n_conf = sum(confirmed)
    n_est = len(rows) - n_conf

    fig, ax = plt.subplots(figsize=(10.2, 5.0))
    ax.step(xs, ys, where="post", color=BLUE, lw=1.4, zorder=2)
    ax.scatter([x for x, c in zip(xs, confirmed) if c], [y for y, c in zip(ys, confirmed) if c],
               s=26, color=BLUE, zorder=3, label=f"확정(보도 근거) {n_conf}곳")
    ax.scatter([x for x, c in zip(xs, confirmed) if not c], [y for y, c in zip(ys, confirmed) if not c],
               s=32, color=RED, marker="^", zorder=4, label=f"구간 추정 중앙값 {n_est}곳")
    for x, label in [(2014 + 10.5 / 12, "부천(1호)"), (2016 + 8.5 / 12, "서금원 출범"),
                     (2018 + 10.5 / 12, "김포(44호)"), (2020 + 0.5 / 12, "50개소 달성(연혁)")]:
        ax.axvline(x, color=INK_2, lw=0.8, ls=":", zorder=1)
        ax.annotate(label, xy=(x, 0), xytext=(x - 0.07, len(rows) * 0.72),
                    rotation=90, fontsize=8.5, color=INK_2, ha="right", va="bottom")
    ax.set_ylabel("누적 개소 수")
    ax.set_title("서민금융통합지원센터 누적 개소 연혁 (보도자료 전수 수집, 2014.11~2026.6)",
                 fontsize=12, pad=10)
    ax.set_ylim(0, len(rows) + 3)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    style_axes(ax, xgrid=False)
    ax.legend(loc="lower right", frameon=True, framealpha=0.9, fontsize=9)
    fig.text(0.01, -0.03,
             "* 현재 운영 명부 기준 누적(폐쇄·이전 미반영). 부산 수영(2026.6)은 지부 개편 신설 — 연혁상 50개소 달성은 2020.1.",
             fontsize=8.5, color=INK_2)
    save(fig, "center_opening_timeline")
    plt.close(fig)


def main() -> None:
    chart_budget()
    chart_kinfa_annual()
    chart_cgi_top10()
    chart_scatter()
    chart_low_access()
    chart_reallocation()
    chart_center_timeline()


if __name__ == "__main__":
    main()
