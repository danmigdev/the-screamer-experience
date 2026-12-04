# S1-008 acceptance matrix

Reconciled 2026-12-02 against the current Real-ESRGAN MAP1/Shadow candidate. **Verification / partial / candidate** is appropriate: retained contact evidence is applicable, but full-range clearance and exterior moving-wheel inspection are not complete. This update runs no new engine/GPU tests and grants no owner approval or installation acceptance.

## Exact candidate and evidence linkage

- Runtime SHA256: `11b825b4031731dc3ffce73b7a6250540fcdffb8768b2b84e50d2e48a2558980`.
- SCRM SHA256: `740ebcee35d9fee29cf60783eed6b34206b86aeb8488395e78f7ad52737514b1`.
- Content receipt SHA256: `be4275a2863bd497ac18afe0e903c586ae38e06676a7005f254a811ff1e984c5`.
- Current contact report SHA256: `03da6c57e508e9db35d7ab51a4ca64db0fc101a2499e096b6581f7841cf2aef1` (recorded by this reconciliation).
- Video SHA256: `51b0df79ca0f55dbe2d809b66befa4124abeadd0ebdb2f30a5fc98ea14658e64`.

Fresh hash checks confirm the executable, track, receipt, video and every inventoried source/installed-copy content file still match the retained identities. The native acceptance wrapper records the executable identity and exact contact command; contacts.json identifies its SCRM. This is local evidence reconciliation, not a cryptographically authenticated historical attestation.

The native candidate is in an isolated installation, not the owner's selected working version. Geometry remains pre-exterior-pod; S1-064 is still deferred.

## Acceptance criteria

| Criterion | Established evidence | Remaining gap |
| --- | --- | --- |
| Full steering, bump/droop, wheel spin without wheel/body or tyre/road intrusion | Recorded race/contact trajectories satisfy tyre-position/penetration limits on this MAP1 candidate. Existing synthetic tests support the algorithms. | No exact-candidate full-range geometric clearance sweep and exterior moving-wheel inspection has been established here. Individual/full steering, compression, droop, rotation and representative bank/kerb combinations still need explicit coverage. |
| Race, rear impact, wall strike, T-bone, sideswipe and model swaps | All five retained cases pass on the identified track/runtime. Forced contacts occurred; startup model permutations are recorded. | Coverage is bounded to these scenarios and MAP1. Startup permutations are not live mid-race model swaps, which the current PutModelFirst contract does not allow after draw construction. |
| Inspect moving-wheel driving evidence and retain residuals/limits | Numerical residuals and the current 15-second interior clip are retained. The clip was inspected for road/glazing/cockpit/HUD/steering. | Interior framing does not provide exterior wheel/body/road inspection. A dedicated exterior sequence is still needed. |

## Recorded contact cases

| Case | Simulated duration | Frames | Shadow slots checked | Forced target contact frames | Maximum tyre penetration |
| --- | --- | --- | --- | --- | --- |
| Race | 130 s | 7801 | 0, 7 | Not required; slot 0 has 0, slot 7 has 12 natural-contact frames | 0.030041 mm |
| Rear | 25 s | 1501 | 0, 7 | 2 on slot 0 | 0.003815 mm |
| Wall | 25 s | 1501 | 2, 9 | 4 on slot 2 | 0.002861 mm |
| T-bone | 25 s | 1501 | 4 | 1 on slot 4 | 0.003815 mm |
| Sideswipe | 25 s | 1501 | 5 | 11 on slot 5 | 0.014306 mm |

All recorded positive car/body/wall penetration maxima are zero; initial tyre-position residuals are zero in these reports. The unchanged harness limits are **2 mm** for positive body/tyre penetration and **1 mm** for initial tyre position. The harness also requires finite traces and log evidence of the intended forced contacts; no thresholds were relaxed.

The separate player-race run completed one lap at 40.44 s, with zero player wall hits, resets or car contacts in its 130-second summary. A successful ordinary race is complementary to deliberately exercised collision cases, not a replacement for them.

Source scope: `tools/check_shadow_contacts.py:32`, `tools/check_shadow_contacts.py:61`, `src/ScreamerScene.cpp:438`.

## Coverage that must not be inferred

- The previous 792-view GPU pass concerns SCRM `344dcffe...`, not the current `740ebcee...` generated track. It cannot be relabelled as a pass for this candidate.
- `check_shadow_views.py` samples a neutral pose plus two coupled steering/lift/hub-spin poses. It rasterises car components, not road contact geometry. It can contribute sampled silhouette evidence, but is not a standalone physical wheel/body or tyre/road intersection test.
- At the default settings its three poses yield 1584 sampled views (2 radii x 11 elevations x 24 azimuths x 3 poses); that is neither a fresh result nor proof of all continuous poses. No such run was executed by this reconciliation.
- Historical native tyre fixtures and earlier body/cockpit clips retain their original scope; matching feature names or revision labels do not establish matching asset identities.
- The 173-test software suite, deterministic generation and Real-ESRGAN inference checks are useful prerequisites, not proof of every rendered wheel pose.
- No owner visual approval, production deployment, damaged-state, all-weather or six-track acceptance is inferred.

## Owner feedback

On 2026-12-02, after being asked to review the current interior clip, the owner replied: "so far it's ok". Record this as provisional acceptance of the shown cockpit/glazing/instrument framing, with no corrections requested at this point. It is not final M1 sign-off, approval of unseen exterior geometry/moving wheels, authorization to deploy, or activation of S1-064. Preserve the current interior while completing the remaining checks. The owner subsequently selected "Save feedback only": it was saved to S1-008 at Kanban revision 52, with all other cards unchanged and S1-064 still deferred.

## Next bounded closure pass

1. Owner feedback on the shown interior is acceptable so far, as recorded above. Final combined acceptance and unseen exterior-wheel checks remain open.
2. If S1-064 is explicitly selected, settle and approve its exterior geometry before the final combined clearance/render pass. Do not start it automatically or discard the current interior mirror.
3. On the exact intended final bundle, verify steering/travel/rotation ranges against runtime limits; measure wheel/body and tyre/road clearances, with explicit ground/bank/kerb cases. Use silhouette diagnostics only for their actual scope and retain failures/clearance qualifications.
4. Capture and inspect a guarded exterior moving-wheel sequence. Recheck contact scenarios if geometry/runtime dependencies changed; otherwise reuse only identity-matched applicable evidence.
5. Update S1-008 to verified only when all three criteria are covered. Actual working-version installation remains S1-005.

## Local evidence

- Fresh identity/metric reconciliation: `work/agent_s1_008/20261202_115346/evidence.json`.
- Retained native acceptance: `work/agent_realesrgan/20261202_100401/attempt2/acceptance/results.json`.
- Retained contact metrics/traces/logs: `work/agent_realesrgan/20261202_100401/attempt2/acceptance/contacts/`.
- Retained generation/render verification: `work/agent_realesrgan/20261202_100401/attempt2/verification.json`.
- Current interior clip: `docs/videos/20261202_112823_s1_realesrgan.mp4`.

No new source, geometry, runtime or asset changes were made by this reconciliation; no new milestone video is needed to represent a documentation-only update. All existing evidence stays local.

## Current-context note (2026-12-02 20:30, added when committed to main)

This record is committed unchanged above this note. Its status remains **Verification / partial / candidate**. The runtime, SCRM, receipt and video identities above describe an isolated candidate from before main reached 966be20. That later consolidated main (C5 tested runtime `796505e74ac4c434ce78729541f137bb93087c6b9dcc03a9ff720cc66f42dcbf`) has NOT been re-checked against this matrix. The owner's selected installation remains C1 (`df1ebcab778b346448741e8903999c9d570518b0508c0ef5d2998699c42697bd`). Full-range clearance and exterior moving-wheel inspection are still open. See [CONSOLIDATION.md](CONSOLIDATION.md).

## Classic default verification (2026-12-03 14:00)

Verification of the current product version, where Screamer 1 races use the classic driving model by default. Only verification was done: no source, asset or installation changes, no commit. The arcade-era evidence above is kept unchanged. It does not cover the classic player car.

**Status: Verification / not met.** The AI-path contact cases still pass. The classic player car fails the unchanged 2 mm body limit in every classic contact scenario and fails the tyre/road limit in the tumble. Wheel/body clearance passes in normal classic driving, but fails by about 1 mm in one tumble frame. Defects D1 to D4 are listed below.

### Candidate (identity checked before and after)

- Staged installation `work/agent_s1_default/20261203/d1_installation`, active version `candidate-d1-20261203`. The installation's 53 files are byte-identical before and after (`install_snapshot_before.json` / `install_snapshot_after.json`, after SHA256 `a1e8176e...819b`). The owner's `TSE/` installation and the AppData profile were not used. Every run passed `--settings/--records/--ghost-dir` into the output folder.
- Root and version runtime `tse.exe`: `cc24d4913502ce18c292a8c6a939fd49a20450499f646099c68042f54a77af36` (the same file is also in `d1_package/package/bin`). `MAP1.scrm`: `740ebcee35d9fee29cf60783eed6b34206b86aeb8488395e78f7ad52737514b1` (the same mesh as the evidence above). `MAP1_drive.json`: `b130542c7967e6495b89630179768afac200a686c13fada5b2f32ed4833911f1`. Source: main at `70eb5b4`.
- Every classic run logs `driving model decision: classic S1 (the content's classic S1 driving data)` with no `--driving` flag. The engine took the data from the installed content index.
- Process note: the first probe was given relative trace and ghost paths, and the bootstrap wrote `probe.ptrc` and an empty `ghosts/` into `versions/candidate-d1-20261203/`. Both were moved or removed before the before-snapshot; no content file was touched. All later runs use absolute paths.

### Criterion 1: full steering, bump/droop and wheel spin without wheel/body or tyre/road intrusion: **not met**

Ranges the classic model can produce, taken from the source and confirmed in the traces:
- Steering: 1 + 17 deg x (1 - sqrt(v/vmax)) x 1023/1024, at most 17.98 deg at rest. The grass jitter is clamped to the lock. The traced range is -5.8..+12.0 deg in the classic runs.
- Travel: kDroop/kBump -0.12..+0.08 m. ScreamerSuspension clamps the classic car's `need` to this range, so the whole range is reached (follower and tumble runs).
- Cosmetic bounce and grass jolts (+-15 units = +-0.059 m) move the chassis, and the wheels follow it within the same travel.
- Tumble: the chassis rotates, and the wheels stay within the same travel.
- Body tilt over the chassis: 1.0 deg in the race, 4.1 deg in the follower run, 3.9 deg in the tumble.

The repository tools assume the arcade suspension ranges (silhouette poses +-0.55 rad, coupled with +0.08/-0.12 m). The extensions in the output folder are listed in the coverage limits below.

| Check | Result |
| --- | --- |
| `check_shadow_views.py` (CPU silhouettes, repository tool unchanged) | 1584 views, 0 failing, 70 assembly clearances (separate moving parts). Sampled silhouettes only. |
| Clearance sweep, body level over the chassis (`clearance_sweep_tilt0.json`) | 25 steer x 21 travel poses for each front wheel, 21 for each rear wheel. Wheel modelled as its spin-swept solid (rim included). Minimum clearance: FL 15.9 mm (full lock, full droop), FR 17.5, BL 6.2, BR 10.1 mm. Arcade lock reference (+-31.5 deg): 9.7 / 11.9 mm. **No intrusion.** |
| Same sweep with the body tilt bounds (+-3.5 deg pitch x +-5.5 deg roll, all combinations; `clearance_sweep.json`) | Intrusion at full droop combined with the extreme tilt: FL -20.2, FR -18.9, BL -24.8, BR -16.7 mm. Neutral travel with the extreme tilt: -1.3..-2.8 mm. The bound is above any tilt the classic car was seen to reach (max 4.1 deg). This is a worst-case envelope, not an observed pose. |
| As driven: the traced poses of 8 classic runs, exact engine composition (`asdriven.json`) | Race 15.1 mm, follower 3.7 mm, wall 15.4, side contact 15.5, launch/steer 15.5, grass 4.7, slide 15.4 mm. Tumble: **-1.1 mm** (BR, 11.48 s, inner wheelhouse at full droop). |
| Tyre/road, normal driving (engine trace `t*pen`) | Race 0.022 mm, wall 0.004 mm. Permutation AI Shadows: 0.015-0.022 mm. |
| Tyre/road, follower (walls, kerbs, grass) | **18.2 mm**: 11 frames over 2 mm in 130 s. These are single-frame spikes at 60-78 m/s over 38-49 mm height steps under the tread. |
| Tyre/road and body/ground in the tumble (`tumble_ground.json`) | Tyres up to **1.218 m** below the road (45 of 120 frames over 2 mm). Body up to **2.05 m** below the ground or barrier tops (5 cm height map of upward faces; 31 frames over 100 mm). |
| `test_tyre_support.cpp` (built in the output folder) | PASS, six checks, exit code 0 (`tyre_test/rerun.log`; the first run's `start /wait` wrapper hung after printing PASS and was ended with code 255). |
| Rim spin, steering direction | Consecutive video frames show the sidewall lettering turning. The steer sign agrees with the turn direction in 98-99 % of the classic samples. |

### Criterion 2: race, rear, wall, T-bone, sideswipe and model permutations: **partial (AI path met, classic not met)**

Limits unchanged: positive body (car/box/wall) and tyre penetration 2 mm, initial tyre position 1 mm. All traces are finite, and all initial tyre residuals are 0.

| Case (`contacts.json`) | Slot | Frames | Tyre max mm | car / box / wall / wallBox mm | Wall hits / classic contacts | Result |
| --- | --- | --- | --- | --- | --- | --- |
| ai_race 130 s | 0, 7 | 7801 | 0.030, 0.023 | 0 / 0 / 0 / 0 | - | PASS |
| ai_rear (crash test) | 0, 7 | 1501 | 0.003, 0.004 | 0 | forced contact on slot 0 | PASS |
| ai_wall (`--player-car 2`) | 2, 9 | 1501 | 0.003 | 0 | forced wall hit on slot 2 | PASS |
| ai_tbone (`--player-car 4`) | 4 | 1501 | 0.004 | 0 | forced | PASS |
| ai_side (`--player-car 5`) | 5 | 1501 | 0.014 | 0 | forced | PASS |
| classic_race (autopilot, 2 laps, 9 AI) | 0 | 6001 | 0.022 | **1989 / 2101 / 209 / 459** | 1 / 4 | FAIL |
| classic_follower (original test driver, 3 laps, 9 AI) | 0 | 7801 | **18.2** | **3482 / 3570 / 1522 / 1568** | 23 / 5 | FAIL |
| classic_wall (full throttle, no steering) | 0 | 1501 | 0.004 | 0 / 0 / **623 / 719** | 9 / 0 | FAIL |
| classic_rear (into the parked crash-test car 1) | 0 | 541 | 0 | **199 / 544** / 623 / 719 | 1 / **0** | FAIL |
| classic_side_a / side_c (steered into car 1) | 0 | 541 | 0 | **562 / 724**; **1218 / 1565** | 1 / 2 each | FAIL |
| classic_tumble | 0 | 1021 | **1218** | 0 / 0 / **1970 / 2199** | 7 / 0 | FAIL |
| classic_perm2 (player model 2 classic; Shadow AI in slot 2 and 9) | 2, 9 | 3601 | 0.022, 0.015 | slot 2: **1323 / 1412** (with the classic car); slot 9: 0 | 0 / 3 | FAIL |
| classic_perm5 | 5 | 3601 | 0.020 | 0 / **132** / 0 / 0 | 0 / 1 | FAIL (footprint box) |
| classic_perm6_crash (Shadow AI in slot 6 of the crash-test sideswipe) | 6 | 1501 | 0.021 | 0 | 17 / 1 | PASS |

The five AI cases match the earlier arcade-era evidence on the new runtime. The Shadow's AI path is unaffected by the classic default.

### Criterion 3: moving-wheel exterior evidence: **met as evidence (inspected); the defects it shows are recorded**

Four guarded 15-second 1920x1080 recordings were made (a fifth was planned), one GPU job at a time, behind `s1_upscaler` GpuSession/OwnedJob/gate. The gate refused while another project's GPU job (HyperRig) was active, and the queue waited with 60 s retries. Peaks: VRAM 3.06 GB, 52 C, 68 W, free RAM at least 26 GB. Content is unchanged after each recording. Frames at 1/4/7/10/13 s plus extra frames were inspected (`video/<what>/inspect/`).

- `docs/videos/20261203_134547_s1_008_classic_launch_steer.mp4` (`7bb596ea...b3b2`), orbit camera.
  - 1 s: launch with rear wheelspin smoke.
  - 4 s: side view at 72 km/h, wheels seated in the arches and on the road.
  - 7 s: rear view against the left barrier.
  - 10 s: second launch from rest with wheelspin; front wheel turned. The orbit eye passes behind a guard rail, a camera artefact only.
  - 13 s: front 3/4 view with a front wheel at lock.
  - Frames 150-152: the sidewall lettering turns from frame to frame, so the wheels spin.
  - No wheel sinking, arch clipping or floating seen.
- `..._134709_s1_008_classic_slide.mp4` (`5159a158...01be`), orbit camera, corner-1 slide at 11.50-11.93 s (slip up to 0.33 rad). At 11.75 s the car is yawed, with tyre smoke and grounded wheels. At 13 s it is side-on after the wall hit at 12.79 s.
- `..._134823_s1_008_classic_grass.mp4` (`f32f3d60...7d0a`). Low-speed U-turn at full lock, wall touches, then grass at 12-15 s (four wheels on the original rough faces). At 13 s the car is upright with dust and the wheels in the arches. Tall grass hides the tread contact, so the grass contact itself is not visible.
- `..._134944_s1_008_classic_tumble.mp4` (`a3c0492e...f607`), the classic crash view (the requested `--camera-fix` is overridden by the classic chase/crash camera). The tumble runs 9.90-11.55 s. At 10.1 and 10.7 s the car is upside down above the barrier. At 10.5 s it straddles the barrier top. At 10.9 s its right rear passes into the concrete barrier face. Back on four wheels from 11.1 s. **This visibly confirms D3.**

### Defects found (evidence and proposed fix; not fixed here)

- **D1 Classic car-to-car contacts: drawn bodies interpenetrate (up to 3.48 m).**
  - Evidence: race overtakes of AI 9 at 22-25 s (1.99 m); after the finish, AI 6 and AI 4 drive into the stopped player (1.98 m, then 1.25 m for 12 s); scripted side contacts 0.56 and 1.22 m; a 0.20 m rear overlap with **no contact registered**; AI Shadow vs the classic player 1.32 m.
  - Cause: the classic car is out of the engine contact pass (`ownContacts`; its box is inactive for the AI). The original-style circles (two per car, radius a quarter of the axle-probe span, about 1.3 m) do not cover the drawn 2.95 x 5.77 m Shadow, and the response is a velocity knock, not a separation.
  - Fix: keep the original's response for the player car, and add a positional non-penetration step for the drawn footprints: make the classic car's box active as a static obstacle in the AI contact pass, so the pass moves only the AI car. Where the AI cannot move, push the classic core through `ApplyContact`. Also move or ghost the stopped car after the finish, or let the AI avoid it.
- **D2 Classic walls: drawn body enters the remaster's walls (623 mm straight-line case, 1.52 m follower, 209 mm race).**
  - Cause: the wall probes sit at the original model's anchors (half track 0.883 m), pushed to 30 units inside the original wall lines. The drawn Shadow has a 1.15 m half track and a 1.475 m half width.
  - Fix, either:
    - a cosmetic clamp: after each classic step, push the classic core out by `CollisionWorld::OutlineWallDepth` of the drawn outline (the trace already computes it), keeping the original response; or
    - probes at the drawn body's corners. This changes the c6 lap fidelity and needs an owner decision.
- **D3 Crash tumble: the drawn car goes through the road and the barriers.**
  - Evidence: tyres up to 1.22 m below the road, body up to 2.05 m below the ground or barrier tops, wall 1.97 m, wheel/body -1.1 mm at a landing; confirmed in the video.
  - Cause: the body is turned at 12 rad/s about its ground-level origin. The first flight ends at about 8.4 rad of pitch/roll (about 118 deg), which is snapped level only on landing. Walls only push the original probes.
  - Fix: turn the drawn body about its centre (about 0.65 m up), and lift the drawn height so that the lowest point of the turned body and wheel hull stays at or above the road. Ease the angles to level before touchdown. Apply the D2 clamp in the tumble too.
- **D4 Tyre spikes over kerbs at speed (minor): 2-3 frames of up to 18.2 mm intrusion** while the right wheels cross 38-49 mm steps at 60-78 m/s, with travel well inside its range.
  - Likely cause: a one-frame lag between the classic car's interpolated pose and its suspension support.
  - Fix: check the order of `ApplyDriveState` and `UpdateSuspension` for the classic car, and support the tyres again after the final pose of the frame.
- **Observation:** in the `--crash-test` classic runs the classic slot traces zero travel, tilt and tyre values. Those three runs do not test tyre/road behaviour.

### Coverage limits

- MAP1 only. Single-player classic. No damage (`--no-damage`, as in the harness). Weather clear, noon.
- Body/road uses a plane through the tyres' road heights. 4-9 % of frames are unmeasured, mostly over faces that are not road surface. The tumble uses a 5 cm height map of upward track faces instead; barrier tops count as ground.
- The sweep samples the body at 6 mm, with 2 mm refinement of the 40 lowest poses per corner. Unrefined values overestimate clearance by up to about one sample spacing.
- Wheels are modelled as their spin-swept solid of revolution, so spin is covered conservatively.
- The as-driven check uses every 3rd frame plus all frames with travel beyond 0.06 m or steering above 8 deg.
- The classic car-to-car cases are scripted against the crash-test cars. The original's test-driver reference points are a local file, not a product input.
- The videos show what was filmed; they do not prove every pose. A fifth, top-view steering clip was not recorded: the gate stayed HOLD (another project's HyperRig GPU job) from 13:51 to 14:04, and the queue was stopped rather than left to run unattended. Steering direction rests on the trace sign check and the orbit frames.

### Evidence (local; SHA256)

Output folder: `work/agent_s1_008/20261203_classic/`.

- `contacts.json` `64cc4664...a88a` (runs/<case>/trace.ptrc, run.log)
- `views/shadow_views.json` `6f38de78...ef23`
- `clearance/clearance_sweep_tilt0.json` `1944cd66...d9bc`
- `clearance/clearance_sweep.json` `3e42cc87...cfb9d`
- `clearance/asdriven.json` `2a282a4c...53a4`
- `runs/classic_tumble/tumble_ground.json` `71003e13...8247`
- `tyre_test/run.log` `3eeb2689...e27a`, `tyre_test/rerun.log` `e40035af...32eb` (exe `3884c16f...500c`)
- `video/*/results.json`
- Scripts: `common.py`, `sim.py`, `analyze.py`, `contacts.py`, `reanalyze.py`, `clearance_sweep.py`, `asdriven.py`, `tumble_ground.py`, `record.py`, `record_all.py`

S1-008 stays open. Accepting it needs D1-D3 fixed, or an explicit owner decision to accept original-style classic contacts and tumble clipping as intended behaviour, followed by a rerun of this matrix. S1-064 remains deferred.

## Candidate c7 (2026-12-03 18:30): D1-D4 fixed, on main

**Status: Verification. All automated criteria are met. Waiting for the owner's visual judgement and a hands-on drive.**

### Build and decisions

- **c7 build:** runtime `40eba75d78316a60f01973fa748ad668016e0a13ec2d37608ab9802c6ddb52dc`, base `0d1afde`.
- **Main:** c7 is commit `6d44e20`, on top of S1-072 increment 0.
  - Combined main build `b8f86e0e7cce98a31fd9dc230c6a6dd64f6d92fad08d4f5352822154c7fc4f80`.
  - Native: classic driving 311/311, front-end pack 41/41. Python: 327 tests, 0 failures.
  - Results: `work/main_verify/20261203/r1/results.json`.
- **Owner decisions, 2026-12-03:**
  - D2: walls act on the drawn HD outline; small lap-time differences are accepted.
  - The generated street lamps that stand inside the original drivable area become knock-over props.

### Rerun of this matrix on the c7 build

Same content, opened read-only. The staged installation is unchanged (53 files).

- **D1 (cars).**
  - Car and footprint-box overlaps are 0 in every scenario; they were up to 3.48 m.
  - The rear case now registers 2 contacts.
  - After the finish, the stopped car stays solid; no AI car overlaps it.
- **D2 (walls).**
  - The drawn outline and the drawn box enter no wall. Before: 623 mm (straight line), 1.52 m (follower), 209 mm (race).
  - The 13-17 mm box-corner residual of the pre-knock build is gone in the final build.
- **D3 (tumble).**
  - Tyres are at most 0.59 mm below the road (were 1.22 m), and the body never goes below the ground.
  - Wall overlap is 0; wheel/body clearance is +15.5 mm.
  - Timing is unchanged: four landings.
- **D4 (tyres over kerbs).**
  - Cause: no frame lag. An earlier clamp kept the wheels within their bump travel.
  - Spikes: 18.2 mm -> 0.024 mm. The 56 mm residual on a 22 cm step at 75 m/s is gone in the final build.
- **Unchanged:** AI-path traces are byte-identical; the clearance sweeps are identical. The as-driven clearance is at least 4.74 mm, and the arcade trace is identical.

### Knock-over props

- **Which objects qualify.**
  - A prop qualifies when its base is on the original drivable area and more than 0.5 m from every original wall line.
  - On MAP1, 19 generated lamps qualify.
  - The lower sign board stays a wall: it belongs to an original billboard and stands on an original wall line. All 91 original cut-out sprites do too.
- **Effect on the car.** It keeps 0.95 of its speed per prop knocked over. This is a design value: the original loses nothing there.
- **The fall.** Fallen lamps come to rest within 2 s, and they stand up again when a race restarts.
- **Open point.** In 2 of 39 rest events, one vertex of lamp 109 is reported beyond the wall it leans on. It is probably the contact point itself; this is not proven.

### Lap times

The test driver ran alone, with the same controller.

| | Lap 1 | Lap 2 | Lap 3 | 3 laps |
| --- | --- | --- | --- | --- |
| Original | 35.88 | 37.62 | 37.23 | 110.73 |
| c6 | 41.53 | 36.73 | 34.59 | 112.85 |
| c7 | 42.03 | 35.04 | 37.91 | 114.98 |

- The remaining difference comes from the wider outline staying in wall contact longer: at about 670 m it holds 4 steps instead of 2. The original-style speed loss applies on every step in contact.
- It is kept as is under the D2 decision. It can be changed to apply once per contact if the owner prefers.

### Videos (`docs/videos`)

- `20261203_172329_s1_classic_c7_wall_scrape.mp4`
- `20261203_180715_s1_classic_c7_car_contact.mp4`
- `20261203_180847_s1_classic_c7_tumble.mp4`
- `20261203_181020_s1_classic_c7_lamppost.mp4`: the head-on stop of the pre-knock build, which the knock-over replaces.
- `20261203_181436_s1_classic_c7_knockover.mp4`
- `20261203_182005_s1_classic_c7_knockover_orbit.mp4`

### Evidence

- Folder: `work/agent_s1_classic/20261203_c7/`. Key files:
  - `final6/results.json`
  - `s1_008_knock/`
  - `knock_select.json`, `knock_table.json`
- Plan: `docs/plans/20261203_140729_s1_classic_c7_contacts.md`.

### Still open

- **Before S1-008 is verified:** the owner watches the videos and drives the build.
- **Other open items:**
  - Installation remains S1-005.
  - S1-064 remains deferred.
