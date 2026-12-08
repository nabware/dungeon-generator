from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from collections import deque
from typing import Dict, List, Sequence, Tuple

from .graph_builder import build_tile_graph
from .models import GRID_SIZE, ParsedLevel
from .solver import build_room_solver_graph

FLOOR_TILE = 0x00
WALL_TILE = 0x01
EXIT_TILE = 0x15
SOCKET_TILE = 0x22
CHIP_TILE = 0x02
PLAYER_TILE = 0x6E  # Chip facing south (default start facing)
BLUE_KEY_TILE = 0x64
RED_KEY_TILE = 0x65
GREEN_KEY_TILE = 0x66
YELLOW_KEY_TILE = 0x67
BLUE_LOCK_TILE = 0x16
RED_LOCK_TILE = 0x17
GREEN_LOCK_TILE = 0x18
YELLOW_LOCK_TILE = 0x19

KEY_TILES = (BLUE_KEY_TILE, RED_KEY_TILE, GREEN_KEY_TILE, YELLOW_KEY_TILE)
LOCK_TILES = (BLUE_LOCK_TILE, RED_LOCK_TILE, GREEN_LOCK_TILE, YELLOW_LOCK_TILE)
KEY_LOCK_PAIRS = (
    (BLUE_KEY_TILE, BLUE_LOCK_TILE),
    (RED_KEY_TILE, RED_LOCK_TILE),
    (YELLOW_KEY_TILE, YELLOW_LOCK_TILE),
)
GREEN_KEY_LOCK = (GREEN_KEY_TILE, GREEN_LOCK_TILE)


@dataclass(frozen=True)
class GeneratedRoom:
    room_id: int
    x: int
    y: int
    width: int
    height: int
    is_exit_room: bool
    tile_node_ids: Tuple[int, ...]


@dataclass(frozen=True)
class GeneratedLayout:
    level: ParsedLevel
    rooms: Tuple[GeneratedRoom, ...]
    room_edges: Dict[int, Tuple[int, ...]]


@dataclass(frozen=True)
class TopologyPlan:
    parent_by_room_id: Dict[int, int]
    edges: Dict[int, Tuple[int, ...]]
    start_room_id: int
    lock_pair: Tuple[int, int] | None
    key_room_id: int | None


def generate_random_room_layout(
    *,
    seed: int | None = None,
    min_rooms: int = 16,
    max_rooms: int = 40,
) -> GeneratedLayout:
    """
    Generate a synthetic 32x32 Chip's Challenge style level:
    - one 1x1 exit room,
    - all other rooms are rectangular and sized 2..5 in each axis,
    - every room is connected to at least one other room in the room graph.
    """
    rng = random.Random(seed)
    target_rooms = rng.randint(min_rooms, max_rooms)

    for _attempt in range(200):
        plan = _build_topology_plan(rng, target_rooms)
        rooms = _place_rooms(rng, target_rooms, plan.parent_by_room_id)
        if len(rooms) < target_rooms:
            continue
        edges = plan.edges
        start_room_id = plan.start_room_id
        if _all_rooms_have_neighbor(rooms, edges):
            try:
                level = _build_level_from_rooms(
                    rng=rng,
                    rooms=rooms,
                    edges=edges,
                    start_room_id=start_room_id,
                    lock_pair=plan.lock_pair,
                    key_room_id=plan.key_room_id,
                )
            except RuntimeError:
                continue
            return GeneratedLayout(level=level, rooms=tuple(rooms), room_edges=edges)

    raise RuntimeError("could not generate a valid room layout with constraints")


def layout_to_artifacts(layout: GeneratedLayout) -> Dict[str, object]:
    tile_graph = build_tile_graph(layout.level)
    room_graph = build_room_solver_graph(layout.level, tile_graph)
    return {
        "level": asdict(layout.level),
        "tile_graph": {
            "width": tile_graph.width,
            "height": tile_graph.height,
            "nodes": [asdict(node) for node in tile_graph.nodes],
        },
        "room_graph": room_graph,
    }


def _build_topology_plan(rng: random.Random, target_rooms: int) -> TopologyPlan:
    if target_rooms < 2:
        raise RuntimeError("topology requires at least 2 rooms")

    non_exit_count = target_rooms - 1
    branch_len = 0
    if non_exit_count >= 3:
        branch_len = rng.randint(1, min(2, non_exit_count - 2))
    backbone_len = non_exit_count - branch_len
    if backbone_len < 1:
        backbone_len = 1
        branch_len = non_exit_count - backbone_len

    # Room ids are deterministic: 1 is exit; remaining ids are generated nodes.
    backbone_ids = list(range(2, 2 + backbone_len))
    branch_ids = list(range(2 + backbone_len, 2 + backbone_len + branch_len))
    start_room_id = backbone_ids[-1]

    parent_by_room_id: Dict[int, int] = {}
    prev = 1
    for rid in backbone_ids:
        parent_by_room_id[rid] = prev
        prev = rid

    lock_pair: Tuple[int, int] | None = None
    key_room_id: int | None = None
    if branch_ids:
        path_nodes = [1, *backbone_ids]
        if len(path_nodes) >= 4:
            # Avoid exit corridor for colored lock: choose from interior backbone edges.
            lock_edge_idx = rng.randint(1, len(path_nodes) - 2)
            lock_pair = (path_nodes[lock_edge_idx], path_nodes[lock_edge_idx + 1])
            origin_idx = rng.randint(lock_edge_idx + 1, len(path_nodes) - 1)
        else:
            origin_idx = len(path_nodes) - 1
        branch_origin = path_nodes[origin_idx]
        prev_branch_parent = branch_origin
        for rid in branch_ids:
            parent_by_room_id[rid] = prev_branch_parent
            prev_branch_parent = rid
        key_room_id = branch_ids[-1]

    adjacency: Dict[int, set[int]] = {rid: set() for rid in range(1, target_rooms + 1)}
    for child, parent in parent_by_room_id.items():
        adjacency[parent].add(child)
        adjacency[child].add(parent)

    edges = {rid: tuple(sorted(neighbors)) for rid, neighbors in adjacency.items()}
    return TopologyPlan(
        parent_by_room_id=parent_by_room_id,
        edges=edges,
        start_room_id=start_room_id,
        lock_pair=lock_pair,
        key_room_id=key_room_id,
    )


def place_tree_rooms(
    rng: random.Random,
    *,
    root_id: int,
    parent_by_room_id: Dict[int, int],
    room_ids: Sequence[int],
    exit_room_ids: Sequence[int],
    sizes: Dict[int, Tuple[int, int]],
) -> List[GeneratedRoom]:
    """Place rooms by walking a parent tree from `root_id` with a one-tile gap."""
    order = _tree_bfs_order(root_id, parent_by_room_id, room_ids)
    rooms: List[GeneratedRoom] = []
    room_by_id: Dict[int, GeneratedRoom] = {}
    exit_set = set(exit_room_ids)

    root_w, root_h = sizes[root_id]
    root_rect = _random_in_bounds_rect(rng, root_w, root_h)
    if root_rect is None:
        return []
    root_x, root_y = root_rect
    root_room = _make_room(root_id, root_x, root_y, root_w, root_h, root_id in exit_set)
    rooms.append(root_room)
    room_by_id[root_id] = root_room

    for room_id in order[1:]:
        parent_id = parent_by_room_id.get(room_id)
        parent = room_by_id.get(parent_id) if parent_id is not None else None
        if parent is None:
            return []
        w, h = sizes[room_id]
        placed = False
        occupancy = _occupancy_from_rooms(rooms)
        for _ in range(160):
            rect = _random_adjacent_rect(rng, parent, w, h)
            if rect is None:
                continue
            x, y = rect
            if _rect_collides_with_padding(occupancy, x, y, w, h, padding=1):
                continue
            room = _make_room(room_id, x, y, w, h, room_id in exit_set)
            rooms.append(room)
            room_by_id[room_id] = room
            placed = True
            break
        if not placed:
            return []
    if len(rooms) != len(order):
        return []
    return rooms


def _place_rooms(
    rng: random.Random, target_rooms: int, parent_by_room_id: Dict[int, int]
) -> List[GeneratedRoom]:
    rooms: List[GeneratedRoom] = []
    room_id = 1

    exit_x = rng.randrange(1, GRID_SIZE - 1)
    exit_y = rng.randrange(1, GRID_SIZE - 1)
    rooms.append(
        _make_room(room_id, exit_x, exit_y, 1, 1, True)
    )
    room_id += 1

    # Backbone-friendly placement: each new room is placed adjacent to the previous
    # room with a one-tile gap, so connections are short and corridor-free.
    failed_placements = 0
    room_by_id = {room.room_id: room for room in rooms}
    while len(rooms) < target_rooms:
        next_room_id = len(rooms) + 1
        parent_id = parent_by_room_id.get(next_room_id, next_room_id - 1)
        parent = room_by_id.get(parent_id)
        if parent is None:
            break
        w = rng.randint(2, 5)
        h = rng.randint(2, 5)
        placed = False
        occupancy = _occupancy_from_rooms(rooms)
        for _ in range(120):
            rect = _random_adjacent_rect(rng, parent, w, h)
            if rect is None:
                continue
            x, y = rect
            if _rect_collides_with_padding(occupancy, x, y, w, h, padding=1):
                continue
            rooms.append(_make_room(next_room_id, x, y, w, h, False))
            room_by_id[next_room_id] = rooms[-1]
            placed = True
            break

        if not placed:
            failed_placements += 1
            if failed_placements > target_rooms * 20:
                break
            continue
        failed_placements = 0

    return rooms


def _make_room(room_id: int, x: int, y: int, w: int, h: int, is_exit: bool) -> GeneratedRoom:
    tile_ids = tuple((yy * GRID_SIZE + xx) for yy in range(y, y + h) for xx in range(x, x + w))
    return GeneratedRoom(
        room_id=room_id,
        x=x,
        y=y,
        width=w,
        height=h,
        is_exit_room=is_exit,
        tile_node_ids=tile_ids,
    )


def _tree_bfs_order(
    root_id: int, parent_by_room_id: Dict[int, int], room_ids: Sequence[int]
) -> List[int]:
    children: Dict[int, List[int]] = {rid: [] for rid in room_ids}
    for child, parent in parent_by_room_id.items():
        if child == parent:
            continue
        children.setdefault(parent, []).append(child)
        children.setdefault(child, [])
    order: List[int] = []
    seen = {root_id}
    q = deque([root_id])
    while q:
        current = q.popleft()
        order.append(current)
        for nxt in children.get(current, []):
            if nxt in seen:
                continue
            seen.add(nxt)
            q.append(nxt)
    return order


def _random_in_bounds_rect(rng: random.Random, w: int, h: int) -> Tuple[int, int] | None:
    max_x = GRID_SIZE - 2 - w
    max_y = GRID_SIZE - 2 - h
    if max_x < 1 or max_y < 1:
        return None
    return rng.randint(1, max_x), rng.randint(1, max_y)


def _random_adjacent_rect(
    rng: random.Random, parent: GeneratedRoom, w: int, h: int
) -> Tuple[int, int] | None:
    side = rng.choice(("left", "right", "up", "down"))
    if side == "left":
        x = parent.x - 1 - w
        y_min = parent.y - h + 1
        y_max = parent.y + parent.height - 1
        if y_min > y_max:
            return None
        y = rng.randint(y_min, y_max)
    elif side == "right":
        x = parent.x + parent.width + 1
        y_min = parent.y - h + 1
        y_max = parent.y + parent.height - 1
        if y_min > y_max:
            return None
        y = rng.randint(y_min, y_max)
    elif side == "up":
        y = parent.y - 1 - h
        x_min = parent.x - w + 1
        x_max = parent.x + parent.width - 1
        if x_min > x_max:
            return None
        x = rng.randint(x_min, x_max)
    else:
        y = parent.y + parent.height + 1
        x_min = parent.x - w + 1
        x_max = parent.x + parent.width - 1
        if x_min > x_max:
            return None
        x = rng.randint(x_min, x_max)

    if x < 1 or y < 1 or x + w >= GRID_SIZE - 1 or y + h >= GRID_SIZE - 1:
        return None
    return x, y


def _build_level_from_rooms(
    rng: random.Random,
    rooms: Sequence[GeneratedRoom],
    edges: Dict[int, Tuple[int, ...]],
    start_room_id: int,
    lock_pair: Tuple[int, int] | None,
    key_room_id: int | None,
) -> ParsedLevel:
    bottom = [WALL_TILE] * (GRID_SIZE * GRID_SIZE)
    top = [0x00] * (GRID_SIZE * GRID_SIZE)

    room_by_id = {room.room_id: room for room in rooms}
    room_tile_set_by_id = {room.room_id: set(room.tile_node_ids) for room in rooms}
    for room in rooms:
        for tile_id in room.tile_node_ids:
            bottom[tile_id] = FLOOR_TILE

    carved_pairs: set[Tuple[int, int]] = set()
    corridor_tiles_by_pair: Dict[Tuple[int, int], Tuple[int, ...]] = {}
    for room_id, neighbors in edges.items():
        for neighbor_id in neighbors:
            pair = (min(room_id, neighbor_id), max(room_id, neighbor_id))
            if pair in carved_pairs:
                continue
            carved_pairs.add(pair)
            carved = _carve_short_connector(
                rng, bottom, room_by_id[pair[0]], room_by_id[pair[1]]
            )
            if carved is None:
                raise RuntimeError("failed to carve short connector between adjacent rooms")
            doorway_a, doorway_b, carved_tile_ids = carved
            doorway_tiles_by_room = {
                pair[0]: doorway_a[1] * GRID_SIZE + doorway_a[0],
                pair[1]: doorway_b[1] * GRID_SIZE + doorway_b[0],
            }
            corridor_tile_ids = tuple(
                tile_id
                for tile_id in carved_tile_ids
                if tile_id not in room_tile_set_by_id[pair[0]]
                and tile_id not in room_tile_set_by_id[pair[1]]
                and tile_id not in doorway_tiles_by_room.values()
            )
            if not corridor_tile_ids:
                # Extremely short corridor: allow doorway endpoints as fallback lock spots.
                corridor_tile_ids = tuple(doorway_tiles_by_room.values())
            corridor_tiles_by_pair[pair] = corridor_tile_ids

    exit_room = next(room for room in rooms if room.is_exit_room)
    exit_tile = exit_room.tile_node_ids[0]
    bottom[exit_tile] = EXIT_TILE

    # Place a socket (chip lock) at one entrance tile adjacent to the 1x1 exit room.
    entrance_candidates = [
        nid
        for nid in _neighbors_of_node(exit_tile)
        if bottom[nid] == FLOOR_TILE
    ]
    if entrance_candidates:
        socket_tile = rng.choice(entrance_candidates)
        bottom[socket_tile] = SOCKET_TILE
    else:
        socket_tile = None

    non_exit_rooms = [room for room in rooms if not room.is_exit_room]
    start_tile = None
    start_room = next((room for room in non_exit_rooms if room.room_id == start_room_id), None)
    if start_room is None and non_exit_rooms:
        start_room = rng.choice(non_exit_rooms)
    if start_room is not None:
        start_tile = rng.choice(start_room.tile_node_ids)
        top[start_tile] = PLAYER_TILE

    total_chips = 0
    for room in non_exit_rooms:
        chip_count = 1
        candidates = [
            tile_id
            for tile_id in room.tile_node_ids
            if tile_id != start_tile and tile_id != socket_tile and top[tile_id] == 0x00 and bottom[tile_id] == FLOOR_TILE
        ]
        if not candidates:
            continue
        rng.shuffle(candidates)
        placed = 0
        for tile_id in candidates:
            top[tile_id] = CHIP_TILE
            total_chips += 1
            placed += 1
            if placed >= chip_count:
                break

    placement_forbidden = {t for t in (start_tile, socket_tile, exit_tile) if t is not None}
    _place_branch_lock_and_key(
        rng=rng,
        bottom=bottom,
        top=top,
        room_by_id=room_by_id,
        corridor_tiles_by_pair=corridor_tiles_by_pair,
        lock_pair=lock_pair,
        key_room_id=key_room_id,
        forbidden_tiles=placement_forbidden,
    )

    return ParsedLevel(
        set_id="RANDOM",
        level_number=1,
        level_index=1,
        dat_path="generated",
        title="Random Room Layout",
        time_limit=0,
        chips_required=total_chips,
        bottom_layer=tuple(bottom),
        top_layer=tuple(top),
        metadata={"seed": str(rng.randrange(0, 1_000_000_000))},
    )


def _carve_short_connector(
    rng: random.Random, bottom: List[int], room_a: GeneratedRoom, room_b: GeneratedRoom
) -> Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, ...]] | None:
    bridge = _find_single_gap_bridge(room_a, room_b)
    if bridge is None:
        return None
    doorway_a, doorway_b, bridge_xy = bridge
    bridge_id = bridge_xy[1] * GRID_SIZE + bridge_xy[0]
    bottom[bridge_id] = FLOOR_TILE
    return doorway_a, doorway_b, (bridge_id,)


def _carve_horiz(bottom: List[int], x0: int, x1: int, y: int) -> List[int]:
    lo, hi = sorted((x0, x1))
    carved: List[int] = []
    for x in range(lo, hi + 1):
        tile_id = y * GRID_SIZE + x
        bottom[tile_id] = FLOOR_TILE
        carved.append(tile_id)
    return carved


def _carve_vert(bottom: List[int], y0: int, y1: int, x: int) -> List[int]:
    lo, hi = sorted((y0, y1))
    carved: List[int] = []
    for y in range(lo, hi + 1):
        tile_id = y * GRID_SIZE + x
        bottom[tile_id] = FLOOR_TILE
        carved.append(tile_id)
    return carved


def _random_point_in_room(rng: random.Random, room: GeneratedRoom) -> Tuple[int, int]:
    x = rng.randint(room.x, room.x + room.width - 1)
    y = rng.randint(room.y, room.y + room.height - 1)
    return x, y


def _doorway_candidates_toward_room(
    source_room: GeneratedRoom, target_room: GeneratedRoom
) -> List[Tuple[int, int]]:
    sx, sy = _room_center_x(source_room), _room_center_y(source_room)
    tx, ty = _room_center_x(target_room), _room_center_y(target_room)
    dx = tx - sx
    dy = ty - sy

    all_edge_candidates: List[Tuple[int, int]] = []
    if abs(dx) >= abs(dy):
        if dx >= 0:
            x = source_room.x + source_room.width - 1
        else:
            x = source_room.x
        for y in range(source_room.y, source_room.y + source_room.height):
            all_edge_candidates.append((x, y))
    else:
        if dy >= 0:
            y = source_room.y + source_room.height - 1
        else:
            y = source_room.y
        for x in range(source_room.x, source_room.x + source_room.width):
            all_edge_candidates.append((x, y))

    non_corner_candidates = [p for p in all_edge_candidates if not _is_room_corner(p[0], p[1], source_room)]
    return non_corner_candidates if non_corner_candidates else all_edge_candidates


def _find_single_gap_bridge(
    room_a: GeneratedRoom, room_b: GeneratedRoom
) -> Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, int]] | None:
    # room_b to the right of room_a with one-tile gap
    if room_a.x + room_a.width + 1 == room_b.x:
        y0 = max(room_a.y, room_b.y)
        y1 = min(room_a.y + room_a.height - 1, room_b.y + room_b.height - 1)
        if y0 <= y1:
            y = (y0 + y1) // 2
            return (room_a.x + room_a.width - 1, y), (room_b.x, y), (room_a.x + room_a.width, y)
    if room_b.x + room_b.width + 1 == room_a.x:
        y0 = max(room_a.y, room_b.y)
        y1 = min(room_a.y + room_a.height - 1, room_b.y + room_b.height - 1)
        if y0 <= y1:
            y = (y0 + y1) // 2
            return (room_a.x, y), (room_b.x + room_b.width - 1, y), (room_a.x - 1, y)

    # room_b below room_a with one-tile gap
    if room_a.y + room_a.height + 1 == room_b.y:
        x0 = max(room_a.x, room_b.x)
        x1 = min(room_a.x + room_a.width - 1, room_b.x + room_b.width - 1)
        if x0 <= x1:
            x = (x0 + x1) // 2
            return (x, room_a.y + room_a.height - 1), (x, room_b.y), (x, room_a.y + room_a.height)
    if room_b.y + room_b.height + 1 == room_a.y:
        x0 = max(room_a.x, room_b.x)
        x1 = min(room_a.x + room_a.width - 1, room_b.x + room_b.width - 1)
        if x0 <= x1:
            x = (x0 + x1) // 2
            return (x, room_a.y), (x, room_b.y + room_b.height - 1), (x, room_a.y - 1)

    return None


def _is_room_corner(x: int, y: int, room: GeneratedRoom) -> bool:
    left = room.x
    right = room.x + room.width - 1
    top = room.y
    bottom = room.y + room.height - 1
    return (x == left or x == right) and (y == top or y == bottom)


def _room_center_x(room: GeneratedRoom) -> int:
    return room.x + (room.width // 2)


def _room_center_y(room: GeneratedRoom) -> int:
    return room.y + (room.height // 2)


def _rect_overlaps(
    ax: int, ay: int, aw: int, ah: int, bx: int, by: int, bw: int, bh: int
) -> bool:
    return not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)


def _occupancy_from_rooms(rooms: Sequence[GeneratedRoom]) -> List[bool]:
    occupied = [False] * (GRID_SIZE * GRID_SIZE)
    for room in rooms:
        for tile_id in room.tile_node_ids:
            occupied[tile_id] = True
    return occupied


def _rect_collides_with_padding(
    occupancy: Sequence[bool], x: int, y: int, w: int, h: int, padding: int
) -> bool:
    y0 = max(0, y - padding)
    y1 = min(GRID_SIZE - 1, y + h - 1 + padding)
    x0 = max(0, x - padding)
    x1 = min(GRID_SIZE - 1, x + w - 1 + padding)
    for yy in range(y0, y1 + 1):
        row = yy * GRID_SIZE
        for xx in range(x0, x1 + 1):
            if occupancy[row + xx]:
                return True
    return False


def _all_rooms_have_neighbor(
    rooms: Sequence[GeneratedRoom], edges: Dict[int, Tuple[int, ...]]
) -> bool:
    if len(rooms) <= 1:
        return True
    exit_room = next((room for room in rooms if room.is_exit_room), None)
    if exit_room is not None and len(edges.get(exit_room.room_id, ())) != 1:
        return False
    return all(len(edges.get(room.room_id, ())) > 0 for room in rooms)


def _neighbors_of_node(node_id: int) -> Tuple[int, ...]:
    x = node_id % GRID_SIZE
    y = node_id // GRID_SIZE
    out: List[int] = []
    if x > 0:
        out.append(y * GRID_SIZE + (x - 1))
    if x < GRID_SIZE - 1:
        out.append(y * GRID_SIZE + (x + 1))
    if y > 0:
        out.append((y - 1) * GRID_SIZE + x)
    if y < GRID_SIZE - 1:
        out.append((y + 1) * GRID_SIZE + x)
    return tuple(out)


def _place_bfs_keys_and_locks(
    *,
    rng: random.Random,
    bottom: List[int],
    top: List[int],
    rooms: Sequence[GeneratedRoom],
    edges: Dict[int, Tuple[int, ...]],
    corridor_tiles_by_pair: Dict[Tuple[int, int], Tuple[int, ...]],
    exit_room_id: int,
    forbidden_tiles: set[int],
) -> None:
    room_by_id = {room.room_id: room for room in rooms}
    discover_order: List[int] = []
    parent_of: Dict[int, int] = {}
    seen = {exit_room_id}
    q = deque([exit_room_id])
    while q:
        current = q.popleft()
        discover_order.append(current)
        for nxt in edges.get(current, ()):
            if nxt in seen:
                continue
            seen.add(nxt)
            parent_of[nxt] = current
            q.append(nxt)

    order_index = {room_id: i for i, room_id in enumerate(discover_order)}
    lock_to_key = {lock: key for key, lock in KEY_LOCK_PAIRS}
    placed_locks: List[Tuple[int, int]] = []  # (lock_tile_id, frontier_room_id)

    # Pass 1: BFS frontier locks on corridors between parent->child.
    for child_room in discover_order:
        parent_room = parent_of.get(child_room)
        if parent_room is None:
            continue
        if exit_room_id in (parent_room, child_room):
            continue
        pair = (min(parent_room, child_room), max(parent_room, child_room))
        corridor_tiles = corridor_tiles_by_pair.get(pair, ())
        if not corridor_tiles:
            continue
        lock_candidates = [
            tile_id
            for tile_id in corridor_tiles
            if tile_id not in forbidden_tiles
            and bottom[tile_id] == FLOOR_TILE
            and top[tile_id] == 0x00
            and not _is_adjacent_to_any_lock(bottom, tile_id)
        ]
        if not lock_candidates:
            continue
        _key_tile, lock_tile = rng.choice(KEY_LOCK_PAIRS)
        chosen_tile = rng.choice(lock_candidates)
        bottom[chosen_tile] = lock_tile
        forbidden_tiles.add(chosen_tile)
        placed_locks.append((lock_tile, parent_room))

    # Pass 2: place corresponding keys in rooms reachable before each lock.
    for lock_tile, frontier_room in placed_locks:
        key_tile = lock_to_key[lock_tile]
        frontier_idx = order_index.get(frontier_room, -1)
        eligible_room_ids = [
            room_id
            for room_id in discover_order
            if room_id != exit_room_id and order_index[room_id] <= frontier_idx
        ]
        rng.shuffle(eligible_room_ids)
        placed = False
        for room_id in eligible_room_ids:
            room = room_by_id.get(room_id)
            if room is None:
                continue
            key_candidates = [
                tile_id
                for tile_id in room.tile_node_ids
                if tile_id not in forbidden_tiles and bottom[tile_id] == FLOOR_TILE and top[tile_id] == 0x00
            ]
            if not key_candidates:
                continue
            chosen_tile = rng.choice(key_candidates)
            top[chosen_tile] = key_tile
            forbidden_tiles.add(chosen_tile)
            placed = True
            break
        if not placed:
            # No valid spot left for this key; leave the lock as-is.
            continue


def _is_adjacent_to_any_lock(bottom: List[int], tile_id: int) -> bool:
    for neighbor in _neighbors_of_node(tile_id):
        if bottom[neighbor] in LOCK_TILES or bottom[neighbor] == SOCKET_TILE:
            return True
    return False


def _place_branch_lock_and_key(
    *,
    rng: random.Random,
    bottom: List[int],
    top: List[int],
    room_by_id: Dict[int, GeneratedRoom],
    corridor_tiles_by_pair: Dict[Tuple[int, int], Tuple[int, ...]],
    lock_pair: Tuple[int, int] | None,
    key_room_id: int | None,
    forbidden_tiles: set[int],
) -> None:
    if lock_pair is None or key_room_id is None:
        return
    pair = (min(lock_pair[0], lock_pair[1]), max(lock_pair[0], lock_pair[1]))
    corridor_tiles = corridor_tiles_by_pair.get(pair, ())
    if not corridor_tiles:
        return

    key_tile, lock_tile = rng.choice(KEY_LOCK_PAIRS)
    lock_candidates = [
        tile_id
        for tile_id in corridor_tiles
        if tile_id not in forbidden_tiles
        and bottom[tile_id] == FLOOR_TILE
        and top[tile_id] == 0x00
        and not _is_adjacent_to_any_lock(bottom, tile_id)
    ]
    if not lock_candidates:
        return
    chosen_lock_tile = rng.choice(lock_candidates)
    bottom[chosen_lock_tile] = lock_tile
    forbidden_tiles.add(chosen_lock_tile)

    key_room = room_by_id.get(key_room_id)
    if key_room is None:
        return
    key_candidates = [
        tile_id
        for tile_id in key_room.tile_node_ids
        if tile_id not in forbidden_tiles and bottom[tile_id] == FLOOR_TILE and top[tile_id] == 0x00
    ]
    if not key_candidates:
        return
    top[rng.choice(key_candidates)] = key_tile
