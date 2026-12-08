"""Render the CSC895 Markdown draft to a paged HTML document for layout checks."""
from __future__ import annotations

import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MD = ROOT / "CSC895_Project_Report.md"
OUT = ROOT / "CSC895_Project_Report.html"

CSS = """
@page {
  size: letter;
  margin: 1in;
  @bottom-center {
    content: counter(page);
    font-family: "Times New Roman", Times, serif;
    font-size: 10pt;
  }
}
html { counter-reset: page; }
body {
  font-family: "Times New Roman", Times, serif;
  font-size: 11pt;
  line-height: 1.35;
  color: #111;
  max-width: 7in;
  margin: 0 auto;
  padding: 0.6in 0.4in 1in;
}
h1 { font-size: 16pt; text-align: center; margin: 0.8em 0 0.4em; page-break-before: avoid; }
h2 { font-size: 13pt; margin-top: 1.4em; border-bottom: 1px solid #ccc; padding-bottom: 0.15em; page-break-after: avoid; }
h3 { font-size: 12pt; margin-top: 1.1em; page-break-after: avoid; }
p, li { text-align: justify; }
ul, ol { padding-left: 1.4em; }
table {
  border-collapse: collapse;
  width: 100%;
  margin: 0.8em 0 0.3em;
  font-size: 10pt;
  page-break-inside: avoid;
}
th, td {
  border: 1px solid #444;
  padding: 0.28em 0.4em;
  vertical-align: top;
}
th { background: #f3f3f3; }
caption, .figcap, em.figcap, p.figcap {
  display: block;
  font-size: 10pt;
  text-align: left;
  margin: 0.25em 0 1em;
}
figure.report-fig {
  page-break-before: auto;
  page-break-after: always;
  page-break-inside: avoid;
  margin: 0.3em 0 1.2em;
  text-align: center;
}
figure.report-fig img {
  max-width: 100%;
  max-height: 7.4in;
  width: auto;
  height: auto;
  object-fit: contain;
  display: block;
  margin: 0 auto 0.3em;
}
figure.report-fig img.pixelmap {
  image-rendering: pixelated;
  image-rendering: crisp-edges;
  -ms-interpolation-mode: nearest-neighbor;
}
figure.report-fig figcaption,
p.figcap {
  display: block;
  font-size: 10pt;
  text-align: left;
  margin: 0.2em 0 0;
  page-break-before: avoid;
}
hr { border: none; border-top: 1px solid #bbb; margin: 1.5em 0; }
code, pre { font-family: Consolas, "Courier New", monospace; font-size: 9.5pt; }
pre {
  background: #f7f7f7;
  border: 1px solid #ddd;
  padding: 0.5em;
  overflow-x: auto;
  white-space: pre-wrap;
}
.meta { text-align: center; margin-bottom: 1.2em; }
.toc a { text-decoration: none; color: #111; }
@media print {
  body { max-width: none; padding: 0; margin: 0; }
  h2 { page-break-before: auto; }
  a { color: inherit; text-decoration: none; }
}
"""


def inline(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return text


def convert(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    in_table = False
    in_code = False
    code_lines: list[str] = []
    para: list[str] = []

    def flush_para() -> None:
        nonlocal para
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para = []

    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            flush_para()
            if in_code:
                out.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
                code_lines = []
                in_code = False
            else:
                in_code = True
            i += 1
            continue
        if in_code:
            code_lines.append(line)
            i += 1
            continue

        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|\s*-+", lines[i + 1]):
            flush_para()
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if re.match(r"^\|\s*-+", lines[i]):
                    i += 1
                    continue
                cells = [c.strip() for c in lines[i].strip("|").split("|")]
                rows.append(cells)
                i += 1
            if not rows:
                continue
            out.append("<table>")
            out.append("<tr>" + "".join(f"<th>{inline(c)}</th>" for c in rows[0]) + "</tr>")
            for row in rows[1:]:
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>")
            out.append("</table>")
            # caption-like italic line after table
            if i < len(lines) and lines[i].startswith("*") and lines[i].endswith("*"):
                out.append('<p class="figcap">' + inline(lines[i].strip("*")) + "</p>")
                i += 1
            continue

        m_img = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", line.strip())
        if m_img:
            flush_para()
            alt, src = m_img.group(1), m_img.group(2)
            # Prefer PNG twin for print engines that rasterize poorly; keep SVG when alone.
            png = Path(src).with_suffix(".png")
            use_src = src
            if src.lower().endswith(".svg") and (ROOT / png).exists():
                # Use high-DPI PNG for print fidelity; SVG remains on disk for editing.
                use_src = str(png).replace("\\", "/")
            cls = ' class="pixelmap"' if "map" in use_src else ""
            caption = ""
            if i + 1 < len(lines) and lines[i + 1].startswith("*") and lines[i + 1].endswith("*"):
                caption = inline(lines[i + 1].strip("*"))
                i += 2
            else:
                i += 1
            out.append("<figure class=\"report-fig\">")
            # Keep relative paths; print engines resolve against the HTML URL.
            out.append(
                f'<img{cls} src="{html.escape(use_src)}" alt="{html.escape(alt)}" '
                f'loading="eager">'
            )
            if caption:
                out.append(f"<figcaption>{caption}</figcaption>")
            out.append("</figure>")
            continue

        if line.startswith("# "):
            flush_para()
            out.append(f"<h1>{inline(line[2:])}</h1>")
        elif line.startswith("## "):
            flush_para()
            title = line[3:]
            anchor = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            out.append(f'<h2 id="{anchor}">{inline(title)}</h2>')
        elif line.startswith("#### "):
            flush_para()
            out.append(f"<h4>{inline(line[5:])}</h4>")
        elif line.startswith("### "):
            flush_para()
            out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.strip() == "---":
            flush_para()
            out.append("<hr>")
        elif line.strip().startswith("<!--"):
            flush_para()
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
            i += 1
            continue
        elif line.startswith("- "):
            flush_para()
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append("<li>" + inline(lines[i][2:]) + "</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        elif re.match(r"^\d+\.\s+", line):
            flush_para()
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i]):
                items.append("<li>" + inline(re.sub(r"^\d+\.\s+", "", lines[i])) + "</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue
        elif line.strip() == "":
            flush_para()
        else:
            para.append(line.strip())
        i += 1
    flush_para()
    return "\n".join(out)


def main() -> None:
    body = convert(MD.read_text(encoding="utf-8"))
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>CSC 895 Project Report</title>
<style>{CSS}</style>
</head>
<body>
{body}
</body>
</html>
"""
    OUT.write_text(doc, encoding="utf-8")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
