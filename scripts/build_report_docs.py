#!/usr/bin/env python3
"""Build DOCX + HTML from a report markdown (기본: 4_분석결과/poyong_policy_gap_full_report.md).

- 표는 실제 Word 표 객체로, 차트는 charts_docx/*.png 를 폭 6.5in 로 실제 임베드한다.
- HTML 은 python-markdown(tables 확장) + 원본과 동일한 CSS 로 생성한다.

    python3 scripts/build_report_docs.py                # 기본 보고서
    python3 scripts/build_report_docs.py analysis/other_report.md   # 다른 md → 같은 이름 .docx/.html
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

BASE = Path(__file__).resolve().parents[1]
ANALYSIS = BASE / "4_분석결과"
MD_PATH = ANALYSIS / "poyong_policy_gap_full_report.md"
DOCX_PATH = ANALYSIS / "poyong_policy_gap_full_report.docx"
HTML_PATH = ANALYSIS / "poyong_policy_gap_full_report.html"
CHARTS_PNG = ANALYSIS / "charts_docx"

IMG_WIDTH_IN = 6.5

HTML_CSS = """
  body { font-family: "Noto Sans CJK KR", "Malgun Gothic", Arial, sans-serif; line-height: 1.65; color: #111827; }
  h1 { font-size: 26pt; margin-bottom: 18px; }
  h2 { font-size: 18pt; margin-top: 30px; border-bottom: 1px solid #d1d5db; padding-bottom: 6px; }
  h3 { font-size: 14pt; margin-top: 22px; }
  table { border-collapse: collapse; width: 100%; margin: 12px 0 18px; font-size: 9.5pt; }
  th, td { border: 1px solid #d1d5db; padding: 6px 8px; vertical-align: top; }
  th { background: #f3f4f6; font-weight: 700; }
  img { max-width: 100%; height: auto; margin: 10px 0 18px; }
  code { background: #f3f4f6; padding: 1px 4px; border-radius: 3px; }
  p { margin: 8px 0; }
"""

INLINE_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")


def add_inline_runs(paragraph, text: str, base_bold: bool = False) -> None:
    for part in INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
        else:
            run = paragraph.add_run(part)
            if base_bold:
                run.bold = True


def set_cell_shading(cell, hex_fill: str) -> None:
    shd = cell._tc.get_or_add_tcPr().makeelement(qn("w:shd"), {})
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hex_fill)
    cell._tc.get_or_add_tcPr().append(shd)


def add_table(doc: Document, header: list[str], rows: list[list[str]]) -> None:
    table = doc.add_table(rows=len(rows) + 1, cols=len(header))
    table.style = "Table Grid"
    table.autofit = True
    for j, text in enumerate(header):
        cell = table.rows[0].cells[j]
        cell.text = ""
        para = cell.paragraphs[0]
        add_inline_runs(para, text.replace("**", ""), base_bold=True)
        for run in para.runs:
            run.font.size = Pt(9)
        set_cell_shading(cell, "F3F4F6")
    for i, row in enumerate(rows, start=1):
        for j in range(len(header)):
            cell = table.rows[i].cells[j]
            cell.text = ""
            para = cell.paragraphs[0]
            add_inline_runs(para, row[j] if j < len(row) else "")
            for run in para.runs:
                run.font.size = Pt(9)
    doc.add_paragraph()


def split_md_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def build_docx(md_lines: list[str], docx_path=None) -> None:
    doc = Document()
    # python-docx 기본 템플릿의 <w:zoom> 은 필수 속성 percent 가 없어 OOXML 검증에 걸린다.
    zoom = doc.settings.element.find(qn("w:zoom"))
    if zoom is not None and zoom.get(qn("w:percent")) is None:
        zoom.set(qn("w:percent"), "100")
    for style_name, size in (("Normal", 10.5), ("Title", 22), ("Heading 1", 15), ("Heading 2", 12.5)):
        style = doc.styles[style_name]
        style.font.size = Pt(size)
        if style_name != "Normal":
            style.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

    i = 0
    while i < len(md_lines):
        line = md_lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.startswith("# "):
            doc.add_paragraph(line[2:].strip(), style="Title")
        elif line.startswith("## "):
            doc.add_paragraph(line[3:].strip(), style="Heading 1")
        elif line.startswith("### "):
            doc.add_paragraph(line[4:].strip(), style="Heading 2")
        elif line.startswith("|"):
            block = []
            while i < len(md_lines) and md_lines[i].strip().startswith("|"):
                block.append(md_lines[i].strip())
                i += 1
            header = split_md_row(block[0])
            body = [split_md_row(r) for r in block[2:]]  # block[1] = 구분선
            add_table(doc, header, body)
            continue
        elif line.startswith("!["):
            match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", line.strip())
            if match:
                stem = Path(match.group(2)).stem
                png = CHARTS_PNG / f"{stem}.png"
                if png.exists():
                    para = doc.add_paragraph()
                    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    # 세로로 긴 이미지(모바일 스크린샷)는 폭 고정 시 페이지를 넘긴다 —
                    # 높이 8in 안에 들어오도록 폭을 축소해 맞춘다.
                    try:
                        from PIL import Image

                        with Image.open(png) as im:
                            aspect = im.width / im.height
                        width_in = min(IMG_WIDTH_IN, 8.0 * aspect)
                    except Exception:
                        width_in = IMG_WIDTH_IN
                    para.add_run().add_picture(str(png), width=Inches(width_in))
                else:
                    doc.add_paragraph(f"[차트 누락: {stem}]")
        elif re.match(r"^\d+\.\s", line):
            para = doc.add_paragraph(style="List Number")
            add_inline_runs(para, re.sub(r"^\d+\.\s+", "", line))
        elif line.startswith("- "):
            para = doc.add_paragraph(style="List Bullet")
            add_inline_runs(para, line[2:])
        else:
            # 연속 줄을 한 문단으로 합침 (trailing 2-space 는 Markdown 강제 개행 -> 문단 분리)
            text_lines = [line.strip()]
            while i + 1 < len(md_lines) and not md_lines[i].endswith("  "):
                nxt = md_lines[i + 1].rstrip()
                if not nxt.strip() or nxt.lstrip().startswith(("#", "|", "!", "- ")) or re.match(r"^\d+\.\s", nxt):
                    break
                text_lines.append(nxt.strip())
                i += 1
            para = doc.add_paragraph()
            add_inline_runs(para, " ".join(text_lines))
        i += 1
    doc.save(docx_path or DOCX_PATH)


def build_html(md_text: str, html_path=None) -> None:
    import markdown

    body = markdown.markdown(md_text, extensions=["tables", "toc"])
    title_match = re.search(r"^# (.+)$", md_text, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else "분석보고서"
    html = f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<title>{title}</title>
<style>{HTML_CSS}</style>
</head>
<body>
{body}
</body>
</html>
"""
    (html_path or HTML_PATH).write_text(html, encoding="utf-8")


def main() -> None:
    import sys

    if len(sys.argv) > 1:
        md_path = Path(sys.argv[1]).resolve()
        docx_path = md_path.with_suffix(".docx")
        html_path = md_path.with_suffix(".html")
    else:
        md_path, docx_path, html_path = MD_PATH, DOCX_PATH, HTML_PATH
    md_text = md_path.read_text(encoding="utf-8")
    build_docx(md_text.splitlines(), docx_path)
    build_html(md_text, html_path)
    print(f"wrote {docx_path}")
    print(f"wrote {html_path}")


if __name__ == "__main__":
    main()
