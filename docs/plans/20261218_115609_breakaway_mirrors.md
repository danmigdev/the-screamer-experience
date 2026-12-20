# Breakaway exterior mirrors after side impacts (#21 follow-up)

## Scope and evidence before changes

Allow the selected teardrop exterior mirrors to leave the car in a physical side impact.
This is a requested visual addition. No change to driving, chassis dimensions, inertia,
collision response or the centre mirror. No release or unrelated milestone work.

- The existing exterior generator tags every vertex of a complete side assembly with
  body tag 6 and marks actual reflective faces with pattern 8. The cockpit is a separate
  mesh. The collision footprint excludes tag 6.
- The damage path receives planar contact positions, normals pointing into the affected
  vehicle, closing speed and impulse. The ordinary solver reports impacts and scrapes.
  The classic player handles its own contacts outside the solver. Its wall and lamp events
  feed sparks, and its car contacts use the real footprint gap and separating axis.
- The renderer reads per-car deformation records for the raster and shadow passes.
  Its ray tracing structures take positions from the same records, independent of the
  raster visibility flag. Both paths must lose the complete original part together.

## Plan

1. Collect each side from the final tessellated, tagged body faces. Require an actual
   reflector and group the painted shell, plate and pedestal as one rigid debris draw.
2. Use strong inward lateral impacts near the measured assembly footprint in model space.
   Reuse the damage system's lamp breakage speed as a design threshold. Exclude scrapes,
   light taps, nose and tail impacts, contacts on the other side and an already absent pod.
   Forward classic impacts separately to the mirror logic without changing race events.
3. Remove the original geometry from all draws by hiding its vertices and collapsing the
   corresponding per-car ray triangles. Reuse the existing debris simulation, expiry and
   repair paths. A new grid and a rewind must clear prior damage and debris.
4. Run native asset-free tests on invented, independently instanced cars. Exercise both
   sides, rotated cars, paired and unpaired contacts, rejected contacts, mirror glass,
   hidden and degenerate triangles, one-shot debris, expiration and reset. Verify on a
   private generated candidate under `work/21_breakaway/20261218_115609/` if available.
   Keep CPU tests distinct from renderer evidence. No engine instance or GPU work here.

## Changes and checks

The new damage path assembles side-specific debris from the tessellated tagged faces with
a real reflector. The sides can be interleaved. A mixed body and accessory triangle makes
that side ineligible for breakaway. A missing mirror stays hidden for that car through dent
updates, heat repacks and debris expiry. Repair and grid replacement restore the mesh.

A valid car or wall impact must push inward with a lateral component of at least 0.71.
The lateral closing speed must reach the existing 6 m/s lamp threshold. A 0.30 m margin
around the projected assembly accommodates the gap to the rigid footprint and substep
motion. These are visual design choices. Contact height is ignored because the physics
reports planar contacts. Classic wall impacts, solid lamp strikes and genuine footprint
overlaps also reach a private mirror queue. The original contact list, physics and saved
replay format stay unchanged. A replay can reproduce a breakaway only from contacts it
actually records. In particular the classic player's dedicated queue is live only.

- The changed translation units compiled with MSVC, four jobs and BelowNormal priority.
- `tools/test_engine_units.bat` passed including the new `damage_mirror_test.cpp`. The
  solver generated two mirrored events for an invented pair of overlapping footprints.
  The tests cover one debris piece per side and instance, actual ray draw ranges, the
  centre reflector, expired debris, repeated hits, reset, malformed shared vertices,
  untagged and missing reflectors, scrapes, light taps and distant or misdirected hits.
- The private native probe used the v47 C candidate `MAP1.scrm` with SHA-256
  `cd9b0bc9e85c4b0707a0c62cbf3d5a41d7b4f0ed4a06dc85a76754bc978f7ca5`. Verified source
  pivots and matched input hashes again afterwards. Each independent impact removed
  exactly 1,086 attached vertices including 49 reflector vertices. The same 1,776
  triangles including all 48 reflector triangles entered one debris draw. The other
  side and the second instance stayed intact. The classic pass left damage level zero.
- `candidate02.log` and `review01/breakaway.png` are private CPU evidence. The preview
  renders the body and native debris transforms at rest, 100 ms and 250 ms, with flat
  glass shading. It isolates the breakaway from dents and omits the wheels and cockpit.
  The probe tests the body without lamps or a loaded atlas. No in-game, ray tracing,
  race trace or handling comparison has been run yet.

### Isolated builds

- Built `build/mirror21/bin/tse.exe` with `BUILD_NAME=mirror21` and four MSVC workers.
  Candidate SHA-256 `6c058ca102b56ab06dcbbd68030d36c7c9b400d6f621a32e81a8a12adfad4e49`.
  The build emitted an existing shadowed variable warning in `PhysicsTrace.cpp`.
- For a reproducible hit close to the pod, a private throwaway binary in
  `target/bin/tse.exe` under the run folder links the same objects with a local copy
  of the damage translation unit. Its only change is the location of the scripted
  2.2 s left hit, aimed at the measured centre of the left assembly when present.
  Diagnostic SHA-256 `391e2de1a38c85e8dd504fd8f0cf63a72f83e9f30c47820aa11b8d5d7673f887`.
  Production `--damage-test` retains its existing impact locations. Use the regular
  candidate for all gameplay and handling comparisons. Neither binary has been run
  as part of this CPU work.
- Additional CPU regressions passed. The classic driving suite ran 520 checks, replay
  ran 2,891, tyre support passed, and 47 Python tests covered local paths, mirror optics,
  exterior generation and cockpit geometry on this branch. The separate v47 shape was
  supplied to the native probe through an ignored candidate.

## Private engine checks

The diagnostic build with the aimed impact was run on the chosen C shape and the aligned
bonnet at 1,920 by 1,080 with HD textures and ray tracing enabled. The pre-hit frame shows
the driver's exterior glass. The frame 0.38 seconds after impact has no driver's mirror.
The damage report confirms that only this side came off and one 1,776-triangle debris
piece was in flight. These are scripted captures. They do not measure how frequently
ordinary traffic produces a hit at this position.

The unmodified impact locations in the regular candidate were retained for the 12-second
classic autopilot comparisons. Compared with the published build, the first forward
and paired reverse physics traces were byte-identical. Their SHA-256 digests are
`26b7959ceb288eb4c7aea93f2672f001fd26a93930f1a547583edc8fc4797787` and
`7a74e142a224adf6fddc3b22467159692886cf1b74f3442467b576373f8b8871`. Every CSV
field after the machine's wall clock matched as well.
