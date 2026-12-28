# Capture alternate input evidence for #399

## Goal and observation

The private four-position sweep includes four failed automatic starts.
The unchanged engine finished those starts with ordinary steering
scripts under the same difficulty, opponents and slot, in both lighting
variants and on all three installed tiers. The local replay tool refuses
that input and therefore cannot verify their replay completeness. Keep
each failed automatic start in the report. The alternative run should
be independently reproducible.

## Design

Use the existing TSE setup diagnostic for a new recording only. Allow
one source of offline input, either the automatic driver or a loaded
player script. Require the existing simulation budget, fresh output
paths, matching player and pack, full race finish, complete pose checks
and saved data verification. Reject mixed drivers and never load a
script on playback. Preserve the existing automatic verification path,
normal scripts, release executable, silent operation, profile isolation
and the version 1 recording format. No change to controls or physics.

## Verification

Reproduce the rejection and test command preparation, refusal and
resource release with invented fixtures. Compare the normalized traces
through the finish with the earlier ordinary scripted trials. Reopen
recordings with an unchanged build and check every pose, clocks,
identity, file preservation and incomplete starts. Check native tests,
both configurations and release traces. Keep all local inputs, content
and recordings private. This work cannot establish original replay
controls, visual fidelity or full matrix acceptance.

## Initial experiment

The previous setup executable rejected the ordinary script at command
preparation. The positive native fixture failed on that revision. The
first candidate passed and matched the released trace twice on each
build. Twelve alternate captures across the three tiers matched the
prior position traces through the finish. The unchanged development
build independently reopened the recordings and checked 825,696 poses.

Review also found that another process could create the optional trace
between the initial freshness check and the race opening its output.
In an isolated test a new placeholder was overwritten during that
interval. Use exclusive creation for the isolated replay trace. Keep
ordinary command-line trace semantics. Test concurrent writers and
repeat the matrix on the combined review.

## Combined review

Both Windows builds again matched the released trace twice. During
the gap after opening the pack and before opening the trace, a second
writer placed a known file at the requested trace path. Both the
scripted and automatic captures refused the write, retained the bytes
and published no replay. The mixed-driver, absent-driver, missing
script and eight-second unfinished trials also published no replay.
The unfinished trial collected 481 frames and checked zero poses.

For each of the four original failures, use the matching regular
steering script, model and slot with three opponents, three laps,
the default difficulty and a 315-second simulation budget. Repeat on
CPU, offline HD and GPU-derived HD installations. Compare every trace
field through the finish except host time with the earlier ordinary
run. Reopen using the unchanged setup build with the same pack and
explicit grid, model and lap count. Verify the full timeline, first
and last clocks and all poses.

All 12 captures matched the earlier trace prefixes. The two starting
positions yielded 17,166 and 17,238 frames. In each case the player
finished first with zero resets. The four distinct recordings matched
byte for byte across tiers and against the earlier trial. The scripts
gave two distinct normalized trajectories. Each verification pass
covered 206,424 frames and 825,696 car poses. The 32 input and build
digests and 58 disposable profile and record sentinels were unchanged.
These alternate inputs do not repair the original automatic failures
or establish checkpoint accuracy, original driving or complete
eligibility. Only the local setup diagnostic accepts script capture.
