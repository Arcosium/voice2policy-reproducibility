#!/usr/bin/env python3
"""Run the finance contest analysis pipeline."""

from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "1_원본데이터"
PROCESSED = BASE / "2_수정데이터"
OUT = BASE / "4_분석결과"

SHORT_TO_FULL = {
    "서울": "서울특별시",
    "부산": "부산광역시",
    "대구": "대구광역시",
    "인천": "인천광역시",
    "광주": "광주광역시",
    "대전": "대전광역시",
    "울산": "울산광역시",
    "세종": "세종특별자치시",
    "경기": "경기도",
    "강원": "강원특별자치도",
    "충북": "충청북도",
    "충남": "충청남도",
    "전북": "전북특별자치도",
    "전남": "전라남도",
    "경북": "경상북도",
    "경남": "경상남도",
    "제주": "제주특별자치도",
}
REGIONS = list(SHORT_TO_FULL.values())

# 통계 원천에 실존하는 구(舊) 행정구역 명칭 -> 현행 명칭 명시 매핑.
# (기존 접두 2글자 fallback 은 "전라북도"를 전라남도로 오매핑하는 버그가 있어 제거함)
OLD_NAME_ALIASES = {
    "강원도": "강원특별자치도",
    "전라북도": "전북특별자치도",
    "제주도": "제주특별자치도",
    "세종시": "세종특별자치시",
    "세종특별시": "세종특별자치시",
}

# CGI 기본 가중치 (수요지수, 공급부족지수) — 정책 판단값. 민감도는 07 산출물 참조.
CGI_WEIGHTS = (0.65, 0.35)
CGI_SENSITIVITY_SCENARIOS = [(0.5, 0.5), (0.65, 0.35), (0.7, 0.3)]

# 재배분 시뮬레이션 풀 가정: 위양성 제외 후 2026년 관련 예산의 10%.
# (법정·의무지출 비중을 감안한 보수적 재량 집행수단 가정 — 보고서 §5 근거 서술 참조)
REALLOC_POOL_RATIO = 0.10


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def num(value: Any) -> float:
    if value is None:
        return 0.0
    text = str(value).strip().replace(",", "")
    if text in {"", "-", "nan", "None"}:
        return 0.0
    try:
        return float(text)
    except ValueError:
        print(f"[warn] num(): 숫자로 해석 불가한 값 {text!r} -> 0.0 처리")
        return 0.0


def normalize_region(value: str | None) -> str | None:
    """시도명 정규화. 미확인 명칭은 None (조용한 오매핑 대신 명시적 탈락)."""
    if not value:
        return None
    text = value.strip()
    if not text or text in {"전국", "계", "소계", "합계"}:
        return None
    if text in REGIONS:
        return text
    if text in OLD_NAME_ALIASES:
        return OLD_NAME_ALIASES[text]
    first = text.split()[0]
    if first in SHORT_TO_FULL:
        return SHORT_TO_FULL[first]
    if first in REGIONS:
        return first
    if first in OLD_NAME_ALIASES:
        return OLD_NAME_ALIASES[first]
    return None


def minmax(values: dict[str, float]) -> dict[str, float]:
    vals = list(values.values())
    lo = min(vals) if vals else 0.0
    hi = max(vals) if vals else 0.0
    if math.isclose(lo, hi):
        return {k: 0.0 for k in values}
    return {k: (v - lo) / (hi - lo) for k, v in values.items()}


def rank01(values: dict[str, float]) -> dict[str, float]:
    """0~1 순위 정규화(동순위 평균). min-max 와 달리 단일 극단값이 스케일을
    왜곡하지 않는다 — 접근점 1개인 울산이 공급부족지수 1.0 을 단독 견인하는
    문제의 민감도 점검용(07 산출물)."""
    items = sorted(values.items(), key=lambda kv: kv[1])
    n = len(items)
    if n <= 1:
        return {k: 0.0 for k in values}
    ranks: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and math.isclose(items[j + 1][1], items[i][1]):
            j += 1
        avg = (i + j) / 2
        for k in range(i, j + 1):
            ranks[items[k][0]] = avg / (n - 1)
        i = j + 1
    return ranks


def extract_openapi_items(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    body = data.get("response", {}).get("body", data.get("body", {}))
    items = body.get("items", {}).get("item", [])
    if isinstance(items, dict):
        return [items]
    return list(items or [])


# ---------------------------------------------------------------------------
# 예산 키워드 위양성(false positive) 제외 규칙.
# 키워드(서민/금융/채무/신용/복지/기초생활/주거급여/청년/노인/장애/자활/취약) 검색은
# 정책 취지와 무관한 사업을 다수 포착한다. 아래 규칙에 걸린 사업은 "관련 예산"에서
# 제외하되, 제외 전 원시 합계는 참고 컬럼으로 함께 보존한다.
# 각 규칙: (규칙명, 사업명 연결 문자열(부처+프로그램+단위+세부)에 대한 부분일치 토큰들)
BUDGET_EXCLUSION_RULES: list[tuple[str, tuple[str, ...]]] = [
    # 국고·기금 여유자금을 금융기관에 예치하는 자금운용 항목 (정책 지출이 아님)
    ("국고 여유자금 예치", ("여유자금", "금융기관예치")),
    # 기금·회계 간 내부 이전 (이중계상 방지)
    ("기금·회계 간 전출", ("기금간거래", "전출")),
    # 부처·공단의 행정 운영경비
    ("행정 운영경비", ("기본경비", "인건비", "기관운영", "기타경비", "청사임차", "사업운영비", "기금운영비", "행정효율화")),
    # 공무원·군·경찰 등 정부부문 내부 인력 복지 (대국민 포용정책 아님)
    ("정부부문 내부복지·시설", ("공무원", "장병", "군인", "국군", "경찰복지", "해양경찰", "관사", "후생복지", "신축", "리모델링")),
    # 국제기구 출연·ODA·국제협력
    ("국제협력·ODA", ("ODA", "국제금융", "녹색기후", "G20", "국제협력", "국제환경", "금융중심지", "금융협력", "국제금융센터")),
    # 산업·시장 금융 등 취약계층 포용금융과 무관한 금융 사업
    ("산업·시장금융(비포용)", ("녹색금융", "녹색정책금융", "원전", "신재생에너지", "무역보험", "우체국", "스포츠산업", "예술산업", "문화콘텐츠", "관광산업", "관광사업체", "사학진흥", "사립학교", "산업기반신용보증", "전력산업", "산업금융지원")),
    # 키워드 문자열 오탐 (장애물/항공장애표시등/보안취약점/동물복지 등)
    ("키워드 오탐(R&D·기타)", ("장애물", "장애표시", "전자파", "취약점", "저류댐", "반도체", "위성", "동물복지", "동물보호", "확정채무", "명예회복", "나노인프라")),
]


def classify_budget_program(row: dict[str, str]) -> str | None:
    """위양성 제외 규칙에 걸리면 규칙명을, 관련 예산이면 None 을 반환."""
    joined = " ".join(
        row.get(col, "") or ""
        for col in ("OFFC_NM", "PGM_NM", "ACTV_NM", "SACTV_NM")
    )
    for rule_name, tokens in BUDGET_EXCLUSION_RULES:
        if any(token in joined for token in tokens):
            return rule_name
    return None


def analyze_budget() -> dict[str, Any]:
    rows = read_csv(PROCESSED / "openfiscal_expenditure_program_budget_policy_keywords_2024_2026.csv")
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    seen_programs: set[tuple[str, ...]] = set()
    identity_cols = [
        "FSCL_YY",
        "OFFC_NM",
        "FLD_NM",
        "SECT_NM",
        "FSCL_NM",
        "PGM_NM",
        "ACTV_NM",
        "SACTV_NM",
        "BZ_CLS_NM",
        "FIN_DE_EP_NM",
    ]
    exclusion_totals_2026: defaultdict[str, float] = defaultdict(float)
    related_programs_2026: list[tuple[float, str, str]] = []
    for row in rows:
        program_key = tuple(row.get(col, "") for col in identity_cols)
        if program_key in seen_programs:
            continue
        seen_programs.add(program_key)
        year = row.get("FSCL_YY", "")
        ministry = row.get("OFFC_NM", "")
        key = (year, ministry)
        amount = num(row.get("Y_YY_DFN_MEDI_KCUR_AMT")) or num(row.get("Y_YY_MEDI_KCUR_AMT"))
        excluded_rule = classify_budget_program(row)
        grouped.setdefault(
            key,
            {
                "year": year,
                "ministry": ministry,
                "related_program_count": 0,
                "related_budget_thousand_krw": 0.0,
                "related_budget_억원": 0.0,
                "keyword_raw_program_count": 0,
                "keyword_raw_budget_억원_참고": 0.0,
            },
        )
        grouped[key]["keyword_raw_program_count"] += 1
        grouped[key]["keyword_raw_budget_억원_참고"] += amount / 100000
        if excluded_rule is None:
            grouped[key]["related_program_count"] += 1
            grouped[key]["related_budget_thousand_krw"] += amount
            if year == "2026":
                related_programs_2026.append((amount / 100000, ministry, row.get("SACTV_NM") or row.get("ACTV_NM") or row.get("PGM_NM") or ""))
        elif year == "2026":
            exclusion_totals_2026[excluded_rule] += amount / 100000

    out = []
    for item in grouped.values():
        item["related_budget_thousand_krw"] = round(item["related_budget_thousand_krw"], 0)
        item["related_budget_억원"] = round(item["related_budget_thousand_krw"] / 100000, 2)
        item["keyword_raw_budget_억원_참고"] = round(item["keyword_raw_budget_억원_참고"], 2)
        out.append(item)
    out.sort(key=lambda r: (r["year"], -float(r["related_budget_thousand_krw"])))
    write_csv(
        OUT / "01_supply_budget_by_year.csv",
        out,
        ["year", "ministry", "related_program_count", "related_budget_thousand_krw", "related_budget_억원", "keyword_raw_program_count", "keyword_raw_budget_억원_참고"],
    )
    related_programs_2026.sort(reverse=True)
    return {
        "rows": out,
        "related_2026_억원": round(sum(float(r["related_budget_억원"]) for r in out if r["year"] == "2026"), 2),
        "raw_2026_억원": round(sum(float(r["keyword_raw_budget_억원_참고"]) for r in out if r["year"] == "2026"), 2),
        "exclusion_totals_2026": dict(sorted(exclusion_totals_2026.items(), key=lambda kv: -kv[1])),
        "top_related_programs_2026": related_programs_2026[:15],
    }

def analyze_kinfa_supply() -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    for item in extract_openapi_items(RAW / "fsc_kinfa_microcredit_result_201501_202612.latest.json"):
        outputs.append(
            {
                "year_month": item.get("basYm"),
                "program_group": "미소금융",
                "product": "미소금융",
                "support_count": int(num(item.get("lnCcnt"))),
                "support_amount_krw": int(num(item.get("lnAmt"))),
            }
        )
    for item in extract_openapi_items(RAW / "fsc_kinfa_sunshine_loan_result_201501_202612.latest.json"):
        outputs.append(
            {
                "year_month": item.get("basYm"),
                "program_group": item.get("grnPrdCtg") or "햇살론",
                "product": item.get("grnPrdNm") or "햇살론",
                "support_count": int(num(item.get("grnCcnt"))),
                "support_amount_krw": int(num(item.get("grnAmt"))),
            }
        )
    outputs.sort(key=lambda r: (str(r["year_month"]), str(r["program_group"]), str(r["product"])))
    write_csv(OUT / "02_kinfa_supply_timeseries.csv", outputs, ["year_month", "program_group", "product", "support_count", "support_amount_krw"])
    return outputs


def analyze_products() -> list[dict[str, Any]]:
    rows = read_csv(PROCESSED / "fsc_kinfa_ordinary_finance_products.latest.csv")
    latest = max((row.get("basYm", "") for row in rows), default="")
    # prdCtg 는 숫자 코드('1','2')라 그대로 쓰면 의미가 없다.
    # 같은 행의 prdNm(상품분류명, 예: 대출상품)을 코드별 명칭으로 매핑해 사용한다.
    ctg_names: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        code = row.get("prdCtg", "") or "미분류"
        name = (row.get("prdNm") or "").strip()
        if name and name != "-":
            ctg_names[code][name] += 1
    ctg_label = {code: names.most_common(1)[0][0] for code, names in ctg_names.items()}
    counter: Counter[tuple[str, str, str, str]] = Counter()
    for row in rows:
        if row.get("basYm") != latest:
            continue
        code = row.get("prdCtg", "") or "미분류"
        counter[(ctg_label.get(code, code), row.get("usge", "") or "미분류", row.get("trgt", "") or "미기재", row.get("irtCtg", "") or "미기재")] += 1
    out = [
        {"basYm": latest, "product_category": k[0], "usage": k[1], "target": k[2], "interest_type": k[3], "product_count": v}
        for k, v in counter.items()
    ]
    out.sort(key=lambda r: -int(r["product_count"]))
    write_csv(OUT / "03_policy_product_catalog_summary.csv", out, ["basYm", "product_category", "usage", "target", "interest_type", "product_count"])
    return out


def load_basic_livelihood() -> dict[str, float]:
    rows = read_csv(PROCESSED / "kosis_basic_livelihood_recipients_total_sido_DT_11714_N001_2001_2024.csv")
    grouped: defaultdict[str, float] = defaultdict(float)
    for row in rows:
        # ITM_NM 은 일반수급자 / 시설수급자 / 계 3종이 함께 들어 있다.
        # "계" 행만 집계해야 하며, 전부 합산하면 계×2 (2배 집계 버그)가 된다.
        if row.get("PRD_DE") != "2024" or row.get("ITM_NM") != "계":
            continue
        region = normalize_region(row.get("C1_NM"))
        if region:
            grouped[region] += num(row.get("DT"))
    return dict(grouped)


def load_near_poverty() -> dict[str, float]:
    rows = read_csv(PROCESSED / "kosis_near_poverty_single_parent_recipients_by_qualification_sido_DT_452001_B002_2019_2024.csv")
    grouped: defaultdict[str, float] = defaultdict(float)
    for row in rows:
        if row.get("PRD_DE") != "2024" or row.get("C1_NM") not in {"계", "전체", ""}:
            continue
        region = normalize_region(row.get("C2_NM"))
        if region:
            grouped[region] += num(row.get("DT"))
    return dict(grouped)


def load_households() -> tuple[dict[str, float], dict[str, float]]:
    rows = read_csv(PROCESSED / "kosis_projected_households_by_householder_age_size_sido_DT_1BZ0506_2000_2052.csv")
    total: dict[str, float] = {}
    one_person: dict[str, float] = {}
    for row in rows:
        if row.get("PRD_DE") != "2026" or row.get("C2_NM") != "합계":
            continue
        region = normalize_region(row.get("C1_NM"))
        if not region:
            continue
        if row.get("ITM_NM") == "계":
            total[region] = num(row.get("DT"))
        elif row.get("ITM_NM") == "1인":
            one_person[region] = num(row.get("DT"))
    return total, one_person


def load_elderly_living_alone() -> dict[str, float]:
    rows = read_csv(PROCESSED / "mohw_elderly_living_alone_by_age_sido_20241231.utf8.csv")
    if not rows:
        return {}
    year_col = "연도" if "연도" in rows[0] else "기준년도"
    region_col = "시도" if "시도" in rows[0] else next(iter(rows[0]))
    latest = sorted({row.get(year_col, "") for row in rows})[-1]
    grouped: defaultdict[str, float] = defaultdict(float)
    for row in rows:
        if row.get(year_col) != latest:
            continue
        region = normalize_region(row.get(region_col))
        if not region:
            continue
        for key, value in row.items():
            if key not in {year_col, region_col}:
                grouped[region] += num(value)
    return dict(grouped)


def count_access_points(path: Path) -> dict[str, int]:
    grouped: Counter[str] = Counter()
    for row in read_csv(path):
        region = normalize_region(row.get("지역") or row.get("구분"))
        if region:
            grouped[region] += 1
    return dict(grouped)


def analyze_regional_gap() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    basic = load_basic_livelihood()
    near = load_near_poverty()
    households, one_person = load_households()
    elderly = load_elderly_living_alone()
    centers = count_access_points(PROCESSED / "kinfa_integrated_support_centers_20251231.utf8.csv")
    branches = count_access_points(PROCESSED / "kinfa_microcredit_branches_20251231.utf8.csv")

    vulnerable: dict[str, float] = {}
    access_density: dict[str, float] = {}
    panel: list[dict[str, Any]] = []
    for region in REGIONS:
        vulnerable_proxy = basic.get(region, 0.0) + near.get(region, 0.0) + elderly.get(region, 0.0) + one_person.get(region, 0.0) * 0.25
        access_points = centers.get(region, 0) + branches.get(region, 0)
        vulnerable[region] = vulnerable_proxy
        access_density[region] = access_points / vulnerable_proxy * 100000 if vulnerable_proxy else 0.0
        panel.append(
            {
                "region_sido": region,
                "basic_livelihood_recipients_2024": round(basic.get(region, 0.0), 0),
                "near_poverty_single_parent_recipients_2024": round(near.get(region, 0.0), 0),
                "elderly_living_alone_latest": round(elderly.get(region, 0.0), 0),
                "projected_households_2026": round(households.get(region, 0.0), 0),
                "projected_one_person_households_2026": round(one_person.get(region, 0.0), 0),
                "vulnerable_demand_proxy": round(vulnerable_proxy, 2),
                "kinfa_integrated_centers": centers.get(region, 0),
                "kinfa_microcredit_branches": branches.get(region, 0),
                "access_points": access_points,
                "access_points_per_100k_proxy": round(access_density[region], 4),
            }
        )

    demand_index = minmax(vulnerable)
    access_index = minmax(access_density)
    rankings: list[dict[str, Any]] = []
    for row in panel:
        region = str(row["region_sido"])
        supply_gap = 1.0 - access_index.get(region, 0.0)
        cgi = 100 * (CGI_WEIGHTS[0] * demand_index.get(region, 0.0) + CGI_WEIGHTS[1] * supply_gap)
        row["demand_index_0_1"] = round(demand_index.get(region, 0.0), 4)
        row["supply_gap_index_0_1"] = round(supply_gap, 4)
        row["cgi_score_0_100"] = round(cgi, 2)
        rankings.append(
            {
                "rank": 0,
                "region_sido": region,
                "cgi_score_0_100": round(cgi, 2),
                "vulnerable_demand_proxy": row["vulnerable_demand_proxy"],
                "access_points": row["access_points"],
                "access_points_per_100k_proxy": row["access_points_per_100k_proxy"],
            }
        )
    panel.sort(key=lambda r: str(r["region_sido"]))
    rankings.sort(key=lambda r: -float(r["cgi_score_0_100"]))
    for idx, row in enumerate(rankings, start=1):
        row["rank"] = idx

    write_csv(OUT / "04_regional_demand_supply_panel.csv", panel, ["region_sido", "basic_livelihood_recipients_2024", "near_poverty_single_parent_recipients_2024", "elderly_living_alone_latest", "projected_households_2026", "projected_one_person_households_2026", "vulnerable_demand_proxy", "kinfa_integrated_centers", "kinfa_microcredit_branches", "access_points", "access_points_per_100k_proxy", "demand_index_0_1", "supply_gap_index_0_1", "cgi_score_0_100"])
    write_csv(OUT / "05_cgi_rankings.csv", rankings, ["rank", "region_sido", "cgi_score_0_100", "vulnerable_demand_proxy", "access_points", "access_points_per_100k_proxy"])
    sensitivity = analyze_cgi_sensitivity(demand_index, access_index, vulnerable, access_density)
    pc_rows = analyze_cgi_per_capita(panel)
    return panel, rankings, sensitivity, pc_rows


def analyze_cgi_per_capita(panel: list[dict[str, Any]]) -> None:
    """인구보정 CGI (07b).

    기본 CGI의 수요지수는 취약수요의 '절대 규모' min-max라 인구가 큰 시도가 상위를
    차지한다(총량 배분 관점). 보완 지표로 수요를 장래가구추계(2026) 가구수 대비
    비율로 바꾼 인구보정 CGI를 병행 산출한다(밀도 개입 관점). 공급부족지수는
    이미 10만 명당 비율 기반이므로 그대로 쓴다. 가중치는 기본안(0.65, 0.35)과 동일.
    """
    demand_rate = {
        str(r["region_sido"]): float(r["vulnerable_demand_proxy"]) / float(r["projected_households_2026"])
        for r in panel
        if float(r["projected_households_2026"] or 0) > 0
    }
    rate_index = minmax(demand_rate)
    rows: list[dict[str, Any]] = []
    for r in panel:
        region = str(r["region_sido"])
        supply_gap = float(r["supply_gap_index_0_1"])
        cgi_pc = 100 * (CGI_WEIGHTS[0] * rate_index.get(region, 0.0) + CGI_WEIGHTS[1] * supply_gap)
        rows.append(
            {
                "region_sido": region,
                "vulnerable_per_100_households": round(demand_rate.get(region, 0.0) * 100, 2),
                "demand_rate_index_0_1": round(rate_index.get(region, 0.0), 4),
                "supply_gap_index_0_1": round(supply_gap, 4),
                "cgi_per_capita_0_100": round(cgi_pc, 2),
                "cgi_absolute_0_100": r["cgi_score_0_100"],
            }
        )
    rows.sort(key=lambda x: -float(x["cgi_per_capita_0_100"]))
    abs_rank = {r["region_sido"]: i for i, r in enumerate(sorted(rows, key=lambda x: -float(x["cgi_absolute_0_100"])), start=1)}
    for idx, row in enumerate(rows, start=1):
        row["rank_per_capita"] = idx
        row["rank_absolute"] = abs_rank[row["region_sido"]]
        row["rank_shift_abs_to_pc"] = abs_rank[row["region_sido"]] - idx
    write_csv(
        OUT / "07b_cgi_per_capita.csv",
        rows,
        ["rank_per_capita", "region_sido", "vulnerable_per_100_households", "demand_rate_index_0_1",
         "supply_gap_index_0_1", "cgi_per_capita_0_100", "cgi_absolute_0_100", "rank_absolute",
         "rank_shift_abs_to_pc"],
    )
    return rows


def analyze_cgi_sensitivity(
    demand_index: dict[str, float],
    access_index: dict[str, float],
    raw_demand: dict[str, float] | None = None,
    raw_access: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """CGI 가중치 민감도: (수요, 공급부족) 가중치 3안에 대한 점수·순위 안정성.

    추가로 min-max 대신 순위(rank) 정규화를 쓴 기본 가중치(0.65, 0.35) CGI 를
    병행 산출한다 — 접근점 1개인 울산 같은 정수 소표본 극단값이 min-max 스케일을
    왜곡하는 문제의 민감도 점검(컬럼 cgi_w65_35_rank_norm / rank_w65_35_rank_norm).
    """
    out: list[dict[str, Any]] = []
    scenario_ranks: dict[str, dict[str, int]] = {}
    for w_demand, w_gap in CGI_SENSITIVITY_SCENARIOS:
        tag = f"w{int(w_demand * 100)}_{int(w_gap * 100)}"
        scored = sorted(
            (
                (
                    100 * (w_demand * demand_index.get(region, 0.0) + w_gap * (1.0 - access_index.get(region, 0.0))),
                    region,
                )
                for region in demand_index
            ),
            reverse=True,
        )
        scenario_ranks[tag] = {region: idx for idx, (_, region) in enumerate(scored, start=1)}
        scenario_ranks[tag + "_score"] = {region: round(score, 2) for score, region in scored}  # type: ignore[misc]
    base_tag = f"w{int(CGI_WEIGHTS[0] * 100)}_{int(CGI_WEIGHTS[1] * 100)}"
    tags = [f"w{int(a * 100)}_{int(b * 100)}" for a, b in CGI_SENSITIVITY_SCENARIOS]

    rank_scores: dict[str, float] = {}
    rank_ranks: dict[str, int] = {}
    if raw_demand is not None and raw_access is not None:
        dr = rank01(raw_demand)
        ar = rank01(raw_access)
        scored_rank = sorted(
            ((100 * (CGI_WEIGHTS[0] * dr[r] + CGI_WEIGHTS[1] * (1.0 - ar[r])), r) for r in dr),
            reverse=True,
        )
        rank_scores = {r: round(s, 2) for s, r in scored_rank}
        rank_ranks = {r: i for i, (_, r) in enumerate(scored_rank, start=1)}

    for region in sorted(scenario_ranks[base_tag], key=lambda r: scenario_ranks[base_tag][r]):
        row: dict[str, Any] = {"region_sido": region}
        ranks = []
        for tag in tags:
            row[f"cgi_{tag}"] = scenario_ranks[tag + "_score"][region]
            row[f"rank_{tag}"] = scenario_ranks[tag][region]
            ranks.append(scenario_ranks[tag][region])
        row["rank_min"] = min(ranks)
        row["rank_max"] = max(ranks)
        row["rank_spread"] = max(ranks) - min(ranks)
        row["always_top5"] = "Y" if max(ranks) <= 5 else ""
        if rank_ranks:
            row["cgi_w65_35_rank_norm"] = rank_scores.get(region, "")
            row["rank_w65_35_rank_norm"] = rank_ranks.get(region, "")
        out.append(row)
    fields = ["region_sido"]
    for tag in tags:
        fields += [f"cgi_{tag}", f"rank_{tag}"]
    fields += ["rank_min", "rank_max", "rank_spread", "always_top5"]
    if rank_ranks:
        fields += ["cgi_w65_35_rank_norm", "rank_w65_35_rank_norm"]
    write_csv(OUT / "07_cgi_sensitivity.csv", out, fields)
    return out


def analyze_reallocation(
    rankings: list[dict[str, Any]],
    related_budget_2026_억원: float,
    pc_rows: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """재배분 시뮬레이션.

    - 1차 산출물은 배분 비중(%)이다.
    - 금액 컬럼은 "예시 배분액"이며, 풀 = 위양성 제외 후 2026 관련 예산 × REALLOC_POOL_RATIO 라는
      가정하의 환산값임을 컬럼명에 명시한다.
    - expected_unmet_need_reduction_index = sqrt(배분비중) × CGI.
      (한계효용 체감을 반영한 서수적 우선순위 지표 — 정의·한계는 보고서 §2 참조)
    - 절대 CGI×수요 가중은 규모가 이중으로 들어가 초비례가 된다(CGI 수요지수 자체가
      절대 규모 기반). 규범 의존성을 드러내기 위해 ① 각 지역의 취약수요 비중
      (vulnerable_share_pct)과 ② 인구보정 CGI(07b)×수요 가중의 병렬 배분
      (pool_share_pct_per_capita_cgi)을 함께 산출한다 — 보고서 §8-1.
    """
    pool_억원 = round(related_budget_2026_억원 * REALLOC_POOL_RATIO, 2)
    weights = {str(r["region_sido"]): float(r["cgi_score_0_100"]) * float(r["vulnerable_demand_proxy"]) for r in rankings}
    total_weight = sum(weights.values()) or 1.0
    vuln_total = sum(float(r["vulnerable_demand_proxy"]) for r in rankings) or 1.0
    pc_map = {str(r["region_sido"]): float(r["cgi_per_capita_0_100"]) for r in (pc_rows or [])}
    weights_pc = {
        str(r["region_sido"]): pc_map.get(str(r["region_sido"]), 0.0) * float(r["vulnerable_demand_proxy"])
        for r in rankings
    }
    total_weight_pc = sum(weights_pc.values()) or 1.0
    amount_col = "example_allocation_억원_가정_풀은_관련예산의_10pct"
    out: list[dict[str, Any]] = []
    for r in rankings:
        region = str(r["region_sido"])
        share = weights[region] / total_weight
        out.append(
            {
                "rank": r["rank"],
                "region_sido": region,
                "cgi_score_0_100": r["cgi_score_0_100"],
                # 4자리 반올림: 2자리로 끊으면 차트의 1자리 재반올림에서 이중 반올림
                # 오차가 난다(예: 6.5531 → 6.55 → 6.5, 올바른 1자리 값은 6.6).
                "recommended_pool_share_pct": round(share * 100, 4),
                amount_col: round(pool_억원 * share, 2),
                "expected_unmet_need_reduction_index": round(math.sqrt(share) * float(r["cgi_score_0_100"]), 2),
                "vulnerable_share_pct": round(float(r["vulnerable_demand_proxy"]) / vuln_total * 100, 2),
                "pool_share_pct_per_capita_cgi": round(weights_pc[region] / total_weight_pc * 100, 4),
            }
        )
    write_csv(OUT / "06_reallocation_simulation.csv", out, ["rank", "region_sido", "cgi_score_0_100", "recommended_pool_share_pct", amount_col, "expected_unmet_need_reduction_index", "vulnerable_share_pct", "pool_share_pct_per_capita_cgi"])
    return out, pool_억원


def write_report(
    budget_info: dict[str, Any],
    kinfa: list[dict[str, Any]],
    products: list[dict[str, Any]],
    panel: list[dict[str, Any]],
    rankings: list[dict[str, Any]],
    sensitivity: list[dict[str, Any]],
    realloc: list[dict[str, Any]],
    pool_억원: float,
) -> None:
    kinfa_amount = sum(int(r["support_amount_krw"]) for r in kinfa)
    kinfa_count = sum(int(r["support_count"]) for r in kinfa)
    kinfa_months = sorted({str(r["year_month"]) for r in kinfa})
    related = budget_info["related_2026_억원"]
    raw = budget_info["raw_2026_억원"]
    lines = [
        "# 포용이 재정데이터 분석 실행 결과",
        "",
        f"- 실행일: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "- 분석 순서: 재정 공급 정리(위양성 제외) -> 수요 프록시 구성 -> Coverage Gap Index 산출 -> 가중치 민감도 -> 재배분 시뮬레이션",
        "- 예산 키워드 병합 파일은 연도·부처·회계·프로그램·세부사업 기준으로 중복 제거 후 집계했습니다.",
        "- 펀드투자자조사는 사용자 결정에 따라 제외했습니다.",
        "",
        "## 1. 공급 데이터",
        f"- 정책 키워드 예산 데이터: {len(budget_info['rows']):,}개 연도-부처 집계 행",
        f"- 2026년 키워드 원시 합계(참고): {raw:,.2f}억원",
        f"- 2026년 위양성 제외 후 관련 예산 합계: {related:,.2f}억원 (원시 대비 {related / raw * 100:,.1f}%)",
        f"- 서민금융 지원실적 관측치: {len(kinfa):,}행 ({kinfa_months[0]}~{kinfa_months[-1]}), 누적 {kinfa_count:,}건 / {kinfa_amount:,}원",
        f"- 서민금융 상품 카탈로그 최신월 요약 그룹: {len(products):,}개",
        "",
        "### 1.1 위양성 제외 내역 (2026년, 억원)",
    ]
    for rule, amt in budget_info["exclusion_totals_2026"].items():
        lines.append(f"- {rule}: {amt:,.0f}억원")
    lines.append("")
    lines.append("### 1.2 제외 후 상위 관련 사업 (2026년)")
    for amt, ministry, name in budget_info["top_related_programs_2026"][:10]:
        lines.append(f"- {ministry} {name}: {amt:,.0f}억원")
    lines.extend([
        "",
        "## 2. 수요·접근성 패널",
        f"- 시도 패널: {len(panel):,}개",
        "- 수요 프록시 = 기초생활수급자(계) + 차상위/한부모 수급자 + 독거노인 + 1인가구의 25%",
        "  (자격 간 중복 인원이 존재하므로 상한 추정치로 해석)",
        "- 공급 접근성 = 서민금융통합지원센터 + 미소금융 지점 수 / 수요 프록시 10만명",
        f"- CGI = 100 × ({CGI_WEIGHTS[0]} × 수요지수 + {CGI_WEIGHTS[1]} × 공급부족지수)",
        "",
        "## 3. 사각지대 상위 지역",
    ])
    for row in rankings[:5]:
        lines.append(f"- {row['rank']}위 {row['region_sido']}: CGI {row['cgi_score_0_100']}, 수요프록시 {float(row['vulnerable_demand_proxy']):,.0f}, 접근점 {row['access_points']}개")
    top5_stable = [r for r in sensitivity if r.get("always_top5") == "Y"]
    lines.extend([
        "",
        "## 4. CGI 가중치 민감도 (07_cgi_sensitivity.csv)",
        f"- 가중치 3안 {CGI_SENSITIVITY_SCENARIOS} 전부에서 상위 5위 이내인 지역: "
        + (", ".join(str(r["region_sido"]) for r in top5_stable) if top5_stable else "없음"),
        f"- 최대 순위 변동폭: {max(int(r['rank_spread']) for r in sensitivity)}계단",
        "",
        "## 5. 재배분 시뮬레이션",
        f"- 재배분 풀 = 위양성 제외 후 2026년 관련 예산({related:,.2f}억원)의 {REALLOC_POOL_RATIO:.0%} = {pool_억원:,.2f}억원 (가정)",
        "- 1차 산출물은 배분 비중(%)이며, 금액은 위 가정하의 예시 환산값입니다.",
        "- 배분 가중치 = CGI 점수 × 수요 프록시입니다.",
    ])
    amount_col = "example_allocation_억원_가정_풀은_관련예산의_10pct"
    for row in realloc[:5]:
        lines.append(f"- {row['region_sido']}: {row['recommended_pool_share_pct']}%, 예시 {float(row[amount_col]):,.2f}억원")
    lines.extend([
        "",
        "## 6. 해석상 한계",
        "- 공개 API에는 실제 대출·보증 실행액의 시도별 분해가 충분하지 않아 지점 접근성을 공급 프록시로 사용했습니다.",
        "- 수요 프록시 구성 항목 간 중복(독거노인⊂1인가구, 수급 자격 중복 등)으로 절대 규모는 과대 추정될 수 있습니다.",
        "- 포용이 앱의 실제 상담 신호가 축적되면 수요 프록시는 앱 수요 데이터와 결합해 갱신해야 합니다.",
        "- 재배분 결과는 우선순위 참고용 시뮬레이션이며, 법정 급여·의무지출을 직접 감액한다는 의미가 아닙니다.",
    ])
    (OUT / "analysis_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    budget_info = analyze_budget()
    kinfa = analyze_kinfa_supply()
    products = analyze_products()
    panel, rankings, sensitivity, pc_rows = analyze_regional_gap()
    realloc, pool_억원 = analyze_reallocation(rankings, budget_info["related_2026_억원"], pc_rows)
    write_report(budget_info, kinfa, products, panel, rankings, sensitivity, realloc, pool_억원)
    print(f"wrote analysis outputs to {OUT}")
    try:
        import render_charts

        render_charts.main()
        print(f"wrote charts to {OUT / 'charts'} and {OUT / 'charts_docx'}")
    except Exception as exc:  # noqa: BLE001 - 차트는 부속 산출물, CSV 생성은 항상 완료
        print(f"[warn] chart rendering skipped/failed: {exc}")


if __name__ == "__main__":
    main()
