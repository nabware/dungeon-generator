from __future__ import annotations

from collections import defaultdict, deque
from typing import Dict, List, Set, Tuple

from .models import GRID_SIZE, ParsedLevel, RoomGraph, RoomNode, TileGraph, TileNode


BLOCKED_TILE_IDS = {
    0x01,  # Wall
    0x05,  # Invisible wall
    0x1F,  # Real blue wall
    0x2C,  # Hidden wall
}


def build_tile_graph(level: ParsedLevel) -> TileGraph:
    nodes: List[TileNode] = []
    for y in range(GRID_SIZE):
        for x in range(GRID_SIZE):
            node_id = y * GRID_SIZE + x
            neighbors = _neighbor_ids(x, y)
            bottom_tile, top_tile = level.tile_at(x, y)
            nodes.append(
                TileNode(
                    node_id=node_id,
                    x=x,
                    y=y,
                    bottom_tile=bottom_tile,
                    top_tile=top_tile,
                    neighbors=neighbors,
                )
            )
    return TileGraph(width=GRID_SIZE, height=GRID_SIZE, nodes=tuple(nodes))


def build_room_graph(tile_graph: TileGraph) -> RoomGraph:
    nodes_by_id = tile_graph.by_id
    seen: Set[int] = set()
    rooms: List[RoomNode] = []
    room_for_tile: Dict[int, int] = {}
    room_id = 0

    for node in tile_graph.nodes:
        if node.node_id in seen or not _is_walkable(node):
            continue
        room_id += 1
        component = _bfs_component(node.node_id, nodes_by_id, seen)
        for nid in component:
            room_for_tile[nid] = room_id
        rooms.append(RoomNode(room_id=room_id, tile_node_ids=tuple(sorted(component))))

    edges: Dict[int, Set[int]] = defaultdict(set)
    for node in tile_graph.nodes:
        src_room = room_for_tile.get(node.node_id)
        if src_room is None:
            continue
        for n in node.neighbors:
            dst_room = room_for_tile.get(n)
            if dst_room is None or dst_room == src_room:
                continue
            edges[src_room].add(dst_room)
            edges[dst_room].add(src_room)

    frozen_edges = {rid: tuple(sorted(targets)) for rid, targets in edges.items()}
    for room in rooms:
        frozen_edges.setdefault(room.room_id, tuple())
    return RoomGraph(rooms=tuple(rooms), room_edges=frozen_edges)


def _neighbor_ids(x: int, y: int) -> Tuple[int, ...]:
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


def _is_walkable(node: TileNode) -> bool:
    return node.bottom_tile not in BLOCKED_TILE_IDS and node.top_tile not in BLOCKED_TILE_IDS


def _bfs_component(start: int, nodes_by_id: Dict[int, TileNode], seen: Set[int]) -> Set[int]:
    component: Set[int] = set()
    queue = deque([start])
    while queue:
        nid = queue.popleft()
        if nid in seen:
            continue
        seen.add(nid)
        node = nodes_by_id[nid]
        if not _is_walkable(node):
            continue
        component.add(nid)
        for neighbor in node.neighbors:
            if neighbor not in seen:
                queue.append(neighbor)
    return component
