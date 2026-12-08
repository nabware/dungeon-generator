# An End-to-End System for Generating Chip’s Challenge–Style Dungeons

A culminating experience submitted to the faculty of San Francisco State University in partial fulfillment of the requirements for the degree Master of Science in Computer Science.

- **Author:** Nabeel Rana
- **Course:** CSC 895
- **Semester:** Fall 2026
- **Committee:** Timothy Sun (chair), Akila de Silva

This Markdown file is the working draft of the project report. Preview it in Cursor. Before submission, copy finished sections into the SFSU Masters Thesis and Creative Work Word template. The previous architecture-first draft is preserved as `CSC895_Project_Report_pre_system_reframe.md`. Source chapters `04`–`08` and all study outputs under `outputs/` are unchanged.

**Draft status**

| Section | Status |
| --- | --- |
| Abstract | Revised (system-led) |
| Introduction and contributions | Revised |
| System overview and pipeline | Revised |
| Progression graphs and solvers | Drafted |
| Graph generation (ASP and matched procedural) | Drafted |
| Packing, DAT export, Tile World | Drafted |
| Generated-map demonstration | New |
| Evaluation (shared-space comparison) | Revised from 8k study |
| Conclusion | Revised |
| References | Partial |

---

## Abstract

This project presents an end-to-end system for generating Chip’s Challenge–style dungeon levels. The system builds a progression graph with keys, locks, chips, a chip socket, and an exit; checks that the graph is solvable and free of softlocks; embeds the graph as rooms on a fixed 32×32 board; and exports a Microsoft-rules DAT file that Tile World can load. Design goals are reproducibility, constraint-aware progression, and a closed loop from abstract graph to playable map and back through inventory-aware solvers.

Two graph generators share one legal output space after an alignment of pickup-placement and spine-band rules: an answer-set program (ASP) solved with Clingo, and a matched procedural sampler that uses the same inventory ranges and acceptance checks. An 8,000-graph study (1,000 graphs per generator under four conditions) shows that equal rules do not imply equal sampling distributions. ASP graphs are typically smaller, with longer spines and higher mission and map linearity; generation cost favors the procedural sampler in three conditions and strongly favors ASP under the long-spine band. That comparison evaluates how the generators occupy the shared space. It is not a claim that either method produces more enjoyable levels: there was no player study.

A separate bounded demonstration packs and solves 100 graphs drawn from the shared-space sample (up to 25 per condition). Fifty-four packed; every packed map was solved by both the room and tile solvers with no dead-end states. Representative packed examples illustrate key, lock, chip, socket, exit, and branch structure. Packing rates from earlier, pre-alignment samples are not used as evidence for the matched-generator comparison.

---

## Acknowledgements

<!-- Optional. Brief thanks to advisor, committee, and others. -->

---

## Contents

1. [Introduction](#1-introduction)
2. [Design Goals and Contributions](#2-design-goals-and-contributions)
3. [System Overview](#3-system-overview)
4. [Progression Graphs and Solvability](#4-progression-graphs-and-solvability)
5. [Generating Progression Graphs](#5-generating-progression-graphs)
6. [Embedding, Export, and Playable Validation](#6-embedding-export-and-playable-validation)
7. [Generated Map Examples](#7-generated-map-examples)
8. [Evaluating Generator Distributions](#8-evaluating-generator-distributions)
9. [Conclusion](#9-conclusion)
10. [References](#references)
11. [Appendix A. Supporting Evaluation Plots](#appendix-a-supporting-evaluation-plots)
12. [Appendix B. Pack–Solve Demonstration Record](#appendix-b-packsolve-demonstration-record)
13. [Appendix C. Reproducibility Notes](#appendix-c-reproducibility-notes)

### List of Figures

| Figure | Caption |
| --- | --- |
| 1 | End-to-end pipeline from progression graph to playable export |
| 2 | Chip’s Challenge 1 Level 1 map with sprite legend |
| 3 | Progression graph for sample `asp/natural/1` |
| 4 | Packed dungeon map for sample `asp/natural/1` |
| 5 | Detail crop of the map in Figure 4 |
| 6 | Progression graph for sample `asp/long_spine/2` |
| 7 | Packed dungeon map for sample `asp/long_spine/2` |
| 8 | Progression graph for sample `procedural/short_spine/3` |
| 9 | Packed dungeon map for sample `procedural/short_spine/3` |
| 10 | Progression graph for sample `asp/optional_rooms/6` |
| 11 | Packed dungeon map for sample `asp/optional_rooms/6` |
| 12a | Mission×map heatmaps (natural and short-spine conditions) |
| 12b | Mission×map heatmaps (long-spine and optional-room conditions) |
| 13 | Mission-linearity distributions |
| 14a | Sequential generation-time distributions (n = 200 per cell) |
| 14b | Main-run generation-time distributions (6 workers; n = 1,000 per cell) |
| 15a | Graph-solver reachable-state distributions |
| 15b | Graph-solver shortest-solution distributions |
| 15c | Graph-solver size/inventory-adjusted ASP–procedural summaries |

### List of Tables

| Table | Caption |
| --- | --- |
| 1 | Pipeline stages and primary modules |
| 2 | Shared acceptance rules for both generators |
| 3 | Median structural metrics (shared-space study) |
| 4 | Sequential generation-time medians |
| 5 | Pack–solve demonstration counts by cell |

---

## 1. Introduction

Procedural dungeon tools often produce connected layouts. Connectivity alone does not create a puzzle. Keys, locks, collectible chips, and a chip socket make the legal next move depend on player inventory, not only on location. Chip’s Challenge 1 supplies a concrete setting for that problem: every level is a 32×32 tile map, community tools understand the Microsoft DAT format, and Tile World can play exported levels under MS rules.

This report’s main subject is an implemented system that treats Chip’s Challenge–style dungeons as progression graphs and carries those graphs through to playable maps. The pipeline (i) samples or solves for a rooted tree with `needed_for` mission dependencies, (ii) checks softlocks and graph-level solvability, (iii) packs node rectangles onto the 32×32 board with bridges and gate tiles, (iv) rebuilds tile and gated-room graphs from the realized map, (v) searches inventory-aware state spaces, and (vi) writes DAT/DAC files for Tile World.

A second, supporting question asks how two generators behave when they are restricted to the same legal graph space: an ASP encoding searched by Clingo, and a matched procedural sampler. After aligning pickup-placement and spine-band rules, both generators can produce every graph the other accepts in the 8,000-graph study, yet their output distributions still differ. That comparison evaluates sampling behavior inside the system. It does not redefine the project as a bake-off between solvers, and it does not assert player-facing quality.

Section 2 states design goals and contributions. Sections 3–6 describe the system. Section 7 shows packed maps from the shared-space sample. Section 8 reports the distribution and timing evaluation. Section 9 concludes.

---

## 2. Design Goals and Contributions

### 2.1 Design Goals

1. **Progression first.** Generate an explicit graph of rooms, pickups, and gates before assigning geometry.
2. **Closed validation.** Check the graph, embed it, then re-check the map with solvers rebuilt from tiles—not from the original tree alone.
3. **Playable export.** Emit files a standard Chip’s Challenge engine can load.
4. **Comparable generators.** When comparing ASP and procedural sampling, hold the legal space fixed so differences are attributed to sampling, not to mismatched rules.
5. **Honest evaluation.** Report distributions, costs, and caveats; do not claim fun or quality without a player study.

### 2.2 Contributions

1. **An end-to-end Chip’s Challenge dungeon system** that creates progression graphs, checks and solves them, embeds them in a 32×32 board, and exports playable levels.
2. **A shared representation** (`leads_to` tree plus `needed_for` dependencies) used by generators, metrics, packing, and graph-level search.
3. **Inventory-aware tile and room solvers** that measure solvability, shortest solutions, reachable states, and dead ends on realized maps.
4. **A matched ASP-versus-procedural evaluation** on a shared legal space (8,000 graphs) that documents distribution and cost differences under four conditions.
5. **A bounded packing demonstration** on shared-space graphs that shows concrete maps for selected validated samples, without treating packing rates as a new statistical comparison.

---

## 3. System Overview

Figure 1 is the pipeline. Either the ASP generator or the matched procedural sampler produces a progression graph. The system then checks the graph, packs rooms onto the 32×32 board, reads room boundaries and tile contents from the completed map, validates the realized level with inventory-aware search, and exports playable DAT/DAC files.

![End-to-end pipeline](figures/refresh/fig01_pipeline.png)

*Figure 1. End-to-end pipeline. ASP or matched procedural generation produces a progression graph; the graph is checked, packed onto a 32×32 board, read back as rooms and tiles for validation, solved on the realized map, and exported as MS-rules DAT and Tile World DAC. Source: `figures/refresh/fig01_pipeline.svg`.*

**Table 1. Pipeline stages and primary modules**

| Stage | Role | Primary code |
| --- | --- | --- |
| Graph generation | ASP or matched procedural sample | `level_toolkit/cc_dungeon.lp`, `asp_generator.py`, `asp_like_random.py` |
| Graph check | Softlock / shared-space legality; graph BFS | `graph_solver.py`, shared-space checker |
| Packing | Rectangles, bridges, items on 32×32 | `realize_asp_graph`, `place_tree_rooms` |
| Map solvers | Tile BFS and gated-room BFS | `solver.py` |
| Render / export | PNG; MS DAT and Tile World DAC | `level_renderer.py`, `dat_writer.py` |

*Table 1. Stages of the implemented system. Official DAT levels can also enter through `dat_parser.py` and share the same solvers and renderer.*

Only a modeled subset of Chip’s Challenge is used: walls and hazards as blockers; chips; blue/red/yellow/green keys and locks; the socket; and the exit. Monsters, ice, force floors, teleports, traps, and cloners are out of scope. Generated levels use that subset so solvers and exporters stay consistent.

Figure 2 shows Chip’s Challenge 1 Level 1 (“Lesson 1”) with the tile sprites used later in this report: the player, chips, colored keys and locks, the chip socket, and the exit. The figure is a real level map, not a schematic, and it introduces the vocabulary the generators and solvers reuse.

![Chip’s Challenge Level 1](figures/refresh/fig02_chips_challenge_level1.png)

*Figure 2. Chip’s Challenge 1, Level 1 (“Lesson 1”), with a labeled sprite legend. The cropped view highlights the playable rooms; the inset shows the full 32×32 board. Map and tile sprites from the Chip’s Challenge Wiki (Lesson 1 and Tile pages; https://wiki.bitbusters.club/Lesson_1 and https://wiki.bitbusters.club/Tile). Pixel art is scaled with nearest-neighbor filtering.*

---

## 4. Progression Graphs and Solvability

### 4.1 Generation Representation

A dungeon begins as a rooted tree. Edges `leads_to(parent, child)` are intended corridors. Facts `needed_for(item, gate)` record mission order: each colored key opens its lock; chips are required by the socket; the socket is required for the exit; a green key, when present, opens every green lock without being consumed. The exit is a leaf whose only parent is the socket. Gates are never adjacent. Under default rules, leaves are pickups or the exit (optional-room controls add designated empty leaves).

Structural metrics used later follow Smith, Padget, and Vidler (2018) as adapted to this domain:

- **Mission linearity:** fraction of nodes on the unique start–exit path (the spine).
- **Map linearity:** how rarely non-leaves have multiple children.
- **Path redundancy:** fraction of nodes outside the exit-mission closure (ancestors of the exit, plus `needed_for` sources and their ancestors).

Leniency is omitted: the model has no combat hazards, and counting locks as “dangerous” would restate mission structure.

### 4.2 Graph-Level and Map-Level Search

Before packing, a graph solver searches node transitions under inventory rules and reports solvability, reachable states, shortest length, and dead ends. After packing, two map solvers run on the realized level. The **tile solver** expands four-neighbor moves on the 32×32 grid. The **room solver** floods open floor into rooms separated by lock and socket tiles, then searches gate crossings. Both are unweighted BFS over explicit state tuples (location, chips remaining, keys, collected mask, opened gates). A level is solvable when a winning state is reached. Dead-end counts ask whether every reachable state can still win—a separate outcome from solvability.

Packing can merge generation nodes into one flood room, so a long spine need not become a long gate sequence. That is why map solvers are authoritative for playable levels, while graph metrics remain the right axes for generator distribution.

---

## 5. Generating Progression Graphs

Both generators aim at the same inventory ranges and structural rules (Table 2). Neither assigns coordinates; packing is later.

**Table 2. Shared acceptance rules**

| Element | Rule |
| --- | --- |
| Start, exit, socket | Always present; exit is a leaf under the socket |
| Empty rooms | 6–15 |
| Chips | 3–10, each `needed_for` the socket |
| Colored locks | 1–3, each with one matching key |
| Green key | Optional; 1–3 green locks when present |
| Adjacent gates | Forbidden |
| Side rooms | At most 4 nodes outside the exit mission |
| Softlocks | Required items not behind their own gates; no lock-dependency cycles |

*Table 2. Rules shared by the ASP program and the matched procedural sampler in the aligned study (`shared_pickups=1`, `shared_space=True`).*

### 5.1 ASP Generator

The ASP program (`cc_dungeon.lp`) follows the dungeon-graph style of Smith, Padget, and Vidler (2018), with Chip’s Challenge vocabulary. Choice rules select which rooms, chips, and locks exist; `leads_to` builds a tree; integrity constraints enforce exit/socket structure, non-adjacent gates, leaf rules, side-room caps, softlock prevention, and optional spine bands. Each sample is a fresh one-model Clingo 5.4 call with a randomized default sign and a numeric seed. Atoms become the Python generation graph used by the rest of the toolkit.

### 5.2 Matched Procedural Generator

The matched procedural sampler (`asp_like_random.py`) draws inventory counts from the same ranges, attaches nodes by uniform parent choices among legal parents, repairs dead ends, and rejects constructions that fail side-room, softlock, or spine-band checks. In shared-space mode it uses the same parent-class table as ASP and the same spine acceptance bands, so comparison is not confounded by dedicated short/long-spine constructors from earlier work.

### 5.3 Alignment of the Legal Space

An audit of earlier samples found two mismatches: ASP could place pickups over rooms, locks, or the socket, while the procedural sampler kept pickups as leaves; and procedural spine steering used dedicated constructors that did not cover the same bands as ASP constraints. The shared-space study restricts both generators to the shared pickup subset and the same spine bands. Validation on all 8,000 graphs includes signature recomputation, shared-space checking, metric recomputation, graph solving, ASP pinning of procedural graphs, and procedural constructor replay of both generators’ graphs. Details live in `outputs/shared_space_comparison/methodology.md`.

---

## 6. Embedding, Export, and Playable Validation

### 6.1 Packing

Embedding turns each graph node into a rectangle on a wall-filled 32×32 grid with a one-tile border. Typical sizes: exit 1×1; socket, lock, and key 2×2; start 3×3; empty rooms and chips 2–4 on each side. Placement walks the tree from the start, seating each child on a parent side with a one-tile gap and overlapping span so a single bridge cell can connect them. Each graph receives up to 80 placement attempts. Failure is geometric; it is not recorded as an unsolvable level.

Locks and the socket are placed on bridges. Chips and keys sit on open cells inside their rectangles. The chip requirement equals the number of chips placed.

### 6.2 Export and External Check

`dat_writer.py` encodes the in-memory level as an MSCC DAT file and a Tile World `.dac` descriptor (MS rules). Empty trap, cloner, and monster lists keep the file valid without claiming unsupported mechanics. Opening the set in Tile World checks file compatibility. Computational solvability remains the job of the BFS solvers.

### 6.3 Relation to the Generator Comparison

The 8,000-graph shared-space study intentionally omits packing. Earlier packing runs on pre-alignment graphs (`outputs/final_paired_pipeline/`) are secondary validation of the packer only. They are **not** evidence for ASP-versus-matched-procedural differences under the shared legal space.

---

## 7. Generated Map Examples

This section is a demonstration, not a statistical packing study. One hundred graphs were taken from the shared-space sample—slots 1–13 for ASP and 1–12 for procedural in each of the four conditions—and offered to the existing packer (80 attempts) and to both map solvers. **54 of 100 packed.** Every packed level was solved by the room solver and the tile solver, with **0 dead-end states** and every reachable state still able to win. Sample IDs below refer to `generator/condition/slot` in `outputs/shared_space_comparison/main/graphs.jsonl`. Artifacts and the full demo table are under `outputs/shared_space_pack_demo/`.

### 7.1 Graph-to-Dungeon Walkthrough (`asp/natural/1`)

Sample **`asp/natural/1`** packed on attempt 2 and solved at both resolutions (46 room states, 8,896 tile states). Figures 3–5 show its progression graph, packed map, and a detail crop as **separate** figures so each can be read at full page width. The progression graph has 21 nodes. The start–exit spine is:

start → room 1 → blue lock → room 13 → room 2 → room 12 → green lock 3 → room 8 → socket → exit

(length 10). Four chips are each `needed_for` the socket. A blue key opens the blue lock on the spine; a red key opens a red lock on a side branch; a reusable green key opens three green locks (one on the spine, two off-spine). In Figure 3, solid arrows are room connections (`leads_to`); dashed arrows are key→lock requirements (`needed_for`); matching keys and locks share a color; lock nodes use a double outline. Figure 4 is the corresponding packed 32×32 map (content crop); Figure 5 enlarges an interesting region of that same map.

![Progression graph asp/natural/1](figures/refresh/fig03_asp_natural_1.png)

*Figure 3. Progression graph for shared-space sample `asp/natural/1`. Solid arrows are room connections; dashed arrows are key→lock requirements. Lock nodes have a double outline. This graph corresponds to the packed map in Figure 4. Source: `figures/refresh/fig03_asp_natural_1.svg`.*

![Packed map asp/natural/1](figures/examples/asp_natural_1_map.png)

*Figure 4. Packed dungeon map for sample `asp/natural/1` (content crop of the 32×32 board). Pixel-art tiles are rendered and scaled with nearest-neighbor filtering. This map realizes the progression graph in Figure 3. Confirmed packed and solved in the demonstration run.*

![Detail crop asp/natural/1](figures/examples/asp_natural_1_map_detail.png)

*Figure 5. Detail crop of the map in Figure 4 (sample `asp/natural/1`), enlarged with nearest-neighbor scaling so locks, chips, and keys remain crisp.*

### 7.2 Further Examples Across Conditions

Figures 6–11 show three further validated samples as **separate graph and map figures**. They were chosen for distinct structure, not to rank generators. A fifth validated sample, **`procedural/natural/1`**, is recorded in `outputs/shared_space_pack_demo/selected_examples.json` (high-resolution map and SVG graph are under `figures/examples/` but are not repeated in the main text).

#### `asp/long_spine/2`

Spine length 10, mission linearity 0.714, one blue key/lock, three chips; a compact long corridor of rooms. Figure 6 is the graph; Figure 7 is the corresponding map.

![Progression graph asp/long_spine/2](figures/refresh/fig06_asp_long_spine_2.png)

*Figure 6. Progression graph for sample `asp/long_spine/2`. Solid arrows are room connections; dashed arrows are key→lock requirements; lock nodes have a double outline. Corresponds to the packed map in Figure 7.*

![Packed map asp/long_spine/2](figures/examples/asp_long_spine_2_map.png)

*Figure 7. Packed dungeon map for sample `asp/long_spine/2`. Realizes the graph in Figure 6. Packed and solved in the demonstration run.*

#### `procedural/short_spine/3`

Spine length 3 (start–socket–exit), nine chips and two locks hanging off a bushy tree. Figure 8 is the graph; Figure 9 is the corresponding map.

![Progression graph procedural/short_spine/3](figures/refresh/fig08_procedural_short_spine_3.png)

*Figure 8. Progression graph for sample `procedural/short_spine/3`. Solid arrows are room connections; dashed arrows are key→lock requirements; lock nodes have a double outline. Corresponds to the packed map in Figure 9.*

![Packed map procedural/short_spine/3](figures/examples/procedural_short_spine_3_map.png)

*Figure 9. Packed dungeon map for sample `procedural/short_spine/3`. Realizes the graph in Figure 8. Packed and solved in the demonstration run.*

#### `asp/optional_rooms/6`

Two optional rooms, path redundancy 0.250, yellow key/lock off the main chip path. Figure 10 is the graph; Figure 11 is the corresponding map.

![Progression graph asp/optional_rooms/6](figures/refresh/fig10_asp_optional_rooms_6.png)

*Figure 10. Progression graph for sample `asp/optional_rooms/6`. Solid arrows are room connections; dashed arrows are key→lock requirements; lock nodes have a double outline. Corresponds to the packed map in Figure 11. Optional-room nodes are labeled optional 1 and optional 2.*

![Packed map asp/optional_rooms/6](figures/examples/asp_optional_rooms_6_map.png)

*Figure 11. Packed dungeon map for sample `asp/optional_rooms/6`. Realizes the graph in Figure 10. Packed and solved in the demonstration run.*

These maps show that aligned graphs can be realized with the current packer without changing system rules. Packing is still attempt-limited geometry: 46 of 100 graphs in the demo did not pack within 80 attempts. Improving layout success is future work, not a result claimed against either generator here.

---

## 8. Evaluating Generator Distributions

This section summarizes the shared legal-space study. Full methodology, tables, and figure sources are in `outputs/shared_space_comparison/`. Both generators use the aligned rules of Section 5. Each of four conditions has 1,000 accepted graphs per generator (8,000 total). Conditions: **natural** (default bounds); **short spine** (spine ≤ 5); **long spine** (spine ≥ 10); **optional rooms** (exactly two optional empty leaves).

### 8.1 How to Read the Comparison

The question is not “which generator is better,” but “given one legal space, do the two samplers occupy it the same way?” Kolmogorov–Smirnov distances and bootstrap intervals quantify distribution gaps. Attempt counts are different units (one Clingo call versus one procedural construction) and are reported separately from wall-clock time. Sequential timings on an idle machine are used for cost claims; parallel main-run times are load-sensitive.

### 8.2 Structural Distributions

**Table 3. Median structural metrics (95% bootstrap intervals), n = 1,000 per cell**

| Metric | Condition | ASP | Procedural |
| --- | --- | ---: | ---: |
| Mission linearity | natural | 0.357 [0.350, 0.368] | 0.227 [0.227, 0.238] |
| | short spine | 0.235 [0.227, 0.238] | 0.200 [0.192, 0.200] |
| | long spine | 0.556 [0.550, 0.556] | 0.400 [0.400, 0.407] |
| | optional rooms | 0.286 [0.278, 0.296] | 0.208 [0.207, 0.214] |
| Map linearity | natural | 0.818 [0.808, 0.818] | 0.743 [0.733, 0.750] |
| Generation nodes | natural | 20 [19, 20] | 23 [22, 23] |
| | long spine | 19 [19, 19] | 25 [25, 25] |
| Path redundancy | optional rooms | 0.174 [0.174, 0.174] | 0.091 [0.087, 0.095] |

*Table 3. Selected medians from the shared-space study. ASP graphs are typically smaller with higher mission and map linearity. Path redundancy is 0 outside the optional-room condition.*

In every condition, ASP places more mass toward higher mission linearity and often higher map linearity. Procedural samples concentrate in a tighter region of the plane. Under the long-spine band, ASP more often puts every empty room on the spine and reaches longer spines; procedural acceptance favors larger graphs that still meet the band. Under optional rooms, ASP more often hits the side-room cap of four non-mission nodes. Canonical structure counts show nearly all graphs are unique within a cell, and no structure is shared across generators in the same condition.

Figures 12a and 12b make the occupancy difference visible. Left and center columns are density heatmaps (share of each panel’s 1,000 graphs per bin). The right column is ASP minus procedural with a diverging scale **centered at zero (parity)**: red means ASP puts relatively more graphs in that bin; blue means procedural does; near-white means similar share. The four conditions are split across two figures so labels remain readable at page width.

![Mission-map heatmaps natural and short spine](figures/refresh/fig12a_mission_map_heatmap.png)

*Figure 12a. Mission linearity (x) against map linearity (y) for the natural and short-spine conditions (shared-space study; n = 1,000 graphs per generator and condition). Left and center: density heatmaps. Right: ASP − procedural difference centered at zero.*

![Mission-map heatmaps long spine and optional](figures/refresh/fig12b_mission_map_heatmap.png)

*Figure 12b. Mission linearity (x) against map linearity (y) for the long-spine and optional-room conditions. Same construction as Figure 12a. Takeaway across Figures 12a–12b: even with identical legal rules, ASP and the matched procedural sampler concentrate in different regions of the plane.*

### 8.3 Generation Cost

**Table 4. Sequential wall-time medians (ms), n = 200 per cell**

| Condition | ASP | Procedural | ASP / procedural |
| --- | ---: | ---: | ---: |
| natural | 51.4 [45.7, 59.3] | 11.6 [9.8, 14.2] | 4.4 [3.5, 5.5] |
| short spine | 53.5 [47.4, 57.5] | 17.3 [15.2, 23.2] | 3.1 [2.3, 3.6] |
| long spine | 64.7 [59.8, 73.5] | 5,913 [4,446, 7,901] | 0.011 [0.008, 0.015] |
| optional rooms | 48.2 [42.6, 58.8] | 9.7 [7.8, 12.1] | 4.9 [3.8, 6.7] |

*Table 4. One-process timings on an idle machine. Procedural is faster in three conditions; ASP is far faster under the long-spine band, where procedural rejection sampling needs a median of 18,194 constructions per accepted graph.*

ASP paid a floor of roughly 28–39 ms at the 10th percentile (process start and grounding). Outside long spine, procedural has a long lower tail of quick accepts. Caveats: attempt units differ; ASP times include process overhead; the procedural long-spine cost is the price of using the general constructor that matches ASP’s legal choices. Generation-time distributions for the sequential sample (n = 200 per cell) and the six-worker main run (n = 1,000 per cell) appear as Figures 14a and 14b in Appendix A.

### 8.4 Graph-Solver Workload (Saved Fields)

Using only solver fields saved with the 8,000 graphs (no re-pack), ASP graphs need fewer reachable states and shorter solutions before adjusting for inventory. After matching size and inventory composition, the state-count gap shrinks or reverses in most conditions, while ASP’s shortest solutions remain a few transitions shorter. Chip count drives much of the unadjusted state gap. Unadjusted “ASP is several times lighter” claims should not be quoted without that composition caveat. Supporting plots are Figures 15a–15c in Appendix A.

### 8.5 What This Evaluation Does Not Claim

- It does not claim that ASP or procedural levels are more fun or higher quality.
- It does not use pre-alignment packing success rates as evidence about the matched generators.
- It does not prove the generators have identical complete supports—only that the sampled graphs pass bidirectional membership checks.
- Equal rules do not imply equal output; at most one sampler could be uniform over the shared space, and this study does not test which.

---

## 9. Conclusion

The central contribution of this project is a working end-to-end system for Chip’s Challenge–style dungeon generation: progression graphs with keys, locks, chips, socket, and exit; graph and map solvers; 32×32 packing; and playable DAT export. Design goals emphasize constraint-aware progression, closed validation, and reproducible artifacts.

The ASP-versus-matched-procedural comparison supports evaluation of that system. Inside one aligned legal space, the two generators still sample differently—ASP toward smaller, more linear missions; procedural toward larger, bushier trees—and their costs trade places under the long-spine band. A bounded packing demonstration on shared-space graphs produced concrete, solver-validated maps for selected sample IDs, showing the pipeline from graph to dungeon without treating packing as a new bake-off.

Remaining limitations include attempt-limited packing, a restricted Chip’s Challenge ruleset, graph-level membership checks that do not exhaustively prove identical supports, and the absence of a player study. Natural next steps are a packing-aware layout pass on the full shared-space sample, richer mechanics inside the same pipeline, and—if quality claims are desired—a controlled human evaluation.

---

## References

Chip’s Challenge Wiki. n.d. “DAT.” https://wiki.bitbusters.club/DAT.

Chip’s Challenge Wiki. n.d. “Lesson 1.” https://wiki.bitbusters.club/Lesson_1.

Chip’s Challenge Wiki. n.d. “Tile.” https://wiki.bitbusters.club/Tile.

Rana, Nabeel. 2026. *Proposal for Culminating Experience: Procedural Dungeon Analysis and Generation Using Graph Algorithms.* San Francisco State University.

Smith, A. M., and J. Whitehead. 2010. “Analyzing the Expressive Range of a Level Generator.” In *Proceedings of the 2010 Workshop on Procedural Content Generation in Games*.

Smith, T., J. Padget, and A. Vidler. 2018. “Graph-Based Generation of Action-Adventure Dungeon Levels Using Answer Set Programming.” In *Proceedings of the 13th International Conference on the Foundations of Digital Games*.

---

## Appendix A. Supporting Evaluation Plots

Specialized distribution and solver plots support Section 8. Mission×map heatmaps appear in the main text as Figures 12a–12b; the figures below cover mission linearity, generation time, and graph-solver workload.

![Mission linearity distributions](figures/refresh/fig13_mission_linearity.png)

*Figure 13. Mission-linearity histograms and ECDFs with 95% DKW bands (shared-space study; n = 1,000 graphs per generator and condition). Medians marked at cumulative share 0.5. Source: `figures/refresh/fig13_mission_linearity.svg`.*

![Sequential generation time](figures/refresh/fig14a_generation_time_sequential.png)

*Figure 14a. Sequential generation-time distributions (one process on an idle machine; n = 200 graphs per generator and condition). ECDFs with 95% DKW bands; median markers with 95% bootstrap intervals. Note the procedural long-spine scale.*

![Six-worker generation time](figures/refresh/fig14b_generation_time_six_worker.png)

*Figure 14b. Main-run generation-time distributions (6 worker processes; n = 1,000 graphs per generator and condition). Same construction as Figure 14a on the main shared-space sample.*

![Reachable states](figures/refresh/fig15a_reachable_states.png)

*Figure 15a. Graph-solver reachable-state distributions from saved 8k fields (n = 1,000 graphs per generator and condition). ECDFs with 95% DKW bands; median markers with 95% bootstrap intervals.*

![Shortest solution](figures/refresh/fig15b_shortest_solution.png)

*Figure 15b. Graph-solver shortest-solution distributions (node transitions) from the same saved fields. Same construction as Figure 15a.*

![Adjusted solver summaries](figures/refresh/fig15c_adjusted_summaries.png)

*Figure 15c. ASP compared with procedural before and after adjusting for graph size and inventory (reachable-state geometric-mean ratios and shortest-solution differences). See `outputs/shared_space_comparison/solver_workload/recommendation.md` for composition-adjusted interpretation.*

Additional spine-length, optional-room redundancy, and quantile-difference figures remain available as SVG/PDF/PNG under `report/figures/fig_eval_*.{svg,pdf,png}` (copied from `outputs/shared_space_comparison/figures/`).

---

## Appendix B. Pack–Solve Demonstration Record

Source graphs: `outputs/shared_space_comparison/main/graphs.jsonl`  
Demo outputs: `outputs/shared_space_pack_demo/`  
Selection: ASP slots 1–13 and procedural slots 1–12 in each of natural, short_spine, long_spine, optional_rooms (100 graphs).  
Packer: existing `realize_asp_graph`, 80 attempts, placement seed `seed + 17_000_000`.  
Solvers: room BFS and tile BFS (tile worker time cap 120 s).

**Table 5. Demonstration counts by cell**

| Cell | Offered | Packed | Room solved | Tile solved |
| --- | ---: | ---: | ---: | ---: |
| asp/natural | 13 | 6 | 6 | 6 |
| asp/short_spine | 13 | 6 | 6 | 6 |
| asp/long_spine | 13 | 7 | 7 | 7 |
| asp/optional_rooms | 13 | 4 | 4 | 4 |
| procedural/natural | 12 | 9 | 9 | 9 |
| procedural/short_spine | 12 | 9 | 9 | 9 |
| procedural/long_spine | 12 | 6 | 6 | 6 |
| procedural/optional_rooms | 12 | 7 | 7 | 7 |
| **Total** | **100** | **54** | **54** | **54** |

*Table 5. Bounded demonstration only. Not a statistical comparison of generators. All packed maps had 0 room and tile dead ends in this run.*

Displayed sample IDs (all packed and solved): `asp/natural/1`, `asp/long_spine/2`, `procedural/short_spine/3`, `asp/optional_rooms/6`, `procedural/natural/1`.

---

## Appendix C. Reproducibility Notes

- **Do not regenerate the 8,000-graph study** to revise this draft; use saved `graphs.csv` / `graphs.jsonl` and published tables.
- Shared-space sampling: `outputs/shared_space_comparison/sample_shared.py`.
- Pack demonstration: `outputs/shared_space_pack_demo/run_pack_demo.py` (reads saved JSONL; does not call Clingo).
- Example figures: `outputs/shared_space_pack_demo/render_examples.py`.
- Clarified heatmap: `report/build_evaluation_figures.py`.
- Previous report draft: `report/CSC895_Project_Report_pre_system_reframe.md`.
- Chapter sources retained: `report/04_solvability_analysis.md` … `report/08_results.md` (pre-shared-space narrative in places; prefer Section 8 of this file for aligned numbers).
