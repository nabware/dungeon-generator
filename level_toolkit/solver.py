from __future__ import annotations

import time
import json
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Deque, Dict, List, Optional, Set, Tuple

from .models import ParsedLevel, TileGraph

CHIP_TILES = {0x02, 0x20}
EXIT_TILES = {0x15}
SOCKET_TILES = {0x21, 0x22}
WALL_TILES = {0x01, 0x05, 0x1F, 0x2C}
HAZARD_TILES = {0x03, 0x04, 0x29, 0x2A, 0x30}

KEY_TILE_TO_INDEX = {0x64: 0, 0x65: 1, 0x66: 2, 0x67: 3}
LOCK_TILE_TO_INDEX = {0x16: 0, 0x17: 1, 0x18: 2, 0x19: 3}
GREEN_KEY_INDEX = 2
PLAYER_TILES = {0x6C, 0x6D, 0x6E, 0x6F}


@dataclass(frozen=True)
class SolverStats:
    solver_kind: str
    solved: bool
    total_state_space_upper_bound: int
    explored_states: int
    reachable_paths: int
    winnable_paths: int
    expanded_states: int
    transitions: int
    max_frontier: int
    shortest_path_length: Optional[int]
    elapsed_ms: float
    winning_state_count: int
    states_that_can_still_win: int
    dead_end_states: int
    all_reachable_states_can_win: bool


TileState = Tuple[int, int, int, int, int, int, int, int]
RoomState = Tuple[int, int, int, int, int, int, int, int]


@dataclass(frozen=True)
class RoomSummary:
    room_id: int
    tile_ids: Tuple[int, ...]
    chip_gain: int
    key_gain_blue: int
    key_gain_red: int
    key_gain_green: int
    key_gain_yellow: int
    has_exit: bool


@dataclass(frozen=True)
class GateEdge:
    gate_id: int
    src_room: int
    dst_room: int
    lock_color_idx: Optional[int]
    requires_socket_open: bool


def solve_level_bfs_tile(level: ParsedLevel, tile_graph: TileGraph) -> SolverStats:
    start = time.perf_counter()
    item_bit_for_node = _build_collectible_index(level, tile_graph)
    start_node = _find_start_node(level, tile_graph)
    if start_node is None:
        raise RuntimeError("solver could not locate player start tile")

    initial_state: TileState = (start_node, level.chips_required, 0, 0, 0, 0, 0, 0)
    queue: Deque[TileState] = deque([initial_state])
    distance: Dict[TileState, int] = {initial_state: 0}
    shortest_path_count: Dict[TileState, int] = {initial_state: 1}
    predecessor_map: Dict[TileState, List[TileState]] = {}
    winners: List[TileState] = []
    expanded_states = 0
    transitions = 0
    max_frontier = 1

    while queue:
        state = queue.popleft()
        expanded_states += 1
        for neighbor in tile_graph.by_id[state[0]].neighbors:
            transitions += 1
            nxt = _try_tile_transition(level, state, neighbor, item_bit_for_node)
            if nxt is None:
                continue
            if nxt in distance:
                if distance[nxt] == distance[state] + 1:
                    shortest_path_count[nxt] += shortest_path_count[state]
                predecessor_map.setdefault(nxt, []).append(state)
                continue
            distance[nxt] = distance[state] + 1
            shortest_path_count[nxt] = shortest_path_count[state]
            predecessor_map.setdefault(nxt, []).append(state)
            queue.append(nxt)
            if _is_winning_state_tile(level, nxt):
                winners.append(nxt)
        max_frontier = max(max_frontier, len(queue))

    return _finalize_stats(
        solver_kind="tile",
        level=level,
        reachable_states=set(distance.keys()),
        winners=winners,
        predecessor_map=predecessor_map,
        distance=distance,
        shortest_path_count=shortest_path_count,
        expanded_states=expanded_states,
        transitions=transitions,
        max_frontier=max_frontier,
        elapsed_ms=(time.perf_counter() - start) * 1000.0,
        total_state_space_upper_bound=_estimate_tile_state_space_upper_bound(
            level, tile_graph, item_bit_for_node
        ),
    )


def solve_level_bfs_room(level: ParsedLevel, tile_graph: TileGraph) -> SolverStats:
    model = _build_room_model(level, tile_graph)
    if model is None:
        raise RuntimeError("solver could not build a room model for this level")
    return solve_level_bfs_room_from_model(level, model)


def solve_level_bfs_room_from_model(level: ParsedLevel, model: Dict[str, object]) -> SolverStats:
    start = time.perf_counter()
    start_room = model["start_room"]
    room_bit_by_id: Dict[int, int] = model["room_bit_by_id"]
    initial_state = _collect_room_items(
        (start_room, level.chips_required, 0, 0, 0, 0, 0, 0),
        model["rooms_by_id"][start_room],
        room_bit_by_id,
    )
    queue: Deque[RoomState] = deque([initial_state])
    distance: Dict[RoomState, int] = {initial_state: 0}
    shortest_path_count: Dict[RoomState, int] = {initial_state: 1}
    predecessor_map: Dict[RoomState, List[RoomState]] = {}
    winners: List[RoomState] = []
    expanded_states = 0
    transitions = 0
    max_frontier = 1

    while queue:
        state = queue.popleft()
        expanded_states += 1
        for edge in model["edges_from_room"].get(state[0], ()):
            transitions += 1
            nxt = _try_room_transition(state, edge, model, room_bit_by_id)
            if nxt is None:
                continue
            if nxt in distance:
                if distance[nxt] == distance[state] + 1:
                    shortest_path_count[nxt] += shortest_path_count[state]
                predecessor_map.setdefault(nxt, []).append(state)
                continue
            distance[nxt] = distance[state] + 1
            shortest_path_count[nxt] = shortest_path_count[state]
            predecessor_map.setdefault(nxt, []).append(state)
            queue.append(nxt)
            if _is_winning_state_room(nxt, model["rooms_by_id"]):
                winners.append(nxt)
        max_frontier = max(max_frontier, len(queue))

    return _finalize_stats(
        solver_kind="room",
        level=level,
        reachable_states=set(distance.keys()),
        winners=winners,
        predecessor_map=predecessor_map,
        distance=distance,
        shortest_path_count=shortest_path_count,
        expanded_states=expanded_states,
        transitions=transitions,
        max_frontier=max_frontier,
        elapsed_ms=(time.perf_counter() - start) * 1000.0,
        total_state_space_upper_bound=_estimate_total_state_space_upper_bound(model, level),
    )


def solve_level_bfs(level: ParsedLevel, tile_graph: TileGraph) -> SolverStats:
    return solve_level_bfs_room(level, tile_graph)


def build_room_solver_graph(level: ParsedLevel, tile_graph: TileGraph) -> Dict[str, object]:
    model = _build_room_model(level, tile_graph)
    if model is None:
        raise RuntimeError("solver could not build a room model for this level")

    rooms = [asdict(model["rooms_by_id"][rid]) for rid in sorted(model["rooms_by_id"])]
    edges: List[Dict[str, object]] = []
    for room_id in sorted(model["edges_from_room"]):
        for edge in model["edges_from_room"][room_id]:
            edges.append(asdict(edge))

    return {
        "start_room": model["start_room"],
        "gate_count": model["gate_count"],
        "key_counts": model["key_counts"],
        "room_bit_by_id": model["room_bit_by_id"],
        "rooms": rooms,
        "edges": edges,
    }


def load_tile_graph_artifact(tile_graph_json_path: Path) -> Tuple[ParsedLevel, TileGraph]:
    """
    Load the `tile_graph.json` artifact created by `render_level.py`.
    """
    raw = json.loads(tile_graph_json_path.read_text(encoding="utf-8"))
    level_raw = raw["level"]
    tile_raw = raw["tile_graph"]

    from .models import TileNode

    parsed = ParsedLevel(
        set_id=level_raw["set_id"],
        level_number=int(level_raw["level_number"]),
        level_index=int(level_raw["level_index"]),
        dat_path=level_raw.get("dat_path", ""),
        title=level_raw.get("title", ""),
        time_limit=int(level_raw.get("time_limit", 0)),
        chips_required=int(level_raw.get("chips_required", 0)),
        bottom_layer=tuple(level_raw["bottom_layer"]),
        top_layer=tuple(level_raw["top_layer"]),
        metadata=level_raw.get("metadata", {}),
    )

    nodes: List[TileNode] = []
    for n in tile_raw["nodes"]:
        nodes.append(
            TileNode(
                node_id=int(n["node_id"]),
                x=int(n["x"]),
                y=int(n["y"]),
                bottom_tile=int(n["bottom_tile"]),
                top_tile=int(n["top_tile"]),
                neighbors=tuple(int(x) for x in n["neighbors"]),
            )
        )

    tile_graph = TileGraph(
        width=int(tile_raw["width"]),
        height=int(tile_raw["height"]),
        nodes=tuple(nodes),
    )
    return parsed, tile_graph


def load_room_graph_artifact(room_graph_json_path: Path) -> Dict[str, object]:
    """
    Load the `room_graph.json` artifact created by `render_level.py` for the solver.
    """
    raw = json.loads(room_graph_json_path.read_text(encoding="utf-8"))

    rooms_by_id: Dict[int, RoomSummary] = {
        int(r["room_id"]): RoomSummary(
            room_id=int(r["room_id"]),
            tile_ids=tuple(int(x) for x in r["tile_ids"]),
            chip_gain=int(r["chip_gain"]),
            key_gain_blue=int(r["key_gain_blue"]),
            key_gain_red=int(r["key_gain_red"]),
            key_gain_green=int(r["key_gain_green"]),
            key_gain_yellow=int(r["key_gain_yellow"]),
            has_exit=bool(r["has_exit"]),
        )
        for r in raw["rooms"]
    }

    room_bit_by_id: Dict[int, int] = {int(k): int(v) for k, v in raw["room_bit_by_id"].items()}

    edges_from_room: Dict[int, List[GateEdge]] = {}
    for e in raw["edges"]:
        edge = GateEdge(
            gate_id=int(e["gate_id"]),
            src_room=int(e["src_room"]),
            dst_room=int(e["dst_room"]),
            lock_color_idx=e["lock_color_idx"],
            requires_socket_open=bool(e["requires_socket_open"]),
        )
        edges_from_room.setdefault(edge.src_room, []).append(edge)

    return {
        "start_room": int(raw["start_room"]),
        "gate_count": int(raw["gate_count"]),
        "key_counts": list(raw["key_counts"]),
        "room_bit_by_id": room_bit_by_id,
        "rooms_by_id": rooms_by_id,
        "edges_from_room": {rid: tuple(edges) for rid, edges in edges_from_room.items()},
    }


def _finalize_stats(
    solver_kind: str,
    level: ParsedLevel,
    reachable_states: Set[Tuple[int, ...]],
    winners: List[Tuple[int, ...]],
    predecessor_map: Dict[Tuple[int, ...], List[Tuple[int, ...]]],
    distance: Dict[Tuple[int, ...], int],
    shortest_path_count: Dict[Tuple[int, ...], int],
    expanded_states: int,
    transitions: int,
    max_frontier: int,
    elapsed_ms: float,
    total_state_space_upper_bound: int,
) -> SolverStats:
    shortest = min((distance[w] for w in winners), default=None)
    winnable_paths = (
        sum(shortest_path_count[w] for w in winners if distance[w] == shortest)
        if shortest is not None
        else 0
    )
    can_win = _states_with_path_to_win(predecessor_map, winners)
    dead_end_states = len(reachable_states - can_win)
    return SolverStats(
        solver_kind=solver_kind,
        solved=bool(winners),
        total_state_space_upper_bound=total_state_space_upper_bound,
        explored_states=len(reachable_states),
        reachable_paths=sum(shortest_path_count.values()),
        winnable_paths=winnable_paths,
        expanded_states=expanded_states,
        transitions=transitions,
        max_frontier=max_frontier,
        shortest_path_length=shortest,
        elapsed_ms=elapsed_ms,
        winning_state_count=len(winners),
        states_that_can_still_win=len(can_win),
        dead_end_states=dead_end_states,
        all_reachable_states_can_win=(dead_end_states == 0),
    )


def _build_collectible_index(level: ParsedLevel, tile_graph: TileGraph) -> Dict[int, int]:
    item_bit_for_node: Dict[int, int] = {}
    bit = 0
    for node in tile_graph.nodes:
        bottom, top = level.bottom_layer[node.node_id], level.top_layer[node.node_id]
        if (bottom in CHIP_TILES or top in CHIP_TILES) or (
            bottom in KEY_TILE_TO_INDEX or top in KEY_TILE_TO_INDEX
        ):
            item_bit_for_node[node.node_id] = bit
            bit += 1
    return item_bit_for_node


def _find_start_node(level: ParsedLevel, tile_graph: TileGraph) -> Optional[int]:
    for node in tile_graph.nodes:
        bottom, top = level.bottom_layer[node.node_id], level.top_layer[node.node_id]
        if bottom in PLAYER_TILES or top in PLAYER_TILES:
            return node.node_id
    return None


def _try_tile_transition(
    level: ParsedLevel,
    state: TileState,
    neighbor_node: int,
    item_bit_for_node: Dict[int, int],
) -> Optional[TileState]:
    _pos, chips_remaining, key_b, key_r, key_g, key_y, collected_mask, opened_mask = state
    keys = [key_b, key_r, key_g, key_y]
    bottom, top = level.bottom_layer[neighbor_node], level.top_layer[neighbor_node]

    if bottom in WALL_TILES or top in WALL_TILES:
        return None
    if bottom in HAZARD_TILES or top in HAZARD_TILES:
        return None

    for lock_tile, idx in LOCK_TILE_TO_INDEX.items():
        if bottom != lock_tile and top != lock_tile:
            continue
        lock_bit = 1 << neighbor_node
        if opened_mask & lock_bit:
            break
        if keys[idx] <= 0:
            return None
        if idx != GREEN_KEY_INDEX:
            keys[idx] -= 1
        opened_mask |= lock_bit
        break

    if (bottom in SOCKET_TILES or top in SOCKET_TILES) and chips_remaining > 0:
        return None

    item_bit_index = item_bit_for_node.get(neighbor_node)
    if item_bit_index is not None:
        bit = 1 << item_bit_index
        if not (collected_mask & bit):
            collected_mask |= bit
            if chips_remaining > 0 and (bottom in CHIP_TILES or top in CHIP_TILES):
                chips_remaining -= 1
            for key_tile, idx in KEY_TILE_TO_INDEX.items():
                if bottom == key_tile or top == key_tile:
                    keys[idx] += 1

    return (
        neighbor_node,
        chips_remaining,
        keys[0],
        keys[1],
        keys[2],
        keys[3],
        collected_mask,
        opened_mask,
    )


def _is_winning_state_tile(level: ParsedLevel, state: TileState) -> bool:
    node = state[0]
    chips_remaining = state[1]
    bottom, top = level.bottom_layer[node], level.top_layer[node]
    return chips_remaining <= 0 and (bottom in EXIT_TILES or top in EXIT_TILES)


def _try_room_transition(
    state: RoomState,
    edge: GateEdge,
    model: Dict[str, object],
    room_bit_by_id: Dict[int, int],
) -> Optional[RoomState]:
    room_id, chips_remaining, key_b, key_r, key_g, key_y, collected_mask, opened_mask = state
    keys = [key_b, key_r, key_g, key_y]
    if edge.src_room != room_id:
        return None

    gate_bit = 1 << edge.gate_id
    if not (opened_mask & gate_bit):
        if edge.requires_socket_open and chips_remaining > 0:
            return None
        if edge.lock_color_idx is not None:
            idx = edge.lock_color_idx
            if keys[idx] <= 0:
                return None
            if idx != GREEN_KEY_INDEX:
                keys[idx] -= 1
        opened_mask |= gate_bit

    next_state: RoomState = (
        edge.dst_room,
        chips_remaining,
        keys[0],
        keys[1],
        keys[2],
        keys[3],
        collected_mask,
        opened_mask,
    )
    next_room = model["rooms_by_id"][edge.dst_room]
    return _collect_room_items(next_state, next_room, room_bit_by_id)


def _collect_room_items(
    state: RoomState, room: RoomSummary, room_bit_by_id: Dict[int, int]
) -> RoomState:
    room_id, chips_remaining, key_b, key_r, key_g, key_y, collected_mask, opened_mask = state
    bit = 1 << room_bit_by_id[room.room_id]
    if collected_mask & bit:
        return state

    chips_remaining = max(0, chips_remaining - room.chip_gain)
    return (
        room_id,
        chips_remaining,
        key_b + room.key_gain_blue,
        key_r + room.key_gain_red,
        key_g + room.key_gain_green,
        key_y + room.key_gain_yellow,
        collected_mask | bit,
        opened_mask,
    )


def _is_winning_state_room(state: RoomState, rooms_by_id: Dict[int, RoomSummary]) -> bool:
    room_id = state[0]
    chips_remaining = state[1]
    return chips_remaining <= 0 and rooms_by_id[room_id].has_exit


def _states_with_path_to_win(
    predecessor_map: Dict[RoomState, List[RoomState]], winners: List[RoomState]
) -> set[RoomState]:
    if not winners:
        return set()
    can_win = set(winners)
    queue: Deque[RoomState] = deque(winners)
    while queue:
        current = queue.popleft()
        for pred in predecessor_map.get(current, []):
            if pred in can_win:
                continue
            can_win.add(pred)
            queue.append(pred)
    return can_win


def _estimate_tile_state_space_upper_bound(
    level: ParsedLevel, tile_graph: TileGraph, item_bit_for_node: Dict[int, int]
) -> int:
    key_counts = [0, 0, 0, 0]
    lock_count = 0
    for node in tile_graph.nodes:
        bottom, top = level.bottom_layer[node.node_id], level.top_layer[node.node_id]
        for key_tile, idx in KEY_TILE_TO_INDEX.items():
            if bottom == key_tile or top == key_tile:
                key_counts[idx] += 1
        if any((bottom == t or top == t) for t in LOCK_TILE_TO_INDEX):
            lock_count += 1
    key_inventory_states = 1
    for count in key_counts:
        key_inventory_states *= count + 1
    return (
        len(tile_graph.nodes)
        * (level.chips_required + 1)
        * key_inventory_states
        * (1 << len(item_bit_for_node))
        * (1 << lock_count)
    )


def _estimate_total_state_space_upper_bound(model: Dict[str, object], level: ParsedLevel) -> int:
    key_counts = model["key_counts"]
    room_count = len(model["rooms_by_id"])
    chip_states = level.chips_required + 1
    key_inventory_states = 1
    for count in key_counts:
        key_inventory_states *= count + 1
    collectible_states = 1 << room_count
    opened_lock_states = 1 << model["gate_count"]
    return (
        room_count
        * chip_states
        * key_inventory_states
        * collectible_states
        * opened_lock_states
    )


def _build_room_model(level: ParsedLevel, tile_graph: TileGraph) -> Optional[Dict[str, object]]:
    nodes_by_id = tile_graph.by_id
    walkable_nodes: Set[int] = set()
    player_node: Optional[int] = None
    key_counts = [0, 0, 0, 0]

    for node in tile_graph.nodes:
        bottom, top = level.bottom_layer[node.node_id], level.top_layer[node.node_id]
        for key_tile, idx in KEY_TILE_TO_INDEX.items():
            if bottom == key_tile or top == key_tile:
                key_counts[idx] += 1
        if bottom in PLAYER_TILES or top in PLAYER_TILES:
            player_node = node.node_id
        if _is_open_floor(bottom, top):
            walkable_nodes.add(node.node_id)

    if player_node is None:
        return None
    if player_node not in walkable_nodes:
        walkable_nodes.add(player_node)

    room_by_tile: Dict[int, int] = {}
    rooms_by_id: Dict[int, RoomSummary] = {}
    room_bit_by_id: Dict[int, int] = {}
    next_room_id = 0
    room_bit = 0

    seen: Set[int] = set()
    for nid in walkable_nodes:
        if nid in seen:
            continue
        next_room_id += 1
        component = _flood_open_component(nid, walkable_nodes, nodes_by_id, seen)
        for tile_id in component:
            room_by_tile[tile_id] = next_room_id

        chip_gain = 0
        key_gain = [0, 0, 0, 0]
        has_exit = False
        for tile_id in component:
            bottom, top = level.bottom_layer[tile_id], level.top_layer[tile_id]
            if bottom in CHIP_TILES or top in CHIP_TILES:
                chip_gain += 1
            if bottom in EXIT_TILES or top in EXIT_TILES:
                has_exit = True
            for key_tile, idx in KEY_TILE_TO_INDEX.items():
                if bottom == key_tile or top == key_tile:
                    key_gain[idx] += 1

        rooms_by_id[next_room_id] = RoomSummary(
            room_id=next_room_id,
            tile_ids=tuple(sorted(component)),
            chip_gain=chip_gain,
            key_gain_blue=key_gain[0],
            key_gain_red=key_gain[1],
            key_gain_green=key_gain[2],
            key_gain_yellow=key_gain[3],
            has_exit=has_exit,
        )
        room_bit_by_id[next_room_id] = room_bit
        room_bit += 1

    if player_node not in room_by_tile:
        return None

    edges_from_room: Dict[int, List[GateEdge]] = {}
    gate_signature_to_id: Dict[Tuple[int, int, Optional[int], bool], int] = {}
    next_gate_id = 0

    for node in tile_graph.nodes:
        tile_id = node.node_id
        bottom, top = level.bottom_layer[tile_id], level.top_layer[tile_id]
        gate_type = _gate_type(bottom, top)
        if gate_type is None:
            continue

        neighbor_rooms = {
            room_by_tile[n]
            for n in node.neighbors
            if n in room_by_tile
        }
        if len(neighbor_rooms) < 2:
            continue

        room_list = sorted(neighbor_rooms)
        for i in range(len(room_list)):
            for j in range(i + 1, len(room_list)):
                a, b = room_list[i], room_list[j]
                key = (a, b, gate_type[0], gate_type[1])
                if key in gate_signature_to_id:
                    gate_id = gate_signature_to_id[key]
                else:
                    gate_id = next_gate_id
                    next_gate_id += 1
                    gate_signature_to_id[key] = gate_id

                ab = GateEdge(
                    gate_id=gate_id,
                    src_room=a,
                    dst_room=b,
                    lock_color_idx=gate_type[0],
                    requires_socket_open=gate_type[1],
                )
                ba = GateEdge(
                    gate_id=gate_id,
                    src_room=b,
                    dst_room=a,
                    lock_color_idx=gate_type[0],
                    requires_socket_open=gate_type[1],
                )
                edges_from_room.setdefault(a, []).append(ab)
                edges_from_room.setdefault(b, []).append(ba)

    return {
        "rooms_by_id": rooms_by_id,
        "room_bit_by_id": room_bit_by_id,
        "edges_from_room": {k: tuple(v) for k, v in edges_from_room.items()},
        "gate_count": next_gate_id,
        "key_counts": key_counts,
        "start_room": room_by_tile[player_node],
    }


def _flood_open_component(
    start: int, walkable_nodes: Set[int], nodes_by_id: Dict[int, object], seen: Set[int]
) -> Set[int]:
    out: Set[int] = set()
    q: Deque[int] = deque([start])
    while q:
        nid = q.popleft()
        if nid in seen or nid not in walkable_nodes:
            continue
        seen.add(nid)
        out.add(nid)
        node = nodes_by_id[nid]
        for nxt in node.neighbors:
            if nxt not in seen:
                q.append(nxt)
    return out


def _is_open_floor(bottom: int, top: int) -> bool:
    if bottom in WALL_TILES or top in WALL_TILES:
        return False
    if bottom in HAZARD_TILES or top in HAZARD_TILES:
        return False
    if bottom in LOCK_TILE_TO_INDEX or top in LOCK_TILE_TO_INDEX:
        return False
    if bottom in SOCKET_TILES or top in SOCKET_TILES:
        return False
    return True


def _gate_type(bottom: int, top: int) -> Optional[Tuple[Optional[int], bool]]:
    for lock_tile, idx in LOCK_TILE_TO_INDEX.items():
        if bottom == lock_tile or top == lock_tile:
            return (idx, False)
    if bottom in SOCKET_TILES or top in SOCKET_TILES:
        return (None, True)
    return None
