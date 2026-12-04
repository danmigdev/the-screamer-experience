# Roadmap and local Kanban

Created 2026-12-01 15:36:04, requested in parallel with the Shadow interior task.

## Goal

One central, usable visual board and a complete feature roadmap, backed by durable local files rather than a static mock-up. No external publication of project data.

**Mantra:** finish Screamer 1995 first. Screamer World, Screamer 2 and Screamer Rally remain frozen at their existing development state. Keep frozen work visible without reactivating it.

## Plan

1. [x] Audit existing plans/TODO/source evidence into a feature inventory with honest confidence, verification and installation state.
2. [x] Build a dependency-free local Kanban app reading/writing one versioned JSON source of truth; support filters, card details, editing and status moves, including mobile/keyboard use.
3. [x] Validate state persistence, conflict handling, frozen-project protections and safe local evidence access; inspect the interface and launch it for the user.
4. [x] Document launch/update workflow and keep the active Shadow tasks accurately represented. Do not mark historical plans as freshly verified.

## Files and ownership

- Roadmap agent: `docs/roadmap/ROADMAP.md`, `docs/roadmap/features.json` only, in `wt/experience`.
- Board agent: `tools/project_board/` only, in `wt/experience`; consumes the agreed schema and must not overwrite the roadmap agent's data.
- Main continues the Shadow interior, reviews results, updates this plan and handles the final launch.

## Requirements

- Bind to 127.0.0.1 only; no external services, uploads, credentials or new package dependencies.
- JSON state uses revisions and atomic writes; edits survive browser/server restarts. Browser storage is only for per-viewer UI preferences.
- Stages: Backlog, Ready, In Progress, Verification, Done, Frozen. Verification and deployment are separate fields; tested candidates are not installed work.
- Each card has project, priority, milestone, acceptance criteria, next action, blockers, evidence and confidence. Preserve uncertainty and tag proposals as proposals.
- Frozen projects cannot move into active stages. A card cannot be Done while verification or required deployment is incomplete.
- Evidence links must be local and safely constrained to project documentation/output roots, never arbitrary filesystem or secret access.
- Keep unrelated dirty changes intact. No commits/merges. At most four CPU threads per job, BelowNormal. Board work does not use GPU or conflict with engine tests.

## Progress

- Scope chosen: local web app plus versioned JSON, not a hosted artifact. Two independent tasks audit the roadmap and implement the board while the Shadow interior work continues.
- Roadmap audit completed: `docs/roadmap/features.json` contains 48 cards (45 S1 + three frozen-project preservation overviews), six milestone groups, explicit verification/deployment/confidence and 149 existing local evidence paths. The audit validated IDs, enums, dependency DAG, freeze and Done rules. `ROADMAP.md` explains ordering and JSON ownership, not a duplicate live-status table. Main reviewed the policy, milestone ordering and active Shadow cards. Initial canonical revision remains 1 until the board agent's read-only final check is complete.
- Board implementation completed under `tools/project_board/`: 21 server/real-HTTP tests passed; isolated GPU-disabled Edge desktop/mobile checks covered editing, filters, keyboard focus, freeze/Done gates, persistence, conflicts and recovery using temporary data. Main reviewed source boundaries and screenshots, confirmed live HTTP 200 for the real board and HTTP 206 for video evidence, then launched/opened http://127.0.0.1:8765/ (task bxir7bbqr). The server remains running; no external publication occurred. Detailed acceptance is `docs/roadmap/board_validation.json`.
- Subsequent user-requested backlog additions are persisted through the revision-checked API: cockpit skill S1-046; one car card each S1-047..S1-053 for Shadow, Tiger, Hammer, Rising Sun, Panther, Yankee and Bullet; mirror skill S1-054/P2. S1-006 is their coordination parent. Existing drift card S1-024 is Backlog/P2 with original-game fidelity as its acceptance requirement. All remain queued, not started; the user explicitly kept the Shadow cockpit as the current priority.
- Latest board checkpoint: revision16, 57 cards. S1-003 now records the verified r11 cockpit candidate and reviewed day/night videos, but remains in Verification with deployment=candidate. Production installation and owner visual acceptance are not implied. The other three projects remain frozen. Launcher and canonical data locations are saved in the project memory reference `project-kanban.md`.
