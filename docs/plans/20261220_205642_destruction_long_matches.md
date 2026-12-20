# Longer Destruction matches and live starts (#197, #297, #307)

## Observation

The maintainer still finds the second tuning pass too short. Its installed
stadium trial lasted 108.208 s and both playoff duels reached the 90 s limit.
At the red lights the current match skips the whole vehicle update. The
driver cannot build revs. The setup has fixed lighting options only.
These are original features of Destruction and use no data from the game.

## Design

Reduce the remaining mechanical loss by 66%, retaining 34% of the last
version. Keep contact force, debris, region response and visible damage.
Allow a longer playoff duel before a decision on damage. Keep the rules
about a surviving car, fresh starts and ties. Free-for-all has no timer.
Give the player throttle and engine sound while the grid stays fixed until
green. Use the existing engine conventions for revs, braking and launch.
Add a Destruction-only random time option that draws from playable lighting
conditions. Keep the fixed choices and the classic game paths intact.

## Verification

Run the Destruction native suite and update synthetic hard-hit, cumulative
loss, duel limit and countdown checks. Check selection and random lighting
with the installed menu. Confirm held wheels, engine revs and release in the
game, then compare seeded matches, including a duel, to earlier runs. Keep
the uncommitted changes, captures and release builds private for playtesting.

## Results

The current damage model costs 34% of the previous mechanical loss, or
about 11.33% of the first prototype. An invented sequence of rear impacts
at 15 m/s now disables the victim on hit 42 instead of 15. The change to
the bracket gives each duel five minutes of driving. The countdown and
bracket display do not count towards that limit.

The grid response uses the neutral easing in ClassicDriving.cpp (0.875
per 1/50 s), normalised to the redline. The live input follows the held
accelerator, with the cockpit, exterior readout and engine mixer all
receiving the same grid revs. The vehicle update starts on green. A local
script pressed, released and pressed the throttle in both views. The
dominant engine audio frequency changed from 65 to 315, then 70 and 315 Hz.
The pose traces recorded zero drift on all forty wheels before green.
All ten cars first moved on frame 181 in the 60 Hz check.

Six lighting presets are available for a random draw. A fresh match or
new tournament draws another preset. A paused restart, a rematch and
another duel in the same bracket retain the lighting. Three installed
menu runs passed 53 checks apiece and the selector passed 20. A private
keyboard and simulated XInput harness observed all six choices with no
immediate repeats across 512 draws. Fixed selections were unaffected.

All twelve Destruction test groups passed. The selector, cockpit setup
and Destruction Python menu tests passed on this release build. In the
seeded ten-car stadium trial, the first elimination came at 145.750 s
and the last working car won at 337.767 s. In a separate two-car draw,
both survived to the limit and the 63% car beat the 67% car on damage.
These are individual automated trials. The private evidence includes
the eight-second start recording and the previous tuning comparison.
The earlier full milestone suite and the hand review predate this change.
