#include "S1Select.h"

#include "S1Profile.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdlib>

using namespace s1ring;

namespace
{
constexpr double kPi = 3.14159265358979;

float Toward(float now, float want, float step) { return now < want ? std::min(want, now + step) : std::max(want, now - step); }
} // namespace

double s1row::SlideShare(double t)
{
    const double u = std::clamp(t / kSlide, 0.0, 1.0);
    const double r = 1.0 - u;
    return 1.0 - r * r * r * r;
}

std::vector<std::string> S1TrackNames(const std::vector<std::string>& lines)
{
    std::vector<std::string> names;
    for (const std::string& raw : lines)
    {
        std::string l = raw;
        while (!l.empty() && (l.back() == '\r' || l.back() == ' ' || l.back() == '\t')) l.pop_back();
        size_t a = 0;
        while (a < l.size() && (l[a] == ' ' || l[a] == '\t')) ++a;
        l = l.substr(a);
        if (l.empty()) continue;
        bool number = true;
        for (char c : l)
            if (!std::isdigit(static_cast<unsigned char>(c)) && c != '-' && c != '.') number = false;
        if (!number) names.push_back(l);
    }
    return names;
}

namespace
{
std::string Trimmed(const std::string& raw)
{
    std::string l = raw;
    while (!l.empty() && (l.back() == '\r' || l.back() == ' ' || l.back() == '\t')) l.pop_back();
    size_t a = 0;
    while (a < l.size() && (l[a] == ' ' || l[a] == '\t')) ++a;
    return l.substr(a);
}

bool Integer(const std::string& s, int lo, int hi, int& out)
{
    if (s.empty() || s.size() > 6) return false;
    for (char c : s)
        if (!std::isdigit(static_cast<unsigned char>(c))) return false;
    out = std::atoi(s.c_str());
    return out >= lo && out <= hi;
}
} // namespace

std::vector<S1CarStats> S1CarStatsFrom(const std::vector<std::string>& lines)
{
    std::vector<std::string> l;
    for (const std::string& raw : lines)
    {
        const std::string t = Trimmed(raw);
        if (!t.empty()) l.push_back(t);
    }
    std::vector<S1CarStats> cars;
    for (size_t i = 0; i + 6 <= l.size(); i += 6)
    {
        S1CarStats c;
        int manual = 0, special = 0;
        c.name = l[i];
        int number = 0;
        if (Integer(c.name, 0, 999999, number)) break; // a name, not a number
        if (!Integer(l[i + 1], 0, 1, manual) || !Integer(l[i + 2], 1, 9999, c.maxSpeed) || !Integer(l[i + 3], 0, 4, c.grip) ||
            !Integer(l[i + 4], 0, 4, c.accel) || !Integer(l[i + 5], 0, 1, special))
            break;
        c.manual = manual == 1;
        c.special = special == 1;
        cars.push_back(c);
    }
    return cars;
}

// ---- The front end's state -------------------------------------------------------------------------------------

void S1CarChoice::Open(const std::vector<int>& row, int current)
{
    cars = row;
    index = from = cars.empty() ? 0 : std::clamp(current, 0, int(cars.size()) - 1);
    slide = 1e9;
    lit = 0;
}

bool S1CarChoice::Left()
{
    if (!Ready() || index <= 0) return false;
    from = index--;
    slide = 0.0;
    lit = -1;
    return true;
}

bool S1CarChoice::Right()
{
    if (!Ready() || index + 1 >= int(cars.size())) return false;
    from = index++;
    slide = 0.0;
    lit = 1;
    return true;
}

double S1CarChoice::CameraIndex() const
{
    return double(from) + double(index - from) * s1car::SlideShare(slide);
}

void S1NameEntry::Open(const std::string& n)
{
    name = n;
    if (name.size() != 3) name = "AAA";
    for (char& c : name)
        if (c < 'A' || c > 'Z') c = 'A';
    position = 0;
    target = name[0] - 'A';
    walk = double(target);
    pending = 0;
}

bool S1NameEntry::Up()
{
    if (position <= 0) return false;
    --position;
    return true;
}

bool S1NameEntry::Down()
{
    if (position >= 2) return false;
    ++position;
    return true;
}

void S1NameEntry::Turn(int d)
{
    if (d == 0) return;
    if (!Arrived())
    {
        pending = d < 0 ? -1 : 1; // taken when the camera arrives
        return;
    }
    target += d < 0 ? -1 : 1;
    name[size_t(position)] = char('A' + Ring());
}

bool S1NameEntry::Pick(int letter)
{
    if (!Arrived() || letter < 0 || letter >= s1ring::kLetters) return false;
    const int half = s1ring::kLetters / 2;
    target += s1ring::Wrap(letter - Ring() + half) - half;
    name[size_t(position)] = char('A' + letter);
    return true;
}

void S1NameEntry::Advance(double dt)
{
    // The camera walks on at its rate; a kept key is taken as it arrives and the walk goes on with the rest of the step
    // (a held key: no stop at each letter, as measured).
    double step = dt > 0.0 ? kWalkRate * dt : 0.0;
    for (int i = 0; i < 4 && step > 0.0; ++i)
    {
        const double gap = std::fabs(double(target) - walk);
        if (gap > step)
        {
            walk += double(target) > walk ? step : -step;
            return;
        }
        walk = double(target);
        step -= gap;
        if (pending == 0) return;
        const int d = pending;
        pending = 0;
        Turn(d);
    }
}

void S1TrackChoice::Open(const std::vector<int>& row, int current)
{
    tracks = row;
    index = from = tracks.empty() ? 0 : std::clamp(current, 0, int(tracks.size()) - 1);
    slide = 1e9;
    lit = 0;
}

bool S1TrackChoice::Left()
{
    if (!Ready() || index <= 0) return false;
    from = index--;
    slide = 0.0;
    lit = -1;
    return true;
}

bool S1TrackChoice::Right()
{
    if (!Ready() || index + 1 >= int(tracks.size())) return false;
    from = index++;
    slide = 0.0;
    lit = 1;
    return true;
}

double S1TrackChoice::CameraIndex() const
{
    return double(from) + double(index - from) * s1row::SlideShare(slide);
}

// ---- The name ring ---------------------------------------------------------------------------------------------

float S1NameRing::DropHeight(int n, double t)
{
    float h = (Wrap(n) % 2) ? kDropOdd : kDropEven;
    if (t < 0.0) return h;
    const double tau = t - 0.5 * kArc; // since the first landing
    if (tau < 0.0) return h * float(std::fabs(std::sin(kPi * tau / kArc)));
    const int arc = int(tau / kArc);
    for (int i = 0; i <= arc; ++i)
    {
        h = kKeep * h - kLose;
        if (h <= 0.0f) return 0.0f;
    }
    return h * float(std::fabs(std::sin(kPi * tau / kArc)));
}

void S1NameRing::CameraAt(double walk, float& x, float& z, float& yaw)
{
    const double a = std::floor(walk), u = walk - a;
    const float a0 = LetterAngle(a), a1 = LetterAngle(a + 1.0);
    const float x0 = -kCamRadius * std::sin(a0), z0 = kCamRadius * std::cos(a0);
    const float x1 = -kCamRadius * std::sin(a1), z1 = kCamRadius * std::cos(a1);
    x = x0 + (x1 - x0) * float(u);
    z = z0 + (z1 - z0) * float(u);
    yaw = a0 + (a1 - a0) * float(u);
}

void S1NameRing::Open(double walk, int chosen)
{
    open_ = true;
    cut_ = true;
    clock_ = s1select::kShown; // the original's first frame (its loading before it)
    walk_ = walk;
    chosen_ = Wrap(chosen);
    for (float& t : tilt_) t = kTilt;
}

void S1NameRing::Follow(double walk, int chosen)
{
    walk_ = walk;
    chosen_ = Wrap(chosen);
}

void S1NameRing::Advance(double dt)
{
    if (!open_ || dt <= 0.0) return;
    clock_ += dt;
    for (int n = 0; n < kLetters; ++n)
        if (clock_ >= kFirst + double(n) * kStep)
            tilt_[n] = Toward(tilt_[n], n == chosen_ ? s1select::kPitch : kTilt, kTiltRate * float(dt));
}

S1MenuFrame S1NameRing::At() const
{
    S1MenuFrame f;
    f.screen = 2;
    if (!open_) return f;
    for (int n = 0; n < kLetters; ++n)
    {
        const double t = clock_ - (kFirst + double(n) * kStep);
        if (t < 0.0) continue; // not dropped in yet
        S1MenuCube c;
        c.slot = uint16_t(n);
        c.ch = static_cast<unsigned char>('A' + n);
        const float a = LetterAngle(n);
        c.x = -kRadius * std::sin(a);
        c.z = kRadius * std::cos(a);
        c.y = kRest + DropHeight(n, t);
        c.rx = tilt_[n];
        c.ry = a;
        f.cubes.push_back(c);
    }
    f.freeCamera = true;
    CameraAt(walk_, f.eyeX, f.eyeZ, f.yaw);
    f.eyeY = kCamHeight;
    f.pitch = s1select::kPitch;
    f.picture = float(std::min(1.0, clock_ / s1select::kFadeIn));
    f.cut = cut_;
    return f;
}

S1MenuFrame S1NameRing::Frame()
{
    S1MenuFrame f = At();
    cut_ = false;
    return f;
}

// ---- The track row ---------------------------------------------------------------------------------------------

void S1TrackRow::Open(const std::vector<int>& tracks, double cameraIndex)
{
    open_ = true;
    cut_ = true;
    clock_ = s1select::kShown;
    tracks_ = tracks;
    camera_ = cameraIndex;
}

void S1TrackRow::Advance(double dt)
{
    if (!open_ || dt <= 0.0) return;
    clock_ += dt;
}

S1MenuFrame S1TrackRow::At() const
{
    S1MenuFrame f;
    f.screen = 3;
    if (!open_) return f;
    f.eyeX = -s1row::kSpacing * float(camera_);
    for (size_t k = 0; k < tracks_.size(); ++k)
    {
        S1MenuModelPlace m;
        m.track = S1ForwardTrack(tracks_[k]);
        m.x = -s1row::kSpacing * float(k);
        m.y = s1row::kModelY;
        m.z = s1row::kModelZ;
        m.ry = float(std::fmod(double(s1row::kSpinStart) + double(s1row::kSpin) * clock_, double(kTurn)));
        // The scene has one slot per maquette. Place it at the nearer of its two row positions.
        auto slot = std::find_if(f.models.begin(), f.models.end(), [&](const S1MenuModelPlace& p) { return p.track == m.track; });
        if (slot == f.models.end()) f.models.push_back(m);
        else if (std::fabs(m.x - f.eyeX) < std::fabs(slot->x - f.eyeX)) *slot = m;
    }
    f.freeCamera = true;
    f.eyeY = s1row::kCamHeight;
    f.eyeZ = s1row::kCamZ;
    f.yaw = 0.0f;
    f.pitch = s1select::kPitch;
    f.picture = float(std::min(1.0, clock_ / s1select::kFadeIn));
    f.cut = cut_;
    return f;
}

S1MenuFrame S1TrackRow::Frame()
{
    S1MenuFrame f = At();
    cut_ = false;
    return f;
}

// ---- The car row -----------------------------------------------------------------------------------------------

void S1CarRow::Open(const std::vector<int>& cars, double cameraIndex)
{
    open_ = true;
    cut_ = true;
    clock_ = s1select::kShown; // the original's first frame (its loading before it); the cars' spin starts there
    cars_ = cars;
    camera_ = cameraIndex;
}

void S1CarRow::Advance(double dt)
{
    if (!open_ || dt <= 0.0) return;
    clock_ += dt;
}

float S1CarRow::Spin() const
{
    const double t = std::max(0.0, clock_ - s1select::kShown);
    return float(std::fmod(double(s1car::kSpinStart) + double(s1car::kSpin) * t, double(kTurn)));
}

S1MenuFrame S1CarRow::At() const
{
    S1MenuFrame f;
    f.screen = 4;
    if (!open_) return f;
    const float spin = Spin();
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        S1MenuCarPlace c;
        c.entry = cars_[k];
        c.model = s1car::Model(cars_[k]);
        c.paint = s1car::Paint(cars_[k]);
        c.x = -s1car::kSpacing * float(k);
        c.y = s1car::kModelY;
        c.z = s1car::kModelZ;
        c.ry = spin;
        f.cars.push_back(c);
    }
    f.freeCamera = true;
    f.eyeX = -s1car::kSpacing * float(camera_);
    f.eyeY = s1car::kCamHeight;
    f.eyeZ = s1car::kCamZ;
    f.yaw = 0.0f;
    f.pitch = s1car::kPitch;
    f.picture = float(std::min(1.0, clock_ / s1select::kFadeIn));
    f.cut = cut_;
    return f;
}

S1MenuFrame S1CarRow::Frame()
{
    S1MenuFrame f = At();
    cut_ = false;
    return f;
}

// ---- The race's start after LOADING ----------------------------------------------------------------------------

void S1RaceStart::Begin(bool fixedSteps, bool picture)
{
    phase_ = Phase::Hold;
    time_ = 0.0;
    fixed_ = fixedSteps;
    picture_ = picture;
    retry_ = false;
    frames_ = 0;
}

void S1RaceStart::Retry()
{
    Begin(false, false);
    retry_ = true;
}

void S1RaceStart::Advance(double dt)
{
    if (phase_ == Phase::Done) return;
    ++frames_;
    if (dt < 0.0) dt = 0.0;
    if (phase_ == Phase::Hold)
    {
        // Held while the race's frames are still slow (its first frames), at least one frame; a recording holds a fixed
        // time instead (its steps are fixed, its frames take whatever the capture takes).
        time_ += fixed_ ? dt : std::min(dt, kMaxHold);
        const bool ready = retry_ ? time_ >= 0.05 - 1e-9 :
                           fixed_ ? time_ >= s1loading::kRecordedHold - 1e-9 : (frames_ >= 2 && dt < kSteady);
        if (ready || time_ >= kMaxHold)
        {
            phase_ = picture_ ? Phase::FadeOut : Phase::FadeIn; // no picture: nothing to fade out
            time_ = 0.0;
        }
        return;
    }
    // The fades run on real time, at most a tenth of a second per frame (a slow frame is no jump).
    time_ += std::min(dt, 0.1);
    if (phase_ == Phase::FadeOut && time_ >= s1loading::kFadeOut - 1e-9)
    {
        phase_ = Phase::FadeIn;
        time_ = 0.0;
    }
    else if (phase_ == Phase::FadeIn && time_ >= s1loading::kRaceFadeIn - 1e-9)
    {
        phase_ = Phase::Done;
        time_ = 0.0;
    }
}

float S1RaceStart::PictureLevel() const
{
    if (!picture_) return 0.0f;
    if (phase_ == Phase::Hold) return 1.0f;
    if (phase_ == Phase::FadeOut) return float(std::clamp(1.0 - time_ / s1loading::kFadeOut, 0.0, 1.0));
    return 0.0f;
}

float S1RaceStart::RaceLevel() const
{
    if (phase_ == Phase::Done) return 1.0f;
    if (phase_ == Phase::FadeIn) return float(std::clamp(time_ / s1loading::kRaceFadeIn, 0.0, 1.0));
    return 0.0f;
}
