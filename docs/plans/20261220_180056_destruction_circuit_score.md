# Destruction circuit classification prototypes (#304)

## Goal and scope

Compare two experimental rules on one recorded sequence of crossings
and mechanical knockouts. Destruction is independent of ordinary race
results and records. There is no original-game rule to reproduce. No
default rule or penalty duration is selected by this change.

## Event contract

The course supplies forward crossings of its legal, ordered gates.
Gate zero is the first after the start. The last gate ends the lap.
Both legal branches of a fork must report the same ordered gates at
their shared boundaries. A crossing counts only for a running car at
its expected gate. The event producer checks direction and geometry.
Within each simulation tick, apply the mechanical losses from #297
before crossings. Each victim can yield at most one credit. An
unassisted or self-inflicted loss retires the car without awarding a
point. Simultaneous mutual losses can credit both drivers.

The last active car still has to finish. A cut-off classifies unfinished
drivers separately without a mechanical failure or a new point. While
cars are running, completed gates determine progress. Optional fractional
progress may distinguish positions inside a leg without completing it.

## Alternatives

Rule A adds a caller-selected time penalty to the time of each finisher
with no knockouts. Equal adjusted times share a rank. Rule B promotes
the earliest finisher with at least one knockout and keeps the remaining
finish order. Equally early qualifiers share the win. If nobody qualifies,
display the road results without a winner. With no finishers neither
rule has a winner. Retirements follow finishers and cannot take victory.

## Verification

Use synthetic ordered crossings and knockout records in a standalone CPU
test. Exercise the same results under both rules and multiple penalties,
a slower multi-knockout driver, no casualties, checkpoint skips, duplicate
credits, mutual elimination, unfinished survivors, ties, reset and time
cut-off. The HUD, complete venue checks and maintainer choice are separate
integration work before either rule can be enabled by default.

## Initial CPU evidence

The standalone MSVC C++17 test passed with level-four warnings treated
as errors. Invented finishers reached the line at ticks 100, 110 and
150 with zero, one and two knockouts respectively. With A, a five-tick
penalty preserved road order. Ten ticks produced a shared first place.
Fifteen ticks promoted the second finisher. B also promoted that driver
and preserved the other two finishers' relative order. These durations
are test inputs only.

Additional cases covered an all-clean field, tied qualifying drivers,
the last car reaching the line or timing out, simultaneous losses,
unassisted losses and duplicate victim reports. The test rejected skipped,
repeated and stale crossings, including a second gate in one tick. Live
fractional progress could reorder cars on the same leg but could not
supersede a completed gate. Reset removed all earlier results.

## Trial decision

In one ten-car trial a 34.11-second clean leader beat a knockout scorer
at 40.62 seconds even with five seconds added. Ten seconds reverses those
two by 3.49 seconds and retains the original order in an all-clean field.
Use ten seconds as the proposed default on the maintainer's request for a
recommendation. Keep the stricter rule selectable. In three early crossing
trials it left no eligible winner. The final review includes both choices.
