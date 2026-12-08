from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

from .models import GRID_SIZE


@dataclass(frozen=True)
class AspDungeonGraph:
    nodes: Tuple[str, ...]
    paft: Tuple[Tuple[str, str], ...]
    taft: Tuple[Tuple[str, str], ...]
    kinds: Dict[str, str]
    critical: Tuple[str, ...]
    exploration: Tuple[str, ...]
    locks: Tuple[str, ...]
    keys: Tuple[str, ...]
    rewards: Tuple[str, ...]
    start_name: str
    exit_name: str


@dataclass(frozen=True)
class DungeonMetrics:
    """Smith et al. 2018 structural metrics that fit Chip's Challenge (no hazards yet).

    Leniency is deferred until combat/hazard tiles exist; paper-style leniency does
    not map cleanly to locks/socket alone.
    """

    mission_linearity: float
    map_linearity: float
    path_redundancy: float
    graph_size: int


def mission_keys_are_accessible(
    *,
    parent_by_child: Dict[str, str],
    needed_for: Sequence[Tuple[str, str]],
    lock_nodes: Sequence[str],
) -> bool:
    """Reject Fig. 2-style softlocks: a key/chip behind the lock it should open."""
    children: Dict[str, List[str]] = defaultdict(list)
    for child, parent in parent_by_child.items():
        if parent == child:
            continue
        children[parent].append(child)

    def descendants(root: str) -> set[str]:
        seen = {root}
        q = deque([root])
        while q:
            current = q.popleft()
            for nxt in children.get(current, []):
                if nxt in seen:
                    continue
                seen.add(nxt)
                q.append(nxt)
        seen.discard(root)
        return seen

    depends: Dict[str, set[str]] = defaultdict(set)
    for src, dst in needed_for:
        if src in descendants(dst):
            return False
        for lock in lock_nodes:
            if src in descendants(lock) and lock != dst:
                depends[dst].add(lock)

    seen_stack: set[str] = set()
    visiting: set[str] = set()

    def cycle(node: str) -> bool:
        if node in visiting:
            return True
        if node in seen_stack:
            return False
        visiting.add(node)
        for nxt in depends.get(node, ()):
            if cycle(nxt):
                return True
        visiting.remove(node)
        seen_stack.add(node)
        return False

    return not any(cycle(lock) for lock in list(depends))


def dungeon_metrics(graph: AspDungeonGraph) -> DungeonMetrics:
    nodes = list(graph.nodes)
    n = len(nodes)
    if n == 0:
        return DungeonMetrics(0.0, 0.0, 0.0, 0)
    children = _children(graph.paft)
    mission_path = _shortest_path(children, graph.start_name, graph.exit_name)
    mission_linearity = (len(mission_path) / n) if mission_path else 0.0
    map_linearity = _map_linearity(children, nodes)
    # Same exit-mission closure as the procedural sampler: ancestors of the exit,
    # then needed_for sources of mission nodes and their ancestors.
    critical = _infer_critical(graph)
    path_redundancy = (n - len(critical)) / n
    return DungeonMetrics(
        mission_linearity=mission_linearity,
        map_linearity=map_linearity,
        path_redundancy=path_redundancy,
        graph_size=n,
    )


def metrics_from_room_tree(
    *,
    node_ids: Sequence[str],
    parent_by_child: Dict[str, str],
    start_id: str,
    exit_id: str,
    required_nodes: Sequence[str] = (),
    needed_for: Sequence[Tuple[str, str]] = (),
) -> DungeonMetrics:
    """Paper-style metrics from a room tree.

    Path redundancy uses the same exit-mission closure as ASP graphs when `needed_for`
    is the real mission relation. `required_nodes` is only a fallback that links each
    named node directly to the exit.
    """
    nodes = [str(n) for n in node_ids]
    n = len(nodes)
    if n == 0:
        return DungeonMetrics(0.0, 0.0, 0.0, 0)
    paft = [(parent, child) for child, parent in parent_by_child.items() if parent != child]
    paft.append((start_id, start_id))
    children = _children(paft)
    for node in nodes:
        children.setdefault(node, [])
    mission_path = _shortest_path(children, start_id, exit_id)
    mission_linearity = (len(mission_path) / n) if mission_path else 0.0
    map_linearity = _map_linearity(children, nodes)
    if needed_for:
        taft = [(src, dst) for src, dst in needed_for]
    else:
        taft = [(node, exit_id) for node in required_nodes if node != exit_id]
    critical = _infer_critical_from_parts(children, taft, exit_id)
    path_redundancy = (n - len(critical)) / n
    return DungeonMetrics(
        mission_linearity=mission_linearity,
        map_linearity=map_linearity,
        path_redundancy=path_redundancy,
        graph_size=n,
    )


def metrics_from_random_layout(layout: object) -> DungeonMetrics:
    """Compute the same three metrics for a RANDOM GeneratedLayout."""
    from .random_level_generator import CHIP_TILE, EXIT_TILE, KEY_TILES, PLAYER_TILE

    rooms = layout.rooms
    edges = layout.room_edges
    level = layout.level
    top = level.top_layer
    bottom = level.bottom_layer

    def room_of_tile(tile_id: int) -> str | None:
        for room in rooms:
            if tile_id in room.tile_node_ids:
                return str(room.room_id)
        return None

    start_id = None
    exit_id = None
    for tile_id, tile in enumerate(top):
        if tile == PLAYER_TILE:
            start_id = room_of_tile(tile_id)
            break
    for room in rooms:
        if room.is_exit_room:
            exit_id = str(room.room_id)
            break
    if exit_id is None:
        for tile_id, tile in enumerate(bottom):
            if tile == EXIT_TILE:
                exit_id = room_of_tile(tile_id)
                break
    if start_id is None or exit_id is None:
        raise RuntimeError("RANDOM layout is missing start or exit room")

    node_ids = [str(room.room_id) for room in rooms]
    adjacency: Dict[str, List[str]] = {nid: [] for nid in node_ids}
    for room_id, neighbors in edges.items():
        src = str(room_id)
        for neighbor in neighbors:
            dst = str(neighbor)
            if dst not in adjacency[src]:
                adjacency[src].append(dst)

    parent_by_child: Dict[str, str] = {start_id: start_id}
    q = deque([start_id])
    while q:
        current = q.popleft()
        for nxt in adjacency.get(current, []):
            if nxt in parent_by_child:
                continue
            parent_by_child[nxt] = current
            q.append(nxt)

    required: List[str] = []
    for room in rooms:
        rid = str(room.room_id)
        if rid == exit_id:
            continue
        for tile_id in room.tile_node_ids:
            if top[tile_id] == CHIP_TILE or top[tile_id] in KEY_TILES:
                required.append(rid)
                break

    return metrics_from_room_tree(
        node_ids=node_ids,
        parent_by_child=parent_by_child,
        start_id=start_id,
        exit_id=exit_id,
        required_nodes=required,
    )


def _scale_ticks(vmax: float) -> list[int]:
    top = max(int(round(vmax)), 1)
    if top <= 8:
        return list(range(0, top + 1))
    if top <= 25:
        step = 5
    elif top <= 80:
        step = 10
    elif top <= 160:
        step = 20
    else:
        step = 50
    ticks = list(range(0, top + 1, step))
    if ticks[-1] != top:
        if top - ticks[-1] < step * 0.75 and len(ticks) > 1:
            ticks[-1] = top
        else:
            ticks.append(top)
    return ticks


def _bin_peak(xs: Sequence[float], ys: Sequence[float], bins: int = 18) -> float:
    if not xs:
        return 1.0
    counts, _, _ = np.histogram2d(xs, ys, bins=bins, range=[[0.0, 1.0], [0.0, 1.0]])
    peak = float(counts.max()) if counts.size else 1.0
    return max(peak, 1.0)


def plot_expressive_range(
    metrics: Sequence[DungeonMetrics],
    output_path: Path,
    *,
    title: str,
) -> Path:
    """Pairwise heatmaps for mission linearity, map linearity, and path redundancy."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    xs = {
        "mission_linearity": [m.mission_linearity for m in metrics],
        "map_linearity": [m.map_linearity for m in metrics],
        "path_redundancy": [m.path_redundancy for m in metrics],
    }
    pairs = (
        ("map_linearity", "mission_linearity", "Map Linearity", "Mission Linearity"),
        ("map_linearity", "path_redundancy", "Map Linearity", "Path Redundancy"),
        ("mission_linearity", "path_redundancy", "Mission Linearity", "Path Redundancy"),
    )
    fig, axes = plt.subplots(1, 3, figsize=(14.5, 4.4))
    fig.suptitle(title)
    vmax = max(_bin_peak(xs[xk], xs[yk]) for xk, yk, _xlabel, _ylabel in pairs)
    for ax, (xk, yk, xlabel, ylabel) in zip(axes, pairs):
        hb = ax.hist2d(
            xs[xk],
            xs[yk],
            bins=18,
            range=[[0.0, 1.0], [0.0, 1.0]],
            cmap="viridis",
            cmin=1,
            vmin=1,
            vmax=vmax,
        )
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.set_xlim(0.0, 1.0)
        ax.set_ylim(0.0, 1.0)
        ax.set_aspect("equal")
        fig.colorbar(hb[3], ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(output_path, dpi=140)
    plt.close(fig)
    return output_path


def plot_expressive_range_comparison(
    series: Sequence[Tuple[str, Sequence[DungeonMetrics]]],
    output_path: Path,
    *,
    title: str,
) -> Path:
    """Side-by-side generator rows with the same three pairwise heatmaps."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pairs = (
        ("map_linearity", "mission_linearity", "Map Linearity", "Mission Linearity"),
        ("map_linearity", "path_redundancy", "Map Linearity", "Path Redundancy"),
        ("mission_linearity", "path_redundancy", "Mission Linearity", "Path Redundancy"),
    )
    rows = len(series)
    fig, axes = plt.subplots(rows, 3, figsize=(13.4, 4.05 * rows), squeeze=False)
    fig.suptitle(title)
    prepared = []
    for label, metrics in series:
        prepared.append(
            (
                label,
                {
                    "mission_linearity": [m.mission_linearity for m in metrics],
                    "map_linearity": [m.map_linearity for m in metrics],
                    "path_redundancy": [m.path_redundancy for m in metrics],
                },
            )
        )
    # Each metric pairing has its own scale. The redundancy columns are a
    # single occupied row of bins, and that pile must not fade the map-versus-mission column.
    column_max = []
    for xk, yk, _xlabel, _ylabel in pairs:
        peak = 1.0
        for _label, xs in prepared:
            peak = max(peak, _bin_peak(xs[xk], xs[yk]))
        column_max.append(peak)
    images = [None, None, None]
    for row_i, (label, xs) in enumerate(prepared):
        for col_i, (xk, yk, xlabel, ylabel) in enumerate(pairs):
            ax = axes[row_i][col_i]
            if not xs["mission_linearity"]:
                ax.set_axis_off()
                continue
            images[col_i] = ax.hist2d(
                xs[xk],
                xs[yk],
                bins=18,
                range=[[0.0, 1.0], [0.0, 1.0]],
                cmap="viridis",
                cmin=1,
                vmin=1,
                vmax=column_max[col_i],
            )
            ax.set_xlabel(xlabel)
            ax.set_ylabel(ylabel)
            ax.set_xlim(0.0, 1.0)
            ax.set_ylim(0.0, 1.0)
            ax.set_aspect("equal")
            if col_i == 0:
                ax.set_title(label, loc="left", fontsize=11)
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.95))
    fig.subplots_adjust(wspace=0.62, hspace=0.32)
    for col_i, image in enumerate(images):
        if image is None:
            continue
        colorbar = fig.colorbar(image[3], ax=axes[:, col_i], fraction=0.046, pad=0.04)
        colorbar.set_ticks(_scale_ticks(column_max[col_i]))
    fig.savefig(output_path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return output_path


KIND_COLORS = {
    "start": "#81c784",
    "exit": "#ef9a9a",
    "socket": "#ce93d8",
    "lock": "#ffd54f",
    "key": "#4fc3f7",
    "chip": "#bcaaa4",
    "empty room": "#eceff1",
}

# Matches asp_generator.LOCK_COLORS: 1=blue, 2=red, 3=yellow Chip's Challenge tiles.
# Green is reusable (one key opens every green lock) and uses node names green_key / green_lock(I).
KEY_LOCK_FILL = {
    1: "#1e88e5",
    2: "#e53935",
    3: "#fdd835",
}
KEY_LOCK_NAMES = {
    1: "blue",
    2: "red",
    3: "yellow",
}
GREEN_FILL = "#43a047"

# Inches per Chip's Challenge tile when pinning Graphviz nodes to the 32x32 grid.
_SPATIAL_INCH_PER_TILE = 0.42


def write_graphviz_dot(
    graph: AspDungeonGraph,
    output_path: Path,
    placements: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
    *,
    title: str | None = None,
) -> Path:
    """Write a GraphViz DOT file of the mission graph (Smith et al. 2018 style).

    If `placements` maps node names to (center_x, center_y, width, height) in tile
    space (y down), nodes are pinned to the same layout as the generated level.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    exploration = set(graph.exploration)
    spatial = bool(placements)
    if title is None:
        title = "ASP Chip's Challenge dungeon graph"
    subtitle = "edges are room connections"
    if spatial:
        subtitle += "; node positions match the 32x32 level layout"
    caption = f"{title}\\n{subtitle}"
    if spatial:
        half = GRID_SIZE * _SPATIAL_INCH_PER_TILE / 2.0
        full = GRID_SIZE * _SPATIAL_INCH_PER_TILE
        lines = [
            "digraph mission_dungeon {",
            "  graph [",
            "    layout=neato,",
            "    splines=true,",
            '    fontname="Arial",',
            f'    label="{_dot_escape(caption)}",',
            "    labelloc=t,",
            "    pad=0.4,",
            '    bgcolor="white"',
            "  ];",
            '  node [shape=box, style=filled, fontname="Arial", fontsize=9, margin="0.03,0.02"];',
            '  edge [fontname="Arial", fontsize=8];',
            f'  _frame [shape=box, style=dotted, pos="{half:.3f},{half:.3f}!", '
            f'width={full:.3f}, height={full:.3f}, label="", fillcolor="#fafafa", '
            f'color="#b0bec5", penwidth=1.2, fixedsize=true];',
        ]
    else:
        lines = [
            "digraph mission_dungeon {",
            "  rankdir=TB;",
            '  graph [pad=0.5, margin=0.3, nodesep=0.4, ranksep=0.5, fontname="Arial"];',
            '  node [shape=box, style=filled, fontname="Arial", fontsize=12, margin="0.12,0.10"];',
            '  edge [fontname="Arial", fontsize=9];',
            f'  caption [shape=plaintext, style="", fontname="Arial", fontsize=12, label={_html_label(caption)}];',
            '  toppad [shape=point, style=invis, width=0.01, height=0.2, label=""];',
        ]
    for node in graph.nodes:
        kind = graph.kinds.get(node, "")
        color = _fill_color(node, kind)
        text = _display_label(node, kind)
        fontcolor = _label_fontcolor(node, kind)
        if spatial:
            label = '"' + _dot_escape(text) + '"'
        else:
            label = _html_label(text, fontcolor=fontcolor or ("#666666" if node in exploration else None))
        attrs = [
            f"label={label}",
            f'fillcolor="{color}"',
        ]
        if spatial and fontcolor:
            attrs.append(f'fontcolor="{fontcolor}"')
        if node in exploration:
            attrs.append('style="filled,dashed"')
        if kind == "start":
            attrs.append("penwidth=2")
        if kind == "exit":
            attrs.append("peripheries=2")
        if spatial and placements is not None and node in placements:
            cx, cy, width, height = placements[node]
            gx, gy, gw, gh = _graphviz_spatial_box(cx, cy, width, height)
            attrs.extend(
                [
                    f'pos="{gx:.3f},{gy:.3f}!"',
                    f"width={gw:.3f}",
                    f"height={gh:.3f}",
                    "fixedsize=true",
                ]
            )
        lines.append(f"  {_dot_id(node)} [{', '.join(attrs)}];")
    if not spatial:
        lines.append("  toppad -> caption [style=invis];")
        lines.append(f'  caption -> {_dot_id(graph.start_name)} [style=invis];')
    lines.append("")
    for parent, child in graph.paft:
        if parent == child:
            continue
        arrow = ', arrowhead=none' if spatial else ""
        lines.append(f'  {_dot_id(parent)} -> {_dot_id(child)} [color="#616161"{arrow}];')
    lines.append("}")
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def _graphviz_spatial_box(
    center_x: float, center_y: float, width: float, height: float
) -> Tuple[float, float, float, float]:
    """Convert tile-space (y down) room geometry to Graphviz inches (y up)."""
    scale = _SPATIAL_INCH_PER_TILE
    gx = center_x * scale
    gy = (GRID_SIZE - center_y) * scale
    gw = max(0.55, width * scale)
    gh = max(0.40, height * scale)
    return gx, gy, gw, gh


def render_graphviz_png(dot_path: Path, png_path: Path | None = None) -> Path:
    """Render a DOT file to PNG using Graphviz `dot` (or neato when positions are pinned)."""
    import subprocess

    png_path = png_path or dot_path.with_suffix(".png")
    dot_exe = _find_dot()
    if dot_exe is None:
        raise RuntimeError("Graphviz `dot` was not found on PATH")
    png_path.parent.mkdir(parents=True, exist_ok=True)
    engine_args = _graphviz_engine_args(dot_path)
    png_ok = False
    result = None
    for png_format in ("png:cairo", "png"):
        result = subprocess.run(
            [dot_exe, *engine_args, f"-T{png_format}", "-Gpad=1.0", str(dot_path), "-o", str(png_path)],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            png_ok = True
            break
    if not png_ok:
        raise RuntimeError((result.stderr if result else "") or "Graphviz PNG render failed")
    svg_path = png_path.with_suffix(".svg")
    subprocess.run(
        [dot_exe, *engine_args, "-Tsvg", str(dot_path), "-o", str(svg_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return png_path


def _graphviz_engine_args(dot_path: Path) -> List[str]:
    text = dot_path.read_text(encoding="utf-8", errors="replace")[:2000]
    if "layout=neato" in text:
        # Pinned pos="x,y!" values are inches. Do not pass -n; that flag
        # expects points and collapses the layout into a blob.
        return ["-Kneato"]
    return []


def _find_dot() -> str | None:
    import shutil

    found = shutil.which("dot")
    if found:
        return found
    repo_root = Path(__file__).resolve().parents[1]
    for candidate in (
        repo_root / "tools" / "graphviz" / "bin" / "dot.exe",
        Path(r"C:\Program Files\Graphviz\bin\dot.exe"),
        Path(r"C:\Program Files (x86)\Graphviz\bin\dot.exe"),
    ):
        if candidate.exists():
            return str(candidate)
    return None


def _dot_id(name: str) -> str:
    return '"' + _dot_escape(name) + '"'


def _dot_escape(name: str) -> str:
    return name.replace("\\", "\\\\").replace('"', '\\"')


def _html_label(text: str, *, fontcolor: str | None = None) -> str:
    escaped = (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\\n", "<BR/>")
    )
    color_attr = f' COLOR="{fontcolor}"' if fontcolor else ""
    return (
        f'<<TABLE BORDER="0" CELLBORDER="0" CELLPADDING="6" CELLSPACING="0">'
        f"<TR><TD></TD></TR>"
        f"<TR><TD{color_attr}>{escaped}</TD></TR>"
        f"<TR><TD></TD></TR>"
        f"</TABLE>>"
    )


def _node_color_index(node: str) -> int | None:
    if "(" not in node:
        return None
    inner = node[node.find("(") + 1 : node.rfind(")")]
    if inner.isdigit():
        return int(inner)
    return None


def _fill_color(node: str, kind: str) -> str:
    if node == "green_key" or node.startswith("green_lock"):
        return GREEN_FILL
    if kind in {"key", "lock"}:
        index = _node_color_index(node)
        if index in KEY_LOCK_FILL:
            return KEY_LOCK_FILL[index]
    return KIND_COLORS.get(kind, "#eceff1")


def _label_fontcolor(node: str, kind: str) -> str | None:
    if node == "green_key" or node.startswith("green_lock"):
        return "white"
    if kind in {"key", "lock"} and _node_color_index(node) in {1, 2}:
        return "white"
    return None


def _display_label(node: str, kind: str) -> str:
    index = None
    if "(" in node:
        inner = node[node.find("(") + 1 : node.rfind(")")]
        if inner.isdigit():
            index = inner
    if node == "green_key":
        return "green key"
    if node.startswith("green_lock"):
        return f"green lock {index}" if index else "green lock"
    color_name = KEY_LOCK_NAMES.get(int(index), None) if index else None
    if kind == "empty room":
        return f"empty room {index}" if index else "empty room"
    if kind == "chip":
        return f"chip room {index}" if index else "chip room"
    if kind == "key":
        if color_name:
            return f"{color_name} key"
        return f"key room {index}" if index else "key room"
    if kind == "lock":
        if color_name:
            return f"{color_name} lock"
        return f"lock {index}" if index else "lock"
    return kind if kind else node


def plot_mission_graph(
    graph: AspDungeonGraph,
    output_path: Path,
    placements: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
) -> Path:
    spatial = bool(placements)
    if spatial and placements is not None:
        positions = {name: (xywh[0], xywh[1]) for name, xywh in placements.items()}
    else:
        children = _children(graph.paft)
        depth = _depths(children, graph.start_name)
        positions = _layout_positions(children, graph.start_name, depth)
    fig, ax = plt.subplots(figsize=(10, 8))
    if spatial:
        ax.add_patch(
            Rectangle(
                (0, 0),
                GRID_SIZE,
                GRID_SIZE,
                facecolor="#fafafa",
                edgecolor="#b0bec5",
                linewidth=1.2,
                linestyle=":",
                zorder=0,
            )
        )
    for parent, child in graph.paft:
        if parent == child or parent not in positions or child not in positions:
            continue
        x0, y0 = positions[parent]
        x1, y1 = positions[child]
        ax.plot([x0, x1], [y0, y1], color="#888888", linewidth=1.2, zorder=1)
    for node, (x, y) in positions.items():
        kind = graph.kinds.get(node, "")
        color = _fill_color(node, kind)
        fontcolor = _label_fontcolor(node, kind) or "black"
        if spatial and placements is not None and node in placements:
            _cx, _cy, width, height = placements[node]
            ax.add_patch(
                Rectangle(
                    (x - width / 2.0, y - height / 2.0),
                    width,
                    height,
                    facecolor=color,
                    edgecolor="black",
                    linewidth=1.4 if kind in {"start", "exit"} else 1.0,
                    linestyle="--" if node in graph.exploration else "-",
                    zorder=3,
                )
            )
            ax.text(
                x,
                y,
                _display_label(node, kind),
                ha="center",
                va="center",
                fontsize=7,
                color=fontcolor,
                zorder=4,
            )
        else:
            ax.scatter([x], [y], s=220, color=color, zorder=3, edgecolors="black")
            ax.text(x, y + 0.18, _display_label(node, kind), ha="center", va="bottom", fontsize=8)
    if spatial:
        ax.set_xlim(-0.5, GRID_SIZE + 0.5)
        ax.set_ylim(GRID_SIZE + 0.5, -0.5)
        ax.set_aspect("equal")
        ax.set_title("ASP mission graph on the 32x32 level layout")
    else:
        ax.invert_yaxis()
        ax.set_title("ASP mission graph (edges = room connections)")
    ax.set_axis_off()
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=140)
    plt.close(fig)
    return output_path


def write_metrics_table(metrics: Sequence[DungeonMetrics], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["mission_linearity,map_linearity,path_redundancy,graph_size"]
    for row in metrics:
        lines.append(
            f"{row.mission_linearity:.6f},{row.map_linearity:.6f},"
            f"{row.path_redundancy:.6f},{row.graph_size}"
        )
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def summarize_metrics(metrics: Sequence[DungeonMetrics]) -> Dict[str, float]:
    if not metrics:
        return {}
    keys = ("mission_linearity", "map_linearity", "path_redundancy", "graph_size")
    out: Dict[str, float] = {"count": float(len(metrics))}
    for key in keys:
        values = [float(getattr(row, key)) for row in metrics]
        mean = sum(values) / len(values)
        out[f"{key}_mean"] = mean
        out[f"{key}_min"] = min(values)
        out[f"{key}_max"] = max(values)
    return out


def _children(paft: Sequence[Tuple[str, str]]) -> Dict[str, List[str]]:
    children: Dict[str, List[str]] = defaultdict(list)
    for parent, child in paft:
        if parent == child:
            continue
        children[parent].append(child)
    return children


def _shortest_path(children: Dict[str, List[str]], start: str, goal: str) -> List[str]:
    undirected: Dict[str, List[str]] = defaultdict(list)
    for parent, kids in children.items():
        for child in kids:
            undirected[parent].append(child)
            undirected[child].append(parent)
    q = deque([start])
    prev: Dict[str, str | None] = {start: None}
    while q:
        current = q.popleft()
        if current == goal:
            break
        for nxt in undirected.get(current, []):
            if nxt in prev:
                continue
            prev[nxt] = current
            q.append(nxt)
    if goal not in prev:
        return []
    path = [goal]
    while path[-1] != start:
        parent = prev[path[-1]]
        if parent is None:
            break
        path.append(parent)
    path.reverse()
    return path


def _map_linearity(children: Dict[str, List[str]], nodes: Sequence[str]) -> float:
    single = double = triple = 0
    for node in nodes:
        degree = len(children.get(node, []))
        if degree <= 0:
            continue
        if degree == 1:
            single += 1
        elif degree == 2:
            double += 1
        else:
            triple += 1
    denom = single + double + triple
    if denom == 0:
        return 0.0
    return (1.0 * single + 0.5 * double) / denom


def _infer_critical(graph: AspDungeonGraph) -> set[str]:
    return _infer_critical_from_parts(_children(graph.paft), graph.taft, graph.exit_name)


def _infer_critical_from_parts(
    children: Dict[str, List[str]],
    taft: Sequence[Tuple[str, str]],
    exit_name: str,
) -> set[str]:
    parents = {child: parent for parent, kids in children.items() for child in kids}
    critical = {exit_name}
    changed = True
    while changed:
        changed = False
        for child, parent in parents.items():
            if child in critical and parent not in critical:
                critical.add(parent)
                changed = True
        for src, dst in taft:
            if dst in critical and src not in critical:
                critical.add(src)
                changed = True
    return critical


def _depths(children: Dict[str, List[str]], start: str) -> Dict[str, int]:
    depth = {start: 0}
    q = deque([start])
    while q:
        current = q.popleft()
        for nxt in children.get(current, []):
            if nxt in depth:
                continue
            depth[nxt] = depth[current] + 1
            q.append(nxt)
    return depth


def _layout_positions(
    children: Dict[str, List[str]], start: str, depth: Dict[str, int]
) -> Dict[str, Tuple[float, float]]:
    positions: Dict[str, Tuple[float, float]] = {}
    next_leaf = {"x": 0.0}

    def place(node: str) -> float:
        kids = sorted(children.get(node, []))
        if not kids:
            x = next_leaf["x"]
            next_leaf["x"] += 1.0
            positions[node] = (x, float(depth.get(node, 0)))
            return x
        child_xs = [place(child) for child in kids]
        x = sum(child_xs) / len(child_xs)
        positions[node] = (x, float(depth.get(node, 0)))
        return x

    if start in depth:
        place(start)
    for node, level in depth.items():
        if node not in positions:
            positions[node] = (next_leaf["x"], float(level))
            next_leaf["x"] += 1.0
    return positions
