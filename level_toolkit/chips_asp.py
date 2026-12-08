"""Clingo generator for chips-and-keys dungeon graphs.

Loads chips_dungeon.lp. The thesis program is not used.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from level_toolkit.asp_generator import _atom_from_text, _find_clingo_executable
from level_toolkit.chips_graph import ChipsGraph, ChipsSpec, canonical_graph

LP_PATH = Path(__file__).with_name("chips_dungeon.lp")


def solve_chips_graph(
    *,
    seed: int = 1,
    n_nodes: int = 100,
    n_chips: int = 10,
    n_colors: int = 0,
    n_green_locks: int = 0,
    n_copies: int = 1,
    n_green_keys: int = 0,
    heuristic: str | None = None,
    timeout_s: float = 180.0,
) -> tuple[ChipsGraph, dict[str, float]]:
    """Return the graph and Clingo's own Time fields, in seconds."""
    spec = ChipsSpec(
        n_nodes=n_nodes,
        n_chips=n_chips,
        n_colors=n_colors,
        n_green_locks=n_green_locks,
        n_copies=n_copies,
        n_green_keys=n_green_keys,
    )
    executable = _find_clingo_executable()
    if executable is None:
        raise RuntimeError("clingo executable was not found")
    # Random signs never return a model once a lock is present. The default
    # heuristic does, and the seed still makes the call reproducible.
    command = [
        str(executable),
        "-n",
        "1",
        "--seed",
        str(seed),
        "-c",
        f"n_chips={spec.n_chips}",
        "-c",
        f"n_empty={spec.n_empty}",
        "-c",
        f"n_colors={spec.n_colors}",
        "-c",
        f"n_green_locks={spec.n_green_locks}",
        "-c",
        f"n_copies={spec.n_copies}",
        "-c",
        f"n_green_keys={spec.green_key_count or 1}",
        "--outf=2",
        "--stats=2",
        str(LP_PATH),
    ]
    if heuristic:
        command[1:1] = ["--heuristic", heuristic]
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout_s,
        check=False,
    )
    if completed.returncode not in (0, 10, 20) or not completed.stdout.strip():
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"clingo failed for seed {seed}: {detail}")
    payload = json.loads(completed.stdout)
    if payload.get("Result") != "SATISFIABLE":
        raise RuntimeError(
            f"chips program unsatisfiable (seed={seed}, nodes={spec.n_nodes}, "
            f"chips={spec.n_chips}, colors={spec.n_colors}, green={spec.n_green_locks})"
        )
    atoms = []
    for call in payload.get("Call") or []:
        for witness in call.get("Witnesses") or []:
            atoms.extend(_atom_from_text(token) for token in witness.get("Value") or [])
    if not atoms:
        raise RuntimeError(f"clingo returned no atoms for seed {seed}")
    clock = {key: float(value) for key, value in (payload.get("Time") or {}).items()}
    return _graph_from_atoms(atoms), clock


def _graph_from_atoms(atoms: list[object]) -> ChipsGraph:
    nodes: set[str] = set()
    leads_to: list[tuple[str, str]] = []
    needed_for: list[tuple[str, str]] = []
    for atom in atoms:
        name = atom.name
        args = tuple(str(arg) for arg in atom.arguments)
        if name == "node" and len(args) == 1:
            nodes.add(args[0])
        elif name == "leads_to" and len(args) == 2:
            leads_to.append((args[0], args[1]))
        elif name == "needed_for" and len(args) == 2:
            needed_for.append((args[0], args[1]))
    return canonical_graph(nodes, leads_to, needed_for)
