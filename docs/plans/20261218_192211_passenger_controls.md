# Passenger door and dashboard controls (#258)

## Observation

The installed door revision preserved the driver's full forward view.
The independent local cabin test projects every detail even outside
that view. It failed on the passenger side of the Tiger and Yankee.
The same rays fail before and after the independent console correction.
Keep the full original test, including the off-centre rays.

## Design

Fit the leading edge of each passenger door to the controls that lie
beside it. Preserve the driver's door, the revised console, mirrors, eye
point, indicators and all steering geometry. Check both steering and
fixed geometry without relying on what fits in a single camera frame.
Use new locks for the affected local generation tools.

## Verification

Run the optional local check with the actual fitted cars, as well as the
independent door, instrument, exterior, wheel and contact comparisons.
Regenerate forward and reverse content from the user's own copy, check
the two paint groups and hashes, and run setup into an inactive directory.
Run the native and Python suites, compare the headless results with the
reference, inspect lighting and motion in the native build and obtain
maintainer visual acceptance. No game-derived files in source control.

## Integration observations

The first five door revisions in CPU v81 affected only those five
cabins. All twelve layouts kept the camera records, both untouched
owners, 13 paint entries and all 41 unobstructed gear centre checks.
The private installation verified all 357 payload files, 603 installed
menu assertions and 312 selection assertions. The fourteen forward
and reverse headless traces for all seven cars matched the reference
byte for byte. Of 100 focused tests including the local assets, 99
passed and the optional Tiger control sightline test failed. The
independent measurement reproduced the issue on the Yankee.

A release-configuration comparison on the same six-car starting grid
with 1,500 frames each measured 6.17 ms median and 9.37 ms p99 on
the earlier material pass and 6.58 ms median and 9.58 ms p99 on the
revised trim, cabin glass and sky. Peak working set was 1,837 MiB
and 1,819 MiB respectively. These are individual local runs during
generation. Repeat on the fully installed result before sign-off.

The new sky uses the generated HD cloud field and the original terrain
mask. The initial paired night frames were byte-identical. Inspect the
refined clouds next to separate noon, night and weather controls.
The stock Tiger's default, rear, wall, T-bone and side traces all
match the pre-rebuild traces. Those traces still report inherited
road and collision threshold crossings. Track #263 separately.

The new locked builder passed the complete local control visibility
test for each of the six fitted cars. The release build and all twelve
native test suites passed. A native comparison of the left glass
revealed upside-down reflections on two cars. The flat glass was
correct in the generated content. Test the runtime normal correction
separately before approving the installed build.
