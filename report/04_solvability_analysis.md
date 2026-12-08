# 4. Solvability Analysis

The generation representation describes the progression a generator intends to create. Solvability analysis asks a different question: after that structure has been placed on the 32×32 grid, can the player reach the exit under the modeled Chip’s Challenge rules? Room packing, corridor construction, and game-element placement can merge open areas or change which barriers separate them, so a well-formed dungeon tree is not yet evidence that the realized level can be finished.

The analysis searches the state space defined in the previous chapter. A state combines a location with the player’s puzzle progress: chips still required, keys held, items already collected, and gates already opened. The same map cell or room can therefore appear in many states. A level is solvable when breadth-first search can reach a winning state from the player’s start. The search also records how large the reachable space is, how long a shortest solution is, how many shortest solutions exist, and how many reachable states are dead ends.

Two solvers perform this search. The tile-level solver moves one grid cell at a time on the tile graph. The room-level solver moves across gates on the gated room graph. Both use breadth-first search and enforce the same gate and inventory rules, but they apply those rules at different spatial resolutions.

## 4.1 Legal State Transitions

A transition is legal when the structural graph offers a neighboring location and the current inventory satisfies every barrier on that step. Walls and hazards produce no successor. In the modeled subset, water, fire, and bombs are hazards. Boots and flippers are outside the model, so those tiles stay blocked.

An unopened blue, red, or yellow lock can be entered only when the player holds a key of that color. The transition consumes one key and records the lock as open. A green lock uses the same possession test and does not consume the key. An unopened chip socket can be entered only when `chips_remaining` is already zero. The socket tests that count and does not subtract chips. Once a lock or socket is open, later visits do not repeat the test.

The first entry into a location that holds an uncollected chip or key updates the inventory and sets the corresponding bit in the collected-item mask. A later visit does not count that item again. The barrier on a step is checked before the destination’s inventory update, so a key beyond a lock cannot be used to open that lock. A state is winning when `chips_remaining` is zero and the player’s location is the exit. The time limit is not part of the state. Generated levels are untimed, and the result is whether a solution exists under the modeled movement rules.

## 4.2 Breadth-First Search

Each legal transition has cost one. Breadth-first search therefore finds a shortest solution in the chosen representation: the fewest tile steps, or the fewest gate crossings, depending on which solver is running. The search begins at the initial state and expands states in the order they were discovered. A state is identified by the full tuple. Discovering the same location with a different inventory or a different set of opened gates is a new state.

The first time a state is reached, its distance is one more than the distance of the state that produced it, and that path is a shortest path. If another transition reaches the same state at the same distance, the search counts an additional shortest path and records the additional predecessor. A later arrival, along a longer route, is not expanded again. Its predecessor is still recorded, so the recorded graph contains every legal transition the search generated, including routes that are longer than the shortest path.

Winning states are noted when they are first reached. The search does not stop there. It continues until every state reachable under the transition rules has been expanded. Solvability is only one of the questions this chapter is meant to answer. The length of the shortest solution, the number of such solutions, and the existence of dead ends all require the reachable state space, not a single path. Stopping at the first win would decide solvability and would leave the remaining statistics undefined.

If the queue empties with no winning state, no sequence of legal transitions finishes the level. Within the modeled rules, the result is exact for the representation being searched. It does not depend on the order in which neighbors are tried.

## 4.3 Tile-Level Solver

The tile-level solver takes the tile graph as its map. The location component of a state is a cell in the 32×32 grid. From the current cell, each cardinally adjacent cell is a candidate transition. Cells on the border of the map have fewer neighbors. Walls remain nodes in the tile graph. The transition rule rejects them.

The initial state places the player on the start cell, sets `chips_remaining` to the level’s chip requirement, and starts with no keys, no collected items, and no opened gates. Each chip cell and each key cell receives one bit in the collected-item mask. Each lock cell receives one bit in the opened-gate mask, using that cell’s identity, so two locks of the same color remain distinct barriers and each consumable lock still requires its own key.

Collection happens only when the player enters the cell that holds the item, so a pickup off the path can be left behind. The tile solver reports a win only if some walk collects enough chips, satisfies each lock it passes, and enters the exit. Reaching the exit after stepping around a still-required chip is not a win.

A shortest path in this solver is a number of tile steps, including every floor cell crossed inside rooms and corridors. It is the finer of the two solution lengths. The cost of that precision is a larger search space, because the location component ranges over individual grid cells rather than compressed rooms.

## 4.4 Room-Level Solver

The room-level solver searches the gated room graph reconstructed from the same level. Open floor is every cell that is not a wall, a hazard, a colored lock, or a chip socket. Connected components of that floor are rooms. Each room records how many chips it contains, how many keys of each color it contains, and whether it contains the exit. A lock or socket that touches two or more rooms becomes a gated edge between those rooms. The edge stores the lock color, if any, and whether the chip socket must already be open. A connection is identified by the pair of rooms and the condition required to cross it, so repeated references to the same barrier share one opened-gate bit.

The initial state is the room that contains the player, after that room’s chips and keys have already been collected. Inside an open room every item is reachable without crossing a gate, so the model takes the room’s entire chip and key gain on entry. The collected-item mask uses one bit per room rather than one bit per cell. Crossing into a room that has already been entered does not add those items again.

From the current room, each outgoing gate is a candidate transition. If the gate is already open, the player moves to the neighboring room. If it is closed, the shared gate rules apply: a colored lock requires the matching key, a consumable key is spent, a green key is kept, and a socket requires `chips_remaining` to be zero. The destination room’s items are collected only after that test. A key inside the destination cannot open the gate being crossed.

A state is winning when no chips remain and the current room contains the exit. Distance counts gate crossings. Floor inside a room, and the cells of a corridor that were absorbed into a room, add nothing to the length. The tile length measures walking distance. The room length measures how many gates a shortest solution crosses. The two lengths stay in those units. The room length is an abstract progression-length measure, because its steps are gate crossings between flood rooms. Both solvers are still run on every packed level.

This room model matches the tile rules when two conditions hold. Every collectible assigned to a room is reachable from every other open cell of that room without crossing a lock or socket, which is how rooms are built. And taking every item in the room on entry is an acceptable stand-in for walking to those cells. The second condition is the modeling choice that can separate the two solvers. The tile solver can pass through a room and leave a side pickup untouched. The room solver, on entering, takes every chip and key that room contains. For the levels generated in this project, items lie on open floor of the region that holds them, and collecting them is the progression the generators intend. The tile solver remains the check that still sees individual steps and optional pickups.

## 4.5 Solver Statistics

Both solvers return the same measurements. The measurements describe the reachable state space of one level under one representation.

| Statistic | Meaning |
| --- | --- |
| Solved | A winning state was reached |
| Shortest path length | Distance of the nearest winning state. Tile steps, or gate crossings |
| Winnable paths | Number of shortest paths from the initial state to winning states at the minimum winning distance |
| Winning states | Distinct winning states discovered |
| Explored states | Distinct reachable states |
| States that can still win | Reachable states from which some continuation reaches a win |
| Dead-end states | Reachable states from which no continuation reaches a win |
| All reachable states can win | No dead-end states were found |
| Expanded states, transitions, maximum frontier, elapsed time | Work performed by the search |

A dead end is not merely a state that lies off a shortest solution. After the forward search finishes, the solver walks backward from every winning state along recorded predecessors. Any reachable state that appears in that backward closure can still reach a win, possibly by a route longer than the shortest solution. Every other reachable state is a dead end. For example, consuming the only key of a color on one lock when another required lock of that color remains closed can produce such a state. The level can still be solvable, because some other line of play reaches the exit, while those states cannot.

`all_reachable_states_can_win` is a stronger statement than `solved`. Solvable means at least one winning line of play exists. The stronger statement means the player cannot reach a position from which the exit is no longer attainable. Generation constraints described in the next chapter keep a required key or chip from being placed wholly beyond the barrier that depends on it. The dead-end count is how the realized level is checked for those failures, including failures that appear only after geometry is assigned.

The path counts are counts in the state graph. Two routes that reach the same winning state at the same distance both contribute. Routes that arrive later do not.

The search described here keeps every predecessor and does not stop at the first win. Chapter 7 also records whether one representative shortest room path revisits a gate. That measurement is a separate room search. It keeps the first parent of each state and stops at the first winning state. A revisit on that path shows that this shortest path crosses some gate twice, and therefore that at least one shortest solution does. It is not the winnable-path count in the table above, and it does not show that every shortest solution revisits a gate.

## 4.6 Validation on Generated Dungeons

Solvability analysis is applied to a level that exists after embedding, not to the dungeon tree that generation produced. A graph that does not pack has no level to search. The procedure is the same for an ASP level and for a matched procedural level. The realized map is converted into a tile graph and a gated room graph, and both searches start from the initial player state. A level is solved when a search reaches a winning state. Whether every reachable state can still win is recorded separately.

Both solvers run on each packed level. The room solver’s steps are the gates between flood rooms. The tile solver’s steps are grid cells on the same map. Agreement means the two representations give the same solvability answer. A difference would mean an intra-room path or a skipped pickup changed the result, and that case is read from the tile search.

This check is separate from the structural tests inside the generators. Those tests constrain `leads_to` and `needed_for` on the abstract tree: a required key or chip is kept from lying wholly beyond the lock or socket that depends on it, and the tree stays connected. Those tests do not see the 32×32 embedding. Open floor follows the realized bridges, so several generation nodes can become one flood room. A lock or socket separates rooms only where that tile divides open regions. The solvers are the authority on the embedded level. Chapter 5 describes how the generators enforce the abstract progression. The solvers remain the check after that progression has been given coordinates.

Opening the exported DAT file in Tile World is a separate check. Tile World shows that the file can be loaded and that the level can be tried by hand. Loading the file does not establish that a solution exists. Breadth-first search is the computational solvability check. Tile World is the external format check. Generated levels use only the modeled mechanics, so the solver’s rules are the rules those files contain. Official levels that depend on ice, force floors, monsters, traps, or teleports fall outside that subset. On those levels the solver can block a transition the game would allow, or miss a hazard the game would apply. Solver validation in this project applies to generated levels inside the modeled rules.

The statistics accompany the solvability result. A generated dungeon may be solved while still containing reachable dead-end states. Reporting both measures distinguishes existence of a solution from the stronger property that every reachable state can still lead to a win. The expressive-range sample is scored before any rectangle is placed. Solver aggregates are taken only over levels that packed.
