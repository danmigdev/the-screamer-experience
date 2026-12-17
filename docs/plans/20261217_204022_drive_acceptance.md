# Classic driving acceptance (#34)

## Goal

Provide a reproducible drive for maintainer acceptance. The [classic model](20261202_213634_s1_classic_driving_model.md) uses a fixed 50 Hz step. Steering in both directions should stay symmetric. Residual accuracy work is tracked in #65. Keep this check separate from changes to the driving rules.

## Method and evidence

Check the installed controls with assists off, in an ordinary automatic race. Start with throttle held through the countdown, steer each way for the same time and then brake on a straight. Compare a clean launch, a bend with a slide and a glancing wall contact with the same inputs on the original. Record view, gear, input duration and time from green. Check steering lock, speed-dependent limits, slide, camera, countdown, walls and timeout in the test results. Confirm both baseline command-line trace hashes. Keep unedited runs private. Leave the final assessment of feel to the maintainer.

## Rolling timeout on the two timed challenges

In the two special-mode driving recordings, the operator held Accelerate and used only the steering keys. The visible timer showed zero for about a second. From the end of that displayed interval, the car slowed from about 250 on the speedometer to a stop in about 2.45 seconds. The paired readings near one second after expiry had fallen to 145 and 155. Releasing only the accelerator in the synthetic tests leaves the car rolling for over 46 seconds. The existing finish brake reaches rest in 2.46 to 2.66 seconds. These observations apply to the two timed challenges only.

When the running clock reaches zero in these events, use the existing automatic braking input while retaining steering. Preserve countdown, finish handling, checkpoint refills, timer-off events and races launched with the ordinary command-line flags. Check held throttle with no brake and monitor the recorded speed and clock through expiry.

## Integrated evidence

On the first course with the same automatic test driver the old Slalom trial ran on for 37.17 seconds after the clock expired. In Cone Carnage the car was still rolling at the end of the 70-second test. With the new inputs the two events on the first two courses stopped as follows. The starting speeds differ from the original observations, so these runs check the behaviour and the result transition, not an exact stopping time.

| Course and event | At expiry on the speedometer | Expiry after green | At rest | Difference |
| --- | --- | --- | --- | --- |
| First, cones | 265 | 26.23 s | 28.73 s | 2.50 s |
| First, slalom | 223 | 24.23 s | 26.38 s | 2.15 s |
| Second, cones | 190 | 25.07 s | 26.90 s | 1.83 s |
| Second, slalom | 189 | 28.07 s | 29.97 s | 1.90 s |

The four end screens and body checks passed. Both the one-lap centre-seat launch and the three-lap ordinary launch reached green headlessly with the new grid and driver records. An additional camera probe confirmed 13 special-car placements within 0.01 mm of the horizontal centre and 18 unchanged ordinary placements. On the same starting grid the previous eye offset was 25.31 cm. The two private CPU views share all 215 draw transforms. The central view clears the next car. The original and current driver views still need a live drive for personal approval.

The private grid and first-return video covers an idle launch in the original beside the new scene on the first circuit. It does not cover the whole acceptance drive. A paired view of the stationary normal and attract rosters verified that the ordinary field now starts on five bodies with two paints each. The same 10 positions were used before and after the roster change.

The 12-second classic autopilot traces match the locally built v0.8.0 baseline byte for byte. The forward SHA-256 is `46f3a5a6845f466b05c17d1ceccf23b2298fb55fea956e95e1f2f6f7cf1719fe` and the reverse SHA-256 is `e8f730ca0ab405d4e65a851fa5887d1af4c7138a9fb0422be004b5cfce517f7a`.

On the combined tree the release build and the two sample packs passed. All twelve native test groups passed including 479 classic checks. The four Python groups completed 113, 42, 86 and 471 tests for 712 in total with no failures, errors or skips. The installed forward and reverse runs passed all 486 checks.
