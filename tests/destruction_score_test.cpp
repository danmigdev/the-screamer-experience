#include "DestructionScore.h"

#include <cstdio>
#include <cstdlib>
#include <limits>

namespace
{
using namespace destruction;
constexpr auto A = CircuitRule::Penalty;
constexpr auto B = CircuitRule::RequireKnockout;

void Check(bool ok, const char* message)
{
    if (!ok)
    {
        std::fprintf(stderr, "Circuit classification failure: %s\n", message);
        std::exit(1);
    }
}

void CompareRules()
{
    CircuitScore s;
    Check(s.Reset(6, 2, 1), "valid race");
    for (size_t i = 0; i < 6; ++i) Check(s.Cross(i, 0, 10), "first checkpoint");
    Check(s.Knockout(20, 3, 1), "second finisher earns a knockout");
    Check(!s.Knockout(20, 3, 1) && !s.Knockout(21, 3, 2), "cannot farm a wreck");
    Check(s.Knockout(25, 4, 2) && s.Knockout(30, 5, 2), "two distinct opponents");
    Check(s.Cross(0, 1, 100) && s.Cross(1, 1, 110), "clean leader then knockout driver");
    const auto live = s.Classify(A, 15);
    Check(live.result == CircuitResult::Running && live.winner == -1 && live.rows.front().slot == 1,
          "provisional order before last finish");
    Check(s.Cross(2, 1, 150) && s.Complete(), "slowest finishes with two knockouts");
    const auto shortPenalty = s.Classify(A, 5);
    Check(shortPenalty.winner == 0 && shortPenalty.rows.front().classifiedTick == 105, "short penalty");
    const auto equal = s.Classify(A, 10);
    Check(equal.result == CircuitResult::Tie && equal.winner == -1 && equal.rows[0].rank == 1 &&
          equal.rows[1].rank == 1 && equal.rows[2].rank == 3, "equal adjusted times share rank");
    const auto longPenalty = s.Classify(A, 15);
    Check(longPenalty.winner == 1 && longPenalty.rows.front().finishRank == 2 &&
          longPenalty.rows.front().penaltyTicks == 0, "earlier knockout finisher beats clean leader");
    const auto& clean = longPenalty.rows[1];
    Check(clean.slot == 0 && clean.finishRank == 1 && clean.finishTick == 100 && clean.penaltyTicks == 15 &&
          clean.classifiedTick == 115 && clean.rank == 2, "explain classification change");
    const auto qualify = s.Classify(B, 999);
    Check(qualify.winner == 1 && qualify.rows[1].slot == 0 && !qualify.rows[1].eligible &&
          qualify.rows[1].penaltyTicks == 0, "B changes winner without adding time");
    Check(qualify.rows[2].knockouts == 2 && qualify.rows[2].slot == 2 &&
          qualify.rows[0].knockouts == 1, "extra knockouts cannot replace finishing speed");
    Check(s.Classify(A, 0).winner == 0 && s.Get(0).finishTick == 100, "immutable results across alternatives");
    Check(!s.Knockout(151, 0, 1) && !s.Cross(0, 0, 152), "post-finish events do not change results");
}

void GatesAndProgress()
{
    CircuitScore s;
    Check(!s.Reset(3, 0, 1) && !s.Reset(3, 1, 2) && !s.Reset(3, 2, 0) && !s.Complete(), "invalid format");
    Check(s.Reset(3, 3, 2) && s.NextGate(0) == 0, "new race");
    Check(!s.Cross(0, 2, 1) && !s.Cross(1, 1, 1) && !s.Cross(3, 0, 1), "no shortcut or unknown slot");
    Check(s.Cross(0, 0, 3) && !s.Cross(0, 1, 3) && !s.Cross(0, 0, 4), "one crossing per tick and gate");
    Check(s.Cross(1, 0, 5) && !s.Cross(0, 1, 4), "stale crossing");
    const auto live = s.Classify(B, 0, {0.25f, 0.75f, 50.0f});
    Check(live.rows.front().slot == 1 && live.rows[1].slot == 0 && live.rows[2].slot == 2,
          "leg fraction cannot override a completed checkpoint");
    const auto invalid = s.Classify(A, 0, {std::numeric_limits<float>::quiet_NaN()});
    Check(invalid.rows[0].rank == invalid.rows[1].rank, "unknown progress leaves a tie");
    Check(s.Cross(0, 1, 6) && s.Cross(0, 2, 7) && s.NextGate(0) == 0 && s.CompletedLaps(0) == 1 &&
          !s.Get(0).finished, "one lap is not the finish");
    Check(!s.Cross(0, 2, 8) && !s.Cross(0, 1, 9), "no repeat lap or wrong branch");
    Check(s.Cross(0, 0, 10) && s.Cross(0, 1, 11) && s.Cross(0, 2, 12) && s.Get(0).finished &&
          s.CompletedLaps(0) == 2 && s.NextGate(0) == -1, "complete ordered race");
    s.Cutoff(11);
    Check(!s.Complete(), "stale timer");
    s.Cutoff(15);
    Check(s.Complete() && s.Get(1).retired && !s.Get(1).disabled && !s.Get(1).Active() &&
          s.Get(1).outTick == 15 && s.Get(2).knockouts == 0 && s.Classify(A, 4).winner == 0,
          "time limit retires unfinished drivers without mechanical losses");
    Check(!s.Cross(1, 1, 16) && !s.Knockout(17, 1, 0) && s.NextGate(1) == -1, "retired driver stays out");
}

void LastCarAndMutualLoss()
{
    CircuitScore s;
    s.Reset(3, 2, 1);
    Check(s.Knockout(5, 1, 1) && !s.Get(1).knockouts && s.Get(1).disabled, "self-loss cannot score");
    Check(s.Knockout(6, 2, 0) && !s.Complete() && s.Classify(B, 0).winner == -1,
          "sole survivor must still finish");
    Check(!s.Cross(2, 0, 6) && s.NextGate(2) == -1, "disabled driver cannot finish");
    Check(s.Cross(0, 0, 7) && s.Cross(0, 1, 8) && s.Classify(B, 0).winner == 0, "qualified survivor finishes");
    s.Reset(2, 2, 1);
    Check(s.Knockout(2, 0, 1) && s.Knockout(2, 1, 0) && s.Complete(), "mutual retirement");
    Check(s.Get(0).knockouts == 1 && s.Get(1).knockouts == 1, "same-tick credit for both drivers");
    for (const auto rule : {A, B})
        Check(s.Classify(rule, 0).result == CircuitResult::NoFinish &&
              s.Classify(rule, 0).winner == -1, "no finishers means no winner");
    s.Reset(3, 2, 1);
    Check(s.Knockout(1, 0, -1) && s.Knockout(2, 1, 0) && !s.Get(0).knockouts,
          "unassisted losses and previously retired attackers");
    s.Cutoff(9);
    Check(s.Classify(A, 7).result == CircuitResult::NoFinish, "unfinished survivor cannot win by timeout");
}

void CleanRaceAndTies()
{
    CircuitScore s;
    s.Reset(2, 2, 1);
    Check(s.Cross(0, 0, 1) && s.Cross(1, 0, 2) && s.Cross(1, 1, 3) && s.Cross(0, 1, 4), "clean race");
    const auto a = s.Classify(A, 10), b = s.Classify(B, 0);
    Check(a.winner == 1 && a.rows[1].classifiedTick == 14, "equal penalties keep road order");
    Check(b.result == CircuitResult::NoQualifier && b.winner == -1 && b.rows.front().slot == 1,
          "show road order without a qualified winner");
    s.Reset(5, 2, 1);
    Check(!s.Get(1).finished && !s.Get(1).knockouts && s.NextGate(1) == 0, "restart");
    Check(s.Knockout(1, 3, 1) && s.Knockout(1, 4, 2), "pair of qualifiers");
    for (size_t slot = 0; slot < 3; ++slot) Check(s.Cross(slot, 0, 2), "first gate");
    for (size_t slot = 0; slot < 3; ++slot) Check(s.Cross(slot, 1, 3), "simultaneous finishes");
    const auto tie = s.Classify(B, 0);
    Check(tie.result == CircuitResult::Tie && tie.winner == -1 && tie.rows[0].slot == 1 &&
          tie.rows[1].rank == 1 && tie.rows[2].slot == 0 && tie.rows[2].finishRank == 1 && tie.rows[2].rank == 3,
          "tied qualifiers ahead of unqualified finishers");
}
} // namespace

int main()
{
    CompareRules();
    GatesAndProgress();
    LastCarAndMutualLoss();
    CleanRaceAndTies();
    std::puts("Destruction circuit classification tests passed.");
    return 0;
}
