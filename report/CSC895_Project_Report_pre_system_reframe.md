# Procedural Dungeon Analysis and Generation Using Graph Algorithms

A culminating experience submitted to the faculty of San Francisco State University in partial fulfillment of the requirements for the degree Master of Science in Computer Science.

- **Author:** Nabeel Rana
- **Course:** CSC 895
- **Semester:** Fall 2026
- **Committee:** Timothy Sun (chair), Akila de Silva

This Markdown file is the working draft of the project report. Preview it in Cursor. Before submission, copy finished sections into the SFSU Masters Thesis and Creative Work Word template.

**Draft status**

| Section | Status |
| --- | --- |
| Abstract | Drafted (implementation-focused; results still to come) |
| Acknowledgements | Not started |
| Introduction | Drafted |
| Method | Drafted |
| Chapter 1. System Architecture | Drafted |
| Chapter 2. DAT Format Implementation | Drafted |
| Chapter 3. Structural Graphs | Drafted |
| Chapter 4. Level Generation | Drafted |
| Chapter 5. State-Space Solvers | Drafted |
| Chapter 6. Rendering and Artifacts | Drafted |
| Evaluation / expressive range | Not started |
| References | Partial |

---

## Abstract

This project studies procedural dungeon generation as a graph problem. A spatially connected layout is not the same as a puzzle with meaningful constraints. Keys, locks, collectible chips, and sockets make the legal next move depend on player state, not only on location. Chip's Challenge 1 provides a fixed 32-by-32 experimental setting in which those mechanics can be represented, generated, solved, and exported as playable levels.

The software described in this report is the experimental foundation for that work. Official DAT files and generated layouts are converted into a shared in-memory level. From that object the system builds a tile graph and a gated room graph, searches an inventory-aware state space with breadth-first search at both tile and room resolution, renders a PNG, and writes Microsoft-rules DAT and DAC files for Tile World. The current generator plans a room topology first, including a backbone to a one-tile exit and an optional key-lock branch, then embeds that plan in geometry.

Later work will compare this geometry-oriented baseline with more deliberate constraint-oriented generation and will report expressive-range measurements over structural and state-space graphs. This document records the implemented model, file format, generator, and solvers so that those experiments rest on a defined system.

---

## Acknowledgements

<!-- Optional. Brief thanks to advisor, committee, and others. -->

---

## Introduction

Procedural dungeon generation can produce large numbers of game levels automatically, but a connected or even solvable spatial layout need not contain interesting constraints. If the only requirement is to walk from a start cell to a goal cell, adding rooms and corridors does not by itself create puzzle structure. Mechanics such as keys, locks, collectible requirements, and other gates introduce dependencies among actions. After those mechanics are present, the player's current state, rather than location alone, determines which moves are legal.

This project treats that distinction as a graph-algorithm problem. It uses Chip's Challenge-style levels as the experimental environment. A Chip's Challenge 1 map is always 32 tiles by 32 tiles. Community and original packs are stored in the Microsoft DAT format and can be played in Tile World under the MS ruleset. Those properties make the domain small enough to search and concrete enough to validate: a generated graph can be written back to a DAT file and opened in an existing game engine.

Two kinds of graph appear throughout the implementation. A **structural graph** represents connectivity of tiles or rooms. A **state-space graph** additionally records player state: position, remaining chips, keys held, items already collected, and gates already opened. Searching the second graph answers not only whether a level is solvable, but how large the reachable space is, how long a shortest solution is, how many shortest solutions exist, and how many reachable states are dead ends.

The implemented system is the foundation described in the departmental proposal (Rana, 2026). Official levels can be parsed from DAT files. New levels can be generated from a room topology, including chips, a socket in front of the exit, and an optional colored key-and-lock branch. Both sources become the same in-memory level object. Downstream tools then build graphs, run tile-level or room-level breadth-first search, render a PNG, and export a playable Tile World set. The remaining project work is to make logical constraints a first-class generation input and to compare that method with the current generator using structural and solver-derived metrics.

### Method

The implementation is a Python toolkit in `level_toolkit`, with command-line programs at the repository root. The in-memory level type is `ParsedLevel`: two 1,024-element tile layers, a chip requirement, a time limit, a title, and metadata. Official packs are located through `CCUP/level_data_mapping.json` and decoded by `dat_parser.py`. Generated layouts are constructed by `random_level_generator.py` without reading a DAT file. `dat_writer.py` encodes `ParsedLevel` objects into MSCC DAT files and Tile World `.dac` descriptors.

Only a subset of Chip's Challenge is modeled. The solvers treat walls, invisible walls, real blue walls, and hidden walls as blocked. Water, fire, bombs, and related hazard tiles are impassable. Collectible chips, blue/red/green/yellow keys, the four colored locks, the chip socket, the exit, and Chip's four facing tiles are the puzzle mechanics that affect search. Green keys are not consumed when a green lock is opened, matching the usual MS rule. Traps, cloners, monsters, ice, force floors, and teleport networks are outside the current model. Generated levels therefore use only the modeled subset, and empty DAT metadata chunks are written for trap links, cloner links, and monster lists so the files remain valid under MS rules.

Analysis uses two search resolutions. The tile solver expands four-neighbor moves on the 32-by-32 grid. The room solver first compresses open floor into rooms separated by lock and socket gates, then searches room-to-room transitions. Both searches are unweighted breadth-first search over an explicit state tuple. Statistics include solvability, an upper bound on state-space size, explored states, shortest path length, counts of winnable paths, and dead-end states. Artifacts are JSON graphs, `solve_stats.json`, a PNG render, and DAT/DAC files. Tile World is the external playability check.

---

## Chapter 1: System Architecture

The software is organized around one conversion into `ParsedLevel` and several consumers of that object. Nothing downstream reads DAT bytes or generator internals directly. Figure 1 in the next chapter shows the DAT-specific read and write paths. The full pipeline is broader: parse or generate, build graphs, search, render, and export.

**Table 1. Command-Line Programs**

| Program | Input | Output |
| --- | --- | --- |
| `render_level.py` | Official set id and level number | `tile_graph.json`, `room_graph.json`, PNG |
| `generate_random_level.py` | Optional seed and room-count bounds | Graphs, layout debug JSON, PNG, DAT, DAC |
| `solve_level.py` | Official level or an artifacts directory | `solve_stats.json` (and a room graph when parsing DAT) |
| `export_dat.py` | Artifacts directory or official level | DAT and DAC, with semantic or file layer packing |

*Table 1. Entry points used to exercise the implementation. Generated and official levels share the same artifact shapes whenever possible.*

**Table 2. Core Library Modules**

| Module | Role |
| --- | --- |
| `models.py` | `ParsedLevel`, `TileGraph`, `RoomGraph`, grid constants |
| `dat_parser.py` | Decode MSCC DAT bytes |
| `dat_writer.py` | Encode DAT and DAC |
| `mappings.py` | Set/level lookup and tile-sprite lookup |
| `graph_builder.py` | Tile graph and a simple wall-separated room graph |
| `solver.py` | Gated room model, tile BFS, room BFS, statistics |
| `random_level_generator.py` | Topology plan, room placement, chips, socket, optional key-lock branch |
| `level_renderer.py` | PNG composition from tile sprites |

*Table 2. Library modules under `level_toolkit`. The solver's room model is not the same object as `graph_builder.build_room_graph`; Chapter 3 explains the difference.*

### Modeled Mechanics

A level is a pair of 32-by-32 layers of tile identifiers. The player occupies one cell. A move is a step to a cardinal neighbor. The solvers reject a neighbor if either layer contains a wall or a hazard. A colored lock may be traversed only if the matching key count is positive; the lock is then marked open for later visits. A socket may be traversed only if the remaining chip count is zero. Entering a cell with an uncollected chip or key updates the inventory and a collected-item mask so the same pickup is not counted twice. The level is solved when the remaining chip count is zero and the player occupies an exit tile (tile search) or a room that contains an exit (room search).

This is a restriction of Chip's Challenge, not a full ruleset. It is the restriction the generator currently emits and the restriction the solvers currently enforce. Later constraint-oriented generation can add more gate types without changing the DAT container, provided the writer continues to emit the required metadata chunks.

### Shared Artifacts

`generate_random_level.py` and `render_level.py` both write a `tile_graph.json` that embeds the serialized `ParsedLevel` and the tile graph, and a `room_graph.json` produced by `build_room_solver_graph()`. `solve_level.py --artifacts-dir` reloads those files so generation, rendering, and solving do not have to parse DAT again. The generator also writes `layout_debug.json` with room rectangles and the planned room-edge list, which is useful when a render needs to be compared with the intended topology.

---

## Chapter 2: DAT Format Implementation

This chapter describes how the project reads classic Chip's Challenge level files and writes generated levels back into the same format so they can be played in Tile World. The implementation targets the Microsoft Chip's Challenge (MSCC) DAT binary layout, the format originally used by `CHIPS.DAT`. Parsing and encoding are not a single function. They are complementary modules that share one in-memory level representation, `ParsedLevel`, and the same on-disk conventions for headers, tile layers, run-length encoding, and optional metadata (Chip's Challenge Wiki, n.d.).

### Role in the Project

The DAT implementation sits between two worlds. On one side are published Chip's Challenge 1 level packs, stored as binary `.dat` files and located through `CCUP/level_data_mapping.json`. On the other side is a procedural generator that builds 32-by-32 room layouts in memory. Both paths must produce the same kind of object: a complete level with two tile layers, a chip count, a time limit, and a title. Downstream tools then treat that object uniformly. The renderer composites tile sprites into a PNG, the graph builder constructs tile and room graphs, and the writer emits a playable set for Tile World.

Official levels enter through `parse_dat_level()` in `level_toolkit/dat_parser.py`. Generated levels never pass through the parser. `generate_random_level.py` constructs a `ParsedLevel` directly and calls `export_playable_set()` in `level_toolkit/dat_writer.py`. `export_dat.py` is the bridge between those paths: it can load a generated artifact directory or re-parse an official level and write either source back to DAT using the appropriate layer-packing mode.

**Figure 1. DAT read and write paths**

![DAT read and write paths](figure_dat_pipeline.png)

*Figure 1. Official DAT files are parsed into ParsedLevel objects. Generated layouts are also stored as ParsedLevel objects. The writer encodes that shared model into a DAT file and a Tile World DAC descriptor.*

### The MSCC DAT Format

A DAT file is a little-endian binary container for one or more levels (Chip's Challenge Wiki, n.d.). The file begins with a four-byte magic number and a two-byte level count. This project writes the MSCC magic value `0x0002AAAC`, which Tile World interprets as the Microsoft ruleset. Levels then follow in order. Each level is prefixed by a two-byte payload length that does not include the length field itself, so a reader can skip unread levels without decoding their tile layers.

**Table 3. DAT File Header**

| Offset | Size | Field |
| --- | --- | --- |
| 0x00 | 4 bytes | Magic number (`0x0002AAAC` for MSCC) |
| 0x04 | 2 bytes | Number of levels in the file |
| 0x06 | varies | First level record |

*Table 3. File-level header used by both the parser and the writer. All multi-byte fields are little-endian.*

Every Chip's Challenge 1 map is exactly 32 by 32 tiles, so each layer expands to 1,024 tile identifiers. The published format stores two layers in file order: the top layer first, then the bottom layer. If a cell contains only one tile, that tile belongs on the top layer and the matching bottom cell is floor (`0x00`). A movable object on terrain is the other intended pairing: the object on top, the terrain underneath (Chip's Challenge Wiki, n.d.).

**Table 4. Per-Level Record Layout**

| Field | Size | Meaning |
| --- | --- | --- |
| Level size | 2 bytes | Byte length of the remainder of this record |
| Level number | 2 bytes | One-based index written into the blob |
| Time limit | 2 bytes | Seconds; zero means untimed |
| Chips required | 2 bytes | Chips needed to open the socket |
| Map detail | 2 bytes | Always 1 in this implementation |
| Top-layer size | 2 bytes | Compressed top-layer length |
| Top layer | variable | RLE-compressed top tiles |
| Bottom-layer size | 2 bytes | Compressed bottom-layer length |
| Bottom layer | variable | RLE-compressed bottom tiles |
| Metadata size | 2 bytes | Total bytes of optional chunks |
| Metadata | variable | Title, password, hint, and related fields |

*Table 4. Structure of one level inside a DAT file, matching the Chip's Challenge Wiki DAT specification and the project's encoder.*

### In-Memory Representation

Both directions of the DAT pipeline use the frozen dataclass `ParsedLevel` defined in `level_toolkit/models.py`. The grid constants are `GRID_SIZE = 32` and `TILE_COUNT = 1024`. Each layer is a tuple of 1,024 integer tile identifiers stored in reading order, left to right and top to bottom. The object also carries set identity, the public level number, the DAT file index, title, time limit, chips required, a path string, and a metadata dictionary for optional fields such as a hint or generator seed.

This shared model is what makes the rest of the toolkit format-agnostic after the first conversion step. Graph construction, PNG rendering, and playable export all consume `ParsedLevel` rather than raw bytes. The important design consequence is that the Python field names `bottom_layer` and `top_layer` are not always a literal copy of DAT file order. Parsed official levels store the first on-disk layer in `bottom_layer`. Generated levels store terrain in `bottom_layer` and objects in `top_layer`. The writer therefore offers two packing modes, described later, so each source is written back correctly.

### Parsing Official Levels

The parser is `parse_dat_level(dat_file, level_index, set_id, level_number)`. It reads the entire file, checks that the file is large enough to contain a header, reads the magic number and level count, and then walks level records until it reaches the requested one-based `level_index`. Unused records are skipped using their size prefixes. The selected blob is decoded into header fields, two compressed layers, and an optional metadata region.

Layer decoding is a straightforward RLE expander. A byte other than `0xFF` is a literal tile. A `0xFF` byte introduces a run: the next byte is the repeat count, and the byte after that is the tile identifier. Decoding continues until exactly 1,024 tiles have been produced. Any other length is a parse error. The published example `00 FF 0A 01 00` expands to a floor tile, ten walls, and another floor tile (Chip's Challenge Wiki, n.d.).

Optional metadata is a sequence of chunks. Each chunk is a type byte, a length byte, and a payload of that length. The parser currently promotes three chunk types into named strings: type 3 (title), type 6 (password bytes as Latin-1), and type 7 (hint). Other chunk types are retained as hexadecimal strings under keys such as `field_4`. The parser does not XOR-decrypt passwords; it stores the encrypted payload. That is sufficient for analysis and rendering, because gameplay passwords are supplied again when a set is exported.

Command-line access to official levels goes through `LevelDataMapping`. A lookup key of the form `CCLP1:1` resolves to a relative DAT path and a `level_index`. `render_level.py` and `solve_level.py` use that mapping, parse the requested level, and then build graphs or a PNG. If the mapped `.dat` file is missing, the mapping reports nearby `.dac` or `.ccx` files when those exist, but binary parsing still requires a DAT file.

### Encoding Generated Levels

The writer is the inverse of that binary layout, not a call into the parser. `write_dat_file()` accepts one or more `ParsedLevel` objects, encodes each as a length-prefixed blob, and concatenates them after the MSCC header. `export_playable_set()` adds a Tile World descriptor and optionally copies both files into `CCUP/Apps/TileWorld/sets`. The default set name is `RANDOM`, producing `RANDOM.dat` and `RANDOM.dac`.

Layer compression uses the same `0xFF` run marker. Consecutive identical tiles are counted up to 255. A run is emitted in compressed form when the tile value is `0xFF` itself, which cannot appear as a literal, or when the run length is at least four. Shorter runs of ordinary tiles are written as repeated literals. That heuristic keeps small maps compact without expanding short sequences into three-byte codes.

#### Password, Title, and Other Metadata

MSCC passwords are not stored in plain text. Each ASCII character is XOR-encrypted with `0x99` and followed by a trailing NUL (Chip's Challenge Wiki, n.d.). The writer implements this in `encrypt_password()`. The default password is `PASS`, which is four letters plus NUL after encryption. Titles are Latin-1, truncated to 63 characters plus NUL. Generated levels may include a hint; if the `ParsedLevel` metadata contains a `seed` key, the default hint is that seed so a played level can be reproduced later.

The DAT specification requires a title and a password. Under Microsoft rules, trap links, cloner links, and a monster list should also be present, or those mechanics will not run (Chip's Challenge Wiki, n.d.). The writer therefore emits empty type-4, type-5, and type-10 chunks in addition to title, password, optional hint, and an author chunk naming `dungeon-generator`. Empty linkage lists are appropriate for the current generator, which does not yet place traps, cloners, or monsters.

**Table 5. Metadata Chunks Written by the Encoder**

| Type | Name | This project writes |
| --- | --- | --- |
| 3 | Title | Level title plus NUL |
| 6 | Password | XOR `0x99` encryption plus NUL |
| 4 | Trap linkage | Empty payload |
| 5 | Cloner linkage | Empty payload |
| 10 | Monster list | Empty payload |
| 7 | Hint | Optional; seed string for generated levels |
| 9 | Author | `dungeon-generator` |

*Table 5. Optional DAT chunks emitted by `dat_writer.py`. Each chunk is limited to 255 payload bytes.*

### Layer Packing Modes

The function `pack_file_layers()` converts the two `ParsedLevel` arrays into DAT file order before compression. It has two modes because the two producers fill those arrays differently.

**Semantic mode** is used for generated levels. Terrain lives in `bottom_layer` and items or actors live in `top_layer`. For each cell, if an object is present, that object becomes the on-disk top tile and the terrain becomes the on-disk bottom tile. If the object slot is floor, the terrain is lifted into the on-disk top layer and the bottom layer is floor. That is the published MSCC convention: a lone wall or chip occupies the top layer, with floor underneath.

**File mode** is used when re-exporting a level that already came from `parse_dat_level()`. In that case the parser stored the first on-disk layer in `bottom_layer` and the second in `top_layer`. File mode copies those arrays without swapping, so a round trip of an official level preserves layer order. `export_dat.py` selects `semantic` when loading generator artifacts and `file` when loading an official set identifier and level number.

**Table 6. Writer Layer Modes**

| Mode | Source | What is packed into DAT order |
| --- | --- | --- |
| `semantic` | Random generator; `export_dat.py --artifacts-dir` | Terrain from `bottom_layer`, objects from `top_layer` |
| `file` | Official parse; `export_dat.py --set-id` | Arrays kept in parser/file order |

*Table 6. The writer is format-compatible with the parser, but generated levels require an extra packing step before RLE encoding.*

### Tile World Descriptor Files

A DAT file alone is not how Tile World discovers a custom set. The writer also emits a short `.dac` text file containing `file=RANDOM.dat` and `ruleset=ms`.

The descriptor names the DAT file and selects Microsoft rules, matching the magic number in the binary header. When a Tile World sets directory is provided, both files are copied there so the RANDOM set appears in the game's set list. The player then uses the DAT password, by default `PASS`.

### Software Modules

**Table 7. DAT-Related Modules**

| Module | Responsibility |
| --- | --- |
| `level_toolkit/models.py` | `ParsedLevel` and 32-by-32 grid constants |
| `level_toolkit/dat_parser.py` | Decode DAT bytes into `ParsedLevel` |
| `level_toolkit/dat_writer.py` | Encode `ParsedLevel` into DAT and DAC |
| `level_toolkit/mappings.py` | Map set id and level number to a DAT path |
| `render_level.py` | Parse an official level, then render and graph it |
| `generate_random_level.py` | Build a layout and export a playable set |
| `export_dat.py` | Re-export artifacts or official levels with the correct packing mode |

*Table 7. Code organization for DAT input, DAT output, and the command-line tools that invoke them.*

### Scope and Limitations

The current implementation is complete for the project's needs: read published CC1 DAT levels, hold them as `ParsedLevel` objects, generate new room layouts in that same model, and write MS-rules DAT files that Tile World can open. Several format features remain out of scope. Trap and cloner linkage tables are written but empty. Monster lists are empty. Chip's Challenge 2 C2M and CCX data are not parsed. The parser stores encrypted password bytes rather than recovering the original four-letter code. Layer field names in `ParsedLevel` reflect two historical uses of the same structure, which is why the writer must distinguish semantic packing from file-order packing.

Those limits are deliberate. The generator presently places terrain, chips, keys, locks, the player, a socket, and an exit. Until it emits traps, cloners, or walking monsters, empty MS-required chunks keep the files valid without claiming mechanics the layout does not use. If later chapters add those elements, the same writer can grow by filling the existing chunk types rather than changing the file header or RLE scheme.

### Summary

DAT support in this project is a pair of inverse operations around one level object. Official packs are decoded by `dat_parser.py`. Generated rooms are encoded by `dat_writer.py`. Both use the MSCC header, two 32-by-32 layers, FF-prefixed run-length encoding, and optional metadata chunks. The extra packing step on the generate path is the main implementation detail: it translates semantic terrain-and-object layers into the on-disk top-and-bottom convention required by Chip's Challenge and Tile World.

---

## Chapter 3: Structural Graphs

After a level exists as a `ParsedLevel`, the implementation builds graphs rather than searching the raw arrays. There are three related constructions, and they are easy to confuse.

### Tile Graph

`build_tile_graph()` in `graph_builder.py` creates one node per cell. Node identifiers are `y * 32 + x`. Each node stores the bottom and top tile identifiers and the identifiers of its cardinal neighbors. Cells on the map border simply have fewer neighbors. The tile graph does not encode walkability. Walls remain nodes. Walkability is applied later, either when forming rooms or when the tile solver rejects a transition.

This graph is the structural map at full resolution. It is the input to PNG rendering's neighbor-free drawing (the renderer reads layers directly) and to both solvers. It is serialized into `tile_graph.json` together with the level object.

### Wall-Separated Room Graph

`build_room_graph()` also lives in `graph_builder.py`. It floods through cells whose top and bottom tiles are not in a small blocked set: ordinary wall, invisible wall, real blue wall, and hidden wall. Locks, sockets, chips, and keys are walkable in this graph. Two rooms are adjacent if any pair of walkable neighbors belongs to different components.

That graph is a coarse picture of open space. It is **not** the graph the room solver searches. Locks and sockets do not split rooms here, so a key-lock puzzle would appear as a single connected region if the lock tile is treated as walkable.

### Gated Room Model

The solver builds a different room model in `_build_room_model()`. Open floor excludes walls, hazards, colored locks, and sockets. Connected components of that open floor become rooms. Each room summary records the tiles in the component, how many chips and keys of each color it contains, and whether it contains an exit.

Lock and socket tiles become **gates**. If a gate cell has neighbors in two or more rooms, the implementation adds a bidirectional `GateEdge` between each pair of those rooms. The edge carries a gate identifier, an optional lock color index, and a flag `requires_socket_open`. The same physical gate is not given two identifiers: a signature `(room_a, room_b, color, socket_flag)` reuses an existing `gate_id`.

Player start is the room containing Chip's tile. If Chip stands on a cell that would otherwise be excluded from open floor, that cell is added to the walkable set so a start room still exists.

This is the structural graph that matches the project's notion of gated progression: rooms are places where the player can move freely; edges are the constraints that require a key or a completed chip collection.

**Table 8. Graph Constructions**

| Construction | Nodes | What splits regions | Used by |
| --- | --- | --- | --- |
| Tile graph | Every cell | Nothing; walls are ordinary nodes | Tile BFS; artifact export |
| `build_room_graph` | Wall-free components | Walls only | Coarse connectivity (not the solver) |
| Solver room model | Open-floor components | Walls, hazards, locks, sockets | Room BFS; `room_graph.json` |

*Table 8. Three graphs derived from the same `ParsedLevel`. Solver statistics in Chapter 5 use the tile graph or the gated room model.*

---

## Chapter 4: Level Generation

The current generator is the geometry-oriented baseline in the proposal (Rana, 2026). It does not sample a freeform cellular automaton. It plans a room graph, places rectangles on the 32-by-32 grid, carves one-tile connectors, then drops chips, the player, a socket, an exit, and optionally one colored key-and-lock pair.

`generate_random_room_layout()` takes a seed and a room-count range (default 16 to 40, including the exit). It tries up to 200 attempts. An attempt fails if rooms cannot be packed with a one-tile gap, if a connector cannot be carved, or if some rooms would be isolated. On success it returns a `GeneratedLayout`: the `ParsedLevel`, the placed rooms, and the planned undirected room edges.

### Topology Plan

Room 1 is always the exit. Remaining rooms form a backbone from the exit out to a start room, plus an optional short side branch. If there are at least three non-exit rooms, the branch length is 1 or 2. The start room is the far end of the backbone.

When a branch exists and the backbone is long enough, the plan also chooses a lock edge on an interior backbone connection (not the exit corridor) and places the matching key in the last branch room. The lock color is chosen later, when tiles are written, from blue, red, or yellow. Green is not generated.

This is already a weak form of constraint-oriented generation: the key is topologically after the lock on the path from the start, so a player traveling toward the exit encounters the lock before the branch that holds the key, unless they explore the branch first. The geometry still dominates. Room shapes and packing are random within size bounds, and chips are scattered one per non-exit room rather than derived from a dependency graph.

### Placement and Connectors

The exit is a 1-by-1 floor cell. Other rooms are rectangles of width and height in `{2, 3, 4, 5}`. Each new room is placed on a random side of its parent with a one-tile gap and a one-tile padding against collisions. The map border is left as wall. A short connector is a single floor tile in that gap, aligned to the overlapping span of the two rooms. If the rooms are not in a one-gap configuration, carving fails and the attempt is discarded.

The grid is initialized to wall. Room interiors become floor. Connector tiles become floor. The exit tile is written as tile `0x15`. A socket (`0x22`) is placed on a random floor neighbor of the exit, which is the unique entrance into the 1-by-1 exit room when placement succeeds. Chip (`0x6C`) is placed on a random tile of the planned start room. Each non-exit room receives one chip on a free floor tile when possible. `chips_required` is the number of chips actually placed, so the socket is solvable if the player can collect every chip.

The optional lock is written on a corridor or doorway tile of the chosen backbone pair. The matching key is written in the key room. Start, socket, and exit tiles are forbidden as lock or key sites.

The resulting `ParsedLevel` uses set id `RANDOM`, untimed (`time_limit = 0`), title "Random Room Layout", and metadata that later includes the CLI seed so a played level can be regenerated.

### What This Generator Does Not Do

It does not place monsters, traps, ice, or water. It does not generate multiple lock colors or nested lock sequences beyond one branch. It does not guarantee that the room solver's gated graph equals the planned `room_edges` dictionary; corridors and sockets can split or merge components relative to the rectangles. The solver is therefore the authority on playable structure. The planned topology is a generation prior, not the search graph.

`generate_random_level.py` writes the level, graphs, a PNG, and a DAT/DAC pair, and copies the set into `CCUP/Apps/TileWorld/sets` unless that copy is disabled.

---

## Chapter 5: State-Space Solvers

Solvability is decided by breadth-first search over an explicit state. The default CLI solver is the room solver. `solve_level.py --solver tile` runs the finer baseline. Both produce a `SolverStats` record written as `solve_stats.json`.

### State

A tile state and a room state use the same eight-tuple shape:

`(location, chips_remaining, blue_keys, red_keys, green_keys, yellow_keys, collected_mask, opened_mask)`

For tile search, `location` is a tile node id. For room search it is a room id. `chips_remaining` starts at `level.chips_required` and decreases when chips are collected, floored at zero. Key counts increase on pickup. `collected_mask` prevents collecting the same chip or key twice: the tile solver assigns one bit per collectible cell; the room solver assigns one bit per room and applies that room's chip and key totals the first time the room is entered. `opened_mask` records opened locks. In tile search the bit is the lock cell's node id. In room search the bit is the `gate_id` on a `GateEdge`.

Green keys are not decremented when a green lock opens. Other colors consume one key.

### Tile Transitions

From the current cell the tile solver considers each cardinal neighbor. The transition fails if either layer is a wall or a hazard. If the neighbor is a colored lock that is not yet open, the matching key count must be positive. If the neighbor is a socket, `chips_remaining` must already be zero; the socket does not consume chips, it only tests the count. Pickups are applied after those tests. A state is winning when `chips_remaining <= 0` and the occupied cell is an exit.

If Chip is missing, the tile solver raises an error. Hazards are simply blocked; there is no fire-boot or flipper inventory.

### Room Transitions

The room solver first builds the gated model from Chapter 3. The initial state is the start room after collecting that room's items. From a room, each outgoing `GateEdge` is a candidate. If the gate is not yet open, a socket gate requires `chips_remaining == 0`, and a colored lock requires a key. Opening records the gate bit. The destination room's items are collected if that room bit is new. A state is winning when `chips_remaining <= 0` and the current room `has_exit`.

Room search therefore counts **gate traversals**, not tile steps. Shortest-path length is not comparable across the two solvers without converting units. That is intended: room search is the compressed model; tile search is the finer baseline.

### Search and Statistics

Both solvers are unweighted BFS. They record distance, a shortest-path count (how many ways a state was first reached at that distance), and a predecessor list. Winning states are collected when first generated. After the search, statistics are:

- `solved`: at least one winning state
- `shortest_path_length`: minimum distance among winners
- `winnable_paths`: number of shortest paths into winning states at that distance
- `explored_states`: distinct reachable states
- `expanded_states` and `transitions`: BFS work
- `max_frontier`: peak queue size
- `winning_state_count`
- `states_that_can_still_win`: winners plus all ancestors in the predecessor DAG
- `dead_end_states`: reachable states from which no winner is reachable
- `all_reachable_states_can_win`: whether every reachable state can still reach a win
- `total_state_space_upper_bound`: a product bound, not the number of reachable states

The tile upper bound is roughly

`|tiles| × (chips_required + 1) × Π (key_count_c + 1) × 2^{collectible cells} × 2^{lock cells}`.

The room bound replaces tiles with rooms, collectible cells with rooms, and lock cells with `gate_count`. These bounds are loose. They exist so later expressive-range plots have a uniform size feature even when search does not enumerate the full Cartesian product.

Dead-end counting walks backward from winners. A lock that can be opened in the wrong order, or chips left uncollected behind a spent key, can produce reachable states that cannot win. The current generator is simple enough that many instances have `all_reachable_states_can_win == true`, but the statistic is defined for the fuller constraint generators planned next.

Official levels that use ice, force floors, monsters, or other omitted mechanics will be reported unsolvable or incorrectly blocked. The solvers are for the modeled subset, including generated levels and official levels that happen to stay inside that subset.

---

## Chapter 6: Rendering and Artifacts

`render_level_png()` composites a 32-pixel sprite per cell. Bottom then top, with a floor underlay when a sprite has transparent pixels. Missing art becomes a deterministic color. Sprites come from `chips_challenge_docs/dat_tile_image_mapping.json` and the saved wiki image files.

Rendering is supporting evidence, not the research claim. It is how a generated topology is inspected without launching Tile World, and how official parses are checked visually against the DAT decoder. Playable validation is the DAT/DAC export described in Chapter 2. The default password is `PASS`.

Typical generator outputs in `outputs/random_level/` are `tile_graph.json`, `room_graph.json`, `layout_debug.json`, `render.png`, `RANDOM.dat`, and `RANDOM.dac`. Solving that directory with `solve_level.py --artifacts-dir outputs/random_level` writes `solve_stats.json` beside them.

---

## References

Chip's Challenge Wiki. (n.d.). *DAT*. https://wiki.bitbusters.club/DAT

Glorian, G., Debesson, A., Yvon-Paliot, S., & Simon, L. (2021). The dungeon variations problem using constraint programming. In L. D. Michel (Ed.), *27th International Conference on Principles and Practice of Constraint Programming (CP 2021)* (LIPIcs, Vol. 210). Schloss Dagstuhl. https://doi.org/10.4230/LIPIcs.CP.2021.27

Rana, N. (2026). *Procedural dungeon analysis and generation using graph algorithms* [Culminating experience proposal]. San Francisco State University.

Smith, A. M., & Whitehead, J. (2010). Analyzing the expressive range of a level generator. *Proceedings of the 2010 Workshop on Procedural Content Generation in Games*.

Smith, T., Padget, J., & Vidler, A. (2018). Graph-based generation of action-adventure dungeon levels using answer set programming. *Proceedings of the 13th International Conference on the Foundations of Digital Games*. https://doi.org/10.1145/3235765.3235817

Tile World. (n.d.). *Tile World* [Computer software]. https://www.tileworld.org/

<!-- Confirm citation style with the committee. -->

---

## Appendix A: Command-Line Examples

Parse, graph, and render an official level:

```text
python render_level.py --set-id CCLP1 --level-number 1
```

Generate a seeded layout and a Tile World set:

```text
python generate_random_level.py --seed 12345 --min-rooms 16 --max-rooms 24
```

Solve from those artifacts, room solver then tile solver:

```text
python solve_level.py --set-id RANDOM --level-number 1 --artifacts-dir outputs/random_level --solver room
python solve_level.py --set-id RANDOM --level-number 1 --artifacts-dir outputs/random_level --solver tile
```

The `--set-id` / `--level-number` pair is ignored when `--artifacts-dir` is set, but the flags remain required by the current CLI.

Export a generated artifact directory to DAT:

```text
python export_dat.py --artifacts-dir outputs/random_level --set-name RANDOM
```

---

## Appendix B: Local Committee Documents

The PCE form, independent-study petition, and departmental proposal PDFs are kept in `report/context/` on the author's machine and are gitignored because they can contain student records. They are the contract for remaining work: constraint-oriented generation, metric collection, expressive-range comparison, DAT export of experimental sets, written report by 23 November 2026, and oral defense by 7 December 2026.
