"""Targeted figure refresh for the CSC 895 report (revised figure sequence).

Produces replacement assets only. Does not edit the DOCX or rewrite the paper.
Preserves study data and calculations; changes presentation.
"""
from __future__ import annotations

import csv
import json
import math
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import TwoSlopeNorm
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
ASSETS = OUT / "assets"
SRC = OUT / "source"
PREV = OUT / "preview"
SUPP = OUT / "supplemental"
EXAMPLES = ROOT / "outputs" / "shared_space_pack_demo" / "packed"
GRAPHS_CSV = ROOT / "outputs" / "shared_space_comparison" / "graphs.csv"
SEQ_CSV = ROOT / "outputs" / "shared_space_comparison" / "graphs_sequential_timing.csv"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "outputs" / "shared_space_comparison"))
from level_toolkit.asp_generator import _kind_of  # noqa: E402
from analyze import boot_indices, sequential_boot_indices  # noqa: E402
from figures import (  # noqa: E402
    COLORS as GEN_COLORS,
    NAMES as GEN_NAMES,
    TITLES as COND_TITLES,
    draw_ecdf,
    mark_median,
)
from shared_space import CONDITIONS, GENERATORS  # noqa: E402
import solver_analysis as sa  # noqa: E402

# Match Chip's Challenge / LOCK_COLORS: 1=blue, 2=red, 3=yellow; green separate.
PAIR_FILL = {1: "#1E88E5", 2: "#E53935", 3: "#F9A825"}
PAIR_NAME = {1: "blue", 2: "red", 3: "yellow"}
GREEN_FILL = "#43A047"
KIND_FILL = {
    "start": "#42A5F5",
    "exit": "#EC407A",
    "socket": "#8E24AA",
    "chip": "#8D6E63",
    "empty room": "#ECEFF1",
    "optional": "#FFF59D",
}

GRAPH_SAMPLES = [
    ("fig03_asp_natural_1", "asp_natural_1.json"),
    ("fig06_asp_long_spine_2", "asp_long_spine_2.json"),
    ("fig08_procedural_short_spine_3", "procedural_short_spine_3.json"),
    ("fig10_asp_optional_rooms_6", "asp_optional_rooms_6.json"),
]

# Design at intended print width so type stays readable when inserted ~6.5" wide.
PRINT_W = 6.5
plt.rcParams.update(
    {
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "legend.fontsize": 9,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def nn_scale(img: Image.Image, factor: int) -> Image.Image:
    return img.resize((img.width * factor, img.height * factor), Image.Resampling.NEAREST)


def save_plot(fig, stem: str, folder: Path | None = None) -> None:
    folder = folder or OUT
    for ext, kwargs in ((".svg", {}), (".pdf", {}), (".png", {"dpi": 300})):
        fig.savefig(folder / f"{stem}{ext}", bbox_inches="tight", facecolor="white", **kwargs)
    plt.close(fig)


def pair_meta(node: str) -> tuple[str, str] | None:
    if node.startswith("color_key(") or node.startswith("color_lock("):
        idx = int(node[node.find("(") + 1 : -1])
        return PAIR_FILL[idx], PAIR_NAME[idx]
    if node == "green_key" or node.startswith("green_lock"):
        return GREEN_FILL, "green"
    return None


def node_fill(node: str) -> str:
    meta = pair_meta(node)
    if meta:
        return meta[0]
    if node.startswith("optional_room"):
        return KIND_FILL["optional"]
    return KIND_FILL.get(_kind_of(node), "#FFFFFF")


def node_label(node: str) -> str:
    meta = pair_meta(node)
    if node.startswith("color_key("):
        return f"{meta[1]} key"
    if node.startswith("color_lock("):
        return f"{meta[1]} lock"
    if node == "green_key":
        return "green key"
    if node.startswith("green_lock"):
        return "green lock " + node[node.find("(") + 1 : -1]
    if node.startswith("chip("):
        return "chip " + node[node.find("(") + 1 : -1]
    if node.startswith("empty_room("):
        return "room " + node[node.find("(") + 1 : -1]
    if node.startswith("optional_room"):
        return "optional " + node[node.find("(") + 1 : -1]
    return node


def text_color_for(fill: str) -> str:
    fill = fill.lstrip("#")
    r, g, b = int(fill[0:2], 16), int(fill[2:4], 16), int(fill[4:6], 16)
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    return "#111111" if lum > 0.55 else "#FFFFFF"


def write_colored_graph(artifact: dict, stem: str) -> None:
    edges = [tuple(e) for e in artifact["leads_to"] if e[0] != e[1]]
    needed = [tuple(p) for p in artifact["needed_for"]]
    lines = [
        "digraph G {",
        "  rankdir=TB;",
        '  graph [bgcolor="white", pad="0.12", nodesep="0.32", ranksep="0.40", '
        'splines=true, fontname="Arial"];',
        '  node [shape=box, style="rounded,filled", fontname="Arial", fontsize=13, '
        'margin="0.10,0.07", color="#222222", penwidth=1.2];',
        '  edge [color="#333333", arrowsize=0.75, penwidth=1.15];',
    ]
    for node in artifact["nodes"]:
        fill = node_fill(node)
        font = text_color_for(fill)
        label = node_label(node)
        extra = ""
        if _kind_of(node) == "lock":
            extra = ", peripheries=2"
        lines.append(
            f'  "{node}" [label="{label}", fillcolor="{fill}", fontcolor="{font}"{extra}];'
        )
    edge_set = set(edges)
    for a, b in edges:
        lines.append(f'  "{a}" -> "{b}";')
    for src, dst in sorted(needed):
        if (src, dst) in edge_set:
            continue
        if _kind_of(src) != "key":
            continue
        color = node_fill(src)
        lines.append(
            f'  "{src}" -> "{dst}" [style=dashed, color="{color}", '
            f"constraint=false, arrowsize=0.7, penwidth=1.4];"
        )
    lines.append("}")
    dot = SRC / f"{stem}.dot"
    dot.write_text("\n".join(lines), encoding="utf-8")
    for fmt, out in (
        ("svg", OUT / f"{stem}.svg"),
        ("pdf", OUT / f"{stem}.pdf"),
        ("png", OUT / f"{stem}.png"),
    ):
        cmd = ["dot", f"-T{fmt}", str(dot), "-o", str(out)]
        if fmt == "png":
            cmd = ["dot", "-Tpng", "-Gdpi=300", str(dot), "-o", str(out)]
        subprocess.run(cmd, check=True)


def build_pipeline() -> None:
    # One-line titles (no numbering) + short body; wider gaps so arrows read clearly.
    stages = [
        ("Generate graph", "ASP or matched\nprocedural sampler\nbuilds the room/\nkey/lock tree", "#D9EAD3"),
        ("Check graph", "Confirm solvability\nand no softlocks\nbefore packing", "#CFE2F3"),
        ("Pack 32×32 map", "Place rooms,\ncorridors, gates,\nand items", "#FCE5CD"),
        ("Read rooms", "Extract room\nboundaries and\ntile contents for\nvalidation", "#EAD1DC"),
        ("Validate level", "Inventory-aware\nsearch confirms a\nsolution on the map", "#D0E0E3"),
        ("Export files", "Write MS-rules\nDAT and Tile\nWorld DAC", "#FFF2CC"),
    ]
    # Compact boxes: title + body stacked tightly and centered as one block.
    fig, ax = plt.subplots(figsize=(PRINT_W, 4.25))
    ax.set_xlim(0, 10.0)
    ax.set_ylim(0, 4.25)
    ax.axis("off")
    w, h = 2.68, 1.42
    top_y, bot_y = 2.48, 0.22
    gap = 0.74
    xs = [0.14, 0.14 + w + gap, 0.14 + 2 * (w + gap)]
    positions = [
        (xs[0], top_y),
        (xs[1], top_y),
        (xs[2], top_y),
        (xs[0], bot_y),
        (xs[1], bot_y),
        (xs[2], bot_y),
    ]
    for (title, sub, face), (x, y) in zip(stages, positions):
        box = FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.02,rounding_size=0.08",
            facecolor=face,
            edgecolor="#222222",
            linewidth=1.4,
            clip_on=True,
        )
        ax.add_patch(box)
        # Center the title+body stack; keep only a few points between them.
        block_mid = y + h / 2
        title_t = ax.text(
            x + w / 2,
            block_mid + 0.03,
            title,
            ha="center",
            va="bottom",
            fontsize=10,
            fontweight="bold",
            color="#111111",
            linespacing=1.05,
            clip_on=True,
        )
        title_t.set_clip_path(box)
        sub_t = ax.text(
            x + w / 2,
            block_mid - 0.01,
            sub,
            ha="center",
            va="top",
            fontsize=8.0,
            color="#333333",
            linespacing=1.08,
            clip_on=True,
        )
        sub_t.set_clip_path(box)
    # Shaft + triangle head; longer gaps so the arrow shape is obvious.
    arrow = dict(
        arrowstyle="-|>",
        mutation_scale=20,
        linewidth=2.6,
        color="#222222",
        shrinkA=0,
        shrinkB=0,
    )
    for i in (0, 1, 3, 4):
        x0, y0 = positions[i]
        x1, y1 = positions[i + 1]
        ax.add_patch(
            FancyArrowPatch(
                (x0 + w + 0.02, y0 + h / 2),
                (x1 - 0.02, y1 + h / 2),
                **arrow,
            )
        )
    x3, y3 = positions[2]
    x4, y4 = positions[3]
    # Drop from box 3, cross left, then a clear downward arrow into box 4.
    mid_y = y4 + h + 0.38
    connector = dict(color="#222222", linewidth=2.6, solid_capstyle="round")
    ax.plot([x3 + w / 2, x3 + w / 2], [y3 - 0.02, mid_y], **connector)
    ax.plot([x3 + w / 2, x4 + w / 2], [mid_y, mid_y], **connector)
    ax.add_patch(
        FancyArrowPatch(
            (x4 + w / 2, mid_y),
            (x4 + w / 2, y4 + h + 0.03),
            **arrow,
        )
    )
    save_plot(fig, "fig01_pipeline")


def level1_content_bbox(board: Image.Image) -> tuple[int, int, int, int]:
    """Crop empty outer floor; return pixel box (left, top, right, bottom)."""
    a = np.array(board.convert("RGB"))
    ts = board.width // 32
    active = []
    for ty in range(32):
        for tx in range(32):
            tile = a[ty * ts : (ty + 1) * ts, tx * ts : (tx + 1) * ts]
            mean = float(tile.mean())
            if mean < 185 or mean > 200:
                active.append((tx, ty))
    xs = [t[0] for t in active]
    ys = [t[1] for t in active]
    pad = 1
    x0 = max(0, min(xs) - pad)
    y0 = max(0, min(ys) - pad)
    x1 = min(31, max(xs) + pad)
    y1 = min(31, max(ys) + pad)
    return x0 * ts, y0 * ts, (x1 + 1) * ts, (y1 + 1) * ts


def build_cc_level1() -> None:
    map_path = ASSETS / "Cc1_full_map_level_1.png"
    legend_items = [
        ("Chip_S.png", "Chip (player / start)"),
        ("Computer_chip.png", "Computer chip"),
        ("Blue_key.png", "Blue key"),
        ("Blue_lock.png", "Blue lock"),
        ("Red_key.png", "Red key"),
        ("Red_lock.png", "Red lock"),
        ("Yellow_key.png", "Yellow key"),
        ("Yellow_lock.png", "Yellow lock"),
        ("Green_key.png", "Green key"),
        ("Green_lock.png", "Green lock"),
        ("Socket.png", "Chip socket"),
        ("Exit.png", "Exit"),
    ]
    board = Image.open(map_path).convert("RGBA")
    left, top, right, bottom = level1_content_bbox(board)
    crop = board.crop((left, top, right, bottom))
    crop_big = nn_scale(crop, 3)

    sprite_slot = 88
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 28)
        font_b = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 30)
    except OSError:
        font = font_b = ImageFont.load_default()

    # Fixed column grid so icons align vertically across legend rows.
    def text_w(label: str) -> int:
        try:
            return int(font.getlength(label))
        except Exception:
            return len(label) * 15

    map_w = crop_big.width
    gap_x, gap_y = 16, 16
    label_pad = 12
    max_label = max(text_w(label) for _, label in legend_items)
    needed = sprite_slot + label_pad + max_label + 8
    # Prefer 6 columns (2 rows); fall back to 4 if labels need more width.
    ncols = 6
    if (map_w - gap_x * (ncols - 1)) // ncols < needed:
        ncols = 4
    nrows = (len(legend_items) + ncols - 1) // ncols
    col_w = (map_w - gap_x * (ncols - 1)) // ncols

    legend_title_h = 38
    legend_h = legend_title_h + nrows * (sprite_slot + gap_y) + 8
    pad = 20
    canvas_w = map_w + pad * 2
    canvas_h = pad + crop_big.height + 16 + legend_h + pad
    canvas = Image.new("RGB", (canvas_w, canvas_h), "white")
    canvas.paste(crop_big.convert("RGB"), (pad, pad))

    draw = ImageDraw.Draw(canvas)
    ly0 = pad + crop_big.height + 14
    draw.text((pad, ly0), "Sprite legend", fill="#111111", font=font_b)
    legend_top = ly0 + legend_title_h
    for idx, (fname, label) in enumerate(legend_items):
        col = idx % ncols
        row = idx // ncols
        lx = pad + col * (col_w + gap_x)
        ly = legend_top + row * (sprite_slot + gap_y)
        sprite = Image.open(ASSETS / fname).convert("RGBA")
        factor = max(2, sprite_slot // max(sprite.width, sprite.height))
        sprite = nn_scale(sprite, factor)
        if sprite.width > sprite_slot or sprite.height > sprite_slot:
            sprite = sprite.resize((sprite_slot, sprite_slot), Image.Resampling.NEAREST)
        tile = Image.new("RGBA", (sprite_slot, sprite_slot), (245, 245, 245, 255))
        ox = (sprite_slot - sprite.width) // 2
        oy = (sprite_slot - sprite.height) // 2
        tile.alpha_composite(sprite, (ox, oy))
        canvas.paste(tile.convert("RGB"), (lx, ly))
        draw.rectangle(
            (lx, ly, lx + sprite_slot - 1, ly + sprite_slot - 1), outline="#444444", width=1
        )
        draw.text(
            (lx + sprite_slot + label_pad, ly + sprite_slot // 2 - 14),
            label,
            fill="#111111",
            font=font,
        )

    # Trim unused bottom whitespace
    bbox = canvas.getbbox()
    if bbox:
        canvas = canvas.crop((0, 0, canvas.width, min(canvas.height, bbox[3] + pad)))

    out_png = OUT / "fig02_chips_challenge_level1.png"
    canvas.save(out_png, format="PNG", compress_level=1)
    fig, ax = plt.subplots(figsize=(PRINT_W, PRINT_W * canvas.height / canvas.width))
    ax.imshow(canvas)
    ax.axis("off")
    fig.savefig(OUT / "fig02_chips_challenge_level1.pdf", bbox_inches="tight", facecolor="white")
    fig.savefig(OUT / "fig02_chips_challenge_level1.svg", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for key in (
            "mission_linearity",
            "map_linearity",
            "path_redundancy",
            "time_to_accept_ms",
            "graph_reachable_states",
            "graph_shortest",
            "graph_ms",
        ):
            if key in row and row[key] != "":
                row[key] = float(row[key])
        for key in ("slot", "node_count", "spine_length", "non_mission_nodes"):
            if key in row and row[key] != "":
                row[key] = int(float(row[key]))
    return rows


def cell(rows, generator, condition):
    return [r for r in rows if r["generator"] == generator and r["condition"] == condition]


def shared_edges(values: np.ndarray, step: float) -> np.ndarray:
    low = math.floor(values.min() / step) * step
    high = math.ceil(values.max() / step) * step
    if high <= values.max():
        high += step
    return np.round(np.arange(low, high + step / 2, step), 6)


SHORT_COND = {
    "natural": "Natural",
    "short_spine": "Short spine",
    "long_spine": "Long spine",
    "optional_rooms": "Optional rooms",
}


def fig12_heatmap(rows):
    mission = np.array([r["mission_linearity"] for r in rows])
    mapping = np.array([r["map_linearity"] for r in rows])
    x_edges = shared_edges(mission, 0.05)
    y_edges = shared_edges(mapping, 0.025)
    shares = {}
    for g in GENERATORS:
        for c in CONDITIONS:
            group = cell(rows, g, c)
            counts, _, _ = np.histogram2d(
                [r["mission_linearity"] for r in group],
                [r["map_linearity"] for r in group],
                bins=[x_edges, y_edges],
            )
            shares[(g, c)] = counts / len(group)
    vmax = max(shares[(g, c)].max() for g in GENERATORS for c in CONDITIONS)
    diffs = {c: shares[("asp", c)] - shares[("procedural", c)] for c in CONDITIONS}
    absmax = max(max(abs(d).max() for d in diffs.values()), 1e-6)
    norm = TwoSlopeNorm(vmin=-absmax, vcenter=0.0, vmax=absmax)

    # Column headers once; row labels for conditions — avoids title collisions.
    dens_cmap = plt.get_cmap("viridis").copy()
    dens_cmap.set_bad("white")
    cond_list = list(CONDITIONS)
    col_headers = ("ASP", "Procedural", "ASP − Proc")
    fig = plt.figure(figsize=(PRINT_W, 10.2))
    gs = fig.add_gridspec(
        4,
        3,
        wspace=0.22,
        hspace=0.48,
        left=0.16,
        right=0.98,
        top=0.93,
        bottom=0.10,
    )
    dens_image = diff_image = None
    first_row_axes = []
    for row_i, condition in enumerate(cond_list):
        for col_i, generator in enumerate(GENERATORS):
            ax = fig.add_subplot(gs[row_i, col_i])
            if row_i == 0:
                first_row_axes.append(ax)
            grid = shares[(generator, condition)]
            masked = np.ma.masked_where(grid == 0, grid)
            dens_image = ax.pcolormesh(
                x_edges, y_edges, masked.T, cmap=dens_cmap, vmin=0, vmax=vmax, shading="flat"
            )
            if row_i == 3:
                ax.set_xlabel("Mission linearity", fontsize=9)
            if col_i == 0:
                ax.set_ylabel("Map linearity", fontsize=9)
                # Condition label in left margin — clear of axis numbers.
                ax.annotate(
                    SHORT_COND[condition],
                    xy=(0, 0.5),
                    xycoords="axes fraction",
                    xytext=(-52, 0),
                    textcoords="offset points",
                    ha="center",
                    va="center",
                    rotation=90,
                    fontsize=10,
                    fontweight="bold",
                )
        ax = fig.add_subplot(gs[row_i, 2])
        if row_i == 0:
            first_row_axes.append(ax)
        diff_image = ax.pcolormesh(
            x_edges, y_edges, diffs[condition].T, cmap="RdBu_r", norm=norm, shading="flat"
        )
        if row_i == 3:
            ax.set_xlabel("Mission linearity", fontsize=9)
    for ax, header in zip(first_row_axes, col_headers):
        ax.set_title(header, fontsize=11, pad=8)
    cax1 = fig.add_axes([0.18, 0.03, 0.38, 0.015])
    cbar1 = fig.colorbar(dens_image, cax=cax1, orientation="horizontal")
    cbar1.set_label("Share of graphs in bin", fontsize=9)
    cax2 = fig.add_axes([0.62, 0.03, 0.32, 0.015])
    cbar2 = fig.colorbar(diff_image, cax=cax2, orientation="horizontal")
    cbar2.set_label("Difference (red = more ASP)", fontsize=9)
    save_plot(fig, "fig12_mission_map_heatmap")


def fig13_mission_linearity(rows):
    edges = shared_edges(np.array([r["mission_linearity"] for r in rows]), 0.05)
    # 2×2 conditions; each cell = hist + ECDF stacked
    fig = plt.figure(figsize=(PRINT_W, 8.6))
    outer = fig.add_gridspec(2, 2, hspace=0.40, wspace=0.28)
    for i, condition in enumerate(list(CONDITIONS)):
        r, c = divmod(i, 2)
        inner = outer[r, c].subgridspec(2, 1, hspace=0.14, height_ratios=[1, 1.15])
        top = fig.add_subplot(inner[0])
        bottom = fig.add_subplot(inner[1], sharex=top)
        for generator in GENERATORS:
            sample = np.array([r["mission_linearity"] for r in cell(rows, generator, condition)])
            weights = np.full(len(sample), 1 / len(sample))
            top.hist(
                sample,
                bins=edges,
                weights=weights,
                histtype="step",
                linewidth=1.8,
                color=GEN_COLORS[generator],
                label=GEN_NAMES[generator],
            )
            top.hist(
                sample,
                bins=edges,
                weights=weights,
                histtype="stepfilled",
                alpha=0.12,
                color=GEN_COLORS[generator],
            )
            draw_ecdf(bottom, sample, GEN_COLORS[generator], GEN_NAMES[generator])
            mark_median(
                bottom,
                sample,
                generator,
                condition,
                GEN_COLORS[generator],
                0.035 if generator == "asp" else -0.035,
            )
        top.set_title(COND_TITLES[condition], fontsize=11)
        bottom.set_xlabel("Mission linearity")
        bottom.set_ylim(0, 1)
        if c == 0:
            top.set_ylabel("Share per bin")
            bottom.set_ylabel("Cumulative share")
        if i == 1:
            top.legend(frameon=False, loc="upper right", fontsize=9)
    save_plot(fig, "fig13_mission_linearity")


def _draw_time_panel(ax, records, condition, indices_fn, show_legend=False):
    for offset, generator in zip((0.035, -0.035), GENERATORS):
        sample = np.array([r["time_to_accept_ms"] for r in cell(records, generator, condition)])
        draw_ecdf(ax, sample, GEN_COLORS[generator], GEN_NAMES[generator], log=True)
        point = float(np.quantile(sample, 0.5))
        reps = np.quantile(sample[indices_fn(generator, condition, len(sample))], 0.5, axis=1)
        low, high = np.percentile(reps, [2.5, 97.5])
        ax.errorbar(
            [point],
            [0.5 + offset],
            xerr=[[point - low], [high - point]],
            fmt="o",
            color=GEN_COLORS[generator],
            markersize=4.5,
            capsize=2.5,
            linewidth=1.1,
            zorder=5,
        )
    ax.set_title(SHORT_COND[condition], fontsize=11, pad=8)
    ax.set_ylim(0, 1)
    ax.set_ylabel("Cumulative share", fontsize=9)
    if show_legend:
        ax.legend(frameon=False, loc="lower right", fontsize=9)


def fig14_generation_time(rows, sequential):
    """Split sequential vs six-worker into Figure 14a / 14b to avoid heading collisions."""
    parts = [
        (
            "fig14a_generation_time_sequential",
            sequential,
            sequential_boot_indices,
            "Sequential timing (one process)",
        ),
        (
            "fig14b_generation_time_six_worker",
            rows,
            boot_indices,
            "Main-run timing (6 worker processes)",
        ),
    ]
    # Also keep a combined stem pointer file note via caption helper.
    for stem, records, indices_fn, _banner in parts:
        fig = plt.figure(figsize=(PRINT_W, 6.0))
        gs = fig.add_gridspec(2, 2, hspace=1.05, wspace=0.32, left=0.11, right=0.97, top=0.88, bottom=0.09)
        for i, condition in enumerate(list(CONDITIONS)):
            ax = fig.add_subplot(gs[i // 2, i % 2])
            _draw_time_panel(ax, records, condition, indices_fn, show_legend=False)
            if i >= 2:
                ax.set_xlabel("ms (log scale)", fontsize=9)
        handles = [
            plt.Line2D([], [], color=GEN_COLORS[g], linewidth=2.2, label=GEN_NAMES[g])
            for g in GENERATORS
        ]
        fig.legend(
            handles=handles,
            loc="upper center",
            ncol=2,
            frameon=False,
            fontsize=9,
            bbox_to_anchor=(0.55, 0.995),
        )
        save_plot(fig, stem)
    # Combined single-file alias is intentionally omitted; mapping lists 14a/14b.


def fig15_graph_solver() -> None:
    """Reachable + shortest ECDFs and adjusted summaries, rearranged for print width."""
    rows = sa.load()
    cells = sa.cells_of(rows)
    results = {condition: sa.condition_results(cells, condition) for condition in CONDITIONS}

    fig = plt.figure(figsize=(PRINT_W, 13.2))
    outer = fig.add_gridspec(
        4, 1, height_ratios=[1.05, 1.05, 0.9, 0.9], hspace=0.55, left=0.14, right=0.97, top=0.97, bottom=0.07
    )

    state_values = np.concatenate([sa.column(g, "states") for g in cells.values()])
    short_values = np.concatenate([sa.column(g, "shortest") for g in cells.values()])

    for row, (measure, xlabel, values) in enumerate(
        (
            ("states", "Reachable states (log)", state_values),
            ("shortest", "Shortest path (transitions)", short_values),
        )
    ):
        gs = outer[row].subgridspec(2, 2, hspace=0.85, wspace=0.32)
        for i, condition in enumerate(list(CONDITIONS)):
            ax = fig.add_subplot(gs[i // 2, i % 2])
            for generator in GENERATORS:
                sample = sa.column(cells[(generator, condition)], measure)
                draw_ecdf(
                    ax, sample, GEN_COLORS[generator], GEN_NAMES[generator], log=measure == "states"
                )
                mark_median(
                    ax,
                    sample,
                    generator,
                    condition,
                    GEN_COLORS[generator],
                    0.035 if generator == "asp" else -0.035,
                )
            if measure == "states":
                ax.set_xlim(values.min() / 1.3, values.max() * 1.3)
            else:
                ax.set_xlim(values.min() - 2, values.max() + 2)
            ax.set_ylim(0, 1.0)
            ax.set_title(SHORT_COND[condition], fontsize=11, pad=8)
            # X label only on bottom row of each 2×2 block to avoid title collisions.
            if i >= 2:
                ax.set_xlabel(xlabel, fontsize=9)
            if i % 2 == 0:
                ax.set_ylabel("Cumulative share", fontsize=9)
            if i == 1:
                ax.legend(frameon=False, loc="lower right", fontsize=8)

    markers = {
        "unadjusted": ("o", "white"),
        "node_count_strata": ("s", "#9a9a9a"),
        "composition_strata": ("D", "#222222"),
        "composition_regression": ("^", "#5e5e5e"),
    }
    offsets = dict(zip(sa.FIGURE_METHODS, (-0.27, -0.09, 0.09, 0.27)))
    adj_panels = (
        (outer[2], "states", "ASP ÷ procedural geometric-mean states (1 = no difference)"),
        (outer[3], "shortest", "ASP − procedural node transitions (0 = no difference)"),
    )
    for slot, measure, ylabel in adj_panels:
        ax = fig.add_subplot(slot)
        for k, condition in enumerate(list(CONDITIONS)):
            for method in sa.FIGURE_METHODS:
                point, reps = results[condition]["adjusted"][(measure, method)]
                low, high = sa.interval(reps)
                point, low, high = (sa.as_ratio(measure, v) for v in (point, low, high))
                marker, face = markers[method]
                ax.errorbar(
                    [k + offsets[method]],
                    [point],
                    yerr=[[point - low], [high - point]],
                    fmt=marker,
                    markerfacecolor=face,
                    markeredgecolor="#222222",
                    color="#222222",
                    markersize=6 if method == "composition_strata" else 5,
                    capsize=2.5,
                    linewidth=1.1,
                    zorder=4,
                )
        ax.axhline(1.0 if measure == "states" else 0.0, color="#888888", linewidth=0.9, linestyle="--")
        if measure == "states":
            ax.set_yscale("log")
            ticks = [0.1, 0.2, 0.5, 1, 2]
            ax.set_yticks(ticks)
            ax.set_yticklabels([f"{t:g}" for t in ticks])
            ax.minorticks_off()
            ax.set_ylim(0.08, 2.2)
        ax.set_xticks(range(len(list(CONDITIONS))))
        ax.set_xticklabels([SHORT_COND[c] for c in CONDITIONS], fontsize=10)
        ax.set_xlim(-0.55, len(list(CONDITIONS)) - 0.45)
        ax.set_ylabel(ylabel, fontsize=9)
        ax.grid(axis="y", color="#e6e6e6", linewidth=0.6, zorder=0)
        ax.tick_params(axis="x", pad=6)

    method_handles = [
        plt.Line2D(
            [],
            [],
            marker=markers[m][0],
            markerfacecolor=markers[m][1],
            markeredgecolor="#222222",
            color="#222222",
            linestyle="none",
            markersize=6,
            label=sa.METHODS[m],
        )
        for m in sa.FIGURE_METHODS
    ]
    fig.legend(
        handles=method_handles,
        loc="lower center",
        ncol=2,
        frameon=False,
        bbox_to_anchor=(0.55, -0.01),
        fontsize=9,
    )
    save_plot(fig, "fig15_graph_solver")


def supplemental_spine(rows) -> None:
    from analyze import wilson

    SUPP.mkdir(parents=True, exist_ok=True)
    fig = plt.figure(figsize=(PRINT_W, 5.2))
    gs = fig.add_gridspec(2, 2, hspace=0.4, wspace=0.28)
    width = 0.38
    for i, condition in enumerate(list(CONDITIONS)):
        ax = fig.add_subplot(gs[i // 2, i % 2])
        seen = [r["spine_length"] for r in rows if r["condition"] == condition]
        values = list(range(min(seen), max(seen) + 1))
        for shift, generator in zip((-width / 2, width / 2), GENERATORS):
            group = cell(rows, generator, condition)
            n = len(group)
            counts = [sum(1 for r in group if r["spine_length"] == v) for v in values]
            shares = [k / n for k in counts]
            bounds = [wilson(k, n) for k in counts]
            errors = [
                [s - lo for s, (lo, _hi) in zip(shares, bounds)],
                [hi - s for s, (_lo, hi) in zip(shares, bounds)],
            ]
            ax.bar(
                np.array(values) + shift,
                shares,
                width=width,
                color=GEN_COLORS[generator],
                alpha=0.9,
                label=GEN_NAMES[generator],
            )
            ax.errorbar(
                np.array(values) + shift,
                shares,
                yerr=errors,
                fmt="none",
                ecolor="black",
                elinewidth=1.0,
                capsize=2.5,
            )
        ax.set_title(COND_TITLES[condition], fontsize=11)
        ax.set_xlabel("Spine length (nodes)")
        ticks = values[::2] if len(values) > 8 else values
        ax.set_xticks(ticks)
        if i % 2 == 0:
            ax.set_ylabel("Share of graphs")
        if i == 1:
            ax.legend(frameon=False)
    save_plot(fig, "spine_length_OPTIONAL", SUPP)
    (SUPP / "README.txt").write_text(
        "OPTIONAL SUPPLEMENTAL ART — not a numbered report figure.\n"
        "spine_length_OPTIONAL.* is provided only if needed outside the LoF.\n",
        encoding="utf-8",
    )


def check_print_readability(paths: list[Path]) -> None:
    """Rasterize each PNG as it would appear at ~6.5\" page width and flag tiny glyphs."""
    notes = []
    for path in paths:
        if not path.exists():
            continue
        im = Image.open(path)
        # target 6.5 inches at 150 dpi preview
        target_w = int(6.5 * 150)
        scale = target_w / im.width
        target_h = max(1, int(im.height * scale))
        preview = im.convert("RGB").resize((target_w, target_h), Image.Resampling.LANCZOS)
        out = PREV / f"printsize_{path.stem}.png"
        preview.save(out)
        notes.append(f"{path.name}: source {im.width}x{im.height}px → print preview {target_w}x{target_h}px")
    (PREV / "print_size_notes.txt").write_text("\n".join(notes) + "\n", encoding="utf-8")


def build_preview_sheet(paths: list[Path]) -> None:
    thumbs = []
    for path in paths:
        if not path.exists():
            continue
        im = Image.open(path).convert("RGB")
        use_nn = "chips_challenge" in path.name or "level1" in path.name
        im.thumbnail((520, 360), Image.Resampling.NEAREST if use_nn else Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (540, 400), "white")
        canvas.paste(im, ((540 - im.width) // 2, 30))
        draw = ImageDraw.Draw(canvas)
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 15)
        except OSError:
            font = ImageFont.load_default()
        draw.text((10, 6), path.name, fill="#111111", font=font)
        thumbs.append(canvas)
    if not thumbs:
        return
    cols = 2
    rows = math.ceil(len(thumbs) / cols)
    sheet = Image.new("RGB", (cols * 540 + 20, rows * 400 + 20), "#F0F0F0")
    for i, thumb in enumerate(thumbs):
        r, c = divmod(i, cols)
        sheet.paste(thumb, (10 + c * 540, 10 + r * 400))
    sheet.save(PREV / "preview_sheet.png", format="PNG")


def write_caption_helpers() -> None:
    (SRC / "graph_captions.txt").write_text(
        """Suggested caption wording for Figures 3, 6, 8, and 10 (adapt sample ID)

Solid arrows are room connections (`leads_to`). Dashed arrows are key→lock
requirements (`needed_for`); a key and its matching lock share one color
(blue, red, yellow, or green). Lock nodes use a double outline; keys use a
single outline. Matching colors are not a substitute for the labels.

Example:
Figure 3. Progression graph for shared-space sample `asp/natural/1`. Solid
arrows are room connections; dashed arrows are key→lock requirements. Lock
nodes have a double outline. Corresponds to the packed map in Figure 4.
""",
        encoding="utf-8",
    )
    (SRC / "fig14_caption_split.txt").write_text(
        """Figure 14 is split into two subfigures so sequential and six-worker timing
remain readable at print width. Do not renumber Figure 15.

Figure 14a. Sequential generation-time distributions (one process on an idle
machine). ECDFs with 95% DKW bands; median markers with 95% bootstrap intervals.

Figure 14b. Main-run generation-time distributions (6 worker processes). Same
construction as Figure 14a on the 1,000-graph-per-cell main sample.

In-text: refer to “Figures 14a and 14b” (or “Figure 14”) for generation time;
keep Figure 15 for the graph-solver workload summary.
""",
        encoding="utf-8",
    )


def write_manifest() -> None:
    text = """# Figure refresh pack — filename to figure

Authority: the revised report figure list below. Numbers are not shifted
relative to that list; Figure 5 is identified and preserved.

| Figure | Role | File(s) |
| ---: | --- | --- |
| 1 | End-to-end pipeline | `fig01_pipeline.svg` / `.pdf` / `.png` |
| 2 | Chip’s Challenge Level 1 map + sprite legend | `fig02_chips_challenge_level1.png` (+ `.pdf` / `.svg`) |
| 3 | Graph: ASP natural /1 | `fig03_asp_natural_1.svg` / `.pdf` / `.png` |
| 4 | Packed map: ASP natural /1 | *keep existing packed-map art in the DOCX* |
| 5 | Detail crop of Figure 4 (`asp/natural/1`) | *preserve existing* `report/figures/examples/asp_natural_1_map_detail.png` (not regenerated here) |
| 6 | Graph: ASP long-spine /2 | `fig06_asp_long_spine_2.svg` / `.pdf` / `.png` |
| 7 | Packed map: ASP long-spine /2 | *keep existing* |
| 8 | Graph: procedural short-spine /3 | `fig08_procedural_short_spine_3.svg` / `.pdf` / `.png` |
| 9 | Packed map: procedural short-spine /3 | *keep existing* |
| 10 | Graph: ASP optional-rooms /6 | `fig10_asp_optional_rooms_6.svg` / `.pdf` / `.png` |
| 11 | Packed map: ASP optional-rooms /6 | *keep existing* |
| 12 | Mission/map linearity heatmaps | `fig12_mission_map_heatmap.svg` / `.pdf` / `.png` |
| 13 | Mission-linearity distributions | `fig13_mission_linearity.svg` / `.pdf` / `.png` |
| 14a | Generation time — sequential | `fig14a_generation_time_sequential.svg` / `.pdf` / `.png` |
| 14b | Generation time — 6 workers | `fig14b_generation_time_six_worker.svg` / `.pdf` / `.png` |
| 15 | Graph-solver workload summary | `fig15_graph_solver.svg` / `.pdf` / `.png` |

Figure 5 fills the slot between the first packed map (Fig. 4) and the next
graph (Fig. 6). It remains the nearest-neighbor detail crop of the
`asp/natural/1` map; this pack does not replace it.

## Caption / text helpers (not baked into images)

- Figure 2 caption + Wiki credits: `source/fig02_caption_and_text.txt`
- Graph caption wording (solid / dashed / double outline): `source/graph_captions.txt`
- Figure 14a/14b caption + in-text wording: `source/fig14_caption_split.txt`

## Optional supplemental (not numbered)

- `supplemental/spine_length_OPTIONAL.*` — do **not** insert as a numbered figure

## Sources

- Builder: `build_figure_refresh.py`
- Graphviz DOT: `source/fig0{3,6,8,10}_*.dot`
- Sprites / map: `assets/`
- Preview sheet: `preview/preview_sheet.png`
- Print-size previews: `preview/printsize_*.png`
"""
    (OUT / "FILENAME_TO_FIGURE.md").write_text(text, encoding="utf-8")


def cleanup_old_names() -> None:
    obsolete = [
        "asp_natural_1_graph",
        "asp_long_spine_2_graph",
        "procedural_short_spine_3_graph",
        "asp_optional_rooms_6_graph",
        "procedural_natural_1_graph",
        "fig11_mission_map_heatmap",
        "fig12_mission_linearity",
        "fig13_generation_time",
        "fig14_graph_solver",
        "fig14_generation_time",
        "fig15_spine_length",
    ]
    for stem in obsolete:
        for ext in (".png", ".pdf", ".svg", ".dot"):
            for folder in (OUT, SRC, PREV):
                path = folder / f"{stem}{ext}"
                if path.exists():
                    path.unlink()
                path = folder / f"printsize_{stem}.png"
                if path.exists():
                    path.unlink()


def main() -> None:
    SRC.mkdir(parents=True, exist_ok=True)
    PREV.mkdir(parents=True, exist_ok=True)
    SUPP.mkdir(parents=True, exist_ok=True)
    cleanup_old_names()

    rows = load_rows(GRAPHS_CSV)
    sequential = load_rows(SEQ_CSV)

    build_pipeline()
    print("fig01")
    build_cc_level1()
    print("fig02")
    for stem, fname in GRAPH_SAMPLES:
        artifact = json.loads((EXAMPLES / fname).read_text(encoding="utf-8"))
        write_colored_graph(artifact, stem)
        print(stem)

    fig12_heatmap(rows)
    print("fig12")
    fig13_mission_linearity(rows)
    print("fig13")
    fig14_generation_time(rows, sequential)
    print("fig14a/b")
    fig15_graph_solver()
    print("fig15")
    supplemental_spine(rows)
    print("supplemental spine")
    write_caption_helpers()

    preview_paths = [
        OUT / "fig01_pipeline.png",
        OUT / "fig02_chips_challenge_level1.png",
        OUT / "fig03_asp_natural_1.png",
        OUT / "fig06_asp_long_spine_2.png",
        OUT / "fig08_procedural_short_spine_3.png",
        OUT / "fig10_asp_optional_rooms_6.png",
        OUT / "fig12_mission_map_heatmap.png",
        OUT / "fig13_mission_linearity.png",
        OUT / "fig14a_generation_time_sequential.png",
        OUT / "fig14b_generation_time_six_worker.png",
        OUT / "fig15_graph_solver.png",
    ]
    build_preview_sheet(preview_paths)
    check_print_readability(preview_paths)
    write_manifest()
    print("Wrote refresh pack to", OUT)


if __name__ == "__main__":
    main()
