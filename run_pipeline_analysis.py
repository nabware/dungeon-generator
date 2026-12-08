"""Trace expressive-range conditions through generation, the graph solver, and packing.

The four conditions and both generators are unchanged. Graphs are regenerated
with the same seeds so each accepted graph can be timed and solved before
packing. Regeneration is checked against the stored controllability rows.
Packed room and tile results are the existing solver-condition files, paired
by index. Packing and the tile solver are not rerun.
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import random
import time
from pathlib import Path
from typing import Sequence

from level_toolkit.asp_generator import _solve_one_model, graph_keys_are_accessible
from level_toolkit.asp_like_random import sample_asp_like_graph
from level_toolkit.expressive_range import AspDungeonGraph, dungeon_metrics
from level_toolkit.graph_solver import solve_generation_graph, validate_graph_solver
from run_followup_experiments import (
    CONDITIONS,
    _annotate_hit,
    _parent_map,
    _procedural_to_asp,
    _row_from_graph,
)

ROOT = Path(__file__).resolve().parent
CONTROL_DIR = ROOT / "outputs" / "followup_experiments"
SOLVER_DIR = ROOT / "outputs" / "solver_conditions"
OUT_DIR = ROOT / "outputs" / "pipeline_analysis"

COMPARE_KEYS = (
    "mission_linearity",
    "map_linearity",
    "path_redundancy",
    "graph_size",
    "spine",
    "branch_nodes",
    "optional_nodes",
    "attempts",
    "hit",
)


def _max_children(graph: AspDungeonGraph) -> int:
    counts: dict[str, int] = {}
    for parent, child in graph.paft:
        if parent == child:
            continue
        counts[parent] = counts.get(parent, 0) + 1
    return max(counts.values()) if counts else 0


def _sample_asp_timed(condition: dict, n: int, seed: int, max_tries: int):
    graphs = []
    rows = []
    attempts = 0
    since_accept = 0
    cursor = seed
    pending = 0.0
    while len(rows) < n and attempts < max_tries:
        attempts += 1
        since_accept += 1
        started = time.perf_counter()
        graph = _solve_one_model(
            seed=cursor,
            diverse=0,
            use_green=bool(cursor % 2),
            all_color_locks=False,
            enforce_access=True,
            extra=condition["asp_extra"],
        )
        pending += time.perf_counter() - started
        used_seed = cursor
        cursor += 1
        if graph is None or not graph_keys_are_accessible(graph):
            continue
        row = _row_from_graph(graph, attempts=since_accept)
        row["hit"] = _annotate_hit(condition, row)
        row["generation_seconds"] = pending
        row["clingo_seed"] = used_seed
        graphs.append(graph)
        rows.append(row)
        since_accept = 0
        pending = 0.0
    if len(rows) < n:
        raise RuntimeError(f"ASP {condition['name']} accepted {len(rows)}/{n}")
    return graphs, rows


def _sample_procedural_timed(condition: dict, n: int, seed: int):
    rng = random.Random(seed)
    graphs = []
    rows = []
    for _ in range(n):
        started = time.perf_counter()
        graph_tuple, attempts = sample_asp_like_graph(
            rng,
            control=condition["procedural_control"],
            n_optional=condition["n_optional"],
        )
        elapsed = time.perf_counter() - started
        graph = _procedural_to_asp(graph_tuple)
        row = _row_from_graph(graph, attempts=attempts)
        row["hit"] = _annotate_hit(condition, row)
        row["generation_seconds"] = elapsed
        row["clingo_seed"] = ""
        graphs.append(graph)
        rows.append(row)
    return graphs, rows


def _load_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _same(actual, stored: str) -> bool:
    if isinstance(actual, bool) or stored in {"True", "False"}:
        return str(bool(actual)) == stored
    if isinstance(actual, int) and not isinstance(actual, bool):
        return int(actual) == int(float(stored))
    return abs(float(actual) - float(stored)) <= 1e-9


def _assert_same_sample(rows: Sequence[dict], stored: Sequence[dict], label: str) -> None:
    if len(rows) != len(stored):
        raise RuntimeError(f"{label}: regenerated {len(rows)} rows, stored {len(stored)}")
    for index, (row, previous) in enumerate(zip(rows, stored)):
        for key in COMPARE_KEYS:
            if not _same(row[key], previous[key]):
                raise RuntimeError(
                    f"{label} row {index} {key}: regenerated {row[key]!r}, stored {previous[key]!r}"
                )


def _solve_row(graph: AspDungeonGraph, sample: dict, index: int, generator: str, condition: str) -> dict:
    metrics = dungeon_metrics(graph)
    parent = _parent_map(graph)
    stats = solve_generation_graph(graph)
    chips = sum(kind == "chip" for kind in graph.kinds.values())
    locks = sum(kind == "lock" for kind in graph.kinds.values())
    keys = sum(kind == "key" for kind in graph.kinds.values())
    return {
        "generator": generator,
        "condition": condition,
        "index": index,
        "mission_linearity": metrics.mission_linearity,
        "map_linearity": metrics.map_linearity,
        "path_redundancy": metrics.path_redundancy,
        "graph_size": metrics.graph_size,
        "spine": sample["spine"],
        "branch_nodes": sample["branch_nodes"],
        "optional_nodes": sample["optional_nodes"],
        "max_children": _max_children(graph),
        "chip_count": chips,
        "lock_count": locks,
        "key_count": keys,
        "gate_count": stats.gate_count,
        "attempts": sample["attempts"],
        "generation_seconds": sample["generation_seconds"],
        "clingo_seed": sample["clingo_seed"],
        "graph_solved": stats.solved,
        "graph_states": stats.explored_states,
        "graph_dead_ends": stats.dead_end_states,
        "graph_all_can_win": stats.all_reachable_states_can_win,
        "graph_shortest": stats.shortest_path_length,
        "graph_repeats_gate": stats.repeats_gate,
        "graph_ms": stats.elapsed_ms,
        "structural_spine": _spine_of(parent),
    }


def _spine_of(parent: dict) -> int:
    node = "exit"
    seen = set()
    count = 0
    while node not in seen:
        seen.add(node)
        count += 1
        if node == "start":
            return count
        node = parent[node]
    return count


def _write_csv(path: Path, rows: Sequence[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _nums(rows: Sequence[dict], key: str, pred=lambda _row: True) -> list[float]:
    values = []
    for row in rows:
        if not pred(row):
            continue
        value = row.get(key)
        if value is None or value == "":
            continue
        values.append(float(value))
    return values


def _summary(values: Sequence[float]) -> dict | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    median = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
    return {
        "count": len(values),
        "mean": sum(values) / len(values),
        "median": median,
        "min": ordered[0],
        "max": ordered[-1],
    }


def _rate(rows: Sequence[dict], key: str, pred=lambda _row: True) -> dict:
    chosen = [row for row in rows if pred(row)]
    hits = sum(1 for row in chosen if row.get(key) in (True, "True"))
    return {"hits": hits, "n": len(chosen)}


def _spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 3:
        return None

    def ranks(values: Sequence[float]) -> list[float]:
        order = sorted(range(len(values)), key=lambda i: values[i])
        out = [0.0] * len(values)
        i = 0
        while i < len(values):
            j = i
            while j + 1 < len(values) and values[order[j + 1]] == values[order[i]]:
                j += 1
            average = (i + j) / 2 + 1
            for k in range(i, j + 1):
                out[order[k]] = average
            i = j + 1
        return out

    rx, ry = ranks(xs), ranks(ys)
    mx = sum(rx) / len(rx)
    my = sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den_x = sum((a - mx) ** 2 for a in rx) ** 0.5
    den_y = sum((b - my) ** 2 for b in ry) ** 0.5
    if den_x == 0 or den_y == 0:
        return None
    return num / (den_x * den_y)


def _boolish(value) -> bool:
    return value in (True, "True")


def _pair_rows(graph_rows: Sequence[dict], packed_rows: Sequence[dict]) -> list[dict]:
    paired = []
    for graph_row, packed in zip(graph_rows, packed_rows):
        for key in ("graph_size", "spine", "mission_linearity", "map_linearity", "path_redundancy"):
            if not _same(graph_row[key], str(packed[key])):
                raise RuntimeError(
                    f"pair {graph_row['generator']} {graph_row['condition']} "
                    f"index {graph_row['index']} {key}: graph {graph_row[key]!r}, packed {packed[key]!r}"
                )
        if int(graph_row["chip_count"]) != int(float(packed["chip_count"])):
            raise RuntimeError(
                f"pair index {graph_row['index']} chips {graph_row['chip_count']} vs {packed['chip_count']}"
            )
        if int(graph_row["max_children"]) != int(float(packed["max_children"])):
            raise RuntimeError(
                f"pair index {graph_row['index']} branching {graph_row['max_children']} vs {packed['max_children']}"
            )
        row = dict(graph_row)
        row["packed"] = _boolish(packed["packed"])
        for key in (
            "room_solved",
            "tile_solved",
            "room_explored",
            "tile_explored",
            "room_shortest",
            "tile_shortest",
            "room_dead_ends",
            "tile_dead_ends",
            "room_all_can_win",
            "tile_all_can_win",
            "repeats_gate",
            "compression",
            "flood_rooms",
            "gate_count",
            "walkable_tiles",
            "max_chips_in_flood_room",
            "max_collectibles_in_flood_room",
        ):
            row[f"packed_{key}" if key == "gate_count" else key] = packed.get(key, "")
        row["packed_gate_count"] = packed.get("gate_count", "")
        paired.append(row)
    return paired


def _condition_block(graph_rows: Sequence[dict], paired_rows: Sequence[dict]) -> dict:
    packed = [row for row in paired_rows if row["packed"]]
    graph_on_packed = packed

    def assoc(rows: Sequence[dict], left: str, right: str) -> float | None:
        xs, ys = [], []
        for row in rows:
            if row.get(left) in (None, "") or row.get(right) in (None, ""):
                continue
            xs.append(float(row[left]))
            ys.append(float(row[right]))
        return _spearman(xs, ys)

    return {
        "accepted": len(graph_rows),
        "performance": {
            "attempts": _summary(_nums(graph_rows, "attempts")),
            "attempts_total": int(sum(_nums(graph_rows, "attempts"))),
            "generation_seconds": _summary(_nums(graph_rows, "generation_seconds")),
            "generation_seconds_total": sum(_nums(graph_rows, "generation_seconds")),
        },
        "graph_solver": {
            "solved": _rate(graph_rows, "graph_solved"),
            "dead_end_free": _rate(graph_rows, "graph_all_can_win"),
            "zero_dead_end_states": sum(int(row["graph_dead_ends"]) == 0 for row in graph_rows),
            "states": _summary(_nums(graph_rows, "graph_states")),
            "dead_ends": _summary(_nums(graph_rows, "graph_dead_ends")),
            "shortest_transitions": _summary(_nums(graph_rows, "graph_shortest")),
            "repeats_gate": _rate(graph_rows, "graph_repeats_gate"),
            "mission_linearity": _summary(_nums(graph_rows, "mission_linearity")),
            "map_linearity": _summary(_nums(graph_rows, "map_linearity")),
            "path_redundancy": _summary(_nums(graph_rows, "path_redundancy")),
            "graph_size": _summary(_nums(graph_rows, "graph_size")),
            "spine": _summary(_nums(graph_rows, "spine")),
            "max_children": _summary(_nums(graph_rows, "max_children")),
            "chip_count": _summary(_nums(graph_rows, "chip_count")),
            "gate_count": _summary(_nums(graph_rows, "gate_count")),
            "spearman_spine_vs_graph_shortest": assoc(graph_rows, "spine", "graph_shortest"),
            "spearman_mission_vs_graph_shortest": assoc(graph_rows, "mission_linearity", "graph_shortest"),
            "spearman_chips_vs_graph_states": assoc(graph_rows, "chip_count", "graph_states"),
        },
        "paired_packed": {
            "packed": {"hits": len(packed), "n": len(paired_rows)},
            "graph_shortest_on_packed": _summary(_nums(graph_on_packed, "graph_shortest")),
            "graph_states_on_packed": _summary(_nums(graph_on_packed, "graph_states")),
            "graph_size_on_packed": _summary(_nums(graph_on_packed, "graph_size")),
            "spine_on_packed": _summary(_nums(graph_on_packed, "spine")),
            "mission_on_packed": _summary(_nums(graph_on_packed, "mission_linearity")),
            "redundancy_on_packed": _summary(_nums(graph_on_packed, "path_redundancy")),
            "graph_gates_on_packed": _summary(_nums(graph_on_packed, "gate_count")),
            "flood_rooms": _summary(_nums(packed, "flood_rooms")),
            "packed_gates": _summary(_nums(packed, "packed_gate_count")),
            "room_states": _summary(_nums(packed, "room_explored")),
            "tile_states": _summary(_nums(packed, "tile_explored")),
            "room_shortest": _summary(_nums(packed, "room_shortest")),
            "tile_shortest": _summary(_nums(packed, "tile_shortest")),
            "room_solved": _rate(packed, "room_solved"),
            "tile_solved": _rate(packed, "tile_solved"),
            "room_all_can_win": _rate(packed, "room_all_can_win"),
            "room_repeats_gate": _rate(packed, "repeats_gate"),
            "nodes_minus_flood_rooms": _summary(
                [float(row["graph_size"]) - float(row["flood_rooms"]) for row in packed]
            ),
            "graph_gates_minus_packed_gates": _summary(
                [float(row["gate_count"]) - float(row["packed_gate_count"]) for row in packed]
            ),
            "spearman_graph_shortest_vs_room_shortest": assoc(packed, "graph_shortest", "room_shortest"),
            "spearman_spine_vs_room_shortest": assoc(packed, "spine", "room_shortest"),
            "spearman_nodes_vs_flood_rooms": assoc(packed, "graph_size", "flood_rooms"),
            "spearman_graph_states_vs_room_states": assoc(packed, "graph_states", "room_explored"),
        },
    }


def _fmt(summary: dict | None, digits: int = 3) -> str:
    if not summary:
        return "—"
    return (
        f"median {summary['median']:.{digits}f}, "
        f"mean {summary['mean']:.{digits}f}, "
        f"min {summary['min']:.{digits}f}, "
        f"max {summary['max']:.{digits}f}, "
        f"n {summary['count']}"
    )


def _write_report(payload: dict, path: Path) -> None:
    lines = [
        "Pipeline analysis",
        payload["notes"]["rerun"],
        "",
        "Generator performance (per accepted graph; attempts are not comparable across generators)",
    ]
    for generator, conditions in payload["by_generator"].items():
        lines.append(generator)
        for name, block in conditions.items():
            perf = block["performance"]
            lines.append(
                f"  {name}: attempts total {perf['attempts_total']}, "
                f"per graph {_fmt(perf['attempts'], 2)}; "
                f"seconds total {perf['generation_seconds_total']:.3f}, "
                f"per graph {_fmt(perf['generation_seconds'], 4)}"
            )
    lines.append("")
    lines.append("Graph solver on all accepted graphs")
    for generator, conditions in payload["by_generator"].items():
        lines.append(generator)
        for name, block in conditions.items():
            graph = block["graph_solver"]
            lines.append(
                f"  {name}: solved {graph['solved']['hits']}/{graph['solved']['n']}, "
                f"dead-end-free {graph['dead_end_free']['hits']}/{graph['dead_end_free']['n']}, "
                f"states {_fmt(graph['states'], 1)}, "
                f"shortest transitions {_fmt(graph['shortest_transitions'], 2)}, "
                f"gate revisit {graph['repeats_gate']['hits']}/{graph['repeats_gate']['n']}, "
                f"mission {_fmt(graph['mission_linearity'])}, "
                f"spine {_fmt(graph['spine'], 2)}, "
                f"redundancy {_fmt(graph['path_redundancy'])}"
            )
    lines.append("")
    lines.append("Paired packed graphs (room and tile results reused)")
    for generator, conditions in payload["by_generator"].items():
        lines.append(generator)
        for name, block in conditions.items():
            paired = block["paired_packed"]
            lines.append(
                f"  {name}: packed {paired['packed']['hits']}/{paired['packed']['n']}, "
                f"graph length on packed {_fmt(paired['graph_shortest_on_packed'], 2)}, "
                f"room crossings {_fmt(paired['room_shortest'], 2)}, "
                f"nodes {_fmt(paired['graph_size_on_packed'], 2)}, "
                f"flood rooms {_fmt(paired['flood_rooms'], 2)}, "
                f"node-flood gap {_fmt(paired['nodes_minus_flood_rooms'], 2)}, "
                f"graph gates {_fmt(paired['graph_gates_on_packed'], 2)}, "
                f"packed gates {_fmt(paired['packed_gates'], 2)}, "
                f"graph states {_fmt(paired['graph_states_on_packed'], 1)}, "
                f"room states {_fmt(paired['room_states'], 1)}"
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def _figures(
    graph_rows: dict[tuple[str, str], list[dict]],
    paired_rows: dict[tuple[str, str], list[dict]],
) -> None:
    import matplotlib.pyplot as plt
    import numpy as np

    fig_dir = OUT_DIR / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    conditions = [item["name"] for item in CONDITIONS]
    labels = ["Baseline", "Short spine", "Long spine", "Two optional rooms"]
    colors = {"ASP": "#0072B2", "Matched procedural": "#E69F00"}

    def medians(source: dict, generator: str, key: str, packed_only: bool) -> list[float]:
        out = []
        for condition in conditions:
            rows = source[(generator, condition)]
            if packed_only:
                rows = [row for row in rows if row.get("packed") in (True, "True")]
            values = [float(row[key]) for row in rows if row.get(key) not in (None, "")]
            out.append(_median(values))
        return out

    def grouped(path: Path, series: dict[str, list[float]], ylabel: str, title: str) -> None:
        fig, ax = plt.subplots(figsize=(8.2, 4.4))
        xpos = np.arange(len(labels))
        width = 0.36
        for offset, (name, values) in zip((-width / 2, width / 2), series.items()):
            ax.bar(xpos + offset, values, width=width, label=name, color=colors[name])
        ax.set_xticks(xpos)
        ax.set_xticklabels(labels)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.legend()
        fig.tight_layout()
        fig.savefig(path, dpi=140)
        plt.close(fig)

    grouped(
        fig_dir / "graph_shortest_by_condition.png",
        {
            "ASP": medians(graph_rows, "asp", "graph_shortest", False),
            "Matched procedural": medians(graph_rows, "procedural", "graph_shortest", False),
        },
        "Median shortest solution (node transitions)",
        "Graph solver, 200 accepted graphs",
    )
    grouped(
        fig_dir / "room_shortest_by_condition.png",
        {
            "ASP": medians(paired_rows, "asp", "room_shortest", True),
            "Matched procedural": medians(paired_rows, "procedural", "room_shortest", True),
        },
        "Median shortest solution (gate crossings)",
        "Room solver, among levels that packed",
    )
    grouped(
        fig_dir / "generation_time_by_condition.png",
        {
            "ASP": medians(graph_rows, "asp", "generation_seconds", False),
            "Matched procedural": medians(graph_rows, "procedural", "generation_seconds", False),
        },
        "Median seconds per accepted graph",
        "Generation time of these implementations",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--pair-n", type=int, default=100)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    if args.pair_n > args.n:
        raise SystemExit("--pair-n cannot exceed --n")

    notes = validate_graph_solver()
    print("validation", flush=True)
    for note in notes:
        print(" ", note, flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    by_generator: dict[str, dict] = {"asp": {}, "procedural": {}}
    graph_rows_by_key: dict[tuple[str, str], list[dict]] = {}
    paired_rows_by_key: dict[tuple[str, str], list[dict]] = {}
    for condition in CONDITIONS:
        for generator in ("asp", "procedural"):
            label = f"{generator} {condition['name']}"
            print(f"sample {label}", flush=True)
            if generator == "asp":
                graphs, sample_rows = _sample_asp_timed(
                    condition, args.n, args.seed, max_tries=args.n * 40
                )
            else:
                graphs, sample_rows = _sample_procedural_timed(
                    condition, args.n, args.seed + 10000
                )
            stored = _load_csv(CONTROL_DIR / f"control_{generator}_{condition['name']}_n200.csv")
            _assert_same_sample(sample_rows, stored[: args.n], label)
            print(f"  matched stored controllability rows {args.n}/{args.n}", flush=True)
            solved_rows = []
            for index, (graph, sample) in enumerate(zip(graphs, sample_rows)):
                solved_rows.append(_solve_row(graph, sample, index, generator, condition["name"]))
                if (index + 1) % 50 == 0:
                    print(f"  graph solver {index + 1}/{args.n}", flush=True)
            _write_csv(OUT_DIR / f"graph_{generator}_{condition['name']}_n{args.n}.csv", solved_rows)
            packed_stored = _load_csv(
                SOLVER_DIR / f"solver_{generator}_{condition['name']}_n100.csv"
            )
            paired = _pair_rows(solved_rows[: args.pair_n], packed_stored[: args.pair_n])
            _write_csv(OUT_DIR / f"paired_{generator}_{condition['name']}_n{args.pair_n}.csv", paired)
            graph_rows_by_key[(generator, condition["name"])] = solved_rows
            paired_rows_by_key[(generator, condition["name"])] = paired
            by_generator[generator][condition["name"]] = _condition_block(solved_rows, paired)
            block = by_generator[generator][condition["name"]]
            print(
                f"  solved {block['graph_solver']['solved']['hits']}/{args.n} "
                f"median transitions {block['graph_solver']['shortest_transitions']['median']} "
                f"median states {block['graph_solver']['states']['median']}",
                flush=True,
            )

    payload = {
        "seed": args.seed,
        "procedural_seed": args.seed + 10000,
        "n": args.n,
        "pair_n": args.pair_n,
        "machine": platform.platform(),
        "python": platform.python_version(),
        "validation": notes,
        "notes": {
            "rerun": (
                "Graphs were regenerated with the finalized samplers and the original seeds "
                "because generation time and the graph solver were not stored. Every regenerated "
                "row matched the stored controllability CSV. Packed room and tile columns are the "
                "existing solver-condition files, paired by index after the graph metrics, chip "
                "count, and maximum branching factor matched."
            ),
            "attempts": (
                "An ASP attempt is one Clingo solve. A procedural attempt is one constructive "
                "sample. Attempt counts are compared only within a generator. Wall-clock time is "
                "the performance of these implementations on this machine."
            ),
            "lengths": (
                "Graph length counts generation-node transitions. Room length counts gate "
                "crossings between flood rooms. Tile length counts tile steps."
            ),
            "gates": (
                "On the generation graph a lock is the edge between the lock node and its parent, "
                "and the socket is the edge between the socket and the exit. Opened gates stay "
                "passable. Green keys are not consumed."
            ),
        },
        "by_generator": by_generator,
    }
    (OUT_DIR / "summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _write_report(payload, OUT_DIR / "summary.txt")
    _figures(graph_rows_by_key, paired_rows_by_key)
    print(f"wrote {OUT_DIR / 'summary.json'}", flush=True)


if __name__ == "__main__":
    main()
