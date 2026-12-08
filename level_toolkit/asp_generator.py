from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

from .expressive_range import AspDungeonGraph, dungeon_metrics, mission_keys_are_accessible
from .models import GRID_SIZE, ParsedLevel
from .random_level_generator import (
    CHIP_TILE,
    EXIT_TILE,
    FLOOR_TILE,
    GREEN_KEY_LOCK,
    KEY_LOCK_PAIRS,
    PLAYER_TILE,
    SOCKET_TILE,
    WALL_TILE,
    GeneratedLayout,
    GeneratedRoom,
    _carve_short_connector,
    _is_adjacent_to_any_lock,
    layout_to_artifacts,
    place_tree_rooms,
)

LP_PATH = Path(__file__).with_name("cc_dungeon.lp")

# Particular blue/red/yellow pairs for color_lock(I) / color_key(I).
LOCK_COLORS = {
    1: KEY_LOCK_PAIRS[0],  # blue
    2: KEY_LOCK_PAIRS[1],  # red
    3: KEY_LOCK_PAIRS[2],  # yellow
}


@dataclass(frozen=True)
class AspGeneration:
    graph: AspDungeonGraph
    metrics: Dict[str, float]
    layout: GeneratedLayout | None
    seed: int


def generate_asp_dungeon(
    *,
    seed: int,
    realize: bool = True,
    placement_attempts: int = 80,
    use_green: bool | None = None,
    all_color_locks: bool = False,
    enforce_access: bool = True,
) -> AspGeneration:
    graph = None
    last_error = "no ASP model"
    for offset in range(40):
        attempt_seed = seed + offset
        green = bool(attempt_seed % 2) if use_green is None else use_green
        try:
            candidate = solve_asp_graph(
                seed=attempt_seed,
                use_green=green,
                all_color_locks=all_color_locks,
                enforce_access=enforce_access,
            )
        except RuntimeError as exc:
            last_error = str(exc)
            continue
        # When Clingo already embeds softlock constraints, skip the Python filter.
        if not enforce_access and not graph_keys_are_accessible(candidate):
            last_error = "ASP model had a key or chip behind its own lock"
            continue
        graph = candidate
        seed = attempt_seed
        break
    if graph is None:
        raise RuntimeError(last_error)
    metrics = asdict(dungeon_metrics(graph))
    layout = None
    if realize:
        rng = random.Random(seed)
        layout = realize_asp_graph(graph, rng, attempts=placement_attempts)
    return AspGeneration(graph=graph, metrics=metrics, layout=layout, seed=seed)


def solve_asp_graph(
    *,
    seed: int,
    models: int = 1,
    use_green: bool = False,
    all_color_locks: bool = False,
    enforce_access: bool = True,
) -> AspDungeonGraph:
    graphs = list(
        iter_asp_graphs(
            seed=seed,
            models=models,
            require_accessible=not enforce_access,
            use_green=use_green,
            all_color_locks=all_color_locks,
            enforce_access=enforce_access,
        )
    )
    if not graphs:
        raise RuntimeError(f"ASP dungeon program unsatisfiable (seed={seed})")
    return graphs[0]


class _ShownAtom:
    """One shown atom, enough for `_graph_from_symbols` when Clingo is a subprocess."""

    def __init__(self, name: str, arguments: Sequence[str]) -> None:
        self.name = name
        self.arguments = tuple(arguments)


def _split_term_args(text: str) -> List[str]:
    args: List[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            args.append(text[start:index])
            start = index + 1
    args.append(text[start:])
    return [arg for arg in args if arg]


def _atom_from_text(token: str) -> _ShownAtom:
    if "(" not in token:
        return _ShownAtom(token, ())
    name, rest = token.split("(", 1)
    if not rest.endswith(")"):
        raise ValueError(f"bad Clingo atom: {token}")
    return _ShownAtom(name, _split_term_args(rest[:-1]))


_CLINGO_EXECUTABLE: Path | None = None
_CLINGO_EXECUTABLE_CHECKED = False


def _find_clingo_executable() -> Path | None:
    """Return the Clingo executable, resolving the path once per process.

    Later solves reuse that path. The directory walk is not part of generating
    a level.
    """
    global _CLINGO_EXECUTABLE, _CLINGO_EXECUTABLE_CHECKED
    if _CLINGO_EXECUTABLE_CHECKED:
        return _CLINGO_EXECUTABLE
    _CLINGO_EXECUTABLE_CHECKED = True
    env = os.environ.get("CLINGO")
    if env and Path(env).is_file():
        _CLINGO_EXECUTABLE = Path(env)
        return _CLINGO_EXECUTABLE
    found = shutil.which("clingo")
    if found:
        _CLINGO_EXECUTABLE = Path(found)
        return _CLINGO_EXECUTABLE
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "clingo"
    if local.is_dir():
        matches = sorted(local.rglob("clingo.exe"))
        if matches:
            _CLINGO_EXECUTABLE = matches[-1]
            return _CLINGO_EXECUTABLE
    return None


_CLINGO_MODULE: object | None = None
_CLINGO_MODULE_CHECKED = False


def _load_clingo_module() -> object | None:
    global _CLINGO_MODULE, _CLINGO_MODULE_CHECKED
    if not _CLINGO_MODULE_CHECKED:
        _CLINGO_MODULE_CHECKED = True
        try:
            import clingo

            _CLINGO_MODULE = clingo
        except ImportError:
            _CLINGO_MODULE = None
    return _CLINGO_MODULE


def _solve_one_model(
    *,
    seed: int,
    diverse: int,
    use_green: bool,
    all_color_locks: bool,
    enforce_access: bool,
    extra: Dict[str, int] | None = None,
) -> AspDungeonGraph | None:
    """One fresh Clingo search, asking for a single answer set.

    The executable is preferred. The Python module and the Clingo 5.4
    executable do not return the same model for the same seed, and the
    samples in this project were solved with the executable.
    """
    executable = _find_clingo_executable()
    if executable is not None:
        return _solve_one_model_cli(
            executable,
            seed=seed,
            diverse=diverse,
            use_green=use_green,
            all_color_locks=all_color_locks,
            enforce_access=enforce_access,
            extra=extra,
        )
    clingo = _load_clingo_module()
    if clingo is None:
        raise RuntimeError(
            "clingo is required for ASP generation; pip install clingo, "
            "or set CLINGO to clingo.exe"
        )
    return _solve_one_model_python(
        clingo,
        seed=seed,
        diverse=diverse,
        use_green=use_green,
        all_color_locks=all_color_locks,
        enforce_access=enforce_access,
        extra=extra,
    )


def _clingo_constants(
    *,
    diverse: int,
    use_green: bool,
    all_color_locks: bool,
    enforce_access: bool,
    extra: Dict[str, int] | None = None,
) -> List[str]:
    flags = [
        "-c",
        f"diverse={int(diverse)}",
        "-c",
        f"use_green={1 if use_green else 0}",
        "-c",
        f"all_color_locks={1 if all_color_locks else 0}",
        "-c",
        f"enforce_access={1 if enforce_access else 0}",
    ]
    for name, value in (extra or {}).items():
        flags.extend(["-c", f"{name}={int(value)}"])
    return flags


def _solve_one_model_python(
    clingo: object,
    *,
    seed: int,
    diverse: int,
    use_green: bool,
    all_color_locks: bool,
    enforce_access: bool,
    extra: Dict[str, int] | None = None,
) -> AspDungeonGraph | None:
    ctl = clingo.Control(
        [
            "-n",
            "1",
            "--sign-def=rnd",
            "--seed",
            str(seed),
            *_clingo_constants(
                diverse=diverse,
                use_green=use_green,
                all_color_locks=all_color_locks,
                enforce_access=enforce_access,
                extra=extra,
            ),
        ]
    )
    ctl.load(str(LP_PATH))
    ctl.ground([("base", [])])
    found: List[AspDungeonGraph] = []

    def on_model(model: object) -> None:
        found.append(_graph_from_symbols(model.symbols(shown=True)))

    ctl.solve(on_model=on_model)
    return found[0] if found else None


def _solve_one_model_cli(
    executable: Path,
    *,
    seed: int,
    diverse: int,
    use_green: bool,
    all_color_locks: bool,
    enforce_access: bool,
    extra: Dict[str, int] | None = None,
) -> AspDungeonGraph | None:
    command = [
        str(executable),
        "-n",
        "1",
        "--sign-def=rnd",
        "--seed",
        str(seed),
        *_clingo_constants(
            diverse=diverse,
            use_green=use_green,
            all_color_locks=all_color_locks,
            enforce_access=enforce_access,
            extra=extra,
        ),
        "--outf=2",
        str(LP_PATH),
    ]
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    # Clingo uses 10 for satisfiable and 20 for unsatisfiable.
    if completed.returncode not in (0, 10, 20) or not completed.stdout.strip():
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"clingo failed for seed {seed}: {detail}")
    payload = json.loads(completed.stdout)
    if payload.get("Result") != "SATISFIABLE":
        return None
    witnesses = []
    for call in payload.get("Call", []):
        witnesses.extend(call.get("Witnesses") or [])
    if not witnesses:
        return None
    atoms = [_atom_from_text(token) for token in witnesses[0].get("Value", [])]
    return _graph_from_symbols(atoms)


def _iter_independent_asp_graphs(
    *,
    seed: int,
    models: int,
    require_accessible: bool,
    diverse: int,
    use_green: bool | None,
    all_color_locks: bool,
    enforce_access: bool,
    extra: Dict[str, int] | None = None,
    attempt_limit: int | None = None,
) -> Iterable[AspDungeonGraph]:
    produced = 0
    attempt = 0
    limit = attempt_limit if attempt_limit is not None else max(models * 20, models)
    while produced < models and attempt < limit:
        current_seed = seed + attempt
        attempt += 1
        green_flag = bool(current_seed % 2) if use_green is None else bool(use_green)
        graph = _solve_one_model(
            seed=current_seed,
            diverse=diverse,
            use_green=green_flag,
            all_color_locks=all_color_locks,
            enforce_access=enforce_access,
            extra=extra,
        )
        if graph is None:
            continue
        if require_accessible and not graph_keys_are_accessible(graph):
            continue
        produced += 1
        yield graph


def iter_asp_graphs(
    *,
    seed: int,
    models: int,
    require_accessible: bool = True,
    diverse: int = 0,
    use_green: bool | None = None,
    all_color_locks: bool = False,
    enforce_access: bool = True,
    independent: bool = False,
    extra_constants: Dict[str, int] | None = None,
) -> Iterable[AspDungeonGraph]:
    """Yield accepted ASP graphs.

    `independent=False` enumerates several models from one Clingo search.
    `independent=True` starts a fresh one-model search at each seed. That is
    the expressive-range sample: neighboring answer sets from one backtracking
    run are not treated as separate draws.
    """
    if independent:
        yield from _iter_independent_asp_graphs(
            seed=seed,
            models=models,
            require_accessible=require_accessible,
            diverse=diverse,
            use_green=use_green,
            all_color_locks=all_color_locks,
            enforce_access=enforce_access,
            extra=extra_constants,
        )
        return
    try:
        import clingo
    except ImportError as extra:
        raise RuntimeError("clingo is required for ASP generation; pip install clingo") from extra

    produced = 0
    current_seed = seed
    while produced < models:
        remaining = models - produced
        # With Clingo softlock rules, ask for exactly the remaining models.
        ask = remaining * 2 if require_accessible else remaining
        green_flag = (
            bool(current_seed % 2) if use_green is None else bool(use_green)
        )
        # Avoid --rand-freq=1 with softlock reachability rules (can be 100x+ slower).
        ctl = clingo.Control(
            [
                "-n",
                str(max(1, ask)),
                "--sign-def=rnd",
                "--seed",
                str(current_seed),
                "-c",
                f"diverse={int(diverse)}",
                "-c",
                f"use_green={1 if green_flag else 0}",
                "-c",
                f"all_color_locks={1 if all_color_locks else 0}",
                "-c",
                f"enforce_access={1 if enforce_access else 0}",
            ]
        )
        ctl.load(str(LP_PATH))
        ctl.ground([("base", [])])
        found: List[AspDungeonGraph] = []

        def on_model(model: object) -> None:
            found.append(_graph_from_symbols(model.symbols(shown=True)))

        result = ctl.solve(on_model=on_model)
        if not result.satisfiable and not found:
            current_seed += 1
            if current_seed - seed > models * 20:
                break
            continue
        for graph in found:
            if require_accessible and not graph_keys_are_accessible(graph):
                continue
            produced += 1
            yield graph
            if produced >= models:
                return
        current_seed += 1
        if current_seed - seed > models * 20:
            break

def graph_keys_are_accessible(graph: AspDungeonGraph) -> bool:
    """Reject Fig. 2-style models: a key/chip behind the lock it is supposed to open."""
    parent_by_child = {
        child: parent for parent, child in graph.paft if parent != child
    }
    return mission_keys_are_accessible(
        parent_by_child=parent_by_child,
        needed_for=graph.taft,
        lock_nodes=graph.locks,
    )


def realize_asp_graph(
    graph: AspDungeonGraph, rng: random.Random, *, attempts: int = 80
) -> GeneratedLayout:
    names = list(graph.nodes)
    name_to_id = {name: index for index, name in enumerate(names, start=1)}
    parent_by_room_id = _parent_map(graph, name_to_id)
    exit_id = name_to_id[graph.exit_name]
    start_id = name_to_id[graph.start_name]
    room_ids = [name_to_id[name] for name in names]
    last_error = "could not embed ASP graph in 32x32 grid"
    for _ in range(attempts):
        sizes = {name_to_id[name]: _room_size(name, rng) for name in names}
        rooms = place_tree_rooms(
            rng,
            root_id=start_id,
            parent_by_room_id=parent_by_room_id,
            room_ids=room_ids,
            exit_room_ids=(exit_id,),
            sizes=sizes,
        )
        if len(rooms) != len(names):
            continue
        edges = _undirected_edges(parent_by_room_id, room_ids)
        try:
            level = _build_level_from_asp_rooms(
                rng=rng,
                graph=graph,
                rooms=rooms,
                name_to_id=name_to_id,
                edges=edges,
            )
        except RuntimeError as exc:
            last_error = str(exc)
            continue
        return GeneratedLayout(level=level, rooms=tuple(rooms), room_edges=edges)
    raise RuntimeError(last_error)


def graph_room_placements(
    graph: AspDungeonGraph, rooms: Sequence[GeneratedRoom]
) -> Dict[str, Tuple[float, float, float, float]]:
    """Map each ASP node to (center_x, center_y, width, height) in 32x32 tile space, y down."""
    id_to_name = {index: name for index, name in enumerate(graph.nodes, start=1)}
    placements: Dict[str, Tuple[float, float, float, float]] = {}
    for room in rooms:
        name = id_to_name.get(room.room_id)
        if name is None:
            continue
        placements[name] = (
            room.x + room.width / 2.0,
            room.y + room.height / 2.0,
            float(room.width),
            float(room.height),
        )
    return placements


def asp_layout_artifacts(generation: AspGeneration) -> Dict[str, object]:
    if generation.layout is None:
        raise RuntimeError("ASP generation was not realized as a Chip's Challenge level")
    artifacts = layout_to_artifacts(generation.layout)
    artifacts["asp_graph"] = {
        "nodes": list(generation.graph.nodes),
        "paft": [list(edge) for edge in generation.graph.paft],
        "taft": [list(edge) for edge in generation.graph.taft],
        "kinds": generation.graph.kinds,
        "critical": list(generation.graph.critical),
        "exploration": list(generation.graph.exploration),
    }
    artifacts["metrics"] = generation.metrics
    artifacts["seed"] = generation.seed
    return artifacts


def _graph_from_symbols(symbols: Sequence[object]) -> AspDungeonGraph:
    nodes: set[str] = set()
    paft: List[Tuple[str, str]] = []
    taft: List[Tuple[str, str]] = []
    critical: set[str] = set()
    exploration: set[str] = set()
    locks: set[str] = set()
    keys: set[str] = set()
    rewards: set[str] = set()
    for symbol in symbols:
        name = symbol.name
        args = tuple(str(arg) for arg in symbol.arguments)
        if name == "node" and len(args) == 1:
            nodes.add(args[0])
        elif name in {"leads_to", "paft"} and len(args) == 2:
            paft.append((args[0], args[1]))
        elif name in {"needed_for", "taft"} and len(args) == 2:
            taft.append((args[0], args[1]))
        elif name in {"on_exit_path", "critical"} and len(args) == 1:
            critical.add(args[0])
        elif name in {"side_room", "exploration"} and len(args) == 1:
            exploration.add(args[0])
        elif name in {"gate", "lock"} and len(args) == 1:
            locks.add(args[0])
        elif name in {"pickup", "keyy", "rewd"} and len(args) == 1:
            if name == "keyy":
                keys.add(args[0])
            rewards.add(args[0])
    kinds = {node: _kind_of(node) for node in nodes}
    start_name = next((node for node in nodes if kinds[node] == "start"), "start")
    exit_name = next((node for node in nodes if kinds[node] == "exit"), "exit")
    if not keys:
        keys = {node for node, kind in kinds.items() if kind == "key"}
    if not rewards:
        rewards = {node for node, kind in kinds.items() if kind in {"key", "chip", "exit"}}
    ordered = _stable_node_order(nodes, paft, start_name)
    return AspDungeonGraph(
        nodes=tuple(ordered),
        paft=tuple(sorted(paft)),
        taft=tuple(sorted(taft)),
        kinds=kinds,
        critical=tuple(sorted(critical)),
        exploration=tuple(sorted(exploration)),
        locks=tuple(sorted(locks)),
        keys=tuple(sorted(keys)),
        rewards=tuple(sorted(rewards)),
        start_name=start_name,
        exit_name=exit_name,
    )


def _kind_of(node: str) -> str:
    if node in {"start", "exit", "socket"}:
        return node
    prefix = node.split("(", 1)[0]
    return {
        "empty_room": "empty room",
        "color_key": "key",
        "color_lock": "lock",
        "green_key": "key",
        "green_lock": "lock",
        "sk": "key",
        "sl": "lock",
        "chip": "chip",
        "optional_room": "empty room",
    }.get(prefix, prefix)


def _node_index(node: str) -> int | None:
    if "(" not in node:
        return None
    inner = node[node.find("(") + 1 : node.rfind(")")]
    try:
        return int(inner)
    except ValueError:
        return None


def _stable_node_order(
    nodes: Iterable[str], paft: Sequence[Tuple[str, str]], start_name: str
) -> List[str]:
    children: Dict[str, List[str]] = defaultdict(list)
    for parent, child in paft:
        if parent == child:
            continue
        children[parent].append(child)
    for child_list in children.values():
        child_list.sort()
    order: List[str] = []
    seen = {start_name}
    q = deque([start_name])
    while q:
        current = q.popleft()
        order.append(current)
        for nxt in children.get(current, []):
            if nxt in seen:
                continue
            seen.add(nxt)
            q.append(nxt)
    for node in sorted(nodes):
        if node not in seen:
            order.append(node)
    return order


def _parent_map(graph: AspDungeonGraph, name_to_id: Dict[str, int]) -> Dict[int, int]:
    parent_by_room_id: Dict[int, int] = {}
    for parent, child in graph.paft:
        if parent == child:
            continue
        parent_by_room_id[name_to_id[child]] = name_to_id[parent]
    start_id = name_to_id[graph.start_name]
    parent_by_room_id[start_id] = start_id
    return parent_by_room_id


def _undirected_edges(
    parent_by_room_id: Dict[int, int], room_ids: Sequence[int]
) -> Dict[int, Tuple[int, ...]]:
    adjacency: Dict[int, set[int]] = {rid: set() for rid in room_ids}
    for child, parent in parent_by_room_id.items():
        if child == parent:
            continue
        adjacency[parent].add(child)
        adjacency[child].add(parent)
    return {rid: tuple(sorted(neighbors)) for rid, neighbors in adjacency.items()}


def _room_size(name: str, rng: random.Random) -> Tuple[int, int]:
    kind = _kind_of(name)
    if kind == "exit":
        return 1, 1
    if kind in {"socket", "lock", "key"}:
        return 2, 2
    if kind == "start":
        return 3, 3
    return rng.randint(2, 4), rng.randint(2, 4)


def _build_level_from_asp_rooms(
    *,
    rng: random.Random,
    graph: AspDungeonGraph,
    rooms: Sequence[GeneratedRoom],
    name_to_id: Dict[str, int],
    edges: Dict[int, Tuple[int, ...]],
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
            carved = _carve_short_connector(rng, bottom, room_by_id[pair[0]], room_by_id[pair[1]])
            if carved is None:
                raise RuntimeError("failed to carve connector for ASP rooms")
            doorway_a, doorway_b, carved_tile_ids = carved
            doorway_tiles = {
                pair[0]: doorway_a[1] * GRID_SIZE + doorway_a[0],
                pair[1]: doorway_b[1] * GRID_SIZE + doorway_b[0],
            }
            corridor_tile_ids = tuple(
                tile_id
                for tile_id in carved_tile_ids
                if tile_id not in room_tile_set_by_id[pair[0]]
                and tile_id not in room_tile_set_by_id[pair[1]]
                and tile_id not in doorway_tiles.values()
            )
            if not corridor_tile_ids:
                corridor_tile_ids = tuple(doorway_tiles.values())
            corridor_tiles_by_pair[pair] = corridor_tile_ids

    exit_room = room_by_id[name_to_id[graph.exit_name]]
    exit_tile = exit_room.tile_node_ids[0]
    bottom[exit_tile] = EXIT_TILE

    start_room = room_by_id[name_to_id[graph.start_name]]
    start_tile = rng.choice(start_room.tile_node_ids)
    top[start_tile] = PLAYER_TILE

    forbidden = {start_tile, exit_tile}
    socket_tile = _place_gate_on_parent_edge(
        bottom=bottom,
        top=top,
        graph=graph,
        name_to_id=name_to_id,
        corridor_tiles_by_pair=corridor_tiles_by_pair,
        child_name=graph.exit_name,
        gate_tile=SOCKET_TILE,
        forbidden=forbidden,
    )
    if socket_tile is None:
        raise RuntimeError("failed to place socket on exit corridor")
    forbidden.add(socket_tile)

    for node in graph.nodes:
        if graph.kinds[node] != "lock" or node == "socket":
            continue
        _key_tile, lock_tile = _key_lock_tiles(node)
        placed = _place_gate_on_parent_edge(
            bottom=bottom,
            top=top,
            graph=graph,
            name_to_id=name_to_id,
            corridor_tiles_by_pair=corridor_tiles_by_pair,
            child_name=node,
            gate_tile=lock_tile,
            forbidden=forbidden,
        )
        if placed is None:
            raise RuntimeError(f"failed to place lock for {node}")
        forbidden.add(placed)

    required_chips = 0
    for node in graph.nodes:
        kind = graph.kinds[node]
        room = room_by_id[name_to_id[node]]
        if kind == "key":
            key_tile, _lock_tile = _key_lock_tiles(node)
            _place_item(top, bottom, room, key_tile, forbidden, rng)
        elif kind == "chip":
            _place_item(top, bottom, room, CHIP_TILE, forbidden, rng)
            required_chips += 1

    if required_chips <= 0:
        raise RuntimeError("ASP graph contained no required chips")

    return ParsedLevel(
        set_id="ASP",
        level_number=1,
        level_index=1,
        dat_path="generated",
        title="ASP Dungeon",
        time_limit=0,
        chips_required=required_chips,
        bottom_layer=tuple(bottom),
        top_layer=tuple(top),
        metadata={
            "seed": str(rng.randrange(0, 1_000_000_000)),
            "generator": "asp",
        },
    )


def _key_lock_tiles(node: str) -> Tuple[int, int]:
    """Return (key_tile, lock_tile) for an ASP key or lock node name."""
    if node == "green_key" or node.startswith("green_lock"):
        return GREEN_KEY_LOCK
    color_index = _node_index(node) or 1
    return LOCK_COLORS.get(color_index, KEY_LOCK_PAIRS[0])


def _place_gate_on_parent_edge(
    *,
    bottom: List[int],
    top: List[int],
    graph: AspDungeonGraph,
    name_to_id: Dict[str, int],
    corridor_tiles_by_pair: Dict[Tuple[int, int], Tuple[int, ...]],
    child_name: str,
    gate_tile: int,
    forbidden: set[int],
) -> int | None:
    parent_name = next((parent for parent, child in graph.paft if child == child_name and parent != child), None)
    if parent_name is None:
        return None
    pair = (
        min(name_to_id[parent_name], name_to_id[child_name]),
        max(name_to_id[parent_name], name_to_id[child_name]),
    )
    candidates = [
        tile_id
        for tile_id in corridor_tiles_by_pair.get(pair, ())
        if tile_id not in forbidden
        and bottom[tile_id] == FLOOR_TILE
        and top[tile_id] == 0x00
        and not _is_adjacent_to_any_lock(bottom, tile_id)
    ]
    if not candidates:
        return None
    chosen = candidates[len(candidates) // 2]
    bottom[chosen] = gate_tile
    return chosen


def _place_item(
    top: List[int],
    bottom: List[int],
    room: GeneratedRoom,
    tile: int,
    forbidden: set[int],
    rng: random.Random,
) -> None:
    candidates = [
        tile_id
        for tile_id in room.tile_node_ids
        if tile_id not in forbidden and bottom[tile_id] == FLOOR_TILE and top[tile_id] == 0x00
    ]
    if not candidates:
        raise RuntimeError(f"no free tile for item in room {room.room_id}")
    chosen = rng.choice(candidates)
    top[chosen] = tile
    forbidden.add(chosen)
