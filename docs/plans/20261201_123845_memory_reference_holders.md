# Retained process memory investigation

Created 2026-12-01 12:38:45.

## Scope and safeguards

Continue the user's read-only RAM investigation. Identify whether a safely restartable application or component retains exited process resources. No process termination, handle closure in another process, cache clearing, service/driver restart, debugger attachment, tracing configuration, privilege escalation, or Windows setting changes. WSL shutdown was separately authorized earlier and does not authorize more shutdowns. Keep snapshots and reports local; public research uses generic queries only. Vehicle work remains paused.

Diagnostic scripts may open query-only process handles and close only handles they opened. Run Python isolated, BelowNormal, with no more than four CPU cores; no GPU jobs. Preserve existing dirty code and the original RAMMap snapshot.

## Plan

1. [x] Validate the saved snapshot against all 128 category/state counters.
2. [x] Verify a small representative set of retained records is actually exited, rather than queued/running work; compare with current process/object counts.
3. [x] Inventory exposed reference-holder types and relevant owners, without duplicating or closing foreign handles; document attribution limits.
4. [x] Correlate findings with documented Windows object lifetimes; document the attribution boundary and require separate approval for deeper diagnostics or cleanup. No retaining component or safe bulk-release mechanism was identified.

## Established evidence

- Saved snapshot: `work/memory_rammap_20261201_114227/REDCLOUD-PC.RMP` (unchanged).
- Validated report: `work/memory_rammap_20261201_114227/page_attribution_validated.json`.
- 16,483,831 PFN records; all 128 saved counters match exactly after removing a speculative private/key-zero category remap.
- Active page tables: 15.6802 GiB; 4,092,695 of 4,110,462 pages match ProcessList keys.
- Active category 12 (RAMMap "Unused"): 17.2971 GiB. All 4,534,329 pages have overlay values matching ProcessList keys. This is a correlation, not yet a documented interpretation of that category or identification of its reference holder.
- 526,963 saved process records, 526,683 with empty private PFN lists. Empty PFNs alone do not prove termination.
- At 12:38:45: 307 live processes, 528,863 process objects, 8,231 thread objects, 1,098,165 event objects, 7.542 GiB available. Accumulation continues.
- Previous extended handle snapshot had about 9,212 process handles, far below the process-object total. Redacted kernel pointers cannot be used for ownership attribution.
- Closing an application is not proven to release the large accumulation. A kernel reference leak may require a reboot if its owner cannot safely release resources.

## Live reference checks

- Script: `work/memory_analysis_tools/reference_holders.py`; report: `work/memory_rammap_20261201_114227/reference_holders_20261201_123845.json`.
- Query-only native APIs and Toolhelp: 310 live processes, 529,013 Process objects, 9,520 reported Process handles. All 155,050 exposed handle entries had redacted (zero) object addresses; do not join records on those addresses.
- All 24 sampled old process IDs opened successfully, were signaled at a zero-timeout wait, returned completed exit codes, and were absent from the live process list. They represent exited, retained process objects, not pending work. This is sample evidence, not a census of all records.
- Each sampled old process reported HandleCount=1, including the diagnostic handle. This supports no other direct process handles at the instant queried, subject to races. Only this script's own handles were closed; no foreign handles were duplicated or closed.
- PointerCount was usually 32,767 with one diagnostic handle, versus 262,134 for the live control with eight handles. These values fit Windows' biased handle-reference accounting, not tens of thousands of independent leaked references. Do not subtract HandleCount or a guessed bias to infer an exact number of leaked kernel references.
- Current Claude and Codex processes held zero or one direct Process handle each, plus small numbers of Thread/Job/completion handles. This does not account for the accumulated population through direct process handles; it does not exclude indirect relationships.
- Largest direct Process handle owners: Explorer 3,710; Realtek Bluetooth service 2,732; System 1,392. Counts are not unique target counts and do not identify their referenced processes or prove a cause for the bulk accumulation. Do not stop them based on these totals.
- 19,027 Job objects but only 134 exposed Job handles; no DebugObject handles. Job/completion counts are clues only, not a reverse reference graph. Do not dequeue completion packets.
- Shared service PID 1776 hosts critical Windows infrastructure including DCOM, Plug and Play and Power. It is not a safe experimental restart target.
- Read-only configuration check: Windows 26H2 build 26300.10075, GlobalFlag=0, no configured VerifyDrivers/VerifyDriverLevel registry values, VBS reports running. None of these observations identifies the retaining component.

## Result and next boundary

The sample confirms retained exited processes without other direct process handles. The remaining reference holders are unattributed: kernel pointers or indirect object-lifetime relationships, with additional visibility restrictions. There is no general supported query that retrospectively maps untraced pointer references to the driver or subsystem that acquired them. Object Reference Tracing is prospective and requires configuration/debugger inspection; it is outside current authorization.

No cleanup was attempted and no bulk RAM recovery is established. Do not claim that closing coding sessions, stopping Bluetooth/graphics services, logging off, clearing caches, or changing VBS will reclaim the identified memory. Deeper kernel-level diagnostics require a separately agreed method and approval; they may still not reveal the original acquisition site. Preserve the existing work and do not enable Driver Verifier or reboot as an experiment.

References consulted through a public-reference research agent:
- https://randomascii.wordpress.com/2018/02/11/zombie-processes-are-eating-your-memory/
- https://learn.microsoft.com/en-us/windows/win32/api/winternl/nf-winternl-ntqueryobject
- https://www.alex-ionescu.com/the-case-of-the-bloated-reference-count-handle-table-entry-changes-in-windows-8-1/
- https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/object-reference-tracing
