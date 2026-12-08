"""Controllability and realized-level experiments.

The n=1000 expressive-range sample is left as it is. This script adds:

- a short-spine sample and a long-spine sample
- a sample with exactly two optional rooms
- packing and solving for the first 100 baseline graphs of each generator

ASP control is a Clingo constant on a fresh one-model solve. Procedural control
is a construction rule checked after the graph is built. Optional rooms are
empty leaves that are omitted from needed_for. Packing uses the same 32x32
embedder and the same retry budget for both generators.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Dict, Iterable, List, Sequence

from level_toolkit.asp_generator import (
    _kind_of,
    _solve_one_model,
    graph_keys_are_accessible,
    realize_asp_graph,
)
from level_toolkit.asp_like_random import _spine_length, sample_asp_like_graph
from level_toolkit.expressive_range import AspDungeonGraph, dungeon_metrics
from level_toolkit.graph_builder import build_tile_graph
from level_toolkit.solver import (
    _build_room_model,
    _collect_room_items,
    _is_winning_state_room,
    _try_room_transition,
    solve_level_bfs_room,
    solve_level_bfs_tile,
)

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "outputs" / "followup_experiments"
PACK_ATTEMPTS = 80
BINS = 18

CONDITIONS = (
    {
        "name": "baseline",
        "asp_extra": None,
        "procedural_control": None,
        "n_optional": 0,
        "target": "none",
    },
    {
        "name": "short_spine",
        "asp_extra": {"spine_max": 5},
        "procedural_control": "short_spine",
        "n_optional": 0,
        "target": "spine<=5",
    },
    {
        "name": "long_spine",
        "asp_extra": {"spine_min": 10},
        "procedural_control": "long_spine",
        "n_optional": 0,
        "target": "spine>=10",
    },
    {
        "name": "optional_rooms",
        "asp_extra": {"optional_rooms": 2},
        "procedural_control": None,
        "n_optional": 2,
        "target": "exactly 2 optional rooms",
    },
)


def _parent_map(graph: AspDungeonGraph) -> Dict[str, str]:
    parent = {child: parent for parent, child in graph.paft if parent != child}
    parent.setdefault(graph.start_name, graph.start_name)
    return parent


def _branch_count(parent_by_child: Dict[str, str]) -> int:
    children: Dict[str, int] = defaultdict(int)
    for child, parent in parent_by_child.items():
        if child != parent:
            children[parent] += 1
    return sum(1 for count in children.values() if count >= 2)


def _optional_count(nodes: Iterable[str]) -> int:
    return sum(1 for node in nodes if str(node).startswith("optional_room"))


def _annotate_hit(condition: dict, row: dict) -> bool:
    hit = _meets_target(condition, int(row["spine"]), int(row["optional_nodes"]))
    if condition["name"] == "optional_rooms" and float(row["path_redundancy"]) <= 0:
        return False
    return hit


def _meets_target(condition: dict, spine: int, optional_nodes: int) -> bool:
    name = condition["name"]
    if name == "short_spine":
        return spine <= 5
    if name == "long_spine":
        return spine >= 10
    if name == "optional_rooms":
        return optional_nodes == 2
    return True


def _row_from_graph(graph: AspDungeonGraph, *, attempts: int) -> dict:
    parent = _parent_map(graph)
    metrics = dungeon_metrics(graph)
    spine = _spine_length(parent)
    return {
        "mission_linearity": metrics.mission_linearity,
        "map_linearity": metrics.map_linearity,
        "path_redundancy": metrics.path_redundancy,
        "graph_size": metrics.graph_size,
        "spine": spine,
        "branch_nodes": _branch_count(parent),
        "optional_nodes": _optional_count(graph.nodes),
        "attempts": attempts,
    }


def _procedural_to_asp(graph_tuple) -> AspDungeonGraph:
    nodes, parent_by_child, start_name, exit_name, needed_for = graph_tuple
    kinds = {name: _kind_of(name) for name in nodes}
    paft = tuple(sorted((parent, child) for child, parent in parent_by_child.items()))
    return AspDungeonGraph(
        nodes=tuple(nodes),
        paft=paft,
        taft=tuple(sorted(needed_for)),
        kinds=kinds,
        critical=(),
        exploration=(),
        locks=tuple(sorted(name for name, kind in kinds.items() if kind == "lock")),
        keys=tuple(sorted(name for name, kind in kinds.items() if kind == "key")),
        rewards=tuple(
            sorted(name for name, kind in kinds.items() if kind in {"key", "chip", "exit"})
        ),
        start_name=start_name,
        exit_name=exit_name,
    )


def _sample_asp(condition: dict, n: int, seed: int, max_tries: int) -> tuple[list, int]:
    rows = []
    graphs = []
    attempts = 0
    since_accept = 0
    cursor = seed
    while len(rows) < n and attempts < max_tries:
        attempts += 1
        since_accept += 1
        graph = _solve_one_model(
            seed=cursor,
            diverse=0,
            use_green=bool(cursor % 2),
            all_color_locks=False,
            enforce_access=True,
            extra=condition["asp_extra"],
        )
        cursor += 1
        if graph is None or not graph_keys_are_accessible(graph):
            continue
        row = _row_from_graph(graph, attempts=since_accept)
        row["hit"] = _annotate_hit(condition, row)
        since_accept = 0
        rows.append(row)
        graphs.append(graph)
    return graphs, rows


def _sample_procedural(condition: dict, n: int, seed: int) -> tuple[list, list]:
    rng = random.Random(seed)
    graphs = []
    rows = []
    for _ in range(n):
        graph_tuple, attempts = sample_asp_like_graph(
            rng,
            control=condition["procedural_control"],
            n_optional=condition["n_optional"],
        )
        graph = _procedural_to_asp(graph_tuple)
        row = _row_from_graph(graph, attempts=attempts)
        row["hit"] = _annotate_hit(condition, row)
        graphs.append(graph)
        rows.append(row)
    return graphs, rows


def _numeric_summary(rows: Sequence[dict], key: str) -> dict:
    values = [float(row[key]) for row in rows]
    if not values:
        return {"count": 0, "mean": None, "min": None, "max": None}
    return {
        "count": len(values),
        "mean": sum(values) / len(values),
        "min": min(values),
        "max": max(values),
    }


def _occupied_bins(rows: Sequence[dict]) -> int:
    seen = set()
    for row in rows:
        x = min(BINS - 1, int(float(row["mission_linearity"]) * BINS))
        y = min(BINS - 1, int(float(row["map_linearity"]) * BINS))
        if float(row["mission_linearity"]) >= 1.0:
            x = BINS - 1
        if float(row["map_linearity"]) >= 1.0:
            y = BINS - 1
        seen.add((x, y))
    return len(seen)


def _control_summary(condition: dict, rows: Sequence[dict], elapsed_s: float) -> dict:
    hits = sum(1 for row in rows if row["hit"])
    positive_redundancy = sum(1 for row in rows if row["path_redundancy"] > 0)
    return {
        "condition": condition["name"],
        "target": condition["target"],
        "accepted": len(rows),
        "attempts": sum(int(row["attempts"]) for row in rows),
        "attempts_per_accepted": (
            sum(int(row["attempts"]) for row in rows) / len(rows) if rows else None
        ),
        "hit_count": hits,
        "hit_rate": hits / len(rows) if rows else None,
        "redundancy_positive": positive_redundancy,
        "occupied_mission_map_bins": _occupied_bins(rows),
        "bins": BINS,
        "mission_linearity": _numeric_summary(rows, "mission_linearity"),
        "map_linearity": _numeric_summary(rows, "map_linearity"),
        "path_redundancy": _numeric_summary(rows, "path_redundancy"),
        "graph_size": _numeric_summary(rows, "graph_size"),
        "spine": _numeric_summary(rows, "spine"),
        "branch_nodes": _numeric_summary(rows, "branch_nodes"),
        "optional_nodes": _numeric_summary(rows, "optional_nodes"),
        "seconds": elapsed_s,
    }


def _write_csv(path: Path, rows: Sequence[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _shortest_room_path_repeats_gate(level, tile_graph) -> bool | None:
    """Whether one representative shortest room path revisits a gate.

    Breadth-first search keeps the first parent of each state, so the walk
    back from the first winning state is one shortest path, the one found
    first. A repeat means that path crosses some gate twice. Another shortest
    path may differ.
    """
    model = _build_room_model(level, tile_graph)
    if model is None:
        return None
    room_bit_by_id = model["room_bit_by_id"]
    initial = _collect_room_items(
        (model["start_room"], level.chips_required, 0, 0, 0, 0, 0, 0),
        model["rooms_by_id"][model["start_room"]],
        room_bit_by_id,
    )
    queue = deque([initial])
    distance = {initial: 0}
    previous: Dict[object, tuple] = {}
    winner = None
    while queue:
        state = queue.popleft()
        if _is_winning_state_room(state, model["rooms_by_id"]):
            winner = state
            break
        for edge in model["edges_from_room"].get(state[0], ()):
            nxt = _try_room_transition(state, edge, model, room_bit_by_id)
            if nxt is None or nxt in distance:
                continue
            distance[nxt] = distance[state] + 1
            previous[nxt] = (state, edge.gate_id)
            queue.append(nxt)
    if winner is None:
        return None
    gates: List[int] = []
    state = winner
    while state in previous:
        state, gate_id = previous[state]
        gates.append(gate_id)
    return len(gates) != len(set(gates))


def _topology(graph: AspDungeonGraph) -> dict:
    parent = _parent_map(graph)
    children: Dict[str, list] = defaultdict(list)
    for child, par in parent.items():
        if child != par:
            children[par].append(child)

    def depth(node: str) -> int:
        kids = children.get(node, [])
        if not kids:
            return 1
        return 1 + max(depth(kid) for kid in kids)

    child_counts = [len(kids) for kids in children.values()]
    return {
        "spine": _spine_length(parent),
        "tree_depth": depth(graph.start_name),
        "leaves": sum(1 for node in graph.nodes if node != graph.start_name and not children.get(node)),
        "branch_nodes": _branch_count(parent),
        "max_children": max(child_counts) if child_counts else 0,
        "lock_count": sum(1 for kind in graph.kinds.values() if kind == "lock"),
        "chip_count": sum(1 for kind in graph.kinds.values() if kind == "chip"),
        "key_count": sum(1 for kind in graph.kinds.values() if kind == "key"),
    }


def _flood_geometry(level, tile_graph) -> dict:
    model = _build_room_model(level, tile_graph)
    rooms = list(model["rooms_by_id"].values())
    sizes = [len(room.tile_ids) for room in rooms]
    chips = [room.chip_gain for room in rooms]
    collectibles = [
        room.chip_gain
        + room.key_gain_blue
        + room.key_gain_red
        + room.key_gain_green
        + room.key_gain_yellow
        for room in rooms
    ]
    return {
        "walkable_tiles": sum(sizes),
        "flood_rooms": len(rooms),
        "max_flood_room_tiles": max(sizes),
        "max_chips_in_flood_room": max(chips),
        "max_collectibles_in_flood_room": max(collectibles),
        "gate_count": model["gate_count"],
    }


def _realize_one(graph: AspDungeonGraph, rng: random.Random) -> dict:
    metrics = dungeon_metrics(graph)
    record = {
        "packed": False,
        "pack_error": "",
        "room_solved": False,
        "tile_solved": False,
        "room_explored": None,
        "tile_explored": None,
        "room_shortest": None,
        "tile_shortest": None,
        "room_dead_ends": None,
        "tile_dead_ends": None,
        "room_all_can_win": None,
        "tile_all_can_win": None,
        "repeats_gate": None,
        "room_ms": None,
        "tile_ms": None,
        "graph_size": metrics.graph_size,
        "mission_linearity": metrics.mission_linearity,
        "map_linearity": metrics.map_linearity,
        "path_redundancy": metrics.path_redundancy,
        "compression": None,
        "solvers_agree_solved": None,
        "solvers_agree_dead_end_free": None,
        "walkable_tiles": None,
        "flood_rooms": None,
        "max_flood_room_tiles": None,
        "max_chips_in_flood_room": None,
        "max_collectibles_in_flood_room": None,
        "gate_count": None,
    }
    record.update(_topology(graph))
    try:
        layout = realize_asp_graph(graph, rng, attempts=PACK_ATTEMPTS)
    except RuntimeError as exc:
        record["pack_error"] = str(exc)
        return record
    record["packed"] = True
    level = layout.level
    tile_graph = build_tile_graph(level)
    record.update(_flood_geometry(level, tile_graph))
    room = solve_level_bfs_room(level, tile_graph)
    tile = solve_level_bfs_tile(level, tile_graph)
    record.update(
        {
            "room_solved": room.solved,
            "tile_solved": tile.solved,
            "room_explored": room.explored_states,
            "tile_explored": tile.explored_states,
            "room_shortest": room.shortest_path_length,
            "tile_shortest": tile.shortest_path_length,
            "room_dead_ends": room.dead_end_states,
            "tile_dead_ends": tile.dead_end_states,
            "room_all_can_win": room.all_reachable_states_can_win,
            "tile_all_can_win": tile.all_reachable_states_can_win,
            "room_ms": room.elapsed_ms,
            "tile_ms": tile.elapsed_ms,
            "repeats_gate": _shortest_room_path_repeats_gate(level, tile_graph),
            "solvers_agree_solved": room.solved == tile.solved,
            "solvers_agree_dead_end_free": (
                room.all_reachable_states_can_win == tile.all_reachable_states_can_win
            ),
        }
    )
    if room.explored_states:
        record["compression"] = tile.explored_states / room.explored_states
    return record


def _median(values: Sequence[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def _branching_table(rows: Sequence[dict]) -> list:
    bands = []
    for size_name, size_ok in (
        ("at_most_19", lambda size: size <= 19),
        ("at_least_20", lambda size: size >= 20),
    ):
        for degree_name, degree_ok in (
            ("max_children_at_most_4", lambda degree: degree <= 4),
            ("max_children_at_least_5", lambda degree: degree >= 5),
        ):
            group = [
                row
                for row in rows
                if size_ok(float(row["graph_size"])) and degree_ok(float(row["max_children"]))
            ]
            bands.append(
                {
                    "size": size_name,
                    "max_children": degree_name,
                    "graphs": len(group),
                    "packed": sum(1 for row in group if row["packed"]),
                }
            )
    return bands


def _rate(count: int, total: int) -> float | None:
    if total <= 0:
        return None
    return count / total


def _values(rows: Sequence[dict], key: str, predicate) -> list:
    values = []
    for row in rows:
        if not predicate(row):
            continue
        value = row[key]
        if value is None or value == "":
            continue
        values.append(float(value))
    return values


def _summ_values(values: Sequence[float]) -> dict:
    if not values:
        return {"count": 0, "mean": None, "min": None, "max": None}
    return {
        "count": len(values),
        "mean": sum(values) / len(values),
        "min": min(values),
        "max": max(values),
    }


def _realized_summary(generator: str, rows: Sequence[dict], graph_attempts: int, elapsed_s: float) -> dict:
    requested = len(rows)
    packed_rows = [row for row in rows if row["packed"]]
    packed = len(packed_rows)
    room_solved = sum(1 for row in rows if row["room_solved"])
    tile_solved = sum(1 for row in rows if row["tile_solved"])
    room_dead_end_free = sum(1 for row in rows if row["room_all_can_win"])
    tile_dead_end_free = sum(1 for row in rows if row["tile_all_can_win"])
    agree_solved = sum(1 for row in packed_rows if row["solvers_agree_solved"])
    both_solved = [row for row in packed_rows if row["room_solved"] and row["tile_solved"]]
    repeats = sum(1 for row in packed_rows if row["repeats_gate"] is True)
    room_solved_rows = [row for row in packed_rows if row["room_solved"]]
    return {
        "generator": generator,
        "requested_graphs": requested,
        "graph_attempts": graph_attempts,
        "graph_accept_rate": _rate(requested, graph_attempts),
        "packed": packed,
        "pack_rate": _rate(packed, requested),
        "pack_attempts_each": PACK_ATTEMPTS,
        "room_solved": room_solved,
        "room_solved_rate_of_requested": _rate(room_solved, requested),
        "room_solved_rate_of_packed": _rate(room_solved, packed),
        "tile_solved": tile_solved,
        "tile_solved_rate_of_requested": _rate(tile_solved, requested),
        "tile_solved_rate_of_packed": _rate(tile_solved, packed),
        "solvers_agree_on_solved": agree_solved,
        "solver_agreement_rate_of_packed": _rate(agree_solved, packed),
        "room_dead_end_free": room_dead_end_free,
        "room_dead_end_free_rate_of_requested": _rate(room_dead_end_free, requested),
        "tile_dead_end_free": tile_dead_end_free,
        "room_explored": _summ_values(_values(packed_rows, "room_explored", lambda row: row["packed"])),
        "tile_explored": _summ_values(_values(packed_rows, "tile_explored", lambda row: row["packed"])),
        "compression_tile_over_room": _summ_values(
            _values(both_solved, "compression", lambda row: True)
        ),
        "room_shortest_gate_crossings": _summ_values(
            _values(room_solved_rows, "room_shortest", lambda row: row["room_solved"])
        ),
        "tile_shortest_steps": _summ_values(
            _values(both_solved, "tile_shortest", lambda row: row["tile_solved"])
        ),
        "shortest_room_path_repeats_a_gate": repeats,
        "repeat_gate_rate_of_room_solved": _rate(repeats, len(room_solved_rows)),
        "tile_explored_median": _median(_values(packed_rows, "tile_explored", lambda row: row["packed"])),
        "room_explored_median": _median(_values(packed_rows, "room_explored", lambda row: row["packed"])),
        "compression_median": _median(_values(both_solved, "compression", lambda row: True)),
        "room_shortest_median": _median(
            _values(room_solved_rows, "room_shortest", lambda row: row["room_solved"])
        ),
        "tile_shortest_median": _median(
            _values(both_solved, "tile_shortest", lambda row: row["tile_solved"])
        ),
        "room_dead_end_free_rate_of_packed": _rate(room_dead_end_free, packed),
        "tile_dead_end_free_rate_of_packed": _rate(tile_dead_end_free, packed),
        "room_zero_dead_end_states": sum(
            1 for row in packed_rows if row["room_dead_ends"] == 0
        ),
        "tile_zero_dead_end_states": sum(
            1 for row in packed_rows if row["tile_dead_ends"] == 0
        ),
        "chip_count_packed": _summ_values(_values(packed_rows, "chip_count", lambda row: row["packed"])),
        "chip_count_unpacked": _summ_values(_values(rows, "chip_count", lambda row: not row["packed"])),
        "max_children_packed": _summ_values(_values(packed_rows, "max_children", lambda row: row["packed"])),
        "max_children_unpacked": _summ_values(_values(rows, "max_children", lambda row: not row["packed"])),
        "graph_size_packed": _summ_values(_values(packed_rows, "graph_size", lambda row: row["packed"])),
        "graph_size_unpacked": _summ_values(_values(rows, "graph_size", lambda row: not row["packed"])),
        "flood_rooms": _summ_values(_values(packed_rows, "flood_rooms", lambda row: row["packed"])),
        "flood_rooms_median": _median(_values(packed_rows, "flood_rooms", lambda row: row["packed"])),
        "gate_count": _summ_values(_values(packed_rows, "gate_count", lambda row: row["packed"])),
        "gate_count_median": _median(_values(packed_rows, "gate_count", lambda row: row["packed"])),
        "max_chips_in_flood_room": _summ_values(
            _values(packed_rows, "max_chips_in_flood_room", lambda row: row["packed"])
        ),
        "max_chips_in_flood_room_median": _median(
            _values(packed_rows, "max_chips_in_flood_room", lambda row: row["packed"])
        ),
        "max_collectibles_in_flood_room_median": _median(
            _values(packed_rows, "max_collectibles_in_flood_room", lambda row: row["packed"])
        ),
        "walkable_tiles_median": _median(_values(packed_rows, "walkable_tiles", lambda row: row["packed"])),
        "branching_by_size": _branching_table(rows),
        "seconds": elapsed_s,
    }


def _run_controls(n: int, seed: int) -> list:
    summaries = []
    for condition in CONDITIONS:
        for generator, sampler in (
            ("asp", _sample_asp),
            ("procedural", _sample_procedural),
        ):
            print(f"control {generator} {condition['name']} n={n}", flush=True)
            started = time.perf_counter()
            if generator == "asp":
                _graphs, rows = sampler(condition, n, seed, max_tries=n * 40)
            else:
                _graphs, rows = sampler(condition, n, seed + 10000)
            elapsed = time.perf_counter() - started
            tagged = [dict(row, generator=generator, condition=condition["name"]) for row in rows]
            _write_csv(OUT_DIR / f"control_{generator}_{condition['name']}_n{n}.csv", tagged)
            summary = _control_summary(condition, rows, elapsed)
            summary["generator"] = generator
            summaries.append(summary)
            print(
                f"  accepted {summary['accepted']} attempts/graph {summary['attempts_per_accepted']} "
                f"hit {summary['hit_rate']} mission {summary['mission_linearity']['mean']} "
                f"map {summary['map_linearity']['mean']} redundancy {summary['path_redundancy']['mean']}",
                flush=True,
            )
    return summaries


_BOOL_FIELDS = {
    "packed",
    "room_solved",
    "tile_solved",
    "room_all_can_win",
    "tile_all_can_win",
    "repeats_gate",
    "solvers_agree_solved",
    "solvers_agree_dead_end_free",
}
_INT_FIELDS = {
    "room_explored",
    "tile_explored",
    "room_shortest",
    "tile_shortest",
    "room_dead_ends",
    "tile_dead_ends",
    "walkable_tiles",
    "flood_rooms",
    "max_flood_room_tiles",
    "max_chips_in_flood_room",
    "max_collectibles_in_flood_room",
    "gate_count",
    "spine",
    "tree_depth",
    "leaves",
    "branch_nodes",
    "max_children",
    "lock_count",
    "chip_count",
    "key_count",
    "index",
    "graph_attempts",
    "graph_size",
}
_FLOAT_FIELDS = {
    "room_ms",
    "tile_ms",
    "mission_linearity",
    "map_linearity",
    "path_redundancy",
    "compression",
}


def _load_realized_csv(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            row: dict = {}
            for key, value in raw.items():
                if value == "":
                    row[key] = None
                elif key in _BOOL_FIELDS:
                    row[key] = value == "True"
                elif key in _INT_FIELDS:
                    row[key] = int(float(value))
                elif key in _FLOAT_FIELDS:
                    row[key] = float(value)
                else:
                    row[key] = value
            rows.append(row)
    return rows


def _realize_sample(generator: str, condition: dict, n: int, seed: int) -> tuple[list[dict], int, float]:
    print(f"realize {generator} {condition['name']} n={n}", flush=True)
    started = time.perf_counter()
    if generator == "asp":
        graphs, rows = _sample_asp(condition, n, seed, max_tries=n * 40)
    else:
        graphs, rows = _sample_procedural(condition, n, seed + 10000)
    graph_attempts = sum(int(row["attempts"]) for row in rows)
    realized_rows = []
    for index, graph in enumerate(graphs):
        record = _realize_one(graph, random.Random(seed * 1000 + index))
        record["generator"] = generator
        record["condition"] = condition["name"]
        record["index"] = index
        record["graph_attempts"] = rows[index]["attempts"]
        realized_rows.append(record)
        packed = sum(1 for row in realized_rows if row["packed"])
        print(
            f"  {condition['name']} {generator} {index + 1}/{n} "
            f"packed {packed} tile_ms {record['tile_ms']}",
            flush=True,
        )
    elapsed = time.perf_counter() - started
    return realized_rows, graph_attempts, elapsed


def _run_solver_conditions(n: int, seed: int, baseline_dir: Path | None) -> list:
    summaries = []
    for condition in CONDITIONS:
        for generator in ("asp", "procedural"):
            reused = False
            if condition["name"] == "baseline" and baseline_dir is not None:
                source = baseline_dir / f"realized_{generator}_n{n}.csv"
                realized_rows = _load_realized_csv(source)
                for row in realized_rows:
                    row["condition"] = "baseline"
                    row["generator"] = generator
                graph_attempts = sum(int(row["graph_attempts"]) for row in realized_rows)
                elapsed = 0.0
                reused = True
                print(f"reuse baseline {generator} from {source}", flush=True)
            else:
                realized_rows, graph_attempts, elapsed = _realize_sample(
                    generator, condition, n, seed
                )
            _write_csv(
                OUT_DIR / f"solver_{generator}_{condition['name']}_n{n}.csv",
                realized_rows,
            )
            summary = _realized_summary(generator, realized_rows, graph_attempts, elapsed)
            summary["condition"] = condition["name"]
            summary["reused_baseline"] = reused
            summary["explanation"] = {
                "chip_count_median": _median(
                    _values(realized_rows, "chip_count", lambda row: row["packed"])
                ),
                "gate_count_median": summary["gate_count_median"],
                "flood_rooms_median": summary["flood_rooms_median"],
                "max_collectibles_in_flood_room_median": summary[
                    "max_collectibles_in_flood_room_median"
                ],
                "max_children_median": _median(
                    _values(realized_rows, "max_children", lambda row: row["packed"])
                ),
                "walkable_tiles_median": summary["walkable_tiles_median"],
                "mission_linearity_median": _median(
                    _values(realized_rows, "mission_linearity", lambda row: row["packed"])
                ),
                "path_redundancy_median": _median(
                    _values(realized_rows, "path_redundancy", lambda row: row["packed"])
                ),
            }
            summaries.append(summary)
            (OUT_DIR / "summary.json").write_text(
                json.dumps({"solver_conditions": summaries}, indent=2),
                encoding="utf-8",
            )
            print(
                f"  {condition['name']} {generator} pack {summary['pack_rate']} "
                f"room-solved {summary['room_solved_rate_of_packed']} "
                f"room-median {summary['room_explored_median']} "
                f"tile-median {summary['tile_explored_median']} "
                f"room-length {summary['room_shortest_median']}",
                flush=True,
            )
    return summaries


def _run_realized(n: int, seed: int) -> list:
    summaries = []
    baseline = CONDITIONS[0]
    for generator in ("asp", "procedural"):
        print(f"realize {generator} n={n}", flush=True)
        started = time.perf_counter()
        if generator == "asp":
            graphs, rows = _sample_asp(baseline, n, seed, max_tries=n * 40)
            graph_attempts = sum(int(row["attempts"]) for row in rows)
        else:
            graphs, rows = _sample_procedural(baseline, n, seed + 10000)
            graph_attempts = sum(int(row["attempts"]) for row in rows)
        realized_rows = []
        for index, graph in enumerate(graphs):
            record = _realize_one(graph, random.Random(seed * 1000 + index))
            record["generator"] = generator
            record["index"] = index
            record["graph_attempts"] = rows[index]["attempts"]
            realized_rows.append(record)
            if (index + 1) % 10 == 0:
                packed = sum(1 for row in realized_rows if row["packed"])
                solved = sum(1 for row in realized_rows if row["room_solved"])
                print(f"  {index + 1}/{n} packed {packed} room-solved {solved}", flush=True)
        elapsed = time.perf_counter() - started
        _write_csv(OUT_DIR / f"realized_{generator}_n{n}.csv", realized_rows)
        summary = _realized_summary(generator, realized_rows, graph_attempts, elapsed)
        summaries.append(summary)
        print(
            f"  accept {summary['graph_accept_rate']} pack {summary['pack_rate']} "
            f"room {summary['room_solved_rate_of_requested']} "
            f"agree {summary['solver_agreement_rate_of_packed']}",
            flush=True,
        )
    return summaries


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--controls-n", type=int, default=200)
    parser.add_argument("--realized-n", type=int, default=100)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--skip-controls", action="store_true")
    parser.add_argument("--skip-realized", action="store_true")
    parser.add_argument("--solver-conditions", action="store_true")
    parser.add_argument("--baseline-dir", type=str, default="")
    parser.add_argument("--out-dir", type=str, default="")
    args = parser.parse_args()
    global OUT_DIR
    if args.out_dir:
        OUT_DIR = Path(args.out_dir)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "controls_n": args.controls_n,
        "realized_n": args.realized_n,
        "seed": args.seed,
        "pack_attempts": PACK_ATTEMPTS,
        "notes": {
            "asp": "Each graph is one fresh Clingo solve, -n 1, --sign-def=rnd, seed then seed+1. use_green follows the seed parity. Not a uniform sample of answer sets.",
            "procedural_seed": args.seed + 10000,
            "short_spine": "Procedural short spine is start-socket-exit, with the other rooms on a side chain. ASP short spine is the same program plus spine_max=5.",
            "long_spine": "Procedural long spine places every empty room on the path to the exit. ASP long spine is spine_min=10.",
            "optional_rooms": "Exactly two empty leaves that are legal dead ends and are not needed_for anything. This is a different design space from the baseline.",
            "realized": "Baseline graphs only. Pack failures stay in the requested-graph denominator. Room search is the generator comparison. Tile search is agreement and state compression. Path lengths stay in gate crossings or tile steps.",
            "solver_conditions": "Each controllability condition is packed with the same 80-attempt packer and solved with both solvers. Baseline rows are the realized_final sample. Other conditions restart at the same seeds under that condition's constraint. Solver rates other than packing are among levels that packed.",
        },
    }
    if args.solver_conditions:
        baseline_dir = Path(args.baseline_dir) if args.baseline_dir else None
        payload["solver_conditions"] = _run_solver_conditions(
            args.realized_n, args.seed, baseline_dir
        )
    else:
        if not args.skip_controls:
            payload["controls"] = _run_controls(args.controls_n, args.seed)
        if not args.skip_realized:
            payload["realized"] = _run_realized(args.realized_n, args.seed)
    out = OUT_DIR / "summary.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"wrote {out}", flush=True)


if __name__ == "__main__":
    main()
