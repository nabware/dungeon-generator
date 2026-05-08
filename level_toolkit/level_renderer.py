from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

from PIL import Image, ImageDraw

from .mappings import TileImageMapping
from .models import GRID_SIZE, ParsedLevel


def render_level_png(
    level: ParsedLevel,
    tile_mapping: TileImageMapping,
    docs_sprite_root: Path,
    output_path: Path,
    tile_px: int = 32,
) -> Path:
    canvas = Image.new("RGBA", (GRID_SIZE * tile_px, GRID_SIZE * tile_px), color=(0, 0, 0, 255))
    draw = ImageDraw.Draw(canvas)
    cache: Dict[int, Optional[Image.Image]] = {}
    floor_img = _tile_image(0, tile_mapping, docs_sprite_root, tile_px, cache)

    for y in range(GRID_SIZE):
        for x in range(GRID_SIZE):
            idx = y * GRID_SIZE + x
            bottom_tile = level.bottom_layer[idx]
            top_tile = level.top_layer[idx]
            px = x * tile_px
            py = y * tile_px

            bottom_img = _tile_image(bottom_tile, tile_mapping, docs_sprite_root, tile_px, cache)
            if bottom_img is not None:
                # Many DAT sprites are meant to sit on floor and contain transparency.
                # Draw floor under partially transparent sprites to avoid black matte artifacts.
                if bottom_tile != 0 and floor_img is not None and _has_transparent_pixels(bottom_img):
                    canvas.alpha_composite(floor_img, (px, py))
                canvas.alpha_composite(bottom_img, (px, py))
            else:
                draw.rectangle((px, py, px + tile_px, py + tile_px), fill=_fallback_color(bottom_tile))

            if top_tile != 0:
                top_img = _tile_image(top_tile, tile_mapping, docs_sprite_root, tile_px, cache)
                if top_img is not None:
                    canvas.alpha_composite(top_img, (px, py))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path)
    return output_path


def _tile_image(
    tile_id: int,
    tile_mapping: TileImageMapping,
    docs_sprite_root: Path,
    tile_px: int,
    cache: Dict[int, Optional[Image.Image]],
) -> Optional[Image.Image]:
    if tile_id in cache:
        return cache[tile_id]

    image_path = tile_mapping.image_path_for_tile(tile_id, docs_sprite_root)
    if not image_path:
        cache[tile_id] = None
        return None

    try:
        image = Image.open(image_path).convert("RGBA").resize((tile_px, tile_px), Image.NEAREST)
        cache[tile_id] = image
        return image
    except OSError:
        cache[tile_id] = None
        return None


def _fallback_color(tile_id: int) -> Tuple[int, int, int, int]:
    seed = tile_id * 37
    return (40 + (seed % 180), 40 + ((seed * 3) % 180), 40 + ((seed * 7) % 180), 255)


def _has_transparent_pixels(image: Image.Image) -> bool:
    alpha = image.getchannel("A")
    lo, _hi = alpha.getextrema()
    return lo < 255
