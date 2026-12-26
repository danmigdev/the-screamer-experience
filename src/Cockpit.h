#pragma once

#include "Scene.h"
#include "CockpitAdjustment.h"

// 3D cockpits, drivers and wipers of the car models, built by tools/cockpit3d.py (cockpit.bin):
// the dashboard modelled in 3D after the original in-car picture of each car (tools/dash3d.py;
// file version 1: the picture on a relief), the cabin seen from inside, seats, mirror, steering
// wheel with gloved hands, the driver, arm segments, gauge needles and wipers.
// Animated parts are separate draws with their own transforms (like the wheels): the steering
// wheel and the arms follow the steering, the needles speed and revs, the wipers sweep.
// Night (version 2): the instrument lights follow the lamp switch (lighting-weather's headlights,
// ScreamerScene::lampsOn_): the dial markings glow in the car's tint (an overlay over the faces),
// needles glow, indicator lamps (gear, headlights, shift) and displays light up, and the model's
// instrument light (one local light, CockpitDashLight) falls on the wheel, hands and dash.

enum CockpitPartKind : uint32_t
{
    kCockpitStatic = 1,
    kCockpitWheel = 2,  // steering wheel with the hands: turns about the column
    kCockpitDriver = 3, // helmet, suit, legs: leans about the hip
    kCockpitUpperL = 4, // arm segments, canonical along +Y from 0 to their length (two-bone IK)
    kCockpitUpperR = 5,
    kCockpitForeL = 6,
    kCockpitForeR = 7,
    kCockpitNeedleSpeed = 8, // needles: turn about their axis by sweep * value / full scale
    kCockpitNeedleRpm = 9,
    kCockpitNeedleAux = 10,
    kCockpitWiper = 11, // arm + blade: turns about the windscreen normal at its pivot
    // Version 2 (cockpit round 2):
    kCockpitGlow = 12,  // instrument glow overlay (dial markings, lit switches): shown while the
                        // instrument lights are on, emission p[6] x level
    kCockpitLamp = 13,  // switched lamp or display: p[6] function (CockpitLampFunction), p[7]
                        // argument (gear), p[8] emission when lit
    kCockpitCover = 14, // dial glass: drawn in the glass pass (PSGlass, g_extra.x = -1: clear, no rain)
};

enum CockpitLampFunction : uint32_t
{
    kLampInstrument = 0, // with the instrument lights (emission x level)
    kLampHeadlights = 1, // headlight indicator: on while the lamps are switched on
    kLampGear = 2,       // gear lamp: on in gear p[7] (0 = neutral, standing)
    kLampAlways = 3,     // displays: always lit (brighter at night through the emissive gain)
    kLampShift = 4,      // shift light: revs at the red line
    kLampManual = 5,     // unlit artwork behind the symbols in an alternate cockpit
};

struct CockpitPart
{
    uint32_t kind = 0;
    MeshRange mesh;
    float p[12] = {}; // pivot xyz, axis xyz, then per kind (needle: sweep, full scale; wiper: sweep, r0, r1)
    bool interiorOnly = false; // camera-side trim that overlaps the exterior shell
};

struct CockpitModel
{
    bool valid = false;
    DirectX::XMFLOAT3 eye = {};  // driver's eye (model space)
    float pitch = 0.0f;          // view pitch, rad (+ = down)
    float fov = 58.0f;           // reference vertical field of view of the original picture (deg)
    DirectX::XMFLOAT3 wiperNormal = {0, 1, 0};
    float wiperCount = 0, wiperSweep = 0, wiperR0 = 0, wiperR1 = 0;
    DirectX::XMFLOAT3 wiperPivotA = {}, wiperPivotB = {}, wiperPark = {1, 0, 0};
    DirectX::XMFLOAT3 hip = {}, shoulderL = {}, shoulderR = {};
    float upperLen = 0.33f, foreLen = 0.31f;
    DirectX::XMFLOAT3 poleL = {1, -0.7f, 0.35f};
    DirectX::XMFLOAT3 wheelCentre = {}, wheelAxis = {0, 0.37f, 0.93f};
    float steerRatio = 8.0f, wheelMax = 2.4f;
    DirectX::XMFLOAT3 wristL = {}, wristR = {}; // relative to the wheel centre, wheel straight
    float speedFull = 350.0f, rpmFull = 10000.0f, redline = 8000.0f;
    // Version 2: the instrument light (model space; range 0 = none): between the dials, towards the
    // driver's hands.
    DirectX::XMFLOAT3 dashLight = {}, dashLightDir = {0, 0, 1}, dashLightColor = {};
    float dashLightRange = 0.0f;
    // Share of lighting's flat warm cockpit fill at dusk / night (DrawItem::extra.w = -cabinFill):
    // 1 for version-1 cockpits, 0.4 for version 2 (lit by their own instruments).
    float cabinFill = 1.0f;
    bool shadedTrim = false; // allow tagged cabin trim independently of the exterior paint
    std::vector<CockpitPart> parts; // file order: static, wheel, driver, arms, needles, wipers, then
                                    // version 2's glow, lamps, dial glass
};

// Animation state of one car's cockpit.
struct CockpitAnim
{
    float speedKmh = 0.0f, rpm = 1000.0f, aux = 0.25f; // needle values (smoothed)
    float wiperTime = -1.0f;                          // time in the wiper cycle (s), < 0 = parked
    float flow = 0.0f;                                // rain drops running along the glass (m)
    DirectX::XMFLOAT3 head = {}, headVel = {};        // head offset from g-forces (model space)
    float cover = 0.0f;                               // indirect daylight lost under cover, 0..1
    float lean = 0.0f;                                // driver lean (rad)
    float prevY = 0.0f, prevVy = 0.0f;                // vertical motion of the car (bumps)
    bool started = false;
    // Last pose, for checks: wheel angle (rad), needle angles (rad), wiper angle (rad), IK error (m).
    float wheelAngle = 0.0f, speedAngle = 0.0f, rpmAngle = 0.0f, wiperAngle = 0.0f, ikError = 0.0f;
    int gear = 1;
    int lampsLit = 0; // switched lamps / displays lit in the last placement
};

// Cockpit animation of the followed car, for the headless check (--headless-dump).
struct CockpitDebug
{
    float time = 0.0f, kmh = 0.0f, rpm = 0.0f;
    int gear = 1;
    float steer = 0.0f, wheel = 0.0f;              // road-wheel and steering-wheel angles (rad)
    float needleSpeed = 0.0f, needleRpm = 0.0f;    // needle angles (rad)
    float wiper = 0.0f;                            // wiper angle (rad)
    int wiperMode = 0;                             // 0 off, 1 intermittent, 2 normal, 3 fast
    DirectX::XMFLOAT3 head = {};                   // head offset (model space, m)
    float ikError = 0.0f;                          // wrist not reached by the arms (m)
    float instruments = 0.0f;                      // instrument lights 0..1 (the lamp switch)
    int lampsLit = 0;                              // switched lamps / displays lit (kCockpitLamp)
    bool hasCockpit = false;
};

// What a car does this frame (from the kinematic model).
struct CockpitInput
{
    DirectX::XMFLOAT4X4 body; // body world matrix (model -> world)
    float dt = 0.0f;
    float speed = 0.0f; // m/s
    float kmh = 0.0f;
    float rpm01 = -1.0f; // live engine fraction of redline, negative for the speed estimate
    int gear = 0;        // live engine, 0 in neutral
    bool alternate = false; // this entry uses the second paint and panel
    bool inTunnel = false;  // independent of evening and the instrument switch
    float aLong = 0.0f; // m/s^2, + = accelerating
    float aLat = 0.0f;  // m/s^2, + = turning right
    float steer = 0.0f; // road-wheel angle, rad, + = right
    float phase = 0.0f; // wiper phase offset of this car (s)
    float instruments = 0.0f; // instrument lights 0..1 (the lamp switch: lighting-weather's headlights)
};

// The instrument light of one car (world space), for the renderer's local lights (LightCB b2).
struct CockpitLight
{
    bool valid = false;
    DirectX::XMFLOAT3 pos = {}, dir = {0, 0, 1}, color = {};
    float range = 0.0f;
};

// Wiper timing for a rain intensity: off / intermittent / normal / fast.
struct WiperTiming
{
    int mode = 0; // 0 off, 1 intermittent, 2 normal, 3 fast
    float half = 0.55f, pause = 0.0f;
    static WiperTiming ForRain(float rain);
    float Angle01(float time) const; // blade position 0 (parked) .. 1 (top of the sweep)
};

class Cockpits
{
public:
    // Appends the cockpit geometry to the scene's vertices / indices and its texels below the
    // atlas (texBase rebased). Without room in the atlas (16384 rows) the dashboard falls back
    // to its vertex colours. Returns false when the file is missing or invalid.
    bool Load(const std::wstring& path, std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
              std::vector<uint8_t>& atlas, UINT atlasW, UINT& atlasH);
    size_t Count() const { return models_.size(); }
    const CockpitModel* Model(size_t m) const { return m < models_.size() && models_[m].valid ? &models_[m] : nullptr; }

private:
    std::vector<CockpitModel> models_;
};

// Draws one car's cockpit parts (appended after the car glass draw; one draw per part, file order).
void AppendCockpitDraws(const CockpitModel& cm, const DrawItem& body, std::vector<DrawItem>& draws);
// Advances the animation (needles, wipers, head, lean) of one car.
void AnimateCockpit(const CockpitModel& cm, CockpitAnim& a, const CockpitInput& in, const WiperTiming& wipers);
// Places the cockpit parts (first = the car's first cockpit part draw) for this frame. visible:
// draw the cockpit and the driver (near cars, interior view); interior: this car carries the
// camera (its driver's body is ray traced only).
void PlaceCockpitDraws(const CockpitModel& cm, CockpitAnim& a, const CockpitInput& in, DrawItem* first,
                       bool visible, bool wipersVisible, bool interior);
// The instrument light of a car in world space (colour x level; invalid when off or absent).
CockpitLight CockpitDashLight(const CockpitModel& cm, const DirectX::XMFLOAT4X4& body, float level);
// Appends it to the frame's local lights (the camera car's only: at most one light; replaces the
// last, farthest, light when the list is full). lampLight: the Environment's lamp light (darkness).
struct LocalLightConstants;
void AppendCockpitLight(const CockpitLight& light, uint32_t car, float lampLight, LocalLightConstants& out);
// Interior camera at the driver's eye, with the head motion.
CameraState InteriorCamera(const CockpitModel& cm, const CockpitAnim& a, const DirectX::XMFLOAT4X4& body, float fovY,
                           const CockpitAdjustment& view = {}, const DirectX::XMFLOAT4& cabin = {});
struct MirrorTarget
{
    DirectX::XMFLOAT3 centre = {};
    DirectX::XMFLOAT3 extent = {};
    int mask = 0;
};
struct MirrorTargets
{
    std::array<MirrorTarget, 3> glass = {};
    const MirrorTarget* Find(CockpitAdjustment::Axis axis) const;
};
int FittedMirrors(const CockpitModel& cm, MeshRange body, const std::vector<Vertex>& vertices,
                  const std::vector<uint32_t>& indices, MirrorTargets* targets = nullptr);
// A second draw of the glass only, when the driver cannot see all of it.
struct MirrorInset
{
    DirectX::XMFLOAT4X4 viewProj = {};
    int mask = 0;
};
MirrorInset MakeMirrorInset(const CameraState& camera, const DirectX::XMFLOAT4X4& body,
                            const MirrorTarget& mirror, float aspect);
// Only used when there is no dedicated interior with its own eye.
enum class CabinSeat { Side, Centre };
CameraState InteriorCameraFromCabin(const DirectX::XMFLOAT4& cabin, const DirectX::XMFLOAT4X4& body,
                                    float fovY, CabinSeat seat);
