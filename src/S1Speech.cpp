#include "S1Speech.h"
#include "S1RaceEnd.h"

#include <algorithm>
#include <utility>

namespace s1audio
{
void Commentary::Stop()
{
    // Keep only the calls that actually started, for the instant replay.
    // These are session-local and never added to the replay file.
    auto played = std::move(history_);
    *this = {};
    history_ = std::move(played);
}

void Commentary::Queue(Call call)
{
    if (count_ == queue_.size()) return;
    for (size_t i = 0; i < count_; ++i)
        if (queue_[i] == call) return;
    queue_[count_++] = call;
}

Call Commentary::Next()
{
    if (!count_) return Call::None;
    const auto call = queue_.front();
    if (!previous_.replay && history_.size() < 4096) history_.push_back({previous_.clock, call});
    --count_;
    for (size_t i = 0; i < count_; ++i) queue_[i] = queue_[i + 1];
    return call;
}

void Commentary::Observe(const SpeechFrame& now)
{
    if (!now.enabled)
    {
        if (seen_) *this = {};
        return;
    }
    if (seen_ && now.clock < previous_.clock) Stop();
    const auto before = seen_ ? previous_ : now;
    const bool first = !seen_;
    previous_ = now;
    seen_ = true;
    const double t = now.clock;
    if (first && !now.replay) history_.clear();
    if (now.replay && !history_.empty())
    {
        while (cursor_ < history_.size() && history_[cursor_].time <= t) Queue(history_[cursor_++].call);
        return;
    }
    const double dt = std::clamp(t - before.clock, 0.0, .25);
    if (now.finished || now.timeOver)
    {
        if (first || !(before.finished || before.timeOver))
        {
            count_ = 0;
            if (now.finished && now.laps > 1 && now.target > 0 && now.target < before.target) Queue(Call::Record);
            if (now.timeOver) Queue(Call::TimeOver);
            else if (now.perfect) Queue(Call::Perfect);
            else Queue(now.position == 1 && !now.attackLost ? Call::Win : Call::Lose);
        }
        return;
    }

    // Use the display's rounding at light changes even when accumulated
    // frame steps fall just short. The live HUD stores a float race clock.
    auto light = [](const SpeechFrame& f) {
        return S1StartLight(f.replay ? f.clock : double(float(f.clock)));
    };
    const int step = light(now);
    if (step >= 0 && (first || step != light(before)))
    {
        constexpr Call start[] = {Call::Three, Call::Two, Call::One, Call::Go};
        count_ = 0;
        Queue(start[step]);
    }
    if (t < 0 || now.replay) return;

    if (now.lap > before.lap)
    {
        count_ = 0;
        Queue(now.lap == now.laps ? Call::LastLap : Call::Lap);
        if (now.target > 0 && now.target < before.target) Queue(Call::Record);
    }
    else if (now.refills > before.refills && before.started) Queue(Call::Checkpoint);
    if (now.bend >= 0 && now.bend != before.bend) Queue(Call::Bend);
    if (now.cones && !coneCall_)
    {
        coneCall_ = true;
        Queue(Call::Cones);
    }
    if (now.cars > 1)
    {
        if (now.started && before.started && now.position != before.position)
        {
            if (now.position == 1) Queue(Call::Lead);
            else if (before.position == 1) Queue(Call::LostLead);
        }
        if (now.position != now.cars) lastCalled_ = false;
        else if (!lastCalled_ && t >= 10)
        {
            Queue(Call::LastPlace);
            lastCalled_ = true;
        }
        if (now.position == 1 && before.position == 1 && now.closeRival && now.started && t >= pressureAfter_)
        {
            Queue(Call::Pressure);
            pressureAfter_ = t + 30;
        }
        if (now.lapped > before.lapped) Queue(Call::Lapped);
    }
    if (now.started && before.remaining > 5 && now.remaining > 0 && now.remaining <= 5) Queue(Call::Hurry);
    if ((now.crash || now.hitCar) && t >= impactAfter_)
    {
        Queue(now.crash ? Call::Crash : Call::HitCar);
        impactAfter_ = t + 4;
    }
    stopped_ = now.speed < 1 ? stopped_ + dt : 0;
    backwards_ = now.progress < before.progress && now.speed > 3 ? backwards_ + dt : 0;
    skid_ = now.skidding && now.speed > 5 ? skid_ + dt : 0;
    if (stopped_ >= 8) { Queue(Call::Stopped); stopped_ = 0; }
    if (backwards_ > 1.5) { Queue(Call::WrongWay); backwards_ = -5; }
    if (skid_ > 1.2) { Queue(Call::Skid); skid_ = -6; }
}
} // namespace s1audio
