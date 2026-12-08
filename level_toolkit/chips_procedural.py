"""Matched procedural generator for chips-and-keys graphs.

Builds one legal tree for the same node set and rules as chips_dungeon.lp.
Each colored lock, and each green lock, is given a chip child so the lock is
not a leaf and is not next to another gate. Keys are attached outside every
lock subtree, so a key is not behind its own door and lock dependencies do
not cycle.
"""

from __future__ import annotations

import random

from level_toolkit.chips_graph import ChipsGraph, ChipsSpec, canonical_graph, copy_name, expected_mission


def _is_key(name: str) -> bool:
    head = name.split("(", 1)[0]
    return head == "green_key" or head.endswith("_key")


def generate_chips_graph(
    rng: random.Random,
    *,
    n_nodes: int = 100,
    n_chips: int = 10,
    n_colors: int = 0,
    n_green_locks: int = 0,
    n_copies: int = 1,
    n_green_keys: int = 0,
) -> ChipsGraph:
    spec = ChipsSpec(
        n_nodes=n_nodes,
        n_chips=n_chips,
        n_colors=n_colors,
        n_green_locks=n_green_locks,
        n_copies=n_copies,
        n_green_keys=n_green_keys,
    )
    if spec.n_chips < spec.n_locks:
        raise ValueError("each lock is given a chip child, so n_chips must cover the locks")

    empties = [f"empty_room({i})" for i in range(1, spec.n_empty + 1)]
    chips = [f"chip({i})" for i in range(1, spec.n_chips + 1)]
    locks = [
        copy_name(f"{color}_lock", index)
        for color in spec.colors
        for index in range(1, spec.n_copies + 1)
    ]
    locks.extend(f"green_lock({i})" for i in range(1, spec.n_green_locks + 1))
    keys = [
        copy_name(f"{color}_key", index)
        for color in spec.colors
        for index in range(1, spec.n_copies + 1)
    ]
    keys.extend(copy_name("green_key", index) for index in range(1, spec.green_key_count + 1))
    rng.shuffle(empties)
    rng.shuffle(chips)
    rng.shuffle(locks)

    lock_child = {lock: chips.pop() for lock in locks}
    parent: dict[str, str] = {"start": "start"}
    placed = ["start"]
    leaves = ["start"]
    # Remaining chips and every key can close a leaf. The socket closes one more.
    max_leaves = len(chips) + len(keys) + 1

    for room in empties:
        if len(leaves) >= max_leaves:
            host = rng.choice(leaves)
        else:
            host = rng.choice(placed)
        parent[room] = host
        if host in leaves:
            leaves.remove(host)
        leaves.append(room)
        placed.append(room)

    non_gates = list(placed)
    for lock in locks:
        host = rng.choice(non_gates)
        parent[lock] = host
        if host in leaves:
            leaves.remove(host)
        parent[lock_child[lock]] = lock

    if len(leaves) > len(chips) + len(keys):
        socket_host = rng.choice(leaves)
    else:
        socket_host = rng.choice(non_gates)
    parent["socket"] = socket_host
    if socket_host in leaves:
        leaves.remove(socket_host)
    parent["exit"] = "socket"

    closers = chips + keys
    rng.shuffle(closers)
    if len(leaves) > len(closers):
        raise RuntimeError("not enough pickups to close the open rooms")
    for leaf in leaves:
        parent[closers.pop()] = leaf
    for item in closers:
        if _is_key(item):
            parent[item] = rng.choice(non_gates)
            continue
        hosts = [name for name in parent if name not in {"exit", "socket"}]
        parent[item] = rng.choice(hosts)

    leads_to = [(host, child) for child, host in parent.items()]
    needed_for = list(expected_mission(spec))
    return canonical_graph(list(parent), leads_to, needed_for)
