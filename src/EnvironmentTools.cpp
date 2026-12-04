#include "EnvironmentTools.h"

#include "Renderer.h"
#include "ScreamerScene.h"

#include <cctype>
#include <cmath>
#include <cstdlib>
#include <cwchar>
#include <map>

using namespace DirectX;

namespace
{
float Lum(const XMFLOAT3& c) { return 0.3f * c.x + 0.59f * c.y + 0.11f * c.z; }

std::wstring WithSuffix(const std::wstring& path, const wchar_t* suffix)
{
    const size_t dot = path.find_last_of(L'.');
    const size_t slash = path.find_last_of(L"\\/");
    if (dot == std::wstring::npos || (slash != std::wstring::npos && dot < slash)) return path + suffix;
    return path.substr(0, dot) + suffix + path.substr(dot);
}

void Row(FILE* f, const char* weather, const EnvironmentParams& e)
{
    std::fprintf(f,
                 "%s,%.3f,%.3f,%.5f,%.5f,%.5f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,"
                 "%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.6f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,"
                 "%.4f,%.4f,%.4f,%.4f,%.3f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%s\n",
                 weather, e.hour, e.sunElevation, e.sunDir.x, e.sunDir.y, e.sunDir.z, e.sunColor.x, e.sunColor.y,
                 e.sunColor.z, e.ambient.x, e.ambient.y, e.ambient.z, e.lightBlend, e.darkness, e.skyTint.x, e.skyTint.y,
                 e.skyTint.z, e.skyGlow.x, e.skyGlow.y, e.skyGlow.z, e.stars, e.moon, e.skyFog, e.fogColor.x, e.fogColor.y,
                 e.fogColor.z, e.fog, e.fogDensity, e.wetness, e.rain, e.overcast, e.headlights, e.lampLight, e.glowGain,
                 e.emissiveGain, e.windStrength, e.windSpeed, e.windGust, e.rainDir.x, e.rainDir.y, e.rainDir.z,
                 e.trackNight, e.shadowStrength, e.skyGrey, e.moonElevation, e.moonLit, e.moonPhase, e.skyModel,
                 Lum(e.sunDisc), e.fogDirectional, e.starFaint, WeatherName(e.weatherNow));
}

const char* kHeader = "weather,hour,sun_elev,sun_x,sun_y,sun_z,sun_r,sun_g,sun_b,amb_r,amb_g,amb_b,light_blend,"
                      "darkness,tint_r,tint_g,tint_b,glow_r,glow_g,glow_b,stars,moon,sky_fog,fog_r,fog_g,fog_b,fog,"
                      "fog_density,wetness,rain,overcast,headlights,lamp_light,glow_gain,emissive_gain,wind,"
                      "wind_speed,gust,rain_dir_x,rain_dir_y,rain_dir_z,track_night,shadow_strength,sky_grey,"
                      "moon_elev,moon_lit,moon_phase,sky_model,sun_disc,fog_directional,star_faint,weather_now\n";
} // namespace

// ---- Options -----------------------------------------------------------------------------

const char* RunProfileName(RunProfile p)
{
    switch (p)
    {
    case RunProfile::None: return "none";
    case RunProfile::Sunrise: return "sunrise";
    case RunProfile::Sunset: return "sunset";
    case RunProfile::DawnToDusk: return "dawn-to-dusk";
    case RunProfile::DuskToNight: return "dusk-to-night";
    case RunProfile::Night: return "night";
    default: return "?";
    }
}

bool ParseRunProfile(const std::string& s, RunProfile& p)
{
    for (uint32_t i = 0; i < static_cast<uint32_t>(RunProfile::Count); ++i)
        if (s == RunProfileName(static_cast<RunProfile>(i)))
        {
            p = static_cast<RunProfile>(i);
            return true;
        }
    return false;
}

// Per-track sky defaults (on unless --track-sky off; every value can be overridden by its
// option). Chosen with the horizon scan of --env-dump (open horizon in the driving direction at
// the sunrise / sunset azimuth) and the existing screenshots: see the plan.
const TrackSky kTrackSky[] = {
    // name, latitude, heading, profile, run minutes, weather, moon phase, why
    {"MAP2", 45.0f, 0.0f, RunProfile::None, 4.0f, Weather::Dynamic, kMoonPicked,
     "alpine village: noon, weather changing during the race (dynamic)"},
    {"MAP4", 45.0f, 0.0f, RunProfile::Night, 4.0f, Weather::Clear, kMoonPicked,
     "night city: stays a night with the stars and the moon of the night (picked from the seed)"},
    {"MAP5", kMap5Latitude, kMap5Heading, RunProfile::Sunset, 4.0f, Weather::Clear, kMoonPicked,
     "harbour city: the sun sets over the sea"},
    {"MAP6", kMap6Latitude, kMap6Heading, RunProfile::Sunrise, 4.0f, Weather::Clear, kMoonPicked,
     "desert: the sun rises over the open desert"},
};

const TrackSky* FindTrackSky(const std::wstring& trackPath)
{
    if (trackPath.empty()) return nullptr;
    const size_t slash = trackPath.find_last_of(L"\\/");
    std::wstring stem = trackPath.substr(slash == std::wstring::npos ? 0 : slash + 1);
    const size_t dot = stem.find_last_of(L'.');
    if (dot != std::wstring::npos) stem.resize(dot);
    std::string name = WideToUtf8(stem);
    for (char& c : name) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    for (const TrackSky& t : kTrackSky)
        if (name == t.name) return &t;
    return nullptr;
}

bool ParseEnvironmentOption(int argc, wchar_t** argv, int& i, EnvironmentOptions& o, std::string& error)
{
    error.clear();
    const std::wstring a = argv[i];
    auto value = [&](std::string& out) {
        if (i + 1 >= argc)
        {
            error = WideToUtf8(a) + " needs a value";
            return false;
        }
        out = WideToUtf8(argv[++i]);
        return true;
    };
    auto number = [&](float& out, float lo, float hi) {
        std::string v;
        if (!value(v)) return false;
        char* end = nullptr;
        const float f = std::strtof(v.c_str(), &end);
        if (!end || *end != '\0' || !(f >= lo && f <= hi))
        {
            error = WideToUtf8(a) + ": expected a number in " + std::to_string(lo) + ".." + std::to_string(hi);
            return false;
        }
        out = f;
        return true;
    };
    std::string v;
    if (a == L"--track")
    {
        // Not ours: only noted (per-track sky defaults); main's parser takes it.
        if (i + 1 < argc) o.trackPath = argv[i + 1];
        return false;
    }
    if (a == L"--time-of-day")
    {
        if (value(v))
        {
            const double h = std::fmod(std::atof(v.c_str()), 24.0);
            o.timeOfDay = static_cast<float>(h < 0.0 ? h + 24.0 : h);
            o.timeGiven = true;
        }
    }
    else if (a == L"--day-cycle")
    {
        if (value(v)) o.dayCycle = std::max(0.0f, static_cast<float>(std::atof(v.c_str())));
        o.cycleGiven = true;
    }
    else if (a == L"--weather")
    {
        if (value(v) && !ParseWeather(v, o.weather))
            error = "unknown weather '" + v + "' (clear|cloudy|overcast|rain|fog|rain-fog|dynamic)";
        o.weatherGiven = true;
    }
    else if (a == L"--weather-change")
    {
        // T:W - the weather turns to W at race time T (s): rain starting mid-race, for tests.
        if (value(v))
        {
            const size_t colon = v.find(':');
            Weather w = Weather::Rain;
            if (colon == std::string::npos || !ParseWeather(v.substr(colon + 1), w))
                error = "--weather-change T:W, e.g. 60:rain";
            o.weatherChangeAt = static_cast<float>(std::atof(v.substr(0, colon).c_str()));
            o.weatherChangeTo = w;
        }
    }
    else if (a == L"--weather-seed")
    {
        if (value(v)) o.weatherSeed = static_cast<uint32_t>(std::strtoul(v.c_str(), nullptr, 10));
    }
    else if (a == L"--wind")
    {
        // A mode, or a strength 0..1 (the form feat/vegetation's --wind S takes).
        char* end = nullptr;
        if (value(v) && !ParseWind(v, o.wind))
        {
            const float s = std::strtof(v.c_str(), &end);
            if (end && *end == '\0' && s >= 0.0f && s <= 1.0f) o.windStrength = s;
            else error = "unknown wind '" + v + "' (auto|calm|breezy|storm, or a strength 0..1)";
        }
    }
    else if (a == L"--latitude")
    {
        if (number(o.latitude, 33.5f, 79.9f)) o.latitudeGiven = true;
    }
    else if (a == L"--sky-heading")
    {
        if (number(o.heading, -360.0f, 360.0f)) o.headingGiven = true;
    }
    else if (a == L"--moon-phase")
    {
        if (number(o.moonPhase, 0.0f, 1.0f)) o.moonGiven = true;
    }
    else if (a == L"--moon-seed")
    {
        if (value(v))
        {
            o.moonSeed = static_cast<uint32_t>(std::strtoul(v.c_str(), nullptr, 10));
            o.moonSeedGiven = true;
        }
    }
    else if (a == L"--sky-run")
    {
        if (value(v) && !ParseRunProfile(v, o.profile))
            error = "unknown sky run '" + v + "' (none|sunrise|sunset|dawn-to-dusk|dusk-to-night|night)";
        o.profileGiven = true;
    }
    else if (a == L"--run-minutes")
    {
        if (number(o.runMinutes, 0.5f, 600.0f)) o.runGiven = true;
    }
    else if (a == L"--track-sky")
    {
        if (value(v))
        {
            if (v == "on") o.trackSky = true;
            else if (v == "off") o.trackSky = false;
            else error = "--track-sky on|off";
        }
    }
    else if (a == L"--look")
    {
        if (value(v)) o.look.Parse(v, error);
    }
    else if (a == L"--look-file")
    {
        if (value(v)) o.look.LoadFile(Utf8ToWide(v), error);
    }
    else if (a == L"--look-list")
    {
        o.lookList = true;
    }
    else if (a == L"--env-dump")
    {
        if (value(v)) o.envDump = Utf8ToWide(v);
    }
    else
    {
        return false;
    }
    return true;
}

const char* EnvironmentUsage()
{
    return "Lighting / weather:\n"
           "  --time-of-day HH.H       time of day at the start (default 12 = the original look, or the\n"
           "                           track's sky run: MAP4 night, MAP5 sunset, MAP6 sunrise)\n"
           "  --day-cycle MINUTES      real minutes per 24 h with the race clock (default 0 = frozen; 72: a\n"
           "                           50-lap MAP1 race runs from the start hour into the night)\n"
           "  --sky-run R              none|sunrise|sunset|dawn-to-dusk|dusk-to-night|night: start time and\n"
           "                           day-cycle speed so that --run-minutes M (default 4) cover it\n"
           "  --weather W              clear|cloudy|overcast|rain|fog|rain-fog|dynamic (default clear; MAP2\n"
           "                           dynamic); only rain wets the road; fog brings fog banks (a few\n"
           "                           metres of visibility, the AI slows down); independent of the time\n"
           "  --weather-seed N         dynamic weather sequence, fog-bank layout, the moon (default 1;\n"
           "                           every peer of a network race must use the same)\n"
           "  --weather-change T:W     the weather turns to W at race time T s (e.g. 60:rain)\n"
           "  --wind W                 auto|calm|breezy|storm (default auto: from the weather), or a\n"
           "                           strength 0..1\n"
           "  --latitude DEG           sky latitude 33.5..79.9 (default 45): shape of the sun's path\n"
           "  --sky-heading DEG        turns the whole sky (default 0 = the original noon sun)\n"
           "  --moon-phase P           0 new, 0.25 first quarter, 0.5 full, 0.75 last (default: the moon\n"
           "                           of the night picked from the seed: none, 1/4, 1/2, 3/4 or full lit;\n"
           "                           it advances day by day with the clock)\n"
           "  --moon-seed N            seed of that pick (default: the weather seed; 1..5 = 1/2, 1/4,\n"
           "                           full, 3/4, none)\n"
           "  --track-sky on|off       per-track sky defaults (default on; off = noon, clear everywhere)\n"
           "  --look k=v[,k=v...]      look parameters (lamps, sky, fog, wet look, glows), see --look-list\n"
           "  --look-file FILE         look parameters from a file (k=v per line, # comments)\n"
           "  --look-list              print the look parameters with their defaults, then exit\n"
           "  --env-dump FILE.csv      CPU only: environment over 24 h x every weather, moon month,\n"
           "                           dynamic weather timeline, horizon scan + checks, then exit\n"
           "  --sim-only S             CPU only: simulate S seconds (1/60 s frames) with the car lamps and\n"
           "                           the light list checked every frame, then exit\n"
           "  Keys: F10 next time of day (sunrise, noon, sunset, dusk, night), F11 next weather\n";
}

namespace
{
// Start hour and sky hours covered by a run profile on this sky.
void ProfileSpan(const Environment& env, RunProfile p, float& start, float& span)
{
    const float rise = env.SunriseHour(), set = env.SunsetHour();
    switch (p)
    {
    // From just before sunrise until the sun stands clear of hills and painted ridges (MAP6's
    // dunes hide it below ~3 degrees: it shows at about rise + 0.6 h).
    case RunProfile::Sunrise: start = rise - 0.25f; span = 1.5f; break;
    case RunProfile::Sunset: start = set - 0.75f; span = 1.25f; break;
    case RunProfile::DawnToDusk: start = rise - 0.5f; span = set - rise + 1.0f; break;
    case RunProfile::DuskToNight: start = set - 0.75f; span = 3.0f; break;
    case RunProfile::Night: start = 22.5f; span = 1.0f; break;
    default: start = env.startHour; span = 0.0f; break;
    }
}
} // namespace

Environment MakeEnvironment(const EnvironmentOptions& o, double startTime)
{
    Environment env;
    const TrackSky* t = o.trackSky ? FindTrackSky(o.trackPath) : nullptr;
    env.look = o.look;
    env.latitude = (o.latitudeGiven || !t) ? o.latitude : t->latitude;
    env.heading = (o.headingGiven || !t) ? o.heading : t->heading;
    // The moon: --moon-phase, else a track's own phase, else the moon of the night picked from
    // the seed (--moon-seed, else the weather seed: the same on every peer), on a night path.
    if (o.moonGiven) env.moonPhase = o.moonPhase;
    else if (t && t->moonPhase >= 0.0f) env.moonPhase = t->moonPhase;
    else
    {
        env.moonPhase = MoonPickPhase(MoonPick(o.moonSeedGiven ? o.moonSeed : o.weatherSeed));
        env.moonNightPath = true;
    }
    env.weather = (o.weatherGiven || !t) ? o.weather : t->weather;
    env.weatherSeed = o.weatherSeed;
    // How much of a city each track is (its lights' glow on the night sky): MAP1 / MAP4 cities,
    // MAP5 harbour city, MAP3 town, MAP6 desert town, MAP2 alpine village; a course or a pack 0.6.
    {
        static const std::pair<const char*, float> kCity[] = {{"MAP1", 1.0f}, {"MAP2", 0.25f}, {"MAP3", 0.5f},
                                                              {"MAP4", 1.0f}, {"MAP5", 0.8f}, {"MAP6", 0.3f}};
        env.city = 0.6f;
        std::wstring stem = o.trackPath.substr(o.trackPath.find_last_of(L"\\/") == std::wstring::npos
                                                   ? 0
                                                   : o.trackPath.find_last_of(L"\\/") + 1);
        if (stem.find(L'.') != std::wstring::npos) stem.resize(stem.find(L'.'));
        std::string name = WideToUtf8(stem);
        for (char& ch : name) ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));
        for (const auto& c : kCity)
            if (name == c.first) env.city = c.second;
    }
    env.minWetness = o.wetness;
    env.wind = o.wind;
    env.windForce = o.windStrength;
    // Start time and cycle: given values win; otherwise the run profile (given, or the track's
    // when neither the time nor the cycle was given) sets them from this sky's sunrise / sunset.
    const RunProfile profile = o.profileGiven ? o.profile
                                              : ((t && !o.timeGiven && !o.cycleGiven) ? t->profile : RunProfile::None);
    const float runMinutes = (o.runGiven || !t) ? o.runMinutes : t->runMinutes;
    float start = o.timeOfDay, cycle = o.dayCycle;
    if (profile != RunProfile::None)
    {
        float ps = 12.0f, span = 1.0f;
        ProfileSpan(env, profile, ps, span);
        if (!o.timeGiven) start = std::fmod(ps + 24.0f, 24.0f);
        if (!o.cycleGiven) cycle = runMinutes * 24.0f / std::max(span, 0.05f);
    }
    env.startHour = start;
    env.cycleMinutes = cycle;
    // A picked moon has its phase at the start of the run (the phase is kept for 0:00 of the
    // clock origin's day and advances 1/29.53 per day): no moon means none tonight.
    if (env.moonNightPath) env.moonPhase = std::fmod(env.moonPhase - start / 24.0f / kSynodicDays + 1.0f, 1.0f);
    env.clockOrigin = startTime;
    env.SetClock(startTime);
    env.SnapWeather();
    return env;
}

// ---- Interactive loop ----------------------------------------------------------------------

void EnvironmentFrame::Init(const EnvironmentOptions& o, double startTime, IScene& scene, ScreamerScene* screamer)
{
    env = MakeEnvironment(o, startTime);
    changeAt_ = o.weatherChangeAt;
    changeTo_ = o.weatherChangeTo;
    RefreshSkyline(scene);
    // Fog banks along the track's racing line (a track scene; not the course's legs).
    if (screamer && static_cast<IScene*>(screamer) == &scene) env.SetBankLine(screamer->MapLine());
    params = env.Compute(scene);
    loggedHalfHour_ = int(env.hour * 2.0f);
    const TrackSky* t = o.trackSky ? FindTrackSky(o.trackPath) : nullptr;
    if (t) LogInfo("Track sky (%s): %s; --track-sky off for the plain defaults", t->name, t->why);
    LogInfo("Sky: latitude %.1f, heading %.1f, sunrise %.2f h, sunset %.2f h, moon phase %.2f (%.0f %% lit%s)",
            env.latitude, env.heading, env.SunriseHour(), env.SunsetHour(), params.moonPhase, 100.0f * params.moonLit,
            env.moonNightPath ? ", the moon of the night picked from the seed" : "");
    LogInfo("Fog banks: %u along the racing line (seed %u), present in fog weather", env.BankCount(), env.weatherSeed);
    if (env.cycleMinutes > 0.0f)
        LogInfo("Time of day %.2f h, day cycle %.1f min per 24 h, weather %s, wind %s", env.hour, env.cycleMinutes,
                WeatherName(env.weather), WindName(env.wind));
    else
        LogInfo("Time of day %.2f h (fixed), weather %s, wind %s", env.hour, WeatherName(env.weather),
                WindName(env.wind));
    if (screamer)
    {
        screamer->lampsOn_ = params.headlights;
        screamer->tailLevel_ = params.look.tailLevel;
        screamer->SetWetness(params.wetness, params.look.wetGrip);
    }
}

void EnvironmentFrame::RefreshSkyline(const IScene& scene)
{
    UINT w = 0, h = 0;
    const std::vector<uint8_t>* atlas = scene.Atlas(w, h);
    env.SetSkyline(atlas ? atlas->data() : nullptr, w, h, scene.SkyRow());
}

void EnvironmentFrame::RefreshSkyline(const std::vector<uint8_t>& panorama)
{
    if (panorama.size() >= size_t(256) * 512 * 4) env.SetSkylinePanorama(panorama.data());
}

void EnvironmentFrame::Update(double simTime, float dt, IScene& scene, ScreamerScene* screamer, Renderer& renderer,
                              OverlayFrame* overlay)
{
    env.SetClock(simTime);
    if (changeAt_ >= 0.0f && simTime >= changeAt_)
    {
        env.weather = changeTo_;
        changeAt_ = -1.0f;
    }
    env.Advance(dt);
    params = env.Compute(scene);
    if (int(env.hour * 2.0f) != loggedHalfHour_)
    {
        loggedHalfHour_ = int(env.hour * 2.0f);
        const int minutes = int(env.hour * 60.0f);
        LogInfo("Time of day %02d:%02d (race time %.1f s, light blend %.2f, headlights %.2f)", minutes / 60,
                minutes % 60, simTime, params.lightBlend, params.headlights);
    }
    if (params.weatherNow != loggedWeather_)
    {
        if (loggedWeather_ != Weather::Count)
            LogInfo("Weather now %s (race time %.1f s, wetness %.2f)", WeatherName(params.weatherNow), simTime,
                    params.wetness);
        loggedWeather_ = params.weatherNow;
    }
    // The lamps' switch and the road wetness (driving) for the scene's next update.
    if (screamer)
    {
        screamer->lampsOn_ = params.headlights;
        screamer->tailLevel_ = params.look.tailLevel;
        screamer->SetWetness(params.wetness, params.look.wetGrip);
        screamer->rain_ = std::max(screamer->rainMin_, params.rain); // the car glass: drops, wipers (feat/cockpit)
        screamer->SetFogBanks(params.banks, params.bankCount, params.fogDensity, params.look.bankCaution);
    }
    lights = LocalLightConstants{};
    if (scene.Lamps()) BuildLocalLights(*scene.Lamps(), scene.Camera().eye, params, lights);
    bankAtCamera = FillFogBanks(params, scene.Camera().eye, lights);
    if ((bankAtCamera > 0.02f) != loggedInBank_)
    {
        loggedInBank_ = bankAtCamera > 0.02f;
        if (loggedInBank_)
            LogInfo("Fog bank: the camera is in one (race time %.1f s, visibility %.0f m)", simTime,
                    3.0f / (params.fogDensity + bankAtCamera));
    }
    // Cockpit round 2: the interior car's instrument light (one light; Cockpit.cpp), after the banks.
    if (screamer) AppendCockpitLight(screamer->DashLight(), screamer->DashLightCar(), params.lampLight, lights);
    renderer.SetEnvironment(params, lights);

    if (!overlay) return;
    overlay->rain.clear();
    overlay->glows.clear();
    if (!screamer || !scene.Lamps()) return;
    const CameraState& cam = scene.Camera();
    sprayEmitters_.clear();
    if (overlaySpray) BuildSprayEmitters(sprayEmitters_, *scene.Lamps(), params);
    spray_.tint = ParticleLight(params);
    spray_.tint.w = 0.45f;
    spray_.Update(dt, sprayEmitters_); // no emitters: the last puffs fade out
    spray_.Build(*overlay, cam.eye, cam.target);
    rain_.Update(dt, cam.eye, params);
    rain_.Build(overlay->rain, cam.eye, cam.target, params, lights);
    BuildLampGlows(overlay->glows, *scene.Lamps(), cam.eye, params, exhaustGlow); // banks: haze and halo
}

void EnvironmentFrame::AppendTitle(wchar_t* title, size_t capacity) const
{
    const size_t len = std::wcslen(title);
    if (len + 1 >= capacity) return;
    const int minutes = int(env.hour * 60.0f);
    swprintf_s(title + len, capacity - len, L" | %02d:%02d %hs", minutes / 60, minutes % 60, WeatherName(env.weather));
}

// ---- --env-dump --------------------------------------------------------------------------

namespace
{
float AzimuthDeg(const XMFLOAT3& d)
{
    float a = std::atan2(d.x, d.z) / 0.01745329252f;
    return a < 0.0f ? a + 360.0f : a;
}

// Open horizon around a track: a height field of the track mesh (4 m cells, the highest surface
// in each), seen from 1.2 m above the racing line every ~20 m, in 72 directions (5 degrees),
// from 30 m (roadside walls and poles flash by) to 1.5 km; the painted panorama's skyline
// counts too (it hides the sun in the sky pass). A sun at 5 / 10 degrees is "visible" in a
// direction when the horizon there is lower.
struct HorizonScan
{
    static constexpr int kBins = 72;
    float openFraction[kBins] = {};  // share of the lap where a sun at 10 degrees is visible
    float aheadOpen[kBins] = {};     // ... and within 35 degrees of the driving direction
    float open5[kBins] = {};         // the same for a sun at 5 degrees
    float ahead5[kBins] = {};
    float medianElev[kBins] = {};    // degrees
    int samples = 0;
};

HorizonScan ScanHorizon(const IScene& scene, const std::vector<XMFLOAT3>& line, const std::array<uint8_t, 512>& skyline)
{
    HorizonScan out;
    if (scene.Draws().empty() || line.size() < 8) return out;
    const auto& V = scene.Vertices();
    const auto& I = scene.Indices();
    const MeshRange r = scene.Draws()[0].mesh;
    float x0 = 1e30f, x1 = -1e30f, z0 = 1e30f, z1 = -1e30f;
    for (uint32_t k = 0; k < r.indexCount; ++k)
    {
        const XMFLOAT3& p = V[I[r.indexStart + k]].pos;
        x0 = std::min(x0, p.x), x1 = std::max(x1, p.x), z0 = std::min(z0, p.z), z1 = std::max(z1, p.z);
    }
    const float cell = std::max(4.0f, std::max(x1 - x0, z1 - z0) / 1500.0f);
    const int nx = int((x1 - x0) / cell) + 2, nz = int((z1 - z0) / cell) + 2;
    std::vector<float> h(size_t(nx) * nz, -1e30f);
    for (uint32_t t = 0; t + 2 < r.indexCount; t += 3)
    {
        const XMFLOAT3& a = V[I[r.indexStart + t]].pos;
        const XMFLOAT3& b = V[I[r.indexStart + t + 1]].pos;
        const XMFLOAT3& c = V[I[r.indexStart + t + 2]].pos;
        const int cx0 = int((std::min(a.x, std::min(b.x, c.x)) - x0) / cell);
        const int cx1 = int((std::max(a.x, std::max(b.x, c.x)) - x0) / cell);
        const int cz0 = int((std::min(a.z, std::min(b.z, c.z)) - z0) / cell);
        const int cz1 = int((std::max(a.z, std::max(b.z, c.z)) - z0) / cell);
        const float det = (b.z - c.z) * (a.x - c.x) + (c.x - b.x) * (a.z - c.z);
        for (int iz = cz0; iz <= cz1; ++iz)
            for (int ix = cx0; ix <= cx1; ++ix)
            {
                float y = std::max(a.y, std::max(b.y, c.y)); // small or degenerate: the highest vertex
                if (std::fabs(det) > 1e-6f && (cx1 > cx0 || cz1 > cz0))
                {
                    const float px = x0 + (ix + 0.5f) * cell, pz = z0 + (iz + 0.5f) * cell;
                    const float l1 = ((b.z - c.z) * (px - c.x) + (c.x - b.x) * (pz - c.z)) / det;
                    const float l2 = ((c.z - a.z) * (px - c.x) + (a.x - c.x) * (pz - c.z)) / det;
                    const float l3 = 1.0f - l1 - l2;
                    if (l1 < -0.02f || l2 < -0.02f || l3 < -0.02f) continue;
                    y = l1 * a.y + l2 * b.y + l3 * c.y;
                }
                float& cellH = h[size_t(iz) * nx + ix];
                cellH = std::max(cellH, y);
            }
    }
    std::vector<std::vector<float>> elevs(HorizonScan::kBins);
    const size_t step = std::max<size_t>(1, line.size() / 150);
    for (size_t s = 0; s < line.size(); s += step)
    {
        const XMFLOAT3& p = line[s];
        const XMFLOAT3& q = line[(s + 4) % line.size()];
        const XMFLOAT3& pr = line[(s + line.size() - 4) % line.size()];
        float fx = q.x - pr.x, fz = q.z - pr.z;
        const float fl = std::sqrt(fx * fx + fz * fz);
        if (fl < 1e-3f) continue;
        fx /= fl, fz /= fl;
        const float eye = p.y + 1.2f;
        ++out.samples;
        for (int k = 0; k < HorizonScan::kBins; ++k)
        {
            const float az = (k + 0.5f) * 5.0f * 0.01745329252f;
            const float dx = std::sin(az), dz = std::cos(az);
            float best = -90.0f;
            for (float d = 30.0f; d < 1500.0f; d += cell * 1.5f)
            {
                const int ix = int((p.x + dx * d - x0) / cell), iz = int((p.z + dz * d - z0) / cell);
                if (ix < 0 || iz < 0 || ix >= nx || iz >= nz) break;
                const float hh = h[size_t(iz) * nx + ix];
                if (hh > -1e29f) best = std::max(best, std::atan2(hh - eye, d) / 0.01745329252f);
            }
            float pc = std::fmod(az / (2.0f * 3.14159265f) * 2.0f, 1.0f) * 512.0f;
            const int col = std::min(511, std::max(0, int(pc)));
            const float painted = (236.0f - float(std::min<uint8_t>(skyline[col], 236))) / 236.0f * 35.0f;
            const float horizon = std::max(best, painted);
            elevs[k].push_back(horizon);
            const bool ahead = dx * fx + dz * fz > std::cos(35.0f * 0.01745329252f);
            out.openFraction[k] += horizon < 10.0f ? 1.0f : 0.0f;
            out.aheadOpen[k] += (horizon < 10.0f && ahead) ? 1.0f : 0.0f;
            out.open5[k] += horizon < 5.0f ? 1.0f : 0.0f;
            out.ahead5[k] += (horizon < 5.0f && ahead) ? 1.0f : 0.0f;
        }
    }
    for (int k = 0; k < HorizonScan::kBins; ++k)
    {
        if (out.samples == 0) break;
        out.openFraction[k] /= float(out.samples);
        out.aheadOpen[k] /= float(out.samples);
        out.open5[k] /= float(out.samples);
        out.ahead5[k] /= float(out.samples);
        std::vector<float>& e = elevs[k];
        std::nth_element(e.begin(), e.begin() + e.size() / 2, e.end());
        out.medianElev[k] = e[e.size() / 2];
    }
    return out;
}

// Azimuth of the sun at an elevation crossing (rising: before noon, setting: after).
float SunAzimuthAt(Environment env, float hour)
{
    env.cycleMinutes = 0.0f;
    env.startHour = hour;
    env.SetClock(0.0);
    return AzimuthDeg(env.Compute(XMFLOAT3(0.5f, 0.6f, 0.8f), 0.001f).sunTrue);
}
} // namespace

int DumpEnvironment(IScene& scene, const ScreamerScene* screamer, const EnvironmentOptions& o)
{
    if (scene.Draws().empty()) scene.Update(0.0, CameraMode::Chase); // the draws exist from the first update
    const XMFLOAT3 baseFog = scene.FogColor();
    const float baseDensity = scene.FogDensity();
    std::printf("Look parameters:\n");
    o.look.Print(stdout);
    int failures = 0;
    auto check = [&](bool ok, const std::string& what) {
        std::printf("  [%s] %s\n", ok ? "PASS" : "FAIL", what.c_str());
        if (!ok) ++failures;
    };
    char what[256];

    Environment base = MakeEnvironment(o, 0.0);
    {
        UINT w = 0, hgt = 0;
        const std::vector<uint8_t>* atlas = scene.Atlas(w, hgt);
        base.SetSkyline(atlas ? atlas->data() : nullptr, w, hgt, scene.SkyRow());
    }
    const TrackSky* track = o.trackSky ? FindTrackSky(o.trackPath) : nullptr;
    std::printf("Sky: %s; latitude %.1f, heading %.1f, sunrise %.2f h (azimuth %.0f), sunset %.2f h (azimuth %.0f); "
                "run start %.2f h, day cycle %.1f min, weather %s\n",
                track ? track->why : "plain defaults", base.latitude, base.heading, base.SunriseHour(),
                SunAzimuthAt(base, base.SunriseHour()), base.SunsetHour(), SunAzimuthAt(base, base.SunsetHour()),
                base.startHour, base.cycleMinutes, WeatherName(base.weather));
    int skyCols = 0;
    for (uint8_t r : base.skyline) skyCols += r < 236 ? 1 : 0;
    std::printf("Panorama skyline: %d of 512 columns with a painted skyline above the horizon\n", skyCols);
    {
        // The panorama with the skyline found on it (red), for checking the sky mask by eye.
        UINT w = 0, hgt = 0;
        const std::vector<uint8_t>* atlas = scene.Atlas(w, hgt);
        const uint32_t row0 = scene.SkyRow();
        if (atlas && w == 256 && row0 > 0 && row0 + 512 <= hgt)
        {
            std::vector<uint8_t> img(512 * 256 * 4);
            for (uint32_t y = 0; y < 256; ++y)
                for (uint32_t x = 0; x < 512; ++x)
                {
                    const uint8_t* src = atlas->data() + ((size_t(row0) + y + (x >= 256 ? 256 : 0)) * 256 + (x & 255)) * 4;
                    uint8_t* dst = img.data() + (size_t(y) * 512 + x) * 4;
                    const bool line = base.skyline[x] < 255 && (y == base.skyline[x] || y + 1 == base.skyline[x]);
                    dst[0] = line ? 255 : src[0];
                    dst[1] = line ? 0 : src[1];
                    dst[2] = line ? 0 : src[2];
                    dst[3] = 255;
                }
            std::wstring png = WithSuffix(o.envDump, L"_sky");
            png = png.substr(0, png.find_last_of(L'.')) + L".png";
            Renderer::WritePng(png, img, 512, 256);
            // The clean panorama too (tools/sky_hd.py upscales it into <track>_skyhd.png).
            for (uint32_t y = 0; y < 256; ++y)
                for (uint32_t x = 0; x < 512; ++x)
                {
                    const uint8_t* src = atlas->data() + ((size_t(row0) + y + (x >= 256 ? 256 : 0)) * 256 + (x & 255)) * 4;
                    uint8_t* dst = img.data() + (size_t(y) * 512 + x) * 4;
                    dst[0] = src[0], dst[1] = src[1], dst[2] = src[2], dst[3] = 255;
                }
            std::wstring pano = WithSuffix(o.envDump, L"_panorama");
            Renderer::WritePng(pano.substr(0, pano.find_last_of(L'.')) + L".png", img, 512, 256);
        }
    }

    FILE* f = nullptr;
    if (_wfopen_s(&f, o.envDump.c_str(), L"w") != 0 || !f)
    {
        LogError("Cannot write %s", WideToUtf8(o.envDump).c_str());
        return 1;
    }
    std::fputs(kHeader, f);
    // 24 h for every weather (steady, no transition), every quarter hour, on this track's sky.
    const Weather kSteady[] = {Weather::Clear, Weather::Cloudy, Weather::Overcast, Weather::Rain, Weather::Fog,
                               Weather::RainFog};
    std::map<int, std::vector<EnvironmentParams>> byWeather;
    for (Weather wth : kSteady)
    {
        for (int q = 0; q <= 96; ++q)
        {
            Environment env = base;
            env.weather = wth;
            env.cycleMinutes = 0.0f;
            env.startHour = q * 0.25f;
            env.SetClock(0.0);
            env.SnapWeather();
            EnvironmentParams e = env.Compute(baseFog, baseDensity);
            e.hour = q * 0.25f; // 24:00 closes the curve (same sky as 0:00)
            Row(f, WeatherName(wth), e);
            byWeather[int(wth)].push_back(e);
        }
    }
    std::fclose(f);
    std::printf("Wrote %s (24 h x 6 weathers, every 15 min)\n", WideToUtf8(o.envDump).c_str());

    // Weather sequence in real time: clear, rain, fog, overcast, clear (wetting and drying).
    const std::wstring transPath = WithSuffix(o.envDump, L"_transition");
    if (_wfopen_s(&f, transPath.c_str(), L"w") != 0 || !f) return 1;
    std::fputs("t,", f);
    std::fputs(kHeader, f);
    {
        Environment env = base;
        env.weather = Weather::Clear;
        env.cycleMinutes = 0.0f;
        env.startHour = 12.0f;
        env.SetClock(0.0);
        env.SnapWeather();
        struct Phase
        {
            double until;
            Weather w;
        };
        const Phase phases[] = {{10, Weather::Clear}, {190, Weather::Rain}, {370, Weather::Fog},
                                {490, Weather::Overcast}, {1800, Weather::Clear}};
        float maxWetOutsideRain = 0.0f;
        for (int i = 0; i <= 1800 * 10; ++i)
        {
            const double t = i / 10.0;
            for (const Phase& p : phases)
                if (t < p.until)
                {
                    env.weather = p.w;
                    break;
                }
            if (i > 0) env.Advance(0.1f);
            const EnvironmentParams e = env.Compute(baseFog, baseDensity);
            if (i % 10 == 0)
            {
                std::fprintf(f, "%.1f,", t);
                Row(f, WeatherName(env.weather), e);
            }
            if (t < 10.0) maxWetOutsideRain = std::max(maxWetOutsideRain, e.wetness);
        }
        check(maxWetOutsideRain == 0.0f, "transition: dry before the rain");
        const EnvironmentParams end = env.Compute(baseFog, baseDensity);
        std::snprintf(what, sizeof(what),
                      "transition: back to clear, everything settles to exactly 0 (wet %.6f, rain %.6f, fog %.6f, clouds %.6f)",
                      end.wetness, end.rain, end.fog, end.overcast);
        check(end.wetness == 0.0f && end.rain == 0.0f && end.fog == 0.0f && end.overcast == 0.0f, what);
    }
    std::fclose(f);

    // Moon over a month: phase, lit fraction, rise / set hours, elevation at 21:00.
    const std::wstring moonPath = WithSuffix(o.envDump, L"_moon");
    if (_wfopen_s(&f, moonPath.c_str(), L"w") != 0 || !f) return 1;
    std::fputs("day,phase,lit,moon_elev_21h,moonrise,moonset,max_elev\n", f);
    {
        float litAtFull = 0.0f, riseAtFullFromSunset = 99.0f;
        for (int d = 0; d <= 30; ++d)
        {
            Environment env = base;
            env.moonNightPath = false; // the true geometry over the month
            env.cycleMinutes = 0.0f;
            float rise = -1.0f, set = -1.0f, maxElev = -90.0f, prev = 0.0f;
            EnvironmentParams at21;
            for (int s = 0; s <= 480; ++s)
            {
                const float hr = s * 0.05f;
                env.startHour = 24.0f * d + hr;
                env.SetClock(0.0);
                const EnvironmentParams e = env.Compute(baseFog, baseDensity);
                if (s > 0 && prev < 0.0f && e.moonElevation >= 0.0f) rise = hr;
                if (s > 0 && prev >= 0.0f && e.moonElevation < 0.0f) set = hr;
                prev = e.moonElevation;
                maxElev = std::max(maxElev, e.moonElevation);
                if (s == 420) at21 = e;
            }
            std::fprintf(f, "%d,%.4f,%.4f,%.2f,%.2f,%.2f,%.2f\n", d, at21.moonPhase, at21.moonLit, at21.moonElevation,
                         rise, set, maxElev);
            if (std::fabs(at21.moonPhase - 0.5f) < 0.02f)
            {
                litAtFull = at21.moonLit;
                if (rise >= 0.0f) riseAtFullFromSunset = std::fabs(rise - base.SunsetHour());
            }
        }
        std::snprintf(what, sizeof(what), "moon: full moon fully lit (%.3f) and rising near sunset (%.2f h apart)",
                      litAtFull, riseAtFullFromSunset);
        check(litAtFull > 0.98f && riseAtFullFromSunset < 1.5f, what);
    }
    std::fclose(f);

    // Dynamic weather: a 2 h race from dawn with a fast day cycle (one sky day per hour), and a
    // long run for the time-of-day odds.
    const std::wstring dynPath = WithSuffix(o.envDump, L"_dynamic");
    if (_wfopen_s(&f, dynPath.c_str(), L"w") != 0 || !f) return 1;
    std::fputs("t,hour,state,rain,fog,clouds,wetness\n", f);
    {
        Environment env = base;
        env.weather = Weather::Dynamic;
        env.startHour = 5.0f;
        env.cycleMinutes = 60.0f;
        env.SetClock(0.0);
        env.SnapWeather();
        float maxWetDry = 0.0f, maxStep = 0.0f, lastWet = 0.0f, maxRainStep = 0.0f, lastRain = 0.0f;
        bool rained = false;
        for (int i = 0; i <= 7200 * 10; ++i)
        {
            const double t = i / 10.0;
            env.SetClock(t);
            if (i > 0) env.Advance(0.1f);
            const EnvironmentParams e = env.Compute(baseFog, baseDensity);
            rained |= e.rain > 0.0f;
            if (!rained) maxWetDry = std::max(maxWetDry, e.wetness);
            if (i > 0) maxStep = std::max(maxStep, std::fabs(e.wetness - lastWet));
            if (i > 0) maxRainStep = std::max(maxRainStep, std::fabs(e.rain - lastRain));
            lastWet = e.wetness;
            lastRain = e.rain;
            if (i % 10 == 0)
                std::fprintf(f, "%.0f,%.3f,%s,%.4f,%.4f,%.4f,%.4f\n", t, e.hour, WeatherName(e.weatherNow), e.rain, e.fog,
                             e.overcast, e.wetness);
        }
        std::snprintf(what, sizeof(what), "dynamic: %u weather changes in 2 h; wet only after rain (%.4f before); "
                                          "smooth (largest step per 0.1 s: rain %.4f, wetness %.4f)",
                      env.WeatherChanges(), maxWetDry, maxRainStep, maxStep);
        check(env.WeatherChanges() >= 10 && maxWetDry == 0.0f && maxRainStep < 0.01f && maxStep < 0.01f, what);
        // Odds by the time of day over 400 sky days (one sky hour per real minute).
        Environment longRun = base;
        longRun.weather = Weather::Dynamic;
        longRun.startHour = 0.0f;
        longRun.cycleMinutes = 24.0f;
        longRun.SetClock(0.0);
        longRun.SnapWeather();
        double fogDawn = 0.0, fogMidday = 0.0, rainAfternoon = 0.0, rainNight = 0.0;
        for (int i = 0; i <= 400 * 24 * 60; ++i)
        {
            longRun.SetClock(i);
            if (i > 0) longRun.Advance(1.0f);
            const float hr = longRun.hour;
            const Weather now = longRun.Current();
            if (now == Weather::Fog && hr >= 4.0f && hr < 8.0f) fogDawn += 1.0;
            if (now == Weather::Fog && hr >= 11.0f && hr < 15.0f) fogMidday += 1.0;
            if (now == Weather::Rain && hr >= 14.0f && hr < 18.0f) rainAfternoon += 1.0;
            if (now == Weather::Rain && hr >= 0.0f && hr < 4.0f) rainNight += 1.0;
        }
        std::snprintf(what, sizeof(what), "dynamic odds: fog 04-08 h %.1f x as often as 11-15 h; rain 14-18 h %.2f x 00-04 h",
                      fogDawn / std::max(fogMidday, 1.0), rainAfternoon / std::max(rainNight, 1.0));
        check(fogDawn > 2.0 * fogMidday && rainAfternoon > rainNight, what);
    }
    std::fclose(f);

    // The moon of the night: the five picks at 21:00 and 23:00 (moonlight, disc, stars), and the
    // seeds that pick them.
    {
        const std::wstring pickPath = WithSuffix(o.envDump, L"_moonpicks");
        if (_wfopen_s(&f, pickPath.c_str(), L"w") != 0 || !f) return 1;
        std::fputs("pick,name,hour,moon_lit,moon_elev,moon,moonlight_luma,ambient_luma,stars,star_faint\n", f);
        float lightAt23[kMoonPicks] = {}, ambAt23[kMoonPicks] = {}, discAt23[kMoonPicks] = {}, faintAt23[kMoonPicks] = {};
        float elevAt23[kMoonPicks] = {};
        for (uint32_t pk = 0; pk < kMoonPicks; ++pk)
            for (float hr : {21.0f, 23.0f})
            {
                Environment env = base;
                env.weather = Weather::Clear;
                env.moonPhase = std::fmod(MoonPickPhase(pk) - 22.0f / 24.0f / kSynodicDays + 1.0f, 1.0f); // a run from 22:00
                env.moonNightPath = true;
                env.cycleMinutes = 0.0f;
                env.startHour = hr;
                env.SetClock(0.0);
                env.SnapWeather();
                const EnvironmentParams e = env.Compute(baseFog, baseDensity);
                std::fprintf(f, "%u,%s,%.1f,%.4f,%.2f,%.4f,%.5f,%.5f,%.3f,%.3f\n", pk, MoonPickName(pk), hr, e.moonLit,
                             e.moonElevation, e.moon, Lum(e.sunColor), Lum(e.ambient), e.stars, e.starFaint);
                if (hr == 23.0f)
                {
                    lightAt23[pk] = Lum(e.sunColor);
                    ambAt23[pk] = Lum(e.ambient);
                    discAt23[pk] = e.moon;
                    faintAt23[pk] = e.starFaint;
                    elevAt23[pk] = e.moonElevation;
                }
            }
        std::fclose(f);
        int seen[kMoonPicks] = {};
        for (uint32_t s = 1; s <= 100; ++s) ++seen[MoonPick(s)];
        std::snprintf(what, sizeof(what), "moon picks: seed 1 = %s (default, not full); seeds 1..100: none %d, 1/4 %d, 1/2 %d, "
                                          "3/4 %d, full %d",
                      MoonPickName(MoonPick(1)), seen[0], seen[1], seen[2], seen[3], seen[4]);
        check(MoonPick(1) != kMoonPicks - 1 && seen[0] > 5 && seen[1] > 5 && seen[2] > 5 && seen[3] > 5 && seen[4] > 5, what);
        std::snprintf(what, sizeof(what), "moon picks at 23:00: moonlight luma %.4f / %.4f / %.4f / %.4f / %.4f (none .. full), "
                                          "rising with the lit fraction; none: no disc, no moonlight",
                      lightAt23[0], lightAt23[1], lightAt23[2], lightAt23[3], lightAt23[4]);
        check(lightAt23[0] < 1e-4f && discAt23[0] == 0.0f && lightAt23[1] < lightAt23[2] && lightAt23[2] < lightAt23[3] &&
                  lightAt23[3] < lightAt23[4],
              what);
        std::snprintf(what, sizeof(what), "moon picks at 23:00: every lit moon in the sky (elevations %.0f / %.0f / %.0f / %.0f)",
                      elevAt23[1], elevAt23[2], elevAt23[3], elevAt23[4]);
        check(elevAt23[1] > 10.0f && elevAt23[2] > 10.0f && elevAt23[3] > 10.0f && elevAt23[4] > 10.0f, what);
        std::snprintf(what, sizeof(what), "no moon: darker night (ambient luma %.4f vs %.4f under the full moon), every faint "
                                          "star out (washed out %.2f vs %.2f)",
                      ambAt23[0], ambAt23[4], faintAt23[0], faintAt23[4]);
        check(ambAt23[0] < ambAt23[4] && faintAt23[0] < 1e-3f && faintAt23[4] > 0.3f, what);
    }

    // Fog banks: layout from the seed along the racing line, density, closed-form depth, drift.
    if (screamer)
    {
        Environment env = base;
        env.SetBankLine(screamer->MapLine());
        Environment again = base;
        again.SetBankLine(screamer->MapLine());
        Environment other = base;
        other.weatherSeed = base.weatherSeed + 1;
        other.SetBankLine(screamer->MapLine());
        env.weather = again.weather = other.weather = Weather::Fog;
        env.cycleMinutes = 0.0f;
        env.SnapWeather();
        again.SnapWeather();
        other.SnapWeather();
        const EnvironmentParams e = env.Compute(baseFog, baseDensity);
        const EnvironmentParams e2 = again.Compute(baseFog, baseDensity);
        const EnvironmentParams e3 = other.Compute(baseFog, baseDensity);
        const std::wstring bankPath = WithSuffix(o.envDump, L"_banks");
        if (_wfopen_s(&f, bankPath.c_str(), L"w") != 0 || !f) return 1;
        std::fputs("bank,x,y,z,axis_x,axis_z,along,across,height,sigma_now,visibility_centre\n", f);
        for (uint32_t b = 0; b < e.bankCount; ++b)
        {
            const FogBank& fb = e.banks[b];
            std::fprintf(f, "%u,%.2f,%.2f,%.2f,%.4f,%.4f,%.1f,%.1f,%.1f,%.4f,%.1f\n", b, fb.center.x, fb.center.y, fb.center.z,
                         fb.axisX, fb.axisZ, fb.along, fb.across, fb.height, fb.sigma, 3.0f / (e.fogDensity + fb.sigma));
        }
        std::fclose(f);
        bool same = e.bankCount == e2.bankCount, differ = e.bankCount != e3.bankCount;
        for (uint32_t b = 0; b < e.bankCount && b < e2.bankCount; ++b)
            same &= std::memcmp(&e.banks[b], &e2.banks[b], sizeof(FogBank)) == 0;
        for (uint32_t b = 0; b < e.bankCount && b < e3.bankCount; ++b)
            differ |= std::memcmp(&e.banks[b], &e3.banks[b], sizeof(FogBank)) != 0;
        std::snprintf(what, sizeof(what), "fog banks: %u (%u present now) along the line from seed %u, the same layout again, "
                                          "another with seed %u",
                      env.BankCount(), e.bankCount, base.weatherSeed, other.weatherSeed);
        check(env.BankCount() >= 4 && same && differ, what);
        // Densest point, outside, closed form against a numerical integral.
        float worstDepth = 0.0f, minVis = 1e9f;
        bool zeroOutside = true;
        for (uint32_t b = 0; b < e.bankCount; ++b)
        {
            const FogBank& fb = e.banks[b];
            minVis = std::min(minVis, 3.0f / (e.fogDensity + fb.sigma));
            zeroOutside &= FogBankDensity(fb, XMFLOAT3(fb.center.x + fb.axisZ * fb.across * 1.001f, fb.center.y,
                                                       fb.center.z - fb.axisX * fb.across * 1.001f)) == 0.0f;
            zeroOutside &= FogBankDensity(fb, XMFLOAT3(fb.center.x, fb.center.y + fb.height * 1.001f, fb.center.z)) == 0.0f;
            for (int r = 0; r < 6; ++r)
            {
                // Rays from 150 m away through the bank at a few angles and heights.
                const float ang = r * 1.05f, hgt = -1.0f + r * 1.5f;
                const XMFLOAT3 from(fb.center.x + std::cos(ang) * 150.0f, fb.center.y + hgt, fb.center.z + std::sin(ang) * 150.0f);
                XMFLOAT3 d(fb.center.x - from.x + r * 7.0f, fb.center.y + 2.0f - from.y, fb.center.z - from.z);
                const float len = std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z);
                d = XMFLOAT3(d.x / len, d.y / len, d.z / len);
                const float T = len * (0.6f + 0.15f * r);
                const float closed = FogBankDepth(fb, from, d, T);
                double numeric = 0.0;
                const int steps = 20000;
                for (int s = 0; s < steps; ++s)
                {
                    const float t = (s + 0.5f) * T / steps;
                    numeric += FogBankDensity(fb, XMFLOAT3(from.x + d.x * t, from.y + d.y * t, from.z + d.z * t)) * (T / steps);
                }
                worstDepth = std::max(worstDepth, float(std::fabs(closed - numeric) / std::max(numeric, 1e-3)));
            }
        }
        std::snprintf(what, sizeof(what), "fog banks: visibility at the densest centre now %.1f m; density exactly 0 outside; "
                                          "closed-form depth = numerical integral (worst %.4f %%)",
                      minVis, 100.0f * worstDepth);
        check(minVis < 20.0f && zeroOutside && worstDepth < 0.002f, what);
        // Drift over 10 minutes: every bank within the drift span of its place (anchor), its
        // density fading in and out.
        float worstDrift = 0.0f, minSigma = 1e9f, maxSigma = 0.0f;
        const float span = o.look.bankDrift;
        for (int i = 0; i <= 600 * 10; ++i)
        {
            if (i > 0) env.Advance(0.1f);
            const EnvironmentParams d = env.Compute(baseFog, baseDensity);
            for (uint32_t b = 0; b < d.bankCount; ++b)
            {
                const FogBank& fb = d.banks[b];
                minSigma = std::min(minSigma, fb.sigma);
                maxSigma = std::max(maxSigma, fb.sigma);
                float nearest = 1e9f; // its anchor: the one with the same extents
                for (uint32_t a = 0; a < env.BankCount(); ++a)
                {
                    const FogBank& an = env.BankAnchors()[a];
                    if (an.along != fb.along || an.across != fb.across) continue;
                    nearest = std::min(nearest, std::sqrt((fb.center.x - an.center.x) * (fb.center.x - an.center.x) +
                                                          (fb.center.z - an.center.z) * (fb.center.z - an.center.z)));
                }
                worstDrift = std::max(worstDrift, nearest);
            }
        }
        std::snprintf(what, sizeof(what), "fog banks: over 10 min the density between %.4f and %.4f / m (fading in and out), "
                                          "every bank within %.1f m of its place (drift +-%.0f m)",
                      minSigma, maxSigma, worstDrift, span);
        check(maxSigma > 0.2f && minSigma < maxSigma * 0.5f && worstDrift <= span + 0.01f, what);
        // Clear weather: none.
        Environment clear = env;
        clear.weather = Weather::Clear;
        clear.SnapWeather();
        const EnvironmentParams ec = clear.Compute(baseFog, baseDensity);
        Environment rf = env;
        rf.weather = Weather::RainFog;
        rf.SnapWeather();
        const EnvironmentParams er = rf.Compute(baseFog, baseDensity);
        std::snprintf(what, sizeof(what), "fog banks: none in clear weather (%u), present in rain-fog (%u)", ec.bankCount,
                      er.bankCount);
        check(ec.bankCount == 0 && er.bankCount > 0, what);
    }

    // Horizon scan (tracks with racing lines).
    if (screamer)
    {
        const HorizonScan hs = ScanHorizon(scene, screamer->MapLine(), base.skyline);
        const std::wstring hp = WithSuffix(o.envDump, L"_horizon");
        if (_wfopen_s(&f, hp.c_str(), L"w") != 0 || !f) return 1;
        std::fputs("azimuth,open10,ahead10,open5,ahead5,median_elev\n", f);
        for (int k = 0; k < HorizonScan::kBins; ++k)
            std::fprintf(f, "%.1f,%.4f,%.4f,%.4f,%.4f,%.2f\n", (k + 0.5f) * 5.0f, hs.openFraction[k], hs.aheadOpen[k],
                         hs.open5[k], hs.ahead5[k], hs.medianElev[k]);
        std::fclose(f);
        auto at = [&](float az) {
            const int k = int(std::fmod(az + 720.0f, 360.0f) / 5.0f) % HorizonScan::kBins;
            return std::pair<float, float>(hs.openFraction[k], hs.aheadOpen[k] + 0.5f * hs.ahead5[k]);
        };
        const float riseAz = SunAzimuthAt(base, base.SunriseHour()), setAz = SunAzimuthAt(base, base.SunsetHour());
        std::printf("Horizon (%d samples; sun at 10 degrees visible / score ahead): sunrise azimuth %.0f: %.0f %%, "
                    "%.0f; sunset azimuth %.0f: %.0f %%, %.0f\n",
                    hs.samples, riseAz, 100.0f * at(riseAz).first, 100.0f * at(riseAz).second, setAz,
                    100.0f * at(setAz).first, 100.0f * at(setAz).second);
        // Best sky heading (this latitude) for a sunrise / sunset over an open horizon ahead.
        Environment h0 = base;
        h0.heading = 0.0f;
        const float rise0 = SunAzimuthAt(h0, h0.SunriseHour()), set0 = SunAzimuthAt(h0, h0.SunsetHour());
        float bestRise = 0.0f, bestSet = 0.0f, scoreRise = -1.0f, scoreSet = -1.0f;
        for (int hd = -180; hd < 180; hd += 5)
        {
            const float sr = at(rise0 + hd).second + 0.25f * at(rise0 + hd).first;
            const float ss = at(set0 + hd).second + 0.25f * at(set0 + hd).first;
            if (sr > scoreRise + 1e-4f || (std::fabs(sr - scoreRise) < 1e-4f && std::abs(hd) < std::abs(int(bestRise))))
                scoreRise = sr, bestRise = float(hd);
            if (ss > scoreSet + 1e-4f || (std::fabs(ss - scoreSet) < 1e-4f && std::abs(hd) < std::abs(int(bestSet))))
                scoreSet = ss, bestSet = float(hd);
        }
        std::printf("Best sky heading at latitude %.1f: sunrise %.0f (visible %.0f %%, score %.0f), sunset %.0f (visible "
                    "%.0f %%, score %.0f); heading 0: sunrise score %.0f, sunset score %.0f\n",
                    base.latitude, bestRise, 100.0f * at(rise0 + bestRise).first, 100.0f * at(rise0 + bestRise).second,
                    bestSet, 100.0f * at(set0 + bestSet).first, 100.0f * at(set0 + bestSet).second,
                    100.0f * at(rise0).second, 100.0f * at(set0).second);
    }

    // Curves.
    std::printf("Curve checks:\n");
    for (const auto& wv : byWeather)
    {
        const char* wn = WeatherName(static_cast<Weather>(wv.first));
        const std::vector<EnvironmentParams>& v = wv.second;
        float maxJump = 0.0f, maxFogJump = 0.0f, maxWet = 0.0f;
        for (size_t k = 1; k < v.size(); ++k)
        {
            maxJump = std::max(maxJump, std::fabs(v[k].lightBlend - v[k - 1].lightBlend));
            maxFogJump = std::max(maxFogJump, std::fabs(Lum(v[k].fogColor) - Lum(v[k - 1].fogColor)));
            maxWet = std::max(maxWet, v[k].wetness);
        }
        std::snprintf(what, sizeof(what), "%s: light blend continuous (max step %.3f per 15 min)", wn, maxJump);
        check(maxJump < 0.3f, what);
        std::snprintf(what, sizeof(what), "%s: fog colour continuous (max luma step %.3f per 15 min)", wn, maxFogJump);
        check(maxFogJump < 0.2f, what);
        const EnvironmentParams& noon = v[48];
        const EnvironmentParams& night = v[92]; // 23:00
        std::snprintf(what, sizeof(what), "%s: headlights at 23:00 (%.2f), light %.2f", wn, night.headlights,
                      night.lampLight);
        check(night.headlights > 0.99f && night.lampLight > 0.99f, what);
        const bool wantHeads =
            wv.first == int(Weather::Rain) || wv.first == int(Weather::Fog) || wv.first == int(Weather::RainFog);
        std::snprintf(what, sizeof(what), "%s: headlights at noon %s (%.2f)", wn, wantHeads ? "on" : "off",
                      noon.headlights);
        check(wantHeads ? noon.headlights > 0.99f : noon.headlights < 0.01f || noon.trackNight > 0.5f, what);
        const bool wet = wv.first == int(Weather::Rain) || wv.first == int(Weather::RainFog);
        std::snprintf(what, sizeof(what), "%s: road %s (wetness %.2f)", wn, wet ? "wet" : "dry", maxWet);
        check(wet ? maxWet > 0.79f : maxWet == 0.0f, what);
        if (wv.first == int(Weather::RainFog))
        {
            std::snprintf(what, sizeof(what), "rain-fog: rain %.2f and fog %.2f together, noon visibility %.0f m (fog %.0f m)",
                          noon.rain, noon.fog, 3.0f / noon.fogDensity, 3.0f / byWeather[int(Weather::Fog)][48].fogDensity);
            check(noon.rain > 0.5f && noon.fog > 0.5f && 3.0f / noon.fogDensity > 100.0f && 3.0f / noon.fogDensity < 300.0f,
                  what);
        }
        if (wv.first == int(Weather::Fog))
        {
            std::snprintf(what, sizeof(what), "fog: noon density %.4f (clear %.4f), sky hidden %.2f", noon.fogDensity,
                          byWeather[0][48].fogDensity, noon.skyFog);
            check(noon.fogDensity > 10.0f * byWeather[0][48].fogDensity && noon.skyFog > 0.9f, what);
        }
        if (wv.first == int(Weather::Overcast))
        {
            const float want = 1.0f - noon.trackNight * o.look.paintedNight;
            std::snprintf(what, sizeof(what), "overcast: noon lit model (blend %.2f), darker light (ambient luma %.2f)",
                          noon.lightBlend, Lum(noon.ambient));
            check(std::fabs(noon.lightBlend - want) < 0.01f && Lum(noon.ambient) < 0.75f, what);
        }
        // Stars: out by day, in at night in clear weather, hidden by clouds.
        const float wantStars = wv.first == int(Weather::Clear) ? 0.99f : (wv.first == int(Weather::Cloudy) ? 0.5f : 0.0f);
        std::snprintf(what, sizeof(what), "%s: stars at 23:00 %.2f (want >= %.2f, overcast / rain 0), none at noon (%.2f)",
                      wn, night.stars, wantStars, noon.stars);
        const bool covered =
            wv.first == int(Weather::Overcast) || wv.first == int(Weather::Rain) || wv.first == int(Weather::RainFog);
        check(noon.stars == 0.0f && (covered ? night.stars == 0.0f : night.stars >= wantStars), what);
    }
    // Sun and sky geometry.
    {
        Environment env = base;
        env.cycleMinutes = 0.0f;
        env.startHour = env.SunriseHour();
        env.SetClock(0.0);
        const float riseElev = env.Compute(baseFog, baseDensity).sunElevation;
        env.startHour = env.SunsetHour();
        env.SetClock(0.0);
        const float setElev = env.Compute(baseFog, baseDensity).sunElevation;
        std::snprintf(what, sizeof(what), "sun at -0.83 degrees at sunrise (%.3f) and sunset (%.3f)", riseElev, setElev);
        check(std::fabs(riseElev + 0.833f) < 0.05f && std::fabs(setElev + 0.833f) < 0.05f, what);
        env.startHour = 0.0f;
        env.SetClock(0.0);
        const EnvironmentParams a = env.Compute(baseFog, baseDensity);
        env.startHour = 1.0f;
        env.SetClock(0.0);
        const EnvironmentParams b = env.Compute(baseFog, baseDensity);
        const float turn = std::acos(std::clamp(a.celestial[0].x * b.celestial[0].x + a.celestial[0].y * b.celestial[0].y +
                                                    a.celestial[0].z * b.celestial[0].z,
                                                -1.0f, 1.0f)) /
                           0.01745329252f;
        std::snprintf(what, sizeof(what), "stars turn %.3f degrees per hour (sidereal 15.041)", turn);
        check(std::fabs(turn - 15.041f) < 0.01f, what);
    }
    Environment identityEnv = base;
    failures += CheckEnvironmentIdentity(identityEnv, baseFog, baseDensity, stdout);
    std::printf("Environment checks: %s (%d failed)\n", failures == 0 ? "all passed" : "FAILURES", failures);
    return failures;
}

// ---- --sim-only --------------------------------------------------------------------------

int SimOnlyLighting(IScene& scene, ScreamerScene* screamer, const EnvironmentOptions& o, double startTime,
                    double seconds, CameraMode camera,
                    const std::function<void(int frame, double t, float wetness)>& afterUpdate)
{
    Environment env = MakeEnvironment(o, startTime);
    if (screamer && static_cast<IScene*>(screamer) == &scene) env.SetBankLine(screamer->MapLine());
    std::printf("Simulation only: %.1f s from %.2f s, time of day %.2f h (cycle %.1f min), weather %s, wind %s; "
                "moon %.0f %% lit; %u fog banks on the line\n",
                seconds, startTime, env.hour, env.cycleMinutes, WeatherName(env.weather), WindName(env.wind),
                100.0f * env.Compute(scene).moonLit, env.BankCount());
    // Fog banks: car-frames in a bank (density > 0.02 / m at the car), speeds in and out.
    double bankSpeedIn = 0.0, bankSpeedOut = 0.0, bankVisMin = 1e9;
    uint64_t bankFramesIn = 0, bankFramesOut = 0, bankCamFrames = 0;
    uint64_t bankOutsideNonZero = 0; // checks: the density is exactly 0 away from every bank
    const int frames = static_cast<int>(seconds * 60.0);
    const size_t maxCars = static_cast<size_t>(std::clamp(o.look.lightCars, 1.0f, 16.0f));

    struct Counter
    {
        const char* name;
        uint64_t fail = 0, total = 0;
        double worst = 0.0;
    };
    Counter cCount{"light count <= 16, at most 2 head + 1 rear light per car"};
    Counter cChosen{"lights only from the nearest cars, nearest cars all considered"};
    Counter cHeadPos{"headlights in front of their car (0.5..4 m), within its width, facing forward"};
    Counter cRearPos{"brake / exhaust lamps behind their car (-4..-0.5 m), facing backward"};
    Counter cPairs{"left / right headlights symmetric about the car axis (< 0.3 m)"};
    Counter cNearest{"nearest car shows both headlights when they are on, its brake light when braking"};
    Counter* all[] = {&cCount, &cChosen, &cHeadPos, &cRearPos, &cPairs, &cNearest};

    uint64_t framesWithLights = 0, lightSum = 0, brakeFrames = 0, setChanges = 0;
    uint32_t maxCount = 0;
    std::vector<uint32_t> lastChosen;
    bool printedLamps = false;

    // Wet driving statistics (all cars, every frame).
    struct Drive
    {
        int lap = -1;
        double lapStart = 0.0, brakeS = 0.0;
        float brakeV = 0.0f, lastV = 0.0f;
        bool braking = false;
    };
    std::vector<Drive> drive;
    double lapSum = 0.0, slipSum = 0.0, gapSum = 0.0, brakeDist = 0.0, brakeDecel = 0.0, wetSum = 0.0;
    uint64_t laps = 0, slipN = 0, gapN = 0, brakeN = 0;
    float slipMax = 0.0f, gapMin = 1e9f, latMax = 0.0f, swingMax = 0.0f, decelMax = 0.0f, accelMax = 0.0f;
    float lastMu = -1.0f, muStepMax = 0.0f;
    float changeAt = o.weatherChangeAt;

    for (int i = 0; i <= frames; ++i)
    {
        const double t = startTime + i / 60.0;
        env.SetClock(t);
        if (changeAt >= 0.0f && t >= changeAt)
        {
            env.weather = o.weatherChangeTo;
            changeAt = -1.0f;
        }
        if (i > 0) env.Advance(1.0f / 60.0f);
        const EnvironmentParams e = env.Compute(scene);
        if (screamer)
        {
            screamer->lampsOn_ = e.headlights;
            screamer->tailLevel_ = e.look.tailLevel;
            screamer->SetWetness(e.wetness, e.look.wetGrip);
            screamer->rain_ = std::max(screamer->rainMin_, e.rain); // the car glass (feat/cockpit)
            screamer->SetFogBanks(e.banks, e.bankCount, e.fogDensity, e.look.bankCaution);
        }
        scene.Update(t, camera);
        if (afterUpdate) afterUpdate(i, t, e.wetness);
        if (screamer)
        {
            const size_t n = screamer->CarPositions().size();
            drive.resize(n);
            const float mu = screamer->GripScale();
            if (lastMu >= 0.0f) muStepMax = std::max(muStepMax, std::fabs(mu - lastMu));
            lastMu = mu;
            wetSum += e.wetness;
            std::vector<XMFLOAT3> p(n), f(n), u(n);
            for (size_t k = 0; k < n; ++k) screamer->LampCarPose(k, p[k], f[k], u[k]);
            if (e.bankCount > 0)
            {
                for (size_t k = 0; k < n; ++k)
                {
                    const float dens = FogBankDensity(e.banks, e.bankCount, p[k]);
                    const float v = screamer->CarDrive(k).v;
                    if (dens > 0.02f)
                    {
                        bankSpeedIn += v;
                        ++bankFramesIn;
                        bankVisMin = std::min(bankVisMin, double(3.0f / (e.fogDensity + dens)));
                    }
                    else if (dens == 0.0f)
                    {
                        bankSpeedOut += v;
                        ++bankFramesOut;
                    }
                }
                if (FogBankDensity(e.banks, e.bankCount, scene.Camera().eye) > 0.02f) ++bankCamFrames;
                // Far from every bank (beyond its extents) the density must be exactly 0.
                for (uint32_t b = 0; b < e.bankCount; ++b)
                {
                    const FogBank& fb = e.banks[b];
                    const XMFLOAT3 outside(fb.center.x + fb.axisX * fb.along * 1.01f, fb.center.y,
                                           fb.center.z + fb.axisZ * fb.along * 1.01f);
                    if (FogBankDensity(fb, outside) != 0.0f) ++bankOutsideNonZero;
                }
            }
            for (size_t k = 0; k < n; ++k)
            {
                const ScreamerScene::DriveState d = screamer->CarDrive(k);
                Drive& dr = drive[k];
                const int lap = int(std::floor(d.s / std::max(d.lapLength, 1.0f)));
                if (dr.lap < 0) dr.lap = lap;
                else if (lap > dr.lap)
                {
                    if (dr.lapStart > 0.0) // complete flying laps only
                    {
                        lapSum += t - dr.lapStart;
                        ++laps;
                    }
                    dr.lapStart = t;
                    dr.lap = lap;
                }
                if (d.v > 10.0f)
                {
                    slipSum += std::fabs(d.slip);
                    ++slipN;
                    slipMax = std::max(slipMax, std::fabs(d.slip));
                }
                latMax = std::max(latMax, std::fabs(d.lateral));
                swingMax = std::max(swingMax, std::fabs(d.lateral) + 2.6f * std::fabs(std::sin(d.slip)));
                if (i > 0)
                {
                    const float acc = (d.v - dr.lastV) * 60.0f;
                    decelMax = std::max(decelMax, -acc);
                    accelMax = std::max(accelMax, acc);
                }
                dr.lastV = d.v;
                if (d.braking && !dr.braking)
                {
                    dr.brakeS = d.s;
                    dr.brakeV = d.v;
                }
                if (!d.braking && dr.braking)
                {
                    const float dist = float(d.s - dr.brakeS);
                    if (dist > 1.0f && dr.brakeV - d.v > 3.0f)
                    {
                        brakeDist += dist;
                        brakeDecel += (dr.brakeV * dr.brakeV - d.v * d.v) / (2.0f * dist);
                        ++brakeN;
                    }
                }
                dr.braking = d.braking;
                // Gap to the nearest car ahead (within 60 m, in front of this car).
                float gap = 1e9f;
                for (size_t j = 0; j < n; ++j)
                {
                    if (j == k) continue;
                    const float dx = p[j].x - p[k].x, dy = p[j].y - p[k].y, dz = p[j].z - p[k].z;
                    const float along = dx * f[k].x + dy * f[k].y + dz * f[k].z;
                    if (along <= 0.0f) continue;
                    gap = std::min(gap, std::sqrt(dx * dx + dy * dy + dz * dz));
                }
                if (gap < 60.0f && t > 10.0)
                {
                    gapSum += gap;
                    ++gapN;
                    gapMin = std::min(gapMin, gap);
                }
            }
        }
        const std::vector<CarLamp>* lamps = scene.Lamps();
        if (!lamps || !screamer) continue;
        const XMFLOAT3 eye = scene.Camera().eye;
        LocalLightConstants lc;
        const std::vector<uint32_t> chosen = BuildLocalLights(*lamps, eye, e, lc);
        FillFogBanks(e, eye, lc); // the banks and beam media the shaders get (exercised headless)
        if (lc.count > 0) ++framesWithLights;
        lightSum += lc.count;
        maxCount = std::max(maxCount, lc.count);
        if (chosen != lastChosen && !lastChosen.empty()) ++setChanges;
        lastChosen = chosen;

        // Car poses from the simulation (independent of the draw matrices the lamps use).
        const size_t carCount = screamer->CarPositions().size();
        std::vector<XMFLOAT3> pos(carCount), fwd(carCount), upv(carCount);
        for (size_t k = 0; k < carCount; ++k) screamer->LampCarPose(k, pos[k], fwd[k], upv[k]);

        // 1. Count and per-car composition (params.z: 0 head, 1 brake, 2 exhaust, 3 fixture).
        {
            bool ok = lc.count <= kMaxLocalLights;
            std::map<uint32_t, int> heads, rears, fixtures;
            for (uint32_t k = 0; k < lc.count; ++k)
                (lc.params[k].z < 0.5f ? heads : lc.params[k].z > 2.5f ? fixtures : rears)[lc.car[k]]++;
            for (const auto& h : heads) ok &= h.second <= 2;
            for (const auto& r : rears) ok &= r.second <= 1;
            for (const auto& f : fixtures) ok &= f.second <= 2 && f.first >= carCount;
            ++cCount.total;
            if (!ok) ++cCount.fail;
        }
        // 2. Selection: the K cars (or fixture groups) whose lamps are nearest the camera; every
        //    light from one of them.
        {
            std::map<uint32_t, float> nearest;
            for (const CarLamp& l : *lamps)
            {
                if (l.car == kPoolLampCar) continue; // fixture pools: not in the light list
                const float dx = l.pos.x - eye.x, dy = l.pos.y - eye.y, dz = l.pos.z - eye.z;
                const float d = std::sqrt(dx * dx + dy * dy + dz * dz);
                auto it = nearest.find(l.car);
                if (it == nearest.end()) nearest[l.car] = d;
                else it->second = std::min(it->second, d);
            }
            std::vector<std::pair<float, uint32_t>> byDist;
            for (const auto& n : nearest) byDist.push_back({n.second, n.first});
            std::sort(byDist.begin(), byDist.end());
            // The list must take exactly the K cars whose nearest lamp is nearest the camera
            // (recomputed here independently), nearest first, and lights only from them; none
            // while the lamps cast no light (clear day).
            if (e.lampLight <= 0.0f) byDist.clear();
            bool ok = chosen.size() == std::min(maxCars, byDist.size());
            for (size_t r = 0; r < chosen.size() && ok; ++r) ok = byDist[r].second == chosen[r];
            for (uint32_t k = 0; k < lc.count && ok; ++k)
                ok = std::find(chosen.begin(), chosen.end(), lc.car[k]) != chosen.end();
            ++cChosen.total;
            if (!ok && ++cChosen.fail <= 3)
            {
                std::printf("  FAIL detail t %.2f: chosen", t);
                for (uint32_t c : chosen) std::printf(" %u", c);
                std::printf(", by distance");
                for (const auto& b : byDist) std::printf(" %u (%.1f m)", b.second, b.first);
                std::printf("\n");
            }
        }
        // 3. Lamp positions in world space against the car poses.
        std::map<uint32_t, std::vector<float>> headLateral;
        for (const CarLamp& l : *lamps)
        {
            if (l.kind == LampKind::Fixture || l.car >= carCount) continue; // scene fixtures: no car pose
            const XMVECTOR p = XMLoadFloat3(&pos[l.car]);
            const XMVECTOR f = XMVector3Normalize(XMLoadFloat3(&fwd[l.car]));
            const XMVECTOR u = XMVector3Normalize(XMLoadFloat3(&upv[l.car]));
            const XMVECTOR right = XMVector3Normalize(XMVector3Cross(u, f));
            const XMVECTOR rel = XMLoadFloat3(&l.pos) - p;
            const float along = XMVectorGetX(XMVector3Dot(rel, f));
            const float side = XMVectorGetX(XMVector3Dot(rel, right));
            const float up = XMVectorGetX(XMVector3Dot(rel, u));
            const float facing = XMVectorGetX(XMVector3Dot(XMLoadFloat3(&l.dir), f));
            if (!printedLamps)
                std::printf("  car %u %-7s along %+5.2f m, side %+5.2f m, height %+5.2f m, facing %+5.2f\n", l.car,
                            l.kind == LampKind::Head ? "head" : (l.kind == LampKind::Brake ? "brake" : "exhaust"),
                            along, side, up, facing);
            const bool sane = std::fabs(side) < 1.3f && up > -0.6f && up < 2.0f;
            if (l.kind == LampKind::Head)
            {
                const bool ok = sane && along > 0.5f && along < 4.0f && facing > 0.7f;
                ++cHeadPos.total;
                if (!ok && ++cHeadPos.fail <= 3)
                    std::printf("  FAIL detail t %.2f: car %u head along %.2f side %.2f height %.2f facing %.2f\n", t,
                                l.car, along, side, up, facing);
                headLateral[l.car].push_back(side);
            }
            else
            {
                const bool ok = sane && along < -0.5f && along > -4.0f && facing < -0.7f;
                ++cRearPos.total;
                if (!ok && ++cRearPos.fail <= 3)
                    std::printf("  FAIL detail t %.2f: car %u rear along %.2f side %.2f height %.2f facing %.2f\n", t,
                                l.car, along, side, up, facing);
            }
        }
        printedLamps = true;
        for (const auto& h : headLateral)
        {
            if (h.second.size() != 2) continue;
            ++cPairs.total;
            if ((std::fabs(h.second[0] + h.second[1]) > 0.3f || h.second[0] * h.second[1] >= 0.0f) && ++cPairs.fail <= 3)
                std::printf("  FAIL detail t %.2f: car %u headlights at side %.2f and %.2f\n", t, h.first, h.second[0],
                            h.second[1]);
        }
        // 4. The nearest car's lights follow its lamp states (fixture groups skipped).
        const auto nearestCar =
            std::find_if(chosen.begin(), chosen.end(), [&](uint32_t c) { return c < carCount; });
        if (nearestCar != chosen.end() && e.lampLight > 0.0f)
        {
            const uint32_t car = *nearestCar;
            int heads = 0, rears = 0, modelHeads = 0;
            bool braking = false;
            for (const CarLamp& l : *lamps)
                if (l.car == car)
                {
                    if (l.kind == LampKind::Head) ++modelHeads;
                    if (l.kind == LampKind::Brake && l.on >= 1.0f) braking = true;
                }
            for (uint32_t k = 0; k < lc.count; ++k)
                if (lc.car[k] == car) (lc.params[k].z < 0.5f ? heads : rears)++;
            bool ok = true;
            if (e.headlights * e.lampLight * e.look.headIntensity > 0.01f) ok &= heads == modelHeads;
            if (braking && e.look.brakeIntensity * e.lampLight > 0.01f) ok &= rears == 1;
            if (braking) ++brakeFrames;
            ++cNearest.total;
            if (!ok) ++cNearest.fail;
        }

        if (i % (60 * 5) == 0)
        {
            int braking = 0;
            for (const CarLamp& l : *lamps) braking += (l.kind == LampKind::Brake && l.on >= 1.0f) ? 1 : 0;
            std::printf("t %6.1f s  %05.2f h  %-8s rain %.2f fog %.2f clouds %.2f wet %.2f  lamps on %.2f light %.2f  "
                        "lights %2u from cars", t, e.hour, WeatherName(e.weatherNow), e.rain, e.fog, e.overcast, e.wetness,
                        e.headlights, e.lampLight, lc.count);
            for (uint32_t c : chosen) std::printf(" %u", c);
            std::printf("  (brake lamps lit %d)\n", braking / 2);
        }
    }

    if (screamer)
    {
        const double frames1 = double(frames + 1);
        std::printf("Driving: wetness mean %.3f (grip x%.3f at the end); %llu flying laps, mean %.2f s; slip mean %.2f deg, "
                    "max %.2f deg; %llu braking events, mean %.1f m at %.2f m/s2; gap ahead mean %.1f m, min %.2f m; "
                    "lateral max %.2f m, nose swing max %.2f m; decel max %.1f, accel max %.1f m/s2; grip change max %.5f "
                    "per frame\n",
                    wetSum / frames1, lastMu, static_cast<unsigned long long>(laps), laps ? lapSum / double(laps) : 0.0,
                    slipN ? slipSum / double(slipN) / 0.01745329252 : 0.0, slipMax / 0.01745329252f,
                    static_cast<unsigned long long>(brakeN), brakeN ? brakeDist / double(brakeN) : 0.0,
                    brakeN ? brakeDecel / double(brakeN) : 0.0, gapN ? gapSum / double(gapN) : 0.0, gapMin, latMax, swingMax,
                    decelMax, accelMax, muStepMax);
        std::printf("DRIVE,%.4f,%llu,%.3f,%.3f,%.3f,%llu,%.2f,%.3f,%.2f,%.3f,%.3f,%.3f,%.2f,%.2f,%.6f\n",
                    wetSum / frames1, static_cast<unsigned long long>(laps), laps ? lapSum / double(laps) : 0.0,
                    slipN ? slipSum / double(slipN) / 0.01745329252 : 0.0, slipMax / 0.01745329252f,
                    static_cast<unsigned long long>(brakeN), brakeN ? brakeDist / double(brakeN) : 0.0,
                    brakeN ? brakeDecel / double(brakeN) : 0.0, gapN ? gapSum / double(gapN) : 0.0, gapMin, latMax,
                    swingMax, decelMax, accelMax, muStepMax);
    }
    int failed = 0;
    if (screamer && env.BankCount() > 0 && (bankFramesIn + bankFramesOut) > 0)
    {
        const double in = bankFramesIn ? bankSpeedIn / double(bankFramesIn) * 3.6 : 0.0;
        const double out = bankFramesOut ? bankSpeedOut / double(bankFramesOut) * 3.6 : 0.0;
        std::printf("Fog banks: %.1f %% of car-frames in a bank (density > 0.02 / m), mean speed there %.0f km/h, "
                    "outside the banks %.0f km/h; lowest visibility at a car %.1f m; camera in a bank %llu frames; AI "
                    "speed limited by the visibility in %llu car-steps\n",
                    100.0 * double(bankFramesIn) / double(bankFramesIn + bankFramesOut), in, out,
                    bankVisMin < 1e8 ? bankVisMin : 0.0, static_cast<unsigned long long>(bankCamFrames),
                    static_cast<unsigned long long>(screamer->BankLimitedSteps()));
        const bool okZero = bankOutsideNonZero == 0;
        std::printf("  [%s] fog-bank density exactly 0 outside every bank (%llu non-zero samples)\n", okZero ? "PASS" : "FAIL",
                    static_cast<unsigned long long>(bankOutsideNonZero));
        if (!okZero) ++failed;
        if (bankFramesIn > 600 && o.look.bankCaution > 0.0f)
        {
            const bool slower = in < out;
            std::printf("  [%s] AI cars slower in the banks than outside (%.0f vs %.0f km/h)\n", slower ? "PASS" : "FAIL",
                        in, out);
            if (!slower) ++failed;
        }
    }
    std::printf("Light list over %d frames: lights in %llu frames, mean %.2f, max %u; nearest car braking in %llu "
                "frames; set changes %llu\n",
                frames + 1, static_cast<unsigned long long>(framesWithLights),
                double(lightSum) / double(std::max(frames + 1, 1)), maxCount,
                static_cast<unsigned long long>(brakeFrames), static_cast<unsigned long long>(setChanges));
    for (const Counter* c : all)
    {
        std::printf("  [%s] %s (%llu of %llu failed)\n", c->fail == 0 ? "PASS" : "FAIL", c->name,
                    static_cast<unsigned long long>(c->fail), static_cast<unsigned long long>(c->total));
        if (c->fail) ++failed;
    }
    std::printf("Lighting checks: %s\n", failed == 0 ? "all passed" : "FAILURES");
    return failed == 0 ? 0 : 1;
}
