"""Heatmaps for the expressive-range and controllability figures.

The six-panel figure is the 1,000-graph sample, three metric pairs.
The spine figure folds the 200-graph baseline together with short and long
spines. Optional rooms stay a separate figure. Within each figure the color
scale tops out at the fullest bin, not at the sample size. Axes stay on [0, 1].
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from level_toolkit.expressive_range import DungeonMetrics, plot_expressive_range_comparison

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "figures"
REPORT = Path(__file__).resolve().parent
COMPARISON = ROOT / "outputs" / "generator_comparison"
CONTROLS = ROOT / "outputs" / "followup_experiments"
BINS = 18


def _load(path: Path) -> dict[str, list[float]]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return {
        "mission_linearity": [float(row["mission_linearity"]) for row in rows],
        "map_linearity": [float(row["map_linearity"]) for row in rows],
        "path_redundancy": [float(row["path_redundancy"]) for row in rows],
        "graph_size": [float(row["graph_size"]) for row in rows],
    }


def _metrics(path: Path) -> list[DungeonMetrics]:
    sample = _load(path)
    return [
        DungeonMetrics(
            mission_linearity=mission,
            map_linearity=map_linearity,
            path_redundancy=redundancy,
            graph_size=int(size),
        )
        for mission, map_linearity, redundancy, size in zip(
            sample["mission_linearity"],
            sample["map_linearity"],
            sample["path_redundancy"],
            sample["graph_size"],
        )
    ]


def _peak(panels: list[tuple[dict[str, list[float]], str, str]]) -> int:
    fullest = 1
    for sample, x_key, y_key in panels:
        counts, _, _ = np.histogram2d(
            sample[x_key],
            sample[y_key],
            bins=BINS,
            range=[[0.0, 1.0], [0.0, 1.0]],
        )
        fullest = max(fullest, int(counts.max()))
    return fullest


def _panel(ax, sample: dict[str, list[float]], x_key: str, y_key: str, vmax: int):
    return ax.hist2d(
        sample[x_key],
        sample[y_key],
        bins=BINS,
        range=[[0.0, 1.0], [0.0, 1.0]],
        cmap="viridis",
        cmin=1,
        vmin=1,
        vmax=vmax,
    )


def _ticks(vmax: int) -> list[int]:
    if vmax <= 8:
        return list(range(0, vmax + 1))
    step = 5 if vmax <= 25 else (10 if vmax <= 80 else 20)
    ticks = list(range(0, vmax + 1, step))
    if ticks[-1] != vmax:
        ticks.append(vmax)
    return ticks


def _finish(fig, image, path: Path, vmax: int, *, left: float = 0.0, wspace: float | None = None, hspace: float | None = None) -> None:
    fig.tight_layout(rect=(left, 0.0, 0.88, 1.0))
    if wspace is not None or hspace is not None:
        fig.subplots_adjust(
            wspace=0.25 if wspace is None else wspace,
            hspace=0.28 if hspace is None else hspace,
        )
    colorbar_axis = fig.add_axes((0.90, 0.16, 0.025, 0.70))
    colorbar = fig.colorbar(image[3], cax=colorbar_axis)
    colorbar.set_ticks(_ticks(vmax))
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    print(f"{path}  color max {vmax}")


def figure_spine(path: Path) -> None:
    rows = (
        ("baseline", "Baseline"),
        ("short_spine", "Short spine (≤5)"),
        ("long_spine", "Long spine (≥10)"),
    )
    generators = ("asp", "procedural")
    loaded = {
        (condition, generator): _load(CONTROLS / f"control_{generator}_{condition}_n200.csv")
        for condition, _label in rows
        for generator in generators
    }
    vmax = _peak(
        [
            (loaded[(condition, generator)], "map_linearity", "mission_linearity")
            for condition, _label in rows
            for generator in generators
        ]
    )
    fig, axes = plt.subplots(3, 2, figsize=(8.8, 11.2))
    fig.suptitle("Spine controllability, 200 graphs each")
    last = None
    for row, (condition, row_label) in enumerate(rows):
        for col, generator in enumerate(generators):
            ax = axes[row][col]
            last = _panel(
                ax,
                loaded[(condition, generator)],
                "map_linearity",
                "mission_linearity",
                vmax,
            )
            ax.set_xlim(0.0, 1.0)
            ax.set_ylim(0.0, 1.0)
            ax.set_aspect("equal")
            ax.set_xlabel("Map linearity")
            if col == 0:
                ax.set_ylabel("Mission linearity")
                ax.annotate(
                    row_label,
                    xy=(0.0, 0.5),
                    xytext=(-0.52, 0.5),
                    textcoords="axes fraction",
                    rotation=90,
                    va="center",
                    ha="center",
                    fontsize=11,
                )
            if row == 0:
                ax.set_title("ASP" if generator == "asp" else "Matched procedural")
    _finish(fig, last, path, vmax, left=0.08, wspace=0.28, hspace=0.28)


def figure_optional(path: Path) -> None:
    samples = [
        _load(CONTROLS / f"control_{generator}_optional_rooms_n200.csv")
        for generator in ("asp", "procedural")
    ]
    vmax = _peak([(sample, "mission_linearity", "path_redundancy") for sample in samples])
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 4.3))
    fig.suptitle("Two optional rooms, 200 graphs each")
    last = None
    for ax, sample, label in zip(axes, samples, ("ASP", "Matched procedural")):
        last = _panel(ax, sample, "mission_linearity", "path_redundancy", vmax)
        ax.set_xlim(0.0, 1.0)
        ax.set_ylim(0.0, 1.0)
        ax.set_aspect("equal")
        ax.set_title(label)
        ax.set_xlabel("Mission linearity")
        ax.set_ylabel("Path redundancy")
    _finish(fig, last, path, vmax)


def _realized_rows(name: str) -> list[dict[str, str]]:
    path = ROOT / "outputs" / "realized_final" / name
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def figure_packing(path: Path) -> None:
    """Graph size against maximum branching factor, marked by whether a level was packed."""
    samples = (
        ("ASP", _realized_rows("realized_asp_n100.csv")),
        ("Matched procedural", _realized_rows("realized_procedural_n100.csv")),
    )
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.6), sharex=True, sharey=True)
    fig.suptitle("Packing and maximum branching factor, 100 graphs each")
    rng = np.random.default_rng(0)
    packed_artist = None
    missed_artist = None
    for ax, (label, rows) in zip(axes, samples):
        packed = [row for row in rows if row["packed"] in {"1", "True", "true"}]
        missed = [row for row in rows if row["packed"] not in {"1", "True", "true"}]
        for group, color, marker, filled, name in (
            (missed, "#b0b7c3", "o", False, "Not packed"),
            (packed, "#0072B2", "o", True, "Packed"),
        ):
            if not group:
                continue
            xs = np.array([int(row["max_children"]) for row in group], dtype=float)
            ys = np.array([int(row["graph_size"]) for row in group], dtype=float)
            xs = xs + rng.uniform(-0.18, 0.18, size=len(group))
            ys = ys + rng.uniform(-0.28, 0.28, size=len(group))
            artist = ax.scatter(
                xs,
                ys,
                s=28,
                c=color if filled else "none",
                edgecolors=color,
                linewidths=0.9,
                marker=marker,
                zorder=3 if filled else 2,
                label=name,
            )
            if filled:
                packed_artist = artist
            else:
                missed_artist = artist
        ax.axvline(4.5, color="#9aa5b1", lw=0.8, ls="--", zorder=1)
        ax.axhline(19.5, color="#9aa5b1", lw=0.8, ls="--", zorder=1)
        ax.set_title(label)
        ax.set_xlabel("Maximum branching factor")
        ax.set_xlim(0.5, 14.2)
        ax.set_ylim(12, 36)
    axes[0].set_ylabel("Graph size")
    axes[1].legend(
        handles=[packed_artist, missed_artist],
        loc="upper right",
        frameon=False,
    )
    fig.tight_layout(rect=(0.0, 0.04, 1.0, 1.0))
    fig.text(
        0.5,
        0.01,
        "Dashed lines mark 19 nodes and branching factor 4.",
        ha="center",
        fontsize=8,
        color="#3d4c5c",
    )
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    print(path)


def figure_solvers(path: Path) -> None:
    """Room-solver and tile-solver state counts on the levels that packed."""
    samples = (
        ("ASP", _realized_rows("realized_asp_n100.csv")),
        ("Matched procedural", _realized_rows("realized_procedural_n100.csv")),
    )
    packed = []
    for label, rows in samples:
        levels = [row for row in rows if row["packed"] in {"1", "True", "true"}]
        packed.append(
            (
                label,
                np.array([int(row["room_explored"]) for row in levels], dtype=float),
                np.array([int(row["tile_explored"]) for row in levels], dtype=float),
            )
        )
    fig, axes = plt.subplots(1, 2, figsize=(8.8, 4.5))
    fig.suptitle("Solver state spaces on the levels that packed")
    colors = {"ASP": "#0072B2", "Matched procedural": "#E69F00"}
    rng = np.random.default_rng(1)
    for ax, key, log_scale in (
        (axes[0], 1, False),
        (axes[1], 2, True),
    ):
        for index, (label, room_states, tile_states) in enumerate(packed):
            values = room_states if key == 1 else tile_states
            jitter = rng.uniform(-0.14, 0.14, size=len(values))
            ax.scatter(
                np.full(len(values), index) + jitter,
                values,
                s=22,
                c=colors[label],
                alpha=0.8,
                zorder=2,
            )
            median = float(np.median(values))
            ax.plot([index - 0.24, index + 0.24], [median, median], color="#1f2933", lw=1.7, zorder=3)
            ax.annotate(
                f"{median:,.0f}",
                xy=(index + 0.24, median),
                xytext=(6, 0),
                textcoords="offset points",
                va="center",
                fontsize=8,
                color="#1f2933",
            )
        ax.set_xticks([0, 1])
        ax.set_xticklabels([f"ASP\n{len(packed[0][1])} levels", f"Matched procedural\n{len(packed[1][1])} levels"])
        ax.set_xlim(-0.55, 1.55)
        ax.set_ylabel("States explored")
    axes[0].set_title("Room solver")
    axes[0].set_ylim(0, 40)
    axes[1].set_title("Tile solver")
    axes[1].set_yscale("log")
    axes[1].set_ylim(400, 1_200_000)
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    print(path)


def figure_natural() -> None:
    plot_expressive_range_comparison(
        [
            ("ASP", _metrics(COMPARISON / "asp_n1000.csv")),
            ("Matched procedural", _metrics(COMPARISON / "random_asp_matched_n1000.csv")),
        ],
        REPORT / "figure_expressive_range.png",
        title="Expressive range of 1,000 ASP graphs and 1,000 matched procedural graphs",
    )
    plot_expressive_range_comparison(
        [
            ("ASP", _metrics(COMPARISON / "asp_n1000.csv")),
            ("Matched procedural", _metrics(COMPARISON / "random_asp_matched_n1000.csv")),
        ],
        OUT / "fig01_expressive_range.png",
        title="Expressive range of 1,000 ASP graphs and 1,000 matched procedural graphs",
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    figure_natural()
    figure_packing(OUT / "fig04_packing_branching.png")
    figure_solvers(OUT / "fig05_solver_states.png")
    figure_spine(OUT / "fig02_spine_controllability.png")
    figure_optional(OUT / "fig03_optional_rooms.png")
    stale = OUT / "fig08_baseline_map_mission.png"
    if stale.exists():
        stale.unlink()
        print(f"removed {stale}")


if __name__ == "__main__":
    main()
