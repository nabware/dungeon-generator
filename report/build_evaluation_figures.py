"""Build clarified evaluation figures for the reframed report from saved data."""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import TwoSlopeNorm

ROOT = Path(__file__).resolve().parents[1]
SRC_CSV = ROOT / "outputs" / "shared_space_comparison" / "graphs.csv"
OUT = Path(__file__).resolve().parent / "figures"
SHARED_FIGS = ROOT / "outputs" / "shared_space_comparison" / "figures"

GENERATORS = ("asp", "procedural")
CONDITIONS = ("natural", "short_spine", "long_spine", "optional_rooms")
NAMES = {"asp": "ASP", "procedural": "Procedural"}
TITLES = {
    "natural": "Natural",
    "short_spine": "Short spine (≤ 5)",
    "long_spine": "Long spine (≥ 10)",
    "optional_rooms": "Two optional rooms",
}


def load_rows():
    with SRC_CSV.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["mission_linearity"] = float(row["mission_linearity"])
        row["map_linearity"] = float(row["map_linearity"])
    return rows


def cell(rows, generator, condition):
    return [r for r in rows if r["generator"] == generator and r["condition"] == condition]


def shared_edges(values, step):
    import math

    low = math.floor(values.min() / step) * step
    high = math.ceil(values.max() / step) * step
    if high <= values.max():
        high += step
    return np.round(np.arange(low, high + step / 2, step), 6)


def build_clarified_heatmap(rows) -> Path:
    """Side-by-side density plus ASP−procedural difference with midpoint at parity."""
    mission = np.array([r["mission_linearity"] for r in rows])
    mapping = np.array([r["map_linearity"] for r in rows])
    x_edges = shared_edges(mission, 0.05)
    y_edges = shared_edges(mapping, 0.025)

    shares = {}
    for generator in GENERATORS:
        for condition in CONDITIONS:
            group = cell(rows, generator, condition)
            counts, _, _ = np.histogram2d(
                [r["mission_linearity"] for r in group],
                [r["map_linearity"] for r in group],
                bins=[x_edges, y_edges],
            )
            shares[(generator, condition)] = counts / len(group)

    vmax = max(shares[(g, c)].max() for g in GENERATORS for c in CONDITIONS)
    # Difference range for diverging scale centered at 0 (parity)
    diffs = {
        c: shares[("asp", c)] - shares[("procedural", c)] for c in CONDITIONS
    }
    absmax = max(abs(d).max() for d in diffs.values())
    absmax = max(absmax, 1e-6)
    diff_norm = TwoSlopeNorm(vmin=-absmax, vcenter=0.0, vmax=absmax)

    fig = plt.figure(figsize=(11.2, 11.4))
    gs = fig.add_gridspec(
        len(CONDITIONS),
        3,
        width_ratios=[1, 1, 1.05],
        wspace=0.18,
        hspace=0.38,
    )
    dens_cmap = plt.get_cmap("viridis").copy()
    dens_cmap.set_bad("white")
    dens_image = None
    diff_image = None
    for row_index, condition in enumerate(CONDITIONS):
        for col_index, generator in enumerate(GENERATORS):
            ax = fig.add_subplot(gs[row_index, col_index])
            grid = shares[(generator, condition)]
            masked = np.ma.masked_where(grid == 0, grid)
            dens_image = ax.pcolormesh(
                x_edges,
                y_edges,
                masked.T,
                cmap=dens_cmap,
                vmin=0,
                vmax=vmax,
                shading="flat",
            )
            n = len(cell(rows, generator, condition))
            ax.set_title(f"{NAMES[generator]} · {TITLES[condition]}\nn = {n:,}", fontsize=9)
            if row_index == len(CONDITIONS) - 1:
                ax.set_xlabel("Mission linearity\n(share of nodes on start→exit path)")
            if col_index == 0:
                ax.set_ylabel("Map linearity\n(how little the tree branches)")
            ax.set_xlim(x_edges[0], x_edges[-1])
            ax.set_ylim(y_edges[0], y_edges[-1])

        ax = fig.add_subplot(gs[row_index, 2])
        diff = diffs[condition]
        # Show empty-everywhere bins as white via alpha? Keep zeros visible near white.
        diff_image = ax.pcolormesh(
            x_edges,
            y_edges,
            diff.T,
            cmap="RdBu_r",
            norm=diff_norm,
            shading="flat",
        )
        ax.set_title(f"ASP − Procedural\n{TITLES[condition]}", fontsize=9)
        if row_index == len(CONDITIONS) - 1:
            ax.set_xlabel("Mission linearity")
        ax.set_xlim(x_edges[0], x_edges[-1])
        ax.set_ylim(y_edges[0], y_edges[-1])

    cax1 = fig.add_axes([0.12, 0.035, 0.38, 0.012])
    cbar1 = fig.colorbar(dens_image, cax=cax1, orientation="horizontal")
    cbar1.set_label("Share of that panel's 1,000 graphs in the bin (darker = denser)")

    cax2 = fig.add_axes([0.58, 0.035, 0.32, 0.012])
    cbar2 = fig.colorbar(diff_image, cax=cax2, orientation="horizontal")
    cbar2.set_label("Difference in bin share (red = more ASP, blue = more procedural; white ≈ parity)")

    fig.suptitle(
        "Where each generator places graphs in the mission×map plane\n"
        "Left/center: density of each generator. Right: ASP minus procedural, centered at zero (parity).",
        fontsize=11,
        y=0.98,
    )
    out = OUT / "fig_mission_map_heatmap_clarified.png"
    fig.savefig(out, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out


def copy_supporting() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    mapping = {
        "mission_map_heatmaps.png": "fig_eval_heatmap_raw.png",
        "mission_linearity_distribution.png": "fig_eval_mission_linearity.png",
        "generation_time.png": "fig_eval_generation_time.png",
        "spine_length_distribution.png": "fig_eval_spine_length.png",
        "optional_rooms_path_redundancy.png": "fig_eval_optional_rooms.png",
        "quantile_differences.png": "fig_eval_quantile_diffs.png",
    }
    for src_name, dest_name in mapping.items():
        src = SHARED_FIGS / src_name
        if src.exists():
            shutil.copy2(src, OUT / dest_name)
    solver = (
        ROOT
        / "outputs"
        / "shared_space_comparison"
        / "solver_workload"
        / "figures"
        / "solver_results.png"
    )
    if solver.exists():
        shutil.copy2(solver, OUT / "fig_eval_graph_solver.png")
    # Pipeline schematic already in schematics/
    pipe = OUT / "schematics" / "representation_pipeline.png"
    if pipe.exists():
        shutil.copy2(pipe, OUT / "fig_pipeline_end_to_end.png")


def main() -> None:
    copy_supporting()
    rows = load_rows()
    path = build_clarified_heatmap(rows)
    print("wrote", path)


if __name__ == "__main__":
    main()
