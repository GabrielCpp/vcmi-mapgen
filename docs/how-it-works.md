# How the VCMI map generator builds a map

Everything is **learned from real maps** (`data/corpus/h3m/`, 159 classic `.h3m` maps) and
**deterministic** (the same seed, flags and generator version give the same map):

1. **Places.** Place shapes grown on the land at the corpus count and sizes,
   then the homes chosen on them as far apart as the corpus spaces towns, and the
   roles of the rest: treasure grounds and pockets, each with its hop count from
   the nearest home. Each border between two places is closed, gated or
   open. Ocean, islands and an underground level linked by Subterranean Gate
   pairs are optional. The underground splits into territories at the corpus
   count of an underground with no home. Its doors follow the surface rule, and
   each gate counts as one door between the levels.
2. **Terrain.** Each palette region of places takes one dominant terrain, and
   corpus-learned transition bands and accents paint it so coastlines and
   terrain borders look hand-drawn.
3. **Vegetation.** Each region first draws its open ground: near-straight routes
   join its ways in, its doors and waypoints spread over it, with a loop wherever
   the net would walk a pair far past the line. Corpus-weighted trees, rocks and
   lakes then cover the rest at the corpus density. The `--vegetation field`
   option covers a cellular field instead, and `--vegetation gibbs` uses a
   corpus-fitted Gibbs marked point process. A protected walkable web keeps
   every planned passage reachable. A wall between two territories one door apart is one tree line.
   Two doors apart it is 3 tiles thick at side 72, and further apart 4, both
   growing with the map side. A player reads a thin line as one fight away and
   a thick band as the long way round.
4. **Doors.** A monster stands in every door between two territories, its
   level drawn from the corpus door guards. The doors near a home stay weak
   enough that each player still reaches its mines within 14 days. A door into a
   sealed loot room or a dead-end treasure place stays open.
5. **Gameplay.** Gates, towns, mines, shipyards, dwellings, banks and shrines
   settle with their backs against the vegetation. The whole map holds each kind
   of object at a count drawn around its corpus curve for the map's land and
   players, as widely as the corpus maps of its size vary. `--density` scales the curve,
   `--spread` scales the variation between maps, and `--zone-spread` lets one
   zone hold more than its area share. A player whose land reaches no rival gets a
   shipyard that sails to the rival's land. Each player should reach a mine of
   each basic resource within 14 hero-days, and the step log warns when one
   cannot. A gold mine stands at least 8 hero-days from every home. Where the walk
   is shorter, as on a small map, its guard grows until the fight makes up the
   difference. Each kind of object sits at the corpus effort from home, stretched
   with the map's land so a large map spreads its towns and high dwellings out,
   and the players reach the same count of it band by band, within one or two.
   Reward value and guard level follow each place's hop count from home.
6. **Loot.** Unguarded scatter along routes, and guarded caches in pockets with a
   monster on the mouth. Guard level scales with the guarded value. A seat under the mean army account is paid on its own land with creature banks and creature boxes, drawn by their corpus share, and one stack that joins any hero for free. Half the prisons hold a hero who brings an army.
7. **Roads.** Roads link the towns through the planned passages. A seat with no room for its seer hut gets a map event on its road that pays it alone.
