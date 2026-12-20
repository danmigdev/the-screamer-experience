#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace destruction
{
constexpr unsigned kDuelTicks = 5 * 60 * 120; // driving time after the held grid
unsigned DamagePercent(float fraction);
// Settle both impacts first. Return -2 while racing, -1 for a fresh
// rematch, or the winning arena slot (0 or 1).
int DecideDuel(bool firstRunning, bool secondRunning, float firstDamage, float secondDamage, unsigned ticks);

// Entrant numbers stay with the drivers throughout the tournament. The
// active arena only has two slots. Driver 0 is the player, -1 is empty.
struct Duel
{
    int first = -1, second = -1, winner = -1;
    size_t round = 0, match = 0;
    bool bye = false;
    unsigned attempts = 0, draws = 0;
    enum class Tie { None, DoubleFailure, Stalemate };
    Tie tie = Tie::None;
    bool onDamage = false;

    bool Ready() const { return first >= 0 && second >= 0 && winner < 0; }
    bool HasPlayer() const { return first == 0 || second == 0; }
};

class Playoffs
{
public:
    // A successful Start replaces any old draw and invalidates its tickets.
    // The top seeds get any byes. Rounds and matches are zero-based.
    bool Start(size_t entrants);
    void Leave();
    bool Active() const { return entrants_ > 0 && champion_ < 0; }
    size_t Entrants() const { return entrants_; }
    size_t RoundCount() const { return rounds_; }
    size_t RoundSize(size_t round) const;
    const Duel* At(size_t round, size_t match) const;
    const Duel* Next() const; // includes a duel already in progress
    const Duel* Previous() const { return previous_.first < 0 ? nullptr : &previous_; }
    int Champion() const { return champion_; }
    bool PlayerAlive() const { return playerAlive_; }
    bool Rematch() const;
    bool InProgress() const { return activeTicket_ != 0; }

    // Every nonzero ticket starts a new match with fresh cars, including
    // retries. Place first and second in the two opposing grid slots.
    uint64_t Begin();
    // Call after both cars' damage has settled for the same simulation step.
    // True means a result was consumed. A draw leaves the pairing in place.
    bool Finish(uint64_t ticket, bool firstRunning, bool secondRunning, bool timedOut = false,
                float firstDamage = 0, float secondDamage = 0);
    bool Interrupt(uint64_t ticket);

private:
    // Ten entrants fit in a sixteen-slot draw with at most four rounds.
    static constexpr size_t kMaxEntrants = 10;
    std::array<Duel, 15> bracket_{};
    size_t entrants_ = 0, slots_ = 0, rounds_ = 0;
    int champion_ = -1;
    bool playerAlive_ = false;
    uint64_t sequence_ = 0, activeTicket_ = 0;
    Duel previous_{};

    Duel& Pair(size_t round, size_t match);
    void Advance(Duel& duel, int driver);
};
}
