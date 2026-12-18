#pragma once

#include "Environment.h"
#include "WeatherFx.h"

#include <functional>

// Command line of the lighting / weather, its per-frame driver for the interactive loop, and
// its CPU-only checks (no window, no GPU):
//   --env-dump FILE.csv   Environment over 24 h for every weather (+ FILE_transition.csv),
//                         noon identity and wet / dry checks
//   --sim-only S          (same name and frames as feat/physics) the simulation alone, with the
//                         environment, the car lamps and the light list checked every frame

class IScene;
class ScreamerScene;
class Renderer;

// Sky runs: start time and day-cycle speed chosen so that a run of runMinutes covers a part of
// the day of the sky (its sunrise / sunset): sunrise (from 15 min before, 90 min of sky), sunset
// (from 45 min before, 75 min), dawn-to-dusk (the whole day), dusk-to-night (3 h from 45 min
// before sunset), night (from 22:30, 1 h). For tracks and for a coast-to-coast route alike.
enum class RunProfile : uint32_t
{
    None = 0,
    Sunrise,
    Sunset,
    DawnToDusk,
    DuskToNight,
    Night,
    Track, // start at the course's usual time even with an explicit period
    Count
};
const char* RunProfileName(RunProfile p);
bool ParseRunProfile(const std::string& s, RunProfile& p);

// Per-track sky defaults (latitude / heading picked with the horizon scan so the sun rises or
// sets over an open horizon ahead of the cars).
struct TrackSky
{
    const char* name; // .scrm file stem, upper case
    float latitude, heading;
    RunProfile profile;
    float runMinutes;
    Weather weather;
    float moonPhase; // kMoonPicked: the moon picked from the seed, like every track
    const char* why;
};
constexpr float kMoonPicked = -1.0f;
// MAP5: on screen the scan's -135 set the sun behind the city across the bay; at -72 it sets on
// the open sea horizon seen from the bay (trackside camera at ~110 s, looking back along the
// shore), and the sunset sky is ahead on the start straight (GPU turn of feat/lighting-tuning).
constexpr float kMap5Latitude = 45.0f, kMap5Heading = -72.0f;
constexpr float kMap6Latitude = 45.0f, kMap6Heading = -145.0f; // horizon scan: sunrise over the open desert
const TrackSky* FindTrackSky(const std::wstring& trackPath);

struct EnvironmentOptions
{
    float timeOfDay = kDefaultStartHour;   // hours at the start (12 = the original sun)
    float dayCycle = kDefaultCycleMinutes; // real minutes per 24 h with the race clock; 0 = frozen
    Weather weather = Weather::Clear;
    uint32_t weatherSeed = 1;
    WindMode wind = WindMode::Auto;
    float windStrength = -1.0f;            // --wind S: forced strength 0..1 (-1 = from the mode)
    float latitude = kDefaultLatitude;
    float heading = 0.0f;
    float moonPhase = kDefaultMoonPhase;   // --moon-phase P (else the moon is picked: MoonPick)
    uint32_t moonSeed = 1;                 // --moon-seed N (else the weather seed)
    bool moonSeedGiven = false;
    RunProfile profile = RunProfile::None;
    float runMinutes = 4.0f;
    float weatherChangeAt = -1.0f;         // --weather-change T:W: race time (s) of a forced change
    Weather weatherChangeTo = Weather::Rain;
    bool trackSky = true;                  // --track-sky off: no per-track defaults
    std::wstring trackPath;                // noted from --track (per-track defaults)
    float wetness = 0.0f;                  // --wetness W (main.cpp): the road at least this wet
    // Values given on the command line (the others may come from the track's sky defaults).
    bool timeGiven = false, cycleGiven = false, weatherGiven = false, latitudeGiven = false;
    bool headingGiven = false, moonGiven = false, profileGiven = false, runGiven = false;
    LookParams look;
    std::wstring envDump; // --env-dump FILE.csv
    bool lookList = false;
};

// Parses argv[i] when it is a lighting / weather option (may consume argv[i + 1]): returns true
// then, with error set on a bad value. Returns false for any other argument.
bool ParseEnvironmentOption(int argc, wchar_t** argv, int& i, EnvironmentOptions& o, std::string& error);
const char* EnvironmentUsage();

// The environment of a run: options over the track's sky defaults (FindTrackSky, unless
// --track-sky off), clock origin at the start time, weather without a transition.
Environment MakeEnvironment(const EnvironmentOptions& o, double startTime);

// Lighting / weather of the interactive loop (main.cpp): one Update per frame after the scene
// update and before Render. Advances the clock and the weather, switches the car lamps (the
// scene uses the switch from its next update: lamps change over seconds), hands the frame
// constants and the light list to the renderer, and adds the overlay effects (rain streaks,
// lamp glows, spray). Logs the time of day every half hour.
class EnvironmentFrame
{
public:
    void Init(const EnvironmentOptions& o, double startTime, IScene& scene, ScreamerScene* screamer);
    // Panorama skyline again (a scene whose sky changes, e.g. the course's blended legs: the
    // panorama itself, 256 x 512 RGBA8).
    void RefreshSkyline(const IScene& scene);
    void RefreshSkyline(const std::vector<uint8_t>& panorama);
    // overlay: the frame's overlay (rain, glows, spray are added to it), or nullptr.
    void Update(double simTime, float dt, IScene& scene, ScreamerScene* screamer, Renderer& renderer,
                OverlayFrame* overlay);
    // Light on smoke particles (SmokeParticles::tint): grey at night, 1 by day.
    DirectX::XMFLOAT4 ParticleTint() const { return ParticleLight(params); }
    // Appends " | 18:30 rain" to a window title.
    void AppendTitle(wchar_t* title, size_t capacity) const;

    Environment env;
    EnvironmentParams params;
    LocalLightConstants lights;
    float bankAtCamera = 0.0f; // fog bank density at the camera this frame (1/m)
    // feat/effects draws the water spray and the jet flame: main.cpp turns this branch's overlay
    // spray and exhaust glow off while the effects run.
    bool overlaySpray = true;
    bool exhaustGlow = true;

private:
    SmokeParticles spray_; // wet road: spray behind the cars
    RainStreaks rain_;
    std::vector<SmokeEmitter> sprayEmitters_;
    int loggedHalfHour_ = -1;
    bool loggedInBank_ = false;
    Weather loggedWeather_ = Weather::Count;
    float changeAt_ = -1.0f;
    Weather changeTo_ = Weather::Rain;
};

// --env-dump: writes the CSVs (24 h x weathers, weather transitions, moon month, dynamic weather
// timeline, horizon scan with a scene that has racing lines), prints the checks. Returns the
// number of failed checks.
int DumpEnvironment(IScene& scene, const ScreamerScene* screamer, const EnvironmentOptions& o);

// --sim-only: steps the scene at 1/60 s like --frames, with the environment and the light list
// of every frame checked (count, nearest cars, lamp positions against the car poses). Returns
// the process exit code (0 = all checks passed). afterUpdate runs after every scene update
// (frame number, race time, the road's wetness of that frame): e.g. the effects' CPU side.
int SimOnlyLighting(IScene& scene, ScreamerScene* screamer, const EnvironmentOptions& o, double startTime,
                    double seconds, CameraMode camera,
                    const std::function<void(int frame, double t, float wetness)>& afterUpdate = {});
