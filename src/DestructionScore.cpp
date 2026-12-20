#include "DestructionScore.h"

#include <algorithm>
#include <climits>
#include <cmath>
#include <tuple>

namespace destruction
{
bool CircuitScore::Reset(size_t cars, unsigned gatesPerLap, unsigned laps)
{
    *this = {};
    if (cars < 2 || cars > INT_MAX || gatesPerLap < 2 || gatesPerLap > INT_MAX || !laps) return false;
    gatesPerLap_ = gatesPerLap;
    required_ = uint64_t(gatesPerLap) * laps;
    cars_.resize(cars);
    lastCrossing_.resize(cars);
    return true;
}

int CircuitScore::NextGate(size_t slot) const
{
    if (slot >= cars_.size() || !cars_[slot].Active()) return -1;
    return int(cars_[slot].gates % gatesPerLap_);
}

unsigned CircuitScore::CompletedLaps(size_t slot) const
{
    return slot < cars_.size() ? unsigned(cars_[slot].gates / gatesPerLap_) : 0;
}

bool CircuitScore::Cross(size_t slot, unsigned gate, uint64_t tick)
{
    if (gate >= gatesPerLap_ || NextGate(slot) != int(gate) || tick < tick_) return false;
    auto& car = cars_[slot];
    if (car.gates && lastCrossing_[slot] == tick) return false;
    lastCrossing_[slot] = tick_ = tick;
    if (++car.gates == required_)
    {
        car.finished = true;
        car.finishTick = tick;
    }
    return true;
}

bool CircuitScore::Knockout(uint64_t tick, size_t victim, int driver)
{
    if (victim >= cars_.size() || !cars_[victim].Active() || tick < tick_) return false;
    auto& car = cars_[victim];
    car.disabled = true;
    car.outTick = tick_ = tick;
    // The damage solver has already assigned the responsible driver. Every
    // victim retires exactly once, including self-inflicted and wall losses.
    if (driver >= 0 && size_t(driver) < cars_.size() && size_t(driver) != victim)
    {
        auto& attacker = cars_[driver];
        if (attacker.Active() || (attacker.disabled && attacker.outTick == tick)) ++attacker.knockouts;
    }
    return true;
}

void CircuitScore::Cutoff(uint64_t tick)
{
    if (tick < tick_) return;
    tick_ = tick;
    for (auto& car : cars_)
    {
        if (!car.Active()) continue;
        car.retired = true;
        car.outTick = tick;
    }
}

bool CircuitScore::Complete() const
{
    return !cars_.empty() && std::none_of(cars_.begin(), cars_.end(), [](const Driver& car) { return car.Active(); });
}

CircuitScore::Classification CircuitScore::Classify(CircuitRule rule, uint64_t penaltyTicks,
                                                    const std::vector<float>& progress) const
{
    Classification result;
    auto& rows = result.rows;
    rows.resize(cars_.size());
    uint64_t firstQualified = UINT64_MAX;
    for (size_t i = 0; i < cars_.size(); ++i)
    {
        auto& row = rows[i];
        static_cast<Driver&>(row) = cars_[i];
        row.slot = i;
        if (row.Active() && i < progress.size() && std::isfinite(progress[i]))
            row.progress = std::clamp(progress[i], 0.0f, 1.0f);
        if (!row.finished) continue;
        row.finishRank = 1;
        for (const auto& other : cars_)
            if (other.finished && other.finishTick < row.finishTick) ++row.finishRank;
        row.eligible = rule == CircuitRule::Penalty || row.knockouts != 0;
        if (row.eligible) firstQualified = std::min(firstQualified, row.finishTick);
        if (rule == CircuitRule::Penalty && !row.knockouts)
            row.penaltyTicks = std::min(penaltyTicks, UINT64_MAX - row.finishTick);
        row.classifiedTick = row.finishTick + row.penaltyTicks;
    }

    // B requires a knockout only for first place. After the earliest
    // qualifying finisher(s), retain the road order for everyone else.
    const auto key = [&](const Standing& row) {
        const bool promoted = rule == CircuitRule::RequireKnockout && row.eligible && row.finishTick == firstQualified;
        const int group = row.finished ? (promoted ? 0 : 1) : (row.Active() ? 2 : 3);
        return std::make_tuple(group, row.finished ? row.classifiedTick : required_ - row.gates, -row.progress);
    };
    std::stable_sort(rows.begin(), rows.end(), [&](const Standing& a, const Standing& b) { return key(a) < key(b); });
    for (size_t i = 0; i < rows.size(); ++i)
        rows[i].rank = i && key(rows[i]) == key(rows[i - 1]) ? rows[i - 1].rank : i + 1;
    if (!Complete()) return result;
    if (!rows.front().finished) result.result = CircuitResult::NoFinish;
    else if (!rows.front().eligible) result.result = CircuitResult::NoQualifier;
    else if (rows.size() > 1 && rows[1].rank == 1) result.result = CircuitResult::Tie;
    else
    {
        result.result = CircuitResult::Winner;
        result.winner = int(rows.front().slot);
    }
    return result;
}
} // namespace destruction
