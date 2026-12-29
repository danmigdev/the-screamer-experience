#pragma once

#include "CarCollision.h"
#include "CarFinish.h"
#include "FogBanks.h"
#include "Scene.h"
#include "Flipbook.h"
#include "S1Scenery.h"
#include "S1RivalPace.h"
#include "TyreContact.h"
#include "TunnelLighting.h"

#include <algorithm>
#include <functional>
#include <memory>

// Telemetry of the followed car, for the HUD.
struct CarTelemetry
{
    float speedKmh = 0.0f;
    int gear = 1;
    float rpm01 = 0.0f; // 0..1 within the rev range
    int lap = 1;
    int laps = 3;
    float lapTime = 0.0f;
    float bestLap = 0.0f;
    float totalTime = 0.0f;
    int position = 1;
    int cars = 1;
    float progress = 0.0f; // 0..1 along the lap
    float checkpointClock = -1.0f; // the driver's own checkpoint clock (s; classic model), < 0: none
    // The HUD's own running clock (s) when totalTime shows another clock (Screamer 1's TOTAL from the line, stopped at
    // the race's end: RaceSession::S1Hud); < 0: totalTime is the scene's clock. The HUD eases its needle on it.
    float clock = -1.0f;
};

#include "S1Detail.h"
#include "Vegetation.h" // realistic vegetation (VEG1 chunk)
#include "Surfaces.h"   // road surfaces (SURF chunk)
#include "TerrainBlend.h" // soft transitions between ground materials (BLND chunk)

#include <unordered_map>

// Tyre smoke / dust emitters reported by the cars each step (world space, metres).
struct SmokeEmitter
{
    DirectX::XMFLOAT3 pos;
    DirectX::XMFLOAT3 vel;
    float strength; // 0..1
};

// Jet thruster of a car (lamp kind 5: the Bullet's exhaust), reported every frame for the
// effects' flame. The lit lamp faces are in model space; their bright disc is the nozzle.
struct ThrusterState
{
    uint32_t car = 0;
    MeshRange lamps;                  // lit lamp faces (exhaust frame)
    DirectX::XMFLOAT4X4 world = {};   // body transform (model -> world) of this frame
    DirectX::XMFLOAT3 velocity = {};  // car velocity (m/s)
    float throttle = 0.0f;            // 0..1, smoothed
};
#include "Damage.h" // car damage (CarDamage), after SmokeEmitter
#include "JetScorch.h" // jet scorch: the thruster's nozzle (FindJetNozzle)
#include "EnvDamage.h" // environment damage (EnvironmentDamage): marks, wall patches, trampled grass
#include "KnockProps.h" // knock-over props (classic races, c7)

// Original Screamer content exported by tools/export_track.py (.scrm v4): the assembled
// track, the car models (body + four wheels each), the .MLB texture atlas with the sky
// panorama, and the racing lines (opponent splines) with road heights.
//
// The cars are not driven by the game's physics (no game logic yet): each follows its own
// racing line with a kinematic model - target speed from the curvature ahead, braking and
// acceleration limits, body roll and pitch from the accelerations, drift (body slip angle)
// beyond the grip limit with counter-steer, wheels spinning and steering.
#include "Cockpit.h" // cockpits, drivers, wipers (Cockpits, CockpitAnim)

struct DriveState;
#include "S1Replay.h" // Screamer 1's replay (S1-072 increment 6)

// Heave moves all four mounts equally. Only correct the tilt if the required offsets
// exceed both a spring's whole stroke and the permitted rise over its bump stop.
// The span of a blend is at most the blend of the two spans, even if the limiting
// corners change. Leave any residual twist for the ordinary droop calculation.
inline float SuspensionTravelBlend(const float (&current)[4], const float (&fitted)[4], float stroke, float reach)
{
    const auto offsets = std::minmax_element(current, current + 4);
    const float before = *offsets.second - *offsets.first;
    if (before <= stroke || *offsets.second <= reach) return 0.0f;
    const auto rest = std::minmax_element(fitted, fitted + 4);
    const float after = *rest.second - *rest.first;
    if (after >= before) return 0.0f;
    if (after >= stroke) return 1.0f;
    return (before - stroke) / (before - after);
}

struct SceneCounters;

class ScreamerScene : public IScene
{
    friend class CourseScene; // staged course cars, driver poses and traffic geometry
    friend class DestructionMatch;
    friend class RaceSession; // player and network cars (src/Race.cpp)

public:
    ~ScreamerScene() override;
    bool Load(const std::wstring& path, const std::wstring& propFile = {});

    void Update(double t, CameraMode cameraMode) override;
    // Same loaded event. The session binds its driver before this synchronous
    // grid reset and calls Update with the new clock before the next render.
    void RestartRace();
    // The race clock includes the grid. Standalone scenes use Update's time.
    void SetScenery(double seconds, int detail)
    {
        scenerySeconds_ = seconds;
        sceneryDetail_ = detail;
    }
    bool HasS1Scenery() const { return !scenery_.empty() || !sceneryPoses_.empty(); }
    void RefreshSceneryVisibility(); // after an external camera override
    bool OpenSceneryLog(const std::wstring& file);
    void TraceScenery(const char* mode) const;
    // Cockpits, drivers, wipers and rain on the glass (src/Cockpit.*, tools/cockpit3d.py).
    const RainInfo* Rain() const override { return &rainInfo_; }
    const CockpitDebug& Cockpit() const { return cockpitDebug_; }
    // The interior car's instrument light (valid while the instrument lights are on) and its car.
    const CockpitLight& DashLight() const { return cockpitLight_; }
    uint32_t DashLightCar() const { return cockpitLightCar_; }
    float DashLightLevel(float outdoor) const
    {
        return cockpitLightCar_ < cars_.size() && cars_[cockpitLightCar_].inTunnel ? 1.0f : outdoor;
    }
    bool LoadCockpits(const std::wstring& file, const std::wstring& trackPath); // after Load
    float rain_ = 0.0f;          // 0..1 rain on the glass, wiper speed: the weather's, at least rainMin_
    carFinish::Request carFinish_ = carFinish::Request::Disabled; // selected for local S1 sessions
    float rainMin_ = 0.0f;       // --rain: the glass's rain at least this (not the road's: --wetness)
    float interiorFov_ = 58.0f * 3.14159265f / 180.0f; // interior camera, vertical (74 deg horizontal at 4:3)
    float cockpitLodDistance_ = 45.0f; // cockpit and driver drawn within this distance of the camera
    // Post-processing (feat/postfx, --speed-fov): degrees added to the chase camera's vertical FOV
    // at 300 km/h (from 100 km/h, eased); 0 = the fixed 62 degrees.
    float speedFovDeg_ = 0.0f;

    const std::vector<Vertex>& Vertices() const override { return vertices_; }
    const std::vector<uint32_t>& Indices() const override { return indices_; }
    const std::vector<DrawItem>& Draws() const override { return draws_; }
    const CameraState& Camera() const override { return camera_; }
    const std::vector<uint8_t>* Atlas(UINT& width, UINT& height) const override
    {
        width = atlasW_;
        height = atlasH_;
        return &atlas_;
    }
    // Realistic vegetation (src/ScreamerVegetation.cpp): VEG1 chunk of the .scrm (tools/veg_export.py).
    const VegetationData* Vegetation() const { return vegetation_.Empty() ? nullptr : &vegetation_; }
    // Road surfaces (src/Surfaces.h): SURF chunk of the .scrm (tools/surfaces.py); nullptr without
    // one. Loaded and logged only (feat/physics-data): the vehicle model is the next step.
    const SurfaceData* Surfaces() const { return surfaces_.Empty() ? nullptr : &surfaces_; }
    // Before the first Update: true keeps the classic plants (vegetation3d) and drops the realistic
    // data; false cuts the classic plants off the track draw (the renderer draws the new trees).
    void UseClassicVegetation(bool classic);
    bool UseLowDetail();
    // --check-veg: headless checks and statistics along the race (no device). Returns 0 if OK.
    int CheckVegetation(float aspect, double seconds, double step, const std::string& pathCsv = std::string(),
                        float renderHeight = 1600.0f);
    DirectX::XMFLOAT3 FogColor() const override { return fog_; }
    DirectX::XMFLOAT3 SkyTop() const override { return skyTop_; }
    float FogDensity() const override { return 0.0008f; }
    uint32_t SkyRow() const override { return skyRow_; }
    // Car lamps of this frame in world space (lighting / weather: light list, glows, spray).
    const std::vector<CarLamp>* Lamps() const override { return &lamps_; }
    // The cars the crowd cheers for (Scene.hlsl CrowdPose): every car, simulation order.
    const std::vector<DirectX::XMFLOAT3>* CrowdCars() const override { return &carPositions_; }
    // Lighting / weather, set by main from the Environment: headlights and tail lights switched
    // on (0..1), tail light level relative to braking. LampCarPose: chassis position, forward
    // and up directions of car k from the simulation (checks of the lamps, --sim-only).
    float lampsOn_ = 0.0f;
    float tailLevel_ = 0.3f;
    void LampCarPose(size_t k, DirectX::XMFLOAT3& pos, DirectX::XMFLOAT3& fwd, DirectX::XMFLOAT3& up) const;
    // Road wetness 0..1 (Environment wetness: rain wets the road over time, it dries after; 0 =
    // dry, the original driving). The AI cars drive with grip mu = 1 - wetness (1 - wetGrip):
    // corner speeds ~ sqrt(mu), earlier braking with less deceleration, less traction, more
    // slip and drift, wider gaps. The same value feeds the effects and the reflections.
    void SetWetness(float wetness, float wetGrip = 0.75f)
    {
        wetness_ = wetness < 0.0f ? 0.0f : (wetness > 1.0f ? 1.0f : wetness);
        wetGrip_ = wetGrip;
    }
    float Wetness() const { return wetness_; }
    float GripScale() const { return 1.0f - wetness_ * (1.0f - wetGrip_); }
    // Fog banks now (Environment): an AI car with a bank at it or within 50 m ahead on its line
    // drives no faster than it can see (FogVisibilitySpeed of 3 / density); outside the banks its
    // target speed is exactly what it was (no bank density: the limit is not applied).
    void SetFogBanks(const FogBankSet& banks, uint32_t count, float baseDensity, float caution)
    {
        fogBanks_ = banks;
        fogBankCount_ = count;
        fogBase_ = baseDensity;
        bankCaution_ = caution;
    }
    uint64_t BankLimitedSteps() const { return bankLimitedSteps_; } // car steps the visibility slowed
    // Driving state of car k (wet driving checks, --sim-only).
    struct DriveState
    {
        float s, v, aLong, slip, lateral, lapLength;
        bool braking;
    };
    DriveState CarDrive(size_t k) const;
    bool BackfaceCulling() const override { return true; }
    bool Unlit() const override { return true; }
    // The HD pack; or, without one, the terrain blend descriptors alone (rgba empty).
    const HdTexturePack* HdTextures() const override { return hd_.rgba.empty() && hd_.rects.empty() ? nullptr : &hd_; }
    // Terrain blend (src/TerrainBlend.h): the BLND layers of the track (empty: none).
    const std::vector<BlendLayer>& BlendLayers() const { return blendLayers_; }
    // Car damage (src/Damage.*, src/ScreamerDamage.cpp): dents, broken parts, debris, smoke.
    const DeformSet* Deformations() const override;
    const CarDamage& Damage() const { return damage_; }
    // --no-damage (original meshes), --damage-test (scripted impacts), --damage-dump DIR (PLY, stats).
    void ConfigureDamage(bool enabled, bool test, const std::wstring& dumpDir);
    void RepairDamage();  // Backspace
    void FinishDamage();  // end of the run: cost statistics, final dumps
    // Draws after the cars' own: the flying debris pool (world space, hidden when unused).
    size_t DebrisDrawStart() const { return debrisDrawStart_ ? debrisDrawStart_ : draws_.size(); }
    // Jet scorch (src/ScreamerScorch.cpp, src/DamageHeat.cpp): the Bullet's jet chars the paint and
    // smokes the glass of the cars close behind it (part of the damage: off with --no-damage).
    // --no-scorch: off; --scorch-test: the Bullet ahead of the grid at full thrust from a standing
    // start, the followed car held right behind it for the first 7 s (AI race only). Before Update.
    void ConfigureScorch(bool enabled, bool test);
    std::string ScorchSummary() const; // statistics per car over the run (logged by FinishDamage)
    double repairAt_ = -1.0;           // --repair-at T: RepairDamage once at T seconds (as Backspace)
    // Environment damage (src/EnvDamage.*, src/ScreamerEnvDamage.cpp): marks on walls, bent rails,
    // chipped concrete, leaning fences and posts, trampled grass and mud. --no-env-damage,
    // --env-damage-test (scripted: a scrape along a wall, a hard hit into a guard rail, a car over
    // grass), --env-damage-dump DIR (patch PLYs, trample previews, report), --grass-recover S.
    const EnvDamageView* EnvDamage() const override;
    const EnvironmentDamage& EnvironmentDamageState() const { return env_; }
    void ConfigureEnvDamage(bool enabled, bool test, const std::wstring& dumpDir, float recoverSeconds, bool verbose);
    void ResetEnvironment(); // Shift+Backspace; also when the race restarts (time goes back)
    void FinishEnvDamage();  // end of the run: statistics, test checks, final dumps
    int EnvDamageExitCode() const { return envTestFailed_ ? 1 : 0; }
    // --env-view rail|scrape|grass|concrete|fence|post|impact: with --env-damage-test, the camera parked
    // at that test site, looking at the wall or the verge from the road (screenshots, videos).
    std::string envView_;

    bool CarInTunnel(size_t k) const { return k < cars_.size() && cars_[k].inTunnel; }
    const std::vector<S1SceneryObject>& SceneryObjects() const { return scenery_; }
    // The classic driver resolves its own impacts outside the scene's impulse solver.
    const std::vector<ContactEvent>& ClassicImpacts() const { return mirrorContacts_; }
    const CarTelemetry& Telemetry() const { return telemetry_; }
    // Generic smoke sources of this frame (e.g. engine smoke); tyre smoke comes from Tyres().
    const std::vector<SmokeEmitter>& Emitters() const { return emitters_; }
    // Contact patches of every tyre this frame (tyre smoke, dust and skid marks), and the track mesh
    // (ground queries of the effects).
    const std::vector<TyreContact>& Tyres() const { return tyres_; }
    const MeshRange& TrackMesh() const { return track_; }
    // Jet thrusters of this frame (flame), and the racing lines (the effects tell the paved
    // surfaces the cars drive on from the off-road ground).
    const std::vector<ThrusterState>& Thrusters() const { return thrusters_; }
    size_t RacingLineCount() const { return paths_.size(); }
    const std::vector<DirectX::XMFLOAT3>& RacingLine(size_t i) const { return paths_[i].points; }
    // Racing line of the followed car (x, z in metres) and the cars' positions, for a map.
    const std::vector<DirectX::XMFLOAT3>& MapLine() const { return paths_[0].points; }
    const std::vector<DirectX::XMFLOAT3>& CarPositions() const { return carPositions_; }
    // The cars' velocities of the last Update (m/s), and a camera placed from outside after it (the original S1
    // attract cameras, src/S1Attract.h): the next Update computes its own again.
    const std::vector<DirectX::XMFLOAT3>& CarVelocities() const { return carVel_; }
    void SetCamera(const CameraState& c)
    {
        camera_ = c;
        RefreshSceneryVisibility();
    }
    // Contacts (car-car, car-wall) collected during the last Update(), all simulation steps:
    // one per car per contact per step (src/Contacts.h).
    const std::vector<ContactEvent>& Contacts() const { return contacts_; }
    // --physics-trace FILE: every Update() appends the poses as drawn and their measured contact
    // with the world (tyres vs road, bodies vs bodies and walls) to FILE (src/PhysicsTrace.cpp).
    void OpenTrace(const std::wstring& path, bool displayWheels = false, int renderFrames = 0, bool exclusive = false);
    void TraceSurfaceEntries() { world_.TraceSurfaceEntries(); } // before loading the track
    bool OpenWheelSurfaceTrace(const std::wstring& path);
    bool FinishWheelSurfaceTrace();
    SceneCounters TimingCounters() const;
    // --physics-legacy (set before Load): the collision branch's first round, for before / after
    // comparisons: chassis on a rigid road plane with the wheels fixed to it, lateral moves without
    // heading, racing lines as exported.
    bool physicsLegacy_ = false;
    // --original-anim (set before Load): use the original waterfall faces and stepped scenery keys.
    bool originalAnim_ = false;
    // Animated textures of the track (tools/flipbook.py tables in the atlas), by frame-0 key.
    std::unordered_map<uint64_t, FlipbookTable> flipbooks_;
    // Where a tyre touches the road this frame (src/ScreamerSuspension.cpp): height of the bottom
    // of the tyre over the chassis frame (model y; 0 on a flat road, up on a kerb), for tyre
    // effects (contact patch, skid marks). wheel = index in the car model's wheels (tyre or hub).
    float TyreContactHeight(size_t car, size_t wheel) const;
    // Drawn body vs chassis (--sim-only check, every car, every frame): the body's pivot point
    // (kPivotHeight over the model origin, where the lean and the springs turn it) as drawn,
    // against the same point of the body at rest on the chassis frame (flat road). In normal
    // driving that is the suspension's heave, a few cm (up to the droop over a crest); a body
    // drawn metres off its car (round 2: LLRL / LLRR) fails the check.
    struct BodyCheck
    {
        float maxM = 0.0f;   // largest distance (m)
        size_t car = 0;      // where and when
        double at = 0.0;
        uint64_t over = 0;   // car-frames beyond kBodyCheckLimit
        uint64_t samples = 0;
        double sumM = 0.0;
    };
    static constexpr float kBodyCheckLimit = 0.25f; // the travel (droop 0.12 m, bump 0.08 m) and 5 cm
    const BodyCheck& GetBodyCheck() const { return bodyCheck_; }
    // Orbit camera around the followed car: radius and height (m); --orbit R H (low: wheel close-ups).
    float orbitRadius_ = 5.8f, orbitHeight_ = 1.7f;
    // HD sky panorama: the file (--sky-hd, else <track>_skyhd.png next to the track); missing:
    // none (the painted sky, sampled bicubically with procedural cloud detail).
    bool LoadSkyHd(const std::wstring& path);
    const std::vector<uint8_t>* SkyHd(UINT& width, UINT& height) const override
    {
        width = skyHdW_;
        height = skyHdH_;
        return skyHd_.empty() ? nullptr : &skyHd_;
    }
    // Chase, orbit and trackside views turned up by this many degrees about the eye (--camera-pitch:
    // the sky, sun, moon and stars in shots and videos).
    float cameraPitch_ = 0.0f;
    // --camera-fix (shots and videos of a place, e.g. the waterfalls): the eye and target in track
    // metres, the eye moving to fixedEye2_ over fixedTravel_ seconds of the run (0 = still).
    bool fixedCamera_ = false;
    DirectX::XMFLOAT3 fixedEye_ = {}, fixedTarget_ = {}, fixedEye2_ = {};
    float fixedTravel_ = 0.0f;
    double fixedStart_ = -1.0;

    // Course mode (CourseScene, coast to coast): car k follows an open racing line built by
    // the course (world coordinates, ~1 m spacing); its distance moves by -shift so that it
    // stays where it is. A speed cap brakes a car to a stop (finish, time out).
    void SetCarLine(size_t car, const std::vector<DirectX::XMFLOAT3>& points, const std::vector<float>& bank,
                    float shift);
    float CarDistance(size_t car) const { return cars_[car].s; }
    void SetCarDistance(size_t car, float s) { cars_[car].s = s; }
    float CarSpeed(size_t car) const { return cars_[car].v; }
    float CarLoad(size_t car) const { return cars_[car].throttle; }
    float CarProgress(size_t car) const
    {
        const auto path = cars_[car].path;
        return path < paths_.size() ? cars_[car].s / std::max(1.0f, paths_[path].length) : 0.0f;
    }
    void SetCarSpeedCap(size_t car, float vMax) { cars_[car].cap = vMax; }
    void ApplyDriveState(size_t car, const ::DriveState& state, float s, float dt);
    size_t CarCount() const { return cars_.size(); }
    const std::vector<size_t>& CarDrawStarts() const { return carDrawStart_; } // body draw of each car
    void SetTelemetryPosition(int position) { telemetry_.position = position; } // along the course, not a lap
    // Course mode: the cars scene is loaded from the first leg, whose track is drawn from a
    // stage slot. Drops this scene's own track (vertices, indices) and keeps only the HD
    // rectangles the cars use, so the cars' slot holds the cars alone. Returns bytes freed.
    size_t KeepCarsOnly();
    // Course mode (feat/physics round 2 x feat/coast-to-coast): the collision world of one leg in
    // its own frame (its track mesh, its racing lines as open polylines), built on a loader
    // thread; and the cars' collision world made of the legs loaded now, each placed in the world,
    // with the room along every car's line measured again: made from a snapshot of the lines on
    // the main thread (MakeCollisionJob), merged and measured on a worker thread (RunCollisionJob
    // touches only the job: 27-254 ms), installed on the main thread (InstallCollisionJob: the
    // lines rebuilt meanwhile are measured again there; returns how many).
    static void BuildLegCollision(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                                  const std::vector<uint8_t>& atlas, UINT atlasH,
                                  const std::vector<std::vector<DirectX::XMFLOAT3>>& lines, CollisionWorld& world);
    // Fixture lights of a track or course leg (<scrm stem>_lights.bin: tunnel fixtures, street
    // lamps, floodlights; kinds[4] counts them by kind when given) and the ones lit this frame
    // (feat/street-lamps; ScreamerScene.cpp).
    static std::vector<CarLamp> ReadFixtureLights(const std::wstring& scrmPath, uint32_t kinds[4] = nullptr);
    static void PickFixtureLights(const std::vector<CarLamp>& all, const CameraState& cam, size_t count,
                                  uint32_t base, std::vector<CarLamp>& out, size_t pools = 0, uint32_t poolCar = 0);
    static constexpr float kFixtureFocus = 12.0f; // m ahead of the camera: the point they are nearest to
    struct CollisionJob;
    using CollisionPart = std::pair<std::shared_ptr<const CollisionWorld>, DirectX::XMFLOAT4X4>;
    std::unique_ptr<CollisionJob> MakeCollisionJob(std::vector<CollisionPart> parts) const;
    static void RunCollisionJob(CollisionJob& job);
    size_t InstallCollisionJob(CollisionJob& job);
    const CollisionWorld::Stats& CollisionStats() const { return world_.GetStats(); }
    // Course mode: which cars drive where the collision world is (a leg placed in the player's
    // world). A car on a leg reached by another route lies in its own frame (legs with two parents
    // are placed differently per route, km apart): no walls, road faces or tyre surfaces of the
    // loaded legs for it, its racing line's plane instead. Empty = every car (tracks).
    void SetCarsInWorld(const std::vector<uint8_t>& inWorld);
    bool CarInWorld(size_t k) const { return k >= inWorld_.size() || inWorld_[k] != 0; }
    // Knock-over props (src/KnockProps.h, ScreamerKnockProps.cpp; the classic races, src/Race.cpp):
    // made from the track mesh before the first Update (the renderer takes the buffers after it);
    // the collision world is built again without them. Returns how many.
    size_t BuildKnockProps(const std::vector<KnockPropSource>& sources, std::vector<std::string>* skipped);
    bool dashboardFree_ = false;
    bool SelectCourseProps(unsigned choice) { return SelectS1PropSet(courseProps_, choice); }
    bool BuildCourseProps(uint32_t layout);
    uint32_t PropLayout() const { return propLayout_; }
    uint32_t TakePropCues()
    {
        const auto count = propCues_;
        propCues_ = 0;
        return count;
    }
    float SpecialSeconds(size_t file) const { return file < courseProps_.seconds.size() ? courseProps_.seconds[file] : 0; }
    const std::vector<S1PropGate>& CourseGates() const { return courseProps_.gates; }
    bool MatchesProps(const S1ReplayHeader& h) const
    {
        return h.MatchesProps(propLayout_, knock_.Count(), propLayout_ ? s1replay::PropSignature(knock_, propLayout_) : 0);
    }
    const KnockProps& Knock() const { return knock_; }
    // Car `car` tipped prop i over (towards dirX, dirZ, plan; at `speed` m/s).
    void KnockProp(size_t i, float dirX, float dirZ, float speed, size_t car);

    // Which model axis is the car's front: -1 = -Z (verified: sloping nose at -Z, rear wing at
    // +Z in AUTO01's side profile). --flip-cars negates it for debugging.
    float carFacing_ = -1.0f;
    size_t followCar_ = 0;       // car the camera and the HUD follow
    bool logLamps_ = false;      // log brake-light changes of the followed car (--verbose)
    bool debugCarsOnly_ = false; // hide the track (model inspection)
    bool crashTest_ = false;     // --crash-test: scripted collisions on the start straight
    bool logContacts_ = false;   // log every impact (--verbose)

    // Contributed content packs (.scpk, src/ContentPack.cpp). A track pack replaces the track
    // and racing lines of Load(), or stands alone without game data; car packs join the
    // original cars (first slots) or replace them (packCarsOnly). With no car pack given and
    // no original track, the car packs in ../cars/ next to the track pack are used.
    bool LoadPacks(const std::wstring& trackPack, const std::vector<std::wstring>& carPacks, bool packCarsOnly);
    const PackTextureArray* PackTextures() const override { return packTextures_.layers ? &packTextures_ : nullptr; }

    // Front end (src/Frontend.*). Before Load: at most this many cars (0 = one per racing line, up
    // to 10; --opponents N gives N + 1). After Load and LoadPacks, before LoadCockpits and the
    // first Update: car slot 0 takes model m (--player-car m): models 0 and m swap places, so the
    // player starts from the pole with the chosen car; OriginalModel gives a slot's model in the
    // .scrm (records, results). SetLaps: the race distance (HUD, the player's race).
    size_t maxCars_ = 0;
    bool PutModelFirst(size_t m);
    // The same for another place of the model list (S1-072 increment 4b: the player of Screamer 1's NORMAL GAME starts
    // behind the opponents, in the last grid slot, whose model is that slot's index modulo the models): model m takes
    // place i (models i and m swap). PutModelFirst(m) is PutModelAt(0, m).
    bool PutModelAt(size_t i, size_t m);
    bool TryS1RivalGrid(size_t playerSlot, size_t playerModel, char difficulty, bool manual = false);
    bool SetS1Pace(const ClassicDriveData& data, size_t difficulty, size_t playerSlot, bool overdrive = false);
    size_t OriginalModel(size_t car) const;
    bool HasDashboard() const;
    bool UsingS2Instruments() const { return s2Instruments_; }
    int CockpitMirrors(MirrorTargets* targets = nullptr) const;
    MirrorInset PreviewMirror(const MirrorTarget& target, float aspect) const;
    CockpitAdjustment cockpitView_;
    bool SelectGridPaint(const std::wstring& track, size_t manualPlayer);
    bool SelectGhostPaint(const std::wstring& track, size_t model, bool manual);
    size_t ModelCount() const { return models_.size(); }
    void SetLaps(int laps) { telemetry_.laps = laps > 0 ? laps : telemetry_.laps; }
    float orbitSpeed_ = 0.45f; // orbit camera, rad/s (--orbit-speed; the menu backdrop turns slowly)
    // Ghost car of the time trial (src/Ghost.*, src/Race.cpp): before the first Update, draws of
    // car model m (body, wheels, glass) after the cars' own, hidden until placed. The original
    // attack draws solid bodywork. The modern trial uses dithered coverage. CarPoseDraws: the draws of
    // car k in the same order (the recorder reads their world matrices). PlaceGhost: the ghost
    // drawn at these worlds (nullptr: hidden); cut: no motion vectors from the last pose.
    enum class GhostStyle { TimeTrial, S1Attack };
    void ConfigureGhost(size_t model, GhostStyle style = GhostStyle::TimeTrial)
    {
        ghostModel_ = int(model);
        ghostStyle_ = style;
    }
    void CarPoseDraws(size_t car, std::vector<size_t>& out) const;
    void PlaceGhost(const std::vector<DirectX::XMFLOAT4X4>* worlds, bool cut);
    void UsePlayerGhost(); // Time Attack kept the just-finished run
    size_t GhostDrawCount() const { return ghostDrawCount_; }
    size_t GhostDrawStart() const { return ghostDrawStart_; }
    // The place in the model list of the .scrm's model m after PutModelAt's swaps (S1 TIME ATTACK's ghost, increment 7a: the
    // car its run was driven with).
    size_t ModelIndexOf(size_t m) const
    {
        for (size_t i = 0; i < modelOrder_.size(); ++i)
            if (modelOrder_[i] == m) return i;
        return m;
    }

    // Player / network cars (src/Race.cpp): onStep is called at the start of every fixed
    // simulation step (before the AI and the contact substeps), onReset after the simulation
    // was reset to the start (before the grid check), onExternalContact with the contact
    // solver's response for a car driven from outside (world space: push in m, velocity change
    // in m/s, yaw-rate change in rad/s); without it the response of such a car is dropped.
    std::function<void(float dt)> onStep;
    std::function<void()> onReset;
    // A free-driving match uses the same chassis and collision passes, with
    // neither racing-line input nor classic progress and lap decisions.
    std::function<void(float dt, size_t first)> onMatchContacts;
    std::function<void(CameraMode)> onMatchCamera;
    std::function<void(size_t car, const DirectX::XMFLOAT3& push, const DirectX::XMFLOAT3& dVel, float dYawRate)>
        onExternalContact;
    // The followed car's gauges from its driver's own model (the classic S1 model: its speed readout,
    // gear and revs), applied over the telemetry computed from its speed; none = unchanged.
    std::function<void(size_t car, CarTelemetry& telemetry)> onTelemetry;
    std::function<void(size_t car, CockpitInput& input)> onCockpit; // live player gauges, including neutral revs
    bool hideThrusterLamps_ = false; // the effects draw a flame instead of the lit exhaust frame

    // Screamer 1's replay (S1-072 increment 6, src/S1Replay.h, src/ScreamerReplay.cpp). CaptureReplay, after an Update: this
    // frame as drawn (every car's chassis, body on its springs, wheels, lamps; the update's contacts; the knock-over props
    // that moved) appended to a recording at the race clock `clock`. ShowReplay: the following Updates draw the recording
    // at `clock` (its frames interpolated between two recorded ones; exactly a recorded frame's when the clock is one)
    // instead of simulating; the damage, the environment's marks and the effects take the recorded contacts and the
    // replayed cars as they took the race's. A clock before the last one shown starts the replay over (the cars' damage,
    // the environment and the props as at the start). nullptr: the simulation again.
    void CaptureReplay(S1Replay& out, double clock, double sceneTime);
    void ShowReplay(const S1Replay* replay, double clock);
    bool Replaying() const { return replay_ != nullptr; }

private:
    friend struct PackLoader; // src/ContentPack.cpp
    PackTextureArray packTextures_;

    struct Path
    {
        std::vector<DirectX::XMFLOAT3> points;
        std::vector<float> bank; // rad per point, + = right side lower (format v5; 0 for v4)
        std::vector<float> dist; // cumulative, points.size() + 1 entries (closed loop)
        float length = 0.0f;
        // Room to the walls left and right of the line (m, along the banked road), every
        // kRoomStep metres; the AI keeps its lateral offset inside it.
        std::vector<float> roomLeft, roomRight;
    };
    struct PathFrame
    {
        DirectX::XMFLOAT3 pos;
        DirectX::XMFLOAT3 fwd;     // 3D tangent (follows slopes)
        DirectX::XMFLOAT3 fwdFlat; // horizontal, smoothed (camera)
        float bank = 0.0f;         // road bank under the line, + = right side lower
    };
    struct Wheel
    {
        MeshRange mesh;
        DirectX::XMFLOAT3 offset; // wheel centre in model coordinates (metres)
        float treadCentre = 0.0f, treadWidth = 0.0f; // tyre tread across the axle, from the mesh (m)
        float radius = 0.4f;
        bool front = false;
        bool spins = false; // hub disc (kind 3) rotates; the tyre (kind 2) only steers
        bool smoke = false; // whole wheel of a content pack: also the tyre smoke source
    };
    // Lit area of a lamp in model coordinates (found on the textures at load, FindLamps).
    struct LampSpot
    {
        DirectX::XMFLOAT3 pos;  // centre on the body surface
        DirectX::XMFLOAT3 axis; // direction the lamp shines (unit)
        float size = 0.1f;      // radius of the lit area (m)
        LampLens lens = LampLens::Standard;
    };
    struct CarModel
    {
        DirectX::XMFLOAT4 cabin = {0.0f, 0.0f, 0.0f, 0.0f}; // DrawItem::cabin, from the glass faces
        CabinSeat seat = CabinSeat::Side;
        CockpitModel drivingView; // fitted from this S2 body's glazing, follows grid swaps
        float cowlZ = 0.0f;
        bool alternate = false; // original second paint on this slot
        MeshRange glass; // glass faces of the body (a draw of their own: blended over the cockpit)
        MeshRange body;
        // The whole shell, body then glass (the glass range follows the body's in the index
        // buffer, also after damage tessellation). The draws use body and glass apart.
        MeshRange Shell() const { return MeshRange{body.indexStart, body.indexCount + glass.indexCount}; }
        MeshRange contactShell; // Optional rigid shell. Never rendered or damaged.
        std::vector<LampSpot> heads; // headlights (left, right), painted on the nose
        std::vector<LampSpot> rears; // lit lamp part (brake lights / exhaust), left and right
        std::vector<Wheel> wheels;
        MeshRange lamps;     // lit lamp faces (drawn over the body while they are on)
        uint32_t lampKind = 0; // 4 = brake lights, 5 = exhaust glow (on when accelerating hard)
        float wheelbase = 2.8f;
        bool flushFront = false; // Render the paired wheels at the revised front lip.
        bool finishCandidate = false; // original model slot and supported shell revision
        bool reconstructed = false; // Physical wheelhouses; acceleration lean belongs to the suspension.
        std::vector<DirectX::XMFLOAT3> collisionPoints; // Unique shell positions for the actual sprung-body bounds.
        // Collision footprint in model coordinates (body and wheels): box centre (x, z), half
        // extents, roof height; wheel contact points for the road surface; mass properties.
        float boxX = 0.0f, boxZ = 0.0f, halfW = 0.95f, halfL = 2.2f, roof = 1.2f;
        float wheelX = 0.85f, wheelFrontZ = -1.7f, wheelRearZ = 1.8f;
        float mass = 1200.0f, inertia = 2200.0f;
    };
    struct CarState
    {
        float s = 0.0f;      // distance along the racing line (m)
        float v = 0.0f;      // speed (m/s)
        float aLong = 0.0f;  // longitudinal acceleration (m/s^2)
        float slip = 0.0f;   // body slip angle (rad), + = nose into a right-hand turn
        float roll = 0.0f;   // rad
        float pitch = 0.0f;  // rad
        float steer = 0.0f;  // rad
        float spinFront = 0.0f, spinRear = 0.0f; // wheel rotation (rad)
        float wheelspin = 0.0f;                  // extra rear wheel rate (rad/s)
        float lateral = 0.0f;                    // offset from the racing line (m), + = right
        float topSpeed = 60.0f, grip = 22.0f;    // per-car tuning
        size_t marker = 0;                      // last S1 opponent marker reached
        float pace = 1.0f;                       // acceleration factor (the classic race's difficulty file)
        float cap = 1e9f;                        // speed cap (course mode), m/s
        bool inTunnel = false;                  // computed per pose, independent of lap progress
        float RunningLights(float outdoor) const { return inTunnel ? 1.0f : outdoor; }
        bool braking = false, thrust = false;   // lamp states (with hysteresis)
        float brakeHold = 0.0f;                 // brake lights stay on at least this long (s)
        bool banked = false;                    // on a banked section (log only)
        StepContactSources stepSources;
        float throttle = 0.0f;                  // 0..1 power demand, smoothed (thruster flame)
        // World frame of the chassis (model origin on the road surface; fwd = nose direction
        // with slip and yaw; up = road normal under the wheels).
        DirectX::XMFLOAT3 pos = {}, fwd = {0, 0, 1}, right = {1, 0, 0}, up = {0, 1, 0};
        // Contacts: racing line followed, sideways velocity and heading deviation they cause
        // (the driver brings both back), motion over the last substep (contact velocities).
        size_t path = 0;
        float latVel = 0.0f;                  // m/s, + = right
        float yawOfs = 0.0f, yawRate = 0.0f;  // rad, rad/s, + = nose to the right
        float scriptUntil = 0.0f;             // crash test: no driver input before this time (s)
        DirectX::XMFLOAT3 prevBase = {};
        float prevYaw = 0.0f;
        // Driven from outside (player or network car, src/Race.cpp): Step() and PlaceCar() leave
        // it alone; its driver sets pos, rot and the chassis axes fwd / right / up (from rot),
        // and the velocity and yaw rate the contact pass uses (it moves once per fixed step, not
        // per substep); s = progress x path length. Contact responses go to onExternalContact.
        bool external = false;
        bool finished = false; // a classified Destruction circuit car leaves the field
        // Its driver resolves its contacts itself (the classic S1 model, src/Race.cpp): in the
        // contact pass it is an obstacle (CarBody::obstacle: the other cars give way to it, the
        // walls only push its drawn box back, no impulses), and its suspension rests the wheels on
        // the road within a kerb's height of their travel of the chassis the driver placed
        // (ScreamerSuspension.cpp).
        bool ownContacts = false;
        bool thrown = false; // its driver throws the whole car this step (DriveState::thrown)
        DirectX::XMFLOAT4 rot = {0, 0, 0, 1};
        DirectX::XMFLOAT3 extVel = {};
        float extYawRate = 0.0f;
    };

    static PathFrame SamplePath(const Path& p, float distance);
    static float Curvature(const Path& p, float distance); // 1/m, + = right-hand turn
    void ResetSimulation();
    void Step(float dt);
    // Collisions (CollisionWorld, CarCollision): one fixed step = AI step + contact pass, in
    // substeps short enough that nothing tunnels.
    void BuildCollision();
    void Advance(float dt);
    void PlaceCar(size_t k);                         // chassis frame from s / lateral / yaw + road surface
    CollisionWorld::Box CarBox(size_t k) const;      // footprint box from the chassis frame
    void Collide(float dt);
    bool SettleContactPoses();
    void ApplyContactResponse(size_t k, const CarBody& response);
    // A contact resolved outside the contact pass (the classic S1 model's car contacts,
    // src/Race.cpp) moves an AI car: push (x, z, m) mapped onto its racing-line state as the
    // contact pass maps its own, its speed scaled, its heading kicked (rad, + = nose right).
    void NudgeCar(size_t k, const DirectX::XMFLOAT2& push, float speedFactor, float yawKick);
    // The AI cars against the standing props (a knock: speed x KnockProps::kKeep), the falling
    // props under gravity, the lights of the fallen street lamps off.
    void StepKnockProps(float dt);
    void UpdateKnockLights();
    void LateralRoom(const Path& p, float s, float ahead, float halfW, float& lo, float& hi) const;
    // Room tables of a line from a collision world, up to `height` over the road (roof + 5 cm).
    static size_t MeasureRoom(const CollisionWorld& world, Path& p, float height, float tight);
    struct Manners
    {
        float lateral = 0.0f; // lateral offset the driver aims for (m)
        float vMax = 1e9f;    // speed limit from the cars ahead (m/s)
        bool crowded = false; // cars around or walls off the line: quicker reactions
        float roomLo = -1e9f, roomHi = 1e9f; // offsets the walls leave for this car (m)
    };
    Manners RacingManners(size_t k, const DirectX::XMFLOAT3* lineFwd, const DirectX::XMFLOAT3* lineRight) const;
    void SetupCrashTest();
    void ResetCollisions();
    void SettleContact(CarState& c, float dt, bool driven);
    static std::string ContactSummary(const uint32_t (&n)[4]);
    double Ms(int64_t ticks) const;
    void LogLapContacts();

    std::vector<Vertex> vertices_;
    std::vector<uint32_t> indices_;
    std::vector<DrawItem> draws_;
    std::vector<uint8_t> atlas_;
    bool LoadScenery(const std::wstring& scrmPath);
    void UpdateScenery(double t);
    std::vector<S1SceneryObject> scenery_;
    std::vector<S1PoseBlock> sceneryPoses_;
    size_t sceneryDrawStart_ = 0;
    uint32_t sceneryTrackStart_ = 0; // the original track, before any replacement pack
    double scenerySeconds_ = -1.0;
    int sceneryDetail_ = 2;
    std::unique_ptr<std::FILE, decltype(&std::fclose)> sceneryLog_{nullptr, &std::fclose};
    HdTexturePack hd_;
    void LoadHdPack(const std::wstring& scrmPath);
    std::unordered_map<uint64_t, uint32_t> hdIndex_; // material (texBase << 32 | texSize) -> HD index + 1
    std::vector<BlendLayer> blendLayers_;            // terrain blend (BLND chunk)
    void SetupTerrainBlend(const uint8_t* chunks, size_t size);
    void SmoothNormals(const MeshRange& a, const MeshRange& b); // car body + lamps (reflections)
    void MeasureTreads(CarModel& m); // tyre tread across the axle (effects: contact patch, skid width)
    // Cockpits (tools/cockpit3d.py): parts, per-car animation, draws (glass, then the parts).
    void UpdateCockpits(double t, CameraMode cameraMode);
    Cockpits cockpits_;
    bool s2Instruments_ = false;
    size_t cockpitStart_ = 0, cockpitVertices_ = 0;
    size_t manualSlot_ = SIZE_MAX;
    MeshRange stockBody_{}, ghostBody_{};
    std::unordered_map<size_t, CockpitModel> manualInteriors_;
    std::vector<CockpitAnim> cockpitAnim_;
    std::vector<size_t> glassDraw_; // per car: its glass draw; the cockpit parts follow it
    RainInfo rainInfo_;
    double cockpitTime_ = -1.0;
    CockpitDebug cockpitDebug_;
    CockpitLight cockpitLight_; // the interior car's instrument light (lighting-weather's b2 list)
    uint32_t cockpitLightCar_ = 0;
    // Velocity of each car this update (car loop) and at the cockpits' last update: the lateral
    // acceleration felt in the car (head, lean) from the physics' motion.
    std::vector<DirectX::XMFLOAT3> carVel_, cockpitPrevVel_;
    UINT atlasW_ = 0, atlasH_ = 0, trackAtlasH_ = 0;
    uint32_t skyRow_ = 0;
    DirectX::XMFLOAT3 fog_ = {};
    DirectX::XMFLOAT3 skyTop_ = {};
    // Car lamps (lighting / weather): lit areas found on the textures at load, world lamps of
    // the frame.
    void FindLamps(CarModel& m) const;
    TunnelLighting tunnels_;
    bool CoveredRoad(const DirectX::XMFLOAT3& p) const;
    void UpdateLamps();
    std::vector<CarLamp> lamps_;
    // Tunnel light fixtures (feat/props3d: tools/props3d.py write_lights, <track>_lights.bin):
    // every lit fixture of the track; the nearest to the camera join lamps_ each frame.
    void LoadFixtureLights(const std::wstring& scrmPath);
    std::vector<CarLamp> fixtureLights_;
    std::vector<CarLamp> fixtureAll_;   // with knock-over props: every fixture light (fixtureLights_: those lit)
    std::vector<int32_t> fixtureProp_;  // the prop each one belongs to (-1: none)
    KnockProps knock_;
    S1Props courseProps_;
    uint32_t propLayout_ = 0;
    uint32_t propCues_ = 0;
    size_t knockDrawStart_ = 0;         // the props' draws (after the cars' and the ghost's)
    bool knockDrawn_ = false;
    static constexpr uint32_t kTunnelFixtureGroups = 2000; // "car" ids of the fixture pairs
    static constexpr size_t kTunnelFixturesLit = 4;        // nearest fixtures with a real light
    static constexpr float kTunnelFixtureReach = 160.0f;   // m: none farther from the camera
    static constexpr size_t kPoolFixtures = 24;            // more fixtures as unshadowed pools
    float wetness_ = 0.0f, wetGrip_ = 0.75f; // wet driving (SetWetness)
    std::vector<uint8_t> skyHd_;             // HD sky panorama (LoadSkyHd)
    UINT skyHdW_ = 0, skyHdH_ = 0;
    FogBankSet fogBanks_ = {};               // fog banks (SetFogBanks)
    uint32_t fogBankCount_ = 0;
    float fogBase_ = 0.0f, bankCaution_ = 1.0f;
    uint64_t bankLimitedSteps_ = 0;

    MeshRange track_;
    MeshRange obstaclePreview_{}; // Optional S2 placement review, outside the track and contact ranges.
    S1DetailLayout lowLayout_;
    MeshRange lowTrack_;
    std::vector<DrawItem> lowExtras_;
    std::vector<CarModel> models_;
    S1RivalPace rivalPace_;
    size_t rivalPlayer_ = SIZE_MAX;
    std::vector<float> gridStagger_;
    std::vector<Path> paths_;
    std::vector<uint64_t> pathVersions_; // course mode: bumped by SetCarLine (collision jobs)
    std::vector<CarState> cars_;
    std::vector<size_t> carDrawStart_; // first draw (body) of each car; wheels follow
    size_t carDrawsEnd_ = 0;           // end of the cars' draws (the ghost, then the debris pool follow)
    std::vector<size_t> modelOrder_;   // grid model index -> original index in the .scrm
    void RefreshCarContacts(size_t swappedA = SIZE_MAX, size_t swappedB = SIZE_MAX);
    int ghostModel_ = -1;              // ConfigureGhost
    GhostStyle ghostStyle_ = GhostStyle::TimeTrial;
    size_t ghostDrawStart_ = 0, ghostDrawCount_ = 0;
    std::vector<DrawItem> playerGhost_; // undamaged player mesh and finish, saved before damage preparation
    // Post-processing: kDrawCameraCar on the camera car's draws (chase, interior, orbit views);
    // the chase camera's speed FOV (eased share 0..1, time of the last update).
    void MarkCameraCar(CameraMode cameraMode);
    int cameraCarLogged_ = -2;
    float speedFovShare_ = 0.0f;
    double speedFovTime_ = -1.0;
    void LoadVegetation(const uint8_t* data, size_t size, size_t& used);
    VegetationData vegetation_; // realistic vegetation (empty: none, or --veg-classic)
    void LoadSurfaces(const uint8_t* data, size_t size, size_t& used);
    SurfaceData surfaces_; // road surfaces (SURF chunk; empty: none)

    double simTime_ = -1.0;
    float lapStart_ = 0.0f;
    int lastLap_ = 1;
    CarTelemetry telemetry_;
    std::vector<SmokeEmitter> emitters_;
    std::vector<TyreContact> tyres_;
    std::vector<ThrusterState> thrusters_;
    std::vector<DirectX::XMFLOAT3> carPositions_;

    CollisionWorld world_;
    std::vector<uint8_t> inWorld_; // course mode: SetCarsInWorld
    std::vector<uint8_t> roadChanged_; // in or out of the world since the last step: the body goes with the chassis
    ContactParams contactParams_;
    std::vector<CarBody> bodies_;
    std::vector<uint8_t> externalResponded_;
    struct BodyBoundsCache
    {
        bool valid = false;
        DirectX::XMFLOAT4X4 pose = {};
        float halfW = 0.0f, halfL = 0.0f, roof = 0.0f;
    };
    mutable std::vector<BodyBoundsCache> bodyBounds_;
    std::vector<ContactEvent> contacts_;     // last Update()
    std::vector<ContactEvent> stepContacts_; // current step (merged over its substeps)
    // Statistics: car-car impacts, car-wall impacts, car-car scrapes, car-wall scrapes (car-car
    // once per pair, per step), since the followed car's last lap and in total.
    uint32_t lapContacts_[4] = {};
    uint32_t totalContacts_[4] = {};
    std::vector<double> lastTouch_;          // last contact time per pair (scrape log)
    int64_t physicsTicks_ = 0;               // simulation cost (AI + contacts, QPC ticks), for the log
    int64_t contactTicks_ = 0;               // of which the contact pass
    uint64_t physicsFrames_ = 0, physicsSteps_ = 0, physicsSubsteps_ = 0;
    // --physics-trace (src/PhysicsTrace.cpp): body outline per model (convex hull in model x / z
    // of the body and wheels, each corner at the height of the vertex that made it).
    struct TraceModel
    {
        std::vector<std::vector<DirectX::XMFLOAT3>> wheels;
    };
    // Allocated only for a trace. Both outlines must survive until the pair's
    // overlap has been measured, but they can share the input projection.
    struct TraceScratch
    {
        std::unique_ptr<std::FILE, decltype(&std::fclose)> surfaces{nullptr, &std::fclose};
        size_t surfaceFrame = 0, surfaceRows = 0;
        std::unique_ptr<char[]> fileBuffer; // owned until the stream closes
        std::vector<TraceModel> models;
        std::vector<float> record;
        std::vector<std::vector<DirectX::XMFLOAT3>> drawn;
        std::vector<CollisionWorld::Box> boxes;
        std::vector<DirectX::XMFLOAT3> projected, hullA, hullB;
        std::vector<DirectX::XMFLOAT2> local;
        std::vector<uint32_t> candidates;
        int64_t measureTicks = 0, writeTicks = 0;
    };
    std::unique_ptr<TraceScratch> traceScratch_;
    std::FILE* trace_ = nullptr;
    bool traceDisplayWheels_ = false;
    uint32_t traceSubsteps_ = 0; // substeps since the last traced frame
    void TraceFrame();
    float TraceTravel(size_t car, size_t corner) const;  // suspension travel of a tyre (m)
    bool TraceOnGround(size_t car, size_t corner) const; // tyre on the road (not hanging in the air)

    // Suspension (src/ScreamerSuspension.cpp): every tyre on its own contact with the road under
    // its tread, the body on four spring-dampers over the chassis frame, limited travel. Drawn
    // pose only: the chassis frame (pos / fwd / right / up), footprints and contacts keep theirs.
    struct SuspensionCorner
    {
        int tyre = -1;                 // wheel index of the tyre at this corner (FL, FR, RL, RR)
        int hub = -1;                  // paired spinning draw, for presentation only
        float hubLimit = 0;            // fraction of the wheel radius retained on an alpha plane
        DirectX::XMFLOAT3 bottom{};    // one actual contact vertex for the flat-road fast path
        std::vector<DirectX::XMFLOAT3> tread; // lower triangles in the unspun wheel frame
        float x = 0.0f, z = 0.0f;      // wheel centre, model x / z (carFacing_ maps them to the chassis)
        float rest = 0.4f;             // wheel centre height over the chassis frame at zero travel (model y)
        float radius = 0.4f;           // tyre radius (from its mesh)
        float x0 = -0.15f, x1 = 0.15f; // tread across the axle (wheel coordinates, m)
    };
    struct SuspensionModel
    {
        SuspensionCorner corner[4];
        std::vector<int> wheelCorner; // per CarModel::wheels entry: its corner (-1 = none)
        float restHeave = 0.0f;       // body over the chassis frame on a flat road (m)
    };
    struct SuspensionState
    {
        float heave = 0.0f, pitch = 0.0f, roll = 0.0f; // body over the chassis frame: m, rise per m forward / right
        float contactHeave = 0.0f, contactPitch = 0.0f, contactRoll = 0.0f; // before fitting the drawn car to a bank
        float body[3] = {}, bodyRate[3] = {};          // the same in world terms (height, slopes) and rates
        float target[3] = {}, targetRate[3] = {};      // where the springs pull it, rate followed without lag
        float frame[3] = {};                            // chassis height and slopes of the last step (teleports)
        float wheelY[4] = {0.4f, 0.4f, 0.4f, 0.4f};    // wheel centre heights in the chassis frame (m)
        float travel[4] = {};                           // + = compressed (m)
        bool onGround[4] = {true, true, true, true};
        bool ready = false;
    };
    std::vector<SuspensionModel> suspModels_;
    std::vector<SuspensionState> susp_;
    std::vector<float> latSteer_;   // speed across the road from the driver's moves, smoothed (m/s, + = right)
    std::vector<float> crowdHold_;  // racing manners: crowded for this long still (s)
    std::vector<float> followCap_;  // speed limit behind a car, released gradually (m/s)
    int64_t suspTicks_ = 0;         // suspension cost (QPC ticks), for the log
    std::vector<uint8_t> placed_;   // chassis placed before (its plane predicts the road under the wheels)
    uint64_t lineLayerPlacements_ = 0; // wheel placements that took the layer of the car's line (log)
    void BuildSuspension();
    void PresentWheels(DrawItem* body, size_t model, bool cut) const;
    void FitClassicPlayerWheels();
    void FitOpponentWheels();
    void UpdateSuspension(float dt);
    DirectX::XMMATRIX SuspendedBody(size_t car, bool forContacts) const; // body over the chassis frame
    DirectX::XMMATRIX BodyLocal(size_t car, bool forContacts = false) const;
    float WheelHeight(size_t car, size_t wheel) const;  // wheel centre height in the chassis frame (model y)
    float LeanScale(size_t car) const;                  // share of the acceleration lean drawn (1 = all)
    float RestHeave(size_t car) const;                  // body over the chassis frame at rest on a flat road (m)
    std::vector<float> leanScale_;
    BodyCheck bodyCheck_;
    bool networkRace_ = false;
    void SteerToLateral(size_t k, const Manners& manners, float dt);
    Manners DriverManners(size_t k, const DirectX::XMFLOAT3* lineFwd, const DirectX::XMFLOAT3* lineRight, float dt);
    static void CleanRacingLines(std::vector<Path>& paths);
    static void BuildTrackCollision(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                                    const MeshRange& track, const std::vector<uint8_t>& atlas, UINT atlasW, UINT atlasH,
                                    float carHalfWidth, const std::vector<float>& lineHeights, bool cleanLines,
                                    std::vector<Path>& paths, CollisionWorld& world, const SurfaceData& surfaces);

    CameraState camera_ = {};
    bool firstUpdate_ = true;

    // The replay shown (ShowReplay) and the recording's view of the props (CaptureReplay: the last state recorded per prop).
    const S1Replay* replay_ = nullptr;
    double replayClock_ = 0.0;
    long long replayShown_ = -1; // the last recorded frame whose contacts and props were applied
    std::vector<S1ReplayProp> replaySeen_;
    void ApplyReplay(double t);

    // Car damage (src/ScreamerDamage.cpp): bodies re-tessellated at the first Update (after
    // content packs), then contacts -> dents, per-car draws, debris draws at the end of draws_.
    void PrepareDamage();
    void UpdateDamage(double t);
    void FillDamageHubs(size_t car, DamageCarPose& pose, DirectX::XMFLOAT2 wheelRates) const;
    void DumpDamage(const std::wstring& name, size_t car, const std::string& label);
    CarDamage damage_;
    bool damageEnabled_ = true, damageTest_ = false, damagePrepared_ = false;
    std::wstring damageDump_;
    size_t debrisDrawStart_ = 0, damageCheckpoint_ = 0;
    double damageTime_ = -1.0;
    std::vector<DamageCarPose> damagePoses_;
    std::vector<DirectX::XMFLOAT3> damagePrevPos_;
    std::vector<ContactEvent> damageEvents_;
    std::vector<ContactEvent> mirrorContacts_; // classic player's impacts, visual accessories only
    double damageMs_ = 0.0, damageMaxMs_ = 0.0; // CPU cost of UpdateDamage (all frames, worst frame)
    uint64_t damageFrames_ = 0, damageContacts_ = 0;
    size_t damageSmokers_ = 0; // engine smoke emitters of the last update

    // Jet scorch (src/ScreamerScorch.cpp): plumes from the thrusters each update (UpdateDamage),
    // the scripted test (SetupScorchTest at the start like the crash test, HoldScorchTest each step).
    void UpdateScorch(double t);
    void SetupScorchTest();
    void HoldScorchTest();
    bool scorchEnabled_ = true, scorchTest_ = false;
    size_t scorchJet_ = SIZE_MAX, scorchFollower_ = 0, scorchCheckpoint_ = 0;
    float scorchGap_ = 0.0f;
    std::vector<std::pair<uint32_t, JetNozzle>> scorchNozzles_; // per lamp range (index start)
    std::vector<DamagePlume> scorchPlumes_;
    // Environment damage (src/ScreamerEnvDamage.cpp): pool and draws at the first Update (after the
    // car damage's), then contacts / tyres -> marks, patches, trample every Update. The patches are
    // deform instances after the cars' in one combined set (deformAll_).
    void PrepareEnvDamage();
    void UpdateEnvDamage(double t);
    void SyncDeformations();
    void BuildEnvIndex();
    void SetupEnvDamageTest();
    void EnvTestStep(float dt);
    void EnvViewCamera(double t);
    void DumpEnv(const std::string& label);
    EnvironmentDamage env_;
    bool envEnabled_ = true, envTest_ = false, envPrepared_ = false, envTestFailed_ = false;
    std::wstring envDump_;
    size_t envPatchDrawStart_ = 0, envDebrisDrawStart_ = 0;
    double envTime_ = -1.0;
    DeformSet deformAll_;          // car instances, then the environment's patches
    bool deformCombined_ = false;
    size_t carInstances_ = 0, carRecords_ = 0;
    std::vector<uint64_t> deformSynced_; // per car instance: version copied into deformAll_
    std::vector<DirectX::XMFLOAT3> carPaint_;     // per car model: dominant body colour (paint transfer)
    std::vector<EnvironmentDamage::CarInfo> envCars_;
    std::vector<DirectX::XMFLOAT3> envResting_;
    double envMs_ = 0.0, envMaxMs_ = 0.0;
    uint64_t envFrames_ = 0;
    size_t envDumpCheckpoint_ = 0;
    // --env-damage-test: scripted cars and where they go.
    struct EnvTestCar
    {
        int car = -1;
        const char* role = "";
        int kind = -1;                 // wall class at the site (rail, concrete, ...)
        float site = 0.0f;             // distance along the line (m)
        float side = 0.0f;             // +1 right, -1 left
        float wallOffset = 0.0f;       // lateral offset of the wall / grass (m)
        float pushUntil = 0.0f;        // s: lateral push (scrape: into the wall; grass: onto it)
        float pushSpeed = 0.0f;        // m/s
        float target = 0.0f;           // lateral offset to reach (grass)
        float pushAt = 0.0f;           // s: the push starts
        float yaw = 0.0f;              // rad: heading offset while pushed
        bool fired = false;
        DirectX::XMFLOAT3 point = {};  // the wall / grass point
    };
    std::vector<EnvTestCar> envTestCars_;
};

// A course collision world being built (ScreamerScene::MakeCollisionJob / RunCollisionJob /
// InstallCollisionJob).
struct ScreamerScene::CollisionJob
{
    std::vector<CollisionPart> parts; // the legs' worlds and their placements (kept alive by the job)
    CollisionWorld world;             // merged
    std::vector<Path> lines;          // every car's line when the job was made: room tables measured here
    std::vector<float> heights;       // body band top per line
    std::vector<uint64_t> versions;   // the lines' versions then
    size_t walled = 0, samples = 0;
    double mergeMs = 0.0, roomMs = 0.0;
};
