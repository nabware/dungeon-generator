#!/usr/bin/env python3
"""Compare ASP-matched RANDOM vs Clingo ASP on Smith-style structural metrics.

Both samplers target the same mission design space (room mix + tree constraints
from cc_dungeon.lp). Classic playable RANDOM is left unchanged.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from level_toolkit.asp_generator import iter_asp_graphs
from level_toolkit.asp_like_random import sample_asp_like_metrics
from level_toolkit.expressive_range import (
    dungeon_metrics,
    plot_expressive_range_comparison,
    summarize_metrics,
    write_metrics_table,
)


def _sample_asp(n: int, seed: int) -> tuple[list, float]:
    started = time.perf_counter()
    metrics = []
    for i, graph in enumerate(
        iter_asp_graphs(seed=seed, models=n, diverse=0, independent=True)
    ):
        metrics.append(dungeon_metrics(graph))
        if (i + 1) % 100 == 0:
            print(f"  ASP: {i + 1}/{n}", flush=True)
    elapsed = time.perf_counter() - started
    if len(metrics) < n:
        print(f"  ASP: only got {len(metrics)}/{n} models", flush=True)
    return metrics, elapsed


def _sample_random_matched(n: int, seed: int) -> tuple[list, float]:
    metrics = []
    started = time.perf_counter()
    rng = random.Random(seed)
    for i in range(n):
        metrics.append(sample_asp_like_metrics(rng))
        if (i + 1) % 100 == 0:
            print(f"  RANDOM (ASP-matched): {i + 1}/{n}", flush=True)
    elapsed = time.perf_counter() - started
    return metrics, elapsed


def _write_series(out_dir: Path, stem: str, metrics: list, elapsed: float) -> dict:
    summary = summarize_metrics(metrics)
    summary["seconds_total"] = elapsed
    summary["seconds_per_model"] = elapsed / max(len(metrics), 1)
    write_metrics_table(metrics, out_dir / f"{stem}.csv")
    (out_dir / f"{stem}_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Fair expressive-range comparison: Clingo ASP vs imperative RANDOM "
            "sampling the same ASP-like mission design space."
        )
    )
    parser.add_argument("--n", type=int, default=1000, help="Samples per generator")
    parser.add_argument("--seed", type=int, default=1, help="Base random / Clingo seed")
    parser.add_argument("--output", default="outputs/generator_comparison", help="Output directory")
    args = parser.parse_args()

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Sampling ASP n={args.n} ...", flush=True)
    asp_metrics, asp_time = _sample_asp(args.n, args.seed)
    asp_summary = _write_series(out_dir, f"asp_n{len(asp_metrics)}", asp_metrics, asp_time)

    print(f"Sampling RANDOM (ASP-matched) n={args.n} ...", flush=True)
    random_metrics, random_time = _sample_random_matched(args.n, args.seed + 10_000)
    random_summary = _write_series(
        out_dir, f"random_asp_matched_n{len(random_metrics)}", random_metrics, random_time
    )

    compare_path = plot_expressive_range_comparison(
        [
            ("ASP (Clingo)", asp_metrics),
            ("RANDOM (ASP-matched)", random_metrics),
        ],
        out_dir / f"asp_vs_random_matched_n{args.n}_heatmaps.png",
        title=f"Fair expressive range: ASP vs ASP-matched RANDOM (n={args.n} each)",
    )

    report = {
        "n_requested": args.n,
        "seed": args.seed,
        "asp": asp_summary,
        "random_asp_matched": random_summary,
        "notes": {
            "metrics": [
                "mission_linearity",
                "map_linearity",
                "path_redundancy",
                "graph_size",
            ],
            "design_space": (
                "Both target cc_dungeon.lp defaults: 6-15 empty, 3-10 chip, 1-3 locks, "
                "socket before exit, no gate-gate, dead ends are pickups/exit, ≤4 side rooms"
            ),
            "asp_sampling": (
                "Each ASP graph is the first accepted answer set of a fresh Clingo "
                "solve (-n 1, --sign-def=rnd) at seed, seed+1, ... . Not a uniform "
                "sample of all answer sets, and not one backtracking enumeration."
            ),
            "classic_random": "unchanged; playable RANDOM generator not modified",
            "timing": "graph/topology only (no 32x32 packing)",
        },
    }
    report_path = out_dir / f"comparison_matched_n{args.n}_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    def _line(name: str, summary: dict) -> None:
        print(
            f"{name}: n={int(summary['count'])}  "
            f"missionL={summary['mission_linearity_mean']:.3f}  "
            f"mapL={summary['map_linearity_mean']:.3f}  "
            f"redund={summary['path_redundancy_mean']:.3f}  "
            f"size={summary['graph_size_mean']:.1f}  "
            f"{summary['seconds_per_model']*1000:.1f} ms/sample"
        )

    print()
    _line("ASP                ", asp_summary)
    _line("RANDOM ASP-matched ", random_summary)
    print(f"Wrote {compare_path}")
    print(f"Wrote {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
