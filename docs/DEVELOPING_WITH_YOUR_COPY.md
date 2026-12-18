# Develop tracks and cars with your copy

Use this workflow to test the first circuit in both directions with the reference car
without installing a package. For ordinary play, use [first-run setup](INSTALLATION.md#first-run-setup).

## 1. Prepare a clean checkout

Use 64-bit Windows, CPython 3.12.6 x64 and the [C++ build prerequisites](../CONTRIBUTING.md#2-getting-started).
Run each command from the repository root in the same PowerShell window.
Stop if any command fails. Use a new run directory each time. Keep your
originals separate and read-only. Everything extracted or generated, including
logs and captures, stays private under the ignored `work/` directory.

```powershell
py -3.12 -m venv work\venv
$py = (Resolve-Path work\venv\Scripts\python.exe).Path
$env:PATH = "$(Split-Path $py);$env:PATH"
& $py -m pip install -r tools\requirements.txt
& $py -I -B tools\s1_generate.py --quality cpu --check-toolchain
.\build.bat release
$exe = (Resolve-Path build\release\bin\tse.exe).Path
$originals = Read-Host 'Folder of your copy containing DATA and GFX (no quotes)'
$run = (New-Item -ItemType Directory -Path work\track-dev -ErrorAction Stop).FullName
```

The toolchain check verifies the interpreter, packages and pinned source
hashes. Start with unmodified tools to get a baseline for comparison.
The first build fetches the pinned Streamline SDK.

## 2. Generate a baseline

The worker takes the original folder and creates a new content directory.
Leave the output path unused, even by an empty directory. CPU bicubic is
an explicit choice for this exercise. The default [Real-ESRGAN](REALESRGAN.md)
method needs the pinned GPU resources. Generating content leaves any
existing installation alone.

```powershell
$baseline = "$run\baseline"
& $py -I -B tools\s1_generate.py --quality cpu --originals $originals --out $baseline
```

Expect `content.json` and `generation.json` directly in `$baseline`. The ordered
track list contains `MAP1` through `MAP6` followed by `MAP1I` through `MAP6I`.
Each pair uses one HD pack under the forward name. The two directions have their
own racing lines, driving data, cameras, cockpit, HUD and scenery files.
On a stage failure, look in the retained job's `logs` directory beside the
requested output. Keep that evidence local.

**Other editions.** The [known reference](LOCAL_GENERATION.md#known-editions)
is the GOG release. The command above warns and tries readable archives
whose hashes differ. Check `edition` in `generation.json` for
`unverified` and the list of differences. Missing required members, invalid
structures, changed inputs or failed conversions still stop generation.
Extraction and individual stages below have no reference hash requirement.
Extraction checks every DAT in the selected tree, including archives outside
the worker's [31 inputs](LOCAL_GENERATION.md#fixed-original-input-recipe).
Each stage still needs compatible members.
In a [controlled test](plans/20261216_231606_contributor_workflow.md), changing only
the packaging of one archive preserved the generated payload. Other
commercial editions remain unverified.

## 3. Index the content and run a race

Keep the index outside the content directory. For a quick check without a
window or GPU, run the following block. The explicit classic model requires
the index to supply the matching driving data. Check for zero index problems,
the classic model in the log and zero failed menu checks.

```powershell
$content = $baseline
$index = "$run\dev-index.json"
& $py -I -B tools\content_index.py --work $content --out $index
& $py -I -B tools\content_index.py --check $index
$saveOptions = @('--settings', "$run\settings.json", '--records', "$run\records.json", '--ghost-dir', "$run\ghosts")
foreach ($layout in 'MAP1', 'MAP1I') {
    & $exe --content-index $index --track "$content\$layout.scrm" --driving classic --autopilot --sim-only 12 @saveOptions
    if ($LASTEXITCODE) { throw "Classic race failed on $layout" }
}
foreach ($test in 's1_forward_tracks', 's1_forward_races', 's1_reverse_tracks') {
    & $exe --menu-test "tests\menu\installed\$test.txt" --content-index $index
    if ($LASTEXITCODE) { throw "Menu test failed in $test" }
}
```

The short simulations check race startup. The menu scripts use temporary profiles
and check the launch arguments. The reverse script also exercises the league
awards, record tables, kept replays and TIME ATTACK ghosts.

To drive or open the selector, run one command at a time on a DirectX 12
machine. Enter Screamer to check the intro and S1 menus. The last command
temporarily offers all installed layouts in TRACK SELECTION. It leaves the
profile's unlock level unchanged. Keep the separate save paths for test races.

```powershell
& $exe --content-index $index --track "$content\MAP1.scrm" --player --driving classic @saveOptions
& $exe --content-index $index --track "$content\MAP1I.scrm" --player --driving classic --s1-detail 2 @saveOptions
& $exe --content-index $index --menu @saveOptions
& $exe --content-index $index --menu --s1-test-reverse @saveOptions
```

With the override and all twelve layouts installed, move right from the sixth
forward circuit to reach the first reverse layout. Compare `--s1-detail 0`,
`1` and `2` on the same camera for LOW, MID and HI scenery. Use
`--original-anim` to compare stepped texture frames and poses with the
default interpolated playback. Use `--no-anim` to freeze material frames.

## 4. Iterate on individual stages

Copy only the two archive directories into a fresh folder. Scanning the
whole game tree can mistake a replay placeholder or a saved profile for
an archive. Extract once, then run scripts from the checkout. For each
experiment, choose a new stage directory. Keep the full-resolution override
directory empty. Run the commands in order so the
sky, HD and cockpit stages read the repaired export. These are the CPU options
from [`stage_arguments`](../tools/s1_generate.py). The exporter and HD tool
need their sibling Python modules, so keep the script directory on the import
path with `-E -s -B` for those two commands.

```powershell
$archives = (New-Item -ItemType Directory -Path "$run\archives" -ErrorAction Stop).FullName
foreach ($dir in 'DATA', 'GFX') {
    Copy-Item -LiteralPath (Join-Path $originals $dir) -Destination $archives -Recurse -ErrorAction Stop
}
$extract = "$run\extract"
& $py -I -B tools\scrdat.py extract-all $archives $extract
if ($LASTEXITCODE) { throw 'Archive extraction failed' }
$stage = (New-Item -ItemType Directory -Path "$run\stage-1" -ErrorAction Stop).FullName
$empty = (New-Item -ItemType Directory -Path "$run\empty-fullres" -ErrorAction Stop).FullName
$env:OMP_NUM_THREADS = $env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = '1'
& $py -E -s -B tools\export_track.py $extract MAP1 AUTO00 "$stage\MAP1.scrm" --no-surfaces --no-terrain-blend --no-waterfalls --scenery-poses --roadside-clearance
& $py -I -B tools\s1_sky.py --track "$stage\MAP1.scrm" --out "$stage\MAP1_skyhd.png"
& $py -E -s -B tools\hd_textures.py "$stage\MAP1.scrm" --out $stage --jobs 1 --detail 0.6 --reflect 1 --full-res $empty --mlb "$extract\MAP1H\MAP1.MLB" --cpu-upscale --no-upscayl
& $py -I -B tools\cockpit3d.py $extract MAP1 "$stage\MAP1.scrm" "$stage\MAP1_cockpit.bin" --cars 0
& $py -I -B tools\s1_drive_data.py --extract $extract --track MAP1 --out "$stage\MAP1_drive.json"
& $py -I -B tools\s1_scenery.py --extract $extract --track MAP1 --out "$stage\MAP1_motion.bin"
& $py -I -B tools\s1_cameras.py --extract $extract --track MAP1 --out "$stage\MAP1_cameras.json"
& $py -I -B tools\hud_assets.py --extract $extract --track MAP1 --out $stage --per-track --cpu-upscale
& $py -I -B tools\s1_props.py --extract $extract --track MAP1 --out $stage --cpu-upscale
& $py -I -B tools\s1_reverse.py --extract $extract --track MAP1I --out $stage
& $py -I -B tools\s1_drive_data.py --extract $extract --track MAP1I --out "$stage\MAP1I_drive.json"
& $py -I -B tools\s1_cameras.py --extract $extract --track MAP1I --out "$stage\MAP1I_cameras.json"
& $py -I -B tools\s1_frontend.py --extract $extract --out "$stage\frontend" --letter-marks scale4x --race-screen gameh --cpu-upscale
```

The reverse stage checks the completed forward export before using the
reverse archive's `MAP1OPP.SPL`. Keep `MAP1_hd.bin` and `MAP1_hd.png`
under their original names. A stale `MAP1I_hd*` file stops the conversion.
To test the two scenery readers with invented data and then the matched
files for this layout, run the following commands.

```powershell
.\tools\test_s1_scenery_native.bat
if ($LASTEXITCODE) { throw 'Native scenery tests failed' }
& .\build\s1-scenery-tests\test_s1_scenery_native.exe "$stage\MAP1I_motion.bin" "$stage\MAP1I.scrm" "$stage\MAP1I_poses.bin"
if ($LASTEXITCODE) { throw 'Reverse scenery validation failed' }
```

To try the result, repeat section 3 with `$content = $stage` and a new index
filename. Skip the installed scripts on a standalone export. They expect
the complete set of layouts and one playable car. Read the prerequisites at the top of each [menu script](../tests/menu/).
Use the [car procedures](agents/README.md) for bodywork, cockpit and mirror
changes. Keep identity checks intact. Never rename another car to pass one.

## 5. Prepare a change to a pinned tool

Direct stages let you test edits while the worker correctly rejects changed
source hashes. Before merging, coordinate the next free CPU and Real-ESRGAN
recipe revisions with a maintainer. Add both files under `tools/recipes/`,
update the active paths and profiles in `tools/s1_generate.py`, then record
the final source hashes in both new recipes. Leave historical recipes intact.
Update the relevant tests and run the toolchain check and generation again
with the same inputs into `$run\candidate`.

Compare both workers' inventories by relative path, byte count and SHA-256.
No output means the payloads match. Review the two receipts separately for
the expected recipe and source changes.

```powershell
$old = (Get-Content "$baseline\generation.json" -Raw | ConvertFrom-Json).generated_files
$new = (Get-Content "$run\candidate\generation.json" -Raw | ConvertFrom-Json).generated_files
Compare-Object $old $new -Property path,size,sha256 -CaseSensitive
```

Explain every difference and test the candidate index again. If you lack
reference archives or the required setup, ask a maintainer to perform the
payload comparison in the [pull request](../CONTRIBUTING.md#3-how-we-work).
Share the method, results and any limitations. Never commit archives,
extracted members, generated files or local paths.
