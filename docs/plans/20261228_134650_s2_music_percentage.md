# Preserve quiet music settings through launch transitions (#397)

## Goal and observation

The saved settings model stores integer percentages from 0 to 100.
Its launch paths forward those numbers to the shared music option
parser. The parser also accepts fractions from 0 to 1. The endpoint
1 therefore represents full volume on the command line and one
percent in the saved profile. Verify the resulting behaviour on a
silent test case before making a change. The menu exposes coarser
steps, while a loaded profile can contain every integer.

## Design

Keep the command-line contract and the profile schema. Make every
shared launch path communicate the intended volume unambiguously.
Leave title activation, sounds, mute persistence, game timing and
the audio mixer untouched. Do not infer the original title's mix or
eligibility from this engineering test.

## Verification

Exercise all 101 saved settings through serialization and the actual
option parser, including mute and full scale. Use synthetic profiles,
no audio output, media or playback. Inspect shared launch call sites,
run the applicable native and frontend checks and preserve the release
trace. Keep physical listening, device changes and independent cue
and loop assignments outstanding.

## Reproduction on the development build

The private test used the real settings serializer, menu backdrop
request and ParseMusicArg on the release objects from #595. Exactly
one of 101 values was wrong. One percent became 1.0 at the parser.
An invented profile reproduced the error at the selector, intro,
menu and race transitions. All four launch arguments were 1.

Only the ambiguous percentage needs a fractional spelling. Use 0.01
there and preserve all other argument text, including the existing
50 percent regression. No settings rewrite or command-line change
is needed. No sound is played by the test.

## Results

The normal and opt-in release builds both matched the released trace
twice. The silent percentage sweep linked each build's own settings,
frontend and music objects and exercised an invented backdrop. All
101 values round-tripped correctly on each, and a direct CLI value
of 1 retained its full-scale meaning. The new synthetic menu script
passed its eight checks. The existing half-volume command-line check
and the settings relaunch test passed alongside it.

Each build passed all 47 tests in the three focused frontend cases,
the audio inventory, media eligibility and local path tests. This is
a shared settings correction. It does not activate a title or provide
evidence for volume at the output device, speech independence,
original track transitions or loop points.
