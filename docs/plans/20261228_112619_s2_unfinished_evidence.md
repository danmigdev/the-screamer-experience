# #399 Identify unfinished races in installed race checks

## Goal and observation

The private second-grid check produced six failed attempts. Each saved log
has an unfinished player summary followed by a replay refusal with zero
verified poses. The installed race runner currently reports only the exit
code. In `src/Race.cpp`, the headless driver writes that refusal before
calling the replay verifier if the race has not finished. A zero pose
count alone cannot identify the cause.

## Design

Keep the failed result as a single `error` string. Recognize this case only
when the exit code, player, laps and replay evidence agree and there is no
conflicting error. Preserve the existing exit message otherwise. Leave the
engine, successful validation, private captures, retry policy and report
reader unchanged.

## Verification plan

- Use invented subprocess output and traces for a stopped race and a partial
  finish, missing or conflicting evidence, and unrelated engine failures.
- Exercise the existing runner and reconciliation tests, including older
  error records and failed retries.
- Check the six archived failures read-only. Reuse only aggregate counts.
  Run no game or content generation process.

## Results

- The new mocked subprocess test reproduced the generic exit code before the
  change. After it, the 23 installed race and report tests and two path
  checks passed under Python 3.12. The tests cover the original error-only
  result, unchanged log and trace bytes, both grid slots, partial laps,
  conflicts, a completed race with failed playback, retries and old reports.
- All six archived logs identify an unfinished driver before replay
  verification. Their hashes remained unchanged. Of 16 additional logged
  controls, four were unfinished four-car runs. The other 12 did not trigger
  the diagnostic when checked against the same exit code.
- The two previous paired reports each reconciled all 480 starts. The
  existing harness hash still prevents resuming an old run under changed
  code. A new run needs a fresh report directory.
- This diagnostic adds no evidence of the cause of the stall or the quality
  of playback. No races were started or reports rewritten.

## Separate installed check

After the read-only review, three fresh starts used the changed runner
with the preceding development build in a separate private directory.
The second CPU grid slot and fourth offline HD slot each produced the
unfinished diagnostic at zero of three laps. Both failure logs and traces
were saved. Each trace matched its own earlier control over 37,801 frames.
The third-slot CPU control finished second and verified 81,600 replay
poses over 20,400 frames. All three results and both pairs of raw files
passed an independent readback. The two installed selections were
unchanged. This is a targeted check. Neither full report was resumed.
