#include "Environment.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>

using namespace DirectX;

namespace
{
constexpr float kPi = 3.14159265f;
constexpr float kDeg = kPi / 180.0f;

// Original sun (the direction the renderer always used): the day look is defined by it.
const XMFLOAT3 kSun0(0.45f, 0.55f, -0.70f);
constexpr float kShadowStrength = 0.42f;

float Saturate(float x) { return x < 0.0f ? 0.0f : (x > 1.0f ? 1.0f : x); }
float Lerp(float a, float b, float t) { return a + (b - a) * t; }
float SmoothStep(float e0, float e1, float x)
{
    const float t = Saturate((x - e0) / (e1 - e0));
    return t * t * (3.0f - 2.0f * t);
}
XMFLOAT3 Lerp3(const XMFLOAT3& a, const XMFLOAT3& b, float t)
{
    return XMFLOAT3(Lerp(a.x, b.x, t), Lerp(a.y, b.y, t), Lerp(a.z, b.z, t));
}
XMFLOAT3 Mul3(const XMFLOAT3& a, const XMFLOAT3& b) { return XMFLOAT3(a.x * b.x, a.y * b.y, a.z * b.z); }
XMFLOAT3 Scale3(const XMFLOAT3& a, float s) { return XMFLOAT3(a.x * s, a.y * s, a.z * s); }
XMFLOAT3 Add3(const XMFLOAT3& a, const XMFLOAT3& b) { return XMFLOAT3(a.x + b.x, a.y + b.y, a.z + b.z); }
float Luma(const XMFLOAT3& c) { return 0.3f * c.x + 0.59f * c.y + 0.11f * c.z; }
XMFLOAT3 Grey(float v, float warm) { return XMFLOAT3(v * (1.0f - 0.03f * warm), v * (1.0f - 0.01f * warm), v * (1.0f + 0.02f * warm)); }

// Lighting keyframes by sun elevation (degrees, descending). At 15 degrees and above: the
// original look (lighting blend 0); the lit model there equals the original sun / shade split
// (ambient = shadow tone, sun = the rest), so the blend starts without a jump.
struct Key
{
    float elev;
    XMFLOAT3 sun, ambient, skyTint, skyGlow;
    float blend;
};
const XMFLOAT3 kAmbientDay((1.0f - kShadowStrength) * 0.88f, (1.0f - kShadowStrength) * 0.93f,
                           (1.0f - kShadowStrength) * 1.06f);
const XMFLOAT3 kSunDay(1.0f - kAmbientDay.x, 1.0f - kAmbientDay.y, 1.0f - kAmbientDay.z);
const Key kKeys[] = {
    {15.0f, kSunDay, kAmbientDay, {1.0f, 1.0f, 1.0f}, {0.0f, 0.0f, 0.0f}, 0.0f},
    {8.0f, {0.80f, 0.62f, 0.40f}, {0.46f, 0.46f, 0.52f}, {1.00f, 0.92f, 0.84f}, {0.20f, 0.10f, 0.02f}, 0.25f},
    {3.0f, {1.00f, 0.55f, 0.24f}, {0.36f, 0.31f, 0.37f}, {0.82f, 0.62f, 0.62f}, {0.62f, 0.28f, 0.08f}, 0.60f},
    {0.0f, {0.72f, 0.30f, 0.10f}, {0.27f, 0.22f, 0.30f}, {0.60f, 0.44f, 0.54f}, {0.62f, 0.22f, 0.08f}, 0.85f},
    {-4.0f, {0.0f, 0.0f, 0.0f}, {0.22f, 0.21f, 0.30f}, {0.30f, 0.26f, 0.45f}, {0.34f, 0.11f, 0.08f}, 1.0f},
    {-9.0f, {0.0f, 0.0f, 0.0f}, {0.15f, 0.165f, 0.25f}, {0.12f, 0.13f, 0.26f}, {0.07f, 0.03f, 0.04f}, 1.0f},
    {-16.0f, {0.0f, 0.0f, 0.0f}, {0.095f, 0.105f, 0.16f}, {0.05f, 0.065f, 0.14f}, {0.0f, 0.0f, 0.0f}, 1.0f},
};
// Moonlight fades in from -4 to -16 degrees while the twilight sky light fades out: the light
// on the ground keeps falling from dusk into the night (checked with the --env-dump plots).
const XMFLOAT3 kMoonLight(0.07f, 0.085f, 0.15f);

// Sky frame for a latitude and heading: S horizontal towards the noon sun (the original sun's
// azimuth turned by the heading), W towards the afternoon side, U up; the celestial pole P and
// the equator's highest point Q. A body at hour angle H (0 at its transit, + westward) and
// declination d is at sin(d) P + cos(d) (cos(H) Q + sin(H) W).
struct SkyFrame
{
    XMVECTOR S, W, U, P, Q;
    float elev0; // the original sun's elevation (rad)
    float decl;  // the sun's declination giving that noon elevation at this latitude (rad)
};

XMFLOAT3 OriginalSun()
{
    XMFLOAT3 sun0;
    XMStoreFloat3(&sun0, XMVector3Normalize(XMLoadFloat3(&kSun0)));
    return sun0;
}

SkyFrame MakeSkyFrame(float latitudeDeg, float headingDeg)
{
    const XMFLOAT3 sun0 = OriginalSun();
    SkyFrame f;
    f.elev0 = std::asin(sun0.y);
    const float az = std::atan2(sun0.x, sun0.z) + headingDeg * kDeg;
    f.U = XMVectorSet(0.0f, 1.0f, 0.0f, 0.0f);
    f.S = XMVectorSet(std::sin(az), 0.0f, std::cos(az), 0.0f);
    f.W = XMVectorSet(std::sin(az + 0.5f * kPi), 0.0f, std::cos(az + 0.5f * kPi), 0.0f);
    const float phi = latitudeDeg * kDeg;
    f.P = XMVectorScale(f.S, -std::cos(phi)) + XMVectorScale(f.U, std::sin(phi));
    f.Q = XMVectorScale(f.S, std::sin(phi)) + XMVectorScale(f.U, std::cos(phi));
    f.decl = std::clamp(phi - (0.5f * kPi - f.elev0), -23.44f * kDeg, 23.44f * kDeg);
    return f;
}

XMFLOAT3 SkyDir(const SkyFrame& f, float hourAngle, float decl)
{
    XMFLOAT3 d;
    XMStoreFloat3(&d, XMVectorScale(f.P, std::sin(decl)) +
                          XMVectorScale(XMVectorScale(f.Q, std::cos(hourAngle)) + XMVectorScale(f.W, std::sin(hourAngle)),
                                        std::cos(decl)));
    return d;
}

// Hours from transit to setting for a body at declination decl (rad) reaching altitude h0 (rad).
float HalfDayHours(float latitudeDeg, float decl, float h0)
{
    const float phi = latitudeDeg * kDeg;
    const float c = (std::sin(h0) - std::sin(phi) * std::sin(decl)) / (std::cos(phi) * std::cos(decl));
    if (c <= -1.0f) return 12.0f; // never sets
    if (c >= 1.0f) return 0.0f;   // never rises
    return std::acos(c) / kDeg / 15.0f;
}

Key SampleKeys(float elevDeg)
{
    const size_t n = sizeof(kKeys) / sizeof(kKeys[0]);
    if (elevDeg >= kKeys[0].elev) return kKeys[0];
    if (elevDeg <= kKeys[n - 1].elev) return kKeys[n - 1];
    size_t i = 0;
    while (i + 1 < n && kKeys[i + 1].elev > elevDeg) ++i;
    const Key& a = kKeys[i];
    const Key& b = kKeys[i + 1];
    const float t = (a.elev - elevDeg) / (a.elev - b.elev);
    Key k;
    k.elev = elevDeg;
    k.sun = Lerp3(a.sun, b.sun, t);
    k.ambient = Lerp3(a.ambient, b.ambient, t);
    k.skyTint = Lerp3(a.skyTint, b.skyTint, t);
    k.skyGlow = Lerp3(a.skyGlow, b.skyGlow, t);
    k.blend = Lerp(a.blend, b.blend, t);
    return k;
}

// Targets of the weather amounts.
struct WeatherTargets
{
    float rain, fog, cloud;
};
WeatherTargets Targets(Weather w)
{
    switch (w)
    {
    case Weather::Cloudy: return {0.0f, 0.0f, 0.4f};
    case Weather::Overcast: return {0.0f, 0.0f, 1.0f};
    case Weather::Rain: return {1.0f, 0.0f, 1.0f};
    case Weather::Fog: return {0.0f, 1.0f, 0.7f};
    case Weather::RainFog: return {0.8f, 0.8f, 1.0f}; // steady rain in fog (light wind)
    default: return {0.0f, 0.0f, 0.0f};
    }
}

// Amounts that have faded to (almost) nothing snap to exactly 0, so a weather that comes back
// to clear gives the exact original look again.
float Settle(float x) { return x < 1e-4f ? 0.0f : (x > 1.0f - 1e-4f ? 1.0f : x); }
} // namespace

// ---- Look parameters ---------------------------------------------------------------------

bool LookParams::Set(const std::string& name, float value)
{
#define OSR_LOOK_SET(n, v, h)                                                                                    \
    if (name == #n)                                                                                              \
    {                                                                                                            \
        n = value;                                                                                               \
        return true;                                                                                             \
    }
    OSR_LOOK_PARAMS(OSR_LOOK_SET)
#undef OSR_LOOK_SET
    return false;
}

bool LookParams::Parse(const std::string& list, std::string& error)
{
    std::string item;
    std::string text = list;
    for (char& c : text)
        if (c == ',' || c == ';' || c == '\t' || c == '\r' || c == '\n') c = ' ';
    std::istringstream in(text);
    while (in >> item)
    {
        const size_t eq = item.find('=');
        if (eq == std::string::npos || eq == 0 || eq + 1 >= item.size())
        {
            error = "expected name=value, got '" + item + "'";
            return false;
        }
        const std::string name = item.substr(0, eq);
        char* end = nullptr;
        const float v = std::strtof(item.c_str() + eq + 1, &end);
        if (!end || *end != '\0' || !std::isfinite(v))
        {
            error = "bad value in '" + item + "'";
            return false;
        }
        if (name == "lightCars") lightCarsGiven = true;
        if (!Set(name, v))
        {
            error = "unknown look parameter '" + name + "' (--look-list prints them)";
            return false;
        }
    }
    return true;
}

bool LookParams::LoadFile(const std::wstring& path, std::string& error)
{
    std::ifstream f(path);
    if (!f)
    {
        error = "cannot open " + WideToUtf8(path);
        return false;
    }
    std::string line, all;
    while (std::getline(f, line))
    {
        const size_t hash = line.find('#');
        if (hash != std::string::npos) line.resize(hash);
        all += line + " ";
    }
    return Parse(all, error);
}

void LookParams::Print(FILE* f) const
{
#define OSR_LOOK_PRINT(n, v, h) std::fprintf(f, "  %-18s %10.4g   (default %g) %s\n", #n, n, double(v), h);
    OSR_LOOK_PARAMS(OSR_LOOK_PRINT)
#undef OSR_LOOK_PRINT
}

// ---- Names -------------------------------------------------------------------------------

const char* WeatherName(Weather w)
{
    switch (w)
    {
    case Weather::Clear: return "clear";
    case Weather::Cloudy: return "cloudy";
    case Weather::Overcast: return "overcast";
    case Weather::Rain: return "rain";
    case Weather::Fog: return "fog";
    case Weather::RainFog: return "rain-fog";
    case Weather::Dynamic: return "dynamic";
    default: return "?";
    }
}

bool ParseWeather(const std::string& s, Weather& w)
{
    for (uint32_t i = 0; i < static_cast<uint32_t>(Weather::Count); ++i)
    {
        if (s == WeatherName(static_cast<Weather>(i)))
        {
            w = static_cast<Weather>(i);
            return true;
        }
    }
    return false;
}

const char* WindName(WindMode w)
{
    switch (w)
    {
    case WindMode::Auto: return "auto";
    case WindMode::Calm: return "calm";
    case WindMode::Breezy: return "breezy";
    case WindMode::Storm: return "storm";
    default: return "?";
    }
}

bool ParseWind(const std::string& s, WindMode& w)
{
    for (uint32_t i = 0; i < static_cast<uint32_t>(WindMode::Count); ++i)
    {
        if (s == WindName(static_cast<WindMode>(i)))
        {
            w = static_cast<WindMode>(i);
            return true;
        }
    }
    return false;
}

// ---- Clock and weather state -------------------------------------------------------------

void Environment::SetClock(double raceSeconds)
{
    double h = startHour;
    if (cycleMinutes > 0.0f) h += (raceSeconds - clockOrigin) / (double(cycleMinutes) * 60.0) * 24.0;
    totalHours_ = h; // not wrapped: the days go on (moon phase, stars)
    h = std::fmod(h, 24.0);
    if (h < 0.0) h += 24.0;
    hour = static_cast<float>(h);
}

float Environment::WindTarget() const
{
    if (windForce >= 0.0f) return windForce;
    WindMode m = wind;
    const Weather w = Current();
    if (m == WindMode::Auto)
        m = w == Weather::Rain ? WindMode::Storm
                               : ((w == Weather::Overcast || w == Weather::Cloudy || w == Weather::RainFog) ? WindMode::Breezy
                                                                                                          : WindMode::Calm);
    switch (m)
    {
    case WindMode::Storm: return look.windStorm;
    case WindMode::Breezy: return look.windBreezy;
    default: return look.windCalm;
    }
}

float Environment::Random()
{
    rng_ ^= rng_ << 13;
    rng_ ^= rng_ >> 17;
    rng_ ^= rng_ << 5;
    return float(rng_ >> 8) / float(1u << 24);
}

// Dynamic weather: a Markov chain over clear, cloudy, overcast, rain and fog. Each state holds
// for a random time (around its mean, scaled by look.weatherHold), then the next state is drawn
// from the row of the current one, with time-of-day odds: fog likelier around dawn and rare in
// the middle of the day, rain likelier in the afternoon. Deterministic: driven by the race clock
// (Advance) and the seed.
void Environment::StepDynamic(float dt)
{
    if (rng_ == 0) rng_ = 0x9E3779B9u ^ (weatherSeed * 2654435761u) ^ 0x1234567u;
    dynClock_ += dt;
    constexpr int kStates = 6; // clear, cloudy, overcast, rain, fog, rain and fog
    static const float kHold[kStates] = {240.0f, 180.0f, 150.0f, 150.0f, 120.0f, 110.0f}; // mean seconds per state
    if (dynNext_ < 0.0)
    {
        dynNext_ = dynClock_ + kHold[uint32_t(dynState_)] * std::max(look.weatherHold, 0.05f) * (0.5f + Random());
        return;
    }
    if (dynClock_ < dynNext_) return;
    // Rows: from clear, cloudy, overcast, rain, fog, rain-fog; columns: to the same six. Rain and
    // fog together comes from rain or fog (or a dark overcast) and clears through them.
    static const float kRows[kStates][kStates] = {
        {0.00f, 0.60f, 0.25f, 0.00f, 0.15f, 0.00f}, // clear
        {0.40f, 0.00f, 0.40f, 0.12f, 0.08f, 0.00f}, // cloudy
        {0.08f, 0.35f, 0.00f, 0.40f, 0.12f, 0.05f}, // overcast
        {0.00f, 0.30f, 0.50f, 0.00f, 0.08f, 0.12f}, // rain
        {0.35f, 0.35f, 0.18f, 0.00f, 0.00f, 0.12f}, // fog
        {0.00f, 0.10f, 0.30f, 0.35f, 0.25f, 0.00f}, // rain and fog
    };
    const float dawn = std::exp(-0.5f * std::pow((hour - 6.0f) / 1.5f, 2.0f));
    const float midday = SmoothStep(9.5f, 11.0f, hour) * (1.0f - SmoothStep(16.0f, 17.5f, hour));
    const float afternoon = SmoothStep(12.5f, 14.0f, hour) * (1.0f - SmoothStep(18.0f, 19.5f, hour));
    float w[kStates];
    float sum = 0.0f;
    for (int j = 0; j < kStates; ++j)
    {
        w[j] = kRows[uint32_t(dynState_)][j];
        if (j == int(Weather::Fog)) w[j] *= (1.0f + 4.0f * dawn) * (1.0f - 0.8f * midday);
        if (j == int(Weather::Rain)) w[j] *= 1.0f + 0.6f * afternoon;
        if (j == int(Weather::RainFog)) w[j] *= (1.0f + 2.0f * dawn) * (1.0f - 0.6f * midday);
        sum += w[j];
    }
    float r = Random() * sum;
    int next = 0;
    for (int j = 0; j < kStates; ++j)
    {
        if (r < w[j] || j == kStates - 1)
        {
            next = j;
            break;
        }
        r -= w[j];
    }
    if (w[next] <= 0.0f) next = int(Weather::Cloudy);
    dynState_ = static_cast<Weather>(next);
    ++dynChanges_;
    dynNext_ = dynClock_ + kHold[next] * std::max(look.weatherHold, 0.05f) * (0.5f + Random());
}

void Environment::Advance(float dt)
{
    if (dt <= 0.0f) return;
    if (weather == Weather::Dynamic) StepDynamic(dt);
    const WeatherTargets t = Targets(Current());
    const float fade = weather == Weather::Dynamic ? look.dynamicFade : look.weatherFade;
    const float k = 1.0f - std::exp(-dt / std::max(fade, 1e-3f));
    rain_ = Settle(rain_ + (t.rain - rain_) * k);
    fog_ = Settle(fog_ + (t.fog - fog_) * k);
    cloud_ = Settle(cloud_ + (t.cloud - cloud_) * k);
    wind_ += (WindTarget() - wind_) * k;
    // Only rain wets the road: it gets wet while it rains (following the rain amount) and
    // dries slowly in any other weather.
    const float wetTau = rain_ > wet_ ? look.wetTime : look.dryTime;
    wet_ = Settle(wet_ + (rain_ - wet_) * (1.0f - std::exp(-dt / std::max(wetTau, 1e-3f))));
    gustTime_ += dt;
    bankTime_ += dt;
}

void Environment::SnapWeather()
{
    const WeatherTargets t = Targets(Current());
    rain_ = t.rain;
    fog_ = t.fog;
    cloud_ = t.cloud;
    wet_ = t.rain;
    wind_ = WindTarget();
}

float Environment::SunriseHour() const
{
    const SkyFrame f = MakeSkyFrame(latitude, heading);
    return 12.0f - HalfDayHours(latitude, f.decl, -0.833f * kDeg);
}

float Environment::SunsetHour() const
{
    const SkyFrame f = MakeSkyFrame(latitude, heading);
    return 12.0f + HalfDayHours(latitude, f.decl, -0.833f * kDeg);
}

void Environment::NextPreset()
{
    // Sunrise (the sun on the horizon), noon, sunset, dusk, night of this sky.
    const float presets[] = {SunriseHour() + 0.1f, 12.0f, SunsetHour() - 0.15f, SunsetHour() + 0.6f, 23.0f};
    const size_t n = sizeof(presets) / sizeof(presets[0]);
    float next = presets[0];
    for (size_t i = 0; i < n; ++i)
    {
        if (presets[i] > hour + 0.01f)
        {
            next = presets[i];
            break;
        }
    }
    // Shift the clock so that it shows the preset now and keeps running from it.
    startHour = std::fmod(startHour + (next - hour) + 24.0f, 24.0f);
    hour = next;
}

void Environment::NextWeather()
{
    const Weather now = Current();
    weather = static_cast<Weather>((static_cast<uint32_t>(weather) + 1) % static_cast<uint32_t>(Weather::Count));
    if (weather == Weather::Dynamic)
    {
        dynState_ = now; // the chain starts from what the sky shows
        dynNext_ = -1.0;
    }
}

void Environment::SetSkyline(const uint8_t* atlas, uint32_t atlasWidth, uint32_t atlasHeight, uint32_t skyRow)
{
    skyline.fill(236);
    if (!atlas || atlasWidth != 256 || skyRow == 0 || skyRow + 512 > atlasHeight) return;
    SetSkylinePanorama(atlas + size_t(skyRow) * 256 * 4);
}

void Environment::SetSkylinePanorama(const uint8_t* sky)
{
    skyline.fill(236);
    if (!sky) return;
    auto texel = [&](uint32_t x, uint32_t y) {
        const size_t row = size_t(y) + (x >= 256 ? 256 : 0);
        const uint8_t* p = sky + (row * 256 + (x & 255)) * 4;
        return XMFLOAT3(p[0] / 255.0f, p[1] / 255.0f, p[2] / 255.0f);
    };
    // Sky: blue-dominant texels, or bright and nearly grey ones (clouds); anything else (the
    // painted skyline: buildings, hills, trees) ends the sky when three rows in a row are not sky.
    auto isSky = [](const XMFLOAT3& c) {
        const float mx = std::max(c.x, std::max(c.y, c.z)), mn = std::min(c.x, std::min(c.y, c.z));
        const bool blue = c.z > c.x + 0.03f && c.z >= c.y - 0.02f;
        const bool cloud = Luma(c) > 0.55f && mx - mn < 0.2f;
        return blue || cloud;
    };
    for (uint32_t x = 0; x < 512; ++x)
    {
        uint32_t run = 0, y = 0;
        for (; y < 256; ++y)
        {
            run = isSky(texel(x, y)) ? 0 : run + 1;
            if (run == 3) break;
        }
        // Not below the painted horizon: a blue sea under it reads as sky.
        skyline[x] = static_cast<uint8_t>(std::min<uint32_t>(y >= 256 ? 236u : y - 2, 236u));
    }
}

// ---- Parameters of a frame ---------------------------------------------------------------

EnvironmentParams Environment::Compute(const XMFLOAT3& baseFog, float baseDensity) const
{
    const LookParams& L = look;
    EnvironmentParams e;
    e.look = L;
    e.hour = hour;

    // Sun on the sky of this latitude, 15 degrees of hour angle per hour, the original sun at
    // noon (bit for bit with heading 0).
    const SkyFrame f = MakeSkyFrame(latitude, heading);
    const float dh = hour - 12.0f;
    XMFLOAT3 sunDir = std::fabs(dh) < 1e-4f && heading == 0.0f ? OriginalSun() : SkyDir(f, dh * 15.0f * kDeg, f.decl);
    const float elevDeg = std::asin(std::clamp(sunDir.y, -1.0f, 1.0f)) / kDeg;
    e.sunElevation = elevDeg;
    e.sunTrue = sunDir;
    e.sunriseHour = SunriseHour();
    e.sunsetHour = SunsetHour();

    // Moon: elongation from the phase (0 new .. 0.5 full), so it rises later every day; on the
    // sun's path with the declination mirrored as it moves away from the sun (a full moon in
    // winter rides high). Lit fraction from the sun-moon angle.
    const double days = totalHours_ / 24.0;
    double phase = std::fmod(double(moonPhase) + days / double(kSynodicDays), 1.0);
    if (phase < 0.0) phase += 1.0;
    const float lambda = float(phase) * 2.0f * kPi;
    // A picked moon keeps to the night: at least 120 degrees from the sun (Scene.hlsl lights its
    // disc from the side of the sun at the elongation of its lit fraction).
    float lambdaPos = lambda;
    if (moonNightPath) lambdaPos = std::clamp(lambda, 2.0f * kPi / 3.0f, 4.0f * kPi / 3.0f);
    e.moonPhase = float(phase);
    e.moonDir = SkyDir(f, dh * 15.0f * kDeg - lambdaPos, f.decl * std::cos(lambdaPos));
    e.moonElevation = std::asin(std::clamp(e.moonDir.y, -1.0f, 1.0f)) / kDeg;
    e.moonLit = 0.5f * (1.0f - std::cos(lambda));

    // Stars: fixed on the celestial sphere, turning about the pole once per sidereal day.
    const float theta = float(std::fmod(totalHours_ / 23.9344696, 1.0)) * 2.0f * kPi;
    const XMVECTOR q = XMVectorScale(f.Q, std::cos(theta)) + XMVectorScale(f.W, std::sin(theta));
    const XMVECTOR w = XMVectorScale(f.Q, -std::sin(theta)) + XMVectorScale(f.W, std::cos(theta));
    XMStoreFloat3(&e.celestial[0], q);
    XMStoreFloat3(&e.celestial[1], XMVectorNegate(w));
    XMStoreFloat3(&e.celestial[2], f.P);

    const Key k = SampleKeys(elevDeg);
    e.darkness = SmoothStep(10.0f, -8.0f, elevDeg);
    e.ambient = k.ambient;
    if (e.darkness > 0.0f) e.ambient = Lerp3(k.ambient, Scale3(k.ambient, L.nightAmbient), e.darkness);
    e.skyTint = k.skyTint;
    e.skyGlow = Scale3(k.skyGlow, L.skyGlowGain);
    e.lightBlend = k.blend;
    e.shadowStrength = kShadowStrength;
    // Main light: the sun down to 4 degrees below the horizon (its colour is black there),
    // then the moon fading in: a dim, cool light with RT shadows (same path as the sun), by
    // its lit fraction, while it is above the horizon.
    const float moonUp = SmoothStep(-1.0f, 6.0f, e.moonElevation);
    if (elevDeg > -4.0f)
    {
        e.sunDir = sunDir;
        e.sunColor = k.sun;
    }
    else
    {
        // Moonlight (and its RT shadows) in proportion to the lit fraction: none without a moon.
        e.sunDir = e.moonDir;
        e.sunColor = Scale3(kMoonLight, SmoothStep(-4.0f, -16.0f, elevDeg) * L.moonLight * 1.3f * e.moonLit * moonUp);
    }
    // Starlight only without the moon: the night's sky light and the night sky darker; a bright
    // moon lightens both a little. Weighted by the darkness: the day is unchanged (factor 1).
    {
        const float nightK = Lerp(1.0f, Lerp(0.7f, 1.1f, e.moonLit * moonUp), e.darkness);
        e.ambient = Scale3(e.ambient, nightK);
        e.skyTint = Scale3(e.skyTint, nightK);
    }
    e.stars = SmoothStep(-5.0f, -12.0f, elevDeg) * L.starGain;
    e.starFaint = 0.6f * e.moonLit * moonUp * e.stars;
    // The moon disc: above the horizon and lit; pale by day.
    e.moon = SmoothStep(-1.5f, 1.5f, e.moonElevation) * SmoothStep(0.01f, 0.06f, e.moonLit);
    e.moonDay = 1.0f - e.darkness;
    // Analytic sky over the painted one: off in the day (the original look), in from the low
    // sun through the night. Sun disc in the key colour while the sun is near the horizon.
    e.skyModel = SmoothStep(L.skyModelHigh, L.skyModelLow, elevDeg);
    const float sunMax = std::max(k.sun.x, std::max(k.sun.y, k.sun.z));
    if (e.skyModel > 0.0f && sunMax > 0.0f && elevDeg > -2.0f)
        e.sunDisc = Scale3(k.sun, L.sunDiscGain * e.skyModel / sunMax);

    // Tracks painted at night (MAP4: dark fog colour): their textures already carry the night,
    // so the lit model darkens them less, the sky keeps more of its own colours, and the lamps
    // are on at any hour.
    e.trackNight = SmoothStep(0.25f, 0.12f, Luma(baseFog));
    if (e.trackNight > 0.0f)
    {
        const float keep = e.trackNight * L.paintedNight;
        e.lightBlend *= 1.0f - keep;
        e.skyTint = Lerp3(e.skyTint, XMFLOAT3(1.0f, 1.0f, 1.0f), keep);
        e.skyGlow = Scale3(e.skyGlow, 1.0f - keep); // no sunset over a painted night
        e.skyModel *= 1.0f - keep;                  // nor an analytic sky over it (stars stay)
        e.sunDisc = Scale3(e.sunDisc, 1.0f - keep);
    }

    // Fog follows the sky: the track's fog colour (matches the panorama's horizon) tinted like
    // the sky, plus the horizon glow.
    e.fogColor = Add3(Mul3(baseFog, e.skyTint), Scale3(e.skyGlow, 0.6f));
    e.fogDensity = baseDensity;
    e.fogBase = baseFog;
    e.fogDirectional = e.skyModel; // reduced by the weather below
    e.skyline = skyline;
    e.weatherNow = Current();

    // Weather: clouds (overcast, rain, fog) flatten the light into a grey sky light.
    e.rain = rain_;
    e.fog = fog_;
    e.wetness = std::max(wet_, minWetness);
    const float o = cloud_;
    e.overcast = o;
    if (o > 0.0f)
    {
        // Sky light under clouds: a share of the clear-sky light (ambient + half the sun).
        const float grey = L.overcastLight * Luma(Add3(e.ambient, Scale3(e.sunColor, 0.5f)));
        e.sunColor = Scale3(e.sunColor, 1.0f - (1.0f - L.overcastSun) * o);
        e.ambient = Lerp3(e.ambient, Grey(grey, 1.0f), o);
        e.lightBlend = std::max(e.lightBlend, o * (1.0f - e.trackNight * L.paintedNight));
        const float skyGrey = Luma(e.skyTint) * 0.8f;
        e.skyTint = Lerp3(e.skyTint, Grey(skyGrey, 1.0f), o);
        e.skyGlow = Scale3(e.skyGlow, 1.0f - o);
        e.fogColor = Lerp3(e.fogColor, Grey(Luma(e.fogColor) * 0.9f, 1.0f), o);
        e.stars *= 1.0f - o;
        e.moon *= 1.0f - 0.9f * o;
        e.skyFog = std::max(e.skyFog, L.overcastSky * o);
        e.skyGrey = L.overcastGrey * o;
        e.sunDisc = Scale3(e.sunDisc, 1.0f - o);
        e.fogDirectional *= 1.0f - o;
    }
    // Rain thickens the track's haze; fog adds its own density (rain and fog together: both).
    if (rain_ > 0.0f)
    {
        e.skyFog = std::max(e.skyFog, 0.55f * rain_);
        e.fogDensity *= 1.0f + L.rainHaze * rain_;
    }
    if (fog_ > 0.0f)
    {
        // Fog: a neutral, luminous grey at the brightness of the horizon (dark at night).
        e.fogColor = Lerp3(e.fogColor, Grey(Luma(e.fogColor) * L.fogBright, 0.5f), fog_);
        e.skyFog = std::max(e.skyFog, 0.95f * fog_);
        e.fogDensity += L.fogDensity * fog_;
        e.fogDirectional *= 1.0f - fog_;
    }
    // Fog banks: come with the fog, drift with the wind (deterministic: the Advance clock), thin
    // out at the end of their drift while the next forms upwind of its place.
    e.bankHeight = std::max(L.bankHeight, 0.5f);
    if (fog_ > 0.0f && L.fogBanks > 0.0f && bankCount_ > 0)
    {
        const float wa = L.windDirDeg * kDeg;
        const float wx = std::sin(wa), wz = std::cos(wa);
        const float span = std::max(L.bankDrift, 0.0f);
        const double cycle = 2.0 * std::max(span, 1.0f) / std::max(L.bankDriftSpeed, 0.01f); // seconds per drift
        for (uint32_t i = 0; i < bankCount_; ++i)
        {
            FogBank b = banks_[i];
            const float u = float(std::fmod(bankTime_ / cycle + double(bankPhase_[i]), 1.0));
            const float off = (2.0f * u - 1.0f) * span;
            b.center.x += wx * off;
            b.center.z += wz * off;
            b.height = e.bankHeight;
            b.sigma *= L.bankDensity * L.fogBanks * fog_ * SmoothStep(0.0f, 0.2f, u) * (1.0f - SmoothStep(0.8f, 1.0f, u));
            if (b.sigma > 0.0f) e.banks[e.bankCount++] = b;
        }
    }

    // Lamps: switched on at dusk / night and in rain or fog (at any hour on a night track).
    // Their light and glows are faint by day, full at night.
    const float weatherDark = std::max(std::max(rain_, fog_), 0.3f * o);
    e.headlights = std::max(std::max(SmoothStep(0.25f, 0.45f, e.darkness), SmoothStep(0.2f, 0.5f, std::max(rain_, fog_))),
                            e.trackNight);
    e.lampLight = std::max(std::max(e.darkness, L.lampWeather * weatherDark), e.trackNight);
    const float glowNight = std::max(std::max(e.darkness, 0.6f * fog_ + 0.4f * rain_), std::max(0.2f * o, e.trackNight));
    e.glowGain = Lerp(L.glowDay * L.lampDay, 1.0f, Saturate(glowNight));
    e.emissiveGain = Lerp(L.emissiveDay * L.lampDay, L.emissiveNight, Saturate(glowNight));
    // City lights: street lamps, floodlights and lit windows switch on at dusk (always on a
    // painted-night track); the city's warm glow on the night sky and in the fog.
    e.cityLamps = std::max(SmoothStep(0.15f, 0.45f, e.darkness), e.trackNight);
    e.cityGlow = city * L.cityGlow * std::max(SmoothStep(0.3f, 0.8f, e.darkness), e.trackNight);
    const float darkSky = (1.0f - Saturate(city)) * (1.0f - o) * (1.0f - fog_);
    e.starFaint = Saturate(e.starFaint + 0.42f * (1.0f - darkSky) * Saturate(e.cityGlow));
    if (e.cityGlow > 0.0f)
    {
        const float g = 0.05f * e.cityGlow * (1.0f + 1.5f * std::max(o, fog_)); // clouds and fog carry it
        e.fogColor = Add3(e.fogColor, XMFLOAT3(1.0f * g, 0.62f * g, 0.34f * g));
    }

    // Wind: mean strength from the weather, slow gusts (deterministic: they follow the clock
    // of Advance, so scripted runs replay them).
    const float a = L.windDirDeg * kDeg;
    e.windDir = XMFLOAT2(std::sin(a), std::cos(a));
    e.windStrength = wind_;
    const double g = gustTime_;
    const float gust = 0.5f + 0.5f * float(0.6 * std::sin(0.37 * g) + 0.3 * std::sin(1.13 * g + 1.7) +
                                           0.1 * std::sin(2.9 * g + 0.4));
    e.windGust = gust;
    e.windGustiness = Saturate(L.gustAmount * (0.4f + wind_));
    e.windSpeed = wind_ * L.windMaxSpeed * (1.0f + L.gustAmount * (gust - 0.5f) * 2.0f);
    const float drift = e.windSpeed * L.rainDrift;
    e.rainFall = XMFLOAT3(e.windDir.x * drift, -L.rainFall, e.windDir.y * drift);
    XMStoreFloat3(&e.rainDir, XMVector3Normalize(XMVectorNegate(XMLoadFloat3(&e.rainFall))));
    return e;
}

// ---- Moon of the night -------------------------------------------------------------------

uint32_t MoonPick(uint32_t seed)
{
    // A hash of the seed (its own stream: the dynamic weather and the banks use the seed too).
    // Salt chosen so that the default seed 1 gives a half moon (not the full one); seeds 1..5
    // give 1/2, 1/4, full, 3/4, none.
    uint32_t x = seed * 0x9E3779B1u + 0x6D6F7003u;
    x ^= x >> 16;
    x *= 0x7FEB352Du;
    x ^= x >> 15;
    x *= 0x846CA68Bu;
    x ^= x >> 16;
    return x % kMoonPicks;
}

float MoonPickPhase(uint32_t pick)
{
    // Waxing phase of the lit fraction 0, 1/4, 1/2, 3/4, 1: lit = (1 - cos(2 pi phase)) / 2.
    const float lit = float(std::min(pick, kMoonPicks - 1)) / float(kMoonPicks - 1);
    return std::acos(std::clamp(1.0f - 2.0f * lit, -1.0f, 1.0f)) / (2.0f * kPi);
}

const char* MoonPickName(uint32_t pick)
{
    static const char* kNames[kMoonPicks] = {"none", "1/4", "1/2", "3/4", "full"};
    return kNames[std::min(pick, kMoonPicks - 1)];
}

// ---- Fog banks ---------------------------------------------------------------------------

float FogBankDensity(const FogBank& b, const XMFLOAT3& p)
{
    if (b.sigma <= 0.0f) return 0.0f;
    const float dx = p.x - b.center.x, dy = p.y - b.center.y, dz = p.z - b.center.z;
    const float a = (dx * b.axisX + dz * b.axisZ) / b.along;
    const float c = (dz * b.axisX - dx * b.axisZ) / b.across;
    const float h = dy / b.height;
    const float q = a * a + c * c + h * h;
    if (q >= 1.0f) return 0.0f;
    const float w = 1.0f - q;
    return b.sigma * w * w * w;
}

float FogBankDensity(const FogBankSet& banks, uint32_t count, const XMFLOAT3& p)
{
    float s = 0.0f;
    for (uint32_t i = 0; i < count && i < kMaxFogBanks; ++i) s += FogBankDensity(banks[i], p);
    return s;
}

float FogBankDepth(const FogBank& b, const XMFLOAT3& o, const XMFLOAT3& d, float T)
{
    // In the bank's normalised frame the ray is q(t) = q0 + dn t and the density
    // sigma (1 - |q|^2)^3 inside the unit sphere: |q|^2 = A t^2 + 2 B t + C. With s the position
    // along the chord (-1..1), 1 - |q|^2 = k (1 - s^2): the integral is sigma k^3 w [G(s)].
    if (b.sigma <= 0.0f || T <= 0.0f) return 0.0f;
    const float ox = o.x - b.center.x, oy = o.y - b.center.y, oz = o.z - b.center.z;
    const float ia = 1.0f / b.along, ic = 1.0f / b.across, ih = 1.0f / b.height;
    const float qa = (ox * b.axisX + oz * b.axisZ) * ia, qc = (oz * b.axisX - ox * b.axisZ) * ic, qh = oy * ih;
    const float da = (d.x * b.axisX + d.z * b.axisZ) * ia, dc = (d.z * b.axisX - d.x * b.axisZ) * ic, dh = d.y * ih;
    const float A = da * da + dc * dc + dh * dh;
    if (A <= 1e-12f) return 0.0f;
    const float B = qa * da + qc * dc + qh * dh;
    const float C = qa * qa + qc * qc + qh * qh;
    const float tMid = -B / A;
    const float k = 1.0f - (C - B * B / A);
    if (k <= 0.0f) return 0.0f;
    const float w = std::sqrt(k / A);
    const float s1 = std::clamp((0.0f - tMid) / w, -1.0f, 1.0f), s2 = std::clamp((T - tMid) / w, -1.0f, 1.0f);
    if (s2 <= s1) return 0.0f;
    auto G = [](float s) {
        const float s2 = s * s;
        return s * (1.0f + s2 * (-1.0f + s2 * (0.6f - s2 / 7.0f)));
    };
    return b.sigma * k * k * k * w * (G(s2) - G(s1));
}

float FogBankDepth(const FogBankSet& banks, uint32_t count, const XMFLOAT3& o, const XMFLOAT3& d, float T)
{
    float tau = 0.0f;
    for (uint32_t i = 0; i < count && i < kMaxFogBanks; ++i) tau += FogBankDepth(banks[i], o, d, T);
    return tau;
}

float FogVisibilitySpeed(float visibility, float caution)
{
    // Stop within what can be seen plus a margin, braking at 12 m/s2: 8 m of visibility ~110
    // km/h, 50 m ~150 km/h, the 190 m of the fog itself ~250 km/h (no limit in practice).
    if (caution <= 0.0f) return 1e9f;
    return std::sqrt(2.0f * 12.0f * (std::max(visibility, 0.0f) + 30.0f / caution));
}

void Environment::SetBankLine(const std::vector<XMFLOAT3>& line)
{
    bankCount_ = 0;
    if (line.size() < 8) return;
    std::vector<float> acc(line.size() + 1, 0.0f);
    for (size_t i = 0; i < line.size(); ++i)
    {
        const XMFLOAT3& a = line[i];
        const XMFLOAT3& b = line[(i + 1) % line.size()];
        acc[i + 1] = acc[i] + std::sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y) + (b.z - a.z) * (b.z - a.z));
    }
    const float length = acc.back();
    if (length < 200.0f) return;
    const uint32_t n = std::clamp<uint32_t>(uint32_t(std::lround(length / std::max(look.bankSpacing, 50.0f))), 4u, kMaxFogBanks);
    // Own random stream from the weather seed (the dynamic weather's is untouched): the same
    // layout on every peer of a race.
    uint32_t rng = 0x85EBCA6Bu ^ (weatherSeed * 0x9E3779B1u) ^ 0x464F4742u;
    if (rng == 0) rng = 1;
    auto rnd = [&]() {
        rng ^= rng << 13;
        rng ^= rng >> 17;
        rng ^= rng << 5;
        return float(rng >> 8) / float(1u << 24);
    };
    for (uint32_t i = 0; i < n; ++i)
    {
        // Spread along the line (one per stretch, jittered), off to one side or across the road.
        const float s = (float(i) + 0.15f + 0.7f * rnd()) * length / float(n);
        const size_t k = std::min<size_t>(size_t(std::upper_bound(acc.begin(), acc.end(), s) - acc.begin()) - 1,
                                          line.size() - 1);
        const XMFLOAT3& a = line[k];
        const XMFLOAT3& b = line[(k + 1) % line.size()];
        const float seg = std::max(acc[k + 1] - acc[k], 1e-3f);
        const float t = std::clamp((s - acc[k]) / seg, 0.0f, 1.0f);
        const XMFLOAT3 p(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.z + (b.z - a.z) * t);
        float tx = b.x - a.x, tz = b.z - a.z;
        const float tl = std::sqrt(tx * tx + tz * tz);
        tx = tl > 1e-4f ? tx / tl : 1.0f;
        tz = tl > 1e-4f ? tz / tl : 0.0f;
        const float lateral = (2.0f * rnd() - 1.0f) * 20.0f;
        const float turn = (2.0f * rnd() - 1.0f) * 25.0f * kDeg;
        FogBank fb;
        fb.center = XMFLOAT3(p.x + tz * lateral, p.y - 2.0f, p.z - tx * lateral);
        fb.axisX = tx * std::cos(turn) - tz * std::sin(turn);
        fb.axisZ = tx * std::sin(turn) + tz * std::cos(turn);
        fb.along = 50.0f + 80.0f * rnd();
        fb.across = 25.0f + 30.0f * rnd();
        fb.height = look.bankHeight;
        fb.sigma = 0.6f + 0.4f * rnd(); // times look.bankDensity in Compute
        banks_[i] = fb;
        bankPhase_[i] = rnd();
    }
    bankCount_ = n;
}

float FillFogBanks(const EnvironmentParams& env, const XMFLOAT3& eye, LocalLightConstants& out)
{
    out.bankCount = 0;
    out.bankInvHeight = 1.0f / std::max(env.bankHeight, 0.5f);
    out.scatter = XMFLOAT4(env.look.scatter, env.look.lampFalloff, env.rain, env.look.scatterMin);
    for (uint32_t k = 0; k < kMaxLocalLights; ++k) out.medium[k] = env.fogDensity;
    if (env.bankCount == 0) return 0.0f;
    // The banks nearest to the camera (distance to the centre less the long half extent).
    std::vector<std::pair<float, uint32_t>> order;
    for (uint32_t i = 0; i < env.bankCount; ++i)
    {
        const FogBank& b = env.banks[i];
        const float dx = b.center.x - eye.x, dy = b.center.y - eye.y, dz = b.center.z - eye.z;
        order.push_back({std::sqrt(dx * dx + dy * dy + dz * dz) - b.along, i});
    }
    std::sort(order.begin(), order.end());
    for (const auto& o : order)
    {
        if (out.bankCount >= kGpuFogBanks) break;
        const FogBank& b = env.banks[o.second];
        out.bankCenter[out.bankCount] = XMFLOAT4(b.center.x, b.center.y, b.center.z, b.sigma);
        out.bankAxis[out.bankCount] = XMFLOAT4(b.axisX, b.axisZ, 1.0f / b.along, 1.0f / b.across);
        ++out.bankCount;
    }
    // Each light's beams: the weather's fog plus the mean bank density between camera and lamp.
    for (uint32_t k = 0; k < out.count; ++k)
    {
        const XMFLOAT4& pr = out.posRange[k];
        XMFLOAT3 d(pr.x - eye.x, pr.y - eye.y, pr.z - eye.z);
        const float len = std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z);
        if (len < 0.1f)
        {
            out.medium[k] = env.fogDensity + FogBankDensity(env.banks, env.bankCount, eye);
            continue;
        }
        d = XMFLOAT3(d.x / len, d.y / len, d.z / len);
        out.medium[k] = env.fogDensity + FogBankDepth(env.banks, env.bankCount, eye, d, len) / len;
    }
    return FogBankDensity(env.banks, env.bankCount, eye);
}

// ---- Local lights ------------------------------------------------------------------------

std::vector<uint32_t> BuildLocalLights(const std::vector<CarLamp>& lamps, const XMFLOAT3& eye,
                                       const EnvironmentParams& env, LocalLightConstants& out)
{
    out = LocalLightConstants{};
    std::vector<uint32_t> chosen;
    if (lamps.empty()) return chosen;
    const LookParams& L = env.look;
    // Preserve the dusk preset and daytime tunnel lighting. The extra reach
    // comes in after twilight and shares each working headlight's own slot.
    const float night = SmoothStep(-10.0f, -16.0f, env.sunElevation);
    if (night > 0 && L.headThrow > 0 && L.headGain > 0)
        out.highBeam = XMFLOAT4(night * L.headGain, std::min(L.headThrow, 500.0f),
                                std::cos(19.0f * kDeg), std::cos(8.0f * kDeg));

    // Cars by distance to the camera (their nearest lamp).
    std::vector<std::pair<float, uint32_t>> cars;
    for (const CarLamp& l : lamps)
    {
        if (l.car == kPoolLampCar) continue; // pools below
        if (!l.inTunnel && env.lampLight <= 0.0f) continue;
        const float dx = l.pos.x - eye.x, dy = l.pos.y - eye.y, dz = l.pos.z - eye.z;
        const float d = std::sqrt(dx * dx + dy * dy + dz * dz);
        bool seen = false;
        for (auto& c : cars)
            if (c.second == l.car)
            {
                c.first = std::min(c.first, d);
                seen = true;
            }
        if (!seen) cars.push_back({d, l.car});
    }
    std::sort(cars.begin(), cars.end());
    // At most 3 lights per car: 5 cars always fit. The last one fades out as the next car
    // comes as close, so the set changes without a visible jump.
    const size_t kCars = static_cast<size_t>(std::clamp(L.lightCars, 1.0f, 16.0f));
    float lastFade = 1.0f;
    if (cars.size() > kCars)
    {
        lastFade = SmoothStep(0.0f, 8.0f, cars[kCars].first - cars[kCars - 1].first);
        cars.resize(kCars);
    }

    auto add = [&](uint32_t car, const XMFLOAT3& pos, const XMFLOAT3& dir, float range, float outerDeg,
                   float innerDeg, const XMFLOAT3& color, const XMFLOAT4& params) {
        const uint32_t i = out.count++;
        out.posRange[i] = XMFLOAT4(pos.x, pos.y, pos.z, range);
        out.dirCos[i] = XMFLOAT4(dir.x, dir.y, dir.z, std::cos(outerDeg * kDeg));
        out.colorCos[i] = XMFLOAT4(color.x, color.y, color.z, std::cos(innerDeg * kDeg));
        out.params[i] = params;
        out.car[i] = car;
    };
    constexpr float kMin = 1e-3f; // lights below this intensity are left out

    for (size_t ci = 0; ci < cars.size(); ++ci)
    {
        const uint32_t car = cars[ci].second;
        chosen.push_back(car);
        const float fade = ci + 1 == kCars ? lastFade : 1.0f;
        // Headlights (one spot each), the brake / tail lights (one red spot between them),
        // car 6's exhaust (orange).
        uint32_t heads = 0;
        float brakeOn = 0.0f, brakeN = 0.0f;
        XMVECTOR brakePos = XMVectorZero(), brakeDir = XMVectorZero();
        const CarLamp* exhaust = nullptr;
        const CarLamp* fixtures[2] = {};
        uint32_t fixtureCount = 0;
        for (const CarLamp& l : lamps)
        {
            if (l.car != car) continue;
            if (l.kind == LampKind::Fixture && l.on > 0.0f && fixtureCount < 2) fixtures[fixtureCount++] = &l;
            const float light = l.inTunnel ? 1.0f : env.lampLight;
            if (l.kind == LampKind::Head && L.headIntensity * l.on * light * fade > kMin) ++heads;
            if (l.kind == LampKind::Brake && l.on > 0.0f)
            {
                brakeOn = std::max(brakeOn, l.on * light);
                brakeN += 1.0f;
                brakePos += XMLoadFloat3(&l.pos);
                brakeDir += XMLoadFloat3(&l.dir);
            }
            if (l.kind == LampKind::Exhaust && l.on > 0.0f) exhaust = &l;
        }
        const float brakeI = L.brakeIntensity * brakeOn * fade;
        const float exhaustI = exhaust ? L.exhaustIntensity * exhaust->on * env.lampLight * fade : 0.0f;
        const float fixtureI = L.fixtureIntensity * env.lampLight * fade;
        const uint32_t need = heads + (brakeI > kMin ? 1 : 0) + (exhaustI > kMin ? 1 : 0) + (fixtureI > kMin ? fixtureCount : 0);
        if (need == 0) continue;
        if (out.count + need > kMaxLocalLights) break;

        for (const CarLamp& l : lamps)
        {
            if (l.car != car || l.kind != LampKind::Head) continue;
            const float on = l.on;
            const float light = l.inTunnel ? 1.0f : env.lampLight;
            const float intensity = L.headIntensity * on * light * fade;
            if (intensity <= kMin) continue;
            // Warm white low beam. The origin sits a little in front of the lamp so its own
            // body does not shadow it.
            const XMFLOAT3 origin(l.pos.x + l.dir.x * kBeamLead, l.pos.y + l.dir.y * kBeamLead,
                                  l.pos.z + l.dir.z * kBeamLead);
            const bool fitted = l.lens != LampLens::Standard;
            const uint32_t flags = kLightShadowFlag | (fitted ? kLightLensFlag : 0) |
                                   (l.lens == LampLens::Glass ? kLightGlassFlag : 0);
            const float radius = fitted ? 1.6f * l.size : 0.2f + 1.5f * l.size;
            add(car, origin, l.dir, L.headRange, L.headOuter, L.headInner,
                XMFLOAT3(1.0f * intensity, 0.92f * intensity, 0.78f * intensity),
                XMFLOAT4(radius, L.headFace * on * std::max(env.glowGain, light) * fade, 0.0f, float(flags)));
        }
        if (brakeI > kMin)
        {
            // Red light behind the car: wide cone, short range, shadowed.
            XMFLOAT3 pos, dir;
            XMStoreFloat3(&dir, XMVector3Normalize(brakeDir));
            XMStoreFloat3(&pos, XMVectorScale(XMVector3Normalize(brakeDir), 0.12f) + XMVectorScale(brakePos, 1.0f / brakeN));
            add(car, pos, dir, L.brakeRange, 80.0f, 40.0f, XMFLOAT3(1.0f * brakeI, 0.07f * brakeI, 0.03f * brakeI),
                XMFLOAT4(0.0f, 0.0f, 1.0f, float(kLightShadowFlag)));
        }
        if (exhaustI > kMin)
        {
            const XMFLOAT3 pos(exhaust->pos.x + exhaust->dir.x * 0.1f, exhaust->pos.y + exhaust->dir.y * 0.1f,
                               exhaust->pos.z + exhaust->dir.z * 0.1f);
            add(car, pos, exhaust->dir, 5.0f, 100.0f, 50.0f, XMFLOAT3(1.0f * exhaustI, 0.45f * exhaustI, 0.12f * exhaustI),
                XMFLOAT4(0.0f, 0.0f, 2.0f, 0.0f));
        }
        for (uint32_t fi = 0; fi < fixtureCount && fixtureI > kMin; ++fi)
        {
            // Lit signs / gantry boards: a wide warm-white spot onto them, no shadow ray. Street
            // lamps and floodlights bring their own cone, range and colour (CarLamp, 0 = default).
            const CarLamp& l = *fixtures[fi];
            const float i = fixtureI * l.on;
            const float outer = l.cone > 0.0f ? l.cone : 70.0f;
            add(car, l.pos, l.dir, l.range > 0.0f ? l.range : std::max(L.fixtureRange, 1.6f * l.reach), outer, 0.5f * outer,
                XMFLOAT3(l.tint.x * i, l.tint.y * i, l.tint.z * i), XMFLOAT4(0.0f, 0.0f, 3.0f, 0.0f));
        }
    }
    // Fixture pools: the scene's farther fixtures (street lamps, floodlights) as plain spots.
    const float poolI = L.fixtureIntensity * L.poolIntensity * env.lampLight;
    for (const CarLamp& l : lamps)
    {
        if (l.car != kPoolLampCar || out.poolCount >= kMaxPoolLights || poolI * l.on <= kMin) continue;
        const uint32_t i = out.poolCount++;
        const float k = poolI * l.on;
        // The lamp's own cone, range and colour (street lamps, floodlights; 0 = the defaults).
        const float outer = l.cone > 0.0f ? l.cone : 70.0f;
        const float range = l.range > 0.0f ? l.range : std::max(L.fixtureRange, 1.6f * l.reach);
        out.poolPosRange[i] = XMFLOAT4(l.pos.x, l.pos.y, l.pos.z, range);
        out.poolDirCos[i] = XMFLOAT4(l.dir.x, l.dir.y, l.dir.z, std::cos(outer * kDeg));
        out.poolColorCos[i] = XMFLOAT4(l.tint.x * k, l.tint.y * k, l.tint.z * k, std::cos(0.5f * outer * kDeg));
    }
    return chosen;
}

// ---- Checks ------------------------------------------------------------------------------

int CheckEnvironmentIdentity(const Environment& envIn, const XMFLOAT3& baseFog, float baseDensity, FILE* log)
{
    int failures = 0;
    auto check = [&](bool ok, const char* what) {
        std::fprintf(log, "  [%s] %s\n", ok ? "PASS" : "FAIL", what);
        if (!ok) ++failures;
    };
    // Noon, clear, start-up: exactly the values the renderer used before this branch.
    Environment env = envIn;
    env.startHour = 12.0f;
    env.cycleMinutes = 0.0f;
    env.weather = Weather::Clear;
    env.heading = 0.0f; // a track's sky heading turns the noon sun on purpose (--track-sky off: 0)
    env.moonPhase = kDefaultMoonPhase;
    env.SetClock(0.0);
    env.SnapWeather();
    EnvironmentParams e = env.Compute(baseFog, baseDensity);
    XMFLOAT3 sun0;
    XMStoreFloat3(&sun0, XMVector3Normalize(XMVectorSet(0.45f, 0.55f, -0.70f, 0.0f))); // Renderer's original
    std::fprintf(log, "Noon / clear identity (fog %.3f %.3f %.3f, density %.5f):\n", baseFog.x, baseFog.y, baseFog.z,
                 baseDensity);
    const bool dark = Luma(baseFog) < 0.25f;
    check(std::memcmp(&e.sunDir, &sun0, sizeof(sun0)) == 0, "sun direction bit-identical to the original");
    check(e.shadowStrength == 0.42f, "shadow strength 0.42");
    check(std::memcmp(&e.fogColor, &baseFog, sizeof(baseFog)) == 0 || dark, "fog colour = the track's (bit-identical)");
    check(e.fogDensity == baseDensity, "fog density = the track's (bit-identical)");
    check(e.lightBlend == 0.0f, "lighting blend 0 (original unlit path)");
    check(e.skyTint.x == 1.0f && e.skyTint.y == 1.0f && e.skyTint.z == 1.0f || dark, "sky tint exactly 1");
    check(e.skyGlow.x == 0.0f && e.skyGlow.y == 0.0f && e.skyGlow.z == 0.0f, "no horizon glow");
    check(e.stars == 0.0f && e.moon == 0.0f && e.skyFog == 0.0f, "no stars, moon, sky fog");
    check(e.skyModel == 0.0f && e.fogDirectional == 0.0f && e.sunDisc.x == 0.0f && e.sunDisc.y == 0.0f &&
              e.sunDisc.z == 0.0f,
          "no analytic sky, sun disc or directional fog");
    check(std::memcmp(&e.sunTrue, &sun0, sizeof(sun0)) == 0, "true sun = the original sun");
    check(e.wetness == 0.0f && e.rain == 0.0f && e.fog == 0.0f && e.overcast == 0.0f, "dry, no rain / fog / clouds");
    check((e.lampLight == 0.0f && e.headlights == 0.0f) || dark, "lamps cast no light, headlights off");
    // With --look lampDay=0 the lit brake lamps and their glows are the original ones too.
    Environment env0 = env;
    env0.look.lampDay = 0.0f;
    const EnvironmentParams e0 = env0.Compute(baseFog, baseDensity);
    check((e0.glowGain == 0.0f && e0.emissiveGain == 0.0f) || dark, "lampDay=0: no glow sprites, no emissive boost");
    std::vector<CarLamp> lamps(4);
    for (uint32_t i = 0; i < 4; ++i)
    {
        lamps[i].kind = i < 2 ? LampKind::Head : LampKind::Brake;
        lamps[i].on = 1.0f;
        lamps[i].dir = XMFLOAT3(0, 0, i < 2 ? 1.0f : -1.0f);
        lamps[i].pos = XMFLOAT3(float(i), 0.5f, 0.0f);
    }
    LocalLightConstants lc;
    BuildLocalLights(lamps, XMFLOAT3(0, 2, -10), e, lc);
    check(lc.count == 0 || dark, "no local lights at noon (braking car)");
    FillFogBanks(e, XMFLOAT3(0, 2, -10), lc);
    check(e.bankCount == 0 && lc.bankCount == 0, "no fog banks in clear weather");

    // Fog and overcast never wet the road; rain does, and it dries afterwards.
    for (Weather w : {Weather::Clear, Weather::Cloudy, Weather::Overcast, Weather::Fog})
    {
        Environment t = env;
        t.weather = w;
        t.SnapWeather();
        for (int i = 0; i < 600; ++i) t.Advance(1.0f / 10.0f);
        char what[96];
        std::snprintf(what, sizeof(what), "%s: road stays dry (wetness %.4f after 60 s)", WeatherName(w), t.Wetness());
        check(t.Wetness() == 0.0f, what);
    }
    {
        Environment t = env;
        t.weather = Weather::Rain;
        for (int i = 0; i < 600; ++i) t.Advance(1.0f / 10.0f);
        const float wetAfterRain = t.Wetness();
        t.weather = Weather::Fog;
        for (int i = 0; i < 600; ++i) t.Advance(1.0f / 10.0f);
        char what[128];
        std::snprintf(what, sizeof(what), "rain wets (%.3f after 60 s), then fog dries it (%.3f after 60 s more)",
                      wetAfterRain, t.Wetness());
        check(wetAfterRain > 0.8f && t.Wetness() < wetAfterRain * 0.7f, what);
    }
    return failures;
}
