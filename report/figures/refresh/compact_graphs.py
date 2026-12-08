"""Compact remaining tall progression graphs with LR Graphviz layout."""
from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
SRC = OUT / "source"
EXAMPLES = ROOT / "outputs" / "shared_space_pack_demo" / "packed"

spec = importlib.util.spec_from_file_location("rb", OUT / "build_figure_refresh.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def compact(stem: str, fname: str, rankdir: str = "LR") -> float:
    artifact = json.loads((EXAMPLES / fname).read_text(encoding="utf-8"))
    edges = [tuple(e) for e in artifact["leads_to"] if e[0] != e[1]]
    needed = [tuple(p) for p in artifact["needed_for"]]
    lines = [
        "digraph G {",
        f"  rankdir={rankdir};",
        '  graph [bgcolor="white", pad="0.08", nodesep="0.20", ranksep="0.30", '
        'splines=true, fontname="Arial"];',
        '  node [shape=box, style="rounded,filled", fontname="Arial", fontsize=11, '
        'margin="0.06,0.04", color="#222222", penwidth=1.1];',
        '  edge [color="#333333", arrowsize=0.65, penwidth=1.05];',
    ]
    for node in artifact["nodes"]:
        fill = m.node_fill(node)
        font = m.text_color_for(fill)
        label = m.node_label(node)
        extra = ", peripheries=2" if m._kind_of(node) == "lock" else ""
        lines.append(
            f'  "{node}" [label="{label}", fillcolor="{fill}", fontcolor="{font}"{extra}];'
        )
    edge_set = set(edges)
    for a, b in edges:
        lines.append(f'  "{a}" -> "{b}";')
    for src, dst in sorted(needed):
        if (src, dst) in edge_set or m._kind_of(src) != "key":
            continue
        color = m.node_fill(src)
        lines.append(
            f'  "{src}" -> "{dst}" [style=dashed, color="{color}", '
            f"constraint=false, arrowsize=0.6, penwidth=1.3];"
        )
    lines.append("}")
    dot = SRC / f"{stem}.dot"
    dot.write_text("\n".join(lines), encoding="utf-8")
    for fmt in ("svg", "pdf", "png"):
        out = OUT / f"{stem}.{fmt}"
        cmd = ["dot", f"-T{fmt}", str(dot), "-o", str(out)]
        if fmt == "png":
            cmd = ["dot", "-Tpng", "-Gdpi=300", str(dot), "-o", str(out)]
        subprocess.run(cmd, check=True)
    im = Image.open(OUT / f"{stem}.png")
    hin = im.height / im.width * 6.5
    print(stem, im.size, round(hin, 2), "in")
    return hin


def main() -> None:
    for stem, fname in (
        ("fig03_asp_natural_1", "asp_natural_1.json"),
        ("fig08_procedural_short_spine_3", "procedural_short_spine_3.json"),
        ("fig10_asp_optional_rooms_6", "asp_optional_rooms_6.json"),
    ):
        hin = compact(stem, fname, "LR")
        if hin > 7.2:
            compact(stem, fname, "TB")


if __name__ == "__main__":
    main()
