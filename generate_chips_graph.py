#!/usr/bin/env python3
"""Generate one chips-only graph from each new generator."""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from level_toolkit.chips_asp import solve_chips_graph
from level_toolkit.chips_graph import ChipsGraph, validate_chips_graph
from level_toolkit.chips_procedural import generate_chips_graph

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "outputs" / "chips_graphs"


def _summary(graph: ChipsGraph) -> dict:
    children: dict[str, int] = {}
    parent = {child: source for source, child in graph.leads_to if source != child}
    for source, child in graph.leads_to:
        if source != child:
            children[source] = children.get(source, 0) + 1
    node = "exit"
    spine = 0
    seen: set[str] = set()
    while node not in seen:
        seen.add(node)
        spine += 1
        if node == "start":
            break
        node = parent[node]
    leaves = sum(1 for name in graph.nodes if children.get(name, 0) == 0 and name != "start")
    return {
        "nodes": graph.n_nodes,
        "chips": graph.n_chips,
        "empty_rooms": sum(1 for name in graph.nodes if name.startswith("empty_room(")),
        "spine": spine,
        "leaves": leaves,
        "max_children": max(children.values()) if children else 0,
    }


def _write(path: Path, graph: ChipsGraph, summary: dict, seconds: float) -> None:
    payload = {
        "seconds": seconds,
        "summary": summary,
        "nodes": list(graph.nodes),
        "leads_to": [list(edge) for edge in graph.leads_to],
        "needed_for": [list(edge) for edge in graph.needed_for],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one 100-node chips-only graph from each generator.")
    parser.add_argument("--nodes", type=int, default=100)
    parser.add_argument("--chips", type=int, default=10)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    started = time.perf_counter()
    asp, _clock = solve_chips_graph(seed=args.seed, n_nodes=args.nodes, n_chips=args.chips)
    asp_seconds = time.perf_counter() - started
    validate_chips_graph(asp, n_nodes=args.nodes, n_chips=args.chips)

    started = time.perf_counter()
    procedural = generate_chips_graph(random.Random(args.seed), n_nodes=args.nodes, n_chips=args.chips)
    procedural_seconds = time.perf_counter() - started
    validate_chips_graph(procedural, n_nodes=args.nodes, n_chips=args.chips)

    asp_summary = _summary(asp)
    procedural_summary = _summary(procedural)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    _write(OUT_DIR / "asp_100.json", asp, asp_summary, asp_seconds)
    _write(OUT_DIR / "procedural_100.json", procedural, procedural_summary, procedural_seconds)

    print(
        f"ASP: {asp_summary['nodes']} nodes, {asp_summary['chips']} chips, "
        f"{asp_summary['empty_rooms']} empty, spine {asp_summary['spine']}, "
        f"leaves {asp_summary['leaves']}, {asp_seconds:.3f}s"
    )
    print(
        f"Procedural: {procedural_summary['nodes']} nodes, {procedural_summary['chips']} chips, "
        f"{procedural_summary['empty_rooms']} empty, spine {procedural_summary['spine']}, "
        f"leaves {procedural_summary['leaves']}, {procedural_seconds:.3f}s"
    )
    print("Both graphs passed the chips rules.")


if __name__ == "__main__":
    main()
