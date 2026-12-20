// An invented field with stable seed numbers. No cars, renderer or save files.
#include "DestructionPlayoffs.h"

#include <array>
#include <cassert>
#include <cstdio>

namespace
{
using namespace destruction;

void TestDuelLimit()
{
    assert(kDuelTicks == 300 * 120);
    assert(DecideDuel(true, true, 0.7f, 0.4f, 90 * 120) == -2);
    assert(DamagePercent(-0.2f) == 0 && DamagePercent(0) == 0);
    assert(DamagePercent(0.009f) == 0 && DamagePercent(0.01f) == 1);
    assert(DamagePercent(0.99999f) == 99 && DamagePercent(1) == 100 && DamagePercent(1.1f) == 100);
    for (unsigned ticks : {0u, kDuelTicks - 1, kDuelTicks, kDuelTicks + 1})
    {
        // A knockout on the last tick wins even if the older damage
        // values favoured the losing slot.
        assert(DecideDuel(true, false, 0.9f, 0.1f, ticks) == 0);
        assert(DecideDuel(false, true, 0.1f, 0.9f, ticks) == 1);
        assert(DecideDuel(false, false, 1, 1, ticks) == -1);
        assert(DecideDuel(true, true, 0.419f, 0.411f, ticks) == (ticks < kDuelTicks ? -2 : -1));
        assert(DecideDuel(true, true, 0.499f, 0.5f, ticks) == (ticks < kDuelTicks ? -2 : 0));
        assert(DecideDuel(true, true, 0.5f, 0.499f, ticks) == (ticks < kDuelTicks ? -2 : 1));
    }

    Playoffs bracket;
    assert(bracket.Start(4));
    const uint64_t opening = bracket.Begin();
    assert(!bracket.Finish(opening, true, true, false, 0.4f, 0.5f));
    assert(bracket.InProgress() && !bracket.Previous());
    assert(bracket.Finish(opening, true, true, true, 0.419f, 0.411f));
    assert(bracket.Rematch() && !bracket.Previous()->onDamage && bracket.PlayerAlive());
    const uint64_t retry = bracket.Begin();
    assert(!bracket.Finish(opening, true, true, true, 0.4f, 0.5f));
    assert(bracket.Finish(retry, true, true, true, 0.5f, 0.499f));
    const auto* first = bracket.Previous();
    assert(first->onDamage && first->winner == first->second && first->tie == Duel::Tie::None);
    assert(first->draws == 1 && !bracket.PlayerAlive() && !bracket.Rematch());
    assert(bracket.Finish(bracket.Begin(), true, false, true, 0.5f, 1));
    assert(!bracket.Previous()->onDamage && bracket.At(0, 0)->onDamage);
    const int finalist = bracket.Next()->first;
    assert(bracket.Finish(bracket.Begin(), true, true, true, 0.2f, 0.4f));
    assert(bracket.Previous()->onDamage && bracket.Champion() == finalist);
}

void TestFields()
{
    Playoffs bracket;
    for (size_t count = 2; count <= 10; ++count)
    {
        std::array<unsigned, 10> championships{};
        // A tournament has count-1 decisions, independent of byes. Exhaust
        // every first/second winner sequence, including spectator rounds.
        for (unsigned outcomes = 0; outcomes < (1u << (count - 1)); ++outcomes)
        {
            assert(bracket.Start(count));
            assert(bracket.Entrants() == count && bracket.Active());
            assert(!bracket.InProgress() && !bracket.Rematch() && !bracket.Previous());
            assert(!bracket.At(bracket.RoundCount(), 0) && !bracket.At(SIZE_MAX, 0));
            std::array<unsigned, 10> seen{};
            size_t byes = 0;
            for (size_t r = 0; r < bracket.RoundCount(); ++r)
            {
                const size_t size = bracket.RoundSize(r);
                assert(size > 0 && !bracket.At(r, size));
                if (r) assert(size * 2 == bracket.RoundSize(r - 1));
                for (size_t m = 0; m < size; ++m)
                {
                    const Duel& pair = *bracket.At(r, m);
                    assert(pair.round == r && pair.match == m && pair.attempts == 0);
                    if (r != 0)
                    {
                        assert(pair.winner == -1 && !pair.bye);
                        continue;
                    }
                    assert(pair.first >= 0 && size_t(pair.first) < count);
                    ++seen[pair.first];
                    if (pair.bye)
                    {
                        ++byes;
                        assert(pair.second == -1 && !pair.Ready() && pair.winner == pair.first);
                        const auto& next = *bracket.At(1, m / 2);
                        assert((m % 2 ? next.second : next.first) == pair.first);
                    }
                    else
                    {
                        assert(pair.Ready() && size_t(pair.second) < count);
                        ++seen[pair.second];
                    }
                }
            }
            assert(count + byes == bracket.RoundSize(0) * 2);
            for (size_t i = 0; i < count; ++i) assert(seen[i] == 1);

            unsigned played = 0;
            std::array<bool, 10> eliminated{};
            size_t round = 0;
            while (bracket.Active())
            {
                assert(played < count - 1 && bracket.Champion() == -1);
                const Duel* duel = bracket.Next();
                assert(duel && duel->Ready() && !duel->bye);
                assert(duel->round >= round && duel->first != duel->second);
                round = duel->round;
                assert(size_t(duel->first) < count && size_t(duel->second) < count);
                assert(!eliminated[duel->first] && !eliminated[duel->second]);
                if (duel->HasPlayer()) assert(duel->first == 0);
                if (round > 0)
                {
                    assert(duel->first == bracket.At(round - 1, 2 * duel->match)->winner);
                    assert(duel->second == bracket.At(round - 1, 2 * duel->match + 1)->winner);
                }
                const uint64_t ticket = bracket.Begin();
                assert(ticket && bracket.InProgress() && duel->attempts == 1);
                const bool first = (outcomes & (1u << played)) != 0;
                const int winner = first ? duel->first : duel->second;
                eliminated[first ? duel->second : duel->first] = true;
                assert(bracket.Finish(ticket, first, !first));
                assert(bracket.Previous()->winner == winner && duel->winner == winner);
                assert(!bracket.InProgress() && !bracket.Finish(ticket, !first, first));
                assert(bracket.PlayerAlive() == !eliminated[0]);
                ++played;
            }
            assert(played == count - 1 && !bracket.Next() && bracket.Begin() == 0);
            const int winner = bracket.Champion();
            assert(winner >= 0 && size_t(winner) < count && !eliminated[winner]);
            assert(bracket.Previous()->winner == winner);
            assert(bracket.At(bracket.RoundCount() - 1, 0)->winner == winner);
            ++championships[winner];
        }
        for (size_t i = 0; i < count; ++i) assert(championships[i] > 0);
    }
}

void TestAttempts()
{
    Playoffs bracket;
    assert(!bracket.Active() && !bracket.Next() && !bracket.PlayerAlive());
    assert(!bracket.Start(1) && !bracket.Start(11) && !bracket.Start(0));
    assert(!bracket.Finish(0, true, false) && !bracket.Interrupt(0));
    assert(bracket.Start(3));
    const auto* bye = bracket.At(0, 0);
    assert(bye && bye->bye && bye->winner == 0);
    const auto* duel = bracket.Next();
    assert(duel && !duel->HasPlayer());
    const uint64_t initial = bracket.Begin();
    assert(initial && !bracket.Begin() && !bracket.Start(11));
    assert(bracket.InProgress() && !bracket.Finish(initial, true, true));
    assert(bracket.Finish(initial, false, false));
    assert(bracket.Rematch() && bracket.Next() == duel && duel->draws == 1);
    assert(bracket.Previous()->tie == Duel::Tie::DoubleFailure);
    assert(bracket.PlayerAlive() && bracket.At(1, 0)->second == -1);

    // Every retry gets a fresh match identifier. The previous result remains
    // stable while the HUD presents an interrupted or repeated duel.
    const uint64_t retry = bracket.Begin();
    assert(retry && retry != initial && bracket.Previous()->attempts == 1);
    assert(!bracket.Interrupt(initial) && !bracket.Finish(initial, true, false));
    assert(bracket.Interrupt(retry) && !bracket.Interrupt(retry));
    assert(!bracket.Finish(retry, true, false) && bracket.Next() == duel && duel->winner < 0);
    const uint64_t fresh = bracket.Begin();
    assert(fresh && fresh != retry);
    assert(bracket.Finish(fresh, true, true, true));
    assert(bracket.Rematch() && duel->draws == 2 && duel->tie == Duel::Tie::Stalemate);
    const uint64_t fourth = bracket.Begin();
    assert(bracket.Finish(fourth, false, true));
    assert(!bracket.Rematch() && duel->winner == duel->second && duel->attempts == 4);
    assert(bracket.Next()->first == 0 && bracket.Next()->second == duel->winner);
    assert(bracket.Previous()->tie == Duel::Tie::None);
    const uint64_t final = bracket.Begin();
    assert(bracket.Finish(final, false, true));
    assert(!bracket.PlayerAlive() && bracket.Champion() == duel->winner);
}

void TestRestart()
{
    Playoffs bracket;
    assert(bracket.Start(5));
    const uint64_t old = bracket.Begin();
    assert(bracket.Start(5));
    const uint64_t current = bracket.Begin();
    assert(current != old && !bracket.Finish(old, true, false));
    assert(bracket.Finish(current, true, false));
    assert(bracket.Next()->HasPlayer());
    assert(bracket.Finish(bracket.Begin(), false, true));
    assert(!bracket.PlayerAlive() && bracket.Active() && !bracket.Next()->HasPlayer());
    const auto spectator = bracket.Begin();
    bracket.Leave();
    assert(!bracket.Active() && !bracket.InProgress() && !bracket.Previous());
    assert(bracket.Entrants() == 0 && !bracket.RoundCount() && bracket.Champion() < 0);
    assert(bracket.Start(2));
    const auto championship = bracket.Begin();
    assert(!bracket.Finish(spectator, false, true) && !bracket.Interrupt(spectator));
    assert(bracket.Finish(championship, true, false) && bracket.Champion() == 0);
}
}

int main()
{
    TestDuelLimit();
    TestFields();
    TestAttempts();
    TestRestart();
    std::puts("Destruction playoffs passed");
}
