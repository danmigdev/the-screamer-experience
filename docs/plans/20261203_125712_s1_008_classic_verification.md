# S1-008 verification with the classic driving model as the default

Created 2026-12-03 12:57:12. Verification only (no product source changes, no commit). Candidate: staged installation work/agent_s1_default/20261203/d1_installation (candidate-d1-20261203, runtime cc24d491..., SCRM 740ebcee...). Outputs: work/agent_s1_008/20261203_classic/.

## Steps

- [x] 1. CPU clearance: check_shadow_views.py on the candidate SCRM; wheel/body sweep for the classic ranges (level body and with tilt bounds); as-driven check on the traced poses; tumble ground check; tyre support unit test built in the output folder.
- [x] 2. Contacts: the five AI cases (pass) and ten classic cases (race, test driver, wall, rear, two side contacts, tumble, three permutations).
- [x] 3. Guarded 1920x1080 exterior recordings (launch/steer, slide, grass, tumble), frames inspected. A top-view steering clip was not recorded (GPU gate held by another project; queue stopped).
- [x] 4. New dated section at the end of docs/S1_008_ACCEPTANCE.md.

## Log

- 2026-12-03 14:00: AI path passes. Classic player car fails the 2 mm body limit (D1 car-to-car up to 3.48 m, D2 walls up to 1.52 m) and the tumble goes through the road and the barriers (D3). Tyre spikes over kerbs at speed (D4, minor). Wheel/body clearance with the body level over the chassis is at least 6.2 mm; as driven it is at least 3.7 mm, except -1.1 mm in one tumble frame. The GPU gate was blocked for long periods by another project's job (HyperRig).
