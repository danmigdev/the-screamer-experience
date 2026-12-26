# #399 | Installed GPU checks

The opt-in setup adds a verified GPU selection. The existing native test harness only accepts CPU and offline HD. Add an explicit request for the GPU comparison so that the offline HD command remains strict. Bind both selections and checks to the exact native receipt and require HD resources to load. Reuse the same catalogue, player races, trace and replay checks. Exercise missing and mismatched tiers on invented inputs. Validate the combined build against the real installed selection and quantify the coverage separately from appearance, audio or original rules. Keep previous reports intact.

## Implementation and evidence

Both installed checkers accept --hd-tier gpu only as an explicit selection. The default still requires offline HD. The installed marker, the verified catalogue and the scene loading result must agree. Changing the selection invalidates old race checkpoints. The targeted suite passed all 15 cases.

In the integrated opt-in build, 12 layouts and 20 choices yielded 240 pairs of three-lap races between the CPU and GPU installations. All 480 races finished, with no skipped, rejected or failed cases. All 240 case records exactly match the prior installed CPU versus offline HD run, including all trajectory digests, lap times, finish summaries and final positions. The engine checked 38,478,600 car poses. The largest measured vertical travel was 193.7 mm. The three rivals and player used the development automatic driver. Neither a competitive result in the original game nor physical driving follows from this test.
