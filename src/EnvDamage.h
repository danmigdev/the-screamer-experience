#pragma once

#include "Contacts.h"
#include "Scene.h"
#include "TyreContact.h"

#include <array>
#include <memory>
#include <string>
#include <unordered_map>

class GroundGrid; // Effects.h

// Environment damage (feat/env-damage): what the cars do to the track.
//  - Marks: scrapes (paint of the car, tyre rubber, gouges) and impact marks (cracks, chips,
//    crumples) as projected decals on the walls and barriers; mud tracks where tyres run on grass,
//    sand or dirt. Ring buffers, persistent during a race.
//  - Deformation: strong impacts copy the wall triangles around the contact into a deformable
//    patch (a pool region of the scene's static buffers plus per-vertex records, drawn and ray
//    traced like a damaged car), hide the originals and bend the copy: guard rails and boards
//    bend in, concrete chips (small debris pieces fly off), fences, posts and signs lean or break.
//    The static track BLAS and the collision world stay as they are.
//  - Trample: a world-space map of grass cells (the grass compute pass's own 0.26 m grid) flattened
//    along the tyre paths, under debris and where a car came to rest; the grass blades lie down and
//    darken there. Recovery is very slow (minutes), so the tracks stay visible during a race.
// Everything is a deterministic function of the contacts and tyre contacts the scene reports.

// One decal as the decal pass reads it (shaders/EnvDamage.hlsl), 80 bytes. A box around the
// surface: centre, axis U (along the mark) and V = cross(normal, U), the normal of the surface
// (towards the open side), extents front / back along the normal.
struct EnvDecalGpu
{
    DirectX::XMFLOAT3 centre;
    float halfU;
    DirectX::XMFLOAT3 axisU;
    float halfV;
    DirectX::XMFLOAT3 normal;
    float front;
    float back;
    uint32_t kind;     // EnvDecalKind
    uint32_t color;    // RGB8 paint / mud colour, A8 its amount
    float strength;    // 0..1 overall (0 = unused entry)
    uint32_t albedo;   // RGB8 average colour of the surface under it, A8 rubber amount (scrapes)
    float seed;
    float birth;       // simulation time (s)
    float gouge;       // scrapes: gouge amount 0..1
};
static_assert(sizeof(EnvDecalGpu) == 80, "EnvDecalGpu is read by EnvDamage.hlsl");

enum EnvDecalKind : uint32_t
{
    kEnvDecalScrape = 0,   // paint + rubber + gouges along U
    kEnvDecalCrumple = 3,  // impact on metal / boards: crumple scratches, paint smear
    kEnvDecalCrack = 4,    // impact on concrete: crack star, chipped crater ring, paint smear
    kEnvDecalMud = 5,      // tyre track in mud / flattened grass
};

// A range of the scene's vertex or index array changed after the renderer copied it (patch pool
// contents, hidden original triangles). The renderer copies every edit newer than its last one.
struct EnvBufferEdit
{
    uint64_t serial = 0;
    uint32_t first = 0, count = 0;
    uint32_t indexBuffer = 0; // 1 = indices, 0 = vertices
};

// What the renderer reads (IScene::EnvDamage()).
struct EnvDamageView
{
    bool enabled = false;
    // Decals: `decalCount` entries, unused ones have strength 0.
    const EnvDecalGpu* decals = nullptr;
    uint32_t decalCount = 0;
    // Trample map: blocks of 8 x 8 grass cells, 64 uints each (flatten | direction << 8 | mud << 16),
    // block index by (tile x, tile z) of the grass grid (GrassTile cellX / 8, cellZ / 8).
    const uint32_t* trample = nullptr;
    const uint64_t* trampleVersions = nullptr; // per block, bumped on change
    uint32_t trampleBlocks = 0;                // capacity
    const std::unordered_map<uint64_t, uint32_t>* trampleIndex = nullptr;
    // Static buffer edits (serials increase by one; edits up to editFloor were dropped).
    const std::vector<EnvBufferEdit>* edits = nullptr;
    uint64_t editSerial = 0, editFloor = 0;
    static uint64_t TrampleKey(int tx, int tz) { return (uint64_t(uint32_t(tx)) << 32) | uint32_t(tz); }
};

class EnvironmentDamage
{
public:
    static constexpr uint32_t kPatchSlots = 16;        // deformable patches at once (oldest reused)
    static constexpr uint32_t kPatchTriangles = 4096;  // per patch
    static constexpr uint32_t kPatchVertices = kPatchTriangles * 3; // unshared: fixed identity indices
    static constexpr uint32_t kMaxDents = 6;           // per patch (merged impacts)
    static constexpr uint32_t kDebrisSlots = 32;       // concrete chunks in flight / on the ground
    static constexpr uint32_t kChunkVariants = 3;
    static constexpr uint32_t kMarkCapacity = 2048;    // wall marks (ring)
    static constexpr uint32_t kMudCapacity = 4096;     // mud segments (ring)
    static constexpr uint32_t kTrampleBlocks = 4096;   // 8 x 8 cells each (~4.3 m^2): 17,700 m^2
    static constexpr uint32_t kHideDelay = 3;          // updates before the originals disappear
    static constexpr uint32_t kReuseDelay = 3;         // updates a retired slot stays unused
    static constexpr uint32_t kNone = 0xFFFFFFFFu;

    struct Settings
    {
        bool enabled = true;
        float recoverSeconds = 1200.0f; // flattened grass stands up again over this long (0 = never)
        bool verbose = false;           // one line per impact / patch
    };
    Settings settings;

    // Where a car is this update (world).
    struct CarInfo
    {
        DirectX::XMFLOAT3 pos = {}, fwd = {0, 0, 1}, vel = {};
        float halfW = 0.95f, halfL = 2.2f;
        DirectX::XMFLOAT3 paint = {0.6f, 0.1f, 0.1f};
    };

    EnvironmentDamage();
    ~EnvironmentDamage();

    // Track triangles that can be hit (walls, barriers, props), bucketed on a grid; the ground
    // grid (surface class, height); both from the track mesh. exclude: index range left out (the
    // classic plants at the end of the track part). Cheap to call again (no-op once built).
    void BuildIndex(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, const MeshRange& track,
                    const MeshRange& exclude, const std::vector<uint8_t>& atlas, UINT atlasW, UINT atlasH,
                    const std::vector<const std::vector<DirectX::XMFLOAT3>*>& lines);
    // Appends the patch pool (kPatchSlots x kPatchVertices vertices with identity indices), the
    // hidden vertex (transparent: hides an original triangle from rasteriser and ray queries) and
    // the debris chunk meshes. Call once, before the renderer copies the buffers.
    void Prepare(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices);
    bool Prepared() const { return poolFirstIndex_ != kNone; }
    bool HasPool() const { return Prepared() && hiddenTexel_; }

    MeshRange PatchMesh(uint32_t slot) const;
    uint32_t PatchFirstVertex(uint32_t slot) const { return poolFirstVertex_ + slot * kPatchVertices; }
    MeshRange ChunkMesh(uint32_t variant) const { return chunkMesh_[variant % kChunkVariants]; }
    // Per-patch vertex records (kPatchSlots x kPatchVertices), version per slot.
    const std::vector<DeformVertex>& Records() const { return records_; }
    uint64_t RecordVersion(uint32_t slot) const { return patches_[slot].version; }
    bool PatchActive(uint32_t slot) const { return patches_[slot].active; }

    // Back to the undamaged track: originals restored, marks, trample, patches and debris gone.
    void Reset(std::vector<uint32_t>& indices);

    // One update: contacts with the environment (carB = none), tyre contacts, cars, resting debris
    // of the car damage (world positions); edits the scene's buffers (pool, hidden originals).
    void Update(double time, const std::vector<ContactEvent>& contacts, const std::vector<TyreContact>& tyres,
                const std::vector<CarInfo>& cars, const std::vector<DirectX::XMFLOAT3>& restingDebris,
                std::vector<Vertex>& vertices, std::vector<uint32_t>& indices);

    // Draw items: kPatchSlots patches (deform = deformBase + slot), kDebrisSlots chunks.
    void FillDraws(DrawItem* patchDraws, DrawItem* debrisDraws, uint32_t deformBase) const;

    const EnvDamageView& View() const { return view_; }

    // ---- Inspection (headless tests, previews, logs) ------------------------------------------
    struct Counters
    {
        uint64_t frames = 0, contacts = 0, impacts = 0, merged = 0, scrapeContacts = 0, wallMisses = 0;
        uint64_t scrapeMarks = 0, impactMarks = 0, mudMarks = 0;
        uint64_t patches = 0, patchMerges = 0, patchReuses = 0, patchBudget = 0, patchSkipped = 0;
        uint64_t patchKind[4] = {}; // rail, concrete, fence, post
        uint64_t hiddenTriangles = 0, restoredTriangles = 0, copiedTriangles = 0;
        uint64_t seamEdges = 0, seamTriangles = 0, seamsLeft = 0; // seams with the track found; // neighbours joined so no seam moves; seams still moving
        float maxSeamGap = 0.0f;                   // largest move left on a seam with the track (m)
        uint32_t maxPatchTriangles = 0;
        uint64_t debris = 0, trampleStamps = 0, restStamps = 0, debrisStamps = 0, trampleEvictions = 0, decaySteps = 0;
        uint64_t edits = 0, rebuilds = 0;
        double updateMs = 0.0, maxUpdateMs = 0.0, patchBuildMs = 0.0, maxPatchBuildMs = 0.0, rebuildMs = 0.0;
        float maxSeverity = 0.0f, maxDepth = 0.0f, maxLean = 0.0f;
    };
    const Counters& Stats() const { return counters_; }
    struct TrampleStats
    {
        uint32_t blocks = 0, cells = 0, flattened = 0, strong = 0, mud = 0;
        double area = 0.0, strongArea = 0.0; // m^2 (flatten >= 25 %, >= 60 %)
    };
    TrampleStats Trample() const;
    uint32_t ActivePatches() const;
    // Per car (tests): scrape mark segments left, last patch made by its impacts (kind, largest
    // displacement now; kind -1 = none).
    uint32_t ScrapeMarksOf(uint32_t car) const;
    int PatchKindOf(uint32_t car, float* displacement = nullptr) const;
    uint32_t MarkCount() const;
    uint32_t MudCount() const;
    uint32_t DebrisActive() const;
    // One line per active patch: kind, centre, dents, triangles.
    std::string Describe() const;
    // Active patch as ASCII PLY: rest and deformed positions, normals, texel colour per face.
    bool DumpPatch(uint32_t slot, const std::wstring& path, const std::vector<Vertex>& vertices,
                   const std::vector<uint8_t>& atlas, UINT atlasW, UINT atlasH) const;
    // Top view of the trample map and the mud marks around the most trampled area (and an
    // overview of all blocks), RGBA8 images written as PNG by the caller.
    struct Image
    {
        std::vector<uint8_t> rgba;
        UINT width = 0, height = 0;
        std::string caption;
    };
    std::vector<Image> TramplePreviews() const;
    // Wall classification at a point (tests): 0 rail, 1 concrete, 2 fence, 3 post; -1 = no wall.
    int ClassifyAt(const DirectX::XMFLOAT3& p, const DirectX::XMFLOAT3& n, DirectX::XMFLOAT3* hit = nullptr) const;
    // Surface class under (x, z) near height y: 0 hard, 1 grass, 2 sand / dirt, -1 none.
    int SurfaceAt(float x, float z, float y, float* height = nullptr) const;
    static const char* KindName(int kind);

private:
    enum PatchKind : uint32_t
    {
        kRail = 0,     // guard rails, metal barriers, boards: bend in
        kConcrete = 1, // walls, buildings, rock: chips and debris
        kFence = 2,    // alpha-tested fences, wire mesh: lean, break
        kPost = 3,     // posts, poles, signs: lean, break
    };
    struct Dent
    {
        DirectX::XMFLOAT3 centre;  // on the wall surface
        DirectX::XMFLOAT3 normal;  // horizontal, towards the road (the car came from there)
        DirectX::XMFLOAT3 along;   // horizontal, along the wall, the car's direction
        float radius = 1.0f;       // horizontal reach (m)
        float depth = 0.0f;        // bend / chip depth (m), or lean angle (rad)
        float drag = 0.0f;         // share of the depth along the car's direction (rails)
        float groundY = 0.0f, topY = 1.0f;
        float baseY = 0.0f;        // fences: bottom of the mesh panels (a fence on a wall leans above it)
        float t0 = 0.0f;           // growth start (s)
        float severity = 0.0f;
        uint32_t kind = kRail;
        bool broken = false;       // posts / fences: snapped at the base
    };
    struct Patch
    {
        bool active = false;
        uint32_t kind = kRail;
        uint64_t version = 1;
        uint64_t createdUpdate = 0, freeSince = 0;
        uint64_t hideAt = 0;                 // update at which the new originals are hidden
        double created = 0.0;
        std::vector<Dent> dents;
        DirectX::XMFLOAT3 centre = {};       // copy region: vertical cylinder
        float radius = 0.0f, yLo = 0.0f, yHi = 0.0f;
        std::vector<uint32_t> originals;     // original triangles (first index / 3) owned
        std::vector<uint32_t> pendingHide;   // of them, still drawn (hidden at hideAt)
        uint32_t triangles = 0;              // used triangles of the slot
        std::vector<DirectX::XMFLOAT3> rest; // used vertices: rest position (3 per triangle)
        std::vector<DirectX::XMFLOAT3> restNormal;
        std::vector<DirectX::XMFLOAT3> faceRest; // per triangle (unit)
        std::vector<uint32_t> weld;          // per vertex: welded position id
        std::vector<uint32_t> weldStart, weldTris; // CSR: triangles around each welded id
        bool growing = false;
        bool settle = false;                 // one more rebuild: previous = current position
        float maxDisp = 0.0f;
    };
    struct Debris
    {
        bool active = false;
        uint32_t variant = 0;
        DirectX::XMFLOAT3 pos = {}, vel = {}, spin = {};
        DirectX::XMFLOAT4 rot = {0, 0, 0, 1};
        float scale = 1.0f, age = 0.0f, life = 25.0f;
        bool resting = false, fresh = true, stamped = false;
        uint32_t color = 0xFF808080u;
        DirectX::XMFLOAT4X4 world = {}, prevWorld = {};
    };
    struct ScrapeTrack
    {
        bool active = false;
        DirectX::XMFLOAT3 last = {}, normal = {};
        double time = -1.0;
        float u = 0.0f;
    };
    struct TyreTrack
    {
        bool active = false;
        DirectX::XMFLOAT3 last = {};
        DirectX::XMFLOAT3 lastTrample = {};
        int surface = -1;
        double time = -1.0;
    };
    struct Impact // recent impacts (merging the steps of one crash)
    {
        uint32_t car = 0;
        DirectX::XMFLOAT3 pos = {};
        double time = 0.0;
        float severity = 0.0f;
        uint32_t patch = kNone;
        uint32_t dent = kNone;
    };
    struct WallHit
    {
        bool hit = false;
        DirectX::XMFLOAT3 pos = {}, faceNormal = {};
        uint32_t tri = kNone;
    };
    struct Region
    {
        uint32_t kind = kConcrete;
        float groundY = 0.0f, topY = 1.0f;
        DirectX::XMFLOAT3 albedo = {0.5f, 0.5f, 0.5f};
        float baseY = 0.0f; // fences: lowest mesh panel (else the ground)
    };

    // Geometry queries (original track triangles).
    void OriginalTri(uint32_t tri, uint32_t& a, uint32_t& b, uint32_t& c) const;
    WallHit CastWall(const DirectX::XMFLOAT3& p, const DirectX::XMFLOAT3& n, float reach) const;
    void Gather(const DirectX::XMFLOAT3& centre, float radius, float yLo, float yHi, std::vector<uint32_t>& out) const;
    Region Classify(const DirectX::XMFLOAT3& hit, const DirectX::XMFLOAT3& n) const;
    DirectX::XMFLOAT3 MaterialColor(const Vertex& v) const;
    float GroundHeight(float x, float z, float yRef, float fallback) const;

    // Marks.
    void AddDecal(EnvDecalGpu d, bool mud);
    void ScrapeMark(uint32_t car, const ContactEvent& e, const WallHit& w, const CarInfo* info, double time);
    void ImpactMark(uint32_t car, const WallHit& w, const DirectX::XMFLOAT3& n, const Region& r, float severity,
                    const CarInfo* info, double time);
    float DentDepthAt(const DirectX::XMFLOAT3& p) const;

    // Patches.
    void OnImpact(uint32_t car, const ContactEvent& e, const WallHit& w, const CarInfo* info, double time,
                  std::vector<Vertex>& vertices, std::vector<uint32_t>& indices);
    Dent MakeDent(const Region& r, const DirectX::XMFLOAT3& centre, const DirectX::XMFLOAT3& n, const CarInfo* info,
                  float severity, float t0) const;
    static void RegionOf(const std::vector<Dent>& dents, DirectX::XMFLOAT3& centre, float& radius, float& yLo, float& yHi);
    uint32_t AllocateSlot();
    uint32_t FreeSlots() const;
    void Retire(uint32_t slot, std::vector<uint32_t>& indices, bool restore);
    bool BuildPatch(uint32_t slot, std::vector<Dent> dents, std::vector<uint32_t> inherited, double time,
                    std::vector<Vertex>& vertices, std::vector<uint32_t>& indices);
    DirectX::XMFLOAT3 Displacement(const Patch& p, const DirectX::XMFLOAT3& rest, double time, float* weight) const;
    float Influence(const Patch& p, const DirectX::XMFLOAT3& a, const DirectX::XMFLOAT3& b) const;
    void RebuildRecords(uint32_t slot, double time, bool first);
    void HidePending(uint32_t slot, std::vector<uint32_t>& indices, bool all);
    void Edit(uint32_t first, uint32_t count, bool indexBuffer);
    void SpawnChunks(const Dent& d, uint32_t count, const DirectX::XMFLOAT3& carVel, uint32_t color, uint32_t seed);
    void StepDebris(float dt);

    // Trample.
    void Stamp(const DirectX::XMFLOAT3& a, const DirectX::XMFLOAT3& b, float radius, float flatten,
               const DirectX::XMFLOAT3& dir, float mud);
    void StampBox(const DirectX::XMFLOAT3& centre, const DirectX::XMFLOAT3& fwd, float halfW, float halfL, float flatten,
                  float mud);
    uint32_t* Cell(int cx, int cz, bool create, float y);
    void TyreUpdate(const std::vector<TyreContact>& tyres, const std::vector<CarInfo>& cars, double time, float dt);
    void Decay(double time);
    void RefreshView();

    // Track and ground.
    const std::vector<Vertex>* vertices_ = nullptr;
    const std::vector<uint32_t>* indices_ = nullptr;
    const std::vector<uint8_t>* atlas_ = nullptr;
    UINT atlasW_ = 0, atlasH_ = 0;
    MeshRange track_;
    bool indexed_ = false;
    std::unique_ptr<GroundGrid> ground_;
    std::vector<uint32_t> pavedGreen_; // colours of green materials the racing lines run on (road)
    float gx0_ = 0.0f, gz0_ = 0.0f;
    static constexpr float kCell = 2.0f; // wall grid (m)
    int gnx_ = 0, gnz_ = 0;
    std::vector<uint32_t> cellStart_, cellTris_;
    mutable std::vector<uint32_t> stamp_;
    mutable uint32_t stampId_ = 0;
    mutable std::unordered_map<uint64_t, DirectX::XMFLOAT3> materialColors_;
    // Hidden originals: triangle -> saved indices (and owner slot).
    struct Saved
    {
        uint32_t a, b, c, slot;
    };
    std::unordered_map<uint32_t, Saved> saved_;
    std::vector<uint32_t> owner_; // per slot bookkeeping is in Patch::originals

    // Pool.
    uint32_t poolFirstVertex_ = kNone, poolFirstIndex_ = kNone, hiddenVertex_ = kNone;
    bool hiddenTexel_ = false;
    std::array<MeshRange, kChunkVariants> chunkMesh_{};
    std::array<float, kChunkVariants> chunkRadius_{};
    std::array<Patch, kPatchSlots> patches_{};
    std::vector<DeformVertex> records_;
    std::vector<Vertex> scratchV_;
    std::vector<uint32_t> scratchI_;
    std::vector<DirectX::XMFLOAT3> scratchPos_, scratchFace_;
    std::vector<float> scratchWeight_;
    std::vector<uint8_t> scratchMoved_;

    // Marks.
    std::vector<EnvDecalGpu> decals_; // marks [0, kMarkCapacity), mud after
    uint32_t markHead_ = 0, markCount_ = 0, mudHead_ = 0, mudCount_ = 0;
    std::unordered_map<uint32_t, ScrapeTrack> scrapes_;
    std::unordered_map<uint64_t, TyreTrack> tyreTracks_;
    std::vector<Impact> recent_;
    std::vector<double> restClock_, restStamped_; // per car: time at rest on grass, last footprint
    std::unordered_map<uint32_t, uint32_t> scrapeMarksByCar_;
    std::unordered_map<uint32_t, std::pair<uint32_t, uint64_t>> patchByCar_; // car -> slot, patch version at creation

    // Debris.
    std::array<Debris, kDebrisSlots> debris_{};
    uint32_t spawnCounter_ = 0;

    // Trample map.
    std::unordered_map<uint64_t, uint32_t> trampleIndex_;
    std::unordered_map<uint64_t, float> trampleY_; // per block: ground height (previews)
    std::vector<uint32_t> trample_;
    std::vector<uint64_t> trampleVersions_, trampleKeys_, trampleUsed_;
    uint32_t trampleCount_ = 0;
    uint64_t trampleSerial_ = 0;
    double nextDecay_ = -1.0;

    // Edits.
    std::vector<EnvBufferEdit> edits_;
    std::vector<uint64_t> editUpdate_; // per edit: the update that made it
    uint64_t editSerial_ = 0, editFloor_ = 0;

    EnvDamageView view_;
    double time_ = -1.0;
    uint64_t update_ = 0;
    uint32_t eventCounter_ = 0;
    Counters counters_;
};
