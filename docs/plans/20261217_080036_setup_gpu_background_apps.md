# Let GPU setup run alongside desktop applications

## Goal and observation

The owner approved removing application-based blocks on Real-ESRGAN generation.
During a clean install the worker reported that it could not verify a live
process. The NVIDIA query succeeded and Windows matched the executable. The
installed, signed RustDesk binary differed from a pinned file hash. The setup
window attributed this to GPU monitoring. No resource limit caused that stop.

## Design

Keep the setup and generation locks, renderer selection, backend verification,
memory, temperature and power checks, and explicit CPU choice. Remove the
process inventory, application-specific exceptions, Windows engine counter
sampling and obsolete messages. Protect the current install by building to
a separate directory. Revise both active generation recipes and retain all
previous revisions unchanged. No gameplay, profile or release changes.

## Tests and evidence

Exercise session admission, concurrent ownership, invalid measurements,
resource limits and error reporting. Build the Windows setup and verify its
embedded worker. Test GPU generation with RustDesk present using private
output and check the installation. Run the regression suites and record
results here.

## Progress

- Reproduced the exact executable mismatch with a read-only check.
- Isolated this work on a branch based on the tested All tracks changes.
- Removed application enumeration and the desktop exceptions. Preserved
  setup locks, the GPU mutex and resource monitoring throughout inference.
- Added Real-ESRGAN v32 and CPU v33 with the same 43 tools. The only changed
  source hashes are for the generator, adapter lookup and upscaler.
- Reproduced the blocked process lookup before the change. Replayed a live
  RustDesk entry from the NVIDIA list with a matching Windows process. The
  previous worker rejected it. With the backend and lock simulated, the new
  worker issued only the device measurement query and accepted the readings.
- Built in `build/m3-setup`. Verified every file in the embedded worker
  against the two recipes and the sources. The archive SHA-256 is
  `548a1519d007e325ff2ecf5d08f0d688c7673f74e9d07283ec29ae6a8423b58d`.
- Both CC0 pack checks and all 12 native suites passed. During actual
  Real-ESRGAN inference, a second session failed on the Windows mutex before
  it could access the adapter. The targeted tests also checked resource
  limits, unavailable monitoring, lock cleanup and setup diagnostics.
- The Python regression run passed 651 tests without skips. A targeted
  run passed the three recipe and diagnostic checks after combining the two
  source-lock tests and extending the worker error cases.
- During the live GPU run NVIDIA listed RustDesk and the test inference
  process together. The adapter reported 3967 MiB in use, 49.93 degrees C
  and 64.46 W. The owner's separate CPU installation activated all twelve
  layouts. The private tests use their own content and profiles.
- Compared file inventories, SHA-256 digests and actual bytes for every
  generated asset. All 332 GPU files matched v31 and all 332 CPU files
  matched CPU v32. The two metadata files record the new recipe, tool and
  stage provenance. All 19 GPU batches passed across 261 samples, with a
  peak sampled temperature of 66.8 degrees C.
- Fresh installations with both new recipes passed native validation for
  twelve layouts and 486 menu checks each. Upgraded a separate CPU v32
  installation to Real-ESRGAN v32, rolled back and restored it. Each step
  retained the synthetic profile marker and passed installation validation.
- All 63 prior recipe files are unchanged. No release or tag was created.
