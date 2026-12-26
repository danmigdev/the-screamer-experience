# #349 offline clean-run comparison

## Goal and scope

Measure reproducibility of the existing pinned Screamer 2 development exporter using owner-provided local inputs. This is a private validation task. It does not change the pinned tools, import content, invoke the original program or assert packaged application readiness.

## Procedure

- Inspect the development commands, pinned tools, available dependencies and earlier timing measurements before choosing a bounded subset.
- Use fresh independent roots under ignored `work/clean-p1`. Record tool, dependency, source and quality identities and compare relative paths and file digests. Keep private manifests and derived outputs inside these roots.
- Exercise offline CPU generation twice, warm reuse and isolated invalidation or recovery where supported. Check offline enhancement and interrupted recovery if the prepared dependencies permit. Record exactly what runs and which checks remain open.
- Limit active generation workers to four and additional storage to 25 GiB. Never alter earlier evidence, input files or installed tools.

## Reproduction

The integrated tools in `work/s2-p0` are on base `c8bc9ae`. Use the prepared Windows AMD64 CPython 3.12.6 environment with NumPy 2.5.5, Pillow 13.0.0 and SciPy 1.18.1. The developer checker verified its driver and 69 pinned tool inputs against recipe identity `f402d4ba045df5da6815d512e5643838ed602492e30c9475b7a648f9ef63c9f6`. Use the existing #348 decoded member inventory and matching unpack. The local comparison label `local-validation` matches the earlier snapshot. It does not certify an edition.

Run the following with the pinned Python and integrated tool paths. Use a fresh output directory for each run, absolute arguments resolved locally and no imported site preferences. Use the same input paths for both. The two-layout sample is MAP7 by day and MAP1 at night. TRACK is the unsuffixed track identifier. Append `--night` only for night. SCENE is the corresponding `S2<TRACK>D.scrm` or `S2<TRACK>N.scrm`. REMAINING is a comma-separated list of team.model slots in archive order, including the bonus models and excluding `s2_cars.DEFAULT_CARS`, as in `s2_generation.audit`. Run the HD step on both SCENE and its `_cars2.scrm` sibling. MLB is `<TRACK>.MLB` inside `s2_track.gfx_dir(DATDIR, TRACK, night, 1)`.

```
python -I -B tools/s2/s2_generation.py
python -I -B -u tools/s2/s2_export.py DATDIR TRACK SCENE --cars2 REMAINING
python -I -B -u tools/s2/run_tool.py hd_textures.py SCENE --cpu-upscale --jobs 2 --mlb MLB
python -I -B tools/s2/s2_generation.py --edition local-validation --inventory CSV --data DATDIR --audit RUN --tier offline-hd --save SNAPSHOT
```

Set OMP, OpenBLAS, MKL and NumExpr thread counts to one. The checker enumerates all layouts, so a subset audit must exit nonzero. Verify that every failure is an intentionally omitted layout. Compare the canonical snapshots, check membership explicitly and compare each covered unit against its counterpart in the earlier full reference. For a warm audit replace `--save` by `--compare`.

## Evidence

The four independent CPU commands and eight offline HD commands all returned zero. Elapsed time per CPU command was about 49 seconds for daytime and 191 seconds for nighttime. HD took 18 to 26 seconds per roster. Four generation workers or fewer were active at once, counting both workers in each HD job. The private evidence consumed less than 1 GiB.

| Check | Expected | Observed |
|---|---|---|
| Two clean CPU outputs | Two matching layout units | Both snapshots were byte-identical across ten files, including both rosters for each layout |
| Two clean offline HD outputs | Four matching HD packs plus both CPU units | Both snapshots were byte-identical across all 26 required files. Each covered unit also matched the prior complete reference. The eight staging files and one optional diagnostic outside the manifest also matched |
| Repeat audits | No changes to the subset | Zero changed units on each tier. Output sizes and timestamps stayed fixed. All six audits returned 1 for exactly ten deliberately omitted layout units, with no other failures |
| Stop offline HD during write | Completed sibling and CPU remain valid | In an independent copy of the clean daytime CPU files and first HD pack, terminate the second HD exporter after the SCHD table appears. The audit rejected the partial pack with missing material metadata. The first HD pack and CPU passed. A CPU-only audit still passed for the layout |
| Manual restart | Rebuild only the interrupted pack | Repeating the same second-roster HD command returned zero. Both HD packs and the CPU unit matched the reference. All 13 files matched the clean layout byte for byte |
| Stale inventory | Reject the untrusted input | All 1,904 decoded members passed the original inventory. Altering one digest in a private CSV copy caused rejection of the corresponding member |
| Key isolation | Recompute only dependent keys | Recomputed all 36 prior unit keys. Changing one digest in memory for the sampled daytime track data or nighttime graphics changed exactly one CPU key and its two HD keys per trial. Changing a shared car digest changed all 36 keys |

The private evidence is in ignored `work/clean-p1`. The two independent outputs are `A` and `B`, with canonical CPU and offline HD snapshots beside them. `matches.json` records snapshot identities. `stopped.json`, `interrupted.json`, `fallback.json` and `recovered.json` cover the independent recovery trial in `C`. `source-check.json` records the input checks. The recipe and earlier evidence were unchanged. No nondeterminism was observed in the sampled output files.

This checks the direct developer exporters and manual recovery only. The warm check revalidated existing files. The changed-source check modified metadata only. The checks did not generate the other ten layouts from scratch, edit actual source bytes, test the new runner's automatic reuse or publication, run GPU enhancement or test the packaged application. No network downloads, original executable, audio playback or game launch were needed.
