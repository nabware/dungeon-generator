from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Tuple

from .models import ParsedLevel, TileGraph


CHIP_TILES = {0x02, 0x20}
EXIT_TILES = {0x15}
SOCKET_TILES = {0x21, 0x22}
WALL_TILES = {0x01, 0x05, 0x1F, 0x2C}
HAZARD_TILES = {0x03, 0x04, 0x29, 0x2A, 0x30}

KEY_TILE_TO_INDEX = {
    0x64: 0,  # blue
    0x65: 1,  # red
    0x66: 2,  # green
    0x67: 3,  # yellow
}

LOCK_TILE_TO_INDEX = {
    0x16: 0,  # blue
    0x17: 1,  # red
    0x18: 2,  # green
    0x19: 3,  # yellow
}
GREEN_KEY_INDEX = 2

PLAYER_TILES = {0x6C, 0x6D, 0x6E, 0x6F}


@dataclass(frozen=True)
class SolverStats:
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


State = Tuple[int, int, int, int, int, int, int, int]
# position, chips_remaining, keys(4), collected_mask, opened_locks_mask


def solve_level_bfs(level: ParsedLevel, tile_graph: TileGraph) -> SolverStats:
    start = time.perf_counter()

    item_bit_for_node = _build_collectible_index(level, tile_graph)
    start_node = _find_start_node(level, tile_graph)
    if start_node is None:
        raise RuntimeError("solver could not locate player start tile")

    initial_state: State = (start_node, level.chips_required, 0, 0, 0, 0, 0, 0)
    queue: Deque[State] = deque([initial_state])
    distance: Dict[State, int] = {initial_state: 0}
    shortest_path_count: Dict[State, int] = {initial_state: 1}
    predecessor_map: Dict[State, List[State]] = {}
    winners: List[State] = []

    expanded_states = 0
    transitions = 0
    max_frontier = 1

    while queue:
        state = queue.popleft()
        expanded_states += 1
        position = state[0]
        for neighbor in tile_graph.by_id[position].neighbors:
            transitions += 1
            nxt = _try_transition(level, state, neighbor, item_bit_for_node)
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
            if _is_winning_state(level, nxt):
                winners.append(nxt)

        if len(queue) > max_frontier:
            max_frontier = len(queue)

    shortest = min((distance[w] for w in winners), default=None)
    winnable_paths = 0
    if shortest is not None:
        winnable_paths = sum(
            shortest_path_count[w] for w in winners if distance[w] == shortest
        )
    reachable = set(distance.keys())
    can_win = _states_with_path_to_win(predecessor_map, winners)
    dead_end_states = len(reachable - can_win)
    total_state_space_upper_bound = _estimate_total_state_space_upper_bound(
        level, tile_graph, item_bit_for_node
    )
    reachable_paths = sum(shortest_path_count.values())

    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return SolverStats(
        solved=bool(winners),
        total_state_space_upper_bound=total_state_space_upper_bound,
        explored_states=len(reachable),
        reachable_paths=reachable_paths,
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
        tiles = _tiles_at_node(level, node.node_id)
        has_chip = any(t in CHIP_TILES for t in tiles)
        has_key = any(t in KEY_TILE_TO_INDEX for t in tiles)
        if has_chip or has_key:
            item_bit_for_node[node.node_id] = bit
            bit += 1
    return item_bit_for_node


def _find_start_node(level: ParsedLevel, tile_graph: TileGraph) -> Optional[int]:
    for node in tile_graph.nodes:
        tiles = _tiles_at_node(level, node.node_id)
        if any(tile in PLAYER_TILES for tile in tiles):
            return node.node_id
    return None


def _try_transition(
    level: ParsedLevel,
    state: State,
    neighbor_node: int,
    item_bit_for_node: Dict[int, int],
) -> Optional[State]:
    pos, chips_remaining, key_b, key_r, key_g, key_y, collected_mask, opened_mask = state
    keys = [key_b, key_r, key_g, key_y]
    _ = pos

    tiles = _tiles_at_node(level, neighbor_node)
    if any(t in WALL_TILES for t in tiles):
        return None
    if any(t in HAZARD_TILES for t in tiles):
        return None

    # Closed locks require key, then become permanently opened for this state branch.
    for lock_tile, idx in LOCK_TILE_TO_INDEX.items():
        if lock_tile not in tiles:
            continue
        lock_bit = 1 << neighbor_node
        if opened_mask & lock_bit:
            break
        if keys[idx] <= 0:
            return None
        # Green keys are reusable in CC, unlike blue/red/yellow keys.
        if idx != GREEN_KEY_INDEX:
            keys[idx] -= 1
        opened_mask |= lock_bit
        break

    # Socket cannot be entered until required chips are collected.
    if any(t in SOCKET_TILES for t in tiles) and chips_remaining > 0:
        return None

    # Collect chips/keys at most once per branch.
    item_bit_index = item_bit_for_node.get(neighbor_node)
    if item_bit_index is not None:
        bit = 1 << item_bit_index
        if not (collected_mask & bit):
            collected_mask |= bit
            if any(t in CHIP_TILES for t in tiles) and chips_remaining > 0:
                chips_remaining -= 1
            for key_tile, idx in KEY_TILE_TO_INDEX.items():
                if key_tile in tiles:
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


def _tiles_at_node(level: ParsedLevel, node_id: int) -> Tuple[int, int]:
    return level.bottom_layer[node_id], level.top_layer[node_id]


def _is_winning_state(level: ParsedLevel, state: State) -> bool:
    node = state[0]
    chips_remaining = state[1]
    tiles = _tiles_at_node(level, node)
    return chips_remaining <= 0 and any(tile in EXIT_TILES for tile in tiles)


def _states_with_path_to_win(predecessor_map: Dict[State, List[State]], winners: List[State]) -> set[State]:
    if not winners:
        return set()
    can_win = set(winners)
    queue: Deque[State] = deque(winners)
    while queue:
        current = queue.popleft()
        for pred in predecessor_map.get(current, []):
            if pred in can_win:
                continue
            can_win.add(pred)
            queue.append(pred)
    return can_win


def _estimate_total_state_space_upper_bound(
    level: ParsedLevel, tile_graph: TileGraph, item_bit_for_node: Dict[int, int]
) -> int:
    key_counts = [0, 0, 0, 0]
    lock_count = 0
    for node in tile_graph.nodes:
        tiles = _tiles_at_node(level, node.node_id)
        for key_tile, idx in KEY_TILE_TO_INDEX.items():
            if key_tile in tiles:
                key_counts[idx] += 1
        if any(lock_tile in tiles for lock_tile in LOCK_TILE_TO_INDEX):
            lock_count += 1

    position_states = len(tile_graph.nodes)
    chip_states = level.chips_required + 1
    key_inventory_states = 1
    for count in key_counts:
        key_inventory_states *= count + 1
    collectible_states = 1 << len(item_bit_for_node)
    opened_lock_states = 1 << lock_count
    return (
        position_states
        * chip_states
        * key_inventory_states
        * collectible_states
        * opened_lock_states
    )
