# Pin S2 developer generation dependencies and cache identity (#349)

## Goal and observation

Phase 3.02 calls for versioned CPU and HD generation, stable inputs, explicit invalidation and safe recovery from interrupted work. The candidate developer exporters, input checks and output verification are separate scripts. This task covers the developer generation boundary. The packaged launcher, native installation, automatic generation and installed acceptance remain separate work.

## Design

Inspect the candidate generator entry points, local import closure, dependency pins, media and archive identities and validation reports. Add a new S2 recipe without touching old manifests. Derive cache keys from validated source, edition, actual recipe, prepared dependencies, build options and tier. Keep CPU outputs usable independently. Verify reusable output bytes and explicitly describe safe restart boundaries. Keep source data, generated files, media and local paths out of the repository.

## Verification

Use synthetic files and metadata for clean, warm, changed-input, partial, missing, stale and damaged outputs. Compare tool hashes against the integrated candidate offline. Use prior local evidence read-only. Do not generate any game content, launch the game, download dependencies or change a prior recipe. Record actual results and outstanding work below.

## Developer audit and recovery contract

The new lock is `tools/s2/recipes/developer_v1.json`. Its separate directory avoids the existing S1 packaging recipe glob. Add a new revision for changed dependencies. Keep the prior file immutable. There is no change to the packaged setup payload. Integrate the exact candidate from #347, #348 and #352 first. The developer command fails on the older S1-only checkout. The branch-only test skips its integrated lock check there.

- The lock includes the driver, toolchain, requirements and conservative transitive static Python imports under the archive, CPU export, offline HD and verification roots. Count conditional imports too. The dynamic runner's HD target is an explicit root. Check the prepared interpreter and installed distribution versions offline. The lock does not authenticate wheel files, compilers or drivers.
- Use #347 for source selection and #348 for the matching inventory CSV and bounded unpack. Supply a stable local edition identifier independently. Media selection alone has no approved edition label. Check every unpacked member by decoded size and SHA-256, with no compression, root path or CSV order in its identity. Do not mix in files from another installation. The snapshot contains digests and generated output names only.
- CPU uses the default car roster followed by the remaining team and model slots in archive order. Both rosters are emitted in the same layout export. Regenerate that layout together when a selected source, roster or recipe changes, an output is missing or its bytes differ. A key covers the game, edition, recipe, tier, lighting, layout, rosters, both track graphics archives, track data and shared car archives. Other layouts' archives are independent. Shared car changes invalidate every affected layout.
- Offline HD uses the exported scene and its corresponding indexed-colour source MLB with the existing CPU-bicubic mode and two workers. Its key also binds the parent CPU key and actual SCRM digest. Each roster independently requires the SCHD table, atlas, default CPU metadata and pane mask. An interrupted or changed pack can be rebuilt separately. Choose the CPU tier explicitly when HD is unavailable. GPU generation and automatic recovery remain unimplemented.
- Reject ambient optional surface, material and full-resolution overrides. The audit checks both rosters, SCRM structure and the #352 source and pack contracts. CPU files include both scenes, light data, lamp and surface metadata. Optional vegetation statistics and staging files are diagnostics, excluded from comparison. Race behaviour, gate evidence and installed readiness remain separate.
- Run the commands on a quiescent tree. Save only known-build references to a new file outside source and output. A failed audit returns nonzero and can preserve the successfully verified units. Never promote changed bytes by replacing their known-good reference. A subsequent comparison revalidates the files and reports which units require work. A damaged reference must be replaced with a trusted copy. The audit never deletes or overwrites outputs, initiates generation or establishes the provenance of an existing build on its own.

From the integrated candidate, using prepared dependencies and private paths:

```
python -B -I tools/s2/s2_generation.py
python -B -I tools/s2/s2_generation.py --edition ID --inventory INVENTORY.csv --data DATDIR --audit EXISTING_OUTPUT --tier offline-hd --save SNAPSHOT.json
python -B -I tools/s2/s2_generation.py --edition ID --inventory INVENTORY.csv --data DATDIR --audit EXISTING_OUTPUT --tier offline-hd --compare SNAPSHOT.json
python -B -I tools/test_s2_generation.py
```

## Evidence

Base `c8bc9ae`, Windows AMD64, CPython 3.12.6 and the pinned NumPy, Pillow and SciPy versions. The driver checked 69 integrated inputs plus its own hash. Using the read-only candidate via `--tools`, two audits of the existing private outputs reported 12 complete CPU layout units and 24 offline HD packs. The second pass matched the first normalized snapshot exactly with zero incomplete or changed units. The integrated lock test was exercised with its tool root redirected in memory to the candidate. The seven new tests, safe archive tests and dependency test passed together, 38 tests, zero skips. They cover an interrupted pack, missing second roster, changed bytes, changed source, invalid or duplicate inventory, environment and transitive pin changes.

The inputs and reference came from earlier local work. No clean generation, GPU launch, package build or installation was performed. Two clean builds, actual interruption, automatic fallback, detection of runtime-only dependencies and native installer integration remain open. No claims are made about the unresolved simulation failures recorded separately under #352 and #369.
