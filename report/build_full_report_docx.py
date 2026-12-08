"""Build the full CSC895 report as DOCX from the SFSU template + Markdown draft."""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

ROOT = Path(__file__).resolve().parent
MD = ROOT / "CSC895_Project_Report.md"
TEMPLATE = Path(
    r"C:\Users\nabee\Downloads\drive-download-20261105T011146Z-1-001"
    r"\Masters-Thesis-and-Creative-Work-Template.docx"
)
OUT = ROOT / "CSC895_Project_Report.docx"
FIG_WIDTH = Inches(6.3)


def resolve_image(src: str) -> Path | None:
    """Prefer high-res PNG for Word; fall back to SVG path's PNG twin."""
    path = (ROOT / src).resolve()
    if path.suffix.lower() == ".svg":
        png = path.with_suffix(".png")
        if png.exists():
            return png
        return None
    if path.exists():
        return path
    return None


def set_run_font(run, *, size=11, bold=False, italic=False, name="Times New Roman"):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor(0x11, 0x11, 0x11)


def add_paragraph(doc, text: str, *, style=None, bold=False, italic=False, size=11, space_after=8):
    p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    # inline code / bold / italic (simple)
    parts = re.split(r"(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)", text)
    for part in parts:
        if not part:
            continue
        if part.startswith("`") and part.endswith("`"):
            run = p.add_run(part[1:-1])
            set_run_font(run, size=size, name="Courier New")
        elif part.startswith("**") and part.endswith("**"):
            run = p.add_run(part[2:-2])
            set_run_font(run, size=size, bold=True)
        elif part.startswith("*") and part.endswith("*"):
            run = p.add_run(part[1:-1])
            set_run_font(run, size=size, italic=True)
        else:
            run = p.add_run(part)
            set_run_font(run, size=size, bold=bold, italic=italic)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    return p


def add_heading(doc, text: str, level: int):
    # Prefer template styles when present
    style_name = {1: "Heading 1", 2: "Heading 2", 3: "Heading 3"}.get(level, "Heading 2")
    try:
        p = doc.add_paragraph(text, style=style_name)
    except KeyError:
        p = doc.add_paragraph()
        run = p.add_run(text)
        set_run_font(run, size=16 - level, bold=True)
    return p


def add_figure(doc, image_path: Path, caption: str):
    """Insert figure + caption together; page-break after to avoid orphan captions."""
    with Image.open(image_path) as im:
        w, h = im.size
    max_w = 6.3
    # Leave room for caption within a typical letter-size text block.
    max_h = 7.8
    aspect = h / max(w, 1)
    width = max_w
    height = width * aspect
    # Prefer full width; only shrink if image+caption would exceed the page.
    if height > max_h:
        height = max_h
        width = height / max(aspect, 1e-6)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(8)
    run = p.add_run()
    run.add_picture(str(image_path), width=Inches(width))
    cap = doc.add_paragraph()
    set_run_font(cap.add_run(caption), size=10, italic=True)
    cap.paragraph_format.space_after = Pt(10)
    cap.paragraph_format.space_before = Pt(4)
    # Break after the caption so the next figure/section starts cleanly.
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def add_table(doc, rows: list[list[str]]):
    if not rows:
        return
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    for r_i, row in enumerate(rows):
        for c_i, cell in enumerate(row):
            table.cell(r_i, c_i).text = cell
            for paragraph in table.cell(r_i, c_i).paragraphs:
                for run in paragraph.runs:
                    set_run_font(run, size=9, bold=(r_i == 0))
    doc.add_paragraph()


def clear_body(doc: Document) -> None:
    body = doc.element.body
    for child in list(body):
        if child.tag.endswith("sectPr"):
            continue
        body.remove(child)


def convert(doc: Document, md: str) -> None:
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]

        if line.strip().startswith("<!--"):
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
            i += 1
            continue

        if line.startswith("# "):
            add_heading(doc, line[2:].strip(), 1)
            i += 1
            continue
        if line.startswith("## "):
            add_heading(doc, line[3:].strip(), 2)
            i += 1
            continue
        if line.startswith("### "):
            add_heading(doc, line[4:].strip(), 3)
            i += 1
            continue
        if line.startswith("#### "):
            add_heading(doc, line[5:].strip(), 3)
            i += 1
            continue

        if line.strip() == "---":
            i += 1
            continue

        m_img = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", line.strip())
        if m_img:
            alt, src = m_img.group(1), m_img.group(2)
            caption = ""
            if i + 1 < len(lines) and lines[i + 1].startswith("*") and lines[i + 1].endswith("*"):
                caption = lines[i + 1].strip("*")
                i += 2
            else:
                caption = alt
                i += 1
            img = resolve_image(src)
            if img is not None:
                add_figure(doc, img, caption)
            else:
                add_paragraph(doc, f"[Missing figure: {src}]", italic=True)
            continue

        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|\s*-+", lines[i + 1]):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if re.match(r"^\|\s*-+", lines[i]):
                    i += 1
                    continue
                cells = [c.strip() for c in lines[i].strip("|").split("|")]
                rows.append(cells)
                i += 1
            add_table(doc, rows)
            if i < len(lines) and lines[i].startswith("*") and lines[i].endswith("*"):
                add_paragraph(doc, lines[i].strip("*"), italic=True, size=10)
                i += 1
            continue

        if line.startswith("- ") or re.match(r"^\d+\.\s+", line):
            items = []
            while i < len(lines) and (lines[i].startswith("- ") or re.match(r"^\d+\.\s+", lines[i])):
                items.append(re.sub(r"^(- |\d+\.\s+)", "", lines[i]))
                i += 1
            for item in items:
                try:
                    p = doc.add_paragraph(style="List Bullet")
                except KeyError:
                    p = doc.add_paragraph(style=None)
                    p.add_run("• ")
                # Remove any default run text the style may have inserted
                if p.runs:
                    p.runs[0].text = ""
                parts = re.split(r"(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)", item)
                for part in parts:
                    if not part:
                        continue
                    if part.startswith("`") and part.endswith("`"):
                        run = p.add_run(part[1:-1])
                        set_run_font(run, size=11, name="Courier New")
                    elif part.startswith("**") and part.endswith("**"):
                        run = p.add_run(part[2:-2])
                        set_run_font(run, size=11, bold=True)
                    elif part.startswith("*") and part.endswith("*"):
                        run = p.add_run(part[1:-1])
                        set_run_font(run, size=11, italic=True)
                    else:
                        run = p.add_run(part)
                        set_run_font(run, size=11)
            continue

        if line.strip() == "":
            i += 1
            continue

        # paragraph: gather until blank
        buf = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].startswith("#") and not lines[i].startswith("|") and not lines[i].startswith("!") and not lines[i].startswith("- ") and not re.match(r"^\d+\.\s+", lines[i]) and lines[i].strip() != "---":
            if lines[i].startswith("*") and lines[i].endswith("*"):
                break
            buf.append(lines[i].strip())
            i += 1
        add_paragraph(doc, " ".join(buf))


def main() -> None:
    if not TEMPLATE.exists():
        raise SystemExit(f"Template not found: {TEMPLATE}")
    doc = Document(str(TEMPLATE))
    clear_body(doc)
    convert(doc, MD.read_text(encoding="utf-8"))
    doc.save(str(OUT))
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
