#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
import subprocess
from dataclasses import asdict, replace
from pathlib import Path

from level_toolkit.asp_generator import asp_layout_artifacts, generate_asp_dungeon, graph_room_placements
from level_toolkit.dat_writer import DEFAULT_PASSWORD, export_playable_set
from level_toolkit.expressive_range import plot_mission_graph, render_graphviz_png, write_graphviz_dot
from level_toolkit.level_renderer import render_level_png
from level_toolkit.mappings import TileImageMapping


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate a Chip's Challenge level from an ASP dungeon graph (Smith et al. 2018)."
    )
    parser.add_argument("--seed", type=int, default=None, help="Random seed for Clingo and placement")
    parser.add_argument(
        "--use-green",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Force reusable green key/locks on (or --no-use-green to disable). Default: alternate by seed.",
    )
    parser.add_argument("--output", default="outputs/asp_level", help="Output directory")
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
    parser.add_argument("--set-name", default="ASP", help="DAT/DAC set name written for Tile World")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help="Four-letter DAT password")
    parser.add_argument(
        "--tileworld-sets",
        default="CCUP/Apps/TileWorld/sets",
        help="Also copy DAT+DAC into this Tile World sets folder (empty to skip)",
    )
    args = parser.parse_args()

    seed = args.seed if args.seed is not None else random.SystemRandom().randint(0, 2**31 - 1)
    generation = None
    last_error: Exception | None = None
    for offset in range(40):
        try:
            generation = generate_asp_dungeon(
                seed=seed + offset,
                realize=True,
                use_green=args.use_green,
            )
            seed = seed + offset
            break
        except RuntimeError as exc:
            last_error = exc
    if generation is None or generation.layout is None:
        raise SystemExit(f"ASP generation failed: {last_error}")
    if args.use_green is True and "green_key" not in generation.graph.nodes:
        raise SystemExit("Requested --use-green but the solved graph has no green_key")

    level = replace(
        generation.layout.level,
        metadata={
            **generation.layout.level.metadata,
            "seed": str(seed),
        },
    )
    artifacts = asp_layout_artifacts(generation)
    artifacts["level"] = asdict(level)

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "tile_graph.json").write_text(
        json.dumps({"level": artifacts["level"], "tile_graph": artifacts["tile_graph"]}, indent=2),
        encoding="utf-8",
    )
    (out_dir / "room_graph.json").write_text(json.dumps(artifacts["room_graph"], indent=2), encoding="utf-8")
    (out_dir / "layout_debug.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "room_count": len(generation.layout.rooms),
                "rooms": [asdict(room) for room in generation.layout.rooms],
                "room_edges": {str(k): list(v) for k, v in generation.layout.room_edges.items()},
                "asp_graph": artifacts["asp_graph"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (out_dir / "metrics.json").write_text(json.dumps(generation.metrics, indent=2), encoding="utf-8")
    placements = graph_room_placements(generation.graph, generation.layout.rooms)
    plot_mission_graph(generation.graph, out_dir / "mission_graph.png", placements=placements)
    dot_path = write_graphviz_dot(generation.graph, out_dir / "mission_graph.dot", placements=placements)
    graphviz_png = None
    try:
        graphviz_png = render_graphviz_png(dot_path, out_dir / "mission_graph_graphviz.png")
    except (RuntimeError, OSError, FileNotFoundError, subprocess.CalledProcessError) as exc:
        print(f"Graphviz PNG skipped: {exc}")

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
    green_locks = [n for n in generation.graph.nodes if n.startswith("green_lock")]
    if "green_key" in generation.graph.nodes:
        print(f"Green key/locks: yes ({len(green_locks)} green lock(s))")
    else:
        print("Green key/locks: no")
    print(f"Graph nodes: {generation.metrics['graph_size']}")
    print(f"Mission linearity: {generation.metrics['mission_linearity']:.4f}")
    print(f"Map linearity: {generation.metrics['map_linearity']:.4f}")
    print(f"Path redundancy: {generation.metrics['path_redundancy']:.4f}")
    print(f"Wrote tile graph: {out_dir / 'tile_graph.json'}")
    print(f"Wrote room graph: {out_dir / 'room_graph.json'}")
    print(f"Wrote mission graph: {out_dir / 'mission_graph.png'}")
    print(f"Wrote Graphviz DOT: {dot_path}")
    if graphviz_png is not None:
        print(f"Wrote Graphviz SVG: {graphviz_png.with_suffix('.svg')}")
        print(f"Wrote Graphviz PNG: {graphviz_png}")
    print(f"Wrote metrics: {out_dir / 'metrics.json'}")
    print(f"Wrote render: {png_path}")
    print(f"Wrote DAT: {dat_path}")
    print(f"Wrote DAC: {dac_path}")
    print(f"Tile World password: {args.password}")
    if sets_dir is not None:
        print(f"Copied set into: {sets_dir}")
        print("In Tile World, open the ASP set (MS rules).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
