# Check both current Shadow body revisions (#255)

## Goal and observation

The #125 clearance checker in the integrated tree accepts the current
repair revision alone. The local generator subsequently appends the two
exterior mirrors and increments the revision. The same checker rejects
the finished car before measuring it. Preserve all earlier design work
and expose the same rig and recorded-pose measurements at both stages.

The two checker files are absent on the older #255 branch. Their versions
in the integration tree match the merged #125 files on main exactly.
Neither filename occurs in the generation sources, payload selector or
recipe locks. Use those merged files as the baseline for this isolated
delta. No changes to the engine, asset generation, recipes or their pins.

## Design and verification

Accept only the current repair or its fitted-mirror revision with the
matching extraction, a single body and its independent, non-drawn contact
range. Check which surfaces actually occur on the car, including window
glass, mirror accessories and both reflectors. Keep all visible triangles
in the test, excluding the contact proxy. Reject malformed or stale inputs.

Use synthetic shapes to check both revisions, unrelated owners and invalid
metadata. Exercise the checker directly on a private pre-mirror body and
the generated final body, including both recorded interference witnesses.
Keep local evidence under `work/255_shadow/20261218_163945/`. No game
launch or GPU work.

## Result

The loader checks the current repair or mirror revision and identifies
the car from the wheel pivots in the matching extraction. Validate the
contact part in table order, allowing its independent index range to
precede the relocated visible body. Reject missing or mislabelled
windows, housings and left or right reflector surfaces. Include the
visible body, glass and mirrors in clearance measurements and keep
contact-only geometry outside them.

- All 15 focused tests passed. The private integration copy passed all
  134 tests covering clearance, repair, bonnet, glazing, mirrors, optics
  and interior geometry. Its generation payload was byte-identical across
  all 65 entries before and after the patch.
- The repaired and fitted scenes both passed the 180-pose level rig.
  Their measurements agreed exactly and reproduced the earlier repair
  report. The minimum wheel clearance was 25.07 mm rounded down.
- The eight corner measurements at race frames 6492 and 6493 on the
  repeated Shadow also matched exactly. The closest approach was the
  rear right at 21.83 mm. This comparison used the archived #125 poses.
- The checker loaded the first four completed forward layouts in the
  private CPU v71 generation and rejected the obsolete v47 repair.

The two-file integration delta is `checker.patch` in the evidence folder.
The existing #255 design and pinned tools are unchanged.
