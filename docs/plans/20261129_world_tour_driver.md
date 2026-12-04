# Local driving in World Tour

The frontend launches each World Tour with `--course-player`. Keyboard and gamepad use
the same input and arcade physics as Quick Race. Steer into a fork to choose its arm.
The route checks the actual car position at the divider, checkpoint and finish. R or pad Y
places the car back on the current leg. The followed car stays the HUD and camera subject.

CourseScene rebuilds the driver's open reference line when the route's streamed window
changes. The driver reprojects its existing pose onto the new window without resetting
speed, orientation or slip. The stitched collision world supplies road height and contact
response. The local driver uses a broad corridor around the route to stay near its track
while leaving room to steer across the fork. The closed-track model keeps its road bounds.

Command-line route simulations retain the AI by default. Add `--course-player --autopilot`
to exercise the shared arcade physics on a deterministic route, or use
`--course-player --input-script FILE` for steering and handbrake regression tests.

## Progress

- Added input, arcade driving, pose-based branch selection, course progress and route HUD.
- Extended the frontend launch regression to cover the local driver flag.

- Built the base player path in Release. World Tour, Quick Race and Time Trial menu scripts
  passed all 65 assertions. USA RRLR completed all four streamed transitions at 236.07 s,
  with 1.5 mm maximum seam overshoot and the body check passing.
- A deliberately abrupt steering/handbrake script found a 282 mm body-to-chassis deviation
  for two frames. The next build uses the streamed player's actual model wheel positions to
  derive the chassis plane. Its manual and autopilot modes both exercise pose-based fork
  detection.
- The combined build completed RRLR in 236.07 s with 1.5 mm at the seams and the body check
  passing. The scripted handbrake, countersteer and reset check passed with a 183.7 mm peak
  body-to-chassis deviation across 3,140 car frames. All 176 menu assertions passed.
