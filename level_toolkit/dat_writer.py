from __future__ import annotations

from pathlib import Path
from typing import List, Sequence, Tuple

from .models import TILE_COUNT, ParsedLevel

MSCC_MAGIC = 0x0002AAAC
MAP_DETAIL = 1
DEFAULT_PASSWORD = "PASS"
FLOOR_TILE = 0x00
MAX_TITLE_LEN = 63  # plus trailing NUL
PASSWORD_XOR = 0x99


class DatWriteError(RuntimeError):
    pass


def pack_file_layers(
    bottom_layer: Sequence[int],
    top_layer: Sequence[int],
    *,
    mode: str = "semantic",
) -> Tuple[List[int], List[int]]:
    """
    Convert ParsedLevel layers into DAT file order.

    semantic: terrain is bottom_layer, objects/items are top_layer (generator).
    file: layers are already in DAT order because they came from parse_dat_level
    (the parser stores the first file layer as bottom_layer).
    """
    if len(bottom_layer) != TILE_COUNT or len(top_layer) != TILE_COUNT:
        raise DatWriteError(f"layers must have {TILE_COUNT} tiles")
    if mode == "file":
        return [t & 0xFF for t in bottom_layer], [t & 0xFF for t in top_layer]
    if mode != "semantic":
        raise DatWriteError(f"unknown layer mode {mode!r}")
    file_top: List[int] = []
    file_bottom: List[int] = []
    for terrain, obj in zip(bottom_layer, top_layer):
        terrain_id = terrain & 0xFF
        obj_id = obj & 0xFF
        if obj_id != FLOOR_TILE:
            file_top.append(obj_id)
            file_bottom.append(terrain_id)
        else:
            file_top.append(terrain_id)
            file_bottom.append(FLOOR_TILE)
    return file_top, file_bottom


def encode_layer(tiles: Sequence[int]) -> bytes:
    out = bytearray()
    i = 0
    n = len(tiles)
    while i < n:
        value = tiles[i] & 0xFF
        count = 1
        while i + count < n and tiles[i + count] & 0xFF == value and count < 255:
            count += 1
        if value == 0xFF or count >= 4:
            out.append(0xFF)
            out.append(count)
            out.append(value)
        else:
            out.extend([value] * count)
        i += count
    return bytes(out)


def encrypt_password(password: str) -> bytes:
    raw = password.encode("ascii")
    if not raw:
        raise DatWriteError("password must not be empty")
    if len(raw) > 9:
        raise DatWriteError("password must be at most 9 characters")
    return bytes(b ^ PASSWORD_XOR for b in raw) + b"\x00"


def write_dat_file(
    output_path: Path,
    levels: Sequence[ParsedLevel],
    *,
    password: str = DEFAULT_PASSWORD,
    author: str = "dungeon-generator",
    layer_mode: str = "semantic",
) -> Path:
    if not levels:
        raise DatWriteError("at least one level is required")
    blobs = [
        _encode_level_blob(
            level, index, password=password, author=author, layer_mode=layer_mode
        )
        for index, level in enumerate(levels, start=1)
    ]
    payload = bytearray()
    payload += MSCC_MAGIC.to_bytes(4, "little")
    payload += len(blobs).to_bytes(2, "little")
    for blob in blobs:
        payload += len(blob).to_bytes(2, "little")
        payload += blob
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(payload)
    return output_path


def write_dac_file(output_path: Path, dat_filename: str, *, ruleset: str = "ms") -> Path:
    text = f"file={dat_filename}\nruleset={ruleset}\n"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text, encoding="ascii")
    return output_path


def export_playable_set(
    output_dir: Path,
    levels: Sequence[ParsedLevel],
    *,
    set_name: str = "RANDOM",
    password: str = DEFAULT_PASSWORD,
    tileworld_sets_dir: Path | None = None,
    layer_mode: str = "semantic",
) -> Tuple[Path, Path]:
    """
    Write a one-or-more-level DAT plus a Tile World .dac descriptor.
    Optionally also copy both files into a Tile World sets directory.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    dat_name = f"{set_name}.dat"
    dac_name = f"{set_name}.dac"
    dat_path = write_dat_file(
        output_dir / dat_name, levels, password=password, layer_mode=layer_mode
    )
    dac_path = write_dac_file(output_dir / dac_name, dat_name, ruleset="ms")
    if tileworld_sets_dir is not None:
        tileworld_sets_dir.mkdir(parents=True, exist_ok=True)
        (tileworld_sets_dir / dat_name).write_bytes(dat_path.read_bytes())
        (tileworld_sets_dir / dac_name).write_text(
            dac_path.read_text(encoding="ascii"), encoding="ascii"
        )
    return dat_path, dac_path


def _encode_level_blob(
    level: ParsedLevel,
    level_number: int,
    *,
    password: str,
    author: str,
    layer_mode: str,
) -> bytes:
    file_top, file_bottom = pack_file_layers(
        level.bottom_layer, level.top_layer, mode=layer_mode
    )
    top_encoded = encode_layer(file_top)
    bottom_encoded = encode_layer(file_bottom)
    metadata = _encode_metadata(level, password=password, author=author)

    blob = bytearray()
    blob += level_number.to_bytes(2, "little")
    blob += int(level.time_limit).to_bytes(2, "little")
    blob += int(level.chips_required).to_bytes(2, "little")
    blob += MAP_DETAIL.to_bytes(2, "little")
    blob += len(top_encoded).to_bytes(2, "little")
    blob += top_encoded
    blob += len(bottom_encoded).to_bytes(2, "little")
    blob += bottom_encoded
    blob += len(metadata).to_bytes(2, "little")
    blob += metadata
    if len(blob) > 0xFFFF:
        raise DatWriteError(f"level blob too large: {len(blob)} bytes")
    return bytes(blob)


def _encode_metadata(level: ParsedLevel, *, password: str, author: str) -> bytes:
    title = (level.title or f"Level {level.level_number}")[:MAX_TITLE_LEN]
    hint = level.metadata.get("hint") or _default_hint(level)
    chunks = [
        _chunk(3, title.encode("latin-1", errors="replace") + b"\x00"),
        _chunk(6, encrypt_password(password)),
        _chunk(4, b""),  # trap links
        _chunk(5, b""),  # cloner links
        _chunk(10, b""),  # monster list
    ]
    if hint:
        chunks.append(_chunk(7, hint.encode("latin-1", errors="replace")[:254] + b"\x00"))
    if author:
        chunks.append(_chunk(9, author.encode("latin-1", errors="replace")[:127] + b"\x00"))
    return b"".join(chunks)


def _default_hint(level: ParsedLevel) -> str:
    seed = level.metadata.get("seed")
    if seed:
        return f"seed {seed}"
    return ""


def _chunk(field_type: int, payload: bytes) -> bytes:
    if len(payload) > 255:
        raise DatWriteError(f"metadata chunk {field_type} is {len(payload)} bytes; max 255")
    return bytes((field_type, len(payload))) + payload
