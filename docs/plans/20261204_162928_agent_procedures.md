# Publish the standard agent procedures: car rebuild and mirrors (#64)

Created 2026-12-04 16:29:28. Branch `docs/agent-procedures` from `main` (`85d18c6`), worktree
`wt/agent-procedures`. Evidence of the rebuild check: `work/agent_procedures/20261204_162928/`
(local only, derived from the game data).

## Goal

The cars were rebuilt with standard procedures for AI coding agents that existed only as private
assistant instructions. Publish them in a neutral form that any assistant, or a human, can follow
to rebuild the other cars (#22 to #27), point to them from `AGENTS.md` and `CONTRIBUTING.md`, and
check them by rebuilding one part of a car with them.

## Sources

- The private vehicle-repair procedure (bodywork, glazing, wheels, contacts, validation, install
  and video gates) and its tool reference, written on 2026-12-01
  (`docs/plans/20261201_010315_fix_car_skill.md`).
- The private mirror procedure (both exterior mirrors, interior calibration, design gate) and its
  tool reference, written during `docs/plans/20261201_194926_shadow_mirrors.md`, with that plan's
  verification notes.
- No written cockpit procedure exists: the parameterised cockpit procedure was planned but never
  written. The cockpit part is reconstructed from the cockpit plans
  (`20261129_062830_cockpit.md`, `20261129_163910_cockpit_r2.md`), the Shadow interior plan
  (`20261201_144807_shadow_diablo_interior.md`), the planned procedure's acceptance criteria, the
  owner's recorded feedback on driver position and gauge visibility, and the tools themselves.

## Design

- `docs/agents/`: a folder of its own, next to the other documentation, so that further procedures
  can join it; `README.md` holds the rules shared by the car procedures (target, clean room,
  identity guards, inputs, resources, evidence) so that each procedure keeps only its own steps.
- `car-rebuild.md`: bodywork, glazing, wheels and contacts, then the cockpit, because the cockpit
  is generated from the rebuilt body and its glazing. `car-mirrors.md`: both exterior mirrors and
  the interior mirror, which need the rebuilt body and the cockpit's driver eye.
- Each procedure: purpose, what exists (generic tools versus Shadow-only adapters), inputs by
  repository-relative path or by the tool that produces them, steps with the repository's
  commands, CPU checks, engine checks, video and integration through a new recipe revision, and
  pitfalls.
- Removed or rewritten for the public form: local paths and worktree names, the private board
  and its card numbers, machine-specific watchdog files, assistant-specific invocation syntax and
  memory files, per-car slots and names from the game's data, and the reference car's measured
  values (the procedures name the tools that measure them instead). The rule that per-car tools
  must not embed numbers from the game's files is stated in the identity-guard rule.
- Pointers: one bullet in `AGENTS.md` ("Where things are") and one in `CONTRIBUTING.md`
  (section 10).

## Check: rebuild one part of a car with the procedures

CPU only, no engine and no GPU, BelowNormal priority on four logical cores, one numerical thread
per process. Inputs, read-only: the installed owner-test content (recipe revision 10) and the local
extraction, whose `GAME` and `MAP1H` members are identical to the ones recorded in the content's
`generation.json`; every pinned tool source used here matches the repository.

| Step (procedure) | Command | Result |
|---|---|---|
| Rebuild the cockpit (`car-rebuild.md`, step 6) | `cockpit3d.py EXTRACT MAP1 <installed MAP1.scrm> <run>\cockpit\MAP1_cockpit.bin --cars 0` | 5 s; byte-identical to the installed sidecar (SHA-256 `b4dde8c0...216d2`), its JSON too |
| Cockpit checks (step 7.2) | `cockpit_check.py <scrm> <cockpit> <run>\cockpit\check --extract EXTRACT --track MAP1` | 16 min on one core. Finite values, unit normals, UVs and texels in range, wiper blades 10 to 45 mm over the glass and none off it, arm reach 0.71 to 0.95 of the arm. Flags not yet classified: 78 cockpit edges crossing the body shell by more than 1 cm (deepest 0.44 m) and 6 static vertices that the six-ray test finds outside the body |
| Exterior mirrors (`car-mirrors.md`, step 2) | `add_shadow_mirrors.py <installed MAP1.scrm> --cockpit <rebuilt cockpit> --out <run>\mirrors\MAP1.scrm` | 1 s; both mirrors added (2088 triangles, revision -6), driver side left as the cockpit eye says; old buffers, other parts and trailing payload unchanged |
| Regenerate the cockpit (step 3) | `cockpit3d.py EXTRACT MAP1 <run>\mirrors\MAP1.scrm ... --cars 0` | Identical to the pre-mirror cockpit, as the reference car's evidence says |
| Second application (step 5.2) | `add_shadow_mirrors.py <candidate> ...` | `already-present`, no file written |
| Interior mirror (step 4) | `shadow_mirrors.build_interior_mirror` on the candidate | Optical aperture coverage 0.690, not full: the documented thin-housing decision |
| Asset-free regressions (step 5.1, step 7.1) | The seven car modules of `tools/run_ci_tests.py` | 96 tests, 0 failures, 0 errors, 0 skipped |
| Silhouette (step 5.4) | `check_shadow_views.py <installed MAP1.scrm> <candidate> --neutral-only --jobs 2` | 81 s. Pre-mirror body: 528 views, no findings. Mirrored body: 11 flagged views of 1 to 7 enclosed pixels each, all in the body component, which includes the appended mirrors. Kept raw, not classified here; the reference car's GPU evidence classified the equivalent flags as mirror-to-body clearance. `car-mirrors.md` now says so at step 5.4 |
| Inputs | SHA-256 before and after | Unchanged |

Not run, by design of this check: every engine and GPU step (see-through check, driver's view,
traces, videos) and the integration into a recipe. They need a built engine and one GPU job.

## Progress

- [x] Private procedures located and read; the cockpit procedure found missing and reconstructed.
- [x] `docs/agents/README.md`, `car-rebuild.md`, `car-mirrors.md`; pointers in `AGENTS.md` and
  `CONTRIBUTING.md`.
- [x] Rebuild check, CPU only, about 20 minutes in all (results above). The procedures gained two
  notes from it: `cockpit_check.py`'s run time and unclassified flags on a bespoke interior
  (`car-rebuild.md`, pitfalls), and the mirrored body's flags in the CPU silhouette check
  (`car-mirrors.md`, step 5.4).
- [x] `tools/test_no_local_paths.py` passes.
- [ ] Open for the maintainers: classify the 78 shell crossings and 6 outside vertices that
  `cockpit_check.py` reports on the installed Shadow cockpit; run the engine steps of both
  procedures on a new car with its own adapter (#22 to #27).
