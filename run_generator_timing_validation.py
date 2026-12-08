"""Wall-clock audit of accepted-graph latency for the two generators.

The generators, seeds, and acceptance rules are the ones used for the
controllability sample. This script only adds timers, a rejection log, and a
separate Clingo Python-API benchmark. It does not replace the project's
external-Clingo generator.
"""

from __future__ import annotations

import csv
import gc
import hashlib
import json
import math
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
    _load_clingo_module,
    _solve_one_model,
    graph_keys_are_accessible,
)
from level_toolkit.asp_like_random import _try_build_asp_like_graph
from level_toolkit.expressive_range import AspDungeonGraph
from run_followup_experiments import CONDITIONS, _annotate_hit, _procedural_to_asp, _row_from_graph
from run_pipeline_analysis import COMPARE_KEYS, _max_children, _same

ROOT = Path(__file__).resolve().parent
CONTROL_DIR = ROOT / "outputs" / "followup_experiments"
OUT_DIR = ROOT / "outputs" / "generator_timing_validation"
REPETITIONS = 3
N = 200
SEED = 1
WARMUP_ACCEPTS = 5
BOOTSTRAP_DRAWS = 2000

PREVIOUS_MEDIANS = {
    ("asp_external", "baseline"): 0.057,
    ("asp_external", "short_spine"): 0.061,
    ("asp_external", "long_spine"): 0.076,
    ("asp_external", "optional_rooms"): 0.061,
    ("procedural", "baseline"): 0.018,
    ("procedural", "short_spine"): 0.001,
    ("procedural", "long_spine"): 0.001,
    ("procedural", "optional_rooms"): 0.014,
}
PREVIOUS_ATTEMPT_MEDIANS = {
    "baseline": 47,
    "short_spine": 4,
    "long_spine": 3,
    "optional_rooms": 32.5,
}


def _chips(graph: AspDungeonGraph) -> int:
    return sum(kind == "chip" for kind in graph.kinds.values())


def _signature(graph: AspDungeonGraph) -> str:
    payload = {
        "nodes": list(graph.nodes),
        "kinds": dict(sorted(graph.kinds.items())),
        "leads_to": [list(edge) for edge in graph.paft],
        "needed_for": [list(edge) for edge in graph.taft],
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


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


def _bootstrap_median_ci(values: list[float], draws: int = BOOTSTRAP_DRAWS) -> tuple[float, float]:
    rng = random.Random(0)
    medians = []
    size = len(values)
    for _ in range(draws):
        sample = [values[rng.randrange(size)] for _ in range(size)]
        medians.append(statistics.median(sample))
    return _percentile(medians, 0.025), _percentile(medians, 0.975)


def _summarize(rows: list[dict]) -> dict:
    times = [float(row["wall_seconds"]) for row in rows]
    attempts = [int(row["attempts"]) for row in rows]
    low, high = _bootstrap_median_ci(times)
    return {
        "accepted": len(rows),
        "attempts_total": sum(attempts),
        "attempts_median": statistics.median(attempts),
        "attempts_mean": statistics.fmean(attempts),
        "wall_median": statistics.median(times),
        "wall_mean": statistics.fmean(times),
        "wall_stdev": statistics.stdev(times) if len(times) > 1 else 0.0,
        "wall_p25": _percentile(times, 0.25),
        "wall_p75": _percentile(times, 0.75),
        "wall_min": min(times),
        "wall_max": max(times),
        "wall_median_ci95_low": low,
        "wall_median_ci95_high": high,
        "seconds_total": sum(times),
        "seconds_per_attempt": sum(times) / sum(attempts) if attempts else None,
    }


def _reject_counts(reasons: list[str]) -> Counter:
    return Counter(reasons)


def _empty_reject_fields() -> dict:
    return {
        "reject_attachment": 0,
        "reject_dead_end_repair": 0,
        "reject_softlock": 0,
        "reject_side_room": 0,
        "reject_spine": 0,
        "reject_other": 0,
    }


def _reject_fields(reasons: list[str]) -> dict:
    counts = _reject_counts(reasons)
    known = {
        "attachment_failure": "reject_attachment",
        "dead_end_repair": "reject_dead_end_repair",
        "softlock": "reject_softlock",
        "side_room_limit": "reject_side_room",
        "spine_constraint": "reject_spine",
    }
    fields = _empty_reject_fields()
    other = 0
    for reason, count in counts.items():
        slot = known.get(reason)
        if slot is None:
            other += count
        else:
            fields[slot] += count
    fields["reject_other"] = other
    return fields


def _metric_row(graph: AspDungeonGraph, attempts: int, condition: dict) -> dict:
    row = _row_from_graph(graph, attempts=attempts)
    row["hit"] = _annotate_hit(condition, row)
    return row


def _assert_control_match(rows: list[dict], generator: str, condition: str) -> str:
    stored_path = CONTROL_DIR / f"control_{generator}_{condition}_n200.csv"
    with stored_path.open(encoding="utf-8", newline="") as handle:
        stored = list(csv.DictReader(handle))
    if len(rows) != len(stored):
        raise RuntimeError(f"{generator} {condition}: {len(rows)} rows, stored {len(stored)}")
    for index, (row, previous) in enumerate(zip(rows, stored)):
        for key in COMPARE_KEYS:
            if not _same(row[key], previous[key]):
                raise RuntimeError(
                    f"{generator} {condition} row {index} {key}: "
                    f"regenerated {row[key]!r}, stored {previous[key]!r}"
                )
    return f"{len(rows)}/{len(stored)}"


def _base_record(
    *,
    repetition: int,
    generator: str,
    condition: str,
    index: int,
    graph: AspDungeonGraph,
    attempts: int,
    wall_ns: int,
    seed_info: str,
    accepted_seed: str,
) -> dict:
    metrics = _metric_row(graph, attempts, next(item for item in CONDITIONS if item["name"] == condition))
    return {
        "repetition": repetition,
        "generator": generator,
        "condition": condition,
        "index": index,
        "seed_info": seed_info,
        "accepted_seed": accepted_seed,
        "wall_ns": wall_ns,
        "wall_seconds": wall_ns / 1_000_000_000,
        "attempts": attempts,
        "rejected": attempts - 1,
        "graph_size": metrics["graph_size"],
        "spine": metrics["spine"],
        "mission_linearity": metrics["mission_linearity"],
        "map_linearity": metrics["map_linearity"],
        "path_redundancy": metrics["path_redundancy"],
        "max_children": _max_children(graph),
        "chip_count": _chips(graph),
        "signature": _signature(graph),
        "hit": metrics["hit"],
        "branch_nodes": metrics["branch_nodes"],
        "optional_nodes": metrics["optional_nodes"],
        "stats_source": "",
        "clingo_total": "",
        "clingo_solve": "",
        "clingo_model": "",
        "clingo_unsat": "",
        "clingo_cpu": "",
        "choices": "",
        "conflicts": "",
        "restarts": "",
        "models": "",
        **_empty_reject_fields(),
    }


def _time_procedural(condition: dict, n: int, seed: int, repetition: int) -> tuple[list[dict], list[dict]]:
    rng = random.Random(seed)
    timed_rows = []
    metric_rows = []
    for index in range(n):
        reasons: list[str] = []
        started = time.perf_counter_ns()
        accepted = None
        attempts = 0
        for attempt in range(1, 2001):
            attempts = attempt
            built = _try_build_asp_like_graph(
                rng,
                control=condition["procedural_control"],
                n_optional=condition["n_optional"],
                rejections=reasons,
            )
            if built is not None:
                accepted = built
                break
        wall_ns = time.perf_counter_ns() - started
        if accepted is None:
            raise RuntimeError(f"procedural {condition['name']} failed to accept graph {index}")
        graph = _procedural_to_asp(accepted)
        record = _base_record(
            repetition=repetition,
            generator="procedural",
            condition=condition["name"],
            index=index,
            graph=graph,
            attempts=attempts,
            wall_ns=wall_ns,
            seed_info=f"Random({seed}) stream index {index}",
            accepted_seed="",
        )
        record.update(_reject_fields(reasons))
        timed_rows.append(record)
        metric_rows.append(_metric_row(graph, attempts, condition))
    return timed_rows, metric_rows


def _time_asp_external(condition: dict, n: int, seed: int, repetition: int) -> tuple[list[dict], list[dict]]:
    cursor = seed
    timed_rows = []
    metric_rows = []
    total_attempts = 0
    for index in range(n):
        started = time.perf_counter_ns()
        accepted = None
        accepted_seed = None
        attempts = 0
        while accepted is None:
            if total_attempts >= n * 40:
                raise RuntimeError(f"ASP {condition['name']} exceeded the attempt cap")
            total_attempts += 1
            attempts += 1
            used_seed = cursor
            cursor += 1
            graph = _solve_one_model(
                seed=used_seed,
                diverse=0,
                use_green=bool(used_seed % 2),
                all_color_locks=False,
                enforce_access=True,
                extra=condition["asp_extra"],
            )
            if graph is not None and not graph_keys_are_accessible(graph):
                graph = None
            if graph is not None:
                accepted = graph
                accepted_seed = used_seed
        wall_ns = time.perf_counter_ns() - started
        record = _base_record(
            repetition=repetition,
            generator="asp_external",
            condition=condition["name"],
            index=index,
            graph=accepted,
            attempts=attempts,
            wall_ns=wall_ns,
            seed_info="clingo executable, fresh process, seed then seed+1, use_green = seed % 2",
            accepted_seed=str(accepted_seed),
        )
        timed_rows.append(record)
        metric_rows.append(_metric_row(accepted, attempts, condition))
    return timed_rows, metric_rows


def _solve_python(seed: int, extra: dict | None):
    clingo = _load_clingo_module()
    if clingo is None:
        raise RuntimeError("the Clingo Python module is not installed")
    ctl = clingo.Control(
        [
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
                extra=extra,
            ),
        ]
    )
    ctl.load(str(LP_PATH))
    ctl.ground([("base", [])])
    found = []

    def on_model(model: object) -> None:
        found.append(_graph_from_symbols(model.symbols(shown=True)))

    ctl.solve(on_model=on_model)
    graph = found[0] if found else None
    if graph is not None and not graph_keys_are_accessible(graph):
        graph = None
    stats = getattr(ctl, "statistics", None)
    return graph, stats if isinstance(stats, dict) else {}


def _python_stat_fields(stats: dict) -> dict:
    summary = stats.get("summary", {}) if isinstance(stats, dict) else {}
    times = summary.get("times", {}) if isinstance(summary, dict) else {}
    models = summary.get("models", {}) if isinstance(summary, dict) else {}
    solvers = stats.get("solving", {}).get("solvers", {}) if isinstance(stats, dict) else {}
    return {
        "stats_source": "python_api_same_invocation",
        "clingo_total": times.get("total", ""),
        "clingo_solve": times.get("solve", ""),
        "clingo_cpu": times.get("cpu", ""),
        "clingo_unsat": times.get("unsat", ""),
        "choices": solvers.get("choices", ""),
        "conflicts": solvers.get("conflicts", ""),
        "restarts": solvers.get("restarts", ""),
        "models": models.get("enumerated", ""),
    }


def _time_asp_python(condition: dict, n: int, seed: int, repetition: int) -> list[dict]:
    cursor = seed
    rows = []
    total_attempts = 0
    for index in range(n):
        started = time.perf_counter_ns()
        accepted = None
        accepted_seed = None
        accepted_stats: dict = {}
        attempts = 0
        while accepted is None:
            if total_attempts >= n * 40:
                raise RuntimeError(f"in-process ASP {condition['name']} exceeded the attempt cap")
            total_attempts += 1
            attempts += 1
            used_seed = cursor
            cursor += 1
            graph, stats = _solve_python(used_seed, condition["asp_extra"])
            if graph is not None:
                accepted = graph
                accepted_seed = used_seed
                accepted_stats = stats
        wall_ns = time.perf_counter_ns() - started
        record = _base_record(
            repetition=repetition,
            generator="asp_python",
            condition=condition["name"],
            index=index,
            graph=accepted,
            attempts=attempts,
            wall_ns=wall_ns,
            seed_info="clingo Python module, in-process, same constants and seeds; not the project generator",
            accepted_seed=str(accepted_seed),
        )
        record.update(_python_stat_fields(accepted_stats))
        rows.append(record)
    return rows


def _external_stats(seed: int, extra: dict | None) -> dict:
    executable = _find_clingo_executable()
    if executable is None:
        raise RuntimeError("clingo executable was not found for the statistics replay")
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
            extra=extra,
        ),
        "--outf=2",
        "--stats=2",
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
    payload = json.loads(completed.stdout)
    clock = payload.get("Time") or {}
    core = (payload.get("Stats") or {}).get("Core") or {}
    models = payload.get("Models") or {}
    atoms = []
    for call in payload.get("Call") or []:
        for witness in call.get("Witnesses") or []:
            atoms.extend(_atom_from_text(token) for token in witness.get("Value") or [])
    graph = _graph_from_symbols(atoms) if atoms else None
    return {
        "stats_source": "external_replay_with_stats_flag",
        "clingo_total": clock.get("Total", ""),
        "clingo_solve": clock.get("Solve", ""),
        "clingo_model": clock.get("Model", ""),
        "clingo_unsat": clock.get("Unsat", ""),
        "clingo_cpu": clock.get("CPU", ""),
        "choices": core.get("Choices", ""),
        "conflicts": core.get("Conflicts", ""),
        "restarts": core.get("Restarts", ""),
        "models": models.get("Number", ""),
        "replay_signature": _signature(graph) if graph is not None else "",
    }


def _warmup() -> None:
    for condition in CONDITIONS:
        rng = random.Random(424242 + sum(ord(ch) for ch in condition["name"]))
        for _ in range(WARMUP_ACCEPTS):
            _try_build_asp_like_graph(
                rng,
                control=condition["procedural_control"],
                n_optional=condition["n_optional"],
            )
        for offset in range(WARMUP_ACCEPTS):
            seed = 700000 + offset
            _solve_one_model(
                seed=seed,
                diverse=0,
                use_green=bool(seed % 2),
                all_color_locks=False,
                enforce_access=True,
                extra=condition["asp_extra"],
            )
            _solve_python(800000 + offset, condition["asp_extra"])


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row:
            if key not in seen:
                seen.add(key)
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _lookup_calibration() -> dict:
    samples = []
    for _ in range(30):
        started = time.perf_counter_ns()
        _find_clingo_executable()
        samples.append((time.perf_counter_ns() - started) / 1_000_000_000)
    return {
        "calls": len(samples),
        "median_seconds": statistics.median(samples),
        "mean_seconds": statistics.fmean(samples),
        "min_seconds": min(samples),
        "max_seconds": max(samples),
    }


def _cpu_name() -> str:
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            check=False,
        )
        name = " ".join(completed.stdout.split())
        return name or platform.processor()
    except (OSError, subprocess.TimeoutExpired):
        return platform.processor()


def _clingo_version(executable: Path) -> str:
    completed = subprocess.run(
        [str(executable), "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )
    return (completed.stdout or completed.stderr).splitlines()[0].strip()


def _judge(previous: float, observed: list[float], *, attempts: bool = False) -> str:
    if attempts:
        if all(value == previous for value in observed):
            return "reproduced exactly"
        if all(abs(value - previous) <= 1 for value in observed):
            return "reproduced closely"
        return "different"
    gaps = [abs(value - previous) / previous if previous else abs(value - previous) for value in observed]
    if all(gap <= 0.15 or abs(value - previous) <= 0.002 for gap, value in zip(gaps, observed)):
        return "reproduced closely"
    if all(gap <= 0.35 for gap in gaps):
        return "somewhat different, consistent with timing noise"
    return "different enough that the single earlier pass should not be quoted as the stable value"


def _fmt(value: float, digits: int = 4) -> str:
    return f"{value:.{digits}f}"


def _write_report(path: Path, context: dict, summaries: list[dict], raw: list[dict]) -> None:
    by_key: dict[tuple, list[dict]] = {}
    for row in summaries:
        by_key.setdefault((row["generator"], row["condition"]), []).append(row)
    lines = [
        "# Generator timing validation",
        "",
        f"Run at {context['started']} on {context['platform']}.",
        "",
        "## 1. Current timing-code audit",
        "",
        "The numbers reported from `run_pipeline_analysis.py` come from `time.perf_counter()` around one generator call.",
        "",
        "ASP. The timer starts immediately before `_solve_one_model` and stops when that function returns. The timed region includes the uncached search for `clingo.exe` (`_find_clingo_executable`, a directory walk because Clingo is not on `PATH`), process creation, Clingo startup, loading and grounding, solving, JSON output, Python JSON parsing, and construction of the graph object. It does not include the later `graph_keys_are_accessible` check, metric calculation, CSV writing, the graph solver, packing, or plotting. Time from rejected Clingo invocations is added to the next accepted graph. One invocation is one fresh process, not one procedural construction attempt.",
        "",
        "Procedural. The timer starts immediately before `sample_asp_like_graph` and stops when that function returns an accepted tuple. The timed region includes every rejected candidate and the repair, dead-end, spine, side-room, and softlock checks inside those candidates. Conversion to `AspDungeonGraph`, metrics, CSV writing, and the graph solver are outside the timer.",
        "",
        "The sums and the mean and median per accepted graph were calculated from those per-graph durations. They were one pass, with no warm-up, no repetition, and no interleaved order. ASP cells ran before the procedural cell of the same condition. The arithmetic was consistent with the timer. The timer was not a pure solving-time comparison.",
        "",
        f"A separate calibration of the executable lookup, outside the graph trials, took a median of {_fmt(context['lookup_median'])} seconds over {context['lookup_calls']} calls. That cost sits inside every current ASP invocation.",
        "",
        "## 2. Corrected methodology",
        "",
        "The primary metric is wall-clock time from the start of the work for one accepted graph until that graph is in memory, measured with `time.perf_counter_ns()`. Procedural time includes every rejected candidate. External ASP time calls `_solve_one_model` and then the accessibility check, so it is the current implementation plus that cheap check. CSV writing, plotting, the graph solver, packing, and both level solvers stay outside the timer.",
        "",
        f"Warm-up accepted {WARMUP_ACCEPTS} graphs per condition for each implementation on seeds that are not the experimental seeds. Those runs are excluded. The four conditions and both primary generators were interleaved within each of {REPETITIONS} repetitions. Graph seeds stay `Random({SEED + 10000})` and Clingo seeds starting at {SEED}, independent of that order. Each repetition is summarized on its own.",
        "",
        "The in-process benchmark uses the installed Clingo Python module on the same program, constants, and seeds. It is not the generator that produced the stored samples. Clingo 5.4 and this Python module do not return the same models.",
        "",
        "## 3. Reproducibility",
        "",
        "Stored controllability files do not contain node or edge lists. Identity with those files is the full metric row: mission linearity, map linearity, path redundancy, node count, spine, branch nodes, optional nodes, attempts, and the hit flag. Canonical SHA-256 signatures of nodes, kinds, `leads_to`, and `needed_for` are compared across the three repetitions.",
        "",
    ]
    for line in context["match_lines"]:
        lines.append(f"- {line}")
    lines.extend(["", "## 4. Timing results", ""])
    lines.append("Each cell is 200 accepted graphs. Medians are seconds per accepted graph. The interval is a 95% bootstrap interval for that repetition's median.")
    lines.append("")
    lines.append("| Generator | Condition | Rep | Attempts median | Attempts mean | Time median | Mean | SD | P25 | P75 | Min | Max | Median 95% CI | Seconds per attempt |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|")
    for row in summaries:
        lines.append(
            f"| {row['generator']} | {row['condition']} | {row['repetition']} | "
            f"{row['attempts_median']} | {_fmt(row['attempts_mean'], 2)} | {_fmt(row['wall_median'])} | "
            f"{_fmt(row['wall_mean'])} | {_fmt(row['wall_stdev'])} | {_fmt(row['wall_p25'])} | {_fmt(row['wall_p75'])} | "
            f"{_fmt(row['wall_min'])} | {_fmt(row['wall_max'])} | "
            f"{_fmt(row['wall_median_ci95_low'])}–{_fmt(row['wall_median_ci95_high'])} | "
            f"{_fmt(row['seconds_per_attempt'], 6)} |"
        )
    lines.extend(["", "## 5. ASP internal solver statistics", ""])
    lines.append(context["stats_prose"])
    lines.extend(["", "## 6. Procedural rejection counts", ""])
    lines.append("Counts are rejected candidates, summed over 200 accepted graphs. They are properties of the sample, so the three repetitions match.")
    lines.append("")
    lines.append("| Condition | Rep | Attachment | Dead-end repair | Softlock | Side-room limit | Spine constraint | Other |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for row in context["rejection_rows"]:
        lines.append(
            f"| {row['condition']} | {row['repetition']} | {row['attachment']} | {row['dead_end']} | "
            f"{row['softlock']} | {row['side']} | {row['spine']} | {row['other']} |"
        )
    lines.extend(["", "## 7. Fresh process and in-process Clingo", ""])
    lines.append(context["process_prose"])
    lines.extend(["", "## 8. Comparison with the previous medians", ""])
    lines.append("| Generator | Condition | Previous median (s) | This run's medians (s) | Judgment |")
    lines.append("|---|---|---:|---|---|")
    for key, previous in PREVIOUS_MEDIANS.items():
        observed = [item["wall_median"] for item in by_key.get(key, [])]
        shown = ", ".join(_fmt(value) for value in observed) if observed else "missing"
        judgment = _judge(previous, observed) if observed else "missing"
        lines.append(f"| {key[0]} | {key[1]} | {previous:.3f} | {shown} | {judgment} |")
    lines.append("")
    lines.append("| Condition | Previous procedural attempt median | This run | Judgment |")
    lines.append("|---|---:|---|---|")
    for condition, previous in PREVIOUS_ATTEMPT_MEDIANS.items():
        observed = [item["attempts_median"] for item in by_key.get(("procedural", condition), [])]
        shown = ", ".join(str(value) for value in observed) if observed else "missing"
        judgment = _judge(previous, observed, attempts=True) if observed else "missing"
        lines.append(f"| {condition} | {previous} | {shown} | {judgment} |")
    lines.extend(["", "## 9. Interpretation", "", context["interpretation"], "", "## 10. Threats to validity", ""])
    lines.extend(f"- {item}" for item in context["threats"])
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _stats_summary(rows: list[dict], generator: str) -> str:
    chosen = [row for row in rows if row["generator"] == generator and row.get("clingo_total") not in ("", None)]
    if not chosen:
        return "No solver statistics were recorded."
    def nums(key: str) -> list[float]:
        return [float(row[key]) for row in chosen if row.get(key) not in ("", None)]
    parts = [f"{generator}, {len(chosen)} accepted invocations."]
    for key, label in (
        ("clingo_total", "reported total"),
        ("clingo_solve", "reported solve"),
        ("clingo_cpu", "reported CPU"),
        ("choices", "choices"),
        ("conflicts", "conflicts"),
        ("restarts", "restarts"),
    ):
        values = nums(key)
        if not values:
            continue
        parts.append(
            f"{label}: median {statistics.median(values):.4g}, "
            f"mean {statistics.fmean(values):.4g}, "
            f"min {min(values):.4g}, max {max(values):.4g}."
        )
    by_condition = []
    for condition in CONDITIONS:
        group = [row for row in chosen if row["condition"] == condition["name"]]
        totals = [float(row["clingo_total"]) for row in group if row.get("clingo_total") not in ("", None)]
        solves = [float(row["clingo_solve"]) for row in group if row.get("clingo_solve") not in ("", None)]
        if totals and solves:
            by_condition.append(
                f"{condition['name']}: Clingo total median {statistics.median(totals):.4f} s, "
                f"solve median {statistics.median(solves):.4f} s."
            )
    return " ".join(parts) + " " + " ".join(by_condition)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now().isoformat(timespec="seconds")
    executable = _find_clingo_executable()
    if executable is None:
        raise SystemExit("clingo executable not found; the external timing path cannot be audited")
    clingo_module = _load_clingo_module()
    lookup = _lookup_calibration()
    print("warm-up", flush=True)
    _warmup()
    gc.collect()

    raw: list[dict] = []
    match_lines = []
    signatures: dict[tuple, list[str]] = {}
    order_log = []
    for repetition in range(1, REPETITIONS + 1):
        cells = [("asp_external", condition) for condition in CONDITIONS]
        cells += [("procedural", condition) for condition in CONDITIONS]
        order = random.Random(50_000 + repetition)
        order.shuffle(cells)
        order_log.append([f"{name}:{condition['name']}" for name, condition in cells])
        for name, condition in cells:
            print(f"rep {repetition} {name} {condition['name']}", flush=True)
            gc.collect()
            if name == "procedural":
                timed, metrics = _time_procedural(condition, N, SEED + 10000, repetition)
                matched = _assert_control_match(metrics, "procedural", condition["name"])
            else:
                timed, metrics = _time_asp_external(condition, N, SEED, repetition)
                matched = _assert_control_match(metrics, "asp", condition["name"])
            match_lines.append(
                f"rep {repetition} {name} {condition['name']}: stored metric rows {matched}; "
                f"signatures recorded {len(timed)}"
            )
            signatures[(repetition, name, condition["name"])] = [row["signature"] for row in timed]
            raw.extend(timed)
            print(
                f"  matched {matched}, median {statistics.median(row['wall_seconds'] for row in timed):.4f}s",
                flush=True,
            )

    for repetition in (2, 3):
        for name in ("asp_external", "procedural"):
            for condition in CONDITIONS:
                left = signatures[(1, name, condition["name"])]
                right = signatures[(repetition, name, condition["name"])]
                same = sum(a == b for a, b in zip(left, right))
                if same != N:
                    raise RuntimeError(
                        f"signatures diverged for {name} {condition['name']} rep {repetition}: {same}/{N}"
                    )
                match_lines.append(
                    f"rep {repetition} {name} {condition['name']}: canonical signatures {same}/{N} identical to rep 1"
                )

    print("external statistics replay", flush=True)
    stats_rows = []
    replay_mismatches = 0
    for row in raw:
        if row["generator"] != "asp_external" or int(row["repetition"]) != 1:
            continue
        condition = next(item for item in CONDITIONS if item["name"] == row["condition"])
        stats = _external_stats(int(row["accepted_seed"]), condition["asp_extra"])
        if stats["replay_signature"] != row["signature"]:
            replay_mismatches += 1
        stats_row = {
            "repetition": 1,
            "generator": "asp_external",
            "condition": row["condition"],
            "index": row["index"],
            "accepted_seed": row["accepted_seed"],
            "wall_seconds": row["wall_seconds"],
            **{key: value for key, value in stats.items() if key != "replay_signature"},
            "replay_matches_timed_graph": stats["replay_signature"] == row["signature"],
        }
        stats_rows.append(stats_row)
        row.update({key: stats_row[key] for key in (
            "stats_source", "clingo_total", "clingo_solve", "clingo_model", "clingo_unsat",
            "clingo_cpu", "choices", "conflicts", "restarts", "models",
        )})
    if replay_mismatches:
        raise RuntimeError(f"statistics replay changed {replay_mismatches} ASP graphs")
    match_lines.append(
        f"external stats replay with --stats=2 matched the timed graphs "
        f"{len(stats_rows) - replay_mismatches}/{len(stats_rows)}"
    )

    print("in-process Clingo benchmark", flush=True)
    python_rows = []
    for repetition in range(1, REPETITIONS + 1):
        for condition in CONDITIONS:
            print(f"rep {repetition} asp_python {condition['name']}", flush=True)
            gc.collect()
            timed = _time_asp_python(condition, N, SEED, repetition)
            reference = signatures[(1, "asp_external", condition["name"])]
            same = sum(row["signature"] == previous for row, previous in zip(timed, reference))
            match_lines.append(
                f"rep {repetition} asp_python {condition['name']}: canonical signatures "
                f"matched the external sample {same}/{N}"
            )
            python_rows.extend(timed)
            print(
                f"  python median {statistics.median(row['wall_seconds'] for row in timed):.4f}s, "
                f"same graphs {same}/{N}",
                flush=True,
            )
    raw.extend(python_rows)
    for row in python_rows:
        if row.get("clingo_total") not in ("", None):
            stats_rows.append({
                "repetition": row["repetition"],
                "generator": "asp_python",
                "condition": row["condition"],
                "index": row["index"],
                "accepted_seed": row["accepted_seed"],
                "wall_seconds": row["wall_seconds"],
                "stats_source": row["stats_source"],
                "clingo_total": row["clingo_total"],
                "clingo_solve": row["clingo_solve"],
                "clingo_cpu": row["clingo_cpu"],
                "clingo_unsat": row["clingo_unsat"],
                "choices": row["choices"],
                "conflicts": row["conflicts"],
                "restarts": row["restarts"],
                "models": row["models"],
            })

    summaries = []
    for generator in ("asp_external", "procedural", "asp_python"):
        for condition in CONDITIONS:
            for repetition in range(1, REPETITIONS + 1):
                group = [
                    row for row in raw
                    if row["generator"] == generator
                    and row["condition"] == condition["name"]
                    and int(row["repetition"]) == repetition
                ]
                summary = _summarize(group)
                summary.update({
                    "generator": generator,
                    "condition": condition["name"],
                    "repetition": repetition,
                })
                summaries.append(summary)

    rejection_rows = []
    for condition in CONDITIONS:
        for repetition in range(1, REPETITIONS + 1):
            group = [
                row for row in raw
                if row["generator"] == "procedural"
                and row["condition"] == condition["name"]
                and int(row["repetition"]) == repetition
            ]
            rejection_rows.append({
                "condition": condition["name"],
                "repetition": repetition,
                "attachment": sum(int(row["reject_attachment"]) for row in group),
                "dead_end": sum(int(row["reject_dead_end_repair"]) for row in group),
                "softlock": sum(int(row["reject_softlock"]) for row in group),
                "side": sum(int(row["reject_side_room"]) for row in group),
                "spine": sum(int(row["reject_spine"]) for row in group),
                "other": sum(int(row["reject_other"]) for row in group),
            })

    external_rep1 = [row for row in raw if row["generator"] == "asp_external" and int(row["repetition"]) == 1]
    wrapper_gaps = []
    for row in external_rep1:
        if row.get("clingo_total") in ("", None):
            continue
        wrapper_gaps.append(float(row["wall_seconds"]) - float(row["clingo_total"]))
    process_prose = (
        f"The project generator launches `{executable}` once per invocation. "
        f"On repetition 1, wall-clock latency minus Clingo's own Time.Total had median "
        f"{statistics.median(wrapper_gaps):.4f} s "
        f"(mean {statistics.fmean(wrapper_gaps):.4f}, min {min(wrapper_gaps):.4f}, max {max(wrapper_gaps):.4f}). "
        f"That gap covers process creation, the executable lookup, pipes, and Python parsing. "
        f"The lookup calibration median was {lookup['median_seconds']:.4f} s. "
        "Clingo's Time.Total includes its own startup and grounding as well as solving. "
        "Time.Solve is the search portion reported by Clingo 5.4. "
        "There is no separate grounding field in this JSON. "
        "The Python-module rows are a different Clingo build and are summarized in the timing table as asp_python."
    )
    stats_prose = (
        _stats_summary(stats_rows, "asp_external")
        + " "
        + _stats_summary([row for row in stats_rows if int(row["repetition"]) == 1], "asp_python")
        + " External statistics come from a second invocation with --stats=2, after the timed repetitions, "
        "and that replay matched the timed graph. Those replay seconds are not part of the wall-clock table. "
        "Python-module statistics come from the same in-process invocation that was timed. "
        "An external invocation count near 1 is not internal search effort: choices and conflicts are the search counters."
    )

    def medians(generator: str, condition: str) -> list[float]:
        return [
            row["wall_median"]
            for row in summaries
            if row["generator"] == generator and row["condition"] == condition
        ]

    interpretation_bits = []
    faster = True
    for condition in CONDITIONS:
        ext = medians("asp_external", condition["name"])
        proc = medians("procedural", condition["name"])
        if not ext or not proc or not all(p < e for p, e in zip(proc, ext)):
            faster = False
        interpretation_bits.append(
            f"{condition['name']}: external ASP medians {', '.join(_fmt(v) for v in ext)} s; "
            f"procedural medians {', '.join(_fmt(v) for v in proc)} s."
        )
    if faster:
        interpretation_bits.append(
            "Under these implementations and on this machine, the matched procedural generator "
            "required less wall-clock time per accepted graph than the external ASP generator in every condition and every repetition."
        )
    else:
        interpretation_bits.append(
            "The corrected timings do not support a uniform claim that the procedural generator was faster in every cell."
        )
    interpretation_bits.append(
        "Within the procedural generator, the short-spine and long-spine constructions accept in a handful of candidates "
        "and have much lower wall-clock time than the baseline rejection loop. Optional rooms sit between them. "
        "Within external ASP, the invocation count stays near one accepted model. Compare the long-spine Clingo solve time "
        "and wall-clock median with the other ASP cells rather than with procedural attempt counts."
    )
    interpretation_bits.append(
        "This is not a claim that procedural generation is inherently faster than ASP. "
        "The external path pays a new operating-system process and an uncached executable lookup on every model. "
        "The procedural path runs in this Python process, and its spine conditions use a direct construction."
    )

    context = {
        "started": started,
        "platform": platform.platform(),
        "lookup_median": lookup["median_seconds"],
        "lookup_calls": lookup["calls"],
        "match_lines": match_lines,
        "stats_prose": stats_prose,
        "rejection_rows": rejection_rows,
        "process_prose": process_prose,
        "interpretation": " ".join(interpretation_bits),
        "threats": [
            "Three repetitions reduce noise. They do not remove operating-system scheduling, disk cache, or thermal variation.",
            "External ASP time includes process creation and the repeated executable lookup. Clingo Time.Solve is the internal search clock and is not the wall-clock comparison.",
            "The Python module is Clingo 5.8.2. The stored samples were solved with the Clingo 5.4 executable. Signature mismatches are expected.",
            "Procedural seconds per attempt divide the accepted-graph latency by the candidate count. Individual candidates were not given their own stored clock beyond being inside that latency.",
            "Garbage collection was allowed to run during a trial. A collection was requested before each cell, outside the timer.",
            "The accessibility check is inside this run's ASP timer and was outside the previous timer. It is small next to a process launch.",
        ],
    }
    _write_csv(OUT_DIR / "raw_timings.csv", raw)
    _write_csv(OUT_DIR / "asp_solver_statistics.csv", stats_rows)
    _write_csv(OUT_DIR / "aggregate_by_repetition.csv", summaries)
    environment = [
        f"started: {started}",
        f"finished: {datetime.now().isoformat(timespec='seconds')}",
        f"platform: {platform.platform()}",
        f"python: {platform.python_version()}",
        f"processor: {_cpu_name()}",
        f"clingo_executable: {executable}",
        f"clingo_executable_version: {_clingo_version(executable)}",
        f"clingo_python: {getattr(clingo_module, '__version__', 'unknown')}",
        "asp_project_path: external process per solve, via _solve_one_model",
        "asp_additional_benchmark: in-process Python API, not used for stored samples",
        f"command: python run_generator_timing_validation.py",
        f"graphs_per_cell: {N}",
        f"repetitions: {REPETITIONS}",
        f"base_seed: {SEED}",
        f"procedural_seed: {SEED + 10000}",
        f"warmup_accepts_per_condition: {WARMUP_ACCEPTS}",
        f"lookup_calibration: {json.dumps(lookup)}",
        f"cell_order: {json.dumps(order_log)}",
        "timer: time.perf_counter_ns",
        "excluded_from_timer: csv, plotting, graph solver, packing, room solver, tile solver, statistics replay",
    ]
    (OUT_DIR / "environment.txt").write_text("\n".join(environment) + "\n", encoding="utf-8")
    (OUT_DIR / "audit_notes.txt").write_text(
        "\n".join(
            [
                "Audit of run_pipeline_analysis.py timers, confirmed against the source before this rerun.",
                "ASP timer: perf_counter around _solve_one_model only.",
                "Included then: executable lookup, process start, grounding, solving, JSON parse, graph construction.",
                "Excluded then: graph_keys_are_accessible, metrics, CSV, graph solver, packing, level solvers, plotting.",
                "Procedural timer: perf_counter around sample_asp_like_graph, including rejected candidates and validation.",
                "Excluded then: _procedural_to_asp, metrics, CSV, later experiment stages.",
                "One pass, no warm-up, ASP cell before procedural cell, no bootstrap.",
                "Mean and median were computed from the per-accepted-graph durations. Totals were their sum.",
                "This validation rerun keeps those generator calls and adds repetitions, interleaving, raw rows, and the split clocks.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    _write_report(OUT_DIR / "timing_validation.md", context, summaries, raw)
    print(f"wrote {OUT_DIR / 'timing_validation.md'}", flush=True)


if __name__ == "__main__":
    main()
