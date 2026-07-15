#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""보고서 패치 — (item4) §6-2 분산분해 보정앵커 + 숨은성분 민감도 서술/표,
부록 B 산출물 24·25 등재, (item7) 데이터 미도착 대괄호 3곳 표준 플레이스홀더 통일.

정직 프레이밍(사용자 승인): 실측 전달 몫은 ~55%이며 0.30 은 보수적. '증명'이 아닌
calibration anchor. 민감도(0.20~0.55): 정밀도 불변, 개선 +2.6~+6.0%p, 0.25 미만 음수.
"""
from __future__ import annotations
import re, shutil, sys
from datetime import datetime
from docx import Document
from patch_final_report import (
    REPORT, Inserter, body_para, find_para, make_table, table_caption,
)

PLACEHOLDER = "[데이터 도착 시 설명 추가 필요]"

BRACKETS = [
    "[지역별 이용실적 정보공개청구 회신 대기 후 인과성 검증 예정]",
    ("[2017년 이후 신설 18곳의 개소 시점 변동이 시차 DiD 식별의 원천이며, 처치 시점은 준비가 "
     "끝났다. 남은 것은 결과변수(시군구·시도별 이용 실적)로, 서금원 정보공개청구·공공데이터 "
     "제공신청을 접수해 회신 대기 중이다 — 도착 즉시 Callaway–Sant'Anna 추정량으로 이벤트 "
     "스터디를 수행한다(수집 데이터에는 조선업 구조조정 지원 목적의 거제(2017.4), GM사태 "
     "고용위기지역 군산(2019.1) 등 지역 충격 대응 개소가 포함되어 있어, 개소의 내생성"
     "(위기지역 우선 배치)을 통제하는 설계가 필요함도 확인했다).]"),
    "[이건 데이터 오고 다시 수정한다.]",
]

ANCHOR_PROSE = (
    "분산분해로 본 '숨은 성분 0.30'의 근거(보정 앵커). 이 0.30 은 임의로 고른 값이 아니라 "
    "모듈 B 미수급 결정요인 모형(§5-4)의 분산분해에 눈금을 맞춘 값이다. 저소득 가구의 "
    "기초보장 수급 여부를 종속변수로 한 로짓의 설명 변동을 자격·필요 블록(경상소득·가구원수·"
    "연령·장애·건강)과 전달·행태 블록(자영업 증빙장벽·권역 접점·연체·단전 등)으로 순서무관 "
    "Shapley 분해하면, **전달·행태 블록이 설명된 변동의 55% 안팎(54.6~56.0%)을 독립적으로 "
    "견인**한다(자격·필요 44.0~45.4%; 중첩 McFadden pseudo-R² 0.152~0.160, 산출물 24). 즉 "
    "'누가 받고 못 받는가'는 자격 요건 못지않게, 혹은 그 이상으로 전달·행태 장벽이 가른다. "
    "따라서 기준 진실에서 숨은 성분에 0.30 을 부여한 것은 과장이 아니라 오히려 **보수적** "
    "설정이다. 다만 여기서 관측된 전달변수의 설명력(약 0.55)과 몬테카를로의 미관측 숨은수요 "
    "비중(0.30)은 개념이 다른 양이므로, 이 분해는 0.30 이 데이터와 상충하지 않음을 보이는 "
    "보정 근거(calibration anchor)이지 '숨은 수요 = 30%'라는 등식의 증명은 아니다."
)

SENS_PROSE = (
    "숨은 성분 가중치 민감도(산출물 25). 위 결과가 0.30 이라는 특정 값에만 의존하지 않음을 "
    "보이기 위해 숨은 성분 가중치를 0.20~0.55 로 스윕했다(수요:공급격차 5:2 비율 유지, "
    "seed·반복 2,000회 동일). **신호 정밀도(±3.63%p)는 가중치와 무관하게 불변**이다 — 정밀도는 "
    "표본 크기만의 함수이기 때문이다(가정-무관 결과의 재확인). 오배분율 개선폭은 조건부로, "
    "0.30 에서 +2.58%p(상대 −37.4%), 0.40 에서 +5.37%p, 0.55 에서 +6.00%p 로 커진다. 반대로 "
    "숨은 성분이 0.20 이하로 작으면 개선폭이 **−2.17%p 로 뒤집힌다** — 숨은 성분이 작을수록 "
    "As-Is CGI 가 이미 진실에 가까워, 잡음이 섞인 신호를 투입하는 것이 오히려 해롭기 때문이다. "
    "즉 포용이 신호는 '숨은 미충족이 실재할 때에만' 배분을 개선하며, 그 숨은 성분이 작지 않다는 "
    "것을 앞의 분산분해(전달·행태 약 55%)가 독립적으로 뒷받침한다. 이 경계조건까지 밝히는 것이 "
    "'공짜 개선'이라는 과장을 피하는 정직한 서술이다."
)

DECOMP_HEADER = ["설명 블록", "단독 pseudo-R²", "Shapley 배분 몫", "구성 변수(예)"]
DECOMP_ROWS = [
    ["자격·필요", "0.077", "44.0~45.4%", "경상소득·가구원수·연령·장애·건강"],
    ["전달·행태", "0.091~0.096", "54.6~56.0%", "자영업(증빙장벽)·권역(접점)·연체·단전"],
    ["결합 모형", "McFadden 0.152~0.160", "McKelvey-Zavoina 잠재 R² 0.298", "N=12,193 가구-연도"],
]

APPENDIX_ROWS = [
    ("24_variance_decomposition.csv",
     "미수급 결정요인 분산분해(자격·필요 vs 전달·행태) — Shapley·중첩 McFadden·MZ 잠재 R²", "B"),
    ("25_montecarlo_hidden_sensitivity.csv",
     "몬테카를로 숨은성분 가중치 민감도(0.20~0.55) — 정밀도 불변·오배분 개선 밴드", "B/E"),
]


def replace_span(p, old_sub, new_sub) -> bool:
    """run 서식을 보존하며 문단 내 old_sub 를 new_sub 로 교체."""
    runs = p.runs
    full = "".join(r.text for r in runs)
    idx = full.find(old_sub)
    if idx < 0:
        return False
    end = idx + len(old_sub)
    pos = 0
    for r in runs:
        rlen = len(r.text)
        rstart, rend = pos, pos + rlen
        if not (rend <= idx or rstart >= end):          # this run overlaps the span
            before = r.text[: max(0, idx - rstart)]
            after = r.text[max(0, end - rstart):] if rend > end else ""
            r.text = (before + new_sub + after) if rstart <= idx else after
        pos = rend
    return True


def main():
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(REPORT, REPORT.with_name(f"Voice2Policy_최종보고서.prevardecomp_{stamp}.docx"))
    doc = Document(str(REPORT))

    # ---- item 4: §6-2 분산분해 앵커 + 표16-0 + 민감도, '단단한 결과' 문단 뒤 ----
    ins = Inserter(find_para(doc, "이 표에서 가장 단단한 결과는 정밀도 열이다"))
    ins.add(body_para(doc, ANCHOR_PROSE))
    ins.add(table_caption(doc, "[표 16-0]  미수급 결정요인 분산분해 — 자격·필요 vs 전달·행태 (KOWEPS 로짓, §5-4)"))
    ins.add(make_table(doc, DECOMP_HEADER, DECOMP_ROWS))
    ins.add(body_para(doc, SENS_PROSE))
    print("  [item4] §6-2 분산분해 앵커·표16-0·민감도 삽입")

    # ---- 부록 B 산출물 표에 24·25 등재 (cols: 파일·내용·생성 모듈) ----
    apx = None
    for t in doc.tables:
        hdr = [c.text.strip() for c in t.rows[0].cells]
        if hdr[:3] == ["파일", "내용", "생성 모듈"]:
            apx = t
            break
    if apx is None:
        raise LookupError("부록 B 산출물 표를 찾지 못함")
    for fn, desc, mod in APPENDIX_ROWS:
        cells = apx.add_row().cells
        cells[0].text, cells[1].text, cells[2].text = fn, desc, mod
    print(f"  [부록B] 산출물 24·25 등재 (표 총 {len(apx.rows)}행)")

    # ---- item 7: 데이터 미도착 대괄호 3곳 표준 플레이스홀더 통일 ----
    n = 0
    for p in doc.paragraphs:
        for br in BRACKETS:
            if br in p.text:
                if replace_span(p, br, PLACEHOLDER):
                    n += 1
                break
    print(f"  [item7] 대괄호 플레이스홀더 통일 {n}/3")

    doc.save(str(REPORT))
    print("저장 완료:", REPORT.name)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
