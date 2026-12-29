// Unit tests of the classic S1 driving model (src/ClassicDriving.*), its chase camera
// (src/ClassicCamera.*) and its test driver (src/ClassicTestDriver.*): the planar core, the fixed
// 50 Hz step, the contact world (drivable area, walls, rough ground, car circles) on synthetic
// geometry and, on a synthetic ring road, the road contact and the test driver. Every car and track number here is synthetic (a generic
// car, invented zones); nothing is read from the original files. Also the choice of the driving
// model (src/DrivingChoice.*). Build and run with tools\test_classic_driving.bat.

#include "CarCollision.h"
#include "ClassicDriving.h"
#include "S2Chase.h"
#include "S1RivalPace.h"
#include "S1RivalLine.h"
#include "Input.h"
#include "ClassicTestDriver.h"
#include "Cockpit.h"
#include "CollisionWorld.h"
#include "Common.h"
#include "ContentIndex.h"
#include "DrivingChoice.h"
#include "KnockProps.h"
#include "Surfaces.h"

#include <algorithm>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <fstream>
#include <functional>

using namespace DirectX;

namespace
{
int g_failures = 0, g_checks = 0;

void Check(bool ok, const char* fmt, ...)
{
    ++g_checks;
    char text[512];
    va_list args;
    va_start(args, fmt);
    std::vsnprintf(text, sizeof(text), fmt, args);
    va_end(args);
    std::printf("%s %s\n", ok ? "PASS" : "FAIL", text);
    if (!ok) ++g_failures;
}

constexpr float kPi = 3.14159265f;
// The classic panel readout per m/s [feel 8]: 0.017 per world unit/s, 256 units per metre.
constexpr float kReadout = 0.017f * 256.0f;
constexpr float kDt = 1.0f / 60.0f;
constexpr float kFull = 1023.0f / 1024.0f; // a control at full scale steers 1023/1024 of the lock

// A generic synthetic car with invented round values (no original record): top speed parameter
// 76 m/s, redline 9600 rpm, grip 0.9, pull 1150 rpm/s, automatic, six gears (the top gear reaches
// the top speed).
ClassicCarSpec GenericCar()
{
    ClassicCarSpec c;
    c.index = 0;
    c.model = 0;
    c.automatic = true;
    c.vmax = 76.0f;
    c.redline = 9600.0f;
    c.grip = 0.9f;
    c.pull = 1150.0f;
    c.gears = 6;
    const float ratios[6] = {250.0f, 175.0f, 120.0f, 90.0f, 65.0f, 44.0f};
    for (int g = 0; g < 6; ++g) c.ratios[g] = ratios[g];
    return c;
}

ClassicGeometry Geometry()
{
    ClassicGeometry g;
    g.wheelbase = 2.6f;
    g.frontAxle = 1.3f;
    g.rearAxle = -1.3f;
    g.halfTrack = 0.85f;
    return g;
}

DriveInput Input(float throttle, float brake, float steer)
{
    DriveInput in;
    in.throttle = throttle;
    in.brake = brake;
    in.steer = steer;
    return in;
}

// As a keyboard player gives it: throttle and steering full scale, the brake a held key.
DriveInput Keys(float throttle, float brake, float steer)
{
    DriveInput in = Input(throttle, brake, steer);
    in.brakeKey = true;
    return in;
}

// A joystick axis for the steering.
DriveInput Stick(float throttle, float brake, float steer)
{
    DriveInput in = Input(throttle, brake, steer);
    in.steerAxis = true;
    return in;
}

// Fraction left of a quantity easing with base b (per 1/50 s) after t seconds.
float Left(float base, float t) { return std::pow(base, 50.0f * t); }

ClassicGround Ground(float k)
{
    ClassicGround g;
    g.slideFactor = k;
    return g;
}

// The cornering load of the specification at full steering lock (m^2/s^3), for slide factor k.
float FullLockLoad(const ClassicCore& core, float v, float k)
{
    return k * v * v * v * std::tan(core.SteerLock(v)) / Geometry().wheelbase;
}

// Speed where the full-lock load reaches the car's limit (bisection).
float SlideOnsetSpeed(const ClassicCore& core, float k)
{
    float lo = 1.0f, hi = GenericCar().vmax;
    for (int i = 0; i < 60; ++i)
    {
        const float mid = 0.5f * (lo + hi);
        (FullLockLoad(core, mid, k) > core.LoadLimit() ? hi : lo) = mid;
    }
    return 0.5f * (lo + hi);
}

// ---- Engine: acceleration milestones, top speed, frame-rate independence ----------------------

struct Milestones
{
    float t100 = -1, t200 = -1, t300 = -1, top = 0;
};

Milestones Accelerate(float dt)
{
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, 0);
    Milestones m;
    const DriveInput in = Input(1, 0, 0);
    float t = 0;
    for (int i = 0; t < 45.0f; ++i)
    {
        core.Step(in, Ground(0), dt);
        t = float(i + 1) * dt;
        const float kmh = core.Speed() * kReadout; // panel readout units
        if (m.t100 < 0 && kmh >= 100) m.t100 = t;
        if (m.t200 < 0 && kmh >= 200) m.t200 = t;
        if (m.t300 < 0 && kmh >= 300) m.t300 = t;
        m.top = std::max(m.top, kmh);
    }
    return m;
}

void TestAcceleration()
{
    // The generic car from standstill at full throttle (wheelspin launch [6.2], then the gears):
    // readout 100 / 200 / 300 at the times this model gives for it (derived once from the model,
    // 60 Hz; they guard against unintended changes), and the top speed of the rule
    // vmax - 1000 units/s on flat ground [6.1].
    const Milestones m = Accelerate(kDt);
    std::printf("     acceleration at 60 Hz: readout 100 at %.3f s, 200 at %.3f s, 300 at %.3f s, top %.2f\n", m.t100,
                m.t200, m.t300, m.top);
    Check(std::fabs(m.t100 - 4.85f) <= 0.05f && std::fabs(m.t200 - 10.40f) <= 0.05f && std::fabs(m.t300 - 14.58f) <= 0.05f,
          "readout 100 / 200 / 300 at %.2f / %.2f / %.2f s (model values 4.85 / 10.40 / 14.58 +- 0.05)", m.t100, m.t200,
          m.t300);
    const float top = (GenericCar().vmax - 1000.0f / 256.0f) * kReadout;
    Check(std::fabs(m.top - top) <= 0.01f, "top speed readout %.2f (vmax - 1000 units/s: %.2f)", m.top, top);
    for (float rate : {30.0f, 120.0f})
    {
        const Milestones o = Accelerate(1.0f / rate);
        const float worst = std::max({std::fabs(o.t100 - m.t100), std::fabs(o.t200 - m.t200), std::fabs(o.t300 - m.t300)});
        Check(worst <= 0.1f && std::fabs(o.top - m.top) < 0.2f,
              "frame-rate independence at %.0f Hz: milestones within %.3f s of 60 Hz (<= 0.1)", rate, worst);
    }
}

// ---- Controls: steering keys, the stick, the brake key ---------------------------------------

void TestKeySteering()
{
    // Sample the documented speed curve independently of steering input and key easing.
    const ClassicCarSpec car = GenericCar();
    const ClassicCore probe(car, Geometry());
    const float degrees = 180.0f / kPi;
    Check(std::fabs(probe.SteerLock(0.0f) * degrees - 18.0f) < 1e-4f &&
              std::fabs(probe.SteerLock(0.25f * car.vmax) * degrees - 9.5f) < 1e-4f &&
              std::fabs(probe.SteerLock(car.vmax) * degrees - 1.0f) < 1e-4f,
          "steering lock at rest, one quarter speed and top speed is 18, 9.5 and 1 degree");
    // A steering key: the target is the full lock at once, and only the model eases (base 0.90
    // per 1/50 s, time constant 0.19 s). Standing still, so the lock stays 18 deg.
    for (float rate : {30.0f, 50.0f, 60.0f, 120.0f})
    {
        const float dt = 1.0f / rate;
        ClassicCore core(GenericCar(), Geometry());
        core.Reset(0, 0, 0, 0);
        const float lock = core.SteerLock(0.0f) * kFull;
        float worst = 0.0f, t63 = -1.0f, t95 = -1.0f, t99 = -1.0f;
        int i = 0;
        for (; float(i) * dt < 1.2f; ++i)
        {
            core.Step(Keys(0, 0, 1), Ground(0), dt);
            const float t = float(i + 1) * dt;
            const float f = core.SteerAngle() / lock;
            worst = std::max(worst, std::fabs(f - (1.0f - Left(0.90f, t))));
            if (t63 < 0 && f >= 1.0f - std::exp(-1.0f)) t63 = t;
            if (t95 < 0 && f >= 0.95f) t95 = t;
            if (t99 < 0 && f >= 0.99f) t99 = t;
        }
        // Release: back to the centre at the same rate.
        const float from = core.SteerAngle();
        float worstBack = 0.0f;
        for (int j = 0; float(j) * dt < 0.6f; ++j)
        {
            core.Step(Keys(0, 0, 0), Ground(0), dt);
            worstBack = std::max(worstBack, std::fabs(core.SteerAngle() - from * Left(0.90f, float(j + 1) * dt)) / lock);
        }
        if (rate == 60.0f)
            std::printf("     key steering at 60 Hz: 63%% of the lock at %.3f s, 95%% at %.3f s, 99%% at %.3f s\n", t63, t95,
                        t99);
        Check(worst < 1e-4f && worstBack < 1e-4f,
              "key steering at %.0f Hz follows 1 - 0.90^(50 t) in and out (worst %.2g of the lock); 63%% at %.3f s", rate,
              std::max(worst, worstBack), t63);
        Check(std::fabs(t63 - 0.19f) <= dt + 1e-4f && std::fabs(t95 - 0.569f) <= dt + 1e-4f,
              "key steering at %.0f Hz: 63%% at %.3f s (0.19), 95%% at %.3f s (0.57)", rate, t63, t95);
    }
    // A 0.1 s tap reaches 41 % of the lock (1 - 0.9^5), then eases back.
    ClassicCore tap(GenericCar(), Geometry());
    tap.Reset(0, 0, 0, 0);
    for (int i = 0; i < 6; ++i) tap.Step(Keys(0, 0, -1), Ground(0), kDt);
    const float peak = -tap.SteerAngle() / (tap.SteerLock(0.0f) * kFull);
    Check(std::fabs(peak - (1.0f - Left(0.90f, 0.1f))) < 1e-4f, "a 0.1 s key tap reaches %.3f of the lock (1 - 0.9^5 = %.3f)",
          peak, 1.0f - Left(0.90f, 0.1f));

    // Moving: the target follows the lock at the current speed; full lock within the 95 % time.
    ClassicCore moving(GenericCar(), Geometry());
    moving.Reset(0, 0, 0, 40.0f);
    float reached = -1.0f;
    for (int i = 0; i < 90; ++i)
    {
        moving.Step(Keys(0, 0, 1), Ground(0), kDt);
        if (reached < 0 && moving.SteerAngle() >= 0.95f * moving.SteerLock(moving.Speed())) reached = float(i + 1) * kDt;
    }
    Check(reached > 0.5f && reached < 0.65f, "at 40 m/s a held key reaches 95%% of the lock in %.3f s", reached);
}

void TestS2Chase()
{
    for (float rear : {1.0f, 1.8f, 2.7f, 4.0f})
    {
        const float d = s2chase::Distance(rear);
        const float down = std::atan2(2.6f, d - rear) - std::atan2(1.6f, d + 6.0f);
        const float row = 0.5f + std::tan(down) / (2 * std::tan(DirectX::XMConvertToRadians(31.0f)));
        Check(d > rear && std::abs(row - 0.87f) < 0.001f, "rear footprint in chase view");
    }
    CollisionWorld::Box car{};
    car.base = {12, 0, 5};
    car.fwd = {1, 0, 0};
    car.halfL = 2.0f;
    Check(s2chase::Distance(car, {11.5f, 0, 5}) == s2chase::Distance(1.5f),
          "chase uses the rear overhang relative to the pose origin");
}

void TestDrivingBindings()
{
    using B = DrivingBindings;
    FrontendSettings s;
    InputDevice device;
    auto& controls = s.bindings;
    auto read = [&](int key, XINPUT_GAMEPAD pad = {}) {
        std::array<bool, B::Count> keys{};
        for (int i = 0; i < B::Count; ++i)
            keys[i] = controls.Held(i, [key](int vk) { return key == vk; });
        return device.Map(keys, pad, 0.02f);
    };
    device.SetWindow(nullptr, s);
    Check(controls.Valid() && read('W').raw.throttle == 1 && read(VK_UP).raw.throttle == 1 &&
          read('S').raw.brakeKey && read('A').raw.steer == -1 && read(VK_RIGHT).raw.steer == 1,
          "default keyboard directions and alternatives");
    Check(read(VK_LMENU).gearStep == 1 && read(VK_LMENU).gearStep == 0 &&
          read(VK_LCONTROL).gearStep == -1 && read(VK_LCONTROL).gearStep == 0, "one shift per key press");
    XINPUT_GAMEPAD pad{};
    pad.wButtons = XINPUT_GAMEPAD_A | XINPUT_GAMEPAD_X;
    const auto face = read(0, pad);
    Check(face.raw.throttle == 1 && face.raw.brakeKey && face.drive.throttle == 1 && face.drive.brake == 1,
          "default face buttons");
    pad = {};
    pad.bLeftTrigger = 91;
    pad.bRightTrigger = 211;
    const auto triggers = read(0, pad);
    Check(triggers.raw.throttle == 1 && !triggers.raw.brakeKey && triggers.raw.brake == ClassicHalfAxis(91.0f / 255) &&
          triggers.drive.throttle == 211.0f / 255 && triggers.drive.brake == 91.0f / 255, "analog trigger scaling");
    Check(controls.Assign(B::Throttle, false, 'Q') == B::Result::Assigned &&
          controls.Assign(B::Brake, false, 'Q') == B::Result::Assigned &&
          controls.Assign(B::Left, true, B::RightNeg) == B::Result::Assigned &&
          controls.Assign(B::Right, true, B::RightPos) == B::Result::Assigned &&
          controls.Assign(B::GearUp, true, B::LB) == B::Result::Assigned &&
          controls.Assign(B::Throttle, true, B::DUp) == B::Result::Assigned, "remap, including keyboard and pad swaps");
    device.SetWindow(nullptr, s);
    Check(read('W').raw.throttle == 0 && read(VK_DOWN).raw.throttle == 1 && read('Q').raw.brakeKey,
          "key assignment replaces both previous alternatives");
    pad = {};
    pad.sThumbLX = 32767;
    pad.sThumbRX = -7000;
    pad.bRightTrigger = 255;
    pad.wButtons = XINPUT_GAMEPAD_A;
    const auto old = read(0, pad);
    Check(old.raw.throttle == 0 && !old.raw.steerAxis, "former button and stick no longer steer or accelerate");
    pad.sThumbRX = -26000;
    pad.wButtons |= XINPUT_GAMEPAD_DPAD_UP | XINPUT_GAMEPAD_LEFT_SHOULDER;
    const auto active = read(0, pad);
    Check(active.raw.throttle == 1 && active.drive.throttle == 1 && active.raw.steerAxis &&
          active.raw.steer < -0.75f && active.drive.steer < 0 && active.gearStep == 1 &&
          read(0, pad).gearStep == 0, "second stick and remapped pad button operate both driving paths");
    pad.wButtons = XINPUT_GAMEPAD_RIGHT_SHOULDER;
    Check(read(0, pad).gearStep == -1, "other shoulder after swap");
    pad.sThumbRX = 16000;
    s.padDeadzone = 0.6f;
    device.SetWindow(nullptr, s);
    Check(read(0, pad).raw.steer == 0, "changed dead zone on assigned right stick");
    Check(read(VK_RIGHT, pad).raw.steer == 1, "dead zone leaves keyboard steering alone");
    Check(controls.Assign(B::Brake, false, 'A') == B::Result::Conflict &&
          controls.Assign(B::Brake, false, 'R') == B::Result::Reserved &&
          controls.Assign(B::Brake, true, -1) == B::Result::Reserved && read('Q').raw.brakeKey,
          "refuse alternate collisions and reserved controls without losing the previous binding");
}

void TestLocalS2Input()
{
    using B = DrivingBindings;
    InputDevice device;
    device.SetWindow(nullptr, FrontendSettings{});
    device.SetLocalS2(true);
    std::array<bool, B::Count> keys{};
    XINPUT_GAMEPAD pad{};
    auto sample = [&](bool focus, bool connected) {
        return device.Sample(keys, pad, 0.02f, focus, connected, false, false, false);
    };
    keys[B::Right] = keys[B::Throttle] = keys[B::GearUp] = true;
    const auto atStart = sample(true, false);
    Check(atStart.drive.steer > 0 && atStart.drive.throttle == 1 && !atStart.gearStep,
          "grid accepts held steering and throttle without a new shift");
    const auto lost = sample(false, false);
    Check(!lost.drive.steer && !lost.drive.throttle && !lost.gearStep, "focus loss clears driving state immediately");
    Check(!sample(true, false).gearStep, "held shift across focus return");
    keys.fill(false);
    sample(true, false);
    pad.wButtons = XINPUT_GAMEPAD_Y | XINPUT_GAMEPAD_START;
    pad.sThumbLX = 30000;
    const auto plug = sample(true, true);
    Check(!plug.start && !plug.reset && plug.drive.steer > 0, "held buttons at reconnect are neutral");
    pad.wButtons = 0;
    sample(true, true);
    pad.wButtons = XINPUT_GAMEPAD_Y | XINPUT_GAMEPAD_START;
    const auto press = sample(true, true);
    const auto hold = sample(true, true);
    Check(press.reset && press.start && !hold.reset && !hold.start, "fresh pad actions fire exactly once");
    const auto unplug = sample(true, false);
    Check(!unplug.drive.steer && !unplug.raw.steerAxis && !unplug.reset, "device removal clears analogue input");
    device.RestartRace();
    const auto restarted = sample(true, true);
    Check(!restarted.start && !restarted.reset && restarted.drive.steer > 0, "restart consumes held actions");
}

void TestStickSteering()
{
    for (float setting : {0.10f, 0.24f, 0.40f})
    {
        const int cutoff = int(std::lround(32767.0f * setting));
        for (int delta : {-1, 0, 1})
        {
            const int16_t v = int16_t(cutoff + delta);
            const auto sticks = DrivingSticks::Read(v, -v, -v, v, setting);
            const auto positive = sticks.leftX;
            Check((positive.curved > 0) == (delta > 0) && (positive.linear > 0) == (delta > 0),
                  "pad: movement starts immediately after the configured cutoff");
            Check(positive.linear == -sticks.rightX.linear && positive.linear == sticks.rightY.linear &&
                      positive.linear == -sticks.leftY.linear && positive.curved == -sticks.rightX.curved &&
                      positive.curved == sticks.rightY.curved && positive.curved == -sticks.leftY.curved,
                  "pad: both sticks and signs use the same threshold");
            if (delta > 0)
                Check(ClassicAxis(positive.linear) == float(v) / 32767.0f, "classic pad keeps its linear position");
        }
    }
    const auto ends = DrivingSticks::Read(-32768, 32767, 2700, -2700, 0.05f);
    Check(ends.leftX.linear == -1 && ends.leftX.curved == -1 && ends.leftY.linear == 1 && ends.leftY.curved == 1,
          "pad: both physical endpoints saturate");
    Check(ends.rightX.linear > 0 && ClassicAxis(ends.rightX.linear) == 0,
          "classic pad still applies its own threshold");

    // Dead zone below 102 of 1023, clamp at full scale, no response curve; odd.
    Check(ClassicAxis(0.0f) == 0.0f && ClassicAxis(0.09f) == 0.0f && ClassicAxis(-0.0996f) == 0.0f &&
              ClassicAxis(0.1f) == 0.1f && ClassicAxis(-0.5f) == -0.5f && ClassicAxis(1.4f) == 1.0f &&
              ClassicAxis(-1.00003f) == -1.0f && ClassicAxis(std::nanf("")) == 0.0f,
          "axis: dead zone below 102/1023, linear, clamped");
    bool odd = true;
    for (int i = -1100; i <= 1100; ++i) odd &= ClassicAxis(float(i) / 1023.0f) == -ClassicAxis(-float(i) / 1023.0f);
    Check(odd, "axis mapping is odd (left and right alike)");

    // In shape: the stick sets the angle directly, in the same step.
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, 30.0f);
    bool direct = true;
    for (float a : {0.5f, -0.3f, 0.05f, 1.0f, -2.0f, 0.0f})
    {
        const float lock = core.SteerLock(core.Speed());
        core.Step(Stick(0, 0, a), Ground(0), kDt);
        direct &= std::fabs(core.SteerAngle() - ClassicAxis(a) * kFull * lock) < 1e-6f;
    }
    Check(direct, "stick in the normal state: angle = axis x lock at once (dead zone and clamp applied)");

    // Sliding: the stick is a target eased with base 0.925.
    ClassicCore slide(GenericCar(), Geometry());
    slide.Reset(0, 0, 0, 60.0f);
    for (int i = 0; i < 40 && !slide.Sliding(); ++i) slide.Step(Stick(1, 0, 1), Ground(1), kDt);
    const bool sliding = slide.Sliding();
    const float before = slide.SteerAngle(), target = -0.5f * kFull * slide.SteerLock(slide.Speed());
    slide.Step(Stick(0, 0, -0.5f), Ground(1), kDt);
    const float expect = target + (before - target) * Left(0.925f, kDt);
    Check(sliding && std::fabs(slide.SteerAngle() - expect) < 1e-5f,
          "stick while sliding: eased with base 0.925 (%.4f rad, expected %.4f)", slide.SteerAngle(), expect);
}

void TestBrakeKey()
{
    for (float rate : {30.0f, 60.0f, 120.0f})
    {
        const float dt = 1.0f / rate;
        ClassicCore core(GenericCar(), Geometry());
        core.Reset(0, 0, 0, 30.0f);
        float worst = 0.0f;
        for (int i = 0; float(i) * dt < 0.6f; ++i)
        {
            core.Step(Keys(0, 1, 0), Ground(0), dt);
            worst = std::max(worst, std::fabs(core.Brake() - (1.0f - Left(0.91f, float(i + 1) * dt))));
        }
        const float held = core.Brake();
        core.Step(Keys(0, 0, 0), Ground(0), dt);
        Check(worst < 1e-4f && std::fabs(held - (1.0f - Left(0.91f, 0.6f))) < 0.02f && core.Brake() == 0.0f,
              "brake key at %.0f Hz rises as 1 - 0.91^(50 t) (worst %.2g, %.3f after 0.6 s), released to 0 at once", rate,
              worst, held);
    }
    // The ramp's effect on the speed: 0.3 vmax/s x the ramped amount (no lock at 30 m/s).
    ClassicCore key(GenericCar(), Geometry()), coast(GenericCar(), Geometry());
    key.Reset(0, 0, 0, 30.0f);
    coast.Reset(0, 0, 0, 30.0f);
    float expected = 0.0f;
    for (int i = 0; i < 30; ++i)
    {
        key.Step(Keys(0, 1, 0), Ground(0), kDt);
        coast.Step(Keys(0, 0, 0), Ground(0), kDt);
        expected += (1.0f - Left(0.91f, float(i + 1) * kDt)) * 0.3f * GenericCar().vmax * kDt;
    }
    const float lost = coast.Speed() - key.Speed();
    // (The braked car's engine brakes a little less at its lower speed: 3 % tolerance.)
    Check(key.BrakeLock() == 0.0f && std::fabs(lost / expected - 1.0f) < 0.03f,
          "brake key for 0.5 s at 30 m/s: %.2f m/s more lost than coasting (ramp integral %.2f)", lost, expected);
    // An axis (trigger) maps directly.
    ClassicCore axis(GenericCar(), Geometry());
    axis.Reset(0, 0, 0, 30.0f);
    axis.Step(Input(0, 0.6f, 0), Ground(0), kDt);
    Check(axis.Brake() == 0.6f, "brake axis maps directly (%.3f)", axis.Brake());
}

// ---- Wheelspin launch from standstill --------------------------------------------------------

struct Launch
{
    float entry = -1, exit = -1, entryRpm = 0, entrySpeed = 0, exitSpeed = 0, exitRpm = 0;
    float accel = 0, rpmFall = 0, spin = 0, yaw = 0;
    bool cut = true, gear1 = true;
};

Launch RunLaunch(const ClassicCarSpec& car, float dt, const std::function<DriveInput(float)>& script, float seconds = 4.0f)
{
    ClassicCore core(car, Geometry());
    core.Reset(0, 0, 0, 0);
    Launch l;
    float vPrev = 0, rpmPrev = 0;
    bool was = false;
    int steps = 0;
    for (int i = 0; float(i) * dt < seconds; ++i)
    {
        const float t = float(i + 1) * dt;
        core.Step(script(float(i) * dt), Ground(0), dt);
        if (core.Launching())
        {
            if (!was)
            {
                l.entry = t;
                l.entryRpm = core.Rpm();
                l.entrySpeed = core.Speed();
            }
            else
            {
                // The power for a step is decided before first gear engages: cut from the next one.
                l.cut &= core.Throttle() == 0.0f;
                if (++steps == 1)
                {
                    l.accel = (core.Speed() - vPrev) / dt;
                    l.rpmFall = (rpmPrev - core.Rpm()) / dt;
                }
            }
            l.gear1 &= core.Gear() == 1;
            l.spin = std::max(l.spin, core.WheelspinSpeed());
        }
        else if (was && l.exit < 0)
        {
            l.exit = t;
            l.exitSpeed = vPrev; // where the launch left the car
            l.exitRpm = rpmPrev;
            l.yaw = core.Yaw();
        }
        was = core.Launching();
        vPrev = core.Speed();
        rpmPrev = core.Rpm();
    }
    return l;
}

void TestLaunch()
{
    const ClassicCarSpec car = GenericCar();
    const auto full = [](float) { return Keys(1, 0, 0); };
    const Launch l = RunLaunch(car, kDt, full);
    std::printf("     launch: entry %.3f s at %.0f rpm, %.3f m/s^2, rpm -%.0f /s, wheelspin up to %.2f m/s, "
                "end %.3f s at %.3f m/s, %.0f rpm\n",
                l.entry, l.entryRpm, l.accel, l.rpmFall, l.spin, l.exit, l.exitSpeed, l.exitRpm);
    Check(l.entry > 0 && l.entryRpm > 6000.0f * car.grip && l.entrySpeed < 0.01f,
          "full throttle from standstill: first gear engages into a launch at %.3f s (%.0f rpm > 6000 g)", l.entry, l.entryRpm);
    Check(std::fabs(l.accel - 1000.0f / 256.0f) < 1e-3f && std::fabs(l.rpmFall - 500.0f) < 0.5f,
          "launch: fixed %.3f m/s^2 (1000 units/s^2 = 3.906), revs fall %.1f rpm/s (500)", l.accel, l.rpmFall);
    Check(l.cut && l.gear1 && l.spin > 3.0f, "launch: engine throttle cut, first gear, wheelspin flagged (%.2f m/s)", l.spin);
    Check(l.exit > 0 && std::fabs(l.exitSpeed - 2000.0f / 256.0f) < 1e-3f &&
              std::fabs(l.exit - l.entry - (2000.0f / 256.0f) / (1000.0f / 256.0f)) <= 2.0f * kDt,
          "launch ends on reaching 2000 units/s (%.3f m/s) after %.3f s (2.0)", l.exitSpeed, l.exit - l.entry);

    // Accelerate let go during the launch ends it.
    const Launch released = RunLaunch(car, kDt, [&](float t) { return Keys(t < l.entry + 0.5f ? 1.0f : 0.0f, 0, 0); });
    Check(released.exit > 0 && released.exit < l.entry + 0.55f && released.exitSpeed < 3.0f,
          "launch ends when Accelerate is let go (%.3f s, %.2f m/s)", released.exit, released.exitSpeed);
    // An input under 200 of 1023 does not count as Accelerate held.
    const Launch light = RunLaunch(car, kDt, [&](float t) { return Keys(t < l.entry + 0.5f ? 1.0f : 0.19f, 0, 0); });
    Check(light.exit > 0 && light.exit < l.entry + 0.55f, "an input of 0.19 (< 200/1023) ends it too (%.3f s)", light.exit);

    // Revs down to 6000 g end it before the speed: grip 1.35 (6000 g = 8100 rpm).
    ClassicCarSpec grippy = car;
    grippy.grip = 1.35f;
    const Launch revs = RunLaunch(grippy, kDt, full);
    Check(revs.entry > 0 && revs.exit > 0 && revs.exitSpeed < 7.0f && revs.exitRpm <= 8100.0f + 1.0f &&
              revs.exitRpm > 8100.0f - 500.0f * kDt - 1.0f,
          "grip 1.35: the launch ends when the revs reach 6000 g (%.0f rpm at %.2f m/s)", revs.exitRpm, revs.exitSpeed);
    // Revs under 6000 g when first gear engages: no launch (grip 1.5: 6000 g = 9000 rpm).
    ClassicCarSpec sticky = car;
    sticky.grip = 1.5f;
    const Launch none = RunLaunch(sticky, kDt, full);
    Check(none.entry < 0, "grip 1.5: first gear engages under 6000 g rpm, no launch");

    // Steering during the launch: eased with base 0.94, and it swings the heading at 15 x the
    // angle per second (0.3 x angle per frame at 50 fps) on top of the turn about the rear axle.
    ClassicCore core(car, Geometry());
    core.Reset(0, 0, 0, 0);
    while (!core.Launching()) core.Step(Keys(1, 0, 0), Ground(0), kDt);
    bool eased = true, swing = true;
    for (int i = 0; i < 40 && core.Launching(); ++i)
    {
        const float before = core.SteerAngle(), target = kFull * core.SteerLock(core.Speed()), yaw = core.Yaw();
        core.Step(Keys(1, 0, 1), Ground(0), kDt);
        if (!core.Launching()) break;
        eased &= std::fabs(core.SteerAngle() - (target + (before - target) * Left(0.94f, kDt))) < 1e-6f;
        const float dyaw = std::remainder(core.Yaw() - yaw, 2.0f * kPi);
        swing &= std::fabs(dyaw - (core.TurnRate() + 15.0f * core.SteerAngle()) * kDt) < 1e-5f;
    }
    Check(eased, "launch: steering eases with base 0.94");
    Check(swing, "launch: heading swing 15 x steering angle per second plus the steered turn");

    // Frame-rate independence of the launch with full key lock: heading at its end.
    const auto turning = [](float) { return Keys(1, 0, 1); };
    const Launch l60 = RunLaunch(car, kDt, turning);
    float worstYaw = 0.0f, worstEnd = 0.0f;
    for (float rate : {30.0f, 50.0f, 120.0f})
    {
        const Launch o = RunLaunch(car, 1.0f / rate, turning);
        worstYaw = std::max(worstYaw, std::fabs(std::remainder(o.yaw - l60.yaw, 2.0f * kPi)));
        worstEnd = std::max(worstEnd, std::fabs((o.exit - o.entry) - (l60.exit - l60.entry)));
    }
    std::printf("     launch with full right lock at 60 Hz: heading %.3f rad at its end\n", l60.yaw);
    Check(l60.yaw > 1.0f && worstYaw < 0.15f && worstEnd < 0.05f,
          "launch with full lock: heading %.2f rad at 60 Hz, 30/50/120 Hz within %.3f rad, length within %.3f s", l60.yaw,
          worstYaw, worstEnd);
}

// ---- No slide with a slide factor of 0 --------------------------------------------------------

void TestNoSlideWithoutFactor()
{
    bool slid = false, moved = false;
    for (float v0 : {10.0f, 25.0f, 40.0f, 55.0f, 65.0f, 72.0f})
        for (float side : {-1.0f, 1.0f})
            for (float throttle : {0.0f, 1.0f})
            {
                ClassicCore core(GenericCar(), Geometry());
                core.Reset(0, 0, 0, v0);
                for (int i = 0; i < 240; ++i)
                {
                    core.Step(Input(throttle, 0, side), Ground(0), kDt);
                    slid |= core.Sliding() || core.Spinning() || core.SlideVelocity() != 0.0f || core.BodyOffset() != 0.0f;
                }
                moved |= std::fabs(core.Yaw()) > 1.0f;
            }
    Check(!slid && moved, "slide factor 0: no slide, spin or body offset at any speed, full lock both ways");
    // The same with k = 1 does slide (the test above is not vacuous).
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, 60);
    bool slides = false;
    for (int i = 0; i < 60; ++i)
    {
        core.Step(Input(1, 0, 1), Ground(1), kDt);
        slides |= core.Sliding();
    }
    Check(slides, "slide factor 1 at 60 m/s, full lock: slides");
}

// ---- Slide onset, throttle cut, outward slide, body offset -----------------------------------

void TestSlideOnset()
{
    ClassicCore probe(GenericCar(), Geometry());
    // Compare both turn directions on two distinct synthetic stretches. A full stick
    // reaches lock immediately so key easing cannot move the onset to another stretch.
    for (float factor : {0.72f, 1.35f})
    {
        const float limit = SlideOnsetSpeed(probe, factor);
        for (float side : {-1.0f, 1.0f})
        {
            auto slides = [&](float speed) {
                ClassicCore sample(GenericCar(), Geometry());
                sample.Reset(0, 0, 0, speed);
                sample.Step(Stick(0, 0, side), Ground(factor), ClassicDrivingModel::kStep);
                return sample.Sliding();
            };
            Check(!slides(0.97f * limit) && slides(1.03f * limit),
                  "slide factor %.2f, turn %+.0f, onset within 3 percent of %.2f m/s", factor, side, limit);
        }
    }
    const float vStar = SlideOnsetSpeed(probe, 1.0f);
    // Full throttle and full right lock from below the limit: the car accelerates until the load
    // passes the limit, then the power is cut and it hovers at the grip limit.
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, 0.85f * vStar);
    float onset = -1, maxSpeed = 0, minAfter = 1e9f;
    bool cutWhileSliding = true, outward = true, intoTurn = true, throttleBack = false, wasSliding = false;
    for (int i = 0; i < 600; ++i)
    {
        core.Step(Input(1, 0, 1), Ground(1), kDt);
        // The power for a step is decided from the state the previous step left [5].
        if (wasSliding) cutWhileSliding &= core.Throttle() == 0.0f;
        if (onset > 0 && !wasSliding) throttleBack |= core.Throttle() == 1.0f;
        wasSliding = core.Sliding();
        if (core.Sliding())
        {
            if (onset < 0) onset = core.Speed();
            outward &= core.SlideVelocity() <= 0.0f; // right turn: the car is carried to its left
            intoTurn &= core.BodyOffset() >= 0.0f;   // the body is yawed into the right turn
        }
        if (onset > 0)
        {
            maxSpeed = std::max(maxSpeed, core.Speed());
            minAfter = std::min(minAfter, core.Speed());
        }
    }
    Check(onset > 0 && std::fabs(onset / vStar - 1.0f) < 0.02f,
          "slide starts at %.2f m/s, full-lock limit speed %.2f m/s (k 1, within 2 %%)", onset, vStar);
    Check(cutWhileSliding, "throttle cut on every step after a sliding one");
    Check(throttleBack, "throttle returns once the load is back under the limit");
    Check(maxSpeed < 1.03f * vStar && minAfter > 0.9f * vStar,
          "full throttle holds the car at the grip limit: %.2f..%.2f m/s around %.2f", minAfter, maxSpeed, vStar);
    Check(outward && intoTurn, "slide outward of the turn, body yawed into it");

    // Coasting through a slide from above the limit: the slide speed follows 0.2 k v^2 / R
    // (x sqrt 2 on flat ground) and the body offset follows the excess load.
    ClassicCore coast(GenericCar(), Geometry());
    coast.Reset(0, 0, 0, 1.25f * vStar);
    for (int i = 0; i < 45; ++i) coast.Step(Input(0, 0, 1), Ground(1), kDt);
    const float target = std::sqrt(2.0f) * 0.2f * coast.Speed() * coast.TurnRate();
    Check(coast.Sliding() && std::fabs(-coast.SlideVelocity() / target - 1.0f) < 0.25f,
          "slide speed %.2f m/s vs 0.2 k v^2/R x sqrt2 = %.2f m/s (within 25 %%, easing lag)", -coast.SlideVelocity(), target);
    Check(coast.BodyOffset() > 0.05f && coast.BodyOffset() < 1.5394f * std::sqrt(2.0f), "body offset %.3f rad",
          coast.BodyOffset());
}

// ---- Mirror symmetry ---------------------------------------------------------------------------

struct Sample
{
    float x, z, yaw, speed, slide, body, steer;
    bool sliding, spinning, locked;
};

std::vector<Sample> Drive(float side, const std::function<DriveInput(float)>& script, float v0, float k, float seconds)
{
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, v0);
    std::vector<Sample> out;
    for (int i = 0; float(i) * kDt < seconds; ++i)
    {
        DriveInput in = script(float(i) * kDt);
        in.steer *= side;
        core.Step(in, Ground(k), kDt);
        out.push_back({core.X(), core.Z(), core.Yaw(), core.Speed(), core.SlideVelocity(), core.BodyOffset(),
                       core.SteerAngle(), core.Sliding(), core.Spinning(), core.BrakeLock() > 0.0f});
    }
    return out;
}

void CompareMirror(const char* what, const std::vector<Sample>& right, const std::vector<Sample>& left, bool needSpin)
{
    float worstPos = 0, worstAngle = 0, worstSpeed = 0;
    bool flags = true, slid = false, spun = false, locked = false;
    for (size_t i = 0; i < right.size(); ++i)
    {
        const Sample &r = right[i], &l = left[i];
        worstPos = std::max({worstPos, std::fabs(r.x + l.x), std::fabs(r.z - l.z)});
        worstAngle = std::max({worstAngle, std::fabs(r.yaw + l.yaw), std::fabs(r.body + l.body), std::fabs(r.steer + l.steer)});
        worstSpeed = std::max({worstSpeed, std::fabs(r.speed - l.speed), std::fabs(r.slide + l.slide)});
        flags &= r.sliding == l.sliding && r.spinning == l.spinning && r.locked == l.locked;
        slid |= r.sliding;
        spun |= r.spinning;
        locked |= r.locked;
    }
    Check(slid && (spun || !needSpin) && locked, "%s: mirror script exercises slide, spin and brake lock (%d %d %d)", what,
          slid, spun, locked);
    Check(worstPos < 1e-3f && worstAngle < 1e-4f && worstSpeed < 1e-4f && flags,
          "%s: left and right inputs mirror: position %.2g m, angles %.2g rad, speeds %.2g m/s apart", what, worstPos,
          worstAngle, worstSpeed);
}

void TestMirror()
{
    // Steer, slide, brake into a spin, counter-steer, then brake hard (brake lock) after a turn.
    auto script = [](float t) {
        if (t < 0.5f) return Input(1, 0, 0.5f);
        if (t < 2.0f) return Input(1, 0, 1.0f);
        if (t < 2.4f) return Input(0, 1, 1.0f);
        if (t < 7.0f) return Input(1, 0, -0.4f);
        if (t < 14.0f) return Input(1, 0, 0.0f);
        if (t < 15.0f) return Input(0, 1, 0.1f);
        return Input(1, 0, 0.0f);
    };
    CompareMirror("targets", Drive(1.0f, script, 50.0f, 1.0f, 16.0f), Drive(-1.0f, script, 50.0f, 1.0f, 16.0f), true);
    // Keys only (-1, 0, +1, brake key) from a standing start with a steered launch, a slide, a
    // braked spin and a brake lock.
    auto keys = [](float t) {
        if (t < 1.0f) return Keys(1, 0, 0);
        if (t < 1.6f) return Keys(1, 0, 1);  // during the launch
        if (t < 14.0f) return Keys(1, 0, 0);
        if (t < 14.8f) return Keys(0, 1, 0); // brake lock at speed
        if (t < 20.0f) return Keys(1, 0, std::fmod(t, 1.0f) < 0.3f ? 1.0f : 0.0f);
        if (t < 24.0f) return Keys(1, 0, 1);
        if (t < 24.5f) return Keys(0, 1, 1);
        return Keys(1, 0, std::fmod(t, 1.0f) < 0.4f ? -1.0f : 0.0f);
    };
    CompareMirror("keys from standstill", Drive(1.0f, keys, 0.0f, 1.0f, 30.0f), Drive(-1.0f, keys, 0.0f, 1.0f, 30.0f), false);
    // The stick (direct while in shape) with a brake key.
    auto stick = [](float t) {
        DriveInput in = Stick(1, 0, 0.6f * std::sin(1.3f * t) + 0.5f);
        if (t < 0.6f) in = Stick(0, 1, 0.15f); // brake lock at 70 m/s, steered
        if (t >= 4.0f && t < 4.4f) in = Stick(0, 1, 1.0f);
        in.brakeKey = true;
        return in;
    };
    CompareMirror("stick", Drive(1.0f, stick, 70.0f, 1.0f, 12.0f), Drive(-1.0f, stick, 70.0f, 1.0f, 12.0f), false);
}

// ---- Brake into a slide: spin -------------------------------------------------------------------

void TestSpin()
{
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, 46.0f);
    for (int i = 0; i < 48; ++i) core.Step(Input(1, 0, 1), Ground(1), kDt);
    const bool slidingFirst = core.Sliding() && std::fabs(core.BodyOffset()) >= 0.1f;
    const float speedBefore = core.Speed(), bodyBefore = core.BodyOffset();
    float t = 0, spinStart = -1, spinEnd = -1, maxBody = 0;
    bool cut = true, heading = true;
    float yawPrev = core.Yaw();
    for (int i = 0; i < 600; ++i)
    {
        core.Step(Input(1, i < 30 ? 1.0f : 0.0f, 1), Ground(1), kDt);
        t = float(i + 1) * kDt;
        if (core.Spinning())
        {
            if (spinStart < 0) spinStart = t;
            cut &= core.Throttle() == 0.0f;
            heading &= std::remainder(core.Yaw() - yawPrev, 2.0f * kPi) > 0.0f; // travel keeps following the steering
            maxBody = std::max(maxBody, core.BodyOffset());
        }
        else if (spinStart >= 0 && spinEnd < 0)
        {
            spinEnd = t;
        }
        yawPrev = core.Yaw();
    }
    Check(slidingFirst, "spin set-up: sliding at %.1f m/s with the body %.2f rad round", speedBefore, bodyBefore);
    Check(spinStart >= 0 && spinStart < 0.1f, "braking into the slide starts a spin (after %.3f s)", spinStart);
    Check(maxBody > 2.0f * kPi - 0.1f, "the drawn body turns a full circle into the turn (%.2f rad)", maxBody);
    Check(spinEnd > 0 && std::fabs(spinEnd - spinStart - 3.6f) < 0.4f, "the body unwinds in %.2f s (spec about 3.6 s)",
          spinEnd - spinStart);
    Check(cut && heading, "power cut during the spin, the heading still follows the steering");
}

// ---- Brake lock --------------------------------------------------------------------------------

void TestBrakeLock()
{
    // Never steered since the reset: the lock does not yaw (owner decision: the original turns left).
    ClassicCore straight(GenericCar(), Geometry());
    straight.Reset(0, 0, 0, 70.0f);
    straight.Step(Input(1, 1, 0), Ground(0), kDt);
    const bool locked = straight.BrakeLock() > 0.0f;
    for (int i = 0; i < 30; ++i) straight.Step(Input(1, 1, 0), Ground(0), kDt);
    Check(locked && straight.Throttle() == 0.0f, "hard braking at 70 m/s locks the brakes and cuts the power");
    Check(straight.Yaw() == 0.0f, "brake lock of a never-steered car: no yaw (%.3f rad)", straight.Yaw());
    bool ended = false;
    for (int i = 0; i < 600 && !ended; ++i)
    {
        straight.Step(Input(0, 1, 0), Ground(0), kDt);
        ended = straight.BrakeLock() == 0.0f;
    }
    Check(ended, "the brake lock ends as the speed falls (%.1f m/s)", straight.Speed());

    // After a right turn it yaws to the right; gentle braking does not lock.
    ClassicCore turned(GenericCar(), Geometry());
    turned.Reset(0, 0, 0, 70.0f);
    for (int i = 0; i < 12; ++i) turned.Step(Input(1, 0, 0.2f), Ground(0), kDt);
    const float yaw0 = turned.Yaw();
    for (int i = 0; i < 30; ++i) turned.Step(Input(0, 1, 0), Ground(0), kDt);
    Check(turned.Yaw() - yaw0 > 0.15f, "after a right turn the lock yaws right (%.3f rad)", turned.Yaw() - yaw0);
    ClassicCore gentle(GenericCar(), Geometry()), coast(GenericCar(), Geometry());
    gentle.Reset(0, 0, 0, 70.0f);
    coast.Reset(0, 0, 0, 70.0f);
    for (int i = 0; i < 30; ++i)
    {
        gentle.Step(Input(0, 0.5f, 0), Ground(0), kDt);
        coast.Step(Input(0, 0, 0), Ground(0), kDt);
    }
    const float braked = coast.Speed() - gentle.Speed();
    Check(gentle.BrakeLock() == 0.0f && std::fabs(braked - 0.5f * 0.3f * GenericCar().vmax * 0.5f) < 0.3f,
          "half brake at 70 m/s: no lock, 0.15 vmax/s: %.2f m/s more speed lost in 0.5 s than coasting (6.15)", braked);
}

// ---- Walls ------------------------------------------------------------------------------------

void TestWallResponse()
{
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, 46.0f);
    for (int i = 0; i < 30; ++i) core.Step(Input(0, 0, 1), Ground(1), kDt); // sliding into the wall
    const bool wasSliding = core.Sliding() && core.SlideVelocity() != 0.0f && core.BodyOffset() != 0.0f;
    const float v = core.Speed(), x = core.X(), yaw = core.Yaw();
    const float s = 0.5f;
    core.HitWall(-0.2f, 0.0f, s, +1); // the front-right corner went into a wall on the car's right
    Check(std::fabs(core.Speed() - v * (1.0f - 0.9f * s)) < 1e-4f, "wall: speed x (1 - 0.9 s): %.2f -> %.2f m/s", v,
          core.Speed());
    const float knock = std::min(2.0f * v * s * s * s * s + 2000.0f / 256.0f, 5000.0f / 256.0f);
    const float vx = core.VelocityX() - std::sin(yaw) * core.Speed() - std::cos(yaw) * core.SlideVelocity();
    Check(std::fabs(vx + knock) < 1e-3f && std::fabs(core.X() - (x - 0.2f)) < 1e-5f,
          "wall: pushed back, knockback %.2f m/s along the push (expected %.2f)", -vx, knock);
    const float slideAtHit = core.SlideSpeed();
    Check(wasSliding && !core.Sliding() && core.BodyOffset() == 0.0f && slideAtHit != 0.0f,
          "wall: the slide ends and the body offset is cleared; the slide speed is kept (%.3f m/s)", slideAtHit);
    core.Step(Input(0, 0, 0), Ground(0), kDt);
    Check(std::fabs(core.SlideSpeed() - slideAtHit * Left(0.90f, kDt)) < 1e-4f && core.SlideVelocity() != 0.0f,
          "wall: the slide speed then fades with base 0.90 (%.3f -> %.3f m/s) and still moves the car",
          slideAtHit, core.SlideSpeed());
    const float kick = (core.Yaw() - yaw) / kDt;
    Check(core.Yaw() < yaw, "wall: front-right hit kicks the nose left (%.2f rad/s incl. steering)", kick);
    for (int i = 0; i < 120; ++i) core.Step(Input(0, 0, 0), Ground(0), kDt);
    Check(std::fabs(core.VelocityX() - std::sin(core.Yaw()) * core.Speed()) < 1e-3f, "wall: knockback decays and stops");
    const float glancing = core.Speed();
    core.HitWall(0.0f, 0.1f, 0.0f, 0);
    Check(core.Speed() == glancing, "wall: no speed loss when sliding along it (s = 0)");

    // A front corner in a wall stops the steering toward it.
    ClassicCore steer(GenericCar(), Geometry());
    steer.Reset(0, 0, 0, 20.0f);
    ClassicGround blockRight = Ground(0), blockLeft = Ground(0);
    blockRight.blockRight = true;
    blockLeft.blockLeft = true;
    bool held = true;
    for (int i = 0; i < 30; ++i)
    {
        steer.Step(Input(0, 0, 1), blockRight, kDt);
        held &= steer.SteerAngle() <= 0.0f;
    }
    for (int i = 0; i < 30; ++i)
    {
        steer.Step(Input(0, 0, -1), blockLeft, kDt);
        held &= steer.SteerAngle() >= 0.0f;
    }
    Check(held, "a front corner in a wall blocks steering toward that wall");
}

// ---- On a synthetic ring road: walls from the road model, zones -------------------------------

struct Ring
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<XMFLOAT3> line;
    RoadModel road;

    explicit Ring(float radius, float halfWidth)
    {
        const int n = 720;
        for (int i = 0; i <= n; ++i)
        {
            const float a = 2.0f * kPi * float(i) / float(n);
            for (float r : {radius - halfWidth, radius + halfWidth})
            {
                Vertex v = {};
                v.pos = XMFLOAT3(r * std::cos(a), 0.0f, r * std::sin(a));
                v.normal = XMFLOAT3(0, 1, 0);
                v.color = 0xFFFFFFFFu;
                vertices.push_back(v);
            }
        }
        for (uint32_t i = 0; i < uint32_t(n); ++i)
            for (uint32_t k : {0u, 2u, 1u, 1u, 2u, 3u}) indices.push_back(2 * i + k);
        for (int i = 0; i < 600; ++i)
        {
            const float a = 2.0f * kPi * float(i) / 600.0f;
            line.push_back(XMFLOAT3(radius * std::cos(a), 0.0f, radius * std::sin(a)));
        }
        MeshRange track;
        track.indexCount = uint32_t(indices.size());
        Check(road.Build(vertices, indices, track, {line}, {}), "ring road model built");
    }
};

// The ring's drivable area: quads between radius - halfWidth and radius + halfWidth (the outer
// `rough` metres rough ground), and its two edges as wall lines with the road side measured.
ClassicTrackArea RingArea(float radius, float halfWidth, float rough = 0.0f, int n = 360)
{
    std::vector<ClassicRoadPolygon> polygons;
    const float split = radius + halfWidth - rough;
    auto at = [](float r, float a) { return XMFLOAT2(r * std::cos(a), r * std::sin(a)); };
    for (int i = 0; i < n; ++i)
    {
        const float a0 = 2.0f * kPi * float(i) / float(n), a1 = 2.0f * kPi * float(i + 1) / float(n);
        ClassicRoadPolygon q;
        q.points = {at(radius - halfWidth, a0), at(split, a0), at(split, a1), at(radius - halfWidth, a1)};
        polygons.push_back(q);
        if (rough > 0.0f)
        {
            ClassicRoadPolygon g;
            g.rough = true;
            g.points = {at(split, a0), at(radius + halfWidth, a0), at(radius + halfWidth, a1), at(split, a1)};
            polygons.push_back(g);
        }
    }
    std::vector<ClassicWallLine> walls(2);
    for (int w = 0; w < 2; ++w)
    {
        const float r = w == 0 ? radius - halfWidth : radius + halfWidth;
        for (int i = 0; i <= n; ++i) walls[size_t(w)].points.push_back(at(r, 2.0f * kPi * float(i) / float(n)));
        for (int i = 0; i < n; ++i)
        {
            const XMFLOAT2 a = walls[size_t(w)].points[size_t(i)], b = walls[size_t(w)].points[size_t(i + 1)];
            const float mx = 0.5f * (a.x + b.x), mz = 0.5f * (a.y + b.y);
            const float px = w == 0 ? mx : -mx, pz = w == 0 ? mz : -mz; // toward the road: out of the inner edge, in from the outer
            walls[size_t(w)].roadSide.push_back((b.x - a.x) * pz - (b.y - a.y) * px > 0.0f ? int8_t(1) : int8_t(-1));
        }
    }
    ClassicTrackArea area;
    area.Build(std::move(polygons), std::move(walls));
    return area;
}

void TestManualGearbox()
{
    auto car = GenericCar();
    car.automatic = false;
    ClassicCore c(car, Geometry());
    c.Reset(0, 0, 0, 0);
    const auto pedal = Keys(1, 0, 0);
    DriveInput grid = pedal;
    grid.startHold = true;
    const auto flat = Ground(0);
    for (int i = 0; i < 120; ++i) c.Step(grid, flat, kDt, i == 30 ? 1 : 0);
    for (int i = 0; i < 100; ++i) c.Step(pedal, flat, kDt);
    Check(!c.Gear() && !c.Speed() && c.Rpm() > 0.9f * car.redline, "manual: free revs after a released grid press");
    c.Step(pedal, flat, kDt, 1);
    Check(c.Gear() == 1 && c.Launching(), "manual: an upshift at green engages a revved launch");
    for (int i = 0; i < 450; ++i) c.Step(pedal, flat, kDt);
    const float first = c.Speed();
    Check(c.Gear() == 1 && first > 0 && c.Rpm() >= 0.99f * car.redline, "manual: first stays at the redline");
    c.Step(pedal, flat, kDt, 1);
    Check(c.Gear() == 2 && c.Rpm() < 0.9f * car.redline, "manual: revs fall at the new ratio");
    for (int i = 0; i < 350; ++i) c.Step(pedal, flat, kDt);
    Check(c.Gear() == 2 && c.Speed() > first * 1.2f, "manual: second runs faster");
    c.Step(pedal, flat, kDt, -1);
    for (int i = 0; i < 120; ++i) c.Step(pedal, flat, kDt);
    Check(c.Gear() == 1 && std::fabs(c.Speed() - first) < 0.2f, "manual: a downshift sheds excess speed");
    for (int i = 0; i < 10; ++i) c.Step(pedal, flat, kDt, -1);
    Check(c.Gear() == 0 && c.Speed() < first && c.Speed() > 0, "manual: rolling in neutral, no reverse");
    for (int i = 0; i < 10; ++i) c.Step(pedal, flat, kDt, 1);
    Check(c.Gear() == car.gears, "manual: upper bound");
    for (int i = 0; i < 50; ++i) c.Step(pedal, flat, kDt);
    Check(c.Gear() == car.gears, "manual: no automatic kickdown");
    for (int i = 0; i < 300; ++i) c.Step(Keys(0, 1, 0), flat, kDt);
    Check(!c.Gear() && !c.Speed(), "manual: braking to rest returns to neutral");
    c.Step({}, flat, kDt, 1);
    Check(!c.Gear(), "manual: a gear does not stay engaged without power at rest");

    Ring ring(90.0f, 10.0f);
    ClassicDrivingModel model(ring.road, car, Geometry(), {});
    const auto& start = ring.road.Line()[0];
    model.Reset(start.pos, start.fwd, 0);
    model.Step(grid, 1.0f);
    model.QueueShift(1);
    model.Step(pedal, kDt * 0.25f);
    Check(!model.Core().Gear(), "manual: substep press waits");
    model.Step(pedal, kDt * 3);
    Check(model.Core().Gear() == 1, "manual: one press across slow and fast frames");
    model.QueueShift(1);
    model.QueueShift(1);
    model.Step(pedal, kDt * 2);
    Check(model.Core().Gear() == 3, "manual: distinct presses survive between frames");
    model.QueueShift(1);
    model.Reset(start.pos, start.fwd, 0);
    model.Step(pedal, kDt * 3);
    Check(!model.Core().Gear(), "manual: reset clears a pending shift");
    ClassicDrivingModel automatic(ring.road, GenericCar(), Geometry(), {});
    automatic.Reset(start.pos, start.fwd, 0);
    automatic.QueueShift(1);
    automatic.Step(pedal, kDt);
    Check(!automatic.Core().Gear(), "automatic: ignore shift presses");
    Check(automatic.Core().AutopilotShift(pedal) == 0, "test driver: leave automatic entries alone");
    ClassicCore pilot(car, Geometry());
    pilot.Reset(0, 0, 0, 0);
    Check(!pilot.AutopilotShift(grid) && !pilot.AutopilotShift({}), "test driver: no grid or coasting shifts");
    for (int i = 0; i < 120; ++i) pilot.Step(grid, flat, kDt);
    pilot.Step(pedal, flat, kDt, pilot.AutopilotShift(pedal));
    Check(pilot.Gear() == 1 && pilot.Launching() && !pilot.AutopilotShift(pedal), "test driver: launch in first");
    for (int i = 0; i < 800; ++i) pilot.Step(pedal, flat, kDt, pilot.AutopilotShift(pedal));
    Check(pilot.Gear() > 1 && pilot.Speed() > first, "test driver: climbs through the gears");
    const auto brake = Keys(0, 1, 0);
    bool downshift = false;
    for (int i = 0; i < 500; ++i)
    {
        const int request = pilot.AutopilotShift(brake);
        downshift |= request < 0;
        pilot.Step(brake, flat, kDt, request);
    }
    Check(downshift && !pilot.Gear(), "test driver: downshifts and returns to neutral");
}

void TestS1Assists()
{
    Ring ring(90.0f, 10.0f);
    auto car = GenericCar();
    car.grip = 0.3f;
    ClassicDrivingModel model(ring.road, car, Geometry(), {});
    const auto& line = ring.road.Line();
    model.Reset(line[0].pos, line[0].fwd, 63.0f);
    Autopilot planner;
    planner.SetLine(&line);
    const DriveInput curve = planner.Drive(model.State(), model, Geometry().wheelbase);
    Check(curve.steer < 0 && curve.brake > 0, "ring planner requests left steering and braking");
    const S1DrivingAssists off, steering{true, false}, braking{false, true}, both{true, true};
    auto same = [](const DriveInput& a, const DriveInput& b) {
        return a.steer == b.steer && a.throttle == b.throttle && a.brake == b.brake &&
               a.steerAxis == b.steerAxis && a.brakeKey == b.brakeKey &&
               a.handbrake == b.handbrake && a.startHold == b.startHold;
    };
    const DriveInput gas = ClassicKeyInput(true, false, false, false);
    Check(!off.Enabled() && same(gas, off.Apply(gas, model.Core(), curve)), "S1 starts unassisted");
    const auto turn = steering.Apply(gas, model.Core(), curve);
    Check(turn.steer < 0 && turn.steer >= -0.2f && turn.throttle == gas.throttle && !turn.brake,
          "steering help is bounded and leaves pedals alone");
    const auto slow = braking.Apply(gas, model.Core(), curve);
    Check(slow.brake > 0 && slow.brake <= 0.35f && !slow.throttle && !slow.steer,
          "brake help lifts and slows without turning");
    const auto assisted = both.Apply(gas, model.Core(), curve);
    Check(assisted.steer == turn.steer && assisted.brake == slow.brake, "independent help combines");
    DriveInput manual = gas;
    manual.steer = 0.05f;
    manual.steerAxis = true;
    manual.brake = 0.12f;
    Check(same(manual, both.Apply(manual, model.Core(), curve)), "countersteering and light pedal override both aids");
    manual = ClassicKeyInput(false, true, true, false);
    Check(same(manual, both.Apply(manual, model.Core(), curve)), "full steering and keyboard brake retain their easing");
    DriveInput centred;
    centred.steerAxis = true;
    const auto eased = steering.Apply(centred, model.Core(), curve);
    Check(eased.steer == turn.steer && !eased.steerAxis && !eased.throttle,
          "released stick gets an eased nudge without applying throttle");
    DriveInput straight;
    straight.throttle = 1.0f;
    Check(same(centred, both.Apply(centred, model.Core(), straight)), "no help needed on a straight, never add throttle");
    manual.startHold = true;
    manual.brakeKey = false;
    manual.brake = manual.steer = 0;
    Check(same(manual, both.Apply(manual, model.Core(), curve)), "no assistance on the starting grid");
    manual.startHold = false;
    manual.handbrake = true;
    Check(same(manual, both.Apply(manual, model.Core(), curve)), "handbrake leaves full control with the player");

    ClassicCore plain(car, Geometry()), aided(car, Geometry());
    plain.Reset(0, 0, 0, 63.0f);
    aided.Reset(0, 0, 0, 63.0f);
    for (int i = 0; i < 10; ++i)
    {
        plain.Step(gas, {}, ClassicDrivingModel::kStep);
        aided.Step(both.Apply(gas, aided, curve), {}, ClassicDrivingModel::kStep);
    }
    Check(aided.Speed() < plain.Speed() && aided.SteerAngle() < plain.SteerAngle() && !aided.BrakeLock(),
          "light assist turns and slows the low-grip car without locking its brakes (%.3f vs %.3f m/s)",
          aided.Speed(), plain.Speed());
    aided.Reset(0, 0, 0, 2.0f);
    Check(same(gas, both.Apply(gas, aided, curve)), "low-speed manoeuvres stay manual");
    aided.Reset(0, 0, 0, 63.0f);
    aided.Crash(0, 0, 0, 0.5f);
    Check(same(gas, both.Apply(gas, aided, curve)), "no intervention in a tumble");
}

void TestRoadContact()
{
    Ring ring(150.0f, 6.0f);
    const ClassicTrackArea area = RingArea(150.0f, 6.0f);
    std::vector<ClassicZone> zones(2);
    zones[0].x = ring.line[0].x;
    zones[0].z = ring.line[0].z;
    zones[0].radius = 10.0f;
    zones[0].k = 0.5f;
    zones[1].x = ring.line[150].x; // a quarter round
    zones[1].z = ring.line[150].z;
    zones[1].radius = 15.0f;
    zones[1].k = 0.0f;
    zones[1].tunnel = true;
    ClassicDrivingModel model(ring.road, GenericCar(), Geometry(), zones, &area);
    const LineFrame::Sample g = ring.road.Line()[0];
    model.Reset(g.pos, g.fwd, 40.0f);
    Check(model.Zone() == 0 && model.SlideFactor() == 0.5f, "zone of the start position applies at once (k %.2f)",
          model.SlideFactor());
    // Straight ahead on a curved road: the car runs into the outer wall again and again.
    float worstOut = -1e9f, lossAtFirst = 0, maxY = 0, firstS = 0;
    bool second = false, lineSide = true;
    uint32_t hits = 0;
    for (int i = 0; i < 900; ++i)
    {
        const float before = model.Core().Speed(); // the stepped state (the published one is interpolated)
        model.Step(Input(1, 0, 0), kDt);
        const DriveState& st = model.State();
        const ClassicDrivingModel::WallContact& w = model.LastWall();
        if (st.wallHits > hits && hits == 0)
        {
            lossAtFirst = before - model.Core().Speed();
            firstS = w.obliqueness;
            lineSide = w.side == -1; // a left-hand ring driven anticlockwise... the outer wall is on the car's left
        }
        hits = st.wallHits;
        const float r = std::sqrt(model.Core().X() * model.Core().X() + model.Core().Z() * model.Core().Z());
        worstOut = std::max(worstOut, std::max(r - 156.0f, 144.0f - r));
        maxY = std::max(maxY, std::fabs(st.pos.y));
        second |= model.Zone() == 1;
    }
    Check(hits >= 1 && lossAtFirst > 0.5f && firstS > 0.0f,
          "road edge as a wall: %u hits, %.2f m/s lost at the first (obliqueness %.3f)", hits, lossAtFirst, firstS);
    Check(worstOut < -0.5f, "the car's centre stays on the road (worst %.2f m from the edge, - = inside)", worstOut);
    Check(maxY < 1e-3f, "height from the road surface (%.4f m)", maxY);
    Check(second && model.SlideFactor() == 0.0f && model.InTunnel(), "entering the next zone sets its factor (%.2f)",
          model.SlideFactor());
    (void)lineSide;
}

// ---- Sidecar ----------------------------------------------------------------------------------

std::wstring TempFile(const wchar_t* name)
{
    wchar_t dir[MAX_PATH];
    GetTempPathW(MAX_PATH, dir);
    return std::wstring(dir) + name;
}

bool Load(const char* text, ClassicDriveData& data, std::string& error)
{
    const std::wstring path = TempFile(L"tse_classic_driving_test.json");
    {
        std::ofstream f(path, std::ios::binary);
        f << text;
    }
    const bool ok = LoadClassicDriveData(path, data, error);
    DeleteFileW(path.c_str());
    return ok;
}

void TestSidecar()
{
    const char* good = R"({"format": "tse-s1-drive-data", "version": 3, "track": "MAP9",
      "cars": [
        {"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1.2, "pull": 900, "gears": 2, "ratios": [100, 50],
         "wheels": {"front_m": 1.5, "rear_m": -2.0, "half_track_m": 0.75}},
        {"index": 1, "model": 0, "automatic": false, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1.2, "pull": 900, "gears": 2, "ratios": [100, 50],
         "wheels": {"front_m": 1.5, "rear_m": -2.0, "half_track_m": 0.75}},
        {"index": 2, "model": 1, "automatic": true, "vmax_mps": 60, "redline_rpm": 7000, "grip": 0.9, "pull": 1100, "gears": 1, "ratios": [80],
         "wheels": {"front_m": 1.25, "rear_m": -1.75, "half_track_m": 1.0}}],
      "zones": [{"x": 1.5, "z": -2, "radius_m": 4, "k": 0.7, "tunnel": false, "checkpoint": true}],
      "road": {"polygons": [{"rough": false, "points": [0, 0, 10, 0, 10, 10, 0, 10]},
                            {"rough": true, "points": [10, 0, 14, 0, 14, 10]}]},
      "walls": [{"points": [0, 0, 0, 10, 0, 20], "road_side": [-1, -1]}],
      "checkpoint_bonus_s": [45, 36, 30],
      "directions": [0, 0, 0.5, 0, 100, -3.0]})";
    ClassicDriveData data;
    std::string error;
    const bool ok = Load(good, data, error);
    Check(ok && data.track == "MAP9" && data.cars.size() == 3 && data.zones.size() == 1, "sidecar loads (%s)", error.c_str());
    const ClassicCarSpec* car = data.Find(1, true);
    Check(car && car->index == 2 && car->gears == 1 && car->ratios[0] == 80.0f && car->vmax == 60.0f,
          "car model 1, automatic -> record 2");
    Check(car && car->frontAxle == 1.25f && car->rearAxle == -1.75f && car->halfTrack == 1.0f,
          "version 3: the car model's wheel anchors");
    float yaw = 0.0f;
    Check(ok && data.zones[0].checkpoint && data.checkpointBonus.size() == 3 && data.checkpointBonus[ClassicDriveData::kDefaultFile] == 36.0f &&
              data.area.DirectionCount() == 2 && data.area.Direction(1, 90, yaw) && yaw == -3.0f,
          "version 3: checkpoint flag, bonus per difficulty (file B %.0f s), road directions (nearest %.1f rad)",
          ok ? data.checkpointBonus[ClassicDriveData::kDefaultFile] : 0.0f, yaw);
    Check(data.Find(0, false) && data.Find(0, false)->index == 1 && !data.Find(1, false), "manual record and a missing one");
    Check(ok && data.zones[0].k == 0.7f && data.zones[0].radius == 4.0f && !data.zones[0].tunnel, "zone values");
    Check(ok && data.area.PolygonCount() == 2 && data.area.RoughCount() == 1 && data.area.Walls().size() == 1 &&
              data.area.At(5, 5) == ClassicSurface::Road && data.area.At(11, 1) == ClassicSurface::Rough &&
              data.area.PushOut(-0.5f, 5).found,
          "contact world: road and rough polygons, a wall line");
    Check(ok && data.opponents.empty(), "version 3: no opponents (every difficulty at file B's pace)");
    // Version 4: the same with the opponents of each difficulty file (invented values).
    std::string v4 = good;
    v4.replace(v4.find("\"version\": 3"), 12, "\"version\": 4");
    const std::string opp = R"("opponents": [{"rows": 2, "max_speed_mps": 41.5, "accel_mps2": 2.5},
      {"rows": 3, "max_speed_mps": 50, "accel_mps2": 5}, {"rows": 1, "max_speed_mps": 55, "accel_mps2": 7.5}],)";
    std::string v4good = v4;
    v4good.insert(v4good.find("\"directions\""), opp);
    ClassicDriveData data4;
    const bool ok4 = Load(v4good.c_str(), data4, error);
    Check(ok4 && data4.opponents.size() == 3 && data4.opponents[0].maxSpeed == 41.5f && data4.opponents[2].accel == 7.5f &&
              ClassicDifficultyPace(data4, 2).speed == 1.1f && ClassicDifficultyPace(data4, 0).accel == 0.5f,
          "version 4: the opponents per difficulty file and their pace against file B (%s)", error.c_str());
    const struct
    {
        std::string text;
        const char* what;
    } bad4[] = {{v4, "version 4 without opponents"},
                {std::string(v4).insert(v4.find("\"directions\""), R"("opponents": [{"max_speed_mps": 40, "accel_mps2": 3}],)"),
                 "version 4: fewer opponents entries than difficulty files"},
                {std::string(v4).insert(v4.find("\"directions\""),
                                        R"("opponents": [{"max_speed_mps": 40, "accel_mps2": 3}, {"max_speed_mps": -1, "accel_mps2": 3}, {"max_speed_mps": 40, "accel_mps2": 3}],)"),
                 "version 4: a negative top speed"}};
    for (const auto& b : bad4)
    {
        ClassicDriveData d4;
        std::string e4;
        const bool loaded4 = Load(b.text.c_str(), d4, e4);
        Check(!loaded4 && !e4.empty(), "sidecar refused: %s (%s)", b.what, e4.c_str());
    }
    // Version 5 retains the means and adds ordered individual drivers and a separate marker multiplier.
    std::string v5 = v4;
    v5.replace(v5.find("\"version\": 4"), 12, "\"version\": 5");
    v5.insert(v5.find("\"checkpoint\""), R"("pace": 0.625, )");
    const std::string first = R"({"max_speed_mps": 48, "accel_mps2": 4, "brake_mps2": 6, "skill_mps": 7, "sband": 0})";
    const std::string other = R"({"max_speed_mps": 56, "accel_mps2": 6, "brake_mps2": 7, "skill_mps": 8, "sband": 0.001})";
    const std::string pair = R"({"rows": 2, "max_speed_mps": 52, "accel_mps2": 5, "drivers": [)" + first + "," + other + "]}";
    const std::string solo = R"({"rows": 1, "max_speed_mps": 48, "accel_mps2": 4, "drivers": [)" + first + "]}";
    v5.insert(v5.find("\"directions\""), "\"opponents\": [" + pair + "," + solo + "," + solo + "],");
    ClassicDriveData data5;
    const bool ok5 = Load(v5.c_str(), data5, error);
    Check(ok5 && ok4 && data5.opponents[0].drivers.size() == 2 && data5.opponents[0].drivers[1].maxSpeed == 56 &&
              data5.opponents[0].drivers[0].brake == 6 && data5.opponents[1].drivers.size() == 1 &&
              data5.zones[0].pace == 0.625f && data5.zones[0].k == 0.7f && data4.zones[0].pace == 1.0f &&
              data4.opponents[0].drivers.empty() && ClassicDifficultyPace(data5, 0).accel == 1.25f,
          "v5: driver order, marker pace, independent slide factor and old means (%s)", error.c_str());
    for (const char* key : {"pace", "drivers", "accel_mps2", "brake_mps2", "skill_mps", "sband"})
    {
        std::string broken = v5;
        broken[broken.rfind(std::string("\"") + key + "\"") + 1] = '_';
        ClassicDriveData bad;
        Check(!Load(broken.c_str(), bad, error) && !error.empty(), "v5 needs %s", key);
    }
    const auto rejects = [&](const std::string& field, const std::string& replacement) {
        std::string broken = v5;
        broken.replace(broken.find(field), field.size(), replacement);
        ClassicDriveData bad;
        return !Load(broken.c_str(), bad, error) && !error.empty();
    };
    Check(rejects("0.625", "0") && rejects("0.625", "12"), "v5: pace out of range");
    Check(rejects("rows\": 2", "rows\": 1") && rejects("rows\": 2", "rows\": 1.5"), "v5: invalid driver count");
    Check(rejects("brake_mps2\": 6", "brake_mps2\": -3"), "v5: invalid brake value");
    struct Bad
    {
        const char* text;
        const char* what;
    } bad[] = {
        {R"({"format": "other", "version": 2})", "another format"},
        {R"({"format": "tse-s1-drive-data", "version": 1, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1]}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false}]})", "version 1 (no contact world)"},
        {R"({"format": "tse-s1-drive-data", "version": 5, "cars": [], "zones": []})", "another version"},
        {R"({"format": "tse-s1-drive-data", "version": 2, "cars": [], "zones": []})", "version 2 (no wheel anchors, checkpoints, directions)"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [], "zones": []})", "no cars"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 3, "ratios": [1, 2]}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false}]})", "fewer ratios than gears"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": -5, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1]}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false}]})", "negative top speed"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1]}], "zones": []})", "no zones"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1]}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false}], "walls": []})", "no road polygons"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1]}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false}], "road": {"polygons": [{"rough": false, "points": [0, 0, 1, 0, 1]}]}, "walls": []})", "odd number of coordinates"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1]}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false}], "road": {"polygons": [{"rough": false, "points": [0, 0, 1, 0, 1, 1]}]}, "walls": [{"points": [0, 0, 1, 1], "road_side": [1, 1]}]})", "road_side count"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1]}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false}], "road": {"polygons": [{"rough": false, "points": [0, 0, 1, 0, 1, 1]}]}, "walls": [{"points": [0, 0, 1, 1], "road_side": [2]}]})", "road_side value"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [)", "truncated"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1]}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false, "checkpoint": false}]})", "no wheel anchors"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1], "wheels": {"front_m": 1, "rear_m": 1, "half_track_m": 1}}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false, "checkpoint": false}]})", "rear axle ahead of the origin"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1], "wheels": {"front_m": 1, "rear_m": -1, "half_track_m": 1}}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false}]})", "no checkpoint flag"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1], "wheels": {"front_m": 1, "rear_m": -1, "half_track_m": 1}}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false, "checkpoint": true}], "road": {"polygons": [{"rough": false, "points": [0, 0, 1, 0, 1, 1]}]}, "walls": [], "checkpoint_bonus_s": [44], "directions": [0, 0, 0]})", "one bonus time only"},
        {R"({"format": "tse-s1-drive-data", "version": 3, "cars": [{"index": 0, "model": 0, "automatic": true, "vmax_mps": 50, "redline_rpm": 8000, "grip": 1, "pull": 900, "gears": 1, "ratios": [1], "wheels": {"front_m": 1, "rear_m": -1, "half_track_m": 1}}], "zones": [{"x": 0, "z": 0, "radius_m": 1, "k": 0, "tunnel": false, "checkpoint": true}], "road": {"polygons": [{"rough": false, "points": [0, 0, 1, 0, 1, 1]}]}, "walls": [], "checkpoint_bonus_s": [44, 30], "directions": [0, 0]})", "directions not in triples"},
    };
    for (const Bad& b : bad)
    {
        ClassicDriveData d;
        std::string e;
        const bool loaded = Load(b.text, d, e);
        Check(!loaded && !e.empty(), "sidecar refused: %s (%s)", b.what, e.c_str());
        if (std::string(b.what).rfind("version 1", 0) == 0 || std::string(b.what).rfind("version 2", 0) == 0)
            Check(e.find("regenerate") != std::string::npos, "an older sidecar is refused with a clear message");
    }
    ClassicDriveData d;
    std::string e;
    std::string negativeSlide = good;
    const std::string factor = R"("k": 0.7)";
    negativeSlide.replace(negativeSlide.find(factor), factor.size(), R"("k": -1)");
    const bool badFactorLoaded = Load(negativeSlide.c_str(), d, e);
    Check(!badFactorLoaded && e.find("zone 0: k") != std::string::npos, "negative slide factor rejected at its zone (%s)", e.c_str());
    e.clear();
    const bool loaded = LoadClassicDriveData(TempFile(L"tse_classic_driving_missing.json"), d, e);
    Check(!loaded && !e.empty(), "sidecar refused: missing file (%s)", e.c_str());
}

// ---- c3: Accelerate as a switch, revving before the start ----------------------------------------

// A second synthetic car (invented values) for the c3 checks.
ClassicCarSpec OtherCar()
{
    ClassicCarSpec c;
    c.index = 0;
    c.model = 0;
    c.automatic = true;
    c.vmax = 70.0f;
    c.redline = 9200.0f;
    c.grip = 0.95f;
    c.pull = 880.0f;
    c.gears = 5;
    const float ratios[5] = {210.0f, 140.0f, 95.0f, 65.0f, 43.0f}; // top gear reaches vmax
    for (int g = 0; g < 5; ++g) c.ratios[g] = ratios[g];
    return c;
}

constexpr float kTick = ClassicDrivingModel::kStep;

void TestAccelerateSwitch()
{
    // Any throttle above 200/1023 is full throttle, anything below none.
    ClassicCore a(OtherCar(), Geometry()), b(OtherCar(), Geometry()), c(OtherCar(), Geometry());
    for (ClassicCore* k : {&a, &b, &c}) k->Reset(0, 0, 0, 30.0f);
    for (int i = 0; i < 25; ++i)
    {
        a.Step(Input(0.25f, 0, 0), Ground(0), kTick);
        b.Step(Input(1.0f, 0, 0), Ground(0), kTick);
        c.Step(Input(0.19f, 0, 0), Ground(0), kTick);
    }
    Check(a.Throttle() == 1.0f && a.Speed() == b.Speed() && c.Throttle() == 0.0f && c.Speed() < 30.0f,
          "Accelerate is a switch: 0.25 drives like 1.0 (%.3f = %.3f m/s), 0.19 is off (%.3f m/s)", a.Speed(), b.Speed(),
          c.Speed());
    // From standstill a half-pulled trigger revs the engine into first gear and launches.
    ClassicCore t(OtherCar(), Geometry());
    t.Reset(0, 0, 0, 0);
    float launchAt = -1.0f;
    for (int i = 0; i < 100 && launchAt < 0; ++i)
    {
        t.Step(Input(0.5f, 0, 0), Ground(0), kTick);
        if (t.Launching()) launchAt = float(i + 1) * kTick;
    }
    Check(launchAt > 0.0f && launchAt < 1.0f, "a trigger at half travel pulls away (launch after %.2f s)", launchAt);
}

void TestStartHold()
{
    const ClassicCarSpec car = OtherCar();
    ClassicCore core(car, Geometry());
    core.Reset(3, 4, 0.5f, 0);
    DriveInput hold = Keys(1, 0, 0);
    hold.startHold = true;
    for (int i = 0; i < 50; ++i) core.Step(hold, Ground(0), kTick);
    const float revs = car.redline * (1.0f - std::pow(0.875f, 50.0f));
    Check(core.Speed() == 0.0f && core.Gear() == 0 && core.X() == 3.0f && core.Z() == 4.0f && !core.Launching() &&
              std::fabs(core.Rpm() - revs) < 1.0f,
          "before the start: standing in neutral, the engine revs toward the throttle (%.0f rpm, expected %.0f)", core.Rpm(),
          revs);
    core.Step(Keys(1, 0, 0), Ground(0), kTick);
    Check(core.Launching() && core.Gear() == 1, "at the start the revved engine launches at once (first step)");
    ClassicCore idle(car, Geometry());
    idle.Reset(0, 0, 0, 0);
    DriveInput off;
    off.startHold = true;
    for (int i = 0; i < 50; ++i) idle.Step(off, Ground(0), kTick);
    Check(idle.Rpm() < 1.0f && idle.Speed() == 0.0f, "no Accelerate before the start: idle (%.0f rpm)", idle.Rpm());

    // The cockpit remains on scene time zero while the classic engine responds to both controls.
    for (bool pad : {false, true})
    {
        auto pedal = [pad](bool down, bool beforeGreen) {
            DriveInput in = ClassicKeyInput(down && !pad, false, false, false);
            if (pad) in.throttle = ClassicHalfAxis(down ? 1.0f : 0.0f);
            in.startHold = beforeGreen;
            return in;
        };
        ClassicCore early(car, Geometry()), released(car, Geometry()), late(car, Geometry());
        for (auto* engine : {&early, &released, &late}) engine->Reset(0, 0, 0, 0);
        CockpitModel dashboard;
        dashboard.redline = 6320.0f;
        CockpitAnim needle;
        CockpitInput input{};
        auto gauges = [&](const ClassicCore& engine) {
            input.rpm01 = engine.Rpm() / car.redline;
            input.gear = engine.Gear();
            AnimateCockpit(dashboard, needle, input, {});
        };
        for (int i = 0; i < 150; ++i)
        {
            early.Step(pedal(true, true), Ground(0), kTick);
            released.Step(pedal(i < 75, true), Ground(0), kTick);
            late.Step(pedal(false, true), Ground(0), kTick);
            gauges(released);
            if (i == 74)
                Check(needle.rpm > 0.99f * dashboard.redline && needle.gear == 0 && released.Speed() == 0.0f,
                      "grid revs visible at zero speed and scene time (pad %d)", pad);
        }
        Check(needle.rpm < 1.0f && released.Throttle() == 0.0f && released.Gear() == 0,
              "grid release returns to idle (pad %d)", pad);
        for (int i = 0; i < 50; ++i)
        {
            early.Step(pedal(true, false), Ground(0), kTick);
            released.Step(pedal(false, false), Ground(0), kTick);
            late.Step(pedal(true, false), Ground(0), kTick);
            if (i == 0)
                Check(early.Gear() == 1 && late.Gear() == 0, "only the held pedal engages at once (pad %d)", pad);
        }
        Check(released.Speed() == 0.0f && released.Gear() == 0 && early.Speed() > late.Speed() && late.Speed() > 0.0f,
              "held launch leads a green press, early release stays still (pad %d)", pad);
    }
}

// ---- c3: brake lock without a turn, brake-lock body angle ------------------------------------------

void TestBrakeLockSides()
{
    const ClassicCarSpec car = OtherCar();
    auto run = [&](float side, float& yaw, float& maxBody) {
        ClassicCore core(car, Geometry());
        core.Reset(0, 0, 0, 62.0f);
        for (int i = 0; i < 10 && side != 0.0f; ++i) core.Step(Keys(1, 0, side), Ground(0), kTick);
        for (int i = 0; i < 40; ++i) core.Step(Keys(1, 0, 0), Ground(0), kTick); // straight again
        const float yaw0 = core.Yaw();
        maxBody = 0.0f;
        for (int i = 0; i < 200; ++i)
        {
            core.Step(Keys(0, 1, 0), Ground(0), kTick);
            if (std::fabs(core.BodyOffset()) > std::fabs(maxBody)) maxBody = core.BodyOffset();
        }
        yaw = std::remainder(core.Yaw() - yaw0, 2.0f * kPi);
    };
    float yawN, bodyN, yawL, bodyL, yawR, bodyR;
    run(0.0f, yawN, bodyN);
    run(-1.0f, yawL, bodyL);
    run(1.0f, yawR, bodyR);
    Check(yawN == 0.0f && bodyN == 0.0f, "brake lock without any turn since the reset: no yaw, no body angle");
    Check(yawL < -0.2f && bodyL < -0.03f, "after a left turn the lock yaws left (%.3f rad), body into it (%.3f rad)", yawL,
          bodyL);
    Check(std::fabs(yawL + yawR) < 1e-5f && std::fabs(bodyL + bodyR) < 1e-5f,
          "left and right locks mirror each other (yaw %.4f / %.4f rad)", yawL, yawR);

    // The body target of one step: 7 x lock x v / vmax x dt x sqrt 2 toward the lock's side, eased
    // with base 0.95 in the sin form. Check the first locked step from a straight, settled body.
    ClassicCore core(car, Geometry());
    core.Reset(0, 0, 0, 62.0f);
    for (int i = 0; i < 5; ++i) core.Step(Keys(1, 0, 1), Ground(0), kTick);
    for (int i = 0; i < 300; ++i) core.Step(Keys(1, 0, 0), Ground(0), kTick);
    core.SetSpeed(62.0f);
    DriveInput brake = Input(0, 1, 0); // an analog brake: full at once
    core.Step(brake, Ground(0), kTick);
    const float lock = core.BrakeLock(), v = core.Speed();
    const float target = std::sqrt(2.0f) * 7.0f * lock * v / car.vmax * kTick;
    const float expected = target + std::sin(0.0f - target) * 0.95f;
    Check(lock > 0.0f && std::fabs(core.BodyOffset() - expected) < 2e-4f,
          "brake-lock body angle after one step: %.5f rad (target %.5f, eased %.5f)", core.BodyOffset(), target, expected);
}

// ---- c3: fixed 50 Hz step on the track -------------------------------------------------------------

struct Trajectory
{
    std::vector<XMFLOAT3> steps; // core position after each fixed step
    std::vector<float> yaw;
};

Trajectory RunModel(RoadModel& road, int rate, int seconds)
{
    const float frameDt = 1.0f / float(rate);
    ClassicDrivingModel model(road, OtherCar(), Geometry(), {});
    const LineFrame::Sample g = road.Line()[0];
    model.Reset(g.pos, g.fwd, 20.0f);
    Trajectory tr;
    model.onStep = [&](const ClassicCarView&) {
        tr.steps.push_back(XMFLOAT3(model.Core().X(), 0.0f, model.Core().Z()));
        tr.yaw.push_back(model.Core().Yaw());
    };
    for (int i = 0; i < rate * seconds; ++i)
    {
        // The input changes on 0.1 s boundaries (whole steps), so frame rates of 50 Hz and more give
        // every step the same input.
        const int tenths = i * 10 / rate;
        const DriveInput in = Keys(1, tenths % 20 >= 18 ? 1.0f : 0.0f, tenths % 10 < 3 ? 0.6f : 0.0f);
        model.Step(in, frameDt);
    }
    return tr;
}

void TestFixedStep()
{
    Ring ring(150.0f, 8.0f);
    // Any frame rate: exactly 50 steps per second; the same steps for the same input.
    const Trajectory a = RunModel(ring.road, 100, 4), b = RunModel(ring.road, 200, 4), c = RunModel(ring.road, 50, 4);
    Check(a.steps.size() == 200 && b.steps.size() == 200 && c.steps.size() == 200, "4 s at 100, 200 and 50 Hz: %zu, %zu, %zu steps",
          a.steps.size(), b.steps.size(), c.steps.size());
    bool same = a.steps.size() == b.steps.size() && a.steps.size() == c.steps.size();
    for (size_t i = 0; same && i < a.steps.size(); ++i)
        same = a.steps[i].x == b.steps[i].x && a.steps[i].z == b.steps[i].z && a.yaw[i] == b.yaw[i] &&
               a.steps[i].x == c.steps[i].x && a.yaw[i] == c.yaw[i];
    Check(same, "the steps do not depend on the frame rate (identical positions and headings)");
    // 1/120 s frames (the scene's step) accumulate to 50 steps a second without losing one.
    ClassicDrivingModel m(ring.road, OtherCar(), Geometry(), {});
    const LineFrame::Sample g = ring.road.Line()[0];
    m.Reset(g.pos, g.fwd, 20.0f);
    for (int i = 0; i < 1200; ++i) m.Step(Keys(1, 0, 0), 1.0f / 120.0f);
    Check(m.Steps() == 500, "10 s of 1/120 s frames: %llu steps (500)", static_cast<unsigned long long>(m.Steps()));

    // The published pose lies between the last two steps, by the share of the next step elapsed.
    ClassicDrivingModel p(ring.road, OtherCar(), Geometry(), {});
    p.Reset(g.pos, g.fwd, 20.0f);
    for (int i = 0; i < 10; ++i) p.Step(Keys(1, 0, 0), kTick);
    const XMFLOAT3 before = p.State().pos;
    p.Step(Keys(1, 0, 0), 0.5f * kTick);
    const XMFLOAT3 mid = p.State().pos;
    p.Step(Keys(1, 0, 0), 0.5f * kTick);
    const XMFLOAT3 after = p.State().pos;
    const float half = std::sqrt((mid.x - 0.5f * (before.x + after.x)) * (mid.x - 0.5f * (before.x + after.x)) +
                                 (mid.z - 0.5f * (before.z + after.z)) * (mid.z - 0.5f * (before.z + after.z)));
    Check(half < 1e-4f && p.Steps() == 11, "half a step later the pose is halfway between the steps (%.6f m off)", half);
    // A contact moves the published pose at once; a reset starts the step again.
    const XMFLOAT3 at = p.State().pos;
    p.ApplyContact(XMFLOAT3(0.3f, 0.0f, -0.2f), XMFLOAT3(0, 0, 0), 0.0f);
    Check(std::fabs(p.State().pos.x - at.x - 0.3f) < 1e-5f && std::fabs(p.State().pos.z - at.z + 0.2f) < 1e-5f &&
              std::fabs(p.Core().X() - p.View().x) < 1e-5f,
          "a contact moves the car at once (published pose and the stepped state)");
    p.Step(Keys(1, 0, 0), 0.3f * kTick);
    p.Reset(g.pos, g.fwd, 0.0f);
    Check(p.StepFraction() == 0.0f && p.State().pos.x == p.View().x && p.Resets() == 2,
          "a reset places the car directly (nothing pending, nothing to interpolate)");
}

void TestAdjacentZones()
{
    Ring ring(150.0f, 8.0f);
    // Six zones round the ring; zone 3 sits halfway round. With zone 0 current, a jump into zone 3
    // is not an entry (only current - 1 .. current + 1 are tested); driving there in order is.
    std::vector<ClassicZone> zones(6);
    for (int i = 0; i < 6; ++i)
    {
        const XMFLOAT3 c = ring.line[size_t(i * 100)];
        zones[size_t(i)].x = c.x;
        zones[size_t(i)].z = c.z;
        zones[size_t(i)].radius = 12.0f;
        zones[size_t(i)].k = 0.1f * float(i + 1);
    }
    ClassicDrivingModel model(ring.road, OtherCar(), Geometry(), zones);
    const LineFrame::Sample s0 = ring.road.Line()[0];
    model.Reset(s0.pos, s0.fwd, 0.0f);
    model.StartRace();
    Check(model.Zone() == 0 && std::fabs(model.SlideFactor() - 0.1f) < 1e-6f, "race start: marker 0 current, its factor");
    const LineFrame::Sample s3 = ring.road.Line().At(ring.road.Line().Length() * 0.5f);
    model.Reset(s3.pos, s3.fwd, 0.0f);
    Check(model.Zone() == 0, "a marker two or more away is not entered (still %d)", model.Zone());
    const LineFrame::Sample s1 = ring.road.Line().At(ring.road.Line().Length() / 6.0f);
    model.Reset(s1.pos, s1.fwd, 0.0f);
    Check(model.Zone() == 1 && std::fabs(model.SlideFactor() - 0.2f) < 1e-6f, "the next marker is entered (%d)", model.Zone());
    const LineFrame::Sample s5 = ring.road.Line().At(ring.road.Line().Length() * 5.0f / 6.0f);
    model.Reset(s0.pos, s0.fwd, 0.0f);
    model.Reset(s5.pos, s5.fwd, 0.0f);
    Check(model.Zone() == 5, "from marker 0 the previous one wraps round (%d)", model.Zone());
}

// ---- c3: controls and readout ----------------------------------------------------------------------

void TestReadoutAndAxes()
{
    // floor(0.017 x speed in units): 100 at 100 / (0.017 x 256) m/s.
    const float v100 = 100.0f / (0.017f * 256.0f);
    Check(ClassicReadout(v100 * 1.00001f) == 100 && ClassicReadout(v100 * 0.99999f) == 99 && ClassicReadout(0.0f) == 0 &&
              ClassicReadout(-3.0f) == 0,
          "readout floor(0.017 x units/s): %d just over %.4f m/s, %d just under", ClassicReadout(v100 * 1.00001f), v100,
          ClassicReadout(v100 * 0.99999f));
    auto axis = [](float units) { return std::lround(ClassicAxis(units / 1023.0f) * 1023.0f); };
    Check(axis(50) == 0 && axis(101) == 0 && axis(102) == 102 && axis(600) == 600 && axis(2000) == 1023 && axis(-600) == -600,
          "axis: dead zone under 102 of 1023 without a rescale, clamp at 1023");
    // Full scale (1023) steers value / 1024 of the lock: 1023/1024.
    ClassicCore key(OtherCar(), Geometry()), stick(OtherCar(), Geometry());
    key.Reset(0, 0, 0, 20.0f);
    stick.Reset(0, 0, 0, 20.0f);
    for (int i = 0; i < 300; ++i)
    {
        key.Step(Keys(0, 0, 1), Ground(0), kTick);
        stick.Step(Stick(0, 0, 1), Ground(0), kTick);
        key.SetSpeed(20.0f);
        stick.SetSpeed(20.0f);
    }
    const float full = key.SteerLock(20.0f) * 1023.0f / 1024.0f;
    Check(std::fabs(key.SteerAngle() - full) < 1e-6f && std::fabs(stick.SteerAngle() - full) < 1e-6f,
          "full key and full stick steer 1023/1024 of the lock (%.6f rad, %.6f)", key.SteerAngle(), full);
    auto half = [](float units) { return std::lround(ClassicHalfAxis(units / 1023.0f) * 1023.0f); };
    Check(half(400) == 400 && half(511) == 511 && half(512) == 1023 && half(60) == 0, "half axis: full scale beyond 511");
}

// ---- c3: chase camera ------------------------------------------------------------------------------

ClassicCarView FlatCar(float x, float z, float heading)
{
    ClassicCarView v;
    v.x = x;
    v.z = z;
    v.height = 2.0f;
    v.heading = heading;
    return v;
}

void TestCameraGeometry()
{
    for (ClassicView view : {ClassicView::Near, ClassicView::Far, ClassicView::Crash, ClassicView::Bumper, ClassicView::Cockpit})
    {
        const ClassicViewGeometry g = ClassicViewParams(view);
        ClassicChaseCamera cam(view);
        const ClassicCarView car = FlatCar(10.0f, -5.0f, 0.7f);
        cam.Snap(car);
        const ClassicChaseCamera::Pose p = cam.Current(car);
        const float behind = std::hypot(p.point.x - car.x, p.point.z - car.z);
        const float above = p.point.y - car.height;
        const float back = -((p.point.x - car.x) * std::sin(car.heading) + (p.point.z - car.z) * std::cos(car.heading));
        Check(std::fabs(behind - g.distance * std::cos(g.tilt)) < 1e-4f && std::fabs(back - behind) < 1e-4f &&
                  std::fabs(above - (g.up + g.distance * std::sin(g.tilt))) < 1e-4f && std::fabs(p.pitch + g.tilt) < 1e-6f,
              "%s settled: %.3f m behind, %.3f m above the car (D cos tilt, up + D sin tilt)", ClassicViewName(view), behind,
              above);
        // The engine camera: the eye 0.5 m further back on the axis; the look point projects at 65 %
        // of the height, centred across; the horizontal field of view at 16:10 is 2 atan(320/256).
        const CameraState c = ClassicChaseCamera::ToEngine(p);
        const float eyeBack = std::hypot(c.eye.x - car.x, c.eye.z - car.z);
        Check(std::fabs(eyeBack - (g.distance + 0.5f) * std::cos(g.tilt)) < 1e-4f, "%s eye %.3f m behind the car",
              ClassicViewName(view), eyeBack);
        const XMMATRIX vp = XMMatrixLookAtLH(XMLoadFloat3(&c.eye), XMLoadFloat3(&c.target), XMLoadFloat3(&c.up)) *
                            XMMatrixPerspectiveFovLH(c.fovY, 1.6f, 0.1f, 1000.0f);
        const XMVECTOR look = XMVector3TransformCoord(XMVectorSet(car.x, car.height + g.up, car.z, 1.0f), vp);
        const float row = (1.0f - XMVectorGetY(look)) * 0.5f * 400.0f, col = (XMVectorGetX(look) + 1.0f) * 0.5f * 640.0f;
        Check(std::fabs(row - 260.0f) < 0.01f && std::fabs(col - 320.0f) < 0.01f,
              "%s: the look point on screen at row %.2f of 400, column %.2f of 640", ClassicViewName(view), row, col);
    }
    const float hfov = 2.0f * std::atan(std::tan(0.5f * ClassicChaseCamera::FovY()) * 1.6f) * 180.0f / kPi;
    Check(std::fabs(hfov - 102.68f) < 0.01f, "horizontal field of view at 16:10: %.2f deg", hfov);
    // Roll: a road higher on the right banks the camera with it (its up vector leans left).
    ClassicChaseCamera cam;
    ClassicCarView car = FlatCar(0, 0, 0);
    car.roll = 0.1f;
    cam.Snap(car);
    const CameraState c = ClassicChaseCamera::ToEngine(cam.Current(car));
    Check(c.up.x < -0.09f && c.up.x > -0.11f, "roll + 0.1 rad (right side up): camera up leans left (x %.4f)", c.up.x);
}

void TestCameraFollowing()
{
    // Yaw: a step of the heading leaves 0.905^n after n updates; the height eases with 0.5.
    ClassicChaseCamera cam;
    ClassicCarView car = FlatCar(0, 0, 0);
    cam.Snap(car);
    car.heading = 0.4f;
    car.height = 3.0f;
    const float h0 = cam.Current().height;
    cam.Step(car, kTick);
    const float hTarget = 3.0f + ClassicViewParams(ClassicView::Near).up - ClassicViewParams(ClassicView::Near).distance *
                                                                                   std::sin(cam.Current().pitch);
    Check(std::fabs(cam.Current().height - (hTarget + (h0 - hTarget) * 0.5f)) < 1e-5f, "height eases with base 0.5 per step");
    for (int i = 1; i < 10; ++i) cam.Step(car, kTick);
    const float left = (0.4f - cam.Current().yaw) / 0.4f;
    Check(std::fabs(left - std::pow(0.905f, 10.0f)) < 1e-4f, "yaw: %.4f of a heading step left after 10 steps (0.905^10)",
          left);
    // Steady turn at w rad/s: the lag settles at w dt b / (1 - b) (0.1905 w at 50 Hz).
    ClassicChaseCamera turn;
    ClassicCarView c = FlatCar(0, 0, 0);
    turn.Snap(c);
    const float w = 1.2f;
    for (int i = 0; i < 300; ++i)
    {
        c.heading = std::remainder(c.heading + w * kTick, 2.0f * kPi);
        turn.Step(c, kTick);
    }
    const float lag = std::remainder(c.heading - turn.Current().yaw, 2.0f * kPi);
    Check(std::fabs(lag / w - 0.905f / 0.095f * kTick) < 1e-3f, "steady turn: yaw lag %.4f s x w (0.1905)", lag / w);
    // The short way round across +-pi.
    ClassicChaseCamera wrap;
    ClassicCarView a = FlatCar(0, 0, 3.0f);
    wrap.Snap(a);
    a.heading = -3.0f; // 0.28 rad further, through pi
    wrap.Step(a, kTick);
    const float moved = std::remainder(wrap.Current().yaw - 3.0f, 2.0f * kPi);
    Check(moved > 0.0f && moved < 0.03f, "yaw eases the short way round across pi (%.4f rad)", moved);
    // Pitch: up a slope the view keeps its tilt relative to the road.
    ClassicChaseCamera slope;
    ClassicCarView s = FlatCar(0, 0, 0);
    s.pitch = 0.08f;
    slope.Snap(s);
    Check(std::fabs(slope.Current().pitch - (0.08f - ClassicViewParams(ClassicView::Near).tilt)) < 1e-6f,
          "on a slope the axis keeps its tilt below the road");
    // Mirror: a mirrored car gives a mirrored camera.
    ClassicChaseCamera r, l;
    ClassicCarView cr = FlatCar(3, 1, 0.2f), cl = FlatCar(-3, 1, -0.2f);
    r.Snap(cr);
    l.Snap(cl);
    float worst = 0.0f;
    for (int i = 0; i < 80; ++i)
    {
        cr.heading += 0.02f;
        cl.heading -= 0.02f;
        cr.roll = 0.05f * std::sin(0.1f * float(i));
        cl.roll = -cr.roll;
        r.Step(cr, kTick);
        l.Step(cl, kTick);
        const ClassicChaseCamera::Pose pr = r.Current(cr), pl = l.Current(cl);
        worst = std::max({worst, std::fabs(pr.point.x + pl.point.x), std::fabs(pr.point.z - pl.point.z),
                          std::fabs(pr.yaw + pl.yaw), std::fabs(pr.roll + pl.roll)});
    }
    Check(worst < 1e-5f, "left and right: mirrored cars give mirrored camera poses (%.2g)", worst);
}

void TestCameraBlend()
{
    // A position offset component of 1300 units shrinks with 0.95 per step until under 4 units
    // (200 dt): 113 steps. Angles shrink with 0.625.
    ClassicChaseCamera cam;
    ClassicCarView car = FlatCar(0, 0, 0);
    cam.Snap(car);
    cam.Switch(ClassicView::Far, car);
    const ClassicChaseCamera::State s0 = cam.Current();
    const float dz = s0.offset.z;
    int steps = 0;
    while (cam.Current().blending && steps < 1000)
    {
        cam.Step(car, kTick);
        ++steps;
    }
    const int expected = int(std::ceil(std::log((200.0f * kTick / 256.0f) / std::fabs(dz)) / std::log(0.95f)));
    Check(cam.View() == ClassicView::Far && std::fabs(s0.offPitch) > 0.05f && steps == expected,
          "near -> far blend: offset %.3f m, pitch offset %.3f rad, ends after %d steps (expected %d)", dz, s0.offPitch, steps,
          expected);
    ClassicChaseCamera fresh;
    fresh.Snap(car);
    ClassicChaseCamera::State s = fresh.Current();
    s.offset = XMFLOAT3(0, 0, 1300.0f / 256.0f);
    s.blending = true;
    ClassicChaseCamera::Pose p = ClassicChaseCamera::PoseOf(s, ClassicView::Near, 0, 0);
    Check(std::fabs(p.point.z - fresh.Current(car).point.z - 1300.0f / 256.0f) < 1e-5f, "blend offsets add to the pose");
    Check(!fresh.Switch(ClassicView::Near, car), "switching to the view shown does nothing");
}

void TestS1Views()
{
    S1RaceView selected;
    Check(selected.Camera() == ClassicView::Near, "start at the near chase view");
    for (auto view : {ClassicView::Cockpit, ClassicView::Bumper, ClassicView::Far})
        Check(selected.NextDrivingView() && selected.Camera() == view, "C cycles the driving cameras");
    Check(!selected.NextDrivingView() && selected.Camera() == ClassicView::Far,
          "the spectator cameras preserve the last driving view");
    const ClassicCarView car = FlatCar(6.0f, 20.0f, 0.0f);
    ClassicChaseCamera cam;
    cam.Snap(car);
    const float z = cam.Current(car).point.z;
    Check(cam.SelectS1(ClassicView::Bumper, car) && cam.Current().blending && cam.FirstPerson() &&
              std::fabs(z - cam.Current(car).point.z) < 1e-5f, "F1 starts its glide at the current pose");
    for (int i = 0; i < 83; ++i) cam.Step(car, kTick);
    Check(!cam.SelectS1(ClassicView::Far, car) && !cam.Interior(), "ignore a key during the glide");
    cam.Step(car, 0.0f);
    Check(cam.Current().blending, "a pause freezes the view change");
    cam.Step(car, kTick);
    const auto eye = ClassicChaseCamera::ToEngine(cam.Current(car)).eye;
    Check(!cam.Current().blending && cam.View() == ClassicView::Bumper && cam.Current(car).pitch == 0.0f &&
              eye.x == car.x && eye.z == car.z - 0.5f && eye.y == car.height + ClassicViewParams(ClassicView::Near).up,
          "the level bumper eye settles at the measured setback");
    Check(cam.SelectS1(ClassicView::Cockpit, car) && cam.Interior(), "F2 from F1 adds the interior immediately");
    Check(cam.SelectS1(ClassicView::Far, car) && !cam.Interior(), "F4 leaves the interior");
    cam.Step(car, kTick);
    cam.Snap(car);
    Check(!cam.Current().blending && cam.View() == ClassicView::Far, "a reset cancels the glide at the selected view");
    Check(cam.SelectS1(ClassicView::Cockpit, car) && !cam.Interior(), "keep the cockpit off during the approach");
    for (int i = 0; i < 93; ++i) cam.Step(car, kTick);
    Check(cam.Interior() && cam.SelectS1(ClassicView::Near, car), "a completed approach opens the cockpit and releases input");
    cam.Switch(ClassicView::Crash, car);
    Check(cam.View() == ClassicView::Crash && !cam.SelectS1(ClassicView::Cockpit, car), "a tumble overrides a user glide");
}

// The camera reads the travel heading only: a spin turns the drawn body, not the view.
void TestCameraIgnoresBody()
{
    Ring ring(200.0f, 30.0f);
    ClassicDrivingModel model(ring.road, OtherCar(), Geometry(), {});
    const LineFrame::Sample g = ring.road.Line()[0];
    model.Reset(g.pos, g.fwd, 62.0f);
    bool headingOnly = true, bodyMoved = false;
    model.onStep = [&](const ClassicCarView& v) {
        headingOnly &= v.heading == model.Core().Yaw();
        bodyMoved |= std::fabs(model.Core().BodyOffset()) > 0.05f;
    };
    // k = 0 track (no zones): brake lock after a turn swings the body.
    for (int i = 0; i < 5; ++i) model.Step(Keys(1, 0, 1), kTick);
    for (int i = 0; i < 60; ++i) model.Step(Keys(0, 1, 0), kTick);
    Check(headingOnly && bodyMoved, "the camera's car view carries the travel heading, not the drawn body");
}

// ---- c4: the original's automatic test driver (src/ClassicTestDriver.*); every point is invented ----

constexpr double kUnits = 256.0; // original world units per metre

// Engine forward (sin yaw, cos yaw) and the original's forward (sin h, -cos h) agree; turning right
// (yaw up) turns h down; the conversion round-trips.
void TestHeadingConversion()
{
    double worst = 0.0, round = 0.0;
    for (int i = -36; i <= 36; ++i)
    {
        const double yaw = 0.1 * i;
        const double h = OriginalHeading(yaw);
        worst = std::max({worst, std::fabs(std::sin(yaw) - std::sin(h)), std::fabs(std::cos(yaw) + std::cos(h))});
        round = std::max(round, std::fabs(WrapPi(EngineYaw(h) - yaw)));
    }
    Check(worst < 1e-12 && round < 1e-12, "heading conversion: same forward direction (%.1e), round trip (%.1e)", worst, round);
    Check(WrapPi(OriginalHeading(0.1) - OriginalHeading(0.0)) < 0.0, "a turn to the right (engine yaw up) lowers h");
    Check(std::fabs(OriginalHeading(kPi)) < 1e-6, "engine yaw pi (travel toward -z) is h = 0");
}

// A synthetic polyline: a straight toward -z (h = 0), then a bend of the given total turn (+ = left)
// over `bend` points, then a straight. dir = the heading toward the next point.
std::vector<ClassicRefPoint> Bend(double turn, int straight, int bend, double spacing)
{
    std::vector<ClassicRefPoint> p;
    double x = 0.0, z = 0.0, h = 0.0;
    const int n = straight + bend + straight;
    for (int i = 0; i < n; ++i)
    {
        if (i >= straight && i < straight + bend) h += turn / bend;
        ClassicRefPoint q;
        q.x = x;
        q.z = z;
        q.dir = h;
        p.push_back(q);
        x += spacing * std::sin(h);
        z -= spacing * std::cos(h);
    }
    return p;
}

void TestRefPoints()
{
    std::vector<ClassicRefPoint> pts;
    std::string error;
    const bool ok = ParseClassicRefPoints("x,z,dir\n0,0,0.01\n10,-1000,-0.015\n-5,-2000,-0.005\n", pts, error);
    Check(ok && pts.size() == 3 && pts[1].x == 10.0 && pts[1].z == -1000.0 && pts[1].dir == -0.015,
          "reference points parse (%s)", error.c_str());
    const ClassicRefCheck c = CheckClassicRefPoints(pts);
    Check(c.worst >= 0 && c.checked == 2 && c.maxError < 0.02 && c.over == 0,
          "dir = heading toward the next point: %d checked, max %.4f rad", c.checked, c.maxError);
    const std::vector<ClassicRefPoint> bend = Bend(1.0, 10, 20, 1000.0);
    const ClassicRefCheck cb = CheckClassicRefPoints(bend);
    // Each dir is the heading of its own segment by construction.
    Check(cb.maxError < 1e-9 && cb.over == 0 && cb.checked == int(bend.size()) - 1,
          "synthetic bend: every dir is its segment's heading (%.1e, %d checked)", cb.maxError, cb.checked);
    // Out of track order (sorted by x, then z): the order is rebuilt from x and z.
    std::vector<ClassicRefPoint> sorted = bend;
    std::sort(sorted.begin(), sorted.end(), [](const ClassicRefPoint& a, const ClassicRefPoint& b) {
        return a.x != b.x ? a.x < b.x : a.z < b.z;
    });
    const ClassicRefCheck cs = CheckClassicRefPoints(sorted);
    Check(cs.maxError < 1e-9 && cs.over == 0 && cs.checked >= int(bend.size()) - 2,
          "points out of track order: the order is rebuilt (%d checked, max %.1e)", cs.checked, cs.maxError);
    // A closed loop in any row order (a circle of 64 points, the rows rotated).
    std::vector<ClassicRefPoint> loop;
    for (int i = 0; i < 64; ++i)
    {
        const double a0 = 2.0 * kPi * ((i + 20) % 64) / 64.0, a1 = 2.0 * kPi * ((i + 21) % 64) / 64.0;
        ClassicRefPoint q;
        q.x = 20000.0 * std::cos(a0);
        q.z = 20000.0 * std::sin(a0);
        q.dir = std::atan2(20000.0 * (std::cos(a1) - std::cos(a0)), -20000.0 * (std::sin(a1) - std::sin(a0)));
        loop.push_back(q);
    }
    std::reverse(loop.begin() + 10, loop.end());
    const ClassicRefCheck cl = CheckClassicRefPoints(loop);
    Check(cl.maxError < 1e-9 && cl.checked == 64, "a closed loop in another row order: %d checked, max %.1e", cl.checked,
          cl.maxError);
    // A file in the engine's heading convention does not fit (most points off).
    std::vector<ClassicRefPoint> engine = bend;
    for (ClassicRefPoint& q : engine) q.dir = EngineYaw(q.dir);
    const ClassicRefCheck ce = CheckClassicRefPoints(engine);
    Check(ce.over * 2 > ce.checked, "dir in the engine's convention is detected (%d of %d off)", ce.over, ce.checked);
    struct Bad
    {
        const char* text;
        const char* what;
    } bad[] = {{"x,z,heading\n0,0,0\n1,1,1\n", "another header"},
               {"x,z,dir\n0,0,0\n", "one point"},
               {"x,z,dir\n0,0,0\n1,a,1\n", "not a number"},
               {"x,z,dir\n0,0,0\n1,1\n", "two fields"},
               {"", "empty"}};
    for (const Bad& b : bad)
    {
        std::vector<ClassicRefPoint> p;
        std::string e;
        const bool parsed = ParseClassicRefPoints(b.text, p, e);
        Check(!parsed && !e.empty(), "reference points refused: %s (%s)", b.what, e.c_str());
    }
    std::vector<ClassicRefPoint> p;
    std::string e;
    const bool missing = LoadClassicRefPoints(TempFile(L"tse_classic_refpoints_missing.csv"), p, e);
    Check(!missing && !e.empty(), "reference points refused: missing file (%s)", e.c_str());
    const std::wstring path = TempFile(L"tse_classic_refpoints_test.csv");
    {
        std::ofstream f(path, std::ios::binary);
        f << "x,z,dir\r\n0,0,0\r\n0,-1000,0\r\n";
    }
    const bool loaded = LoadClassicRefPoints(path, p, e);
    DeleteFileW(path.c_str());
    Check(loaded && p.size() == 2, "reference points load from a file with CRLF lines");
}

// The car at a point of `pts`, heading `h` (original convention), in engine terms for Decide.
ClassicTestDriver::Keys At(ClassicTestDriver& d, const std::vector<ClassicRefPoint>& pts, size_t i, double h, float k,
                           double lateralUnits = 0.0)
{
    const ClassicRefPoint& q = pts[i];
    // Left of the original's forward (sin h, -cos h) is (cos h, sin h).
    const double x = q.x + lateralUnits * std::cos(q.dir), z = q.z + lateralUnits * std::sin(q.dir);
    return d.Decide(x / kUnits, z / kUnits, EngineYaw(h), k);
}

void TestFollower()
{
    const std::vector<ClassicRefPoint> pts = Bend(0.0, 20, 0, 1000.0); // straight toward -z, h = 0
    ClassicTestDriver d(ClassicTestDriver::Mode::Follower, pts);
    ClassicTestDriver::Keys k = At(d, pts, 5, 0.05, 0.0f);
    Check(k.right && !k.left && k.accelerate && !k.brake && d.Error() < -0.035,
          "follower: heading left of the track (err %.3f) -> Right, Accelerate, no brake", d.Error());
    k = At(d, pts, 5, -0.05, 0.0f);
    Check(k.left && !k.right && d.Error() > 0.035, "follower: heading right of the track (err %+.3f) -> Left", d.Error());
    k = At(d, pts, 5, 0.03, 0.0f);
    Check(!k.left && !k.right && k.accelerate, "follower: inside the 0.035 rad band -> no steering key");
    k = At(d, pts, 5, -0.036, 0.0f);
    Check(k.left && !k.right, "follower: just outside the band -> a key");
    // The nearest point by squared x/z distance.
    d.Decide(300.0 / kUnits, -5400.0 / kUnits, EngineYaw(0.0), 0.0f);
    const int n5 = d.Nearest();
    d.Decide(300.0 / kUnits, -5600.0 / kUnits, EngineYaw(0.0), 0.0f);
    Check(n5 == 5 && d.Nearest() == 6, "nearest point by squared x/z distance (%d, %d)", n5, d.Nearest());
    // Taps outside a k > 0 stretch is the follower.
    ClassicTestDriver t(ClassicTestDriver::Mode::Taps, pts);
    k = At(t, pts, 5, 0.05, 0.0f);
    Check(k.right && t.LastPhase() == ClassicTestDriver::Phase::Follow, "taps with k = 0: the follower rule");
    // The keys go through the keyboard's classic raw mapping.
    const DriveInput left = ClassicKeyInput(true, false, true, false), right = ClassicKeyInput(true, false, false, true);
    const DriveInput none = ClassicKeyInput(true, false, false, false), both = ClassicKeyInput(true, false, true, true);
    Check(left.steer == -1.0f && right.steer == 1.0f && none.steer == 0.0f && both.steer == 0.0f && left.throttle == 1.0f &&
              !left.steerAxis && !left.brakeKey && left.brake == 0.0f,
          "keys as full-scale raw controls (Left -1, Right +1, Accelerate 1, no brake)");
}

void TestTaps()
{
    // A left bend (+0.75 rad over 40 points) after a straight; the slide factor is k = 0.6 from point 5.
    const std::vector<ClassicRefPoint> pts = Bend(0.75, 10, 40, 500.0);
    ClassicTestDriver d(ClassicTestDriver::Mode::Taps, pts);
    // In the stretch, before the bend starts: the follower rule (phase W).
    ClassicTestDriver::Keys k = At(d, pts, 6, 0.05, 0.6f);
    Check(k.right && d.LastPhase() == ClassicTestDriver::Phase::Wait && d.BendSign() == 0,
          "taps: k > 0 before the bend -> the follower rule");
    // The bend starts once the track direction turned more than 0.04 rad from the stretch's entry
    // (point 12: 0.056 rad turned).
    size_t start = 0;
    for (size_t i = 7; i < pts.size() && d.BendSign() == 0; ++i)
    {
        At(d, pts, i, pts[i].dir, 0.6f);
        start = i;
    }
    Check(d.BendSign() == 1 && pts[start].dir > 0.04 && pts[start - 1].dir <= 0.04,
          "taps: the bend starts past 0.04 rad of turn (point %zu, %.3f rad), sign + (left)", start, pts[start].dir);
    // Then: the key toward the bend in a 0.45 s on / 0.15 s off cycle (23 / 7 steps of 0.02 s).
    // The first decision of the bend was the cycle's first step.
    int on = 1, off = 0, firstOff = -1;
    bool onlyLeft = true;
    for (int s = 1; s < 60; ++s)
    {
        k = At(d, pts, start, pts[start].dir, 0.6f); // err 0: tap region
        onlyLeft &= !k.right;
        if (k.left) ++on;
        else
        {
            ++off;
            if (firstOff < 0) firstOff = s;
        }
    }
    Check(on == 46 && off == 14 && firstOff == 23 && onlyLeft,
          "taps: 0.45 / 0.15 s cycle -> %d on / %d off in 60 steps, first off at step %d, toward the bend only", on, off,
          firstOff);
    // Over-rotated into the bend: between -0.25 and -0.10 no key, beyond -0.25 the counter-steer.
    k = At(d, pts, start, pts[start].dir + 0.15, 0.6f);
    Check(!k.left && !k.right && d.LastPhase() == ClassicTestDriver::Phase::Hold, "taps: err x sign -0.15 -> no steering key");
    k = At(d, pts, start, pts[start].dir + 0.30, 0.6f);
    Check(k.right && !k.left && d.LastPhase() == ClassicTestDriver::Phase::Counter, "taps: err x sign -0.30 -> counter-steer (Right)");
    k = At(d, pts, start, pts[start].dir - 0.30, 0.6f);
    Check(d.LastPhase() == ClassicTestDriver::Phase::TapOn || d.LastPhase() == ClassicTestDriver::Phase::TapOff,
          "taps: pointing outside the bend stays in the tap cycle (no follower correction)");
    // k back to 0: the follower again; a new stretch starts a new bend detection.
    k = At(d, pts, start + 5, pts[start + 5].dir + 0.05, 0.0f);
    Check(k.right && d.LastPhase() == ClassicTestDriver::Phase::Follow && d.BendSign() == 0, "taps: k = 0 -> the follower");
    At(d, pts, start + 6, pts[start + 6].dir, 0.6f);
    Check(d.LastPhase() == ClassicTestDriver::Phase::Wait, "taps: a new k > 0 stretch remembers its own entry direction");

    // Left and right alike: the mirrored bend (x -> -x, dir -> -dir) gives the mirrored keys.
    std::vector<ClassicRefPoint> mirror = pts;
    for (ClassicRefPoint& q : mirror)
    {
        q.x = -q.x;
        q.dir = -q.dir;
    }
    ClassicTestDriver a(ClassicTestDriver::Mode::Taps, pts), b(ClassicTestDriver::Mode::Taps, mirror);
    bool same = true;
    for (size_t i = 5; i < pts.size(); ++i)
        for (double dh : {-0.4, -0.2, -0.05, 0.0, 0.05, 0.2, 0.4})
        {
            const ClassicTestDriver::Keys ka = At(a, pts, i, pts[i].dir + dh, 0.6f);
            const ClassicTestDriver::Keys kb = At(b, mirror, i, mirror[i].dir - dh, 0.6f);
            same &= ka.left == kb.right && ka.right == kb.left && a.LastPhase() == b.LastPhase() &&
                    a.BendSign() == -b.BendSign() && a.Nearest() == b.Nearest();
        }
    Check(same, "taps: a mirrored right bend gives the mirrored keys and phases");
}

// On the synthetic ring road (a left-hand loop): the model asks the hook before every fixed step,
// the driver decides from the previous step's state, and the follower keeps the car on the road.
void TestDriverOnRing()
{
    Ring ring(150.0f, 12.0f);
    std::vector<ClassicRefPoint> pts;
    const size_t n = ring.line.size();
    for (size_t i = 0; i < n; ++i)
    {
        const XMFLOAT3& a = ring.line[i];
        const XMFLOAT3& b = ring.line[(i + 1) % n];
        ClassicRefPoint q;
        q.x = a.x * kUnits;
        q.z = a.z * kUnits;
        q.dir = std::atan2(double(b.x - a.x), -double(b.z - a.z));
        pts.push_back(q);
    }
    ClassicDrivingModel m(ring.road, OtherCar(), Geometry(), {});
    const LineFrame::Sample g = ring.road.Line()[0];
    m.Reset(g.pos, g.fwd, 0.0f);
    ClassicTestDriver d(ClassicTestDriver::Mode::Follower, pts);
    uint64_t calls = 0;
    bool fromPrevious = true;
    float worstErr = 0.0f;
    int lefts = 0, rights = 0;
    m.inputHook = [&](const DriveInput&) {
        ++calls;
        fromPrevious &= calls == m.Steps() + 1 && m.Core().X() == m.View().x; // the state of the step before
        const ClassicTestDriver::Keys k = d.Decide(m.Core().X(), m.Core().Z(), m.Core().Yaw(), m.SlideFactor());
        lefts += k.left;
        rights += k.right;
        if (calls > 250) worstErr = std::max(worstErr, float(std::fabs(d.Error())));
        return ClassicKeyInput(k.accelerate, k.brake, k.left, k.right);
    };
    uint32_t hits10 = 0;
    float d8 = 0.0f, d14 = 0.0f;
    for (int i = 1; i <= 2400; ++i) // 20 s
    {
        m.Step(DriveInput{}, 1.0f / 120.0f);
        if (i == 960) d8 = m.State().d;
        if (i == 1200) hits10 = m.State().wallHits;
        if (i == 1680) d14 = m.State().d;
    }
    Check(calls == 1000 && m.Steps() == 1000 && fromPrevious, "the hook decides once per fixed step from the previous step (%llu)",
          static_cast<unsigned long long>(calls));
    // The follower aligns the heading only (no correction across): on a long bend the heading stays
    // up to the 0.035 rad band outside the track direction, so the car drifts outward (to the right
    // of a left-hand loop) and in the end reaches the edge.
    Check(hits10 == 0 && d8 > 0.0f && d14 > d8 + 2.0f && m.Core().Speed() > 30.0f,
          "follower on a left-hand ring: no wall hit in 10 s, drifts outward (%+.2f m at 8 s, %+.2f m at 14 s), %.1f m/s",
          d8, d14, m.Core().Speed());
    Check(lefts > rights && worstErr < 0.06f, "follower: mostly Left keys on a left-hand loop (%d / %d), |err| <= %.3f rad after 5 s",
          lefts, rights, worstErr);
}
// ---- c5: the contact world on synthetic geometry ---------------------------------------------

ClassicRoadPolygon Rect(float x0, float z0, float x1, float z1, bool rough = false)
{
    ClassicRoadPolygon p;
    p.rough = rough;
    p.points = {XMFLOAT2(x0, z0), XMFLOAT2(x1, z0), XMFLOAT2(x1, z1), XMFLOAT2(x0, z1)};
    return p;
}

void TestTrackArea()
{
    // Two squares with a 0.05 m crack between them, a concave L, a rough strip under a smooth one,
    // a polygon across many grid cells at negative coordinates.
    std::vector<ClassicRoadPolygon> polys = {Rect(0, 0, 10, 10), Rect(10.05f, 0, 20, 10), Rect(30, 0, 31, 10)};
    ClassicRoadPolygon l;
    l.points = {XMFLOAT2(40, 0), XMFLOAT2(50, 0), XMFLOAT2(50, 2), XMFLOAT2(42, 2), XMFLOAT2(42, 10), XMFLOAT2(40, 10)};
    polys.push_back(l);
    polys.push_back(Rect(60, 0, 70, 10, true));
    polys.push_back(Rect(60, 4, 70, 6));
    polys.push_back(Rect(-100, -100, -40, -60, true));
    ClassicTrackArea area;
    area.Build(polys, {});
    Check(area.PolygonCount() == 7 && area.RoughCount() == 2, "area: %zu polygons, %zu rough", area.PolygonCount(), area.RoughCount());
    Check(area.At(5, 5) == ClassicSurface::Road && area.At(-1, 5) == ClassicSurface::Off && area.At(25, 5) == ClassicSurface::Off,
          "inside a polygon is road, outside is a wall");
    Check(area.At(10.02f, 5) == ClassicSurface::Road, "a crack narrower than the retries (+10..+30 units) is road");
    Check(area.At(29.8f, 5) == ClassicSurface::Off && area.At(29.9f, 5) == ClassicSurface::Road,
          "the retries reach 30 units (0.117 m) along x and z: 0.2 m short is off, 0.1 m short is on");
    Check(area.At(45, 1) == ClassicSurface::Road && area.At(45, 5) == ClassicSurface::Off && area.At(41, 8) == ClassicSurface::Road,
          "concave outline: the notch of the L is off the road");
    Check(area.At(65, 2) == ClassicSurface::Rough && area.At(65, 5) == ClassicSurface::Road,
          "rough ground; a smooth polygon over it wins");
    Check(area.At(-70, -80) == ClassicSurface::Rough && area.At(-70, -50) == ClassicSurface::Off,
          "a polygon over many grid cells at negative coordinates");

    // Heights: a face's plane under the point; of two layers the one nearest the given height.
    ClassicRoadPolygon ramp = Rect(100, 0, 110, 10);
    ramp.heights = {0.0f, 1.0f, 1.0f, 0.0f}; // rises 0.1 m per metre along x
    ClassicRoadPolygon lower = Rect(100, 0, 110, 10), upper = Rect(100, 0, 110, 10);
    lower.heights = {-5.0f, -5.0f, -5.0f, -5.0f};
    upper.heights = {7.0f, 7.0f, 7.0f, 7.0f};
    ClassicTrackArea heights;
    heights.Build({ramp, Rect(120, 0, 130, 10)}, {});
    ClassicTrackArea layers;
    layers.Build({lower, upper}, {});
    float y = 0.0f, y2 = 0.0f, y3 = 0.0f;
    const bool onRamp = heights.Height(104.0f, 5.0f, 0.0f, y);
    const bool noHeights = heights.Height(125.0f, 5.0f, 0.0f, y2);
    const bool layered = layers.Height(105.0f, 5.0f, 5.0f, y3);
    Check(onRamp && std::fabs(y - 0.4f) < 1e-4f && !noHeights && layered && std::fabs(y3 - 7.0f) < 1e-5f && !heights.Height(90, 5, 0, y),
          "road heights: the face's plane (%.3f m at 4 m up a 10 %% ramp), none without heights or off the road, the layer "
          "nearest the car (%.1f m)", y, y3);

    // Push-out: a wall along x at z = 0 with the road on +z (two segments; the nearer middle wins).
    ClassicWallLine w;
    w.points = {XMFLOAT2(-50, 0), XMFLOAT2(0, 0), XMFLOAT2(50, 0)};
    w.roadSide = {1, 1}; // direction +x, road at +z: dx * pz > 0
    ClassicWallLine opposite;
    opposite.points = {XMFLOAT2(-50, 30), XMFLOAT2(50, 30)};
    opposite.roadSide = {-1};
    ClassicTrackArea walled;
    walled.Build({Rect(-50, 0, 50, 30)}, {w, opposite});
    const float inside = 30.0f / 256.0f;
    ClassicTrackArea::Push p = walled.PushOut(20.0f, -0.5f);
    Check(p.found && std::fabs(p.x) < 1e-5f && std::fabs(p.z - (0.5f + inside)) < 1e-5f && std::fabs(std::fabs(p.lineX) - 1.0f) < 1e-6f,
          "beyond a wall: pushed along its normal to 30 units inside (%.4f, %.4f)", p.x, p.z);
    p = walled.PushOut(20.0f, 0.05f);
    Check(p.found && std::fabs(p.z - (inside - 0.05f)) < 1e-5f, "just inside the line: pushed to 30 units inside (%.4f)", p.z);
    p = walled.PushOut(20.0f, 0.5f);
    Check(!p.found, "30 units or more inside the line: not pushed (off the surface, not at a wall)");
    p = walled.PushOut(10.0f, 31.0f);
    Check(p.found && std::fabs(p.z + (1.0f + inside)) < 1e-5f, "the far wall pushes back toward its own road side (%.4f)", p.z);
}

// Characterize two large corrections from the boundary audit (#183). These document the
// current solver while the original's response at the same locations is still unmeasured.
void TestBoundaryCorrections()
{
    // The driving surface extends beyond a wall line. Walls checks At before PushOut,
    // so the whole rough strip is traversable until the first corner leaves the strip.
    ClassicWallLine line;
    line.points = {XMFLOAT2(5, -10), XMFLOAT2(5, 10)};
    line.roadSide = {1};
    ClassicTrackArea verge;
    verge.Build({Rect(-5, -10, 5, 10), Rect(5, -10, 7, 10, true)}, {line});
    const auto across = verge.PushOut(7.5f, 0.0f);
    Check(verge.At(6.5f, 0.0f) == ClassicSurface::Rough && verge.At(7.5f, 0.0f) == ClassicSurface::Off &&
              across.found && across.x < -2.5f && std::fabs(across.z) < 1e-5f,
          "leaving a rough verge beyond the line pushes all the way across it (%.3f, %.3f)", across.x, across.z);

    // At a bend a short return has the nearer midpoint. The finite road edge is much closer,
    // but the midpoint rule resolves along the road instead of back across the road.
    ClassicWallLine bend;
    bend.points = {XMFLOAT2(-20, 0), XMFLOAT2(0, 0), XMFLOAT2(0, -1)};
    bend.roadSide = {1, 1};
    ClassicTrackArea turn;
    turn.Build({Rect(-20, 0, 0, 5), Rect(0, -1, 5, 5)}, {bend});
    const auto along = turn.PushOut(-2.0f, -0.5f);
    const float gap = turn.WallLineDistance(-2.0f, -0.5f);
    Check(turn.At(-2.0f, -0.5f) == ClassicSurface::Off && std::fabs(gap - 0.5f) < 1e-5f &&
              along.found && along.x > 2.0f && std::fabs(along.z) < 1e-5f,
          "a short return can push along the road despite a nearer edge (%.3f, %.3f)", along.x, along.z);

    // Both sides of the junction. Near the corner the short segment really is
    // the closest wall. Across that segment the probe is back on the road.
    const auto nearEnd = turn.PushOut(-0.25f, -0.5f);
    Check(turn.At(-0.25f, -0.5f) == ClassicSurface::Off &&
              std::fabs(turn.WallLineDistance(-0.25f, -0.5f) - 0.25f) < 1e-5f &&
              nearEnd.found && nearEnd.x > 0.25f && std::fabs(nearEnd.z) < 1e-5f,
          "the short wall stops a probe on its outer side");
    Check(turn.At(0.25f, -0.5f) == ClassicSurface::Road &&
              std::fabs(turn.WallLineDistance(0.25f, -0.5f) - 0.25f) < 1e-5f &&
              !turn.PushOut(0.25f, -0.5f).found,
          "the same gap on the road side of the short wall needs no correction");
    const auto longEdge = turn.PushOut(-8.0f, -0.5f);
    Check(turn.At(-8.0f, -0.5f) == ClassicSurface::Off &&
              std::fabs(turn.WallLineDistance(-8.0f, -0.5f) - gap) < 1e-5f &&
              longEdge.found && std::fabs(longEdge.x) < 1e-5f && longEdge.z > gap,
          "further from the corner both distance tests select the long wall");
}

// A straight flat road model along +z (x -6..6, z -250..250) for the heights.
struct Strip
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<XMFLOAT3> line;
    RoadModel road;

    Strip()
    {
        const int n = 500;
        for (int i = 0; i <= n; ++i)
            for (float x : {-6.0f, 6.0f})
            {
                Vertex v = {};
                v.pos = XMFLOAT3(x, 0.0f, -250.0f + float(i));
                v.normal = XMFLOAT3(0, 1, 0);
                v.color = 0xFFFFFFFFu;
                vertices.push_back(v);
            }
        for (uint32_t i = 0; i < uint32_t(n); ++i)
            for (uint32_t k : {0u, 2u, 1u, 1u, 2u, 3u}) indices.push_back(2 * i + k);
        for (int i = 0; i <= 480; ++i) line.push_back(XMFLOAT3(0.0f, 0.0f, -240.0f + float(i)));
        MeshRange track;
        track.indexCount = uint32_t(indices.size());
        road.Build(vertices, indices, track, {line}, {});
    }
};

void TestWallsInModel()
{
    // A straight road along +z, 10 m wide, walls on both edges; the car heads 30 degrees toward
    // the right wall.
    Strip ring; // the road model (height); the area is the straight road
    std::vector<ClassicWallLine> walls(2);
    walls[0].points = {XMFLOAT2(-5, -200), XMFLOAT2(-5, 200)};
    walls[0].roadSide = {-1}; // direction +z, road at +x: dx * pz - dz * px = -px < 0
    walls[1].points = {XMFLOAT2(5, -200), XMFLOAT2(5, 200)};
    walls[1].roadSide = {1};
    ClassicTrackArea area;
    area.Build({Rect(-5, -200, 5, 200)}, walls);
    ClassicDrivingModel model(ring.road, OtherCar(), Geometry(), {}, &area);
    const float a = 30.0f * kPi / 180.0f;
    model.Reset(XMFLOAT3(2.0f, 0.0f, 0.0f), XMFLOAT3(std::sin(a), 0.0f, std::cos(a)), 30.0f);
    float before = 0.0f, after = 0.0f, s = 0.0f;
    uint8_t corners = 0;
    bool blocked = false;
    for (int i = 0; i < 50 && before == 0.0f; ++i)
    {
        const float v = model.Core().Speed();
        model.Step(Input(0, 0, 0), kTick);
        const ClassicDrivingModel::WallContact& w = model.LastWall();
        if (w.hit)
        {
            before = v;
            after = model.Core().Speed();
            s = w.obliqueness;
            corners = w.corners;
            blocked = w.side == 1;
        }
    }
    Check(std::fabs(s - 0.5f) < 0.02f, "wall hit at 30 degrees: obliqueness %.3f (sin 30 = 0.5)", s);
    const auto& lineHit = model.LastWall();
    Check(std::fabs(lineHit.point.x - 5.0f) < 1e-4f && lineHit.point.y > 0.0f && lineHit.normal.x < -0.99f,
          "a course line without a drawn face places the contact at the right edge");
    Check(before > 0.0f && std::fabs(after - before * (1.0f - 0.9f * s)) < 0.03f * before && (corners & 2) && blocked,
          "the front-right corner hits the right wall (corners %u): %.2f -> %.2f m/s (x (1 - 0.9 s))", unsigned(corners), before,
          after);
    Check(model.Core().X() + 0.85f < 5.0f, "the car is back inside the wall (centre x %.2f)", model.Core().X());
    // After the hit the car points away from the wall (nose turned left by the yaw kick).
    for (int i = 0; i < 25; ++i) model.Step(Input(0, 0, 0), kTick);
    Check(model.Core().Yaw() < a, "the hit turns the nose away from the wall (%.3f -> %.3f rad)", a, model.Core().Yaw());

    // A corner in the right wall stops steering right.
    ClassicDrivingModel hold(ring.road, OtherCar(), Geometry(), {}, &area);
    hold.Reset(XMFLOAT3(4.6f, 0.0f, 0.0f), XMFLOAT3(0, 0, 1), 5.0f);
    hold.Step(Input(0, 0, 1), kTick); // the step finds the corner in the wall
    const bool inWall = (hold.LastWall().corners & 2) != 0;
    hold.Step(Input(0, 0, 1), kTick);
    Check(inWall && hold.Core().SteerAngle() <= 0.0f, "with the front-right corner in the wall the car does not steer right (%.4f)",
          hold.Core().SteerAngle());

    // No area: no walls at all (the engine's road extent is not a wall in the classic model).
    ClassicDrivingModel free(ring.road, OtherCar(), Geometry(), {});
    // (the same straight road)
    free.Reset(XMFLOAT3(2.0f, 0.0f, 0.0f), XMFLOAT3(std::sin(a), 0.0f, std::cos(a)), 30.0f);
    bool none = true;
    for (int i = 0; i < 100; ++i)
    {
        free.Step(Input(0, 0, 0), kTick);
        none &= !free.LastWall().hit;
    }
    Check(none, "without the drivable area there are no walls");
}

void TestTwoProbeWall()
{
    // Characterize the remaster's rule. One side of the car crosses a straight wall at
    // one end and a bevel at the other. Combining the pushes per axis would add a z kick.
    Strip strip;
    const ClassicDrawnBox box{0.0f, 0.0f, 0.9f, 2.0f, 1.2f};
    for (int side : {-1, 1})
    {
        for (bool frontBevel : {false, true})
        {
            const float edge = 5.0f * side, wide = 5.6f * side;
            ClassicWallLine wall;
            wall.points = {{frontBevel ? edge : wide, -5}, {edge, 0}, {frontBevel ? wide : edge, 5}};
            wall.roadSide = {int8_t(side), int8_t(side)};
            ClassicRoadPolygon road;
            road.points = {{0, -5}, wall.points[0], wall.points[1], wall.points[2], {0, 5}};
            ClassicTrackArea area;
            area.Build({road}, {wall});
            ClassicDrivingModel car(strip.road, OtherCar(), Geometry(), {}, &area);
            ClassicDrivingModel free(strip.road, OtherCar(), Geometry(), {});
            for (auto* model : {&car, &free})
            {
                model->SetDrawnBox(box);
                model->Reset({4.55f * side, 0, 0}, {0, 0, 1}, 5.0f);
                model->Step(Input(0, 0, 0), kTick);
            }
            const float x = free.Core().X() + side * box.halfW;
            const float dz = frontBevel ? box.halfL : -box.halfL;
            const auto straight = area.PushOut(x, free.Core().Z() - dz);
            const auto bevel = area.PushOut(x, free.Core().Z() + dz);
            const auto& hit = car.LastWall();
            Check(hit.hit && hit.side == side && hit.corners == (side < 0 ? 5 : 10) && straight.found && bevel.found &&
                      std::fabs(straight.x) > std::hypot(bevel.x, bevel.z) && std::fabs(bevel.z) > 0.01f,
                  "two wall probes on side %d, bevel at %s, contact mask %u", side, frontBevel ? "front" : "rear",
                  unsigned(hit.corners));
            const float dx = car.Core().X() - free.Core().X(), dzCar = car.Core().Z() - free.Core().Z();
            Check(std::fabs(dx - straight.x) < 1e-5f && std::fabs(dzCar) < 1e-5f &&
                      std::fabs(hit.speedAfter - hit.speedBefore) < 1e-5f,
                  "two wall probes use the deeper push (%.4f, %.4f m), bevel z %.4f m", dx, dzCar, bevel.z);
        }
    }
}

void TestRoughGround()
{
    const float toSpec = 0.0001f * 256.0f * 256.0f;
    // Load: 1000 per front and 600 per rear wheel on rough ground, signed with the turn.
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, 20.0f);
    ClassicGround g = Ground(0);
    g.roughFront = 2;
    g.roughRear = 1;
    core.Step(Input(0, 0, 0), g, kTick);
    Check(std::fabs(core.GrassLoad() * toSpec + 2600.0f) < 0.5f && core.Load() == core.GrassLoad() && !core.Sliding(),
          "rough load straight: %.0f (2 x 1000 + 600, the original's left sign), k = 0 never slides", core.GrassLoad() * toSpec);
    for (int i = 0; i < 20; ++i) core.Step(Input(0, 0, 1), g, kTick);
    Check(core.GrassLoad() * toSpec > 2599.0f, "turning right: the rough load has the turn's sign (%.0f)", core.GrassLoad() * toSpec);

    // It adds to the cornering load: just under the limit without it, sliding with it.
    ClassicCore a(GenericCar(), Geometry()), b(GenericCar(), Geometry());
    const float v = 40.0f;
    a.Reset(0, 0, 0, v);
    b.Reset(0, 0, 0, v);
    // Steering fraction that gives 95 % of the limit at k = 1.
    const float target = 0.95f * a.LoadLimit();
    const float steer = std::atan(target * Geometry().wheelbase / (v * v * v)) / (kFull * a.SteerLock(v));
    ClassicGround rough = Ground(1);
    rough.roughFront = 2;
    rough.roughRear = 2;
    bool aSlid = false, bSlid = false;
    for (int i = 0; i < 100; ++i)
    {
        a.SetSpeed(v);
        b.SetSpeed(v);
        a.Step(Input(0, 0, steer), Ground(1), kTick);
        b.Step(Input(0, 0, steer), rough, kTick);
        aSlid |= a.Sliding();
        bSlid |= b.Sliding();
    }
    Check(!aSlid && bSlid, "95 %% of the limit slides only with all four wheels on rough ground (+3200)");

    // Steering jitter: with a front wheel on it, at a crawl the full draw, shrinking with speed.
    ClassicCore j(GenericCar(), Geometry());
    j.Reset(0, 0, 0, 0.0f);
    ClassicGround jg = Ground(0);
    jg.roughFront = 1;
    jg.jitter = 0.04f;
    j.Step(Input(0, 0, 0), jg, kTick);
    const float slow = j.SteerAngle();
    ClassicCore jf(GenericCar(), Geometry());
    jf.Reset(0, 0, 0, 0.75f * GenericCar().vmax);
    jf.Step(Input(0, 0, 0), jg, kTick);
    Check(std::fabs(slow - 0.04f) < 1e-5f && std::fabs(jf.SteerAngle() - 0.02f) < 1e-3f,
          "jitter: %.4f rad at a crawl, %.4f at 3/4 of top speed (x sqrt(1 - v / vmax))", slow, jf.SteerAngle());
    ClassicCore jc(GenericCar(), Geometry());
    jc.Reset(0, 0, 0, 0.9f * GenericCar().vmax);
    jg.jitter = -0.05f;
    for (int i = 0; i < 50; ++i) jc.Step(Input(0, 0, 0), jg, kTick);
    Check(jc.SteerAngle() <= -0.95f * jc.SteerLock(jc.Speed()) && jc.SteerAngle() >= -jc.SteerLock(jc.Speed()) - 1e-4f,
          "the jitter stays within the lock (%.4f / %.4f rad)", jc.SteerAngle(), jc.SteerLock(jc.Speed()));
    ClassicCore jn(GenericCar(), Geometry());
    jn.Reset(0, 0, 0, 10.0f);
    jg.roughFront = 0;
    jg.roughRear = 2;
    jn.Step(Input(0, 0, 0), jg, kTick);
    Check(jn.SteerAngle() == 0.0f, "rear wheels on rough ground do not shake the steering");

    // The draws: deterministic, both signs, within range.
    int pos = 0, neg = 0;
    float jmax = 0.0f, lmax = 0.0f;
    bool same = true;
    for (int i = 0; i < 2000; ++i)
    {
        const float x = -40.0f + 0.037f * float(i), z = 12.0f - 0.051f * float(i);
        const float d = ClassicRoughJitter(x, z);
        same &= d == ClassicRoughJitter(x, z) && ClassicRoughJolt(x, z, 2) == ClassicRoughJolt(x, z, 2);
        pos += d > 0.0f;
        neg += d < 0.0f;
        jmax = std::max(jmax, std::fabs(d));
        lmax = std::max(lmax, std::fabs(ClassicRoughJolt(x, z, i % 4)));
    }
    Check(same && pos > 800 && neg > 800 && jmax <= 63.0f * 0.0008f + 1e-6f && jmax > 0.045f && lmax <= 15.0f / 256.0f + 1e-6f &&
              lmax > 12.0f / 256.0f,
          "draws: deterministic, %d + / %d -, |jitter| <= %.4f rad, |jolt| <= %.4f m", pos, neg, jmax, lmax);

    // A hard brake with a front wheel on rough ground spins instead of locking.
    ClassicCore br(GenericCar(), Geometry()), lk(GenericCar(), Geometry());
    br.Reset(0, 0, 0, 60.0f);
    lk.Reset(0, 0, 0, 60.0f);
    ClassicGround front = Ground(0);
    front.roughFront = 1;
    bool spun = false;
    for (int i = 0; i < 30; ++i)
    {
        br.Step(Keys(0, 1, 0), front, kTick);
        lk.Step(Keys(0, 1, 0), Ground(0), kTick);
        spun |= br.Spinning() && br.BrakeSpin();
    }
    Check(spun && br.BrakeLock() == 0.0f && br.BodyOffset() < -3.0f, "brake + front wheel on rough ground: a spin, to the left before any turn (body %.2f rad)",
          br.BodyOffset());
    Check(!lk.Spinning() && lk.BrakeLock() > 0.0f, "the same brake on the road locks the wheels instead");
    const float speedSpin = br.Speed();
    for (int i = 0; i < 20; ++i) br.Step(Keys(0, 1, 0), front, kTick);
    Check(br.Speed() > speedSpin - 4.0f, "while the body is swung round the brakes do nothing (%.1f -> %.1f m/s in 0.4 s)", speedSpin,
          br.Speed());

    // On the track: wheels over a rough band are found, the load follows the next step.
    Ring ring(150.0f, 6.0f);
    const ClassicTrackArea area = RingArea(150.0f, 6.0f, 4.0f); // the outer 4 m rough
    ClassicDrivingModel model(ring.road, GenericCar(), Geometry(), {}, &area);
    const LineFrame::Sample s = ring.road.Line()[0];
    const XMFLOAT3 on = XMFLOAT3(s.pos.x * 154.0f / 150.0f, s.pos.y, s.pos.z * 154.0f / 150.0f);
    model.Reset(on, s.fwd, 10.0f);
    model.Step(Input(0, 0, 0), kTick);
    model.Step(Input(0, 0, 0), kTick);
    Check(model.RoughWheels() != 0 && model.Core().GrassLoad() != 0.0f, "on the rough band: wheels %u on it, load %.0f",
          unsigned(model.RoughWheels()), model.Core().GrassLoad() * toSpec);
    model.Reset(s.pos, s.fwd, 10.0f);
    model.Step(Input(0, 0, 0), kTick);
    model.Step(Input(0, 0, 0), kTick);
    Check(model.RoughWheels() == 0 && model.Core().GrassLoad() == 0.0f, "on the asphalt: no rough wheel, no rough load");
}

void TestCarCircles()
{
    const ClassicCircles c = ClassicCarCircles(10.0f, 20.0f, 0.0f, 3.0f, -2.0f);
    Check(std::fabs(c.radius - 1.25f) < 1e-6f && std::fabs(c.frontZ - 21.75f) < 1e-5f && std::fabs(c.rearZ - 19.25f) < 1e-5f &&
              c.frontX == 10.0f,
          "circles a quarter in from the probes, radius half their distance (%.3f; %.3f, %.3f)", c.radius, c.frontZ, c.rearZ);
    // From the axles: probes 250 units ahead and 150 behind (front 1.6 + 0.977, rear -1.7 - 0.586).
    const ClassicCircles ax = ClassicAxleCircles(0.0f, 0.0f, 0.5f * kPi, 1.6f, -1.7f);
    const float front = 1.6f + 250.0f / 256.0f, rear = -1.7f - 150.0f / 256.0f, q = 0.25f * (front - rear);
    Check(std::fabs(ax.radius - q) < 1e-5f && std::fabs(ax.frontX - (front - q)) < 1e-4f && std::fabs(ax.frontZ) < 1e-4f,
          "circles from the axles (+250 / -150 units), turned with the heading");
    // Two cars side by side.
    const ClassicCircles a = ClassicCarCircles(0, 0, 0, 2, -2), b = ClassicCarCircles(1.5f, 0.2f, 0, 2, -2);
    float dx = 0, dz = 0, depth = 0;
    const bool touch = ClassicCirclesTouch(a, b, dx, dz, depth);
    Check(touch && std::fabs(depth - (2.0f - std::sqrt(1.5f * 1.5f + 0.2f * 0.2f))) < 1e-4f && dx < -0.9f,
          "side by side: overlap %.3f m, direction (%.2f, %.2f) from b to a", depth, dx, dz);
    const ClassicCircles c2 = ClassicCarCircles(2.1f, 0, 0, 2, -2);
    Check(!ClassicCirclesTouch(a, c2, dx, dz, depth), "2.1 m apart: no contact");
    const ClassicCircles d = ClassicCarCircles(0, 3.5f, 0, 2, -2); // nose to tail: front circle of a, rear of d
    Check(ClassicCirclesTouch(d, a, dx, dz, depth) && dz > 0.99f && std::fabs(depth - 0.5f) < 1e-4f,
          "nose to tail: overlap %.2f m along the axis", depth);

    // The player's response: knocked back 0.21 v, speed x 0.95 per step, turned to its side.
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0, 0, 0, 30.0f);
    core.CarContact(0.1f, 0.0f, true, -1.0f, 0.0f, -1, kTick);
    Check(std::fabs(core.X() - 0.1f) < 1e-6f && std::fabs(core.Speed() - 30.0f * 0.95f) < 1e-4f &&
              std::fabs(core.VelocityX() + 0.21f * 30.0f) < 1e-3f,
          "car contact: moved, speed x 0.95, knockback 0.21 v along the separation (%.2f m/s)", -core.VelocityX());
    const float yaw = core.Yaw();
    core.Step(Input(0, 0, 0), Ground(0), kTick);
    Check(core.Yaw() < yaw, "car contact on its left side turns the nose left, away from the other car");
    ClassicCore only(GenericCar(), Geometry());
    only.Reset(0, 0, 0, 30.0f);
    only.CarContact(0.0f, -0.2f, false, 0, 0, 0, kTick);
    Check(only.Speed() == 30.0f && std::fabs(only.Z() + 0.2f) < 1e-6f && only.VelocityX() == 0.0f, "separation only: no response");
}


// ---- c6: crash tumble, checkpoint clock, the race's end -----------------------------------------

void TestTumble()
{
    // The core's crash: wall impact, then takeoff, then the body's flight.
    ClassicCore core(OtherCar(), Geometry());
    core.Reset(0, 0, 0.4f, 40.0f);
    for (int i = 0; i < 10; ++i) core.Step(Input(1, 0, 0.5f), Ground(0), kTick);
    const float v = core.Speed(), x = core.X();
    core.Crash(-0.1f, 0.0f, 0.0f, 0.5f);
    const float impact = core.Speed();
    Check(std::fabs(impact - 0.55f * v) < 1e-4f && core.Yaw() == 0.0f && core.Tumbling() && core.BodyOffset() == 0.0f &&
              std::fabs(core.X() - (x - 0.1f)) < 1e-5f,
          "crash: pushed back, ordinary wall loss (%.2f -> %.2f m/s), heading snapped to the track (%.3f rad)", v, impact,
          core.Yaw());
    std::vector<int> air;
    int steps = 0, inAir = 0, landings = 0;
    float peak = 0.0f, flip = 0.0f, firstFlip = 0.0f;
    bool straight = true, noThrottle = true, frozen = true, noSlide = true, coasting = true;
    const float steer = core.SteerAngle();
    while (core.Tumbling() && steps < 500)
    {
        const float yaw = core.Yaw();
        const float previous = core.Speed();
        core.Step(Input(1, 0, -1), Ground(1), kTick); // full throttle and lock: ignored
        ++steps;
        if (steps == 1)
            Check(std::fabs(core.Speed() - 0.6f * impact) < 0.15f && core.TumbleHeight() > 0.0f,
                  "takeoff keeps 60%% of the wall speed (%.2f -> %.2f m/s)", impact, core.Speed());
        else
            coasting &= core.Speed() > 0.9f * previous;
        ++inAir;
        straight &= core.Yaw() == yaw && std::fabs(core.X() - (x - 0.1f)) < 1e-4f;
        noThrottle &= core.Throttle() == 0.0f;
        frozen &= core.SteerAngle() == steer;
        noSlide &= !core.Sliding() && core.SlideVelocity() == 0.0f;
        peak = std::max(peak, core.TumbleHeight());
        flip = std::max(flip, std::fabs(core.TumblePitch()));
        if (core.TumbleLandings() > landings || !core.Tumbling())
        {
            landings = core.TumbleLandings();
            air.push_back(inAir);
            inAir = 0;
            if (landings == 1) firstFlip = flip;
        }
    }
    const float total = float(steps) * kTick;
    // At 50 updates/s the original shows the same three rebound intervals in all three trials (#65).
    Check(air.size() == 4 && air[0] == 50 && air[1] == 22 && air[2] == 10 && air[3] == 5,
          "tumble: four landings after %d, %d, %d, %d steps (1.00, 0.44, 0.20, 0.10 s)", air.size() > 0 ? air[0] : -1,
          air.size() > 1 ? air[1] : -1, air.size() > 2 ? air[2] : -1, air.size() > 3 ? air[3] : -1);
    Check(std::fabs(total - 1.74f) < 1e-4f && !core.Tumbling(), "tumble: over after %.2f s (1.74 s)", total);
    Check(std::fabs(peak * 256.0f - 750.0f) < 4.0f, "tumble: peak height %.0f units (750)", peak * 256.0f);
    Check(std::fabs(firstFlip - 8.42f) < 0.3f, "tumble: %.2f rad turned before the first landing (8.42)", firstFlip);
    Check(coasting, "the takeoff speed loss never repeats on a rebound");
    Check(straight && noThrottle && frozen && noSlide, "tumble: the car coasts straight on, no throttle, steering frozen, no slide");
    core.Step(Input(1, 0, -1), Ground(0), kTick);
    core.Step(Input(1, 0, -1), Ground(0), kTick);
    Check(core.SteerAngle() < steer && core.Throttle() > 0.0f, "after the fourth landing the car answers the controls again");
}

void TestCrashInModel()
{
    // A straight road along +z with road-direction points along +z (yaw 0): a hard hit at a steep
    // angle at speed crashes; the same in a tunnel zone, or slower, or glancing, does not.
    Strip strip;
    std::vector<ClassicWallLine> walls(2);
    walls[0].points = {XMFLOAT2(-5, -200), XMFLOAT2(-5, 200)};
    walls[0].roadSide = {-1};
    walls[1].points = {XMFLOAT2(5, -200), XMFLOAT2(5, 200)};
    walls[1].roadSide = {1};
    auto run = [&](float angleDeg, float speed, bool tunnel, float& misalignment, bool& tumbled, float& after, float& before,
                   float roadYaw = 0.0f) {
        ClassicTrackArea area;
        area.Build({Rect(-5, -200, 5, 200)}, walls);
        std::vector<ClassicDirection> dirs;
        for (int z = -200; z <= 200; z += 5) dirs.push_back(ClassicDirection{0.0f, float(z), roadYaw});
        area.SetDirections(dirs);
        std::vector<ClassicZone> zones(1);
        zones[0].radius = 500.0f;
        zones[0].tunnel = tunnel;
        ClassicDrivingModel model(strip.road, OtherCar(), Geometry(), zones, &area);
        const float a = angleDeg * kPi / 180.0f;
        model.Reset(XMFLOAT3(1.0f, 0.0f, 0.0f), XMFLOAT3(std::sin(a), 0.0f, std::cos(a)), speed);
        model.StartRace();
        tumbled = false;
        for (int i = 0; i < 100 && !model.LastWall().hit; ++i)
            model.Step(Input(1, 0, 0), kTick);
        before = model.LastWall().speedBefore;
        misalignment = model.LastWall().misalignment;
        tumbled = model.Core().Tumbling() && model.LastWall().crash;
        after = model.Core().Speed();
        const float expected = before * (1.0f - 0.9f * std::fabs(std::sin(a)));
        Check(model.LastWall().hit && before > 0.0f && std::fabs(after - expected) < 1e-3f,
              "impact at %.0f deg to the wall: %.2f -> %.2f m/s, expected %.2f", angleDeg, before, after, expected);
        return model.Core().Yaw();
    };
    float m = 0, after = 0, before = 0;
    bool tumbled = false;
    const float yaw = run(40.0f, 60.0f, false, m, tumbled, after, before);
    Check(tumbled && std::fabs(m - 40.0f / 90.0f) < 0.01f && yaw == 0.0f,
          "crash: 40 deg off the track at %.0f m/s: tumbles on incoming speed and faces along the road", before);
    const float roadYaw = 12.0f * kPi / 180.0f;
    const float left = run(-58.0f, 60.0f, false, m, tumbled, after, before, roadYaw);
    Check(tumbled && std::fabs(m - 70.0f / 90.0f) < 0.01f && std::fabs(left - roadYaw) < 1e-5f,
          "crash: the wall angle sets the speed loss, the road angle sets the trigger and heading");
    run(90.0f, 60.0f, false, m, tumbled, after, before);
    Check(tumbled && std::fabs(after - before * 0.1f) < 1e-3f, "a square hit keeps a tenth of the incoming speed before takeoff");
    run(40.0f, 60.0f, true, m, tumbled, after, before);
    Check(!tumbled && after < before, "no crash in a tunnel: the wall response instead (%.1f -> %.1f m/s)", before, after);
    run(40.0f, 40.0f, false, m, tumbled, after, before);
    Check(!tumbled, "no crash below 0.3 vmax / misalignment (%.1f m/s x %.3f)", before, m);
    run(10.0f, 69.0f, false, m, tumbled, after, before);
    Check(!tumbled, "no crash glancing at speed (misalignment %.3f)", m);
    // While tumbling the walls only push: no response.
    ClassicCore core(OtherCar(), Geometry());
    core.Reset(0, 0, 0, 30.0f);
    core.Crash(0, 0, 0, 0.5f);
    const float v = core.Speed();
    core.Push(-0.3f, 0.0f);
    Check(core.Speed() == v && std::fabs(core.X() + 0.3f) < 1e-6f, "a tumbling car is only pushed out of a wall");
}

// S1-072 increment 3b: the difficulty file of a classic race, named by its letter (MAPnA..E.DTR; the OPTIONS' three
// values are A, B, C) and the opponents' pace per file against the default file B's, from the sidecar's opponents (an
// invented sidecar's values).
void TestDifficulty()
{
    Check(ClassicDifficultyFile("A") == 0 && ClassicDifficultyFile("b") == 1 && ClassicDifficultyFile("C") == 2 &&
              ClassicDifficultyFile("d") == 3 && ClassicDifficultyFile("E") == 4,
          "difficulty: the file letters A..E, either case");
    // Anything but one letter A..E names no file: invented words (a difficulty's word is the user's menu text, not
    // the race's), a letter beyond E, a digit, two letters, nothing.
    for (const char* s : {"gentle", "Brisk", "fierce", "F", "z", "1", "AB", "", " B"})
        Check(ClassicDifficultyFile(s) == -1, "difficulty: '%s' names no file", s);
    Check(ClassicDifficultyLetter(0) == 'A' && ClassicDifficultyLetter(1) == 'B' && ClassicDifficultyLetter(4) == 'E' &&
              ClassicDifficultyLetter(5) == '?',
          "difficulty: a file's letter for the logs");
    Check(ClassicDriveData::kDefaultFile == 1 && kClassicDifficultyFiles == 5, "difficulty: file B by default, five files");
    for (size_t f = 0; f < kClassicDifficultyFiles; ++f)
        Check(ClassicDifficultyFile(std::string(1, ClassicDifficultyLetter(f))) == int(f), "difficulty: file %zu round trip", f);
    // Invented opponents per file A..E: mean top speeds 40, 50, 60, 20, 80 m/s and accelerations 3, 4, 6, 1, 8 m/s2.
    ClassicDriveData d;
    const float speeds[5] = {40.0f, 50.0f, 60.0f, 20.0f, 80.0f}, accels[5] = {3.0f, 4.0f, 6.0f, 1.0f, 8.0f};
    for (int f = 0; f < 5; ++f) d.opponents.push_back({speeds[f], accels[f]});
    const ClassicPace fileB = ClassicDifficultyPace(d, 1), fileA = ClassicDifficultyPace(d, 0), fileC = ClassicDifficultyPace(d, 2);
    Check(fileB.speed == 1.0f && fileB.accel == 1.0f, "difficulty: file B leaves the opponents as they are");
    Check(fileA.speed == 0.8f && fileA.accel == 0.75f, "difficulty: file A over file B (%.3f, %.3f)", fileA.speed, fileA.accel);
    Check(fileC.speed == 1.2f && fileC.accel == 1.5f, "difficulty: file C over file B (%.3f, %.3f)", fileC.speed, fileC.accel);
    Check(ClassicDifficultyPace(d, 4).speed == 1.6f, "difficulty: any file with data, against file B");
    Check(ClassicDifficultyPace(d, 7).speed == 1.0f && ClassicDifficultyPace(d, 7).accel == 1.0f, "difficulty: a file beyond the data: as file B");
    ClassicDriveData none;
    Check(ClassicDifficultyPace(none, 2).speed == 1.0f && ClassicDifficultyPace(none, 0).accel == 1.0f,
          "difficulty: a sidecar without opponents (version 3): every file as file B");
    ClassicDriveData zero = d;
    zero.opponents[1].accel = 0.0f;
    Check(ClassicDifficultyPace(zero, 2).speed == 1.0f, "difficulty: implausible file B data: as file B");
    // A racing line grazes the outside of a straight wall in the middle.
    for (float sign : {-1.0f, 1.0f})
    {
        ClassicTrackArea road;
        auto surface = Rect(-10, -5, 10, 125);
        surface.heights.assign(4, 0.0f);
        ClassicWallLine side;
        side.points = {{sign * 10, -5}, {sign * 10, 125}};
        side.roadSide = {int8_t(sign)};
        road.Build({surface}, {side});
        std::vector<DirectX::XMFLOAT3> points, fixed;
        std::vector<float> dist;
        for (int i = 0; i <= 120; ++i)
        {
            points.push_back({sign * (11.0f - 0.12f * std::abs(i - 60)), 0, float(i)});
            dist.push_back(float(i));
        }
        dist.push_back(240.0f);
        const bool changed = S1KeepLineOnRoad(road, 1, points, dist, fixed);
        Check(changed && fixed.size() == points.size() && fixed.front().x == points.front().x &&
                  fixed.back().x == points.back().x && sign * fixed[60].x <= 8.5f,
              "an off-road rival eases inside the wall on either shoulder");
        bool smooth = changed;
        for (size_t j = 1; j < fixed.size(); ++j)
            smooth &= road.At(fixed[j].x, fixed[j].z) == ClassicSurface::Road &&
                      std::fabs(fixed[j].x - fixed[j-1].x) < 0.35f;
        Check(smooth, "all adjusted points lie on the road with no jump onto the neighbouring line");
        std::vector<DirectX::XMFLOAT3> other;
        Check(!S1KeepLineOnRoad(road, 1, fixed, dist, other) && other.empty(), "valid line unchanged");
        for (auto& point : points) point.y = 8.0f;
        Check(!S1KeepLineOnRoad(road, 1, points, dist, other), "a different road underneath is not a repair");
    }
    for (float sign : {-1.0f, 1.0f})
    {
        // A bend puts the parked car on the opposite side of the passing line.
        const DirectX::XMFLOAT3 parked = {sign * 4, 0, 20}, line = {sign * 6, 0, 20};
        const float side = S1ParkedSide(parked, line, {0, 0, 1}, sign, 5, sign * 3);
        Check(side == -sign * 3, "parked car: choose the side at the pass, including the rival's offset");
        const DirectX::XMFLOAT3 bend = {0.6f * sign, 0, 0.8f};
        Check(std::fabs(S1ParkedSide(parked, line, bend, 0, 5, sign * 4) + sign * 1.6f) < 1e-5f,
              "parked car: measure across an oblique line");
        Check(S1ParkedSide(parked, {sign * 6, 0, 10}, bend, 0, 5, sign * 4) == sign * 4,
              "parked car: keep the approach estimate when the bend turns away");
        Check(S1ParkedSide(parked, {sign * 6, 7, 20}, bend, 0, 5, sign * 4) == sign * 4,
              "parked car: ignore a line over a bridge");
    }
    Check(S1PreferPassingLeft(-4, 3, -5, 2, false), "parked car: the right lane closes beyond the pass");
    Check(!S1PreferPassingLeft(-3, 4, -2, 5, true), "parked car: the left lane closes beyond the pass");
    for (bool onLeft : {true, false})
    {
        Check(S1PreferPassingLeft(-4, 3, -4, 3, onLeft) == onLeft, "parked car: either side fits");
        Check(S1PreferPassingLeft(-4, 3, -2, 2, onLeft) == onLeft, "parked car: no clear exit to favour");
    }
    S1RivalPace pack;
    d.zones = {{0, 0, 3, 0, false, false, 1}, {0, 20, 3, 1, false, false, 0.75f}, {0, 40, 4, 0, false, false, 2}};
    Check(!pack.Configure(d, 1, 3, 1) && !pack.At(0), "averages alone retain legacy AI");
    d.opponents[0].drivers = {{40, 6, 8, 9}, {52, 4, 7}};
    d.opponents[1].drivers = {{44, 5, 6}};
    Check(!pack.Configure(d, 0, 1, 0) && !pack.Configure(d, 0, 4, 3) && !pack.Configure(d, 0, 2, 2),
          "no pace for solo, incomplete table or invalid player");
    Check(pack.Configure(d, 0, 3, 1) && pack.At(0)->maxSpeed == 40 && pack.At(2)->maxSpeed == 52 &&
              pack.At(2)->accel == 4 && !pack.At(3), "opponent row follows the rival around the player slot");
    size_t marker = 0;
    const auto& row = d.opponents[0].drivers[0];
    Check(pack.Target(row, marker, 0, 40) == 40 && marker == 0, "avoid skipping to a nearby section of track");
    Check(pack.Target(row, marker, 0, 17) == 30 && marker == 1, "enter marker at the edge");
    Check(pack.Target(row, marker, 0, 24, true) == 39, "pursuit raises the row cap before the marker multiplier");
    Check(pack.Target(row, marker, 0, 25) == 30 && marker == 1, "keep pace beyond the marker");
    Check(pack.Target(row, marker, 0, 40) == 80 && marker == 2, "a fast marker raises the target above ordinary pace");
    Check(pack.Target(row, marker, 0, 45, true) == 104, "pursuit and a fast marker both contribute until the next marker");
    Check(pack.Target(row, marker, 0, 1) == 40 && marker == 0, "pace wraps at the start of the next lap");
    Check(pack.Configure(d, 1, 4, 3) && pack.At(0)->maxSpeed == 44 && pack.At(2)->brake == 6,
          "one driver record is shared by the field");
    Check(pack.Configure(d, 0, 3, 1, true) && pack.At(0)->maxSpeed > 40 && pack.At(2)->maxSpeed > 52 &&
              pack.At(1)->maxSpeed == 40 && pack.At(0)->accel == 6 && pack.At(0)->brake == 8,
          "Overdrive raises only the rivals' speed targets");
    marker = 0;
    const float corner = pack.Target(*pack.At(0), marker, 0, 20);
    Check(marker == 1 && corner == pack.At(0)->maxSpeed * 0.75f && corner > 30 && corner < 40,
          "the higher target still obeys the local corner marker");
    Check(pack.Configure(d, 0, 3, 1) && pack.At(0)->maxSpeed == 40 && pack.At(2)->maxSpeed == 52,
          "a subsequent normal race recovers the original data");
    // The checkpoint clock takes the file's bonus (the sidecar's checkpoint_bonus_s; invented values A 47, B 38, C 31).
    const std::vector<float> bonus = {47.0f, 38.0f, 31.0f};
    for (size_t f = 0; f < bonus.size(); ++f)
    {
        ClassicCheckpointClock c;
        c.Start(bonus[f], {true, false});
        c.Step(kTick, 1);
        c.Step(kTick, 0);
        Check(std::fabs(c.Left() - ((15.0f - 2.0f * kTick) / 5.0f + bonus[f])) < 1e-3f, "difficulty file %c: the line refills "
              "with its file's bonus (%.3f s)", ClassicDifficultyLetter(f), c.Left());
    }
}

void TestCheckpointClock()
{
    // Invented track: markers 0 (the line), 1, 2 (a checkpoint), 3; bonus 30 s.
    ClassicCheckpointClock c;
    Check(!c.Step(kTick, 0) && !c.Started() && c.HudSeconds() == ClassicCheckpointClock::kStart && c.Refills() == 0,
          "clock: the grid shows the starting allowance without counting down or awarding time");
    c.Start(30.0f, {true, false, true, false});
    Check(c.Running() && c.Left() == 15.0f && c.HudSeconds() == c.Left(), "clock: 15 s at the green light");
    c.Step(kTick, -1);
    Check(c.HudSeconds() == c.Left() && c.HudSeconds() < ClassicCheckpointClock::kStart,
          "clock: the HUD follows the first racing step");
    for (int i = 1; i < 100; ++i) c.Step(kTick, -1); // 2 s to the line
    Check(std::fabs(c.Left() - 13.0f) < 1e-3f, "clock: counts down (%.3f s after 2 s)", c.Left());
    const bool first = c.Step(kTick, 0);
    Check(first && std::fabs(c.Left() - (12.98f / 5.0f + 30.0f)) < 1e-3f, "clock: the line the first time: left / 5 + bonus (%.3f s)",
          c.Left());
    const bool again = c.Step(kTick, 0);
    Check(!again, "clock: staying in the line's circle refills it once");
    c.Step(kTick, 1);
    const float before = c.Left();
    const bool checkpoint = c.Step(kTick, 2);
    Check(checkpoint && std::fabs(c.Left() - ((before - kTick) / 5.0f + 30.0f)) < 1e-3f, "clock: a checkpoint refills it (%.3f s)",
          c.Left());
    Check(!c.Step(kTick, 2) && !c.Step(kTick, 0), "clock: not twice in a lap; the line only after every other marker");
    c.Step(kTick, 3);
    const bool line = c.Step(kTick, 0);
    Check(line && c.Lines() == 1 && c.Refills() == 3, "clock: the line after markers 1..3 (lines %d, refills %d)", c.Lines(),
          c.Refills());
    // Running out: time up at zero, stays at zero; a stopped clock does not move.
    ClassicCheckpointClock out;
    out.Start(30.0f, {true, false});
    int lastSecond = 0;
    for (int i = 0; i < 751 && !out.TimeUp(); ++i)
    {
        out.Step(kTick, -1);
        if (out.Left() < 1.0f && !out.TimeUp()) ++lastSecond;
    }
    Check(out.TimeUp() && out.Left() == 0.0f, "clock: time up after 15 s");
    Check(std::fabs(lastSecond * kTick - 1.0f) <= kTick, "clock displays zero for %.2f s before expiry", lastSecond * kTick);
    out.Step(kTick, 0);
    Check(!out.TimeUp() && std::fabs(out.Left() - 30.0f) < 1e-4f, "clock: reaching the line still refills it (%.2f s)", out.Left());
    out.Stop();
    out.Step(kTick, -1);
    Check(!out.Running() && std::fabs(out.Left() - 30.0f) < 1e-4f && out.HudSeconds() == out.Left(),
          "clock: the HUD keeps the stopped value at the finish");
}

void TestRaceOver()
{
    // After the finish: Accelerate off, the brake a held key ramping to full, the steering kept.
    DriveInput player = Keys(1.0f, 0.0f, 1.0f);
    const DriveInput over = ClassicRaceOverInput(player, true);
    Check(over.throttle == 0.0f && over.brake == 1.0f && over.brakeKey && over.steer == 1.0f && !over.steerAxis,
          "race over: Accelerate off, the brake held as a key, the steering kept");
    DriveInput stick = Stick(1.0f, 0.0f, -0.4f);
    const DriveInput overStick = ClassicRaceOverInput(stick, true);
    Check(overStick.steerAxis && overStick.steer == -0.4f, "race over: a stick keeps steering directly");
    for (float side : {-1.0f, 1.0f})
    {
        ClassicCore straight(GenericCar(), Geometry());
        straight.Reset(0, 0, 0, 72.0f);
        // Set the last turn, then centre the stick before crossing the line.
        straight.Step(Stick(1, 0, side), Ground(0), kTick);
        straight.Step(Stick(1, 0, 0), Ground(0), kTick);
        const float heading = straight.Yaw();
        ClassicCore turning = straight, braking = straight, expired = straight;
        const DriveInput released = Keys(1, 0, 0);
        for (int tick = 0; tick < 30; ++tick)
        {
            straight.Step(ClassicRaceOverInput(released, true), Ground(0), kTick);
            turning.Step(ClassicRaceOverInput(Keys(1, 0, side), true), Ground(0), kTick);
            braking.Step(Keys(0, 1, 0), Ground(0), kTick);
            expired.Step(ClassicTimeOutInput(released, true), Ground(0), kTick);
        }
        Check(straight.BrakeLock() == 0 && std::fabs(straight.Yaw() - heading) < 1e-5f,
              "finish: released steering preserves heading after a turn (%+.0f)", side);
        Check((turning.Yaw() - heading) * side > 0.05f && turning.Speed() < 70.0f,
              "finish: a held turn still steers under braking (%+.0f)", side);
        Check(braking.BrakeLock() > 0 && expired.BrakeLock() == braking.BrakeLock(),
              "player braking and challenge expiry retain wheel lock (%+.0f)", side);
        const float lock = braking.BrakeLock();
        braking.Step(ClassicRaceOverInput(released, true), Ground(0), kTick);
        Check(braking.BrakeLock() > 0 && braking.BrakeLock() < lock,
              "finish: an existing wheel lock decays naturally (%+.0f)", side);
        for (int tick = 0; tick < 200 && straight.Speed() > 0; ++tick)
            straight.Step(ClassicRaceOverInput(released, true), Ground(0), kTick);
        Check(straight.Speed() == 0 && std::fabs(straight.Yaw() - heading) < 1e-5f,
              "finish: no new turn before coming to rest (%+.0f)", side);
    }
    const auto challenge = ClassicTimeOutInput(Keys(1.0f, 0.0f, -0.5f), true);
    const auto rolling = ClassicTimeOutInput(Keys(1.0f, 0.0f, -0.5f));
    Check(!challenge.throttle && challenge.brake == 1.0f && challenge.brakeKey && challenge.steer == -0.5f &&
              !rolling.throttle && !rolling.brake && rolling.steer == challenge.steer,
          "timed challenge expiry brakes against held throttle and preserves steering, ordinary rolling expiry coasts");
    const DriveInput timeOut = ClassicTimeOutInput(Keys(1.0f, 1.0f, -1.0f));
    Check(timeOut.throttle == 0.0f && timeOut.brake == 1.0f && timeOut.steer == -1.0f,
          "time out with the car moving: only Accelerate is taken away");
    ClassicCore core(OtherCar(), Geometry());
    core.Reset(0, 0, 0, 40.0f);
    float brake2 = 0.0f, steer = 0.0f;
    int stop = 0;
    for (int i = 1; i <= 2000 && core.Speed() > 0.0f; ++i)
    {
        core.Step(ClassicRaceOverInput(Keys(1.0f, 0.0f, 0.3f), true), Ground(0), kTick);
        if (i == 2) brake2 = core.Brake();
        steer = core.SteerAngle();
        stop = i;
    }
    Check(std::fabs(brake2 - (1.0f - 0.91f * 0.91f)) < 1e-4f, "race over: the brake ramps in like a key (%.4f after two steps, 0.1719)",
          brake2);
    Check(core.Speed() == 0.0f && steer > 0.0f, "race over: the car brakes to a stop in %.2f s, steering as the player steers",
          float(stop) * kTick);
}

// The driving model of a race (docs/INSTALLATION.md): explicit --driving wins; else the classic
// model on an original S1 track whose content has the driving data, the arcade model otherwise.
void TestDrivingChoice()
{
    auto choose = [](const char* requested, bool data, bool s1, bool network) {
        DrivingChoiceInput in;
        in.requested = requested;
        in.haveData = data;
        in.s1Track = s1;
        in.network = network;
        return ChooseDrivingModel(in);
    };
    // Product default: an S1 race with the content's data drives the classic model.
    DrivingChoice c = choose("", true, true, false);
    Check(c.model == DrivingModelKind::Classic && !c.explicitRequest && !c.dataIgnored,
          "choice: S1 track with its content's driving data -> classic (%s)", c.reason.c_str());
    // Older content without the data: arcade, with a reason that says so.
    c = choose("", false, true, false);
    Check(c.model == DrivingModelKind::Arcade && c.reason.find("no classic S1 driving data") != std::string::npos,
          "choice: S1 content without driving data -> arcade with an explicit reason (%s)", c.reason.c_str());
    // Development override: --driving arcade beats the content's data (which is reported unused).
    c = choose("arcade", true, true, false);
    Check(c.model == DrivingModelKind::Arcade && c.explicitRequest && c.dataIgnored,
          "choice: --driving arcade overrides the content's data");
    // Explicit classic: with data classic; without data an error, never a silent arcade race.
    c = choose("classic", true, false, false);
    Check(c.model == DrivingModelKind::Classic && c.explicitRequest, "choice: --driving classic with data -> classic");
    c = choose("classic", false, true, false);
    Check(c.model == DrivingModelKind::Error, "choice: --driving classic without data -> error (%s)", c.reason.c_str());
    c = choose("drift", true, true, false);
    Check(c.model == DrivingModelKind::Error, "choice: unknown model -> error (%s)", c.reason.c_str());
    // Not an S1 track, or a network race: arcade even with data (the data is reported unused).
    c = choose("", true, false, false);
    Check(c.model == DrivingModelKind::Arcade && c.dataIgnored, "choice: non-S1 track -> arcade (%s)", c.reason.c_str());
    c = choose("", true, true, true);
    Check(c.model == DrivingModelKind::Arcade && c.dataIgnored, "choice: network race -> arcade (%s)", c.reason.c_str());
    c = choose("", false, false, false);
    Check(c.model == DrivingModelKind::Arcade && !c.dataIgnored, "choice: non-S1 track without data -> arcade");
    // Track stems and original S1 track names.
    Check(DrivingChoiceTrackStem(L"C:\\x y\\content\\map1.scrm") == "MAP1" && DrivingChoiceTrackStem(L"MAP3I.scrm") == "MAP3I" &&
              DrivingChoiceTrackStem(L"a/b/MAP2") == "MAP2" && DrivingChoiceTrackStem(L"").empty(),
          "choice: track stems");
    Check(DrivingChoiceIsS1Track("MAP1") && DrivingChoiceIsS1Track("MAP6I") && !DrivingChoiceIsS1Track("MAP") &&
              !DrivingChoiceIsS1Track("S2MAP1") && !DrivingChoiceIsS1Track("MAPX") && !DrivingChoiceIsS1Track(""),
          "choice: original S1 track names");
}

// The driving data a content index lists for a track file (the installed version's index, which the
// installed tse.exe passes to a direct race), on a synthetic index in a temporary folder.
void TestIndexDrivingData()
{
    wchar_t temp[MAX_PATH];
    GetTempPathW(MAX_PATH, temp);
    const std::wstring dir = std::wstring(temp) + L"tse_choice_index_" + std::to_wstring(GetCurrentProcessId()) + L"\\";
    CreateDirectoryW(dir.c_str(), nullptr);
    for (const wchar_t* name : {L"MAP1.scrm", L"MAP2.scrm"})
        std::ofstream(dir + name) << "synthetic";
    std::ofstream(dir + L"index.json")
        << R"({"format":"openscreamer-content-index","version":1,"games":[],"cars":[],"routes":[],)"
        << R"("tracks":[{"id":"a","game":"s1","title":"A","sets":[{"file":"MAP1.scrm","cars":["c"],"driving_data":"MAP1_drive.json"}]},)"
        << R"({"id":"b","game":"s1","title":"B","sets":[{"file":"MAP2.scrm","cars":["c"]}]}]})";
    ContentIndex index;
    std::string error;
    const bool loaded = index.Load(dir + L"index.json", &error);
    Check(loaded, "index: synthetic index loads (%s)", error.c_str());
    const std::wstring data = index.DrivingDataFor(dir + L"MAP1.scrm");
    Check(_wcsicmp(data.c_str(), (dir + L"MAP1_drive.json").c_str()) == 0, "index: the track's driving data is listed");
    std::wstring other = dir + L"map1.SCRM";
    for (wchar_t& c : other)
        if (c == L'\\') c = L'/';
    Check(_wcsicmp(index.DrivingDataFor(other).c_str(), data.c_str()) == 0, "index: track paths compare case-insensitively, any separator");
    Check(index.DrivingDataFor(dir + L"MAP2.scrm").empty() && index.DrivingDataFor(dir + L"MAP3.scrm").empty() &&
              index.DrivingDataFor(L"").empty(),
          "index: no driving data for a set without it, an unlisted track or no track");
    for (const wchar_t* name : {L"MAP1.scrm", L"MAP2.scrm", L"index.json"}) DeleteFileW((dir + name).c_str());
    RemoveDirectoryW(dir.c_str());
}

// ---- c7: the car as drawn: the obstacle in the contact pass, the drawn walls, the tumble's pose --

// A collision world: a flat floor (x -20..20, z -260..260, y 0) and straight walls 1.2 m high
// along z at the given x (vertical faces in 10 m pieces); the racing line along x = 0.
struct WallWorld
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    CollisionWorld world;

    void Face(XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 c, XMFLOAT3 d)
    {
        const uint32_t first = uint32_t(vertices.size());
        for (XMFLOAT3 p : {a, b, c, d})
        {
            Vertex v = {};
            v.pos = p;
            v.normal = XMFLOAT3(0, 1, 0);
            v.color = 0xFFFFFFFFu;
            vertices.push_back(v);
        }
        for (uint32_t i : {0u, 2u, 1u, 0u, 3u, 2u}) indices.push_back(first + i);
    }

    // posts: square columns 1.2 m high (centre x, z and half size).
    explicit WallWorld(std::initializer_list<float> wallsX, std::initializer_list<XMFLOAT3> posts = {})
    {
        Face(XMFLOAT3(-20, 0, -260), XMFLOAT3(20, 0, -260), XMFLOAT3(20, 0, 260), XMFLOAT3(-20, 0, 260));
        for (float x : wallsX)
            for (int i = -26; i < 26; ++i)
                Face(XMFLOAT3(x, 0, float(10 * i)), XMFLOAT3(x, 1.2f, float(10 * i)), XMFLOAT3(x, 1.2f, float(10 * i + 10)),
                     XMFLOAT3(x, 0, float(10 * i + 10)));
        for (const XMFLOAT3& p : posts)
        {
            const float x0 = p.x - p.z, x1 = p.x + p.z, z0 = p.y - p.z, z1 = p.y + p.z;
            Face(XMFLOAT3(x0, 0, z0), XMFLOAT3(x0, 1.2f, z0), XMFLOAT3(x1, 1.2f, z0), XMFLOAT3(x1, 0, z0));
            Face(XMFLOAT3(x1, 0, z0), XMFLOAT3(x1, 1.2f, z0), XMFLOAT3(x1, 1.2f, z1), XMFLOAT3(x1, 0, z1));
            Face(XMFLOAT3(x1, 0, z1), XMFLOAT3(x1, 1.2f, z1), XMFLOAT3(x0, 1.2f, z1), XMFLOAT3(x0, 0, z1));
            Face(XMFLOAT3(x0, 0, z1), XMFLOAT3(x0, 1.2f, z1), XMFLOAT3(x0, 1.2f, z0), XMFLOAT3(x0, 0, z0));
        }
        CollisionWorld::BuildInput in;
        in.vertices = &vertices;
        in.indices = &indices;
        in.range = {0, uint32_t(indices.size())};
        for (int z = -250; z <= 250; z += 2) in.keepNear.push_back(XMFLOAT3(0.0f, 0.0f, float(z)));
        in.radius = 30.0f;
        world.Build(in);
    }

    // The classic model's drawn-walls hook: the deepest contact of its box.
    bool Hit(const ClassicWallBox& q, ClassicWallHit& hit) const
    {
        CollisionWorld::Box box;
        box.base = q.base;
        box.right = q.right;
        box.up = q.up;
        box.fwd = q.fwd;
        box.halfW = q.halfW;
        box.halfL = q.halfL;
        box.clearance = q.clearance;
        box.height = q.height;
        std::vector<uint32_t> faces;
        world.GatherWalls(box, 0.5f, faces);
        CollisionWorld::WallContact wc;
        if (!world.DeepestWallContact(box, faces, wc)) return false;
        hit.dir = wc.dir;
        hit.depth = wc.depth;
        hit.point = wc.point;
        return true;
    }

    float Depth(const CollisionWorld::Box& box) const
    {
        std::vector<uint32_t> faces;
        world.GatherWalls(box, 0.5f, faces);
        CollisionWorld::WallContact wc;
        return world.DeepestWallContact(box, faces, wc) ? wc.depth : 0.0f;
    }
};

CarBody Body(float x, float z, float halfW, float halfL, bool obstacle)
{
    CarBody b;
    b.box.base = XMFLOAT3(x, 0.0f, z);
    b.box.right = XMFLOAT3(1, 0, 0);
    b.box.up = XMFLOAT3(0, 1, 0);
    b.box.fwd = XMFLOAT3(0, 0, 1);
    b.box.halfW = halfW;
    b.box.halfL = halfL;
    b.box.height = 1.3f;
    b.obstacle = obstacle;
    return b;
}

void TestS2AutopilotClearance()
{
    // A flat bend beside a finite rail. The car fits along the line, but chasing
    // the point beyond the bend cuts into the end of the rail.
    for (float side : {-1.0f, 1.0f})
    {
        auto run = [&](float offset, float end, float height, bool divert, bool narrow = false) {
            WallWorld w({});
            w.Face({-100, 0, -100}, {100, 0, -100}, {100, 0, 100}, {-100, 0, 100});
            const float a = -18.0f * side, b = -end * side;
            w.Face({a, height, 0}, {b, height, 0}, {b, height + 1.6f, 0}, {a, height + 1.6f, 0});
            if (narrow) w.Face({-a, 0, 0}, {-b, 0, 0}, {-b, 1.6f, 0}, {-a, 1.6f, 0});
            std::vector<XMFLOAT3> path;
            for (int z = -80; z <= 80; ++z)
                path.push_back({side * (offset - 0.32f * std::abs(z)), 0, float(z)});
            path.push_back({90 * side, 0, 80});
            path.push_back({90 * side, 0, -80});
            CollisionWorld::BuildInput in;
            in.vertices = &w.vertices;
            in.indices = &w.indices;
            in.range = {0, uint32_t(w.indices.size())};
            in.keepNear = path;
            in.lines = {&path};
            w.world.Build(in);
            RoadModel road;
            const bool valid = road.Build(w.vertices, w.indices, in.range, {path}, {}) &&
                               w.world.GetStats().wallFaces == (narrow ? 4u : 2u);
            Check(valid, "S2 pursuit: finite rail and road");
            if (!valid) return;
            const auto& line = road.Line();
            const auto start = line.At(line.Project({side * offset, 0, 0}, -1).s - 34.0f);
            constexpr float wheelbase = 2.6f;
            ArcadeDrivingModel driver(road, wheelbase);
            driver.Reset(start.pos, start.fwd, 20.0f);
            Autopilot plain, guide;
            plain.SetLine(&line);
            guide.SetLine(&line);
            auto box = [](const DriveState& s) {
                const auto m = XMMatrixRotationQuaternion(XMLoadFloat4(&s.rot));
                auto q = Body(s.pos.x, s.pos.z, 1.15f, 2.45f, false).box;
                XMStoreFloat3(&q.right, m.r[0]);
                XMStoreFloat3(&q.up, m.r[1]);
                XMStoreFloat3(&q.fwd, m.r[2]);
                q.base.x += 0.18f * q.fwd.x;
                q.base.y = s.pos.y + 0.18f * q.fwd.y;
                q.base.z += 0.18f * q.fwd.z;
                return q;
            };
            bool changed = false, limits = true, heldGrade = true;
            float depth = 0;
            const auto& st = driver.State();
            for (int i = 0; i < 360 && st.pos.z < 10.0f && depth == 0; ++i)
            {
                const auto expected = plain.Drive(st, driver, wheelbase);
                const auto actual = guide.DriveS2(st, driver, wheelbase, w.world, box(st), ContactParams{}.impactSpeed);
                if (actual.steer != expected.steer)
                {
                    // Repeat the decision while arriving from a slope. A fixed-pitch
                    // projection is unreliable when the road ahead levels out.
                    DriveState slope = st;
                    const auto m = XMMatrixRotationX(0.06f * side) * XMMatrixRotationQuaternion(XMLoadFloat4(&st.rot));
                    XMStoreFloat4(&slope.rot, XMQuaternionRotationMatrix(m));
                    auto normal = plain, guarded = guide;
                    heldGrade &= guarded.DriveS2(slope, driver, wheelbase, w.world, box(slope),
                                                 ContactParams{}.impactSpeed).steer == normal.Drive(slope, driver, wheelbase).steer;
                    changed = true;
                    const float k = std::tan(actual.steer * driver.MaxSteer(st.speed)) / wheelbase;
                    limits &= std::fabs(k) * st.speed * st.speed <= guide.grip * guide.gripScale + 1e-4f;
                }
                limits &= std::fabs(actual.steer) <= 1 && actual.throttle == expected.throttle &&
                          actual.brake == expected.brake;
                driver.Step(actual, 1.0f / 120.0f);
                depth = w.Depth(box(st));
            }
            if (divert) Check(heldGrade, "S2 pursuit: leave sloped approaches unchanged");
            const bool outcome = narrow ? depth > 0 : depth == 0 && st.pos.z >= 10;
            Check(limits && !st.wallHits && !st.airborne && changed == divert && outcome,
                  "S2 pursuit: side %.0f path %.0f end %.2f height %.0f, steer %d, overlap %.3f, z %.2f",
                  side, offset, end, height, int(changed), depth, st.pos.z);
        };
        run(0, 2.25f, 0, true);
        run(2, 2.25f, 0, false); // farther line
        run(0, 3, 0, false);     // a forecast graze clears in the driven trajectory
        run(0, 5, 0, false);     // shorter rail
        run(0, 2.25f, 3, false); // overhead
        run(0, 0.8f, 0, false, true); // no passage for this body on either arc
    }
}

void TestS2SeparatedContacts()
{
    for (float side : {-1.0f, 1.0f})
    {
        std::vector<XMFLOAT3> path;
        for (int z = -80; z <= 80; ++z) path.push_back({side * 0.25f * (10 - z), 0, float(z)});
        path.push_back({side * 90, 0, 80});
        path.push_back({side * 90, 0, -80});
        LineFrame line;
        line.Build(path, {});
        RoadModel road;
        ArcadeDrivingModel driver(road, 2.6f);
        const auto box = Body(0, 0.18f, 1.15f, 2.45f, false).box;
        DriveState st;
        st.speed = st.vel.z = 20;
        Autopilot guide;
        guide.SetLine(&line);
        const float normal = guide.Drive(st, driver, 2.6f).steer;
        auto decide = [&](const WallWorld& w) {
            auto fresh = guide;
            return fresh.DriveS2(st, driver, 2.6f, w.world, box, ContactParams{}.impactSpeed).steer;
        };
        // The short arc brushes one post before the waypoint and hits another beyond it.
        // The earlier graze must not give the later impact an earlier entry distance.
        const XMFLOAT3 rail(-1.4f * side, 9.0f, 0.2f), graze(1.43f * side, 3.1f, 0.2f), late(2 * side, 14, 0.2f);
        Check(normal * side < 0 && decide(WallWorld({}, {rail, late})) == normal &&
              decide(WallWorld({}, {rail, graze, late})) == normal,
              "S2 separate graze and distant impact on side %.0f", side);
    }
}

void TestS2Continuity()
{
    // At the approach to a narrowing, both targets point into a barrier,
    // yet the current wheel already leads past the tip on the open side.
    const WallWorld unobstructed({});
    const float impactSpeed = ContactParams{}.impactSpeed;
    for (float side : {-1.0f, 1.0f})
        for (bool closed : {false, true})
        {
            WallWorld w({});
            w.Face({-130, 0, -130}, {-130, 0, 130}, {130, 0, 130}, {130, 0, -130});
            const float edge = closed ? 0.75f : 1.55f;
            auto barrier = [&](float sign) {
                const float a = -18 * sign, b = -edge * sign;
                w.Face({a, 0, 0}, {a, 1.6f, 0}, {b, 1.6f, 0}, {b, 0, 0});
            };
            barrier(side);
            if (closed) barrier(-side);
            std::vector<XMFLOAT3> path;
            for (int z = -80; z <= 80; ++z)
                path.push_back({-0.35f * side * std::abs(z), 0, float(z)});
            path.push_back({90 * side, 0, 80});
            path.push_back({90 * side, 0, -80});
            CollisionWorld::BuildInput input;
            input.vertices = &w.vertices;
            input.indices = &w.indices;
            input.range = {0, uint32_t(w.indices.size())};
            input.keepNear = path;
            input.lines = {&path};
            w.world.Build(input);
            RoadModel road;
            const bool valid = road.Build(w.vertices, w.indices, input.range, {path}, {}) &&
                               w.world.GetStats().wallFaces == (closed ? 4u : 2u);
            Check(valid, "S2 continuity builds the intended rail");
            if (!valid) continue;
            const auto& line = road.Line();
            constexpr float wheelbase = 2.6f, dt = 1.0f / 120;
            ArcadeDrivingModel driver(road, wheelbase);
            driver.Reset({0, 0, -12}, {0, 0, 1}, 20);
            DriveInput warm{};
            warm.steer = 0.025f * side;
            for (int i = 0; i < 6; ++i) driver.Step(warm, dt);
            auto box = [](const DriveState& s) {
                const auto m = XMMatrixRotationQuaternion(XMLoadFloat4(&s.rot));
                auto q = Body(s.pos.x, s.pos.z, 1.15f, 2.45f, false).box;
                XMStoreFloat3(&q.right, m.r[0]);
                XMStoreFloat3(&q.up, m.r[1]);
                XMStoreFloat3(&q.fwd, m.r[2]);
                q.base.x += 0.18f * q.fwd.x;
                q.base.y = s.pos.y + 0.18f * q.fwd.y;
                q.base.z += 0.18f * q.fwd.z;
                return q;
            };
            Autopilot guide, ordinary;
            guide.SetLine(&line);
            ordinary.SetLine(&line);
            bool limits = true, intervened = false, independent = true;
            bool distinct = false, released = true;
            int continued = 0;
            float depth = 0, separation = 1;
            const auto& st = driver.State();
            for (int i = 0; i < 180 && st.pos.z < 4 && depth == 0; ++i)
            {
                const auto expected = ordinary.Drive(st, driver, wheelbase);
                auto decide = [&](Autopilot& ap) {
                    return ap.DriveS2(st, driver, wheelbase, w.world, box(st), impactSpeed);
                };
                const auto prior = guide;
                auto repositioned = prior;
                const auto actual = decide(guide);
                repositioned.CancelHold();
                const auto fresh = decide(repositioned);
                auto duplicate = prior, normal = prior, changedLine = prior, airborne = prior;
                normal.Drive(st, driver, wheelbase);
                changedLine.SetLine(&line);
                auto lifted = st;
                lifted.airborne = true;
                airborne.DriveS2(lifted, driver, wheelbase, w.world, box(lifted), impactSpeed);
                independent &= decide(normal).steer == fresh.steer && decide(changedLine).steer == fresh.steer &&
                               decide(airborne).steer == fresh.steer && decide(duplicate).steer == actual.steer;
                if (fresh.steer != actual.steer)
                {
                    limits &= std::fabs(actual.steer * driver.MaxSteer(st.speed) - st.steer) <= 1e-6f;
                    ++continued;
                    distinct |= actual.steer != expected.steer;

                    // Remove the rail at the same pose. The copy must resume normal
                    // steering immediately and forget the hold when the rail returns.
                    auto clear = prior;
                    const auto resume = clear.DriveS2(st, driver, wheelbase, unobstructed.world, box(st), impactSpeed);
                    released &= resume.steer == expected.steer && decide(clear).steer == fresh.steer;
                }
                if (actual.steer != expected.steer)
                {
                    intervened = true;
                    const float k = std::tan(actual.steer * driver.MaxSteer(st.speed)) / wheelbase;
                    limits &= std::fabs(k) * st.speed * st.speed <= guide.grip * guide.gripScale + 1e-4f;
                }
                limits &= std::fabs(actual.steer) <= 1 && actual.throttle == expected.throttle &&
                          actual.brake == expected.brake;
                const auto p = st.pos;
                const auto a = box(st).fwd;
                driver.Step(actual, dt);
                const auto b = box(st);
                limits &= !st.airborne;
                depth = w.Depth(b);
                // Bound lateral separation from the finite tip even if yaw and
                // translation happen in a different order within this step.
                for (float x : {p.x, st.pos.x})
                    for (float z : {p.z, st.pos.z})
                        for (auto f : {a, b.fwd})
                        {
                            limits &= f.z > 0;
                            const float clearance = (side * x + edge) * f.z - side * z * f.x - b.halfW;
                            separation = std::min(separation, clearance);
                        }
            }
            Check(independent && (closed ? continued == 0 : continued > 0),
                  "S2 continuity copies, airborne, ordinary drive, line and reset %d", continued);
            if (!closed) Check(distinct && released, "S2 continuity releases steering on a clear path");
            Check(limits && !st.wallHits, "S2 continuity keeps pedals, grip and steering limits");
            const bool outcome = closed ? depth > 0 && !intervened : depth == 0 && st.pos.z >= 4 &&
                                 intervened && separation > 0;
            Check(outcome, "S2 continuity side %.0f closed %d overlap %.5f clearance %.5f",
                  side, int(closed), depth, separation);
        }
}

void TestS2GradeContinuity()
{
    // On a steady climb the ordinary target cuts the tip of a rail. A nearer target clears it.
    for (float side : {-1.0f, 1.0f})
        for (bool second : {false, true})
        {
            constexpr float grade = 0.04f, wheelbase = 2.6f;
            WallWorld w({});
            for (auto& v : w.vertices) v.pos.y = grade * v.pos.z;
            auto rail = [&](float a, float b) {
                w.Face({a, 0.36f, 9}, {a, 2.36f, 9}, {b, 2.36f, 9}, {b, 0.36f, 9});
            };
            rail(-16 * side, -0.45f * side);
            if (second) rail(16 * side, 3.2f * side);
            std::vector<XMFLOAT3> path;
            for (int z = -60; z <= 60; ++z)
            {
                const float x = z < 8 ? 0.16f * z : 1.28f - 0.1f * (z - 8);
                path.push_back({side * x, grade * z, float(z)});
            }
            CollisionWorld::BuildInput in;
            in.vertices = &w.vertices;
            in.indices = &w.indices;
            in.range = {0, uint32_t(w.indices.size())};
            in.keepNear = path;
            in.lines = {&path};
            in.openLines = true;
            w.world.Build(in);
            LineFrame line;
            line.Build(path, {}, true);
            RoadModel road;
            ArcadeDrivingModel driver(road, wheelbase);
            Autopilot guide;
            guide.SetLine(&line);
            DriveState st;
            auto box = Body(0, 0, 1.15f, 2.45f, false).box;
            auto incline = [&](float slope) {
                const auto m = XMMatrixRotationX(-std::atan(slope));
                XMStoreFloat4(&st.rot, XMQuaternionRotationMatrix(m));
                XMStoreFloat3(&box.right, m.r[0]);
                XMStoreFloat3(&box.up, m.r[1]);
                XMStoreFloat3(&box.fwd, m.r[2]);
            };
            auto steer = [&](Autopilot& ap) {
                return ap.DriveS2(st, driver, wheelbase, w.world, box, ContactParams{}.impactSpeed).steer;
            };

            // Compare decisions at the same pose. Only the guide has begun the shorter turn.
            incline(grade);
            st.speed = 20;
            st.steer = 0.005f * side;
            auto plain = guide;
            const float normal = plain.Drive(st, driver, wheelbase).steer;
            const float first = steer(guide);
            st.steer = side * (second ? 0.11f : 0.14f);
            const float continued = steer(guide), fresh = steer(plain);
            Check(w.world.GetStats().wallFaces == (second ? 4u : 2u) && side * first > side * normal &&
                      continued == first && fresh == normal,
                  "S2 uphill pursuit continues a legal turn, side %.0f, second rail %d", side, int(second));

            // The wheel clears the first rail but exceeds the grip limit as speed rises.
            // With a second rail it predicts a hit, but the pitch no longer fits the nearer target.
            st.steer = 0.14f * side;
            const float k = std::fabs(std::tan(st.steer)) / wheelbase;
            const float limit = guide.grip * guide.gripScale;
            const float before = k * st.speed * st.speed;
            st.speed = 20.25f;
            if (second) incline(0.07f);
            Check(before < limit && k * st.speed * st.speed > limit && std::fabs(st.steer) < driver.MaxSteer(st.speed),
                  "S2 uphill pursuit crosses the grip limit within the steering lock");
            const float expected = steer(plain), actual = steer(guide);
            Check(actual == expected && expected == plain.Drive(st, driver, wheelbase).steer,
                  "S2 uphill pursuit drops the turn, side %.0f, second rail %d", side, int(second));
            st.speed = 20;
            Check(steer(guide) == normal, "S2 uphill pursuit stays clear, side %.0f, second rail %d", side, int(second));

            // The grade steepens just beyond the near rail. A low lip there must
            // not borrow a tall contact farther on, where the pitch no longer fits.
            if (second) continue;
            st.steer = 0.005f * side;
            auto rise = [&](float z) { return grade * z + 0.12f * std::max(0.0f, z - 9); };
            for (auto& p : path) p.y = rise(p.z);
            line.Build(path, {}, true);
            in.keepNear = path;
            auto check = [&](float height, bool distant, bool divert) {
                w.vertices.clear();
                w.indices.clear();
                auto slope = [&](float a, float b) {
                    w.Face({-20, rise(a), a}, {20, rise(a), a}, {20, rise(b), b}, {-20, rise(b), b});
                };
                slope(-60, 9);
                slope(9, 60);
                auto barrier = [&](float z, float tip, float h) {
                    const float a = -16 * side, b = tip * side, y = rise(z);
                    w.Face({a, y, z}, {a, y + h, z}, {b, y + h, z}, {b, y, z});
                };
                if (height > 0) barrier(9, -0.45f, height);
                if (distant) barrier(14, 0, 2);
                in.range = {0, uint32_t(w.indices.size())};
                w.world.Build(in);
                plain.SetLine(&line);
                guide.SetLine(&line);
                const float ordinary = plain.Drive(st, driver, wheelbase).steer;
                const float chosen = steer(guide);
                Check(w.world.GetStats().wallFaces == 2u * ((height > 0) + distant) &&
                          (divert ? side * chosen > side * ordinary : chosen == ordinary),
                      "S2 uphill rail side %.0f height %.2f far %d", side, height, int(distant));
            };
            check(0.34f, false, false);
            check(0, true, false);
            check(0.34f, true, false);
            check(2, false, true);
        }
}

void TestS2ResetProgress()
{
    // The start is just ahead of a stationary car. Its rear overlaps a post after recentering.
    LineFrame line;
    line.Build({{0, 0, 0.03f}, {0, 0, 12}, {12, 0, 12}, {12, 0, -12}, {0, 0, -12}}, {});
    WallWorld w({}, {{-0.65f, -2.14f, 0.2f}});
    std::vector<CarBody> cars = {Body(0, 0, 1, 2, false), Body(-0.6f, 4.075f, 1, 2, false)};
    std::vector<ContactEvent> events;
    ResolveContacts(w.world, cars, {}, events);
    const CarBody car = cars.front();
    Check(car.push.y > 0.03f && car.dVel.x == 0 && car.dVel.y == 0 && car.dYawRate == 0,
          "stationary rear overlap pushes the car across the line without an impulse");
    StepContactSources step;
    step.Include(car);
    Check(step.WallOnly() && cars[1].sources == 0, "a separate car leaves the wall response isolated");
    ResolveContacts(w.world, cars, {}, events);
    step.Include(cars[0]);
    Check(cars[0].sources == 0 && step.WallOnly(), "a clear substep retains the earlier wall correction");

    DriveState st;
    st.s = line.Project(st.pos, -1).s;
    const float start = st.s;
    float previous = start;
    S2ResetProgress progress;
    progress.Place(true);
    Check(progress.Placed(), "the scene still has the old grid on the first step after reset");
    progress.BeforeStep(line, st, previous, false);
    Check(!progress.Placed(), "a second step must not replace the original gap check");
    progress.Contact(st, {car.dVel.x, 0, car.dVel.y}, car.dYawRate);
    st.pos = car.box.base;
    progress.BeforeStep(line, st, previous, step.WallOnly());
    Check(!progress.Active() && previous == line.Project(st.pos, start).s && previous < start,
          "only the settled projection becomes the new reference across the wrap");
    const float left = line.Length() - start;
    st.pos.z += 0.029f;
    Check(line.Project(st.pos, previous).s - previous < left, "driving just short of the remaining distance earns no lap");
    st.pos.z += 0.002f;
    Check(line.Project(st.pos, previous).s - previous > left, "driving the remaining distance earns the crossing");

    auto reference = [&](bool enabled, float push, float speed, float impulse, float turn, bool late, bool placement = true) {
        S2ResetProgress p;
        DriveState s;
        s.s = start;
        s.vel.z = speed;
        float ref = start;
        p.Place(enabled);
        p.BeforeStep(line, s, ref, false);
        if (late) p.BeforeStep(line, s, ref, false);
        p.Contact(s, {0, 0, impulse}, turn);
        s.pos.z = car.push.y;
        p.Contact(s, {}, 0);
        s.pos.z = push;
        p.BeforeStep(line, s, ref, placement);
        return ref;
    };
    Check(reference(true, -car.push.y, 0, 0, 0, false) == start,
          "a net retreat over several contact passes still costs distance");
    Check(reference(false, car.push.y, 0, 0, 0, false) == start && reference(true, car.push.y, 0, 0, 0, true) == start,
          "ordinary contacts and contacts after the placement step keep their progress");
    Check(reference(true, car.push.y, 1, 0, 0, false) == start && reference(true, car.push.y, 0, 1, 0, false) == start &&
              reference(true, car.push.y, 0, 0, 1, false) == start,
          "driving and contact impulses retain their progress even with a later static correction");

    // A changed suspension footprint can make the next, unreported settling pass move both cars.
    cars[1].box.halfL += 0.025f;
    std::vector<ContactEvent> ignored;
    ResolveContacts(w.world, cars, {}, ignored);
    step.Include(cars[0]);
    const bool walls = !events.empty() && std::all_of(events.begin(), events.end(), [](const ContactEvent& e) {
        return e.carB == 0xffffffffu;
    });
    Check(walls && (cars[0].sources & CarBody::CarPush) &&
              !step.WallOnly() && cars[0].box.base.z > 0.03f &&
              reference(true, cars[0].box.base.z, 0, 0, 0, false, step.WallOnly()) == start,
          "reported wall events cannot hide a vehicle correction while settling");
    step = {};
    Check(!step.WallOnly() && step.bits == 0, "the next fixed step starts with no correction sources");
}

void TestStaticResetMotion()
{
    WallWorld w({});
    std::vector<CarBody> cars = {Body(2.5f, 0, 1, 2, false), Body(0, -3.8f, 1, 2, false), Body(0, -7.85f, 1, 2, false)};
    Check(FootprintGap(cars[0].box, cars[1].box) > 0 && FootprintGap(cars[1].box, cars[2].box) > 0,
          "all three stationary cars start apart");
    cars[0].box.base.x = 0;
    std::vector<ContactEvent> events;
    ResolveContacts(w.world, cars, {}, events);
    StepContactSources step[3];
    for (size_t i = 0; i < cars.size(); ++i) step[i].Include(cars[i]);
    Check(cars[0].push.y > 0 && cars[2].push.y < 0 && step[0].Stationary(cars[0]) &&
              step[1].Stationary(cars[1]) && step[2].Stationary(cars[2]),
          "placement alone can separate a chain of three cars without driving");
    cars[1].vel.y = 1;
    cars[2].vel.y = -1;
    Check(!step[1].Stationary(cars[1]) && !step[2].Stationary(cars[2]),
          "opposing motions do not cancel the checks on individual cars");
    cars[2].vel.y = 0;
    cars[2].yawRate = 1;
    Check(!step[2].Stationary(cars[2]), "a turning car is not stationary");
    cars[2].yawRate = 0;
    cars[2].sources = CarBody::Impulse;
    step[2].Include(cars[2]);
    Check(!step[2].Stationary(cars[2]), "a zero final velocity cannot clear an earlier impulse");
}

void TestSettlingResetPair()
{
    WallWorld wall({}, {{-0.65f, -2.14f, 0.2f}, {-1.65f, -2.14f, 0.2f}});
    std::vector<CarBody> cars = {Body(1.6f, 0, 1, 2, false), Body(-1.96f, 0, 1, 2, false)};
    Check(FootprintGap(cars[0].box, cars[1].box) > 0, "cars start apart before recentering beside a wall");
    cars[0].box.base.x = 0;
    std::vector<ContactEvent> events;
    ResolveContacts(wall.world, cars, {}, events);
    for (const CarBody& car : cars)
    {
        StepContactSources sources;
        sources.Include(car);
        Check(car.push.y > 0.03f && sources.StationaryWallAndCar(car),
              "both stationary cars can cross the line together during separation at a wall");
        CarBody other = car;
        other.sources = CarBody::WallPush;
        Check(!sources.StationaryWallAndCar(other), "a separate settling pass cannot qualify a wall contact");
        other = car;
        other.vel.x = 1;
        Check(!sources.StationaryWallAndCar(other), "the same corrections on a moving car retain progress");
        other = car;
        other.obstacle = true;
        Check(!sources.StationaryWallAndCar(other), "an obstacle cannot stand in for a stationary peer");
    }

    LineFrame line;
    line.Build({{0, 0, 0.02f}, {0, 0, 12}, {12, 0, 12}, {12, 0, -12}, {0, 0, -12}}, {});
    DriveState st;
    st.s = line.Project(st.pos, -1).s;
    float previous = st.s;
    S2ResetProgress progress;
    progress.Place(true);
    progress.BeforeStep(line, st, previous, false);
    progress.Contact(st, {}, 0);
    st.pos.z = 0.05f;
    progress.BeforeStep(line, st, previous, true, true);
    st.s = line.Project(st.pos, st.s).s;
    Check(progress.FollowingPair() && previous == st.s, "a stationary pair separates across the line after placement");

    for (int pass = 0; pass < 2; ++pass)
    {
        for (int quiet = 0; quiet < 12; ++quiet) progress.BeforeStep(line, st, previous, false, true);
        progress.Contact(st, {}, 0);
        st.pos.z += 0.012f;
        progress.BeforeStep(line, st, previous, true, true);
        st.s = line.Project(st.pos, st.s).s;
        Check(previous == st.s, "a delayed spring correction adds no distance even after quiet steps");
    }

    auto interrupted = [&](S2ResetProgress p, bool samePair, float speed, float impulse, float push) {
        DriveState s = st;
        float ref = previous;
        s.vel.z = speed;
        p.Contact(s, {0, 0, impulse}, 0);
        s.pos.z += push;
        p.BeforeStep(line, s, ref, true, samePair);
        return !p.Active() && ref == previous;
    };
    Check(interrupted(progress, false, 0, 0, 0.03f) && interrupted(progress, true, 0, 0, -0.03f),
          "a different contact or a retreat ends the pair check without rebasing");
    Check(interrupted(progress, true, 1, 0, 0.03f) && interrupted(progress, true, 0, 1, 0.03f),
          "actual motion and impulses retain their distance");
    S2ResetProgress broken = progress;
    broken.BeforeStep(line, st, previous, false, false);
    Check(interrupted(broken, true, 0, 0, 0.03f) && interrupted({}, true, 0, 0, 0.03f),
          "a broken stationary interval and a drive without a reset cannot start a pair check");

    // A final spring correction and the first throttle input can share one step.
    progress.Contact(st, {}, 0);
    st.pos.z += 0.012f;
    const float settled = line.Project(st.pos, st.s).s;
    progress.BeforeStep(line, st, previous, true, true);
    Check(progress.FollowingPair() && previous == settled, "only the displacement before input is removed");
    st.vel.z = 1;
    st.pos.z += 0.021f;
    st.s = line.Project(st.pos, st.s).s;
    progress.BeforeStep(line, st, previous, false, false);
    Check(!progress.Active() && previous == settled && std::abs(st.s - previous - 0.021f) < 0.00001f,
          "the first driven step retains its full distance after settling");
}

void TestShallowBarrier()
{
    // The line filter compares world heights. The contact pass measures clearance in the car's frame.
    WallWorld w({});
    w.Face({-3, 0, 1.5f}, {-3, 0.36f, 1.5f}, {3, 0.36f, 1.5f}, {3, 0, 1.5f});
    auto build = [&](float lineHeight) {
        CollisionWorld::BuildInput in;
        in.vertices = &w.vertices;
        in.indices = &w.indices;
        in.range = {0, uint32_t(w.indices.size())};
        in.keepNear = {{0, lineHeight, -4}, {0, lineHeight, 4}};
        in.lines.push_back(&in.keepNear);
        in.openLines = true;
        w.world.Build(in);
    };

    constexpr float approach = 0.18f;
    build(approach);
    Check(w.world.GetStats().wallFaces == 2 && w.world.GetStats().crossedFaces == 0,
          "shallow barrier: the top lies below the line's crossing band");
    std::vector<CarBody> cars = {Body(0, 0, 1, 2, false)};
    CarBody& car = cars.front();
    car.box.base.y = approach;
    car.vel = {0, 6};
    std::vector<ContactEvent> events;
    auto noResponse = [&] {
        return events.empty() && car.push.x == 0 && car.push.y == 0 && car.dVel.x == 0 && car.dVel.y == 0 &&
               car.dYawRate == 0;
    };
    ResolveContacts(w.world, cars, {}, events);
    Check(noResponse(), "shallow barrier: the level car clears the step without a push or impulse");

    const float s = std::sin(0.05f), c = std::cos(0.05f);
    car.box.up = {0, c, s};
    car.box.fwd = {0, -s, c};
    const CarBody pitched = car;
    events.clear();
    ResolveContacts(w.world, cars, {}, events);
    Check(events.size() == 1 && events[0].type == 1 && events[0].normal.z < -0.99f && events[0].impulse > 0 &&
              car.push.y < 0 && car.dVel.y < 0 && w.Depth(car.box) == 0,
          "shallow barrier: pitching the nose down gives one opposing impact and clears the overlap");
    StepContactSources step;
    step.Include(car);
    Check(car.sources == (CarBody::WallPush | CarBody::Impulse) && !step.WallOnly(),
          "a real barrier impulse rules out a purely positional correction");
    events.clear();
    ResolveContacts(w.world, cars, {}, events);
    Check(noResponse(), "shallow barrier: the separated car receives no second impact");

    // Lower only the line. The same step now crosses its band and is excluded before contact testing.
    build(0);
    car = pitched;
    events.clear();
    ResolveContacts(w.world, cars, {}, events);
    Check(w.world.GetStats().crossedFaces == 2 && w.world.GetStats().wallFaces == 0 && noResponse(),
          "shallow barrier: the filtered face cannot stop the same pitched car");
}

void TestS2SupportedClearance()
{
    // At the end of a descent the box is still pitched down. The lip is below body
    // clearance on the level road ahead, but its top enters the tilted box.
    enum class Road { Level, Stacked, Gap, Missing, Upper, Landing, Descent, Overlap, Drop, Slab };
    enum class Scene { Tagged, Untagged, Classic, EmptyTable, NoLine, Miss, End, Graze };
    for (float x : {-4.0f, 4.0f}) // both diagonals
    {
        auto test = [&](const char* name, bool blocks, Road road, Scene scene = Scene::Tagged,
                        float top = 0.17f, float foot = -0.45f) {
            WallWorld w({});
            const auto start = uint32_t(w.indices.size()); // exclude the fixture's flat floor
            auto strip = [&](float z0, float y0, float z1, float y1) {
                w.Face({-x, y0, z0}, {x, y0, z0}, {x, y1, z1}, {-x, y1, z1});
            };
            const float grade = road == Road::Drop ? 0.10f : 0.07f, end = 0.4f, shelf = -end * grade;
            if (road == Road::Descent || road == Road::Overlap)
                strip(-8, 8 * grade, 4, -4 * grade);
            else
            {
                strip(-6, 6 * grade, end, shelf);
                if (road == Road::Level || road == Road::Stacked) strip(end, shelf, 6, shelf);
                if (road == Road::Landing) strip(1.8f, top, 6, top);
                if (road == Road::Gap)
                {
                    strip(end, shelf, 1, shelf);
                    strip(1.002f, shelf, 6, shelf);
                }
            }
            if (road == Road::Stacked) strip(-6, -1.5f, 6, -1.5f);
            if (road == Road::Stacked || road == Road::Upper) strip(-6, 1.5f, 6, 1.5f);
            if (road == Road::Drop) strip(end, -0.45f, 6, -0.45f);
            if (road == Road::Overlap || road == Road::Drop || road == Road::Slab) strip(-12, 0.15f, 12, 0.15f);
            strip(1.8f, foot, 1.8f, top);

            CollisionWorld::BuildInput in;
            in.vertices = &w.vertices;
            in.indices = &w.indices;
            in.range = {start, uint32_t(w.indices.size()) - start};
            const float line = scene == Scene::Miss ? 6.0f : scene == Scene::Graze ? 4.0f : 0.0f;
            const float last = scene == Scene::End ? 1.8f : 4.0f;
            in.keepNear = {{line, 0, -4}, {line, 0, last}};
            if (scene != Scene::NoLine) in.lines.push_back(&in.keepNear);
            in.openLines = true;
            SurfaceData tags;
            tags.game = scene == Scene::Classic ? 1 : 2;
            tags.perFace = true;
            tags.trackStart = start;
            tags.trackTriangles = in.range.indexCount / 3;
            tags.entries.resize(1);
            tags.entries[0].cls = SurfaceClass::Asphalt;
            tags.entries[0].flags = kSurfaceRoad;
            tags.faceIds.resize(tags.trackTriangles, 0);
            if (scene == Scene::EmptyTable) tags.entries.clear();
            if (scene != Scene::Untagged) in.surfaceData = &tags;
            w.world.Build(in);

            const float c = 1 / std::sqrt(1 + grade * grade);
            const CollisionWorld::Box box{{0, 0, 0}, {1, 0, 0}, {0, c, grade * c}, {0, -grade * c, c}};
            const float depth = w.Depth(box);
            const auto& stats = w.world.GetStats();
            Check(stats.wallFaces == 2 && stats.crossedFaces == 0 && (blocks ? depth > 0.3f : depth == 0),
                  "supported clearance: %s (diagonal %.0f, depth %.4f)", name, x, depth);
        };
        test("clear the supported lip", false, Road::Level);
        test("ignore remote decks", false, Road::Stacked);
        test("untagged world", true, Road::Level, Scene::Untagged);
        test("S1 world", true, Road::Level, Scene::Classic);
        test("face ids without entries", true, Road::Level, Scene::EmptyTable);
        test("no racing line", true, Road::Level, Scene::NoLine);
        test("line misses the lip", true, Road::Level, Scene::Miss);
        test("line ends on the lip", true, Road::Level, Scene::End);
        test("line grazes the lateral endpoint", true, Road::Level, Scene::Graze);
        test("top exceeds clearance above the shelf", true, Road::Level, Scene::Tagged, 0.20f);
        test("foot at the base", true, Road::Level, Scene::Tagged, 0.17f, 0);
        test("interrupted support", true, Road::Gap);
        test("missing support", true, Road::Missing);
        test("only an overhead deck", true, Road::Upper);
        test("landing beyond the barrier", true, Road::Landing);
        test("real barrier on continuing descent", true, Road::Descent);
        test("second floor above descent", true, Road::Overlap);
        test("tilted plane selects lower road", true, Road::Drop);
        test("upper sheet cannot bridge missing support", true, Road::Slab);
    }
}

void TestObstaclePass()
{
    WallWorld w({3.75f});
    Check(w.world.GetStats().wallFaces > 0 && w.world.GetStats().surfaceFaces > 0, "wall world: %zu wall and %zu surface faces",
          w.world.GetStats().wallFaces, w.world.GetStats().surfaceFaces);
    const ContactParams params;
    std::vector<ContactEvent> events;
    // Footprint gap with its axis: b 0.2 m into a from a's right.
    XMFLOAT2 axis;
    const float gap = FootprintGap(Body(0, 0, 1.4f, 2.8f, false).box, Body(2.2f, 0.5f, 1.0f, 2.2f, false).box, axis);
    Check(std::fabs(gap + 0.2f) < 1e-5f && axis.x < -0.999f, "footprint gap with its axis: %.4f m, from b to a (%.2f, %.2f)", gap,
          axis.x, axis.y);
    // The other car gives way entirely, position only; the obstacle stays; no events.
    std::vector<CarBody> cars = {Body(0, 0, 1.4f, 2.8f, true), Body(2.2f, 0.5f, 1.0f, 2.2f, false)};
    cars[1].vel = XMFLOAT2(-5.0f, 0.0f);
    ResolveContacts(w.world, cars, params, events);
    Check(cars[0].sources == 0 && cars[1].sources == CarBody::CarPush,
          "an eventless vehicle separation is attributed to the car that moved");
    Check(cars[0].push.x == 0.0f && cars[0].push.y == 0.0f && std::fabs(cars[1].push.x - 0.202f) < 1e-4f &&
              cars[1].dVel.x == 0.0f && cars[1].dVel.y == 0.0f && cars[1].dYawRate == 0.0f && events.empty() &&
              FootprintGap(cars[0].box, cars[1].box) > 0.0015f,
          "obstacle: the other car moved off it by the overlap and 2 mm (%.4f m), no impulse, no events, the obstacle stays",
          cars[1].push.x);
    // Pinned against the wall (0.05 m of room): the obstacle yields the rest.
    cars = {Body(0.5f, 0, 1.4f, 2.8f, true), Body(2.7f, 0, 1.0f, 2.2f, false)};
    events.clear();
    ResolveContacts(w.world, cars, params, events);
    bool obstacleEvents = false;
    Check(cars[0].sources == CarBody::CarPush && cars[1].sources == (CarBody::WallPush | CarBody::CarPush),
          "a pinned pair retains both wall and car corrections, including the obstacle that yields");
    for (const ContactEvent& e : events) obstacleEvents = obstacleEvents || e.carA == 0 || e.carB == 0;
    Check(FootprintGap(cars[0].box, cars[1].box) > 0.0f && w.Depth(cars[1].box) < 0.003f && std::fabs(cars[0].push.x + 0.154f) < 2e-3f &&
              cars[0].dVel.x == 0.0f && !obstacleEvents,
          "obstacle: a car held by a wall gives what it can, the obstacle yields the rest (%.4f m); apart (%.4f m), out of the "
          "wall (%.4f m)",
          cars[0].push.x, FootprintGap(cars[0].box, cars[1].box), w.Depth(cars[1].box));
    // An obstacle in a wall: pushed back, position only.
    cars = {Body(2.8f, 0, 1.4f, 2.8f, true)};
    cars[0].vel = XMFLOAT2(10.0f, 0.0f);
    events.clear();
    ResolveContacts(w.world, cars, params, events);
    Check(std::fabs(cars[0].push.x + 0.452f) < 1e-3f && cars[0].dVel.x == 0.0f && cars[0].dYawRate == 0.0f && events.empty(),
          "obstacle in a wall: pushed back %.4f m, no impulse, no events", cars[0].push.x);
    // Two ordinary cars: impulses and events as before.
    cars = {Body(0, 0, 1.4f, 2.8f, false), Body(2.2f, 0.5f, 1.0f, 2.2f, false)};
    cars[1].vel = XMFLOAT2(-5.0f, 0.0f);
    events.clear();
    ResolveContacts(w.world, cars, params, events);
    Check(events.size() == 2 && cars[0].dVel.x < 0.0f && cars[1].dVel.x > 0.0f && cars[0].push.x < 0.0f,
          "two ordinary cars: separated by mass, impulses, two events (unchanged)");
}

// The drawn box's corners in plan at the model's core pose (heading with the body offset) and as
// published (the interpolated pose): the extreme x towards side (+1 right, -1 left).
float CoreReach(const ClassicDrivingModel& m, float side)
{
    const ClassicDrawnBox& b = m.DrawnBox();
    const float yaw = m.Core().BodyYaw(), fx = std::sin(yaw), fz = std::cos(yaw), rx = fz, rz = -fx;
    float reach = -1e9f;
    for (float sx : {-1.0f, 1.0f})
        for (float sz : {-1.0f, 1.0f})
        {
            const float x = m.Core().X() + rx * (b.x + sx * b.halfW) + fx * (b.z + sz * b.halfL);
            (void)rz;
            reach = std::max(reach, side * x);
        }
    return reach;
}

float PublishedReach(const ClassicDrivingModel& m, float side)
{
    const ClassicDrawnBox& b = m.DrawnBox();
    const DriveState& st = m.State();
    const XMVECTOR q = XMLoadFloat4(&st.rot);
    float reach = -1e9f;
    for (int i = 0; i < 8; ++i)
    {
        const XMVECTOR c = XMVectorSet(b.x + ((i & 1) ? b.halfW : -b.halfW), (i & 2) ? b.height : 0.0f,
                                       b.z + ((i & 4) ? b.halfL : -b.halfL), 0.0f);
        XMFLOAT3 w;
        XMStoreFloat3(&w, XMLoadFloat3(&st.pos) + XMVector3Rotate(c, q));
        reach = std::max(reach, side * w.x);
    }
    return reach;
}

ClassicDrawnBox DrawnShadowLike()
{
    ClassicDrawnBox b; // invented: wider and longer than the anchors' probes
    b.x = 0.0f;
    b.z = 0.1f;
    b.halfW = 1.4f;
    b.halfL = 2.8f;
    b.height = 1.3f;
    return b;
}

void TestDrawnWalls()
{
    // The straight road of TestWallsInModel (wall lines at x = +-5) with drawn walls 0.7 m inside
    // them (x = +-4.3); the car heads 30 degrees toward one side at 30 m/s.
    Strip strip;
    std::vector<ClassicWallLine> lines(2);
    lines[0].points = {XMFLOAT2(-5, -200), XMFLOAT2(-5, 200)};
    lines[0].roadSide = {-1};
    lines[1].points = {XMFLOAT2(5, -200), XMFLOAT2(5, 200)};
    lines[1].roadSide = {1};
    ClassicTrackArea area;
    area.Build({Rect(-5, -200, 5, 200)}, lines);
    const WallWorld drawn({-4.3f, 4.3f});
    struct Run
    {
        float before = 0, after = 0, s = 0, worstCore = -1e9f, worstShown = -1e9f;
        ClassicDrivingModel::WallContact first;
        uint8_t corners = 0;
        std::vector<float> xs;
        int hitFrame = -1;
        float xHit = 0, yawHit = 0, xLater = 0, yawLater = 0; // the core at the hit and 0.25 s later
    };
    auto run = [&](float side, bool hook, bool box) {
        Run r;
        ClassicDrivingModel model(strip.road, OtherCar(), Geometry(), {}, &area);
        if (box) model.SetDrawnBox(DrawnShadowLike());
        if (hook) model.drawnWalls = [&](const ClassicWallBox& q, ClassicWallHit& h) { return drawn.Hit(q, h); };
        const float a = side * 30.0f * kPi / 180.0f;
        model.Reset(XMFLOAT3(side * 1.0f, 0.0f, 0.0f), XMFLOAT3(std::sin(a), 0.0f, std::cos(a)), 30.0f);
        for (int i = 0; i < 90; ++i)
        {
            const float v = model.Core().Speed();
            const uint64_t steps = model.Steps();
            model.Step(Input(0, 0, 0), 1.0f / 60.0f);
            if (model.Steps() != steps && model.LastWall().hit && r.before == 0.0f)
            {
                r.before = v;
                r.after = model.Core().Speed();
                r.s = model.LastWall().obliqueness;
                r.corners = model.LastWall().corners;
                r.first = model.LastWall();
                r.hitFrame = i;
                r.xHit = model.Core().X();
                r.yawHit = model.Core().Yaw();
            }
            if (r.hitFrame >= 0 && i == r.hitFrame + 15)
            {
                r.xLater = model.Core().X();
                r.yawLater = model.Core().Yaw();
            }
            r.worstCore = std::max(r.worstCore, CoreReach(model, side));
            r.worstShown = std::max(r.worstShown, PublishedReach(model, side));
            r.xs.push_back(model.Core().X());
        }
        return r;
    };
    const Run right = run(1.0f, true, true), left = run(-1.0f, true, true);
    for (const Run* result : {&left, &right})
    {
        const auto& hit = result->first;
        const float side = result == &right ? 1.0f : -1.0f;
        Check(std::fabs(hit.point.x - side * 4.3f) < 1e-3f && hit.point.y > 0.0f && hit.point.y <= 1.2f &&
                  hit.normal.x * side < -0.99f && hit.impulse > 0.0f &&
                  std::fabs(hit.closing - hit.speedBefore * 0.5f) < 0.1f &&
                  std::fabs(hit.slideSpeed - hit.speedBefore * std::cos(kPi / 6.0f)) < 0.1f,
              "drawn wall reports the face and pre-impact speeds (x %.3f, closing %.2f, sliding %.2f)",
              hit.point.x, hit.closing, hit.slideSpeed);
    }
    Check(right.before > 0.0f && std::fabs(right.s - 0.5f) < 0.02f && std::fabs(right.after - right.before * (1.0f - 0.9f * right.s)) < 0.03f * right.before &&
              (right.corners & 2),
          "drawn wall at 30 deg: obliqueness %.3f, %.2f -> %.2f m/s (x (1 - 0.9 s)), the front-right corner (%u)", right.s,
          right.before, right.after, unsigned(right.corners));
    Check(right.hitFrame >= 0 && right.xLater < right.xHit - 0.5f && right.yawLater < right.yawHit - 0.1f,
          "drawn wall: knocked back off it (x %.2f -> %.2f m in 0.25 s) and the nose turned away (%.3f -> %.3f rad)", right.xHit,
          right.xLater, right.yawHit, right.yawLater);
    Check(right.worstCore <= 4.3f + 1e-4f && right.worstShown <= 4.3f + 1e-3f,
          "the drawn box never enters the drawn wall: corners at most %.4f m (steps) / %.4f m (shown) for the wall at 4.3 m",
          right.worstCore, right.worstShown);
    float mirror = 0.0f;
    for (size_t i = 0; i < right.xs.size() && i < left.xs.size(); ++i) mirror = std::max(mirror, std::fabs(right.xs[i] + left.xs[i]));
    Check(mirror < 1e-4f && (left.corners & 1) && left.worstCore <= 4.3f + 1e-4f,
          "left and right alike: mirrored paths (%.2e m), the front-left corner on the left", mirror);
    // The wall lines alone with the drawn box: its corner is pushed to 30 units inside the line.
    const Run lines1 = run(1.0f, false, true);
    Check(lines1.before > 0.0f && (lines1.corners & 2) && lines1.worstCore <= 5.0f + 1e-4f,
          "wall lines on the drawn box's corners: the corner kept inside the line (%.3f m)", lines1.worstCore);
    // A front corner in a drawn wall stops the steering toward it.
    ClassicDrivingModel hold(strip.road, OtherCar(), Geometry(), {}, &area);
    hold.SetDrawnBox(DrawnShadowLike());
    hold.drawnWalls = [&](const ClassicWallBox& q, ClassicWallHit& h) { return drawn.Hit(q, h); };
    hold.Reset(XMFLOAT3(2.895f, 0.0f, 0.0f), XMFLOAT3(0, 0, 1), 5.0f); // the right side 5 mm into the wall's skin
    hold.Step(Input(0, 0, 1), kTick);
    const bool blocked = (hold.LastWall().corners & 2) != 0;
    hold.Step(Input(0, 0, 1), kTick);
    Check(blocked && hold.Core().SteerAngle() <= 0.0f, "with the drawn box's front-right corner at the drawn wall the car does not "
                                                       "steer right (%.4f)", hold.Core().SteerAngle());
}

void TestDrawnPosts()
{
    // A post (0.4 m square, x = centre, the line along +z) on a straight road: clipped by the box's
    // front-right corner the car is deflected left past it, keeps its speed and never enters it; met
    // in the middle of the front it is a head-on wall hit (x (1 - 0.9 s), s = 1). Left and right alike.
    Strip strip;
    std::vector<ClassicWallLine> lines(2);
    lines[0].points = {XMFLOAT2(-8, -200), XMFLOAT2(-8, 200)};
    lines[0].roadSide = {-1};
    lines[1].points = {XMFLOAT2(8, -200), XMFLOAT2(8, 200)};
    lines[1].roadSide = {1};
    ClassicTrackArea area;
    area.Build({Rect(-8, -200, 8, 200)}, lines);
    auto run = [&](float postX, float& kept, float& deepest, float& lateral, uint8_t& corners, float speed = 20.0f) {
        const WallWorld w({}, {XMFLOAT3(postX, 30.0f, 0.2f)});
        ClassicDrivingModel model(strip.road, OtherCar(), Geometry(), {}, &area);
        model.SetDrawnBox(DrawnShadowLike());
        model.drawnWalls = [&](const ClassicWallBox& q, ClassicWallHit& h) { return w.Hit(q, h); };
        model.Reset(XMFLOAT3(0.0f, 0.0f, 20.0f - (speed - 20.0f) * 0.3f), XMFLOAT3(0, 0, 1), speed);
        kept = 1.0f;
        deepest = 0.0f;
        corners = 0;
        for (int i = 0; i < 60; ++i)
        {
            const float v = model.Core().Speed();
            model.Step(Input(0, 0, 0), kTick);
            if (model.LastWall().hit && corners == 0)
            {
                kept = model.Core().Speed() / v;
                corners = model.LastWall().corners;
            }
            const ClassicWallBox q = model.DrawnBoxAt(model.Core().X(), model.Core().Z());
            CollisionWorld::Box box;
            box.base = q.base;
            box.right = q.right;
            box.up = q.up;
            box.fwd = q.fwd;
            box.halfW = q.halfW - ClassicDrivingModel::kDrawnSkin;
            box.halfL = q.halfL - ClassicDrivingModel::kDrawnSkin;
            box.height = q.height;
            deepest = std::max(deepest, w.Depth(box));
        }
        lateral = model.Core().X();
    };
    float kept = 0, deepest = 0, lateral = 0, keptL = 0, deepestL = 0, lateralL = 0, keptHead = 0, deepestHead = 0, latHead = 0;
    uint8_t corners = 0, cornersL = 0, cornersHead = 0;
    run(1.45f, kept, deepest, lateral, corners);   // overlaps the right side by 0.16 m
    run(-1.45f, keptL, deepestL, lateralL, cornersL);
    run(0.0f, keptHead, deepestHead, latHead, cornersHead);
    Check(kept > 0.99f && (corners & 2) && lateral < -0.15f && deepest < 1e-3f,
          "a post clipped by the front-right corner deflects the car left past it (%.3f m), speed kept (x %.3f), never "
          "entered (%.4f m)", lateral, kept, deepest);
    Check(std::fabs(lateral + lateralL) < 1e-4f && std::fabs(kept - keptL) < 1e-5f && (cornersL & 1),
          "left and right alike: the mirrored post deflects the car right (%.3f m)", lateralL);
    Check(keptHead < 0.15f && (cornersHead & 3) == 3 && deepestHead < 1e-3f,
          "a post met in the middle of the front is a head-on wall hit (speed x %.3f, corners %u), never entered (%.4f m)",
          keptHead, unsigned(cornersHead), deepestHead);
    // At 75 m/s a step carries the car 1.5 m, more than the post is thick: met at its edge all the same.
    float keptFast = 0, deepestFast = 0, latFast = 0, keptFastHead = 0, deepestFastHead = 0, latFastHead = 0;
    uint8_t cornersFast = 0, cornersFastHead = 0;
    run(1.45f, keptFast, deepestFast, latFast, cornersFast, 75.0f);
    run(0.3f, keptFastHead, deepestFastHead, latFastHead, cornersFastHead, 75.0f);
    Check(deepestFast < 1e-3f && deepestFastHead < 1e-3f && cornersFast != 0 && cornersFastHead != 0 && keptFastHead < 0.2f,
          "posts at 75 m/s (1.5 m a step): met at their edge, never inside the box (%.4f / %.4f m; deflected %.2f m, head-on x %.3f)",
          deepestFast, deepestFastHead, latFast, keptFastHead);
    // Two posts 2.8 m apart (the box is 2.82 m wide with its skin): the gap is too narrow; the car
    // stops in front of it (a head-on contact), never wedged into it.
    {
        const WallWorld w({}, {XMFLOAT3(-1.6f, 30.0f, 0.2f), XMFLOAT3(1.6f, 30.0f, 0.2f)});
        ClassicDrivingModel model(strip.road, OtherCar(), Geometry(), {}, &area);
        model.SetDrawnBox(DrawnShadowLike());
        model.drawnWalls = [&](const ClassicWallBox& q, ClassicWallHit& h) { return w.Hit(q, h); };
        model.Reset(XMFLOAT3(0.0f, 0.0f, 10.0f), XMFLOAT3(0, 0, 1), 30.0f);
        float deepest = 0.0f, front = -1e9f, kept = 1.0f;
        bool hit = false;
        for (int i = 0; i < 60; ++i)
        {
            const float v = model.Core().Speed();
            model.Step(Input(0, 0, 0), kTick);
            if (model.LastWall().hit && !hit)
            {
                hit = true;
                kept = model.Core().Speed() / v;
            }
            const ClassicWallBox q = model.DrawnBoxAt(model.Core().X(), model.Core().Z());
            CollisionWorld::Box box;
            box.base = q.base;
            box.right = q.right;
            box.up = q.up;
            box.fwd = q.fwd;
            box.halfW = q.halfW - ClassicDrivingModel::kDrawnSkin;
            box.halfL = q.halfL - ClassicDrivingModel::kDrawnSkin;
            box.height = q.height;
            deepest = std::max(deepest, w.Depth(box));
            front = std::max(front, model.Core().Z() + 0.1f + 2.8f);
        }
        Check(hit && kept < 0.2f && deepest < 1e-3f && front < 29.8f + 1e-3f,
              "a gap narrower than the box: the car stops in front of it (speed x %.3f, front at most %.2f m, posts from "
              "29.8 m), never wedged in (%.4f m)", kept, front, deepest);
    }
    // A corridor 13 mm wider than the box with its skin, the steering held right: the walls stop the
    // turn, the car goes on along the corridor and never reaches into a wall.
    {
        const WallWorld w({-1.4935f - 0.0065f, 1.4935f + 0.0065f});
        ClassicDrivingModel model(strip.road, OtherCar(), Geometry(), {}, &area);
        ClassicDrawnBox box = DrawnShadowLike();
        box.halfW = 1.4835f;
        model.SetDrawnBox(box);
        model.drawnWalls = [&](const ClassicWallBox& q, ClassicWallHit& h) { return w.Hit(q, h); };
        model.Reset(XMFLOAT3(0.0f, 0.0f, -100.0f), XMFLOAT3(0, 0, 1), 20.0f);
        float deepest = 0.0f, maxYaw = 0.0f;
        for (int i = 0; i < 100; ++i)
        {
            model.Step(Input(1, 0, 1), kTick);
            const ClassicWallBox q = model.DrawnBoxAt(model.Core().X(), model.Core().Z());
            CollisionWorld::Box b;
            b.base = q.base;
            b.right = q.right;
            b.up = q.up;
            b.fwd = q.fwd;
            b.halfW = q.halfW - ClassicDrivingModel::kDrawnSkin;
            b.halfL = q.halfL - ClassicDrivingModel::kDrawnSkin;
            b.height = q.height;
            deepest = std::max(deepest, w.Depth(b));
            maxYaw = std::max(maxYaw, std::fabs(model.Core().BodyYaw()));
        }
        Check(deepest < 1e-3f && model.Core().Z() > -80.0f && maxYaw < 0.02f,
              "a corridor just wider than the box, steering held right: on along it (z %.1f m), turned at most %.4f rad, "
              "never into a wall (%.4f m)", model.Core().Z(), maxYaw, deepest);
    }
}

void TestTumblePose()
{
    // The crash of TestCrashInModel with the drawn box: the drawn body turns about the box's
    // centre, never below the road (flat, y = 0), lands level; the core's timing is unchanged.
    Strip strip;
    std::vector<ClassicWallLine> lines(2);
    lines[0].points = {XMFLOAT2(-5, -200), XMFLOAT2(-5, 200)};
    lines[0].roadSide = {-1};
    lines[1].points = {XMFLOAT2(5, -200), XMFLOAT2(5, 200)};
    lines[1].roadSide = {1};
    ClassicTrackArea area;
    area.Build({Rect(-5, -200, 5, 200)}, lines);
    std::vector<ClassicDirection> dirs;
    for (int z = -200; z <= 200; z += 5) dirs.push_back(ClassicDirection{0.0f, float(z), 0.0f});
    area.SetDirections(dirs);
    std::vector<ClassicZone> zones(1);
    zones[0].radius = 500.0f;
    const WallWorld drawn({-4.3f, 4.3f});
    ClassicDrivingModel model(strip.road, OtherCar(), Geometry(), zones, &area);
    const ClassicDrawnBox box = DrawnShadowLike();
    model.SetDrawnBox(box);
    model.drawnWalls = [&](const ClassicWallBox& q, ClassicWallHit& h) { return drawn.Hit(q, h); };
    model.drawnSurface = [](float, float, float, float& y) {
        y = 0.0f;
        return true;
    };
    const float a = 40.0f * kPi / 180.0f;
    model.Reset(XMFLOAT3(-1.0f, 0.0f, 0.0f), XMFLOAT3(std::sin(a), 0.0f, std::cos(a)), 60.0f);
    model.StartRace();
    for (int i = 0; i < 200 && !model.Core().Tumbling(); ++i) model.Step(Input(1, 0, 0), 1.0f / 60.0f);
    Check(model.Core().Tumbling(), "tumble pose: the crash at 40 deg and 60 m/s tumbles");
    float lowest = 1e9f, centreDrift = 0.0f, peak = 0.0f, reach = -1e9f, tilt = 0.0f, jump = 0.0f;
    std::vector<float> levelAtLanding;
    int landings = 0, frames = 0;
    float lastUp = 1.0f, levelBefore = 1.0f;
    const float cy = 0.5f * box.height;
    // Frame steps of 1/60 s (the pose shown between the model's steps) for the road and the walls,
    // then one step at a time for the centre (the pose shown is the previous step's).
    while (model.Core().Tumbling() && frames < 300)
    {
        const float shownX = model.Core().X();
        model.Step(Input(1, 0, -1), frames < 30 ? 1.0f / 60.0f : kTick);
        ++frames;
        const DriveState& st = model.State();
        const XMVECTOR q = XMLoadFloat4(&st.rot);
        for (int i = 0; i < 8; ++i)
        {
            const XMVECTOR c = XMVectorSet(box.x + ((i & 1) ? box.halfW : -box.halfW), (i & 2) ? box.height : 0.0f,
                                           box.z + ((i & 4) ? box.halfL : -box.halfL), 0.0f);
            XMFLOAT3 w;
            XMStoreFloat3(&w, XMLoadFloat3(&st.pos) + XMVector3Rotate(c, q));
            lowest = std::min(lowest, w.y);
            reach = std::max(reach, w.x);
        }
        XMFLOAT3 centre, up;
        XMStoreFloat3(&centre, XMLoadFloat3(&st.pos) + XMVector3Rotate(XMVectorSet(box.x, cy, box.z, 0.0f), q));
        XMStoreFloat3(&up, XMVector3Rotate(XMVectorSet(0, 1, 0, 0), q));
        // The centre goes straight on with the core (along +z here), not swung by the turn.
        if (frames > 31) centreDrift = std::max(centreDrift, std::fabs(centre.x - (shownX + box.x)));
        peak = std::max(peak, centre.y);
        jump = std::max(jump, model.Core().TumbleHeight());
        tilt = std::max(tilt, std::acos(std::max(-1.0f, std::min(1.0f, up.y))));
        if (model.Core().TumbleLandings() > landings || !model.Core().Tumbling())
        {
            landings = model.Core().TumbleLandings();
            levelAtLanding.push_back(up.y);
            levelBefore = std::min(levelBefore, lastUp);
        }
        lastUp = up.y;
    }
    float worstLevel = 1.0f;
    for (float u : levelAtLanding) worstLevel = std::min(worstLevel, u);
    const float seconds = 30.0f / 60.0f + float(frames - 30) * kTick;
    Check(landings == 4 && std::fabs(seconds - 1.74f) < 0.05f && std::fabs(jump * 256.0f - 750.0f) < 4.0f,
          "tumble pose: four landings in %.2f s, peak jump %.0f units (core timing unchanged)", seconds, jump * 256.0f);
    Check(lowest >= -1e-3f, "tumble pose: the turned box's lowest corner stays on or above the road (%.4f m)", lowest);
    Check(tilt > 1.5f && worstLevel > 0.99999f && levelBefore > 0.995f,
          "tumble pose: turned over (up to %.2f rad), level at each landing (up.y %.6f), nearly so the step before (%.4f)", tilt,
          worstLevel, levelBefore);
    Check(centreDrift < 0.02f && std::fabs(peak - (cy + 750.0f / 256.0f)) < 0.1f,
          "tumble pose: turned about the box's centre (sideways %.4f m), its peak %.2f m (centre %.2f + 750 units)", centreDrift, peak, cy);
    Check(reach <= 4.3f + 0.003f, "tumble pose: the turned box stays off the drawn wall (%.4f m, wall at 4.3 m)", reach);

    // Under a roof 3 m over the road (an overhang along the whole road here): the turned box stays
    // between the road and the roof, the turn as large as fits; the core's timing is unchanged.
    ClassicDrivingModel roofed(strip.road, OtherCar(), Geometry(), zones, &area);
    roofed.SetDrawnBox(box);
    roofed.drawnWalls = [&](const ClassicWallBox& q, ClassicWallHit& h) { return drawn.Hit(q, h); };
    roofed.drawnSurface = [](float, float, float, float& y) {
        y = 0.0f;
        return true;
    };
    roofed.drawnCeiling = [](float, float, float yLo, float yHi, float& y) {
        y = 3.0f;
        return y > yLo && y <= yHi;
    };
    roofed.Reset(XMFLOAT3(-1.0f, 0.0f, 0.0f), XMFLOAT3(std::sin(a), 0.0f, std::cos(a)), 60.0f);
    roofed.StartRace();
    for (int i = 0; i < 200 && !roofed.Core().Tumbling(); ++i) roofed.Step(Input(1, 0, 0), 1.0f / 60.0f);
    float low = 1e9f, high = -1e9f, turned = 0.0f, jumpTurn = 0.0f;
    int n = 0;
    XMVECTOR lastQ = XMLoadFloat4(&roofed.State().rot);
    while (roofed.Core().Tumbling() && n < 300)
    {
        roofed.Step(Input(1, 0, -1), 1.0f / 60.0f);
        ++n;
        const DriveState& st = roofed.State();
        const XMVECTOR q = XMLoadFloat4(&st.rot);
        const float turnStep = 2.0f * std::acos(std::min(1.0f, std::fabs(XMVectorGetX(XMQuaternionDot(q, lastQ)))));
        if (n > 2) jumpTurn = std::max(jumpTurn, turnStep); // after the crash's heading snap
        lastQ = q;
        for (int i = 0; i < 8; ++i)
        {
            const XMVECTOR c = XMVectorSet(box.x + ((i & 1) ? box.halfW : -box.halfW), (i & 2) ? box.height : 0.0f,
                                           box.z + ((i & 4) ? box.halfL : -box.halfL), 0.0f);
            XMFLOAT3 w;
            XMStoreFloat3(&w, XMLoadFloat3(&st.pos) + XMVector3Rotate(c, q));
            low = std::min(low, w.y);
            high = std::max(high, w.y);
        }
        XMFLOAT3 up;
        XMStoreFloat3(&up, XMVector3Rotate(XMVectorSet(0, 1, 0, 0), q));
        turned = std::max(turned, std::acos(std::max(-1.0f, std::min(1.0f, up.y))));
    }
    Check(roofed.Core().TumbleLandings() == 4 && std::fabs(float(n) / 60.0f - 1.74f) < 0.05f && low >= -1e-3f &&
              high <= 3.0f - 0.02f + 1e-3f && turned > 0.2f,
          "tumble under a 3 m roof: %.2f s, the turned box between %.4f and %.4f m, turned up to %.2f rad (fitted per step: "
          "up to %.3f rad between frames)", float(n) / 60.0f, low, high, turned, jumpTurn);
}
} // namespace

// ---- c7: knock-over props (src/KnockProps.*) ----------------------------------------------------

// A ground plane, a low wall along x = 3 and between them a 6 m pole on a plinth at (0, 0, 20) with
// a head 1 m to its side: 24 triangles in one run.
struct PropWorld
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    CollisionWorld world;
    uint32_t poleFirst = 0, poleCount = 0, trackIndices = 0;

    void Face(XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 c, XMFLOAT3 d)
    {
        const uint32_t first = uint32_t(vertices.size());
        for (XMFLOAT3 p : {a, b, c, d})
        {
            Vertex v = {};
            v.pos = p;
            v.normal = XMFLOAT3(0, 1, 0);
            v.color = 0xFFFFFFFFu;
            vertices.push_back(v);
        }
        for (uint32_t i : {0u, 2u, 1u, 0u, 3u, 2u}) indices.push_back(first + i);
    }
    void Box(float x0, float x1, float y0, float y1, float z0, float z1)
    {
        Face(XMFLOAT3(x0, y0, z0), XMFLOAT3(x0, y1, z0), XMFLOAT3(x1, y1, z0), XMFLOAT3(x1, y0, z0));
        Face(XMFLOAT3(x1, y0, z0), XMFLOAT3(x1, y1, z0), XMFLOAT3(x1, y1, z1), XMFLOAT3(x1, y0, z1));
        Face(XMFLOAT3(x1, y0, z1), XMFLOAT3(x1, y1, z1), XMFLOAT3(x0, y1, z1), XMFLOAT3(x0, y0, z1));
        Face(XMFLOAT3(x0, y0, z1), XMFLOAT3(x0, y1, z1), XMFLOAT3(x0, y1, z0), XMFLOAT3(x0, y0, z0));
    }
    PropWorld()
    {
        Face(XMFLOAT3(-30, 0, -40), XMFLOAT3(30, 0, -40), XMFLOAT3(30, 0, 80), XMFLOAT3(-30, 0, 80));
        poleFirst = uint32_t(indices.size() / 3);
        Box(-0.2f, 0.2f, 0.0f, 0.5f, 19.8f, 20.2f);   // plinth
        Box(-0.08f, 0.08f, 0.5f, 6.0f, 19.92f, 20.08f); // pole
        Box(0.8f, 1.2f, 5.6f, 6.0f, 19.9f, 20.1f);     // head
        poleCount = uint32_t(indices.size() / 3) - poleFirst;
        for (int i = -4; i < 8; ++i) // the wall, 1.2 m high
            Face(XMFLOAT3(3, 0, float(10 * i)), XMFLOAT3(3, 1.2f, float(10 * i)), XMFLOAT3(3, 1.2f, float(10 * i + 10)),
                 XMFLOAT3(3, 0, float(10 * i + 10)));
        trackIndices = uint32_t(indices.size());
    }
    void BuildWorld()
    {
        CollisionWorld::BuildInput in;
        in.vertices = &vertices;
        in.indices = &indices;
        in.range = {0, trackIndices}; // the track part: ground, pole, wall (not the copies after it)
        for (int z = -30; z <= 70; z += 2) in.keepNear.push_back(XMFLOAT3(-1.5f, 0.0f, float(z)));
        in.radius = 30.0f;
        world.Build(in);
    }
    KnockProps::GroundFn Ground() const
    {
        return [this](float x, float z, float yNear, float& y) { return world.SurfaceHeight(x, z, yNear, y); };
    }
    KnockProps::WallFn Wall() const
    {
        return [this](const XMFLOAT3& a, const XMFLOAT3& b) {
            const float dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z, len = std::sqrt(dx * dx + dy * dy + dz * dz);
            return len > 1e-3f && world.RayWall(a, XMFLOAT3(dx / len, dy / len, dz / len), len) < len - 1e-3f;
        };
    }
};

// The prop's points (relative to its base) turned as drawn.
static std::vector<XMFLOAT3> PropPointsNow(const KnockProps& props, size_t i)
{
    std::vector<XMFLOAT3> out;
    const XMMATRIX w = props.World(i);
    for (const XMFLOAT3& v : props.Get(i).vertices)
    {
        XMFLOAT3 q;
        XMStoreFloat3(&q, XMVector3TransformCoord(XMLoadFloat3(&v), w));
        out.push_back(q);
    }
    return out;
}

// Knocked towards (dirX, dirZ) at 20 m/s and left for 6 s: the time it lay down, the final angle, the
// lowest point over the ground (away from the foot), the top's plan offset from the base.
struct FallResult
{
    double downAt = -1.0;
    float angle = 0.0f, lowest = 1e9f, topX = 0.0f, topZ = 0.0f;
    bool crossesWall = false;
};
static FallResult Fall(PropWorld& w, KnockProps& props, float dirX, float dirZ)
{
    FallResult r;
    props.Knock(0, dirX, dirZ, 20.0f, 1, 0.0);
    for (int step = 1; step <= 300; ++step)
    {
        props.Step(0.02f, w.Ground(), w.Wall());
        if (r.downAt < 0.0 && props.Get(0).state == KnockProps::Prop::State::Down) r.downAt = step * 0.02;
    }
    r.angle = props.Get(0).angle;
    const XMFLOAT3 base = props.Get(0).base;
    float topY = -1e9f;
    for (const XMFLOAT3& q : PropPointsNow(props, 0))
    {
        const float dx = q.x - base.x, dy = q.y - base.y, dz = q.z - base.z;
        if (std::sqrt(dx * dx + dy * dy + dz * dz) > KnockProps::kFoot) r.lowest = std::min(r.lowest, q.y);
        if (dx * dx + dz * dz + dy * dy > topY)
        {
            topY = dx * dx + dz * dz + dy * dy;
            r.topX = dx;
            r.topZ = dz;
        }
        r.crossesWall = r.crossesWall || w.Wall()(XMFLOAT3(base.x, base.y + KnockProps::kFoot, base.z), q);
    }
    return r;
}

void TestKnockProps()
{
    PropWorld w;
    const size_t indexCount = w.indices.size(), vertexCount = w.vertices.size();
    const MeshRange track = {0, uint32_t(indexCount)};
    KnockProps props;
    std::vector<std::string> skipped;
    KnockPropSource pole;
    pole.base = XMFLOAT3(0.0f, 0.0f, 20.0f);
    pole.triangles = w.poleCount;
    pole.name = "pole";
    KnockPropSource wrongCount = pole, nowhere = pole;
    wrongCount.base = XMFLOAT3(0.0f, 0.0f, 20.0f);
    wrongCount.triangles = w.poleCount + 6;
    wrongCount.name = "wrong count";
    nowhere.base = XMFLOAT3(-10.0f, 0.0f, 0.0f);
    nowhere.name = "nowhere";
    props.Build(w.vertices, w.indices, track, {pole, nowhere}, &skipped);
    Check(props.Count() == 1 && skipped.size() == 1 && skipped[0].find("nowhere") == 0,
          "knock props: the pole's run is found, a base with no foot is skipped (%zu made, %zu skipped)", props.Count(),
          skipped.size());
    const KnockProps::Prop& p = props.Get(0);
    bool copied = p.firstTriangle == w.poleFirst && p.triangleCount == w.poleCount &&
                  p.mesh.indexStart == indexCount && p.mesh.indexCount == w.poleCount * 3 &&
                  w.vertices.size() == vertexCount + size_t(w.poleCount) * 3;
    for (uint32_t t = 0; copied && t < w.poleCount; ++t)
    {
        const uint32_t* orig = &w.indices[size_t(w.poleFirst + t) * 3];
        copied = orig[0] == orig[1] && orig[1] == orig[2]; // hidden
        for (int k = 0; copied && k < 3; ++k)
        {
            const XMFLOAT3 a = w.vertices[w.indices[p.mesh.indexStart + t * 3 + k]].pos;
            copied = std::isfinite(a.x);
        }
    }
    Check(copied, "knock props: its triangles copied to the end of the buffers, the originals degenerate");
    Check(std::fabs(p.radius - std::sqrt(0.08f)) < 1e-3f && std::fabs(p.height - 6.0f) < 1e-4f,
          "knock props: the foot at car height is the plinth's corner (%.3f m), height %.2f m", p.radius, p.height);
    {
        // A count that does not match the run: not made.
        PropWorld w2;
        KnockProps other;
        std::vector<std::string> why;
        other.Build(w2.vertices, w2.indices, {0, uint32_t(w2.indices.size())}, {wrongCount}, &why);
        Check(other.Count() == 0 && why.size() == 1, "knock props: a triangle count that does not match the run is skipped");
    }
    w.BuildWorld(); // the collision world without the pole (as the scene builds it again)
    std::vector<uint32_t> faces;
    CollisionWorld::Box probe;
    probe.base = XMFLOAT3(0.0f, 0.0f, 20.0f);
    probe.right = XMFLOAT3(1, 0, 0);
    probe.up = XMFLOAT3(0, 1, 0);
    probe.fwd = XMFLOAT3(0, 0, 1);
    probe.halfW = 0.5f;
    probe.halfL = 0.5f;
    w.world.GatherWalls(probe, 0.0f, faces);
    CollisionWorld::WallContact wc;
    Check(!w.world.DeepestWallContact(probe, faces, wc), "knock props: the hidden pole is no wall any more");

    // A car's footprint (facing +z, 2 x 5 m) short of the plinth does not reach it; 0.1 m on, it does.
    const float halfW = 1.0f, halfL = 2.5f;
    Check(!props.Reaches(0, 0.0f, 0.0f, 20.0f - 0.2828f - halfL - 0.05f, 1, 0, 0, 1, halfW, halfL) &&
              props.Reaches(0, 0.0f, 0.0f, 20.0f - 0.2828f - halfL + 0.05f, 1, 0, 0, 1, halfW, halfL) &&
              !props.Reaches(0, 0.0f, 4.0f, 20.0f - halfL, 1, 0, 0, 1, halfW, halfL),
          "knock props: reached by the footprint at the plinth's corner, not 5 cm short of it, not from 4 m above");

    // Knocked away from the wall: down on the ground, above it, at rest within a few seconds.
    FallResult open = Fall(w, props, -1.0f, 0.0f);
    Check(open.downAt > 0.3 && open.downAt < 4.0, "knock props: it lies still %.2f s after the knock", open.downAt);
    Check(open.angle > 1.4f && open.angle < 1.62f, "knock props: it lies on the ground (%.3f rad)", open.angle);
    Check(open.lowest >= 0.0f && open.lowest < 0.25f, "knock props: its lowest point %.3f m over the ground, not through it",
          open.lowest);
    Check(open.topX < -5.5f && std::fabs(open.topZ) < 0.5f, "knock props: it fell away from the car (top at %+.2f, %+.2f)",
          open.topX, open.topZ);
    Check(props.Get(0).knockedBy == 1, "knock props: the car that knocked it is kept");
    Check(!props.Reaches(0, 0.0f, 0.0f, 20.0f, 1, 0, 0, 1, halfW, halfL), "knock props: a fallen prop is reached by no car");
    props.Knock(0, 1.0f, 0.0f, 30.0f, 2, 1.0);
    Check(props.Get(0).knockedBy == 1, "knock props: a fallen prop is not knocked again");

    // Reset: standing, drawn as built.
    props.Reset();
    const XMMATRIX id = props.World(0);
    Check(props.Get(0).state == KnockProps::Prop::State::Standing && props.Get(0).angle == 0.0f &&
              XMVectorGetX(XMVector3Length(id.r[3] - XMVectorSet(0, 0, 0, 1))) < 1e-6f,
          "knock props: reset stands it up again");

    // Towards the wall 3 m away: it leans on the wall's top and does not pass through it.
    FallResult wall = Fall(w, props, 1.0f, 0.0f);
    Check(wall.downAt > 0.0 && wall.angle > 1.0f && wall.angle < 1.4f && !wall.crossesWall,
          "knock props: against the wall it stops at %.3f rad (still after %.2f s), nothing of it through the wall (%s)",
          wall.angle, wall.downAt, wall.crossesWall ? "through" : "clear");

    // Mirror: the same fall to -z and to +z (no wall there).
    props.Reset();
    FallResult back = Fall(w, props, 0.0f, -1.0f);
    props.Reset();
    FallResult ahead = Fall(w, props, 0.0f, 1.0f);
    Check(std::fabs(back.downAt - ahead.downAt) < 0.06 && std::fabs(back.angle - ahead.angle) < 0.02f && back.topZ < -5.5f &&
              ahead.topZ > 5.5f,
          "knock props: falls forward and back alike (%.2f / %.2f s, %.3f / %.3f rad)", back.downAt, ahead.downAt,
          back.angle, ahead.angle);
}

void TestKnockPropSpot()
{
    ClassicWallLine line;
    line.points = {XMFLOAT2(10, -50), XMFLOAT2(10, 50)};
    line.roadSide = {1};
    ClassicTrackArea area;
    area.Build({Rect(-10, -50, 10, 50)}, {line});
    float d = 0.0f;
    const bool middle = ClassicKnockPropSpot(area, 0.0f, 0.0f, &d);
    Check(middle && std::fabs(d - 10.0f) < 1e-4f, "prop spot: on the drivable area 10 m from the wall line (%.2f m)", d);
    Check(!ClassicKnockPropSpot(area, 9.7f, 0.0f) && ClassicKnockPropSpot(area, 9.4f, 0.0f),
          "prop spot: 0.3 m from a wall line the original has its wall there; 0.6 m away it does not");
    Check(!ClassicKnockPropSpot(area, -20.0f, 0.0f), "prop spot: off the drivable area");
    // The classic car keeps kKeep of its speed and nothing else changes.
    ClassicCore core(GenericCar(), Geometry());
    core.Reset(0.0f, 0.0f, 0.3f, 30.0f);
    const float yaw = core.Yaw(), x = core.X();
    core.PropHit(KnockProps::kKeep);
    Check(std::fabs(core.Speed() - 30.0f * KnockProps::kKeep) < 1e-4f && core.Yaw() == yaw && core.X() == x,
          "prop hit: speed %.2f -> %.2f m/s, heading and place unchanged", 30.0f, core.Speed());
}

int main()
{
    TestAcceleration();
    TestKeySteering();
    TestLocalS2Input();
    TestStickSteering();
    TestDrivingBindings();
    TestBrakeKey();
    TestLaunch();
    TestNoSlideWithoutFactor();
    TestSlideOnset();
    TestMirror();
    TestSpin();
    TestBrakeLock();
    TestWallResponse();
    TestS1Assists();
    TestManualGearbox();
    TestRoadContact();
    TestTrackArea();
    TestBoundaryCorrections();
    TestWallsInModel();
    TestTwoProbeWall();
    TestRoughGround();
    TestCarCircles();
    TestSidecar();
    TestTumble();
    TestCrashInModel();
    TestCheckpointClock();
    TestDifficulty();
    TestRaceOver();
    TestAccelerateSwitch();
    TestStartHold();
    TestBrakeLockSides();
    TestFixedStep();
    TestAdjacentZones();
    TestReadoutAndAxes();
    TestS2Chase();
    TestCameraGeometry();
    TestCameraFollowing();
    TestCameraBlend();
    TestS1Views();
    TestCameraIgnoresBody();
    TestHeadingConversion();
    TestRefPoints();
    TestFollower();
    TestTaps();
    TestDriverOnRing();
    TestDrivingChoice();
    TestIndexDrivingData();
    TestS2ResetProgress();
    TestS2AutopilotClearance();
    TestS2SeparatedContacts();
    TestS2Continuity();
    TestS2GradeContinuity();
    TestStaticResetMotion();
    TestSettlingResetPair();
    TestShallowBarrier();
    TestS2SupportedClearance();
    TestObstaclePass();
    TestDrawnWalls();
    TestDrawnPosts();
    TestTumblePose();
    TestKnockProps();
    TestKnockPropSpot();
    std::printf("%d checks, %d failed\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
