# Championship observations (#136)

## Scope and method

Check the entry paths and persistence, race setup, timing, results,
league progression and awards described in the inventory. Treat the
inventory as questions until the behaviour is visible or audible.
Measure from menu activation to the next settled screen, from the race
start to the end of the clock and from each result to the next prompt.
Observe the position, lap, score and qualification displays.

Use the supplied copy in high resolution with DOSBox 0.74-3, maximum
cycles, no frame skip and a private writable copy without prior choices
or replays. Use the built-in PNG, AVI and mixer capture commands.
Compare NEW and RESUME on fresh starts, after leaving a race and after
a timeout. Repeat from the same state and distinguish host input times
from frames or audio sample positions in a single recording. Compare
only what can be seen or heard. Keep raw captures private. Record any
unreached branches and avoid extrapolating their timing.

## Observations on the opening race

All captures were 640 by 480. NEW on a fresh profile showed the name
ring, the league greeting, car selection, then the loading screen and
grid. In particular the greeting precedes the choice of car. There is
no track choice. RESUME with no saved result took the same route.
The welcome screen waited for Enter. The opening HUD showed the first
of three laps, tenth place and fifteen seconds before the clock ran.

* Esc during a race brought up the replay question with Yes selected.
  Choosing No returned to the greeting, where Enter led back to the
  car row. No result or score table appeared.
* Waiting at rest until time ran out produced a timeout message and
  then the question. Yes restarted directly on the same grid. No
  instead opened the standings, with tenth place, zero time and score,
  five vacant rows, zero total and a target of 42. Enter led to the
  loss picture, then Enter returned to the main page on Championship.
  This confirms failure on timeout even though the arithmetic maximum
  after a zero first score still exceeds the displayed target.
* Three independent native recordings of the timeout at 70.007141
  frames per second show the following first visible frames. These are
  decoded AVI frame numbers from zero. The change was located by the
  large increase in light glyph pixels inside each line's bounding box.
  Start and end are in the same clip.

| Trial | Timeout | Question | Frames | Seconds |
| --- | ---: | ---: | ---: | ---: |
| 1 | 241 | 613 | 372 | 5.314 |
| 2 | 207 | 580 | 373 | 5.328 |
| 3 | 203 | 577 | 374 | 5.342 |

The median was 373 frames or 5.328 s, ranging from 372 to 374 frames.
This measures the interval between visible messages. The length of
the exit transition is included.

Still under study are saved progress after a loss, the settings and
screens after a finish, later leagues, early elimination, awards,
sound and music transitions.

## Race completion and progress

A completed three-lap race in tenth at 124.18 seconds went to the
standings and loss screens. A separate run (`scoreA`, native PNGs
1936 and 2102) finished third at 105.84 seconds. The first row
showed third place, the same time and five points. The total showed
five against a qualification target of 42. Acknowledging the score
advanced to the next race prompt, then to car selection with the
prior car highlighted, then directly to the second circuit.

A new process using the first result's untouched save files
(`scoreB`, frames 10 through 16 and 32) confirmed that RESUME and
the same initials restored the standings. Enter advanced through the
same prompt and car choice. The second grid showed tenth place and
three laps. One separate capture ended with the emulator window
gone before the end of the race. It supplied no result. Its private
desktop closed and the original files passed the integrity check.

## Additional scoring and retry controls

A clean win on the opening circuit took 88.57 seconds. The visible
standings credited nine points, total nine, target 42
(`scoreParentA`, PNGs 1856 and 2021). A separate second-circuit win
after third place took 129.39 seconds and scored nine, raising the
total from five to fourteen. The next prompt led to the third course
(`scoreE`, PNGs 1824, 1895, 1898 and 1901).

Eighth place on the second course at 172.67 seconds and fifth at
168.25 both scored zero. The same total of five failed the league
in both trials (`scoreC` and `scoreD`). Even four further wins
would total only 41. This does not distinguish failure by place
from failure by reachability. A fresh process resumed scoreD and
showed only the successful first row, then the second-race prompt
and car row (`afterD`, PNGs 4 to 7). The failed row is provisional.

A second-place finish on the opening circuit showed 105.36 seconds
and seven points (`scoreParentB`, PNG 2075). This completes the three
podium checks from separate fresh profiles. Each used the third car
row choice and accelerator and steering keys. The first, second and
third finishes respectively scored nine, seven and five. Both
`scoreParent` trials passed the source integrity check.

## Separating place and reachability

A fourth place on the third course at 169.45 seconds gives no points
(`scoreG`, PNGs 2210 and 2298) and the loss picture at 2301. Total
14 still needs 28 with only three courses left. A sixth place on the
first course at 108.33 seconds also scores zero and loses
(`scoreParentD`, PNGs 2047 and 2050). The latter result could still
reach 45, above the required 42. A zero score on its own therefore
eliminates the player even on the first course. A repeat third in
113.53 seconds (`scoreParentC`, PNG 2128) again scored five. Each
launch passed the source integrity check. See the [companion screen
measurements](20261217_141422_championship_screens.md) for layouts,
keys, timings, audio, trials and the four original clips.

## Courses two through four

In an independent branch from the first win, no input modified prior
results. The original's first menu shortcut made the bonus automatic
available. Driving it to wins gave 128.12 seconds and a total of 18
on course two (`scoreParentR2`, PNG 1742), then 150.11 seconds and
27 points on course three (`scoreParentR3`, PNG 2057). A parallel
branch following the initial third reached 23 points after a win at
153.42 s on course three (`scoreI`, PNGs 2196 and 2258). A further
win in 130.02 s on course four brought that total to 32. The next
prompt led to course five (`scoreJ`, PNGs 1920, 1984 and 1990).
Each score was still compared with 42. The different first results
did not change the order of tracks. The source checks passed.

Controlled trials ordinaryA1, ordinaryC1 and ordinaryX1 in the screen
plan distinguish the first race's clock from the user's Options. The
first crossing agrees with file A even after selecting C. Opponent
pace is not established by that comparison.

A fourth successive victory in the second branch gave nine more
and a total of 36 (`scoreParentR4`, 129.87 s, PNGs 2032 and 2061).
A different branch on course five (`scoreK`) lost the emulator
window in the second lap. Its final partial picture supplied no
result and the source integrity check passed. A new copy from the
last saved standings is being used to repeat the run.

## When the active run replaces the previous save

Take an opaque copy of the results from scoreParentR3 and start
a separate process for each branch. The identical saved table has
three wins and 27 points.

* Enter New, then Esc on the initials. Resume in the same process
  still gives the three prior rows (priorCancel, PNGs 2 to 7).
* Enter New and confirm the initials. Esc on the greeting returns to
  the main page. Resume now gives the greeting, with no standings
  (priorNew, PNGs 3 to 9).
* Close that private session at car selection before starting. Start
  another process with its unchanged progress. Resume shows the old
  table with the three prior wins (priorRestart, PNGs 4 and 5).

Changing the active career at the greeting and persisting it are
separate events. The scoreCondition2B trial in the companion plan
also found that closing at the next-race picture after a podium
still restores the previous rows on disk.

* Repeat from the original three wins and this time start New
  through car confirmation and the grid. A process restarted
  from that point returns to the first greeting (priorLoad PNGs 4
  to 6 and priorLoadRestart PNGs 5 to 7). The earlier rows are gone.

All five private sessions passed source and desktop guards. These
observations bound the disk write to the interval between accepting
a car and reaching the race grid. A launch is therefore the save
boundary in the front end.

A repeated course five after four wins produced a DOS error screen
before completing the race (scoreParentR5 PNG 3351). No result can
be drawn from that branch. The separate retry from scoreJ finished
first in 292.64 seconds (scoreL PNGs 4968 and 5028) for a total of 41.
Even one point short of the target the player was able to enter the
sixth course (loading PNG 5034).

## Completing the first league

A second attempt at the fifth course on the four-win branch ended
in a DOS error screen (scoreParentR5B). It supplies no score.
The independent branch with 41 points reached the end of race six.
The first place at 172.74 s raised the total to 50. The standings
still showed a target of 42 (scoreM, PNGs 3120 and 3177).

Enter from the complete table led to congratulations on CHAMP0H
(scoreM, 3182). Matching the text masks against the same copy gave
filtered CHAMP keys 32 to 34, face 2, ramp 2, centred at y 64, 102
and 140, then the ordinary blinking prompt. Enter brought the
second league greeting, also on CHAMP0H, keys 23 and 24, face 3 at
y 64 and 124 (3185). Another Enter reached the retained car row
(3189), then loading for course one (3193) and the tenth starting
position, three laps and the usual opening clock (3196).
CHAMP0H through CHAMP2H have identical visible pixels in this
copy. A match with the first does not uniquely identify a member.
There was no separate next-race picture before the first car choice.

After restarting from the first grid of league two, Resume and the
same initials replayed the congratulations picture, then the greeting
and selection (scoreN 4 to 6, secondResume 4 to 7). The first win
took 77.69 s. The table reset to a single row with nine points, target
46 (scoreN 827 and 828). It still matched CHAMP0H, then CHAMP5H at the
next race prompt (829). The countdown showed 40 at 2.20 s and 35 at
6.69 s (72 and 108), consistent with the ordinary B control. See the
screen plan for the comparison method.

On a separate restart from scoreM, choosing an ordinary game and
entering the initials gave the blinking new course announcement.
Three advances went from the first to the fourth layout. Two further
advances stayed on the fourth (awardM 2 through 9). Only the extra
car shortcut had been entered on this path. All source identity
checks passed.

A second control (wonKeys) pressed Esc on the congratulations
picture. The picture stayed visible (PNGs 4 and 5). After entering
the next race, Esc followed by declining a retry led directly back
to the second greeting (10 to 12). Only the restart and Resume
path replayed the congratulation before it. Source check passed.

## Second league progress

Continue with the untouched save at each launch. First places at
128.20, 146.23 and 129.23 seconds in the next three races brought
the total to 18, 27 and 36 (scoreO 1366, scoreP 1548 and scoreQ
1503). Qualification remained 46. Source checks passed.

In the parallel four-win branch of league one, scoreParentR5C
and R5D showed DOS errors before the standings. Entering Options
and changing to low detail (detail5) in a private copy also led
to an early exit in the next launch, scoreParentR5E. Only the
earlier scoreL reached a table in those tests of the fifth race.
These exits provide no evidence for or against early advancement.

A new run from scoreParentR4 used the first camera key at the grid.
It completed course five in second place at 305.03 s, giving seven
points and a total of 43. Although the table now exceeded 42, Enter
still showed the next race prompt and car choice (scoreParentR5F
3386, 3390 and 3392). All six courses must be attempted. The camera
change coincided with completion. The earlier failures alone cannot
establish what caused them.

Start the sixth race from 43 and wait at the grid (quotaSix).
After the timeout, decline the retry. The full standings showed
ten, zero time and zero points in the sixth row, leaving 43 against
42 (frames 14 and 15). Enter led to the loss picture and then the
main page (16 and 17). A qualifying total does not override the
need to finish the last race on the podium.

A mid-season exit from the fourth circuit after three wins used
Esc at the grid then No on the retry question (midseasonEsc).
Frames 4 to 7 show the 27-point table, next prompt, car choice
and grid. Frames 9 to 11 show the question then the next prompt
directly. Enter goes to the car, Esc to the prompt and Esc to
the main page on Championship (12 to 14). The first race of a
league returns to its greeting in the equivalent case.

A second league run on course five (scoreR) stopped supplying
pictures on lap two. The next (scoreS) ended with a DOS error on
the last lap. A further attempt using the first camera (scoreT,
PNG 3259) completed the fifth race in 292.77 s. The fifth win
brought the total to 45 against 46. The separate controlled
second-league podium tests in the screen study isolate early
elimination by score from elimination by position.

## Winning before the next start

A second trial from the 43-point table crossed the finish in first
place (scoreParentR6, PNG 2556) but stopped changing pictures on the
end camera. No standings could be read from it. A further attempt
(scoreParentR6B) finished first at 176.79 s and showed 52 points
(PNG 2388). Continue through the congratulations to the greeting
of the second league (2391 to 2394). End the private session there.

A fresh process given that progress opened Resume with five rows
and 43 points again (winRestart 4 and 5). A second process given
the same progress went to the ordinary track row. It offered
only the first three courses without a notice (awardRestart
2 through 9). Compare with scoreM and awardM, which had confirmed
the next car. No award was yet committed merely by displaying
the second greeting. The original source checks passed.

A third finish (scoreParentR6C, first at 179.78 s) went through
the 52-point table and congratulations to the greeting, then
Esc to the main page (2569 to 2577). In the same process, ordinary
track selection showed a blinking announcement and allowed the
fourth course (2579 to 2585). Terminate the emulator there. A
subsequent process showed the earlier five rows and 43 points in
Resume (winEscRestart 4 to 5). A separate restart offered only
the original three tracks (awardEscRestart 2 to 9). This confirms
that a session grant is visible before a disk save. An ordinary
exit from the game is distinct from closing the emulator.

A full exit differs from stopping the emulator. Start New from
scoreParentR3, confirm initials and back out from the greeting to
the main menu. The first attempt (newExit) lost the emulator window
during the final Esc release and provided no reliable exit status.
Repeat with a single press, waiting for the original process to
close normally. Its own exit completed (newExitB). On restart and
Resume the first greeting appeared instead of the prior three rows
(newExitBRestart, PNGs 4 and 5). The original saves on main exit.

## Second promotion and third league

The first sixth-race attempt (scoreU) stopped changing on the end
camera after a win at 179.58 s. Two independent retries from scoreT
completed the transition. Six wins gave 54 against 46, with the
final win at 180.59 s in scoreV 4068 and 173.66 s in scoreConditionUAlt
3541. In the alternate run, the challenge used filtered CHAMP 36
through 38 on face 2 at y 64, 102 and 140 (3544), then the third
greeting used 26 and 27 on face 3 at 64 and 124 (3548). Both match
the first three indistinguishable backgrounds with the usual prompt.
The car row, loading and grid followed (3550 to 3558). A restart
of scoreV through the ordinary selection offered the first five
courses with the blinking notice and stopped there (awardV 2 to 9).

The third grid on course one was tenth of ten with three laps and
15 seconds (scoreV 4085 and 4086). As in scoreA 32 and scoreM
3196 there were visibly different cars. Resume and initials repeated
the challenge and greeting. A timeout gave the third title and
a target of 50 (proTrial1 4 through 6 and 13). The first refill
was 11 to 37 (scoreW 55 and 56), five seconds below the same
entry on the second grid of the career (scoreConditionL2A).
The two fastest ordinary clocks agree, but only C also has a
mixed grid. All completed trials passed source integrity checks.

Start New from the same three wins, confirm the initials and
leave the greeting for the main page. This time start an ordinary
race, then stop the emulator on that grid (newToNormal).
A fresh Resume showed the opening greeting (newToNormalRestart,
frames 4 and 5). A car confirmation even outside Championship
therefore saves the live run. Both source checks passed.

In league three, the initial race win took 83.75 seconds and awarded
nine against 50 (scoreW 942). The separate scoreConditionL3A saw a
first refill from 12 to 37 (68 to 69).

A full line match for the qualification target used scoreA 2102,
scoreConditionL2A 1424 and scoreConditionL3A 1373. In the 640 by
400 grid the line starts at x 239, 239 and 237 and y 348. The
separator begins at x 359, 359 and 357. Centre the entire line,
including punctuation and digits, using the sum of character
advances from the local font. The total's separate colon stays
at x 504 and y 300.

A third through the opening finish is sufficient in this league.
In three independent controls the first refill was 12 to 37,
11 to 37 and 12 to 37 (scoreConditionL3A 68 and 69, L3B and L3C
70 and 71). The median after the line was 37 with no observed
spread. Fourth in 93.31 s and ninth in 98.75 s both scored zero
and lost. Third in 92.73 s scored five, still permitting precisely
50 with five wins. Enter led to the next prompt and then the grid
of course two (L3C 1367, 1370 and 1372 to 1375).

On a separate path from the opening win, scoreX finished ninth
in 151.85 seconds. Zero points kept the total at nine and Enter
led to a loss. A separate attempt (scorePro2A) ended during lap
two, with no score. The source checks passed.

A second attempt on course two, scorePro2B, took first place in
125.27 seconds. The table at 2348 recorded two victories and 18
points against 50. A ninth place on course three (scorePro3A,
153.40 seconds) led to elimination.

A seventh place at 157.59 seconds was also a zero in scorePro3R.
In scorePro3B third place in 148.64 raised the score from 18 to 23
(frame 2873). This leaves three races to make exactly 50. Enter
again led to preparation, the car row and course four (2876 to
2879). The integrity check passed.

Repeated from the same standings, scorePro4A and scorePro4R
finished first at 123.52 and 123.46 seconds. Both gave nine and
a total of 32. The two remaining wins would reach 50 exactly,
so both were allowed through to course five (scorePro4A 2598
and scorePro4R 1956). As a control, attempt a second place
from the same save by easing off when in the lead.

For progress runs the private driver uses the visible HUD, the
minimap and normal keys with no frame skip and a fixed 110000 or
124000 cycle setting. These runs establish results and boundaries.
Race times are transcribed from the game's tables. Wall time is
irrelevant to those readings. Fade and sound measurements use the
separate recordings with their own settings listed in the screen
observations.

The first control (scorePro4Low 3157) was fourth at 156.51 and
scored zero. Two attempts at course five (scorePro5A 5953 and
scorePro5R 4808) were eighth at 299.33 and tenth at 322.21.
Both showed a total of 32 and then elimination. The last row
remained empty. All three source checks passed.

A faster line in scorePro5R4 gave first on course five in
258.58 seconds (5657). The standings (5758) show 41, leaving
exactly one win required to reach 50. The preparation page and
sixth loading screen followed (5759 to 5763). All guards passed.

Additional course four controls were fourth at 151.90, fifth
at 151.75 and fourth at 143.67 (scorePro4Mid, Edge and Late).
Each scored zero. Two interrupted trials on this course gave no
result. Further course five controls included a tenth at 316.52
(scorePro5B), sixth at 299.86 (scorePro5C) and eighth at 310.22
(scorePro5R2). The runs in which the emulator stopped responding
before a table, including scorePro5D in the lead on the last lap,
are excluded from the result observations.

A separate first on course four at 137.81 (scorePro4L3 3044)
left 32 as expected. A further win from the other fourth-round
save on course five at 257.45 (scorePro5E 7053, fixed 101000
cycles) again left 41 and opened the last race. Control inputs
followed the road edges through the visible overlap in the map.
Both source checks passed.

## Reaching the final league

The first verified finish from the 41-point standings, scorePro6A
5011, shows a win at 178.45 and an exact total of 50. The original
advanced. The run with scorePro6R ended before a result. The
finished one passed all guards. In 5015 the closest matching image
is CHAMP7H. Text mask comparisons against local glyphs gave CHAMP
keys 40 through 45, face 2, ramp 2, centred at y 64, 102, 140,
178, 216 and 254. The prompt remained at 380. Enter gave CHAMP3H
with keys 29 and 30, face 3, ramp 2 at 64 and 124 (5018).
After the car row there were only two grid positions, the player
second. The sole rival appears beside the player. Frame 5029 shows
course one, three laps and the usual 15 on the stationary clock.

In a separate process, the ordinary selection offered a flashing
notice and now reached the sixth course on the fifth right press
(awardPro, 2 through 9). The integrity check passed. Repeat Resume,
allow the time to expire, decline to retry and check the table
for target, position, points and the loss screen.

A new process in lastTrial1 confirmed congratulations, greeting,
car row and a two-car start in frames 4 through 7. A stationary
timeout and No gave the table on CHAMP3H (14). Its heading
matches key 18 at x 141 y 4. The target starts at x 239 y 348
and is 54. Despite starting second the timeout still records
tenth, zero time and zero points. Enter showed CHAMP4H and keys
58 through 60 as before (15), then returned to Championship (16).

On two separate moving starts the first line refilled to 37
(scoreFinal1R 43 to 44, scoreLast2 35 to 36). The rival visible
at scoreLast2 187 has the single-engine rear of the bonus car.
The clock and rival together match the E control. Count one
rival only for this league. The start of the final league is
distinct from an ordinary E race with all nine rivals.

A direct control of the third-league boundary is now available.
From the exact same 23 points after three races, scorePro4L5
finished second in 139.13 s, raising the score to 30. The
table in 3175 precedes the loss at 3178 even though every row
scored. The best remaining total would be 48. A separate fourth
place at 141.58 in scorePro4L4 also lost. These trials confirm
the calculated early exit on the third league as well.

The final league opened with a win at 77.18 s (scoreFinal1R 1476)
and the ordinary next prompt at 1480. A restart for the second
race and a victory at 124.65 s put the total at 18 against 54
(scoreFinal2R 2293). An independent second race trial ended
before showing a table. All the source checks passed.

A slower finish in last league race one distinguished an actual
second from a timeout. The first attempt (scoreLast2) expired
just before the line and accepting the retry returned to the grid.
The next (scoreLast2B) finished second in 95.11 seconds. The
table in 1836 gave seven points and Enter showed the loss in
1838, then returned to Championship. Both integrity checks passed.

In scoreFinal2B course two again gave nine (124.77 s, PNG 2471).
The first course three control, scoreFinal3R, expired. Accepting
another race brought the two-car grid back (1190). Integrity
checks passed.

A second on course three gave seven again (scoreFinal3B 3932,
143.77 seconds, total 25). The next screen was a loss. Starting
a fresh session from that trial restored only two wins and 18
points (duelRestart 4). After the reminder and car page the grid
was for course three again (5 through 8). A second at 156.24
in scoreFinal3R2 gave the same result. All guards passed.

Winning the third duel required several retries. On the outer
line through the roundabout use the left exit and continue
through the final straight. In scoreFinal3J the car took first
at 137.45 seconds (3819). The table gave 27 against 54 (3821)
then the reminder (3823), selection (3825) and course four loading
(3826). That trial used fixed 114000 cycles and passed the
source check. Another controlled second on the same course at
140.13 (scoreFinal3G 3881) again showed 25. Interrupted trials
without a final table were excluded.

## Final prize controls

Before completing the last league, take the three-win save from
scoreFinal3J and open Options using four distinct Down presses.
Five confirmations on difficulty show the ordinary rotation
(preDuelAward2, frames 3 to 8, filtered MENU keys 9, 10, 8, 9,
10, 8). Back to the main page and up four times, choose ordinary
play. The first selection flashes a notice, but seven Right
presses stop at six and the sixth car screen retains the bonus
car used for these trials (11 to 21). The integrity check passed.
Only the car shortcut was used. This distinguishes the subsequent
track and clock grants but cannot by itself isolate the car award.

For the last race capture the table before advancing, compare
entering the final page and returning from it, then repeat Resume,
the above options and a track selection from fresh processes.
Observe whether a normal exit is necessary for the awards.

All three fourth duel attempts confirmed promotion to 36.
scoreFinal4A recorded 124.18 (2712), scoreFinal4B recorded
120.81 (2807) and scoreFinal4R recorded 125.46 (2653).
The private copies and integrity checks were independent.

The fifth victory in scoreFinal5R 5037 at 258.96 raised the
score to 45 against 54. The two other starts (scoreFinal5A
and B) froze or stopped on the second and third laps. No score
was inferred for them. The finished trial passed the guards and
its next grid supplies the progress for the last race checks.

## Completing all four leagues

scoreFinal6R reached first in 168.18 seconds (4504) and showed
six firsts and 54 against 54 for ten seconds (4563 to 4567).
No Enter was sent on this table. A new process with that
progress returned to five rows and 45, then the sixth race
(restartTable 4 to 8). The independent tableAward control
reproduced the preDuelAward2 difficulty cycle and stopped at six
courses. The last win and its grants are therefore still
uncommitted at the full standings. Both restarts and the
original win passed all checks.

A separate second in 181.90 s (scoreFinal6A 5128) showed seven
on the row and 52 against 54, then the loss picture and the main
page. Two other trials expired on the last lap (scoreFinal6B,
scoreFinal6C). A retry put the player on the two-car grid.

scoreFinal6D finished first at 172.93 s. At 3900 the table showed
six wins and 54. On Enter the original showed CHAMP6H with two
groups of two centred lines. Comparing the complete glyph masks
at 3905 and 3908 matches filtered keys 50 and 51 at y 64 and
102 and 55 and 56 at y 254 and 292. Each uses face 2, ramp 2.
The prompt matches MENU 60 as before. Enter returned directly to
the main page on Championship (3909 to 3910). Stop this session
without an ordinary exit. In a separate attempt (scoreFinal6E)
a win at 165.22 s led through the same page to the main page.
Here press Esc on the main page. The driver reported an exit
during the last command, after the main screenshots. Both
sessions have verified isolation, cleanup and unchanged sources.
A further control stopped before a score.

### Restart after victory

In restartD, after the victory was acknowledged but the game was closed at the main page, Resume and initials still gave the previous five wins (45 points). In prizesD the difficulty rotation was 9, 10, 8 and track selection stopped at six. In restartE after a normal exit, Resume and initials instead gave the final picture immediately (frame 4). Enter returned to Championship on the main page (5). In prizesE the difficulty rotation was 9, 10, 11, 8 and the track row included the reversed courses.

In scoreFinal6G a further first place led through victory to the main page. The reversed layouts were available in ordinary selection before exiting (3999 and 4000). After a normal exit restartG again showed the final picture on Resume. In prizesG the difficulty included the fourth choice and the row reached the last reversed track without repeating the notice. In newFinal from the E save, New followed by Esc at the first welcome kept the grants. The notice appeared in the track row including on reversed courses. No track or difficulty shortcut was used on these runs. The special car had already been selected using a shortcut for the driving trials, so the final picture identifies that award but this save cannot isolate its first appearance. Test that transition on a clean synthetic profile. The three restart controls verified normal teardown and unchanged sources.
