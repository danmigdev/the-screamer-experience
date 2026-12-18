# Procedure: rebuild one car and its cockpit

Read [README.md](README.md) first: its shared rules (one car per run, nothing from the game's files
in the repository, identity guards, inputs, resources, evidence) apply to every step here.

## Purpose

Bring one original car up to the standard of the reference car, the Shadow (#20), as a coherent
modern model rather than a set of visual patches:

- closed bodywork and real glass, round wheels in physical wheel arches, sound UVs and materials;
- steering, wheel spin, suspension travel and contacts that agree with what is drawn;
- a 3D cockpit fitted to this car: dashboard, instruments with animated needles and night
  lighting, steering wheel and hands, the driver's camera, wipers.

The car's recognisable design, proportions and artwork are kept. More triangles are fine where
they replace the original's polygon-saving shortcuts. The mirrors are a separate procedure:
[car-mirrors.md](car-mirrors.md).

## What exists today

The Shadow is the only car rebuilt so far. Its tools are model-specific adapters: they refuse any
other car, and their dimensions, colours and design choices belong to the Shadow. Read them as a
worked example, reuse the generic pieces, and write a new adapter for your car.

| Tool | Role | Reuse |
|---|---|---|
| `tools/export_track.py` | Exports a track and its cars to `.scrm`; part kinds 0 track, 1 car body, 2 tyre, 3 hub disc; calls the Shadow body repair right after the export | The hook point for a new body adapter |
| `tools/scrm_io.py` | Reading and writing `.scrm` | Generic |
| `tools/shadow_mesh.py` | Polygon clipping, alpha cut-outs to geometry, seam conforming, panel thickness, wheel clearance profiles, wheel openings, round hubs | Generic primitives |
| `tools/repair_shadow.py` | Shadow body reconstruction: wheelhouses, panel and glass thickness, window trim, round wheels; repair revision; transactional writes | Shadow only: the pattern to follow |
| `tools/shadow_glazing.py` | Restores the Shadow's windows as transparent panes | Shadow only |
| `tools/shadow_bonnet.py` | The Shadow's bonnet panels over its front wheels, mapped with the original texture | Shadow only |
| `tools/cockpit3d.py` | Builds every car's cockpit sidecar (`SCKP`): dashboard, cabin lining, seats, wheel, hands, driver, needles, wipers, interior mirror | Generic; selects the Shadow's interior builder for that car only |
| `tools/dash3d.py` | The generic 3D dashboards, modelled after each car's original cockpit picture | Generic |
| `tools/shadow_interior.py` | The Shadow's own 3D interior (dashboard, instrument pod, console, seats, mirror) | Shadow only: the pattern to follow |
| `tools/cockpit_check.py`, `tools/cockpit_preview.py`, `tools/softraster.py` | CPU checks and previews of a cockpit sidecar | Generic |
| `tools/hole_finder.py` | CPU rasteriser that follows the engine's camera, culling and alpha test; counts see-through pixels | Generic |
| `tools/check_car_views.py` | Full-sphere silhouette check with steering, suspension and spin poses | Generic |
| `tools/check_car_contacts.py`, `tools/physics/ptrace.py` | Headless contact scenarios and physics trace measurements | Generic |
| `tools/test_tyre_support.bat` | Asset-free native tyre and road contact tests | Generic |

The engine side: `src/ScreamerScene.*` (model selection, wheel transforms, body pose),
`src/ScreamerSuspension.cpp`, `src/ScreamerCollision.cpp`, `src/CollisionWorld.*` (suspension,
contact bounds), `src/Cockpit.*` (cockpit loading and animation), `src/HoleCheck.*` (the
see-through check). Design history: `docs/plans/20261130_184350_shadow_closed_body.md`,
`docs/plans/20261201_134948_shadow_bonnet_rebuild.md`, `docs/plans/20261201_144807_shadow_3d_interior.md`,
`docs/plans/20261129_062830_cockpit.md` and `docs/plans/20261129_163910_cockpit_r2.md`.

## Inputs

- **The local extraction** of the user's archives (`EXTRACT` below): `python -I -B tools\scrdat.py
  extract-all <Screamer folder> work\extract` (the output folder must be new). The car models are
  in `MAP1H` (`AUTOnn.3DX`), the palette in `MAP1H\MAP1.COL`, the cockpit pictures in `GAME`.
- **A generated content directory** (`CONTENT` below) from the local generation, or the `content`
  folder of an installed version: `MAP1.scrm` with its HD pair `MAP1_hd.bin` / `MAP1_hd.png`, and
  `MAP1_cockpit.bin` / `MAP1_cockpit.json`. `generation.json` in the same folder records the tool
  and member hashes it was made from; check that your extraction's members and the repository's
  tools match it before you compare results with it.
- **Reference photographs** of the real car the model evokes, from the period (README.md).

## Steps

### 1. Set up

1. Read the issue, AGENTS.md, README.md and the plans above. Create a branch from `main` and a plan
   `docs/plans/YYYYMMDD_HHMMSS_<car>_rebuild.md` (local time) with the goal, the measured model,
   the design, the tests and the evidence; keep it updated.
2. Create the run folder `work/<issue>_<car>/<timestamp>/`. Record the SHA-256 of every input.

### 2. Identify the target

1. Find the car's parts in the export: the body (kind 1) and its tyres and hub discs (kinds 2
   and 3), all with the same owner. Model names such as `AUTO00` are reused by other games, and a
   model's index, its runtime slot and its paint-job slots are different numbers: do not confuse
   them.
2. Confirm which files the engine really loads: the content index (`tools/content_index.py`,
   `_tse_index.json` of an installed version) names them. A menu label is not an identification.
3. Write down in the plan which paint jobs the car has (#19) and what the issue asks for.

For both checks below, replace `MEMBER` with the model's graphics archive
member (for example `AUTO01.3DX`) and `N` with the body part's zero-based
owner in the SCRM. Missing members are skipped on export. Both checks match
the wheels against the member's pivots in `EXTRACT\MAP1H`. Use the source
track for a reversed layout too. Choose fresh output paths for each run.

### 3. Diagnose before rebuilding

1. Look at the model from every side, from below, at grazing angles, through the glass and close
   to the reported defects. CPU: `python -I -B tools\hole_finder.py view CONTENT\MAP1.scrm --eye
   X,Y,Z --target X,Y,Z --png <file>` and `hole_finder.py cars CONTENT\MAP1.scrm --out <dir>
   --jobs 4`. Engine: `tse.exe --track <scrm> --hole-check cars --hole-check-car N` (792 views of
   slot N), with `--hole-check-body` to leave the wheels out and `--hole-check-look` to inspect.
2. Sort each defect: missing faces, wrong winding, seams and T-junctions, overlapping panels,
   alpha cut-outs standing in for geometry, bad UVs, wrong pivots, transforms that differ between
   drawing and physics.
3. Measure the model in code, during generation: model space is metres, +X the car's left, +Y up,
   -Z forward. Tyre radii, tread widths, wheel centres, steering and suspension limits, material
   roles. The stored wheel radius is not necessarily the pivot height.

### 4. Rebuild the body

Write a body adapter for this car, guarded by its identity, that runs from the export hook in
`tools/export_track.py`:

- Keep the exterior silhouette. Weld seams while keeping UV and material splits, remove degenerate
  and duplicate faces, make indices, winding and normals valid.
- Where bodywork crosses a wheel, cut a real opening with a bounded wheelhouse sized from the
  wheel's swept steering and suspension envelope (`shadow_mesh.wheel_clearance_profile`,
  `wheel_opening`). Taper the cavity rather than cutting away bonnet corners or other panels.
- Build round tyres and rims with sidewalls and thickness, centred on the rotation axis
  (`shadow_mesh.round_hub`, `repair_shadow.closed_tyre`). Put the steering pivot at the physical
  wheel centre and compensate the local vertices so that the neutral pose does not jump.
- Keep real glazing. A window decal may be trim around a transparent pane: do not make window
  masks opaque wholesale, and avoid coincident or wrongly wound panes.
- Give each surface its material role: paint, glass, rubber, unpainted underbody and liners do not
  all behave like clear-coated paint.
- Record a repair revision in the body part (as `repair_shadow.REVISION` does), refuse unknown or
  stale revisions, and write transactionally: unrelated parts, the atlas and trailing chunks stay
  byte-identical (see `repair_shadow.install_files`). Keep the original artwork: the repair changes
  geometry and mapping, not the texture atlas, so the HD pack generated from the export after it
  upscales the original textures like every other car's.

### 5. Keep animation and collisions coherent

- Use the same body pose for drawing and for contact bounds, with independent wheel steering, spin
  and suspension transforms. Do not add a second visual body lean that moves panels through the
  tyres after the suspension constraints.
- Check model swaps (`--player-car N`), cache invalidation, bump stops and droop.
- Exercise rear, side, T-bone and wall impacts with the headless runner, tyre and road contact
  (`tools/test_tyre_support.bat`), poses and residuals from `--physics-trace <file>` read with
  `tools/physics/ptrace.py`. Use the engine's world scale and limits. Never weaken a threshold to
  get a pass.

```
python -I -B tools\check_car_contacts.py CONTENT\MAP1.scrm --extract EXTRACT --track MAP1 --member MEMBER --slot N --exe <candidate>\tse.exe --out work\<run>\contacts
```

The runner swaps the selected model into each scripted role. In `contacts.json`,
`slot` is the input model owner and each run's `slots` lists the grid positions
that used that model, including repeated positions. Keep the traces and logs.
The old `check_shadow_contacts.py` command still works on a known Shadow pack.
It takes no extraction, so use the generic command for identity verification.

### 6. Build the cockpit

`tools/cockpit3d.py` builds one sidecar for the cars of a track; the engine loads
`<track>_cockpit.bin` next to the track, or the file given with `--cockpit FILE`:

```
python -I -B tools\cockpit3d.py EXTRACT MAP1 <track.scrm> <out>\MAP1_cockpit.bin --cars N
```

By default a car gets the generic cockpit (its dashboard modelled after its original cockpit
picture by `tools/dash3d.py`). The rebuilt car gets its own interior builder, like
`tools/shadow_interior.py`, selected inside `cockpit3d.py` by its identity guard; every other car
keeps its builder. Design it from the period references and from this car's cabin, never from
the Shadow's numbers:

- **Layout.** A dashboard and instrument binnacle or pod as real solids; recessed gauges with
  wells, rings and lenses; steering wheel and column; centre console and controls; seats; door
  details. Vents, switches and labels sit on the actual surfaces that carry them, not floating in
  the cabin or buried in a sloping console.
- **Driver position.** Start from the seat and the eye of a real driver of this car. Keep the
  dashboard fixed when you adjust the seat; move the wheel and column with the driver so that the
  arms reach. The road view comes first: a steering wheel that naturally hides part of a gauge is
  correct, a wheel lowered just to show every gauge is not.
- **Hands and arms.** The engine's two-bone arm IK must reach the wheel over the full steering
  range and the body lean, with the reach error inside its limit: fit the reach, do not raise the
  limit.
- **Instruments.** Draw the dial faces procedurally (`shadow_interior.dial_texture` is an example),
  with needles as animated cockpit parts (speed, revs, auxiliary gauges).
- **Night.** Backlighting is tied to the instrument light and covers the dials, needles and
  control legends, not whole panels.
- **Glass and wipers.** The windscreen stays transparent from the driver's seat; wipers sit on the
  glass over the whole sweep.
- **Interior mirror.** Place it here; its calibration is part of [car-mirrors.md](car-mirrors.md).

The generator refuses to write a cockpit with no geometry; if a car has no usable windscreen
glazing, fix the glazing first.

### 7. CPU checks

1. Asset-free regression tests for every new tool, on invented models: the identity guard rejects
   other models and reused names; other cars keep their builder; geometry is finite with valid
   indices and unit normals; instruments are recessed and visible from the eye; the hands reach the
   wheel through full steering and lean; the dashboard does not block the forward road; night
   lighting covers what it should; labels are not buried; the body adapter keeps unrelated parts,
   the atlas and trailing data and is idempotent. Use `tools/test_repair_shadow.py` and
   `tools/test_shadow_interior.py` as models and add the new modules to `tools/run_ci_tests.py`.
2. Cockpit checks and previews on the real generated asset:

   ```
   python -I -B tools\cockpit_check.py <track.scrm> <cockpit.bin> <out>\check --extract EXTRACT --track MAP1
   python -I -B tools\cockpit_preview.py <track.scrm> <cockpit.bin> <out>\preview --extract EXTRACT --track MAP1 --cars N
   ```

   `cockpit_check.py` writes `checks.json`: finite values, the cockpit inside the body, no edge
   crossing the shell, wiper blades on the glass, arm reach over the steering range.
   `cockpit_preview.py` renders the eye view at 4:3 and 2.4:1, off-axis and at night.
3. Check the silhouette over a full sphere with steering, suspension and spin poses.

   ```
   python -I -B tools\check_car_views.py CONTENT\MAP1.scrm --extract EXTRACT --track MAP1 --member MEMBER --slot N --out work\<run>\views.json
   ```

   The checker separates real holes from background enclosed between moving
   solids. Keep both lists in the evidence. Use `--jobs` 4 at most for multiple
   files. The original `check_shadow_views.py` command still selects the Shadow.

### 8. Engine checks (GPU, one at a time)

Build a candidate engine with its own `BUILD_NAME`, then on the candidate files:

- `--hole-check cars --hole-check-car N`, with and without `--hole-check-body`;
  `--hole-check-png <existing folder> --hole-check-png-all` keeps every failing view.
- The driver's view: `--camera interior --follow K --time 8 --frames 2 --screenshot <file>`, by day
  and at night (`--time-of-day 23`), in the rain (`--rain 0.6`), with `--no-rt`; the outside view
  with `--camera orbit --no-hud`.
- The cockpit animation without a window: `--headless-dump <file>.csv --frames 1200`, plotted with
  `cockpit_check.py ... --anim <file>.csv` (steering, needles, wipers, head).
- Original and HD paths, day and night, and the default rendering path.

### 9. Video and integration

1. Record the 15-second videos (README.md): a rotating exterior view and a driving view from the
   cockpit, by day and at night where the issue asks for it.
2. Add the adapter to the local generation: a new recipe revision in `tools/recipes/` that pins the
   new sources, a test of the new revision in `tools/test_s1_generate.py`, and the change described
   in `docs/LOCAL_GENERATION.md`. Install the generated content through the installer and check the
   installed files and binary, not only your staging copies.
3. Report: what changed, the files and binary tested, the measured results and their limits, the
   video, and whether the result is a candidate or installed.

## Pitfalls

- **A green counter is not a correct model.** Zero background pixels says nothing about the
  silhouette, the materials or the moving parts. Reflective paint or glass can match the
  diagnostic background without being a hole; transparent panes need a geometry-aware check; a
  blank or incomplete capture is a failure.
- **Legitimate air.** Background enclosed between a tyre and its arch, or between two separate
  solids, is clearance, not a hole. Show it with per-component checks on the same pixels; never
  exempt it in bulk.
- **Opaque windows from inside.** Legacy window triangles can be opaque with an opaque backing:
  from the driver's seat the windscreen is then black even though it looks right from outside.
- **A cockpit that silently disappears.** A cockpit file with zero models must be an error, and a
  sidecar left over from an earlier run can mask a missing one: check what the engine logs that it
  loaded.
- **Scaling.** Checks that compare every cabin segment with every body triangle become quadratic on
  a rebuilt body with tens of thousands of triangles; use a broad phase. `cockpit_check.py` itself
  works that way: on the reference car's bespoke interior its shell-crossing test takes about a
  quarter of an hour on one core.
- **Generic checks on a bespoke interior.** `cockpit_check.py` was written for the generic
  cockpits. On the reference car's interior it reports some edges crossing the body shell and a
  few vertices that its six-ray test finds outside the body; these are not classified yet. Inspect
  every flagged edge and vertex and record whether it is a defect or a legitimate pass-through; do
  not accept or dismiss the count as a whole.
- **One-off scripts.** Scripts from earlier runs contain fixed paths, file names and car identities;
  read them as examples, do not run them unattended.
- **Caches.** Key reconstruction caches by content (hashes), never by object identity, and test the
  per-file offset rebasing.
- **Scope.** The rebuild of one car does not authorise changes to other cars, to the frozen games
  or to installed content.
