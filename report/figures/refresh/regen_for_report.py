"""Regenerate compact Fig6, split 12/15, fix 14 labels for report insertion."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import TwoSlopeNorm
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
SRC = OUT / "source"
EXAMPLES = ROOT / "outputs" / "shared_space_pack_demo" / "packed"
sys.path.insert(0, str(ROOT / "outputs" / "shared_space_comparison"))

spec = importlib.util.spec_from_file_location("rb", OUT / "build_figure_refresh.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
import solver_analysis as sa  # noqa: E402

PRINT_W = 6.5


def inches(path: Path) -> float:
    im = Image.open(path)
    return round(im.height / im.width * 6.5, 2)


def compact_fig06() -> None:
    artifact = json.loads((EXAMPLES / "asp_long_spine_2.json").read_text(encoding="utf-8"))
    edges = [tuple(e) for e in artifact["leads_to"] if e[0] != e[1]]
    needed = [tuple(p) for p in artifact["needed_for"]]
    lines = [
        "digraph G {",
        "  rankdir=LR;",
        '  graph [bgcolor="white", pad="0.08", nodesep="0.18", ranksep="0.28", '
        'splines=true, fontname="Arial", newrank=true];',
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
    dot = SRC / "fig06_asp_long_spine_2.dot"
    dot.write_text("\n".join(lines), encoding="utf-8")
    for fmt, out in (
        ("svg", OUT / "fig06_asp_long_spine_2.svg"),
        ("pdf", OUT / "fig06_asp_long_spine_2.pdf"),
        ("png", OUT / "fig06_asp_long_spine_2.png"),
    ):
        cmd = ["dot", f"-T{fmt}", str(dot), "-o", str(out)]
        if fmt == "png":
            cmd = ["dot", "-Tpng", "-Gdpi=300", str(dot), "-o", str(out)]
        subprocess.run(cmd, check=True)
    print("fig06", inches(OUT / "fig06_asp_long_spine_2.png"), "in")


def redraw_time(stem, records, indices_fn) -> None:
    fig = plt.figure(figsize=(PRINT_W, 5.6))
    gs = fig.add_gridspec(
        2, 2, hspace=0.95, wspace=0.30, left=0.11, right=0.97, top=0.88, bottom=0.10
    )
    for i, condition in enumerate(list(m.CONDITIONS)):
        ax = fig.add_subplot(gs[i // 2, i % 2])
        m._draw_time_panel(ax, records, condition, indices_fn, show_legend=False)
        if i >= 2:
            ax.set_xlabel("Generation time (ms, log scale)", fontsize=9)
    handles = [
        plt.Line2D([], [], color=m.GEN_COLORS[g], linewidth=2.2, label=m.GEN_NAMES[g])
        for g in m.GENERATORS
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        ncol=2,
        frameon=False,
        fontsize=9,
        bbox_to_anchor=(0.55, 0.995),
    )
    m.save_plot(fig, stem)
    print(stem, inches(OUT / f"{stem}.png"), "in")


def split_heatmap(rows) -> None:
    mission = np.array([r["mission_linearity"] for r in rows])
    mapping = np.array([r["map_linearity"] for r in rows])
    x_edges = m.shared_edges(mission, 0.05)
    y_edges = m.shared_edges(mapping, 0.025)
    shares = {}
    for g in m.GENERATORS:
        for c in m.CONDITIONS:
            group = m.cell(rows, g, c)
            counts, _, _ = np.histogram2d(
                [r["mission_linearity"] for r in group],
                [r["map_linearity"] for r in group],
                bins=[x_edges, y_edges],
            )
            shares[(g, c)] = counts / len(group)
    vmax = max(shares[(g, c)].max() for g in m.GENERATORS for c in m.CONDITIONS)
    diffs = {c: shares[("asp", c)] - shares[("procedural", c)] for c in m.CONDITIONS}
    absmax = max(max(abs(d).max() for d in diffs.values()), 1e-6)
    norm = TwoSlopeNorm(vmin=-absmax, vcenter=0.0, vmax=absmax)
    dens_cmap = plt.get_cmap("viridis").copy()
    dens_cmap.set_bad("white")
    bands = [
        ("fig12a_mission_map_heatmap", list(m.CONDITIONS)[:2]),
        ("fig12b_mission_map_heatmap", list(m.CONDITIONS)[2:]),
    ]
    for stem, conds in bands:
        fig = plt.figure(figsize=(PRINT_W, 5.5))
        gs = fig.add_gridspec(
            2, 3, wspace=0.22, hspace=0.45, left=0.16, right=0.98, top=0.90, bottom=0.14
        )
        dens_image = diff_image = None
        first = []
        for row_i, condition in enumerate(conds):
            for col_i, generator in enumerate(m.GENERATORS):
                ax = fig.add_subplot(gs[row_i, col_i])
                if row_i == 0:
                    first.append(ax)
                grid = shares[(generator, condition)]
                masked = np.ma.masked_where(grid == 0, grid)
                dens_image = ax.pcolormesh(
                    x_edges, y_edges, masked.T, cmap=dens_cmap, vmin=0, vmax=vmax, shading="flat"
                )
                if row_i == 1:
                    ax.set_xlabel("Mission linearity", fontsize=9)
                if col_i == 0:
                    ax.set_ylabel("Map linearity", fontsize=9)
                    ax.annotate(
                        m.SHORT_COND[condition],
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
                first.append(ax)
            diff_image = ax.pcolormesh(
                x_edges, y_edges, diffs[condition].T, cmap="RdBu_r", norm=norm, shading="flat"
            )
            if row_i == 1:
                ax.set_xlabel("Mission linearity", fontsize=9)
        for ax, header in zip(first, ("ASP", "Procedural", "ASP − Proc")):
            ax.set_title(header, fontsize=11, pad=6)
        cax1 = fig.add_axes([0.18, 0.04, 0.38, 0.025])
        fig.colorbar(dens_image, cax=cax1, orientation="horizontal").set_label(
            "Share of graphs in bin", fontsize=9
        )
        cax2 = fig.add_axes([0.62, 0.04, 0.32, 0.025])
        fig.colorbar(diff_image, cax=cax2, orientation="horizontal").set_label(
            "Difference (red = more ASP)", fontsize=9
        )
        m.save_plot(fig, stem)
        print(stem, inches(OUT / f"{stem}.png"), "in")


def ecdf_block(stem, cells, measure, xlabel, values) -> None:
    fig = plt.figure(figsize=(PRINT_W, 5.4))
    gs = fig.add_gridspec(
        2, 2, hspace=0.85, wspace=0.30, left=0.12, right=0.97, top=0.90, bottom=0.10
    )
    for i, condition in enumerate(list(m.CONDITIONS)):
        ax = fig.add_subplot(gs[i // 2, i % 2])
        for generator in m.GENERATORS:
            sample = sa.column(cells[(generator, condition)], measure)
            m.draw_ecdf(
                ax,
                sample,
                m.GEN_COLORS[generator],
                m.GEN_NAMES[generator],
                log=(measure == "states"),
            )
            m.mark_median(
                ax,
                sample,
                generator,
                condition,
                m.GEN_COLORS[generator],
                0.035 if generator == "asp" else -0.035,
            )
        if measure == "states":
            ax.set_xlim(values.min() / 1.3, values.max() * 1.3)
        else:
            ax.set_xlim(values.min() - 2, values.max() + 2)
        ax.set_ylim(0, 1)
        ax.set_title(m.SHORT_COND[condition], fontsize=11, pad=8)
        if i >= 2:
            ax.set_xlabel(xlabel, fontsize=9)
        if i % 2 == 0:
            ax.set_ylabel("Cumulative share", fontsize=9)
        if i == 1:
            ax.legend(frameon=False, loc="lower right", fontsize=8)
    handles = [
        plt.Line2D([], [], color=m.GEN_COLORS[g], linewidth=2.2, label=m.GEN_NAMES[g])
        for g in m.GENERATORS
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        ncol=2,
        frameon=False,
        fontsize=9,
        bbox_to_anchor=(0.55, 0.995),
    )
    m.save_plot(fig, stem)
    print(stem, inches(OUT / f"{stem}.png"), "in")


def split_solver() -> None:
    srows = sa.load()
    cells = sa.cells_of(srows)
    results = {c: sa.condition_results(cells, c) for c in m.CONDITIONS}
    state_values = np.concatenate([sa.column(g, "states") for g in cells.values()])
    short_values = np.concatenate([sa.column(g, "shortest") for g in cells.values()])
    ecdf_block(
        "fig15a_reachable_states",
        cells,
        "states",
        "Reachable states (log scale)",
        state_values,
    )
    ecdf_block(
        "fig15b_shortest_solution",
        cells,
        "shortest",
        "Shortest solution (transitions)",
        short_values,
    )

    markers = {
        "unadjusted": ("o", "white"),
        "node_count_strata": ("s", "#9a9a9a"),
        "composition_strata": ("D", "#222222"),
        "composition_regression": ("^", "#5e5e5e"),
    }
    offsets = dict(zip(sa.FIGURE_METHODS, (-0.27, -0.09, 0.09, 0.27)))
    fig = plt.figure(figsize=(PRINT_W, 5.8))
    gs = fig.add_gridspec(2, 1, hspace=0.45, left=0.14, right=0.97, top=0.92, bottom=0.16)
    panels = (
        (gs[0], "states", "ASP ÷ procedural geometric-mean states (1 = no difference)"),
        (
            gs[1],
            "shortest",
            "ASP − procedural shortest solution (transitions; 0 = no difference)",
        ),
    )
    for slot, measure, ylabel in panels:
        ax = fig.add_subplot(slot)
        for k, condition in enumerate(list(m.CONDITIONS)):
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
            ax.set_yticks([0.1, 0.2, 0.5, 1, 2])
            ax.set_yticklabels(["0.1", "0.2", "0.5", "1", "2"])
            ax.minorticks_off()
            ax.set_ylim(0.08, 2.2)
        ax.set_xticks(range(4))
        ax.set_xticklabels([m.SHORT_COND[c] for c in m.CONDITIONS], fontsize=10)
        ax.set_xlim(-0.55, 3.45)
        ax.set_ylabel(ylabel, fontsize=9)
        ax.grid(axis="y", color="#e6e6e6", linewidth=0.6, zorder=0)
    method_handles = [
        plt.Line2D(
            [],
            [],
            marker=markers[mm][0],
            markerfacecolor=markers[mm][1],
            markeredgecolor="#222222",
            color="#222222",
            linestyle="none",
            markersize=6,
            label=sa.METHODS[mm],
        )
        for mm in sa.FIGURE_METHODS
    ]
    fig.legend(
        handles=method_handles,
        loc="lower center",
        ncol=2,
        frameon=False,
        bbox_to_anchor=(0.55, 0.01),
        fontsize=9,
    )
    m.save_plot(fig, "fig15c_adjusted_summaries")
    print("fig15c", inches(OUT / "fig15c_adjusted_summaries.png"), "in")


def main() -> None:
    compact_fig06()
    rows = m.load_rows(m.GRAPHS_CSV)
    seq = m.load_rows(m.SEQ_CSV)
    redraw_time("fig14a_generation_time_sequential", seq, m.sequential_boot_indices)
    redraw_time("fig14b_generation_time_six_worker", rows, m.boot_indices)
    split_heatmap(rows)
    split_solver()
    print("regen complete")


if __name__ == "__main__":
    main()
