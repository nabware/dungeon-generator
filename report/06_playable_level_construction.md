# 6. Playable Level Parsing and Construction

Chapter 5 produces a generation graph. This chapter describes how a level becomes playable, and how an existing Chip’s Challenge level enters the same pipeline. Both paths arrive at one in-memory level. From that level the project can build the solver graphs of Chapter 4, write a DAT file, and open the result in Tile World.

Packing is not part of the expressive-range sample. Both generators remain graph samplers until a level is realized. The same rectangle packer then embeds a graph from either generator. A published DAT file enters through the parser instead.

## 6.1 DAT Parsing of Existing Levels

Published Chip’s Challenge 1 sets are stored as Microsoft DAT files. A file holds one or more levels. Each level is a fixed 32×32 map, stored as two run-length-encoded layers, together with a time limit, a chip requirement, a title, and optional fields such as a password and a hint. A level is located by its set and its level number, which select the file and the index of the level inside that file.

The parser checks the file header, skips earlier levels by their recorded lengths, and decodes the requested level. Each layer expands to exactly 1,024 tiles. The title, password, and hint are kept when those fields are present. Trap links, cloner links, and monster lists are outside the modeled rules, so they are not interpreted as gameplay.

Parsing succeeds for a level that uses ice, monsters, or other omitted mechanics. Those tiles are still stored. They do not become legal moves in the solver. A parsed level is evidence that the file was readable. It is not evidence that the level is solvable under the rules of Chapter 4.

## 6.2 Conversion into the Common Internal Level Representation

The parser and the generator both produce the same kind of level object. It contains two layers of 1,024 tile identifiers, the number of chips required, the time limit, the title, and a small amount of metadata such as the set name or the generator seed. Cell (x, y) is entry y × 32 + x of each layer.

In a generated level the two layers have fixed roles. One layer is terrain: wall, floor, colored locks, the chip socket, and the exit. The other layer holds the player, chips, and keys, and is empty floor everywhere else. A published file does not use those field names in the same way. Its two layers are stored in DAT order, with the visible tile in the first layer. The level object keeps whichever pair of layers it was given, and the exporter is told which convention that pair uses. After this conversion, graph construction, solving, rendering, and export read the level object. They do not read DAT bytes or the ASP program again.

## 6.3 Room Packing into the 32×32 Grid

Embedding turns each node of a generation graph into a rectangle. The map begins as wall, including a one-tile border that is left unfilled. Each realized graph receives 80 full placement attempts. An attempt draws a size for every variable node and then walks the `leads_to` tree from the start. The start rectangle is placed first, in the interior. Each later node is placed on one of the four sides of its parent, with a one-tile gap between the two rectangles and with their facing edges overlapping, so a single bridge cell can join them.

A candidate that overlaps another rectangle, or that sits directly against one with no gap, is rejected. The packer tries another side or another alignment. Two children may share a side when their rectangles fit along it. If any node cannot be placed, the attempt is discarded and the next attempt starts with new positions and, for the variable nodes, new sizes. A graph that produces no level within the 80 attempts is a packing failure. That failure is geometric. It is not an unsolvable level, and it does not mean the graph violated the constraints of Chapter 5.

| Node | Rectangle |
| --- | --- |
| Exit | 1×1 |
| Socket, lock, or key | 2×2 |
| Start | 3×3 |
| Empty room or chip | 2 to 4 tiles on each side |

*Rectangle sizes used when a generation graph is embedded. The exit, the gates, the keys, and the start are fixed. Empty rooms and chip nodes vary. An optional room is an empty room, so it uses that variable size.*

These rectangle sizes describe the spatial region assigned to each logical graph node. Gate tiles themselves are placed on the bridges associated with lock and socket nodes.

These rectangles are not the flood rooms of the gated room graph. A rectangle is where a graph node was drawn. After the map exists, open floor is every cell that is not a wall, a hazard, a colored lock, or the chip socket. A flood room is one connected component of that floor. A lock or the socket becomes a gate when it touches two or more of those components. Floor on a bridge joins the rectangles it connects, unless a gate tile separates them, so several generation nodes can become one flood room. Chapter 3 separated the rectangle from the solver room, and this reconstruction is why the two counts can differ.

## 6.4 Corridor Construction

Each tree edge becomes one bridge. The rectangles were placed with a one-tile gap and an overlapping span, so the connection is the single gap cell at the middle of that overlap. That cell is changed from wall to floor. The project does not route a longer corridor around obstacles. If the two rectangles are no longer one cell apart with an overlapping span, the bridge cannot be carved and the packing attempt is discarded.

The bridge is the only intended opening between those two rectangles. Locks and the socket are placed on bridges rather than in the interiors, so the floor inside a rectangle stays open and the gate sits on the way in or the way out.

## 6.5 Game-Element Placement

Placement follows the graph labels.

The exit tile replaces the floor of the 1×1 exit rectangle. The player is placed on a random floor cell of the start rectangle. Each chip node receives one chip on a random open cell of its rectangle, and each key node receives its key in the same way. Chips and keys occupy the object layer. The chip requirement written into the level is the number of chips actually placed.

A lock is placed on the bridge between that lock’s rectangle and its parent. The chip socket is placed on the bridge between the socket rectangle and the exit. Both are terrain, and a gate is not placed on a cell adjacent to a gate that is already present. A consumable lock uses the color of its key: blue, red, or yellow. A green lock uses the green lock tile. If a bridge has no legal cell for its gate, or a room has no free cell for its item, the attempt is discarded.

The resulting picture follows the tree, with two geometric translations worth keeping in view. The socket node is a small room. The socket tile is the bridge from that room into the exit, which is the last step the structural rule in Chapter 5 required. A lock node is likewise a small room, and its lock tile is the bridge from the parent into that room. Items sit inside their own rectangles, on open floor.

## 6.6 DAT Export

Export writes the level object as a Microsoft-rules DAT file and a short Tile World descriptor. The descriptor names the DAT file and selects the MS ruleset. Generated layers are translated on the way out. A cell that holds an object and terrain is written with the object in the first layer and the terrain in the second. A cell that holds only terrain is written with that terrain in the first layer and floor in the second. A level that was parsed from a DAT file is already in file order, and its layers are written back without that translation.

The level record carries the time limit, the chip requirement, and the two encoded layers. Generated levels are untimed. The file also carries a title, a password stored in the MS encrypted form, and empty trap, cloner, and monster lists. Those empty lists keep the file valid under MS rules without claiming mechanics the level does not use.

## 6.7 Tile World Validation

The DAT file and its descriptor can be copied into Tile World’s set directory. Opening the set is the external check. Tile World accepts the file, applies MS rules, and lets a person move through the map. The password is the one written at export.

That check confirms file compatibility and that Tile World can load and execute the level under MS rules. It does not establish that a solution exists. A person can finish the level by hand, and that play-through is evidence about one route, but it is not the search of Chapter 4. Breadth-first search remains the computational solvability result.

## 6.8 End-to-End Solver Validation

After embedding, a packed level is passed to both solvers of Chapter 4 through the common level representation. Each solver rebuilds its graph from the completed map rather than from the original `leads_to` tree. The room solver’s rooms are the flood rooms of Section 6.3, and its steps are the gates between them. The tile solver steps from cell to cell on the same map. A graph that does not pack has no level to search, so it stays out of both solvers.

Chapter 5 can accept a graph that later fails to pack. A graph that does pack can produce a gated-room graph whose structure differs substantially from the original generation tree. Open floor is determined by the realized bridges, and a gate separates rooms only where a lock or socket tile divides open regions. A winning state is evidence about that realized map. Whether every reachable state can still win is a separate outcome, as Chapter 4 defines it.

The graph-level comparison does not depend on this step. Mission linearity, map linearity, and path redundancy are computed on the generation graph before any rectangle is placed. Solver validation is the check on a level that packed.
