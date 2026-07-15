#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""patch_final_report.py 후속 — 소제목 재번호 + 교차참조 정정.

보고서는 절을 전역 번호로 참조한다(제2장 제1절=§3 데이터, 제2절=§4 모듈 A,
제3절=§5 모듈 B, 제4절=§6 모듈 C, 제5절=§7 모듈 D, 제6절=§8 모듈 E, §10 한계).
§2-3 핀포인트를 모듈 A 세 번째 소절로 신설했으므로:
  · 기존 2.3 공급 실적      → 2.4  (§4-4)
  · 기존 2.4 자격조건 구조화 → 2.5  (§4-5)
  · 신설 핀포인트           → 2.3  (§4-3)
그리고 패치에서 잘못 적은 참조(§2-x 등)를 실제 번호로 정정한다.
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from docx import Document

BASE = Path(__file__).resolve().parents[1]
REPORT = BASE.parents[1] / "재정데이터분석공모전" / "03_최종제출물" / "Voice2Policy_최종보고서.docx"

# (문단 식별용 고유 문자열, [(틀린 참조, 맞는 참조), ...])
FIXES = [
    ("(모듈 A — 재정 공급 지도)", [("(§2-3)", "(§4-3)")]),
    ("(모듈 C — 사각지대의 공간 구조)", [("(§4-4)", "(§6-4)")]),
    ("바로 이 지점이 본 연구의 핵심 대조다", [("§2-3에서는", "§4-3에서는")]),
    ("집합 불일치를 없애는 방법은", [("§3-2에서 도달률을 잰", "§5-2에서 도달률을 잰")]),
    ("근로자햇살론(2024년 도달률 12.0%)", [("§2-1의 발견", "§4-1의 발견")]),
    ("해석의 절제. 첫째, 열린재정 결산은", [("(§3-2)", "(§5-2)")]),
    ("전국 차원의 집행률×도달률 대조는", [("§2-2~2-3에서", "§4-2~4-3에서")]),
    ("집행률×도달률 대조의 범위", [("§2-2의 광의 대조", "§4-2의 광의 대조"),
                                   ("§2-3에서 서민금융", "§4-3에서 서민금융")]),
    ("공간 국지 검정의 다중비교와 가중치 의존성", [("(§4-2)", "(§6-2)")]),
    ("여기서 집행률이라는 지표의 성질이 드러난다", []),
]

# 표 셀 정정: (표 인덱스는 탐색, 셀에 포함된 문자열, 치환)
TABLE_FIXES = [
    ("동일 재원 안에서 두 장부가 갈린다(§2-3)", "동일 재원 안에서 두 장부가 갈린다(§4-3)"),
    ("실적 계열 없음, §3-2", "실적 계열 없음, §5-2"),
]

RENUMBER = [
    ("2.3  공급 실적", "2.4  공급 실적"),
    ("2.4  자격조건의 구조화", "2.5  자격조건의 구조화"),
]


def replace_in_runs(paragraph, old: str, new: str) -> bool:
    """run 경계를 넘는 치환. 문단 전체 텍스트로 판단 후 첫 run 에 몰아넣는다."""
    full = "".join(r.text for r in paragraph.runs)
    if old not in full:
        return False
    updated = full.replace(old, new)
    runs = paragraph.runs
    runs[0].text = updated
    for r in runs[1:]:
        r.text = ""
    return True


def main() -> None:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(REPORT, REPORT.with_name(f"Voice2Policy_최종보고서.prefix_{stamp}.docx"))
    doc = Document(str(REPORT))

    # 1) 소제목 재번호 — 신설 2.3 은 건너뛴다(핀포인트가 진짜 2.3)
    for p in doc.paragraphs:
        t = p.text.strip()
        for old, new in RENUMBER:
            if t.startswith(old):
                replace_in_runs(p, old, new)
                print(f"✓ 재번호: {old} → {new}")

    # 2) 본문 교차참조 정정
    for anchor, subs in FIXES:
        if not subs:
            continue
        hit = False
        for p in doc.paragraphs:
            if anchor in p.text:
                for old, new in subs:
                    if replace_in_runs(p, old, new):
                        print(f"✓ 참조: {old} → {new}   [{anchor[:22]}…]")
                        hit = True
                break
        if not hit:
            print(f"⚠ 미적용: {anchor[:30]}… {subs}")

    # 3) 표 셀 교차참조 정정
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    for old, new in TABLE_FIXES:
                        if replace_in_runs(p, old, new):
                            print(f"✓ 표 참조: {old[:32]}… → 수정")

    doc.save(str(REPORT))
    print(f"\n저장 완료: {REPORT.name}")


if __name__ == "__main__":
    main()
