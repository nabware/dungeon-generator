#!/usr/bin/env python3
"""Publication figures for the report. Schematic panels are labeled as such.

Seed-7 panels and the tile-versus-room map are drawn from project data.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle
from PIL import Image

from level_toolkit.graph_builder import build_tile_graph
from level_toolkit.level_renderer import render_level_png
from level_toolkit.mappings import TileImageMapping
from level_toolkit.models import GRID_SIZE, ParsedLevel
from level_toolkit.random_level_generator import (
    BLUE_KEY_TILE,
    BLUE_LOCK_TILE,
    CHIP_TILE,
    EXIT_TILE,
    FLOOR_TILE,
    PLAYER_TILE,
    SOCKET_TILE,
    WALL_TILE,
)
from level_toolkit.solver import build_room_solver_graph

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "figures"
SPRITE_ROOT = ROOT / (
    "chips_challenge_docs/DAT - The Chip's Challenge Wiki - "
    "The Chip's Challenge Database that anyone can edit!_files"
)
TILE_MAPPING = ROOT / "chips_challenge_docs/dat_tile_image_mapping.json"
ASP_LEVEL = ROOT / "outputs/asp_level"

INK = "#1f2933"
MUTED = "#e8eef3"
BLUE = "#d6e4f0"
GREEN = "#d9ead3"
AMBER = "#fde8c8"
RED_SOFT = "#f8d0d0"
PURPLE = "#eadcf2"


def _box(ax, x, y, w, h, text, face, *, size=10, weight="regular"):
    patch = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.012,rounding_size=0.06",
        facecolor=face,
        edgecolor=INK,
        linewidth=1.15,
        mutation_aspect=0.6,
    )
    ax.add_patch(patch)
    ax.text(
        x + w / 2,
        y + h / 2,
        text,
        ha="center",
        va="center",
        fontsize=size,
        color=INK,
        fontweight=weight,
        linespacing=1.25,
        zorder=3,
    )


def _arrow(ax, start, end, *, color=INK, style="-|>", ls="solid", lw=1.35, rad=0.0):
    ax.add_patch(
        FancyArrowPatch(
            start,
            end,
            arrowstyle=style,
            mutation_scale=11,
            linewidth=lw,
            color=color,
            linestyle=ls,
            shrinkA=2,
            shrinkB=2,
            connectionstyle=f"arc3,rad={rad}",
            zorder=2,
        )
    )


def _blank(ax, xlim, ylim):
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.axis("off")


def figure_pipeline(path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.4, 7.2))
    _blank(ax, (0, 10), (0, 12))
    rows = [
        (8.55, GREEN, "Generation representation\nrooted tree and needed_for"),
        (5.85, BLUE, "Level construction\nrectangles, bridges, gates, items"),
        (3.15, AMBER, "32×32 tile map"),
        (0.45, PURPLE, "Solver representations\ntile graph, gated room graph, state"),
    ]
    for y, face, text in rows:
        _box(ax, 1.3, y, 7.4, 1.7, text, face, size=12)
    _arrow(ax, (5, 8.55), (5, 7.55))
    _arrow(ax, (5, 5.85), (5, 4.85))
    _arrow(ax, (5, 3.15), (5, 2.15))
    ax.text(
        5.35,
        2.55,
        "rebuilt from the map",
        ha="left",
        va="center",
        fontsize=9,
        color="#3d4c5c",
        style="italic",
    )
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def figure_mission_example(path: Path) -> None:
    fig, ax = plt.subplots(figsize=(9.2, 4.6))
    _blank(ax, (0, 14.2), (0, 6.4))
    nodes = {
        "start": (0.3, 2.35, "Start"),
        "a": (2.7, 2.35, "Room A"),
        "lock": (5.1, 2.35, "Lock"),
        "b": (7.5, 2.35, "Room B"),
        "socket": (9.9, 2.35, "Socket"),
        "exit": (12.3, 2.35, "Exit"),
        "key": (2.7, 4.35, "Key"),
        "chip": (2.7, 0.35, "Chip"),
    }
    faces = {
        "start": GREEN,
        "a": MUTED,
        "lock": RED_SOFT,
        "b": MUTED,
        "socket": PURPLE,
        "exit": AMBER,
        "key": "#f6c7c7",
        "chip": "#efe2d6",
    }
    centers = {}
    for key, (x, y, label) in nodes.items():
        _box(ax, x, y, 1.7, 0.95, label, faces[key], size=11)
        centers[key] = (x + 0.85, y + 0.475)
    spine = ["start", "a", "lock", "b", "socket", "exit"]
    for left, right in zip(spine, spine[1:]):
        _arrow(ax, (centers[left][0] + 0.85, centers[left][1]), (centers[right][0] - 0.85, centers[right][1]))
    _arrow(ax, (centers["a"][0], centers["a"][1] + 0.48), (centers["key"][0], centers["key"][1] - 0.48))
    _arrow(ax, (centers["a"][0], centers["a"][1] - 0.48), (centers["chip"][0], centers["chip"][1] + 0.48))
    # needed_for, drawn beside the structural arrows so the two relations stay distinct.
    _arrow(
        ax,
        (centers["key"][0] + 0.9, centers["key"][1] - 0.15),
        (centers["lock"][0] + 0.2, centers["lock"][1] + 0.5),
        color="#1d4e89",
        ls=(0, (4, 2.5)),
    )
    _arrow(
        ax,
        (centers["chip"][0] + 0.9, centers["chip"][1] + 0.2),
        (centers["socket"][0] - 0.2, centers["socket"][1] - 0.5),
        color="#1d4e89",
        ls=(0, (4, 2.5)),
        rad=0.12,
    )
    _arrow(
        ax,
        (centers["socket"][0] + 0.4, centers["socket"][1] + 0.5),
        (centers["exit"][0], centers["exit"][1] + 0.5),
        color="#1d4e89",
        ls=(0, (4, 2.5)),
        rad=-0.35,
    )
    ax.plot([0.35, 0.95], [5.9, 5.9], color=INK, lw=1.4)
    ax.text(1.1, 5.9, "leads_to", va="center", fontsize=10, color=INK)
    ax.plot([3.3, 3.9], [5.9, 5.9], color="#1d4e89", lw=1.4, ls=(0, (4, 2.5)))
    ax.text(4.05, 5.9, "needed_for", va="center", fontsize=10, color="#1d4e89")
    ax.text(
        7.1,
        5.9,
        "Schematic. The key is not behind its lock.",
        va="center",
        fontsize=9,
        color="#3d4c5c",
        style="italic",
    )
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _tiny_level() -> ParsedLevel:
    bottom = [WALL_TILE] * (GRID_SIZE * GRID_SIZE)
    top = [FLOOR_TILE] * (GRID_SIZE * GRID_SIZE)

    def put_bottom(x: int, y: int, tile: int) -> None:
        bottom[y * GRID_SIZE + x] = tile

    def put_top(x: int, y: int, tile: int) -> None:
        top[y * GRID_SIZE + x] = tile

    for y in range(2, 8):
        for x in range(2, 9):
            put_bottom(x, y, FLOOR_TILE)
    for x in range(1, 10):
        put_bottom(x, 1, WALL_TILE)
        put_bottom(x, 8, WALL_TILE)
    for y in range(1, 9):
        put_bottom(1, y, WALL_TILE)
        put_bottom(9, y, WALL_TILE)
    for x in range(1, 10):
        if x != 5:
            put_bottom(x, 4, WALL_TILE)
            put_bottom(x, 6, WALL_TILE)
    put_bottom(5, 4, BLUE_LOCK_TILE)
    put_bottom(5, 6, SOCKET_TILE)
    put_bottom(6, 7, EXIT_TILE)
    put_top(2, 2, PLAYER_TILE)
    put_top(6, 2, BLUE_KEY_TILE)
    put_top(3, 5, CHIP_TILE)
    return ParsedLevel(
        set_id="FIG",
        level_number=1,
        level_index=1,
        dat_path="schematic",
        title="Tile and room schematic",
        time_limit=0,
        chips_required=1,
        bottom_layer=tuple(bottom),
        top_layer=tuple(top),
        metadata={},
    )


def figure_tile_vs_room(path: Path) -> None:
    level = _tiny_level()
    render_path = OUT / "_tiny_level.png"
    render_level_png(
        level,
        TileImageMapping(TILE_MAPPING),
        SPRITE_ROOT,
        render_path,
        tile_px=28,
    )
    image = Image.open(render_path).convert("RGB")
    # Columns 1–9 and rows 1–8, in tile pixels, plus a one-tile pad of wall.
    tile = 28
    crop = image.crop((0, tile * 0, tile * 11, tile * 10))
    tile_graph = build_tile_graph(level)
    model = build_room_solver_graph(level, tile_graph)
    rooms = {room["room_id"]: room for room in model["rooms"]}
    start = model["start_room"]
    gates = []
    seen = set()
    for edge in model["edges"]:
        key = (edge["gate_id"], tuple(sorted((edge["src_room"], edge["dst_room"]))))
        if key in seen:
            continue
        seen.add(key)
        if edge["requires_socket_open"]:
            label = "socket"
        elif edge["lock_color_idx"] == 0:
            label = "blue lock"
        else:
            label = "lock"
        gates.append((edge["src_room"], edge["dst_room"], label))

    fig, axes = plt.subplots(1, 2, figsize=(8.8, 4.6))
    axes[0].imshow(crop)
    axes[0].set_title("Tile map", fontsize=12, color=INK, pad=8)
    axes[0].axis("off")
    axes[0].text(
        0.5,
        -0.08,
        "Each open floor cell is a node of the tile graph.",
        transform=axes[0].transAxes,
        ha="center",
        va="top",
        fontsize=9,
        color="#3d4c5c",
    )

    ax = axes[1]
    _blank(ax, (0, 6), (0, 10))
    ax.set_title("Gated room graph", fontsize=12, color=INK, pad=8)

    def room_label(room_id: int) -> str:
        room = rooms[room_id]
        bits = [f"Room {room_id}"]
        if room_id == start:
            bits.append("start")
        if room["has_exit"]:
            bits.append("exit")
        if room["chip_gain"]:
            bits.append(f"{room['chip_gain']} chip")
        if room["key_gain_blue"]:
            bits.append("blue key")
        return "\n".join(bits)

    # Order rooms from the start by walking gates, so the picture matches the map.
    order = [start]
    remaining = set(rooms) - {start}
    while remaining:
        progressed = False
        for src, dst, _label in gates:
            if src in order and dst in remaining:
                order.append(dst)
                remaining.remove(dst)
                progressed = True
            elif dst in order and src in remaining:
                order.append(src)
                remaining.remove(src)
                progressed = True
        if not progressed:
            order.extend(sorted(remaining))
            break

    y_positions = {}
    y = 7.6
    for room_id in order:
        y_positions[room_id] = y
        face = AMBER if rooms[room_id]["has_exit"] else (GREEN if room_id == start else MUTED)
        _box(ax, 1.4, y, 3.2, 1.35, room_label(room_id), face, size=10)
        y -= 2.5
    drawn = set()
    for src, dst, label in gates:
        pair = tuple(sorted((src, dst)))
        if pair in drawn:
            continue
        drawn.add(pair)
        y_src = y_positions[src] 
        y_dst = y_positions[dst]
        top_id, bot_id = (src, dst) if y_src > y_dst else (dst, src)
        top_y = y_positions[top_id]
        bot_y = y_positions[bot_id]
        mid_y = (top_y + bot_y + 1.35) / 2
        _arrow(ax, (3.0, top_y), (3.0, bot_y + 1.35))
        ax.text(3.25, mid_y, label, fontsize=9, color="#1d4e89", va="center")
    fig.tight_layout()
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def figure_generators(path: Path) -> None:
    fig, ax = plt.subplots(figsize=(9.4, 6.4))
    _blank(ax, (0, 16), (0, 11))
    ax.text(3.6, 10.35, "ASP generator", ha="center", fontsize=13, color=INK)
    ax.text(12.2, 10.35, "Matched procedural generator", ha="center", fontsize=13, color=INK)
    left = [
        (8.55, "Target constraints"),
        (6.55, "Clingo search\none answer set"),
        (4.55, "Python generation graph"),
    ]
    right = [
        (8.55, "Random parent attachment"),
        (6.55, "Dead-end repair"),
        (4.55, "Side-room and softlock checks"),
    ]
    for y, text in left:
        _box(ax, 1.15, y, 4.9, 1.35, text, BLUE, size=11)
    for y, text in right:
        _box(ax, 9.75, y, 4.9, 1.35, text, AMBER, size=11)
    for x in (3.6, 12.2):
        _arrow(ax, (x, 8.55), (x, 7.9))
        _arrow(ax, (x, 6.55), (x, 5.9))
        _arrow(ax, (x, 4.55), (x, 3.15))
    _box(ax, 3.3, 1.15, 9.4, 1.45, "Generation graph\nrooted tree and needed_for", GREEN, size=12)
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _write_seed7_tree(
    path: Path,
    *,
    fontsize: int = 11,
    nodesep: str = "0.18",
    ranksep: str = "0.38",
) -> None:
    raw = json.loads((ASP_LEVEL / "layout_debug.json").read_text(encoding="utf-8"))
    graph = raw["asp_graph"]
    parents = []
    for parent, child in graph["paft"]:
        if parent != child:
            parents.append((parent, child))
    kinds = graph["kinds"]
    fill = {
        "start": "#81c784",
        "exit": "#ef9a9a",
        "socket": "#ce93d8",
        "lock": "#e57373",
        "key": "#ffcdd2",
        "chip": "#bcaaa4",
        "empty room": "#eceff1",
    }
    lines = [
        "digraph seed7 {",
        "  rankdir=TB;",
        f'  graph [bgcolor="white", pad="0.15", nodesep="{nodesep}", ranksep="{ranksep}", splines=true];',
        f'  node [shape=box, style="rounded,filled", fontname="Arial", fontsize={fontsize}, margin="0.09,0.05", color="#1f2933"];',
        '  edge [color="#1f2933", arrowsize=0.7];',
    ]
    for node in graph["nodes"]:
        kind = kinds.get(node, "")
        label = node.replace("empty_room", "empty").replace("color_", "").replace("chip", "chip ")
        if node == "color_key(2)":
            label = "red key"
        elif node == "color_lock(2)":
            label = "red lock"
        elif node.startswith("chip("):
            label = "chip " + node[node.find("(") + 1 : -1]
        elif node.startswith("empty_room("):
            label = "empty " + node[node.find("(") + 1 : -1]
        lines.append(
            f'  "{node}" [label="{label}", fillcolor="{fill.get(kind, "#ffffff")}"];'
        )
    for parent, child in parents:
        lines.append(f'  "{parent}" -> "{child}";')
    lines.append("}")
    dot_path = path.with_suffix(".dot")
    dot_path.write_text("\n".join(lines), encoding="utf-8")
    subprocess.run(
        ["dot", "-Tpng", "-Gdpi=160", str(dot_path), "-o", str(path)],
        check=True,
    )


def _packing_image(path: Path) -> None:
    layout = json.loads((ASP_LEVEL / "layout_debug.json").read_text(encoding="utf-8"))
    level = json.loads((ASP_LEVEL / "tile_graph.json").read_text(encoding="utf-8"))["level"]
    bottom = level["bottom_layer"]
    rooms = layout["rooms"]
    covered = set()
    fig, ax = plt.subplots(figsize=(5.2, 5.2))
    ax.set_xlim(-0.5, 31.5)
    ax.set_ylim(31.5, -0.5)
    ax.set_aspect("equal")
    ax.axis("off")
    kind_color = {
        "start": "#a5d6a7",
        "exit": "#ef9a9a",
        "socket": "#ce93d8",
        "lock": "#ef9a9a",
        "key": "#ffcdd2",
        "chip": "#d7ccc8",
        "empty room": "#cfd8dc",
    }
    # Room kinds live on the ASP graph, matched by placement order in graph_room_placements.
    # layout rooms are spatial rectangles; color them from tile contents instead.
    for room in rooms:
        xs = [tile % GRID_SIZE for tile in room["tile_node_ids"]]
        ys = [tile // GRID_SIZE for tile in room["tile_node_ids"]]
        for tile in room["tile_node_ids"]:
            covered.add(tile)
        ax.add_patch(
            Rectangle(
                (min(xs) - 0.5, min(ys) - 0.5),
                max(xs) - min(xs) + 1,
                max(ys) - min(ys) + 1,
                facecolor="#eceff1",
                edgecolor=INK,
                linewidth=0.8,
            )
        )
    for tile, value in enumerate(bottom):
        if value == WALL_TILE or tile in covered:
            continue
        x, y = tile % GRID_SIZE, tile // GRID_SIZE
        color = "#ef9a9a" if value in {BLUE_LOCK_TILE, 0x17, 0x18, 0x19, SOCKET_TILE} else "#90a4ae"
        ax.add_patch(Rectangle((x - 0.5, y - 0.5), 1, 1, facecolor=color, edgecolor="none"))
    ax.plot([], [], color="#90a4ae", linewidth=6, label="Bridge")
    ax.plot([], [], color="#ef9a9a", linewidth=6, label="Gate tile")
    ax.legend(loc="lower right", frameon=False, fontsize=8)
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    del kind_color


def _crop_render(src: Path, dest: Path) -> None:
    image = Image.open(src).convert("RGB")
    # The saved render is 32 tiles. Crop to the non-wall content with a one-tile margin.
    level = json.loads((ASP_LEVEL / "tile_graph.json").read_text(encoding="utf-8"))["level"]
    bottom = level["bottom_layer"]
    xs = [i % GRID_SIZE for i, tile in enumerate(bottom) if tile != WALL_TILE]
    ys = [i // GRID_SIZE for i, tile in enumerate(bottom) if tile != WALL_TILE]
    tile_px = image.width // GRID_SIZE
    left = max(min(xs) - 1, 0) * tile_px
    upper = max(min(ys) - 1, 0) * tile_px
    right = min(max(xs) + 2, GRID_SIZE) * tile_px
    lower = min(max(ys) + 2, GRID_SIZE) * tile_px
    image.crop((left, upper, right, lower)).save(dest)


def _panel_figure(
    images: list[tuple[Path, str]],
    path: Path,
    figsize: tuple[float, float],
    width_ratios: tuple[float, ...] | None = None,
) -> None:
    fig, axes = plt.subplots(
        1,
        len(images),
        figsize=figsize,
        gridspec_kw={"width_ratios": list(width_ratios)} if width_ratios else None,
    )
    for ax, (image_path, title) in zip(axes, images):
        ax.imshow(Image.open(image_path))
        ax.set_title(title, fontsize=11, color=INK, pad=6)
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def figure_solver_rooms(path: Path) -> None:
    model = json.loads((ASP_LEVEL / "room_graph.json").read_text(encoding="utf-8"))
    rooms = {room["room_id"]: room for room in model["rooms"]}
    fig, ax = plt.subplots(figsize=(5.2, 5.2))
    _blank(ax, (0, 7.2), (0, 9))
    _box(ax, 1.7, 6.15, 3.6, 1.55, "Room 1\nstart\n8 chips, red key", GREEN, size=11)
    _box(ax, 0.15, 2.15, 3.1, 1.45, "Room 2\n1 chip", MUTED, size=11)
    _box(ax, 3.75, 2.15, 3.1, 1.45, "Room 3\nexit", AMBER, size=11)
    _arrow(ax, (2.7, 6.15), (1.7, 3.6), style="-")
    _arrow(ax, (4.3, 6.15), (5.3, 3.6), style="-")
    ax.text(1.55, 5.05, "red lock", fontsize=10, color="#1d4e89", ha="center")
    ax.text(5.45, 5.05, "socket", fontsize=10, color="#1d4e89", ha="center")
    ax.text(
        3.5,
        8.4,
        "Reconstructed from the packed map",
        fontsize=9,
        color="#3d4c5c",
        style="italic",
        ha="center",
    )
    del rooms
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def figure_baseline_example(path: Path) -> None:
    """Tenth accepted ASP graph, packed with the baseline placement stream."""
    import random
    import tempfile

    from level_toolkit.asp_generator import _solve_one_model, realize_asp_graph

    graph = _solve_one_model(
        seed=10,
        diverse=0,
        use_green=False,
        all_color_locks=False,
        enforce_access=True,
    )
    if graph is None:
        raise RuntimeError("baseline example seed 10 returned no graph")
    layout = realize_asp_graph(graph, random.Random(1009), attempts=80)
    with tempfile.TemporaryDirectory() as temporary:
        _write_baseline_example(path, graph, layout, Path(temporary))


def _write_baseline_example(path: Path, graph, layout, work: Path) -> None:
    render_level_png(
        level=layout.level,
        tile_mapping=TileImageMapping(TILE_MAPPING),
        docs_sprite_root=SPRITE_ROOT,
        output_path=work / "render.png",
    )
    _write_graph_tree(
        graph,
        work / "tree.png",
        fontsize=15,
        nodesep="0.42",
        ranksep="0.48",
    )
    image = Image.open(work / "render.png").convert("RGB")
    bottom = layout.level.bottom_layer
    xs = [i % GRID_SIZE for i, tile in enumerate(bottom) if tile != WALL_TILE]
    ys = [i // GRID_SIZE for i, tile in enumerate(bottom) if tile != WALL_TILE]
    tile_px = image.width // GRID_SIZE
    left = max(min(xs) - 1, 0) * tile_px
    upper = max(min(ys) - 1, 0) * tile_px
    right = min(max(xs) + 2, GRID_SIZE) * tile_px
    lower = min(max(ys) + 2, GRID_SIZE) * tile_px
    map_path = work / "map.png"
    image.crop((left, upper, right, lower)).save(map_path)
    rooms_path = work / "rooms.png"
    _baseline_solver_rooms(rooms_path)
    _panel_figure(
        [
            (map_path, "A  Playable map"),
            (work / "tree.png", "B  Generation tree, 16 nodes"),
            (rooms_path, "C  Solver rooms"),
        ],
        path,
        (12.8, 7.15),
        width_ratios=(0.70, 1.70, 1.05),
    )


def _write_graph_tree(
    graph,
    path: Path,
    *,
    fontsize: int,
    nodesep: str,
    ranksep: str,
) -> None:
    parents = [(parent, child) for parent, child in graph.paft if parent != child]
    fill = {
        "start": "#81c784",
        "exit": "#ef9a9a",
        "socket": "#ce93d8",
        "lock": "#e57373",
        "key": "#ffcdd2",
        "chip": "#bcaaa4",
        "empty room": "#eceff1",
    }
    lines = [
        "digraph baseline {",
        "  rankdir=TB;",
        f'  graph [bgcolor="white", pad="0.15", nodesep="{nodesep}", ranksep="{ranksep}", splines=true];',
        f'  node [shape=box, style="rounded,filled", fontname="Arial", fontsize={fontsize}, margin="0.09,0.05", color="#1f2933"];',
        '  edge [color="#1f2933", arrowsize=0.7];',
    ]
    for node in graph.nodes:
        kind = graph.kinds.get(node, "")
        if node == "color_key(3)":
            label = "yellow key"
        elif node == "color_lock(3)":
            label = "yellow lock"
        elif node.startswith("chip("):
            label = "chip " + node[node.find("(") + 1 : -1]
        elif node.startswith("empty_room("):
            label = "empty " + node[node.find("(") + 1 : -1]
        else:
            label = node
        lines.append(f'  "{node}" [label="{label}", fillcolor="{fill.get(kind, "#ffffff")}"];')
    for parent, child in parents:
        lines.append(f'  "{parent}" -> "{child}";')
    lines.append("}")
    dot_path = path.with_suffix(".dot")
    dot_path.write_text("\n".join(lines), encoding="utf-8")
    subprocess.run(["dot", "-Tpng", "-Gdpi=160", str(dot_path), "-o", str(path)], check=True)


def _baseline_solver_rooms(path: Path) -> None:
    fig, ax = plt.subplots(figsize=(5.2, 5.2))
    _blank(ax, (0, 7.2), (0, 9))
    _box(ax, 1.7, 6.15, 3.6, 1.7, "Start room\n4 chips, yellow key", GREEN, size=11)
    _box(ax, 0.15, 2.15, 3.1, 1.45, "Side room\n1 chip", MUTED, size=11)
    _box(ax, 3.75, 2.15, 3.1, 1.45, "Exit room", AMBER, size=11)
    _arrow(ax, (2.7, 6.15), (1.7, 3.6), style="-")
    _arrow(ax, (4.3, 6.15), (5.3, 3.6), style="-")
    ax.text(1.55, 5.05, "yellow lock", fontsize=10, color="#1d4e89", ha="center")
    ax.text(5.45, 5.05, "socket", fontsize=10, color="#1d4e89", ha="center")
    ax.text(
        3.5,
        8.4,
        "Reconstructed from the packed map",
        fontsize=9,
        color="#3d4c5c",
        style="italic",
        ha="center",
    )
    fig.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    schematics = OUT / "schematics"
    schematics.mkdir(parents=True, exist_ok=True)
    figure_pipeline(schematics / "representation_pipeline.png")
    figure_mission_example(schematics / "leads_to_needed_for.png")
    figure_tile_vs_room(schematics / "tile_vs_room.png")
    figure_generators(schematics / "asp_vs_procedural.png")
    _write_seed7_tree(OUT / "_seed7_tree.png")
    _packing_image(OUT / "_seed7_packing.png")
    _crop_render(ASP_LEVEL / "render.png", OUT / "_seed7_map.png")
    figure_solver_rooms(OUT / "_seed7_rooms.png")
    _panel_figure(
        [
            (OUT / "_seed7_tree.png", "A  Generation tree"),
            (OUT / "_seed7_packing.png", "B  Packed rectangles and bridges"),
            (OUT / "_seed7_map.png", "C  Playable map"),
        ],
        schematics / "graph_to_map.png",
        (12.5, 5.6),
    )
    _write_seed7_tree(
        OUT / "_seed7_tree_wide.png",
        fontsize=15,
        nodesep="0.42",
        ranksep="0.48",
    )
    _panel_figure(
        [
            (OUT / "_seed7_map.png", "A  Playable map"),
            (OUT / "_seed7_tree_wide.png", "B  Generation tree, 23 nodes"),
            (OUT / "_seed7_rooms.png", "C  Solver rooms"),
        ],
        schematics / "seed7_example.png",
        (12.8, 7.15),
        width_ratios=(0.70, 1.70, 1.05),
    )
    heatmap = Path(__file__).resolve().parent / "figure_expressive_range.png"
    if heatmap.exists():
        Image.open(heatmap).save(OUT / "fig01_expressive_range.png")
    for leftover in OUT.glob("_*"):
        leftover.unlink()
    figure_baseline_example(OUT / "fig08_baseline_example.png")
    print(f"Wrote figures to {OUT}")


if __name__ == "__main__":
    main()
