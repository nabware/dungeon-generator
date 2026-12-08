"""Imperative sampler that targets the same mission design space as cc_dungeon.lp.

Used for fair expressive-range comparison against Clingo ASP. Does not pack a
32x32 level; it only builds a labeled room tree.
"""
from __future__ import annotations

import random
import time
from collections import defaultdict
from typing import Dict, List, Sequence, Tuple

from .expressive_range import DungeonMetrics, metrics_from_room_tree, mission_keys_are_accessible


def sample_asp_like_metrics(
    rng: random.Random,
    *,
    max_attempts: int = 2000,
    n_lock: int | None = None,
    n_chip: int | None = None,
    use_green: bool | None = None,
    control: str | None = None,
    n_optional: int = 0,
) -> DungeonMetrics:
    """Sample one ASP-like mission graph and return the three structural metrics."""
    graph, _attempts = sample_asp_like_graph(
        rng,
        max_attempts=max_attempts,
        n_lock=n_lock,
        n_chip=n_chip,
        use_green=use_green,
        control=control,
        n_optional=n_optional,
    )
    nodes, parent_by_child, start_id, exit_id, needed_for = graph
    return metrics_from_room_tree(
        node_ids=nodes,
        parent_by_child=parent_by_child,
        start_id=start_id,
        exit_id=exit_id,
        needed_for=needed_for,
    )


def sample_asp_like_graph(
    rng: random.Random,
    *,
    max_attempts: int = 2000,
    n_lock: int | None = None,
    n_chip: int | None = None,
    use_green: bool | None = None,
    control: str | None = None,
    n_optional: int = 0,
    rejections: List[str] | None = None,
    allow_empty_dead_ends: bool = False,
    spine_min: int | None = None,
    spine_max: int | None = None,
    branch_min: int | None = None,
    branch_max: int | None = None,
    shared_space: bool = False,
) -> Tuple[Tuple[List[str], Dict[str, str], str, str, List[Tuple[str, str]]], int]:
    """Return one accepted graph and how many constructions that graph took.

    `rejections`, when given, receives one reason string per rejected candidate.
    It does not change the random draws or the acceptance rule.
    `allow_empty_dead_ends` is an ablation switch. The default keeps the rule
    that an empty room cannot be a leaf.
    `spine_min`, `spine_max`, `branch_min`, and `branch_max` are optional
    target bands. Left unset, they do not change construction or acceptance.
    `branch_min` and `branch_max` count nodes with two or more children, the
    same quantity as the ASP `branch_size` constraint.
    `shared_space` matches cc_dungeon.lp with shared_pickups=1: the socket
    cannot take a pickup, and spine targets are acceptance bands on the
    general constructor, so `control` must be unset.
    """
    if shared_space and control is not None:
        raise ValueError("shared_space uses spine bands, not a spine constructor")
    for attempt in range(1, max_attempts + 1):
        graph = _try_build_asp_like_graph(
            rng,
            n_lock=n_lock,
            n_chip=n_chip,
            use_green=use_green,
            control=control,
            n_optional=n_optional,
            rejections=rejections,
            allow_empty_dead_ends=allow_empty_dead_ends,
            spine_min=spine_min,
            spine_max=spine_max,
            branch_min=branch_min,
            branch_max=branch_max,
            shared_space=shared_space,
        )
        if graph is None:
            continue
        return graph, attempt
    raise RuntimeError("could not sample an ASP-like RANDOM topology")


def _mark_stage(stages: Dict[str, int] | None) -> int:
    return time.perf_counter_ns() if stages is not None else 0


def _add_stage(stages: Dict[str, int] | None, name: str, started: int) -> None:
    """Add one visit to a named construction stage. No-op unless timing is on."""
    if stages is None:
        return
    stages[name] = stages.get(name, 0) + (time.perf_counter_ns() - started)
    count_key = f"n_{name}"
    stages[count_key] = stages.get(count_key, 0) + 1


def _try_build_asp_like_graph(
    rng: random.Random,
    *,
    n_lock: int | None = None,
    n_chip: int | None = None,
    use_green: bool | None = None,
    control: str | None = None,
    n_optional: int = 0,
    rejections: List[str] | None = None,
    n_empty: int | None = None,
    n_green_locks: int | None = None,
    allow_empty_dead_ends: bool = False,
    side_room_cap: int | None = 4,
    stages: Dict[str, int] | None = None,
    spine_min: int | None = None,
    spine_max: int | None = None,
    branch_min: int | None = None,
    branch_max: int | None = None,
    shared_space: bool = False,
) -> Tuple[List[str], Dict[str, str], str, str, List[Tuple[str, str]]] | None:
    # n_empty and n_green_locks default to the thesis sampler. The scaling
    # study passes them so both generators share one content vector.
    # `stages` records nanoseconds per construction piece. It does not draw
    # random numbers, and the sampler leaves it unset.
    started = _mark_stage(stages)
    if n_empty is None:
        n_empty = rng.randint(6, 15)
    n_lock = rng.randint(1, 3) if n_lock is None else n_lock
    n_chip = rng.randint(3, 10) if n_chip is None else n_chip
    if not 1 <= n_lock <= 3:
        raise ValueError("n_lock must be in 1..3")
    if not 3 <= n_chip <= 10:
        raise ValueError("n_chip must be in 3..10")

    nodes: List[str] = ["start", "exit", "socket"]
    kinds: Dict[str, str] = {"start": "start", "exit": "exit", "socket": "socket"}
    empties: List[str] = []
    for i in range(1, n_empty + 1):
        name = f"empty_room({i})"
        nodes.append(name)
        kinds[name] = "empty room"
        empties.append(name)
    chips: List[str] = []
    for i in range(1, n_chip + 1):
        name = f"chip({i})"
        nodes.append(name)
        kinds[name] = "chip"
        chips.append(name)
    locks: List[str] = []
    keys: List[str] = []
    for i in range(1, n_lock + 1):
        lock = f"color_lock({i})"
        key = f"color_key({i})"
        nodes.extend([lock, key])
        kinds[lock] = "lock"
        kinds[key] = "key"
        locks.append(lock)
        keys.append(key)

    # Optional reusable green key (matches cc_dungeon.lp).
    green_locks: List[str] = []
    include_green = rng.random() < 0.5 if use_green is None else use_green
    if include_green:
        nodes.append("green_key")
        kinds["green_key"] = "key"
        keys.append("green_key")
        if n_green_locks is None:
            n_green_locks = rng.randint(1, 3)
        for i in range(1, n_green_locks + 1):
            lock = f"green_lock({i})"
            nodes.append(lock)
            kinds[lock] = "lock"
            locks.append(lock)
            green_locks.append(lock)

    def fail(reason: str):
        if rejections is not None:
            rejections.append(reason)
        return None

    gates = {n for n, k in kinds.items() if k in {"lock", "socket"}}
    pickups = set(chips) | set(keys)
    internals = empties + locks  # may not be dead ends
    _add_stage(stages, "inventory", started)

    parent_by_child: Dict[str, str] = {"start": "start"}
    in_tree: List[str] = ["start"]

    if control == "short_spine":
        started = _mark_stage(stages)
        attached = _attach_short_spine(
            rng, empties, locks, pickups, gates, branch_min, branch_max
        )
        _add_stage(stages, "attach_controlled", started)
        if attached is None:
            return fail("attachment_failure")
        parent_by_child, in_tree = attached
    elif control == "long_spine":
        started = _mark_stage(stages)
        attached = _attach_long_spine(
            rng, empties, locks, pickups, gates, branch_min, branch_max
        )
        _add_stage(stages, "attach_controlled", started)
        if attached is None:
            return fail("attachment_failure")
        parent_by_child, in_tree = attached
    else:
        # 1) Grow internals from start (no gate-gate).
        started = _mark_stage(stages)
        rng.shuffle(internals)
        for node in internals:
            candidates = [p for p in in_tree if not (p in gates and node in gates)]
            parent = _choose_parent(
                rng, candidates, parent_by_child, branch_min, branch_max
            )
            if parent is None:
                _add_stage(stages, "attach_internals", started)
                return fail("attachment_failure")
            parent_by_child[node] = parent
            in_tree.append(node)
        _add_stage(stages, "attach_internals", started)

        # 2) Attach socket (parent not a gate), then exit under socket.
        started = _mark_stage(stages)
        socket_parents = [p for p in in_tree if p not in gates]
        socket_parent = _choose_parent(
            rng, socket_parents, parent_by_child, branch_min, branch_max
        )
        if socket_parent is None:
            _add_stage(stages, "attach_socket_exit", started)
            return fail("attachment_failure")
        parent_by_child["socket"] = socket_parent
        in_tree.append("socket")
        parent_by_child["exit"] = "socket"
        in_tree.append("exit")
        _add_stage(stages, "attach_socket_exit", started)

        # 3) Attach every pickup as a leaf under a legal parent.
        started = _mark_stage(stages)
        rng.shuffle(pickups_list := sorted(pickups))
        barred = {"exit", "socket"} if shared_space else {"exit"}
        for node in pickups_list:
            candidates = [p for p in in_tree if not (p in gates and node in gates) and p not in barred]
            parent = _choose_parent(
                rng, candidates, parent_by_child, branch_min, branch_max
            )
            if parent is None:
                _add_stage(stages, "attach_pickups", started)
                return fail("attachment_failure")
            parent_by_child[node] = parent
            in_tree.append(node)
        _add_stage(stages, "attach_pickups", started)

    started = _mark_stage(stages)
    extra_leaves: set[str] = set()
    for index in range(1, n_optional + 1):
        name = f"optional_room({index})"
        nodes.append(name)
        kinds[name] = "empty room"
        candidates = [
            p for p in in_tree
            if p not in {"exit", "socket"} and not str(p).startswith("optional_room")
        ]
        parent = _choose_parent(
            rng, candidates, parent_by_child, branch_min, branch_max
        )
        if parent is None:
            _add_stage(stages, "optional_rooms", started)
            return fail("attachment_failure")
        parent_by_child[name] = parent
        in_tree.append(name)
        extra_leaves.add(name)

    if set(parent_by_child) != set(nodes):
        _add_stage(stages, "optional_rooms", started)
        return fail("other")
    _add_stage(stages, "optional_rooms", started)

    # 4) Repair: any non-pickup dead end steals a pickup leaf as its child.
    # Optional rooms are allowed to stay leaves. Performance runs can leave
    # empty rooms as leaves; chips, keys, and gates are still checked below.
    if not allow_empty_dead_ends:
        started = _mark_stage(stages)
        repaired = _repair_dead_ends(nodes, parent_by_child, pickups, gates, extra_leaves)
        _add_stage(stages, "dead_end_repair", started)
        if not repaired:
            return fail("dead_end_repair")
        started = _mark_stage(stages)
        dead_ends_ok = _dead_ends_ok(nodes, parent_by_child, pickups, extra_leaves)
        _add_stage(stages, "dead_end_check", started)
        if not dead_ends_ok:
            return fail("dead_end_repair")
    started = _mark_stage(stages)
    spine = _spine_length(parent_by_child)
    if control == "short_spine" and spine > 5:
        _add_stage(stages, "spine_check", started)
        return fail("spine_constraint")
    if control == "long_spine" and spine < 10:
        _add_stage(stages, "spine_check", started)
        return fail("spine_constraint")
    if spine_min is not None and spine < spine_min:
        _add_stage(stages, "spine_check", started)
        return fail("spine_constraint")
    if spine_max is not None and spine > spine_max:
        _add_stage(stages, "spine_check", started)
        return fail("spine_constraint")
    branch_count = _branch_count(parent_by_child)
    if branch_min is not None and branch_count < branch_min:
        _add_stage(stages, "spine_check", started)
        return fail("branch_constraint")
    if branch_max is not None and branch_count > branch_max:
        _add_stage(stages, "spine_check", started)
        return fail("branch_constraint")
    _add_stage(stages, "spine_check", started)

    # Particular pairs for color_*; green is one reusable key → every green lock.
    started = _mark_stage(stages)
    color_keys = [k for k in keys if k.startswith("color_key")]
    color_locks = [lock for lock in locks if lock.startswith("color_lock")]
    needed_for = [(chip, "socket") for chip in chips]
    needed_for.extend((key, lock) for key, lock in zip(color_keys, color_locks))
    needed_for.extend(("green_key", lock) for lock in green_locks)
    needed_for.append(("socket", "exit"))
    _add_stage(stages, "needed_for", started)
    if side_room_cap is not None:
        started = _mark_stage(stages)
        side_ok = _side_rooms_ok(
            nodes, parent_by_child, needed_for, cap=side_room_cap
        )
        _add_stage(stages, "side_room", started)
        if not side_ok:
            return fail("side_room_limit")
    started = _mark_stage(stages)
    accessible = mission_keys_are_accessible(
        parent_by_child=parent_by_child,
        needed_for=needed_for,
        lock_nodes=list(gates),
    )
    _add_stage(stages, "softlock", started)
    if not accessible:
        return fail("softlock")

    return nodes, parent_by_child, "start", "exit", needed_for


def _child_counts(parent_by_child: Dict[str, str]) -> Dict[str, int]:
    counts: Dict[str, int] = defaultdict(int)
    for child, parent in parent_by_child.items():
        if child != parent:
            counts[parent] += 1
    return counts


def _branch_count(parent_by_child: Dict[str, str]) -> int:
    """Nodes with two or more children. Matches ASP branch_size."""
    return sum(1 for count in _child_counts(parent_by_child).values() if count >= 2)


def _choose_parent(
    rng: random.Random,
    candidates: Sequence[str],
    parent_by_child: Dict[str, str],
    branch_min: int | None,
    branch_max: int | None,
) -> str | None:
    """Pick a legal parent. Unset branch bounds leave the draw unchanged."""
    if not candidates:
        return None
    if branch_min is None and branch_max is None:
        return rng.choice(list(candidates))
    counts = _child_counts(parent_by_child)
    branches = sum(1 for count in counts.values() if count >= 2)
    pool = list(candidates)
    if branch_max is not None:
        pool = [
            parent
            for parent in pool
            if not (counts.get(parent, 0) == 1 and branches >= branch_max)
        ]
    if not pool:
        return None
    if branch_min is not None and branches < branch_min:
        preferred = [parent for parent in pool if counts.get(parent, 0) == 1]
        if preferred:
            pool = preferred
    return rng.choice(pool)


def _spine_length(parent_by_child: Dict[str, str]) -> int:
    node = "exit"
    seen: set[str] = set()
    count = 0
    while node not in seen:
        seen.add(node)
        count += 1
        if node == "start":
            return count
        node = parent_by_child[node]
    return count


def _attach_short_spine(
    rng: random.Random,
    empties: Sequence[str],
    locks: Sequence[str],
    pickups: set[str],
    gates: set[str],
    branch_min: int | None = None,
    branch_max: int | None = None,
) -> Tuple[Dict[str, str], List[str]] | None:
    """Exit path is start → socket → exit. Other rooms hang off a side chain."""
    parent: Dict[str, str] = {"start": "start", "socket": "start", "exit": "socket"}
    prev = "start"
    for room in empties:
        parent[room] = prev
        prev = room
    hosts = ["start", *list(empties)]
    lock_list = list(locks)
    rng.shuffle(lock_list)
    for lock in lock_list:
        candidates = [p for p in hosts if p not in gates]
        if not candidates:
            return None
        chosen = _choose_parent(rng, candidates, parent, branch_min, branch_max)
        if chosen is None:
            return None
        parent[lock] = chosen
        hosts.append(lock)
    hosts_for_pickups = [p for p in parent if p not in {"exit", "socket"}]
    pickup_list = sorted(pickups)
    rng.shuffle(pickup_list)
    for node in pickup_list:
        candidates = [
            p for p in hosts_for_pickups if not (p in gates and node in gates)
        ]
        if not candidates:
            return None
        chosen = _choose_parent(rng, candidates, parent, branch_min, branch_max)
        if chosen is None:
            return None
        parent[node] = chosen
        hosts_for_pickups.append(node)
    return parent, list(parent.keys())


def _attach_long_spine(
    rng: random.Random,
    empties: Sequence[str],
    locks: Sequence[str],
    pickups: set[str],
    gates: set[str],
    branch_min: int | None = None,
    branch_max: int | None = None,
) -> Tuple[Dict[str, str], List[str]] | None:
    """Put every empty room on the path to the exit, then the socket and exit."""
    parent: Dict[str, str] = {"start": "start"}
    chain = ["start"]
    prev = "start"
    for room in empties:
        parent[room] = prev
        prev = room
        chain.append(room)
    locks_left = list(locks)
    rng.shuffle(locks_left)
    if len(empties) + 3 < 10:
        if not locks_left or len(chain) < 3:
            return None
        lock = locks_left.pop(0)
        left, right = chain[1], chain[2]
        if left in gates or right in gates:
            return None
        parent[lock] = left
        parent[right] = lock
    if prev in gates:
        return None
    parent["socket"] = prev
    parent["exit"] = "socket"
    in_tree = list(parent.keys())
    for lock in locks_left:
        candidates = [p for p in in_tree if p not in gates and p != "exit"]
        if not candidates:
            return None
        chosen = _choose_parent(rng, candidates, parent, branch_min, branch_max)
        if chosen is None:
            return None
        parent[lock] = chosen
        in_tree.append(lock)
    pickup_list = sorted(pickups)
    rng.shuffle(pickup_list)
    for node in pickup_list:
        candidates = [
            p for p in in_tree if p != "exit" and not (p in gates and node in gates)
        ]
        if not candidates:
            return None
        chosen = _choose_parent(rng, candidates, parent, branch_min, branch_max)
        if chosen is None:
            return None
        parent[node] = chosen
        in_tree.append(node)
    return parent, in_tree


def _repair_dead_ends(
    nodes: Sequence[str],
    parent_by_child: Dict[str, str],
    pickups: set[str],
    gates: set[str],
    extra_leaves: set[str] | None = None,
) -> bool:
    allowed = set(pickups) | set(extra_leaves or ())
    for _ in range(len(nodes) * 3):
        children = _children(parent_by_child)
        bad = [
            n
            for n in nodes
            if not children.get(n) and n != "exit" and n not in allowed
        ]
        if not bad:
            return True
        # Pickups that can be reparented under a bad node.
        movable = sorted(
            p
            for p in pickups
            if parent_by_child.get(p) != p
        )
        if not movable:
            return False
        target = bad[0]
        donor = movable[0]
        if target in gates and donor in gates:
            return False
        parent_by_child[donor] = target
    return False


def _children(parent_by_child: Dict[str, str]) -> Dict[str, List[str]]:
    children: Dict[str, List[str]] = defaultdict(list)
    for child, parent in parent_by_child.items():
        if child == parent:
            continue
        children[parent].append(child)
    return children


def _dead_ends_ok(
    nodes: Sequence[str],
    parent_by_child: Dict[str, str],
    pickups: set[str],
    extra_leaves: set[str] | None = None,
) -> bool:
    allowed = set(pickups) | set(extra_leaves or ())
    children = _children(parent_by_child)
    for node in nodes:
        if children.get(node):
            continue
        if node != "exit" and node not in allowed:
            return False
    return True


def _side_rooms_ok(
    nodes: Sequence[str],
    parent_by_child: Dict[str, str],
    needed_for: Sequence[Tuple[str, str]],
    cap: int = 4,
) -> bool:
    parents = {child: parent for child, parent in parent_by_child.items() if child != parent}
    on_exit: set[str] = {"exit"}
    changed = True
    while changed:
        changed = False
        for child, parent in parents.items():
            if child in on_exit and parent not in on_exit:
                on_exit.add(parent)
                changed = True
        for src, dst in needed_for:
            if dst in on_exit and src not in on_exit:
                on_exit.add(src)
                changed = True
    side = sum(1 for node in nodes if node not in on_exit)
    return side <= cap
