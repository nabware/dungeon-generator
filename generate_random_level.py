#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict
from pathlib import Path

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
    args = parser.parse_args()

    seed = args.seed if args.seed is not None else random.SystemRandom().randint(0, 2**31 - 1)
    layout = generate_random_room_layout(seed=seed, min_rooms=args.min_rooms, max_rooms=args.max_rooms)
    artifacts = layout_to_artifacts(layout)
    artifacts["level"]["metadata"]["seed"] = str(seed)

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
        level=layout.level,
        tile_mapping=tile_mapping,
        docs_sprite_root=Path(args.docs_sprite_root),
        output_path=png_path,
    )

    print(f"Seed: {seed}")
    print(f"Rooms: {len(layout.rooms)}")
    print(f"Wrote tile graph: {tile_graph_path}")
    print(f"Wrote room graph: {room_graph_path}")
    print(f"Wrote layout debug: {debug_layout_path}")
    print(f"Wrote render: {png_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
