# Candidate review for #55 and #59

## Goal

Prepare draft release notes and check the actual local Windows archive for provenance, notices, privacy and consistency with the documented package boundary. Leave the release decision, signing, tag and publication with the maintainers.

## Baseline

The issues call for a final licence and content review, a known-differences list, evidence of #54 and #55, a release video and a passing tagged pipeline. A local candidate cannot establish all those conditions. Record the observed results separately from open decisions.

## Method

1. Read the distribution policy, notices, README, contributor guidelines, in-game wording, package builder and release workflow. Compare the candidate's music, setup and renderer dependencies against them.
2. Check the Windows archive provided by the integration build. Record its relative path, byte count and SHA-256. Inspect member paths, notice files, runtime inventory, text and executable strings for private material. Check for game payloads and local state.
3. Draft the player-facing changes and differences in `docs/RELEASE_CANDIDATE.md`. Record missing evidence and hand off findings for correction or maintainer review.

## Progress

The [release notes](../RELEASE_CANDIDATE.md) are ready for review. The first local binary scan found 12 absolute source paths and a debug-symbol path in the engine, plus a debug-symbol path in setup. These came from compile-time diagnostics and linker metadata. The integration owner has been notified. Do not distribute those preliminary binaries.

The [packager](../../tools/package_release.py) explicitly selects 11 files. [Setup](../../tools/build_generation_payload.py) separately limits its embedded archive to 63 generation modules and the CPU and Real-ESRGAN recipes. The source locks match revisions 105 and 104 respectively. The generated ZIP has deterministic timestamps. The package check must inspect both archives.

### Component inventory

| Component | Origin and release treatment | Evidence to retain |
|---|---|---|
| Project code, setup, shaders and generation logic | [PolyForm Noncommercial 1.0.0](../../LICENSE). The shader compiler is a Windows SDK build tool. | Two executables and the embedded generation payload. No PDB, loose game files, output packs or developer utilities. |
| FM playback | ymfm at `7c14828`, linked from verified source. BSD-3-Clause per [notices](../../THIRD_PARTY_NOTICES.md). | Preserve `licenses/ymfm/LICENSE`, including attribution and disclaimer. |
| Streamline and DLSS | SDK version 2.14.16. [Optional installer](../../tools/install-dlss.ps1) checks the pinned upstream ZIP before selecting four runtime DLLs. | Include the two Streamline licence and notice files and the DLSS licence. The four runtime DLLs are separate downloads. Review DLSS attribution and marks before public distribution. |
| Private generation runtime | Setup downloads Python 3.12.6, NumPy 2.5.5, Pillow 13.0.0 and SciPy 1.18.1 separately. | PSF, NumPy's component licences, MIT-CMU and BSD-3-Clause are listed in the [notices](../../THIRD_PARTY_NOTICES.md). Preserve the interpreter and wheel licence files. |
| Real-ESRGAN | Optional standalone Upscayl backend and Standard 4× model from Upscayl 2.15.0, plus Microsoft's OpenMP runtime. | The notices identify the backend as AGPLv3, the upstream Real-ESRGAN notice as BSD-3-Clause and the Microsoft runtime terms. No separate weight grant is assumed. These four files must remain outside the Windows ZIP. |
| Audio and video | CD, FM, effects and speech depend on local player files. New Songs scans a user folder, with a development folder fallback in [Music.cpp](../../src/Music.cpp). The [soundtrack experiment](20261129_061157_soundtrack.md) stays local. | No music, model weights, training inputs, generated songs, FFmpeg or generation models ship. Source-only music tools and optional FFmpeg have entries in the notices. The player supplies their own audio. |
| Network services | The source checkout includes an optional self-hosted lobby. The selected package excludes the service. | No hosted rendezvous service or lobby credentials ship. |

### Review boundaries

The [README](../../README.md) and [contributor guidelines](../../CONTRIBUTING.md) identify the project as unofficial, disclaim affiliation and endorsement, and acknowledge ownership of the original marks and NVIDIA trademarks. The initial selector described a fan project without an explicit non-affiliation notice. The updated [selector](../../src/MenuView.cpp) now describes the project as unofficial and disclaims affiliation and endorsement. The README now distinguishes supported multiplayer from the unavailable games.

Review the optional DLSS attribution requirements described in the bundled notices, including splash, credits and any applicable About view. This check alone cannot establish mark approval. The [distribution policy](../DISTRIBUTION_POLICY.md) calls for qualified review of the actual package and target jurisdictions before publication. Keep the candidate private pending that review and the maintainers' decisions on original-game differences and promotional footage.

### Archive check

Check the digest next to the ZIP and use Python's `zipfile` to validate CRCs, count duplicate and empty entries, and inspect extra fields and comments. Compare all members byte for byte to the release build and the explicit file mapping. Compare the four notice hashes to `NOTICES` in [the package test](../../tools/test_package_release.py). Reconstruct the inner archive from `generation_files()` and `generation_zip()`, verify it appears once in setup, and inspect its contents separately.

Scan outer and inner text, printable ASCII and UTF-16LE executable strings using the [repository privacy patterns](../../tools/test_no_local_paths.py). Check for the checkout directory, user home paths, short names in paths, contact details, private keys and access tokens. Review matches manually and retain upstream licence attributions. These checks cover visible data. They cannot establish rights to every embedded implementation detail.

The revised build uses relative source paths and symbol file names. A second scan found that MSVC still embedded one absolute header path. A specific diagnostic in the loading screen corrected that occurrence. The following build passed the path and token scans. The three address patterns found in the SDK files were two NVIDIA support contacts and an upstream copyright attribution, all in the pinned notices. No private contact information was found.

### Local candidate results

The 24 December QA package was built under `build/candidate`. The filename uses `v0.0.0` for local tests only. No tag, release upload or publication was performed.

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `work/candidate/the-screamer-experience-v0.0.0-win64.zip` | 4,556,625 | `e36ac94b285a962591bfb60c75889f8bcdfd9993b90541a74f4592fd92038867` |
| `bin/tse.exe` | 6,761,472 | `f3a6d9018b6b08cd364d62edd6a6a288d3c673f7c03a7b9ae5de57e3b86d883f` |
| `bin/tse-setup.exe` | 1,176,576 | `baafd95ffb74b57203f57387d4d15be7991ee9a8ffd082d05eed40540897d095` |
| Embedded setup ZIP | 590,107 | `af291b0be492eeacb34740ff4b8de11e3aaf5869cbbbd1a82219d60e5d6d1e5c` |

- The adjacent `SHA256SUMS.txt` matched. The ZIP contained exactly the 11 expected files, all nonempty and unique. CRC checks passed. There were no comments or extra fields. All files matched both their source or build inputs and the extracted `work/candidate/package` directory. All four licence and notice hashes matched.
- Setup included exactly one copy of the expected embedded ZIP. Its 65 entries passed CRC and source-lock checks. The two recipe identities and 63 modules matched the allowlist. No test programs, private settings, generation caches, original or converted game files, songs or screenshots were found in either archive.
- No local paths, private credentials or personal user data were identified by the final scan. Each executable stores only its PDB filename. The three upstream attribution and support matches described above remain intact. The binary contains the selector disclaimer. A RIFF signature in the engine matched the literal output labels in [the WAV writer](../../src/Wav.cpp), with a zero size and no audio stream.

The checks cover the identified QA files. Repeat them for any rebuilt or tagged package. Issue #55 remains subject to maintainer and rights review. Issue #59 also needs acceptance, video review, a tagged pipeline and publication decisions.

## Installed revision after network pose correction

| Private artifact | Bytes | SHA-256 |
|---|---:|---|
| `work/local/the-screamer-experience-v0.0.0-win64.zip` | 4,556,989 | `5601e4466ce27cb07e20a96241457a2dec90c172c9a6ec2b8ddff6e0f50237a6` |
| `bin/tse.exe` | 6,761,984 | `7e1eda10188f2284ea86e9d2db4836e7c97a096e5ac7bdb4932aef645807b24f` |
| `bin/tse-setup.exe` | 1,176,576 | `98f1124a775a0d22adfd9af7ed55f98753d843b479fef353bbd626bf7c67a7a6` |

The checksum, 11 unique members, archive CRC and extraction matched. All nine non-executable files matched the reviewed ZIP byte for byte. Both executables matched the new release build, contained only the base PDB names and passed the user-directory string checks. Setup embedded a single copy of the unchanged generation payload. After activation with local CPU v105 content, the native install check succeeded and the active runtime matched the engine digest above. Retain the previous local installation for rollback. No game files or review footage are part of the private ZIP.
