# Destruction durability playtest (#297)

## Goal and observation

The first playable ten-car test felt too fragile to the maintainer. The first
stadium simulation ended after 17.617 seconds of driving. The request is to
reduce damage by two thirds for everyone in Destruction. This is a new mode
and a tuning choice. No original-game values or rules are needed.

## Design

Apply one third of the previous mechanical loss at each newly measured blow
before the damage cap. Use the same loss for total health, steering and drive.
Keep the contact forces, deformation, glass, detached parts, assist window,
region weighting and normal modes unchanged. Use the same tuning for arenas,
playoffs and both circuits.

## Checks and evidence

Compare identical invented front, rear, side and wall impacts, including
the pre-cap case, repeated contact, control loss and credit. Exercise the
AI, round and damage fixtures with the new failure thresholds. Run all
Destruction suites and compare seeded installed matches with the previous
build. Keep each binary and capture local. Update the private review with
the new measurements before requesting certification of any revised tree.

## Results

The release build passed all twelve Destruction test groups. A direct
20 m/s front impact now costs about 9.29% instead of 27.88%. A series of
separate rear impacts at 15 m/s now disables the car on the fifteenth
hit instead of the fifth. The tests also check preserved impulses,
uncapped wall damage, side contact, steering and drive losses.

With the installed cars, the same opening impact in Open Stadium took
place on tick 253 at 30.297 m/s in both builds. At 3.5 seconds after green
nine drivers remained instead of five. The match ended at 108.208 seconds,
up from 17.617. Two runs of the updated match produced identical event
logs. Dockyard ended at 98.817 seconds and Quarry Bowl at 96.608.

The two playoff duels in a three-driver trial reached 90 seconds and
awarded the wins on damage. In the one-lap circuit trials neither race
produced a knockout. The default rule classified both. The strict option
would have produced no winner. Keep this trade-off visible at review.
These are seeded examples with automated driving, not average times.
The previous full test session and recordings predate this tuning.
