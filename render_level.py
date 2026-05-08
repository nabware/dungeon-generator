#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from level_toolkit.dat_parser import DatParseError, parse_dat_level
from level_toolkit.graph_builder import build_room_graph, build_tile_graph
from level_toolkit.level_renderer import render_level_png
from level_toolkit.mappings import LevelDataMapping, TileImageMapping
from level_toolkit.solver import build_room_solver_graph


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse and render Chip's Challenge levels.")
    parser.add_argument("--set-id", required=True, help="Level set id, e.g. CCLP1")
    parser.add_argument("--level-number", required=True, type=int, help="Level number within set")
    parser.add_argument(
        "--ccup-root", default="CCUP", help="Path to CCUP folder containing level_data_mapping.json"
    )
    parser.add_argument(
        "--tile-mapping",
        default="chips_challenge_docs/dat_tile_image_mapping.json",
        help="Path to tile mapping json",
    )
    parser.add_argument(
        "--docs-sprite-root",
        default="chips_challenge_docs/DAT - The Chip's Challenge Wiki - The Chip's Challenge Database that anyone can edit!_files",
        help="Folder where tile image files live",
    )
    parser.add_argument("--output", default="outputs", help="Output directory for artifacts")
    args = parser.parse_args()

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
    room_graph = build_room_graph(tile_graph)

    out_dir = Path(args.output) / f"{location.set_id}_{location.level_number}"
    out_dir.mkdir(parents=True, exist_ok=True)

    graph_json = {
        "level": asdict(parsed),
        "tile_graph": {
            "width": tile_graph.width,
            "height": tile_graph.height,
            "nodes": [asdict(node) for node in tile_graph.nodes],
        },
        "room_graph": {
            "rooms": [asdict(room) for room in room_graph.rooms],
            "room_edges": room_graph.room_edges,
        },
    }
    graph_output = out_dir / "tile_graph.json"
    graph_output.write_text(json.dumps(graph_json, indent=2), encoding="utf-8")
    room_solver_graph_output = out_dir / "room_graph.json"
    room_solver_graph_output.write_text(
        json.dumps(build_room_solver_graph(parsed, tile_graph), indent=2), encoding="utf-8"
    )

    tile_mapping = TileImageMapping(Path(args.tile_mapping))
    png_path = out_dir / "render.png"
    render_level_png(
        level=parsed,
        tile_mapping=tile_mapping,
        docs_sprite_root=Path(args.docs_sprite_root),
        output_path=png_path,
    )

    print(f"Wrote tile graph: {graph_output}")
    print(f"Wrote room graph: {room_solver_graph_output}")
    print(f"Wrote render: {png_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
