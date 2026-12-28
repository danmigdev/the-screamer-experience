# #403 | Repair and removal instructions for a shared installation

## What needs correction

At `dd72efd` the local S2 guide describes cache repair after any failed
check. The GPU import requires two prepared folders and the CLI defaults
to CPU if the tier is omitted. The README explains how to add and remove
optional DLSS files in an extracted release. It leaves the effect of an
installed version switch on those files unclear.

## Approach

1. Check the command parser, setup and selection code against the existing
   recovery evidence. Keep the public S1 instructions separate from the
   private S2 setup commands.
2. Explain how to keep the selected S2 tier when repairing, what detaching
   preserves and where optional runtime files live. Include guidance for
   protecting a shared root and profiles.
3. Check changed links, option names, paths and whitespace. Record the
   results and the limits of the prior checks. Keep this documentation
   change independent of installation, runtime and release state.

## Evidence

The [S1 version manager](../../src/Installation.cpp) validates a rollback
target before switching the current and previous references. Setup copies
the engine and the listed notices. The optional libraries stay beside the
engine in the extracted release. The [package checks](20261227_220106_s2_package_recovery.md)
covered refused switches and reactivation while preserving twelve profile
files. An additional private check with invented installer inputs covered
all four combinations of the optional libraries present or absent in
two extracted releases. The installed roots contained none of those DLLs.

The [S2 installer](../../src/InstalledS2.inl) defaults to CPU, accepts
cached generation or matching prepared content for CPU and offline HD
and requires both prepared inputs for [GPU import](20261226_185154_s2_gpu_installer.md).
Detaching replaces only the S2 selection. The [mixed recovery check](20261227_233055_s2_mixed_recovery.md)
confirmed that S1 could finish interrupted staging, activate, roll back
and reactivate with both games' profiles and the detached files intact.

## Result

Updated the README and the S1 and S2 setup guides. A read-only check
confirmed all 11 added relative links, including six section anchors,
and matched 14 relevant option names and all three tier values to the
current parser. The project's local path checks on these four documents
and `git diff --check` passed.

No installation, library changes or game launches were performed.
This documents prior checks only. A clean machine, all supported prior
versions and candidate acceptance after #399 remain open.
