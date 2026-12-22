#pragma once

#include "Common.h"

// Shared scene types: what the renderer needs from any content source
// (procedural test scene or original Screamer data).

enum Pattern : uint32_t
{
    kPatternFlat = 0,
    kPatternChecker = 1,
    kPatternAsphalt = 2,
    kPatternGrass = 3,
    kPatternWindows = 4,
    kPatternAtlas = 5,      // texel lookup in the scene's texture atlas (Screamer .MLB layout), opaque
    kPatternAtlasAlpha = 6, // same, palette index 0 transparent (material type 64)
    kPatternPack = 7,       // contributed content pack material (src/ContentPack.*): texBase =
                            // layer of the pack texture array (0xFFFFFFFF = none), texSize =
                            // material flags, uv = wrapping texture coordinates
    kPatternCrowd = 9,      // animated spectator (tools/crowd3d.py): flat vertex colour; uv, texBase
                            // and texSize hold its pose data (Scene.hlsl CrowdPose)
    kPatternWaterfall = 10, // falling water (tools/waterfalls.py, shaders/Water.hlsli): atlas texels as
                            // kPatternAtlasAlpha (alpha 128..254 = water share), colour = flow data
    kPatternPool = 11,      // plunge pool at the foot of a fall: no texels; uv = flow direction,
                            // colour = distances (not a surface for the cars)
};

// Patterns whose texBase / texSize address the atlas (HD tagging, staged atlas pages, texel reads).
inline bool IsAtlasPattern(uint32_t pattern)
{
    return pattern == kPatternAtlas || pattern == kPatternAtlasAlpha || pattern == kPatternWaterfall;
}

struct Vertex
{
    DirectX::XMFLOAT3 pos;
    DirectX::XMFLOAT3 normal;
    DirectX::XMFLOAT2 uv; // texels for kPatternAtlas
    uint32_t color;       // RGBA8
    uint32_t pattern;
    uint32_t texBase = 0; // linear texel address of the material in the atlas (256 texels per row)
    uint32_t texSize = 0; // max u | max v << 16
};
static_assert(sizeof(Vertex) == 48, "Vertex layout is shared with tools/export_track.py");

// Optional HD texture pack (tools/hd_textures.py): the original textures upscaled, packed in
// one atlas. Textured vertices carry their pack index + 1 in pattern bits 16..28.
// Bits 29..31 are mutually exclusive surface tags, not independent feature flags.
constexpr uint32_t kHdMaterialMask = 0x1FFFu;
constexpr uint32_t kSurfaceTagShift = 29;
constexpr uint32_t kTerrainBlendSurfaceTag = 4u;
constexpr uint32_t kCarMatteSurfaceTag = 7u; // Unpainted car underbody/liners; no clear coat.
constexpr bool HasTerrainBlend(uint32_t pattern)
{
    return (pattern >> kSurfaceTagShift) == kTerrainBlendSurfaceTag;
}
struct HdTexturePack
{
    std::vector<uint8_t> rgba; // atlas, RGBA8 (empty: only the terrain blend descriptors below)
    UINT width = 0, height = 0;
    static constexpr uint32_t kClassShift = 16;
    std::vector<uint32_t> rects; // x, y, w, (h | SCHD v2 material class << kClassShift)
    // Only these HD rectangles move into a course slot; trailing blend descriptors do not.
    uint32_t materials = 0;
};

// Textures of contributed content packs (src/ContentPack.*): one array, every layer the same
// size (mip 0, RGBA8); the renderer builds the mip chains and samples it with wrapping.
struct PackTextureArray
{
    UINT size = 0;
    UINT layers = 0;
    std::vector<uint8_t> rgba; // layers x size x size x 4
};

struct MeshRange
{
    uint32_t indexStart = 0;
    uint32_t indexCount = 0;
};

// Per-instance vertex overrides (car damage): draws that share a mesh range can each deform
// on their own. An instance replaces position, previous position (motion vectors), normal and
// adds damage shading for the vertices [firstVertex, firstVertex + vertexCount) of the static
// buffer; the vertex shader reads record (offset + vertexId - firstVertex).
struct DeformVertex
{
    DirectX::XMFLOAT3 pos;     // model space, this frame
    DirectX::XMFLOAT3 prevPos; // model space, previous frame
    DirectX::XMFLOAT3 normal;
    // 8 bits each: paint scuff, crack, darkening (broken lamp), flags (bit 0 glass, 1 panel torn
    // off, 2 hidden: the vertex shader culls triangles whose vertices carry it; bits 3..7 jet
    // scorch dose 0..31, src/DamageHeat.cpp)
    uint32_t damage;
};
static_assert(sizeof(DeformVertex) == 40, "DeformVertex layout is shared with Scene.hlsl");

struct DeformInstance
{
    uint32_t offset = 0;      // first record in DeformSet::vertices
    uint32_t firstVertex = 0; // static vertex the records start at
    uint32_t vertexCount = 0;
    MeshRange blasMesh;       // opaque draw (a car body or a scenery patch)
    MeshRange blasGlass;      // optional glass draw, sharing the same deformation records
    uint64_t version = 0;     // changes whenever the instance's records change

    const MeshRange& RayMesh(bool glass) const { return glass ? blasGlass : blasMesh; }
};

struct DeformSet
{
    std::vector<DeformVertex> vertices;
    std::vector<DeformInstance> instances;
};

struct DrawItem
{
    MeshRange mesh;
    DirectX::XMFLOAT4X4 world;
    DirectX::XMFLOAT4X4 prevWorld;
    uint32_t deform = 0xFFFFFFFFu; // DeformSet instance overriding this draw's vertices, ~0 = none
    DirectX::XMFLOAT4 tint;
    // Ray-traced clear coat over the whole draw (car paint): 0 = none, 1 = full. Glass faces
    // (pattern bit 15) and reflective HD texels reflect whatever this value is.
    float reflect = 0.0f;
    // Cabin behind the glass faces of the draw (model space, metres), for the glass look:
    // x = beltline height (lowest glass), y = roof height (highest glass), z = seat-back z,
    // w = half width of the glass at the beltline. All 0 = no cabin data (generic proportions).
    DirectX::XMFLOAT4 cabin = {0.0f, 0.0f, 0.0f, 0.0f};
    uint32_t flags = 0; // DrawFlags
    // Per-draw shader data (ObjectCB g_extra). Car glass: x = car model (wiper table), y = wiper
    // cycle time in s (< 0: parked), z = rain flow offset along the glass (m), w = speed 0..1.
    // HD material study: x = -4 minus lens radius (yzw = folded headlight centre xzy),
    // -5/-6 tyre/hub (radius, tread centre, width), -7/-8 static trim/steering (yz column axis).
    // -9 minus the hub mask fraction for original wheels in rebuilt arches (centre delta yz,
    // radius). Zero fraction keeps the full draw. Cabin xyz holds their
    // wheel-to-body rotation in modified Rodrigues parameters and cabin.w stays zero.
    // Rear lamps: x = -3, y = unlit atlas address, z = lamp intensity, w = exhaust intensity.
    DirectX::XMFLOAT4 extra = {0.0f, 0.0f, 0.0f, 0.0f};

    // Wheel presentation stays out of chassis physics, replay poses and the standard trace.
    DirectX::XMFLOAT3 wheelShift{}, prevWheelShift{};

    DirectX::XMFLOAT4X4 DisplayWorld(bool previous = false) const
    {
        DirectX::XMFLOAT4X4 pose = previous ? prevWorld : world;
        const auto& delta = previous ? prevWheelShift : wheelShift;
        if (delta.x != 0 || delta.y != 0 || delta.z != 0)
        {
            pose._41 += delta.x;
            pose._42 += delta.y;
            pose._43 += delta.z;
        }
        return pose;
    }
};

// DrawItem::flags
enum DrawFlags : uint32_t
{
    kDrawHidden = 1u,       // neither rasterised nor ray traced (cockpits of distant cars)
    kDrawNoRaster = 2u,     // ray traced only: shadows, reflections, mirror (the driver's own body
                            // in the interior view)
    kDrawGlassOverlay = 4u, // car glass blended over the rasterised cabin behind it (cockpit shown):
                            // drawn after the opaque pass; lets the sun and reflection rays through
    kDrawCarGlass = 8u,     // car glass (opaque path: shader-only cabin behind it, blocks the sun)
    kDrawFirst = 16u,       // rasterised before the other opaque draws (the interior view's own
                            // cockpit covers half the screen: the track behind it fails early-Z)
    kDrawCameraCar = 32u,   // the camera's own car (chase, interior, orbit views): the motion blur
                            // keeps it crisp (camera-car mask, src/PostFx.*); nothing else reads it
    kDrawGhost = 64u,       // the time trial's ghost car (src/Ghost.*): rasterised only (its tint.w
                            // < 0 = dithered coverage), never in the ray-tracing scene
    kDrawGroundRelief = 128u, // static track mesh: eligible ground faces can use material relief
};

// Ray-traced mirror (cockpit rear-view mirror, tools/cockpit3d.py). 8: feat/content-pipeline
// uses 7 for its pack materials.
constexpr uint32_t kPatternMirror = 8;

// Rain on the cars' glass and their wipers: the rain intensity, the wiper timing shared by all
// cars and per car model the wiper geometry (model space, 4 float4 each, see g_wipers in
// Scene.hlsl): pivot A + outer radius, pivot B + inner radius, windscreen normal + signed sweep
// (rad), parked blade direction + wiper count.
struct RainInfo
{
    static constexpr uint32_t kMaxModels = 8;
    float rain = 0.0f;       // 0..1 (0 = dry glass)
    float wiperHalf = 0.55f; // seconds per half sweep (up, or down)
    float wiperPause = 0.0f; // pause between sweeps (intermittent), s
    DirectX::XMFLOAT4 wipers[kMaxModels * 4] = {};
};

struct CameraState
{
    DirectX::XMFLOAT3 eye;
    DirectX::XMFLOAT3 target;
    float fovY;
    DirectX::XMFLOAT3 up = {0.0f, 1.0f, 0.0f}; // the interior camera rolls with the car
    // Width over height of one pixel of the picture the scene was composed for: 1 = square pixels (every scene but
    // one); the original S1 menu (src/S1MenuScene.*) keeps its 640x400 frame's tall pixels on a 4:3 screen (1.2).
    // The projection widens the view by it (vertical extent kept: Hor+).
    float pixelAspect = 1.0f;
};

// A picture fixed to the screen behind the scene (the original S1 menu's still picture, src/S1MenuScene.*), drawn by
// the sky pass instead of the sky, with no motion: its 4:3 core (texture u core0 .. core1) fills the screen height,
// centred; beyond it, on wider screens, the texture's own side extensions, then their outer columns.
struct ScreenBackdrop
{
    std::vector<uint8_t> rgba; // RGBA8
    UINT width = 0, height = 0;
    float core0 = 0.0f, core1 = 1.0f;
};

// Car lamps in world space (lighting / weather): headlights, brake lights, exhaust glow.
// They feed the local light list (spot lights with ray-traced shadows) and the glow sprites.
enum class LampKind : uint32_t
{
    Head = 0,    // white, forward
    Brake = 1,   // red, backward: dim tail light at night, bright while braking
    Exhaust = 2, // orange glow of car 6 while accelerating hard
    Fixture = 3, // static light of the scene at night (lit signs, gantry boards): a spot along dir;
                 // car = an id shared by the fixtures of one group (e.g. 1000 + gantry index)
};

enum class LampLens : uint8_t { Standard, Core, Glass };

struct CarLamp
{
    DirectX::XMFLOAT3 pos; // centre of the lit lamp area, on the body surface (world)
    DirectX::XMFLOAT3 dir; // axis the lamp faces (world, unit)
    float size = 0.1f;     // radius of the lit area (m)
    float on = 0.0f;       // 0 = off, 1 = fully lit (tail lights at night are ~0.3)
    // Fixtures only (street lamps, floodlights: tools/street_lamps.py; 0 = the look's defaults):
    // outer half angle of the cone (degrees), range (m), light colour.
    float cone = 0.0f;
    float range = 0.0f;
    DirectX::XMFLOAT3 tint = {1.0f, 0.95f, 0.85f};
    LampKind kind = LampKind::Head;
    uint32_t car = 0;
    float speed = 0.0f;    // car speed (m/s), for light trails
    float reach = 0.0f;    // fixtures: distance to the surface they light (m, SCFX "throw"); 0 = unknown
    bool inTunnel = false; // car lamps light the road even at clear noon
    LampLens lens = LampLens::Standard;
};

// Fixture lamps beyond the light list (street lamps, floodlights, tunnel lights farther away):
// their car id. BuildLocalLights gives them unshadowed light pools (LightCB pool arrays) instead
// of full lights, so they never take the cars' headlights out of the 16-light budget.
constexpr uint32_t kPoolLampCar = 0xFFFFFF00u;

enum class CameraMode
{
    Chase,
    Static, // trackside
    Orbit,  // circles the followed car (inspection, showcase)
    Interior, // driver's eye (cockpit)
    Count
};

class IScene
{
public:
    virtual ~IScene() = default;

    // Advances animation to absolute time t (seconds). prevWorld of every draw must be the
    // world matrix of the previous call (motion vectors depend on it).
    virtual void Update(double t, CameraMode cameraMode) = 0;
    // Rain on the car glass and the wipers (nullptr = no cars with glass data).
    virtual const RainInfo* Rain() const { return nullptr; }

    virtual const std::vector<Vertex>& Vertices() const = 0;
    virtual const std::vector<uint32_t>& Indices() const = 0;
    virtual const std::vector<DrawItem>& Draws() const = 0;
    virtual const CameraState& Camera() const = 0;
    // Optional per-instance vertex overrides referenced by DrawItem::deform (nullptr = none).
    virtual const DeformSet* Deformations() const { return nullptr; }

    // Optional RGBA8 atlas sampled by kPatternAtlas.
    virtual const std::vector<uint8_t>* Atlas(UINT& width, UINT& height) const
    {
        width = height = 0;
        return nullptr;
    }
    virtual DirectX::XMFLOAT3 FogColor() const { return DirectX::XMFLOAT3(0.72f, 0.80f, 0.88f); }
    virtual DirectX::XMFLOAT3 SkyTop() const { return DirectX::XMFLOAT3(0.22f, 0.42f, 0.78f); }
    virtual float FogDensity() const { return 0.0012f; }
    // Optional car lamps of the current frame (nullptr = none).
    virtual const std::vector<CarLamp>* Lamps() const { return nullptr; }
    // First atlas row of a 512x256 sky panorama stored as two 256x256 blocks; 0 = none.
    virtual uint32_t SkyRow() const { return 0; }
    // True when all triangles are consistently wound (clockwise = front, D3D default).
    virtual bool BackfaceCulling() const { return false; }
    // True for content whose textures already carry their lighting (the original draws them
    // unshaded); only shadows darken them.
    virtual bool Unlit() const { return false; }
    // Optional content streamed in slots (Staged.h, coast-to-coast course); nullptr = the
    // static Vertices() / Indices() / Atlas() above.
    virtual class IStagedContent* Staged() const { return nullptr; }
    // Optional upscaled textures (nullptr = none).
    virtual const HdTexturePack* HdTextures() const { return nullptr; }
    // Optional picture fixed to the screen behind the scene instead of the sky (nullptr = the sky).
    virtual const ScreenBackdrop* Backdrop() const { return nullptr; }
    // HD sky panorama (feat/lighting-tuning): the track's 512 x 256 sky upscaled (tools/sky_hd.py,
    // <track>_skyhd.png, RGBA8, columns as the panorama: two wraps around the horizon), or none.
    virtual const std::vector<uint8_t>* SkyHd(UINT& width, UINT& height) const
    {
        width = height = 0;
        return nullptr;
    }
    // Optional texture array of contributed content packs (nullptr = none).
    virtual const PackTextureArray* PackTextures() const { return nullptr; }
    // Optional positions (world) of the cars the crowd cheers for (pattern 9 spectators), one per
    // car and in the same order every frame; nullptr = no cars (the crowd idles).
    virtual const std::vector<DirectX::XMFLOAT3>* CrowdCars() const { return nullptr; }
    // Optional environment damage (src/EnvDamage.h, feat/env-damage): marks (decals), the grass
    // trample map and edits of the static vertex / index buffers after init (nullptr = none).
    virtual const struct EnvDamageView* EnvDamage() const { return nullptr; }
};
