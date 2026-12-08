"""Time each stage of one legal generation graph, before room packing.

Baseline seeds match the expressive-range sample: Clingo seed 1, procedural
stream Random(10001). A legal graph is the first accepted graph. Rectangle
packing is not called.

The ASP stage split launches the same executable as the project generator and
adds --stats=2 so Clingo's own clocks can be read. The procedural split records
nanoseconds inside the real sampler. A separate production call, without that
stats flag and without the procedural stage recorder, checks that the graph is
the same one and reports the wall-clock cost of the call the experiments use.
"""

from __future__ import annotations

import gc
import json
import platform
import random
import statistics
import subprocess
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from level_toolkit.asp_generator import (
    LP_PATH,
    _atom_from_text,
    _clingo_constants,
    _find_clingo_executable,
    _graph_from_symbols,
    _kind_of,
    _solve_one_model,
    graph_keys_are_accessible,
)
from level_toolkit.asp_like_random import _try_build_asp_like_graph, sample_asp_like_graph
from level_toolkit.expressive_range import AspDungeonGraph, dungeon_metrics

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "outputs" / "one_legal_graph_stages"
REPS = 5
ASP_SEED = 1
PROCEDURAL_SEED = 10001
MAX_ASP_ATTEMPTS = 40

ASP_STAGES = (
    ("process", "Clingo process"),
    ("parse_json", "Parse Clingo JSON"),
    ("build_graph", "Build the generation graph"),
    ("access", "Accessibility check"),
)

PROC_STAGES = (
    ("inventory", "Draw the node inventory"),
    ("attach_internals", "Attach empty rooms and locks"),
    ("attach_socket_exit", "Attach the socket and exit"),
    ("attach_pickups", "Attach keys and chips"),
    ("optional_rooms", "Optional rooms and coverage check"),
    ("dead_end_repair", "Dead-end repair"),
    ("dead_end_check", "Dead-end check"),
    ("spine_check", "Spine check"),
    ("needed_for", "Build needed_for"),
    ("side_room", "Side-room check"),
    ("softlock", "Softlock check"),
)


def _ms(ns: float) -> float:
    return ns / 1_000_000


def _fmt(ns: float) -> str:
    ms = _ms(ns)
    if abs(ms) >= 1:
        return f"{ms:.2f} ms"
    return f"{ms * 1000:.1f} us"


def _median(values: list[float]) -> float:
    return float(statistics.median(values))


def _proc_key(graph) -> tuple:
    nodes, parent, _start, _exit_name, needed = graph
    return (tuple(nodes), tuple(sorted(parent.items())), tuple(needed))


def _asp_key(graph: AspDungeonGraph) -> tuple:
    return (graph.nodes, graph.paft, graph.taft)


def _to_asp(graph_tuple) -> AspDungeonGraph:
    nodes, parent_by_child, start_name, exit_name, needed_for = graph_tuple
    kinds = {name: _kind_of(name) for name in nodes}
    paft = tuple(sorted((parent, child) for child, parent in parent_by_child.items()))
    return AspDungeonGraph(
        nodes=tuple(nodes),
        paft=paft,
        taft=tuple(sorted(needed_for)),
        kinds=kinds,
        critical=(),
        exploration=(),
        locks=tuple(sorted(name for name, kind in kinds.items() if kind == "lock")),
        keys=tuple(sorted(name for name, kind in kinds.items() if kind == "key")),
        rewards=tuple(
            sorted(name for name, kind in kinds.items() if kind in {"key", "chip", "exit"})
        ),
        start_name=start_name,
        exit_name=exit_name,
    )


def _spine(graph: AspDungeonGraph) -> int:
    parent = {child: parent for parent, child in graph.paft if parent != child}
    parent.setdefault(graph.start_name, graph.start_name)
    node = graph.exit_name
    seen: set[str] = set()
    count = 0
    while node not in seen:
        seen.add(node)
        count += 1
        if node == graph.start_name:
            return count
        node = parent[node]
    return count


def _graph_summary(graph: AspDungeonGraph) -> dict:
    metrics = dungeon_metrics(graph)
    kinds = graph.kinds
    return {
        "nodes": len(graph.nodes),
        "spine": _spine(graph),
        "mission_linearity": metrics.mission_linearity,
        "map_linearity": metrics.map_linearity,
        "path_redundancy": metrics.path_redundancy,
        "chips": sum(kind == "chip" for kind in kinds.values()),
        "locks": sum(kind == "lock" for kind in kinds.values()),
        "keys": sum(kind == "key" for kind in kinds.values()),
        "empty_rooms": sum(kind == "empty room" for kind in kinds.values()),
    }


def _warmup() -> None:
    _solve_one_model(
        seed=900001,
        diverse=0,
        use_green=True,
        all_color_locks=False,
        enforce_access=True,
        extra=None,
    )
    sample_asp_like_graph(random.Random(2))


def _asp_attempt(executable: Path, seed: int) -> dict:
    parts = {name: 0 for name, _label in ASP_STAGES}
    command = [
        str(executable),
        "-n",
        "1",
        "--sign-def=rnd",
        "--seed",
        str(seed),
        *_clingo_constants(
            diverse=0,
            use_green=bool(seed % 2),
            all_color_locks=False,
            enforce_access=True,
            extra=None,
        ),
        "--outf=2",
        "--stats=2",
        str(LP_PATH),
    ]
    started = time.perf_counter_ns()
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    parts["process"] = time.perf_counter_ns() - started
    if completed.returncode not in (0, 10, 20) or not completed.stdout.strip():
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"clingo failed for seed {seed}: {detail}")
    started = time.perf_counter_ns()
    payload = json.loads(completed.stdout)
    parts["parse_json"] = time.perf_counter_ns() - started
    started = time.perf_counter_ns()
    graph = None
    if payload.get("Result") == "SATISFIABLE":
        atoms = []
        for call in payload.get("Call") or []:
            for witness in call.get("Witnesses") or []:
                atoms.extend(_atom_from_text(token) for token in witness.get("Value") or [])
        if atoms:
            graph = _graph_from_symbols(atoms)
    parts["build_graph"] = time.perf_counter_ns() - started
    accepted = False
    if graph is not None:
        started = time.perf_counter_ns()
        accepted = graph_keys_are_accessible(graph)
        parts["access"] = time.perf_counter_ns() - started
    clock = {key: float(value) for key, value in (payload.get("Time") or {}).items()}
    return {
        "seed": seed,
        "result": payload.get("Result"),
        "accepted": accepted,
        "parts_ns": parts,
        "clock_s": clock,
        "graph": graph if accepted else None,
    }


def _measure_asp_stages(executable: Path) -> dict:
    attempts = []
    seed = ASP_SEED
    while len(attempts) < MAX_ASP_ATTEMPTS:
        attempt = _asp_attempt(executable, seed)
        attempts.append(attempt)
        seed += 1
        if attempt["accepted"]:
            break
    else:
        raise RuntimeError(f"ASP accepted no graph in {MAX_ASP_ATTEMPTS} seeds from {ASP_SEED}")
    totals = {name: 0 for name, _label in ASP_STAGES}
    solve_ns = 0.0
    clingo_total_ns = 0.0
    for attempt in attempts:
        for name, value in attempt["parts_ns"].items():
            totals[name] += value
        clock = attempt["clock_s"]
        solve_ns += clock.get("Solve", 0.0) * 1_000_000_000
        clingo_total_ns += clock.get("Total", 0.0) * 1_000_000_000
    graph = attempts[-1]["graph"]
    started = time.perf_counter_ns()
    summary = _graph_summary(graph)
    metrics_ns = time.perf_counter_ns() - started
    return {
        "attempts": len(attempts),
        "accepted_seed": attempts[-1]["seed"],
        "results": [attempt["result"] for attempt in attempts],
        "stage_ns": totals,
        "solve_ns": solve_ns,
        "clingo_total_ns": clingo_total_ns,
        "process_overhead_ns": totals["process"] - clingo_total_ns,
        "metrics_ns": metrics_ns,
        "summary": summary,
        "key": _asp_key(graph),
        "clocks": [attempt["clock_s"] for attempt in attempts],
    }


def _measure_asp_production() -> dict:
    seed = ASP_SEED
    attempts = 0
    started = time.perf_counter_ns()
    graph = None
    while attempts < MAX_ASP_ATTEMPTS:
        attempts += 1
        graph = _solve_one_model(
            seed=seed,
            diverse=0,
            use_green=bool(seed % 2),
            all_color_locks=False,
            enforce_access=True,
            extra=None,
        )
        if graph is not None and graph_keys_are_accessible(graph):
            break
        graph = None
        seed += 1
    wall_ns = time.perf_counter_ns() - started
    if graph is None:
        raise RuntimeError("production ASP accepted no graph")
    return {"attempts": attempts, "wall_ns": wall_ns, "accepted_seed": seed, "key": _asp_key(graph)}


def _measure_proc_stages() -> dict:
    rng = random.Random(PROCEDURAL_SEED)
    stages: dict[str, int] = {}
    reasons: list[str] = []
    attempt_walls: list[int] = []
    graph = None
    for _attempt in range(1, 2001):
        started = time.perf_counter_ns()
        graph = _try_build_asp_like_graph(rng, stages=stages, rejections=reasons)
        attempt_walls.append(time.perf_counter_ns() - started)
        if graph is not None:
            break
    if graph is None:
        raise RuntimeError("procedural sampler accepted no graph")
    started = time.perf_counter_ns()
    asp_graph = _to_asp(graph)
    convert_ns = time.perf_counter_ns() - started
    started = time.perf_counter_ns()
    summary = _graph_summary(asp_graph)
    metrics_ns = time.perf_counter_ns() - started
    stage_ns = {name: int(stages.get(name, 0)) for name, _label in PROC_STAGES}
    return {
        "attempts": len(attempt_walls),
        "rejections": dict(Counter(reasons)),
        "stage_ns": stage_ns,
        "stage_calls": {name: int(stages.get(f"n_{name}", 0)) for name, _label in PROC_STAGES},
        "attempt_wall_ns": sum(attempt_walls),
        "accepted_attempt_ns": attempt_walls[-1],
        "rejected_attempt_ns": sum(attempt_walls[:-1]),
        "convert_ns": convert_ns,
        "metrics_ns": metrics_ns,
        "summary": summary,
        "key": _proc_key(graph),
    }


def _measure_proc_production() -> dict:
    reasons: list[str] = []
    started = time.perf_counter_ns()
    graph, attempts = sample_asp_like_graph(random.Random(PROCEDURAL_SEED), rejections=reasons)
    wall_ns = time.perf_counter_ns() - started
    return {
        "attempts": attempts,
        "wall_ns": wall_ns,
        "rejections": dict(Counter(reasons)),
        "key": _proc_key(graph),
    }


def _stage_rows(order: tuple, samples: list[dict], total_key: str = "stage_ns") -> list[dict]:
    rows = []
    totals = [_median([sum(sample[total_key].values()) for sample in samples])]
    total = totals[0]
    for name, label in order:
        values = [sample[total_key][name] for sample in samples]
        med = _median(values)
        rows.append(
            {
                "stage": name,
                "label": label,
                "median_ns": med,
                "min_ns": min(values),
                "max_ns": max(values),
                "share": (med / total) if total else 0.0,
            }
        )
    return rows


def _check_same(label: str, keys: list) -> None:
    first = keys[0]
    for index, key in enumerate(keys[1:], start=2):
        if key != first:
            raise RuntimeError(f"{label} graph changed between repetition 1 and {index}")


def main() -> None:
    executable = _find_clingo_executable()
    if executable is None:
        raise RuntimeError("clingo executable was not found")
    version = subprocess.run(
        [str(executable), "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )
    version_line = (version.stdout or version.stderr).splitlines()[0].strip()
    _warmup()

    asp_stages = []
    asp_production = []
    proc_stages = []
    proc_production = []
    for _rep in range(REPS):
        gc.collect()
        asp_stages.append(_measure_asp_stages(executable))
        gc.collect()
        asp_production.append(_measure_asp_production())
        gc.collect()
        proc_stages.append(_measure_proc_stages())
        gc.collect()
        proc_production.append(_measure_proc_production())

    _check_same("ASP staged", [row["key"] for row in asp_stages])
    _check_same("ASP production", [row["key"] for row in asp_production])
    _check_same("procedural staged", [row["key"] for row in proc_stages])
    _check_same("procedural production", [row["key"] for row in proc_production])
    if asp_stages[0]["key"] != asp_production[0]["key"]:
        raise RuntimeError("ASP --stats=2 graph does not match the project generator")
    if proc_stages[0]["key"] != proc_production[0]["key"]:
        raise RuntimeError("staged procedural graph does not match the project sampler")
    if asp_stages[0]["attempts"] != asp_production[0]["attempts"]:
        raise RuntimeError("ASP attempt count differs between the staged and production calls")
    if proc_stages[0]["attempts"] != proc_production[0]["attempts"]:
        raise RuntimeError("procedural attempt count differs between the staged and production calls")
    if proc_stages[0]["rejections"] != proc_production[0]["rejections"]:
        raise RuntimeError("procedural rejection counts differ between the staged and production calls")

    asp_rows = _stage_rows(ASP_STAGES, asp_stages)
    proc_rows = _stage_rows(PROC_STAGES, proc_stages)
    for row in proc_rows:
        calls = [sample["stage_calls"][row["stage"]] for sample in proc_stages]
        row["calls"] = int(_median(calls))

    asp_total = sum(row["median_ns"] for row in asp_rows)
    proc_stage_total = sum(row["median_ns"] for row in proc_rows)
    proc_wall = _median([sample["attempt_wall_ns"] for sample in proc_stages])
    report = {
        "measured_at": datetime.now().isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "clingo": version_line,
        "clingo_path": str(executable),
        "repetitions": REPS,
        "packing": "not run",
        "asp": {
            "seed": ASP_SEED,
            "accepted_seed": asp_stages[0]["accepted_seed"],
            "attempts": asp_stages[0]["attempts"],
            "results": asp_stages[0]["results"],
            "graph": asp_stages[0]["summary"],
            "production_wall_ns": {
                "median": _median([row["wall_ns"] for row in asp_production]),
                "min": min(row["wall_ns"] for row in asp_production),
                "max": max(row["wall_ns"] for row in asp_production),
            },
            "staged_total_ns": asp_total,
            "stages": asp_rows,
            "clingo_solve_ns": _median([row["solve_ns"] for row in asp_stages]),
            "clingo_total_ns": _median([row["clingo_total_ns"] for row in asp_stages]),
            "clingo_nonsolve_ns": _median(
                [row["clingo_total_ns"] - row["solve_ns"] for row in asp_stages]
            ),
            "process_overhead_ns": _median([row["process_overhead_ns"] for row in asp_stages]),
            "metrics_ns": _median([row["metrics_ns"] for row in asp_stages]),
            "clocks": asp_stages[0]["clocks"],
        },
        "procedural": {
            "seed": PROCEDURAL_SEED,
            "attempts": proc_stages[0]["attempts"],
            "rejections": proc_stages[0]["rejections"],
            "graph": proc_stages[0]["summary"],
            "production_wall_ns": {
                "median": _median([row["wall_ns"] for row in proc_production]),
                "min": min(row["wall_ns"] for row in proc_production),
                "max": max(row["wall_ns"] for row in proc_production),
            },
            "attempt_wall_ns": proc_wall,
            "accepted_attempt_ns": _median([row["accepted_attempt_ns"] for row in proc_stages]),
            "rejected_attempt_ns": _median([row["rejected_attempt_ns"] for row in proc_stages]),
            "staged_total_ns": proc_stage_total,
            "unaccounted_ns": proc_wall - proc_stage_total,
            "stages": proc_rows,
            "convert_ns": _median([row["convert_ns"] for row in proc_stages]),
            "metrics_ns": _median([row["metrics_ns"] for row in proc_stages]),
        },
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "one_legal_graph.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    _print_report(report)


def _print_report(report: dict) -> None:
    print(f"Measured {report['measured_at']} on {report['platform']}")
    print(report["clingo"])
    print("Room packing was not run. Medians of", report["repetitions"], "repetitions.")
    print()
    asp = report["asp"]
    graph = asp["graph"]
    print(
        f"ASP baseline, seed {asp['seed']}, accepted seed {asp['accepted_seed']}, "
        f"{asp['attempts']} Clingo invocation(s): {', '.join(asp['results'])}"
    )
    print(
        f"  graph: {graph['nodes']} nodes, spine {graph['spine']}, "
        f"{graph['empty_rooms']} empty, {graph['chips']} chips, "
        f"{graph['keys']} keys, {graph['locks']} locks"
    )
    print(
        "  metrics:"
        f" mission {graph['mission_linearity']:.3f},"
        f" map {graph['map_linearity']:.3f},"
        f" redundancy {graph['path_redundancy']:.3f}"
    )
    print(f"  production call: {_fmt(asp['production_wall_ns']['median'])}")
    print(f"  staged sum:      {_fmt(asp['staged_total_ns'])}")
    for row in asp["stages"]:
        print(f"    {row['label']:<32} {_fmt(row['median_ns']):>10}  {row['share'] * 100:5.1f}%")
    print("  inside the Clingo process, from Clingo's own clocks:")
    print(f"    Time.Solve (search)              {_fmt(asp['clingo_solve_ns']):>10}")
    print(f"    Time.Total - Time.Solve          {_fmt(asp['clingo_nonsolve_ns']):>10}")
    print("    (startup, load, grounding, finish; Clingo 5.4 has no grounding field)")
    print(f"    process wall minus Time.Total    {_fmt(asp['process_overhead_ns']):>10}")
    print(f"  metrics after the graph, before packing: {_fmt(asp['metrics_ns'])}")
    print()
    proc = report["procedural"]
    graph = proc["graph"]
    print(
        f"Matched procedural baseline, Random({proc['seed']}), "
        f"{proc['attempts']} constructions, {proc['attempts'] - 1} rejected"
    )
    print(f"  rejections: {proc['rejections']}")
    print(
        f"  graph: {graph['nodes']} nodes, spine {graph['spine']}, "
        f"{graph['empty_rooms']} empty, {graph['chips']} chips, "
        f"{graph['keys']} keys, {graph['locks']} locks"
    )
    print(
        "  metrics:"
        f" mission {graph['mission_linearity']:.3f},"
        f" map {graph['map_linearity']:.3f},"
        f" redundancy {graph['path_redundancy']:.3f}"
    )
    print(f"  production call: {_fmt(proc['production_wall_ns']['median'])}")
    print(
        f"  staged attempt wall: {_fmt(proc['attempt_wall_ns'])} "
        f"(rejected {_fmt(proc['rejected_attempt_ns'])}, "
        f"accepted {_fmt(proc['accepted_attempt_ns'])})"
    )
    print(f"  named stages: {_fmt(proc['staged_total_ns'])}  unaccounted {_fmt(proc['unaccounted_ns'])}")
    for row in proc["stages"]:
        print(
            f"    {row['label']:<32} {_fmt(row['median_ns']):>10}  "
            f"{row['share'] * 100:5.1f}%  calls {row['calls']}"
        )
    print(f"  convert to generation graph, before packing: {_fmt(proc['convert_ns'])}")
    print(f"  metrics after the graph, before packing: {_fmt(proc['metrics_ns'])}")


if __name__ == "__main__":
    main()
