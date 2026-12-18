# Procedure: build one car's exterior and interior mirrors

Read [README.md](README.md) first: its shared rules (one car per run, nothing from the game's files
in the repository, identity guards, inputs, resources, evidence) apply to every step here. The car's
body and cockpit come first ([car-rebuild.md](car-rebuild.md)).

## Purpose

Give one car **both exterior mirrors** and a calibrated **interior rear-view mirror**, with real
reflections, styled for this car:

- the driver-side exterior mirror is usable from the normal cockpit view;
- the other exterior mirror exists and reflects; the cabin is not distorted to bring it into the
  forward view;
- the interior mirror is aimed at the car's real rear window from the driver's real eye, and its
  coverage is measured, not assumed.

**The design gate comes first.** A mirror must suit the specific car and its period, not just
reflect correctly. Derive the housing's silhouette, proportions, corners, stalk or pedestal,
mounting point, paint or trim and finish from period references of the real car the model evokes
and from the car's own design. A mirror that reflects correctly but looks generic or oversized
fails. Never copy the Shadow's dimensions, colours or mounting to another car, add real brand
badges, or put a photograph on the mirror.

## What exists today

| Tool | Role | Reuse |
|---|---|---|
| `tools/mirror_optics.py` | Planar mirror optics in metres: reflection, the virtual eye, projection of an aperture onto a mirror, bounded fitting, measured coverage, selection of the rear window from the glass | Generic |
| `tools/shadow_mirrors.py` | `mirror_assembly`: a closed housing, bezel and reflective plate; `closed_housing`, `body_mount`, `exterior_paint` helpers; `build_exterior_mirrors` and `build_interior_mirror`, the Shadow's adapter | Primitives generic, adapter Shadow only |
| `tools/add_shadow_mirrors.py` | The Shadow's exterior stage: appends both mirrors to a separate copy of the body | Shadow only: the pattern to follow |
| `tools/shadow_interior.py` | The Shadow's cabin, including the interior mirror's mount | Shadow only |
| `tools/cockpit3d.py` | The cockpit sidecar, whose model record holds the driver's eye | Generic |
| `shaders/Scene.hlsl` | The mirror material: pattern 8, a traced reflection, not a texture | Generic |
| `tools/test_mirror_optics.py`, `tools/test_shadow_mirrors.py`, `tools/test_shadow_interior.py` | Asset-free regressions | Models for new tests |

Runtime support the mirrors rely on: every exterior accessory vertex carries body tag 6
(`pattern >> 29 == 6`). The engine keeps tag 6 out of the rigid chassis bounds and the inferred
mass and inertia (`src/ScreamerCollision.cpp`), keeps exterior mirrors visible without a cockpit
sidecar, does not line them as cabin trim, and does not put the paint's clear coat over the mirror
material. The mirrors are visual accessories: they have no collision or breakaway physics of their
own. Do not test mirrored assets with an engine built before that support.

Design history and evidence of the reference car: `docs/plans/20261201_194926_shadow_mirrors.md`;
the redesign of the Shadow's exterior shape is #21.

## Inputs

- **The rebuilt body** at the revision the mirror stage expects (for the Shadow,
  `repair_shadow.REVISION`; the stage refuses anything else), with its HD pair `<track>_hd.bin` /
  `<track>_hd.png` next to it. Use a generated content directory or the `content` folder of an
  installed version, read-only.
- **The matching cockpit sidecar** `<track>_cockpit.bin`: the first three floats of the car's model
  record are the driver's eye in model space (metres, +X the car's left, +Y up, -Z forward).
- **The local extraction** (`EXTRACT`), to regenerate the cockpit from the mirrored body.
- **Reference photographs**, front, side and three-quarter (README.md).

## Steps

### 1. Set up and identify

1. Read the issue, AGENTS.md, README.md and the plan above. Branch from `main`; create
   `docs/plans/YYYYMMDD_HHMMSS_<car>_mirrors.md`; create a new run folder under `work/`; record the
   SHA-256 of every input.
2. Identify the car as in [car-rebuild.md](car-rebuild.md), step 2. Read the driver's eye from the
   cockpit: the sign of its X gives the driver's side. A centred driver (a single seater) or a car
   without usable rear glazing is a vehicle-specific case: document it and ask for the decision
   rather than inventing a rear window or a driver side.
3. Look for mirrors that already exist: faces with the mirror material (pattern 8) and unreflective
   legacy geometry shaped like a mirror. Do not add duplicates.

### 2. Exterior mirrors

Write the car's exterior adapter, guarded by its identity, on the model of `add_shadow_mirrors.py`
and `shadow_mirrors.build_exterior_mirrors`:

1. For each side, find an opaque body surface to mount on (`body_mount` searches the body faces):
   never a transparent pane and never air.
2. Build the housing, the stalk or pedestal and the base in the car's style
   (`mirror_assembly`, `closed_housing`, tubes from `cockpit3d`), with a real reflective plate. Aim
   the plate so that the driver sees rearwards past the car's flank.
3. Take the paint from the car's exterior paint, excluding dark inner liners, which are not paint
   (`exterior_paint`).
4. Mark every new vertex with tag 6, check that positions and normals are finite and normals are
   unit length, and append the geometry to the body part. Raise the body's repair revision so that
   a mirrored body is recognised: a second application must report that the mirrors are present
   and write nothing. Keep the old vertex and index buffers, the other parts, the atlas and the
   trailing data byte-identical, copy the HD pair, refuse to overwrite an existing candidate, and
   check that the source did not change while you worked.

The Shadow's stage, as an example of the command:

```
python -I -B tools\add_shadow_mirrors.py CONTENT\MAP1.scrm --cockpit CONTENT\MAP1_cockpit.bin --extract EXTRACT --track MAP1 --out work\<run>\MAP1.scrm
```

`--extract` and `--track` name the extraction the content was generated from: the stage identifies
the Shadow by its own model there (the guard of `repair_shadow.is_shadow`). It writes the
candidate, its HD pair and a report `MAP1.mirrors.json` (the mounts, the aim, the driver side, the
added triangles, the old and new body bounds). To recalibrate, rebuild from the preserved
pre-mirror body; never append a second pair.

### 3. Regenerate the cockpit

The cockpit is built from the body, so build it again from the candidate:

```
python -I -B tools\cockpit3d.py EXTRACT MAP1 work\<run>\MAP1.scrm work\<run>\MAP1_cockpit.bin --cars N
```

The engine loads `<track>_cockpit.bin` next to the track, so the candidate folder is complete with
the body, its HD pair and this sidecar. A sidecar staged elsewhere is not an installed feature.

### 4. Interior mirror

1. Select the rear window geometrically from the glass (`mirror_optics.select_rear_aperture`): the
   real central rear window, not an average of the rear quarter panes.
2. Fit the mirror from the driver's eye within the housing size the design allows
   (`fit_aperture`), then measure it (`evaluate_aperture`): the share of the rear window's area the
   mirror shows. Sample the aperture and its edges, not only a centre target.
3. Keep apart: optical coverage of the aperture, occlusion by the headrest, the body and the
   driver, what of the outside scene is actually visible, and what is visible on screen.
4. Keep the optics and the style compatible. No giant panoramic or arbitrarily convex mirror to
   push a coverage number, no rear image pasted into the mirror, no pillar removed. If full
   coverage and a credible period design conflict, show the measured options and ask the
   maintainers to choose. The Shadow's thin period housing was chosen that way and covers only part
   of its rear window; that choice does not carry over to another car.

### 5. CPU checks

1. Asset-free regressions on invented geometry (models: `tools/test_mirror_optics.py`,
   `tools/test_shadow_mirrors.py`): the reflection law; aperture projection; every edge of the
   aperture covered when coverage is claimed; a too-small mirror reports a real shortfall; a centre
   aim does not imply coverage; overscan is not coverage; closed housings; no boundary or reversed
   edges at exported float32 precision; paint sampling ignores liners; both mirrors have reflectors
   and attached mounts; the wrong car or a mount on glass is rejected; the binary upgrade keeps
   buffers, other parts and payload; a cockpit with no geometry is rejected. Add the modules to
   `tools/run_ci_tests.py`.
2. On the real candidate: the stage's report, a second application that writes nothing, the
   inputs' hashes unchanged.
3. The driver-side mirror's visibility from the cockpit: rays from the eye, moved through the head's
   range of motion, to the reflective face, against the opaque body, the static cabin and the
   wheel. This is a sample, not a proof for every head position: say so.
4. Compare the silhouette over a full sphere before and after with
   [the generic view check](car-rebuild.md#7-cpu-checks). Use `tools/check_car_views.py`
   with the same `--member`, `--slot`, extraction and source track for both
   files. The mirrors are appended to the body part,
   so this tool counts them in the body component and cannot tell mirror-to-body clearance from a
   hole: expect flagged views on the mirrored body that the bare body does not have, keep them, and
   classify them as in step 6 (body without the mirrors, mirrors without the body).

### 6. Engine checks (GPU, one at a time)

Use one candidate engine (own `BUILD_NAME`) for the baseline and the candidate:

- **Handling unchanged.** Chassis dimensions, mass and identical-input traces (`--physics-trace`,
  `--headless-dump`, 1200 frames) are the same with and without the mirrors.
  Repeat [the headless contact scenarios](car-rebuild.md#5-keep-animation-and-collisions-coherent)
  with `tools/check_car_contacts.py` on both files and compare the selected car's traces.
- **Both exterior mirrors**, front, side and three-quarter, with `--camera orbit`; they stay when no
  cockpit is loaded (`--cockpit` naming a missing file).
- **The driver's view** with `--camera interior`, by day and at night (`--time-of-day 23`), with
  head motion while driving: the driver-side mirror shows the scene behind, the right way round,
  without blocking the road; the interior mirror shows the rear window.
- **Without ray tracing** (`--no-rt`) the mirror shows a dim sky, not the scene behind: report that
  as a fallback, never as a working mirror.
- **See-through check.** `--hole-check cars --hole-check-car N --hole-check-png <existing folder>
  --hole-check-png-all`. Without `--hole-check-png-all` only failures of 20 pixels or more are
  saved, at most 80. A mirror and its stalk can enclose background against the body that is real
  clearance. Keep the raw result. Before calling a flagged region clearance, inspect every one of
  them, run the body without the accessories and the accessories without the body on the same
  engine, and check the accessories' edges and winding at exported precision. Never exempt tag 6
  or raise the threshold; an unexplained region blocks acceptance.

### 7. Video and integration

1. Record the 15-second videos (README.md): day and night driving from the cockpit, and a rotation
   showing both exterior mirrors.
2. The mirror stage is an explicit step after the body repair; it is not part of the current
   recipe. Adding it to the local generation is a new recipe revision in `tools/recipes/`, with its
   test in `tools/test_s1_generate.py` and its description in `docs/LOCAL_GENERATION.md`.
3. Report: the car, the design and geometry choices, the measured coverage and occlusion and their
   limits, the driver-side visibility, the files and binary tested, the videos, and whether the
   result is a candidate or installed.

## Pitfalls

- **Dark liners taken for paint** give black housings: sample the exterior paint by area, ignoring
  matte liners.
- **Mass and bounds.** Without tag 6 the mirrors widen the chassis bounds and raise the inferred
  mass. Check the trace, not only the picture.
- **A stale engine** without tag 6 support gives wrong handling and clear-coated mirror glass.
- **Coverage words.** Optical aperture coverage is not outside-scene visibility; neither is
  on-screen visibility. A centre aim proves nothing about the edges.
- **Inspection cameras.** A camera placed only to inspect the mirror does not show that it works
  from the normal cockpit view.
- **Duplicates.** Running the stage on an already mirrored body, or appending a second pair to
  recalibrate, doubles the geometry: start from the pre-mirror body.
- **Scope.** One car's mirrors do not authorise work on another car's, and a decision taken for one
  car is not permission for the next.
