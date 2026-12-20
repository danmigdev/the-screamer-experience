#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

namespace destruction
{
enum class CircuitRule { Penalty, RequireKnockout };
enum class CircuitResult { Running, Winner, Tie, NoFinish, NoQualifier };

// All times are elapsed simulation ticks from green. No penalty or rule
// is baked into the event history, so both alternatives can be compared.
class CircuitScore
{
public:
    struct Driver
    {
        uint64_t gates = 0, finishTick = 0, outTick = 0;
        size_t knockouts = 0;
        bool finished = false, disabled = false, retired = false;
        bool Active() const { return !finished && !disabled && !retired; }
    };
    struct Standing : Driver
    {
        size_t slot = 0, rank = 0, finishRank = 0; // ranks start at one, zero means no finish
        uint64_t penaltyTicks = 0, classifiedTick = 0;
        float progress = 0; // fraction of the current leg, used for live positions only
        bool eligible = false;
    };
    struct Classification
    {
        std::vector<Standing> rows;
        CircuitResult result = CircuitResult::Running;
        int winner = -1; // only set for a single winner
    };

    bool Reset(size_t cars, unsigned gatesPerLap, unsigned laps);
    // Submit events chronologically. Resolve all knockouts in a tick first,
    // then forward gate crossings, then any time limit.
    bool Knockout(uint64_t tick, size_t victim, int driver);
    bool Cross(size_t slot, unsigned gate, uint64_t tick);
    void Cutoff(uint64_t tick);
    const Driver& Get(size_t slot) const { return cars_[slot]; }
    int NextGate(size_t slot) const; // zero-based, -1 if out or finished
    unsigned CompletedLaps(size_t slot) const;
    bool Complete() const;
    Classification Classify(CircuitRule rule, uint64_t penaltyTicks,
                            const std::vector<float>& progress = {}) const;

private:
    unsigned gatesPerLap_ = 0;
    uint64_t required_ = 0, tick_ = 0;
    std::vector<Driver> cars_;
    std::vector<uint64_t> lastCrossing_;
};
} // namespace destruction
