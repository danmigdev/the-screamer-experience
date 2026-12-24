#include "S1RaceEnd.h"

#include <algorithm>
#include <cmath>
#include <cstdio>

using namespace s1race;

int S1StartLight(double raceClock)
{
    // The lights' own clock runs from the race's start (kCountdown before GO).
    const double t = raceClock + double(kCountdown) + 1e-6; // (a clock summed from frame steps lands a hair short)
    if (t < 0.0) return 0;
    const int step = int(std::floor(t / double(kLightStep)));
    return step < kLightSprites ? step : -1;
}

float S1CentredX(float width)
{
    // Measured on every end and PLAY AGAIN? line: the line starts at 2 * floor((320 - width / 2) / 2), i.e. centred on
    // the low-resolution set's two-pixel grid.
    return 2.0f * std::floor((320.0f - 0.5f * width) * 0.5f);
}

std::string S1RaceClockText(double seconds)
{
    const long total = std::max(0L, long(std::floor(seconds * 100.0 + 1e-3)));
    char buf[32];
    std::snprintf(buf, sizeof(buf), "%02ld:%02ld:%02ld", std::min(99L, total / 6000), (total / 100) % 60, total % 100);
    return buf;
}

std::vector<S1EndLine> S1EndScreenLines(const std::vector<std::string>& text, bool finished, int position, double total)
{
    auto line = [&](size_t i) { return i < text.size() ? text[i] : std::string(); };
    std::vector<S1EndLine> out;
    if (!finished)
    {
        if (!line(kTimeOver).empty()) out.push_back({line(kTimeOver), kEndLineY});
        return out;
    }
    if (position == 1 && !line(kGreat).empty()) out.push_back({line(kGreat), kGreatY});
    const std::string ordinal = position >= 1 && position <= 10 ? line(kFirstOrdinal + size_t(position - 1)) : std::string();
    const std::string word = line(kPositionWord);
    if (!ordinal.empty() || !word.empty())
        out.push_back({ordinal.empty() ? word : word.empty() ? ordinal : ordinal + " " + word, kEndLineY});
    out.push_back({S1RaceClockText(total), kEndTimeY});
    return out;
}

void S1RaceEnd::Begin(bool finished, int position, double total)
{
    active_ = true;
    finished_ = finished;
    position_ = position;
    total_ = total;
    time_ = 0.0;
}

void S1RaceEnd::Advance(double dt)
{
    if (active_ && dt > 0.0) time_ += dt;
}

bool S1RaceEnd::AskDue(bool commentaryPending) const
{
    return active_ && !commentaryPending && time_ >= kEndHold - 1e-9;
}

void S1PlayAgain::Open()
{
    if (open_) return;
    open_ = true;
    time_ = 0.0;
    leave_ = -1.0;
    choice_ = Choice::Yes;
}

void S1PlayAgain::Advance(double dt)
{
    if (!open_ || dt <= 0.0) return;
    time_ += dt;
    if (leave_ >= 0.0) leave_ += std::min(dt, 0.1); // a slow frame is no jump
}

bool S1PlayAgain::Up()
{
    if (!Asked() || Leaving() || choice_ == Choice::Yes) return false;
    choice_ = Choice::Yes;
    return true;
}

bool S1PlayAgain::Down()
{
    if (!Asked() || Leaving() || choice_ == Choice::No) return false;
    choice_ = Choice::No;
    return true;
}

bool S1PlayAgain::Accept()
{
    if (!Asked() || Leaving()) return false;
    leave_ = 0.0;
    return true;
}

bool S1PlayAgain::Escape()
{
    if (!Asked() || Leaving()) return false;
    choice_ = Choice::No;
    leave_ = 0.0;
    return true;
}

float S1PlayAgain::Level() const
{
    if (leave_ < 0.0) return 1.0f;
    return float(std::clamp(1.0 - leave_ / kLeaveFade, 0.0, 1.0));
}

bool S1PlayAgain::LitNow() const
{
    // From the question's first frame: dim for kBlinkHalf, lit for kBlinkHalf, and so on (a free-running clock: a change
    // of the choice keeps its phase).
    const double t = AskTime();
    if (t < 0.0) return false;
    return (long(std::floor(t / kBlinkHalf)) & 1) == 1;
}

float S1PlayAgain::Darkening()
{
    float k = 1.0f;
    for (int i = 0; i < kDarkenSteps; ++i) k *= kDarken;
    return k;
}
