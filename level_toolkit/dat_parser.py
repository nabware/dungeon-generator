from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple

from .models import GRID_SIZE, TILE_COUNT, ParsedLevel


class DatParseError(RuntimeError):
    pass


def _read_u8(raw: bytes, offset: int) -> Tuple[int, int]:
    return raw[offset], offset + 1


def _read_u16(raw: bytes, offset: int) -> Tuple[int, int]:
    value = int.from_bytes(raw[offset : offset + 2], "little")
    return value, offset + 2


def _decode_layer(raw: bytes) -> List[int]:
    out: List[int] = []
    i = 0
    while i < len(raw) and len(out) < TILE_COUNT:
        value = raw[i]
        i += 1
        if value == 0xFF and i + 1 < len(raw):
            count = raw[i]
            tile_value = raw[i + 1]
            i += 2
            out.extend([tile_value] * count)
        else:
            out.append(value)
    if len(out) != TILE_COUNT:
        raise DatParseError(f"decoded layer has {len(out)} tiles, expected {TILE_COUNT}")
    return out


def _decode_optional_fields(raw: bytes) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    i = 0
    while i + 2 <= len(raw):
        field_type = raw[i]
        field_len = raw[i + 1]
        i += 2
        payload = raw[i : i + field_len]
        i += field_len
        if field_type == 3:
            fields["title"] = payload.split(b"\x00")[0].decode("latin-1", errors="replace")
        elif field_type == 6:
            fields["password"] = payload.split(b"\x00")[0].decode("latin-1", errors="replace")
        elif field_type == 7:
            fields["hint"] = payload.split(b"\x00")[0].decode("latin-1", errors="replace")
        else:
            fields[f"field_{field_type}"] = payload.hex()
    return fields


def parse_dat_level(dat_file: Path, level_index: int, set_id: str, level_number: int) -> ParsedLevel:
    raw = dat_file.read_bytes()
    offset = 0

    if len(raw) < 6:
        raise DatParseError("dat file too small")

    _magic, offset = _read_u32(raw, offset)
    level_count, offset = _read_u16(raw, offset)
    if level_index < 1 or level_index > level_count:
        raise DatParseError(f"level_index {level_index} out of range 1..{level_count}")

    current = 0
    while current < level_count:
        current += 1
        level_size, offset = _read_u16(raw, offset)
        level_blob = raw[offset : offset + level_size]
        offset += level_size
        if current != level_index:
            continue
        return _parse_single_level_blob(level_blob, dat_file, set_id, level_number, level_index)

    raise DatParseError(f"unable to find level_index {level_index} in {dat_file}")


def _read_u32(raw: bytes, offset: int) -> Tuple[int, int]:
    value = int.from_bytes(raw[offset : offset + 4], "little")
    return value, offset + 4


def _parse_single_level_blob(
    blob: bytes, dat_file: Path, set_id: str, level_number: int, level_index: int
) -> ParsedLevel:
    i = 0
    parsed_level_number, i = _read_u16(blob, i)
    time_limit, i = _read_u16(blob, i)
    chips_required, i = _read_u16(blob, i)
    _map_detail, i = _read_u16(blob, i)

    # In classic DAT level blobs, the first compressed layer is bottom terrain
    # and the second is top (actors/items). Keep semantic names aligned here.
    bottom_size, i = _read_u16(blob, i)
    bottom_encoded = blob[i : i + bottom_size]
    i += bottom_size
    top_size, i = _read_u16(blob, i)
    top_encoded = blob[i : i + top_size]
    i += top_size

    metadata: Dict[str, str] = {}
    if i + 2 <= len(blob):
        metadata_size, i = _read_u16(blob, i)
        metadata_blob = blob[i : i + metadata_size]
        metadata = _decode_optional_fields(metadata_blob)

    top = tuple(_decode_layer(top_encoded))
    bottom = tuple(_decode_layer(bottom_encoded))
    title = metadata.get("title", f"Level {parsed_level_number}")

    return ParsedLevel(
        set_id=set_id,
        level_number=level_number,
        level_index=level_index,
        dat_path=str(dat_file),
        title=title,
        time_limit=time_limit,
        chips_required=chips_required,
        bottom_layer=bottom,
        top_layer=top,
        metadata=metadata,
    )
