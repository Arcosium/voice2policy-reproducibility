#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""보고서에 삽입된 그림을 최신 렌더링본으로 교체한다(문단 구조는 그대로).

캡션 문단("[그림 N] …") 바로 앞의 이미지 문단을 찾아, 그 blip 이 가리키는
이미지 파트의 바이너리를 charts_docx/<png> 로 덮어쓴다.
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

BASE = Path(__file__).resolve().parents[1]
REPORT = BASE.parents[1] / "재정데이터분석공모전" / "03_최종제출물" / "Voice2Policy_최종보고서.docx"
CHARTS = BASE / "4_분석결과" / "charts_docx"

# 캡션 접두어 → 최신 PNG
TARGETS = {
    "[그림 3-1]": "pinpoint_execution_takeup.png",
    "[그림 3-2]": "execution_takeup_index.png",
}


def main() -> None:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(REPORT, REPORT.with_name(f"Voice2Policy_최종보고서.preimg_{stamp}.docx"))
    doc = Document(str(REPORT))
    paras = doc.paragraphs

    for i, p in enumerate(paras):
        cap = p.text.strip()
        for prefix, png in TARGETS.items():
            if not cap.startswith(prefix):
                continue
            # 캡션 바로 위 문단이 이미지 문단
            img_p = paras[i - 1]
            blips = img_p._p.findall(".//" + qn("a:blip"))
            if not blips:
                print(f"⚠ {prefix}: 앞 문단에 이미지 없음")
                continue
            rid = blips[0].get(qn("r:embed"))
            part = doc.part.related_parts[rid]
            new_bytes = (CHARTS / png).read_bytes()
            part._blob = new_bytes
            print(f"✓ {prefix} ← {png}  ({len(new_bytes):,} bytes)")

    doc.save(str(REPORT))
    print(f"\n저장 완료: {REPORT.name}")


if __name__ == "__main__":
    main()
