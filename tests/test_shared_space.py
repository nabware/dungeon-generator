"""Shared legal output space for the ASP and procedural thesis generators."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import random
import subprocess
import unittest
from pathlib import Path

from level_toolkit.asp_generator import (
    LP_PATH as THESIS_LP,
    _atom_from_text,
    _find_clingo_executable,
    _graph_from_symbols,
)
from level_toolkit.asp_like_random import sample_asp_like_graph

ROOT = Path(__file__).resolve().parents[1]
PICKUP_PREFIXES = ("chip(", "color_key(", "green_key")


def _is_pickup(name: str) -> bool:
    return name.startswith(PICKUP_PREFIXES)


def _signature(edges) -> str:
    text = ";".join(f"{a}->{b}" for a, b in sorted(edges))
    return hashlib.sha256(text.encode()).hexdigest()


def _bad_pickup_edges(edges) -> list[tuple[str, str]]:
    return [
        (parent, child)
        for parent, child in edges
        if parent != child
        and _is_pickup(parent)
        and not _is_pickup(child)
        and not child.startswith("optional_room")
    ]


def _clingo(constants: dict[str, int], extra_text: str = "", seed: int = 1) -> dict:
    exe = _find_clingo_executable()
    if exe is None:
        raise RuntimeError("clingo was not found")
    command = [str(exe), "-n", "1", "--sign-def=rnd", "--seed", str(seed), "--time-limit=60", "--outf=2"]
    for name, value in constants.items():
        command.extend(["-c", f"{name}={value}"])
    command.append(str(THESIS_LP))
    if extra_text:
        path = ROOT / "outputs" / "shared_space_comparison" / "_force_test.lp"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(extra_text, encoding="utf-8")
        command.append(str(path))
    completed = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", timeout=90, check=False
    )
    if not completed.stdout.strip():
        raise RuntimeError(completed.stderr or "clingo produced no output")
    return json.loads(completed.stdout)


def _model_edges(payload: dict) -> list[tuple[str, str]]:
    atoms = []
    for call in payload.get("Call") or []:
        for witness in call.get("Witnesses") or []:
            atoms.extend(_atom_from_text(token) for token in witness.get("Value") or [])
    return list(_graph_from_symbols(atoms).paft)


BASE = {"diverse": 0, "all_color_locks": 0, "enforce_access": 1}


class ProceduralSharedSpaceTests(unittest.TestCase):
    def test_default_sampler_reproduces_saved_natural_graphs(self):
        path = ROOT / "outputs" / "final_expressive_range" / "natural" / "procedural.jsonl"
        saved = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()[:5]]
        rng = random.Random(10001)
        for row in saved:
            graph, _attempts = sample_asp_like_graph(rng, max_attempts=5000, rejections=[])
            edges = [(host, child) for child, host in graph[1].items()]
            self.assertEqual(_signature(edges), row["signature"])

    def test_shared_mode_keeps_pickups_off_the_socket_and_internals(self):
        rng = random.Random(3)
        for n_optional in (0, 2):
            for _ in range(25):
                graph, _attempts = sample_asp_like_graph(
                    rng, max_attempts=20000, n_optional=n_optional, shared_space=True
                )
                parent = graph[1]
                edges = [(host, child) for child, host in parent.items()]
                self.assertEqual(_bad_pickup_edges(edges), [])
                self.assertEqual([c for c, p in parent.items() if p == "socket"], ["exit"])

    def test_shared_mode_spine_bands_filter_the_general_constructor(self):
        rng = random.Random(5)
        for _ in range(10):
            graph, _attempts = sample_asp_like_graph(
                rng, max_attempts=20000, spine_max=5, shared_space=True
            )
            node, length = "exit", 1
            while node != "start":
                node = graph[1][node]
                length += 1
            self.assertLessEqual(length, 5)

    def test_shared_mode_refuses_spine_constructors(self):
        with self.assertRaises(ValueError):
            sample_asp_like_graph(random.Random(1), control="short_spine", shared_space=True)


class AspSharedSpaceTests(unittest.TestCase):
    def test_default_program_reproduces_saved_seed_one(self):
        path = ROOT / "outputs" / "final_expressive_range" / "natural" / "asp.jsonl"
        first = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        payload = _clingo({**BASE, "use_green": 1}, seed=1)
        self.assertEqual(_signature(_model_edges(payload)), first["signature"])

    def test_pickup_parent_of_empty_room_needs_the_default(self):
        force = (
            ":- not node(chip(1)).\n"
            ":- not node(empty_room(1)).\n"
            ":- not leads_to(chip(1), empty_room(1)).\n"
        )
        allowed = _clingo({**BASE, "use_green": 0}, force)
        self.assertEqual(allowed.get("Result"), "SATISFIABLE")
        barred = _clingo({**BASE, "use_green": 0, "shared_pickups": 1}, force)
        self.assertEqual(barred.get("Result"), "UNSATISFIABLE")

    def test_pickup_parent_of_optional_room_stays_legal(self):
        force = (
            ":- not node(chip(1)).\n"
            ":- not leads_to(chip(1), optional_room(1)).\n"
        )
        payload = _clingo(
            {**BASE, "use_green": 0, "shared_pickups": 1, "optional_rooms": 2}, force
        )
        self.assertEqual(payload.get("Result"), "SATISFIABLE")

    def test_shared_models_obey_the_pickup_rule(self):
        for seed in (1, 2, 3, 4):
            payload = _clingo({**BASE, "use_green": seed % 2, "shared_pickups": 1}, seed=seed)
            self.assertEqual(payload.get("Result"), "SATISFIABLE")
            self.assertEqual(_bad_pickup_edges(_model_edges(payload)), [])


def _load_checker():
    path = ROOT / "outputs" / "shared_space_comparison" / "shared_space.py"
    spec = importlib.util.spec_from_file_location("shared_space_checker", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SharedSpaceCheckerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checker = _load_checker()
        graph, _attempts = sample_asp_like_graph(
            random.Random(7), max_attempts=20000, shared_space=True
        )
        cls.nodes, cls.parent, _start, _exit, cls.needed = graph

    def _problems(self, parent, condition="natural"):
        edges = [(host, child) for child, host in parent.items()]
        return self.checker.shared_space_problems(self.nodes, edges, self.needed, condition)

    def _descendants(self, parent, root):
        found, frontier = set(), [root]
        while frontier:
            node = frontier.pop()
            for child, host in parent.items():
                if host == node and child != host and child not in found:
                    found.add(child)
                    frontier.append(child)
        return found

    def test_sampled_graph_passes(self):
        self.assertEqual(self._problems(self.parent), [])

    def test_empty_room_under_a_pickup_is_flagged(self):
        parent = dict(self.parent)
        room = next(n for n in self.nodes if n.startswith("empty_room("))
        below = self._descendants(parent, room)
        parent[room] = next(n for n in self.nodes if _is_pickup(n) and n not in below)
        self.assertTrue(any("under pickup" in p for p in self._problems(parent)))

    def test_lock_leaf_is_flagged(self):
        parent = dict(self.parent)
        lock = next(n for n in self.nodes if n.startswith("color_lock("))
        for child, host in self.parent.items():
            if host == lock:
                parent[child] = self.parent[lock]
        self.assertTrue(any("is a leaf" in p for p in self._problems(parent)))

    def test_pickup_under_the_socket_is_flagged(self):
        parent = dict(self.parent)
        leaf = next(n for n in self.nodes if _is_pickup(n) and n not in set(parent.values()))
        parent[leaf] = "socket"
        self.assertNotEqual(self._problems(parent), [])

    def test_spine_outside_the_band_is_flagged(self):
        node, spine = "exit", 1
        while node != "start":
            node = self.parent[node]
            spine += 1
        condition = "short_spine" if spine > 5 else "long_spine"
        self.assertTrue(any("spine" in p for p in self._problems(self.parent, condition)))


class CanonicalFormTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "outputs" / "shared_space_comparison" / "analyze.py"
        spec = importlib.util.spec_from_file_location("shared_space_analyze", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cls.canonical_form = staticmethod(module.canonical_form)

    def _record(self, edges):
        nodes = sorted({name for edge in edges for name in edge})
        return {"nodes": nodes, "leads_to": [list(edge) for edge in edges]}

    def test_renumbering_keeps_the_form(self):
        first = [
            ("start", "start"), ("start", "empty_room(1)"), ("empty_room(1)", "color_lock(1)"),
            ("empty_room(1)", "color_key(2)"), ("color_lock(1)", "color_lock(2)"),
            ("start", "color_key(1)"), ("start", "socket"), ("socket", "exit"),
        ]
        names = {"empty_room(1)": "empty_room(7)", "color_lock(1)": "color_lock(3)",
                 "color_key(1)": "color_key(3)", "color_lock(2)": "color_lock(1)",
                 "color_key(2)": "color_key(1)"}
        second = [(names.get(a, a), names.get(b, b)) for a, b in first]
        self.assertEqual(self.canonical_form(self._record(first)), self.canonical_form(self._record(second)))

    def test_key_lock_pairing_changes_the_form(self):
        first = [
            ("start", "start"), ("start", "color_lock(1)"), ("color_lock(1)", "color_key(2)"),
            ("start", "color_lock(2)"), ("color_lock(2)", "chip(1)"), ("start", "color_key(1)"),
            ("start", "socket"), ("socket", "exit"),
        ]
        swapped = {"color_key(1)": "color_key(2)", "color_key(2)": "color_key(1)"}
        second = [(swapped.get(a, a), swapped.get(b, b)) for a, b in first]
        self.assertNotEqual(self.canonical_form(self._record(first)), self.canonical_form(self._record(second)))


if __name__ == "__main__":
    unittest.main()
