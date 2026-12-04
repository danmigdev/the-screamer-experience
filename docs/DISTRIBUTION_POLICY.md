# Distribution and local asset generation

Owner decision adopted 2026-12-02. This is a mandatory architecture and release constraint, not legal advice or a guarantee of legality. Enforcement described below is required future work unless separately verified; this document does not certify the current repository or demo for distribution.

## Distribution boundary

Distribute only reviewed, independently written engine/tool code and approved independently authored or appropriately licensed assets. Users supply their own lawfully obtained supported original-game files. Read those files locally and generate converted, repaired or enhanced game-derived assets on their machine.

Do not distribute original game files or game-derived outputs without separately documented permission covering that distribution. Do not treat free/non-commercial distribution, a private repository, a different file format or the word "patch" as an exemption. The project licence covers only material the project has authority to license.

This policy applies across the project. Implementation remains Screamer 1995 first; it does not unfreeze World, Screamer 2 or Rally.

## Separate development tools

Project Workshop is a separate development-tool project, not a Screamer game/project component. Its board application, web server, UI, launcher, tests, caches and backups must not appear in Screamer installers, updates or release payloads. Treat it as external development infrastructure even when it reads the Screamer roadmap.

Screamer roadmap and milestone records are project-owned development data, not game runtime content. Keep those records separate from the Workshop application and out of end-user packages. The general eligibility of independently written tools below applies only to reviewed product transformation/runtime tooling; it does not make every development utility a release component. Release assembly must use a positive component allowlist, never recursive copies of development checkouts or neighboring tool directories.

## Provenance classes

| Class | Default release treatment |
| --- | --- |
| Independently written code and transformation logic | Eligible after provenance and dependency-licence review. Embedded constants/data require review too. |
| Independently authored assets | Eligible after source, rights, branding and licence review. |
| Third-party licensed inputs | Eligible only within the documented licence/permission scope, with required notices. |
| Original-game inputs | User-supplied, local-only; excluded from release payloads. |
| Game-derived outputs | Local-only; excluded from release payloads absent specific permission. |
| Unknown or mixed provenance | Block release inclusion until resolved; separate independent inputs where possible. |

Repaired meshes, retextured or upscaled images, extracted audio and converted tracks do not become independent merely because they are modified or generated. Reconstructed/recreated assets require provenance review; recreating protected expression from references is not automatically independent work. Code embedding protected geometry, images or other data is not exempt because it is source code.

## Required technical flow

1. Install the approved engine, conversion tools, versioned transformation recipes and independently distributable inputs.
2. Ask the user to select their existing supported installation or media and acknowledge the lawful-copy requirement. Do not supply original-game downloads, credentials, decryption keys or DRM bypasses.
3. Validate required local files and supported versions using a manifest and hashes. Hash matches establish file identity/compatibility, not ownership or permission.
4. Parse inputs defensively. Never execute programs or scripts from game media. Extract archives into new isolated directories; isolate readers from untrusted import paths.
5. Keep original inputs unchanged. Write generated content into a separate local cache, never into the public source or release staging tree.
6. Record input identities, recipe/tool versions, relevant parameters, provenance class and output hashes in a local conversion manifest. Do not upload personal paths or local manifests automatically.
7. Validate the complete output before activating it. On failure retain the previous working cache; upgrades use versioned outputs and explicit activation/rollback.
8. Run original-game content from the validated local cache. Missing/unsupported input must produce an actionable error, not a download or a silent fallback to bundled copyrighted content.

Independently authored sample content may operate without the original game. Original-game-dependent content must not silently become part of that sample distribution.

## Transformation and patch rules

Prefer auditable conversion/repair code and independently distributable recipe inputs to opaque binary asset deltas. A patch is not presumed safe merely because it needs the original files: inspect its actual replacement payload and provenance. Do not encode original or derived assets in arrays, compressed blobs, fixtures or binary deltas to bypass the boundary.

Every game-derived enhancement intended for release must have a reproducible local generation path from supported user inputs plus distributable tools/inputs. A manually edited local candidate without such a path is a development result, not a releasable enhancement. It remains local until a permitted, reproducible delivery method is established.

Existing Shadow/S1 candidate bundles and recordings remain local evidence, not release packages. Preserve them; this policy does not authorize deletion or production replacement.

## Reverse-engineered behaviour (owner rule, 2026-12-02, project-wide)

Code produced by reverse engineering must not be reused. Analysis of the original executables (disassembly, traces, decompiled or transliterated routines) is used only to understand behaviour. The product's implementation is an independent adaptation, written in this project's own structure and style, so that it does not infringe copyright.

- The path is analysis notes, then a behavioural specification (rules, equations, units, thresholds, evidence addresses), then independently written code. Never transcribe original routines, their control flow, their data layouts or instruction sequences into product source, tests or fixtures.
- Disassembly excerpts and analysis scripts stay local under `work/`, marked as evidence. They are not committed as product code and never ship.
- Per-car and per-track parameters that the original reads from its data files are read at runtime from the user's own original files through the supported local generation and installation path. They are not embedded in source. Embedded behavioural constants found in the code must be listed in the specification with their evidence, and must be reviewed before use.
- Reviews of reimplemented systems check that the code expresses the specification in the project's own design, rather than mirroring the original's structure.
- This rule does not replace legal review. Release clearance remains a separate gate.
- Third-party reimplementations (owner decision, 2026-12-03): the GPL-3.0 decompilation-based reimplementation OpenScreamer (ItsDanik/openscreamer) may be read directly as a behavioural reference, including by the engineers who write the product code. A separate clean-room team is not required for it. Its code must not be copied, ported or translated line by line, and product code must not start from a copied version that is "modified later": the implementation is written in this project's own design. GPL-3.0 code is never added to the product.

## Ownership, privacy and access controls

Require a lawful copy and validate local compatibility. Do not describe checksums as proof of purchase. Do not collect receipts, identity documents, store passwords or account tokens for this baseline design. Any future authorised entitlement integration requires a separate privacy/security and legal review.

Do not implement DRM/access-control circumvention as part of this pipeline without a separate jurisdiction-specific legal assessment and explicit scope approval. Interoperability/reverse-engineering exceptions and modification rights require legal assessment; the architecture alone does not establish them.

## Release enforcement requirements

- Maintain an explicit release allowlist and per-component provenance/licence inventory; unknown provenance blocks inclusion.
- Build packages in a clean staging area. Do not recursively package a development checkout or trust .gitignore as the release boundary.
- Review source, embedded data, dependencies, fixtures, Git history and all release artifacts. File-extension bans and self-declared originality are supporting checks, not proof.
- Keep original/derived caches, media images, extracted audio, saves, private configuration, local manifests, recordings and development evidence out of automated publication.
- Owner decision, 2026-12-04: screenshots and short videos of the engine and of the original game may be published as evidence in pull requests and as illustrations of the project (for example the README's screenshots in `docs/images/`). They show the comparison only: never the game's files, extracted assets, generated packs or full recordings.
- Analysis tools for the original executables (loaders, disassemblers, emulators, string cross-references) stay local under `work/` with the other evidence; they are not part of the repository.
- Public CI uses synthetic or cleared independently authored fixtures. Private original-data acceptance must not upload its inputs, generated assets, screenshots or crash dumps automatically.
- Updates distribute approved code/recipes/independent inputs and regenerate derived outputs locally. Multiplayer, bug reporting and telemetry must not transfer derived assets automatically; this is a future release audit requirement, not authorization to resume frozen networking work.
- Preserve dependency notices and honour each component's licence. A technically accepted pack licence is not an automatic package-wide compatibility ruling.
- Treat screenshots, trailers, music, names, logos and real-world vehicle designs as separate rights-review items; local test evidence does not authorise promotional publication.

## Release gate and current status

Qualified legal review of the actual package and target jurisdictions remains required before public release. Seek written rights-holder permission where necessary, including separately controlled music/artwork rights. Ownership of an original game and a non-commercial licence do not replace that review.

The current hash-checked S1 configuration belongs to the single evolving TSE product; its M1 deployment remains pending. Its runtime/asset integrity checks do not prove lawful acquisition, code/asset provenance or release clearance. Importer completeness, automated provenance enforcement, clean packaging and legal acceptance remain unverified until their own tasks are completed.

Related documentation: [current version](CURRENT_VERSION.md), [independent content packs](CONTRIBUTING_CONTENT.md), [adoption plan](plans/20261202_004943_local_asset_distribution.md).
