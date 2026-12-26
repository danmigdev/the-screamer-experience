#pragma once

#include "Common.h"
#include "FogBanks.h"
#include "Scene.h"

#include <array>
#include <cstddef>
#include <vector>

// Time of day and weather: sun / moon / stars on a sky with a latitude and a heading, lighting
// model blend, analytic sky over the painted panorama, fog, wetness, wind, dynamic weather, and
// the local lights of the car lamps. Day (12:00, clear) is the original look: textures drawn as
// they are, only the ray-traced sun shadows darken them; every value below is then exactly the
// one the renderer used before (see Environment::Compute). Towards dusk and night (and under
// clouds) the scene blends into a lit model:
//   colour = texture * (ambient + sun * RT visibility + local lights) + emissive lamps.

// Weather is independent of the time of day (night rain, dawn fog, overcast sunset).
enum class Weather : uint32_t
{
    Clear = 0,
    Cloudy = 1,   // broken clouds: softer light, stars and moon partly hidden, dry road
    Overcast = 2, // clouds: flat grey light, dry road
    Rain = 3,     // clouds, rain streaks, the road gets wet (the only weather that wets it)
    Fog = 4,      // dense fog matched to the sky, fog banks, dry road
    RainFog = 5,  // rain and fog together: wet road, rain streaks, fog and its banks
    Dynamic = 6,  // a Markov chain over the six above, smooth transitions, time-of-day odds
    Count
};

const char* WeatherName(Weather w);
bool ParseWeather(const std::string& s, Weather& w);

// Wind: from the weather (auto: clear and fog calm, overcast breezy, rain a storm) or forced.
enum class WindMode : uint32_t
{
    Auto = 0,
    Calm = 1,
    Breezy = 2,
    Storm = 3,
    Count
};

const char* WindName(WindMode w);
bool ParseWind(const std::string& s, WindMode& w);

// Every look parameter of the lighting / weather, tunable without rebuilding:
//   --look name=value[,name=value...]   --look-file FILE (name=value per line, # comments)
// X(name, default, description). Shader-side values reach Scene.hlsl through FrameConstants.
#define OSR_LOOK_PARAMS(X)                                                                                        \
    /* Sky and time of day */                                                                                     \
    X(moonLight, 1.0f, "moonlight (night key light) scale")                                                       \
    X(nightAmbient, 1.0f, "night sky light scale")                                                                \
    X(starGain, 1.0f, "stars brightness")                                                                         \
    X(skyGlowGain, 1.0f, "dusk horizon glow scale")                                                               \
    X(paintedNight, 0.7f, "tracks painted at night (dark fog): share of the lit-model darkening removed")         \
    X(skyDetail, 1.0f, "HD day sky: bicubic panorama with procedural cloud detail (0 = the painted texels)")      \
    X(cityGlow, 1.0f, "warm glow of the city lights on the night sky and fog (times the track's city factor)")    \
    X(windowLights, 1.0f, "lit windows at night: brightness of the lit rooms behind building glass")             \
    X(pavingRelief, 1.0f, "bump and interstice shading on tagged stone paving (0 = off)")                         \
    X(groundRelief, 1.0f, "surface relief on other textured road and terrain (0 = off)")                         \
    X(poolIntensity, 1.0f, "fixture lamps beyond the light list (street lamps): their unshadowed pools")          \
    X(skyModelHigh, 25.0f, "analytic sky: sun elevation (deg) where it starts over the painted sky")              \
    X(skyModelLow, 10.0f, "analytic sky: sun elevation (deg) where it is fully on")                               \
    X(sunDiscSize, 1.0f, "sun disc radius (degrees; the real sun is 0.27)")                                       \
    X(sunDiscGain, 4.0f, "sun disc brightness")                                                                   \
    X(moonSize, 0.8f, "moon disc radius (degrees; the real moon is 0.26)")                                        \
    X(moonGain, 1.3f, "moon disc brightness at night")                                                            \
    X(moonDay, 0.35f, "moon disc brightness by day (pale)")                                                       \
    X(moonHalo, 1.0f, "moon halo (stronger in haze)")                                                             \
    X(starDensity, 1.0f, "number of stars")                                                                       \
    X(milkyWay, 1.0f, "Milky Way band brightness")                                                                \
    X(starTwinkle, 1.0f, "star twinkle near the horizon")                                                         \
    /* Weather */                                                                                                 \
    X(fogDensity, 0.016f, "fog weather: extra fog density (1/m; 0.016 = ~190 m visibility)")                      \
    X(fogBright, 1.0f, "fog weather: fog colour brightness relative to the horizon")                              \
    X(fogBanks, 1.0f, "fog banks in fog weather: density scale (0 = none)")                                      \
    X(bankDensity, 0.35f, "fog bank: extra density at its centre (1/m; 0.35 = ~8 m visibility)")                  \
    X(bankSpacing, 700.0f, "fog banks: metres of racing line per bank (4..16 banks per track)")                    \
    X(bankHeight, 12.0f, "fog bank: half height over the ground (m)")                                             \
    X(bankDrift, 40.0f, "fog bank: drift either side of its place along the wind (m)")                            \
    X(bankDriftSpeed, 1.0f, "fog bank: drift speed (m/s)")                                                        \
    X(bankCaution, 1.0f, "AI cars: visibility-limited speed in fog banks (0 = off)")                              \
    X(rainHaze, 2.5f, "rain: track fog density multiplied by 1 + rainHaze")                                       \
    X(overcastLight, 0.85f, "clouds: sky light relative to the clear-sky light")                                  \
    X(overcastSun, 0.15f, "clouds: share of direct sun left")                                                     \
    X(overcastSky, 0.5f, "clouds: share of the sky panorama hidden in the fog colour")                            \
    X(overcastGrey, 0.85f, "clouds: desaturation of the sky panorama")                                            \
    X(weatherFade, 4.0f, "seconds for rain / fog / clouds to change (time constant)")                             \
    X(wetTime, 20.0f, "seconds of rain to wet the road (time constant)")                                          \
    X(dryTime, 90.0f, "seconds for the road to dry (time constant)")                                              \
    X(wetGrip, 0.75f, "AI cars: grip on a fully wet road (dry = 1; corner speeds ~ sqrt)")                        \
    X(weatherHold, 1.0f, "dynamic weather: hold time scale (1 = 2..4 min per state on average)")                  \
    X(dynamicFade, 40.0f, "dynamic weather: seconds for one weather to turn into the next")                       \
    /* Wind */                                                                                                    \
    X(windDirDeg, 53.13f, "wind towards (degrees, 0 = +Z, 90 = +X; 53.13 = feat/vegetation's (0.8, 0.6))")       \
    X(windCalm, 0.08f, "wind strength 0..1: calm (clear, fog)")                                                   \
    X(windBreezy, 0.4f, "wind strength: breezy (overcast)")                                                       \
    X(windStorm, 0.75f, "wind strength: storm (rain)")                                                            \
    X(windMaxSpeed, 18.0f, "wind speed (m/s) at strength 1")                                                      \
    X(gustAmount, 0.5f, "gust amplitude relative to the mean wind")                                               \
    /* Rain streaks */                                                                                            \
    X(rainDrops, 9000.0f, "rain streaks around the camera at full rain")                                          \
    X(rainAlpha, 1.0f, "rain streak opacity scale")                                                               \
    X(rainFall, 8.5f, "rain fall speed (m/s)")                                                                    \
    X(rainDrift, 0.4f, "share of the wind speed the drops follow (slant of the rain)")                            \
    /* Car lamps: light cast */                                                                                   \
    X(headIntensity, 2.2f, "headlight intensity")                                                                 \
    X(headRange, 60.0f, "headlight range (m)")                                                                    \
    X(headThrow, 165.0f, "night high beam range (m)")                                                            \
    X(headGain, 0.62f, "night high beam relative to low beam")                                                    \
    X(headOuter, 30.0f, "headlight cone, outer angle (degrees)")                                                  \
    X(headInner, 12.0f, "headlight cone, inner angle (degrees)")                                                  \
    X(brakeIntensity, 1.6f, "brake light intensity (red light on the road behind)")                               \
    X(brakeRange, 9.0f, "brake light range (m)")                                                                  \
    X(tailLevel, 0.3f, "tail lights at night relative to braking")                                                \
    X(exhaustIntensity, 1.0f, "car 6 exhaust glow intensity")                                                     \
    X(lampWeather, 0.3f, "lamp light by day in rain / fog relative to night")                                     \
    X(lampFalloff, 25.0f, "lamp falloff k in 1 / (1 + k (d / range)^2)")                                          \
    X(lampWrap, 0.3f, "lamp n.l exponent (lower = flatter on the grazing road)")                                  \
    X(lampSpec, 48.0f, "lamp highlight power (dry)")                                                              \
    X(shadowMin, 0.01f, "lamp shadow rays only where the lamp adds more than this")                               \
    X(scatter, 4.0f, "lamp beams in the air (in-scattering gain, scales with the fog density)")                   \
    X(scatterMin, 0.006f, "lamp beams skipped below this scattering coefficient (clear night air; 0 = always)")  \
    X(lightCars, 5.0f, "cars nearest to the camera with real lights (3 lights each, 16 at most)")                 \
    X(fixtureIntensity, 1.2f, "fixtures of the scene at night (lit signs, gantry boards)")                         \
    X(fixtureRange, 16.0f, "fixture light range (m)")                                                             \
    /* Car lamps: glow and emissive faces */                                                                      \
    X(lampDay, 1.0f, "lamp glows / emissive boost by clear day (0 = noon identical to the original)")             \
    X(glowDay, 0.25f, "lamp glow sprites by clear day")                                                           \
    X(glowSize, 1.0f, "lamp glow sprite size scale")                                                              \
    X(glowFog, 1.5f, "lamp halo growth in fog / rain")                                                            \
    X(emissiveDay, 0.6f, "lit lamp faces: extra emission by day")                                                 \
    X(emissiveNight, 2.0f, "lit lamp faces: extra emission at night")                                             \
    X(emissiveSat, 1.3f, "lit lamp faces: saturation of the extra emission")                                      \
    X(headFace, 1.6f, "headlight lens glow on the car body")                                                      \
    /* Wet look */                                                                                                \
    X(wetDarken, 0.4f, "wet ground darkening")                                                                    \
    X(wetSheen, 0.7f, "wet sheen placeholder (without the RT water film)")                                        \
    X(wetGloss, 1.5f, "lamp highlights on wet ground")                                                            \
    X(puddleScale, 0.12f, "puddle pattern frequency (1/m)")                                                       \
    X(puddleShare, 0.45f, "puddle contrast (0 = uniform wetness)")                                                \
    X(streakGain, 0.5f, "lamp reflections on wet ground (streaks)")                                               \
    X(streakAlong, 0.35f, "streak lobe width along the view (radians)")                                           \
    X(streakAcross, 0.06f, "streak lobe width across (radians)")                                                  \
    X(streakDistance, 20.0f, "streak brightness halves at this lamp distance (m)")                                \
    X(skyRay, 1.0f, "rain sky-visibility: upward RT ray (1 = on; covered ground stays dry)")                      \
    X(skyRayLength, 80.0f, "rain sky-visibility ray length (m)")

struct LookParams
{
#define OSR_LOOK_FIELD(name, value, help) float name = value;
    OSR_LOOK_PARAMS(OSR_LOOK_FIELD)
#undef OSR_LOOK_FIELD

    bool lightCarsGiven = false; // an explicit --look or --look-file takes precedence over Low
    bool Set(const std::string& name, float value);
    // "a=1,b=2" (also accepts ';' or whitespace between pairs).
    bool Parse(const std::string& list, std::string& error);
    bool LoadFile(const std::wstring& path, std::string& error);
    void Print(FILE* f) const;
};

struct EnvironmentParams
{
    float hour = 12.0f;                    // time of day (0..24)
    float sunElevation = 0.0f;             // degrees
    DirectX::XMFLOAT3 sunTrue = {};        // towards the sun, also below the horizon (sky, moon phase)
    float sunriseHour = 6.0f, sunsetHour = 18.0f; // of this sky (latitude), sun at -0.83 degrees
    DirectX::XMFLOAT3 sunDir = {};         // towards the main directional light (sun, or the moon at night)
    DirectX::XMFLOAT3 sunColor = {};       // lit model: that light's colour
    DirectX::XMFLOAT3 ambient = {};        // lit model: sky light
    float lightBlend = 0.0f;               // 0 = original unlit textures, 1 = lit model
    float shadowStrength = 0.42f;          // original model: darkening of sun shadows
    DirectX::XMFLOAT3 skyTint = {1, 1, 1}; // multiplies the sky panorama
    DirectX::XMFLOAT3 skyGlow = {};        // added near the horizon, strongest towards the sun
    float stars = 0.0f;                    // 0..1
    float skyFog = 0.0f;                   // 0..1 panorama hidden in the fog colour (clouds, fog, rain)
    float skyGrey = 0.0f;                  // 0..1 desaturation of the panorama (clouds)
    DirectX::XMFLOAT3 moonDir = {};        // towards the moon (also below the horizon)
    float moon = 0.0f;                     // moon disc visibility 0..1 (above the horizon, not behind clouds)
    float moonElevation = 0.0f;            // degrees
    float moonPhase = 0.0f;                // 0 new, 0.25 first quarter, 0.5 full, 0.75 last quarter
    float moonLit = 0.0f;                  // lit fraction of the disc
    float moonDay = 0.0f;                  // 0 at night .. 1 by day (the disc is pale)
    float starFaint = 0.0f;                // 0..1 share of the faint stars washed out (moonlight)
    DirectX::XMFLOAT3 celestial[3] = {};   // rows: world direction -> celestial sphere (stars)
    float skyModel = 0.0f;                 // weight of the analytic sky over the painted one (0 at day)
    DirectX::XMFLOAT3 sunDisc = {};        // sun disc colour * brightness (0 = not drawn)
    DirectX::XMFLOAT3 fogBase = {};        // the track's fog colour (directional fog)
    float fogDirectional = 0.0f;           // 0..1 fog colour taken from the sky towards each pixel
    std::array<uint8_t, 512> skyline = {}; // per panorama column: first row that is not sky
    Weather weatherNow = Weather::Clear;   // the weather the amounts follow (dynamic: its current state)
    DirectX::XMFLOAT3 fogColor = {};
    float fogDensity = 0.0f;
    float wetness = 0.0f;   // 0..1 wet ground (only rain raises it; FrameConstants g_wetness)
    float rain = 0.0f;      // 0..1 rain intensity
    float fog = 0.0f;       // 0..1 fog weather
    float overcast = 0.0f;  // 0..1 clouds
    float darkness = 0.0f;  // 0 = daylight, 1 = night (from the sun elevation alone)
    float trackNight = 0.0f; // 1 = the track is painted at night (dark fog colour)
    float headlights = 0.0f; // 0..1 headlights and tail lights switched on
    float lampLight = 0.0f;  // 0..1 light the lamps cast (0 by clear day, 1 at night)
    float glowGain = 0.0f;   // lamp glow sprites
    float emissiveGain = 0.0f; // lit lamp faces (brake lights): extra emission
    float cityLamps = 0.0f;    // 0..1 the night lamps' switch: street-lamp lenses, lit windows, fixture pools
    float cityGlow = 0.0f;     // 0..1 the city's glow on the night sky (track city factor x darkness)
    // Wind (feat/vegetation: Renderer::wind = direction xz, strength 0..1, gust).
    DirectX::XMFLOAT2 windDir = {1, 0}; // unit, xz
    float windStrength = 0.0f;          // 0..1 (mean)
    float windGust = 0.0f;              // 0..1 current gust
    float windGustiness = 0.0f;         // 0 steady .. 1 gusty (feat/vegetation WindParams::gust)
    float windSpeed = 0.0f;             // m/s, gusts included
    DirectX::XMFLOAT3 rainFall = {0, -8.5f, 0}; // velocity of the drops (m/s)
    DirectX::XMFLOAT3 rainDir = {0, 1, 0};      // unit, towards where the rain comes from (sky-visibility ray)
    // Fog banks now (fog weather; density 0 outside them): where they are and how dense.
    FogBankSet banks = {};
    uint32_t bankCount = 0;
    float bankHeight = 12.0f;
    LookParams look;
};

// Local lights (car lamps) for Scene.hlsl, cbuffer LightCB (b2). Must match it exactly.
#include "../shaders/FrontLamp.hlsli"
constexpr uint32_t kMaxLocalLights = 16;
constexpr uint32_t kLightShadowFlag = 1; // params.w bit: ray-traced shadow
constexpr uint32_t kGpuFogBanks = 8;     // fog banks nearest to the camera in LightCB
constexpr uint32_t kMaxPoolLights = 24;  // fixture pools in LightCB
struct LocalLightConstants
{
    uint32_t count = 0;
    float shadows = 0.0f;      // 1 = ray-traced shadows (set by the renderer when RT shadows are on)
    uint32_t bankCount = 0;    // fog banks below (FillFogBanks)
    float bankInvHeight = 0.0f; // 1 / their half height (m)
    DirectX::XMFLOAT4 posRange[kMaxLocalLights] = {}; // light origin (world), range (m)
    DirectX::XMFLOAT4 dirCos[kMaxLocalLights] = {};   // axis (unit), cos of the outer cone angle
    DirectX::XMFLOAT4 colorCos[kMaxLocalLights] = {}; // colour * intensity, cos of the inner cone angle
    DirectX::XMFLOAT4 params[kMaxLocalLights] = {};   // x emissive radius, y gain, z kind, w shadow and lens flags
    // Fog density of the air between the camera and each light (the weather's fog plus the mean
    // of the banks on that segment): its beams' scattering and extinction (LampScatter). Equal to
    // the weather's fog density without banks.
    float medium[kMaxLocalLights] = {};
    DirectX::XMFLOAT4 bankCenter[kGpuFogBanks] = {}; // xyz centre, w density at the centre (1/m)
    DirectX::XMFLOAT4 bankAxis[kGpuFogBanks] = {};   // xy long axis (x, z), z 1 / along, w 1 / across
    // Fixture pools (kPoolLampCar lamps: street lamps, floodlights beyond the light list): spots
    // without shadow rays, beams or wet streaks.
    uint32_t poolCount = 0;
    float paintedLight = 0.0f; // preserve texture contrast under overlapping lights on S2 night layouts
    float poolPad[2] = {};
    DirectX::XMFLOAT4 poolPosRange[kMaxPoolLights] = {}; // origin, range (m)
    DirectX::XMFLOAT4 poolDirCos[kMaxPoolLights] = {};   // axis, cos of the outer cone angle
    DirectX::XMFLOAT4 poolColorCos[kMaxPoolLights] = {}; // colour * intensity, cos of the inner cone angle
    // The beams' look for passes without the FrameCB (Effects.hlsl: marks get the beams in front of
    // them): x scatter gain, y falloff k, z rain, w scatterMin.
    DirectX::XMFLOAT4 scatter = {};
    // Supplemental headlight lobe on surfaces only. Leave the low beam's haze unchanged.
    DirectX::XMFLOAT4 highBeam = {}; // gain, range, cos outer, cos inner
    uint32_t car[kMaxLocalLights] = {};               // CPU only, after the cbuffer data: car of each light
};
static_assert(offsetof(LocalLightConstants, car) ==
                  16 + 64 * kMaxLocalLights + 4 * kMaxLocalLights + 32 * kGpuFogBanks + 16 + 48 * kMaxPoolLights + 32,
              "LocalLightConstants must match LightCB");

// Lights of the cars nearest to the camera: two headlights, one red brake / tail light, car 6's
// exhaust glow; fixtures of the scene (LampKind::Fixture, a group per "car" id) take part like a
// car. Returns the cars / groups considered, nearest first (checks).
std::vector<uint32_t> BuildLocalLights(const std::vector<CarLamp>& lamps, const DirectX::XMFLOAT3& eye,
                                       const EnvironmentParams& env, LocalLightConstants& out);
// Fog banks for the shaders (after BuildLocalLights): the kGpuFogBanks nearest to the camera and
// the medium of every light's beams. Returns the bank density at the camera (1/m).
float FillFogBanks(const EnvironmentParams& env, const DirectX::XMFLOAT3& eye, LocalLightConstants& out);

// Defaults: the original look (noon, frozen clock). --day-cycle 72 makes a 50-lap MAP1 race
// (~36 min) run from the start hour through sunset into the night.
constexpr float kDefaultStartHour = 12.0f;
constexpr float kDefaultCycleMinutes = 0.0f;
constexpr float kDefaultLatitude = 45.0f;  // degrees north
constexpr float kDefaultMoonPhase = 0.4f;  // --moon-phase without a value given: none (the pick below)
constexpr float kSynodicDays = 29.530589f;

// The moon of a night: one of five, picked from a seed (--moon-seed, else the weather seed: the
// same on every peer): no moon, a quarter lit, half, three quarters, full; waxing (an evening
// moon). MoonPick returns its index 0..4, MoonPickPhase the phase (0 new .. 0.5 full) of that lit
// fraction, MoonPickName "none", "1/4", "1/2", "3/4", "full".
constexpr uint32_t kMoonPicks = 5;
uint32_t MoonPick(uint32_t seed);
float MoonPickPhase(uint32_t pick);
const char* MoonPickName(uint32_t pick);

class Environment
{
public:
    LookParams look;
    float hour = kDefaultStartHour;            // current time of day (SetClock)
    float startHour = kDefaultStartHour;       // time of day at the clock origin
    float cycleMinutes = kDefaultCycleMinutes; // real minutes per 24 hours; 0 = frozen
    Weather weather = Weather::Clear;
    WindMode wind = WindMode::Auto;
    float windForce = -1.0f; // >= 0: wind strength forced (--wind S), whatever the mode
    // Sky geometry. The noon sun is always the original sun (azimuth turned by heading): the
    // latitude shapes the path through the day (declination chosen so the noon elevation stays
    // the original 33.5 degrees: valid from 33.5 to 79.9 degrees north), the heading turns the
    // whole sky about the vertical (0 = the original sun at noon, bit for bit).
    float latitude = kDefaultLatitude;
    float heading = 0.0f;              // degrees
    float moonPhase = kDefaultMoonPhase; // phase at the clock origin's day; advances 1/29.53 per day
    // A picked moon (MoonPick) keeps to the night sky: a crescent or half moon rides at least
    // 120 degrees from the sun (the path of a 3/4 moon, up from the afternoon until after
    // midnight), lit as its phase says; full and 3/4 moons on their true paths. false: the true
    // path for every phase (--moon-phase).
    bool moonNightPath = false;
    float city = 0.5f;                 // how much of a city the track is (night glow; TrackSky)
    uint32_t weatherSeed = 1;          // dynamic weather, fog-bank layout
    std::array<uint8_t, 512> skyline;  // panorama skyline (SetSkyline); 236 = the painted horizon
    Environment() { skyline.fill(236); }

    // Time of day from the race clock: startHour at clockOrigin, advancing with the race (so
    // it stops when paused and replays deterministically in scripted runs).
    void SetClock(double raceSeconds);
    double clockOrigin = 0.0;

    // Smooth weather transitions, road wetting / drying, gusts (dt in seconds; 0 when paused).
    void Advance(float dt);
    // Jumps to the selected weather without a transition (start-up, scripted runs).
    void SnapWeather();
    // F10: jump to the next preset (sunrise, noon, sunset, dusk, night of this sky); the clock
    // runs on from it.
    void NextPreset();
    // F11: next weather (clear, cloudy, overcast, rain, fog, rain-fog, dynamic).
    void NextWeather();
    // Sunrise / sunset hours of this sky (sun centre at -0.83 degrees).
    float SunriseHour() const;
    float SunsetHour() const;
    // The weather the amounts follow now (dynamic: its current state).
    Weather Current() const { return weather == Weather::Dynamic ? dynState_ : weather; }
    // Panorama skyline from an RGBA8 atlas holding the 512x256 sky (two 256x256 blocks from row
    // skyRow): per column, the first row from the top that is not sky (clouds count as sky).
    void SetSkyline(const uint8_t* atlas, uint32_t atlasWidth, uint32_t atlasHeight, uint32_t skyRow);
    // The same from the 512x256 sky itself (256 x 512 RGBA8 rows: two blocks), e.g. the blended
    // panorama of a coast-to-coast course.
    void SetSkylinePanorama(const uint8_t* sky);
    // --wetness W (test override, also feat/rt-reflections' and feat/effects' option): the road is
    // at least this wet whatever the weather (film, spray, wet driving); 0 = rain only.
    float minWetness = 0.0f;

    // baseFog / baseDensity: the track's own fog (per leg on a coast-to-coast course).
    EnvironmentParams Compute(const DirectX::XMFLOAT3& baseFog, float baseDensity) const;
    EnvironmentParams Compute(const IScene& scene) const { return Compute(scene.FogColor(), scene.FogDensity()); }

    float Wetness() const { return wet_; }
    uint32_t WeatherChanges() const { return dynChanges_; }

    // Fog banks along a closed racing line (world, ~1 m spacing or coarser), laid out from the
    // weather seed: one per look.bankSpacing metres (4..16). No line: no banks (course mode).
    void SetBankLine(const std::vector<DirectX::XMFLOAT3>& line);
    uint32_t BankCount() const { return bankCount_; }
    const FogBankSet& BankAnchors() const { return banks_; } // places (centre without drift), relative density
    // Seconds the banks have drifted (Advance; the race clock in scripted runs).
    double BankTime() const { return bankTime_; }

private:
    float rain_ = 0.0f, fog_ = 0.0f, cloud_ = 0.0f, wet_ = 0.0f; // current amounts, following the weather
    float wind_ = 0.0f;   // current mean wind strength
    double gustTime_ = 0.0;
    // Fog banks: anchors (centre with sigma = peak density, axes, extents), drift phase each.
    FogBankSet banks_ = {};
    std::array<float, kMaxFogBanks> bankPhase_ = {};
    uint32_t bankCount_ = 0;
    double bankTime_ = 0.0;
    double totalHours_ = kDefaultStartHour; // hours since 0:00 of the clock origin's day (moon, stars)
    // Dynamic weather: current state, race seconds of the next change, random state.
    Weather dynState_ = Weather::Clear;
    double dynClock_ = 0.0, dynNext_ = -1.0;
    uint32_t rng_ = 0, dynChanges_ = 0;
    float Random();
    void StepDynamic(float dt);
    float WindTarget() const;
};

// Exact checks of the noon / clear identity and the curves (--env-dump). Returns failures.
int CheckEnvironmentIdentity(const Environment& env, const DirectX::XMFLOAT3& baseFog, float baseDensity, FILE* log);
