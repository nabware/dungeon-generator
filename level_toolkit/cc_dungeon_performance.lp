% Performance copy of cc_dungeon.lp. The thesis program is unchanged.
% empty_max widens the empty-room domain. allow_empty_dead_ends=1 lets an
% empty room be a leaf. side_room_max=-1 turns off the four-room side cap.
% Chips, keys, locks, the socket, and softlocks stay in force.
% Chip's Challenge dungeon graphs. Same ASP structure as Smith, Padget & Vidler
% (FDG 2018), using Chip's Challenge names instead of Zelda reward/keyy/paft.
% diverse=0 default; diverse=1 steers toward more locks/chips/empties and pickup
% dead-ends (paper-style altered constraints adapted to CC).
#const diverse=0.

node(start).
node(exit).
node(socket).
#const empty_min=6.
#const empty_max=15.
empty_min { node(empty_room(1..empty_max)) } empty_max :- diverse=0.
10 { node(empty_room(1..15)) } 15 :- diverse=1.
% all_color_locks=1 forces one blue, red, and yellow particular pair.
#const all_color_locks=0.
1 { node(color_lock(1..3)) } 3 :- diverse=0, all_color_locks=0.
2 { node(color_lock(1..3)) } 3 :- diverse=1, all_color_locks=0.
node(color_lock(1..3)) :- all_color_locks=1.
3 { node(chip(1..10)) } 10 :- diverse=0.
5 { node(chip(1..10)) } 10 :- diverse=1.
node(color_key(I)) :- node(color_lock(I)).
% Green key is reusable (CC): one pickup opens every green lock.
% use_green is set from Python (0/1) so optional green is sampled evenly.
#const use_green=0.
node(green_key) :- use_green=1.
1 { node(green_lock(1..3)) } 3 :- node(green_key).

pickup(color_key(I)) :- node(color_key(I)).
pickup(green_key) :- node(green_key).
pickup(chip(I)) :- node(chip(I)).
gate(color_lock(I)) :- node(color_lock(I)).
gate(green_lock(I)) :- node(green_lock(I)).
gate(socket).

leads_to(start, start).
1 { leads_to(From, Room) : leads_to(_, From) } 1 :- node(Room), Room != start.

needed_for(color_key(I), color_lock(I)) :- node(color_key(I)), node(color_lock(I)).
needed_for(green_key, green_lock(I)) :- node(green_lock(I)).
needed_for(chip(I), socket) :- node(chip(I)).
needed_for(socket, exit).

:- node(Room), leads_to(exit, Room), Room != exit.
:- not leads_to(socket, exit).
:- leads_to(socket, Room), Room != exit.

has_next(Room) :- leads_to(Room, Next), Room != Next.
dead_end(Room) :- node(Room), not has_next(Room).
% Optional rooms are empty leaves. They are not pickups, so the mission closure
% does not pull them in. optional_rooms=0 keeps the baseline program.
#const optional_rooms=0.
node(optional_room(I)) :- I = 1..4, optional_rooms >= I.
optional_room_node(optional_room(I)) :- node(optional_room(I)).
:- node(optional_room(I)), leads_to(optional_room(I), Room), optional_room(I) != Room.

% default: no empty dead ends, except declared optional rooms.
% steered: every pickup sits at a dead end (paper Sec 4.5).
#const allow_empty_dead_ends=0.
:- diverse=0, allow_empty_dead_ends=0, dead_end(Room), not pickup(Room), Room != exit, not optional_room_node(Room).
:- diverse=1, pickup(Room), not dead_end(Room).
:- leads_to(From, To), gate(From), gate(To).

% Fig. 2 softlocks (enforce_access=1 embeds in Clingo; 0 = Python post-filter).
% under(L,N): N is strictly below gate/lock L in the room tree.
#const enforce_access=1.
under(L, N) :- enforce_access=1, gate(L), leads_to(L, N), L != N.
under(L, N) :- enforce_access=1, under(L, M), leads_to(M, N), M != N.
:- enforce_access=1, needed_for(Src, Dst), under(Dst, Src).
requires_lock(Dst, L) :- enforce_access=1, needed_for(Src, Dst), gate(L), L != Dst, under(L, Src).
dep_reach(Dst, L) :- enforce_access=1, requires_lock(Dst, L).
dep_reach(Dst, Far) :- enforce_access=1, dep_reach(Dst, Mid), requires_lock(Mid, Far).
:- enforce_access=1, dep_reach(Gate, Gate).

on_exit_path(exit).
on_exit_path(Room) :- leads_to(Room, Next), on_exit_path(Next), Room != Next.
on_exit_path(Room) :- needed_for(Room, Next), on_exit_path(Next).
side_room(Room) :- node(Room), not on_exit_path(Room).
#const side_room_max=4.
:- diverse=0, side_room_max >= 0, X = #count { Room : side_room(Room) }, X > side_room_max.

% Spine is the structural start–exit path, not the exit-mission closure.
% Defaults do not constrain it. branch_min/branch_max are the same kind of knob.
#const spine_min=0.
#const spine_max=99.
#const branch_min=0.
#const branch_max=99.
on_spine(exit).
on_spine(Room) :- leads_to(Room, Next), on_spine(Next), Room != Next.
spine_size(N) :- N = #count { Room : on_spine(Room) }.
:- spine_min > 0, spine_size(N), N < spine_min.
:- spine_max < 99, spine_size(N), N > spine_max.
branch_node(Room) :- node(Room), 2 <= #count { Next : leads_to(Room, Next), Room != Next }.
branch_size(N) :- N = #count { Room : branch_node(Room) }.
:- branch_min > 0, branch_size(N), N < branch_min.
:- branch_max < 99, branch_size(N), N > branch_max.

#show node/1.
#show leads_to/2.
#show needed_for/2.
#show on_exit_path/1.
#show side_room/1.
#show gate/1.
#show pickup/1.
