# 8. Results

This chapter reports the three experiments defined in Chapter 7, in that order. Section 8.1 describes the natural expressive range of 1,000 ASP graphs and 1,000 matched procedural graphs. Sections 8.2 and 8.3 report spine controllability and the optional-room condition. Those graph samples are scored before packing. Sections 8.4 and 8.5 pack the first 100 graphs of each controllability condition and run both solvers. Solver statistics are taken only over levels that packed. Section 8.6 walks through one packed level from the ASP baseline.

## 8.1 Natural Expressive Range

| | ASP | Matched procedural |
| --- | --- | --- |
| Count | 1,000 | 1,000 |
| Mission linearity, mean | 0.388 | 0.246 |
| Mission linearity, minimum | 0.103 | 0.107 |
| Mission linearity, maximum | 0.889 | 0.563 |
| Map linearity, mean | 0.827 | 0.736 |
| Map linearity, minimum | 0.625 | 0.500 |
| Map linearity, maximum | 0.971 | 0.909 |
| Path redundancy, mean | 0 | 0 |
| Path redundancy, minimum | 0 | 0 |
| Path redundancy, maximum | 0 | 0 |
| Nodes, mean | 20.3 | 21.8 |
| Nodes, minimum | 14 | 14 |
| Nodes, maximum | 36 | 33 |

*Summary of the expressive-range sample. Ratios are rounded to three decimal places. Path redundancy is 0 for every graph.*

The samples overlap on both linearity axes, and their means differ. ASP’s mean mission linearity is 0.388 and its mean map linearity is 0.827. The procedural means are 0.246 and 0.736. Path redundancy does not separate them. Node counts are similar. ASP graphs run from 14 to 36 nodes, with mean 20.3. Procedural graphs run from 14 to 33, with mean 21.8.

Mission linearity is the fraction of nodes on the unique path from the start to the exit. In the ASP sample the minimum is 0.103 and the maximum is 0.889. In the procedural sample the minimum is 0.107 and the maximum is 0.563. The lowest scores are close to one another, and the highest procedural score sits inside the ASP range. The ASP sample is the one that reaches graphs in which the start–exit path holds most of the nodes.

Map linearity scores how rarely a non-leaf has more than one child. The ranges overlap from 0.625 to 0.909. Above 0.909, only the ASP sample continues, up to 0.971. Below 0.625, only the procedural sample continues, down to 0.500. Neither sample is a pure chain. The higher ASP mean is a difference in where the samples concentrate.

Path redundancy is the fraction of nodes outside the exit mission. Both samples score 0 on every graph. The acceptance rule allows as many as four side-room nodes, and a graph that used them would score above 0. Neither default sample contains such a graph.

Figure 1 draws the same 2,000 graphs as two-dimensional histograms on the unit square. Each axis is split into 18 equal bins. Color is the number of graphs in a bin. The two panels in a column share a scale, and the top of that scale is the fullest bin in the column. The path-redundancy columns sit on 0, so they do not set the scale of the map-versus-mission column.

![Expressive range of the ASP and matched procedural samples](figures/fig01_expressive_range.png)

*Figure 1. Expressive range of 1,000 ASP graphs and 1,000 matched procedural graphs. Path redundancy lies on 0 for both rows. In the first column the clouds overlap, and the ASP cloud extends farther toward high mission linearity and high map linearity.*

## 8.2 Spine Controllability

The short-spine and long-spine conditions use the same target bands on both generators. A short spine is at most 5 nodes. A long spine is at least 10. The implementations differ, as Chapter 7 states. ASP adds a constraint and still searches, so a short ASP spine may be any length from 3 through 5. The procedural short spine is built as start, socket, and exit, and every accepted graph in that cell has spine length 3. Each cell is 200 graphs. The baseline row is the first 200 graphs of Section 8.1.

| | ASP baseline | ASP short | ASP long | Procedural baseline | Procedural short | Procedural long |
| --- | --- | --- | --- | --- | --- | --- |
| Mission linearity, mean | 0.370 | 0.236 | 0.551 | 0.253 | 0.130 | 0.578 |
| Mission linearity, minimum | 0.125 | 0.115 | 0.367 | 0.107 | 0.088 | 0.357 |
| Mission linearity, maximum | 0.765 | 0.357 | 0.929 | 0.500 | 0.200 | 0.783 |
| Map linearity, mean | 0.828 | 0.818 | 0.843 | 0.735 | 0.759 | 0.778 |
| Spine length, mean | 7.36 | 4.48 | 10.58 | 5.35 | 3.00 | 13.60 |

*Spine controllability, 200 graphs per cell. The baseline cells are the first 200 graphs of the expressive-range sample. Path redundancy is 0 in every cell.*

Shortening the spine moves the mission-linearity mean down, from 0.370 to 0.236 for ASP and from 0.253 to 0.130 for the procedural generator. Lengthening it moves the mean up, to 0.551 and 0.578. Map linearity stays in the same high region in every cell. The procedural short-spine cloud is the tight one, because that construction fixes the spine at 3 while the ASP constraint allows the whole band from 3 to 5. The ASP short-spine mean length is 4.48.

![Spine controllability](figures/fig02_spine_controllability.png)

*Figure 2. Map linearity against mission linearity for the baseline, the short spine, and the long spine. Each panel is 200 graphs. Short spines sit lower on mission linearity. Long spines sit higher. Map linearity stays high. The procedural short-spine cloud is the narrow band.*

## 8.3 Optional Rooms

The optional-room condition adds exactly two empty leaves that are legal dead ends and are absent from `needed_for`. All 200 graphs of each generator contain those two nodes, and path redundancy is above 0 in every one of them. The ASP mean is 0.171, with minimum 0.074 and maximum 0.250. The procedural mean is 0.102, with minimum 0.061 and maximum 0.222.

The count of nodes outside the exit mission is not always two. The mission closure also excludes structural nodes that lead only into an optional branch. The side-room cap still stops the count at four. In the ASP sample, 28 graphs have 2 nodes outside the mission, 33 have 3, and 139 have 4. In the procedural sample, 140 graphs have 2, 44 have 3, and 16 have 4.

On the baseline samples in Section 8.1, path redundancy is 0 because those graphs have no optional structure for the closure to exclude. The metric responds once that structure is introduced. These samples are a changed design space, and they are not pooled with the baseline heatmaps.

![Optional rooms](figures/fig03_optional_rooms.png)

*Figure 3. Mission linearity against path redundancy for exactly two optional rooms, 200 graphs each. Both clouds sit above 0. The ASP cloud is wider. The axes remain the unit square, so the occupied region is a small part of the possible range.*

## 8.4 Packing

The realized-level experiment offers the first 100 graphs of each controllability condition to the packer of Chapter 6, with 80 placement attempts. A graph that produces no level is a packing failure. It is not recorded as an unsolvable level. Packing success on the baseline graphs is 41 of 100 for ASP and 61 of 100 for the procedural generator. Across the four conditions the counts are 41, 46, 59, and 19 for ASP, and 61, 82, 79, and 42 for the procedural generator, in the order baseline, short spine, long spine, and optional rooms.

On the baseline graphs, packing success is associated with graph size. Packed ASP graphs have mean size 17.7, and unpacked ASP graphs have mean size 21.3. Packed procedural graphs have mean size 20.2, and unpacked procedural graphs have mean size 24.4. Map linearity does not separate the packed graphs from the unpacked ones. Maximum branching factor is more strongly associated with packing success.

| | ASP, branching factor ≤ 4 | ASP, branching factor ≥ 5 | Procedural, branching factor ≤ 4 | Procedural, branching factor ≥ 5 |
| --- | --- | --- | --- | --- |
| 19 nodes or fewer | 22/22 | 10/26 | 20/20 | 3/3 |
| 20 nodes or more | 9/13 | 0/39 | 33/57 | 5/20 |

*Packing success on the 100 baseline graphs, by graph size and maximum branching factor. Each cell is packed graphs over graphs in that band.*

Sixty-five of the 100 ASP graphs have maximum branching factor at least 5, and the largest factor in that sample is 13. Twenty-three of the 100 procedural graphs have maximum branching factor at least 5, and none exceeds 7. Several of those high-degree graphs still pack, including 10 of 26 ASP graphs of 19 nodes or fewer. The ASP sample contains more high-degree nodes, creating more placement contention around the four sides of a parent. This is an interaction between generator topology and the current packer. It is not a claim that procedural generation is inherently easier to lay out.

![Packing and maximum branching factor](figures/fig04_packing_branching.png)

*Figure 4. Graph size against maximum branching factor for the 100 baseline graphs of each generator. Filled points packed. Open points did not. Dashed lines mark 19 nodes and branching factor 4.*

## 8.5 Solvers on Packed Levels

Every packed level in all eight cells was solved by the room solver and by the tile solver. Every one of those searches reported 0 dead-end states, and every reachable state could still reach a win. Changing the spine length, and adding two optional rooms, did not break progression on the levels that packed. Solvable and dead-end-free coincided in this sample. They remain separate outcomes. Solver comparisons are conditioned on successful geometric embedding, so these levels may differ structurally from the graph samples in Sections 8.1 through 8.3.

| | Baseline | Short spine | Long spine | Optional rooms |
| --- | --- | --- | --- | --- |
| Packed, of 100 | 41 | 46 | 59 | 19 |
| Room states, median | 10 | 12 | 10 | 10 |
| Tile states, median | 2,598 | 3,362 | 3,861 | 5,104 |
| Compression, median | 260 | 260 | 307 | 550 |
| Room length, median | 5 | 5 | 4 | 3 |
| Tile length, median | 113 | 127.5 | 103 | 97 |
| Representative revisit | 34/41 | 42/46 | 34/59 | 11/19 |

*ASP solver results on the levels that packed.*

| | Baseline | Short spine | Long spine | Optional rooms |
| --- | --- | --- | --- | --- |
| Packed, of 100 | 61 | 82 | 79 | 42 |
| Room states, median | 6 | 6 | 6 | 10 |
| Tile states, median | 56,290 | 48,292 | 25,474 | 19,312 |
| Compression, median | 6,411 | 4,182 | 3,303 | 2,886 |
| Room length, median | 3 | 3 | 3 | 3 |
| Tile length, median | 159 | 183 | 156 | 149 |
| Representative revisit | 54/61 | 82/82 | 78/79 | 38/42 |

*Matched procedural solver results on the levels that packed. In both tables, compression is the median of the per-level ratios of tile states to room states. Room length is gate crossings. Tile length is tile steps. Representative revisit is the first breadth-first parent chain, not a claim about every shortest path.*

The room solver searches far fewer states than the tile solver in every cell, and the two solvers agree on solvability. On the baseline levels the room medians are 10 and 6 states. The tile medians are 2,598 and 56,290. The means are larger than the medians, especially for tile search: the baseline means are 4,955 states for ASP, from 835 to 20,642, and 91,055 for the procedural generator, from 1,216 to 742,786. Procedural levels have the larger tile search in all four conditions. On the baseline packed levels that difference goes with chip count. The median chip count is 3 on the packed ASP levels and 8 on the packed procedural levels, and the median number of chips in the fullest flood room is 2 against 5. The rank correlation of chip count with tile states is 0.83 for ASP and 0.94 for the procedural generator. Open-floor area and the gate split also vary, so the association is not a claim that chip count is the only influence, and it is not a claim that the procedural levels are a harder progression. Their median room search on the baseline is 6 states.

![Room and tile state spaces on baseline packed levels](figures/fig05_solver_states.png)

*Figure 5. Reachable states on the baseline levels that packed. The room solver is on a linear scale. The tile solver is on a logarithmic scale. Black lines are medians.*

![Median tile states by condition](figures/fig06_tile_states_by_condition.png)

*Figure 6. Median tile states by condition, among levels that packed. The procedural bar is the taller one in every condition.*

Spine length changes mission linearity on the packed graphs and changes the shortest room solution much less. Packed mission-linearity medians are 0.45, 0.25, and 0.59 for ASP baseline, short spine, and long spine, and 0.27, 0.13, and 0.59 for the procedural generator. Median room length stays at 5, 5, and 4 gate crossings for ASP, and at 3, 3, and 3 for the procedural generator. The gate-count median on those packed maps stays at 3 for ASP and 2 for the procedural generator. Extra spine nodes are open rooms. The gated-room construction merges them unless a lock or the socket separates them, so a longer generation-graph spine is not a longer sequence of gates.

![Median room-solution length by condition](figures/fig07_room_length_by_condition.png)

*Figure 7. Median shortest room solution, in gate crossings. Packed mission-linearity medians, in the same order, are 0.45, 0.25, 0.59, and 0.35 for ASP, and 0.27, 0.13, 0.59, and 0.23 for the procedural generator.*

Among the levels that packed, the optional-room condition produced different state-space distributions, but the low packing rate, particularly 19 of 100 for ASP, limits direct comparison with baseline. The firmer result is that path redundancy remains positive after packing. The median on the packed optional levels is 0.20 for ASP and 0.10 for the procedural generator, against 0 on every packed baseline level. Median room length does not rise. It is 3 gate crossings for both generators.

The representative shortest room path revisits a gate on most packed levels. On the procedural short-spine levels the count is 82 of 82. That count means the reconstructed path crosses some gate twice. It does not mean every shortest solution must.

## 8.6 One Packed Baseline Level

The tenth accepted graph of the ASP sample in Section 8.1 is index 9 of the realized baseline. It is one of the 41 baseline graphs that packed. The placement stream for that index starts at 1,009, as Section 7.9 defines it. The graph has 16 nodes. Mission linearity is 0.250, which is 4 of the 16 nodes on the start–exit path. Map linearity is 0.850. Path redundancy is 0. The spine has 4 nodes, and the maximum branching factor is 5.

The level is untimed and requires 5 chips. It contains one yellow key and one yellow lock. Packing the 16 nodes produces three flood rooms. Four of the chips, and the yellow key, are in the start room. The fifth chip is in the room beyond the yellow lock. The exit is beyond the socket. The structural spine is the start, one open room, the socket, and the exit. The fifth chip hangs off that open room, behind the yellow lock.

The room solver finds a win. It explores 6 states. The shortest solution contains three gate traversals: the yellow lock into the room that holds the last chip, the same lock back again, and then the socket. There are 0 dead-end states, and every reachable state can still win. The representative shortest path therefore revisits a gate.

The tile solver, run on the same level, also finds a win. It explores 7,170 states. The shortest solution is 119 tile steps. There are 0 dead-end states, and every explored state can still win. The ratio of tile states to room states on this level is 1,195.

The two searches agree that a solution exists and that the reachable state space contains no dead end. Four chips share the start flood room, so the room solver collects them on entry while the tile solver still accounts for each chip. The generation-graph spine has 4 nodes, and the shortest room solution has 3 gate crossings. Open rooms merge unless a lock or the socket separates them. The same merge is what keeps the room-solution lengths in Section 8.5 short when the generation-graph spine grows.

![Packed ASP baseline level](figures/fig08_baseline_example.png)

*Figure 8. Index 9 of the ASP baseline, the tenth accepted graph of the expressive-range sample, after packing. The playable map, the 16-node generation tree, and the three rooms reconstructed by the room solver.*
