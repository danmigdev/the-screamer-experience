# Local Screamer 2 setup for acceptance testing

The opt-in build of `tse.exe` prepares a second, separate installation index. The ordinary release and its first-run screen still serve Screamer 1. Screamer 2 remains unavailable in the selector. This workflow exercises installation and repair while the release and gameplay checks remain open.

## Build and prepare

Use the integrated Windows development tree with the archive reader, audited exporter, developer recipe and restartable offline runner. Keep the existing Streamline and ymfm dependencies available. Follow the normal Windows build prerequisites and use a separate build name.

```powershell
$env:BUILD_NAME = "candidate"
.\build.bat release s2setup
$exe = ".\build\candidate\bin\tse.exe"
& $exe --install-python --python-archives .\offline
```

The Python command uses the four pinned files in the chosen offline directory. Skip this step if the same per-user toolchain is already installed. Setup rechecks it without downloading anything. The optional generator payload is embedded only in the opt-in build. The developer recipe has its own independent tool list.

## Private package for upgrade tests

For a disposable Windows package use a fresh output directory outside the repository's `dist` tree.

```powershell
python tools/package_release.py v0.0.1 --private-qa --engine $exe --output .\work\qa\candidate
```

The packager verifies the embedded workers in both executables. The developer pair requires `--private-qa` even if it occupies the default build location. Keep the ZIP and `SHA256SUMS.txt` private. Their names match the files expected by the [upgrade checker](../tools/check_release_upgrade.py). The developer worker includes preview tools and remains [blocked for distribution](DISTRIBUTION_POLICY.md#development-tools).

## Setup window

After preparing the private toolchain, open the window from the opt-in build.

```powershell
& $exe --install-s2-ui
```

Choose your own installation folder, installation ZIP or disc image as the source. Keep a matching BIN and CUE together. Select a writable destination, keeping the originals outside its `s2-local` folder. Leave prepared content blank to generate locally. Select CPU or offline HD for local generation, or select GPU import and provide both folders described below. Press **Prepare**. Each stage reports its own progress. **Cancel** or Escape requests a safe stop before selection. Wait for verification or the current worker to stop, then use **Retry** to resume. After selection, **Done** closes setup. The window does not launch a game.

The same paths and tier used below can prefill the window. Opening it makes no installation changes. If a private tool is missing, run the offline toolchain command above and retry.

### Choosing the source

The initial supported layout is the English DOS installation or its matching disc. Choose a directory, ZIP, ISO, or a single-file MODE1/2352 BIN with its matching CUE. Setup reads the source in place. If **Prepare** finds multiple installations, choose one under **Source copy** and press **Prepare** again. The list shows paths inside the source. Editing the original source clears the choice.

An optional CD audio notice does not block preparation. To supply an audio index, select the CUE file with the matching BIN beside it. A folder or ZIP can also contain the pair in a single `CD` directory under the installation or beside it. Detection checks the index and image size only. It does not import or play music. If the selected disc itself is unreadable, supply an intact pair or use the installed directory. For a wrong game or invalid archives, choose a complete Screamer 2 copy.

## Command line

The following example uses a local ZIP. The English DOS version is the initial tested source. Source discovery and archive validation run before generation.

```powershell
& $exe --install-s2 --install-root .\qa-install --originals .\originals.zip --s2-tier cpu
& $exe --install-s2-check --install-root .\qa-install
```

If several copies match, setup stops and lists the possible `--s2-select` arguments. Repeat the command with one of them, for example `--s2-select "Backups/Install A"`. Use the displayed relative path with forward slashes. A dot means the top level. Matching ignores case. An unlisted choice stops setup and leaves any previous selection in place.

For offline bicubic HD use `--s2-tier offline-hd`. Both tiers run without GPU enhancement. CPU is the default. Progress includes archive decoding, the selected generation units, staged file counts and final checks. Raw diagnostics stay under `s2-local/attempt-*/generation.log`. Keep that directory private.

An optional `--local-content DIR` uses an existing #349 result with `DIR/tracks` and `DIR/snapshot.json`. Supply the same originals, tier and project edition identifier `local-validation`. Setup independently checks those bytes against the originals and the current recipe. The staged copies are independent of the cache. A caller-supplied receipt alone cannot select content.

## Import a completed GPU overlay

Use the offline HD result as **Prepared content** and its matching completed GPU output as **Matching GPU overlay folder**. Each folder must contain its own `tracks` directory and `snapshot.json`. Both snapshots must come from the pinned developer recipes for the selected source. An overlay made against a CPU-only build cannot be paired with an offline HD result.

```powershell
& $exe --install-s2 --install-root .\qa-install --originals .\originals.zip --s2-tier gpu --local-content .\offline-hd --s2-gpu-overlay .\gpu
& $exe --install-s2-check --install-root .\qa-install
```

Setup verifies the original media and stages a complete offline HD copy in a fresh attempt. It checks every required overlay pack against the corresponding scene, backend identity and file digests, replacing only the staged copies. Allow space for that copy, the larger enhanced outputs and a temporary file. Setup does not invoke a GPU or install an upscaler. A missing, changed or incompatible pack stops the import and preserves the previous selection. Repeat the command with both verified folders for repair. The installed version can be checked without the originals, prepared folders or GPU.

## Cancel and repair

Open a second PowerShell window in the same directory and set `$exe` to the
same opt-in executable. Request cancellation with the same installation root.

```powershell
& $exe --install-s2-cancel --install-root .\qa-install
```

Repeat the original setup command to resume. After a forced shutdown the worker job closes. Finished units are eligible for reuse after their keys and files pass verification. Incomplete staging directories can remain on disk. A stopped first attempt leaves no selected index. A stopped upgrade retains the previous selection until the replacement passes all checks and the pointer is switched atomically.

If `--install-s2-check` reports damaged or stale content, repeat
`--install-s2` with the same `--install-root`, `--originals` and any
`--s2-select` choice. Specify the tier you want to restore. Omitting
`--s2-tier` selects CPU.

- For **CPU or offline HD**, use `--s2-tier cpu` or `--s2-tier offline-hd`.
  Supply a matching prepared folder with `--local-content`, or omit it
  to let setup check its cache and regenerate missing or damaged units.
- For **GPU import**, repeat the [original command](#import-a-completed-gpu-overlay)
  with `--s2-tier gpu`. Both the offline HD folder (`--local-content`) and
  its matching GPU overlay (`--s2-gpu-overlay`) are required.

Allow space for the cache and a separate staged copy. Setup keeps earlier
versions and attempts for inspection. After repair, repeat the
[check command](#command-line) to verify the selected receipt, complete
file inventory and runtime index.

### Detach S2

To clear the S2 selection while keeping its files, run

```powershell
& $exe --install-s2-detach --install-root .\qa-install
```

The S1 selection, installed versions and profiles stay in place.
`--install-s2-check` then reports that S2 is detached. To select S2
again, repeat setup for the desired tier. The opt-in S2 commands have
no rollback or uninstall operation.

### Sharing a destination with S1

For a shared root, finish S1 installation first. If S1 setup stopped
during initialization, retry it with the original build before starting
S2 there. Wait for any active installer to finish. You can also choose
a separate S2 destination.

If an earlier S2 attempt has already created `s2-local` inside an
unfinished S1 root, keep the folder and any profiles intact. S1 can
refuse to initialize that nonempty directory. Install S1 in another
empty destination and use `--install-s2-check` on the original root
to check any selected S2 version. Detaching S2 retains its workspace
and cannot turn that root into an empty installation directory.

## Verify the generated layouts

For a developer review, use the matching extracted archive tree and
the `tracks` folder of a prepared build. Keep the report directory
outside both inputs. Use Python with the pinned dependencies.

```powershell
python -B -I tools/s2/s2_verify_edition.py .\data .\cpu\tracks .\work\check-cpu --structure-only
python -B -I tools/s2/s2_verify_edition.py .\data .\offline-hd\tracks .\work\check-hd --require-hd --gates .\work\planes.json
python -B -I tools/s2/s2_verify_edition.py .\data .\cpu\tracks .\work\check-pair --compare-hd .\offline-hd\tracks --structure-only
```

Each command writes `edition.json` in the specified output directory.
Check the exit status and the report scope. A structural pass covers
both model sets for each supported layout. It checks the source pairs,
road and grid, animation and surface references, matching track geometry
and any adjacent HD packs. It checks source-backed grip values, bumps
and road classifications, then compares per-triangle surface assignments
between model sets. Wheel support and braking still require driving
measurements. `--require-hd` requires a complete pack for
every scene. The report lists omitted night variants separately.

Use `--compare-hd` to check two separate track folders together. Supply
the CPU folder first and the offline or GPU HD folder after the option.
The command requires every HD pack in the second folder. It compares
both fresh reports against the supported layouts, both model sets and
the expected omissions. A failed tier or mismatch returns a nonzero
status even if the other tier passes. The combined `edition.json`
contains the individual `cpu` and `hd` reports and a `gate_checks`
summary. A successful `--structure-only` pair skips all 48 timing checks.
To check measured planes, replace `--structure-only` with `--gates FILE`.
Both tiers must use the same reference bytes and cover the same lines
and checkpoints for each layout.

The comparison matches entries by `layout` and `export`. For each CPU pass,
`export_sha256` identifies the exact `.scrm` file. Compare it with the
matching receipt entry for that tier and roster. The same export must
match across tiers. The two rosters may use different files. Their
`layout_sha256` must match across rosters and tiers for the same
layout. It covers triangle positions in drawing
order and every racing line in order. Separate HD files, the source
archives and the origin of timing measurements require their own checks.

Use `--gates` with independently measured planes keyed by layout.
Both model sets use the same reference. The [plane format](plans/20261226_123104_s2_track_verification.md#implementation-and-evidence)
and [invented example](../tools/test_s2_verify.py) specify the coordinate
system and checkpoint order. If measurements are unavailable, explicitly
choose `--structure-only`. Its timing checks are marked `SKIP`.
With `--gates`, compare `gate_reference_sha256` in the report to the
independently reviewed file. Each passing entry records the number of
lines and checkpoints checked per line. A path running along the finite
width of a gate has no unique crossing and fails. The digest identifies
the supplied file. The reviewer must establish its measurement source.
Use separate installed race and visual checks for driving and appearance.

## Inspect wheel samples

The opt-in build can add a local CSV beside a headless physics trace.
Use a prepared S2 scene with aligned per-face tags and a new output
path outside the installed version.

```powershell
& $exe --track $scene --sim-only 12 --music off --physics-trace .\work\probe.bin --wheel-surface-trace
python -B -I tools/s2/s2_wheel_samples.py .\work\probe.bin --cars 10 --seconds 12
```

Both `probe.bin` and `probe.bin.surfaces.csv` must be new. Keep both files
private and require both commands to exit successfully. Supply the
intended grid size and duration to the checker, independent of how much
was written. The example uses ten automatic cars and the normal initial
clock. Add `--race-clock` to the checker for a scripted race with the
standard countdown. Interrupted writes can leave partial files.

Join the CSV to the binary trace by zero-based frame and car. Each
`time_s` value round-trips the binary frame time. Corner numbers 0 to 3
mean front left, front right, rear left and rear right. The `on` field
is the suspension support flag in the binary trace.

`centre_entry` is the SURF index beneath the physical wheel centre.
`tread_entry` is the index at the tread sample with the greatest road
height relative to the sampled point. Both refer to the current scene's
table. Zero is its unclassified entry. A missing probe is `-1` even if
the suspension still reports support. These observations can differ
at an edge. They do not measure forces or applied grip.

## Which index can be opened

Use the version selected by `s2-local/current.json`. A direct launch
checks the owner, selected version and quality tier, verifies the receipt
and files, and checks each layout against the complete vehicle list.
Setup can verify a new version while the previous one remains active.
The new version becomes usable only after setup selects it.

An old path can therefore stop working after a repair, a change of
tier or a detach. Run `--install-s2-check` with the same installation
root. If the check succeeds, update the path to the selected index. If
the selection is missing or damaged, run setup again. Editing the
selection or copying an old index into a new version can invalidate it.
