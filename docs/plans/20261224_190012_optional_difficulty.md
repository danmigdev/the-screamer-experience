# Optional remaster difficulty (#239)

## Goal and constraints

Offer a stronger optional field above the final original difficulty for normal races. Keep the existing defaults, shortcuts, earned rewards, championship, driving, timing and contact rules. Use the existing original settings as trace controls. The owner selected OVERDRIVE and required a win on the highest original difficulty to unlock it.

## Baseline and observations

The [opponent trials](20261218_094006_pace_above_unity.md) measured the original using stationary radar crossings and moving controls. The original options cycle through three regular choices and a fourth earned choice. The [unlock observations](20261217_131049_s1_profile_unlocks.md) and shortcut tests distinguish permanent from one-shot access. The engine reads the selected file for the grid, checkpoint timing, and per-driver limits. The championship overrides it with league rules. A v5 sidecar supplies individual rivals and course pace markers.

## Design and verification

Keep the earned file as a baseline for the additional option and store separate award and selection flags. Award at the existing record-save boundary for a human first place in a normal race with opponents on earned E. Session overrides, one-shot shortcuts, scripted runs, special modes and league races cannot grant it. Mark the new value with the remaster's TSE prefix within the menu's 16-cube line limit. The marker targets will receive a small global multiplier on rival pace. Preserve the player's settings, original marker progression, grid and session caps. Verify whether acceleration changes are needed before adopting them. Compare identical release runs with the same player and inputs in both directions. Check original-level traces, leader and midfield crossing times, gaps, progress and contact behavior. Test the menu, profile migration and shortcuts using invented data, and exercise the developer unlock without persisting it.

## Progress

Implemented TSE OVERDRIVE with a 3.5% increase to the race-local copies of rival top speed limits. Original acceleration, braking and corner control remain in use. The normal profile stores the E file plus optional earned and selected flags. The menu restores the option only when both the original and the new awards are present. Lower settings, championship and special modes bypass the multiplier.

The release build passed. Native tests passed 878 menu and profile checks and 530 driving checks. The synthetic front flow suite passed 46 tests. The new installed-content script passed 32 assertions.

## Matched races

A local test driver ran the release race code at 60 Hz with the same generated track and car sets, first automatic car in the last slot, nine rivals, three laps, six-second countdown and damage off. The stationary comparison used identical zero steering, throttle and brake inputs throughout. A second comparison used the stock autopilot to add moving traffic. That controller reacts to the field, so its inputs can differ after contact. Each table entry below is a measurement from simulation in seconds. Times are path crossings at whole lap lengths since green, rounded independently. The first interval includes the start. P1 and P5 are the first and median rivals in finish order. Last columns give first finish and the gap to fifth. E is the original highest option and O is OVERDRIVE.

| Layout | E P1 laps | O P1 laps | E P5 laps | O P5 laps | E finish + gap | O finish + gap |
|---|---|---|---|---|---|---|
| 1 forward | 27.20/25.73/25.73 | 26.35/24.85/24.85 | 29.22/27.57/27.57 | 28.32/26.63/26.62 | 78.67 +5.69 | 76.05 +5.52 |
| 1 reverse | 27.40/25.90/25.88 | 26.55/24.98/24.98 | 29.77/28.12/28.12 | 28.87/27.15/27.13 | 79.18 +6.82 | 76.52 +6.63 |
| 2 forward | 44.12/42.73/42.72 | 42.70/41.28/41.25 | 47.78/46.22/46.23 | 46.27/44.67/44.63 | 129.57 +10.67 | 125.23 +10.33 |
| 2 reverse | 44.38/42.98/43.00 | 42.97/41.53/41.52 | 48.18/46.62/46.63 | 46.65/45.05/45.03 | 130.37 +11.07 | 126.02 +10.72 |
| 3 forward | 44.13/42.68/42.67 | 42.67/41.15/41.15 | 49.87/46.80/46.80 | 48.30/45.13/45.12 | 129.48 +13.98 | 124.97 +13.58 |
| 3 reverse | 43.57/42.55/41.43 | 42.23/39.80/39.37 | 47.62/45.07/45.02 | 45.65/43.55/43.55 | 127.55 +10.15 | 121.40 +11.35 |
| 4 forward | 46.50/45.13/45.12 | 44.97/43.53/43.55 | 50.42/48.85/48.85 | 48.77/47.17/47.17 | 136.75 +11.37 | 132.05 +11.05 |
| 4 reverse | 46.58/45.18/45.20 | 45.07/43.62/43.63 | 49.40/47.77/47.77 | 47.80/46.13/46.15 | 136.97 +7.97 | 132.32 +7.77 |
| 5 forward | 91.72/90.10/90.18 | 88.68/87.05/87.07 | 98.52/96.98/96.93 | 95.28/93.65/93.60 | 272.00 +20.43 | 262.80 +19.73 |
| 5 reverse | 91.18/89.62/89.70 | 88.18/86.58/86.55 | 99.53/98.02/97.97 | 96.28/94.63/94.62 | 270.50 +25.02 | 261.32 +24.22 |
| 6 forward | 57.68/55.85/55.82 | 55.55/53.90/53.90 | 62.32/60.77/60.80 | 60.27/58.70/58.67 | 169.35 +14.53 | 163.35 +14.28 |
| 6 reverse | 57.27/55.98/56.03 | 55.35/53.82/54.08 | 62.15/60.57/60.60 | 60.10/58.52/58.47 | 169.28 +14.03 | 163.25 +13.83 |

All 12 stationary comparisons improved at both positions, with median time reductions of 3.39% and 3.38%. All 12 moving comparisons also improved at both positions, by median 3.35% and 3.33%. Overall car impacts in the stationary comparisons went from 75 to 73 and in moving traffic from 63 to 61. The new setting had one wall impact in the stationary runs and none with moving traffic. No OVERDRIVE rival remained against a wall longer than one frame or ran below 2 m/s after four seconds.

The full regression matrix included all five original files, both traffic conditions, OVERDRIVE and all twelve layouts. All 1,296 opponents completed three laps, 3,888 laps in 144 races. Longest slow runs were 16 frames stationary and 133 moving. Continuous wall contact lasted at most one frame stationary and four moving. These bounds agree with the prior [opponent checks](20261218_094006_pace_above_unity.md).

Twenty-four additional moving runs tracked consecutive world positions at 60 Hz. Maximum inter-frame distance was 2.0802 m on E and 2.1095 m on OVERDRIVE. All rival times and contact counts repeated exactly.

A separate automated pace trial won on the fourth forward layout with the awarded automatic car from tenth in a three-lap race on OVERDRIVE. The local test driver changed only steering, brake and throttle requests. It used the existing pursuit controller with a 0.95 s look-ahead term, 1.45 steering gain and 3.5 times the standard planning accelerations. Unmodified vehicle physics, collision rules, clocks and position checks produced first place at each crossing with laps of 42.12, 41.22 and 40.68 s, total 124.02 s. That run had 75 car contacts counted as impacts and 14 wall impacts across the field. The longest rival wall contact lasted six frames. This establishes that first place is possible in the simulation. Human difficulty still needs playtesting. Automated runs do not grant the award.

All 60 CLI trace pairs against the previous release were byte-identical across five original files and twelve layouts. Each control ran for 16 seconds with the automatic driver, the same grid and fresh settings. SHA-256 over the concatenated raw trace digests, in layout filename then difficulty order, is `4f2e67d66f85bfde6756fd814b77e9f03c1f80306a2cf24e1a0a49de682378b2`. On the first forward layout, the remaster flag also preserved the solo E trace and the C field trace. It changed the E field trace as intended.
