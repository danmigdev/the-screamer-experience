# FM chip choice for the no-CD music path

**Recommend [ymfm at 7c14828](https://github.com/aaronsgiles/ymfm/commit/7c14828549bcfc0fde5347aa32518eb25386d68b) for [#44](https://github.com/danmigdev/the-screamer-experience/issues/44).**
It supports both candidate chips, passed the existing C++17 compiler settings
and permits binary redistribution with the notices below. This review for
[#101](https://github.com/danmigdev/the-screamer-experience/issues/101)
adds no dependency.

The [inventory](S1_ORIGINAL_FLOW_INVENTORY.md) (A2, M5 and R15) calls for
the same song order and loops when CD audio is absent. Those observations
leave the chip mode open. Keep the song reader, instrument banks, timing and
voice allocation in the player. The chip receives timed register writes
and returns PCM. For ymfm, resample its [native output](https://github.com/aaronsgiles/ymfm/blob/7c14828549bcfc0fde5347aa32518eb25386d68b/README.md#clocking)
to the [48 kHz mixer](../src/Music.h). Keep the user's music local.

## Comparison on 21 December 2026

| Candidate and licence | Chip coverage and fidelity | Maintenance at the reviewed revision | MSVC x64 result and source size |
|---|---|---|---|
| [ymfm](https://github.com/aaronsgiles/ymfm/blob/7c14828549bcfc0fde5347aa32518eb25386d68b/README.md), [BSD-3-Clause](https://github.com/aaronsgiles/ymfm/blob/7c14828549bcfc0fde5347aa32518eb25386d68b/LICENSE) | Separate YM3812 (OPL2) and YMF262 (OPL3) cores. Upstream targets perceptual fidelity and omits full pipeline timing. | [10 Dec 2026](https://github.com/aaronsgiles/ymfm/commit/7c14828549bcfc0fde5347aa32518eb25386d68b), continued work on the shared OPL family. | C++17 passed. Nine files, 276,017 bytes. |
| [emu8950 1.2.5](https://github.com/digital-sound-antiques/emu8950/blob/994824869af571414e75f2f6c17421f9df8e3d20/emu8950.h#L170-L174), [MIT](https://github.com/digital-sound-antiques/emu8950/blob/994824869af571414e75f2f6c17421f9df8e3d20/LICENSE) | YM3812 supported, YMF262 absent. Recent corrections to rate conversion and bass drum output address specific errors. | [30 Nov 2026](https://github.com/digital-sound-antiques/emu8950/blob/994824869af571414e75f2f6c17421f9df8e3d20/CHANGELOG.md), multiple fixes in October and November. | Compiled `emu8950.c` and `emuadpcm.c` as C11 and linked a C++17 caller. Four files, 58,085 bytes. |
| [havOPL 0.1.0](https://github.com/Havoc7891/havOPL/blob/77b189e883f797bebe92f3f37c664e2775d33362/README.md), [MIT](https://github.com/Havoc7891/havOPL/blob/77b189e883f797bebe92f3f37c664e2775d33362/LICENSE) | OPL2 and OPL3. The [musical model](https://github.com/Havoc7891/havOPL/blob/77b189e883f797bebe92f3f37c664e2775d33362/docs/emulation.md) approximates percussion noise. | [8 Nov 2026](https://github.com/Havoc7891/havOPL/commit/77b189e883f797bebe92f3f37c664e2775d33362), initial release only. | C++17 failed on `std::span`. C++20 passed and would require a separate wrapper. Two files, 24,301 bytes. |

Sizes cover the unmodified compilation units and local headers used in each
test. [Synthetic tone checks](plans/20261221_213822_opl_comparison.md)
verified pitch, release and repeatability on MSVC 19.29. The comparison
does not establish hardware accuracy. Check the original's chip mode,
timing, percussion and loop boundaries before accepting the music path.

## Build and redistribution

1. Fetch the [pinned archive](https://codeload.github.com/aaronsgiles/ymfm/zip/7c14828549bcfc0fde5347aa32518eb25386d68b)
   at build time and verify it against the hash in the test plan. Compile
   `ymfm_opl.cpp`, `ymfm_adpcm.cpp` and `ymfm_pcm.cpp` as a static library.
   The OPL unit alone left unresolved symbols. Use the same runtime as
   [the engine](../build.bat) and keep its warning settings intact.
2. Build the library with `/Gy /Gw` and link with `/OPT:REF`. The
   [OPL file](https://github.com/aaronsgiles/ymfm/blob/7c14828549bcfc0fde5347aa32518eb25386d68b/src/ymfm_opl.cpp#L2186)
   also includes [presets for other chips](https://github.com/plgDavid/misc/wiki/Copyright-free-OPLL%28x%29-ROM-patches).
   These flags removed all four unused tables from the test executables.
   Recheck the release binary.
3. Both MIT candidates permit use, modification and distribution if their
   copyright and permission notices accompany copies or substantial portions.
   The selected BSD licence also permits modified and unmodified distribution.
   Preserve the copyright, conditions and disclaimer in source and deliver
   them with binaries. Promotion using the holder's or contributors' names
   requires prior written permission. None of these terms requires changing
   the project's [PolyForm Noncommercial licence](../LICENSE). Each library
   keeps its own terms.
4. On adoption, add the complete upstream `LICENSE` to the
   [ZIP allowlist](../tools/package_release.py) and [package tests](../tools/test_package_release.py).
   Keep the project's own licence and required notice. The
   [distribution policy](DISTRIBUTION_POLICY.md) still requires release review.

### Draft row for [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)

| Component | How it is used | Licence and terms |
|---|---|---|
| [ymfm (7c14828)](https://github.com/aaronsgiles/ymfm/tree/7c14828549bcfc0fde5347aa32518eb25386d68b) | Source builds fetch the pinned FM chip library and link it into `tse.exe` for music when CD audio is absent. | [BSD-3-Clause](https://github.com/aaronsgiles/ymfm/blob/7c14828549bcfc0fde5347aa32518eb25386d68b/LICENSE). The Windows ZIP includes the copyright, conditions and disclaimer in `licenses/ymfm/LICENSE`. Preserve them in source distributions. Endorsement requires prior written permission. |
