#pragma once

#include "Course.h"
#include "Effects.h"
#include "Input.h"
#include "ScreamerScene.h"
#include "Staged.h"

#include <future>
#include <map>
#include <memory>

struct CourseOptions
{
    size_t follow = 0;        // the player's car (camera, HUD, clock)
    uint32_t seed = 1;        // AI fork choices
    std::string route;        // "LRRL": the player's arms (empty: keys, else the AI choice)
    float clockScale = 1.0f;  // > 1: less time on the clock
    bool headless = false;    // no renderer: a slot is drawable as soon as it is loaded
    bool hd = true;           // load the legs' HD texture packs
    bool damage = true;       // car damage (feat/damage; --no-damage)
    bool originalAnim = false; // --original-anim: the waterfalls as the original's flipbook
    bool verbose = false;
    bool playerDrive = false;
    bool autopilot = false;
    std::wstring inputScript;
};

// Coast-to-coast course as a scene: the cars (models and kinematic driving of one
// ScreamerScene loaded from the first leg, its own track hidden) on rolling racing lines
// across the legs, and the legs loaded into stage slots in the background as the player
// drives (Course::WantedLegs: the current leg, the next legs of its fork; early in a leg the
// previous leg and the sibling not taken). Draws: every drawable slot's track with its leg's
// world transform, and the cars on those legs; cars on legs that are not loaded are
// simulated on their lines and not drawn. The renderer streams the slots (IStagedContent).
class CourseScene : public IScene, public IStagedContent
{
public:
    ~CourseScene() override;
    bool Load(const std::wstring& coursePath, const CourseOptions& options);

    void Update(double t, CameraMode cameraMode) override;
    const std::vector<Vertex>& Vertices() const override { return cars_->Vertices(); }
    const std::vector<uint32_t>& Indices() const override { return cars_->Indices(); }
    const std::vector<DrawItem>& Draws() const override { return draws_; }
    const CameraState& Camera() const override { return cars_->Camera(); }
    const std::vector<uint8_t>* Atlas(UINT& width, UINT& height) const override { return cars_->Atlas(width, height); }
    DirectX::XMFLOAT3 FogColor() const override { return fog_; }
    DirectX::XMFLOAT3 SkyTop() const override { return skyTop_; }
    float FogDensity() const override { return cars_->FogDensity(); }
    uint32_t SkyRow() const override { return layout_.skyRow; }
    bool BackfaceCulling() const override { return true; }
    bool Unlit() const override { return true; }
    const HdTexturePack* HdTextures() const override { return cars_->HdTextures(); }
    // Car damage (feat/damage): the cars' deformed vertices. The cars live in slot 0 of the
    // arenas with the cars scene's own vertex and index numbers, so the records match.
    const DeformSet* Deformations() const override { return cars_->Deformations(); }
    IStagedContent* Staged() const override { return const_cast<CourseScene*>(this); }
    // Lighting / weather: the lamps of the cars drawn (world space) and the lit gantry boards of
    // the legs drawn (LampKind::Fixture, car = kFixtureGroups + leg x 8 + gantry).
    const std::vector<CarLamp>* Lamps() const override { return &lamps_; }
    const std::vector<DirectX::XMFLOAT3>* CrowdCars() const override { return &cars_->CarPositions(); }
    static constexpr uint32_t kFixtureGroups = 1000;
    // Street lamps, floodlights and tunnel fixtures of the legs drawn (tools/street_lamps.py): the
    // kLegFixturesLit nearest to the view light (ScreamerScene::PickFixtureLights), in pairs
    // from car id kLegFixtureGroups.
    static constexpr uint32_t kLegFixtureGroups = 2000;
    static constexpr size_t kLegFixturesLit = 4;
    static constexpr size_t kLegPoolFixtures = 24; // the next ones as unshadowed pools (feat/lighting-tuning)

    // IStagedContent
    const StageLayout& Layout() const override { return layout_; }
    StageSlotData Slot(UINT slot) const override;
    void SetSlotReady(UINT slot, uint64_t generation) override;
    bool UploadUrgent() const override;
    const std::vector<uint8_t>* Sky(uint64_t& version) const override
    {
        version = skyVersion_;
        return sky_.empty() ? nullptr : &sky_;
    }

    const Course& GetCourse() const { return course_; }
    ScreamerScene& Cars() { return *cars_; }
    const ScreamerScene& Cars() const { return *cars_; }
    void SetPlayerIntent(int arm); // 0 left, 1 right (keys in spectator mode)
    void SetWindow(HWND hwnd, const FrontendSettings& settings) { playerInput_.SetWindow(hwnd, settings); }
    bool PlayerDrives() const { return playerDriver_ != nullptr; }
    bool CarVisible(size_t car) const { return car < carVisible_.size() && carVisible_[car]; }
    // Legs in slots now: (leg index, drawable) per leg slot.
    std::vector<std::pair<int, bool>> SlotLegs() const;
    std::string Status() const;
    int PlayerPosition() const; // 1 = ahead of every car (distance along the route; finishers first)
    void LogSummary() const; // end of a headless run: status, result, every car's route
    // The effects' ground (feat/effects): every leg placed in the world, its own grid (built on
    // the loader thread) with its placement; the version changes with the set.
    const std::vector<Effects::GroundPart>& EffectsGround(uint64_t& version) const
    {
        version = groundVersion_;
        return groundParts_;
    }
    float MaxPlayerJump() const { return maxJump_; } // m, beyond speed x dt (seam continuity)
    float LocalLightPollution() const;
    float SeamJump() const { return seamJump_; }     // m, the same around seam crossings

    static constexpr UINT kLegSlots = 3;

private:
    struct LegData
    {
        int leg = -1;
        std::vector<Vertex> vertices;  // rebased for the slot
        std::vector<uint32_t> indices; // rebased for the slot
        std::vector<MeshRange> chunks; // arena index ranges of <= kChunkTriangles (draws, BLAS)
        std::vector<DirectX::XMFLOAT3> boxes; // min, max per cluster of 2048 triangles (leg frame)
        std::vector<uint8_t> atlas;
        UINT atlasRows = 0;
        std::vector<uint8_t> sky;      // 2 x 256 x 256 RGBA (empty: none)
        DirectX::XMFLOAT3 fog = {}, skyTop = {};
        HdTexturePack hd;
        uint32_t blendLayers = 0;      // terrain blend layers written after the leg's HD rectangles
        std::vector<CarLamp> fixtures; // lights of the gantry boards (leg frame; car = gantry in the leg)
        std::vector<CarLamp> streetLights; // <leg>_lights.bin: street lamps, floods, tunnel fixtures (leg frame)
        std::shared_ptr<CollisionWorld> collision; // walls and road surface (leg frame, feat/physics)
        double collisionMs = 0.0;
        std::shared_ptr<GroundGrid> ground;        // effects' ground (leg frame, feat/effects)
        double groundMs = 0.0;
        std::shared_ptr<const std::vector<WaterfallSite>> falls; // waterfalls (leg frame): mist, spray
        size_t boards = 0;
        double seconds = 0.0;
        std::string error;
    };
    struct StageSlot
    {
        int leg = -1;
        uint64_t generation = 0;
        std::shared_ptr<LegData> data;
        std::future<std::unique_ptr<LegData>> pending;
        bool loading = false;
        uint64_t readyGeneration = 0;
        double requested = 0.0;
        bool held = false;     // no longer wanted, still drawn: in view (released once out of view)
        double heldSince = 0.0;
    };
    struct Segment
    {
        int leg = -1; // -1: straight extension
        int set = 0;
        float winStart = 0.0f, winEnd = 0.0f;
    };
    struct CarWindow
    {
        std::vector<Segment> segs;
        int current = 0;                 // segment of the car's current leg
        DirectX::XMFLOAT4X4 world;       // the car's current leg -> world
        DirectX::XMFLOAT4X4 prevWorld;   // its previous leg -> world
        int prevSet = 0;
    };

    static std::unique_ptr<LegData> LoadLegData(std::wstring path, int leg, UINT slot, StageLayout layout, bool hd,
                                                std::vector<CourseLine> legLines, bool originalAnim = false);
    static void FindFixtures(LegData& d, uint32_t vertexBase); // gantry boards -> fixtures
    void BuildLamps();
    void UpdateCollision(double now); // the cars' collision world from the legs in the slots
    void Request(UINT slot, int leg, double now, bool wait);
    void ManageSlots(double now);
    bool Drawable(int leg) const;
    // Any part of a loaded leg inside the camera's view (21:9, to the far plane): a leg is
    // released only out of view (no popping).
    bool LegInView(int leg) const;
    bool Shown(int leg) const; // wanted, or held while in view
    void PlaceActive();
    DirectX::XMFLOAT4X4 WorldOf(size_t car, int leg) const;
    void BuildWindow(size_t car);
    void StepTo(double t, CameraMode cameraMode); // cars, course rules, placement, slots
    void BlendSky(double now);
    bool PreparePlayerDriver();
    void StepPlayer(float dt);
    void ResetPlayer();
    void ComposeDraws();
    void BuildTrafficMeshes();
    void DrawTraffic(const CourseLeg& leg, const DirectX::XMFLOAT4X4& world);

    Course course_;
    CourseOptions opt_;
    std::unique_ptr<ScreamerScene> cars_;
    RoadModel playerRoad_;
    std::unique_ptr<ArcadeDrivingModel> playerDriver_;
    InputDevice playerInput_;
    Autopilot playerAutopilot_;
    float playerWheelbase_ = 2.5f;
    StageLayout layout_;
    StageSlot slots_[kLegSlots];
    uint64_t nextGeneration_ = 2; // 1 = slot 0 (cars)
    uint64_t carsReady_ = 0;
    std::vector<MeshRange> trafficMeshes_;
    std::vector<MeshRange> carMeshes_; // distinct car meshes (slot 0 acceleration structures)

    std::map<int, DirectX::XMFLOAT4X4> legWorld_; // legs placed in the player's world
    std::vector<int> active_;                      // legs the player needs (Course::WantedLegs)
    int placedFor_ = -1;                           // player's leg the placement was made for
    std::vector<CarWindow> windows_;
    std::vector<bool> carVisible_;

    std::vector<DrawItem> draws_;
    std::vector<CarLamp> lamps_;
    std::string collisionKey_;   // legs and generations the cars' collision world was (being) merged from
    std::map<int, DirectX::XMFLOAT4X4> collisionLegs_; // legs in the cars' collision world, as placed there
    struct Merge
    {
        std::future<std::unique_ptr<ScreamerScene::CollisionJob>> job;
        std::map<int, DirectX::XMFLOAT4X4> legs;
        std::string names;
        double requested = 0.0, snapshotMs = 0.0;
    };
    Merge merge_;                // the cars' collision world being merged on a worker thread
    bool merging_ = false;
    std::vector<Effects::GroundPart> groundParts_; // effects' ground of the legs in the world
    std::string groundKey_;
    uint64_t groundVersion_ = 0;
    std::vector<uint8_t> sky_;
    uint64_t skyVersion_ = 0;
    float skyBlend_ = -1.0f;
    int skyFrom_ = -1, skyTo_ = -1;
    DirectX::XMFLOAT3 fog_ = {}, skyTop_ = {};
    double lastT_ = 0.0, lastStatus_ = -100.0;
    bool stepping_ = false;  // inside a time jump: every load completes at once (see Update)
    DirectX::XMFLOAT3 lastPlayerPos_ = {};
    bool havePlayerPos_ = false;
    float maxJump_ = 0.0f;   // largest step of the player's car beyond speed x dt (m): seams
    double maxJumpAt_ = 0.0;
    float seamJump_ = 0.0f;  // the same within 0.25 s of a checkpoint (seam crossing)
};
