#include "S1Menu.h"

#include <algorithm>
#include <cmath>
#include <sstream>

using namespace s1scene;

namespace
{
constexpr double kTwoPi = 6.283185307179586;
constexpr float kPi = 3.14159265f;
constexpr double kMixRate = 4.0; // the ripple's change of rhythm runs with the turn (0.25 s)

float Pow1(double base, double e) { return float(std::pow(std::clamp(base, 0.0, 1.0), e)); }

// A small deterministic generator: the scattered starting points of the front fly-in (no wall clock: tests and
// recordings see the same page every time).
struct Random
{
    uint32_t s;
    explicit Random(uint32_t seed) : s(seed * 2654435761u + 0x9E3779B9u) {}
    float Next() // 0 .. 1
    {
        s ^= s << 13;
        s ^= s >> 17;
        s ^= s << 5;
        return float(s & 0xFFFFFF) / float(0x1000000);
    }
};
} // namespace

bool S1TypedWords::Load(const std::string& menu)
{
    Reset();
    rows_.clear();
    std::map<std::string, size_t> found;
    std::istringstream input(menu);
    bool reading = false;
    for (std::string line; std::getline(input, line);)
    {
        std::istringstream row(line);
        std::string token, extra;
        if (!(row >> token) || token.front() == '*') continue;
        if (!reading)
        {
            reading = token == "CHEATS";
            continue;
        }
        if (row >> extra) return false;
        if (token == "END_LIST")
        {
            rows_.swap(found);
            return !rows_.empty();
        }
        // A string marker followed by five uppercase letters. Never shift later effects past a bad row.
        if (token.size() != 6 || token.front() != 's' ||
            !std::all_of(token.begin() + 1, token.end(), [](char c) { return c >= 'A' && c <= 'Z'; }))
            return false;
        if (!found.emplace(token.substr(1), found.size()).second) return false;
    }
    return false;
}

bool S1TypedWords::Type(char ch, const Handler& onMatch, bool repeat)
{
    if (repeat) return false; // A held letter counts once.
    if (ch >= 'a' && ch <= 'z') ch = char(ch - 'a' + 'A');
    if (ch < 'A' || ch > 'Z' || rows_.empty()) return false;
    prefix_ += ch;
    const auto it = rows_.lower_bound(prefix_);
    if (it == rows_.end() || it->first.compare(0, prefix_.size(), prefix_) != 0)
    {
        Reset(); // The wrong letter is consumed even when it could start another word.
        return false;
    }
    if (it->first.size() != prefix_.size()) return false;
    Reset();
    if (onMatch) onMatch(it->second);
    return true;
}

float S1MenuModel::RowY(int i, int n) { return kRowsCentreY + kRowPitch * (0.5f * float(n - 1) - float(i)); }

float S1MenuModel::LetterX(int k, int length) { return kLetterPitch * (0.5f * float(length - 1) - float(k)); }

int S1MenuModel::HitTest(float x, float y, float width, float height) const
{
    if (!open_ || leaveTime_ >= 0.0 || pageTime_ < (behind_ ? kBehindTime : kFrontTime)) return -1;
    if (x < 0 || y < 0 || x >= width || y >= height) return -1;
    // Invert the menu camera at the resting plane. The ripple and the turning faces must not move the targets.
    const float scale = 0.5f * height * kFocalRows / (kEyeZ + kEyeBack);
    const float dx = std::fabs(x - 0.5f * width) * kPixelAspect;
    const float dy = 0.5f * height - y;
    for (int i = 0; i < int(rows_.size()); ++i)
    {
        if (std::fabs(dy - scale * RowY(i, int(rows_.size()))) >= 0.5f * scale * kRowPitch) continue;
        const auto length = rows_[size_t(i)].text.size();
        if (dx < 0.5f * scale * kLetterPitch * float(length)) return i;
    }
    return -1;
}

float S1MenuModel::RippleOther(double t, float x, float y)
{
    return kRipple * float(std::sin(kTwoPi * (t / kRipplePeriod + kRippleX * x + kRippleY * y)));
}

float S1MenuModel::RippleChosen(double t, float y)
{
    return kRipple * float(std::sin(kTwoPi * (t / kChosenPeriod + kRippleY * y)));
}

float S1MenuModel::BehindScale(double u) { return 1.0f - Pow1(1.0 - u, kBehindScalePow); }

float S1MenuModel::BehindDepth(double u) { return kBehindZ * Pow1(1.0 - u, kBehindZPow); }

float S1MenuModel::FrontRemaining(double u)
{
    return Pow1(1.0 - std::clamp((u - kFrontHold) / (1.0 - kFrontHold), 0.0, 1.0), kFrontPow);
}

float S1MenuModel::LeaveEyeZ(double t)
{
    return kEyeZ + kLeaveDistance * float(1.0 - std::exp(-std::max(0.0, t) / kLeaveTau));
}

float S1MenuModel::LeaveRoll(double t) { return kRollRate * float(std::max(0.0, t)); }

bool S1MenuModel::BlinkOn(double t) { return std::fmod(std::max(0.0, t), kBlinkPeriod) < kBlinkOn; }

float S1MenuModel::LogoX(int i, double t, float left, float extent)
{
    const float rest = kLogoRestX[i], v = kLogoSpeed[i];
    const double slide = std::max(kLogoArrive, double(rest + extent - left) / double(v));
    return rest - v * float(std::max(0.0, slide - t));
}

void S1MenuModel::Open(const std::vector<std::string>& lines, int chosen, bool outside, int entry)
{
    rows_.assign(lines.size(), Row());
    chosen_ = lines.empty() ? 0 : std::clamp(chosen, 0, int(lines.size()) - 1);
    Random rnd(uint32_t(entry) + 1u);
    for (size_t i = 0; i < rows_.size(); ++i)
    {
        Row& r = rows_[i];
        r.text = lines[i];
        r.rx = int(i) == chosen_ ? 0.0f : kPi;
        r.chosenMix = int(i) == chosen_ ? 1.0f : 0.0f;
        const float a = rnd.Next() * float(kTwoPi), d = kFrontDistMin + (kFrontDistMax - kFrontDistMin) * rnd.Next();
        r.startX = d * std::cos(a);
        r.startY = RowY(int(i), int(lines.size())) + d * std::sin(a);
        r.startZ = kFrontZMin + (kFrontZMax - kFrontZMin) * rnd.Next();
        r.chord = rnd.Next() * float(kTwoPi);
    }
    behindAngle_ = rnd.Next() * float(kTwoPi);
    behind_ = entry % 2 == 0; // measured: behind, front, behind, front, behind over five entries
    open_ = true;
    outside_ = outside;
    pageTime_ = 0.0;
    leaveTime_ = -1.0;
    cut_ = true;
    notFound_ = false;
}

void S1MenuModel::Choose(int line)
{
    if (!rows_.empty()) chosen_ = std::clamp(line, 0, int(rows_.size()) - 1);
}

void S1MenuModel::Change(int line, const std::string& text)
{
    if (line < 0 || size_t(line) >= rows_.size()) return;
    Row& r = rows_[size_t(line)];
    if (r.hasPending ? r.pending == text : r.text == text) return;
    r.pending = text;
    r.hasPending = true;
}

void S1MenuModel::Leave()
{
    if (leaveTime_ < 0.0) leaveTime_ = 0.0;
}

void S1MenuModel::Advance(double dt)
{
    if (dt <= 0.0) return;
    clock_ += dt;
    pageTime_ += dt;
    if (leaveTime_ >= 0.0) leaveTime_ += dt;
    const float step = kTurnRate * float(dt);
    for (size_t i = 0; i < rows_.size(); ++i)
    {
        Row& r = rows_[i];
        const bool chosen = int(i) == chosen_;
        // A value change turns the line a quarter round, swaps the word there, and the line comes back.
        const float target = r.hasPending ? 0.5f * kPi : (chosen ? 0.0f : kPi);
        r.rx = r.rx < target ? std::min(target, r.rx + step) : std::max(target, r.rx - step);
        if (r.hasPending && std::fabs(r.rx - 0.5f * kPi) < 1e-5f)
        {
            r.text = r.pending;
            r.hasPending = false;
        }
        const float mix = chosen ? 1.0f : 0.0f;
        const float ms = float(kMixRate * dt);
        r.chosenMix = r.chosenMix < mix ? std::min(mix, r.chosenMix + ms) : std::max(mix, r.chosenMix - ms);
    }
}

void S1MenuModel::CubePlace(const Row& r, int row, int k, double t, S1MenuCube& c) const
{
    const int n = int(rows_.size()), length = int(r.text.size());
    const float x = LetterX(k, length), y = RowY(row, n);
    const float z = r.chosenMix * RippleChosen(t, y) + (1.0f - r.chosenMix) * RippleOther(t, x, y);
    c.ch = static_cast<unsigned char>(r.text[size_t(k)]);
    c.rx = r.rx;
    c.x = x, c.y = y, c.z = z;
    if (behind_ && pageTime_ < kBehindTime)
    {
        // The whole page as one block: far behind, small, spiralling in clockwise.
        const double u = pageTime_ / kBehindTime;
        const float s = BehindScale(u), radius = kBehindRadius * Pow1(1.0 - u, kBehindRadiusPow);
        const float a = behindAngle_ - float(kTwoPi * u);
        c.x = radius * std::cos(a) + s * x;
        c.y = kRowsCentreY + radius * std::sin(a) + s * (y - kRowsCentreY);
        c.z = BehindDepth(u) + s * z;
    }
    else if (!behind_ && pageTime_ < kFrontTime)
    {
        // Each line from an arc in front of the page: every cube straight to its place.
        const float g = FrontRemaining(pageTime_ / kFrontTime);
        const float rho = kArcSpacing / kArcTurn;
        const float s = -(float(k) - 0.5f * float(length - 1)) * kArcSpacing;
        const float lx = rho * std::sin(s / rho), ly = rho * (1.0f - std::cos(s / rho));
        const float cs = std::cos(r.chord), sn = std::sin(r.chord);
        const float sx = r.startX + lx * cs - ly * sn, sy = r.startY + lx * sn + ly * cs;
        c.x = x + (sx - x) * g;
        c.y = y + (sy - y) * g;
        c.z = z + (r.startZ - z) * g;
    }
}

S1MenuFrame S1MenuModel::At() const
{
    S1MenuFrame f;
    if (!open_) return f;
    for (size_t i = 0; i < rows_.size() && i < size_t(kMaxLines); ++i)
        for (size_t k = 0; k < rows_[i].text.size() && k < size_t(kMaxLetters); ++k)
        {
            S1MenuCube c;
            CubePlace(rows_[i], int(i), int(k), clock_, c);
            c.slot = uint16_t(i * size_t(kMaxLetters) + k);
            f.cubes.push_back(c);
        }
    if (leaveTime_ >= 0.0)
    {
        f.eyeZ = LeaveEyeZ(leaveTime_);
        f.roll = LeaveRoll(leaveTime_);
        f.leaving = true;
    }
    f.picture = outside_ ? float(std::min(1.0, pageTime_ / kFadeIn)) : 1.0f;
    f.logoTime = outside_ ? pageTime_ : 1e9;
    f.notFound = notFound_ && BlinkOn(clock_);
    f.cut = cut_;
    return f;
}

S1MenuFrame S1MenuModel::Frame()
{
    S1MenuFrame f = At();
    cut_ = false;
    return f;
}
