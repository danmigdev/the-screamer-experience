# Contributing to The Screamer Experience

Thank you for wanting to help. Please read this whole page before you start: the project has a few
rules that are not negotiable, because they keep it alive.

## 1. Manifesto

Screamer (Graffiti / Virgin Interactive, 1995) is one of the great arcade racers of the PC's DOS era.
The Screamer Experience preserves it **entirely** and runs it on a modern engine: Direct3D 12, ray
tracing, DLSS, HD content and widescreen. Everything is kept, from the intro and the attract race to
the menus, every game mode, the records and the replays. It runs on the files of your own copy of
the game.

We do not reinterpret Screamer; we present it. The original's structure, flow, timing and rules stay
as they were. The engine changes how it looks and runs, never what it is.

- **The original first.** Every screen, timing and rule is measured on the original game and
  reproduced. When ours differs, that is a bug or a documented decision, never a quiet "improvement".
- **Your copy, your content.** No game files are in this repository. HD textures, models, sounds and
  every other game-derived piece are generated on the user's machine from their own original files.
  Nothing original or generated is committed or shared as part of the project.
- **Clean room.** We measure and describe how the original behaves, and write our own code from that
  description. We never copy, port or translate disassembled or decompiled code, or code from other
  reimplementations (section 4).
- **Evidence, not claims.** A change is done when it is shown: tests, a side-by-side comparison with
  the original, and a short video for milestones.
- **One product, small validated steps.** There is one product, `tse.exe`. Every change is a small
  increment that builds, runs and passes the full test suite; what must not change is proven unchanged.
- **No silent quality downgrade.** A faster or simpler path never replaces the intended quality
  without saying so. Fallbacks are explicit and visible.
- **Respect** for the rights holders of Screamer, the authors of the tools we use, other
  preservation projects and each other.

**Screamer (1995) first.** Screamer 2, Screamer Rally and the wider "World" mode are frozen until the
first game is complete.

## 2. Getting started

### What you need

- Windows 10 or 11, 64-bit.
- Visual Studio 2022 with "Desktop development with C++" and a current Windows SDK (it provides `dxc`).
- **Minimum:** Windows 10 or 11 (64-bit), a DirectX 12 graphics card with 4 GB of video memory, about 2 GB of
  free disk space. **Recommended:** an NVIDIA RTX card: ray tracing and DLSS are used where the card supports them.
- Python 3.12 for the tools and the tests (`numpy`, `pillow`, `scipy`; the exact versions are pinned
  in `tools/recipes/`).
- For the full game: **your own copy of Screamer (1995)**. The goal is to accept any edition on a best-effort basis,
  with clear warnings when something does not match; today the generator recognises the GOG release, and support
  for the others is being added.

### Build

```
build.bat release
```

The first build downloads the pinned NVIDIA Streamline SDK into `third_party/` by itself.

### Generate your content (needs your copy)

The local generation reads your original archives and writes the HD content (Real-ESRGAN on the GPU
by default; the CPU path must be chosen explicitly). The installer checks the result and `tse.exe`
runs the game from it. See [docs/LOCAL_GENERATION.md](docs/LOCAL_GENERATION.md) and
[docs/INSTALLATION.md](docs/INSTALLATION.md).

### No copy of the game? You can still help

The engine builds and most tests run on invented data, without any game file: the native tests
(`tools\test_*.bat`) and the Python test modules. Renderer, tooling, tests, CI and documentation work
all fit here.

## 3. How we work

- **The board.** Work is tracked as issues on the GitHub Project (Backlog, Ready, In progress,
  Verification, Done), grouped by milestone; the frozen games carry the *frozen* label. Look for
  *good first issue*, *help wanted* and *agent-ready* (section 10).
- **Claim before you start.** Comment on the issue, so that two people do not do the same work.
- **Plan first for anything significant.** Add `docs/plans/YYYYMMDD_HHMMSS_short_name.md` with the
  goal, the measured behaviour, the design, the tests and the evidence; keep it updated.
- **Every change goes through a branch and a pull request.** Branch from `main`, one topic per pull
  request, never mix refactoring with behaviour changes. Nobody pushes to `main` directly.
- **Tests decide.** The test pipeline runs on every pull request that changes code. A pull request is merged
  into `main` only when the tests pass and a maintainer has reviewed it. A pull request that changes only
  documentation (Markdown files, `docs/`, the licence, the templates) skips the build and the tests.
- **Maintainers.** The project's owner reviews and merges at first. Contributors who show steady, careful work
  can become co-maintainers, who review and merge too. This is a volunteer project: we answer as soon as we can.
- **Releases are built on purpose.** Merging does not build a release. When the maintainers publish a
  new version, they tag it (`vX.Y.Z`); the release pipeline runs the tests again and, only if they
  pass, builds the release.
- **Fidelity work starts on the original.** Measure first, write the behaviour in the plan (rules,
  timings, units, how you measured), then implement.
- **Repository-relative paths only** in code and documents, never a personal path such as
  `C:\Users\<name>\...`. A test (`tools/test_no_local_paths.py`) checks this, and personal e-mail
  addresses and secrets too.
- **Talk on GitHub.** Issues are for work; GitHub Discussions is for questions, ideas and help.
- **English** for everything: code, commits, issues, pull requests and Discussions, so that everyone can follow.

## 4. The clean-room rule

This is the project's most important rule. Breaking it can put the whole project at risk.

| Allowed | Not allowed |
|---|---|
| Observing the original running (in DOSBox, on your own copy): timings, positions, sounds, values read at run time. | Copying, porting or translating disassembled or decompiled routines, their control flow, data layouts or instruction sequences into code, tests or fixtures. |
| Reading the original's data files (your own copy) through our tools, at run time or during local generation. | Embedding values from those data files (per-track or per-car numbers, texts, names) in source, comments, tests or fixtures. Tests use invented data. |
| Reading other reimplementations' documentation and code (for example OpenScreamer, GPL-3.0) to understand behaviour. | Copying or translating their code, or starting from a copy that is "changed later". No GPL code enters this project. |
| Writing a behavioural specification: rules, equations, units, thresholds, and how each was measured. | Committing disassembly listings, analysis tools or dumps, memory snapshots. These stay on your machine. |

A constant that exists only inside the original program (a measured timing, for example) may be
used; list it in the plan with its evidence.

## 5. What never goes in the repository

- Original game files, or anything extracted or generated from them: textures, models, sounds, music,
  texts, HD content, generated packs.
- Disassembly, decompiled code, analysis tools for the original executables, memory dumps, DOSBox
  captures.
- Binaries and build outputs (the screenshots in `docs/images/` are the only images).
- Secrets, tokens, personal data, personal paths.
- Assets of unclear origin. Anything third-party needs its licence checked and an entry in
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## 6. Evidence

- **Tests.** New behaviour comes with tests, written with invented data. The full suite stays green.
- **Unchanged where promised.** When a change must not affect a race, the headless race trace and step
  log stay byte-identical; say so in the pull request with the hashes.
- **Side by side with the original.** Fidelity changes compare ours with the original at the same
  moment and camera: positions, timings, colours, sounds. Give the numbers as well as the pictures.
- **Pictures and videos.** You may post screenshots and short videos of both our engine and the
  original game, side by side, in pull requests. Keep them to what the comparison needs: short clips
  and the relevant frames, never the game's files or full recordings.
- **A 15-second video** for every milestone-sized change.

## 7. Pull request checklist

- [ ] `build.bat release` succeeds.
- [ ] The native tests and the Python tests pass (with your own copy, the menu scripts too).
- [ ] Races that must stay unchanged are byte-identical (hashes in the description), or the change is explained.
- [ ] For fidelity work, the original's behaviour is measured and described in the plan, with how it was measured.
- [ ] The plan document is created or updated.
- [ ] No original or derived game data, no binaries, no secrets, no personal paths.
- [ ] Clean room: nothing copied, ported or translated from disassembly, decompiled code or other reimplementations.
- [ ] Every commit is signed off (`git commit -s`).
- [ ] For milestone-sized changes, the 15-second video is linked.

## 8. Licence, trademarks, sign-off

**Licence.** The project's code is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE):
use, change and share it freely for any non-commercial purpose (personal use, study, research, hobby
projects, and use by charities, schools and public bodies). Commercial use is not allowed. By
contributing, you license your contribution under the same terms. Third-party components keep their
own licences.

**Trademarks.** The Screamer Experience is an unofficial fan project, not affiliated with or endorsed
by the rights holders of Screamer. "Screamer" and the original logos belong to their respective owners.
NVIDIA, RTX and DLSS are trademarks of NVIDIA Corporation.

**Sign-off (Developer Certificate of Origin).** Every commit carries a
`Signed-off-by: Your Name <email>` line (`git commit -s`). With it you certify that you wrote the
change, or otherwise have the right to submit it under the project's licence, as described in the
[Developer Certificate of Origin 1.1](https://developercertificate.org/).

## 9. Code of conduct

We follow the [Contributor Covenant 2.1](CODE_OF_CONDUCT.md): be welcoming, be patient, assume good
faith, criticise ideas and not people. Harassment is not tolerated.

## 10. AI-assisted contributions

Using AI coding assistants is welcome: much of this project was built that way. The rules are the
same for code written by hand or with an assistant, and you are responsible for what you submit.

- **Your agent reads [AGENTS.md](AGENTS.md)** (and Claude Code also reads `CLAUDE.md`, which points
  to it): the project's rules in a form an assistant can follow. Make sure yours loads it.
- **Start from `agent-ready` issues.** They carry the goal, the files involved, the acceptance
  criteria and the tests that must pass, so an agent can work from them directly.
- **Standard procedures.** Repeated tasks have written procedures in [docs/agents/](docs/agents/README.md),
  for example rebuilding a car, its cockpit and its mirrors. Point your assistant to the one that fits.
- **The clean-room rule covers prompts too.** Never give an assistant disassembled or decompiled code,
  or another project's code (OpenScreamer included), to translate or "rewrite". Give it the
  behavioural description instead.
- **No game data in prompts that end up in the repository**, and no values copied from the game's
  data files into code or tests.
- **Review before you submit.** Read the diff, run the build and the tests, and check the evidence
  yourself. The test pipeline is the gate, not a substitute for your own check.
- **Sign-off is human.** The `Signed-off-by` line is yours: you certify the contribution. Mark the
  assistant's help with a `Co-Authored-By:` line naming it.
- **Keep pull requests small**, one issue each. A large AI-generated pull request is hard to review
  and will be asked to be split.
