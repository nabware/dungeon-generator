#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from level_toolkit.dat_parser import DatParseError, parse_dat_level
from level_toolkit.dat_writer import DEFAULT_PASSWORD, export_playable_set
from level_toolkit.mappings import LevelDataMapping
from level_toolkit.models import ParsedLevel
from level_toolkit.solver import load_tile_graph_artifact


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export a parsed or generated level to a Tile World DAT set."
    )
    parser.add_argument(
        "--artifacts-dir",
        default=None,
        help="Directory containing tile_graph.json from generate_random_level.py",
    )
    parser.add_argument("--set-id", default=None, help="Official set id, e.g. CCLP1")
    parser.add_argument("--level-number", type=int, default=None, help="Official level number")
    parser.add_argument(
        "--ccup-root", default="CCUP", help="Path to CCUP folder containing level_data_mapping.json"
    )
    parser.add_argument("--output", default="outputs/playable", help="Output directory")
    parser.add_argument("--set-name", default="RANDOM", help="DAT/DAC filename stem")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help="DAT password")
    parser.add_argument(
        "--tileworld-sets",
        default="CCUP/Apps/TileWorld/sets",
        help="Also copy DAT+DAC into this Tile World sets folder (empty to skip)",
    )
    args = parser.parse_args()

    if args.artifacts_dir:
        level, _tile_graph = load_tile_graph_artifact(Path(args.artifacts_dir) / "tile_graph.json")
        layer_mode = "semantic"
    elif args.set_id and args.level_number is not None:
        level = _load_official_level(Path(args.ccup_root), args.set_id, args.level_number)
        layer_mode = "file"
    else:
        raise SystemExit("provide --artifacts-dir or both --set-id and --level-number")

    sets_dir = Path(args.tileworld_sets) if args.tileworld_sets else None
    dat_path, dac_path = export_playable_set(
        Path(args.output),
        [level],
        set_name=args.set_name,
        password=args.password,
        tileworld_sets_dir=sets_dir,
        layer_mode=layer_mode,
    )
    print(f"Level: {level.title} ({level.set_id}:{level.level_number})")
    print(f"Wrote DAT: {dat_path}")
    print(f"Wrote DAC: {dac_path}")
    print(f"Tile World password: {args.password}")
    if sets_dir is not None:
        print(f"Copied set into: {sets_dir}")
    return 0


def _load_official_level(ccup_root: Path, set_id: str, level_number: int) -> ParsedLevel:
    mapping = LevelDataMapping(ccup_root / "level_data_mapping.json")
    location = mapping.get(set_id, level_number)
    if not location:
        raise SystemExit(f"no level mapping for {set_id}:{level_number}")
    resolved = mapping.resolve_data_file(ccup_root, location)
    if not resolved or resolved.suffix.lower() != ".dat":
        raise SystemExit(f"DAT file not found for {set_id}:{level_number}")
    try:
        return parse_dat_level(
            dat_file=resolved,
            level_index=location.level_index,
            set_id=location.set_id,
            level_number=location.level_number,
        )
    except DatParseError as exc:
        raise SystemExit(f"failed to parse {resolved}: {exc}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
