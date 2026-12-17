# Keyboard and gamepad driving bindings (#100, part of #40)

## Goal and scope

The maintainer decision in #40 calls for six actions. These are acceleration, brake, left, right, gear up and gear down. InputDevice currently fixes four of them to the arrow keys, WASD, triggers, face buttons and left stick. Gear inputs must be available to the manual gearbox in #35. Menu navigation remains independent of race assignments.

## Design

Use six rows on Settings > Controls. Show the keyboard and pad assignments on each row. Activating a row waits for a new key or controller input, including a directional stick or trigger. Escape cancels. Prevent conflicts with fixed race commands. Resolve conflicts between the six by swapping assignments within the selected device. Offer a defaults action. Preserve the original alternative inputs for untouched assignments. Keep activation separate from driving, so a held activation button or auto-repeat cannot bind itself. Save with the existing settings. No changes to scripts, keyboard easing, triggers, autopilot or headless driving when using defaults.

## Verification

Use synthetic controls, profiles and front-end events to cover defaults, cancellation, duplicate input, persistence across relaunch, restoring defaults, malformed data, new presses versus holds, and remapped steering and throttle. Run release build, native and Python suites, installed scripts and unchanged command-line traces for the integrated batch. Verify manual input routing against the measurements for #35.

## Default input evidence

The original setup page (setupE, frame 2 of the manual gearbox measurement session for #35) shows the arrow directions and left Alt for shifting up and left Ctrl for shifting down. Use those as the keyboard defaults with WASD alternatives. The existing gamepad steering and triggers remain the defaults. Right and left shoulder buttons are the new pad shifts. On the remaster's Controls page, use arrow keys and pad buttons as usual until the selected action is activated. An input bound as a primary control exchanges places with the previous primary control. Refuse conflicts involving default alternatives and explain how to cancel. A stick must move past half travel to be captured. The configured dead zone still controls driving.

The independent release build passed 378 classic checks, the settings and engine unit tests and 20 front-end flow tests. The new script exercises all six rows, reserved and alternative conflicts, ordinary key and button swaps, stick reassignment, cancellation, reloading the saved JSON from disk and restoring defaults. The gamepad checks feed invented XInput samples into the same map used by physical input. The first combined run will also cover the assists settings.
