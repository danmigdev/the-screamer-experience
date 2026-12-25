#pragma once

// The announcer watches a copy of the race state. It has no access to the
// driving model's random stream or its clocks, and runs unchanged offline.
#include <array>
#include <cstddef>
#include <vector>

namespace s1audio
{
enum class Call
{
    None, Three, Two, One, Go, Checkpoint, Lap, LastLap, Record, Crash, Skid, HitCar,
    WrongWay, Stopped, Bend, Lead, LostLead, Pressure, Hurry, Lapped, LastPlace,
    Win, Lose, TimeOver, Cones, Perfect, Count
};

struct SpeechFrame
{
    bool enabled = false, started = false, finished = false, timeOver = false;
    bool attackLost = false, perfect = false, cones = false, replay = false;
    bool crash = false, hitCar = false, skidding = false, closeRival = false;
    int position = 1, cars = 1, lap = 1, laps = 1, refills = 0, bend = -1;
    unsigned lapped = 0;
    double clock = 0, target = 0;
    float speed = 0, progress = 0, remaining = -1;
};

class Commentary
{
public:
    void Observe(const SpeechFrame& now);
    void Stop();
    Call Next();
    bool Pending() const { return count_ != 0; }
    Call Front() const { return count_ ? queue_[0] : Call::None; }

private:
    // Hold one short sequence. A delayed driving hint no longer makes sense
    // after a lap crossing or when the car has reached a result.
    std::array<Call, 4> queue_{};
    size_t count_ = 0;
    SpeechFrame previous_;
    double stopped_ = 0, backwards_ = 0, skid_ = 0, impactAfter_ = 0, pressureAfter_ = 15;
    bool seen_ = false, coneCall_ = false, lastCalled_ = false;
    struct Event { double time; Call call; };
    std::vector<Event> history_;
    size_t cursor_ = 0;
    void Queue(Call call);
};
} // namespace s1audio
