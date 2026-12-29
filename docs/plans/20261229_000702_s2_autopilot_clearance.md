# #355 | Automatic steering clearance

## Goal and evidence

Keep the S2 automatic test driver clear of a finite inside barrier where its pursuit command can cut a bend. The owner authorizes changed S2 automatic traces on affected runs. Keep other driving paths and collision responses intact. This is a project automation correction, with no claim about how the original game drove.

On the development engine a matched four-slot CPU comparison showed a recurring wall stop on each lap in two slots. In the last quarter second, each of 180 steering commands in the failing approaches put the tip within one body half-width of its pursuit arc. The corresponding 180 decisions of the passing approaches left positive clearance. Steering, yaw and planned lateral demand were within limits. The actual panel remained solid. A separate invented bend reproduced the split in both directions. The automatic player's road-edge guard and speed plan can both accept a path which cuts into a finite barrier.

## Approach

First reproduce the failure on an invented flat bend using the project's driver and collision world. Check the command path against nearby real wall faces only for the S2 automatic test driver. Seek a bounded correction on the same assigned line and leave clear commands unchanged. Respect finite panel ends, roof and clearance bounds and steering limits. Avoid new work on the ordinary input, opponent and S1 paths. Preserve collision geometry, course data, lap handling, recovery and release settings.

## Validation

Test a blocked command, a clear path, a short or elevated rail and a mirrored bend. Require a failing control before the fix, actual motion through the obstacle area after it and identical unaffected controls. Relink only changed release files against matching objects. Compare four corresponding installed headless CPU runs with the prior checkpoints and verify sources unchanged. State limits and leave wider coverage for the integrated builds.

## Early controls and scope

The initial red test linked the ordinary release archive from this same tree. Of 644 native checks only the two mirrored approaches failed, reaching about 0.175 m of penetration before the solver. An initial correction using any predicted wall touch passed both. In a separate 68-run pilot, five changed runs had no previous wall impacts. Four had no wall scrapes either. Avoiding any predicted touch was too broad.

The steering query now uses the normal pursuit command first. Sweep samples are at most half a car length apart up to the target, capped at 16 queries. If that resolution cannot be achieved the command stands. At a positive sample, refine entry by five bisections. This bounds refinement cost and separates the normal of an incoming strike from a later sideways push. The projected centre approach speed less the maximum possible yaw contribution anywhere on the footprint must exceed the solver's impact threshold. A single predicted contact point could exceed that threshold in both a scrape-only case and a case with no observed touch. Without refining entry, a deeply sampled front strike could read as a side scrape.

Only a qualifying impact allows a second command, aiming halfway along the same lookahead to reduce the cut. Clamp to available steering and the planned lateral acceleration. Accept that command only if the sampled footprint clears the original horizon. Everything else uses the existing command, including the speed plan. The projection preserves the current box and pivot offset and estimates height change from the assigned line. The real solver still owns all contacts.

## Verification before the wider comparison

* Reproduce the synthetic cases with `tools\test_classic_driving.bat`. The focused release run used the same test source with the changed player object and the matching development archive. All 652 checks passed. In a separate control calling the previous steering method only the two mirrored blocked runs failed. In another control allowing any forecast touch to trigger steering, only the two predicted grazes failed. The tests also exercise a wider line, a shorter rail, an overhead rail and a gap too narrow for either command. The speed inputs must agree with the ordinary command, and a changed command must fit the current lateral acceleration budget.
* Relinked the changed driver and race objects against the standard release archive at the same source baseline. Four installed CPU starts used the same assigned model, three laps, three opponents and the archived 60 Hz frame counts. P1 and P3 went from three resets apiece to zero, finishing at 306.77 and 318.27 seconds. The local verbose contact log had zero wall impacts, with three P3 scrape starts around 1 m/s. P3 still had car contacts. P2 and P4 retained the complete normalized trace, end row and player summary digests.
* The five previously changed starts without wall impacts all retained the complete normalized position trace at the baseline frame count. One preserved three local scrape starts. The corresponding 68 installed CPU pilot cases on the opt-in build gave 52 unchanged complete results. The 16 changed cases all had prior wall impacts. In the ten affected MAP3 starts the total reset count fell from 30 to zero. This pilot does not cover every installed combination.

The change is limited to the explicit local S2 automatic driver before the finish. Bound the cost to two arcs of up to 16 footprint queries and five entry refinements per decision, with the second arc needed only on a predicted impact. These are sample tests. They cannot guarantee clearance between samples or predict traffic, future surface changes or the precise response of the steering actuator. No comparison to historical lap times or original behaviour is implied.

## Wider comparison

The expanded CPU sweep found further changes without a prior high-speed wall contact in the player log. Compare steering demand, individual predicted contacts and actual contacts against the last integrated clearance baseline. Preserve the existing bend and scrape controls.

The full comparison on the prior candidate identified 29 such changes among 960 starts. The aggregate solver counters confirmed no wall impacts in 28, while one had three impacts below the player's reporting threshold. On three representative descents the unnecessary correction occurred just once in the first minute. The command was well inside the steering range. Its predicted contact was about 7 cm above the box base with only 1.2–1.3 m of advance. The alternative would shift the predicted centre less than 3 mm there. Other changes affected brief glances on sloping bends. Checking the present steering angle as a second forecast rejected the useful corrections on both problem approaches while still allowing some of these glances.

The prediction translates the box vertically along the line but holds the current pitch. Restrict its use to approaches where carrying that pitch through the lookahead changes height by at most one body clearance. This uses the car's own dimensions. It skips unreliable projections before any wall queries. It deliberately leaves actual strikes on steeper grades for separate investigation. On each mirrored test bend, repeat the steering decisions with the current pose pitched at the start of the level road. Removing the pitch guard failed those two checks. All 654 native checks passed with the guard.

The final focused release run used eight three-lap starts. The three descent controls, one minor-impact control and two scrape-only controls all returned to their complete normalized baseline position traces. The verbose log confirms three local impacts at 2.3 m/s on the minor-impact run and three scrape starts around 0.1 m/s on each scrape-only run. Both affected MAP3 starts retained the successful traces through the finish with zero resets. The additional pitch check cannot introduce a new steering correction on a path previously left untouched.
