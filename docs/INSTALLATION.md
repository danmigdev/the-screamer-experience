# Native installation and updates

## Scope of this increment

The version manager is native code in `tse.exe`, not a batch/Python product launcher. An installed root executable validates the selected version and starts its runtime with explicit content-index and persistent-profile paths. Normal startup opens the existing menu. No game-derived files are fetched or distributed.

First-run setup prepares the private tools, runs the local worker and installs a validated
version. The maintenance commands also support staging and activation as separate operations.

Online delivery, signature verification, uninstall and release-provenance checks
remain separate work.

## Profile locations and migration

The installed launcher keeps saves in `profiles/default/` under the installation
root. Installing an update or rolling back keeps that folder in place.

When a standalone or development build needs a default profile, it uses
`%APPDATA%\TheScreamerExperience\`. The first time it finds only the former
`%APPDATA%\OpenScreamerRTX\` directory, it renames the entire directory.
Settings, records, ghosts, replays, backups and any other files move together.
If both directories exist, the engine uses the new one and leaves the older
directory intact. If neither exists, the engine creates the new directory.

If another program blocks the rename, the engine logs a warning, keeps using
the old directory and retries when it next needs the default path. Close any
program holding that directory open. The engine leaves linked legacy directories
in place. Explicit `--settings`, `--records` and `--ghost-dir` paths take
precedence for their respective files.

## Recordings after regeneration

Generating content again leaves your profile in place. The game checks each
kept replay and TIME ATTACK ghost against the installed track number, track
ID when recorded, `.scrm` filename and byte count, and car ID at the recorded
model slot. Moving an installation to another folder is fine. These formats
store no content hash, so changes that leave all those fields identical can
go undetected. The game also checks the recording itself before playback.

- **VIEW RECORDS** keeps the time and its R. Highlighting an incompatible
  total shows whether the track or car changed. Restoring compatible content
  makes the replay available again while its total is still on the board.
  When faster times push a total off the board, its replay retires as usual.
  A missing, damaged or unsupported replay file can still lose its R.
- **TIME ATTACK** warns at car selection for both NEW and RESUME if the kept
  ghost needs different content. You start solo. The old file stays in place
  until the game has a replacement ready. Before saving the new run it moves
  the old ghost to `s1_ghost_t<N>.s1gh.bak` in the same profile, where `N` is
  the track number. Existing backups are kept, using `.bak.1`, `.bak.2` and so
  on. If the backup fails, the game leaves the old ghost alone.

To recover an older ghost, close the game and restore the matching content.
If a new ghost has taken its place, first move the current `.s1gh` file to
a safe location, then copy the desired backup to the original `.s1gh` name.
Reopen TIME ATTACK and choose RESUME. Keep your backups until you have
verified the run.

## First-run setup

When a standalone `tse.exe` opens the menus without a usable Screamer track, setup opens in the
selector window. It checks a previously saved folder first, then the executable folder.
For a ZIP with a `bin` directory it also checks the package root, `Screamer` and
`game\Screamer` in and beside the package. A local build also checks the checkout's
`game\Screamer`. Setup then tries the system drive's `GOG Games\Screamer` and the usual
GOG Galaxy and GOG.com locations under Program Files. It checks each folder and its
`SCREAMER` child. **More options** lets you choose a folder to check without starting
installation. Press Esc to go back one page. The menu
shows characters outside its Latin-1 font as bracketed hexadecimal codes. The folder picker and
saved path retain the original Unicode spelling.

The check reads the [31 archives in the active recipes](LOCAL_GENERATION.md#known-editions).
For each circuit it needs both `DATA/MAPn.DAT` and `DATA/MAPnI.DAT`, plus
the shared `GFX/MAPnH.DAT`. Seven other archives supply common assets.
The build embeds their relative names, sizes and SHA256 hashes. The engine checks archive bounds,
member names, flags and ranges before comparing identities. It never runs original programs,
extracts files or downloads game data. A structurally readable archive with a different identity
gets an unknown-edition warning with the number of differences and the first affected archive.
A damaged directory or missing file gets a repair instruction.

For an unknown edition, select **Try unverified copy** and then **Try this copy anyway**.
The default is Cancel. Setup remembers the folder, but asks again before trying unverified
files in a later session. If any selected archive changes, even on a retry, reopen setup
to check the files again. The generator checks the required members and the generated
output. On failure, review the local `generation.log` and stage logs before retrying.
See [known editions and how to report compatibility](LOCAL_GENERATION.md#known-editions).

On a fresh installation select **Install and play**. If setup still needs your copy,
select **Choose and install** and pick the folder with `DATA` and `GFX` or its parent.
Once verified, setup saves the folder, prepares private tools, generates content and
starts the game. Cancelling the folder picker leaves the previous choice intact.
**Update and play** asks before installing a new version. Switching the saved source
also requires confirmation. Both prompts default to keeping the existing choice.

Setup recommends Real-ESRGAN on NVIDIA (up to 108 MB) unless you previously selected
CPU. Otherwise it uses CPU bicubic textures (up to 68 MB). Open **More options** to
choose the other method on NVIDIA or to check a folder, change CD music or select
**Manual setup**. Setup verifies existing tools before reuse. An error stops the
sequence. **Retry installation** resumes the failed tool step. Cancelling an automatic
download returns to the first page and requires a new choice.

The automatic path adds **The Screamer Experience** to the current user's Start menu
when Windows allows it. A shortcut of the same name is left untouched. If no shortcut
appears, run `%LOCALAPPDATA%\The Screamer Experience\installation\tse.exe`.

**Manual setup** or **Use this folder** remembers a verified source in the local settings (`menu.originals`). Each setup
checks it again. The planned destination is
`%LOCALAPPDATA%\The Screamer Experience\installation\versions\<release>\content`.
When the installation root already contains files or a different source was saved, setup asks first
and defaults to keeping the current choice. No permission to overwrite files is saved.
Setup also looks for [CD music](#cd-music). After saving, choose **Finish and exit** or
prepare the private Python runtime. Neither option
generates game content or changes the source files, installation or active version.

The installed launcher continues to validate its selected version before starting the engine.
Broken or incomplete installations still fail validation. Use the maintenance commands below to
check an installation or roll it back.

## Private Python runtime

Choose **Install Python (68 MB)** to fetch the [four pinned Windows AMD64 files](../THIRD_PARTY_NOTICES.md)
from python.org and PyPI. The progress bar shows bytes received. Esc requests cancellation.
If the connection drops, check the network and choose **Install Python** again. The next attempt
starts from scratch. Setup verifies the exact size and SHA-256 of each archive before extracting it
with Windows `tar.exe`. Setup uses neither pip nor a system Python.

The maintenance command `tse.exe --install-python` does the same work without graphics or game
files and prints the path to the interpreter. For an offline install, place these four unmodified
files in one folder and run `tse.exe --install-python --python-archives "folder"`.

- [python-3.12.6-embed-amd64.zip](https://www.python.org/ftp/python/3.12.6/python-3.12.6-embed-amd64.zip)
- [numpy-2.5.5-cp312-cp312-win_amd64.whl](https://pypi.org/project/numpy/2.5.5/#files)
- [pillow-13.0.0-cp312-cp312-win_amd64.whl](https://pypi.org/project/pillow/13.0.0/#files)
- [scipy-1.18.1-cp312-cp312-win_amd64.whl](https://pypi.org/project/scipy/1.18.1/#files)

The runtime lives in `%LOCALAPPDATA%\The Screamer Experience\toolchains\python-3.12.6-b4f3109c`,
beside the installation. Setup verifies the extracted files and imports the packages before
publishing this directory. Running setup again checks the existing runtime offline. On long Windows
paths, setup records the full private package directory in `python312._pth`. If you move your
profile or setup reports changed Python files, close the engine, move that runtime folder aside
and run setup again. Leave the other toolchains and profiles in place.

## Real-ESRGAN and CPU bicubic

When Python is ready, choose **Install Real-ESRGAN (40 MB)** for the default quality.
Setup gets the NCNN/Vulkan backend, OpenMP runtime and Standard 4× model from
[Upscayl 2.15.0](https://github.com/upscayl/upscayl/tree/4f39acfc6f88260d105920a64deff8431d5e1544/resources).
It checks each size and SHA-256, then verifies the complete folder before making it available.
The [third-party notices](../THIRD_PARTY_NOTICES.md) cover each download.

Press Esc to cancel or choose **Install Real-ESRGAN** again to retry. Setup checks an existing
copy offline. If any file is missing, changed or unexpected, close the engine, move only
`%LOCALAPPDATA%\The Screamer Experience\toolchains\realesrgan-2.15.0-4f39acfc` aside and retry.
Choosing **Use CPU bicubic** skips these downloads. Setup saves `menu.generation_quality`
as `cpu` only on that explicit choice. Successful verification selects `realesrgan`.
Cancellation and errors leave the previous preference in place.

For maintenance, `tse.exe --install-realesrgan` prints the verified resource directory.
For offline setup, put the four unmodified files from
[win/bin](https://github.com/upscayl/upscayl/tree/4f39acfc6f88260d105920a64deff8431d5e1544/resources/win/bin)
and [models](https://github.com/upscayl/upscayl/tree/4f39acfc6f88260d105920a64deff8431d5e1544/resources/models)
in a single folder and run `tse.exe --install-realesrgan --realesrgan-files "folder"`.
Use `upscayl-bin.exe`, `vcomp140.dll`, `upscayl-standard-4x.param` and `upscayl-standard-4x.bin`.
This command leaves menu preferences alone.

## Generate and install

Manual setup waits for **Generate and install** after you choose the quality.
**Install and play** continues automatically.
The engine starts the native `bin\tse-setup.exe` companion and closes. The companion waits for
the engine to exit, so rendering and GPU inference cannot overlap. It rechecks your source and
the selected tools. It unpacks only the two active recipes and their source-locked scripts into
a private directory and checks every file before starting the isolated interpreter.

The window shows archive and stage completion, image counts during GPU batches, then file
counts during installation. A single track export can take minutes. The estimate appears
once setup has measured conversion progress on your machine. Waiting alone never advances
the bar. Setup prepares the six forward circuits, then the six reverse layouts and finally
the shared menus. It can process two layouts at once. CPU workers retain the recipe's
thread limits. Real-ESRGAN requires an available
monitored NVIDIA GPU. The progress window shows the GPU selected by the engine and the
upscaler's Vulkan device number. These numbers can differ from the Windows adapter index.
Other applications can stay open. Setup checks the GPU's memory use, temperature
and power draw, along with available system memory. If a limit is reached, let the
system cool down or free resources and choose **Retry**. If another TSE generation
is using the GPU, wait for that job to finish before retrying.
If the selected device is unsupported or two adapters have identical names,
choose **Use CPU bicubic** to continue without GPU upscaling. Pressing C selects
the CPU retry for this attempt only. The saved preference stays unchanged.

Press Esc or **Cancel** to stop before activation. Setup stops the worker and its children and
leaves the active installation alone. **Retry** or a later run starts from scratch. Setup
replaces only its marked temporary workspace at
`%LOCALAPPDATA%\The Screamer Experience\generation`. After a worker error, inspect
`generation.log` there and the stage logs under `.content.generate-*\logs` before retrying.
The successful run removes this temporary workspace.

The installer checks the originals, generated receipt, asset headers and copied files in
private staging. **Activating version** starts a short, non-cancellable update under the
installation lock. The previous version stays available for rollback and profiles remain
outside version folders. For manual setup, choose **Start game** when setup finishes. Later, run
`%LOCALAPPDATA%\The Screamer Experience\installation\tse.exe`. To install another version,
start the downloaded `bin\tse.exe` again. The installed version contains the base engine
and notices. Setup leaves optional DLSS DLLs in the downloaded folder.

### Updating an installation with one car

Close the game, extract the full new release and open its `bin\tse.exe`.
Choose **Update and play** to regenerate content with the expanded car list.
Setup upgrades the installed launcher before selecting the new version.
The Start menu shortcut still works. Your previous version, profile and
working music CD link stay in place. Older recordings may need the matching
content described in [Recordings after regeneration](#recordings-after-regeneration).

If Windows cannot replace the launcher or interrupts this step, close any
running copies of the game and retry from the same extracted release.
Leave the launcher and its metadata together. A changed or missing launcher
fails verification and requires recovery of the original files.

## Installed layout

```text
installation/
  tse.exe                       stable native entry point
  installation.json             bootstrap identity and optional external CD path
  current.json                  current + previous version references
  staged/<release>.json         expected immutable version-manifest hash
  versions/<release>/
    version.json                exact inventory and generation receipt
    .stage-receipt.json         interrupted-publication recovery record
    runtime/bin/tse.exe         version-specific engine and runtime dependencies
    content/                    locally generated layouts and matching sidecars
                                one HD pack per circuit and a shared frontend/ directory
    content/_tse_index.json      installer-generated S1 menu index
  profiles/default/             settings, records, ghosts; not replaced on update
  .staging/                     incomplete operations, never selected for launch
```

The current recipes install twelve original layouts. The Shadow is the
first available model. The installer reads the ordinary models from
`ready_cars` and their display names from the local front-end pack.
Each entry keeps its original model index, even when another car between
two ready cars is still being rebuilt. Older receipts without this list
retain their original one-car index. The special car still needs its award.

When the list has gaps, the installed and development indexes include an
`s1_models` array alongside each set's car IDs. It maps the selected row to
the original body and back again for recordings. Indexes without this field
keep positional lookup.

Launchers from earlier releases validate only a one-car index. For a roster
that includes another model, setup checks the installed launcher against
`installation.json` and uses the release's `bin/tse.exe` verified against
the setup inventory. Separate maintenance staging and activation use the
running maintenance executable. Run those commands from the new release.
The engine in a supplied package cannot replace the launcher.

The installation lock covers the update. A temporary
`.bootstrap-pending.json` records both SHA-256 values before setup swaps in
the verified copy, then updates `installation.json`. Both files are replaced
atomically, one at a time. A retry verifies the recorded identities against
the launcher on disk and the update build before completing the transaction.
Version selection happens afterwards. Rolling back to a one-car version
keeps the compatible launcher and the previous index layout.

Generating all layouts leaves the player's unlock level intact. A fresh profile offers
three forward circuits. The first three league awards each open another forward circuit.
The fourth opens the six reverse layouts. An older profile with all six forward circuits
keeps that access. Championship play is still pending. The
[developer checks](DEVELOPING_WITH_YOUR_COPY.md#3-index-the-content-and-run-a-race)
exercise the awards and allow temporary access to all installed layouts.

The intro and VIEW RECORDS use the forward circuits. NORMAL GAME and TIME ATTACK
keep the two directions separate for records, replays and ghosts. Layouts 1 through 6
are forward and 7 through 12 are reversed in the same circuit order.

The root bootstrap and version engines are both native executables. The version engine is invoked directly using Windows process APIs, not a command shell. Paths with spaces are quoted; profiles are outside immutable version directories. Installed-root diagnostic arguments can be forwarded to the engine, but no arguments are taken from a package as executable commands.

## Two separate inputs

### Reviewed runtime/tool package

A local directory contains `package.json`:

- `format`: `tse-package`; integer `schema`: `1`.
- `release`: a unique safe ID (maximum 64 ASCII characters, starting alphanumeric; letters, digits, dot, underscore and hyphen; no traversal or reserved device names).
- `profile_schema`: `1`; incompatible save/profile formats are rejected rather than silently migrated.
- `engine`: exactly `bin/tse.exe`.
- `files`: a nonempty allowlist, at most 512 entries. Each has a relative forward-slash `path`, lowercase SHA256, positive byte `size`, `role` and nonempty `license` metadata.
- Allowed declared roles: `runtime`, `tool`, `independent`. Original-game/derived/unknown roles and known original-game formats are rejected in this package inventory.

Every needed runtime dependency and notice must be listed. Unlisted files are not copied. The installer does not discover missing VC runtimes, fix licensing incompatibilities or authenticate a package publisher. **Hash checks, extension filters and licence labels are not proof of legal provenance or trust. Only reviewed local packages are in scope.** Do not package a development directory wholesale merely because this installer copies only its allowlist.

### Local generated-content receipt

A separate local directory contains `content.json`. The original single-track format uses the following fields.

- `format`: `tse-local-content`; integer `schema`: `1`.
- `track` and `cockpit`: inventoried paths, with the cockpit named `<track-stem>_cockpit.bin`.
- `files`: relative path/SHA256/positive-size records for all selected generated content, including matching `<track-stem>_hd.bin` and `_hd.png`.
- `originals`: nonempty relative path/SHA256/positive-size records, resolved only under the separately selected original-files directory.
- `recipe`: an object with nonempty string `id` and `version`; additional diagnostic/provenance notes may explain the generation status.
- The optional `driving_data` points to `<track-stem>_drive.json` in `files`. Staging, activation, `--install-check` and every installed launch use the engine's sidecar reader to check the `tse-s1-drive-data` format, complete records and a matching `track` (`MAP1` for `MAP1.scrm`). The reader accepts versions 3, 4 and 5. Version 4 added difficulty averages. Version 5 adds [individual driver and marker pace](LOCAL_GENERATION.md#rival-pace). The version manifest records it as `driving_data` and the generated index lists it on the track's set (`sets[].driving_data`). Earlier content without this file stays valid.
- `frontend` (optional): the original S1 front end's assets (S1-072; `tools/s1_frontend.py` through the local generation), named by their manifest `frontend/S1_frontend.json`, with every file of the pack inventoried in `files`. When present, staging, activation and `--install-check` read the pack with the engine's own reader (`src/FrontEndPack.*`: format `tse-s1-frontend` version 1, every file the manifest lists with its size, the PNG and menu-object headers, every atlas rectangle, glyph sequence, palette and menu-object count) and require every file it names to be inventoried with the same SHA256. The version manifest records it as `frontend`, the generated index lists it as `s1_frontend`, and `--install-check` prints a `frontend` summary next to the selection (printed only, not stored). Content without it stays valid. Screamer 1's intro, menus, selection screens and race screens are built on the pack (S1-072); without it the menus open the remaster's own S1 page. The developer-only diagnostic `tse.exe --s1-front-diag` draws the pack on the GPU (the manifest from the content index, or `--s1-front FILE`).

The selected original files must match before staging; those originals are not copied or modified. Header checks support SCRM 4/5, SCKP 2, SCHD 1/2 and the PNG signature. These are bounded compatibility checks, not a complete mesh/image parser or visual acceptance test.

A receipt identifies declared inputs and a generation recipe. It does **not** prove lawful purchase or that the generation ran correctly. When importing an already generated local candidate, label that fact explicitly. End-to-end original-input generation must still be established before release acceptance.

### Ordered track sets

A schema 2 receipt uses the same inventories, recipe and optional shared
front end. Its `tracks` list replaces the top-level track and sidecars.
It accepts one to twelve distinct layouts in a single directory. Each
reverse layout needs its forward partner. The active recipes list
`MAP1` through `MAP6` first and `MAP1I` through `MAP6I` next.

| Field | Forward layout | Reverse layout |
| --- | --- | --- |
| `track` | `MAPn.scrm` | `MAPnI.scrm` |
| `hd_table` | `MAPn_hd.bin` | `MAPn_hd.bin` |
| `hd_texture` | `MAPn_hd.png` | `MAPn_hd.png` |
| `cockpit` | `MAPn_cockpit.bin` | `MAPnI_cockpit.bin` |
| `driving_data` | `MAPn_drive.json` | `MAPnI_drive.json` |
| `cameras` | `MAPn_cameras.json` | `MAPnI_cameras.json` |
| `motion` | `MAPn_motion.bin` | `MAPnI_motion.bin` |
| `poses` | `MAPn_poses.bin` | `MAPnI_poses.bin` |
| `props` | `MAPn_props.bin` | `MAPnI_props.bin` |
| `hud` | `MAPn_hud.bin` | `MAPnI_hud.bin` |

Each HUD table has an inventoried PNG atlas and JSON manifest with the same stem.
Both directions use the same forward HD table and texture. The material manifest
and pane mask also use the forward name. The current generator includes the
moving models, linked paths and pose transforms on every row. Earlier forward
sets with neither `motion` nor `poses` remain supported. The optional `props`
field binds the local race layouts, models and HD tiles to that track.
The installer verifies the version, geometry, gate pairs and atlas dimensions.

Staging, activation and the current engine's `--install-check` check all
rows. The installed index follows receipt order. The installed
`version.json` retains schema 1 so existing root executables can launch
upgraded installations. It adds `content_schema` set to 2, the ordered
rows with paths under `content/` and first-track aliases for the track,
cockpit, driving data and cameras. Older root executables verify all file
hashes and understand only the first track's aliases. The current engine
checks those aliases against the first row and verifies the whole index.
The per-track HUD is selected through that index.

New roots advertise `indexed_props` in `installation.json`. An upgrade on a
root without that capability preserves the exact track rows and index expected
by its launcher. The version records `legacy_props` and inventories each prop
file. The new engine verifies the staged version, index and matching sidecar
before resolving a legacy path. The launcher and existing versions stay intact.

## Driving model of S1 races

The classic S1 driving model is the normal way Screamer 1 races are played; its per-car and per-track values come only from the content's driving data, generated locally from the user's own original files ([local generation](LOCAL_GENERATION.md)). The engine decides once per race (`src/DrivingChoice.*`) and logs the result:

| Race | Model | Log |
|---|---|---|
| Original S1 track (`MAPn`, `MAPnI`) with the content's driving data | classic S1 | `[race] driving model: classic S1 (...), track MAP1, ..., data <path>\MAP1_drive.json` |
| S1 content without driving data (older version) | arcade, unchanged | `[race] driving model: arcade (this content has no classic S1 driving data (generated before it existed): ...)` |
| `--driving arcade` (development override) | arcade | `[race] driving model: arcade (explicit --driving arcade)` |
| `--driving classic` | classic; refuses to start without `--driving-data` | |
| Other tracks, network races | arcade | the reason in the same line |

- The menus pass the index set's driving data (`--driving-data`) to quick races and time trials. A direct race with a content index and no explicit `--driving-data` uses the driving data listed for the track and logs `[race] classic driving data of the track from the content index: <path>`. The installed launcher always passes its version's `--content-index`. Development runs without a content index keep the arcade model unless `--driving-data` is given. The launcher logs either `Installation: version <id> plays S1 races with the classic driving model (data content/MAP1_drive.json)` or `Installation: version <id> has no classic S1 driving data (older content): its S1 races use the arcade model`.
- No silent fallback: driving data that is listed but fails validation stops staging, activation, the installed check and the launch; a race whose chosen classic data does not load, belongs to another track or has no automatic-gearbox record for the car does not start. Content without driving data is not a failure: it keeps the arcade model, and the line above says so. To get the classic model, regenerate the content with the current recipe and stage a new version.
- The arcade model itself is unchanged. Classic races keep their own lap records and ghosts (`|classic` record key).

## Maintenance interface

Examples use explicit local directories and a previously reviewed package/receipt. They do not execute extraction tools or download assets.

```text
tse.exe --install-stage PACKAGE --local-content LOCAL_CONTENT --originals ORIGINALS --install-root INSTALL_ROOT
tse.exe --install-generated --local-content LOCAL_CONTENT --originals ORIGINALS --install-root INSTALL_ROOT
tse.exe --install-activate RELEASE_ID --install-root INSTALL_ROOT
tse.exe --install-music-cue DISC.cue --install-root INSTALL_ROOT
tse.exe --install-status --install-root INSTALL_ROOT
tse.exe --install-check --install-root INSTALL_ROOT
tse.exe --install-rollback --install-root INSTALL_ROOT
```

`--install-generated` runs the same stage, validation and activation as the setup window.
It uses the release's `bin/tse.exe` and listed notices, with a new version ID per attempt.
It reports file counts on standard error and the new active state on standard output.

From the installed root, `tse.exe --install-check` and `tse.exe --install-rollback` infer their own root. Normal installed startup needs no maintenance arguments or scripts. `--install-check` does not start graphics or create a profile. `--install-status` reports selection metadata; use `--install-check` for actual inventory verification.

Direct race and diagnostic launches keep their existing behaviour. Pending initialization, active
metadata or a versions directory still mark an installed root. Incomplete or corrupt state fails closed.

## CD music

Setup checks the verified game folder and its `cd` subfolder. For a folder named
`SCREAMER` it also checks the sibling `cd` folder. The search stays in these folders.
It prefers a working link saved in the installation. Otherwise, when exactly one usable
image is **Found**, setup links it automatically after activation. You can use
**More options** and **Choose music CD** to pick a different file or resolve multiple matches. **Selected**
means the choice will be checked again when installation finishes.

Choose a local `.cue` sheet with a single raw `.bin` file in the same folder and audio
for every music slot. Setup checks the track positions and reads a sector of each
required song. It stores only the location and leaves the audio on your drive.
Missing or damaged media never blocks installation. Without a CD image linked
or found, Screamer's **Original** music option plays the FM songs and instrument
banks in your generated front-end pack. Select **Off** for silence.
Profiles that used the earlier folder source open with music off and keep their volume.

For an existing installation, reopen the downloaded `bin\tse.exe`, open **More options** and choose
**Set installed music CD**. Choose the CUE at its new location. **Linked** confirms
the change is saved immediately, even if you no longer have the original archives
on this computer. Cancelling leaves the previous setting intact.

From the command line, use `--install-music-cue` after staging. The
installed root executable infers its own installation directory. The command
checks the cue sheet and its audio ranges against the readable BIN, then saves
the absolute CUE path as `music_cue` in `installation.json` under the installer
lock. A failed selection leaves the previous setting intact. The image stays
where it is and the setting survives activation and rollback.

`--install-status` reports the configured path. `--install-check` also reports
`music_readable` when a path is configured. A missing image does not invalidate
the installed version. At playback the engine warns once per run and continues
without CD music. Select the new location after moving the files.

The root passes the path through the intro, menus and races. An explicit
`--music-cue FILE` takes precedence for one run and resolves relative to the
caller's working directory. Both the root executable and the active runtime
need this support for menu playback. Activating a new version on its own
leaves an older root executable in place.

## Transactions and recovery

1. Validate input manifests, relative paths, duplicate/case-aliased entries, file sizes/hashes, required sidecars, headers and original identities.
2. Reject an installation location inside any input tree, or an input tree inside the installation. Existing ancestors are resolved through filesystem handles to account for Windows short-name aliases. Reparse points are rejected.
3. Acquire an exclusive native mutation lock. Initialise only an empty root, an existing valid installation, or its validated pending-initialization state; reject unrelated files.
4. Copy allowlisted files into a unique staging directory, regenerate the bounded content index and verify the copied inventory.
5. Save the version manifest and an internal recovery receipt, then move the directory into its immutable release location. Publish the staged-manifest receipt separately. **No activation occurs during staging.**
6. Activation verifies against that saved receipt and all file identities, then atomically replaces one `current.json` document containing both current and previous references. Pointer-write failure leaves the old selection intact.
7. Rollback revalidates the previous version before changing selection. If it is damaged, rollback fails without selecting it. Saves remain in the persistent profile directory.

On a shared installation, `--install-rollback` switches S1 only. Use
`--install-status` to see the current version ID and any previous ID.
To reactivate a staged S1 version, use its ID with
[`--install-activate`](#maintenance-interface).
The [optional DLSS files](../README.md#optional-dlss-on-windows) stay with
the extracted release.

Keep the installation root intact. Removing it would also remove any
profiles and other titles stored there. To clear just the private S2
selection, follow [Detach S2](S2_LOCAL_SETUP.md#detach-s2).

### If a switch fails

If rollback or activation reports `Installed version manifest changed`, close
the game and run `tse.exe --install-check` from the installation root. This
checks the version that stayed selected. If it passes, you can still start
that version normally. The check does not validate the rejected destination.

Keep `profiles/default/` and any [optional slot folders](LOCAL_PROFILES.md)
together with their backups. Leave the version manifests, staged receipts
and `current.json` alone. To install a fresh version, use a verified package
and your own source files. If its ZIP differs from the published checksum,
discard that copy before extracting it. If the selected version also fails
verification, keep the exact error and the version IDs for support. Omit
local paths, profile contents and original files.

### Interrupted staging

When using the opt-in S2 setup, [finish S1 initialization first](S2_LOCAL_SETUP.md#sharing-a-destination-with-s1).
If a previous S2 attempt already occupies the unfinished root, keep
that workspace and retry S1 in a separate empty destination.

Retrying the same stage inputs can finish interrupted receipt publication only when the finalized version, recovery receipt, input manifests, inventory and generated index match. It cannot overwrite an already receipted release. Valid pending initialization can also resume; unexpected unrelated files are not adopted. Failed staging remnants are retained for diagnosis, never automatically launched or broadly deleted.

This protocol provides a bounded application-level transaction. It is not a security sandbox against another process with write access to the installation and is not a promise of recovery from every hardware/filesystem failure. Authenticity/signing and bootstrap servicing remain follow-up release work.

## Original-input generation

The [local-generation worker](LOCAL_GENERATION.md) checks and extracts the S1 archives
and builds both directions of all six circuits. **[Real-ESRGAN is the default](REALESRGAN.md)**,
with pinned backend and model resources. CPU bicubic requires explicit selection.
Run setup again with the original files to add the new skies to an older
installation. Each circuit shares its locally generated sky across both directions.
The [recipe history](LOCAL_GENERATION.md#earlier-revisions) covers older content.

Fresh export/repair precedes HD generation in a clean directory, avoiding the repair-v1/HD-v2 sidecar ordering problem. Default model/tool files must be available and verified; unavailable resources stop generation rather than reduce quality. The earlier CPU proof remains historical evidence and does not define the current default. Neither generated candidate is automatically activated or visually approved.

Additional editions and visual acceptance of generated assets remain open.
Legacy low-level archive APIs and frozen-game wrappers are outside the S1 extraction boundary.
See the [distribution policy](DISTRIBUTION_POLICY.md).

## Tests

`tools/test_installation.py` invokes the real native maintenance interface with synthetic manifests/files and isolated temporary installations. Set `TSE_INSTALL_TEST_EXE` to the freshly built candidate when running the developer tests. Without that explicit candidate, native tests are skipped rather than accidentally using the working executable.

The 2026-12-02 candidate passes 42 native/launcher tests with zero failures/errors/skips, plus isolated native menu/race/update/rollback checks using existing local content. The owner's original files and working bundle are unchanged. Exact scope, initial failures/fixes and evidence are in the [execution plan](plans/20261202_012818_local_install_updates.md).

`DrivingDataInstallationTests` (synthetic driving data with invented values) covers the version manifest and index entries, the menu launch carrying `--driving-data`, the bootstrap's log line, older content without it (no argument, the bootstrap's arcade line), update/rollback between the two, and rejection of another track, an older version, another format, missing cars, a wrong sidecar name, an uninventoried file and a changed installed file. The engine's decision rule and the index lookup (`ContentIndex::DrivingDataFor`) are unit-tested natively in `tools/test_classic_driving.cpp`.

`FrontEndInstallationTests` stages a front-end pack generated by the real tool in explicit CPU mode from an invented synthetic extraction: the version manifest, index and `--install-check` entries, content without it, update and rollback between the two, and rejection of an uninventoried manifest or pack file, another manifest name or place, an unsupported pack version, menu objects that lost faces and a changed installed file. The reader itself (`src/FrontEndPack.*`) and the index's `s1_frontend` entry are unit-tested natively in `tools/test_frontend_pack.cpp` on a synthetic pack (`tools/test_frontend_pack.bat`).

Coverage includes native installed-root menu dispatch, staging without activation, invalid copied-content identities, original-file mismatches, path escape/device/case/reparse handling, input/output overlap, immutable IDs, corrupted receipts/version data, concurrent mutation lock, activation-pointer failure, update/rollback and profile preservation. Recovery cases include interrupted initialization/publication and repairing an invalid same-ID active reference. Tests are CPU-only; Python is a test runner, not part of installed native startup.
