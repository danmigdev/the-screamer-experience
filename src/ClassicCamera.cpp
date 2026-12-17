#include "ClassicCamera.h"

#include <cmath>

// Behavioural constants of the S1 feel specification (its sections in brackets), in the original's
// world units (256 per metre) converted once to SI.
namespace
{
constexpr float kPi = 3.14159265f;
constexpr float kUnitsPerMetre = 256.0f;
constexpr float kEasingRate = 50.0f; // bases are per 1/50 s

// Chase views [2.1]: distance along the view axis, look point above the car, tilt below the road.
constexpr ClassicViewGeometry kNear = {1300.0f / kUnitsPerMetre, 300.0f / kUnitsPerMetre, 0.188496f};
constexpr ClassicViewGeometry kFar = {1700.0f / kUnitsPerMetre, 300.0f / kUnitsPerMetre, 0.125664f};
constexpr ClassicViewGeometry kCrash = {1400.0f / kUnitsPerMetre, 100.0f / kUnitsPerMetre, 0.125664f};
constexpr ClassicViewGeometry kBumper = {0.0f, kNear.up, 0.0f};

// Seconds to the stable view in the original's native recordings (#39, 20261217_195622).
// The two first-person views have the same road projection before the cockpit overlay.
float GlideSeconds(ClassicView from, ClassicView to)
{
    const bool toFar = to == ClassicView::Far;
    if (to == ClassicView::Bumper || to == ClassicView::Cockpit)
    {
        if (from == ClassicView::Near) return 1.68f;
        if (from == ClassicView::Far) return 1.86f;
        return 0.0f;
    }
    if (from == ClassicView::Bumper) return toFar ? 1.94f : 1.91f;
    if (from == ClassicView::Cockpit) return toFar ? 2.00f : 1.97f;
    return toFar ? 1.28f : 1.30f;
}

// Following [2.2].
constexpr float kAngleBase = 0.905f;  // yaw, pitch and roll
constexpr float kHeightBase = 0.5f;   // camera point height

// View blend [4].
constexpr float kBlendAngleBase = 0.625f;
constexpr float kBlendPositionBase = 0.95f;
constexpr float kBlendAngleEnd = 0.01f;                        // rad
constexpr float kBlendPositionEnd = 200.0f / kUnitsPerMetre;   // m/s: x dt per component

// Projection [5]: focal length 256 px, 400 lines, axis at 260 of 400.
constexpr float kFocalPx = 256.0f;
constexpr float kHalfHeightPx = 200.0f;
constexpr float kAxisBelowCentrePx = 60.0f;

float Decay(float base, float dt) { return std::pow(base, kEasingRate * dt); }
float Wrap(float a) { return std::remainder(a, 2.0f * kPi); }
float EaseAngle(float current, float target, float k) { return Wrap(target + Wrap(current - target) * k); }
float Ease(float current, float target, float k) { return target + (current - target) * k; }

DirectX::XMFLOAT3 Cross(const DirectX::XMFLOAT3& a, const DirectX::XMFLOAT3& b)
{
    return DirectX::XMFLOAT3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x);
}
DirectX::XMFLOAT3 Comb(const DirectX::XMFLOAT3& a, float ka, const DirectX::XMFLOAT3& b, float kb)
{
    return DirectX::XMFLOAT3(a.x * ka + b.x * kb, a.y * ka + b.y * kb, a.z * ka + b.z * kb);
}
} // namespace

ClassicViewGeometry ClassicViewParams(ClassicView view)
{
    if (view == ClassicView::Bumper || view == ClassicView::Cockpit) return kBumper;
    return view == ClassicView::Far ? kFar : view == ClassicView::Crash ? kCrash : kNear;
}

const char* ClassicViewName(ClassicView view)
{
    if (view == ClassicView::Bumper) return "bumper";
    if (view == ClassicView::Cockpit) return "cockpit";
    return view == ClassicView::Far ? "chase far" : view == ClassicView::Crash ? "crash" : "chase near";
}

float ClassicChaseCamera::FovY() { return 2.0f * std::atan(kHalfHeightPx / kFocalPx); }

float ClassicChaseCamera::AxisRaise() { return std::atan(kAxisBelowCentrePx / kFocalPx); }

void ClassicChaseCamera::Snap(const ClassicCarView& car)
{
    glideLeft_ = 0.0f;
    const ClassicViewGeometry g = ClassicViewParams(view_);
    s_ = State{};
    s_.yaw = Wrap(car.heading);
    s_.pitch = car.pitch - g.tilt;
    s_.roll = car.roll;
    s_.height = car.height + g.up - g.distance * std::sin(s_.pitch);
}

void ClassicChaseCamera::Step(const ClassicCarView& car, float dt)
{
    if (dt <= 0.0f) return;
    const ClassicViewGeometry g = ClassicViewParams(view_);
    // Height [2.2]: toward the look point plus the view axis's rise, with last update's pitch.
    s_.height = Ease(s_.height, car.height + g.up - g.distance * std::sin(s_.pitch), Decay(kHeightBase, dt));
    // Yaw toward the travel heading the shortest way round; pitch toward the road's slope minus the
    // view's tilt; roll with the road's bank.
    const float k = Decay(kAngleBase, dt);
    s_.yaw = EaseAngle(s_.yaw, car.heading, k);
    s_.pitch = Ease(s_.pitch, car.pitch - g.tilt, k);
    s_.roll = Ease(s_.roll, car.roll, k);
    if (s_.blending)
    {
        // Blend [4]: the switch's offsets fade (angles fast, position slowly) until every angle is
        // within 0.01 rad and every position component within 200 dt units.
        const float ka = Decay(kBlendAngleBase, dt), kp = Decay(kBlendPositionBase, dt);
        s_.offYaw *= ka;
        s_.offPitch *= ka;
        s_.offRoll *= ka;
        s_.offset = Comb(s_.offset, kp, s_.offset, 0.0f);
        const float end = kBlendPositionEnd * dt;
        const bool settled = std::fabs(s_.offYaw) < kBlendAngleEnd && std::fabs(s_.offPitch) < kBlendAngleEnd &&
                             std::fabs(s_.offRoll) < kBlendAngleEnd && std::fabs(s_.offset.x) < end &&
                             std::fabs(s_.offset.y) < end && std::fabs(s_.offset.z) < end;
        const bool timed = glideLeft_ > 0.0f;
        if (timed) glideLeft_ -= dt;
        if (timed ? glideLeft_ <= 1e-5f : settled)
        {
            s_.offYaw = s_.offPitch = s_.offRoll = 0.0f;
            s_.offset = DirectX::XMFLOAT3(0.0f, 0.0f, 0.0f);
            s_.blending = false;
        }
    }
}

bool ClassicChaseCamera::SelectS1(ClassicView view, const ClassicCarView& car)
{
    if (s_.blending || view == view_ || view == ClassicView::Crash || view_ == ClassicView::Crash) return false;
    const float seconds = GlideSeconds(view_, view);
    if (seconds == 0.0f)
    {
        view_ = view; // F1 and F2 share the pose, including any eased road slope and heading.
        return true;
    }
    Switch(view, car);
    glideLeft_ = seconds;
    return true;
}

bool ClassicChaseCamera::Switch(ClassicView view, const ClassicCarView& car)
{
    if (view == view_) return false;
    const Pose old = Current(car);
    view_ = view;
    Snap(car);
    const Pose now = Current(car);
    s_.offYaw = Wrap(old.yaw - now.yaw);
    s_.offPitch = old.pitch - now.pitch;
    s_.offRoll = old.roll - now.roll;
    s_.offset = DirectX::XMFLOAT3(old.point.x - now.point.x, old.point.y - now.point.y, old.point.z - now.point.z);
    s_.blending = true;
    return true;
}

ClassicChaseCamera::Pose ClassicChaseCamera::PoseOf(const State& s, ClassicView view, float carX, float carZ)
{
    // Geometry [2.1]: camera = look point - D (sin yaw cos pitch, sin pitch, cos yaw cos pitch); the
    // horizontal part from the car's position now, the height from the eased state.
    const ClassicViewGeometry g = ClassicViewParams(view);
    const float flat = g.distance * std::cos(s.pitch);
    Pose p;
    p.point = DirectX::XMFLOAT3(carX - flat * std::sin(s.yaw) + s.offset.x, s.height + s.offset.y,
                                carZ - flat * std::cos(s.yaw) + s.offset.z);
    p.yaw = Wrap(s.yaw + s.offYaw);
    p.pitch = s.pitch + s.offPitch;
    p.roll = s.roll + s.offRoll;
    return p;
}

ClassicChaseCamera::State ClassicChaseCamera::Lerp(const State& a, const State& b, float t)
{
    auto lerp = [t](float x, float y) { return x + (y - x) * t; };
    State s = b;
    s.yaw = Wrap(a.yaw + Wrap(b.yaw - a.yaw) * t);
    s.pitch = lerp(a.pitch, b.pitch);
    s.roll = lerp(a.roll, b.roll);
    s.height = lerp(a.height, b.height);
    s.offYaw = lerp(a.offYaw, b.offYaw);
    s.offPitch = lerp(a.offPitch, b.offPitch);
    s.offRoll = lerp(a.offRoll, b.offRoll);
    s.offset = DirectX::XMFLOAT3(lerp(a.offset.x, b.offset.x), lerp(a.offset.y, b.offset.y), lerp(a.offset.z, b.offset.z));
    s.blending = a.blending || b.blending;
    return s;
}

CameraState ClassicChaseCamera::ToEngine(const Pose& p)
{
    // View axis and the camera's right and up vectors, rolled about the axis (+ = right side up).
    const float cp = std::cos(p.pitch);
    const DirectX::XMFLOAT3 fwd(std::sin(p.yaw) * cp, std::sin(p.pitch), std::cos(p.yaw) * cp);
    const DirectX::XMFLOAT3 right0(std::cos(p.yaw), 0.0f, -std::sin(p.yaw));
    const DirectX::XMFLOAT3 up0 = Cross(fwd, right0);
    const float cr = std::cos(p.roll), sr = std::sin(p.roll);
    const DirectX::XMFLOAT3 up = Comb(up0, cr, right0, -sr);
    // The engine's projection is centred: looking AxisRaise() above the optical axis puts the axis
    // (the look point, i.e. the car) at 65 % of the height with the same focal length [5]. The
    // frame's edges differ slightly from the original's shifted projection (the image plane is
    // turned by that angle instead of shifted).
    const float a = AxisRaise(), ca = std::cos(a), sa = std::sin(a);
    const DirectX::XMFLOAT3 view = Comb(fwd, ca, up, sa);
    const DirectX::XMFLOAT3 viewUp = Comb(up, ca, fwd, -sa);
    CameraState c = {};
    c.eye = Comb(p.point, 1.0f, fwd, -kEyeBack);
    c.target = Comb(c.eye, 1.0f, view, 10.0f);
    c.up = viewUp;
    c.fovY = FovY();
    return c;
}
