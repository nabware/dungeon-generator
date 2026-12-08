"""Shared graph for the chips-and-keys generators.

Separate from the thesis dungeon graph. Every graph has the same node count.
Colored pairs and green locks replace empty rooms. A legal graph is a tree
rooted at the start, the socket leads only to the exit, gates are not adjacent,
a leaf is a chip, a key, or the exit, and no key or chip sits behind the gate
that requires it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

COLORS = ("blue", "red", "yellow")


@dataclass(frozen=True)
class ChipsGraph:
    nodes: tuple[str, ...]
    leads_to: tuple[tuple[str, str], ...]
    needed_for: tuple[tuple[str, str], ...]

    @property
    def n_nodes(self) -> int:
        return len(self.nodes)


@dataclass(frozen=True)
class ChipsSpec:
    """One graph mix. Colors are added in blue, red, yellow order.

    n_copies is how many key/lock pairs each included color gets.
    n_green_keys is how many reusable green keys share the green locks.
    Zero means one green key whenever there are green locks.
    """

    n_nodes: int = 100
    n_chips: int = 10
    n_colors: int = 0
    n_green_locks: int = 0
    n_copies: int = 1
    n_green_keys: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.n_colors <= len(COLORS):
            raise ValueError(f"n_colors must be 0..{len(COLORS)}")
        if self.n_copies < 1:
            raise ValueError("n_copies must be at least 1")
        if self.n_chips < 1:
            raise ValueError("n_chips must be at least 1")
        if self.n_green_locks < 0 or self.n_green_keys < 0:
            raise ValueError("green counts must be >= 0")
        if self.green_key_count and self.n_green_locks % self.green_key_count:
            raise ValueError("green locks must divide evenly across green keys")
        if self.n_empty < 0:
            raise ValueError("node budget exceeded")

    @property
    def colors(self) -> tuple[str, ...]:
        return COLORS[: self.n_colors]

    @property
    def green_key_count(self) -> int:
        if self.n_green_locks <= 0:
            return 0
        return self.n_green_keys or 1

    @property
    def n_locks(self) -> int:
        return self.n_colors * self.n_copies + self.n_green_locks

    @property
    def n_keys(self) -> int:
        return self.n_colors * self.n_copies + self.green_key_count

    @property
    def n_empty(self) -> int:
        extra = 2 * self.n_colors * self.n_copies
        if self.n_green_locks:
            extra += self.green_key_count + self.n_green_locks
        return self.n_nodes - 3 - self.n_chips - extra


def _index(name: str) -> int:
    return int(name[name.index("(") + 1 : -1])


def copy_name(stem: str, index: int) -> str:
    """First copy keeps the plain name. Later copies are stem(2), stem(3), ..."""
    if index == 1:
        return stem
    return f"{stem}({index})"


def _head_and_index(name: str) -> tuple[str, int]:
    if "(" in name and name.endswith(")"):
        head, rest = name.split("(", 1)
        return head, int(rest[:-1])
    return name, 1


def _node_key(name: str) -> tuple[int, int, int]:
    head, index = _head_and_index(name)
    if name == "start":
        return (0, 0, 0)
    if head == "empty_room":
        return (1, index, 0)
    if head == "chip":
        return (2, index, 0)
    if head == "green_key":
        return (4, index, 0)
    if head == "green_lock":
        return (4, index, 1)
    if head.endswith("_key"):
        return (3, COLORS.index(head.split("_", 1)[0]), index)
    if head.endswith("_lock"):
        return (3, COLORS.index(head.split("_", 1)[0]), index)
    if name == "socket":
        return (5, 0, 0)
    if name == "exit":
        return (6, 0, 0)
    return (9, 0, 0)


def canonical_graph(
    nodes: set[str] | list[str],
    leads_to: list[tuple[str, str]],
    needed_for: list[tuple[str, str]],
) -> ChipsGraph:
    return ChipsGraph(
        nodes=tuple(sorted(nodes, key=_node_key)),
        leads_to=tuple(sorted(leads_to)),
        needed_for=tuple(sorted(needed_for)),
    )


def _descendants(children: dict[str, list[str]], root: str) -> set[str]:
    seen: set[str] = set()
    stack = list(children.get(root, ()))
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        stack.extend(children.get(current, ()))
    return seen


def _has_cycle(depends: dict[str, set[str]]) -> bool:
    visiting: set[str] = set()
    done: set[str] = set()

    def walk(node: str) -> bool:
        if node in done:
            return False
        if node in visiting:
            return True
        visiting.add(node)
        for nxt in depends.get(node, ()):
            if walk(nxt):
                return True
        visiting.remove(node)
        done.add(node)
        return False

    return any(walk(node) for node in list(depends))


def expected_nodes(spec: ChipsSpec) -> set[str]:
    nodes = {"start", "exit", "socket"}
    nodes.update(f"chip({i})" for i in range(1, spec.n_chips + 1))
    nodes.update(f"empty_room({i})" for i in range(1, spec.n_empty + 1))
    for color in spec.colors:
        for index in range(1, spec.n_copies + 1):
            nodes.add(copy_name(f"{color}_lock", index))
            nodes.add(copy_name(f"{color}_key", index))
    for index in range(1, spec.green_key_count + 1):
        nodes.add(copy_name("green_key", index))
    nodes.update(f"green_lock({i})" for i in range(1, spec.n_green_locks + 1))
    return nodes


def expected_mission(spec: ChipsSpec) -> set[tuple[str, str]]:
    mission = {(f"chip({i})", "socket") for i in range(1, spec.n_chips + 1)}
    mission.add(("socket", "exit"))
    for color in spec.colors:
        for index in range(1, spec.n_copies + 1):
            mission.add((copy_name(f"{color}_key", index), copy_name(f"{color}_lock", index)))
    if spec.green_key_count:
        per_key = spec.n_green_locks // spec.green_key_count
        for key_index in range(1, spec.green_key_count + 1):
            key = copy_name("green_key", key_index)
            start = (key_index - 1) * per_key + 1
            for lock_index in range(start, start + per_key):
                mission.add((key, f"green_lock({lock_index})"))
    return mission


def validate_chips_graph(
    graph: ChipsGraph,
    *,
    n_nodes: int = 100,
    n_chips: int = 10,
    n_colors: int = 0,
    n_green_locks: int = 0,
    n_copies: int = 1,
    n_green_keys: int = 0,
) -> None:
    """Raise ValueError when the graph breaks the chips-and-keys rules."""
    spec = ChipsSpec(
        n_nodes=n_nodes,
        n_chips=n_chips,
        n_colors=n_colors,
        n_green_locks=n_green_locks,
        n_copies=n_copies,
        n_green_keys=n_green_keys,
    )
    nodes = set(graph.nodes)
    if nodes != expected_nodes(spec) or len(graph.nodes) != spec.n_nodes:
        raise ValueError(f"node set is {len(nodes)} nodes, expected {spec.n_nodes}")

    parent: dict[str, str] = {}
    for source, dest in graph.leads_to:
        if dest in parent:
            raise ValueError(f"{dest} has two parents")
        parent[dest] = source
    if set(parent) != nodes:
        raise ValueError("every node needs one parent link")
    if parent.get("start") != "start":
        raise ValueError("start is not the root")

    for node in nodes:
        seen: set[str] = set()
        current = node
        while current != "start":
            if current in seen:
                raise ValueError(f"cycle through {node}")
            seen.add(current)
            if current not in parent:
                raise ValueError(f"{current} has no parent")
            current = parent[current]

    children: dict[str, list[str]] = defaultdict(list)
    for source, dest in graph.leads_to:
        if source != dest:
            children[source].append(dest)
    if set(children["socket"]) != {"exit"}:
        raise ValueError("the socket must lead only to the exit")
    if children["exit"]:
        raise ValueError("the exit must be a leaf")

    locks = {
        copy_name(f"{color}_lock", index)
        for color in spec.colors
        for index in range(1, spec.n_copies + 1)
    }
    locks.update(f"green_lock({i})" for i in range(1, spec.n_green_locks + 1))
    gates = locks | {"socket"}
    for source, dest in graph.leads_to:
        if source != dest and source in gates and dest in gates:
            raise ValueError(f"{source} leads to gate {dest}")

    keys = {
        copy_name(f"{color}_key", index)
        for color in spec.colors
        for index in range(1, spec.n_copies + 1)
    }
    keys.update(copy_name("green_key", index) for index in range(1, spec.green_key_count + 1))
    chips = {node for node in nodes if node.startswith("chip(")}
    pickups = chips | keys
    for node in nodes:
        if children[node]:
            continue
        if node != "exit" and node not in pickups:
            raise ValueError(f"{node} is an empty dead end")

    if set(graph.needed_for) != expected_mission(spec):
        raise ValueError("needed_for does not match the mechanics")

    for src, dst in graph.needed_for:
        if src in _descendants(children, dst):
            raise ValueError(f"{src} sits behind {dst}")

    depends: dict[str, set[str]] = defaultdict(set)
    for src, dst in graph.needed_for:
        for lock in gates:
            if lock != dst and src in _descendants(children, lock):
                depends[dst].add(lock)
    if _has_cycle(depends):
        raise ValueError("lock dependencies cycle")
