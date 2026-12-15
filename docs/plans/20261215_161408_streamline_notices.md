# Windows distribution of Streamline notices and optional DLSS

## Goal and scope

Address the Streamline part of #55 for the Windows package. First include the upstream notices,
then move the four production DLLs to an optional installation from NVIDIA. Keep the existing
v0.2.0 engine, game behaviour, startup path and source tag. Leave the broader review in #55 open.

## Observations

The initial v0.2.0 draft contains ten files. It includes the four DLLs and the DLSS terms but omits
the two SDK notices. The engine already checks for a sibling interposer and can start without it.
The existing build fetches Streamline 2.14.16 by archive digest. No original-game measurements
are needed for packaging.

## Design

- Use an explicit Windows ZIP file list and preserve the two upstream documents under
  `licenses/nvidia-streamline/` along with the existing DLSS licence.
- Keep DLLs out of the default ZIP. Document a player-initiated installation from NVIDIA's
  pinned archive for compatible hardware. Keep source builds unchanged.
- Use the tested executable from the tagged draft for the first corrected package. Rebuild the
  checksum file, verify the uploaded assets, and keep publication subject to the distribution policy.

## Tests and evidence

- The notices-only check preserved all ten original entries byte for byte and added two files
  identical to NVIDIA's archive. The final package has nine files, including all three licence
  documents and an opt-in PowerShell installer. It excludes all DLLs.
- The Windows draft downloaded from GitHub matches the local ZIP and its checksum file.
  SHA-256 is `1f71ca6312e4f0256af0b77084f8db294ed0175ee4bb13b84cdda289e2322bfa`.
  The executable is byte-identical to the tagged build. Its SHA-256 is
  `861a6aab9809dde2ced7b099c44caf6cc89b3de4578260346ddbba7aa5f92d1c`.
- Both the online and offline installations produced the four original DLLs byte for byte.
  Synthetic tests rejected a wrong digest and protected existing files. The packaged engine
  passed both CC0 checks and 64 setup and installation tests. It rendered 90 setup frames at
  native resolution without DLLs and 90 in DLSS Quality after installation.
- Release build and all 11 native suites passed. All 555 Python tests passed with local content,
  with 34 skipped in the run without content. All 16 menu scripts passed 871 checks.
- All 11 headless comparisons matched the pre-change build. Excluding only elapsed wall time,
  the classic trace SHA-256 is `80b8afad63df8367ec17b6cf43257ec44ad8ff4925589e267fb9af314e433485`.
  The finish/replay race log is byte-identical, SHA-256
  `ae952814005b35958d2eac2f1d6515e0b4ae732c4b3a299f80e3de068a348567`.
  The C and D runs retain the same nonzero exits on both builds as in #158.
