# 5. Constraint-Based Dungeon Generation

This chapter describes how a dungeon graph is produced. Both generators build the rooted tree and the `needed_for` relations defined in Chapter 3. They do not assign coordinates. Placement on the 32×32 grid is a later step, and the solver of Chapter 4 remains the check on the map that results.

The two generators are designed around the same target constraint set so that their outputs can be compared under similar structural and progression requirements. An answer-set program asks Clingo for a graph that satisfies every constraint at once. The matched procedural generator grows a tree by random parent choices, repairs one structural defect, and rejects a sample that still violates those rules.

| Element | Shared rule |
| --- | --- |
| Start, exit, and socket | Always present |
| Empty rooms | 6 to 15 |
| Consumable key-and-lock pairs | 1 to 3, each a distinct color |
| Chips | 3 to 10, each required by the socket |
| Green key | Optional. When present, one reusable key and 1 to 3 green locks |
| Exit | A leaf whose only parent is the socket |
| Adjacent gates | A lock or the socket is never the parent of another lock or the socket |
| Dead ends | By default, a node with no child is a key, a chip, or the exit. The optional-room control also permits designated empty leaves |
| Side rooms | At most 4 nodes outside the exit mission |
| Softlocks | A required key or chip is not placed behind the gate that requires it, and lock dependencies do not cycle |

*Acceptance rules shared by the ASP generator and the matched procedural generator. Counts are inclusive.*

## 5.1 ASP Generator

The ASP generator is a Clingo program in the dungeon-graph style of Smith, Padget, and Vidler (2018). Their program builds a tree of rooms and a separate mission relation for an action-adventure dungeon. This program keeps that split and uses Chip’s Challenge vocabulary: chips, a socket, consumable colored keys, and one reusable green key.

### 5.1.1 ASP Representation of the Dungeon Tree and Mission Dependencies

The program always includes a start node, an exit node, and a socket node. Choice rules then decide which other nodes exist. The number of empty rooms is between 6 and 15. The number of chips is between 3 and 10. The consumable locks are a subset of three colored locks, of size 1, 2, or 3, and each chosen lock adds exactly one key of the same color. A flag supplied from outside the program includes or omits the green key. When the green key is included, the program adds between one and three green locks. In the samples used for comparison, that flag alternates with the seed, so about half of the answer sets contain a green key.

The tree is the `leads_to` relation. A fact `leads_to(start, start)` marks the root. Every other node chooses exactly one parent, and that parent must already appear in `leads_to`. The result is a tree rooted at the start. The start self-loop is a marker, not a corridor.

Mission dependencies are derived from the nodes that were chosen. They are not a second set of free choices. Each consumable key is `needed_for` its own lock. The green key is `needed_for` every green lock. Each chip is `needed_for` the socket. The socket is `needed_for` the exit. As in Chapter 3, `leads_to` says where a connection exists, and `needed_for` says what must be obtained before a gate can be used.

### 5.1.2 Structural Constraints

Integrity constraints remove tree shapes that the choice rules would otherwise allow.

The exit has no child. The socket’s only child is the exit, so the socket is the last gate on the structural path out of the dungeon. A gate is a colored lock, a green lock, or the socket. Two gates are never adjacent: the parent of a gate is an empty room, a pickup, or the start. A lock and the socket are therefore separated by at least one node that is not itself a gate.

A dead end is a node with no child. Under the default rules, every dead end is a pickup or the exit. A pickup is a key or a chip. An empty room or a lock must have a child, so a branch cannot stop on a room that contains nothing to collect. The exit is the one non-pickup leaf, because the socket is required to lead there.

A node is on the exit mission when it is the exit, when it is a structural ancestor of a node already on that mission, or when it is `needed_for` a node already on that mission. The `needed_for` clause pulls in every chip, because every chip is required by the socket, and it pulls in a key whose lock lies on the way to the exit. The ancestor clause then pulls in the nodes above that key. A side room is any node outside this set. An empty branch that the exit mission does not depend on, or a lock that is not on the way out and the key that opens only that lock, can fall in the side-room set. The default program rejects a graph with five or more side rooms, so at most four nodes sit off the mission.

An alternate setting, not used in the comparison, changes these bounds. It raises the minimum number of empty rooms, locks, and chips, and it requires every pickup to be a dead end. The comparison uses the default setting above. Section 5.3 adds a different pair of controls, on spine length and on optional rooms. Those controls are off in the default comparison.

### 5.1.3 Progression Constraints

The structural rules decide the shape of the tree. The progression rules decide what that tree demands of the player.

Every chip participates in the mission, because each chip is `needed_for` the socket and the socket is `needed_for` the exit. There is no optional chip in this design space. A consumable key participates in the mission when its lock lies on the way to the exit. A consumable key opens one lock and is then spent. The green key, when present, stays available for every green lock. Nothing in the program places a second key of a color that already has one, and nothing pairs a key with a lock of a different consumable color.

These relations constrain order without adding tree edges. A key may hang on a branch away from its lock. The branch is still part of the mission when the lock is on the way to the exit, which is why that key is not counted as a side room. The socket-before-exit rule puts the chip requirement at the end of the structural path. Keys may be required earlier, where their locks sit in the tree.

### 5.1.4 Softlock Prevention Encoded in Clingo

A tree can satisfy every structural rule and still be impossible. If the only blue key is in the subtree of the blue lock, the key cannot be collected until the lock is open, and the lock cannot be opened until the key is collected. A second failure is a cycle across locks: the red key lies behind the blue lock, and the blue key lies behind the red lock. Either arrangement is a softlock in the mission graph.

The program forbids both. For a gate L, a node N is under L when N is a strict descendant of L. An integrity constraint rejects `needed_for(Src, Dst)` whenever Src is under Dst. The item that opens a gate cannot be placed in that gate’s subtree. A second rule records a dependency when the item needed for one gate lies under a different gate. A further constraint rejects a cycle among those dependencies.

With these constraints enabled, which is the default, Clingo returns only answer sets that already satisfy them. If they are switched off, the same descendant test is applied after Clingo returns, and a model that fails it is discarded. The comparison leaves the constraints on, so softlock rejection happens inside the solver rather than as a later filter.

The test is about the abstract tree. It keeps a required key or chip from sitting wholly beyond the gate that depends on it. It does not, by itself, establish that the embedded 32×32 level is solvable. Spatial realization can merge multiple generation nodes into the same open region, which is why Chapter 4 checks the realized map independently.

### 5.1.5 Generation of Answer Sets

Clingo grounds the program and searches for an answer set satisfying all choice rules and integrity constraints. Each sample is a fresh one-model solve. The search uses the Clingo 5.4 command-line executable, asks for one model, and sets the default sign at random from a numeric seed. It does not continue into later answer sets of the same run. The Python interface to Clingo is not used for these samples, because that interface and the 5.4 executable do not return the same model for the same seed. The first try uses the base seed, and each later try uses the next integer. A seed that returns no accepted graph is skipped. The green-key flag follows that seed, on for an odd seed and off for an even one. The answer set is the collection of `node`, `leads_to`, and `needed_for` atoms read by the next step.

### 5.1.6 Conversion of Answer Sets into the Python Generation Graph

The atoms Clingo shows are read into the generation graph used by the rest of the project. Each `node` atom becomes a node labeled by its role: start, exit, socket, empty room, chip, key, or lock. Each `leads_to` atom other than the start self-loop becomes a parent-child link. Each `needed_for` atom becomes a mission dependency. Nodes derived to lie on the exit mission, and nodes derived to be side rooms, are stored with the graph because path redundancy is computed from that partition.

The object that results is the generation representation from Chapter 3. It records intended progression. It does not record room sizes, corridors, or tile coordinates. Those are assigned only when a graph is later embedded.

## 5.2 Matched Procedural Generator

The matched procedural generator is an imperative sampler for the expressive-range comparison. It draws node counts from the same ranges, builds the same `needed_for` pairs, and accepts a tree only when the structural, side-room, and softlock rules in the table above hold. It does not search a constraint program. It proposes a tree, repairs dead ends, and discards the proposal when another check fails.

The sampler is the graph-level baseline. It returns a tree and the metrics of that tree. It does not pack rooms onto the 32×32 grid.

### 5.2.1 Same Abstract Tree and Mission Dependencies

A sample begins by drawing the same kinds of nodes the choice rules allow. The empty-room count is drawn uniformly from 6 to 15, the chip count from 3 to 10, and the number of consumable pairs from 1 to 3. Each consumable pair is a distinct color with its own key. The green key is included with probability one half. When it is included, the sample adds one to three green locks, and that one key is `needed_for` each of them. Every chip is `needed_for` the socket, and the socket is `needed_for` the exit.

The acceptance rules are the shared rules in the table above. The construction procedure is narrower than the full set of answer sets in one respect that does not change those rules. Clingo may place a key or a chip in the interior of the tree, with other nodes below it, provided every true leaf is still a pickup or the exit. This sampler attaches pickups as leaves and leaves them as leaves. A legal ASP tree with an interior pickup is outside the trees this procedure emits. Accepted procedural trees still satisfy the dead-end rule, the gate rule, the side-room cap, and the softlock test.

Color selection differs in the same limited way. Clingo may choose any subset of the three consumable colors. This sampler assigns colors in a fixed order as the pair count increases: one pair is the first color, two pairs are the first two colors, and three pairs are all three. Mission linearity, map linearity, and path redundancy do not depend on which color a pair uses. They depend on the tree and on which nodes the mission requires.

### 5.2.2 Random Legal Parent Attachment

The default tree is grown from the start in three phases. Section 5.3 replaces this attachment for the short-spine and long-spine controls. At each attachment the parent is drawn uniformly from the nodes already in the tree that keep the new edge legal. Pickup lists are sorted before they are shuffled, so a given seed rebuilds the same stream.

Empty rooms and locks, including green locks when they were drawn, are shuffled and attached first. A lock is not given a parent that is already a gate, so two gates are not placed adjacent during construction. The socket is attached next, to a node that is not a gate. The exit is then attached to the socket, which makes the socket the exit’s only parent and gives the socket a child. Keys and chips are shuffled and attached last. Their parent may be any node already in the tree except the exit, and the gate rule is applied again. A phase with no legal parent abandons the sample.

Attaching pickups last is what makes them leaves. The earlier nodes, empty rooms and locks, are already in the tree and can receive those pickups as children.

### 5.2.3 Structural Dead-End Repair

Random attachment can leave an empty room or a lock with no child. Under the shared rules that node is an illegal dead end. The exit is allowed to be a leaf, and a key or chip is allowed to be a leaf, so those nodes are not repaired.

Repair moves an existing pickup leaf onto the illegal dead end, so the dead end gains a child and the pickup remains a leaf. The move is repeated until every non-pickup node other than the exit has a child, or until a small attempt limit is reached. If the illegal dead ends remain, the sample is abandoned. A follow-up check confirms that every remaining leaf is a pickup or the exit.

This is the only edit the sampler makes to a tree it has already built. It does not reattach locks, move the socket, or rewrite `needed_for`.

### 5.2.4 Post-Generation Softlock and Side-Room Checks

After repair, two filters apply the remaining shared rules.

The side-room check builds the same exit mission used in the ASP program. The exit is included. Structural ancestors of included nodes are included. A node that is `needed_for` an included node is included. If five or more nodes fall outside that set, the sample is rejected.

The softlock check is the same descendant test the ASP program encodes. If a key or chip is a strict descendant of the gate it is `needed_for`, the sample is rejected. If the item required by one gate lies under a different gate, that second gate becomes a dependency of the first. A cycle among those dependencies is rejected. Repair can create either failure, because moving a pickup under a lock can place a key behind the lock that requires it. The check runs after repair, so a repaired tree is not accepted until the mission is still acyclic in this sense.

### 5.2.5 Rejection or Repair of Invalid Structures

Dead ends are repaired. Every other failure rejects the sample: no legal parent during attachment, a repair that cannot clear the illegal leaves, five or more side rooms, or a softlock. The sampler draws a new set of nodes and a new tree. It stops at the first tree that passes.

An accepted sample is a generation graph in the sense of Chapter 3: a rooted tree plus `needed_for`. It has survived the same acceptance rules as an ASP answer set, by construction and filtering rather than by constraint solving. The two sets of accepted graphs are aligned with the shared acceptance rules. They are not the same distribution, and the leaf-pickup construction omits some trees Clingo can still return. Those are reasons the later expressive-range comparison is a comparison of generators, not a check that the two procedures emit identical graphs.

## 5.3 Experimental Structural Controls

The default program and the default sampler leave spine length unconstrained and add no optional rooms. The same generators can be aimed at a shorter spine, a longer spine, or exactly two optional rooms. The target is the same for both generators. The implementations differ. These controls are off in the expressive-range comparison. They define the steered samples of Chapter 7.

The steered quantity for the first two controls is the spine length: the number of nodes on the structural path from the start to the exit, including both ends. In these trees that path is the numerator of mission linearity. It is not the exit-mission closure. A short spine is at most 5 nodes. A long spine is at least 10.

ASP expresses the target as a constraint on the program in Section 5.1. The constants `spine_min` and `spine_max` default to 0 and 99, and those defaults do not reject a graph. A short-spine sample sets `spine_max=5`. A long-spine sample sets `spine_min=10`. The spine is counted by walking parent links from the exit up to the start. With `spine_max=5`, any spine from the shortest legal path up through 5 can be returned. Each graph is still the first accepted model of a fresh one-model solve. The program also has constants for the number of branching nodes. Those stay at the same unconstrained defaults, and the samples do not set them.

The procedural short-spine condition constructs the minimum legal spine, start–socket–exit, giving a spine length of 3. The remaining rooms and progression elements are attached away from that exit path.

The procedural long spine places every empty room on the path from the start, then the socket, then the exit. Locks and pickups hang off that path. If the start, the empty rooms, the socket, and the exit would still total fewer than 10 nodes, one lock is inserted between the first two empty rooms on the chain. Those two rooms are not gates, so the insertion does not place two gates next to each other. A graph is kept only when its measured spine is at least 10.

The third control adds exactly two optional rooms. An optional room is an empty leaf. It is a legal dead end, and it is omitted from `needed_for`, so the exit-mission closure does not pull it in by a mission dependency. ASP adds the two nodes with `optional_rooms=2`. The constant can name up to four such nodes. The samples use two. An integrity constraint forbids either node from having a child, and the dead-end rule allows the node to be a non-pickup leaf. The procedural builder attaches `optional_room(1)` and `optional_room(2)` after the rest of the tree, under a parent other than the socket or the exit. Dead-end repair may leave those two nodes as leaves, and it does not move a pickup under them.

A node that exists only as structure above an optional room is also outside the mission, unless some other mission dependency already includes it. The side-room cap of four still applies, so two optional rooms can be accompanied by at most two further nodes outside the mission. This control changes the design space. Its graphs are not pooled with the default sample.
