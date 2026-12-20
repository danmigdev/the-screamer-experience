# Physical wreckage in Destruction (#298)

## Scope and evidence before changes

The requested mode is a new option. The reference for the existing races is
the current damage system and the recorded driving traces. Keep the original
contact response, detached mirror behaviour and synthetic scenarios intact.

The existing damage code tags both sides of the actual exterior mirrors,
retains hub mesh ranges, and derives panel polygons from bodywork. Its drawing
update estimates centre velocities between rendered frames and shifts contacts
half a frame. Cosmetic debris receives 85 percent of that centre velocity, a
kick and random spin. It lands on a height estimate taken from racing lines.
Once the 24 slots fill, the next effect takes the oldest slot.

## Design

Use the same loaded parts in a separate fixed-step path selected by Destruction.
Accept the resolved impact onsets from the match. Preserve each part's release
transform, compute its velocity from translation and angular motion at the
attachment, and transfer an impulse using its size and contact lever. Reuse
the deformation flags for the remaining surface. A part can leave only once.

Provide a bounded pool and avoid evicting pieces involved in collisions.
Keep small fragments cosmetic. Sweep larger pieces against moving cars and the
arena wall. Apply gravity, floor response, angular damping, friction and rest.
Report the reaction to the caller separately from the scoring events. The
first arena has a circular boundary with a measured radius and a horizontal
floor. Keep world queries separate from the drawing cadence.

## Verification

Use invented geometry for native checks of attachment continuity, steering
and angular velocity, duplicate hits, both mirror sides, contact response,
pool limits, rest, restart and pause. Compare repeated runs at different
drawing rates and retain the existing checks for standard damage. Record
the precise limits of the synthetic checks. Native capture of close views,
the repeated full grid and the cost of a long match remain with integration.
Keep all trial output in the ignored work folder.

## Result

The fixed step advances existing pieces before applying the impact onsets.
At release, the rigid fragment follows the live panel's mean displacement
and keeps its original texture chart. A deformed panel therefore retains
its anchor but does not bend further in flight. The torn surface uses the
existing darkened backing. Each actual hub uses its own suspension, steering,
spin, tilt and lateral presentation transform supplied on a heavy hit.
An unavailable hub transform leaves the hub attached. Exterior mirrors,
hubs and thin trim are decorative. Large panel skins exchange impulses
with swept vehicle boxes. The area threshold, areal density, inertia bound,
friction and bounce factors are new design parameters. Reactions are
separate from knockout accounting.

The solver rejects releases with the pivot inside another car, keeps all
active slots on exhaustion, and recycles only settled pieces on the ground
after a minimum lifetime. The collision world adapter queries road height
and bank and casts the motion segment against barriers. Individual fragments
do not stack on each other. Sweeps use the car's step-end orientation.
The reduced contact model can miss grazing contacts between a fragment's
corner and a thin barrier.

The private MSVC run under `work/298/20261220_175012/` passed the new tests
and the existing mirror, reflection and smoke tests. The synthetic cases
covered a translating and yawing source, both mirrors, a hub, an occupied
release position, a fast crossing, bank, wall, moving belt, rest, 25 impacts
against 24 slots, pause, restart and two display cadences. A separate local
CPU probe used the first course of the v99 installation. Both mirrors on
each of the seven bodies detached independently. Every model released
panels in a series of twelve reset placements. This confirms usable
geometry and the release matrices only. Full matches, game replay and
cost measurements still require the integrated scene.

After a circuit finisher leaves the classification, skip its hull in
the moving debris sweep. This prevents a fading car from hitting an active
piece back into the contest. Disabled cars remain solid.

## Physical contact on every released part

The maintainer observed a wheel rim going through a car. The first prototype
passed a mass of zero for hub discs and mirrors and only swept heavy pieces
against the cars. It also had no contact between separate pieces. Give the
hub disc its own mass and collide even light trim. Mirror fragments can bounce
without imparting a measurable shove to a vehicle. Cover the full release by
sweeping every relative translation, including the first flight step. Keep
the release path clear until the piece leaves its own body, then let it hit
the owner again.

Use the actual rotating bounds around the rendered mesh pivot, a swept
separating axis test on overlapping paths, opposite impulses and tangential
friction. Bound cost with the 24-slot pool. Project against cars, barriers and
road after contacts, including simultaneous arrivals. Check a fast disc against
moving metal, light trim, high-speed opposing panels, spin, rest and cleanup,
and record a full-speed pileup with a close replay of the impact.

## Replay evidence

Six new cases all reproduced faults against the earlier solver and passed
with the swept contacts. A 4 kg spinning disc crossed the width of a thin
moving car in a single free-flight step. The contact kept its far edge on
the correct side of the panel and transferred momentum to the car. Mirror
and trim deflected without a shove. Two panels moving toward each other
at 231 m/s relative speed rebounded, and a returning rim could hit its own
car after clearing it. Two skins rested separately and were reclaimed.

The same ten-car day charge on the banked surface produced the same 161
event lines twice. The 123 events common to the rendered and simulation
logs matched. Eleven hub discs came off, with 37 part contact responses
and 104 rim-to-car responses. These are resolved impulses and may include
multiple contacts in a collision. The private quarter-speed film follows
the first two impacts. Each 120 Hz step sweeps the relative translation of oriented bounds.
Very thin rotating features can still differ from the visible triangles.

## Rims after a roll, 20261220_192425

The maintainer observed discs staying upright after detachment in the
stadium video. The road solver damps angular velocity without applying a
torque to turn the axle toward the road normal. An upright disc can stay
balanced until cleanup. The rotating corners of the square contact proxy
can also hold a round disc above the road.

Measure the disc from the detached mesh. Use round support along the road
normal and let moving discs roll. As a rolling disc slows, a slight lean
must grow, then rock and damp on either face relative to the local ground.
Keep free flight, impacts with other objects, ground velocity and contacts
on the banking. Check a motionless upright release, speed, a bank, impacts,
sleep and replay using invented inputs before repeating the installed
stadium and quarry trials. Leave ordinary driving and its debris unchanged.

## Window and lens breakage

The same review found no visible shattered windows or lenses. The damage
model already tracks cracks and broken light units, but the translucent
window pass does not use the crack amount and light overlays merely turn
off. In Destruction, distinguish broken lens surfaces, damaged laminated
windscreens and tempered side or rear panes from the original shader path.
Add visible fracture edges and openings on hard hits, and moving chips at
actual break sites. Keep the driver's view usable and do not damage dials.
Check front, rear and both sides, day and night, including a reset and the
original paths. All new visuals use the supplied engine's geometry locally.

## Physical and visual regression checks

The old stopped disc stayed upright with a centre height of 0.20 m after
five seconds. At 6 m/s its square proxy lifted the centre by 0.081 m in
18 steps. The new support projects a cylinder onto the surface normal.
The road couples slip to spin, and the disc tips toward a face as it
loses angular momentum. The stopped and gently moving discs settle on
flat and banked roads within 5 mm of their 0.01 m half thickness. The
fast wheel rolls through the first 18 ticks and free flight stays free
of the road torque. The match passes the wheel's signed angular rate at
release, including a stationary rear wheel under the handbrake.

The installed cars use painted headlight areas and separate rear overlays.
A first daylight trial broke the windows but left the nose lights active.
Share the individual lens measurements used for lighting, excluding
exhaust glow. A broken lens disables its own light, and nearby body
vertices mark the crushed housing. Four window orientations and two lenses
were exercised twice across three configurations, with and without a
painted front lens and with classic mode as the control. All 36 trials
passed. They cover gentle contact, heavy damage, repair, duplicate hits,
repeatable fragment transforms and the independent light state.

The 36 extra chip slots never displace the 24 larger parts. The three
original chip meshes use the same car, barrier, part and road sweeps as
trim. Fracture lines are attached to the pane in the shader. The visual
gaps are approximate, with a retained laminated windshield. No new
breakage, geometry or lamp suppression is enabled in the ordinary modes.
