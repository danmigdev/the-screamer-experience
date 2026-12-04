# Resume consolidation with a separate Project Workshop

Created 2026-12-02 18:20:38. Owner resumed work after the terrain checkpoint and clarified that Project Workshop is a separate development tool, not a Screamer project or release component.

## Boundaries

- Preserve the tested main checkpoint ebc3915 and the selected runnable C1 installation until successor gates pass. No tags, pushes, blanket merges or destructive resets.
- Project Workshop currently lives in wt/experience/tools/project_board. Its application source must remain outside Screamer product integration and release payloads. Screamer roadmap data is project-owned data, not a shipped game feature.
- Prepare a separate local tool directory without changing the running server or live roadmap. Make the tool's project/data roots explicit. Test with temporary fixtures before migrating the live process. Preserve the current board revision, backups and evidence confinement; no direct edits to live JSON.
- Continue single-player waterfalls/animation integration one dependency-complete, tested step at a time. ALL multiplayer (LAN and online) is frozen by the owner's subsequent clarification; do not integrate/test/activate it. Then account for both dirty working copies, separating Workshop source from Screamer changes.
- Previous exact-target gated cleanup authorization remains conditional on tested main ancestry, clean source and verified preservation for waterfalls/online. Do not remove the experience worktree while the board depends on it. Do not delete primary sc, which holds shared data and Git metadata.

## Steps

1. [x] Verify clean main/staging at ebc3915; identify Workshop source and live-data dependencies.
2. [x] Record Workshop exclusion in main (ac563ae); prepare standalone <board> with explicit project/data/evidence roots, 31 passing backend tests and JS syntax checks. Verify identical board/UI on port 8766, then switch the existing port 8765 to the standalone tool. Revision 52 and data hash remain unchanged. Current server task bu9ki3mmp; legacy b12g6cqw7 and preview bq00g6eo7 stopped. Original app copy is preserved pending source reconciliation, not integrated into Screamer.
3. [x] Promoted waterfall/animation source as 966be20 after clean native build, final 277 single-player regressions, 20 native animation checks, unchanged fresh default Real-ESRGAN payloads and three inspected native recordings. Stable content defaults remain explicit opt-outs pending separate content acceptance; selected C1 installation unchanged.
4. [ ] Preserve ALL MULTIPLAYER as frozen work, including LAN and online. Owner broadened the freeze explicitly: no multiplayer-specific development, integration/testing, network sessions, service startup, deployment or activation. Existing multiplayer code already in main stays preserved; ordinary whole-engine builds are not a resumption of multiplayer work. Retain the distinct online branch/worktree until a later source-accounting decision preserves it without pretending it is an accepted product feature; do not delete it to achieve a cosmetic main-only count.
5. [ ] Reconcile dirty source/documents; migrate project-owned roadmap and standalone tool safely; finish branch/worktree cleanup after gates.
6. [ ] Verify preservation, runnable main, release boundaries and canonical checkout; report remaining milestone limitations honestly.

## Latest completed checkpoint

Main and detached staging are clean at 966be20. Waterfall/animation integration and its gated cleanup completed. Forty-three branch refs retired from the original 47; four heads remain: main, feat/local-install-updates, feat/experience-2027 and frozen feat/online. Forty-one duplicate source worktrees were removed with complete relocation/hash-verification ledgers; historical tags are unchanged. The two dirty working copies remain preserved and are not ready for wholesale retirement.

Final C5 tests: 277, zero failures/errors/skips; native animation checks: 20. Native runtime SHA256 796505e74ac4c434ce78729541f137bb93087c6b9dcc03a9ff720cc66f42dcbf. Fresh Real-ESRGAN v4 generation (c5r4_generation) matches all ten accepted payload files and preserves originals. Recipe SHA256 a5c42b9a77fd116a3b913536a20bd6f7a8e002c79512eb808b87459217e26a44; receipt b63aece4d4b93d8691eb639c70d5a4ac7a416acb8ff15d8ef73a55a96fb2e522. Current CPU alternative v5 remains explicit only.

Native installed menu/race/relaunch/integrity and all three sequential single-player recordings passed; 1/7/13-second samples inspected in c5_visual_contact_sheet.png, with the flag 13-second frame additionally read at full resolution. Videos: 20261202_191946_consolidation_c5r3.mp4, 20261202_192110_consolidation_c5_water.mp4, 20261202_192146_consolidation_c5_flag.mp4. Bounded integration only, not full M1/visual/performance/owner acceptance.

Selected ../TSE/tse.exe remains runnable-c1-20261202 and its install-check passes. Newer accepted source increments have isolated runtime acceptance installations; no silent working-version replacement occurred. No multiplayer development/tests/sessions/deployment were performed. Workshop is live from its separate Desktop/project-workshop application; roadmap remains at experience/docs/roadmap, revision 52, unchanged by relocation.

Resource observer bwgxhu2na is stopped at this checkpoint; build/GPU/agent jobs completed. Keep standalone Workshop task bu9ki3mmp running. No integration is pending in staging. Remaining work is S1-only reconciliation of dirty source/docs and safe canonical project-data/checkout migration. Mixed frozen World/S2/Rally/multiplayer work and private configuration must remain preserved, not blanket-merged or deleted. Main-only consolidation is not complete.

## Earlier execution details (superseded where noted above)

- Main is ac563ae (tested terrain checkpoint plus Workshop release-boundary documentation). Waterfall/animation merge remains uncommitted in detached staging; no online/multiplayer integration has started.
- C5 first compile exposed a changed water-lighting shader signature; reconciled it with the original-plane-normal contract. C5r2 compiled but one CPU-HD test still mocked the older three-value loader interface. Updated that fixture and the real surface/terrain classification callers, added cross-tool tests, and C5r3 builds/passes 275 single-player regressions. Native animation contract checks pass 20 cases.
- Stable profile revisions in preparation: Real-ESRGAN v4 / explicit CPU v5, 39 source locks; --no-waterfalls and --no-anim retain accepted content until separate acceptance. Historical recipe files remain unchanged.
- First C5 generation check stopped safely because RustDesk was active. Owner explicitly chose Allow verified desktop context. The exact C:/Program Files/RustDesk/RustDesk.exe has valid PURSLANE signature and SHA256 34170d41670e8c3f8824d8c3cd7de5388cc547205fe696021bde528933b3c21d. Added path-and-hash-specific desktop classification, not a basename-wide allowance; altered binaries, other paths and unknown compute jobs stay blocked. All resource limits/one-compute-job rule remain. No process was terminated and no CPU fallback used.
- Candidate locks updated only for the uncommitted C5 revision after those verified fixes: Real a5c42b9a77fd116a3b913536a20bd6f7a8e002c79512eb808b87459217e26a44; CPU 3b7401d0c0e4d3fb0163be2fa56668c1edbf078b909184327ec5eb356f60da46. Final regression rerun pending (bj2fa2itw).
- Resource observer restarted as bwgxhu2na. Standalone Workshop server is bu9ki3mmp at the unchanged 8765 URL, using original experience roadmap revision 52. Never restart duplicate servers.

Prior execution evidence remains under work/agent_consolidation/20261202_124352. The earlier pause is superseded by the owner's explicit instruction to proceed; its historical notes remain intact.
