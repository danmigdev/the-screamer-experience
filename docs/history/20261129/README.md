# Historical resource guards

These scripts are preserved from the 2026-11-29 savepoint as historical source, not current operational defaults. In particular, the old CPU guard targets broad process names and a wider CPU affinity than the current task-scoped four-thread policy.

Do not start them automatically from the old handoff. Current generation uses the guarded process ownership/resource checks in `tools/s1_upscaler.py`; consolidation jobs use task-scoped observers and explicit BelowNormal/four-core limits. The current workflow is main-only incremental consolidation, no new tags, and one validated runnable step at a time.

The original script contents are retained for provenance. Moving them here does not change current runtime behaviour or authorize development of frozen projects.
