#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from level_toolkit.asp_generator import iter_asp_graphs
from level_toolkit.expressive_range import (
    dungeon_metrics,
    plot_expressive_range,
    summarize_metrics,
    write_metrics_table,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Expressive-range analysis of the ASP dungeon generator "
            "(mission/map linearity and path redundancy; leniency deferred until hazards)."
        )
    )
    parser.add_argument("--n", type=int, default=1000, help="Number of dungeon graphs to sample")
    parser.add_argument("--seed", type=int, default=1, help="Clingo seed")
    parser.add_argument("--output", default="outputs/expressive_range", help="Output directory")
    args = parser.parse_args()

    graphs = list(iter_asp_graphs(seed=args.seed, models=args.n))
    if not graphs:
        raise SystemExit("ASP program produced no models")
    metrics = [dungeon_metrics(graph) for graph in graphs]
    summary = summarize_metrics(metrics)

    out_dir = Path(args.output)
    stem = f"n{len(metrics)}"
    csv_path = write_metrics_table(metrics, out_dir / f"{stem}.csv")
    png_path = plot_expressive_range(
        metrics,
        out_dir / f"{stem}_heatmaps.png",
        title=f"ASP expressive range (n={len(metrics)})",
    )
    (out_dir / f"{stem}_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Models: {len(metrics)} requested={args.n}")
    print(f"Average graph size: {summary['graph_size_mean']:.3f}")
    print(f"Mission linearity mean: {summary['mission_linearity_mean']:.4f}")
    print(f"Map linearity mean: {summary['map_linearity_mean']:.4f}")
    print(f"Path redundancy mean: {summary['path_redundancy_mean']:.4f}")
    print(f"Wrote {csv_path}")
    print(f"Wrote {png_path}")
    print(f"Wrote {out_dir / f'{stem}_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
