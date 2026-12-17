#pragma once

#include "Common.h"
#include "Contacts.h"
#include "ScreamerScene.h"
#include "TyreContact.h"
#include "Waterfalls.h"

#include <memory>
#include <type_traits>
#include <unordered_map>
#include <utility>

// Particle effects of the cars (CPU simulation; drawn by EffectsRenderer):
//  - tyre smoke: billowing puffs from the contact patches, emission from the sliding speed of
//    the tread (wheelspin, drift, locked brakes), dust instead of smoke off the asphalt;
//    generic smoke sources (SmokeEmitter, e.g. engine smoke) feed the same system;
//  - skid marks: rubber strips along the tyre paths while sliding (ring buffer, fading);
//  - sparks: hot streaks with gravity and bounces at contact events (impacts, scraping);
//  - on a wet road (SetWetness): water instead of smoke. Rooster tails of droplets, spray and
//    mist behind the tyres, splashes (hard braking, kerbs, impacts), short-lived tyre tracks in
//    the water film instead of rubber marks; smoke, dust, rubber marks and sparks fade out;
//  - waterfalls (src/Waterfalls.h): mist rolling up from where the water lands, spray and
//    droplets thrown out of the pool, spray drifting off the lower falls (near the camera).

enum class EffectsQuality : int
{
    Low = 0,
    Medium = 1,
    High = 2,
};
const char* EffectsQualityName(EffectsQuality q);

// GPU instance layouts (mirrored in shaders/Effects.hlsl).
struct SmokeGpu
{
    DirectX::XMFLOAT3 pos; // centre (m)
    float size;            // radius (m)
    DirectX::XMFLOAT3 color; // albedo
    float alpha;
    float rotation; // sprite roll (rad); water spray: screen direction of its motion
    float phase;    // flipbook phase 0..1
    float variant;  // flipbook variant (0-3 smoke, 4-7 water mist)
    float sun;      // sun visibility 0..1 (0 under a roof: tunnels, bridges)
    float kind;     // 0 smoke / dust, 1 water spray, 2 water mist, 3 waterfall mist (rainbow)
    float stretch;  // sprite length / width along its x axis (1 = round)
    float rainbow;  // waterfall mist: rainbow strength (0 = none)
    float pad;
};
static_assert(sizeof(SmokeGpu) == 64, "SmokeGpu must match Effects.hlsl");

// Water droplet streak (alpha blended, along the motion).
struct DropGpu
{
    DirectX::XMFLOAT3 head; // leading end (m)
    float width;            // m
    DirectX::XMFLOAT3 tail; // trailing end of the streak (m)
    float alpha;
    DirectX::XMFLOAT3 color; // albedo
    float sun;               // sun visibility 0..1
};
static_assert(sizeof(DropGpu) == 48, "DropGpu must match Effects.hlsl");

// Jet flame of a thruster (ray-marched in a box around its axis), its heat haze and its light.
struct FlameGpu
{
    DirectX::XMFLOAT3 origin; // nozzle centre (m)
    float radius;             // nozzle radius (m)
    DirectX::XMFLOAT3 axis;   // unit jet direction
    float length;             // visible flame length (m)
    DirectX::XMFLOAT3 side;   // unit, perpendicular to the axis
    float intensity;          // emission scale (throttle and flicker)
    DirectX::XMFLOAT3 lightColor; // warm light on the surroundings (rgb * intensity)
    float lightRadius;            // m
    float throttle;               // 0..1 (shock diamonds, colour)
    float seed;
    float haze;  // heat-haze strength
    float pad;
};
static_assert(sizeof(FlameGpu) == 80, "FlameGpu must match Effects.hlsl");

struct SparkGpu
{
    DirectX::XMFLOAT3 head; // hot end (m)
    float width;            // m
    DirectX::XMFLOAT3 tail; // trailing end of the streak (m)
    float intensity;
    DirectX::XMFLOAT3 color;
    float kind; // 0 = streak, 1 = glow
};
static_assert(sizeof(SparkGpu) == 48, "SparkGpu must match Effects.hlsl");

struct SkidGpu
{
    DirectX::XMFLOAT3 a; // strip centre at the start (m)
    float alphaA;
    DirectX::XMFLOAT3 b; // strip centre at the end
    float alphaB;
    DirectX::XMFLOAT3 sideA; // half width vector at a
    float uA;                // distance along the strip at a (m)
    DirectX::XMFLOAT3 sideB;
    float uB;
    float birth; // effects time (s)
    float seed;
    float life;  // wet tyre tracks: seconds until the water film has closed again (rubber: 0)
    float pad;
};
static_assert(sizeof(SkidGpu) == 80, "SkidGpu must match Effects.hlsl");

struct EffectsSettings
{
    bool enabled = true;
    EffectsQuality quality = EffectsQuality::High;
    bool test = false;                       // synthetic contact events on the followed car
    DirectX::XMFLOAT3 wind = {1.1f, 0.0f, 0.5f}; // m/s
    bool log = false;                        // print counters once per second
    bool waterfalls = true;                  // mist, spray and droplets at the waterfalls
    float waterfallMist = 1.0f;              // their emission scale
    bool rainbow = true;                     // a faint rainbow in their mist (sun behind the camera)
    float rain = 0.0f;                       // 0..1 rain (the falls carry more water)
};

// What reached the effects and what they made of it over a run (headless checks, --sim-only).
struct EffectsStats
{
    uint64_t frames = 0;                      // updates with dt > 0
    uint64_t tyreContacts = 0;                // tyre contact patches handed in (sum over the frames)
    uint64_t emitters = 0;                    // generic smoke sources handed in (engine smoke of damaged cars)
    uint64_t contacts[3] = {};                // contact events handed in: car-car impact, car-wall impact, scrape
    uint64_t testContacts = 0;                // synthetic events (--effects-test)
    uint64_t tyrePuffs = 0, tyreDrops = 0;    // spawned at the tyres: smoke / dust / spray / mist puffs, droplets
    uint64_t enginePuffs = 0;                 // spawned from the generic sources
    uint64_t sparks = 0, glows = 0;           // spawned at contacts
    uint64_t contactPuffs = 0, contactDrops = 0; // water at contacts in the wet
    uint64_t skidSegments = 0, wetSegments = 0;  // rubber marks, tracks in the water film
    uint64_t tyreGround = 0;                  // tyre contacts with the ground grid under them (material, roof)
    size_t peakPuffs = 0, peakSparks = 0, peakDrops = 0;
    // Per contact kind (car-car impact, wall impact, car-car scrape, wall scrape; synthetic ones
    // included): events, and the sparks and glows they spawned.
    uint64_t byKind[4] = {}, sparksByKind[4] = {}, glowsByKind[4] = {};
    uint64_t carScrapesFast = 0; // car-car scrapes sliding at the spark threshold or faster
    float maxCarSlide = 0.0f;    // fastest car-car scrape (m/s)
    // Waterfalls: the most falls known at once (the track's, or the legs' in the world), frames with
    // one in range, mist and spray puffs, droplets spawned there, the most of their puffs alive.
    size_t falls = 0;
    uint64_t fallFrames = 0, fallMist = 0, fallSpray = 0, fallDrops = 0;
    size_t fallPeakPuffs = 0;
};

// Height and material of the track under a point (uniform grid over the track triangles).
struct GroundHit
{
    bool hit = false;
    float y = 0.0f;
    DirectX::XMFLOAT3 normal = {0, 1, 0};
    uint32_t surface = 0;                 // 0 = asphalt / hard, 1 = grass, 2 = sand / dirt
    DirectX::XMFLOAT3 color = {0.5f, 0.5f, 0.5f}; // average colour of the material
    bool kerb = false;                    // red paved paint the cars drive over (kerbs: splashes in the wet)
};

class GroundGrid
{
public:
    // lines: racing lines; materials the cars drive over are paved ("hard") whatever their colour
    // (tunnel asphalt, painted kerbs and start lines look like sand by colour alone).
    void Build(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, const MeshRange& mesh,
               const std::vector<uint8_t>* atlas, UINT atlasW, UINT atlasH,
               const std::vector<const std::vector<DirectX::XMFLOAT3>*>& lines);
    // Surface closest to yRef within [yRef - below, yRef + above] (coplanar layers: the top one).
    GroundHit Query(float x, float z, float yRef, float below = 1.2f, float above = 1.0f) const;
    // True when a surface lies above the point (tunnel, bridge, roof): no direct sun.
    bool Covered(float x, float z, float y) const;
    bool Empty() const { return tris_.empty(); }

private:
    struct Tri
    {
        DirectX::XMFLOAT3 p0, e1, e2; // p0 and edges
        DirectX::XMFLOAT3 n;          // unit, y >= 0
        uint32_t material;
        uint32_t layer; // exporter depth layer of coplanar overlaps (road decals above the ground)
    };
    // Index of the triangle under (x, z) closest to yRef within the range, or -1.
    int Find(float x, float z, float yRef, float below, float above, float* yOut) const;
    struct Material
    {
        DirectX::XMFLOAT3 color;
        uint32_t surface;
        bool kerb = false;
    };
    std::vector<Tri> tris_;
    std::vector<Material> materials_;
    std::vector<uint32_t> cellStart_, cellTris_;
    float x0_ = 0, z0_ = 0, cell_ = 4.0f;
    int nx_ = 0, nz_ = 0;
};

class Effects
{
public:
    void Init(const ScreamerScene& scene);
    void InitParticles(); // Also usable without a track for CPU contact tests.
    void Reset();

    // dt = 0 (paused) keeps the particles and only refreshes the sorted instances for the camera.
    // simTime going backwards (re-simulation) clears everything.
    void Update(float dt, double simTime, const std::vector<TyreContact>& tyres,
                const std::vector<SmokeEmitter>& emitters, const std::vector<ContactEvent>& contacts,
                const std::vector<ThrusterState>& thrusters, const CameraState& camera, uint32_t followCar);

    // Road wetness 0..1 (0 = dry: smoke and rubber marks; 1 = soaked: water spray, mist and tyre
    // tracks in the water film). Set every frame by the weather (feat/lighting-weather's
    // Environment) or once from `--wetness W`. Roofs (tunnels, bridges) stay dry.
    void SetWetness(float w) { wetness_ = w < 0.0f ? 0.0f : (w > 1.0f ? 1.0f : w); }
    float Wetness() const { return wetness_; }

    // Instances for the renderer (smoke sorted back to front). Empty while disabled.
    const std::vector<SmokeGpu>& Smoke() const { return smokeGpu_; }
    const std::vector<SparkGpu>& Sparks() const { return sparkGpu_; }
    const std::vector<FlameGpu>& Flames() const { return flameGpu_; }
    const std::vector<DropGpu>& Drops() const { return dropGpu_; }
    // Skid marks: ring storage (Capacity() entries, Count() valid, Head() = next write).
    const std::vector<SkidGpu>& Skids() const { return skids_; }
    uint32_t SkidCount() const { return skidCount_; }
    uint32_t SkidHead() const { return skidHead_; }
    uint32_t SkidCapacity() const { return static_cast<uint32_t>(skids_.size()); }
    // Tyre tracks in the water film (same layout, short-lived, own ring): the renderer draws the
    // WetTrackLive() newest entries before WetTrackHead() (the film has closed over older ones).
    const std::vector<SkidGpu>& WetTracks() const { return wetTracks_; }
    uint32_t WetTrackLive() const;
    uint32_t WetTrackHead() const { return wetHead_; }
    uint32_t WetTrackCapacity() const { return static_cast<uint32_t>(wetTracks_.size()); }
    float Time() const { return time_; }
    bool Active() const { return settings.enabled; }
    const EffectsStats& Stats() const { return stats_; }
    void LogSummary() const; // one line of Stats()
    // A thruster nozzle was found (the scene may hide its lit exhaust frame: the flame replaces it).
    bool HasFlames() const
    {
        for (const auto& kv : nozzles_)
            if (kv.second.valid) return true;
        return false;
    }

    // Course mode (feat/coast-to-coast): the ground of every leg placed in the world, each leg's
    // own grid (built on the course's loader thread) with its placement. Empty: the grid of the
    // scene's track (Init).
    struct GroundPart
    {
        std::shared_ptr<const GroundGrid> grid;
        DirectX::XMFLOAT4X4 world; // leg -> world (row vectors)
        DirectX::XMFLOAT4X4 toLeg; // world -> leg
        std::shared_ptr<const std::vector<WaterfallSite>> falls; // the leg's waterfalls (leg frame)
    };
    void SetGroundParts(std::vector<GroundPart> parts) { groundParts_ = std::move(parts); }

    EffectsSettings settings;

private:
    struct Puff
    {
        DirectX::XMFLOAT3 pos, vel;
        DirectX::XMFLOAT3 color;
        float age, life;
        float size0, sizeMax, growTau;
        float rot, rotVel;
        float alpha, heat, floorY;
        float variant;
        float sun;    // sun visibility (smoothed)
        uint32_t car; // source car (its wake carries the puff), 0xFFFFFFFF = none
        uint32_t kind = 0; // 0 smoke / dust, 1 water spray, 2 water mist, 3 waterfall mist
        bool fall = false; // from a waterfall (budget, statistics)
    };
    // Water droplet (a small clump of drops): ballistic, dragged towards the local air, gone
    // when it falls back onto the road.
    struct Drop
    {
        DirectX::XMFLOAT3 pos, vel;
        DirectX::XMFLOAT3 color;
        float age, life, width, floorY, alpha, drag, sun;
        uint32_t car;
    };
    // Motion of a car between frames (hard braking: splashes).
    struct CarMotion
    {
        DirectX::XMFLOAT3 vel = {};
        float decel = 0.0f; // smoothed longitudinal deceleration (m/s^2)
        bool valid = false;
    };
    // Where each car is this frame (wake of the smoke).
    struct CarFrame
    {
        DirectX::XMFLOAT3 centre = {}, fwd = {0, 0, 1}, vel = {};
        int wheels = 0;
    };
    // Nozzle of a thruster in model space (from the bright texels of its lit lamp faces).
    struct Nozzle
    {
        bool valid = false;
        DirectX::XMFLOAT3 centre = {}, normal = {0, 0, 1};
        float radius = 0.15f;
    };
    struct FlameState
    {
        float level = 0.0f; // smoothed flame size 0..1
        float clock = 0.0f;
    };
    struct Spark
    {
        DirectX::XMFLOAT3 pos, vel;
        float age, life, width, floorY, heat;
        int bounces;
    };
    struct Glow
    {
        DirectX::XMFLOAT3 pos;
        float age, life, size, intensity;
    };
    struct TyreTrack
    {
        bool marking = false;      // a skid strip is open
        DirectX::XMFLOAT3 last = {}; // last strip point (on the road)
        DirectX::XMFLOAT3 lastSide = {};
        float lastAlpha = 0.0f;
        float u = 0.0f;
        DirectX::XMFLOAT3 prevContact = {}; // contact position of the previous frame
        bool hasPrev = false;
        float smokeDebt = 0.0f;
        float heat = 0.0f; // tread heat 0..1: tyre smoke builds up over a sustained slide
        double seen = 0.0;
        uint32_t surface = 0;
        // Wet road: local wetness (0 under a roof, smoothed), emission debts, the track in the
        // water film (own strip), kerb contact (splash when entering one).
        float wet = 0.0f;
        float dropDebt = 0.0f, sprayDebt = 0.0f, mistDebt = 0.0f;
        bool wetMarking = false;
        DirectX::XMFLOAT3 wetLast = {}, wetLastSide = {};
        float wetLastAlpha = 0.0f, wetU = 0.0f;
        bool onKerb = false;
    };
    // Which layer of the water spray a puff belongs to.
    enum : uint32_t
    {
        kSmoke = 0,
        kSpray = 1,
        kMist = 2,
        kFallMist = 3, // waterfall mist: big, slow, rising; drawn with the rainbow
    };
    // Emission debts of one waterfall (fractions of a particle carried to the next frame).
    struct FallDebt
    {
        float mist = 0.0f, spray = 0.0f, drops = 0.0f, veil = 0.0f;
    };

    float Random();
    float Random(float lo, float hi) { return lo + (hi - lo) * Random(); }
    DirectX::XMFLOAT3 RandomUnit();
    DirectX::XMFLOAT3 Curl(const DirectX::XMFLOAT3& p) const;
    void BuildCurlField();

    void EmitTyre(const TyreContact& t, float dt, const DirectX::XMFLOAT3& eye);
    void EmitGeneric(const SmokeEmitter& e, size_t index, float dt);
    // Waterfalls within reach of the camera: the track's (Init) or the legs' (SetGroundParts).
    void EmitWaterfalls(float dt, const DirectX::XMFLOAT3& eye);
    void EmitFall(const WaterfallSite& w, const DirectX::XMFLOAT4X4* world, float dt, const DirectX::XMFLOAT3& eye,
                  FallDebt& debt);
    void EmitContact(const ContactEvent& c, float dt, int scrapesOfCar);
    void AddSkidPoint(TyreTrack& tr, const DirectX::XMFLOAT3& p, const DirectX::XMFLOAT3& n,
                      const DirectX::XMFLOAT3& dir, float halfWidth, float alpha, bool close);
    // Wet road: rooster tail, spray fan, braking and kerb splashes, track in the water film of
    // one tyre (after its smoke; only while the road under it is wet).
    void EmitWater(const TyreContact& t, TyreTrack& tr, const GroundHit& g, const DirectX::XMFLOAT3& cp,
                   const DirectX::XMFLOAT3& n, const DirectX::XMFLOAT3& prev, float dt, const DirectX::XMFLOAT3& eye);
    void AddWetPoint(TyreTrack& tr, const DirectX::XMFLOAT3& p, const DirectX::XMFLOAT3& n,
                     const DirectX::XMFLOAT3& dir, float halfWidth, float alpha, float life, bool close);
    // Water at a contact event (impact burst, scraping sheet); wet = wetness there.
    void SplashContact(const ContactEvent& c, float dt, float wet, int scrapesOfCar, const DirectX::XMFLOAT3& carVel,
                       float floorY);
    // Air velocity at p: wind + the wake of the car (when given) + turbulence (scaled by size).
    DirectX::XMFLOAT3 LocalAir(uint32_t car, const DirectX::XMFLOAT3& p, float size, const DirectX::XMFLOAT3& scroll) const;
    void Simulate(float dt);
    void BuildInstances(const CameraState& camera);
    void BuildFlames(const std::vector<ThrusterState>& thrusters, float dt);
    Nozzle FindNozzle(const MeshRange& lamps) const;
    void TestContacts(const std::vector<TyreContact>& tyres, uint32_t followCar, std::vector<ContactEvent>& out);

    const ScreamerScene* scene_ = nullptr;
    GroundGrid ground_;
    std::vector<GroundPart> groundParts_;
    std::vector<WaterfallSite> falls_; // the track's waterfalls (Init)
    std::unordered_map<const WaterfallSite*, FallDebt> fallDebt_;
    size_t fallPuffs_ = 0; // waterfall puffs alive
    // The ground under a point and the roof test, from the track's grid or the legs' (world space).
    GroundHit Ground(float x, float z, float yRef, float below = 1.2f, float above = 1.0f) const;
    bool Covered(float x, float z, float y) const;
    std::unordered_map<uint32_t, CarFrame> cars_;
    std::unordered_map<uint32_t, Nozzle> nozzles_; // by lamp index start
    std::unordered_map<uint32_t, FlameState> flames_; // by car
    std::vector<FlameGpu> flameGpu_;
    std::vector<Puff> puffs_;
    std::vector<Spark> sparks_;
    std::vector<Glow> glows_;
    std::unordered_map<uint32_t, TyreTrack> tracks_;
    std::vector<SkidGpu> skids_;
    uint32_t skidHead_ = 0, skidCount_ = 0;
    std::vector<SkidGpu> wetTracks_;
    uint32_t wetHead_ = 0, wetCount_ = 0;
    std::vector<Drop> drops_;
    std::vector<DropGpu> dropGpu_;
    std::unordered_map<uint32_t, CarMotion> motion_;
    float wetness_ = 0.0f;
    uint32_t splashCount_ = 0; // kerb / braking splash onsets (log)
    std::vector<SmokeGpu> smokeGpu_;
    std::vector<SparkGpu> sparkGpu_;
    std::vector<std::pair<float, uint32_t>> order_;
    std::vector<DirectX::XMFLOAT3> curl_; // 32^3 tileable divergence-free velocity field
    std::unordered_map<uint32_t, DirectX::XMFLOAT3> carVel_;
    std::unordered_map<uint32_t, float> sparkDebt_;
    std::unordered_map<uint32_t, float> splashDebt_; // scraping in the wet: droplets per car
    std::vector<float> genericDebt_; // per SmokeEmitter index (they keep their order per frame)
    float time_ = 0.0f;
    double lastSimTime_ = -1.0;
    uint32_t rng_ = 0x9E3779B9u;
    float testClock_ = -1.0f;
    float logClock_ = 0.0f;
    int offroadTyres_ = 0; // followed car (log)
    uint64_t stepCounter_ = 0;
    EffectsStats stats_;
};

// Contact events of the scene when it reports them (ScreamerScene::Contacts(), added by the
// physics work); an empty list otherwise. Resolved at compile time, so no edit is needed when
// the producer lands.
template <typename S, typename = void>
struct SceneHasContacts : std::false_type
{
};
template <typename S>
struct SceneHasContacts<S, std::void_t<decltype(std::declval<const S&>().Contacts())>> : std::true_type
{
};
template <typename S>
const std::vector<ContactEvent>& SceneContacts(const S& scene)
{
    if constexpr (SceneHasContacts<S>::value)
    {
        return scene.Contacts();
    }
    else
    {
        (void)scene;
        static const std::vector<ContactEvent> none;
        return none;
    }
}
