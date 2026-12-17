# Profile rewards and selection pages (#31)

## Evidence

Follow #136 for earned league results, #138 for profile awards and
the unlock screen observations for the behaviour of released options.
An increase in course availability makes filtered MENU 53 blink at
x 177 and y 64, face 1, ramp 2. At 70.007141 Hz the observed duty
cycle is approximately 0.32 s lit and 0.32 s dark. It remains visible
while moving the row. Leaving that page ends the announcement. An
unseen notice survives a normal shutdown. Granting the same access
again leaves it off. A special car adds one automatic selection at
the end, when its model and driving data exist. The additional
difficulty has filtered label 11. The ordinary rotation resumes
from the first value when the user leaves that setting.

## Design

Drive visibility from the profile and installed layouts. Store a
pending announcement separately from the transient blink. Reuse
the effective permissions already used by the developer option.
Account for a course grant while the player is already on that page.
Keep ordinary profiles and race arguments compatible. Support the
extra model independently from later car bodywork upgrades.

## Verification

Use invented profiles and menu rows to check first display, repeat
grants, persistence, the three ordinary difficulty choices and
conditional access. Verify real pack availability separately. Add
results from the shared regression here.

## First exercise

The profile and menu suite passed 683 assertions with invented
progress and choices. Repeat grants did not re-arm an announcement.
The ordinary and earned difficulty rotations, temporary selection
via shortcut, changing back to forward courses and older saves were
all exercised.

The awardM restart in #136 independently verified that winning
the first league makes the fourth layout available with the same
flashing notice on the first ordinary selection. Only the extra
car shortcut was used during the races.

For a model that only has a cabin camera, retain the speed and
engine instruments from the external HUD. Check the followed
model at each frame. Once the dedicated cockpit is installed its
own instruments replace those HUD elements.

The next ordinary visit after promotion to the third league
(awardV) confirmed five courses and the same notice. Separate
restarts at the greeting in #136 distinguish a session grant
from its persistence at the next launch or a regular exit.

Show a newly offered track in the same process, even before
the player has selected another car (scoreParentR6C). Save the
pending grant at the next launch or main exit. If the announcement
has already been seen in that process, the save must not repeat it.

The first integrated run of the promotion and ordinary selection
script exposed a stale one-course list in the combined branch.
Refreshing the ordinary row gave four courses, a single notice
and the committed unlock after leaving and restarting.

The separate awardPro restart after entering league four in
#136 shows a sixth track and the notification. The preceding
three-lap grid held only two cars. Check which opponent and
countdown appear at the final level independently of the ordinary
extra difficulty's nine rivals.

An isolated session of the release build (duel31) used an
invented five-win profile and a forced sixth win in league three.
With installed content it showed the six-line promotion, the fresh
league picture, car row and actual two-car grid. The log identified
one bonus rival and the selected regular player in the second slot.
The 15-second excerpt joins nine seconds of the menu sequence to
six seconds of the actual start, omitting loading. The original
profile and the user's ordinary saves were not used by the engine.

Do not persist the last reward at standings. The tableAward and
restartTable original controls match the access and score before
the last race, despite showing 54 against 54 at the finish.

The final controls in #136 (prizesD/E/G and newFinal) show immediate availability of reversed courses, the fourth difficulty after a normal exit and a notice that disappears once seen. Keep offers in memory until the ordinary career save. Include the car named by the final picture and verify its first grant without any shortcut in the automated test.

The installed win and restart checks in #30 verify all three final grants from a fresh synthetic start with no word entries. The notice appeared once and remained consumed after an ordinary exit. A second New kept the twelve-layout grant, the extra car and the additional difficulty. No profile from the original was read.
