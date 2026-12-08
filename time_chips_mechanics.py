"""Time both generators across the three mechanics.

Every stage is one 100-node graph with 10 chips. Blue, red, and yellow are one
consumable-key step. Green is the reusable key, added after that. Empty rooms
make up the difference, so the node count stays 100.
"""

from __future__ import annotations

import gc
import json
import random
import statistics
import time
from datetime import datetime
from pathlib import Path

from level_toolkit.chips_asp import solve_chips_graph
from level_toolkit.chips_graph import ChipsSpec, validate_chips_graph
from level_toolkit.chips_procedural import generate_chips_graph

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "outputs" / "chips_mechanics"
REPS = 5
SEED = 1
N_NODES = 100
N_CHIPS = 10

STAGES = (
    {"name": "chips", "label": "Chips", "n_colors": 0, "n_green_locks": 0},
    {
        "name": "colors",
        "label": "Chips + blue, red, and yellow",
        "n_colors": 3,
        "n_green_locks": 0,
    },
    {
        "name": "green",
        "label": "Chips + blue, red, yellow + green",
        "n_colors": 3,
        "n_green_locks": 2,
    },
)


def _median(values: list[float]) -> float:
    return float(statistics.median(values))


def _time_asp(stage: dict) -> dict:
    walls = []
    solves = []
    totals = []
    graph = None
    for _rep in range(REPS):
        gc.collect()
        started = time.perf_counter_ns()
        graph, clock = solve_chips_graph(
            seed=SEED,
            n_nodes=N_NODES,
            n_chips=N_CHIPS,
            n_colors=stage["n_colors"],
            n_green_locks=stage["n_green_locks"],
        )
        walls.append(time.perf_counter_ns() - started)
        solves.append(clock.get("Solve", 0.0) * 1_000_000_000)
        totals.append(clock.get("Total", 0.0) * 1_000_000_000)
    validate_chips_graph(
        graph,
        n_nodes=N_NODES,
        n_chips=N_CHIPS,
        n_colors=stage["n_colors"],
        n_green_locks=stage["n_green_locks"],
    )
    return {
        "wall_ns": _median(walls),
        "wall_min_ns": min(walls),
        "wall_max_ns": max(walls),
        "solve_ns": _median(solves),
        "clingo_total_ns": _median(totals),
        "nodes": graph.n_nodes,
    }


def _time_procedural(stage: dict) -> dict:
    walls = []
    graph = None
    for _rep in range(REPS):
        gc.collect()
        started = time.perf_counter_ns()
        graph = generate_chips_graph(
            random.Random(SEED),
            n_nodes=N_NODES,
            n_chips=N_CHIPS,
            n_colors=stage["n_colors"],
            n_green_locks=stage["n_green_locks"],
        )
        walls.append(time.perf_counter_ns() - started)
    validate_chips_graph(
        graph,
        n_nodes=N_NODES,
        n_chips=N_CHIPS,
        n_colors=stage["n_colors"],
        n_green_locks=stage["n_green_locks"],
    )
    return {
        "wall_ns": _median(walls),
        "wall_min_ns": min(walls),
        "wall_max_ns": max(walls),
        "nodes": graph.n_nodes,
    }


def _ms(ns: float) -> str:
    ms = ns / 1_000_000
    if abs(ms) >= 1:
        return f"{ms:.2f} ms"
    return f"{ms * 1000:.1f} us"


def main() -> None:
    solve_chips_graph(seed=SEED + 1000, n_nodes=N_NODES, n_chips=N_CHIPS)
    rows = []
    for stage in STAGES:
        spec = ChipsSpec(
            n_nodes=N_NODES,
            n_chips=N_CHIPS,
            n_colors=stage["n_colors"],
            n_green_locks=stage["n_green_locks"],
        )
        print(f"{stage['label']} ...", flush=True)
        asp = _time_asp(stage)
        procedural = _time_procedural(stage)
        row = {
            "name": stage["name"],
            "label": stage["label"],
            "n_colors": stage["n_colors"],
            "n_green_locks": stage["n_green_locks"],
            "nodes": N_NODES,
            "chips": N_CHIPS,
            "empty_rooms": spec.n_empty,
            "keys": spec.n_keys,
            "locks": spec.n_locks,
            "asp": asp,
            "procedural": procedural,
        }
        rows.append(row)
        print(
            f"  ASP {_ms(asp['wall_ns'])} "
            f"(search {_ms(asp['solve_ns'])}, clingo total {_ms(asp['clingo_total_ns'])})"
            f"  procedural {_ms(procedural['wall_ns'])}",
            flush=True,
        )
    report = {
        "measured_at": datetime.now().isoformat(timespec="seconds"),
        "repetitions": REPS,
        "seed": SEED,
        "nodes": N_NODES,
        "chips": N_CHIPS,
        "stages": rows,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "timings.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("All three stages passed the chips-and-keys rules.")


if __name__ == "__main__":
    main()
