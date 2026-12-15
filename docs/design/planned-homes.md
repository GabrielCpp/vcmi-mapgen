# Planned homes on small maps

On a 36x36 map the generator used to grow the land first and look for homes after. Two players
could start a day apart, one could start on another's land, and a sawmill could stand at a
rival's door. The homes are now planned before any shape grows.

## Rules

- **Each seat gets its level first.** `seats.py` counts the land per seat. While the surface
  holds less than three homes per seat, a random seat moves to the largest cave, when the cave
  gives it more land.
- **The town points come before the shapes.** `homes.py` draws sets of points on the bare land,
  each in the middle of clear land. It takes the first set whose points stand far enough
  apart by walking, else the widest set. The shapes then grow around the points.
- **No place is a square or a rectangle.** A home grows round and uneven, to at least 215 tiles.
  `outline.py` bends every place that reads as a box: one whose largest rectangle holds over 72%
  of its tiles, or with a long straight border against other places. The box trades its corners
  for tiles along its sides, with its neighbours first and the water or rock after. Painting can
  square a place off again, so the bend repeats on the painted level. A neutral box the paint
  keeps squaring off joins its neutral neighbour.
- **A town needs its entrance.** The overlay cells of its sprite may lie on trees, on another
  zone or past the edge of the map.
- **A home keeps its own supply.** `planning/rooms.py` keeps a room for a sawmill, an ore pit
  and an obelisk before any tree grows. `gameplay/home_rooms.py` stands them first.
- **Later guards stay off the ways home.** `promise_ways` in `reading/promise.py` keeps the walks
  from each town to its nearest mines and obelisk free of new guards.
- **Gates are shared.** With fewer caves than seats the gates open on neutral land first. A gate
  is always guarded when a seat lives underground.
- **The shared obelisks stand where the seats arrive on days alike.** The obelisk step runs
  before the loot step.

## Known limits

Measured on 24 maps of 36x36 with 2 and 4 players: every pair of enemies starts at least 6 days
apart. One map left a player 9 days from a sawmill, and one gave a player two more neutral towns
than its rival.

A 36x36 map has no room for 6 or 8 players. The one gate planned in a home can lose its place to
the town there, which cuts an underground seat off from the others. Two variants of the gate
grounds were tried on 12 maps of 6 and 8 players: a smaller gate room on neutral land first, and
the middle of each home left free. The first made the 4-player maps worse, 6 bad maps of 24
against 2. The second fixed some cut seats and cut others.
