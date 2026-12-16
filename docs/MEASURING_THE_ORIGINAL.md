# Measure Screamer (1995) with your own copy

Pick one [open measurement question](https://github.com/danmigdev/the-screamer-experience/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22needs%20measurement%22).
Define the two events you want to compare before recording. For a moving
object, for instance, choose two landmarks and time the passage of the same
edge past each one. Keep the camera fixed or describe its motion.

**Observe the running game through pictures, sound and timing only.** No
memory inspection, debuggers, disassembly or decompiled code. Keep analysis
tools, dumps and captures out of the repository. Write down what another
person could see or hear and how to repeat it.

## Start a fresh session

Use the [classic DOSBox 0.74-3 manual](https://www.dosbox.com/DOSBoxManual.html)
for the commands and keys below. Other builds can have different defaults.
From the repository root in PowerShell, adjust the first three lines for
your DOSBox executable, the directory containing `STARTH.EXE` and your own
CUE sheet. Keep the BIN beside the CUE. Use a short path with ASCII characters
for this example.

```powershell
$dosbox = 'dosbox.exe'
$game = 'game\Screamer\SCREAMER'
$cue = (Resolve-Path -LiteralPath 'game\Screamer\cd\Screamer.cue' -ErrorAction Stop).Path
$session = "work\measure-" + (Get-Date -Format yyyyMMdd-HHmmss)
$run = (New-Item -ItemType Directory -Path $session -ErrorAction Stop).FullName
$drive = (New-Item -ItemType Directory -Path "$run\drive" -ErrorAction Stop).FullName
$captures = (New-Item -ItemType Directory -Path "$run\capture" -ErrorAction Stop).FullName
robocopy.exe $game "$drive\SCREAMER" /E /XJ /XF CHOICE.DAT /XD REPLAYS
if ($LASTEXITCODE -ge 8) { throw 'Copy failed' }
New-Item -ItemType Directory -Path "$drive\SCREAMER\REPLAYS" -ErrorAction Stop
@"
[dosbox]
captures=$captures
[render]
frameskip=0
[cpu]
cycles=max
[autoexec]
mount c "$drive"
imgmount d "$cue" -t cdrom
c:
cd \SCREAMER
STARTH.EXE
"@ | Set-Content -LiteralPath "$run\measure.conf" -Encoding ASCII -ErrorAction Stop
& $dosbox -conf "$run\measure.conf"
```

Only the scratch copy is writable by the game. Omitting `CHOICE.DAT` and
starting with an empty `REPLAYS` directory keeps previous progress, records
and ghosts out of the run. `STARTH.EXE` selects the high-resolution version.
The reference copy produced a 640 × 480 PNG in the first attract race.
Check your capture dimensions directly. To start fresh again, repeat the block
with a new run directory. To retain progress, repeat only the last line.

## Reach a locked event

Play through the championship, or use the original's own unlock words
on the scratch copy. With the [contributor environment](../CONTRIBUTING.md#python-environment),
extract just the relevant archive into a new private folder.

```powershell
work/venv/Scripts/python.exe tools/scrdat.py extract "$game\DATA\GEN.DAT" "$run\GEN"
```

Open `GEN\MENU.DTR` under the run directory in a local text editor. In
the `CHEATS` section skip comments and blank lines. On the reference edition
the second entry is for forward tracks and the seventh for reversed tracks.
On a menu page type the five uppercase letters of the entry, omitting the
lowercase prefix. Listen for confirmation and check the track row. Record
whether you used a shortcut. Keep the words private, including in issues,
pull requests, documents, logs, tests and captures. Avoid recording the
editor or printing the table to a terminal.

## Capture and measure

With DOSBox focused, use its built-in capture keys. Check the run's
`capture` folder after a short trial. A [video mode change](https://www.dosbox.com/wiki/Recording_Video)
can split a recording into separate files.

| Key | Result |
|---|---|
| Ctrl+F5 | Save one PNG of the game. |
| Ctrl+Alt+F5 | Start an AVI. Press again to finish. |
| Ctrl+F6 | Start a WAV of the DOSBox mixer output. Press again to finish. |

1. Start before the first event and stop after the second. Keep mode, camera,
   detail, sound settings and CPU cycles consistent. Avoid turbo and pauses.
2. Step through the original AVI in a frame viewer. Label the first frame
   showing each event, counting from zero. At a constant rate, elapsed
   seconds are `(end frame - start frame) / frames per second`. For example,
   frames 30 and 45 at 60 fps are 0.25 s apart. Use the file's actual rate.
   If frames are missing or unevenly spaced, subtract presentation timestamps.
3. Measure a consistent point in the native PNG or video frame, with
   `(0, 0)` at top left, x right and y down. Report the frame size and pixel
   units. Window scaling and aspect correction can distort measurements.
4. For sound, find the two onsets in the same WAV waveform. Divide the
   difference in sample frames by the WAV sample rate in Hz. The separate
   video and audio hotkeys start at different times.
5. Repeat at least three times from the same state. Give the individual
   readings, median and min–max range. Note uncertain edges, capture gaps
   and anything you could not observe. Separate inference from observation.

## Report the result

Keep game files, extracted members, raw captures and working notes private
under the ignored `work/` directory. In an issue or pull request, share
only relevant single frames or short clips side by side with our engine
at the same moment and camera. Omit identifying details and private paths.
Use this outline for an issue comment or a [plan](plans/) and link to
comparison evidence instead of committing it.

```text
Question and issue number
Setup (edition, DOSBox version, cycles, capture size and rate, profile, options)
Steps (mode, layout, camera, inputs, start and stop events)
Observed behaviour and units (frames, seconds, pixels or samples)
Repeated readings, median and range
Confidence and sources of uncertainty
What was not seen, assumptions and remaining questions
Comparison with our build, frame numbers and links to paired evidence
```
