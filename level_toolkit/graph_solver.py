"""Breadth-first solver on a generation graph, before any spatial packing.

The player's location is a generation node. Tree edges are traversable in both
directions. This is the progression implied by the generator, with no
flood-room merging.

Lock and socket placement follow the packer, so the gate sits on a specific
tree edge rather than on every edge out of a gate node:

- A color lock or green lock is placed on the corridor between that lock node
  and its parent. Crossing that edge passes the lock. The lock node is the
  room behind the gate, so moving from the lock to one of its children does
  not cross the lock again.
- The socket is placed on the corridor between the socket node and the exit.
  Crossing that edge requires every chip to be collected. Entering the socket
  from its parent does not.
- An opened gate stays passable in both directions. A blue, red, or yellow key
  is consumed on the first crossing of its lock. The green key is not consumed.
- A chip or key is collected once, on entering its own node.

The shortest-path length counts generation-node transitions. It is not a count
of gate crossings and not a count of tile steps. The gate-revisit flag uses
one representative shortest path, the first winning state reached by this
search, and reports whether that path crosses some gate twice.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .expressive_range import AspDungeonGraph
from .solver import GREEN_KEY_INDEX, _states_with_path_to_win

# color_lock(1|2|3) / color_key(1|2|3) are blue, red, yellow.
# Any other color index falls back to blue, matching _key_lock_tiles.
_COLOR_TO_KEY_INDEX = {1: 0, 2: 1, 3: 3}


@dataclass(frozen=True)
class GraphSolverStats:
    solved: bool
    explored_states: int
    dead_end_states: int
    all_reachable_states_can_win: bool
    shortest_path_length: Optional[int]
    repeats_gate: Optional[bool]
    elapsed_ms: float
    chip_count: int
    gate_count: int


# loc, chips_remaining, four key counts, collected mask, opened mask
GraphState = Tuple[int, int, int, int, int, int, int, int]


def solve_generation_graph(
    graph: AspDungeonGraph, *, return_states: bool = False
) -> GraphSolverStats | Tuple[GraphSolverStats, set]:
    started = time.perf_counter()
    model = _compile(graph)
    initial: GraphState = (model["start"], model["chips"], 0, 0, 0, 0, 0, 0)
    queue: deque[GraphState] = deque([initial])
    distance: Dict[GraphState, int] = {initial: 0}
    predecessor_map: Dict[GraphState, List[GraphState]] = {}
    first_parent: Dict[GraphState, Tuple[GraphState, int]] = {}
    winners: List[GraphState] = []
    first_winner: Optional[GraphState] = None

    while queue:
        state = queue.popleft()
        loc = state[0]
        for neighbor, gate_id, key_index, is_socket in model["adj"][loc]:
            nxt = _step(state, neighbor, gate_id, key_index, is_socket, model)
            if nxt is None:
                continue
            if nxt in distance:
                predecessor_map.setdefault(nxt, []).append(state)
                continue
            distance[nxt] = distance[state] + 1
            predecessor_map.setdefault(nxt, []).append(state)
            first_parent[nxt] = (state, gate_id)
            queue.append(nxt)
            if nxt[0] == model["exit"] and nxt[1] <= 0:
                winners.append(nxt)
                if first_winner is None:
                    first_winner = nxt

    can_win = _states_with_path_to_win(predecessor_map, winners)
    reachable = set(distance)
    dead_ends = len(reachable - can_win)
    shortest = distance[first_winner] if first_winner is not None else None
    stats = GraphSolverStats(
        solved=first_winner is not None,
        explored_states=len(reachable),
        dead_end_states=dead_ends,
        all_reachable_states_can_win=dead_ends == 0 and first_winner is not None,
        shortest_path_length=shortest,
        repeats_gate=_path_repeats_gate(first_winner, first_parent),
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
        chip_count=model["chips"],
        gate_count=model["gate_count"],
    )
    if return_states:
        return stats, reachable
    return stats


def _path_repeats_gate(
    winner: Optional[GraphState],
    first_parent: Dict[GraphState, Tuple[GraphState, int]],
) -> Optional[bool]:
    if winner is None:
        return None
    gates: List[int] = []
    state = winner
    while state in first_parent:
        state, gate_id = first_parent[state]
        if gate_id >= 0:
            gates.append(gate_id)
    return len(gates) != len(set(gates))


def _step(
    state: GraphState,
    neighbor: int,
    gate_id: int,
    key_index: int,
    is_socket: bool,
    model: dict,
) -> Optional[GraphState]:
    _loc, chips, key_b, key_r, key_g, key_y, collected, opened = state
    keys = [key_b, key_r, key_g, key_y]
    if gate_id >= 0 and not (opened & (1 << gate_id)):
        if is_socket:
            if chips > 0:
                return None
        else:
            if keys[key_index] <= 0:
                return None
            if key_index != GREEN_KEY_INDEX:
                keys[key_index] -= 1
        opened |= 1 << gate_id

    pickup = model["pickup"][neighbor]
    if pickup is not None:
        bit, kind, pickup_key = pickup
        if not (collected & bit):
            collected |= bit
            if kind == "chip":
                chips -= 1
            else:
                keys[pickup_key] += 1

    return (neighbor, chips, keys[0], keys[1], keys[2], keys[3], collected, opened)


def _compile(graph: AspDungeonGraph) -> dict:
    nodes = list(graph.nodes)
    index = {name: i for i, name in enumerate(nodes)}
    parent: Dict[str, str] = {}
    children: Dict[str, List[str]] = {name: [] for name in nodes}
    for source, dest in graph.paft:
        if source == dest:
            continue
        parent[dest] = source
        children[source].append(dest)

    gate_of: Dict[Tuple[str, str], int] = {}
    gate_key: Dict[int, Tuple[int, bool]] = {}
    next_gate = 0
    for name in nodes:
        if graph.kinds.get(name) != "lock":
            continue
        host = parent.get(name)
        if host is None:
            continue
        gate_of[(host, name)] = next_gate
        gate_of[(name, host)] = next_gate
        gate_key[next_gate] = (_key_index(name), False)
        next_gate += 1

    exit_name = graph.exit_name
    socket_name = next((name for name in nodes if graph.kinds.get(name) == "socket"), None)
    if socket_name is not None and parent.get(exit_name) == socket_name:
        gate_of[(socket_name, exit_name)] = next_gate
        gate_of[(exit_name, socket_name)] = next_gate
        gate_key[next_gate] = (-1, True)
        next_gate += 1

    pickup: List[Optional[Tuple[int, str, int]]] = [None] * len(nodes)
    bit = 1
    chip_count = 0
    for name in nodes:
        kind = graph.kinds.get(name)
        if kind == "chip":
            pickup[index[name]] = (bit, "chip", -1)
            bit <<= 1
            chip_count += 1
        elif kind == "key":
            pickup[index[name]] = (bit, "key", _key_index(name))
            bit <<= 1

    adj: List[List[Tuple[int, int, int, bool]]] = [[] for _ in nodes]
    for name in nodes:
        here = index[name]
        neighbors = []
        if name in parent:
            neighbors.append(parent[name])
        neighbors.extend(children[name])
        for other in neighbors:
            gate_id = gate_of.get((name, other), -1)
            key_index, is_socket = gate_key.get(gate_id, (-1, False))
            adj[here].append((index[other], gate_id, key_index, is_socket))

    return {
        "adj": adj,
        "pickup": pickup,
        "start": index[graph.start_name],
        "exit": index[exit_name],
        "chips": chip_count,
        "gate_count": next_gate,
    }


def _key_index(node: str) -> int:
    head = node.split("(", 1)[0]
    if head in {"green_key", "green_lock"}:
        return GREEN_KEY_INDEX
    if head.startswith("blue"):
        return 0
    if head.startswith("red"):
        return 1
    if head.startswith("yellow"):
        return 3
    inner = node[node.find("(") + 1 : node.rfind(")")] if "(" in node else ""
    try:
        color = int(inner)
    except ValueError:
        color = 1
    return _COLOR_TO_KEY_INDEX.get(color, 0)


def make_graph(
    edges: Sequence[Tuple[str, str]],
    kinds: Dict[str, str],
    *,
    start: str = "start",
    exit: str = "exit",
) -> AspDungeonGraph:
    """Build a graph for validation. `edges` are parent-to-child pairs."""
    nodes = []
    for name in [start, *[child for _parent, child in edges], *[parent for parent, _child in edges]]:
        if name not in nodes:
            nodes.append(name)
    paft = tuple(sorted({(start, start), *edges}))
    return AspDungeonGraph(
        nodes=tuple(nodes),
        paft=paft,
        taft=(),
        kinds=kinds,
        critical=(),
        exploration=(),
        locks=tuple(name for name, kind in kinds.items() if kind == "lock"),
        keys=tuple(name for name, kind in kinds.items() if kind == "key"),
        rewards=(),
        start_name=start,
        exit_name=exit,
    )


def validate_graph_solver() -> List[str]:
    """Hand-checked graphs. Raises AssertionError if a case fails."""
    notes: List[str] = []

    plain = make_graph(
        [("start", "chip(1)"), ("start", "socket"), ("socket", "exit")],
        {"start": "start", "chip(1)": "chip", "socket": "socket", "exit": "exit"},
    )
    plain_stats, plain_states = solve_generation_graph(plain, return_states=True)
    _expect(plain_stats.solved, True, "plain solvable")
    _expect(plain_stats.shortest_path_length, 4, "plain length")
    _expect(plain_stats.repeats_gate, False, "plain revisit")
    _expect(plain_stats.dead_end_states, 0, "plain dead ends")
    _expect(plain_stats.all_reachable_states_can_win, True, "plain all can win")
    _expect(_has(plain_states, plain, "socket", chips=1), True, "socket before chips")
    _expect(_has(plain_states, plain, "exit", chips=1), False, "exit with chips")
    notes.append(
        f"plain spine: length {plain_stats.shortest_path_length}, states {plain_stats.explored_states}"
    )

    locked = make_graph(
        [
            ("start", "color_key(1)"),
            ("start", "color_lock(1)"),
            ("color_lock(1)", "chip(1)"),
            ("start", "socket"),
            ("socket", "exit"),
        ],
        {
            "start": "start",
            "color_key(1)": "key",
            "color_lock(1)": "lock",
            "chip(1)": "chip",
            "socket": "socket",
            "exit": "exit",
        },
    )
    locked_stats, locked_states = solve_generation_graph(locked, return_states=True)
    _expect(locked_stats.solved, True, "lock solvable")
    _expect(locked_stats.shortest_path_length, 8, "lock length")
    _expect(locked_stats.repeats_gate, True, "lock revisit")
    _expect(locked_stats.dead_end_states, 0, "lock dead ends")
    _expect(_at_lock_without_opening(locked_states, locked), False, "closed lock is blocked")
    notes.append(
        f"one lock: length {locked_stats.shortest_path_length}, revisit {locked_stats.repeats_gate}"
    )

    green = make_graph(
        [
            ("start", "green_key"),
            ("start", "green_lock(1)"),
            ("green_lock(1)", "chip(1)"),
            ("start", "green_lock(2)"),
            ("green_lock(2)", "chip(2)"),
            ("start", "socket"),
            ("socket", "exit"),
        ],
        {
            "start": "start",
            "green_key": "key",
            "green_lock(1)": "lock",
            "green_lock(2)": "lock",
            "chip(1)": "chip",
            "chip(2)": "chip",
            "socket": "socket",
            "exit": "exit",
        },
    )
    green_stats = solve_generation_graph(green)
    _expect(green_stats.solved, True, "green reusable")
    _expect(green_stats.shortest_path_length, 12, "green length")
    _expect(green_stats.repeats_gate, True, "green revisit")
    notes.append(f"green key: length {green_stats.shortest_path_length}")

    optional = make_graph(
        [
            ("start", "chip(1)"),
            ("start", "optional_room(1)"),
            ("start", "socket"),
            ("socket", "exit"),
        ],
        {
            "start": "start",
            "chip(1)": "chip",
            "optional_room(1)": "empty room",
            "socket": "socket",
            "exit": "exit",
        },
    )
    optional_stats = solve_generation_graph(optional)
    _expect(optional_stats.shortest_path_length, plain_stats.shortest_path_length, "optional length")
    _expect(optional_stats.explored_states > plain_stats.explored_states, True, "optional states")
    notes.append(
        f"optional room: states {plain_stats.explored_states} -> {optional_stats.explored_states}, "
        f"length stays {optional_stats.shortest_path_length}"
    )

    trap = make_graph(
        [
            ("start", "color_key(1)"),
            ("start", "color_lock(1)"),
            ("start", "color_lock(4)"),
            ("color_lock(4)", "chip(1)"),
            ("start", "socket"),
            ("socket", "exit"),
        ],
        {
            "start": "start",
            "color_key(1)": "key",
            "color_lock(1)": "lock",
            "color_lock(4)": "lock",
            "chip(1)": "chip",
            "socket": "socket",
            "exit": "exit",
        },
    )
    trap_stats = solve_generation_graph(trap)
    _expect(trap_stats.solved, True, "trap still solvable")
    _expect(trap_stats.dead_end_states > 0, True, "trap has dead ends")
    _expect(trap_stats.all_reachable_states_can_win, False, "trap not all can win")
    notes.append(f"wasted blue key: dead ends {trap_stats.dead_end_states}")
    return notes


def _expect(actual, expected, label: str) -> None:
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected}, got {actual}")


def _has(states: set, graph: AspDungeonGraph, name: str, *, chips: int) -> bool:
    loc = list(graph.nodes).index(name)
    return any(state[0] == loc and state[1] == chips for state in states)


def _at_lock_without_opening(states: set, graph: AspDungeonGraph) -> bool:
    loc = list(graph.nodes).index("color_lock(1)")
    return any(state[0] == loc and state[7] == 0 for state in states)
