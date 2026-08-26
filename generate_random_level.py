#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, replace
from pathlib import Path

from level_toolkit.dat_writer import DEFAULT_PASSWORD, export_playable_set
from level_toolkit.level_renderer import render_level_png
from level_toolkit.mappings import TileImageMapping
from level_toolkit.random_level_generator import generate_random_room_layout, layout_to_artifacts


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a random Chip's Challenge style room layout.")
    parser.add_argument("--seed", type=int, default=None, help="Random seed for reproducibility")
    parser.add_argument("--min-rooms", type=int, default=16, help="Minimum total room count (including exit room)")
    parser.add_argument("--max-rooms", type=int, default=40, help="Maximum total room count (including exit room)")
    parser.add_argument("--output", default="outputs/random_level", help="Output directory")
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
    parser.add_argument(
        "--set-name",
        default="RANDOM",
        help="DAT/DAC set name written for Tile World",
    )
    parser.add_argument(
        "--password",
        default=DEFAULT_PASSWORD,
        help="Four-letter level password used in the DAT (default PASS)",
    )
    parser.add_argument(
        "--tileworld-sets",
        default="CCUP/Apps/TileWorld/sets",
        help="Also copy DAT+DAC into this Tile World sets folder (empty to skip)",
    )
    args = parser.parse_args()

    seed = args.seed if args.seed is not None else random.SystemRandom().randint(0, 2**31 - 1)
    layout = generate_random_room_layout(seed=seed, min_rooms=args.min_rooms, max_rooms=args.max_rooms)
    level = replace(layout.level, metadata={**layout.level.metadata, "seed": str(seed)})
    artifacts = layout_to_artifacts(layout)
    artifacts["level"] = asdict(level)

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    tile_graph_path = out_dir / "tile_graph.json"
    room_graph_path = out_dir / "room_graph.json"
    debug_layout_path = out_dir / "layout_debug.json"
    tile_graph_path.write_text(
        json.dumps({"level": artifacts["level"], "tile_graph": artifacts["tile_graph"]}, indent=2),
        encoding="utf-8",
    )
    room_graph_path.write_text(json.dumps(artifacts["room_graph"], indent=2), encoding="utf-8")
    debug_layout_path.write_text(
        json.dumps(
            {
                "seed": seed,
                "room_count": len(layout.rooms),
                "rooms": [asdict(room) for room in layout.rooms],
                "room_edges": {str(k): list(v) for k, v in layout.room_edges.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    tile_mapping = TileImageMapping(Path(args.tile_mapping))
    png_path = out_dir / "render.png"
    render_level_png(
        level=level,
        tile_mapping=tile_mapping,
        docs_sprite_root=Path(args.docs_sprite_root),
        output_path=png_path,
    )

    sets_dir = Path(args.tileworld_sets) if args.tileworld_sets else None
    dat_path, dac_path = export_playable_set(
        out_dir,
        [level],
        set_name=args.set_name,
        password=args.password,
        tileworld_sets_dir=sets_dir,
    )

    print(f"Seed: {seed}")
    print(f"Rooms: {len(layout.rooms)}")
    print(f"Wrote tile graph: {tile_graph_path}")
    print(f"Wrote room graph: {room_graph_path}")
    print(f"Wrote layout debug: {debug_layout_path}")
    print(f"Wrote render: {png_path}")
    print(f"Wrote DAT: {dat_path}")
    print(f"Wrote DAC: {dac_path}")
    print(f"Tile World password: {args.password}")
    if sets_dir is not None:
        print(f"Copied set into: {sets_dir}")
        print("In Tile World, open the RANDOM set (MS rules).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
