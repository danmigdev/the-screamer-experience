# Keep the body on its springs after a sideways impact

## Measured behaviour and scope

Repeat the [track audit](20261217_003709_track_audit.md) for #174 and
#175 on the final regenerated content. In the 47 second NORMAL check
the third course passes. On the fifth, the changed roadside objects
alter the opponent's path after the original incident. The body of car
six rises 280 mm over the chassis at race time 26.55 s, with three
samples over the 250 mm tolerance. The physics trace shows all four
tyres still touching the ground and unused spring compression. The
chassis drops faster than the sprung body can follow.

## Design and verification

The existing limit on a sliding opponent's verge lift constrains the
target plane and bump stops. Apply that physical stroke to the inertial
response too, using only the compression available at all four corners.
Keep the contacts, steering, wheel support and diagnostic threshold
unchanged. This concerns the visual pose of legacy opponents only.

Test a synthetic falling chassis, a loaded stop and ordinary movement.
Repeat the incident and the full race with the same regenerated files,
compare driving and wheel traces, and run the shared regression. Keep the
separate body check on the second course visible in the results. Update
the combined review before sign-off. No installation changes or release.

## Reverse direction

The forward 47 second check now peaks at 200 mm. All 2,821 gameplay rows
match. Only the body translation and spring travel of the affected car
changed, over 16 frames. The third course also passed with an identical
physics trace.

The three-lap run on the fifth course in reverse exposed another case
after regeneration. A rebuilt opponent crossed a steep bank after a
contact. At 28.22 s the body offset reached 421.5 mm. Only one tyre
remained grounded. This model shares the player car's physical arches,
and its sprung pose contributes to its contact bounds. Evaluate using
the supported tilt to relieve the single loaded stop before lifting the
car. Recheck the trajectory and tyre clearance, preserve the player
model and avoid any change to the body diagnostic.

## Result

- Fitting the bank directly in the physical suspension changed one
  opponent's path by up to 23 mm. Keep the integrated pose for collision
  bounds and steering. Fit the drawn opponent and its wheels to the
  supported slope for display and replay. The recorded race still stores
  a single pose. No replay format changes.
- On the reverse course the first fit lowered a hanging wheel through a
  high ledge. When a wheel would hang at full extension after the fit,
  repeat the support query from the axle and allow compression to its
  bump stop. Across the 181 frames from 27 to 30 seconds the worst
  rear-left mesh overlap fell from 347 to 211 mm. A front wheel still
  crosses the ledge beyond the wall. The front peak is unchanged. The
  [separate tyre issue](https://github.com/danmigdev/the-screamer-experience/issues/185)
  records the location and reproduction.
- The final build passed all 24 three-lap races on the twelve layouts,
  solo and with nine opponents. All 351,041 replay frames matched their
  recordings. Positions excluding wall time and complete race logs
  matched the same regenerated content before the suspension change.
  The existing 250 mm body check passed throughout. Peaks on the fifth
  course were 200 mm forward and 221.5 mm in reverse. The extra
  [track two check](https://github.com/danmigdev/the-screamer-experience/issues/38#issuecomment-7801928628)
  now passes at 200 mm. The separate PRO report remains open.
- All eleven legacy comparisons passed and 21,600 solo headless frames
  matched in both cockpit and physics traces on the same scenery. All
  twelve native scripts, both sample packs and all 659 Python tests in
  42 modules passed without skips. The offline installer test needs the
  four local inputs together in one folder. Both fresh installations
  passed validation and 486 menu checks apiece.
