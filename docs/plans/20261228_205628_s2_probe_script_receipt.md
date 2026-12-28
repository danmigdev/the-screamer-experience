# Verify the accepted input history for #369

## Goal and observation

The [driving probe](../../tools/s2/s2_driving_probe.py) hashes the
generated controls and looks for a mention of an input script. The
[engine loader](../../src/Input.cpp) skips malformed rows, logs the
accepted count and returns success if any row survived. The
[race start](../../src/Race.cpp) reports the selected input source.
Repeated traces can agree even if the simulator accepted only part
of the intended script.

## Design and verification

Run the development executables on invented data. Compare a complete
script with a partially accepted script. Require one matching script
receipt with the expected number of rows and verify scripted single
player dispatch before comparing traces. Check missing, duplicate,
wrong and contradictory records. Preserve the existing headless and
rendered clock checks, historical inputs and command-line behaviour.
Do not infer original driving measurements or physical input fidelity
from simulator repeatability.

## Results

Used the [invented scene fixture](../../tools/test_s2_wheel_samples.py)
with the standard and opt-in Windows builds for development revision
`4f7c9de39239`. The unmodified checker accepted three submitted rows
even when the second row had an invalid throttle and the engine
reported two loaded lines. It returned 721 samples for both the
valid and incomplete inputs. On both builds the updated check accepted
the complete script and rejected the incomplete one before comparison.

The regression covers a valid run, a partial receipt, a different file,
a duplicate or absent receipt, and an absent, conflicting or incorrect
race input source in both headless and rendered modes. It checks the
existing engine log format. The file hash and count establish script
identity and accepted row count. They do not prove physical inputs,
per-frame control application or measured original response.

On both builds the normal comparison passed coast, steer and brake
using two headless launches and one rendered launch per script. All
18 launches agreed within each script after the existing removal of the
one repeated setup frame. The 721 aligned samples had zero maximum
absolute differences on all seven motion fields. The standard and
opt-in executable SHA-256 prefixes were `456d49532451` and
`f8cd5d970619`.

The following command from `tools/` passed 60 tests with no skips
under pinned Python 3.12.6 and the two development executables.

```text
python -B -m unittest test_s2_driving_probe test_s2_installed_races test_s2_wheel_samples test_s2_opponent_probe test_release_baseline test_no_local_paths
```
