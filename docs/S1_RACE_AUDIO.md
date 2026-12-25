# Race audio

Open **OPTIONS → SPEECH** in Screamer to switch the commentator on or off. The choice is saved in the Screamer profile. Turning off music leaves speech and race effects available. The attract sequence has no commentary.

Open **SETTINGS → AUDIO → CAR AUDIO** in the shared settings to choose **ORIGINAL** or **ENHANCED**. Original is the default. The separate setting applies to Screamer races and Destruction. For a direct run, use `--enhanced-audio` to enable the layers or `--no-speech` to suppress the commentator.

## Stereo controls

In a single-player race launched from the menu, press **P** to pause and open the stereo. Left and Right select a button. Enter activates it. Use Mode to switch between CD, effects including commentary, and FM. Up and Down change the selected level. Holding Enter on a volume button repeats the adjustment. Eject, track changes and Mode act once per press. **Pause/Break** opens shared Settings over the panel and returns to it. Play, Esc or **P** closes the stereo and saves the levels.

## What changes

In a race, the commentator follows the lights, lap and checkpoint clocks, track markers, position changes, challenges, driving events and result. The countdown and its calls use the same light step, including at uneven frame rates. The queue plays one recording at a time. The results keep their measured minimum hold of 5.02 seconds and wait for any remaining speech. The immediate replay can reuse the race's event timings in memory. Saved replays keep their existing file format and can reproduce the countdown only.

Enhanced car audio uses the tachometer, power demand and road speed to change the balance of engine, intake, exhaust, transmission and road noise. A stable pitch variation follows each model through grid swaps. The cabin softens exterior sounds. In a live trackside view the enhanced player engine follows distance, stereo position and relative speed, just like passing rivals. A damaged Destruction engine runs unevenly and cuts out when the existing mechanical model disables it. The audio code reads the driving state and never changes it.

## Sources and rights

Both modes read recordings from your own copy through the locally generated front-end pack. The base engine, rival, tunnel, tyre and speech samples come from `SOUND.DAT`. The table settings come from `GEN.DAT`. The enhanced mix filters, resamples, overlaps and combines those recordings at run time. It uses no external sample library, cloned voice or additional soundtrack.

Keep local game files, generated packs and recordings private. The project licence covers the code. Ownership of the original sounds remains with their respective rights holders. See the [distribution policy](DISTRIBUTION_POLICY.md).

A pack with race effects and the original voice samples can play commentary without the extra speech tables. Newly generated tracks include bend flags. Older driving sidecars continue to work and omit the bend calls. If the race sound bank is unavailable, the earlier pack's supported effects still work.

## Checking a change

Run `tools/test_s1_sound.bat` for the event log, mixer and limiter tests with invented samples. The `tests/menu/s1_audio.txt` script checks that both car audio choices survive a settings round trip.

For private listening, capture the same drive twice with `--frames 900 --audio-capture <file>.wav --music off --no-speech`, enabling the enhanced mix on the second run. Keep the seed, car, track, inputs and camera fixed. Match the integrated loudness before judging tone. For speech, remove `--no-speech` and add `--record <file>.mp4`. The engine writes the audio and video separately.

The [measurement log](plans/20261224_185957_race_audio.md) records the observed timings, approximate triggers and limits of the comparison.
