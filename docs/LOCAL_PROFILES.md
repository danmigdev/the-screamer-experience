# Optional profiles for local player sessions

These commands use the engine's `tse.exe` directly. They leave the default S1 profile in place. No selector or new career mode is enabled. A track and car listed together in the content index can be used for a local session. This does not establish access under the original game's rules.

Use an existing, absolute local folder for your optional slots. Pick the game, track and car IDs from the same content index. In the PowerShell example, replace the example paths and identifiers with your own. The `slots` directory must already exist.

```powershell
$entry = @('--profile-root', (Resolve-Path .\slots).Path, '--profile-slot', '7',
           '--content-index', (Resolve-Path .\content-index.json).Path,
           '--profile-game', 's2', '--profile-track', 'TRACK_ID', '--profile-car', 'CAR_ID')
.\tse.exe @entry --profile-show
.\tse.exe @entry --profile-set --profile-key accelerate=Q --profile-vsync off --profile-camera interior
.\tse.exe @entry --player
```

Change `--profile-game` to `s1` or `s2` and choose matching IDs. Change the unsigned decimal slot to switch players. Read the last JSON line of `--profile-show` to inspect the effective settings. A fresh slot remains unwritten until `--profile-set` succeeds.

- Use `--profile-key ACTION=KEY` for one uppercase letter or digit and `--profile-pad ACTION=BUTTON` for a pad binding. Quote the assignment if the button contains spaces. Use `default` for the action's original binding. Available actions are `accelerate`, `brake`, `left`, `right`, `gear-up` and `gear-down`. The usual control conflicts, reserved keys and swaps apply.
- Use `--profile-vsync on|off` or `--profile-fullscreen on|off` for display choices. Controls and display choices belong to one game and slot.
- Use `--profile-camera chase|static|orbit|interior` for the chosen track and car. Removing content leaves its saved choice in place.
- Use `--autopilot --sim-only 3` in place of `--player` for a short headless check. Headless checks do not test physical controller input or visible output.
- Use `--player --paused --music off` to wait at the grid with music disabled. Press P to start the countdown. The manual start is separate from automatic runs and profile edits.

Profile sessions leave the usual settings, records, career, replay and ghost paths alone. Pass no separate file overrides or unrelated launch switches. An installed S2 index needs an engine built with the installation verifier. Use the engine binary and its matching index. A launcher that injects default profile arguments is incompatible with this command.

## What belongs to a slot

The file `slot-<game>-<number>.json` carries a matching game and slot
number in version 1 of `tse-player-slot`. The engine checks both before
writing. A mismatched or newer slot stays in place. There is no automatic
conversion from the [default S1 files](INSTALLATION.md#profile-locations-and-migration)
or an original save. Keep those files when changing versions.

Controls and display choices apply to one game and slot. The camera
belongs to the indexed track and car under `local|<track>|<car>`. A local
session cannot award progress. An absent track or car leaves the choice
on disk. Use its original ID again after restoring the content.

For game integrations, `ProfileStore` accepts a list of eligible entries
at open time. Entries outside that list remain on disk but cannot be
read or changed through the entry API. Supply separate stable IDs for
each event, layout, lap count, record type or other distinction required
by the rules. A game entry may hold a boolean unlock, a difficulty ID
and an unsigned 32-bit record value. Its owner defines the unit and
eligibility. There is no CLI for granting awards or changing records.

## Recovery

A successful update keeps the prior valid slot as `.previous`. If the command reports a missing or damaged slot with a recoverable backup, review the message. Run `.\tse.exe @entry --profile-recover` to confirm restoration. A damaged primary is retained as a separate `.bak` file. No other command repairs a save. If the file or backup is incompatible, keep it and use a compatible build. A single save with no prior backup cannot be reconstructed. After a write failure, check folder access and free space, then reload with `--profile-show`.

The engine validates saved entries before applying an override. A new
camera choice cannot replace an incompatible saved one. If another
program blocks the final replacement, the writer attempts to restore
the previous backup. If that rollback also fails, it reports both
failures. Keep the files together and close any program holding them
open before inspecting the slot again.
