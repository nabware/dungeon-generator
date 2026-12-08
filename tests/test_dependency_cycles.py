"""Dependency-cycle agreement between ASP and the Python checkers.

Run from the repo root: python -m unittest tests.test_dependency_cycles
"""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from level_toolkit.asp_generator import (
    LP_PATH as THESIS_LP,
    _atom_from_text,
    _find_clingo_executable,
    _graph_from_symbols,
    graph_keys_are_accessible,
)
from level_toolkit.asp_like_random import sample_asp_like_graph
from level_toolkit.chips_asp import LP_PATH as CHIPS_LP
from level_toolkit.chips_asp import _graph_from_atoms, solve_chips_graph
from level_toolkit.chips_graph import validate_chips_graph
from level_toolkit.expressive_range import mission_keys_are_accessible

ROOT = Path(__file__).resolve().parents[1]


def _clingo(files: list[Path], constants: dict[str, int]) -> dict:
    exe = _find_clingo_executable()
    if exe is None:
        raise RuntimeError("clingo was not found")
    command = [str(exe), "-n", "1", "--seed", "1", "--time-limit=30", "--outf=2"]
    for name, value in constants.items():
        command.extend(["-c", f"{name}={value}"])
    command.extend(str(path) for path in files)
    completed = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", timeout=40, check=False
    )
    if not completed.stdout.strip():
        raise RuntimeError(completed.stderr or "clingo produced no output")
    return json.loads(completed.stdout)


def _force(edges: list[tuple[str, str]]) -> Path:
    lines = ["% Generated force file for one parent assignment."]
    for parent, child in edges:
        lines.append(f":- not leads_to({parent}, {child}).")
    path = ROOT / "outputs" / "asp_cycle_validation" / "_force_test.lp"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _chips_atoms(payload: dict):
    atoms = []
    for call in payload.get("Call") or []:
        for witness in call.get("Witnesses") or []:
            atoms.extend(_atom_from_text(token) for token in witness.get("Value") or [])
    return atoms


class ChipsCycleTests(unittest.TestCase):
    def _expect(self, edges, constants, legal: bool, nodes: int, chips: int, colors: int, green: int):
        payload = _clingo([CHIPS_LP, _force(edges)], constants)
        result = payload.get("Result")
        if legal:
            self.assertEqual(result, "SATISFIABLE", payload.get("Result"))
            graph = _graph_from_atoms(_chips_atoms(payload))
            validate_chips_graph(
                graph, n_nodes=nodes, n_chips=chips, n_colors=colors,
                n_green_locks=green, n_copies=1, n_green_keys=1 if green else 0,
            )
        else:
            self.assertNotEqual(result, "SATISFIABLE", "ASP accepted an illegal dependency graph")

    def test_no_cycle_is_legal(self):
        # Keys sit on the start. Locks and the socket hang beside them.
        edges = [
            ("start", "start"),
            ("start", "blue_key"), ("start", "red_key"), ("start", "yellow_key"),
            ("start", "blue_lock"), ("blue_lock", "chip(1)"),
            ("start", "red_lock"), ("red_lock", "chip(2)"),
            ("start", "yellow_lock"), ("yellow_lock", "chip(3)"),
            ("start", "empty_room(1)"), ("empty_room(1)", "empty_room(2)"),
            ("empty_room(2)", "socket"), ("socket", "exit"),
        ]
        self._expect(edges, {
            "n_chips": 3, "n_empty": 2, "n_colors": 3, "n_copies": 1,
            "n_green_locks": 0, "n_green_keys": 1,
        }, True, 14, 3, 3, 0)

    def test_two_cycle_is_illegal(self):
        edges = [
            ("start", "start"),
            ("start", "red_lock"), ("red_lock", "blue_key"),
            ("start", "blue_lock"), ("blue_lock", "red_key"),
            ("start", "yellow_lock"), ("yellow_lock", "chip(1)"),
            ("start", "yellow_key"),
            ("start", "empty_room(1)"), ("empty_room(1)", "empty_room(2)"),
            ("empty_room(2)", "socket"), ("socket", "exit"),
        ]
        self._expect(edges, {
            "n_chips": 1, "n_empty": 2, "n_colors": 3, "n_copies": 1,
            "n_green_locks": 0, "n_green_keys": 1,
        }, False, 12, 1, 3, 0)

    def test_three_cycle_is_illegal(self):
        edges = [
            ("start", "start"),
            ("start", "red_lock"), ("red_lock", "blue_key"),
            ("start", "yellow_lock"), ("yellow_lock", "red_key"),
            ("start", "blue_lock"), ("blue_lock", "yellow_key"),
            ("start", "empty_room(1)"), ("empty_room(1)", "empty_room(2)"),
            ("empty_room(2)", "empty_room(3)"), ("empty_room(3)", "chip(1)"),
            ("empty_room(3)", "socket"), ("socket", "exit"),
        ]
        self._expect(edges, {
            "n_chips": 1, "n_empty": 3, "n_colors": 3, "n_copies": 1,
            "n_green_locks": 0, "n_green_keys": 1,
        }, False, 13, 1, 3, 0)

    def test_four_cycle_is_illegal(self):
        edges = [
            ("start", "start"),
            ("start", "red_lock"), ("red_lock", "blue_key"),
            ("start", "yellow_lock"), ("yellow_lock", "red_key"),
            ("start", "green_lock(1)"), ("green_lock(1)", "yellow_key"),
            ("start", "blue_lock"), ("blue_lock", "green_key"),
            ("start", "green_lock(2)"), ("green_lock(2)", "chip(1)"),
            ("start", "empty_room(1)"), ("empty_room(1)", "socket"), ("socket", "exit"),
        ]
        self._expect(edges, {
            "n_chips": 1, "n_empty": 1, "n_colors": 3, "n_copies": 1,
            "n_green_locks": 2, "n_green_keys": 1,
        }, False, 14, 1, 3, 2)

    def test_nested_locks_with_keys_outside_are_legal(self):
        edges = [
            ("start", "start"),
            ("start", "blue_key"), ("start", "red_key"), ("start", "yellow_key"),
            ("start", "blue_lock"), ("blue_lock", "empty_room(1)"),
            ("empty_room(1)", "red_lock"), ("red_lock", "empty_room(2)"),
            ("empty_room(2)", "yellow_lock"), ("yellow_lock", "chip(1)"),
            ("start", "empty_room(3)"), ("empty_room(3)", "socket"), ("socket", "exit"),
        ]
        self._expect(edges, {
            "n_chips": 1, "n_empty": 3, "n_colors": 3, "n_copies": 1,
            "n_green_locks": 0, "n_green_keys": 1,
        }, True, 13, 1, 3, 0)

    def test_reusable_green_key_is_legal(self):
        edges = [
            ("start", "start"),
            ("start", "green_key"),
            ("start", "green_lock(1)"), ("green_lock(1)", "chip(1)"),
            ("start", "green_lock(2)"), ("green_lock(2)", "chip(2)"),
            ("start", "empty_room(1)"), ("empty_room(1)", "socket"), ("socket", "exit"),
        ]
        self._expect(edges, {
            "n_chips": 2, "n_empty": 1, "n_colors": 0, "n_copies": 1,
            "n_green_locks": 2, "n_green_keys": 1,
        }, True, 9, 2, 0, 2)

    def test_key_behind_its_lock_is_illegal(self):
        edges = [
            ("start", "start"),
            ("start", "blue_lock"), ("blue_lock", "blue_key"),
            ("start", "red_key"), ("start", "yellow_key"),
            ("start", "red_lock"), ("red_lock", "chip(1)"),
            ("start", "yellow_lock"), ("yellow_lock", "chip(2)"),
            ("start", "empty_room(1)"), ("empty_room(1)", "socket"), ("socket", "exit"),
        ]
        self._expect(edges, {
            "n_chips": 2, "n_empty": 1, "n_colors": 3, "n_copies": 1,
            "n_green_locks": 0, "n_green_keys": 1,
        }, False, 12, 2, 3, 0)

    def test_chip_behind_socket_is_illegal(self):
        edges = [
            ("start", "start"),
            ("start", "socket"), ("socket", "chip(1)"), ("socket", "exit"),
        ]
        payload = _clingo([CHIPS_LP, _force(edges)], {
            "n_chips": 1, "n_empty": 0, "n_colors": 0, "n_copies": 1,
            "n_green_locks": 0, "n_green_keys": 1,
        })
        self.assertNotEqual(payload.get("Result"), "SATISFIABLE")

    def test_independent_branches_are_legal(self):
        edges = [
            ("start", "start"),
            ("start", "blue_key"), ("start", "blue_lock"), ("blue_lock", "chip(1)"),
            ("start", "red_key"), ("start", "red_lock"), ("red_lock", "chip(2)"),
            ("start", "yellow_key"), ("start", "yellow_lock"), ("yellow_lock", "chip(3)"),
            ("start", "empty_room(1)"), ("empty_room(1)", "socket"), ("socket", "exit"),
        ]
        self._expect(edges, {
            "n_chips": 3, "n_empty": 1, "n_colors": 3, "n_copies": 1,
            "n_green_locks": 0, "n_green_keys": 1,
        }, True, 13, 3, 3, 0)

    def test_generated_chips_graph_passes_checker(self):
        graph, _clock = solve_chips_graph(
            seed=1, n_nodes=40, n_chips=4, n_colors=3, n_green_locks=2,
            n_copies=1, n_green_keys=1, heuristic="None", timeout_s=30,
        )
        validate_chips_graph(
            graph, n_nodes=40, n_chips=4, n_colors=3, n_green_locks=2,
            n_copies=1, n_green_keys=1,
        )


class ThesisCycleTests(unittest.TestCase):
    def test_three_cycle_is_unsat(self):
        edges = [
            ("start", "start"),
            ("start", "empty_room(1)"), ("empty_room(1)", "empty_room(2)"),
            ("empty_room(2)", "empty_room(3)"), ("empty_room(3)", "empty_room(4)"),
            ("empty_room(4)", "empty_room(5)"), ("empty_room(5)", "empty_room(6)"),
            ("empty_room(6)", "socket"), ("socket", "exit"),
            ("empty_room(1)", "color_lock(2)"),
            ("color_lock(2)", "chip(1)"), ("color_lock(2)", "color_key(1)"),
            ("empty_room(2)", "color_lock(3)"),
            ("color_lock(3)", "chip(2)"), ("color_lock(3)", "color_key(2)"),
            ("empty_room(3)", "color_lock(1)"),
            ("color_lock(1)", "chip(3)"), ("color_lock(1)", "color_key(3)"),
        ]
        forbid = []
        for i in range(7, 16):
            forbid.append(f":- node(empty_room({i})).")
        for i in range(4, 11):
            forbid.append(f":- node(chip({i})).")
        forbid.append(":- node(green_key).")
        text = "\n".join(f":- not leads_to({a}, {b})." for a, b in edges)
        text += "\n" + "\n".join(forbid) + "\n"
        path = ROOT / "outputs" / "asp_cycle_validation" / "_force_thesis.lp"
        path.write_text(text, encoding="utf-8")
        payload = _clingo([THESIS_LP, path], {
            "diverse": 0, "use_green": 0, "all_color_locks": 1, "enforce_access": 1,
        })
        self.assertNotEqual(payload.get("Result"), "SATISFIABLE")

    def test_legal_thesis_model_passes_python(self):
        payload = _clingo([THESIS_LP], {
            "diverse": 0, "use_green": 0, "all_color_locks": 1, "enforce_access": 1,
        })
        self.assertEqual(payload.get("Result"), "SATISFIABLE")
        atoms = []
        for call in payload.get("Call") or []:
            for witness in call.get("Witnesses") or []:
                atoms.extend(_atom_from_text(token) for token in witness.get("Value") or [])
        graph = _graph_from_symbols(atoms)
        self.assertTrue(graph_keys_are_accessible(graph))

    def test_python_checker_rejects_three_cycle(self):
        parent = {
            "start": "start",
            "color_lock(2)": "start",
            "color_key(1)": "color_lock(2)",
            "color_lock(3)": "start",
            "color_key(2)": "color_lock(3)",
            "color_lock(1)": "start",
            "color_key(3)": "color_lock(1)",
            "socket": "start",
            "exit": "socket",
        }
        needed = [
            ("color_key(1)", "color_lock(1)"),
            ("color_key(2)", "color_lock(2)"),
            ("color_key(3)", "color_lock(3)"),
            ("socket", "exit"),
        ]
        locks = ["color_lock(1)", "color_lock(2)", "color_lock(3)", "socket"]
        self.assertFalse(mission_keys_are_accessible(
            parent_by_child=parent, needed_for=needed, lock_nodes=locks,
        ))

    def test_procedural_conditions_pass_checker(self):
        import random
        for control, optional, allow_empty in (
            (None, 0, False),
            ("short_spine", 0, False),
            ("long_spine", 0, False),
            (None, 2, False),
            (None, 0, True),
        ):
            graph, _attempts = sample_asp_like_graph(
                random.Random(1), control=control, n_optional=optional,
                allow_empty_dead_ends=allow_empty,
            )
            nodes, parent, _start, _exit, needed = graph
            locks = [name for name in nodes if "lock" in name or name == "socket"]
            self.assertTrue(mission_keys_are_accessible(
                parent_by_child=parent, needed_for=needed, lock_nodes=locks,
            ))


if __name__ == "__main__":
    unittest.main()
