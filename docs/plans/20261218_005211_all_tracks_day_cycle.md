# A day and night on every circuit (#68)

## Goal and evidence

Run a full day by default in local Screamer 1 races on every circuit.
The current selector offers a cycle with a 72 minute period. Compare the
resulting arguments for an original-page race, special events and replay
with the generic race setup. Inspect which environment settings actually
reach the engine on each forward and reverse layout. Keep the original
starting time by default.

## Design

Route the existing saved choice through race launch. When the clock is
running, start from the course time or the chosen time and let the sky,
road and vehicle lighting follow the clock. Use the existing period of
72 minutes per day as shown in Settings. Keep the intro and menus
independent and leave command-line simulations untouched.

## Checks

Use invented settings and action scripts to cover defaults, saved values
and launch arguments. Exercise the environment clock across a whole day,
including midnight, on every installed layout. Inspect private day and
night images, verify the controls and run the shared regression.

## Initial observations and prototype

The original-page flow skipped the saved cycle in normal and special
races and in replay. In the generic flow an explicit period discarded
the course start profile. Dawn and sunset implicitly used a different
speed. The menu now passes an explicit track start profile with the
cycle or a sunrise, sunset or chosen hour. A standalone command-line
period keeps its previous meaning. With the cycle disabled, the
original page flow still applies the existing course profile. Some
courses already animate only a short span around dawn, sunset or
night. The option leaves their default behaviour intact.

Use Settings, Weather and Time, Day Cycle, Running. A complete day
takes 72 minutes of race time in the prototype. Time of Day set to
Track starts at the same hour as a default launch. Choosing Dawn or
Sunset uses the sky model's location-specific start. Only the speed
and starting hour are involved. Music, difficulty and the course's
weather remain independent.

## Evidence

A local probe parsed the menu's clock arguments and advanced the
engine by one second for a complete day on every forward and reverse
layout. All 51,852 samples, including both endpoints, matched the
expected clock. All courses returned to the starting hour after
midnight. Each showed daylight, stars and night headlights. The
default start hour and weather matched a normal launch on each
layout. An explicit time won over the course profile.

The four selector tests cover Track, Dawn, Sunset and Night, storage,
intro and the race command. Separate special-event and replay scripts
passed 145 and 116 checks respectively. Captures at noon and 23:00
for all twelve layouts use the running clock and remain private.

On the combined executable, two private 21:9 menu runs with
freshly installed CPU content exercised the normal race with LOW
detail. Both Track and Night used the saved running period. Each
kept the selected camera and radar on retry without another road
load.

## Maintainer decision and revised design

The maintainer's December 4 comment on issue 68 requires the clock to
run by default. The opt-in prototype above missed that decision.
Start at the course's usual hour and keep the existing 72-minute pace.
Offer 36 and 12 minutes for shorter races, and Off to freeze the sky at
the original or explicitly selected starting hour. These presentation
options do not change lap or replay clocks.

Use a separate Screamer 1 period. Older profiles always wrote the legacy
shared switch even though it did not control the original pages. Give
them the same starting period as new profiles. Preserve the old field
for other modes. Leave intros, menu backgrounds and standalone commands
on their existing defaults.

Verify every period and Off, old and new profiles, settings round trips,
original and generic race pages, special events and replay. Measure
each layout with the environment clock and repeat the combined
regressions and private installation checks.

## Revised evidence

The installed selector showed 72 min, 36 min, 12 min and Off, and
saved a selection of 12 minutes. Private menu tests covered a missing
period, both old switch values, a saved period, a saved zero and a
malformed period. The original pages, normal starts and retries passed
all four choices. The remaster's quick race, special events and a kept
replay also received the selected period or its default. The options,
special, replay, championship, cones and S1 options scripts passed 591
checks using the appropriate inventories for each script.

The CPU environment probe covered all twelve layouts at one-second
intervals. Each moving case ran for a whole day including midnight.
The stopped case lasted 72 minutes of race time per layout. All
138,288 samples matched their expected hour. Each moving case reached
daylight, headlights at night and visible stars. Start hours and
initial weather matched the existing course profiles. Dynamic weather
can evolve differently as the hour advances.

Two private event runs on the first combined build checked the course
default and a 36-minute sunset. Three more with the sky and headlight
changes checked the default, a 12-minute day and fixed night. The
settings persisted on retry, including the manually selected camera
and radar zoom. Each recording used one road build.
