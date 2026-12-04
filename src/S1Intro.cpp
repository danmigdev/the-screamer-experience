#include "S1Intro.h"

#include <algorithm>

using namespace s1intro;

namespace
{
float Clamp01(double v) { return float(std::clamp(v, 0.0, 1.0)); }

// Part of an ease-out slide still to go: 1 at its start, 0 at rest (cubic, fast start, soft landing).
float EaseOutRemaining(double t, double start, double duration)
{
    const float u = 1.0f - Clamp01((t - start) / duration);
    return u * u * u;
}

// Part of an ease-in slide done: 0 at rest, 1 at its end (quadratic, it accelerates away).
float EaseInDone(double t, double start, double duration)
{
    const float u = Clamp01((t - start) / duration);
    return u * u;
}

std::string Trim(const std::string& s)
{
    size_t e = s.size();
    while (e > 0 && (s[e - 1] == ' ' || s[e - 1] == '\t' || s[e - 1] == '\r' || s[e - 1] == '\n')) --e;
    return s.substr(0, e);
}
} // namespace

S1Frame S1Frame::For(unsigned width, unsigned height)
{
    S1Frame f;
    f.sy = float(height) / 400.0f;
    f.sx = float(height) * (4.0f / 3.0f) / 640.0f;
    f.x0 = (float(width) - 640.0f * f.sx) * 0.5f;
    f.left = -f.x0 / f.sx;
    f.right = 640.0f + f.x0 / f.sx;
    return f;
}

float s1intro::LineX(float restX, float in, float out, float blockMinX, float blockMaxRight, const S1Frame& f)
{
    return restX + in * (f.right - blockMinX) - out * (blockMaxRight - f.left);
}

float s1intro::LogoSlideX(float restX, float extentRight, float in, float out, const S1Frame& f)
{
    return restX - (in + out) * (extentRight - f.left);
}

std::vector<S1CreditBlock> ParseCreditBlocks(const std::vector<std::string>& lines)
{
    std::vector<S1CreditBlock> blocks;
    S1CreditBlock current;
    int row = 0;
    for (const std::string& raw : lines)
    {
        if (!raw.empty() && raw[0] == '#')
        {
            blocks.push_back(current);
            current = S1CreditBlock();
            row = 0;
            continue;
        }
        const std::string text = Trim(raw);
        if (text.find_first_not_of(' ') != std::string::npos) current.lines.push_back({text, row});
        ++row;
    }
    if (!current.lines.empty()) blocks.push_back(current); // text after the last '#' only when it shows something
    return blocks;
}

S1IntroFrame::Element S1CreditBlockState(size_t block, double t)
{
    S1IntroFrame::Element e;
    e.block = int(block);
    const double start = S1IntroTimeline::BlockStart(block);
    e.in = EaseOutRemaining(t, start, kLineIn);
    e.out = EaseInDone(t, start + kLeaveAt, kLeave);
    return e;
}

void S1IntroTimeline::Reset(size_t blocks)
{
    blocks_ = blocks;
    time_ = 0.0;
    skipAt_ = -1.0;
    skipFrom_ = 1.0f;
}

void S1IntroTimeline::Advance(double dt)
{
    if (dt > 0.0) time_ += dt;
}

bool S1IntroTimeline::Skip()
{
    if (skipAt_ >= 0.0 || time_ >= EndTime()) return false;
    skipFrom_ = At(time_).picture;
    skipAt_ = time_;
    return true;
}

double S1IntroTimeline::BlackAt() const
{
    return skipAt_ >= 0.0 ? skipAt_ + double(skipFrom_) * kFadeOut : std::max(EndTime(), kFadeIn) + kFadeOut;
}

S1IntroFrame S1IntroTimeline::At(double t) const
{
    S1IntroFrame f;
    f.time = t;
    const double end = std::max(EndTime(), kFadeIn);
    float level = Clamp01(t / kFadeIn);
    if (skipAt_ >= 0.0 && t >= skipAt_)
    {
        f.skipping = true;
        level = std::max(0.0f, skipFrom_ - float((t - skipAt_) / kFadeOut));
    }
    else if (t >= end)
    {
        f.ending = true;
        level = std::min(level, 1.0f - Clamp01((t - end) / kFadeOut));
    }
    f.picture = level;
    f.music = level;
    f.done = t >= BlackAt();
    f.raceRunning = t >= kFadeIn;
    f.raceTime = std::max(0.0, t - kFadeIn);

    for (size_t k = 0; k < blocks_; ++k)
    {
        if (t < BlockStart(k)) break;
        const S1IntroFrame::Element e = S1CreditBlockState(k, t);
        if (e.out < 1.0f) f.blocks.push_back(e);
    }
    auto logo = [&](S1Logo which, size_t block, double start, double duration, bool leaves) {
        if (block >= blocks_ || t < start) return;
        S1IntroFrame::Logo l;
        l.which = which;
        l.block = int(block);
        l.in = duration > 0.0 ? EaseOutRemaining(t, start, duration) : 0.0f;
        l.out = leaves ? S1CreditBlockState(block, t).out : 0.0f;
        if (l.out < 1.0f) f.logos.push_back(l);
    };
    logo(S1Logo::Virgin, 0, 0.0, 0.0, true); // already at rest when the picture comes up
    logo(S1Logo::Graffiti, 1, BlockStart(1) - kGraffitiLead, kGraffitiIn, true);
    logo(S1Logo::Screamer, 2, BlockStart(2) - kScreamerLead, kScreamerIn, false);
    return f;
}
