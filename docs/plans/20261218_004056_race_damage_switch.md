# Optional car and track damage (#67)

## Goal and existing behaviour

The original races have no visual damage. The project keeps its
remaster damage enabled by default and needs a way to turn it off.
In the current frontend there is no corresponding saved choice.
The engine already has two independent launch flags which suppress
the deformation and track damage systems. Measure their effect
on the same scripted run with impacts before adding an option.

## Design

Place a single switch in the selector's game settings. Apply it
when starting a local Screamer 1 race and its replay, preserving
the original in-game menus. Test both code paths and older
settings files. Leave unrelated modes, normal launches and the
handling of the cars unchanged. The preference must survive a
restart and apply to the next race.

## Verification

Use the engine's scripted damage and environment damage probes
with local content. Compare the same car and track with damage
on and off. Check saved settings, launch arguments and the replay
path through the existing menu tests. Run a joint regression
with the other visual changes and compare headless traces.

## Baseline measurements

On the first course with the installed data, the environment test
needs its own ten vehicles. Combining it with a solo autopilot run
prevents its site selection. Run the two scripted damage probes
without a race for 12 seconds. The normal case produced 28 impacts,
31 scrape marks and 10 impact marks. Both probes were suppressed
with the two switches off.

Also drive a normal race with nine opponents, the last grid slot,
the first automatic car, a six second countdown, difficulty B and
30 seconds of autopilot. The same contacts produced a broken lamp,
four detached panels and four wall marks with damage on. Compare
the disabled case with the two existing flags. All 1,801 race
rows matched after dropping the host clock. The body probe includes
rendered geometry, so inspect its fields separately. An isolated
23 second solo tumble gave matching binary traces but generated no
ordinary wall damage event, so it is only a negative control.

## Results

The selector's Game page saves one boolean, enabled in a new or
older profile. A race with the switch off suppresses both systems.
Disabled races showed no broken parts or wall marks. The first
ordinary race above still had one car contact and three track
contacts in both cases. The ten cars' simulation measurements
matched. Differences in the binary probe were confined to the
rendered rear tyre positions and their associated ground readings
on a visibly damaged model.

The dedicated menu test covers the default, both transitions,
save and reload, a clean intro and a normal race. Separate local
runs with the switch off also passed 145 special-event checks
and 116 replay checks. The option is independent of the driving
model, the original menu and network play.
