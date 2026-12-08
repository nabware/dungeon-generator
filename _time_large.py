"""Time one performance graph at 100 and 1000 nodes."""
import random
import time
from pathlib import Path

from level_toolkit.asp_generator import (
    _clingo_constants,
    _find_clingo_executable,
    graph_keys_are_accessible,
)
from level_toolkit.asp_like_random import _try_build_asp_like_graph
from run_followup_experiments import _procedural_to_asp
from run_generator_scaling import OVERLAY, _graph_from_payload, _run_clingo, _stats_from_payload

ROOT = Path(__file__).resolve().parent
LP = ROOT / "level_toolkit" / "cc_dungeon_performance.lp"
executable = _find_clingo_executable()
print(f"clingo path known: {executable}", flush=True)


def mix_for(nodes: int) -> dict:
    # start, socket, exit, one lock, its key, three chips, and the rest empty.
    empty = nodes - 3 - 2 - 3
    return {
        "target_nodes": nodes,
        "n_empty": empty,
        "n_lock": 1,
        "n_chip": 3,
        "use_green": False,
        "n_green_locks": 0,
    }


def time_asp(nodes: int, mix: dict) -> None:
    command = [
        str(executable),
        "-n", "1", "--sign-def=rnd", "--seed", "1",
        *_clingo_constants(
            diverse=0,
            use_green=False,
            all_color_locks=False,
            enforce_access=True,
            extra={
                "empty_min": mix["n_empty"],
                "empty_max": mix["n_empty"],
                "allow_empty_dead_ends": 1,
                "side_room_max": -1,
                "scale_nodes": nodes,
                "scale_empty": mix["n_empty"],
                "scale_locks": 1,
                "scale_chips": 3,
                "scale_green_locks": 0,
            },
        ),
        "--outf=2",
        "--stats=2",
        str(LP),
        str(OVERLAY),
    ]
    started = time.perf_counter_ns()
    code, payload, error = _run_clingo(executable, command, 600.0)
    graph = _graph_from_payload(payload) if payload and payload.get("Result") == "SATISFIABLE" else None
    status = "accepted"
    if graph is not None and not graph_keys_are_accessible(graph):
        graph = None
        status = "inaccessible"
    elif graph is None:
        status = (payload or {}).get("Result") or error or str(code)
    wall = (time.perf_counter_ns() - started) / 1_000_000_000
    stats = _stats_from_payload(payload or {})
    print(
        f"asp {nodes} {status} {wall:.6f}s nodes {len(graph.nodes) if graph else 0} "
        f"solve {stats['clingo_solve']} total {stats['clingo_total']}",
        flush=True,
    )


def time_proc(nodes: int, mix: dict) -> None:
    rng = random.Random(1)
    started = time.perf_counter_ns()
    built = None
    attempts = 0
    for _ in range(100000):
        attempts += 1
        built = _try_build_asp_like_graph(
            rng,
            n_lock=mix["n_lock"],
            n_chip=mix["n_chip"],
            use_green=False,
            n_empty=mix["n_empty"],
            n_green_locks=0,
            allow_empty_dead_ends=True,
            side_room_cap=None,
        )
        if built is not None:
            break
    wall = (time.perf_counter_ns() - started) / 1_000_000_000
    graph = _procedural_to_asp(built) if built is not None else None
    print(
        f"procedural {nodes} {'accepted' if graph else 'failed'} {wall:.6f}s "
        f"attempts {attempts} nodes {len(graph.nodes) if graph else 0}",
        flush=True,
    )


for nodes in (200,):
    mix = mix_for(nodes)
    print(f"size {nodes} empty {mix['n_empty']}", flush=True)
    time_proc(nodes, mix)
    time_asp(nodes, mix)
