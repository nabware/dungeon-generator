from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional


@dataclass(frozen=True)
class LevelLocation:
    set_id: str
    level_number: int
    level_index: int
    dat_path: str


class LevelDataMapping:
    def __init__(self, mapping_file: Path):
        self.mapping_file = mapping_file
        self._raw = json.loads(mapping_file.read_text(encoding="utf-8"))
        self._lookup = self._raw.get("by_lookup", {})

    def get(self, set_id: str, level_number: int) -> Optional[LevelLocation]:
        key = f"{set_id}:{level_number}"
        data = self._lookup.get(key)
        if not data:
            return None
        return LevelLocation(
            set_id=data["set_id"],
            level_number=data["level_number"],
            level_index=data["level_index"],
            dat_path=data["dat_path"],
        )

    def resolve_data_file(self, ccup_root: Path, location: LevelLocation) -> Optional[Path]:
        preferred = ccup_root / location.dat_path
        if preferred.exists():
            return preferred

        if preferred.suffix.lower() == ".dat":
            alternatives = [preferred.with_suffix(".dac"), preferred.with_suffix(".ccx")]
            for candidate in alternatives:
                if candidate.exists():
                    return candidate
        return None


class TileImageMapping:
    def __init__(self, mapping_file: Path):
        self.mapping_file = mapping_file
        self._raw = json.loads(mapping_file.read_text(encoding="utf-8"))
        self.sprite_dir = Path(self._raw.get("sprite_dir", ""))
        self.tiles: Dict[str, Dict[str, object]] = self._raw.get("tiles", {})

    @staticmethod
    def tile_id_to_key(tile_id: int) -> str:
        return f"0x{tile_id:02X}"

    def image_path_for_tile(self, tile_id: int, docs_root: Path) -> Optional[Path]:
        key = self.tile_id_to_key(tile_id)
        tile_data = self.tiles.get(key)
        if not tile_data or not tile_data.get("exists"):
            return None

        image_path = tile_data.get("image_path")
        if isinstance(image_path, str):
            candidate = Path(image_path)
            if candidate.exists():
                return candidate

        image_file = tile_data.get("image_file")
        if isinstance(image_file, str):
            local_candidate = docs_root / image_file
            if local_candidate.exists():
                return local_candidate
        return None
