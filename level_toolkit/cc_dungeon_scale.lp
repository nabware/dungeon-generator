% Size controls for the scaling study only. Loaded together with cc_dungeon.lp.
% A negative or zero constant leaves that count unconstrained.
#const scale_nodes=0.
#const scale_empty=-1.
#const scale_locks=-1.
#const scale_chips=-1.
#const scale_green_locks=-1.

:- scale_nodes > 0, X = #count { Room : node(Room) }, X != scale_nodes.
:- scale_empty >= 0, X = #count { I : node(empty_room(I)) }, X != scale_empty.
:- scale_locks >= 0, X = #count { I : node(color_lock(I)) }, X != scale_locks.
:- scale_chips >= 0, X = #count { I : node(chip(I)) }, X != scale_chips.
:- scale_green_locks >= 0, use_green = 1, X = #count { I : node(green_lock(I)) }, X != scale_green_locks.
