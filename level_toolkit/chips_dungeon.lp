% Chips, consumable-color keys, and green keys. Separate from cc_dungeon.lp.
% n_colors is 0..3. The colors are blue, then red, then yellow.
% n_copies is how many key/lock pairs each included color gets. The first pair
% keeps the plain name. Later pairs are blue_key(2), blue_lock(2), and so on.
% n_green_locks > 0 adds green locks. n_green_keys reusable keys share them in
% equal blocks. One green key opens every green lock.
% Every chip is needed for the socket. Each colored key is needed for its lock.
% The socket is needed for the exit.
% A leaf is a chip, a key, or the exit. Two gates are never adjacent.
% The item that opens a gate cannot sit behind that gate, and those dependencies
% cannot cycle.
#const n_chips=10.
#const n_empty=87.
#const n_colors=0.
#const n_copies=1.
#const n_green_locks=0.
#const n_green_keys=1.

node(start).
node(exit).
node(socket).
node(chip(I)) :- I = 1..n_chips.
node(empty_room(I)) :- I = 1..n_empty.

node(blue_lock) :- n_colors >= 1.
node(blue_key) :- n_colors >= 1.
node(red_lock) :- n_colors >= 2.
node(red_key) :- n_colors >= 2.
node(yellow_lock) :- n_colors >= 3.
node(yellow_key) :- n_colors >= 3.
node(blue_lock(I)) :- n_colors >= 1, I = 2..n_copies.
node(blue_key(I)) :- n_colors >= 1, I = 2..n_copies.
node(red_lock(I)) :- n_colors >= 2, I = 2..n_copies.
node(red_key(I)) :- n_colors >= 2, I = 2..n_copies.
node(yellow_lock(I)) :- n_colors >= 3, I = 2..n_copies.
node(yellow_key(I)) :- n_colors >= 3, I = 2..n_copies.
node(green_key) :- n_green_locks > 0.
node(green_key(I)) :- n_green_keys >= 2, I = 2..n_green_keys.
node(green_lock(I)) :- I = 1..n_green_locks.

is_chip(chip(I)) :- node(chip(I)).
is_key(blue_key) :- node(blue_key).
is_key(red_key) :- node(red_key).
is_key(yellow_key) :- node(yellow_key).
is_key(green_key) :- node(green_key).
is_key(blue_key(I)) :- node(blue_key(I)).
is_key(red_key(I)) :- node(red_key(I)).
is_key(yellow_key(I)) :- node(yellow_key(I)).
is_key(green_key(I)) :- node(green_key(I)).
is_pickup(Room) :- is_chip(Room).
is_pickup(Room) :- is_key(Room).

gate(blue_lock) :- node(blue_lock).
gate(red_lock) :- node(red_lock).
gate(yellow_lock) :- node(yellow_lock).
gate(blue_lock(I)) :- node(blue_lock(I)).
gate(red_lock(I)) :- node(red_lock(I)).
gate(yellow_lock(I)) :- node(yellow_lock(I)).
gate(green_lock(I)) :- node(green_lock(I)).
gate(socket).

leads_to(start, start).
1 { leads_to(From, Room) : leads_to(_, From) } 1 :- node(Room), Room != start.

needed_for(chip(I), socket) :- node(chip(I)).
needed_for(socket, exit).
needed_for(blue_key, blue_lock) :- node(blue_key).
needed_for(red_key, red_lock) :- node(red_key).
needed_for(yellow_key, yellow_lock) :- node(yellow_key).
needed_for(blue_key(I), blue_lock(I)) :- node(blue_key(I)).
needed_for(red_key(I), red_lock(I)) :- node(red_key(I)).
needed_for(yellow_key(I), yellow_lock(I)) :- node(yellow_key(I)).
needed_for(green_key, green_lock(L)) :- n_green_keys <= 1, node(green_lock(L)).
needed_for(green_key, green_lock(L)) :- n_green_keys > 1, L = 1..n_green_locks, L <= (n_green_locks / n_green_keys).
needed_for(green_key(K), green_lock(L)) :- n_green_keys > 1, K = 2..n_green_keys, L = 1..n_green_locks, (K-1) * (n_green_locks / n_green_keys) < L, L <= K * (n_green_locks / n_green_keys).

:- not leads_to(socket, exit).
:- leads_to(socket, Room), Room != exit.
:- leads_to(exit, Room), Room != exit.
:- leads_to(From, To), gate(From), gate(To).

has_next(Room) :- leads_to(Room, Next), Room != Next.
dead_end(Room) :- node(Room), not has_next(Room).
:- dead_end(Room), Room != exit, not is_pickup(Room).

under(L, Room) :- gate(L), leads_to(L, Room), L != Room.
under(L, Room) :- under(L, Mid), leads_to(Mid, Room), Mid != Room.
:- needed_for(Src, Dst), under(Dst, Src).
requires_lock(Dst, L) :- needed_for(Src, Dst), gate(L), L != Dst, under(L, Src).
dep_reach(Dst, L) :- requires_lock(Dst, L).
dep_reach(Dst, Far) :- dep_reach(Dst, Mid), requires_lock(Mid, Far).
:- dep_reach(Gate, Gate).

#show node/1.
#show leads_to/2.
#show needed_for/2.
