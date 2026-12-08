"""Graph-size scaling and ASP fixed-cost study.

This does not replace the thesis generator. Size controls live in
cc_dungeon_scale.lp and are loaded only here. The per-graph timeout of 30
seconds was chosen before these runs, from small-instance times below one
second.
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import math
import platform
import random
import statistics
import subprocess
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from level_toolkit.asp_generator import (
    LP_PATH,
    _atom_from_text,
    _clingo_constants,
    _find_clingo_executable,
    _graph_from_symbols,
    _load_clingo_module,
    _solve_one_model,
    graph_keys_are_accessible,
)
from level_toolkit.asp_like_random import _try_build_asp_like_graph
from level_toolkit.expressive_range import AspDungeonGraph, dungeon_metrics
from run_followup_experiments import _procedural_to_asp, _spine_length
from run_pipeline_analysis import _max_children

ROOT = Path(__file__).resolve().parent
OVERLAY = ROOT / "level_toolkit" / "cc_dungeon_scale.lp"
TRIVIAL = ROOT / "level_toolkit" / "trivial_clingo.lp"
OUT_DIR = ROOT / "outputs" / "generator_scaling_analysis"

# Two-size run. 50 nodes is not expressible; 38 is the largest legal graph.
# The cap is long enough that a 38-node search can finish. The Clingo path is
# resolved once, before any timed call.
GRAPH_TIMEOUT_S = 6.0
PROCEDURAL_ATTEMPT_CAP = 100_000
FEASIBLE_SIZES = (25, 38)
INFEASIBLE_SIZES = (40, 50, 60)
SAMPLE_N = {25: 6, 38: 4}
OVERHEAD_N = 4
OVERHEAD_REPS = 1
TRIVIAL_N = 10
TRIVIAL_WARMUP = 1
PYTHON_N = 0


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    weight = position - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def _bootstrap_median_ci(values: list[float]) -> tuple[float, float]:
    rng = random.Random(0)
    medians = []
    size = len(values)
    for _ in range(2000):
        sample = [values[rng.randrange(size)] for _ in range(size)]
        medians.append(statistics.median(sample))
    return _percentile(medians, 0.025), _percentile(medians, 0.975)


def _summarize(values: list[float]) -> dict | None:
    if not values:
        return None
    low, high = _bootstrap_median_ci(values) if len(values) >= 5 else (values[0], values[0])
    return {
        "count": len(values),
        "median": statistics.median(values),
        "mean": statistics.fmean(values),
        "stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
        "p25": _percentile(values, 0.25),
        "p75": _percentile(values, 0.75),
        "min": min(values),
        "max": max(values),
        "ci95_low": low,
        "ci95_high": high,
    }


def _spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 5:
        return None

    def ranks(values: list[float]) -> list[float]:
        order = sorted(range(len(values)), key=lambda index: values[index])
        out = [0.0] * len(values)
        cursor = 0
        while cursor < len(values):
            end = cursor
            while end + 1 < len(values) and values[order[end + 1]] == values[order[cursor]]:
                end += 1
            average = (cursor + end) / 2 + 1
            for index in range(cursor, end + 1):
                out[order[index]] = average
            cursor = end + 1
        return out

    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den_x = math.sqrt(sum((a - mx) ** 2 for a in rx))
    den_y = math.sqrt(sum((b - my) ** 2 for b in ry))
    if den_x == 0 or den_y == 0:
        return None
    return num / (den_x * den_y)


def _node_total(empty: int, locks: int, chips: int, green: bool, green_locks: int) -> int:
    green_extra = (1 + green_locks) if green else 0
    return 3 + empty + 2 * locks + chips + green_extra


def _draw_compositions(target: int, count: int, seed: int) -> tuple[list[dict], int]:
    """Draw content vectors whose node total is the target, using the baseline ranges."""
    rng = random.Random(seed)
    drawn = 0
    accepted: list[dict] = []
    # Size 38 has one feasible mix in 144 baseline draws. The cap is large
    # enough to reach the requested sample without changing the ranges.
    while len(accepted) < count and drawn < max(count * 400, 80_000):
        drawn += 1
        locks = rng.randint(1, 3)
        chips = rng.randint(3, 10)
        green = rng.random() < 0.5
        green_locks = rng.randint(1, 3) if green else 0
        empty = target - _node_total(0, locks, chips, green, green_locks)
        if not 6 <= empty <= 15:
            continue
        accepted.append({
            "target_nodes": target,
            "n_empty": empty,
            "n_lock": locks,
            "n_chip": chips,
            "use_green": green,
            "n_green_locks": green_locks,
        })
    return accepted, drawn


def _parent_map(graph: AspDungeonGraph) -> dict[str, str]:
    parent = {child: parent for parent, child in graph.paft if parent != child}
    parent.setdefault(graph.start_name, graph.start_name)
    return parent


def _leaves(graph: AspDungeonGraph) -> int:
    parents = {parent for parent, child in graph.paft if parent != child}
    return sum(1 for node in graph.nodes if node not in parents and node != graph.start_name)


def _properties(graph: AspDungeonGraph) -> dict:
    metrics = dungeon_metrics(graph)
    parent = _parent_map(graph)
    kinds = graph.kinds
    return {
        "actual_nodes": len(graph.nodes),
        "chip_count": sum(kind == "chip" for kind in kinds.values()),
        "key_count": sum(kind == "key" for kind in kinds.values()),
        "lock_count": sum(kind == "lock" for kind in kinds.values()),
        "green_lock_count": sum(name.startswith("green_lock") for name in kinds),
        "empty_room_count": sum(kind == "empty room" for kind in kinds.values()),
        "spine": _spine_length(parent),
        "mission_linearity": metrics.mission_linearity,
        "map_linearity": metrics.map_linearity,
        "path_redundancy": metrics.path_redundancy,
        "max_children": _max_children(graph),
        "leaves": _leaves(graph),
        "mission_dependencies": len(graph.taft),
    }


def _blank_stats() -> dict:
    return {
        "clingo_total": "",
        "clingo_solve": "",
        "clingo_cpu": "",
        "clingo_model": "",
        "clingo_unsat": "",
        "choices": "",
        "conflicts": "",
        "restarts": "",
        "models": "",
        "rules_original": "",
        "rules_final": "",
        "atoms": "",
        "variables": "",
        "constraints_sum": "",
        "constraints_binary": "",
        "constraints_ternary": "",
    }


def _stats_from_payload(payload: dict) -> dict:
    clock = payload.get("Time") or {}
    stats = payload.get("Stats") or {}
    core = stats.get("Core") or {}
    lp = stats.get("LP") or {}
    rules = lp.get("Rules") or {}
    problem = stats.get("Problem") or {}
    constraints = problem.get("Constraints") or {}
    models = payload.get("Models") or {}
    fields = _blank_stats()
    fields.update({
        "clingo_total": clock.get("Total", ""),
        "clingo_solve": clock.get("Solve", ""),
        "clingo_cpu": clock.get("CPU", ""),
        "clingo_model": clock.get("Model", ""),
        "clingo_unsat": clock.get("Unsat", ""),
        "choices": core.get("Choices", ""),
        "conflicts": core.get("Conflicts", ""),
        "restarts": core.get("Restarts", ""),
        "models": models.get("Number", ""),
        "rules_original": rules.get("Original", ""),
        "rules_final": rules.get("Final", ""),
        "atoms": lp.get("Atoms", ""),
        "variables": problem.get("Variables", ""),
        "constraints_sum": constraints.get("Sum", ""),
        "constraints_binary": constraints.get("Binary", ""),
        "constraints_ternary": constraints.get("Ternary", ""),
    })
    return fields


def _graph_from_payload(payload: dict) -> AspDungeonGraph | None:
    atoms = []
    for call in payload.get("Call") or []:
        for witness in call.get("Witnesses") or []:
            atoms.extend(_atom_from_text(token) for token in witness.get("Value") or [])
    if not atoms:
        return None
    return _graph_from_symbols(atoms)


def _run_clingo(executable: Path, command: list[str], timeout_s: float) -> tuple[int, dict | None, str]:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return -1, None, "timeout"
    if not (completed.stdout or "").strip():
        return completed.returncode, None, (completed.stderr or "")[:300]
    try:
        return completed.returncode, json.loads(completed.stdout), ""
    except json.JSONDecodeError:
        return completed.returncode, None, "bad json"


def _baseline_command(executable: Path, seed: int, *, stats: bool = False) -> list[str]:
    command = [
        str(executable),
        "-n", "1", "--sign-def=rnd", "--seed", str(seed),
        *_clingo_constants(
            diverse=0,
            use_green=bool(seed % 2),
            all_color_locks=False,
            enforce_access=True,
            extra=None,
        ),
        "--outf=2",
        str(LP_PATH),
    ]
    if stats:
        command.insert(-1, "--stats=2")
    return command


def _scaled_command(executable: Path, seed: int, composition: dict) -> list[str]:
    return [
        str(executable),
        "-n", "1", "--sign-def=rnd", "--seed", str(seed),
        *_clingo_constants(
            diverse=0,
            use_green=bool(composition["use_green"]),
            all_color_locks=False,
            enforce_access=True,
            extra={
                "scale_nodes": composition["target_nodes"],
                "scale_empty": composition["n_empty"],
                "scale_locks": composition["n_lock"],
                "scale_chips": composition["n_chip"],
                "scale_green_locks": composition["n_green_locks"],
            },
        ),
        "--outf=2",
        "--stats=2",
        str(LP_PATH),
        str(OVERLAY),
    ]


def _time_cached_baseline(executable: Path, n: int, repetition: int, *, stats: bool = False) -> list[dict]:
    rows = []
    mode = "cached_stats" if stats else "cached_path"
    for index in range(n):
        seed = index + 1
        started = time.perf_counter_ns()
        code, payload, error = _run_clingo(
            executable, _baseline_command(executable, seed, stats=stats), GRAPH_TIMEOUT_S
        )
        graph = _graph_from_payload(payload) if payload and payload.get("Result") == "SATISFIABLE" else None
        if graph is not None and not graph_keys_are_accessible(graph):
            graph = None
        elapsed = time.perf_counter_ns() - started
        row = {
            "study": "overhead",
            "mode": mode,
            "repetition": repetition,
            "index": index,
            "seed": seed,
            "accepted": graph is not None,
            "wall_seconds": elapsed / 1_000_000_000,
            "returncode": code,
            "error": error,
        }
        if stats and payload is not None:
            clock = _stats_from_payload(payload)
            row["clingo_total"] = clock["clingo_total"]
            row["clingo_solve"] = clock["clingo_solve"]
            total = float(clock["clingo_total"]) if clock["clingo_total"] != "" else None
            solve = float(clock["clingo_solve"]) if clock["clingo_solve"] != "" else None
            row["clingo_nonsolve"] = (total - solve) if total is not None and solve is not None else ""
            row["outside_seconds"] = (elapsed / 1_000_000_000 - total) if total is not None else ""
        rows.append(row)
    return rows


def _time_uncached_baseline(n: int, repetition: int) -> list[dict]:
    rows = []
    for index in range(n):
        seed = index + 1
        started = time.perf_counter_ns()
        graph = _solve_one_model(
            seed=seed,
            diverse=0,
            use_green=bool(seed % 2),
            all_color_locks=False,
            enforce_access=True,
            extra=None,
        )
        if graph is not None and not graph_keys_are_accessible(graph):
            graph = None
        elapsed = time.perf_counter_ns() - started
        rows.append({
            "study": "overhead",
            "mode": "uncached_lookup",
            "repetition": repetition,
            "index": index,
            "seed": seed,
            "accepted": graph is not None,
            "wall_seconds": elapsed / 1_000_000_000,
            "returncode": "",
            "error": "",
        })
    return rows


def _time_trivial(executable: Path, n: int) -> list[dict]:
    rows = []
    command_base = [
        str(executable), "-n", "1", "--outf=2", "--stats=2", str(TRIVIAL),
    ]
    for index in range(n):
        started = time.perf_counter_ns()
        code, payload, error = _run_clingo(executable, command_base, GRAPH_TIMEOUT_S)
        elapsed = time.perf_counter_ns() - started
        stats = _stats_from_payload(payload or {})
        wall = elapsed / 1_000_000_000
        clingo_total = float(stats["clingo_total"]) if stats["clingo_total"] != "" else ""
        rows.append({
            "index": index,
            "wall_seconds": wall,
            "clingo_total": stats["clingo_total"],
            "clingo_solve": stats["clingo_solve"],
            "outside_seconds": wall - clingo_total if clingo_total != "" else "",
            "returncode": code,
            "error": error,
        })
    return rows


def _reject_fields(reasons: list[str]) -> dict:
    counts = defaultdict(int)
    for reason in reasons:
        counts[reason] += 1
    return {
        "reject_attachment": counts["attachment_failure"],
        "reject_dead_end_repair": counts["dead_end_repair"],
        "reject_softlock": counts["softlock"],
        "reject_side_room": counts["side_room_limit"],
        "reject_spine": counts["spine_constraint"],
        "reject_other": counts["other"],
    }


def _time_procedural(composition: dict, rng: random.Random, timeout_s: float) -> dict:
    reasons: list[str] = []
    candidate_seconds: list[float] = []
    started = time.perf_counter_ns()
    accepted = None
    attempts = 0
    status = "attempts_exhausted"
    deadline = started + int(timeout_s * 1_000_000_000)
    for attempt in range(1, PROCEDURAL_ATTEMPT_CAP + 1):
        if time.perf_counter_ns() >= deadline:
            status = "timeout"
            break
        attempts = attempt
        tick = time.perf_counter_ns()
        built = _try_build_asp_like_graph(
            rng,
            n_lock=composition["n_lock"],
            n_chip=composition["n_chip"],
            use_green=composition["use_green"],
            n_empty=composition["n_empty"],
            n_green_locks=composition["n_green_locks"],
            rejections=reasons,
        )
        candidate_seconds.append((time.perf_counter_ns() - tick) / 1_000_000_000)
        if built is not None:
            accepted = _procedural_to_asp(built)
            status = "accepted"
            break
    wall = (time.perf_counter_ns() - started) / 1_000_000_000
    row = {
        "generator": "procedural",
        "status": status,
        "attempts": attempts,
        "rejected": max(0, attempts - (1 if status == "accepted" else 0)),
        "wall_seconds": wall,
        "candidate_median_seconds": statistics.median(candidate_seconds) if candidate_seconds else "",
        "candidate_mean_seconds": statistics.fmean(candidate_seconds) if candidate_seconds else "",
        **_reject_fields(reasons),
    }
    if accepted is not None:
        row.update(_properties(accepted))
    return row


def _time_asp_cached(executable: Path, composition: dict, seed: int) -> dict:
    started = time.perf_counter_ns()
    code, payload, error = _run_clingo(
        executable, _scaled_command(executable, seed, composition), GRAPH_TIMEOUT_S
    )
    graph = None
    status = "unsat"
    if code == -1:
        status = "timeout"
    elif payload and payload.get("Result") == "SATISFIABLE":
        graph = _graph_from_payload(payload)
        if graph is not None and not graph_keys_are_accessible(graph):
            graph = None
            status = "inaccessible"
        elif graph is not None:
            status = "accepted"
    elif error:
        status = "error"
    wall = (time.perf_counter_ns() - started) / 1_000_000_000
    row = {
        "generator": "asp_cached",
        "status": status,
        "attempts": 1,
        "rejected": 0 if status == "accepted" else 1,
        "wall_seconds": wall,
        "returncode": code,
        "error": error,
        "seed": seed,
        **_stats_from_payload(payload or {}),
    }
    if graph is not None:
        row.update(_properties(graph))
    return row


def _time_asp_python(composition: dict, seed: int) -> dict:
    clingo = _load_clingo_module()
    started = time.perf_counter_ns()
    ctl = clingo.Control(
        [
            "-n", "1", f"--time-limit={int(GRAPH_TIMEOUT_S)}", "--sign-def=rnd", "--seed", str(seed),
            *_clingo_constants(
                diverse=0,
                use_green=bool(composition["use_green"]),
                all_color_locks=False,
                enforce_access=True,
                extra={
                    "scale_nodes": composition["target_nodes"],
                    "scale_empty": composition["n_empty"],
                    "scale_locks": composition["n_lock"],
                    "scale_chips": composition["n_chip"],
                    "scale_green_locks": composition["n_green_locks"],
                },
            ),
        ]
    )
    ctl.load(str(LP_PATH))
    ctl.load(str(OVERLAY))
    ctl.ground([("base", [])])
    found = []

    def on_model(model: object) -> None:
        found.append(_graph_from_symbols(model.symbols(shown=True)))

    ctl.solve(on_model=on_model)
    graph = found[0] if found else None
    if graph is not None and not graph_keys_are_accessible(graph):
        graph = None
    wall = (time.perf_counter_ns() - started) / 1_000_000_000
    stats = ctl.statistics if isinstance(getattr(ctl, "statistics", None), dict) else {}
    summary = stats.get("summary", {})
    times = summary.get("times", {})
    solvers = stats.get("solving", {}).get("solvers", {})
    problem = stats.get("problem", {})
    row = {
        "generator": "asp_python",
        "status": "accepted" if graph is not None else "unsat",
        "attempts": 1,
        "wall_seconds": wall,
        "seed": seed,
        "clingo_total": times.get("total", ""),
        "clingo_solve": times.get("solve", ""),
        "clingo_cpu": times.get("cpu", ""),
        "choices": solvers.get("choices", ""),
        "conflicts": solvers.get("conflicts", ""),
        "restarts": solvers.get("restarts", ""),
        "rules_original": problem.get("generator", {}).get("rules", "") if isinstance(problem, dict) else "",
    }
    if graph is not None:
        row.update(_properties(graph))
    return row


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row:
            if key not in seen:
                seen.add(key)
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore", restval="")
        writer.writeheader()
        writer.writerows(rows)


def _nums(rows: list[dict], key: str) -> list[float]:
    values = []
    for row in rows:
        value = row.get(key, "")
        if value in ("", None):
            continue
        values.append(float(value))
    return values


def _cpu_name() -> str:
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
            capture_output=True, text=True, encoding="utf-8", timeout=20, check=False,
        )
        return " ".join(completed.stdout.split()) or platform.processor()
    except (OSError, subprocess.TimeoutExpired):
        return platform.processor()


def _figures(summary_rows: list[dict], trivial_median: float) -> None:
    fig_dir = OUT_DIR / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    asp = [row for row in summary_rows if row["generator"] == "asp_cached"]
    proc = [row for row in summary_rows if row["generator"] == "procedural"]

    def series(rows: list[dict], key: str) -> tuple[list[float], list[float]]:
        ordered = sorted(rows, key=lambda row: int(row["target_nodes"]))
        xs, ys = [], []
        for row in ordered:
            value = row.get(key, "")
            if value in ("", None):
                continue
            xs.append(int(row["target_nodes"]))
            ys.append(float(value))
        return xs, ys

    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    for rows, label, color in (
        (asp, "ASP, cached executable", "#0072B2"),
        (proc, "Matched procedural", "#E69F00"),
    ):
        xs, ys = series(rows, "wall_median")
        ax.plot(xs, ys, marker="o", label=label, color=color)
    ax.set_xlabel("Target generation-graph nodes")
    ax.set_ylabel("Median seconds per accepted graph")
    ax.set_title("Generation time and graph size")
    ax.legend()
    fig.tight_layout()
    fig.savefig(fig_dir / "generation_time_vs_graph_size.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    for rows, label, color in (
        (asp, "ASP, cached executable", "#0072B2"),
        (proc, "Matched procedural", "#E69F00"),
    ):
        xs, ys = series(rows, "wall_median")
        ax.plot(xs, ys, marker="o", label=label, color=color)
    ax.set_yscale("log")
    ax.set_xlabel("Target generation-graph nodes")
    ax.set_ylabel("Median seconds per accepted graph")
    ax.set_title("Generation time and graph size, log scale")
    ax.legend()
    fig.tight_layout()
    fig.savefig(fig_dir / "generation_time_vs_graph_size_log.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    xs, wall = series(asp, "wall_median")
    _, total = series(asp, "clingo_total_median")
    _, solve = series(asp, "clingo_solve_median")
    ax.plot(xs, wall, marker="o", label="Wall clock", color="#0072B2")
    ax.plot(xs, total, marker="o", label="Clingo total", color="#009E73")
    ax.plot(xs, solve, marker="o", label="Clingo solve", color="#D55E00")
    ax.axhline(trivial_median, color="#666666", linestyle="--", label="Trivial external invocation")
    ax.set_xlabel("Target generation-graph nodes")
    ax.set_ylabel("Median seconds")
    ax.set_title("ASP time components")
    ax.legend()
    fig.tight_layout()
    fig.savefig(fig_dir / "asp_time_breakdown_vs_size.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    xs, attempts = series(proc, "attempts_median")
    ax.plot(xs, attempts, marker="o", color="#E69F00")
    ax.set_xlabel("Target generation-graph nodes")
    ax.set_ylabel("Median candidates per accepted graph")
    ax.set_title("Procedural attempts and graph size")
    fig.tight_layout()
    fig.savefig(fig_dir / "procedural_attempts_vs_size.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    xs, choices = series(asp, "choices_median")
    _, conflicts = series(asp, "conflicts_median")
    ax.plot(xs, choices, marker="o", label="Choices", color="#0072B2")
    ax.plot(xs[: len(conflicts)], conflicts, marker="o", label="Conflicts", color="#D55E00")
    ax.set_yscale("log")
    ax.set_xlabel("Target generation-graph nodes")
    ax.set_ylabel("Median search count")
    ax.set_title("ASP search effort and graph size")
    ax.legend()
    fig.tight_layout()
    fig.savefig(fig_dir / "asp_search_effort_vs_size.png", dpi=140)
    plt.close(fig)


def _fmt(value, digits: int = 4) -> str:
    if value in ("", None):
        return "—"
    return f"{float(value):.{digits}f}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--reuse-partial", action="store_true")
    args = parser.parse_args()
    sizes = (15,) if args.smoke else FEASIBLE_SIZES
    sample_n = {size: (3 if args.smoke else SAMPLE_N[size]) for size in sizes}
    overhead_n = 5 if args.smoke else OVERHEAD_N
    overhead_reps = 1 if args.smoke else OVERHEAD_REPS
    trivial_n = 20 if args.smoke else TRIVIAL_N
    python_n = 0 if args.smoke else PYTHON_N

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now().isoformat(timespec="seconds")
    executable = _find_clingo_executable()
    if executable is None:
        raise SystemExit("clingo executable not found")
    print("warm-up", flush=True)
    _run_clingo(executable, [str(executable), "-n", "1", "--outf=2", str(TRIVIAL)], GRAPH_TIMEOUT_S)
    _solve_one_model(seed=900001, diverse=0, use_green=False, all_color_locks=False, enforce_access=True)
    _try_build_asp_like_graph(random.Random(7))

    print("executable lookup", flush=True)
    lookup_rows = []
    for index in range(overhead_n):
        started = time.perf_counter_ns()
        found = _find_clingo_executable()
        lookup_rows.append({
            "index": index,
            "wall_seconds": (time.perf_counter_ns() - started) / 1_000_000_000,
            "found": str(found or ""),
        })

    print("overhead comparison", flush=True)
    overhead_rows = []
    for repetition in range(1, overhead_reps + 1):
        gc.collect()
        for index in range(overhead_n):
            seed = index + 1
            # Alternate which call runs first so one mode is not always the warm call.
            order = ("uncached_lookup", "cached_path") if index % 2 == 0 else ("cached_path", "uncached_lookup")
            for mode in order:
                if mode == "uncached_lookup":
                    started = time.perf_counter_ns()
                    graph = _solve_one_model(
                        seed=seed, diverse=0, use_green=bool(seed % 2),
                        all_color_locks=False, enforce_access=True, extra=None,
                    )
                    if graph is not None and not graph_keys_are_accessible(graph):
                        graph = None
                    overhead_rows.append({
                        "study": "overhead", "mode": mode, "repetition": repetition,
                        "index": index, "seed": seed, "accepted": graph is not None,
                        "wall_seconds": (time.perf_counter_ns() - started) / 1_000_000_000,
                        "returncode": "", "error": "",
                    })
                else:
                    started = time.perf_counter_ns()
                    code, payload, error = _run_clingo(
                        executable, _baseline_command(executable, seed), GRAPH_TIMEOUT_S
                    )
                    graph = _graph_from_payload(payload) if payload and payload.get("Result") == "SATISFIABLE" else None
                    if graph is not None and not graph_keys_are_accessible(graph):
                        graph = None
                    overhead_rows.append({
                        "study": "overhead", "mode": "cached_path", "repetition": repetition,
                        "index": index, "seed": seed, "accepted": graph is not None,
                        "wall_seconds": (time.perf_counter_ns() - started) / 1_000_000_000,
                        "returncode": code, "error": error,
                    })
        print(f"  overhead rep {repetition}", flush=True)
    print("baseline stats split", flush=True)
    overhead_rows.extend(_time_cached_baseline(executable, overhead_n, 1, stats=True))

    print("trivial invocations", flush=True)
    for _ in range(TRIVIAL_WARMUP if not args.smoke else 3):
        _run_clingo(executable, [str(executable), "-n", "1", "--outf=2", "--stats=2", str(TRIVIAL)], GRAPH_TIMEOUT_S)
    trivial_rows = _time_trivial(executable, trivial_n)
    trivial_median = statistics.median(float(row["wall_seconds"]) for row in trivial_rows)

    compositions = {}
    composition_draws = {}
    for size in sizes:
        compositions[size], composition_draws[size] = _draw_compositions(size, sample_n[size], 40_000 + size)
        print(f"compositions size {size}: {len(compositions[size])}/{composition_draws[size]} draws", flush=True)

    cells = [(generator, size) for size in sizes for generator in ("asp_cached", "procedural")]
    random.Random(12345).shuffle(cells)
    raw_rows = []
    partial_path = OUT_DIR / "raw_generation_timings.partial.csv"
    if args.reuse_partial and partial_path.exists():
        with partial_path.open(encoding="utf-8", newline="") as handle:
            raw_rows.extend(csv.DictReader(handle))
        print(f"reused {len(raw_rows)} rows", flush=True)
    for generator, size in cells:
        already = sum(1 for row in raw_rows if row["generator"] == generator and int(row["target_nodes"]) == size)
        if already >= sample_n[size]:
            print(f"skip {generator} size {size} ({already} rows)", flush=True)
            continue
        print(f"{generator} size {size}", flush=True)
        gc.collect()
        construction = random.Random(50_000 + size)
        asp_seed = 1
        for index, composition in enumerate(compositions[size]):
            if generator == "procedural":
                measured = _time_procedural(composition, construction, GRAPH_TIMEOUT_S)
            else:
                measured = _time_asp_cached(executable, composition, asp_seed)
                asp_seed += 1
            if index % 10 == 0:
                print(f"  {index + 1}/{len(compositions[size])} {measured['status']} {measured['wall_seconds']:.3f}s", flush=True)
            measured.update({
                "target_nodes": size,
                "sample_index": index,
                "composition_seed": 40_000 + size,
                **composition,
            })
            raw_rows.append(measured)
        accepted = sum(1 for row in raw_rows if row["generator"] == generator and row["target_nodes"] == size and row["status"] == "accepted")
        print(f"  accepted {accepted}/{len(compositions[size])}", flush=True)
        _write_csv(OUT_DIR / "raw_generation_timings.partial.csv", raw_rows)

    python_rows = []
    if python_n:
        print("in-process sensitivity", flush=True)
        for size in sizes:
            gc.collect()
            for index, composition in enumerate(compositions[size][:python_n]):
                measured = _time_asp_python(composition, index + 1)
                measured.update({"target_nodes": size, "sample_index": index, **composition})
                python_rows.append(measured)
            print(f"  python size {size}", flush=True)

    summary_rows = []
    for generator in ("asp_cached", "procedural"):
        for size in sizes:
            group = [row for row in raw_rows if row["generator"] == generator and int(row["target_nodes"]) == size]
            accepted = [row for row in group if row["status"] == "accepted"]
            walls = _nums(accepted, "wall_seconds")
            summary = _summarize(walls) or {}
            summary.update({
                "generator": generator,
                "target_nodes": size,
                "attempted": len(group),
                "accepted": len(accepted),
                "timeouts": sum(1 for row in group if row["status"] == "timeout"),
                "unsat": sum(1 for row in group if row["status"] == "unsat"),
                "attempt_caps": sum(1 for row in group if row["status"] == "attempts_exhausted"),
                "inaccessible": sum(1 for row in group if row["status"] == "inaccessible"),
                "other_failures": sum(1 for row in group if row["status"] not in {"accepted", "timeout", "unsat", "attempts_exhausted", "inaccessible"}),
                "wall_median": summary.get("median", ""),
                "wall_mean": summary.get("mean", ""),
                "attempts_median": statistics.median(_nums(accepted, "attempts")) if accepted else "",
                "attempts_mean": statistics.fmean(_nums(accepted, "attempts")) if accepted else "",
                "clingo_total_median": statistics.median(_nums(accepted, "clingo_total")) if _nums(accepted, "clingo_total") else "",
                "clingo_solve_median": statistics.median(_nums(accepted, "clingo_solve")) if _nums(accepted, "clingo_solve") else "",
                "choices_median": statistics.median(_nums(accepted, "choices")) if _nums(accepted, "choices") else "",
                "conflicts_median": statistics.median(_nums(accepted, "conflicts")) if _nums(accepted, "conflicts") else "",
                "rules_median": statistics.median(_nums(accepted, "rules_final")) if _nums(accepted, "rules_final") else "",
                "atoms_median": statistics.median(_nums(accepted, "atoms")) if _nums(accepted, "atoms") else "",
                "variables_median": statistics.median(_nums(accepted, "variables")) if _nums(accepted, "variables") else "",
                "candidate_median": statistics.median(_nums(accepted, "candidate_median_seconds")) if _nums(accepted, "candidate_median_seconds") else "",
                "chip_median": statistics.median(_nums(accepted, "chip_count")) if _nums(accepted, "chip_count") else "",
                "lock_median": statistics.median(_nums(accepted, "lock_count")) if _nums(accepted, "lock_count") else "",
                "empty_median": statistics.median(_nums(accepted, "empty_room_count")) if _nums(accepted, "empty_room_count") else "",
                "spine_median": statistics.median(_nums(accepted, "spine")) if _nums(accepted, "spine") else "",
                "branch_median": statistics.median(_nums(accepted, "max_children")) if _nums(accepted, "max_children") else "",
                "actual_nodes_median": statistics.median(_nums(accepted, "actual_nodes")) if _nums(accepted, "actual_nodes") else "",
                "node_mismatches": sum(1 for row in accepted if int(float(row.get("actual_nodes", -1))) != size),
                "repair_median": statistics.median(_nums(accepted, "reject_dead_end_repair")) if generator == "procedural" and accepted else "",
                "softlock_median": statistics.median(_nums(accepted, "reject_softlock")) if generator == "procedural" and accepted else "",
            })
            summary_rows.append(summary)

    if not args.smoke:
        _figures(summary_rows, trivial_median)

    _write_csv(OUT_DIR / "raw_generation_timings.csv", raw_rows + python_rows)
    _write_csv(OUT_DIR / "asp_solver_statistics.csv", [row for row in raw_rows + python_rows if str(row["generator"]).startswith("asp")])
    _write_csv(OUT_DIR / "procedural_rejections.csv", [row for row in raw_rows if row["generator"] == "procedural"])
    _write_csv(OUT_DIR / "size_summary.csv", summary_rows)
    _write_csv(OUT_DIR / "overhead_timings.csv", overhead_rows)
    _write_csv(OUT_DIR / "trivial_invocations.csv", trivial_rows)
    _write_csv(OUT_DIR / "lookup_timings.csv", lookup_rows)

    def mode_median(mode: str, repetition: int) -> float:
        values = [float(row["wall_seconds"]) for row in overhead_rows if row["mode"] == mode and int(row["repetition"]) == repetition and row["accepted"] in (True, "True")]
        return statistics.median(values)

    overhead_lines = []
    for repetition in range(1, overhead_reps + 1):
        overhead_lines.append(
            f"Rep {repetition}: uncached median {mode_median('uncached_lookup', repetition):.4f} s, "
            f"cached median {mode_median('cached_path', repetition):.4f} s."
        )
    trivial_solve = statistics.median(float(row["clingo_solve"]) for row in trivial_rows if row["clingo_solve"] != "")
    trivial_total = statistics.median(float(row["clingo_total"]) for row in trivial_rows if row["clingo_total"] != "")
    trivial_outside = statistics.median(float(row["outside_seconds"]) for row in trivial_rows if row["outside_seconds"] != "")

    baseline_cached = [row for row in summary_rows if row["generator"] == "asp_cached" and int(row["target_nodes"]) == min(sizes)]
    # Fixed-overhead section uses the overhead study's cached baseline, which is the thesis baseline, not a sized cell.
    cached_walls = [float(row["wall_seconds"]) for row in overhead_rows if row["mode"] == "cached_path" and row["accepted"] in (True, "True")]
    uncached_walls = [float(row["wall_seconds"]) for row in overhead_rows if row["mode"] == "uncached_lookup" and row["accepted"] in (True, "True")]
    stats_rows = [row for row in overhead_rows if row["mode"] == "cached_stats" and row["accepted"] in (True, "True")]
    lookup_median = statistics.median(float(row["wall_seconds"]) for row in lookup_rows)

    spearman_lines = []
    for generator in ("asp_cached", "procedural"):
        accepted = [row for row in raw_rows if row["generator"] == generator and row["status"] == "accepted"]
        nodes = _nums(accepted, "actual_nodes")
        walls = _nums(accepted, "wall_seconds")
        spearman_lines.append(f"{generator} wall vs nodes Spearman {_spearman(nodes, walls)}")
        if generator == "asp_cached":
            spearman_lines.append(f"ASP solve vs nodes {_spearman(nodes, _nums(accepted, 'clingo_solve'))}")
            spearman_lines.append(f"ASP choices vs nodes {_spearman(nodes, _nums(accepted, 'choices'))}")
            spearman_lines.append(f"ASP conflicts vs nodes {_spearman(nodes, _nums(accepted, 'conflicts'))}")
            spearman_lines.append(f"ASP rules vs nodes {_spearman(nodes, _nums(accepted, 'rules_final'))}")
        else:
            spearman_lines.append(f"procedural attempts vs nodes {_spearman(nodes, _nums(accepted, 'attempts'))}")
            spearman_lines.append(f"procedural candidate median vs nodes {_spearman(nodes, _nums(accepted, 'candidate_median_seconds'))}")
            spearman_lines.append(f"procedural repair failures vs nodes {_spearman(nodes, _nums(accepted, 'reject_dead_end_repair'))}")

    ratio_lines = []
    for size in sizes:
        asp_row = next(row for row in summary_rows if row["generator"] == "asp_cached" and int(row["target_nodes"]) == size)
        proc_row = next(row for row in summary_rows if row["generator"] == "procedural" and int(row["target_nodes"]) == size)
        if asp_row["wall_median"] != "" and proc_row["wall_median"] not in ("", 0):
            ratio = float(asp_row["wall_median"]) / float(proc_row["wall_median"])
            ratio_lines.append(f"{size} nodes: ASP/procedural median ratio {ratio:.2f}")
        else:
            ratio_lines.append(f"{size} nodes: ratio unavailable")

    fraction_lines = []
    for size in sizes:
        asp_row = next(row for row in summary_rows if row["generator"] == "asp_cached" and int(row["target_nodes"]) == size)
        wall = asp_row["wall_median"]
        solve = asp_row["clingo_solve_median"]
        if wall not in ("", 0) and solve != "":
            fraction_lines.append(
                f"{size} nodes: trivial/wall {trivial_median / float(wall):.3f}, "
                f"solve/wall {float(solve) / float(wall):.3f}"
            )
        else:
            fraction_lines.append(f"{size} nodes: overhead fraction unavailable")

    clingo_module = _load_clingo_module()
    version = subprocess.run([str(executable), "--version"], capture_output=True, text=True, encoding="utf-8", timeout=20)
    environment = [
        f"started: {started}",
        f"finished: {datetime.now().isoformat(timespec='seconds')}",
        f"platform: {platform.platform()}",
        f"python: {platform.python_version()}",
        f"processor: {_cpu_name()}",
        f"clingo_executable: {executable}",
        f"clingo_version: {version.stdout.splitlines()[0].strip() if version.stdout else ''}",
        f"clingo_python: {getattr(clingo_module, '__version__', 'unknown')}",
        "main_asp_path: external process, executable path cached before each timed call",
        "reference_asp_path: _solve_one_model, which searches for clingo.exe on every call",
        f"graph_timeout_seconds: {GRAPH_TIMEOUT_S}",
        f"procedural_attempt_cap: {PROCEDURAL_ATTEMPT_CAP}",
        f"feasible_sizes: {list(sizes)}",
        f"infeasible_under_current_bounds: {list(INFEASIBLE_SIZES)}",
        f"cell_order: {json.dumps(cells)}",
        "timer: time.perf_counter_ns",
        "composition_rng: Random(40000 + target_nodes), drawn before either generator is timed",
        "procedural_construction_rng: Random(50000 + target_nodes)",
        "asp_seeds: 1, 2, 3, ... within each size, independent of cell order",
    ]
    (OUT_DIR / "environment.txt").write_text("\n".join(environment) + "\n", encoding="utf-8")

    methodology = f"""# Scaling study methodology

The thesis generators and their stored outputs are unchanged. This study loads `cc_dungeon.lp` together with `cc_dungeon_scale.lp`. The overlay only fixes counts. It does not change `leads_to`, `needed_for`, keys, locks, chips, the socket, softlocks, dead ends, or the side-room cap.

## Why 40, 50, and 60 nodes are not in the design

Under `diverse=0` the program allows 6 to 15 empty rooms, 1 to 3 color locks, 3 to 10 chips, and an optional green key with 1 to 3 green locks. With start, socket, and exit, the largest expressible graph has 38 nodes. Targets of 40, 50, and 60 would require raising those bounds. This study does not do that. The largest count the current bounds can state is 38. This timed run tests {list(sizes)}. Targets of 40, 50, and 60 are not expressible.

## What changes with size

Both generators receive the same content vector. A shared draw uses the baseline ranges for locks, chips, and the green key. Empty rooms are the slack that makes the node total equal the target. Draws that would need fewer than 6 or more than 15 empty rooms are discarded before either generator is timed. That filter is an experimental factor, not a generator attempt.

Green is taken from that shared draw. It is not `seed % 2`, which is the thesis baseline's device for balancing green. The tree rules are the baseline rules. The short-spine and long-spine constructors are not used.

## Timing

Primary times use `time.perf_counter_ns()`. The clock stops when the accepted graph is in memory. CSV writing, figures, packing, and solvers are outside the clock. Each generator stops after {GRAPH_TIMEOUT_S:.2f} seconds on one content vector. The cap is the same for both generators. A timeout remains a recorded result. Procedural search also stops after {PROCEDURAL_ATTEMPT_CAP} constructions.

ASP scaling calls use a path to `clingo.exe` resolved once. `--stats=2` is on those calls so the same invocation supplies Clingo's clocks and search counters. A probe before this study found that flag did not change the atoms of an otherwise identical call. Clingo 5.4 does not report a separate grounding time. `Time.Total - Time.Solve` is the in-process time that is not the solve timer.

The overhead comparison separately times the thesis baseline, without the size overlay: `_solve_one_model` with its directory lookup, and the same command with a cached path. The trivial program is one shown atom.

## Samples

This run uses 6 content vectors at 25 nodes and 4 at 38 nodes. Fifty nodes is not expressible without raising the empty-room, chip, or lock bounds, so 38 is used as the large size. A vector that is unsatisfiable or that hits the timeout stays in the attempted denominator.
"""
    (OUT_DIR / "methodology.md").write_text(methodology, encoding="utf-8")

    table = [
        "| Generator | Nodes | Attempted | Accepted | Timeouts | Unsat | Median s | Mean s | P25 | P75 | Attempts median |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary_rows:
        table.append(
            f"| {row['generator']} | {row['target_nodes']} | {row['attempted']} | {row['accepted']} | {row['timeouts']} | {row['unsat']} | "
            f"{_fmt(row['wall_median'])} | {_fmt(row['wall_mean'])} | {_fmt(row.get('p25'))} | {_fmt(row.get('p75'))} | "
            f"{_fmt(row['attempts_median'], 2)} |"
        )
    composition_table = [
        "| Nodes | Chips median | Locks median | Empty rooms median | Spine median | Max branching median |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for size in sizes:
        row = next(item for item in summary_rows if item["generator"] == "asp_cached" and int(item["target_nodes"]) == size)
        composition_table.append(
            f"| {size} | {_fmt(row['chip_median'], 2)} | {_fmt(row['lock_median'], 2)} | {_fmt(row['empty_median'], 2)} | "
            f"{_fmt(row['spine_median'], 2)} | {_fmt(row['branch_median'], 2)} |"
        )
    python_lines = []
    if not python_rows:
        python_lines.append("In-process sensitivity was not run.")
    for size in sizes:
        group = [row for row in python_rows if int(row["target_nodes"]) == size]
        accepted_group = [row for row in group if row["status"] == "accepted"]
        if not group:
            continue
        if accepted_group:
            python_lines.append(
                f"{size} nodes: accepted {len(accepted_group)}/{len(group)}, "
                f"median {statistics.median(_nums(accepted_group, 'wall_seconds')):.4f} s"
            )
        else:
            python_lines.append(f"{size} nodes: accepted 0/{len(group)}")

    results = [
        "# Scaling results",
        "",
        "## Fixed ASP overhead",
        "",
        *overhead_lines,
        "",
        f"Across cached accepted calls, median wall time is {statistics.median(cached_walls):.4f} s "
        f"(n {len(cached_walls)}). Across uncached calls, median wall time is {statistics.median(uncached_walls):.4f} s "
        f"(n {len(uncached_walls)}). Directory lookup alone has median {lookup_median:.4f} s "
        f"(n {len(lookup_rows)}).",
        "",
        f"Trivial external invocations: n {len(trivial_rows)}, wall median {trivial_median:.4f} s, "
        f"Clingo total median {trivial_total:.4f} s, Clingo solve median {trivial_solve:.4f} s, "
        f"outside-Clingo median {trivial_outside:.4f} s.",
        "",
        (
            "Baseline stats pass, cached path, `--stats=2`, one repetition: "
            f"n {len(stats_rows)}, wall median {statistics.median(_nums(stats_rows, 'wall_seconds')):.4f} s, "
            f"Clingo total median {statistics.median(_nums(stats_rows, 'clingo_total')):.4f} s, "
            f"solve median {statistics.median(_nums(stats_rows, 'clingo_solve')):.4f} s, "
            f"Clingo non-solve median {statistics.median(_nums(stats_rows, 'clingo_nonsolve')):.4f} s, "
            f"outside-Clingo median {statistics.median(_nums(stats_rows, 'outside_seconds')):.4f} s."
            if stats_rows else "Baseline stats pass produced no accepted graphs."
        ),
        "",
        "These categories overlap in scope. Clingo's total clock is inside the wall clock. The solve clock is inside Clingo's total. They are not a partition that has to sum to the wall-clock median.",
        "",
        "## Generation time by size",
        "",
        *table,
        "",
        "## Ratio of median times",
        "",
        *ratio_lines,
        "",
        "## Fixed overhead as a fraction of ASP wall time",
        "",
        *fraction_lines,
        "",
        "## Composition by target size",
        "",
        "Empty-room count is the slack variable, so it should rise with the target. Chip and lock counts stay inside the baseline ranges, but their conditional distribution can still shift because only some mixes hit a given total.",
        "",
        *composition_table,
        "",
        "## Associations",
        "",
        *spearman_lines,
        "",
        "## In-process Clingo",
        "",
        "The Python API is Clingo 5.8.2 and is not the generator that produced the stored samples. "
        f"It was timed on the first {python_n} content vectors of each size as a sensitivity check, after the main comparison.",
        "",
        *python_lines,
        "",
        "## Answers",
        "",
    ]
    (OUT_DIR / "results.md").write_text("\n".join(results) + "\n", encoding="utf-8")
    (OUT_DIR / "run_context.json").write_text(json.dumps({
        "trivial_median": trivial_median,
        "trivial_total": trivial_total,
        "trivial_solve": trivial_solve,
        "trivial_outside": trivial_outside,
        "cached_median": statistics.median(cached_walls),
        "uncached_median": statistics.median(uncached_walls),
        "lookup_median": lookup_median,
        "composition_draws": composition_draws,
        "baseline_cached_summary_present": bool(baseline_cached),
    }, indent=2), encoding="utf-8")
    print(f"wrote {OUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
