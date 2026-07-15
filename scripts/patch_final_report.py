#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""최종보고서 DOCX 반영 패치 — 외부 리뷰(2026-07-14) 대응.

반영 항목:
  1. [모듈 A] 집합 불일치 해소 — §2.3 핀포인트 대조 신설
     (서민금융 재원 세부사업만의 집행률 × 그 재원이 만든 상품의 도달률)
  2. [모듈 C] LISA 다중비교(BH-FDR) 보정 반영 — 서울·인천 군집 주장 톤다운
  3. [모듈 C] CGI 가중치-유의성 의존성 전면 공개 (§4.4) — 명세 탐색 거부 근거
  4. 초록·표2(H1)·§4.3·한계·부록 갱신

기존 서식(맑은 고딕, 표 테두리 9DA7B5, 헤더 음영 D9E2F3 등)을 그대로 복제한다.
실행: python scripts/patch_final_report.py
"""
from __future__ import annotations

import copy
import shutil
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.text.paragraph import Paragraph

BASE = Path(__file__).resolve().parents[1]
REPORT = BASE.parents[1] / "재정데이터분석공모전" / "03_최종제출물" / "Voice2Policy_최종보고서.docx"
CHARTS = BASE / "4_분석결과" / "charts_docx"

IMG_W = Inches(5.833)          # 기존 도표와 동일 폭
TBL_W = 9070                   # dxa
BORDER = "9DA7B5"
HEADER_FILL = "D9E2F3"


# ── 서식 헬퍼 (기존 문서 스펙 복제) ────────────────────────────────
def _spacing(p, before=None, after=None, line=None):
    ppr = p._p.get_or_add_pPr()
    sp = ppr.find(qn("w:spacing"))
    if sp is None:
        sp = OxmlElement("w:spacing")
        ppr.append(sp)
    if before is not None:
        sp.set(qn("w:before"), str(before))
    if after is not None:
        sp.set(qn("w:after"), str(after))
    if line is not None:
        sp.set(qn("w:line"), str(line))
        sp.set(qn("w:lineRule"), "auto")
    return p


def _run(p, text, *, font="맑은 고딕", size=None, bold=False, color=None):
    r = p.add_run(text)
    if font:
        r.font.name = font
        r._element.rPr.rFonts.set(qn("w:eastAsia"), font)
    if size:
        r.font.size = size
    r.bold = bold
    if color:
        r.font.color.rgb = RGBColor.from_string(color)
    return r


def body_para(doc, text):
    """본문 문단 — 기본 폰트, 양쪽정렬, after=120. **굵게** 지원."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    _spacing(p, after=120)
    for i, chunk in enumerate(text.split("**")):
        if chunk:
            r = p.add_run(chunk)
            r.bold = (i % 2 == 1)
    return p


def bullet_para(doc, text):
    p = doc.add_paragraph(style="List Paragraph")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    _spacing(p, after=100, line=336)
    for i, chunk in enumerate(text.split("**")):
        if chunk:
            r = p.add_run(chunk)
            r.bold = (i % 2 == 1)
    return p


def subheading(doc, text):
    p = doc.add_paragraph()
    _spacing(p, before=190, after=80)
    _run(p, text, size=Pt(10.5), bold=True)
    return p


def table_caption(doc, text):
    p = doc.add_paragraph()
    _spacing(p, before=140, after=50)
    _run(p, text, size=Pt(9), bold=True, color="333333")
    return p


def figure(doc, png_name, caption):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(p, before=80, after=40)
    p.add_run().add_picture(str(CHARTS / png_name), width=IMG_W)
    c = doc.add_paragraph()
    c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(c, after=160)
    _run(c, caption, size=Pt(8.5), color="444444")
    return p, c


def make_table(doc, header, rows, widths=None):
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = doc.styles["Normal Table"]
    t.alignment = WD_TABLE_ALIGNMENT.CENTER

    tblpr = t._tbl.find(qn("w:tblPr"))
    for child in list(tblpr):
        tblpr.remove(child)
    w = OxmlElement("w:tblW"); w.set(qn("w:w"), str(TBL_W)); w.set(qn("w:type"), "dxa")
    tblpr.append(w)
    bs = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "0"); e.set(qn("w:color"), BORDER)
        bs.append(e)
    tblpr.append(bs)
    cm = OxmlElement("w:tblCellMar")
    for side in ("left", "right"):
        m = OxmlElement(f"w:{side}"); m.set(qn("w:w"), "10"); m.set(qn("w:type"), "dxa")
        cm.append(m)
    tblpr.append(cm)

    if widths is None:
        widths = [TBL_W // len(header)] * len(header)
    grid = t._tbl.find(qn("w:tblGrid"))
    if grid is not None:
        t._tbl.remove(grid)
    grid = OxmlElement("w:tblGrid")
    for gw in widths:
        gc = OxmlElement("w:gridCol"); gc.set(qn("w:w"), str(gw)); grid.append(gc)
    t._tbl.insert(list(t._tbl).index(tblpr) + 1, grid)

    def fill_cell(cell, text, *, bold, center, width):
        tcpr = cell._tc.get_or_add_tcPr()
        for tag in ("w:tcW", "w:shd", "w:tcMar", "w:vAlign"):
            old = tcpr.find(qn(tag))
            if old is not None:
                tcpr.remove(old)
        tw = OxmlElement("w:tcW"); tw.set(qn("w:w"), str(width)); tw.set(qn("w:type"), "dxa")
        tcpr.append(tw)
        if bold:
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), HEADER_FILL)
            tcpr.append(shd)
        mar = OxmlElement("w:tcMar")
        for side, v in (("top", 28), ("left", 60), ("bottom", 28), ("right", 60)):
            m = OxmlElement(f"w:{side}"); m.set(qn("w:w"), str(v)); m.set(qn("w:type"), "dxa")
            mar.append(m)
        tcpr.append(mar)
        va = OxmlElement("w:vAlign"); va.set(qn("w:val"), "center"); tcpr.append(va)

        p = cell.paragraphs[0]
        _spacing(p, line=252)
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for i, chunk in enumerate(str(text).split("**")):
            if chunk:
                r = p.add_run(chunk)
                r.font.size = Pt(8.5)
                r.bold = bold or (i % 2 == 1)

    for j, h in enumerate(header):
        fill_cell(t.rows[0].cells[j], h, bold=True, center=True, width=widths[j])
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            fill_cell(t.rows[i].cells[j], v, bold=False, center=(j > 0), width=widths[j])
    return t


# ── 문서 조작 헬퍼 ────────────────────────────────────────────────
def find_para(doc, needle, start=0):
    for i, p in enumerate(doc.paragraphs):
        if i >= start and needle in p.text:
            return p
    raise LookupError(f"문단을 찾지 못함: {needle!r}")


def set_text(p, text):
    """문단의 모든 run 을 지우고 새 텍스트로 교체(**굵게** 지원). pPr 은 보존."""
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    for i, chunk in enumerate(text.split("**")):
        if chunk:
            r = p.add_run(chunk)
            r.bold = (i % 2 == 1)
    return p


class Inserter:
    """anchor 뒤에 요소들을 차례로 끼워 넣는다(문서 끝에 만든 뒤 이동)."""

    def __init__(self, anchor_p):
        self.cursor = anchor_p._p

    def add(self, element):
        el = element._p if isinstance(element, Paragraph) else element._tbl
        self.cursor.addnext(el)
        self.cursor = el
        return self

    def figure(self, doc, png, cap):
        p, c = figure(doc, png, cap)
        return self.add(p).add(c)


def main() -> None:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = REPORT.with_name(f"Voice2Policy_최종보고서.prepatch_{stamp}.docx")
    shutil.copy2(REPORT, backup)
    print(f"백업: {backup.name}")

    doc = Document(str(REPORT))

    # ══ 1. 초록 — 모듈 A 불릿에 핀포인트 결과 반영 ═══════════════════
    p = find_para(doc, "(모듈 A — 재정 공급 지도)")
    set_text(p, (
        "(모듈 A — 재정 공급 지도) 열린재정 세부사업 예산 패널에서 포용·서민금융 정책 키워드로 "
        "포착된 2026년 예산 106.0조 원 중, 위양성(자금운용·행정경비·내부복지 등) 7종 규칙으로 "
        "걸러낸 실제 관련 예산은 21.4조 원(20.2%) 에 그쳤다. 여기에 열린재정 결산 데이터"
        "(세부사업 단위, 2022~2024)를 결합하면 관련 사업 521개의 가중 집행률은 97.6%(2024)다. "
        "나아가 집행률과 도달률을 **같은 재원 위에서** 재기 위해, 서민금융 상품의 재원 그 자체인 "
        "세부사업 — 복권기금 '서민금융 활성화 지원'(미소금융·소액생계비·햇살론유스의 재원)과 "
        "금융위 '금융소비자보호'(서민금융진흥원 출연 계열) — 만 따로 발라낸 핀포인트 대조를 수행했다"
        "(§2-3). **이 재원 바스켓의 집행률은 2022·2023년 100.00%, 2024년 99.99%로 3년간 "
        "표준편차가 0.006%p — 사실상 분산이 0인 지표다. 반면 그 돈이 만든 상품의 도달률은 "
        "4~15%로 상품 간 3배 넘게 갈리고 연도별로도 움직인다.** 집행 장부와 도달 장부의 괴리는 "
        "서로 다른 사업을 나란히 놓아 생긴 착시가 아니라, 동일 재원 안에서 관측되는 사실이다. "
        "같은 기간 서민금융진흥원 실적 API 기준 공급은 2015.1~2026.6 누적 447.7만 건, 33.4조 원이다."
    ))
    print("✓ 초록 모듈 A 불릿 갱신")

    # ══ 2. 초록 — 모듈 C 불릿 (LISA 톤다운) ════════════════════════
    p = find_para(doc, "(모듈 C — 사각지대의 공간 구조)")
    set_text(p, (
        "(모듈 C — 사각지대의 공간 구조) 취약 수요지수는 시도 간 유의한 공간 군집을 보였다"
        "(Moran's I=0.245, p=0.044). 다만 사각지대 지수(CGI)의 전역 군집성은 유의하지 않고"
        "(I=0.122, p=0.138), 서울·인천의 국지 High-High 군집도 17개 시도 동시검정에 대한 "
        "**Benjamini-Hochberg FDR 보정을 적용하면 유의성을 잃는다**(보정 후 유의 지역 0곳). "
        "가중치를 바꿔 CGI의 전역 p값을 5% 아래로 내릴 수는 있으나(수요 비중 0.90 이상) "
        "그 지수는 수요지수와 사실상 같아지고 국지 군집은 어느 가중치에서도 보정을 통과하지 "
        "못하므로, 유의성을 목표로 한 가중치 선택은 하지 않았다(§4-4). 견고한 결론은 "
        "'취약 수요는 공간적으로 뭉쳐 있는데 공급 접근성은 공간 구조가 없다(p=0.313)'는 "
        "전역 대조이며, 접근성×CGI 2×2 매트릭스에서 경남·전남·울산·인천·충남이 "
        "'접근성 낮음 × 사각지대 큼'의 최우선 개입 사분면에 들어갔다."
    ))
    print("✓ 초록 모듈 C 불릿 갱신")

    # ══ 3. 표2 — H1 검증 결과 ══════════════════════════════════════
    t2 = doc.tables[1]
    for row in t2.rows:
        if row.cells[0].text.strip().startswith("RQ1"):
            cell = row.cells[2]
            for extra in list(cell.paragraphs)[1:]:
                extra._p.getparent().remove(extra._p)
            p0 = cell.paragraphs[0]
            for r in list(p0.runs):
                r._element.getparent().remove(r._element)
            txt = ("지지(핀포인트 대조 기준). 서민금융 상품의 재원 세부사업(복권기금 '서민금융 "
                   "활성화 지원' + 금융위 '금융소비자보호')만으로 좁히면 집행률은 3년 연속 "
                   "99.99~100.00%(표준편차 0.006%p)인 반면, 같은 재원이 만든 상품의 도달률은 "
                   "4~15%다 — 동일 재원 안에서 두 장부가 갈린다(§2-3). 광의 관련 사업 521개의 "
                   "가중 집행률 97.6%도 같은 방향이나 이는 서로 다른 부분집합의 대조이므로 "
                   "보조 근거로만 쓴다.")
            for i, chunk in enumerate(txt.split("**")):
                if chunk:
                    r = p0.add_run(chunk)
                    r.font.size = Pt(8.5)
                    r.bold = (i % 2 == 1)
            print("✓ 표2 H1 검증결과 갱신")
            break

    # ══ 4. §2.2 마무리 문단 — 핀포인트로 연결 ═══════════════════════
    p = find_para(doc, "바로 이 지점이 본 연구의 핵심 대조다")
    set_text(p, (
        "바로 이 지점이 본 연구의 핵심 대조다. 다만 이 97.6%는 주거급여·장애인지원 등 예산사업이 "
        "다수를 차지하는 광의 정책군 521개의 가중평균이고, 도달률 4~13%는 세출 흔적이 작은 "
        "기금·보증 구조의 서민금융 상품에서 나온 수치다 — 두 지표의 모집단이 다르므로, 이 대조만 "
        "가지고는 '동일 사업의 이중 측정'이라고 말할 수 없다. **이 집합 불일치를 문장이 아니라 "
        "데이터로 해소하기 위해**, §2-3에서는 서민금융 상품의 재원 그 자체인 세부사업만 따로 "
        "발라내 같은 회계연도·같은 재원에 대해 집행률과 도달률을 1:1로 대조한다. 결론을 미리 "
        "말하면, 비교 범위를 좁힐수록 대조는 흐려지지 않고 오히려 선명해진다."
    ))
    print("✓ §2.2 마무리 문단 갱신")

    # ══ 5. §2.3 핀포인트 대조 신설 (기존 2.3 앞에 삽입) ═════════════
    anchor = find_para(doc, "[그림 3] 집행률 대 도달률 대조")
    ins = Inserter(anchor)

    ins.add(subheading(doc, "2.3  핀포인트 대조 — 같은 재원 세부사업의 집행률 × 도달률"))
    ins.add(body_para(doc,
        "집합 불일치를 없애는 방법은 비교의 범위를 좁히는 것이다. 열린재정 결산에서 서민금융 "
        "상품의 '재원' 그 자체인 세부사업만 남기면 두 개가 나온다. 하나는 기획재정부 복권기금의 "
        "**'서민금융 활성화 지원'** — 서민금융진흥원 직접취급(미소금융·소액생계비)과 청년·대학생 "
        "소액금융(햇살론유스)의 재원이다. 다른 하나는 금융위원회 일반회계의 **'금융소비자보호'** — "
        "세세사업으로 '서민금융진흥원 출연(햇살론15)' 900억, '서민금융진흥원 출연(최저신용자 한시 "
        "특례보증)' 560억 등을 담고 있다. 이 두 세부사업이 곧 §3-2에서 도달률을 잰 상품들의 "
        "돈줄이다. 같은 돈에 두 개의 자를 대는 것이므로, 모집단 불일치가 원천적으로 없다."))

    ins.add(table_caption(doc, "[표 6-1]  서민금융 재원 세부사업의 집행률 (2022~2024 결산)"))
    ins.add(make_table(doc,
        ["회계연도", "서민금융 활성화 지원\n(기재부·복권기금)", "금융소비자보호\n(금융위·일반회계)",
         "바스켓 예산현액\n(억원)", "바스켓 가중집행률"],
        [["2022", "100.00%  (2,365.3억)", "100.00%  (956.3억)", "3,321.6", "**100.00%**"],
         ["2023", "100.00%  (2,124.8억)", "100.00%  (7,561.1억)", "9,685.9", "**100.00%**"],
         ["2024", "100.00%  (2,119.7억)", "99.99%  (6,800.9억)", "8,920.6", "**99.99%**"]],
        widths=[1000, 2200, 2200, 1770, 1900]))

    ins.add(table_caption(doc, "[표 6-2]  재원(세세사업) → 상품 → 도달률 매칭 (2024년 편성 기준)"))
    ins.add(make_table(doc,
        ["재원 세세사업 (편성)", "예산(억원)", "대응 상품", "2024년 도달률"],
        [["서민금융진흥원 출연(청년도약계좌)", "3,682.1", "청년도약계좌 (자산형성)", "—  (적금형, 미산출)"],
         ["서민금융 활성화 지원", "1,669.7", "서금원 직접취급 — 미소금융 / 소액생계비", "**4.1% / 6.8%**"],
         ["서민금융진흥원 출연(청년희망적금)", "1,657.4", "청년희망적금 (자산형성)", "—  (적금형, 미산출)"],
         ["서민금융진흥원 출연(햇살론15)", "900.0", "햇살론15", "—  (실적 계열 없음, §3-2)"],
         ["서민금융진흥원 출연(최저신용자 특례보증)", "560.0", "최저신용자 한시 특례보증", "대위변제율 31.4%('26.1Q)"],
         ["청년·대학생 소액금융 지원", "150.0", "햇살론유스", "**10.0%**"]],
        widths=[2900, 1000, 2870, 2300]))

    ins.add(body_para(doc,
        "※ 근로자햇살론(2024년 도달률 12.0%)은 금융회사 출연금과 보증 구조로 운영되어 세출예산에 "
        "대응 항목이 없다. 도달률이 낮은 상품일수록 세출 장부에서 아예 보이지 않거나 한 줄로 "
        "뭉뚱그려져 있다는 사실 자체가, 세출 집행률만으로는 이 정책 영역을 관리할 수 없다는 "
        "§2-1의 발견을 재확인한다."))

    ins.figure(doc, "pinpoint_execution_takeup.png",
               "[그림 3-1] 핀포인트 대조 — 같은 재원, 두 개의 장부 (2024)")

    ins.add(body_para(doc,
        "세 해 모두 재원 세부사업의 집행률은 사실상 100%다. 바스켓 가중집행률의 3년 표준편차는 "
        "**0.006%p** — 통계적으로 분산이 0이다. 반면 그 돈으로 공급된 상품의 도달률은 미소금융 "
        "4.0~4.3%, 소액생계비 6.2~6.8%, 근로자햇살론 10.0~13.2%, 햇살론유스 10.0~15.5%로 "
        "상품 간 3배 넘게 벌어지고 연도별로도 크게 움직인다(햇살론유스는 2023년 15.5% → 2024년 "
        "10.0% → 2025년 13.0%)."))

    ins.add(body_para(doc,
        "여기서 집행률이라는 지표의 성질이 드러난다. **분산이 0인 지표는 어떤 사업이 잘하고 있는지, "
        "어느 해에 나빠졌는지 구분해 주지 못한다 — 정보량이 없는 성과지표다.** 반대로 도달률은 "
        "상품별·연도별로 실제로 변동하고 그 변동이 정책적으로 해석 가능하다. 2022년을 100으로 둔 "
        "지수로 보면([그림 3-2]) 집행률 지수는 100 → 100 → 100으로 완전히 평탄한 반면, 도달률 "
        "지수는 근로자햇살론 132(개선), 미소금융 98(정체), 햇살론유스 88(악화)로 갈라진다. "
        "성과관리가 집행률만 본다면 이 세 갈래는 모두 똑같이 '만점'으로 보고된다. 이것이 도달률을 "
        "병행 지표로 도입해야 하는 이유이며, H1은 이 핀포인트 대조에 근거해 지지된다."))

    ins.figure(doc, "execution_takeup_index.png",
               "[그림 3-2] 집행률·도달률 지수 추이 (2022 = 100)")

    ins.add(body_para(doc,
        "해석의 절제. 첫째, 열린재정 결산은 세부사업까지만 공개되므로 세세사업별(예: '서민금융진흥원 "
        "출연(햇살론15)' 900억) 집행률은 직접 관측할 수 없다 — 상품별 재원의 집행률은 모(母) "
        "세부사업 값으로 대리했다. 둘째, 도달률은 유량(연간 건수) ÷ 저량(자격 가구)이므로 완전한 "
        "전달 아래에서도 100%가 되지 않는다(§3-2). 따라서 두 수치의 **'수준'을 뺄셈하지 않고 "
        "'분산'과 '추이'로 비교했다** — 집행률은 3년간 0.006%p 움직였고, 도달률은 같은 기간 상품에 "
        "따라 -12%에서 +32%까지 움직였다. 비교 가능한 것은 이 변동성이지 절대 수준의 차가 아니다."))
    print("✓ §2.3 핀포인트 대조 신설 (표 6-1·6-2, 그림 3-1·3-2)")

    # ══ 6. §4.2 LISA — FDR 보정 반영 ═══════════════════════════════
    p = find_para(doc, "취약 수요는 공간적으로 유의하게 뭉쳐 있다")
    set_text(p, (
        "취약 수요는 공간적으로 유의하게 뭉쳐 있다(I=0.245, p=0.044). 반면 CGI 자체의 전역 "
        "Moran's I는 0.122(p=0.138)로 유의하지 않은데, 이는 CGI가 공간 군집이 뚜렷한 수요지수와 "
        "공간 구조가 없는 공급부족지수(I=-0.151, p=0.313)의 가중합이기 때문이다 — 무작위 성분을 "
        "섞으면 군집성이 희석된다."))
    ins = Inserter(p)
    ins.add(body_para(doc,
        "LISA 국지 검정의 해석에는 다중비교 보정이 필요하다. 17개 시도를 동시에 검정하므로 미보정 "
        "p값을 그대로 쓰면 우연히 유의해지는 지역이 나오기 때문이다. 미보정 기준으로는 서울"
        "(p=0.038)·인천(p=0.008)이 High-High 군집이지만, **Benjamini-Hochberg FDR 보정을 "
        "적용하면 각각 0.322·0.143이 되어 유의성을 잃는다 — 보정 후 유의한 국지 군집은 한 곳도 "
        "없다**(산출물 13). 따라서 본 보고서는 '수도권 사각지대 벨트'를 확정된 군집이 아니라 "
        "방향성 관찰로만 보고한다. 17개 시도라는 표본으로는 '수요가 공간적으로 군집한다'는 것까지는 "
        "말할 수 있어도 '그 군집이 정확히 어느 시도인가'를 판별할 검정력이 부족하다는 것이 정직한 "
        "결론이다."))
    ins.add(body_para(doc,
        "다만 본 모듈의 핵심 대조는 이 보정에 영향받지 않는다. **수요는 공간적으로 군집하는데"
        "(p=0.044) 공급 접근성은 공간 구조가 전혀 없다(p=0.313)**는 것은 각각 단일 전역 검정의 "
        "결과이므로 다중비교 대상이 아니다. 공급 배치가 수요의 지리를 따라가지 못하고 있다는 뜻이며, "
        "'지역 단위 재배분' 처방(모듈 E)의 실증 근거는 여기에 선다."))
    print("✓ §4.2 LISA 다중비교 보정 반영")

    # ══ 7. §4.3 첫 문장 — 핀포인트 참조 ════════════════════════════
    p = find_para(doc, "전국 차원의 집행률×도달률 대조는")
    set_text(p, (
        "전국 차원의 집행률×도달률 대조는 §2-2~2-3에서 수행했다(광의 관련 사업 집행률 97.6%, "
        "서민금융 재원 세부사업 집행률 99.99~100.00% vs 도달률 4~15%). 집행률은 사업 단위, "
        "도달률·CGI는 지역 단위 지표이고 세부사업의 지역별 집행 분해는 공개되지 않으므로, 지역 "
        "차원 매트릭스는 접근성(공급)×CGI(미도달) 로 구성했다(중위수 분할)."))
    print("✓ §4.3 첫 문장 갱신")

    # ══ 8. §4.4 — 가중치·유의성 의존성 공개 ════════════════════════
    anchor = find_para(doc, "절대 CGI 1·2위인 경기·서울은 인구보정 시")
    ins = Inserter(anchor)
    ins.add(body_para(doc,
        "**가중치와 유의성의 관계 — 왜 가중치를 p값으로 고르지 않았는가.** CGI의 전역 Moran's I가 "
        "유의하지 않은(p=0.138) 이유는 구조적으로 명확하다. 공간 군집이 뚜렷한 수요지수(p=0.044)와 "
        "공간 구조가 없는 공급부족지수(p=0.313)를 섞기 때문이다. 따라서 수요 비중을 올리면 CGI의 "
        "p값은 기계적으로 내려간다. 이 의존성을 숨기지 않고 전부 공개한다."))
    ins.add(table_caption(doc, "[표 13-1]  CGI 가중치별 전역 Moran's I 와 국지 군집의 생존 여부"))
    ins.add(make_table(doc,
        ["수요 : 공급 가중치", "Moran's I", "순열 p값", "5% 유의", "10% 유의",
         "LISA FDR 보정 후\n유의 지역"],
        [["0.50 : 0.50", "-0.019", "0.390", "✗", "✗", "0곳"],
         ["0.60 : 0.40", "0.078", "0.203", "✗", "✗", "0곳"],
         ["**0.65 : 0.35  (본문 채택)**", "**0.122**", "**0.138**", "✗", "✗", "**0곳**"],
         ["0.70 : 0.30", "0.159", "0.092", "✗", "○", "0곳"],
         ["0.80 : 0.20", "0.210", "0.054", "✗", "○", "0곳"],
         ["0.90 : 0.10", "0.236", "0.046", "○", "○", "0곳"],
         ["1.00 : 0.00  (= 수요지수)", "0.245", "0.044", "○", "○", "0곳"]],
        widths=[2250, 1150, 1150, 900, 900, 1720]))
    ins.add(body_para(doc,
        "**p값이 가중치의 단조함수라는 사실 자체가 결론이다.** 5% 유의성을 얻으려면 수요 비중을 "
        "0.90까지 올려야 하는데, 그 지점의 'CGI'는 사실상 수요지수 그 자체(I=0.245 vs 0.236)여서 "
        "공급 축을 넣은 의미가 사라진다 — 유의한 CGI와 의미 있는 CGI는 양립하지 않는다. 더 결정적인 "
        "것은 맨 오른쪽 열이다. **어떤 가중치를 써도 FDR 보정 후 살아남는 국지 군집은 0곳이다"
        "**(인천의 보정 p값은 모든 가중치에서 0.143으로 고정). 즉 가중치를 조정해 전역 p값을 낮춘다 "
        "해도, 정작 정책적 서사가 기대는 '어느 지역이 사각지대 군집인가'라는 주장은 조금도 강해지지 "
        "않는다. 유의성을 기준으로 가중치를 고르는 것은 명세 탐색(specification search)이고 그렇게 "
        "얻은 별표는 아무것도 입증하지 못하므로, 본 연구는 분석 착수 시점에 정한 (0.65, 0.35)를 "
        "그대로 유지한다(산출물 13b). CGI의 가치는 공간 군집의 유의성이 아니라 순위 정보 — 가중치 "
        "3안·순위 정규화·인구보정 어디에서도 상위인 경기·서울·경남 — 에 있다."))
    print("✓ §4.4 가중치-유의성 의존성 공개 (표 13-1)")

    # ══ 9. 한계 — 집합 불일치 항목 갱신 ════════════════════════════
    p = find_para(doc, "집행률×도달률 대조의 집합 불일치")
    set_text(p, (
        "집행률×도달률 대조의 범위: §2-2의 광의 대조(관련 사업 521개의 집행률 97.6% vs 서민금융 "
        "상품 도달률 4~13%)는 같은 광의 정책군의 서로 다른 부분집합에서 산출된 지표로, 동일 사업의 "
        "이중 측정이 아니다. 이 집합 불일치를 해소하기 위해 §2-3에서 서민금융 상품의 재원 세부사업"
        "(복권기금 '서민금융 활성화 지원' + 금융위 '금융소비자보호')만으로 좁힌 핀포인트 대조를 별도 "
        "수행했고, **H1의 근거는 광의 대조가 아니라 이 핀포인트 대조에 둔다.** 남는 한계는 셋이다 — "
        "① 결산이 세부사업까지만 공개되어 세세사업별(상품별 재원) 집행률은 모 세부사업 값으로 "
        "대리했고, ② 근로자햇살론처럼 금융회사 출연·보증으로 운영되어 세출예산 항목이 없는 상품은 "
        "재원 집행률 자체를 관측할 수 없으며, ③ 도달률은 유량÷저량이라 수준을 집행률과 뺄셈할 수 "
        "없으므로 대조는 '수준 차'가 아니라 '분산과 추이의 차'로만 해석했다."))
    print("✓ 한계 — 집합 불일치 항목 갱신")

    # ══ 10. 한계 — 다중비교 항목 신설 ══════════════════════════════
    p = find_para(doc, "CGI의 시점 한계")
    ins = Inserter(p)
    ins.add(bullet_para(doc,
        "공간 국지 검정의 다중비교와 가중치 의존성: LISA는 17개 시도를 동시에 검정하므로 미보정 "
        "p값은 family-wise error 를 통제하지 못한다. Benjamini-Hochberg FDR 보정 후 유의한 국지 "
        "군집은 0곳이며(미보정 2곳), 본문은 서울·인천 High-High 를 '보정 후 비유의'로 명시하고 "
        "방향성 관찰로만 보고했다(§4-2). 전역 검정(수요지수 I=0.245, p=0.044)은 단일 검정이므로 "
        "보정 대상이 아니다. 아울러 CGI 가중치는 유의성이 아니라 사전 설계에 따라 (0.65, 0.35)로 "
        "고정했으며, 가중치-유의성 의존성 전체를 표 13-1·산출물 13b로 공개했다 — 수요 비중을 "
        "0.90까지 올리면 전역 p<0.05가 되지만 그 지수는 수요지수와 사실상 같아지고, 어떤 가중치에서도 "
        "국지 군집은 FDR 보정을 통과하지 못한다."))
    print("✓ 한계 — 다중비교 항목 신설")

    # ══ 11. 부록 B 표19 — 신규 산출물 4건 ══════════════════════════
    t19 = doc.tables[-1]
    NEW_ROWS = [
        ("13b_cgi_weight_moran_sensitivity.csv", "CGI 가중치별 전역 Moran's I·LISA FDR 생존 (p-해킹 점검)", "C"),
        ("17_pinpoint_execution_takeup.csv", "서민금융 재원 세부사업 집행률 × 상품 도달률 핀포인트 대조", "A"),
        ("17b_funding_product_map.csv", "재원 세세사업 → 상품 이름 매칭 (편성 패널)", "A"),
        ("18_execution_takeup_index.csv", "집행률·도달률 지수 추이 (2022=100)", "A"),
    ]
    tmpl = t19.rows[-1]
    for fname, desc, mod in NEW_ROWS:
        newrow = copy.deepcopy(tmpl._tr)
        t19._tbl.append(newrow)
        cells = t19.rows[-1].cells
        for cell, val in zip(cells, (fname, desc, mod)):
            for extra in list(cell.paragraphs)[1:]:
                extra._p.getparent().remove(extra._p)
            p0 = cell.paragraphs[0]
            for r in list(p0.runs):
                r._element.getparent().remove(r._element)
            r = p0.add_run(val)
            r.font.size = Pt(8.5)
    print(f"✓ 부록 B 표19 — 산출물 {len(NEW_ROWS)}건 추가")

    # ══ 12. 부록 B 스크립트 목록 ═══════════════════════════════════
    p = find_para(doc, "스크립트 (data/finance_contest/scripts/)")
    set_text(p, (
        "스크립트 (data/finance_contest/scripts/): download_public_data.py, download_kosis_data.py, "
        "download_openfiscal_execution.py(편성·결산·월별집행 수집 + 집행률 CSV 자동 산출), "
        "build_sflc_utf8.py, extract_koweps_nastab.py, run_contest_analysis.py(모듈 A·C·E), "
        "run_module_a_execution.py(모듈 A 확장: 집행률×도달률), "
        "run_module_a_pinpoint.py(모듈 A 핀포인트: 재원 세부사업 1:1 대조), "
        "run_module_b_takeup.py(모듈 B), run_module_c_spatial.py(모듈 C 확장 — LISA FDR 보정·"
        "가중치 민감도 포함), run_module_d_its.py(모듈 D), simulate_poyong_signal.py(모듈 E), "
        "render_charts.py, patch_final_report.py(외부 리뷰 반영 패치)."
    ))
    print("✓ 부록 B 스크립트 목록 갱신")

    # ══ 13. 부록 C 재현 절차 ═══════════════════════════════════════
    p = find_para(doc, "run_module_c_spatial.py — 모듈 C 확장")
    ins = Inserter(p)
    ins.add(bullet_para(doc,
        "python data/finance_contest/scripts/run_module_a_pinpoint.py — 모듈 A 핀포인트 "
        "(17·17b·18 산출 + 그림 3-1·3-2 렌더링)"))
    print("✓ 부록 C 재현 절차 갱신")

    # ══ 14. 참고문헌 — 공간통계·다중비교 ═══════════════════════════
    p = find_para(doc, "Chen & Guestrin(2016) XGBoost")
    set_text(p, (
        "Chen & Guestrin(2016) XGBoost, KDD; Lundberg & Lee(2017) SHAP, NeurIPS; "
        "Callaway & Sant'Anna(2021) J. Econometrics; Rao & Molina(2015) Small Area Estimation; "
        "Anselin(1995) Local Indicators of Spatial Association—LISA, Geographical Analysis 27(2); "
        "Benjamini & Hochberg(1995) Controlling the False Discovery Rate, JRSS-B 57(1); "
        "Caldas de Castro & Singer(2006) Controlling the False Discovery Rate in LISA, "
        "Geographical Analysis 38(2)"
    ))
    print("✓ 참고문헌 갱신")

    doc.save(str(REPORT))
    print(f"\n저장 완료: {REPORT.name}")


if __name__ == "__main__":
    main()
