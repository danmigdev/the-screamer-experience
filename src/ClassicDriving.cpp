#include "ClassicDriving.h"

#include "Json.h"

#include <algorithm>
#include <cmath>
#include <map>

using namespace DirectX;

// Behavioural constants of the S1 driving specification (its sections in brackets). The
// specification states them in the original's world units (256 per metre, speeds in units/s);
// here they are converted once to SI. Per-car and per-track values come from the sidecar.
namespace
{
constexpr float kPi = 3.14159265f;
constexpr float kUnitsPerMetre = 256.0f;    // [2] world units per metre
constexpr float kEasingRate = 50.0f;        // [3] easing bases are given per 1/50 s: base^(50 dt)
constexpr float kDegree = kPi / 180.0f;

// Engine and gearbox [1.2, 6.1].
constexpr float kRpmPerSpeed = 0.02223f;                          // rpm = v (redline / vmax) 0.02223 ratio
constexpr float kGearForce[6] = {5.0f, 3.5f, 2.0f, 0.95f, 0.78f, 0.72f};
constexpr float kFirstGearCurve = 0.655f;                         // 1st gear, below half its redline speed
constexpr float kShiftUpRpm = 8500.0f;                            // automatic: up above 8500 + gear number
constexpr float kShiftDownRpm = 4000.0f;                          // down below 4000 - gear number
constexpr float kTopSpeedMargin = 1000.0f / kUnitsPerMetre;       // limit = vmax - margin (1 + 4 sin pitch)
constexpr float kRedlineFall = 2.0f;                              // rpm/s per rpm over the redline
constexpr float kRedlineFallBase = 4000.0f;                       // + rpm/s
constexpr float kEngineBrake = 0.03f * kUnitsPerMetre;            // rpm/s per m/s of vmax, x sqrt(rpm / redline)
constexpr float kSlopeRpm = 100.0f;                               // rpm/s x sin(pitch)
constexpr float kNeutralSpeed = 500.0f / kUnitsPerMetre;          // neutral below this x dt (m/s)
constexpr float kNeutralDecel = 500.0f / kUnitsPerMetre;          // coasting in neutral (m/s^2)
constexpr float kNeutralRevBase = 0.875f;                         // revs toward throttle x redline
constexpr float kDecelLock = 16000.0f / kUnitsPerMetre;           // engine speed drop (m/s^2 per unit grip)

// Brakes [6.4].
constexpr float kBrakeDecel = 0.3f;                               // x vmax per second at full brake
constexpr float kBrakeBodyGate = 0.1f;                            // no braking with the body offset this far round (rad)
constexpr float kBrakeLockSpeed = 11500.0f / kUnitsPerMetre;      // brake x speed (m/s per unit grip)

// Controls [4, feel 7].
constexpr float kAxisDeadZone = 102.0f / 1023.0f;                 // joystick axes: zero below 102 of 1023
constexpr float kHalfAxisSnap = 511.0f / 1023.0f;                 // a half axis beyond this is full scale
constexpr float kBrakeKeyBase = 0.91f;                            // a brake key ramps in toward 1
// Accelerate is a switch (the original's keyboard control is digital): any throttle input above
// the launch test's threshold (200 of 1023 [feel 6.1, 7]) is full throttle, anything below none.
// One threshold for both, so a held trigger that launches also drives.
constexpr float kAccelerateOn = 200.0f / 1023.0f;

// Full scale of a control is 1023 and the steering angle is value / 1024 x lock [feel 7]: a key
// or a stick at full travel steers 1023/1024 of the lock.
constexpr float kSteerFullScale = 1023.0f / 1024.0f;

// The speed readout of the panel [feel 8]: floor(0.017 x speed in units/s).
constexpr double kReadoutPerUnit = 0.017;

// Steering [4, 6.5].
constexpr float kLockMin = 1.0f * kDegree;                        // lock = 1 deg + 17 deg (1 - sqrt(v / vmax))
constexpr float kLockRange = 17.0f * kDegree;
constexpr float kSteerBase = 0.90f;                               // easing toward the steered angle
constexpr float kSteerBaseLoose = 0.925f;                         // while sliding, spinning or brake-locked
constexpr float kSteerBaseLaunch = 0.94f;                         // during a launch

// Wheelspin launch from standstill [6.2]. The original swings the heading by 0.3 x the steering
// angle per frame at up to 50 frames per second, so its turn rate depends on the frame rate; here
// it is the rate it has at 50 fps, 0.3 x 50 = 15 x the angle per second, at any frame rate.
constexpr float kLaunchRpm = 6000.0f;                             // x grip: entry above it, end at or below
constexpr float kLaunchSpeed = 2000.0f / kUnitsPerMetre;          // entry below it, end on reaching it (m/s)
constexpr float kLaunchAccel = 1000.0f / kUnitsPerMetre;          // fixed acceleration (m/s^2)
constexpr float kLaunchRpmFall = 500.0f;                          // rpm/s
constexpr float kLaunchSwing = 0.3f * 50.0f;                      // heading swing (rad/s per rad of steering)

// Brake-lock yaw [6.6, feel 6.6]: per step the lock turns by 7 x lock x (v / vmax) x dt; the
// heading takes 0.2 of it (eased), the drawn body follows the whole of it (x the lateral scale).
constexpr float kLockBody = 7.0f;                                 // rad/s x lock x v / vmax, x dt: body target
constexpr float kLockYaw = 7.0f * 0.2f;                           // rad/s x lock x v / vmax
constexpr float kLockYawBase = 0.535f;
constexpr float kLockDecayBase = 0.99f;
constexpr float kLockEnd = 2000.0f / kUnitsPerMetre;              // ends below lock x speed (m/s)

// Grip limit and slide [6.6]. The cornering load k 0.0001 v^2 yaw rate is kept in SI
// (m^2/s^3); kLoadToSpec converts it to the specification's scale for the thresholds.
constexpr float kLoadToSpec = 0.0001f * kUnitsPerMetre * kUnitsPerMetre;
constexpr float kSlideLoad = 16000.0f / kLoadToSpec;              // T1 per unit grip
constexpr float kSpinLoad = 26000.0f / kLoadToSpec;               // T2 per unit grip
constexpr float kDriftPerLoad = 0.00015f * kLoadToSpec;           // rad per m^2/s^3 over T1
constexpr float kDriftMax = 1.5394f;                              // rad
constexpr float kSlideTime = 0.2f;                                // slide speed = 0.2 k v^2 / R
constexpr float kSlideBase = 0.90f;
constexpr float kBodyBase = 0.95f;
constexpr float kSlideCutoff = 10.0f / kUnitsPerMetre;            // slide speeds below this stop (m/s)

// Rough ground [6.6, 6.8]: cornering load per wheel on it (signed with the turn), the steering
// jitter (a draw of -63..63 x 0.0008 rad, shrinking with sqrt(1 - v / vmax), clamped to the lock)
// and the wheels' jolt (-15..15 units).
constexpr float kGrassLoadFront = 1000.0f / kLoadToSpec;
constexpr float kGrassLoadRear = 600.0f / kLoadToSpec;
constexpr float kJitterStep = 0.0008f;
constexpr int kJitterMax = 63;
constexpr int kJoltMax = 15;

// Spin [6.7]: the body unwinds at 3 (|offset| + 0.2) / pi rad/s (per step: exact at 50 Hz).
constexpr float kSpinUnwind = 3.0f / kPi;
constexpr float kSpinUnwindBias = 0.2f;

// Walls [6.10].
constexpr float kWallSpeedLoss = 0.9f;                            // speed x (1 - 0.9 s)
constexpr float kKnockGain = 2.0f;                                // knockback min(2 v s^4 + 2000, 5000) units/s
constexpr float kKnockMin = 2000.0f / kUnitsPerMetre;
constexpr float kKnockMax = 5000.0f / kUnitsPerMetre;
constexpr float kKnockBase = 0.955f;
constexpr float kKnockDrop = 250.0f / kUnitsPerMetre;
constexpr float kWallYaw = 5.0f;                                  // rad/s x s
constexpr float kWallYawBase = 0.90f;
constexpr float kProbeAhead = 250.0f / kUnitsPerMetre;            // corner probes ahead of the front axle
constexpr float kProbeBehind = 150.0f / kUnitsPerMetre;           // and behind the rear axle
constexpr float kWallInside = 30.0f / kUnitsPerMetre;             // pushed back this far inside
constexpr float kCrashSpeed = 0.3f;                               // crash: speed x misalignment over 0.3 vmax
constexpr float kRetry = 10.0f / kUnitsPerMetre;                  // on-road test retried at +10, +20, +30 units [feel 6.5]
constexpr int kRetries = 3;

// Crash tumble [6.10, feel 6.2; facts WAL-04]: speed kept, the drawn body's jump (up speed,
// gravity, bounce), its turn rates and their decay, the landing wobble, the landings it lasts.
constexpr float kCrashKeep = 0.6f;
constexpr float kJumpSpeed = 3000.0f / kUnitsPerMetre;
constexpr float kJumpGravity = 6000.0f / kUnitsPerMetre;
constexpr float kJumpBounce = 0.44f;                             // first rebound / first flight at 50 Hz (#65)
constexpr float kTumbleTurn = 12.0f;                              // rad/s, pitch and roll
constexpr float kTumbleTurnBase = 0.985f;
constexpr float kLandPitch = -1.0f;                               // rad/s after a landing
constexpr float kLandRoll = 0.6f;                                 // rad/s, the sign alternating
constexpr int kTumbleLandings = 4;
constexpr float kLanded = 1e-4f;                                  // m: down (float rounding of the flight)

// Other cars [6.11, feel 6.3]: knockback 0.21 v, yaw rate 0.0002 v rad/s (v in units/s), speed
// x 0.95 per 1/50 s in contact.
constexpr float kCarKnock = 0.21f;
constexpr float kCarYaw = 0.0002f * kUnitsPerMetre;               // rad/s per m/s
constexpr float kCarSpeedBase = 0.95f;

float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
float Sign(float v) { return v > 0.0f ? 1.0f : (v < 0.0f ? -1.0f : 0.0f); }
float Decay(float base, float dt) { return std::pow(base, kEasingRate * dt); }
float Ease(float current, float target, float base, float dt) { return target + (current - target) * Decay(base, dt); }
float Smooth(float current, float target, float dt, float tau)
{
    return current + (target - current) * (1.0f - std::exp(-dt / tau));
}
float WrapAngle(float a) { return std::remainder(a, 2.0f * kPi); } // odd: left and right stay mirrored
// The drawn body's easing [feel 6.8]: target + sin(angle - target) x b within a quarter turn of
// the target, linear beyond (sin is odd: left and right stay mirrored).
float EaseBody(float current, float target, float b)
{
    const float d = current - target;
    return target + (std::fabs(d) < 0.5f * kPi ? std::sin(d) : d) * b;
}
} // namespace

float ClassicAxis(float value)
{
    if (!(std::fabs(value) >= kAxisDeadZone)) return 0.0f; // also NaN
    return Clamp(value, -1.0f, 1.0f);
}

float ClassicHalfAxis(float value)
{
    const float v = ClassicAxis(value);
    return std::fabs(v) > kHalfAxisSnap ? Sign(v) : v;
}

DriveInput ClassicKeyInput(bool accelerate, bool brake, bool left, bool right)
{
    DriveInput in;
    in.throttle = accelerate ? 1.0f : 0.0f;
    in.brake = brake ? 1.0f : 0.0f;
    in.brakeKey = brake;
    in.steer = (right ? 1.0f : 0.0f) - (left ? 1.0f : 0.0f);
    return in;
}

DriveInput ClassicRaceOverInput(const DriveInput& player, bool crossedLine)
{
    DriveInput in = player;
    in.throttle = 0.0f;
    in.brake = 1.0f;
    in.brakeKey = true;
    in.handbrake = false;
    in.startHold = false;
    in.finishBrake = crossedLine;
    return in;
}

DriveInput ClassicTimeOutInput(const DriveInput& player, bool brakeToStop)
{
    if (brakeToStop) return ClassicRaceOverInput(player, false);
    DriveInput in = player;
    in.throttle = 0.0f;
    return in;
}

// ---- Checkpoint clock ---------------------------------------------------------------------------

void ClassicCheckpointClock::Start(float bonus, std::vector<bool> checkpoints)
{
    *this = ClassicCheckpointClock{};
    bonus_ = bonus;
    checkpoints_ = std::move(checkpoints);
    seen_.assign(checkpoints_.size(), false);
    left_ = kStart;
    started_ = true;
}

bool ClassicCheckpointClock::Step(float dt, int marker)
{
    if (!Running()) return false;
    left_ = std::max(0.0f, left_ - dt);
    const int n = int(checkpoints_.size());
    if (marker < 0 || marker >= n) return false;
    bool refill = false;
    if (marker == 0)
    {
        if (!clockOn_)
        {
            clockOn_ = refill = true; // the line the first time: the clock starts properly
        }
        else if (seenCount_ >= n - 1)
        {
            ++lines_; // across the line after every other marker of the lap
            refill = true;
            seen_.assign(size_t(n), false);
            seenCount_ = 0;
        }
    }
    else if (!seen_[size_t(marker)])
    {
        seen_[size_t(marker)] = true;
        ++seenCount_;
        refill = clockOn_ && checkpoints_[size_t(marker)];
    }
    if (refill)
    {
        left_ = left_ * kKeep + bonus_;
        ++refills_;
    }
    return refill;
}

int ClassicReadout(float speed)
{
    return static_cast<int>(std::floor(double(std::max(0.0f, speed)) * double(kUnitsPerMetre) * kReadoutPerUnit));
}

// ---- Rough-ground draws, contact circles ------------------------------------------------------

namespace
{
// MurmurHash3's 32-bit finaliser.
uint32_t Mix(uint32_t h)
{
    h ^= h >> 16;
    h *= 0x85EBCA6Bu;
    h ^= h >> 13;
    h *= 0xC2B2AE35u;
    h ^= h >> 16;
    return h;
}

// The position in whole world units (truncated toward zero, as the original's positions) and a
// channel, hashed.
uint32_t RoughHash(float x, float z, uint32_t channel)
{
    const uint32_t xi = uint32_t(int32_t(x * kUnitsPerMetre)), zi = uint32_t(int32_t(z * kUnitsPerMetre));
    return Mix(Mix(xi * 0x9E3779B1u) ^ (zi * 0x85EBCA77u) ^ (channel * 0xC2B2AE3Du));
}
} // namespace

float ClassicRoughJitter(float x, float z)
{
    const int draw = int(RoughHash(x, z, 0u) % uint32_t(2 * kJitterMax + 1)) - kJitterMax;
    return float(draw) * kJitterStep;
}

float ClassicRoughJolt(float x, float z, int wheel)
{
    const int draw = int(RoughHash(x, z, 1u + uint32_t(wheel)) % uint32_t(2 * kJoltMax + 1)) - kJoltMax;
    return float(draw) / kUnitsPerMetre;
}

ClassicCircles ClassicAxleCircles(float x, float z, float yaw, float frontAxle, float rearAxle)
{
    return ClassicCarCircles(x, z, yaw, frontAxle + kProbeAhead, rearAxle - kProbeBehind);
}

ClassicCircles ClassicCarCircles(float x, float z, float yaw, float front, float rear)
{
    const float q = 0.25f * std::max(0.0f, front - rear);
    const float fx = std::sin(yaw), fz = std::cos(yaw);
    ClassicCircles c;
    c.frontX = x + fx * (front - q);
    c.frontZ = z + fz * (front - q);
    c.rearX = x + fx * (rear + q);
    c.rearZ = z + fz * (rear + q);
    c.radius = q; // half the distance between the centres
    return c;
}

bool ClassicCirclesTouch(const ClassicCircles& a, const ClassicCircles& b, float& dirX, float& dirZ, float& depth)
{
    const float ax[2] = {a.frontX, a.rearX}, az[2] = {a.frontZ, a.rearZ};
    const float bx[2] = {b.frontX, b.rearX}, bz[2] = {b.frontZ, b.rearZ};
    depth = 0.0f;
    bool touch = false;
    for (int i = 0; i < 2; ++i)
        for (int j = 0; j < 2; ++j)
        {
            const float dx = ax[i] - bx[j], dz = az[i] - bz[j];
            const float d = std::sqrt(dx * dx + dz * dz);
            const float overlap = a.radius + b.radius - d;
            if (overlap <= depth) continue;
            touch = true;
            depth = overlap;
            if (d > 1e-6f)
            {
                dirX = dx / d;
                dirZ = dz / d;
            }
            else
            {
                dirX = 1.0f;
                dirZ = 0.0f;
            }
        }
    return touch;
}

// ---- The drivable area and the wall lines [feel 6.5] --------------------------------------------

void ClassicTrackArea::Build(std::vector<ClassicRoadPolygon> polygons, std::vector<ClassicWallLine> walls)
{
    polygons_.clear();
    cells_.clear();
    std::map<int64_t, std::vector<uint32_t>> cells;
    for (ClassicRoadPolygon& in : polygons)
    {
        if (in.points.size() < 3) continue;
        Poly p;
        p.rough = in.rough;
        if (in.heights.size() == in.points.size())
        {
            // The face's plane (Newell's normal over its corners).
            float nx = 0, ny = 0, nz = 0;
            const size_t n = in.points.size();
            for (size_t a = 0; a < n; ++a)
            {
                const size_t b = (a + 1) % n;
                const float ax = in.points[a].x, ay = in.heights[a], az = in.points[a].y;
                const float bx = in.points[b].x, by = in.heights[b], bz = in.points[b].y;
                nx += (ay - by) * (az + bz);
                ny += (az - bz) * (ax + bx);
                nz += (ax - bx) * (ay + by);
            }
            if (std::fabs(ny) > 1e-6f)
            {
                p.plane = true;
                p.px = in.points[0].x;
                p.py = in.heights[0];
                p.pz = in.points[0].y;
                p.nx = nx;
                p.ny = ny;
                p.nz = nz;
            }
        }
        p.points = std::move(in.points);
        p.minX = p.maxX = p.points[0].x;
        p.minZ = p.maxZ = p.points[0].y;
        for (const XMFLOAT2& q : p.points)
        {
            p.minX = std::min(p.minX, q.x);
            p.maxX = std::max(p.maxX, q.x);
            p.minZ = std::min(p.minZ, q.y);
            p.maxZ = std::max(p.maxZ, q.y);
        }
        const uint32_t index = uint32_t(polygons_.size());
        for (int gx = int(std::floor(p.minX / kCell)); gx <= int(std::floor(p.maxX / kCell)); ++gx)
            for (int gz = int(std::floor(p.minZ / kCell)); gz <= int(std::floor(p.maxZ / kCell)); ++gz)
                cells[Key(gx, gz)].push_back(index);
        polygons_.push_back(std::move(p));
    }
    cells_.assign(std::make_move_iterator(cells.begin()), std::make_move_iterator(cells.end()));
    walls_ = std::move(walls);
    segments_.clear();
    for (const ClassicWallLine& w : walls_)
        for (size_t i = 0; i + 1 < w.points.size() && i < w.roadSide.size(); ++i)
        {
            const XMFLOAT2 a = w.points[i], b = w.points[i + 1];
            const float len = std::sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y));
            if (len <= 0.0f || w.roadSide[i] == 0) continue;
            Segment s;
            s.midX = 0.5f * (a.x + b.x);
            s.midZ = 0.5f * (a.y + b.y);
            s.ax = a.x;
            s.az = a.y;
            s.dx = (b.x - a.x) / len;
            s.dz = (b.y - a.y) / len;
            const float side = float(w.roadSide[i]);
            s.inX = -s.dz * side; // the left normal (-dz, dx), turned to the road's side
            s.inZ = s.dx * side;
            segments_.push_back(s);
        }
}

size_t ClassicTrackArea::RoughCount() const
{
    return size_t(std::count_if(polygons_.begin(), polygons_.end(), [](const Poly& p) { return p.rough; }));
}

const std::vector<uint32_t>* ClassicTrackArea::Cell(int gx, int gz) const
{
    const int64_t key = Key(gx, gz);
    auto it = std::lower_bound(cells_.begin(), cells_.end(), key,
                               [](const std::pair<int64_t, std::vector<uint32_t>>& c, int64_t k) { return c.first < k; });
    return it != cells_.end() && it->first == key ? &it->second : nullptr;
}

bool ClassicTrackArea::Inside(uint32_t polygon, float x, float z) const
{
    const Poly& p = polygons_[polygon];
    if (x < p.minX || x > p.maxX || z < p.minZ || z > p.maxZ) return false;
    bool inside = false; // crossing number
    const size_t n = p.points.size();
    for (size_t a = 0, b = n - 1; a < n; b = a++)
    {
        const XMFLOAT2& pa = p.points[a];
        const XMFLOAT2& pb = p.points[b];
        if ((pa.y > z) != (pb.y > z) && x < pa.x + (z - pa.y) * (pb.x - pa.x) / (pb.y - pa.y)) inside = !inside;
    }
    return inside;
}

ClassicSurface ClassicTrackArea::Once(float x, float z) const
{
    const std::vector<uint32_t>* cell = Cell(int(std::floor(x / kCell)), int(std::floor(z / kCell)));
    if (!cell) return ClassicSurface::Off;
    ClassicSurface found = ClassicSurface::Off;
    for (uint32_t i : *cell)
    {
        if (!Inside(i, x, z)) continue;
        if (!polygons_[i].rough) return ClassicSurface::Road;
        found = ClassicSurface::Rough;
    }
    return found;
}

bool ClassicTrackArea::HeightOnce(float x, float z, float yNear, float& y) const
{
    const std::vector<uint32_t>* cell = Cell(int(std::floor(x / kCell)), int(std::floor(z / kCell)));
    if (!cell) return false;
    bool found = false;
    for (uint32_t i : *cell)
    {
        const Poly& p = polygons_[i];
        if (!p.plane || !Inside(i, x, z)) continue;
        const float h = p.py - (p.nx * (x - p.px) + p.nz * (z - p.pz)) / p.ny;
        if (!found || std::fabs(h - yNear) < std::fabs(y - yNear)) y = h;
        found = true;
    }
    return found;
}

bool ClassicTrackArea::Height(float x, float z, float yNear, float& y) const
{
    for (int k = 0; k <= kRetries; ++k)
        if (HeightOnce(x + float(k) * kRetry, z + float(k) * kRetry, yNear, y)) return true;
    return false;
}

ClassicSurface ClassicTrackArea::At(float x, float z) const
{
    for (int k = 0; k <= kRetries; ++k)
    {
        const ClassicSurface s = Once(x + float(k) * kRetry, z + float(k) * kRetry);
        if (s != ClassicSurface::Off) return s;
    }
    return ClassicSurface::Off;
}

bool ClassicTrackArea::Direction(float x, float z, float& yaw) const
{
    const ClassicDirection* best = nullptr;
    float bestD2 = 0.0f;
    for (const ClassicDirection& d : directions_)
    {
        const float d2 = (d.x - x) * (d.x - x) + (d.z - z) * (d.z - z);
        if (!best || d2 < bestD2)
        {
            best = &d;
            bestD2 = d2;
        }
    }
    if (!best) return false;
    yaw = best->yaw;
    return true;
}

float ClassicTrackArea::WallLineDistance(float x, float z) const
{
    float best = 1e9f;
    for (const ClassicWallLine& w : walls_)
        for (size_t i = 1; i < w.points.size(); ++i)
        {
            const XMFLOAT2& a = w.points[i - 1];
            const XMFLOAT2& b = w.points[i];
            const float dx = b.x - a.x, dz = b.y - a.y, len2 = dx * dx + dz * dz;
            const float t = len2 > 0.0f ? std::max(0.0f, std::min(1.0f, ((x - a.x) * dx + (z - a.y) * dz) / len2)) : 0.0f;
            const float ex = a.x + dx * t - x, ez = a.y + dz * t - z;
            best = std::min(best, std::sqrt(ex * ex + ez * ez));
        }
    return best;
}

bool ClassicKnockPropSpot(const ClassicTrackArea& area, float x, float z, float* wallDistance)
{
    const float d = area.WallLineDistance(x, z);
    if (wallDistance) *wallDistance = d;
    return area.At(x, z) != ClassicSurface::Off && d > kKnockPropWallMargin;
}

ClassicTrackArea::Push ClassicTrackArea::PushOut(float x, float z) const
{
    Push out;
    const Segment* best = nullptr;
    float bestD2 = 0.0f;
    for (const Segment& s : segments_)
    {
        const float d2 = (s.midX - x) * (s.midX - x) + (s.midZ - z) * (s.midZ - z);
        if (!best || d2 < bestD2)
        {
            best = &s;
            bestD2 = d2;
        }
    }
    if (!best) return out;
    out.depth = (x - best->ax) * best->inX + (z - best->az) * best->inZ;
    if (out.depth >= kWallInside) return out;
    const float move = kWallInside - out.depth;
    out.found = true;
    out.x = best->inX * move;
    out.z = best->inZ * move;
    out.lineX = best->dx;
    out.lineZ = best->dz;
    return out;
}

// ---- Sidecar --------------------------------------------------------------------------------

const ClassicCarSpec* ClassicDriveData::Find(int model, bool automatic) const
{
    const ClassicCarSpec* found = nullptr;
    for (const ClassicCarSpec& c : cars)
    {
        if (c.model != model || c.automatic != automatic) continue;
        if (c.index == 2 * model + (automatic ? 0 : 1)) return &c; // the model's own record
        if (!found) found = &c;
    }
    return found;
}

bool LoadClassicDriveData(const std::wstring& path, ClassicDriveData& out, std::string& error)
{
    out = ClassicDriveData{};
    Json doc;
    std::string parseError;
    if (!Json::ReadFile(path, doc, &parseError))
    {
        error = parseError.empty() ? "cannot read the file" : parseError;
        return false;
    }
    if (!doc.IsObject() || doc["format"].String() != "tse-s1-drive-data")
    {
        error = "not a classic driving data sidecar (format tse-s1-drive-data)";
        return false;
    }
    const double version = doc["version"].Number(0.0);
    if (!doc["version"].IsNumber() || (version != 3.0 && version != 4.0 && version != 5.0))
    {
        const double v = version;
        error = doc["version"].IsNumber() && (v == 1.0 || v == 2.0)
                    ? "sidecar version " + std::to_string(int(v)) +
                          " lacks data of version 3 (wheel anchors, checkpoints, road directions" +
                          (v == 1.0 ? ", contact world" : "") + "); regenerate it with tools/s1_drive_data.py"
                    : "unsupported sidecar version (expected 3, 4 or 5; regenerate it with tools/s1_drive_data.py)";
        return false;
    }
    auto number = [&](const Json& o, const char* key, const std::string& where, float lo, float hi, float& value) {
        const Json& j = o[key];
        const double v = j.Number(std::nan(""));
        if (!j.IsNumber() || !std::isfinite(v) || v < lo || v > hi)
        {
            error = where + ": " + key + " is missing or out of range";
            return false;
        }
        value = static_cast<float>(v);
        return true;
    };
    auto integer = [&](const Json& o, const char* key, const std::string& where, int lo, int hi, int& value) {
        float v = 0.0f;
        if (!number(o, key, where, float(lo), float(hi), v)) return false;
        if (v != std::floor(v))
        {
            error = where + ": " + key + " is not a whole number";
            return false;
        }
        value = static_cast<int>(v);
        return true;
    };
    out.track = doc["track"].String();
    const Json& cars = doc["cars"];
    if (!cars.IsArray() || cars.Size() == 0)
    {
        error = "no car records";
        return false;
    }
    for (size_t i = 0; i < cars.Size(); ++i)
    {
        const Json& c = cars[i];
        const std::string where = "car " + std::to_string(i);
        ClassicCarSpec s;
        if (!c.IsObject() || !c["automatic"].IsBool())
        {
            error = where + ": not a car record";
            return false;
        }
        s.automatic = c["automatic"].Bool();
        if (!integer(c, "index", where, 0, 1 << 20, s.index) || !integer(c, "model", where, 0, 255, s.model) ||
            !number(c, "vmax_mps", where, 1.0f, 1000.0f, s.vmax) || !number(c, "redline_rpm", where, 100.0f, 1e6f, s.redline) ||
            !number(c, "grip", where, 1e-3f, 100.0f, s.grip) || !number(c, "pull", where, 1e-3f, 1e7f, s.pull) ||
            !integer(c, "gears", where, 1, 6, s.gears))
            return false;
        const Json& ratios = c["ratios"];
        if (!ratios.IsArray() || ratios.Size() < size_t(s.gears))
        {
            error = where + ": fewer ratios than gears";
            return false;
        }
        for (int g = 0; g < s.gears; ++g)
        {
            const double r = ratios[size_t(g)].Number(-1.0);
            if (!ratios[size_t(g)].IsNumber() || !std::isfinite(r) || r <= 0.0)
            {
                error = where + ": gear ratio " + std::to_string(g + 1) + " is not positive";
                return false;
            }
            s.ratios[g] = static_cast<float>(r);
        }
        const Json& wheels = c["wheels"];
        if (!wheels.IsObject())
        {
            error = where + ": no wheel anchors";
            return false;
        }
        if (!number(wheels, "front_m", where + " wheels", 0.1f, 10.0f, s.frontAxle) ||
            !number(wheels, "rear_m", where + " wheels", -10.0f, -0.1f, s.rearAxle) ||
            !number(wheels, "half_track_m", where + " wheels", 0.1f, 5.0f, s.halfTrack))
            return false;
        out.cars.push_back(s);
    }
    const Json& zones = doc["zones"];
    if (!zones.IsArray() || zones.Size() == 0)
    {
        error = "no track zones";
        return false;
    }
    for (size_t i = 0; i < zones.Size(); ++i)
    {
        const Json& z = zones[i];
        const std::string where = "zone " + std::to_string(i);
        ClassicZone zone;
        if (!z.IsObject() || !z["tunnel"].IsBool())
        {
            error = where + ": not a zone record";
            return false;
        }
        zone.tunnel = z["tunnel"].Bool();
        if (!z["checkpoint"].IsBool())
        {
            error = where + ": no checkpoint flag";
            return false;
        }
        zone.checkpoint = z["checkpoint"].Bool();
        zone.bend = z["bend"].Bool();
        if (!number(z, "x", where, -1e6f, 1e6f, zone.x) || !number(z, "z", where, -1e6f, 1e6f, zone.z) ||
            !number(z, "radius_m", where, 1e-3f, 1e4f, zone.radius) || !number(z, "k", where, 0.0f, 10.0f, zone.k))
            return false;
        if (version >= 5.0 && !number(z, "pace", where, 1e-6f, 10.0f, zone.pace)) return false;
        out.zones.push_back(zone);
    }
    // The contact world: x, z pairs in m.
    auto points = [&](const Json& list, size_t minPoints, const std::string& where, std::vector<XMFLOAT2>& pts) {
        if (!list.IsArray() || list.Size() % 2 != 0 || list.Size() < 2 * minPoints)
        {
            error = where + ": points must be at least " + std::to_string(minPoints) + " x, z pairs";
            return false;
        }
        pts.resize(list.Size() / 2);
        for (size_t i = 0; i < list.Size(); ++i)
        {
            const double v = list[i].Number(std::nan(""));
            if (!list[i].IsNumber() || !std::isfinite(v) || std::fabs(v) > 1e6)
            {
                error = where + ": a coordinate is missing or out of range";
                return false;
            }
            (i % 2 ? pts[i / 2].y : pts[i / 2].x) = static_cast<float>(v);
        }
        return true;
    };
    const Json& polygons = doc["road"]["polygons"];
    if (!polygons.IsArray() || polygons.Size() == 0)
    {
        error = "no road polygons (the drivable area)";
        return false;
    }
    std::vector<ClassicRoadPolygon> road(polygons.Size());
    for (size_t i = 0; i < polygons.Size(); ++i)
    {
        const Json& p = polygons[i];
        const std::string where = "road polygon " + std::to_string(i);
        if (!p.IsObject() || !p["rough"].IsBool())
        {
            error = where + ": not a polygon record";
            return false;
        }
        road[i].rough = p["rough"].Bool();
        if (!points(p["points"], 3, where, road[i].points)) return false;
        const Json& ys = p["y"];
        if (ys.IsArray())
        {
            if (ys.Size() != road[i].points.size())
            {
                error = where + ": y needs one height per corner";
                return false;
            }
            for (size_t k = 0; k < ys.Size(); ++k)
            {
                const double v = ys[k].Number(std::nan(""));
                if (!ys[k].IsNumber() || !std::isfinite(v) || std::fabs(v) > 1e5)
                {
                    error = where + ": a height is missing or out of range";
                    return false;
                }
                road[i].heights.push_back(static_cast<float>(v));
            }
        }
    }
    const Json& walls = doc["walls"];
    if (!walls.IsArray())
    {
        error = "no wall lines (an empty list if the track has none)";
        return false;
    }
    std::vector<ClassicWallLine> lines(walls.Size());
    for (size_t i = 0; i < walls.Size(); ++i)
    {
        const Json& w = walls[i];
        const std::string where = "wall line " + std::to_string(i);
        if (!w.IsObject() || !points(w["points"], 2, where, lines[i].points)) return false;
        const Json& sides = w["road_side"];
        if (!sides.IsArray() || sides.Size() + 1 != lines[i].points.size())
        {
            error = where + ": road_side needs one value per segment";
            return false;
        }
        for (size_t s = 0; s < sides.Size(); ++s)
        {
            const double v = sides[s].Number(9.0);
            if (!sides[s].IsNumber() || (v != -1.0 && v != 0.0 && v != 1.0))
            {
                error = where + ": road_side values are -1, 0 or 1";
                return false;
            }
            lines[i].roadSide.push_back(int8_t(v));
        }
    }
    out.area.Build(std::move(road), std::move(lines));
    const Json& bonus = doc["checkpoint_bonus_s"];
    if (!bonus.IsArray() || bonus.Size() <= ClassicDriveData::kDefaultFile)
    {
        error = "checkpoint_bonus_s needs a bonus time per difficulty file";
        return false;
    }
    for (size_t i = 0; i < bonus.Size(); ++i)
    {
        const double v = bonus[i].Number(std::nan(""));
        if (!bonus[i].IsNumber() || !std::isfinite(v) || v <= 0.0 || v > 1000.0)
        {
            error = "checkpoint_bonus_s: a bonus time is missing or out of range";
            return false;
        }
        out.checkpointBonus.push_back(static_cast<float>(v));
    }
    if (version >= 4.0) // the opponents of each difficulty file (S1-072 increment 3b)
    {
        const Json& opp = doc["opponents"];
        if (!opp.IsArray() || opp.Size() != bonus.Size())
        {
            error = "opponents needs one entry per difficulty file";
            return false;
        }
        for (size_t i = 0; i < opp.Size(); ++i)
        {
            ClassicDriveData::OpponentPace pace;
            const std::string where = "opponents[" + std::to_string(i) + "]";
            if (!number(opp[i], "max_speed_mps", where, 0.1f, 500.0f, pace.maxSpeed) ||
                !number(opp[i], "accel_mps2", where, 0.01f, 200.0f, pace.accel))
                return false;
            if (version >= 5.0)
            {
                const Json& rows = opp[i]["drivers"];
                int count;
                if (!integer(opp[i], "rows", where, 1, 64, count)) return false;
                if (!rows.IsArray() || rows.Size() != size_t(count))
                {
                    error = where + ": drivers must match the declared row count";
                    return false;
                }
                for (size_t j = 0; j < rows.Size(); ++j)
                {
                    const std::string row = where + ".drivers[" + std::to_string(j) + "]";
                    ClassicDriveData::Driver driver;
                    if (!number(rows[j], "max_speed_mps", row, 0.1f, 500.0f, driver.maxSpeed) ||
                        !number(rows[j], "accel_mps2", row, 0.01f, 200.0f, driver.accel) ||
                        !number(rows[j], "brake_mps2", row, 0.01f, 200.0f, driver.brake) ||
                        !number(rows[j], "skill_mps", row, 0.0f, 500.0f, driver.skill) ||
                        !number(rows[j], "sband", row, 0.0f, 1.0f, driver.sband))
                        return false;
                    pace.drivers.push_back(driver);
                }
            }
            out.opponents.push_back(std::move(pace));
        }
    }
    const Json& dirs = doc["directions"];
    if (!dirs.IsArray() || dirs.Size() == 0 || dirs.Size() % 3 != 0)
    {
        error = "directions must be x, z, yaw triples (at least one road-direction point)";
        return false;
    }
    std::vector<ClassicDirection> directions(dirs.Size() / 3);
    for (size_t i = 0; i < dirs.Size(); ++i)
    {
        const double v = dirs[i].Number(std::nan(""));
        const double limit = i % 3 == 2 ? 4.0 : 1e6;
        if (!dirs[i].IsNumber() || !std::isfinite(v) || std::fabs(v) > limit)
        {
            error = "directions: a value is missing or out of range";
            return false;
        }
        ClassicDirection& d = directions[i / 3];
        (i % 3 == 0 ? d.x : i % 3 == 1 ? d.z : d.yaw) = static_cast<float>(v);
    }
    out.area.SetDirections(std::move(directions));
    return true;
}

// ---- Planar core ----------------------------------------------------------------------------

ClassicCore::ClassicCore(const ClassicCarSpec& car, const ClassicGeometry& geometry) : car_(car), geo_(geometry)
{
    car_.vmax = std::max(car_.vmax, 1.0f);
    car_.gears = std::max(1, std::min(car_.gears, 6));
    geo_.wheelbase = std::max(geo_.wheelbase, 0.5f);
    rpmPerSpeed_ = kRpmPerSpeed * car_.redline / car_.vmax;
}

float ClassicCore::SteerLock(float speed) const
{
    return kLockMin + kLockRange * (1.0f - std::sqrt(Clamp(speed / car_.vmax, 0.0f, 1.0f)));
}

float ClassicCore::LoadLimit() const { return kSlideLoad * car_.grip; }

float ClassicCore::WheelspinSpeed() const
{
    if (!launch_) return 0.0f;
    return std::max(0.0f, rpm_ / (rpmPerSpeed_ * car_.ratios[0]) - speed_);
}

float ClassicCore::VelocityX() const
{
    return std::sin(yaw_) * speed_ + std::cos(yaw_) * slideVel_ + knockX_;
}

float ClassicCore::VelocityZ() const
{
    return std::cos(yaw_) * speed_ - std::sin(yaw_) * slideVel_ + knockZ_;
}

void ClassicCore::Reset(float x, float z, float yaw, float speed)
{
    x_ = x;
    z_ = z;
    yaw_ = WrapAngle(yaw);
    speed_ = moveSpeed_ = std::max(0.0f, speed);
    steer_ = turnRate_ = slide_ = slideVel_ = body_ = bodyTarget_ = load_ = 0.0f;
    lock_ = lockYaw_ = wallYaw_ = knockX_ = knockZ_ = throttle_ = brake_ = launchYaw_ = 0.0f;
    launch_ = false;
    turnSide_ = 0.0f; // no turn yet: a brake lock does not yaw
    sliding_ = spinning_ = brakeSpin_ = false;
    grassLoad_ = 0.0f;
    lateralScale_ = std::sqrt(2.0f);
    tumble_ = takeoff_ = false;
    jumpY_ = jumpV_ = jumpPitch_ = jumpRoll_ = pitchRate_ = rollRate_ = 0.0f;
    landings_ = 0;
    levelFixed_ = false;
    levelPitch_ = levelRoll_ = 0.0f;
    AutoGear();
}

void ClassicCore::SetSpeed(float speed)
{
    speed_ = moveSpeed_ = std::max(0.0f, speed);
    AutoGear();
}

int ClassicCore::AutopilotShift(const DriveInput& input) const
{
    if (car_.automatic || input.startHold || launch_ || tumble_) return 0;
    if (gear_ == 0) return input.throttle > 0.0f ? 1 : 0;
    if (gear_ < car_.gears && rpm_ > kShiftUpRpm + float(gear_)) return 1;
    if (gear_ > 1 && rpm_ < kShiftDownRpm - float(gear_)) return -1;
    return 0;
}

// Moving: the gear an automatic box would hold at this speed, and its revs.
void ClassicCore::AutoGear()
{
    gear_ = speed_ > 0.0f ? 1 : 0;
    while (gear_ > 0 && gear_ < car_.gears && speed_ * rpmPerSpeed_ * car_.ratios[gear_ - 1] > kShiftUpRpm + float(gear_))
        ++gear_;
    rpm_ = gear_ > 0 ? speed_ * rpmPerSpeed_ * car_.ratios[gear_ - 1] : 0.0f;
}

// Speed is the state; the engine speed follows it in gear: the revs rise with the gear's force
// and the power curve, fall over the redline or with the engine braking, and the speed is the
// new revs over the gearing. Returns how much speed the engine itself took off (m/s).
// accelerate: the Accelerate control is held (for the launch).
float ClassicCore::Engine(float throttle, bool accelerate, float sinPitch, float dt)
{
    const float redline = car_.redline;
    const float revTarget = throttle * redline;
    if (gear_ == 0)
    {
        speed_ = std::max(0.0f, speed_ - kNeutralDecel * dt);
        rpm_ = Ease(rpm_, revTarget, kNeutralRevBase, dt);
        if (car_.automatic && rpm_ > kShiftUpRpm)
        {
            gear_ = 1;
            // Launch [6.2]: first gear engages on high revs, nearly standing, Accelerate held.
            launch_ = accelerate && rpm_ > kLaunchRpm * car_.grip && speed_ < kLaunchSpeed;
        }
        return 0.0f;
    }
    const float perSpeed = rpmPerSpeed_ * car_.ratios[gear_ - 1];
    const float gearTop = redline / perSpeed; // speed at the redline in this gear
    const float slope = kSlopeRpm * sinPitch;
    float rpm = speed_ * perSpeed;
    if (throttle > 0.0f && rpm < revTarget)
    {
        float pull;
        if (car_.gears == 1)
        {
            pull = car_.pull * std::sqrt(std::max(0.0f, 1.0f - speed_ / gearTop));
        }
        else
        {
            const float curve = gear_ == 1 && speed_ < 0.5f * gearTop
                                    ? kFirstGearCurve
                                    : 0.5f * (1.0f + std::sin(0.5f * kPi * (2.0f * speed_ / gearTop - 1.0f)));
            pull = car_.pull * kGearForce[gear_ - 1] * curve;
        }
        rpm = std::min(rpm + (throttle * pull - slope) * dt, revTarget);
    }
    else if (rpm > redline)
    {
        rpm = std::max(rpm - (kRedlineFall * (rpm - redline) + kRedlineFallBase + slope) * dt, revTarget);
    }
    else
    {
        rpm = std::max(rpm - (kEngineBrake * car_.vmax * std::sqrt(rpm / redline) + slope) * dt, revTarget);
    }
    const float geared = std::max(0.0f, rpm) / perSpeed;
    const float drop = speed_ - geared;
    const float limit = std::max(0.0f, car_.vmax - kTopSpeedMargin * (1.0f + 4.0f * sinPitch));
    speed_ = Clamp(geared, 0.0f, limit);
    rpm_ = speed_ * perSpeed;
    if (speed_ < kNeutralSpeed * dt)
    {
        gear_ = 0; // standing: neutral (both gearboxes)
        return drop;
    }
    if (car_.automatic)
    {
        if (gear_ < car_.gears && rpm_ > kShiftUpRpm + float(gear_)) ++gear_;
        else if (gear_ > 1 && rpm_ < kShiftDownRpm - float(gear_)) --gear_;
        rpm_ = speed_ * rpmPerSpeed_ * car_.ratios[gear_ - 1];
    }
    return drop;
}

// The rear axle follows the arc of the steered turn (its chord over the step), the heading turns
// with it and with the brake-lock and wall yaw rates; the slide and the knockback add to the
// motion. The distance run is the speed of the last step as it was before that step's walls [5]:
// the original moves the car first in a frame, with the motion of the frame before, so a wall's
// speed loss shows in the distance covered one step later (measured on the original: in 19 of the
// 21 frames after a wall hit of the follower run the car covered the distance of its speed before
// the hit; c6).
void ClassicCore::Move(float dt)
{
    const float turn = turnRate_ * dt;
    const float run = moveSpeed_ * dt;
    const float chord = std::fabs(turn) > 1e-6f ? 2.0f * run / turn * std::sin(0.5f * turn) : run;
    const float mid = yaw_ + 0.5f * turn;
    float rx = x_ + std::sin(yaw_) * geo_.rearAxle, rz = z_ + std::cos(yaw_) * geo_.rearAxle;
    rx += std::sin(mid) * chord;
    rz += std::cos(mid) * chord;
    yaw_ = WrapAngle(yaw_ + turn + (lockYaw_ + wallYaw_ + launchYaw_) * dt);
    x_ = rx - std::sin(yaw_) * geo_.rearAxle;
    z_ = rz - std::cos(yaw_) * geo_.rearAxle;
    // Outward slide: across the heading, away from the turn's centre.
    slideVel_ = -slide_ * lateralScale_;
    x_ += (std::cos(yaw_) * slideVel_ + knockX_) * dt;
    z_ += (-std::sin(yaw_) * slideVel_ + knockZ_) * dt;
}

DriveInput S1DrivingAssists::Apply(DriveInput player, const ClassicCore& car, const DriveInput& guide) const
{
    if (!Enabled() || player.startHold || player.handbrake || car.Speed() < 5.0f || car.Launching() ||
        car.Sliding() || car.Spinning() || car.Tumbling() || car.BrakeLock() > 0.0f)
        return player;

    // At most a fifth of the lock. A deliberate opposite or stronger
    // input wins. A centred stick gets the same eased help as released keys.
    const float correction = Clamp(0.5f * guide.steer, -0.2f, 0.2f);
    if (steering && player.steer * correction >= 0.0f && std::fabs(player.steer) < std::fabs(correction))
    {
        if (player.steer == 0.0f) player.steerAxis = false;
        player.steer = correction;
    }

    // Classic throttle is a switch. Lift while applying a light brake,
    // leaving a margin below the model's wheel-lock threshold.
    if (braking && !player.brakeKey && player.brake == 0.0f && guide.brake > 0.0f)
    {
        const float safe = 0.8f * kBrakeLockSpeed * car.Car().grip / car.Speed();
        player.brake = std::min(safe, 0.35f * Clamp(guide.brake, 0.0f, 1.0f));
        player.throttle = 0.0f;
    }
    return player;
}

void ClassicCore::Step(const DriveInput& in, const ClassicGround& ground, float dt, int shift)
{
    if (dt <= 0.0f) return;
    const bool accelerate = in.throttle > kAccelerateOn;
    const float throttleIn = accelerate ? 1.0f : 0.0f;
    const float k = std::max(0.0f, ground.slideFactor);
    lateralScale_ = std::sqrt(2.0f * std::fabs(std::cos(ground.roll)));

    // Brake [4]: a key ramps in toward its value and lets go at once; an axis maps directly.
    const float brakeIn = Clamp(in.brake, 0.0f, 1.0f);
    brake_ = in.brakeKey && brakeIn > 0.0f ? Ease(brake_, brakeIn, kBrakeKeyBase, dt) : brakeIn;
    const float brake = brake_;

    if (tumble_ && !in.startHold)
    {
        // The dashboard shows the wall-reduced speed for one update. The further
        // loss comes as the body lifts off, once for the whole tumble (#65).
        if (takeoff_)
        {
            speed_ *= kCrashKeep;
            takeoff_ = false;
        }
        // Crash tumble [feel 6.2]: out of control until the fourth landing. No throttle; the
        // steering is frozen and does not turn the car, which coasts straight on (engine braking
        // and the brake slow it); no grip check, no slide.
        const float engineThrottle = throttle_;
        throttle_ = 0.0f;
        launch_ = false;
        Engine(engineThrottle, false, std::sin(ground.pitch), dt);
        if (brake > 0.0f) speed_ = std::max(0.0f, speed_ - brake * kBrakeDecel * car_.vmax * dt);
        lock_ = lockYaw_ = wallYaw_ = launchYaw_ = turnRate_ = 0.0f;
        slide_ = slideVel_ = 0.0f;
        sliding_ = false;
        load_ = grassLoad_ = 0.0f;
        Move(dt);
        const float knockDecay = Decay(kKnockBase, dt);
        knockX_ *= knockDecay;
        knockZ_ *= knockDecay;
        if (knockX_ * knockX_ + knockZ_ * knockZ_ < kKnockDrop * kKnockDrop) knockX_ = knockZ_ = 0.0f;
        Tumble(dt);
        moveSpeed_ = speed_;
        return;
    }

    if (!car_.automatic && !in.startHold && shift != 0)
    {
        const int next = std::clamp(gear_ + (shift > 0 ? 1 : -1), 0, car_.gears);
        if (next != gear_)
        {
            // A revved start uses the same wheelspin as first in the automatic.
            // Any other gear change couples the new ratio to the moving wheels.
            launch_ = gear_ == 0 && next == 1 && accelerate && rpm_ > kLaunchRpm * car_.grip &&
                      speed_ < kLaunchSpeed;
            gear_ = next;
        }
    }

    // The launch ends when its speed is reached, the revs are down or Accelerate is let go [6.2].
    if (launch_ && (!accelerate || speed_ >= kLaunchSpeed || rpm_ <= kLaunchRpm * car_.grip)) launch_ = false;

    // Power is cut and the steering is lazier while the car is out of shape or launching [6.3, 4].
    // The engine works with the throttle decided in the previous step; this step decides the
    // next one's [5].
    const bool loose = sliding_ || spinning_ || lock_ > 0.0f;
    const float engineThrottle = throttle_;
    throttle_ = loose || launch_ ? 0.0f : throttleIn;

    // Steering [4, 6.5]: the input times the speed-dependent lock is the target. A target (keys,
    // scripts, autopilot) is eased toward; an axis sets the angle directly while the car is in
    // shape and is eased toward like a target otherwise. A front corner in a wall stops the
    // steering toward that wall.
    const float input = in.steerAxis ? ClassicAxis(in.steer) : Clamp(in.steer, -1.0f, 1.0f);
    float target = input * kSteerFullScale * SteerLock(speed_);
    if (ground.blockLeft) target = std::max(target, 0.0f);
    if (ground.blockRight) target = std::min(target, 0.0f);
    if (in.steerAxis && !loose && !launch_) steer_ = target;
    else steer_ = Ease(steer_, target, launch_ ? kSteerBaseLaunch : (loose ? kSteerBaseLoose : kSteerBase), dt);
    if (ground.roughFront > 0 && ground.jitter != 0.0f)
    {
        // Rough ground under a front wheel shakes the steering [6.8]: the draw shrinks with speed
        // and the angle stays within the lock.
        const float lock = SteerLock(speed_);
        steer_ = Clamp(steer_ + ground.jitter * std::sqrt(std::max(0.0f, 1.0f - speed_ / car_.vmax)), -lock, lock);
    }
    if (ground.blockLeft) steer_ = std::max(steer_, 0.0f);
    if (ground.blockRight) steer_ = std::min(steer_, 0.0f);
    if (steer_ != 0.0f) turnSide_ = Sign(steer_);

    if (in.startHold)
    {
        // Before the start [6.1]: in neutral, standing; the engine revs toward the throttle.
        speed_ = moveSpeed_ = slide_ = slideVel_ = turnRate_ = load_ = grassLoad_ = body_ = bodyTarget_ = 0.0f;
        lock_ = lockYaw_ = wallYaw_ = launchYaw_ = knockX_ = knockZ_ = 0.0f;
        launch_ = sliding_ = spinning_ = brakeSpin_ = tumble_ = takeoff_ = levelFixed_ = false;
        jumpY_ = jumpV_ = jumpPitch_ = jumpRoll_ = pitchRate_ = rollRate_ = levelPitch_ = levelRoll_ = 0.0f;
        gear_ = 0;
        throttle_ = throttleIn;
        rpm_ = Ease(rpm_, throttleIn * car_.redline, kNeutralRevBase, dt);
        return;
    }

    if (launch_)
    {
        // Launch [6.2]: the wheels spin; the speed rises at a fixed rate up to the end speed, the
        // revs fall, and the steering swings the heading (in Move).
        speed_ = std::min(speed_ + kLaunchAccel * dt, std::max(speed_, kLaunchSpeed));
        rpm_ = std::max(0.0f, rpm_ - kLaunchRpmFall * dt);
    }
    else if (Engine(engineThrottle, accelerate, std::sin(ground.pitch), dt) / dt > kDecelLock * car_.grip)
    {
        // Engine and gearbox [6.1]; a sudden engine speed drop (over-revved in a low gear) locks
        // the wheels like the brakes.
        lock_ = 1.0f;
    }
    launchYaw_ = launch_ ? kLaunchSwing * steer_ : 0.0f;

    // Brakes [6.4]: none while the body is swung round; hard braking at speed locks the wheels, or
    // with a front wheel on rough ground spins the car [6.7].
    if (brake > 0.0f && std::fabs(body_) < kBrakeBodyGate)
    {
        // The automatic stop keeps slowing the car without pulling it into
        // the last turn. A lock already under way still unwinds below.
        if (!in.finishBrake && brake * speed_ > kBrakeLockSpeed * car_.grip && !spinning_)
        {
            if (ground.roughFront > 0)
            {
                // The body turns a full circle toward the latest turn (left before any, as the
                // original's sign for straight).
                spinning_ = brakeSpin_ = true;
                sliding_ = false;
                body_ += (turnSide_ != 0.0f ? turnSide_ : -1.0f) * 2.0f * kPi;
            }
            else
            {
                lock_ = std::max(lock_, brake);
            }
        }
        speed_ = std::max(0.0f, speed_ - brake * kBrakeDecel * car_.vmax * dt);
    }

    // Heading [6.5]: the bicycle about the rear axle, no tyre slip. Brake-lock yaw [6.6]: the
    // heading also turns into the latest turn while the lock lasts.
    turnRate_ = speed_ * std::tan(steer_) / geo_.wheelbase;
    const float lockTarget = lock_ > 0.0f ? turnSide_ * kLockYaw * lock_ * speed_ / car_.vmax : 0.0f;
    lockYaw_ = Ease(lockYaw_, lockTarget, kLockYawBase, dt);
    if (lock_ > 0.0f)
    {
        lock_ *= Decay(kLockDecayBase, dt);
        if (lock_ * speed_ < kLockEnd) lock_ = 0.0f;
    }

    Move(dt);
    const float knockDecay = Decay(kKnockBase, dt);
    knockX_ *= knockDecay;
    knockZ_ *= knockDecay;
    if (knockX_ * knockX_ + knockZ_ * knockZ_ < kKnockDrop * kKnockDrop) knockX_ = knockZ_ = 0.0f;
    wallYaw_ *= Decay(kWallYawBase, dt);

    // Grip limit [6.6]: the cornering load k v^2 yaw rate (= k v^3 / R) against the car's grip.
    // Both turn directions are treated alike (owner decision: the original applies the outward
    // slide and the slide spin to one steering sign only).
    // Rough ground adds 1000 per front and 600 per rear wheel on it, signed with the turn (a
    // straight car counts as turning left, the original's positive sign) [6.6, 6.8].
    grassLoad_ = (turnRate_ > 0.0f ? 1.0f : -1.0f) *
                 (kGrassLoadFront * float(ground.roughFront) + kGrassLoadRear * float(ground.roughRear));
    load_ = k * speed_ * speed_ * turnRate_ + grassLoad_;
    if (spinning_)
    {
        // Spin [6.7]: the drawn body turns a full circle and unwinds; the grip check waits and
        // the last slide carries on.
        const float left = std::fabs(body_) - kSpinUnwind * (std::fabs(body_) + kSpinUnwindBias) * dt;
        if (left <= 0.0f)
        {
            body_ = 0.0f;
            spinning_ = brakeSpin_ = false;
        }
        else
        {
            body_ = Sign(body_) * left;
        }
        moveSpeed_ = speed_;
        return;
    }
    const float limit = LoadLimit();
    sliding_ = lock_ <= 0.0f && std::fabs(load_) > limit;
    float slideTarget = 0.0f, driftTarget = 0.0f;
    if (sliding_)
    {
        slideTarget = kSlideTime * k * speed_ * turnRate_; // 0.2 s of the centripetal acceleration
        driftTarget = Sign(load_) * std::min(kDriftPerLoad * (std::fabs(load_) - limit), kDriftMax);
        if ((brake + 0.5f) * std::fabs(load_) > kSpinLoad * car_.grip)
        {
            spinning_ = true;
            body_ += Sign(load_) * 2.0f * kPi;
            moveSpeed_ = speed_;
            return;
        }
    }
    else if (lock_ > 0.0f)
    {
        // Brake-lock body angle [feel 6.6]: the drawn body follows this step's lock yaw toward the
        // lock's side (in proportion to the step, as in the original; exact at the fixed step).
        driftTarget = turnSide_ * kLockBody * lock_ * speed_ / car_.vmax * dt;
    }
    slide_ = Ease(slide_, slideTarget, kSlideBase, dt);
    if (std::fabs(slide_) < kSlideCutoff) slide_ = 0.0f;
    bodyTarget_ = driftTarget * lateralScale_;
    body_ = EaseBody(body_, bodyTarget_, Decay(kBodyBase, dt));
    moveSpeed_ = speed_;
}

float ClassicCore::WallImpact(float pushX, float pushZ, float obliqueness)
{
    x_ += pushX;
    z_ += pushZ;
    const float s = Clamp(obliqueness, 0.0f, 1.0f);
    speed_ *= 1.0f - kWallSpeedLoss * s;
    return s;
}

void ClassicCore::HitWall(float pushX, float pushZ, float obliqueness, int frontSide)
{
    const float impact = speed_;
    const float s = WallImpact(pushX, pushZ, obliqueness);
    const float len = std::sqrt(pushX * pushX + pushZ * pushZ);
    if (len > 1e-6f)
    {
        const float knock = std::min(kKnockGain * impact * s * s * s * s + kKnockMin, kKnockMax);
        knockX_ = pushX / len * knock;
        knockZ_ = pushZ / len * knock;
    }
    // Away from the side that hit: a right front corner turns the nose left.
    wallYaw_ = -kWallYaw * s * float(frontSide);
    // The slide is ended but its speed is not cleared: it fades with its usual base and keeps
    // carrying the car outward (measured on the original: through every wall contact of a sliding
    // car the slide speed falls by 0.90 per 1/50 s, so the car meets the wall again; c6).
    sliding_ = false;
    lock_ = 0.0f;
    if (!spinning_) body_ = 0.0f;
}

void ClassicCore::Push(float pushX, float pushZ)
{
    x_ += pushX;
    z_ += pushZ;
}

void ClassicCore::PropHit(float keep)
{
    speed_ *= std::max(0.0f, std::min(1.0f, keep));
}

void ClassicCore::Turn(float dyaw)
{
    yaw_ = WrapAngle(yaw_ + dyaw);
}

void ClassicCore::Crash(float pushX, float pushZ, float trackYaw, float obliqueness)
{
    WallImpact(pushX, pushZ, obliqueness);
    yaw_ = WrapAngle(trackYaw);
    slide_ = slideVel_ = body_ = bodyTarget_ = 0.0f;
    lock_ = lockYaw_ = wallYaw_ = launchYaw_ = turnRate_ = 0.0f;
    sliding_ = spinning_ = brakeSpin_ = launch_ = false;
    tumble_ = takeoff_ = true;
    jumpY_ = jumpPitch_ = jumpRoll_ = 0.0f;
    jumpV_ = kJumpSpeed;
    pitchRate_ = rollRate_ = kTumbleTurn;
    landings_ = 0;
    levelFixed_ = false;
    levelPitch_ = levelRoll_ = 0.0f;
}

float ClassicCore::TumbleTimeToLand() const
{
    if (!tumble_) return 0.0f;
    const float y = std::max(0.0f, jumpY_);
    return (jumpV_ + std::sqrt(jumpV_ * jumpV_ + 2.0f * kJumpGravity * y)) / kJumpGravity;
}

// c7: over the last kTumbleLevelTime of a flight the drawn angle eases (smoothstep of the time
// left) from the physical turn to the level orientation fixed when the easing began, and is level
// for the last kTumbleLevelLead, so it is level when the body meets the road (the core snaps
// level at that moment).
float ClassicCore::DrawnTumbleAngle(float angle, float level) const
{
    if (!tumble_ || !levelFixed_) return angle;
    const float u = Clamp((TumbleTimeToLand() - kTumbleLevelLead) / (kTumbleLevelTime - kTumbleLevelLead), 0.0f, 1.0f);
    return level + (angle - level) * u * u * (3.0f - 2.0f * u);
}

// The drawn body's flight in a tumble: the height over the step exactly for the constant gravity;
// the turn rates fade; each landing sets the body level, bounces it and wobbles it.
void ClassicCore::Tumble(float dt)
{
    jumpY_ += (jumpV_ - 0.5f * kJumpGravity * dt) * dt;
    jumpV_ -= kJumpGravity * dt;
    const float fade = Decay(kTumbleTurnBase, dt);
    pitchRate_ *= fade;
    rollRate_ *= fade;
    jumpPitch_ += pitchRate_ * dt;
    jumpRoll_ += rollRate_ * dt;
    if (jumpY_ > kLanded)
    {
        if (!levelFixed_ && TumbleTimeToLand() <= kTumbleLevelTime)
        {
            // The drawn turn eases to the nearest whole number of turns from here on (c7).
            levelFixed_ = true;
            levelPitch_ = 2.0f * kPi * std::round(jumpPitch_ / (2.0f * kPi));
            levelRoll_ = 2.0f * kPi * std::round(jumpRoll_ / (2.0f * kPi));
        }
        return;
    }
    ++landings_;
    levelFixed_ = false;
    levelPitch_ = levelRoll_ = 0.0f;
    jumpY_ = jumpPitch_ = jumpRoll_ = 0.0f;
    jumpV_ = -jumpV_ * kJumpBounce;
    pitchRate_ = kLandPitch;
    rollRate_ = (landings_ % 2 ? -1.0f : 1.0f) * kLandRoll;
    if (landings_ >= kTumbleLandings)
    {
        tumble_ = false;
        jumpV_ = pitchRate_ = rollRate_ = 0.0f;
    }
}

void ClassicCore::CarContact(float pushX, float pushZ, bool response, float dirX, float dirZ, int side, float dt)
{
    x_ += pushX;
    z_ += pushZ;
    if (!response) return;
    const float knock = kCarKnock * speed_;
    knockX_ = dirX * knock;
    knockZ_ = dirZ * knock;
    wallYaw_ = float(side) * kCarYaw * speed_; // decays with the wall's base
    speed_ *= Decay(kCarSpeedBase, dt);
}

void ClassicCore::Contact(const XMFLOAT3& push, const XMFLOAT3& dv, float dYawRate)
{
    x_ += push.x;
    z_ += push.z;
    const float fx = std::sin(yaw_), fz = std::cos(yaw_);
    const float along = dv.x * fx + dv.z * fz;
    speed_ = std::max(0.0f, speed_ + along);
    knockX_ += dv.x - along * fx;
    knockZ_ += dv.z - along * fz;
    wallYaw_ += dYawRate;
}

// ---- On the track ---------------------------------------------------------------------------

ClassicDrivingModel::ClassicDrivingModel(const RoadModel& road, const ClassicCarSpec& car, const ClassicGeometry& geometry,
                                         std::vector<ClassicZone> zones, const ClassicTrackArea* area)
    : road_(road), area_(area && !area->Empty() ? area : nullptr), geo_(geometry), core_(car, geometry),
      zones_(std::move(zones)), inside_(zones_.size(), 0)
{
}

int ClassicDrivingModel::MarkerInside() const
{
    return zone_ >= 0 && size_t(zone_) < inside_.size() && inside_[size_t(zone_)] ? zone_ : -1;
}

ClassicCircles ClassicDrivingModel::Circles() const
{
    return ClassicAxleCircles(core_.X(), core_.Z(), core_.Yaw(), geo_.frontAxle, geo_.rearAxle);
}

void ClassicDrivingModel::CarContact(float pushX, float pushZ, bool response, float dirX, float dirZ, int side)
{
    core_.CarContact(pushX, pushZ, response, dirX, dirZ, side, kStep);
}

void ClassicDrivingModel::Reset(const XMFLOAT3& pos, const XMFLOAT3& fwd, float speed)
{
    shifts_.clear();
    const uint32_t hits = cur_.st.wallHits;
    cur_.st = DriveState{};
    cur_.st.wallHits = hits;
    cur_.st.pos = pos;
    groundY_ = pos.y;
    groundX_ = pos.x;
    groundZ_ = pos.z;
    core_.Reset(pos.x, pos.z, std::atan2(fwd.x, fwd.z), speed);
    // The current stretch's slide factor stays (the original keeps it across a reset); the
    // marker the car stands in counts as entered again.
    std::fill(inside_.begin(), inside_.end(), uint8_t(0));
    ground_.pitch = ground_.roll = 0.0f;
    ground_.blockLeft = ground_.blockRight = false;
    ground_.roughFront = ground_.roughRear = 0;
    ground_.jitter = 0.0f;
    rough_ = 0;
    wheelYValid_ = false;
    inWall_ = false;
    sHint_ = -1.0f;
    up_ = XMFLOAT3(0, 1, 0);
    EnterZones();
    Settle(0.0f, true);
    // The fixed step starts again from here: nothing to interpolate, nothing pending.
    prev_ = cur_;
    acc_ = 0.0;
    ++resets_;
    Publish();
}

void ClassicDrivingModel::StartRace()
{
    if (zones_.empty()) return;
    zone_ = 0;
    ground_.slideFactor = zones_[0].k;
    tunnel_ = zones_[0].tunnel;
}

// A contact moves the car at once: the core and both steps the pose is interpolated between.
void ClassicDrivingModel::ApplyContact(const XMFLOAT3& push, const XMFLOAT3& dv, float dYawRate)
{
    core_.Contact(push, dv, dYawRate);
    for (Snapshot* s : {&prev_, &cur_})
    {
        s->st.pos.x += push.x;
        s->st.pos.z += push.z;
        s->view.x += push.x;
        s->view.z += push.z;
    }
    cur_.st.vel.x = core_.VelocityX();
    cur_.st.vel.z = core_.VelocityZ();
    cur_.st.speed = core_.Speed();
    Publish();
}

// Fixed step [3, feel 9]: the original updates at most 50 times a second and expresses every
// easing per 1/50 s, and some of its rules act per update; stepping the core at exactly 1/50 s
// reproduces them at any frame rate. The time given accumulates; each 1/50 s step reads the
// latest input (the controls of the frame it falls in). The race clock is not touched.
void ClassicDrivingModel::Step(const DriveInput& in, float dt)
{
    if (!(dt > 0.0f)) return;
    acc_ += double(dt);
    // A tolerance keeps float frame times (e.g. 1/120 s) from losing a step to rounding.
    while (acc_ >= double(kStep) - 1e-7)
    {
        acc_ = std::max(0.0, acc_ - double(kStep));
        Tick(in);
    }
    Publish();
}

void ClassicDrivingModel::Tick(const DriveInput& given)
{
    const DriveInput in = inputHook ? inputHook(given) : given; // tests: the test driver's keys
    prev_ = cur_;
    if (in.startHold) shifts_.clear();
    const int shift = shifts_.empty() ? 0 : shifts_.front();
    if (shift) shifts_.pop_front();
    core_.Step(in, ground_, kStep, shift);
    EnterZones();
    Walls();
    if (contactHook) contactHook(kStep); // other cars [5, 6.11]
    // A car contact may have moved the car into a drawn wall: out again, position only (c7).
    float pushX = 0.0f, pushZ = 0.0f, lineX = 0.0f, lineZ = 1.0f;
    uint8_t corners = 0;
    if (DrawnWallPush(0.0f, 0.0f, pushX, pushZ, lineX, lineZ, corners)) core_.Push(pushX, pushZ);
    Settle(kStep, false);
    ++steps_;
    if (onStep) onStep(cur_.view);
}

// The state the race sees: between the last two steps by the time already elapsed of the next.
void ClassicDrivingModel::Publish()
{
    const float t = Clamp(StepFraction(), 0.0f, 1.0f);
    const DriveState& a = prev_.st;
    const DriveState& b = cur_.st;
    auto lerp = [t](float x, float y) { return x + (y - x) * t; };
    st_ = b;
    st_.pos = XMFLOAT3(lerp(a.pos.x, b.pos.x), lerp(a.pos.y, b.pos.y), lerp(a.pos.z, b.pos.z));
    XMStoreFloat4(&st_.rot, XMQuaternionNormalize(XMQuaternionSlerp(XMLoadFloat4(&a.rot), XMLoadFloat4(&b.rot), t)));
    st_.speed = lerp(a.speed, b.speed);
    st_.steer = lerp(a.steer, b.steer);
    st_.d = lerp(a.d, b.d);
    // Along the line, across the lap's end.
    const float len = road_.Line().Length();
    float ds = b.s - a.s;
    if (len > 0.0f && ds > 0.5f * len) ds -= len;
    if (len > 0.0f && ds < -0.5f * len) ds += len;
    float s = a.s + ds * t;
    if (len > 0.0f && s < 0.0f) s += len;
    if (len > 0.0f && s >= len) s -= len;
    st_.s = s;
}

// Slide-factor markers [1.1, 5, feel 6.4]: entering a marker's radius makes it the current one and
// sets the stretch's slide factor until another marker is entered. Only the markers next to the
// current one (current - 1 .. current + 1, wrapping) are tested; the race start makes marker 0
// current (StartRace). Before any race start every marker is tested and the factor is 0.
void ClassicDrivingModel::EnterZones()
{
    const int n = int(zones_.size());
    int entered = -1;
    float best = 1e30f;
    for (int i = 0; i < n; ++i)
    {
        const ClassicZone& z = zones_[size_t(i)];
        const float dx = core_.X() - z.x, dz = core_.Z() - z.z;
        const float d2 = dx * dx + dz * dz;
        const bool in = d2 <= z.radius * z.radius;
        const int gap = zone_ < 0 ? 0 : std::min((i - zone_ + n) % n, (zone_ - i + n) % n);
        if (in && !inside_[size_t(i)] && gap <= 1 && d2 < best)
        {
            best = d2;
            entered = i;
        }
        inside_[size_t(i)] = in ? 1 : 0;
    }
    if (entered < 0) return;
    zone_ = entered;
    ground_.slideFactor = zones_[size_t(entered)].k;
    tunnel_ = zones_[size_t(entered)].tunnel;
}

// The drawn box seen from above (c7). In a tumble its eight corners turned about the box's centre
// give the plan extents; the height is the highest corner over the road plane with the jump.
ClassicDrawnBox ClassicDrivingModel::PlanBox() const
{
    ClassicDrawnBox b = drawn_;
    if (!b.Valid() || !core_.Tumbling()) return b;
    const XMVECTOR turn = TumbleTurn();
    const XMVECTOR c = XMVectorSet(b.x, 0.5f * b.height, b.z, 0.0f);
    float x0 = 1e9f, x1 = -1e9f, z0 = 1e9f, z1 = -1e9f, y1 = -1e9f;
    for (int i = 0; i < 8; ++i)
    {
        const XMVECTOR p = XMVectorSet(b.x + ((i & 1) ? b.halfW : -b.halfW), (i & 2) ? b.height : 0.0f,
                                       b.z + ((i & 4) ? b.halfL : -b.halfL), 0.0f);
        XMFLOAT3 r;
        XMStoreFloat3(&r, XMVector3Rotate(p - c, turn) + c);
        x0 = std::min(x0, r.x), x1 = std::max(x1, r.x);
        z0 = std::min(z0, r.z), z1 = std::max(z1, r.z);
        y1 = std::max(y1, r.y);
    }
    // The pose shown between the steps turns on an arc: its corners reach that much farther.
    const float sag = TurnSagitta(turn);
    b.x = 0.5f * (x0 + x1);
    b.halfW = 0.5f * (x1 - x0) + sag;
    b.z = 0.5f * (z0 + z1);
    b.halfL = 0.5f * (z1 - z0) + sag;
    b.height = std::max(kWallClearance + 0.01f, y1 + core_.TumbleHeight());
    return b;
}

// Scaled down (under a roof), an angle is taken as seen (whole turns off, -pi..pi: the same rotation)
// and fades to level as it nears half a turn, where the angle seen jumps from +pi to -pi: the scaled
// turn goes through that continuously. Scale 1: the drawn angles as they are.
XMVECTOR ClassicDrivingModel::TumbleTurn(float scale) const
{
    auto seen = [scale](float angle) {
        if (scale >= 1.0f) return angle;
        const float a = WrapAngle(angle);
        return scale * a * Clamp((kPi - std::fabs(a)) / (0.5f * kPi), 0.0f, 1.0f);
    };
    return XMQuaternionMultiply(XMQuaternionRotationAxis(XMVectorSet(1, 0, 0, 0), seen(core_.TumbleDrawnPitch())),
                                XMQuaternionRotationAxis(XMVectorSet(0, 0, 1, 0), seen(core_.TumbleDrawnRoll())));
}

float ClassicDrivingModel::TurnSagitta(FXMVECTOR turn) const
{
    if (!drawn_.Valid()) return 0.0f;
    const float c = std::min(1.0f, std::fabs(XMVectorGetX(XMQuaternionDot(turn, XMLoadFloat4(&lastTurn_)))));
    const float half = std::acos(c); // half the angle turned
    // The pose shown turns about the chassis origin: the farthest corner from it.
    const float x = std::fabs(drawn_.x) + drawn_.halfW, z = std::fabs(drawn_.z) + drawn_.halfL;
    const float r = std::sqrt(x * x + z * z + drawn_.height * drawn_.height);
    return r * (1.0f - std::cos(half));
}

float ClassicDrivingModel::GroundUnder(float x, float z, float yNear) const
{
    float y = 0.0f;
    if (drawnSurface && drawnSurface(x, z, yNear, y)) return y;
    if (area_ && area_->Height(x, z, yNear, y)) return y;
    const float ny = std::max(0.5f, up_.y);
    return groundY_ - (up_.x * (x - groundX_) + up_.z * (z - groundZ_)) / ny;
}

ClassicWallBox ClassicDrivingModel::DrawnBoxAt(float x, float z) const
{
    ClassicWallBox q;
    const ClassicDrawnBox b = PlanBox();
    // On the road plane of the last step (level in a tumble: the plan extents), turned with the
    // drawn body.
    const XMVECTOR up = core_.Tumbling() ? XMVectorSet(0, 1, 0, 0) : XMVector3Normalize(XMLoadFloat3(&up_));
    const float yaw = core_.BodyYaw();
    const XMVECTOR flat = XMVectorSet(std::sin(yaw), 0.0f, std::cos(yaw), 0.0f);
    const XMVECTOR fwd = XMVector3Normalize(flat - up * XMVector3Dot(flat, up));
    const XMVECTOR right = XMVector3Cross(up, fwd);
    const float ny = std::max(0.5f, up_.y);
    const float y = groundY_ - (up_.x * (x - groundX_) + up_.z * (z - groundZ_)) / ny;
    XMStoreFloat3(&q.base, XMVectorSet(x, y, z, 0.0f) + right * b.x + fwd * b.z);
    XMStoreFloat3(&q.right, right);
    XMStoreFloat3(&q.up, up);
    XMStoreFloat3(&q.fwd, fwd);
    q.halfW = b.halfW + kDrawnSkin;
    q.halfL = b.halfL + kDrawnSkin;
    q.clearance = kWallClearance;
    q.height = b.height;
    return q;
}

// The remaster's drawn walls against the drawn box (c7): the deepest face pushes the box out along
// its push direction (horizontal part) by its depth and 2 mm (as the engine's contact pass), again
// at the moved place, up to six rounds. The first contact names the wall's direction (across its
// push) and the box's corners in it (those within its depth of the deepest one along the push).
bool ClassicDrivingModel::DrawnWallPush(float dx, float dz, float& pushX, float& pushZ, float& lineX, float& lineZ,
                                        uint8_t& corners, ClassicWallHit* first) const
{
    pushX = pushZ = 0.0f;
    corners = 0;
    if (!drawnWalls || !drawn_.Valid()) return false;
    bool any = false;
    for (int round = 0; round < 6; ++round)
    {
        const ClassicWallBox q = DrawnBoxAt(core_.X() + dx + pushX, core_.Z() + dz + pushZ);
        ClassicWallHit h;
        if (!drawnWalls(q, h)) break;
        const float l = std::sqrt(h.dir.x * h.dir.x + h.dir.z * h.dir.z);
        if (l < 0.3f || !(h.depth > 0.0f)) break; // a face over or under the box: no push across the road
        const float nx = h.dir.x / l, nz = h.dir.z / l;
        if (!any)
        {
            if (first) *first = h;
            // Met across the path at the side of the box (a post, a strut, the end of a structure
            // clipped by a front or rear corner): pushed sideways past it, as the original's wall
            // lines push a probe across themselves, when a sideways move of at most kDeflect clears
            // every drawn wall there; the wall then runs along the box (a glancing contact).
            const float across = h.point.x - q.base.x, acrossZ = h.point.z - q.base.z;
            const float lateral = across * q.right.x + acrossZ * q.right.z;
            const float sideways = nx * q.right.x + nz * q.right.z;
            if (round == 0 && std::fabs(sideways) < 0.5f && std::fabs(lateral) > q.halfW - kDeflect)
            {
                const float away = lateral > 0.0f ? -1.0f : 1.0f; // from the contact's side
                auto clear = [&](float shift) {
                    ClassicWallHit probe;
                    return !drawnWalls(DrawnBoxAt(core_.X() + dx + q.right.x * away * shift, core_.Z() + dz + q.right.z * away * shift),
                                       probe);
                };
                if (clear(kDeflect))
                {
                    float lo = 0.0f, hi = kDeflect;
                    for (int i = 0; i < 12; ++i)
                    {
                        const float mid = 0.5f * (lo + hi);
                        (clear(mid) ? hi : lo) = mid;
                    }
                    const float shift = hi + 0.002f;
                    pushX = q.right.x * away * shift;
                    pushZ = q.right.z * away * shift;
                    const float fl = std::sqrt(q.fwd.x * q.fwd.x + q.fwd.z * q.fwd.z);
                    lineX = q.fwd.x / std::max(1e-6f, fl);
                    lineZ = q.fwd.z / std::max(1e-6f, fl);
                    const bool front = (across * q.fwd.x + acrossZ * q.fwd.z) >= 0.0f;
                    corners = uint8_t(1u << ((front ? 0 : 2) + (lateral > 0.0f ? 1 : 0)));
                    return true;
                }
            }
            any = true;
            lineX = -nz;
            lineZ = nx;
            // The corners in the wall: those reaching within the depth of the deepest one towards
            // it (FL, FR, RL, RR), as the original's probes find themselves in a wall.
            float reach[4], deepest = -1e30f;
            for (int i = 0; i < 4; ++i)
            {
                const float sx = (i & 1) ? q.halfW : -q.halfW, sz = (i & 2) ? -q.halfL : q.halfL;
                const float cx = q.base.x + q.right.x * sx + q.fwd.x * sz, cz = q.base.z + q.right.z * sx + q.fwd.z * sz;
                reach[i] = -(cx * nx + cz * nz);
                deepest = std::max(deepest, reach[i]);
            }
            for (int i = 0; i < 4; ++i)
                if (reach[i] >= deepest - h.depth - 1e-4f) corners |= uint8_t(1u << i);
        }
        const float move = h.depth + 0.002f;
        pushX += nx * move;
        pushZ += nz * move;
    }
    return any;
}

bool ClassicDrivingModel::DrawnWallSweep(float dx, float dz, float& pushX, float& pushZ, float& lineX, float& lineZ,
                                         uint8_t& corners, ClassicWallHit& first, bool* turnBack) const
{
    pushX = pushZ = 0.0f;
    corners = 0;
    if (turnBack) *turnBack = false;
    if (!drawnWalls || !drawn_.Valid()) return false;
    // The last step's place relative to the core now (moved with the core by contacts and resets).
    const float backX = prev_.view.x - (core_.X() + dx), backZ = prev_.view.z - (core_.Z() + dz);
    const float len = std::sqrt(backX * backX + backZ * backZ);
    const int parts = std::max(1, std::min(16, int(std::ceil(len / kSweepStep))));
    bool any = false;
    for (int k = 1; k <= parts; ++k)
    {
        const float back = 1.0f - float(k) / float(parts); // share of the path still ahead
        const float atX = dx + backX * back + pushX, atZ = dz + backZ * back + pushZ;
        float px = 0.0f, pz = 0.0f, lx = 0.0f, lz = 1.0f;
        uint8_t c = 0;
        if (!DrawnWallPush(atX, atZ, px, pz, lx, lz, c, any ? nullptr : &first)) continue;
        // Still in a wall after the pushes: a gap narrower than the box (a pole on one side, a
        // sign leaning over the road on the other). The car stops at the last clear place on its
        // path, met head-on (the wall across the path; no front corner named, so the driver can
        // steer out).
        ClassicWallHit still;
        if (drawnWalls(DrawnBoxAt(core_.X() + atX + px, core_.Z() + atZ + pz), still))
        {
            const float lastBack = 1.0f - float(k - 1) / float(parts); // the last part's place
            pushX += backX * lastBack;
            pushZ += backZ * lastBack;
            // Not clear there either with this step's heading: the turn reaches into the wall
            // (wedged between two walls and turned by a yaw kick or the steering).
            ClassicWallHit turned;
            if (turnBack && drawnWalls(DrawnBoxAt(core_.X() + dx + pushX, core_.Z() + dz + pushZ), turned))
                *turnBack = true;
            if (!any && len > 1e-4f)
            {
                lineX = backZ / len;
                lineZ = -backX / len;
                corners = 0;
            }
            return true;
        }
        if (!any)
        {
            any = true;
            lineX = lx;
            lineZ = lz;
            corners = c;
        }
        pushX += px;
        pushZ += pz;
    }
    return any;
}

// Walls [6.10, feel 6.5]: four corner probes, scaled by |cos roll| across and |cos pitch| along. In
// the original they sit beside the wheels, ahead of the front axle and behind the rear axle, turned
// by the heading; with the drawn box (c7) at its corners, turned with the drawn body. A probe off
// the drivable area is in a wall and is pushed back (ClassicTrackArea::PushOut). Then the drawn box
// against the remaster's drawn walls along the step's path (DrawnWallSweep). The car moves by both pushes and takes the
// impact response against the wall line of the larger one; a front corner in a wall stops the
// steering toward it. Without an area and drawn walls there are no walls.
void ClassicDrivingModel::Walls()
{
    wall_ = WallContact{};
    ground_.blockLeft = ground_.blockRight = false;
    if (!area_ && !(drawnWalls && drawn_.Valid()))
    {
        inWall_ = false;
        return;
    }
    const float yaw = core_.Yaw();
    const float fx = std::sin(yaw), fz = std::cos(yaw), rx = fz, rz = -fx;
    bool hit[4] = {};
    ClassicTrackArea::Push best;
    float bestLen = 0.0f;
    float cornerX = 0.0f, cornerZ = 0.0f;
    if (area_)
    {
        const float along = std::fabs(std::cos(ground_.pitch)), across = std::fabs(std::cos(ground_.roll));
        float probeZ[4], probeX[4]; // FL FR RL RR
        float px0 = fx, pz0 = fz, pxr = rx, pzr = rz; // the probes' axes: forward, right
        const ClassicDrawnBox b = PlanBox();
        if (b.Valid())
        {
            const float byaw = core_.BodyYaw();
            px0 = std::sin(byaw), pz0 = std::cos(byaw), pxr = pz0, pzr = -px0;
            const float ahead = (b.z + b.halfL) * along, behind = (b.z - b.halfL) * along;
            const float left = (b.x - b.halfW) * across, right = (b.x + b.halfW) * across;
            probeZ[0] = probeZ[1] = ahead;
            probeZ[2] = probeZ[3] = behind;
            probeX[0] = probeX[2] = left;
            probeX[1] = probeX[3] = right;
        }
        else
        {
            const float ahead = (geo_.frontAxle + kProbeAhead) * along, behind = (geo_.rearAxle - kProbeBehind) * along;
            const float side = geo_.halfTrack * across;
            probeZ[0] = probeZ[1] = ahead;
            probeZ[2] = probeZ[3] = behind;
            probeX[0] = probeX[2] = -side;
            probeX[1] = probeX[3] = side;
        }
        for (int i = 0; i < 4; ++i)
        {
            const float px = core_.X() + px0 * probeZ[i] + pxr * probeX[i], pz = core_.Z() + pz0 * probeZ[i] + pzr * probeX[i];
            if (area_->At(px, pz) != ClassicSurface::Off) continue;
            const ClassicTrackArea::Push push = area_->PushOut(px, pz);
            if (!push.found) continue;
            hit[i] = true;
            const float len = std::sqrt(push.x * push.x + push.z * push.z);
            if (len > bestLen)
            {
                bestLen = len;
                best = push;
                cornerX = px;
                cornerZ = pz;
            }
        }
    }
    // The drawn walls at the place the wall lines leave the car.
    float drawnX = 0.0f, drawnZ = 0.0f, drawnLineX = 0.0f, drawnLineZ = 1.0f;
    uint8_t drawnCorners = 0;
    bool turnBack = false;
    ClassicWallHit first;
    bool drawnHit = DrawnWallSweep(bestLen > 0.0f ? best.x : 0.0f, bestLen > 0.0f ? best.z : 0.0f, drawnX, drawnZ,
                                   drawnLineX, drawnLineZ, drawnCorners, first, &turnBack);
    if (turnBack)
    {
        // Turned into a wall where no push clears it (wedged between two of them, turned by a yaw
        // kick or the steering): the heading keeps the last step's, and the step's path is swept again.
        core_.Turn(WrapAngle(prev_.view.heading - core_.Yaw()));
        drawnHit = DrawnWallSweep(bestLen > 0.0f ? best.x : 0.0f, bestLen > 0.0f ? best.z : 0.0f, drawnX, drawnZ, drawnLineX,
                                  drawnLineZ, drawnCorners, first);
    }
    uint8_t corners = drawnCorners;
    for (int i = 0; i < 4; ++i)
        if (hit[i]) corners |= uint8_t(1u << i);
    ground_.blockLeft = (corners & 1) != 0;
    ground_.blockRight = (corners & 2) != 0;
    if (bestLen <= 0.0f && !drawnHit)
    {
        inWall_ = false;
        return;
    }
    const float pushX = (bestLen > 0.0f ? best.x : 0.0f) + drawnX, pushZ = (bestLen > 0.0f ? best.z : 0.0f) + drawnZ;
    float lineX = best.lineX, lineZ = best.lineZ;
    if (drawnHit && std::sqrt(drawnX * drawnX + drawnZ * drawnZ) > bestLen)
    {
        lineX = drawnLineX;
        lineZ = drawnLineZ;
    }
    const float pushLen = std::sqrt(pushX * pushX + pushZ * pushZ);
    wall_.corners = corners;
    wall_.hit = true;
    wall_.side = pushX * rx + pushZ * rz > 0.0f ? -1 : 1; // pushed to the right: the wall is on the left
    wall_.push = pushLen;
    const float before = core_.Speed();
    wall_.speedBefore = before;
    if (core_.Tumbling())
    {
        // A tumbling car is only moved back out of the wall: no response, no new crash [feel 6.2].
        core_.Push(pushX, pushZ);
        wall_.tumbling = true;
        wall_.speedAfter = core_.Speed();
        inWall_ = true;
        return;
    }
    // Keep the actual first face, even when later probes clear the box. A course line with no
    // drawn contact uses the crossing corner projected onto the line at bumper height.
    if (drawnHit)
    {
        wall_.point = first.point;
        wall_.normal = first.dir;
    }
    else
    {
        const float nx = best.x / bestLen, nz = best.z / bestLen;
        const float x = cornerX - best.depth * nx, z = cornerZ - best.depth * nz;
        const float y = groundY_ - (up_.x * (x - groundX_) + up_.z * (z - groundZ_)) / std::max(0.5f, up_.y);
        wall_.point = {x, y + 0.4f, z};
        wall_.normal = {nx, 0.0f, nz};
    }
    const auto normalSpeed = [&]() { return core_.VelocityX() * wall_.normal.x + core_.VelocityZ() * wall_.normal.z; };
    const float incoming = normalSpeed();
    wall_.closing = std::max(0.0f, -incoming);
    const float nx = wall_.normal.x, nz = wall_.normal.z;
    wall_.slideSpeed = std::fabs(core_.VelocityX() * nz - core_.VelocityZ() * nx) / std::sqrt(nx * nx + nz * nz);
    const float obliqueness = std::fabs(fx * lineZ - fz * lineX); // |sin| heading vs the wall line
    // The crash condition [6.10]: speed x misalignment with the track direction (0..1 for 0..90 deg,
    // either way along the road) over 0.3 vmax, not in a tunnel. The track direction is the nearest
    // road-direction point's (the original's track direction); without them, the engine's line.
    float trackYaw = yaw;
    bool known = area_ && area_->Direction(core_.X(), core_.Z(), trackYaw);
    const LineFrame& line = road_.Line();
    if (!known && line.Length() > 0.0f)
    {
        const LineFrame::Projection pr = line.Project(XMFLOAT3(core_.X(), groundY_, core_.Z()), sHint_, 30.0f);
        const LineFrame::Sample ls = line.At(pr.s);
        trackYaw = std::atan2(ls.fwd.x, ls.fwd.z);
        known = true;
    }
    if (known)
    {
        float off = std::fabs(WrapAngle(yaw - trackYaw));
        if (off > 0.5f * kPi) off = kPi - off;
        wall_.misalignment = off / (0.5f * kPi);
        wall_.crash = !tunnel_ && before * wall_.misalignment > kCrashSpeed * core_.Car().vmax;
    }
    // Both take the wall's push and speed loss. A crash then tumbles instead of
    // kicking the car away from the wall and turning its nose.
    if (wall_.crash) core_.Crash(pushX, pushZ, trackYaw, obliqueness);
    else core_.HitWall(pushX, pushZ, obliqueness, int((corners & 2) != 0) - int((corners & 1) != 0));
    wall_.impulse = std::max(0.0f, normalSpeed() - incoming);
    wall_.counted = !inWall_ && before > 0.5f;
    wall_.obliqueness = obliqueness;
    wall_.speedAfter = core_.Speed();
    if (wall_.counted) ++cur_.st.wallHits;
    inWall_ = true;
}

// The crash tumble's drawn pose (c7) [feel 6.2]: the tumble turns the drawn body about its own
// right and forward axes, drawn about the drawn box's centre (not the chassis origin on the road),
// the turn eased level before each touchdown (ClassicCore::DrawnTumbleAngle). From the jump's
// height the pose moves up or down as needed so that every corner of the turned box is on or above
// the drawn road under it and below what is above it (a roof, a bridge, an overhang), both also on
// the arc the pose shown turns along between this step and the last; where the turned box does not
// fit there, the turn is scaled down as far as needed (to level: then the road wins).
void ClassicDrivingModel::TumblePose(FXMVECTOR road, float yc, XMFLOAT3& pos, XMFLOAT4& rot)
{
    constexpr float kRoofGap = 0.02f;     // kept under a roof (m)
    constexpr float kRoofFrom = 0.5f;     // a face at least this far over the road can be a roof (m)
    constexpr float kRoofReach = 8.0f;    // and is looked for up to this far over it (m)
    const XMVECTOR c = XMVectorSet(drawn_.x, 0.5f * drawn_.height, drawn_.z, 0.0f);
    const XMVECTOR centre = XMLoadFloat3(&pos) + XMVector3Rotate(c, road); // at the jump's height, as if level
    auto attempt = [&](float scale, XMVECTOR& p, XMVECTOR& turned) {
        const XMVECTOR turn = TumbleTurn(scale);
        turned = XMQuaternionMultiply(turn, road);
        p = centre - XMVector3Rotate(c, turned);
        const float sag = TurnSagitta(turn);
        float lo = -1e30f, hi = 1e30f; // the move up the road needs (at least) and a roof allows (at most)
        for (int i = 0; i < 8; ++i)
        {
            const XMVECTOR corner = XMVectorSet(drawn_.x + ((i & 1) ? drawn_.halfW : -drawn_.halfW),
                                                (i & 2) ? drawn_.height : 0.0f,
                                                drawn_.z + ((i & 4) ? drawn_.halfL : -drawn_.halfL), 0.0f);
            XMFLOAT3 w;
            XMStoreFloat3(&w, p + XMVector3Rotate(corner, turned));
            const float g = GroundUnder(w.x, w.z, yc);
            lo = std::max(lo, g + sag - w.y);
            float roof = 0.0f;
            if (drawnCeiling && drawnCeiling(w.x, w.z, g + kRoofFrom, g + kRoofReach, roof))
                hi = std::min(hi, roof - kRoofGap - sag - w.y);
        }
        p += XMVectorSet(0.0f, std::max(lo, std::min(0.0f, hi)), 0.0f, 0.0f);
        return lo <= hi;
    };
    XMVECTOR p, turned;
    float scale = 1.0f;
    if (!attempt(scale, p, turned))
    {
        float fits = 0.0f, tooMuch = 1.0f;
        for (int i = 0; i < 10; ++i)
        {
            const float mid = 0.5f * (fits + tooMuch);
            XMVECTOR pm, tm;
            (attempt(mid, pm, tm) ? fits : tooMuch) = mid;
        }
        scale = fits;
        attempt(scale, p, turned);
    }
    XMStoreFloat3(&pos, p);
    XMStoreFloat4(&rot, turned);
    XMStoreFloat4(&lastTurn_, TumbleTurn(scale));
}

// Height and tilt from the road under the four wheels (the drawn body, offset included); the
// slope along and across the heading goes to the engine and the slide. Writes the step's state.
void ClassicDrivingModel::Settle(float dt, bool snap)
{
    DriveState& st = cur_.st;
    const LineFrame& line = road_.Line();
    // The ground height of the last step (without a tumble's jump) as the hint for the road's layer.
    const float yRef = groundY_;
    const LineFrame::Projection pr = line.Project(XMFLOAT3(core_.X(), yRef, core_.Z()), sHint_, 30.0f);
    sHint_ = pr.s;
    const LineFrame::Sample ls = line.At(pr.s);
    const float bodyYaw = core_.BodyYaw();
    const float fx = std::sin(bodyYaw), fz = std::cos(bodyYaw), rx = fz, rz = -fx;
    const float px = core_.X(), pz = core_.Z();
    const float yTop = yRef + (snap ? 3.0f : 1.5f), yBottom = yRef - (snap ? 30.0f : 6.0f);
    // A wheel's ground: the original road face under it [6.9] (the drivable area's heights; the
    // remaster's kerbs and barriers at the edge of the original road are not ground); a wheel over
    // no road face keeps its last height, as the original's does. Without an area, or with no
    // height yet (a reset), the road model's surface.
    const bool keep = area_ && wheelYValid_ && !snap;
    auto contact = [&](float axle, float side, int wheel) {
        const float x = px + fx * axle + rx * side, z = pz + fz * axle + rz * side;
        float h = 0.0f;
        if (!(area_ && area_->Height(x, z, yRef, h)))
        {
            if (keep) return wheelY_[wheel];
            LineFrame::Projection q = pr;
            q.d = pr.d + (x - px) * ls.right.x + (z - pz) * ls.right.z;
            h = road_.SurfaceHeight(x, z, yTop, yBottom, q);
        }
        wheelY_[wheel] = h;
        return h;
    };
    const float fl = contact(geo_.frontAxle, -geo_.halfTrack, 0), fr = contact(geo_.frontAxle, geo_.halfTrack, 1);
    const float rl = contact(geo_.rearAxle, -geo_.halfTrack, 2), rr = contact(geo_.rearAxle, geo_.halfTrack, 3);
    wheelYValid_ = true;
    const float length = std::max(0.5f, geo_.frontAxle - geo_.rearAxle), width = std::max(0.5f, 2.0f * geo_.halfTrack);
    // Pose from four wheel heights: the reference height under the car and the road normal.
    auto pose = [&](float hfl, float hfr, float hrl, float hrr, float& y) {
        const float rise = 0.5f * (hfl + hfr - hrl - hrr), bank = 0.5f * (hfr + hrr - hfl - hrl);
        y = 0.5f * (hrl + hrr) - geo_.rearAxle * rise / length;
        const XMVECTOR f3 = XMVector3Normalize(XMVectorSet(fx * length, rise, fz * length, 0.0f));
        const XMVECTOR r3 = XMVector3Normalize(XMVectorSet(rx * width, bank, rz * width, 0.0f));
        XMVECTOR n = XMVector3Normalize(XMVector3Cross(f3, r3));
        if (XMVectorGetY(n) < 0.5f) n = XMVectorSet(0, 1, 0, 0);
        return n;
    };
    float ySmooth = 0.0f;
    XMStoreFloat3(&up_, pose(fl, fr, rl, rr, ySmooth));

    // Rough ground under the wheels (the drawn body places them [6.6]) [6.8]: the wheels on it for
    // the next step's load and jitter, and the jolt of the drawn body (up to 15 units per wheel).
    float jolt[4] = {};
    rough_ = 0;
    ground_.roughFront = ground_.roughRear = 0;
    ground_.jitter = 0.0f;
    if (area_)
    {
        const float wa[4] = {geo_.frontAxle, geo_.frontAxle, geo_.rearAxle, geo_.rearAxle};
        const float ws[4] = {-geo_.halfTrack, geo_.halfTrack, -geo_.halfTrack, geo_.halfTrack};
        for (int i = 0; i < 4; ++i)
        {
            const float x = px + fx * wa[i] + rx * ws[i], z = pz + fz * wa[i] + rz * ws[i];
            if (area_->At(x, z) != ClassicSurface::Rough) continue;
            rough_ |= uint8_t(1u << i);
            (i < 2 ? ground_.roughFront : ground_.roughRear) += 1;
            jolt[i] = snap ? 0.0f : ClassicRoughJolt(x, z, i);
        }
        if (ground_.roughFront > 0) ground_.jitter = ClassicRoughJitter(px, pz);
    }
    float yc = ySmooth;
    const XMVECTOR up = rough_ ? pose(fl + jolt[0], fr + jolt[1], rl + jolt[2], rr + jolt[3], yc) : XMLoadFloat3(&up_);

    // Slopes along and across the heading (not the drawn body: a spin is cosmetic).
    const float hx = std::sin(core_.Yaw()), hz = std::cos(core_.Yaw());
    const float ny = std::max(0.5f, up_.y);
    ground_.pitch = std::atan(-(up_.x * hx + up_.z * hz) / ny);
    ground_.roll = std::atan(-(up_.x * hz - up_.z * hx) / ny);

    // The chase camera's view of the car [feel 2.1, 2.2]: the travel heading (not the drawn body),
    // the mean ground height under the wheels, the road's slope and bank.
    ClassicCarView& view = cur_.view;
    view.x = px;
    view.z = pz;
    view.height = 0.25f * (fl + fr + rl + rr + jolt[0] + jolt[1] + jolt[2] + jolt[3]); // with the jolt [feel 2.1]
    view.heading = core_.Yaw();
    view.pitch = ground_.pitch;
    view.roll = ground_.roll;

    // The step's state: the drawn body on the road, raised by a tumble's jump.
    const float yPrev = st.pos.y;
    const float speedPrev = st.speed;
    groundY_ = yc;
    groundX_ = px;
    groundZ_ = pz;
    st.pos = XMFLOAT3(px, yc + core_.TumbleHeight(), pz);
    st.vel = XMFLOAT3(core_.VelocityX(), snap || dt <= 0.0f ? 0.0f : Clamp((yc - yPrev) / dt, -20.0f, 20.0f),
                       core_.VelocityZ());
    st.speed = core_.Speed();
    st.steer = core_.SteerAngle();
    const float travel = std::sqrt(st.vel.x * st.vel.x + st.vel.z * st.vel.z);
    st.slip = travel > 1.0f ? WrapAngle(bodyYaw - std::atan2(st.vel.x, st.vel.z)) : WrapAngle(core_.BodyOffset());
    if (dt > 0.0f)
    {
        st.aLong = Smooth(st.aLong, (st.speed - speedPrev) / dt, dt, 0.08f);
        st.aLat = Smooth(st.aLat, st.speed * core_.TurnRate(), dt, 0.08f);
    }
    st.roll = st.pitch = 0.0f; // the body follows the road only [6.9]
    st.wheelspin = core_.WheelspinSpeed() / std::max(0.1f, geo_.rearWheelRadius); // launch [6.2]
    st.airborne = core_.TumbleHeight() > 0.0f;
    st.thrown = core_.Tumbling();
    st.braking = core_.Brake() > 0.05f && st.speed > 0.5f;
    if (core_.Throttle() > 0.0f && st.aLong > 3.0f) st.thrust = true;
    else if (core_.Throttle() <= 0.0f || st.aLong < 1.0f) st.thrust = false;
    const XMVECTOR fwdFlat = XMVectorSet(fx, 0.0f, fz, 0.0f);
    const XMVECTOR fwdC = XMVector3Normalize(fwdFlat - up * XMVector3Dot(fwdFlat, up));
    const XMVECTOR rightC = XMVector3Cross(up, fwdC);
    XMMATRIX m = XMMatrixIdentity();
    m.r[0] = XMVectorSetW(rightC, 0.0f);
    m.r[1] = XMVectorSetW(up, 0.0f);
    m.r[2] = XMVectorSetW(fwdC, 0.0f);
    XMVECTOR q = XMQuaternionRotationMatrix(m);
    if (core_.Tumbling() && drawn_.Valid())
    {
        // c7: the drawn tumble about the box's centre, over the road and under what is above it.
        XMFLOAT4 rot;
        TumblePose(q, yc, st.pos, rot);
        q = XMLoadFloat4(&rot);
    }
    else if (core_.Tumbling())
    {
        // The tumble turns the drawn body about its own right and forward axes [feel 6.2]; drawn,
        // it eases level before each touchdown (c7).
        q = XMQuaternionMultiply(TumbleTurn(), q);
        XMStoreFloat4(&lastTurn_, TumbleTurn());
    }
    else
    {
        lastTurn_ = XMFLOAT4(0.0f, 0.0f, 0.0f, 1.0f);
    }
    XMStoreFloat4(&st.rot, XMQuaternionNormalize(q));
    st.s = pr.s;
    st.d = pr.d;
}

ClassicPace ClassicDifficultyPace(const ClassicDriveData& data, size_t file)
{
    const auto& o = data.opponents;
    const size_t base = ClassicDriveData::kDefaultFile;
    if (file == base || file >= o.size() || base >= o.size()) return {};
    const ClassicDriveData::OpponentPace& b = o[base];
    const ClassicDriveData::OpponentPace& f = o[file];
    if (!(b.maxSpeed > 0.0f && b.accel > 0.0f && f.maxSpeed > 0.0f && f.accel > 0.0f)) return {};
    return {f.maxSpeed / b.maxSpeed, f.accel / b.accel};
}

int ClassicDifficultyFile(const std::string& letter)
{
    if (letter.size() != 1) return -1;
    const char c = letter[0];
    const int file = c >= 'a' && c <= 'z' ? c - 'a' : c - 'A';
    return file >= 0 && file < int(kClassicDifficultyFiles) ? file : -1;
}

char ClassicDifficultyLetter(size_t file)
{
    return file < kClassicDifficultyFiles ? char('A' + file) : '?';
}
