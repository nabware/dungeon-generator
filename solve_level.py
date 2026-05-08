#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from level_toolkit.dat_parser import DatParseError, parse_dat_level
from level_toolkit.graph_builder import build_tile_graph
from level_toolkit.mappings import LevelDataMapping
from level_toolkit.solver import (
    build_room_solver_graph,
    load_room_graph_artifact,
    load_tile_graph_artifact,
    solve_level_bfs_room,
    solve_level_bfs_room_from_model,
    solve_level_bfs_tile,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Solve Chip's Challenge levels with BFS.")
    parser.add_argument("--set-id", required=True, help="Level set id, e.g. CHIPS or CCLP1")
    parser.add_argument("--level-number", required=True, type=int, help="Level number")
    parser.add_argument(
        "--ccup-root", default="CCUP", help="Path to CCUP folder containing level_data_mapping.json"
    )
    parser.add_argument(
        "--solver",
        choices=["room", "tile"],
        default="room",
        help="Choose room-based or tile-based solver",
    )
    parser.add_argument("--output", default="outputs", help="Output directory for stats JSON")
    parser.add_argument(
        "--artifacts-dir",
        default=None,
        help="Load tile_graph.json + room_graph.json from this directory and solve from artifacts.",
    )
    args = parser.parse_args()

    if args.artifacts_dir:
        in_dir = Path(args.artifacts_dir)
        tile_artifact_path = in_dir / "tile_graph.json"
        room_artifact_path = in_dir / "room_graph.json"
        if not tile_artifact_path.exists():
            raise SystemExit(f"missing tile artifact: {tile_artifact_path}")
        if not room_artifact_path.exists():
            raise SystemExit(f"missing room artifact: {room_artifact_path}")

        parsed, tile_graph = load_tile_graph_artifact(tile_artifact_path)
        room_model = load_room_graph_artifact(room_artifact_path)

        if args.solver == "tile":
            stats = solve_level_bfs_tile(parsed, tile_graph)
        else:
            stats = solve_level_bfs_room_from_model(parsed, room_model)

        out_dir = in_dir
        stats_path = out_dir / "solve_stats.json"
        stats_path.write_text(json.dumps(asdict(stats), indent=2), encoding="utf-8")

        print(f"Level: {parsed.title} ({parsed.set_id}:{parsed.level_number})")
        print(f"Solver: {stats.solver_kind}")
        print(f"Solved: {stats.solved}")
        print(f"Total state space (upper bound): {stats.total_state_space_upper_bound}")
        print(f"Reachable paths: {stats.reachable_paths}")
        print(f"Winnable paths: {stats.winnable_paths}")
        print(f"All reachable states can still win: {stats.all_reachable_states_can_win}")
        print(f"Shortest path length: {stats.shortest_path_length}")
        print(f"Explored states: {stats.explored_states}")
        print(f"Expanded states: {stats.expanded_states}")
        print(f"Transitions checked: {stats.transitions}")
        print(f"Max frontier: {stats.max_frontier}")
        print(f"Winning states: {stats.winning_state_count}")
        print(f"Dead-end states: {stats.dead_end_states}")
        print(f"Elapsed: {stats.elapsed_ms:.3f} ms")
        print(f"Wrote stats: {stats_path}")
        return 0

    ccup_root = Path(args.ccup_root)
    mapping = LevelDataMapping(ccup_root / "level_data_mapping.json")
    location = mapping.get(args.set_id, args.level_number)
    if not location:
        raise SystemExit(f"no level mapping for {args.set_id}:{args.level_number}")

    resolved = mapping.resolve_data_file(ccup_root, location)
    if not resolved:
        raise SystemExit(
            f"mapped file not found for {args.set_id}:{args.level_number} "
            f"(expected {location.dat_path} or .dac/.ccx alternatives)"
        )
    if resolved.suffix.lower() != ".dat":
        raise SystemExit(
            f"resolved level source is {resolved.name}; DAT parsing requires a .dat file with binary level data"
        )

    try:
        parsed = parse_dat_level(
            dat_file=resolved,
            level_index=location.level_index,
            set_id=location.set_id,
            level_number=location.level_number,
        )
    except DatParseError as exc:
        raise SystemExit(f"failed to parse {resolved}: {exc}") from exc

    tile_graph = build_tile_graph(parsed)
    if args.solver == "tile":
        stats = solve_level_bfs_tile(parsed, tile_graph)
    else:
        stats = solve_level_bfs_room(parsed, tile_graph)

    out_dir = Path(args.output) / f"{location.set_id}_{location.level_number}"
    out_dir.mkdir(parents=True, exist_ok=True)
    stats_path = out_dir / "solve_stats.json"
    stats_path.write_text(json.dumps(asdict(stats), indent=2), encoding="utf-8")
    room_solver_graph_path = out_dir / "room_graph.json"
    room_solver_graph_path.write_text(
        json.dumps(build_room_solver_graph(parsed, tile_graph), indent=2), encoding="utf-8"
    )

    print(f"Level: {parsed.title} ({location.set_id}:{location.level_number})")
    print(f"Solver: {stats.solver_kind}")
    print(f"Solved: {stats.solved}")
    print(f"Total state space (upper bound): {stats.total_state_space_upper_bound}")
    print(f"Reachable paths: {stats.reachable_paths}")
    print(f"Winnable paths: {stats.winnable_paths}")
    print(f"All reachable states can still win: {stats.all_reachable_states_can_win}")
    print(f"Shortest path length: {stats.shortest_path_length}")
    print(f"Explored states: {stats.explored_states}")
    print(f"Expanded states: {stats.expanded_states}")
    print(f"Transitions checked: {stats.transitions}")
    print(f"Max frontier: {stats.max_frontier}")
    print(f"Winning states: {stats.winning_state_count}")
    print(f"Dead-end states: {stats.dead_end_states}")
    print(f"Elapsed: {stats.elapsed_ms:.3f} ms")
    print(f"Wrote stats: {stats_path}")
    print(f"Wrote room graph: {room_solver_graph_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
