"""Why packing and tile-state size differ between the two realized samples.

Replays the same 100 baseline graphs and the same placement seeds as
run_followup_experiments.py. Tile-search sizes are read from the saved CSV
so this pass does not search the tile graph again.
"""

from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from level_toolkit import asp_generator
from level_toolkit.asp_generator import realize_asp_graph
from level_toolkit.graph_builder import build_tile_graph
from level_toolkit.solver import _build_room_model
import run_followup_experiments
from run_followup_experiments import (
    CONDITIONS,
    PACK_ATTEMPTS,
    _branch_count,
    _parent_map,
    _sample_asp,
    _sample_procedural,
    _spine_length,
)

# The saved sample was solved by the Clingo 5.4 executable. The Python module
# now imports and returns a different model for the same seed, so replay the CLI.
_CLI = asp_generator._find_clingo_executable()


def _solve_with_cli(**kwargs):
    extra = kwargs.pop("extra", None)
    return asp_generator._solve_one_model_cli(_CLI, extra=extra, **kwargs)


run_followup_experiments._solve_one_model = _solve_with_cli

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs" / "followup_experiments"
N = 100
SEED = 1


def _children(parent):
    children = defaultdict(list)
    for child, par in parent.items():
        if child != par:
            children[par].append(child)
    return children


def _tree_depth(parent) -> int:
    children = _children(parent)

    def depth(node: str) -> int:
        kids = children.get(node, [])
        if not kids:
            return 1
        return 1 + max(depth(kid) for kid in kids)

    return depth("start")


def _graph_features(graph) -> dict:
    parent = _parent_map(graph)
    children = _children(parent)
    leaves = sum(1 for node in graph.nodes if node != "start" and not children.get(node))
    lock_count = sum(1 for kind in graph.kinds.values() if kind == "lock")
    chip_count = sum(1 for kind in graph.kinds.values() if kind == "chip")
    key_count = sum(1 for kind in graph.kinds.values() if kind == "key")
    interior_pickups = 0
    for node, kind in graph.kinds.items():
        if kind in {"chip", "key"} and children.get(node):
            interior_pickups += 1
    degrees = [len(children.get(node, [])) for node in graph.nodes if children.get(node)]
    return {
        "graph_size": len(graph.nodes),
        "spine": _spine_length(parent),
        "tree_depth": _tree_depth(parent),
        "leaves": leaves,
        "branch_nodes": _branch_count(parent),
        "max_children": max(degrees) if degrees else 0,
        "lock_count": lock_count,
        "chip_count": chip_count,
        "key_count": key_count,
        "interior_pickups": interior_pickups,
    }


def _geometry(layout) -> dict:
    level = layout.level
    tile_graph = build_tile_graph(level)
    model = _build_room_model(level, tile_graph)
    rooms = model["rooms_by_id"]
    sizes = [len(room.tile_ids) for room in rooms.values()]
    chips_per_room = [room.chip_gain for room in rooms.values()]
    keys_per_room = [
        room.key_gain_blue + room.key_gain_red + room.key_gain_green + room.key_gain_yellow
        for room in rooms.values()
    ]
    rect_areas = [room.width * room.height for room in layout.rooms]
    xs = [room.x for room in layout.rooms]
    ys = [room.y for room in layout.rooms]
    xe = [room.x + room.width for room in layout.rooms]
    ye = [room.y + room.height for room in layout.rooms]
    span_x = max(xe) - min(xs)
    span_y = max(ye) - min(ys)
    return {
        "walkable_tiles": sum(sizes),
        "flood_rooms": len(rooms),
        "max_flood_room_tiles": max(sizes),
        "max_chips_in_flood_room": max(chips_per_room),
        "max_keys_in_flood_room": max(keys_per_room),
        "collectibles_in_largest_room": max(
            chips + keys for chips, keys in zip(chips_per_room, keys_per_room)
        ),
        "gate_count": model["gate_count"],
        "rectangle_tiles": sum(rect_areas),
        "span_x": span_x,
        "span_y": span_y,
        "span_max": max(span_x, span_y),
    }


def _spearman(xs, ys) -> float | None:
    n = len(xs)
    if n < 3:
        return None

    def ranks(values):
        order = sorted(range(n), key=lambda i: values[i])
        out = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and values[order[j + 1]] == values[order[i]]:
                j += 1
            average = (i + j) / 2 + 1
            for k in range(i, j + 1):
                out[order[k]] = average
            i = j + 1
        return out

    rx, ry = ranks(xs), ranks(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = sum((a - mx) ** 2 for a in rx) ** 0.5
    dy = sum((b - my) ** 2 for b in ry) ** 0.5
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


def _mean(rows, key, pred) -> dict:
    values = [float(row[key]) for row in rows if pred(row) and row.get(key) not in (None, "")]
    if not values:
        return {"count": 0, "mean": None, "min": None, "max": None}
    return {
        "count": len(values),
        "mean": sum(values) / len(values),
        "min": min(values),
        "max": max(values),
    }


def _load_saved(generator: str) -> list[dict]:
    path = OUT / f"realized_{generator}_n{N}.csv"
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _replay(generator: str) -> list[dict]:
    baseline = CONDITIONS[0]
    if generator == "asp":
        graphs, _rows = _sample_asp(baseline, N, SEED, max_tries=N * 40)
    else:
        graphs, _rows = _sample_procedural(baseline, N, SEED + 10000)
    saved = _load_saved(generator)
    if len(saved) != len(graphs):
        raise RuntimeError(f"{generator} replay length {len(graphs)} != saved {len(saved)}")
    records = []
    for index, graph in enumerate(graphs):
        features = _graph_features(graph)
        features["mission_linearity"] = float(saved[index]["mission_linearity"])
        features["map_linearity"] = float(saved[index]["map_linearity"])
        if int(float(saved[index]["graph_size"])) != features["graph_size"]:
            raise RuntimeError(f"{generator} index {index} is not the saved graph")
        packed = saved[index]["packed"] == "True"
        features["packed"] = packed
        features["tile_explored"] = (
            float(saved[index]["tile_explored"]) if saved[index]["tile_explored"] else None
        )
        features["room_explored"] = (
            float(saved[index]["room_explored"]) if saved[index]["room_explored"] else None
        )
        if packed:
            layout = realize_asp_graph(graph, random.Random(SEED * 1000 + index), attempts=PACK_ATTEMPTS)
            features.update(_geometry(layout))
        records.append(features)
        if (index + 1) % 25 == 0:
            print(f"{generator} {index + 1}/{N}", flush=True)
    return records


def _pack_report(rows: list[dict]) -> dict:
    keys = [
        "graph_size",
        "mission_linearity",
        "map_linearity",
        "spine",
        "tree_depth",
        "leaves",
        "branch_nodes",
        "max_children",
        "lock_count",
        "chip_count",
        "key_count",
        "interior_pickups",
    ]
    report = {}
    packed = [row for row in rows if row["packed"]]
    failed = [row for row in rows if not row["packed"]]
    for key in keys:
        if not rows or key not in rows[0] or rows[0][key] is None and all(row.get(key) is None for row in rows):
            continue
        report[key] = {
            "packed": _mean(rows, key, lambda row: row["packed"]),
            "unpacked": _mean(rows, key, lambda row: not row["packed"]),
            "spearman_with_packed": _spearman(
                [float(row[key]) for row in rows],
                [1.0 if row["packed"] else 0.0 for row in rows],
            ),
        }
    # Pack rate by graph size.
    by_size = defaultdict(lambda: [0, 0])
    for row in rows:
        bucket = by_size[int(row["graph_size"])]
        bucket[0] += 1
        bucket[1] += int(row["packed"])
    report["pack_rate_by_size"] = {
        str(size): {"graphs": counts[0], "packed": counts[1]}
        for size, counts in sorted(by_size.items())
    }
    report["counts"] = {"packed": len(packed), "unpacked": len(failed)}
    return report


def _tile_report(rows: list[dict]) -> dict:
    packed = [row for row in rows if row["packed"]]
    keys = [
        "graph_size",
        "mission_linearity",
        "map_linearity",
        "spine",
        "tree_depth",
        "leaves",
        "branch_nodes",
        "lock_count",
        "chip_count",
        "interior_pickups",
        "walkable_tiles",
        "flood_rooms",
        "max_flood_room_tiles",
        "max_chips_in_flood_room",
        "collectibles_in_largest_room",
        "gate_count",
        "rectangle_tiles",
        "span_max",
        "room_explored",
        "tile_explored",
    ]
    report = {"packed_geometry": {key: _mean(packed, key, lambda row: True) for key in keys}}
    explored = [row["tile_explored"] for row in packed]
    report["spearman_with_tile_explored"] = {
        key: _spearman([float(row[key]) for row in packed], explored)
        for key in keys
        if key != "tile_explored"
    }
    return report


def _coerce(rows: list[dict]) -> list[dict]:
    numeric = {
        "graph_size",
        "mission_linearity",
        "map_linearity",
        "path_redundancy",
        "spine",
        "tree_depth",
        "leaves",
        "branch_nodes",
        "max_children",
        "lock_count",
        "chip_count",
        "key_count",
        "interior_pickups",
        "walkable_tiles",
        "flood_rooms",
        "max_flood_room_tiles",
        "max_chips_in_flood_room",
        "max_keys_in_flood_room",
        "collectibles_in_largest_room",
        "gate_count",
        "rectangle_tiles",
        "span_x",
        "span_y",
        "span_max",
        "tile_explored",
        "room_explored",
    }
    coerced = []
    for row in rows:
        item = dict(row)
        item["packed"] = str(row.get("packed")).lower() == "true" or row.get("packed") is True
        for key in numeric:
            if key not in item or item[key] in ("", None):
                item[key] = None
                continue
            item[key] = float(item[key])
        coerced.append(item)
    return coerced


def _fresh_procedural() -> list[dict]:
    """A new 100-graph draw. The saved draw cannot be rebuilt: pickup order used set iteration."""
    from run_followup_experiments import _realize_one

    graphs, metric_rows = _sample_procedural(CONDITIONS[0], N, SEED + 10000)
    records = []
    for index, graph in enumerate(graphs):
        features = _graph_features(graph)
        features["mission_linearity"] = metric_rows[index]["mission_linearity"]
        features["map_linearity"] = metric_rows[index]["map_linearity"]
        features["path_redundancy"] = metric_rows[index]["path_redundancy"]
        realized = _realize_one(graph, random.Random(SEED * 1000 + index))
        features["packed"] = bool(realized["packed"])
        features["tile_explored"] = realized["tile_explored"]
        features["room_explored"] = realized["room_explored"]
        if features["packed"]:
            layout = realize_asp_graph(
                graph, random.Random(SEED * 1000 + index), attempts=PACK_ATTEMPTS
            )
            features.update(_geometry(layout))
        records.append(features)
        if (index + 1) % 10 == 0:
            packed = sum(1 for row in records if row["packed"])
            print(f"fresh procedural {index + 1}/{N} packed {packed}", flush=True)
    return records


def _write_rows(path: Path, rows: list[dict]) -> None:
    fieldnames = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, restval="")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    saved = {
        generator: _coerce(_load_saved(generator)) for generator in ("asp", "procedural")
    }
    asp_features = _coerce(
        list(csv.DictReader((OUT / "realized_features_asp_n100.csv").open(encoding="utf-8")))
    )
    print("fresh procedural sample", flush=True)
    procedural_features = _fresh_procedural()
    _write_rows(OUT / "realized_features_procedural_fresh_n100.csv", procedural_features)
    payload = {
        "saved_sample_packing": {
            generator: _pack_report(rows) for generator, rows in saved.items()
        },
        "asp_replay": {
            "packing": _pack_report(asp_features),
            "tile": _tile_report(asp_features),
        },
        "procedural_fresh_draw": {
            "note": "Same builder and packer, new draw. Pickup ordering is now sorted, so this is not the saved 100.",
            "packing": _pack_report(procedural_features),
            "tile": _tile_report(procedural_features),
        },
    }
    path = OUT / "realized_cause_summary.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"wrote {path}", flush=True)


if __name__ == "__main__":
    main()
