#pragma once

#include "Contacts.h"
#include "Scene.h"

#include <array>
#include <cstdint>
#include <string>

struct SmokeEmitter; // ScreamerScene.h
class CollisionWorld;

// One car model as loaded by the scene. Prepare() replaces body / glass / lamps with
// re-tessellated ranges (fine enough to dent).
struct DamageModelDesc
{
    MeshRange body;
    // Glass faces drawn apart (feat/cockpit), right after the body's in the index buffer: one shell
    // with the body for the damage model; out: the glass range right after the new body range.
    MeshRange glass;
    MeshRange lamps; // lit lamp faces drawn over the body (indexCount 0 = none)
    struct Wheel
    {
        MeshRange mesh;
        DirectX::XMFLOAT3 offset = {}; // wheel centre, model space (m)
        bool hub = false;              // hub disc: can come off
    };
    std::vector<Wheel> wheels;
    struct Lens
    {
        DirectX::XMFLOAT3 centre;
        float radius;
        bool rear;
    };
    std::vector<Lens> lenses; // same order as the light sources on the car
};

// Where a car is in this update.
struct DamageCarPose
{
    DirectX::XMFLOAT4X4 body;          // body world matrix as drawn (model -> world)
    DirectX::XMFLOAT3 velocity = {};   // world, m/s
    // Destruction's simulation step supplies the motion at the body origin.
    DirectX::XMFLOAT3 angularVelocity = {}; // world, rad/s
    float halfWidth = 0, halfLength = 0;    // m, or infer from the mesh
    float mass = 1200.0f;                   // kg
    struct Hub
    {
        DirectX::XMFLOAT4X4 world = {};
        float rate = 0; // rad/s around the hub's local X
        bool valid = false;
    };
    std::array<Hub, 8> hubs{};
    bool finished = false; // a classified circuit car no longer scatters debris
};

// A local tangent plane at the contact, with the velocity of the surface.
struct DebrisSurface
{
    DirectX::XMFLOAT3 point = {}, normal = {0, 1, 0}, velocity = {};
};

struct DebrisWorld
{
    const void* context = nullptr;
    bool (*road)(const void*, DirectX::XMFLOAT3 position, float floor, DebrisSurface&) = nullptr;
    bool (*wall)(const void*, DirectX::XMFLOAT3 from, DirectX::XMFLOAT3 to, float radius, DebrisSurface&) = nullptr;
};

// Jet exhaust of a car in this update (jet scorch, src/DamageHeat.cpp): its nozzle in world space
// and the throttle; the heat model shapes the plume from it (src/ScreamerScorch.cpp fills it).
struct DamagePlume
{
    uint32_t car = 0;                   // the jet's own car (never heated by it)
    DirectX::XMFLOAT3 origin = {};      // nozzle centre (world)
    DirectX::XMFLOAT3 axis = {0, 0, 1}; // unit: the way the gas leaves
    float radius = 0.3f;                // nozzle radius (m)
    float throttle = 0.0f;              // 0..1 (ThrusterState::throttle; smoothed like the flame)
};

// Load-time statistics of one model (re-tessellation and analysis).
struct DamageModelStats
{
    uint32_t bodyTrisBefore = 0, bodyTrisAfter = 0, lampTrisBefore = 0, lampTrisAfter = 0;
    uint32_t vertices = 0;          // records per car of this model (body + lamp vertices)
    uint32_t weldedVertices = 0;    // distinct positions among them (displacement is per position)
    uint32_t polygons = 0;          // original body polygons (panels)
    uint32_t lampUnits = 0, glassVertices = 0, lampVertices = 0;
    // Watertightness, edges matched by exact position: an edge used by one triangle is open
    // (the original bodies have an open underside), by more than two non-manifold.
    double openLengthBefore = 0.0, openLengthAfter = 0.0;
    uint32_t openEdgesBefore = 0, openEdgesAfter = 0, nonManifoldBefore = 0, nonManifoldAfter = 0;
    float maxEdgeBefore = 0.0f, maxEdgeAfter = 0.0f;
    DirectX::XMFLOAT3 lo = {}, hi = {};
};

// Real-time car damage: dents and crumples around impact points, scuffed paint, cracked glass,
// broken lamps, bent wheels, hub discs and panels coming off (debris with simple rigid-body
// motion) and engine smoke. Driven by ContactEvents (physics) or synthetic ones (--damage-test).
//
// Every car instance deforms on its own although cars of one model share a mesh range: the
// deformation is evaluated on the CPU into per-car vertex records (DeformSet) that the vertex
// shader and the car's own ray-tracing BLAS read. Records are only rebuilt while a car's damage
// changes (a dent grows over ~0.12 s after an impact).
class CarDamage
{
public:
    static constexpr uint32_t kNone = 0xFFFFFFFFu;
    static constexpr size_t kDebrisSlots = 24; // draw items reserved for flying parts
    static constexpr size_t kChipSlots = 36;   // Destruction glass cannot displace a panel or wheel
    size_t DebrisSlots() const { return kDebrisSlots + (destruction_ && chips_[0].indexCount ? kChipSlots : 0); }
    // DeformVertex::damage flags (bits 24..31). Bits 3..7 of the flags: jet scorch dose 0..31 (char
    // on paint, soot on glass; shaders/Damage.hlsli).
    static constexpr uint32_t kFlagGlass = 1u, kFlagTorn = 2u, kFlagHidden = 4u;
    static constexpr uint32_t kScorchShift = 3u, kScorchLevels = 31u;

    // Load time: re-tessellates body and lamp meshes of every model (appended to the scene's
    // buffers, desc.body / desc.lamps updated) and analyses them (glass, lamps, panels).
    void Prepare(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, std::vector<DamageModelDesc>& models,
                 const std::vector<uint8_t>& atlas, uint32_t atlasW, uint32_t atlasH);
    // Road height samples (racing lines) for debris landing.
    void SetGround(const std::vector<std::vector<DirectX::XMFLOAT3>>& lines);
    // Car k uses model k % models.
    void SetCars(size_t count);
    bool Ready() const { return !models_.empty() && !cars_.empty(); }

    // Removes all damage and debris.
    void RepairAll();

    // Turns this update's contacts (world space) into damage. poses: every car, this update.
    // Classic driving handles its own collisions. Its extra events affect mirrors alone.
    enum class ContactScope { All, MirrorsOnly };
    void Apply(const std::vector<ContactEvent>& events, const std::vector<DamageCarPose>& poses, double time,
               ContactScope scope = ContactScope::All);
    // Synthetic contacts of --damage-test that happen in (from, to]: front, side, rear and a heavy
    // impact on the followed car, single hits on the others, a scrape.
    void TestEvents(double from, double to, size_t followCar, const std::vector<DamageCarPose>& poses,
                    std::vector<ContactEvent>& out) const;
    // Times (s) at which the followed car's test impacts have settled, with a label each.
    static std::vector<std::pair<double, std::string>> TestCheckpoints();
    // Grows dents, rebuilds the records of changed cars, moves debris.
    void Update(double time, const std::vector<DamageCarPose>& poses);

    // Only the Destruction simulation owns these impacts. Each contact onset
    // arrives once at its fixed step. Reactions are velocity changes in m/s.
    void SetDestruction(bool on);
    bool Destruction() const { return destruction_; }
    void SetDebrisWorld(DebrisWorld world) { debrisWorld_ = world; }
    void UseDebrisCourse(const CollisionWorld& course);
    void StepDestruction(const std::vector<ContactEvent>& hits, const std::vector<DamageCarPose>& poses,
                         double time, float dt, float arenaRadius, float floorY, std::vector<DirectX::XMFLOAT3>& deltaV);

    const DeformSet& Deformations() const { return set_; }
    // Deform instance of a car's body / lamp draws, kNone while the car is undamaged.
    uint32_t DeformIndex(size_t car) const;
    bool HubDetached(size_t car, size_t wheel) const;
    bool LensBroken(size_t car, size_t unit) const;
    // Bent wheel: camber and wobble (wheel-local, applied after the spin), identity when intact.
    DirectX::XMMATRIX WheelTilt(size_t car, size_t wheel, float spinPhase) const;
    // Writes the debris pool into DebrisSlots() draw items (hidden ones get indexCount 0).
    void FillDebris(DrawItem* draws) const;
    // Smoke from heavily damaged cars (appended to the scene's emitters).
    void EmitSmoke(const std::vector<DamageCarPose>& poses, std::vector<SmokeEmitter>& out) const;
    float Level(size_t car) const; // 0..1
    size_t DebrisCount() const;

    // ---- Inspection (headless tests, logs) ----------------------------------------------------
    size_t ModelCount() const { return models_.size(); }
    size_t CarCount() const { return cars_.size(); }
    const DamageModelStats& ModelStats(size_t model) const { return models_[model].stats; }
    // One line per dent and part: what happened to the car so far.
    std::string Describe(size_t car) const;
    // Deformed mesh of a car (rest model when undamaged) as ASCII PLY: deformed and rest
    // position and normal, damage values, flags; faces with their part (0 body, 1 lit lamp) and
    // a preview colour (texel of the original material).
    bool DumpCar(size_t car, const std::wstring& path, const std::string& comment) const;
    // Debris pieces in the air or on the road (world space), one line each.
    std::string DescribeDebris() const;
    // Rebuild cost: rebuilds every car of the first `cars` (with its current dents) `rounds`
    // times; returns the mean time of one round (ms), i.e. `cars` cars re-deformed in one frame.
    double BenchmarkRebuild(size_t cars, int rounds);
    struct Counters
    {
        uint64_t impacts = 0, scrapes = 0, ignored = 0, rebuilds = 0, settles = 0;
        uint64_t partContacts = 0, carContacts = 0, hubContacts = 0;
        uint64_t chipsOff = 0;
        uint64_t lampsBroken = 0, hubsOff = 0, panelsTorn = 0, merged = 0;
        uint64_t foldsRelaxed = 0, foldsLeft = 0; // faces turned over by the dents: evened out / still turned
        double rebuildMs = 0.0, maxRebuildMs = 0.0;
        float maxSeverity = 0.0f, maxDepth = 0.0f;
    };
    const Counters& Stats() const { return counters_; }

    // ---- Jet scorch (src/DamageHeat.cpp) --------------------------------------------------------
    // Heat from jet exhausts on the other cars, in fixed 30 Hz ticks up to `time` (deterministic,
    // frame-rate independent): surface heat per vertex with a slow decay (it cools), a permanent
    // char dose on paint where the hot gas meets an already hot panel, soot on glass from the
    // exhaust reaching it; the dose goes into the records (flags bits 3..7). Only cars within 15 m
    // of a nozzle and behind it are tested. Driving and physics are not touched. RepairAll clears it.
    void Heat(const std::vector<DamagePlume>& plumes, const std::vector<DamageCarPose>& poses, double time);
    void SetHeatEnabled(bool on) { heatOn_ = on; } // --no-scorch
    bool HeatEnabled() const { return heatOn_; }
    // Per car over the run (kept through repairs).
    struct HeatCarStats
    {
        double exposed = 0.0;         // s with a flux over 0.02 somewhere on the car
        double fluence = 0.0;         // time integral of the car's peak flux (s)
        float maxFlux = 0.0f, maxHeat = 0.0f, maxChar = 0.0f, maxSoot = 0.0f;
        float nearest = 1e9f;         // closest body vertex to a nozzle while exposed (m)
        uint64_t ticks = 0;           // ticks the car was tested
    };
    HeatCarStats HeatStats(size_t car) const { return car < heatStats_.size() ? heatStats_[car] : HeatCarStats{}; }
    struct HeatCounters
    {
        uint64_t ticks = 0, carTests = 0, vertexEvals = 0, repacks = 0, skippedTicks = 0;
        double ms = 0.0, maxMs = 0.0; // Heat() cost: total and worst call
        float maxLevel = 0.0f;        // highest smoothed throttle of a jet
        double fullThrust = 0.0;      // s a jet ran at level >= 0.9
    };
    const HeatCounters& HeatCost() const { return heatCounters_; }
    // Current state of a car: heat, char dose and soot, and the area (m^2) of paint tinted
    // (dose >= 0.1) / charred (>= 0.6) and of glass sooted (>= 0.1).
    std::string DescribeHeat(size_t car) const;
    float HeatLevel(uint32_t jetCar) const { return jetCar < jetLevel_.size() ? jetLevel_[jetCar] : 0.0f; }

private:
    struct Polygon
    {
        uint32_t triStart = 0, triCount = 0; // tessellated triangles (local triangle index)
        DirectX::XMFLOAT3 centroid = {}, outward = {};
        DirectX::XMFLOAT3 lo = {}, hi = {}; // bounds (model space)
        float area = 0.0f;
        bool glass = false, accessory = false, liner = false;
    };
    struct Model
    {
        MeshRange body, glassMesh, lamps; // tessellated draws in the scene's index buffer
        uint32_t firstVertex = 0;      // body vertices, then lamp vertices (contiguous)
        uint32_t bodyVertices = 0, vertexCount = 0;
        std::vector<DirectX::XMFLOAT3> rest, restNormal, restFaceNormal;
        std::vector<DirectX::XMFLOAT3> restFaceSum;   // per vertex: unnormalised sum of its faces' normals
        std::vector<DirectX::XMFLOAT3> restTriNormal; // per triangle (unnormalised)
        std::vector<uint32_t> weld;                   // per vertex: id of its exact position
        std::vector<DirectX::XMFLOAT3> weldRest;      // per welded id
        std::vector<DirectX::XMFLOAT4> noise;         // per welded id - xyz: crumple direction, w: depth factor
        std::vector<uint8_t> glass;           // per vertex
        struct Pane
        {
            uint32_t face = 0;
            std::vector<DirectX::XMFLOAT3> sites; // inset points on the undeformed triangles
            uint32_t Fracture(DirectX::XMFLOAT3 hit) const;
        };
        std::vector<Pane> panes;
        std::vector<uint32_t> pane;           // per body vertex, kNone outside windows
        std::vector<int16_t> lamp;            // per vertex: lamp unit, -1 = none
        std::vector<uint8_t> lit;             // per vertex: 1 = lit overlay vertex
        std::vector<uint32_t> tris;           // local vertex indices, body then lamps
        std::vector<uint32_t> triColor;       // per triangle: preview colour (RGB8)
        uint32_t bodyTris = 0;
        std::vector<Polygon> polygons;        // original body polygons (panels)
        std::vector<int32_t> vertexPolygon;   // per body vertex
        std::vector<DirectX::XMFLOAT3> lampCentre; // per lamp unit
        std::vector<DirectX::XMFLOAT3> rayTris;    // original body triangles (3 points each)
        DirectX::XMFLOAT3 lo = {}, hi = {};
        DirectX::XMFLOAT3 smokeOutlet = {};         // centre of the engine cover in model space
        struct Wheel
        {
            MeshRange mesh;
            DirectX::XMFLOAT3 offset = {}, meshLo = {}, meshHi = {};
            bool hub = false;
        };
        std::vector<Wheel> wheels;
        // A complete exterior assembly per side, independently of triangle order.
        struct Mirror
        {
            MeshRange mesh;
            DirectX::XMFLOAT3 lo = {}, hi = {};
            std::vector<uint32_t> vertices; // local deformation records
        };
        std::array<Mirror, 2> mirrors;
        DamageModelStats stats;
    };
    struct Dent
    {
        DirectX::XMFLOAT3 centre, dir; // model space, dir points into the car
        float radius, from, to, t0;    // depth grows from -> to starting at t0
    };
    struct Car
    {
        bool damaged = false;
        bool dirty = false;       // records must be rebuilt
        bool moving = false;      // records changed in the last update (prevPos != pos)
        std::vector<Dent> dents;
        std::vector<float> scuff, crack;
        std::vector<uint8_t> lampBroken, torn; // per lamp unit / per polygon
        std::array<float, 8> camber = {}, wobble = {};
        std::array<bool, 8> hubGone = {};
        std::array<bool, 4> paneBroken = {};
        std::vector<uint32_t> fractures; // first visible impact per connected pane, reset on repair
        std::array<bool, 2> mirrorGone = {};
        float level = 0.0f;
        uint32_t impacts = 0, scrapes = 0;
        float maxSeverity = 0.0f;
        // Jet scorch (DamageHeat.cpp), per vertex once a jet reached the car: surface heat (0..~1,
        // cools) and dose (0..1, stays: char on paint, soot on glass).
        std::vector<float> heat, dose;
        bool hot = false;       // some heat left: still integrating (cooling)
        bool shade = false;     // a dose level changed: the records' dose bits need a repack
        double shadeAt = -1e9;  // last repack (repacks are throttled to 10 Hz)
    };
    struct Debris
    {
        bool active = false;
        MeshRange mesh;
        DirectX::XMFLOAT3 pivot = {};               // mesh space
        std::array<DirectX::XMFLOAT3, 8> corners{}; // mesh space, relative to the pivot
        DirectX::XMFLOAT3 pos = {}, vel = {}, spin = {};
        DirectX::XMFLOAT4 rot = {0, 0, 0, 1};
        float age = 0.0f, life = 6.0f, floor = 0.0f;
        bool fresh = true;
        uint32_t bounces = 0;
        uint32_t owner = kNone;
        float mass = 0.0f, radius = 0.0f;
        bool separated = false, rim = false;
        DirectX::XMFLOAT4X4 world = {}, prevWorld = {};
    };

    static void PrepareMirrors(Model& m, const std::vector<Vertex>& vertices, std::vector<uint32_t>& indices);
    static void PreparePanes(Model& m, DirectX::XMFLOAT3 centre);
    void Impact(size_t car, DirectX::XMFLOAT3 p, DirectX::XMFLOAT3 dir, float severity, uint32_t type,
                const DamageCarPose& pose, double time);
    void MirrorImpact(size_t car, DirectX::XMFLOAT3 point, DirectX::XMFLOAT3 dir, float closing,
                      const DamageCarPose& pose);
    void Scrape(size_t car, DirectX::XMFLOAT3 p, DirectX::XMFLOAT3 dir, float amount);
    DirectX::XMFLOAT3 SurfacePoint(const Model& m, DirectX::XMFLOAT3 p, DirectX::XMFLOAT3 dir) const;
    void MarkDamaged(size_t car);
    void Rebuild(size_t car, double time);
    void SpawnDebris(MeshRange mesh, DirectX::XMFLOAT3 pivot, DirectX::XMFLOAT3 lo, DirectX::XMFLOAT3 hi,
                     DirectX::FXMMATRIX world, DirectX::XMFLOAT3 velocity, DirectX::XMFLOAT3 kick, uint32_t seed);
    void StepDebris(float dt);
    void ScatterGlass(size_t car, const DamageCarPose& pose, DirectX::XMFLOAT3 point,
                      DirectX::XMFLOAT3 normal, size_t kind);
    bool Release(size_t car, MeshRange mesh, DirectX::XMFLOAT3 pivot, DirectX::XMFLOAT3 lo,
                 DirectX::XMFLOAT3 hi, const DamageCarPose& pose, DirectX::XMFLOAT3 impact,
                 DirectX::XMFLOAT3 kick, float mass, const DamageCarPose::Hub* hub = nullptr);
    void MoveWreckage(float dt, float radius, float floorY, const std::vector<DamageCarPose>& poses,
                      std::vector<DirectX::XMFLOAT3>& deltaV);
    float GroundHeight(const DirectX::XMFLOAT3& p, float fallback) const;
    const Model& ModelOf(size_t car) const { return models_[car % models_.size()]; }
    // Jet scorch (DamageHeat.cpp).
    void HeatTick(const std::vector<DamagePlume>& plumes, const std::vector<DamageCarPose>& poses, float dt);
    bool PlumeFlux(size_t car, const DamagePlume& plume, float level, const DamageCarPose& pose);
    void RepackScorch(size_t car);
    static uint32_t ScorchBits(const Car& c, uint32_t v); // flags bits of the dose (before the << 24)

    std::vector<Model> models_;
    std::vector<Car> cars_;
    DeformSet set_;
    // Rebuild() scratch (no allocations per rebuild).
    std::vector<DirectX::XMFLOAT3> scratchDisp_, scratchPos_, scratchAcc_;
    std::vector<uint8_t> scratchMoved_, scratchTouched_, scratchFace_;
    std::vector<uint32_t> scratchTris_;
    std::array<MeshRange, 3> chips_{};
    std::array<Debris, kDebrisSlots + kChipSlots> debris_{};
    bool destruction_ = false;
    DebrisWorld debrisWorld_{};
    struct ReleaseBounds
    {
        DirectX::XMFLOAT4X4 inverse;
        DirectX::XMFLOAT3 centre, half;
    };
    std::vector<ReleaseBounds> releaseBounds_;
    double time_ = -1.0;
    uint32_t spawnCounter_ = 0;
    Counters counters_;

    // Road height grid (x, z cells of kGroundCell metres) from the racing lines.
    std::vector<std::vector<DirectX::XMFLOAT3>> groundCells_;
    float groundX0_ = 0.0f, groundZ0_ = 0.0f;
    int groundW_ = 0, groundH_ = 0;

    // Jet scorch (DamageHeat.cpp).
    bool heatOn_ = true;
    int64_t heatTick_ = INT64_MIN;            // last tick integrated (tick k ends at k / 30 s)
    std::vector<float> jetLevel_;             // per car: smoothed throttle of its jet (flame level)
    std::vector<HeatCarStats> heatStats_;     // per car, over the run
    HeatCounters heatCounters_;
    std::vector<float> heatFlux_;             // per car tested this tick: flux per vertex (scratch)
    std::vector<uint8_t> heatTested_;         // per car: flux computed this tick
    std::vector<float> shadowDepth_;          // shadow map along the jet (scratch)
};
