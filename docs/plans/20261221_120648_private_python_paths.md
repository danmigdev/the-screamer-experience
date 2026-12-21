# Private Python setup on deep Windows paths (#230)

## Goal and reported behaviour

Install and reuse the verified private Python runtime when the per-user
data directory has a long path. Issue #230 reports that offline setup
succeeded at 86 and 96 characters and failed at 106 during package import.
The same archives and a short temporary directory were used throughout.

## Investigation and design

- Reproduce with the release executable and pinned archives. Set
  LOCALAPPDATA, TEMP and TMP only for child processes. Compare both
  short and deep profiles and isolate the failing import or Windows call.
- Choose a fix based on the measured failure. Preserve archive checks,
  tree validation, isolation, atomic publication and clean retry. Check
  the installed runtime as well as the staging directory.
- Keep the change limited to setup and its tests and documentation.

## Measurements and chosen fix

The unmodified release build at aa76272 passed at 86 and 96 characters
and failed at 106 with Windows long paths disabled. Repeating the same
imports interactively on the verified tree isolated the error to
`scipy.spatial.transform._rigid_transform_cy`. Its extension is 263
characters from the drive through the filename in staging and 246 once
published. At 120 characters the final extension path is already 260.
At 140 even NumPy failed. Shortening staging alone would miss both cases.

An extended executable name left the embedded interpreter's package
search path unchanged. Using an extended absolute path for just the
private package directory in `python312._pth` passed the same checks
at 106, 120 and 140. The longest pinned wheel member adds 99 characters
to the runtime root. Keep the existing relative file on short paths.
Validate the exact location-specific bytes before using the canonical
relative file digest in the pinned inventory. Update the path for the
final directory before the atomic rename. Leave the archives, directory
layout, Python flags, generation workers and recipes unchanged.

## Tests and evidence

- Set `TSE_INSTALL_TEST_EXE` and `TSE_PYTHON_ARCHIVES` to the release
  executable and the four local pinned archives. Run the offline case in
  `tools/test_first_run_setup.py`. The updated test failed on aa76272 and
  passed on the patched build. It uses a 120-character profile including
  an accented character, fixed temporary paths, hostile Python environment
  variables and an unrelated NumPy module. It checks cleanup after a
  missing wheel, successful retry, generator verification, cache reuse,
  the menu flow and rejection of an added search directory.
- With long paths disabled, the new release installed and reused the
  runtime at 86, 106 and 140 characters. It also reused the original
  build's 96-character installation. Direct isolated imports passed from
  another working directory in all four cases.
- All 13 native suites passed. The local profile had an older two-entry
  car selection. Rerunning the menu tests on the complete v0.12.0
  installation passed 988 checks in 14 scripts.
- Compared both release builds for seven cars in each direction on
  the first circuit, with classic autopilot for 12 seconds. All 14 binary
  physics traces matched byte for byte. CSV motion rows matched after
  excluding only host time. The SHA-256 of the lowercase trace digests,
  joined by LF without a trailing LF in forward then reverse order by
  ascending car index, was
  `6544c5970c421127ff14b815b45fc41e017b686382254c94d5ecb44e76e50730`.
