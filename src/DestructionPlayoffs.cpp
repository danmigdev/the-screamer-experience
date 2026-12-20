#include "DestructionPlayoffs.h"

namespace destruction
{
unsigned DamagePercent(float fraction)
{
    if (!(fraction > 0)) return 0;
    return fraction >= 1 ? 100u : unsigned(fraction * 100);
}

int DecideDuel(bool firstRunning, bool secondRunning, float firstDamage, float secondDamage, unsigned ticks)
{
    if (firstRunning != secondRunning) return firstRunning ? 0 : 1;
    if (!firstRunning) return -1;
    if (ticks < kDuelTicks) return -2;
    // The displayed damage is the tiebreaker. Sub-percent differences
    // are invisible to the players and must still produce a rematch.
    const unsigned first = DamagePercent(firstDamage), second = DamagePercent(secondDamage);
    if (first == second) return -1;
    return first < second ? 0 : 1;
}

size_t Playoffs::RoundSize(size_t round) const
{
    return round < rounds_ ? slots_ >> (round + 1) : 0;
}

const Duel* Playoffs::At(size_t round, size_t match) const
{
    if (match >= RoundSize(round)) return nullptr;
    return &bracket_[slots_ - (slots_ >> round) + match];
}

Duel& Playoffs::Pair(size_t round, size_t match)
{
    return bracket_[slots_ - (slots_ >> round) + match];
}

void Playoffs::Leave()
{
    // Keep an old completion from matching the next tournament's first duel.
    const uint64_t sequence = sequence_;
    *this = Playoffs{};
    sequence_ = sequence;
}

bool Playoffs::Start(size_t entrants)
{
    if (entrants < 2 || entrants > kMaxEntrants) return false;
    Leave();
    playerAlive_ = true;
    entrants_ = entrants;
    slots_ = 1;
    while (slots_ < entrants)
    {
        slots_ *= 2;
        ++rounds_;
    }
    for (size_t r = 0; r < rounds_; ++r)
        for (size_t m = 0; m < RoundSize(r); ++m)
        {
            auto& duel = Pair(r, m);
            duel.round = r;
            duel.match = m;
        }

    // Expand each seed into its pairing with the complementary seed.
    // The top two occupy opposite halves, even with an incomplete field.
    std::array<size_t, 16> seeds{};
    for (size_t size = 1; size < slots_; size *= 2)
        for (size_t i = size; i > 0; --i)
        {
            const size_t seed = seeds[i - 1];
            seeds[2 * i - 2] = seed;
            seeds[2 * i - 1] = 2 * size - 1 - seed;
        }
    for (size_t i = 0; i < RoundSize(0); ++i)
    {
        auto& duel = Pair(0, i);
        duel.first = int(seeds[2 * i]);
        const size_t opponent = seeds[2 * i + 1];
        if (opponent < entrants)
            duel.second = int(opponent);
        else
        {
            duel.bye = true;
            Advance(duel, duel.first);
        }
    }
    return true;
}

void Playoffs::Advance(Duel& duel, int driver)
{
    duel.winner = driver;
    if (duel.round + 1 == rounds_)
        champion_ = driver;
    else
    {
        auto& next = Pair(duel.round + 1, duel.match / 2);
        if (duel.match % 2 == 0)
            next.first = driver;
        else
            next.second = driver;
    }
}

const Duel* Playoffs::Next() const
{
    if (!Active()) return nullptr;
    for (const Duel& duel : bracket_)
        if (duel.Ready()) return &duel;
    return nullptr;
}

bool Playoffs::Rematch() const
{
    const Duel* duel = Next();
    return duel && duel->tie != Duel::Tie::None;
}

uint64_t Playoffs::Begin()
{
    const Duel* duel = Next();
    if (!duel || InProgress() || sequence_ == UINT64_MAX) return 0;
    ++Pair(duel->round, duel->match).attempts;
    activeTicket_ = ++sequence_;
    return activeTicket_;
}

bool Playoffs::Interrupt(uint64_t ticket)
{
    if (!ticket || ticket != activeTicket_) return false;
    activeTicket_ = 0;
    return true;
}

bool Playoffs::Finish(uint64_t ticket, bool firstRunning, bool secondRunning, bool timedOut,
                      float firstDamage, float secondDamage)
{
    if (!ticket || ticket != activeTicket_) return false;
    const int result = DecideDuel(firstRunning, secondRunning, firstDamage, secondDamage, timedOut ? kDuelTicks : 0);
    if (result == -2) return false;
    const Duel* current = Next();
    if (!current) return false;
    auto& duel = Pair(current->round, current->match);
    activeTicket_ = 0;
    if (result == -1)
    {
        ++duel.draws;
        duel.tie = firstRunning ? Duel::Tie::Stalemate : Duel::Tie::DoubleFailure;
    }
    else
    {
        duel.tie = Duel::Tie::None;
        duel.onDamage = firstRunning && secondRunning;
        const int winner = result == 0 ? duel.first : duel.second;
        if (duel.HasPlayer() && winner != 0) playerAlive_ = false;
        Advance(duel, winner);
    }
    previous_ = duel;
    return true;
}
}
