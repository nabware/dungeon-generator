# 7. Experimental Methodology and Metrics

The preceding chapters define how a dungeon graph is generated, how a packed map is searched, and how a graph becomes a 32×32 level. This chapter defines the three experiments that use those procedures, and the quantities later chapters report.

The first experiment scores generation graphs, before any rectangle is placed. The second asks whether those graphs can be steered. The third packs a smaller sample of each steering condition into the 32×32 grid and runs both solvers. Each generator produces accepted graphs under the target constraints of Chapter 5. The graph scores are three structural metrics taken from the dungeon-generation measures of Smith, Padget, and Vidler (2018). The spread of each generator is then read in the expressive-range sense of Smith and Whitehead (2010): not as a single typical dungeon, but as the distribution of many dungeons across the same axes.

Mission linearity, map linearity, and path redundancy use the `leads_to` tree and the exit mission. They do not use room rectangles, bridge tiles, or the solver. A difference on these axes is a difference in the graphs the two procedures emit. Packing success is a separate rate, taken over the graphs that were offered to the packer. Solver statistics are computed only for levels that packed. A graph that uses every placement attempt without producing a level has no level to solve, and it is not recorded as an unsolvable level.

## 7.1 Generators, Seeds, and Acceptance

An accepted ASP graph is one answer set of the program in Chapter 5. An accepted procedural graph is one tree that has passed construction, dead-end repair, and the side-room and softlock filters. Graphs that fail those checks are not scored. Each experiment records the number of graphs actually returned. Summary tables for the graph metrics report the count, the mean, and the minimum and maximum.

ASP graphs are fresh one-model solves. Each search uses the Clingo 5.4 command-line executable, asks for one model, and sets the default sign at random from a numeric seed. The search does not continue into the neighboring answer sets of the same run. The first try uses the base seed, and each later try uses the next integer. A seed that returns no accepted graph is skipped. The optional green key follows the seed of that solve, on for an odd seed and off for an even one. Softlock constraints stay inside Clingo. The default structural setting is the one in Chapter 5: empty dead ends are rejected, and pickups are not forced to be leaves. This is not a uniform draw from every answer set of the program. It is a reproducible sequence of independent solves. The Python interface to Clingo is not used for these samples, because that interface and the 5.4 executable do not return the same model for the same seed.

The procedural generator draws one graph at a time from a single random stream. It uses the same node-count bounds and the same acceptance rules. Its construction is the narrower one already described: pickups are attached as leaves, and consumable colors are assigned in a fixed order. Pickup candidates are sorted before they are shuffled, so the stream is fixed by its seed.

The ASP base seed is 1. The procedural stream begins at 10,001. The expressive-range sample is one run of that procedure for each generator. The controllability baseline is the first 200 graphs of that run. Each steered condition restarts at the same seed under its own constraint. The realized-level sample takes the first 100 graphs of the matching controllability condition. Replaying the finalized code from these seeds rebuilds the samples.

## 7.2 Mission Linearity

Mission linearity asks how much of the graph lies on the direct route from the start to the exit. In the rooted tree that route is unique. The score is the number of nodes on that path, including the start and the exit, divided by the number of nodes in the graph.

A value near 1 means the path from the start to the exit visits almost every node. The dungeon is a long chain, and few nodes sit off that chain. A lower value means the path is a smaller fraction of the graph: more of the dungeon is off the direct route, either as a branch that the path does not need or as a mission detour that is not on the structural spine. The measure does not count tile steps, and it does not ask whether the player must visit a side branch to collect a key. Whether such an off-spine branch is nevertheless required for completion is reflected in the exit-mission calculation used for path redundancy.

Because the score is a ratio, a long path through a large graph can score below a shorter path through a small one. The recorded node count is what makes those two cases distinguishable. In these trees the numerator is the spine length defined in Section 7.8. Mission linearity is that length divided by the number of nodes.

## 7.3 Map Linearity

Map linearity asks how little the tree branches. It looks at each node that has at least one child and classifies that node by its number of children. A node with one child counts as linear. A node with two children counts as half linear. A node with three or more children counts as not linear. Leaves are omitted, because a leaf has no continuation to classify. The score is

(n₁ + 0.5 n₂) / (n₁ + n₂ + n₃),

where n₁, n₂, and n₃ are the numbers of nodes with one child, two children, and three or more children. The denominator is every non-leaf.

A pure chain scores 1: every non-leaf has exactly one child. Each extra child pulls the score down, and a node with three or more children pulls it down further than a node with two. The measure uses the children in the rooted tree. It does not count doors on the packed map, and two graphs with the same mission linearity can still differ here if one of them branches more often off the path.

## 7.4 Path Redundancy

Path redundancy measures the proportion of nodes outside the exit mission. For both generators, the exit mission is computed with the same closure over structural parent links and `needed_for` dependencies. Starting from the exit, structural ancestors are included, along with nodes `needed_for` mission nodes and their ancestors. This process continues until no additional mission nodes are added. If n is the total number of nodes and c is the number of nodes in the resulting mission set, path redundancy is

(n − c) / n.

A value of 0 means every node participates in the exit mission. Larger values mean a greater proportion of the graph lies outside that mission. Under the default acceptance rules, accepted graphs contain at most four side-room nodes, so path redundancy is at most 4/n. The optional-room condition in Section 7.8 is the setting that gives the closure nodes it can exclude.

## 7.5 Node Count and Maximum Branching Factor

Node count is the number of nodes in the generation graph. It is recorded with the three metrics. It is not a fourth expressive-range axis. It is the denominator of mission linearity and of path redundancy, and map linearity divides by the number of non-leaves rather than by this count.

Maximum branching factor is the largest number of children of any one node. Map linearity averages branching across the tree and can hide one node with many children. The factor is a graph property, available before packing. Experiment 3 records it because the packer of Chapter 6 places every child on one of the four sides of its parent, with a one-tile gap. The factor is the local count that placement has to satisfy.

## 7.6 Why Leniency Is Omitted

Smith, Padget, and Vidler (2018) report a fourth measure, leniency, beside the three used here. In that setting leniency reflects how much of a dungeon is safe rather than occupied by enemies or hazards. The expressive-range literature uses the same idea more broadly: a lenient level is one that threatens the player less often.

This project has no monsters, damaging tiles, or combat. The gates it does have are the colored locks and the chip socket. Those gates are progression constraints. They already determine `needed_for`, the exit mission, and path redundancy. Counting a lock as a loss of leniency would record the mission structure a second time and call it safety. The number would not mean what leniency means in the work this experiment follows.

Leniency is omitted for that reason. It is not a claim that the generated dungeons are equally forgiving, and it is not a hidden fourth axis. If a later model adds hazards that the player can be harmed by, leniency can be defined on those tiles. It should not be improvised from the lock count.

## 7.7 Natural Expressive Range

The first experiment asks each generator for 1,000 accepted graphs under the default bounds of Chapter 5. Optional rooms are off. Spine length is not constrained. The ASP sample is the independent one-model sequence of Section 7.1, from base seed 1. The procedural sample is one stream from seed 10,001. The samples are aligned by constraints. They are two procedures aimed at one design space, and the metric comparison asks how their graphs occupy that space.

For every accepted graph the experiment records mission linearity, map linearity, path redundancy, and the number of nodes. This experiment does not pack or solve those graphs. Section 7.9 packs the first 100 graphs of each generator, and the first 100 of each steered condition. A solved embedded example does not stand in for either sample.

The same graphs are drawn as two-dimensional histograms on the unit square. Each axis is split into 18 equal bins. Color is the number of generated graphs in a bin. The two panels in a column share a scale, and the top of that scale is the fullest bin in the column. The columns are map linearity against mission linearity, map linearity against path redundancy, and mission linearity against path redundancy. One row is ASP. The other is the matched procedural generator. The plots appear in the Results chapter. This section defines the quantities and the bins.

## 7.8 Structural Controllability

The expressive-range sample describes what each generator produces when its structural bounds are left at the defaults. Controllability asks whether the same generator can be aimed at a different part of that space. Four conditions are run on both generators, with 200 accepted graphs per generator per condition. Summary tables again report the count, the mean, and the minimum and maximum of the graph metrics.

The baseline condition leaves the controls off. Its 200 graphs are the first 200 accepted graphs of the expressive-range sample in Section 7.7. The heatmap row is that prefix, read at the same sample size as the steered rows. The three steered conditions restart at the seeds of Section 7.1, so they are not a continuation of the expressive-range stream.

The short-spine and long-spine conditions set the same target bands for both generators. The implementations differ. The steered quantity is the spine length: the number of nodes on the structural path from the start to the exit, including both ends. In these trees that path is the numerator of mission linearity. A short-spine target requires that length to be at most 5. A long-spine target requires it to be at least 10. ASP expresses the target as a constraint on the same program, `spine_max=5` or `spine_min=10`, and each graph is still the first accepted model of a fresh one-model solve. With `spine_max=5`, any spine from the shortest legal path up through 5 can be returned. The procedural short spine is built as the start, then the socket, then the exit, so the constructed spine has length 3, and the other rooms hang on a side chain. A procedural graph is kept only when its measured spine meets the stated band. The procedural long-spine condition constructs the exit path so that the measured spine is at least 10 nodes.

A fourth condition adds exactly two optional rooms. An optional room is an empty leaf. It is a legal dead end, and it is omitted from `needed_for`. ASP adds the two nodes by the constant `optional_rooms=2` and forbids either node from having a child. The procedural builder attaches the two leaves after the rest of the tree, under a parent other than the socket or the exit, and the dead-end repair is allowed to leave them as leaves. Because those leaves are outside the exit mission, path redundancy can rise above 0. Nodes that exist only as structure above an optional leaf are also outside the mission, unless some other mission dependency already includes them. The side-room cap of four still applies, so a graph can contain two optional rooms and as many as two further nodes outside the mission. This condition changes the design space. Its graphs are not pooled with the baseline sample.

Each accepted graph records the three metrics, the node count, the spine length, and the number of attempts used to obtain it. An ASP attempt is one Clingo invocation. A procedural attempt is one construction inside the sampler. The two counts describe different work, and they are not a shared measure of which generator was easier to steer. Histograms for these conditions use the same 18 bins and the same unit-square axes as Section 7.7. Within one figure, every panel shares a color maximum equal to the fullest bin in that figure. The spine figure places the 200-graph baseline, the short spine, and the long spine in three rows, with ASP and the matched procedural generator in two columns, and it plots map linearity against mission linearity. The optional-room figure plots mission linearity against path redundancy.

## 7.9 Realized Levels and Solvers

The third experiment takes each of the four conditions in Section 7.8 and asks what happens after packing and search. It uses 100 graphs from each generator in each condition. Those graphs are the first 100 accepted graphs of the matching controllability condition. The baseline graphs are therefore also the first 100 graphs of the expressive-range sample in Section 7.7. The steered graphs are the restarts described in Section 7.8, packed with the same packer and searched with the same solvers.

Both generators use the rectangle packer of Chapter 6. Each graph receives 80 full placement attempts. The placement random stream for the graph at index i is started at 1,000 + i. A graph that produces a 32×32 level inside those attempts is packed. A graph that does not is a packing failure. Packing success is the number of packed graphs divided by the 100 graphs requested. It is reported on its own. It is not a solvability rate.

A packed level is passed to both solvers of Chapter 4. The room solver and the tile solver each search the full reachable state space of their representation. A level is room-solved when the room solver finds a win, and tile-solved when the tile solver finds a win. Agreement is whether those two answers match. Dead-end states are the reachable states from which no win remains, as Chapter 4 defines them. A level can be solved and still contain dead ends, so the dead-end-free outcome is recorded separately from solvability. Both rates are taken over the levels that packed. Unpacked graphs stay in the packing denominator and drop out of the solver denominator.

Solver comparisons are conditioned on successful geometric embedding, so the realized levels may differ structurally from the graph samples in Sections 7.7 and 7.8. A packed subset that contains fewer nodes, fewer chips, or a lower maximum branching factor is a selected subset. It is not a second draw of the expressive-range population. On a packed level the experiment also records, for interpretation rather than as expressive-range axes, the chip count, the number of gates, the number of flood rooms, the largest number of collectibles in one flood room, the maximum branching factor, and the number of walkable tiles. A flood room is a connected open region. Locks and the socket are its boundaries. Chips and keys that share a flood room are separate tile-solver collectibles and one room-solver collection.

## 7.10 Derived Solver Metrics

The room-state count is the number of reachable states in the room solver. The tile-state count is the number of reachable states in the tile solver. Summaries of these counts report the median as well as the mean, the minimum, and the maximum, because a small number of levels can dominate the mean.

Compression compares the two searches on the same packed level. For each level that both solvers finish, the ratio is the tile-state count divided by the room-state count. The reported compression is the median of those per-level ratios. It is not the median tile-state count divided by the median room-state count.

A room length is the number of gate crossings on a shortest room solution. A tile length is the number of tile steps on a shortest tile solution. The two lengths stay in those units. A gate crossing is not a tile step, and the two numbers are not placed on one scale.

Gate revisitation is recorded for one representative shortest room path. A separate room breadth-first search keeps the first parent of each state and stops at the first winning state. The walk back from that state is the path that is checked. A gate that appears twice on that path is a revisit. The fraction is the number of packed, room-solved levels whose representative path revisits a gate, divided by the number of room-solved levels. A revisit shows that this shortest path crosses some gate twice, and therefore that at least one shortest solution does. Another shortest path of the same length may differ. The measurement does not show that every shortest solution revisits a gate.
