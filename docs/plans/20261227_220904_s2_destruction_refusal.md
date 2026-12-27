# #390 | Exercise unsupported Destruction requests offline

## Evidence and scope

The [decision table](../S2_MULTIPLAYER_SCOPE.md) keeps admission open
pending #389 and #372. At `501d051`, an explicit S2 profile command
accepts local profile options only. Standalone arena and circuit
arguments have separate validation in `main.cpp`. A malformed event
must stop there before loading a scene. Neither check decides whether
a future S2 event is eligible.

## Verification

Use the real executable with invented files in an isolated folder.
Start with a valid optional profile, then combine a preference edit
with every existing arena, bracket and circuit option. Check refusal,
read the same preferences again and compare file bytes. Exercise the
standalone parser with incompatible event and rule combinations.
Run the S1 menu controls without launching a contest. Leave mode
policy, networking, data and the runtime unchanged.

## Result

- The [offline suite](../../tools/test_s2_mode_boundaries.py) checks
  ten event forms. Each of the three arenas was tested with and
  without playoffs. Both combat circuits used each of the two rules.
- Combining any form with a valid S2 preference edit returned the
  profile option error. All ten refusals left the slot bytes intact.
  Reopening in a fresh process returned the original preferences.
- Each form also stopped with the expected command-line message
  for an incompatible rule or bracket and again for zero opponents.
  These twenty refusals used a placeholder S1 pack. Failure at the
  option check was required. A subsequent loader error would fail
  the test. The settings and record sentinels remained byte-identical.
- All eight mode tests passed on Windows in both the release and
  opt-in setup configurations. The two repository path tests passed
  as well. The binaries used the merged standalone and profile code
  at `501d051` with unrelated local selector or replay changes.
  The existing S1 controls covered the standalone menu requests on
  S1-only and mixed indexes.

No scene, peer or playoff was started. This covers malformed
requests and profile isolation. It establishes no general refusal
for an otherwise valid raw S2 track command. Admission, event play,
scoring and progression remain pending #389, #372 and owner review.

## Combined verification

Reapply the two offline tests to the first integrated series at
`fb3ee44`, which includes [#389's ownership checks](20261227_215600_s2_standalone_ownership.md).
Check that the two test sets coexist, then run them with both
integrated binaries and the installation tests using invented data.

Both Windows builds passed all 17 checks without skips. These covered
ten mode tests including the #389 ownership cases, five installation
and menu controls, and two repository path checks. The integrated
source, menu scripts and installer tests matched `fb3ee44`. The two
new tests and their event generator remain the only code additions
for this issue. No eligibility or gameplay behaviour changed.
