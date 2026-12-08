"""Rebuild publication figures: separate crisp maps + vector graphs/charts."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import TwoSlopeNorm
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from level_toolkit.asp_generator import _kind_of  # noqa: E402
from level_toolkit.level_renderer import render_level_png  # noqa: E402
from level_toolkit.mappings import TileImageMapping  # noqa: E402
from level_toolkit.models import GRID_SIZE, ParsedLevel  # noqa: E402
from level_toolkit.random_level_generator import WALL_TILE  # noqa: E402

OUT = Path(__file__).resolve().parent / "figures"
EXAMPLES = OUT / "examples"
HIRES = OUT / "hires"
PACKED = ROOT / "outputs" / "shared_space_pack_demo" / "packed"
SHARED_FIGS = ROOT / "outputs" / "shared_space_comparison" / "figures"
SOLVER_FIGS = ROOT / "outputs" / "shared_space_comparison" / "solver_workload" / "figures"
SPRITE_ROOT = ROOT / (
    "chips_challenge_docs/DAT - The Chip's Challenge Wiki - "
    "The Chip's Challenge Database that anyone can edit!_files"
)
TILE_MAPPING = ROOT / "chips_challenge_docs/dat_tile_image_mapping.json"
CSV = ROOT / "outputs" / "shared_space_comparison" / "graphs.csv"

SAMPLES = [
    {
        "id": "asp/natural/1",
        "file": "asp_natural_1.json",
        "stem": "asp_natural_1",
        "label": "ASP, natural, slot 1",
    },
    {
        "id": "asp/long_spine/2",
        "file": "asp_long_spine_2.json",
        "stem": "asp_long_spine_2",
        "label": "ASP, long spine, slot 2",
    },
    {
        "id": "procedural/short_spine/3",
        "file": "procedural_short_spine_3.json",
        "stem": "procedural_short_spine_3",
        "label": "Procedural, short spine, slot 3",
    },
    {
        "id": "asp/optional_rooms/6",
        "file": "asp_optional_rooms_6.json",
        "stem": "asp_optional_rooms_6",
        "label": "ASP, optional rooms, slot 6",
    },
    {
        "id": "procedural/natural/1",
        "file": "procedural_natural_1.json",
        "stem": "procedural_natural_1",
        "label": "Procedural, natural, slot 1",
    },
]

COLOR_KEY = {
    "color_key(1)": "blue key",
    "color_lock(1)": "blue lock",
    "color_key(2)": "red key",
    "color_lock(2)": "red lock",
    "color_key(3)": "yellow key",
    "color_lock(3)": "yellow lock",
    "green_key": "green key",
}

INK = "#1f2933"


def _label(node: str) -> str:
    if node in COLOR_KEY:
        return COLOR_KEY[node]
    if node.startswith("green_lock"):
        return "green lock " + node[node.find("(") + 1 : -1]
    if node.startswith("chip("):
        return "chip " + node[node.find("(") + 1 : -1]
    if node.startswith("empty_room("):
        return "room " + node[node.find("(") + 1 : -1]
    if node.startswith("optional_room"):
        return "optional " + node[node.find("(") + 1 : -1]
    return node


def write_graph_vector(artifact: dict, stem: str, out_dir: Path) -> None:
    fill = {
        "start": "#81c784",
        "exit": "#ef9a9a",
        "socket": "#ce93d8",
        "lock": "#e57373",
        "key": "#ffcdd2",
        "chip": "#bcaaa4",
        "empty room": "#eceff1",
    }
    edges = [tuple(e) for e in artifact["leads_to"] if e[0] != e[1]]
    needed = [tuple(p) for p in artifact["needed_for"]]
    lines = [
        "digraph G {",
        "  rankdir=TB;",
        '  graph [bgcolor="white", pad="0.12", nodesep="0.32", ranksep="0.38", splines=true];',
        '  node [shape=box, style="rounded,filled", fontname="Arial", fontsize=12, '
        'margin="0.08,0.05", color="#1f2933"];',
        '  edge [color="#1f2933", arrowsize=0.7, penwidth=1.1];',
    ]
    for node in artifact["nodes"]:
        kind = _kind_of(node)
        lines.append(
            f'  "{node}" [label="{_label(node)}", fillcolor="{fill.get(kind, "#ffffff")}"];'
        )
    for parent, child in edges:
        lines.append(f'  "{parent}" -> "{child}";')
    for src, dst in sorted(needed):
        if (src, dst) in set(edges):
            continue
        if _kind_of(src) != "key":
            continue
        lines.append(
            f'  "{src}" -> "{dst}" [style=dashed, color="#5b6b7c", '
            f"constraint=false, arrowsize=0.7, penwidth=1.0];"
        )
    lines.append("}")
    dot_path = out_dir / f"{stem}_graph.dot"
    svg_path = out_dir / f"{stem}_graph.svg"
    pdf_path = out_dir / f"{stem}_graph.pdf"
    png_path = out_dir / f"{stem}_graph.png"
    dot_path.write_text("\n".join(lines), encoding="utf-8")
    subprocess.run(["dot", "-Tsvg", str(dot_path), "-o", str(svg_path)], check=True)
    subprocess.run(["dot", "-Tpdf", str(dot_path), "-o", str(pdf_path)], check=True)
    subprocess.run(
        ["dot", "-Tpng", "-Gdpi=300", str(dot_path), "-o", str(png_path)], check=True
    )


def render_map_hires(artifact: dict, stem: str, out_dir: Path, mapping: TileImageMapping) -> None:
    level = ParsedLevel(
        set_id="SHARED_DEMO",
        level_number=1,
        level_index=0,
        dat_path="",
        title=artifact.get("title") or artifact["sample_id"],
        time_limit=0,
        chips_required=int(artifact["chips_required"]),
        bottom_layer=tuple(artifact["bottom_layer"]),
        top_layer=tuple(artifact["top_layer"]),
        metadata={"sample_id": artifact["sample_id"]},
    )
    # Native crisp render at 48 px/tile (nearest-neighbor sprites).
    full_path = out_dir / f"{stem}_map_full.png"
    render_level_png(
        level=level,
        tile_mapping=mapping,
        docs_sprite_root=SPRITE_ROOT,
        output_path=full_path,
        tile_px=48,
    )
    image = Image.open(full_path).convert("RGB")
    bottom = artifact["bottom_layer"]
    xs = [i % GRID_SIZE for i, tile in enumerate(bottom) if tile != WALL_TILE]
    ys = [i // GRID_SIZE for i, tile in enumerate(bottom) if tile != WALL_TILE]
    tile_px = image.width // GRID_SIZE
    left = max(min(xs) - 1, 0) * tile_px
    upper = max(min(ys) - 1, 0) * tile_px
    right = min(max(xs) + 2, GRID_SIZE) * tile_px
    lower = min(max(ys) + 2, GRID_SIZE) * tile_px
    cropped = image.crop((left, upper, right, lower))
    # 2x nearest-neighbor upscale for print sharpness
    cropped_2x = cropped.resize(
        (cropped.width * 2, cropped.height * 2), Image.Resampling.NEAREST
    )
    crop_path = out_dir / f"{stem}_map.png"
    cropped_2x.save(crop_path, format="PNG", compress_level=1)

    # Detail crop: densest 14x14 window, also NN upscaled
    best = None
    for y0 in range(0, GRID_SIZE - 13):
        for x0 in range(0, GRID_SIZE - 13):
            score = sum(
                1
                for y in range(y0, y0 + 14)
                for x in range(x0, x0 + 14)
                if bottom[y * GRID_SIZE + x] != WALL_TILE
            )
            if best is None or score > best[0]:
                best = (score, x0, y0)
    assert best is not None
    _, x0, y0 = best
    detail = image.crop(
        (x0 * tile_px, y0 * tile_px, (x0 + 14) * tile_px, (y0 + 14) * tile_px)
    )
    detail = detail.resize(
        (detail.width * 3, detail.height * 3), Image.Resampling.NEAREST
    )
    detail.save(out_dir / f"{stem}_map_detail.png", format="PNG", compress_level=1)

    # Also keep lossless full board at 2x for optional full-page use
    full_2x = image.resize(
        (image.width * 2, image.height * 2), Image.Resampling.NEAREST
    )
    full_2x.save(out_dir / f"{stem}_map_board.png", format="PNG", compress_level=1)


def build_pipeline_svg(path_svg: Path, path_png: Path, path_pdf: Path) -> None:
    stages = [
        ("Generation\nrepresentation", "rooted tree +\nneeded_for", "#d9ead3"),
        ("Level\nconstruction", "rectangles, bridges,\ngates, items", "#d6e4f0"),
        ("32×32\ntile map", "playable board", "#fde8c8"),
        ("Solver\nrepresentations", "tile + gated room\n+ inventory state", "#eadcf2"),
    ]

    fig, ax = plt.subplots(figsize=(10.5, 3.4))
    ax.set_xlim(0, 10.5)
    ax.set_ylim(0, 3.4)
    ax.axis("off")
    width, height = 2.15, 2.0
    y = 0.7
    xs = [0.35, 2.85, 5.35, 7.85]
    for (title, sub, face), x in zip(stages, xs):
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                width,
                height,
                boxstyle="round,pad=0.02,rounding_size=0.08",
                facecolor=face,
                edgecolor=INK,
                linewidth=1.4,
            )
        )
        ax.text(
            x + width / 2,
            y + height * 0.62,
            title,
            ha="center",
            va="center",
            fontsize=12,
            fontweight="bold",
            color=INK,
        )
        ax.text(
            x + width / 2,
            y + height * 0.28,
            sub,
            ha="center",
            va="center",
            fontsize=9.5,
            color="#3d4c5c",
        )
    for i in range(3):
        ax.add_patch(
            FancyArrowPatch(
                (xs[i] + width + 0.05, y + height / 2),
                (xs[i + 1] - 0.05, y + height / 2),
                arrowstyle="-|>",
                mutation_scale=14,
                linewidth=1.5,
                color=INK,
            )
        )
    ax.text(
        6.4,
        0.28,
        "rebuilt from the map",
        ha="center",
        fontsize=9,
        style="italic",
        color="#3d4c5c",
    )
    fig.savefig(path_svg, bbox_inches="tight", facecolor="white")
    fig.savefig(path_pdf, bbox_inches="tight", facecolor="white")
    fig.savefig(path_png, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def build_heatmap(rows_path: Path, out_stem: Path) -> None:
    import csv
    import math

    with rows_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["mission_linearity"] = float(row["mission_linearity"])
        row["map_linearity"] = float(row["map_linearity"])

    generators = ("asp", "procedural")
    conditions = ("natural", "short_spine", "long_spine", "optional_rooms")
    names = {"asp": "ASP", "procedural": "Procedural"}
    titles = {
        "natural": "Natural",
        "short_spine": "Short spine (≤ 5)",
        "long_spine": "Long spine (≥ 10)",
        "optional_rooms": "Two optional rooms",
    }

    def cell(g, c):
        return [r for r in rows if r["generator"] == g and r["condition"] == c]

    mission = np.array([r["mission_linearity"] for r in rows])
    mapping = np.array([r["map_linearity"] for r in rows])

    def shared_edges(values, step):
        low = math.floor(values.min() / step) * step
        high = math.ceil(values.max() / step) * step
        if high <= values.max():
            high += step
        return np.round(np.arange(low, high + step / 2, step), 6)

    x_edges = shared_edges(mission, 0.05)
    y_edges = shared_edges(mapping, 0.025)
    shares = {}
    for g in generators:
        for c in conditions:
            group = cell(g, c)
            counts, _, _ = np.histogram2d(
                [r["mission_linearity"] for r in group],
                [r["map_linearity"] for r in group],
                bins=[x_edges, y_edges],
            )
            shares[(g, c)] = counts / len(group)
    vmax = max(shares[(g, c)].max() for g in generators for c in conditions)
    diffs = {c: shares[("asp", c)] - shares[("procedural", c)] for c in conditions}
    absmax = max(max(abs(d).max() for d in diffs.values()), 1e-6)
    diff_norm = TwoSlopeNorm(vmin=-absmax, vcenter=0.0, vmax=absmax)

    plt.rcParams.update(
        {
            "font.size": 10,
            "axes.titlesize": 10.5,
            "axes.labelsize": 10,
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
        }
    )
    fig = plt.figure(figsize=(12.5, 13.2))
    gs = fig.add_gridspec(
        len(conditions), 3, width_ratios=[1, 1, 1.05], wspace=0.22, hspace=0.42
    )
    dens_cmap = plt.get_cmap("viridis").copy()
    dens_cmap.set_bad("white")
    dens_image = None
    diff_image = None
    for row_index, condition in enumerate(conditions):
        for col_index, generator in enumerate(generators):
            ax = fig.add_subplot(gs[row_index, col_index])
            grid = shares[(generator, condition)]
            masked = np.ma.masked_where(grid == 0, grid)
            dens_image = ax.pcolormesh(
                x_edges, y_edges, masked.T, cmap=dens_cmap, vmin=0, vmax=vmax, shading="flat"
            )
            n = len(cell(generator, condition))
            ax.set_title(f"{names[generator]} · {titles[condition]}\nn = {n:,}", fontsize=10)
            if row_index == len(conditions) - 1:
                ax.set_xlabel("Mission linearity\n(share of nodes on start→exit path)")
            if col_index == 0:
                ax.set_ylabel("Map linearity\n(how little the tree branches)")
            ax.set_xlim(x_edges[0], x_edges[-1])
            ax.set_ylim(y_edges[0], y_edges[-1])
        ax = fig.add_subplot(gs[row_index, 2])
        diff_image = ax.pcolormesh(
            x_edges, y_edges, diffs[condition].T, cmap="RdBu_r", norm=diff_norm, shading="flat"
        )
        ax.set_title(f"ASP − Procedural\n{titles[condition]}", fontsize=10)
        if row_index == len(conditions) - 1:
            ax.set_xlabel("Mission linearity")
        ax.set_xlim(x_edges[0], x_edges[-1])
        ax.set_ylim(y_edges[0], y_edges[-1])

    cax1 = fig.add_axes([0.12, 0.03, 0.38, 0.012])
    cbar1 = fig.colorbar(dens_image, cax=cax1, orientation="horizontal")
    cbar1.set_label("Share of that panel's 1,000 graphs in the bin (darker = denser)")
    cax2 = fig.add_axes([0.58, 0.03, 0.32, 0.012])
    cbar2 = fig.colorbar(diff_image, cax=cax2, orientation="horizontal")
    cbar2.set_label(
        "Difference in bin share (red = more ASP, blue = more procedural; white ≈ parity)"
    )
    fig.suptitle(
        "Where each generator places graphs in the mission×map plane\n"
        "Left/center: density of each generator. Right: ASP minus procedural, centered at zero (parity).",
        fontsize=12,
        y=0.985,
    )
    for suffix in (".svg", ".pdf", ".png"):
        kwargs = {} if suffix != ".png" else {"dpi": 300}
        fig.savefig(
            Path(str(out_stem) + suffix),
            bbox_inches="tight",
            facecolor="white",
            **kwargs,
        )
    plt.close(fig)


def copy_chart_vectors() -> None:
    mapping = {
        "mission_linearity_distribution": "fig_eval_mission_linearity",
        "generation_time": "fig_eval_generation_time",
        "spine_length_distribution": "fig_eval_spine_length",
        "optional_rooms_path_redundancy": "fig_eval_optional_rooms",
        "quantile_differences": "fig_eval_quantile_diffs",
        "mission_map_heatmaps": "fig_eval_heatmap_raw",
    }
    for src, dest in mapping.items():
        for ext in (".svg", ".pdf", ".png"):
            s = SHARED_FIGS / f"{src}{ext}"
            if s.exists():
                shutil.copy2(s, OUT / f"{dest}{ext}")
    for ext in (".svg", ".pdf", ".png"):
        s = SOLVER_FIGS / f"solver_results{ext}"
        if s.exists():
            shutil.copy2(s, OUT / f"fig_eval_graph_solver{ext}")


def main() -> None:
    EXAMPLES.mkdir(parents=True, exist_ok=True)
    HIRES.mkdir(parents=True, exist_ok=True)
    mapping = TileImageMapping(TILE_MAPPING)

    build_pipeline_svg(
        OUT / "fig_pipeline_end_to_end.svg",
        OUT / "fig_pipeline_end_to_end.png",
        OUT / "fig_pipeline_end_to_end.pdf",
    )
    build_heatmap(CSV, OUT / "fig_mission_map_heatmap_clarified")
    copy_chart_vectors()

    for sample in SAMPLES:
        artifact = json.loads((PACKED / sample["file"]).read_text(encoding="utf-8"))
        write_graph_vector(artifact, sample["stem"], EXAMPLES)
        render_map_hires(artifact, sample["stem"], EXAMPLES, mapping)
        # Convenience copies under hires/
        for suffix in (
            "_graph.svg",
            "_graph.pdf",
            "_graph.png",
            "_map.png",
            "_map_detail.png",
            "_map_board.png",
        ):
            src = EXAMPLES / f"{sample['stem']}{suffix}"
            if src.exists():
                shutil.copy2(src, HIRES / src.name)
        print("ok", sample["id"])

    print("Wrote figures to", OUT)


if __name__ == "__main__":
    main()
