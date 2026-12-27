# #351 explicit profiles in the application

## Goal and observation

The initial storage component only runs in native tests. The shipped front end resolves its default settings file before loading a content index and derives other player files from that settings location. Optional slots must never trigger that default lookup or use an unverified game, profile, entry or legacy path. Historical S1 defaults and ordinary race arguments stay unchanged.

## Design and verification

Trace settings, progress, records and recording writes. Coordinate the real entry point with the application owner. Require explicit root and slot selection and validated content for any optional session. Fail closed on ambiguous arguments or unavailable ownership. Present actionable failure and recovery notices without implicit migration. Leave S2 dispatch, eligibility rules and gameplay gated.

Test only with invented private fixtures, including settings round trips, content filtering, truncated documents, declined recovery, newer documents and unrelated file preservation. Compare standard paths with no opt-in. Keep real profiles and original files untouched. Record implemented boundaries and remaining limitations below.

## Implementation

The explicit commands in [LOCAL_PROFILES.md](../LOCAL_PROFILES.md) run in the engine after its installation entry point. The application takes a separate path only when a `--profile-*` argument is present. The command accepts a fixed list of options and rejects attempts to add default settings, record, script or track overrides. It requires the caller to choose the game, slot, indexed track and indexed car. The ordinary front end, selector and original rules are unchanged.

`ProfileSession` resolves the selected game, track, car and actual roster position through `ContentIndex::Load`. A build with #350 checks marked S2 installations there. The standalone release base refuses such indices. Loose developer indices establish membership only. The profile interface rejects unknown or ambiguous IDs, missing files, unlisted combinations and the S1 special model. It passes the verified file and model number to the existing direct player parser. A per-race flag skips the legacy record and ghost block without discarding the track identity used for driving.

The adapter applies the real control mapping and display settings for this game and slot, and keeps the selected camera by track and car. Only an explicit set or confirmed restore can change a slot. The writer now checks the local directory chain and serializes cooperating writes in the Windows session. Newer and foreign saves remain blocked. A recoverable backup permits read-only inspection so settings and camera can be validated before recovery.

## Results

- Windows x64, MSVC C++17, release base `c8bc9ae`. Both profile test executables and the complete 23-executable `tools/test_engine_units.bat` suite passed. The focused command test passed again after adding an invalid camera in the backup and checking the restored camera in the result. The application and race translation units also compiled with the release headers.
- Combined application candidate SHA-256 `1b1813ee29bf85dcb2e2119fa46228a04e0341af22e353a4c01f5e133e093d91` passed eleven invocations in an isolated temporary environment. An invented index exercised fresh inspection, rejected settings overrides, saved and reloaded actual controls and camera, and checked a second write, truncation refusal, explicit restore, newer-version refusal and rejection of an invalid installation marker.
- The final two invocations used an existing verified local CPU installation read-only. A new temporary slot saved choices for an indexed car in the second roster and the same slot launched `--player --autopilot --sim-only 3`. The process reported 181 frames and exit zero. The active selection, receipt, index, selected pack and six isolated legacy sentinel files retained their hashes. No ghost folder appeared. The session left every slot byte-identical. Private logs are in ignored `work/profile-integration/check-e86ioddn`.

Physical controls, rendering, original eligibility, record awards, unlocks, progression and selector integration were outside this check. There is no inferred or automatic conversion of S1 data. The combined build owns regression comparisons of ordinary command-line traces.

## Follow-up on installed launch time

A combined run with two installations took about 3.5 seconds per CPU settings write but about 8 seconds to launch five simulation seconds with the same CPU slot. The HD launch took around 11 seconds. The session selector loads the verified installation before accepting the saved model. Race startup loads the same installation again solely to resolve the track's optional classic driving data. Each load verifies every file. Avoid that work twice in one launch by carrying the first lookup through the explicit session. Preserve the exact lookup rule, including an empty result, and all checks on each new invocation. Leave the normal race path alone. Test synthetic S1 data and S2 absence, rerun the installation and corruption controls, compare real process times and check trace stability.

### Applied and checked

The optional session now carries the driving-data result from the verified index. An empty path remains a valid result. A normal race still resolves its driving path as before. Paired native tests checked the indexed S1 path and a subsequent S2 session without driving data. All 23 engine unit programs and the 11 process checks passed. The two builds retained the same open-course physics trace and the same 436 menu checks each.

One isolated slot saved 24 entry preferences across the two rosters and 12 lighting layouts. The updated program reloaded these choices on CPU and HD, reporting the expected camera, keyboard and display preferences on all 48 launches. Five simulated seconds per start left the settings directory, slot hashes and active installation selections unchanged. The ordinary build refused the installed index. None of these checks operated on a user's existing slot.

Alternating the two programs on the same saved entry gave mean elapsed times of 8.412 and 4.909 seconds on the CPU installation and 12.889 and 7.915 seconds on HD, before and after the change respectively. Mean process CPU times went from 8.273 to 4.765 and 12.281 to 7.219 seconds. This is a local sample of two process starts per build and tier including load and five simulated seconds. Background tasks were running. It establishes a reduction in duplicate work, without predicting first-frame time or gameplay frame pacing.
