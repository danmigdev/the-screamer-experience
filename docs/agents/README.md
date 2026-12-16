# Procedures for AI coding agents

Step-by-step procedures for tasks that are repeated across the project, written so that any
assistant (Claude Code, Cursor, Copilot and similar) or a human can follow them. They add detail to
[AGENTS.md](../../AGENTS.md) for one kind of task; the hard rules in AGENTS.md and
[CONTRIBUTING.md](../../CONTRIBUTING.md) always come first.

| Procedure | Use it for |
|---|---|
| [Measure the original](../MEASURING_THE_ORIGINAL.md) | Observe pictures, sound and timing in DOSBox and report a repeatable result |
| [car-rebuild.md](car-rebuild.md) | One car: its bodywork, glazing, wheels and contacts, then its 3D cockpit |
| [car-mirrors.md](car-mirrors.md) | One car: both exterior mirrors and the interior rear-view mirror |

The car procedures run in that order: the mirrors are added to a rebuilt body and take the
driver's eye from the car's cockpit. Each car has its own issue (#22 to #27); the Shadow (#20) is
the reference car, the only one rebuilt so far.

## How to use a procedure

Give your assistant the issue, AGENTS.md and the procedure, for example: "Work on issue #22. Follow
`docs/agents/car-rebuild.md`." If your assistant supports reusable commands or rules (a skill, a
rule file, a saved prompt), keep that wrapper local and thin: it should point to the procedure
here rather than copy it, so that there is one version to keep up to date. Improvements to a
procedure go through a pull request like any other change.

## Rules shared by the car procedures

**One car per run.** The issue names the car. If the target is missing or ambiguous, ask; never
reuse the previous run's car and never start on another car because it shares a tool. Treat a car
name or model identifier as an identifier, never as part of a shell command. Screamer (1995) only:
Screamer 2, Screamer Rally and the "World" mode are frozen.

**Nothing from the game's files in the repository.** Dimensions, coordinates, colours, texts and
names of a car are read from the user's files during local generation or at run time, never typed
into code, comments, tests or fixtures (AGENTS.md, hard rule 3). Tests use invented models. The
generated content, previews, captures and videos stay on your machine (`work/` and `docs/videos/`
are git-ignored); pictures and short clips may be shown in a pull request (CONTRIBUTING.md,
section 6).

**Identity guards.** Every car-specific tool refuses any model other than its own, and a tool
written for one car is never forced onto another by renaming the target or deleting its check.
Write the guard from what the tool can verify without embedded numbers: the part name and kind in
the export, the car's own model in the user's extraction (the archive member it was exported from,
named in the code; its values read at run time), structural facts computed at run time (four
wheels, a symmetric hub layout, windscreen glazing present), and the recipe's pinned archive
identities. The Shadow's guards are the pattern (`repair_shadow.is_shadow`,
`shadow_interior.is_shadow_car`): the body `auto00` whose wheels sit at the wheel pivots of the
member `AUTO00.3DX` of the track's graphics archive (`scr3d.wheel_pivots`), or, after its repair
(the repair's own revision on the body), at the same heights and axle positions and outboard of
them. The name alone identifies nothing: other games' exports reuse it.

**Reference photographs.** Period photographs of the real car the model evokes are used to judge
proportions and layout only. Download them into a new, empty folder under `work/`, never run
anything from it, never use a photograph as a texture, never add real brand badges or logos, and
never commit them.

**Inputs are read, never edited.** The inputs are the local extraction of the user's archives and
a generated (or installed) content directory: see [LOCAL_GENERATION.md](../LOCAL_GENERATION.md)
and [INSTALLATION.md](../INSTALLATION.md). Record their SHA-256 before you start and check them
again at the end. Every run writes into a new, task-specific folder under `work/` (for example
`work/<issue>_<car>/<timestamp>/`) and never overwrites earlier evidence. A rebuilt car reaches
users only through the local generation: a new recipe revision in `tools/recipes/` (historical
recipe files are never edited) and the installer's checks, not by replacing installed files by
hand.

**Resources.** The owner of the machine is usually using it.

- GPU: one GPU job and one engine instance at a time. If your machine has a GPU watchdog, read its
  status before every GPU job and wait while it says hold.
- CPU: heavy jobs at BelowNormal priority with at most 4 threads (set `OMP_NUM_THREADS`,
  `OPENBLAS_NUM_THREADS` and `MKL_NUM_THREADS`, use `--jobs 4` or fewer, `cl /MP4`,
  `ffmpeg -threads 4`), one heavy job per agent at a time; never raise a priority.
- Build candidate engines with their own `BUILD_NAME` (`set BUILD_NAME=<name>` before `build.bat`
  writes into `build\<name>`), so that the working release binary is not overwritten.
- Run Python as `python -I -B tools\<tool>.py ...` from the repository, never from an extracted or
  downloaded folder, with the pinned dependencies (Python 3.12, numpy, pillow, scipy; versions in
  `tools/recipes/`).

**Evidence.** A car task is done when it is shown, not when a counter is green:

- asset-free regression tests for every new tool, added to `MODULES` in `tools/run_ci_tests.py`,
  and an opt-in check on the real generated asset that runs locally;
- the CPU checks and engine checks listed in the procedure, with their raw results kept, including
  failures you have explained;
- a 15-second video of the result: `--frames 900 --record <file>.mp4 --width 1920 --height 1080`
  (60 fps). Check that it has 900 frames and lasts 15 s, and look at the frames at 1, 7 and 13 s;
- in the plan and the pull request: what was built, the measured results and limits, which files
  were tested, and whether anything is a candidate or installed.

If a gate cannot be met (missing data, no GPU, a design decision only the maintainers can take),
stop at that gate, say exactly what blocks it and leave the plan open. Do not claim acceptance,
installation or completeness that was not shown.
