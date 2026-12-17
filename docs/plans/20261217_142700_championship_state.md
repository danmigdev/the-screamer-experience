# Championship rules and resume data (#137)

## Scope and evidence

Keep this model independent of graphics and files. Separate the state
at entry to a race from the provisional result shown after it.
The [original runs](20261217_131601_championship_observations.md)
and [companion screen study](20261217_141422_championship_screens.md)
give the observations used here.
The first division has six rows, three laps and a displayed qualifying
goal of 42 points. The rank and time move into the score row. An
observed win scored nine, third scored five, fifth, eighth and tenth
scored zero. Timeout scored zero. Escape followed by declining a
restart returned to race preparation without a score.

A fresh resume without a completed race leads to the greeting. A new
process after third place retained the first row and offered a second
race. Do not write unverified settings or targets for the remaining
leagues. Keep measured inputs distinct from test fixtures. The model
accepts the competition format as input, which lets invented leagues
exercise all paths before the remaining observations are available.

## Design

An ordered list of results holds the finish position and elapsed
hundredths for each successful race. Determine league and track from
progress. Compute scores, remaining opportunities, qualification,
league and overall wins using the supplied rules. Treat a loss as a
provisional score row on the standings. Validate a saved resume point
before accepting it. Older profiles have no championship data.
A hidden testing option supplies an outcome to the same decision path
used for ordinary race results. Leave it out of the visible menus.

## Checks

Use invented rules to exercise podiums, a required win, early
elimination, exact qualification, loss, expiration, abort, retry,
league changes and full completion. Check old and new profile
round trips, invalid data and isolation from other saved options.
Exercise menu launch paths during #30 and include the shared
regression results here.

## Measured podium

The second-place trial now gives seven, completing the podium at
nine, seven and five. The second-race loss and fresh resume confirmed
that only successful rows persist. See #136 trials scoreParentA,
scoreParentB, scoreA and afterD. Only the opening target has been
observed so far. The rules object takes per-league qualification
settings so no unverified threshold enters the save.

## First native checks

All 622 menu checks and the engine unit suite passed. These include
a resume with two completed rounds, malformed and older profiles,
a timeout, abandonment, every place, an exact target, unreachable
target, all rounds and forced inputs. Trial scoreParentD in #136
also confirms elimination despite a reachable target after a finish
below the podium. The fourth-place finish in scoreG scored zero.

After combining the model with the merged menu word checks, all 662
menu checks passed. The second league confirmed a target of 46
and continued from ten after two races when the maximum achievable
total was exactly 46. The separate first-league result 43 from
five races confirmed that even reaching the target does not skip
the last race.

The controlled second-league runs separated a loss by position
from a loss by score. In scoreConditionL2B two third places left
ten points. Four possible wins would reach 46 exactly. A win at the
next race in L2E still allowed the fourth race. A third place then
raised the total to 24 but left a maximum of 42. Acknowledging the
table immediately gave the loss picture in L2G. This confirms the
strict less-than comparison after a podium finish.

The third league table for scorePro3B in #136 puts 23 against
50 after three. Three remaining wins give 50 exactly. The next
course became available. In scoreConditionL3C a third place on
the opening course likewise allowed progression at the exact
boundary with five remaining.

The lastTrial1 table in #136 confirms a target of 54. Six wins
are necessary to reach it. Opening grids in the first three
leagues have nine opponents, the final league has one. A timeout
still shows the tenth place marker even with two cars. Use that
explicit marker for the zero-time expiry in every league. The
clock and grid controls in #136 establish A, B, C and E.

The final-league control scoreLast2B also confirms that coming
second still scores seven. The potential final 52 cannot qualify.
Reject any other finishing place for a duel except the special
timeout marker. Reject a saved score that cannot still qualify
even if its individual entries look valid.

The updated model passed 625 checks with the state branch and
696 with the combined front end. The combined executable also
passed 32 scripted test cases, including second place in a duel,
expiry and the level boundary before promotion.

The paired restartD and restartE observations in #136 distinguish a completed career from a fresh one. Persist a final table only when all six rows of the last league are valid wins. It has a victory screen but no seventh race. Cover malformed tables and serialization separately.

The final native run on the combined build passed 705 menu checks. It covers the completed profile round trip, rejection of a partial win at six rows, invalid times, a seventh result and a fresh career after victory.
