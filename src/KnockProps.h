#pragma once

// Knock-over props (S1 classic, candidate c7; owner decision 2026-12-03): pieces of the drawn track
// that the original has no collision for and that stand inside the original drivable area. A car
// that reaches one tips it over about its base, away from the car: it falls under gravity, comes
// to rest on the drawn ground (not through the road or a wall), no longer blocks anything and stays
// down until the race restarts. The car keeps kKeep of its speed (the original drives through such
// objects: a small loss, no stop, no knockback).
//
// Generic: a prop is a base point and one contiguous run of track triangles around its foot; the
// caller decides which (c7: the street lamps of the local generation, <track>_lamps.json, whose
// base stands on the original's road area). Meant to be reused for other props (S1-070).

#include "S1Props.h"

#include <functional>
#include <string>
#include <vector>

struct KnockPropSource
{
    DirectX::XMFLOAT3 base = {}; // where it stands (world, m)
    uint32_t triangles = 0;      // its triangles: one contiguous run of the track mesh around its foot
    std::string name;            // logs
};

class KnockProps
{
public:
    // Speed a car keeps when it knocks a prop over: a c7 design value (owner decision 2026-12-03: a small
    // loss, no stop, no knockback; the original loses nothing driving through where these stand).
    static constexpr float kKeep = 0.95f;
    static constexpr float kReach = 6.0f;     // a prop's triangles lie within this of its base (m, plan)
    static constexpr float kFoot = 0.6f;      // its foot: triangles within this of the base axis (m, plan)
    static constexpr float kKick = 0.5f;      // first tip rate: x the car's speed over the prop's height (1/s)
    static constexpr float kMaxKick = 4.0f;   // rad/s
    static constexpr float kMinKick = 0.3f;   // rad/s (a slow touch still tips it)
    static constexpr int kMaxBounces = 4;     // then it lies still where it last met something
    static constexpr float kGravity = 9.81f;  // m/s^2
    static constexpr float kBounce = 0.25f;   // share of the rate kept (reversed) when it meets the ground
    static constexpr float kRestRate = 0.4f;  // rad/s: slower than this after a bounce, it lies still
    static constexpr float kMaxAngle = 2.4f;  // rad: tipped no further (steep slopes)
    static constexpr float kGap = 0.02f;      // kept above the ground and off the walls (m)
    static constexpr float kBandLo = 0.22f, kBandHi = 1.5f; // the car body's height band over the base (m)

    struct Prop
    {
        enum class State : uint8_t { Standing, Falling, Down };
        std::string name;
        DirectX::XMFLOAT3 base = {};  // pivot (world)
        float radius = 0.3f;          // its foot at car height (m, plan): what a car's footprint must reach
        float height = 1.0f;          // its highest point over the base (m)
        MeshRange mesh;               // its copy in the scene's static buffers (world space, standing)
        uint32_t firstTriangle = 0, triangleCount = 0; // the original run (hidden)
        std::vector<DirectX::XMFLOAT3> vertices;       // its original vertices (world)
        std::vector<DirectX::XMFLOAT3> outer;          // its vertices farther than kFoot from the base (relative to it)
        std::vector<DirectX::XMFLOAT3> points;         // of those, the ones tested while it falls (at most 50)
        State state = State::Standing;
        DirectX::XMFLOAT3 axis = {1, 0, 0}; // turn axis (horizontal, unit)
        float angle = 0.0f, rate = 0.0f;    // rad, rad/s
        // The layout keeps the original placement number even when neighbouring rows have no ground.
        uint32_t placement = ~0u;
        bool Loose() const { return placement != ~0u; }
        float yaw = 0.0f;
        float halfW = 0.0f, halfL = 0.0f;   // oriented footprint, m
        DirectX::XMFLOAT3 velocity = {};     // motion after a strike (m/s)
        DirectX::XMFLOAT3 offset = {};      // displacement from the starting point (m)
        int bounces = 0;
        float contactAngle = 0.0f;          // where it last met the ground or a wall (rad)
        uint8_t contactKind = 0;            // what it met there: 1 the ground, 2 a wall
        bool sorted = false;                // points that meet something already standing left out (first fall)
        uint32_t knockedBy = ~0u;           // car index
        double knockedAt = 0.0;             // s
    };

    // Finds every source's run in the track mesh and makes it a prop: its triangles copied to the
    // end of the static buffers (a mesh of its own, drawn with World(i)), the originals hidden
    // (degenerate). A source whose run is not found (foot, count, reach) stays as it is and is
    // named in `skipped`.
    void Build(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, const MeshRange& track,
               const std::vector<KnockPropSource>& sources, std::vector<std::string>* skipped = nullptr);
    // One copy of the model buffers, one independent pose per supported placement.
    bool Append(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, const S1Props& data,
                const std::vector<S1PropPlacement>& layout);
    size_t Count() const { return props_.size(); }
    const Prop& Get(size_t i) const { return props_[i]; }

    // Whether a car's footprint (plan: centre, unit right and forward, half extents) at height y
    // reaches standing prop i.
    bool Reaches(size_t i, float cx, float cy, float cz, float rx, float rz, float fx, float fz, float halfW,
                 float halfL, bool opponent = false) const;
    // Tips prop i over towards (dirX, dirZ) (plan, need not be unit) at the car's speed (m/s).
    void Knock(size_t i, float dirX, float dirZ, float speed, uint32_t car, double time);
    // The falling props under gravity. ground: the drawn road under (x, z) near y (false: none: the
    // level of the base counts); wall: whether the segment from a to b crosses a wall. While it falls
    // a sample of its points is tested; where it comes to rest, every point (a little less tipped if
    // one of them would be in the ground or beyond a wall).
    using GroundFn = std::function<bool(float x, float z, float yNear, float& y)>;
    using WallFn = std::function<bool(const DirectX::XMFLOAT3& a, const DirectX::XMFLOAT3& b)>;
    void Step(float dt, const GroundFn& ground, const WallFn& wall);
    // The lamps turn about their foot. Loose objects travel and spin about their centre.
    DirectX::XMMATRIX World(size_t i) const;
    // Every prop standing again (a race restarts).
    void Reset();
    // A replay shows prop i as the race had it (S1-072 increment 6: its state, turn axis and angle as recorded).
    void SetPose(size_t i, Prop::State state, const DirectX::XMFLOAT3& axis, float angle,
                 const DirectX::XMFLOAT3& offset = {});

private:
    void StepLoose(Prop& p, float dt, const GroundFn& ground, const WallFn& wall);
    // Whether prop p turned by `angle` meets the ground or a wall: any of `pts` (relative to the base)
    // below the ground under it (+ kGap) or beyond a wall seen from its foot.
    // Returns 0 (nothing), 1 (the ground) or 2 (a wall).
    int Meets(const Prop& p, const std::vector<DirectX::XMFLOAT3>& pts, float angle, const GroundFn& ground,
              const WallFn& wall) const;
    // The largest angle up to `angle` at which `pts` meet nothing (bisection from upright).
    float Clear(const Prop& p, const std::vector<DirectX::XMFLOAT3>& pts, float angle, const GroundFn& ground,
                const WallFn& wall) const;
    std::vector<Prop> props_;
};
