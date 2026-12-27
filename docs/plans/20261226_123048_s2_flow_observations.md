# Observe the Screamer 2 flow (#345)

## Scope and evidence

Phase 3.01 needs a reference for the original game before any menu or rule work.
The historical exporter inventory describes the content available in one edition.
The frozen time trial script begins in World and cannot establish the original
game's navigation. Follow `docs/MEASURING_THE_ORIGINAL.md` for observations.

## Questions and method

Identify the supplied edition by its packaging and visible behaviour. Map the
first interactive choice, its initial branch, Back and the untouched idle loop.
For timing, record the first fully visible, settled selection screen and the
first frame of the subsequent automatic transition. If idle does not advance,
report a lower bound. Also measure entry to a selected submenu, from the first
visible change through its first stable frame. Compare matching runs at the same
capture rate. Record input sequences, clock units, variation and evidence gaps.

Use fresh, private disposable profiles under ignored `work/` with isolated
mounts and private desktop input. Read the user's source media without changes.
Observe only the display, sounds and time. Do not inspect original executables.
No game assets, media, copied menu wording or analysis tools in the change.

## Verification

Repeat representative paths on two fresh profiles, with at least three readings
for timed events. Ask a second reviewer to reproduce a decision and timing.
Catalogue reachable screens, race and return conditions, distinguishing absent
features from unverified ones. Map unresolved checks to Phase 3 owners and
document repeatable steps. Check relative links, scope and repository hygiene.

## Progress

The installed DOS copy ran under an isolated DOSBox 0.74-3 instance with a
scratch drive, private optical image, secure mode, silent host and disconnected
network and serial devices. Native pictures and video supplied the evidence.
Two fresh profiles and a separate reviewer reproduced the first branch. The
reviewer also measured the same screen transition. Three independent idle runs
reached the bright transition after roughly 27.5 seconds of captured time.

The [inventory](../S2_ORIGINAL_FLOW_INVENTORY.md) covers the English DOS
validation target. All four launchers reached the same opening branch.
The main launcher also showed two unattended demonstrations, edited initials,
settings, records, the split team selector and a return to DOS. Withdrawing
from four league rounds led to failure. A separate one-lap race reached a
normal finish and allowed replay both immediately and from records. A timed
run reached lap two of three even with the single-race lap count set to one.

The idle measurement uses the first bright footer after backing out of
initials and includes the return animation. The visible event is reproducible
while the emblem keeps moving. Recounting five entry clips and three idle
clips gave consecutive timestamps throughout. Incomplete trial recordings
were excluded. All private sessions exited, closed their desktops and
reported an unchanged source. No media or helpers belong in the change.

The inventory assigns remaining checks to milestones and gives repeat
procedures. Documentation checks cover local paths, links, table shape,
whitespace and change scope. This observation requires no engine build.

## Follow-up observation

Run the fixed timed event through all three laps on a clean profile.
Record what follows the line and how the menu returns. For retention,
relaunch from an isolated copy of the earlier single-race profile with
its saved state intact. Compare the selected lap count, record filters
and replay action against fresh controls. Test edits on either side of
a normal DOS exit where possible. Keep the prior copies unchanged.
Compare the two timing columns in an open run before and after the line.

The completed single race survived the first relaunch with playback.
The next launch, after leaving normally to DOS, retained the edited
initials, five laps, multiplayer rivals enabled and timed ghost disabled.
The filter stayed at one lap and the result kept its original initials.

A clean fixed event completed all three laps. Both times reappeared in
the timed tables with playback dimmed. A second car appeared on retry.
An open lap continued through the line and displayed a positive difference
at the next split. Retiring then left the timed tables blank on that profile.
With the ghost disabled a fresh menu start retained both fixed records
and showed no rival ahead during the first four seconds. The retry and
menu starts differ, so a matched comparison remains open.

## Matched ghost check

Use two independent copies of the completed fixed-event drive. Confirm
that each copy opens with the same initials, settings and records. Leave
the ghost on in one and turn it off in the other. Enter the fixed event
through the same room and car choices. Stay stationary through the first
seconds and compare the HUD, the road ahead and the pause screen using
each race clock as the reference. Keep the completed drive unchanged.

The first pair failed to reach the menu before the scripted inputs.
Exclude it. Retry at fixed 50,000 cycles on both copies and confirm the
screens before proceeding. No wall-clock timing uses these runs.
One capture reader encountered an incomplete image during loading.
Exclude that attempt. On independent copies both settings showed the
same completed times during loading. The enabled run showed a position
display and a moving marker. The disabled run lacked both at the same
stage. The check covers only the opening of a race.
