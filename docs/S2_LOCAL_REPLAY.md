# Local S2 replay diagnostics

The engine in an S2 setup build can persist the poses of a completed local autopilot or scripted race. This developer tool uses a TSE-specific recording. Keep it with your own local content. It has no connection to the original replay directory, selector, career or record tables.

## Capture and review

Use the engine executable directly. Choose a verified S2 track pack, a model present in that pack and an unused output name in an existing private directory. The numbers below are illustrative test parameters. Choose a simulation budget long enough to finish.

```powershell
.\tse.exe --track PACK.scrm --autopilot --player-car 0 --player-slot 0 --opponents 3 --laps 1 --sim-only 210 --s2-replay-out run.s2rp
.\tse.exe --track PACK.scrm --s2-replay run.s2rp --verify-s2-replay
.\tse.exe --track PACK.scrm --s2-replay run.s2rp --camera chase
```

- For an alternate input trial, replace `--autopilot` with `--input-script FILE` on capture. Use the same grid and a fresh output name. Keep the script and its digest with the local run report, since the recording stores the resulting poses only. A successful retry leaves the original failure in the report. Playback accepts neither driver option.
- Capture stops at the finish. An incomplete race fails without publishing a replay. The writer checks the stored poses and events after reopening the file. A fresh optional `--trace NEW.csv` records the ordinary per-car diagnostic trace.
- Verification plays every frame through the scene without opening a window. It reports the first and final clocks, frame count and number of checked car poses. `--sim-only` on playback also selects this complete check.
- Without a headless flag the engine shows the recorded poses using the current engine camera. Choose `chase`, `interior`, `static` or `orbit`. The followed car is the recorded player. Playback ends on the last frame. Launch the same command again to return to the start.
- For a reproducible rendered sample append `--frames N --screenshot NEW.png` to a playback command. Frame 1 is the first recorded frame. Choose the reported total frame count for the last. A new output name is required.

The commands accept only local diagnostic options. Music is off. No multiplayer, profile selection, record writing, content substitutions or original recordings are supported. Reopening derives the grid, model, player slot and lap count from the recording. Supplying these options explicitly requests an exact match.

## Storage and refusal

Version 1 keeps the exact track and car pack SHA-256, player identity within that pack, race metadata, a fixed 60 Hz timeline, poses and contact and prop events. A checksum covers the header and data. A separately generated texture tier can change appearance. The checksum detects damage and does not authenticate a source.

The engineering limits are 1,800 seconds including the countdown, ten cars, 256 MiB per file and one million events of each kind. An unsupported version, unavailable or changed pack, wrong selection, damaged stream or recording that ends before the finish produces an error and a nonzero exit. Keep the existing file. Select its matching pack and compatible build, or capture a new run under another name.

Even a recording with a valid checksum can contain an unusable chassis
pose or a contact with an inconsistent target. The reader rejects these
before playback. A [refused request](plans/20261227_220540_s2_replay_integrity.md)
releases the pack so the same process can retry with a corrected selection.

For the historical observations and outstanding differences see [the S2 inventory](S2_ORIGINAL_FLOW_INVENTORY.md#single-race-finish-and-replay) and [the verification report](plans/20261226_185149_s2_replay_diagnostics.md).
