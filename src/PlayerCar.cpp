#include "PlayerCar.h"
#include "CollisionWorld.h"

#include <cmath>

using namespace DirectX;

namespace
{
constexpr float kG = 9.81f;
constexpr float kHalfWidth = 0.95f;  // car body half extents for the road edges (m)
constexpr float kHalfLength = 2.0f;
constexpr float kProjectionWindow = 30.0f;
constexpr float kPi = 3.14159265f;

float Smooth(float current, float target, float dt, float tau)
{
    return current + (target - current) * (1.0f - std::exp(-dt / tau));
}
float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
float Sign(float v) { return v > 0.0f ? 1.0f : (v < 0.0f ? -1.0f : 0.0f); }
float PursuitLook(float speed) { return 7.0f + 0.42f * speed; }
float WrapAngle(float a)
{
    while (a > kPi) a -= 2.0f * kPi;
    while (a < -kPi) a += 2.0f * kPi;
    return a;
}

// Follow the layer under the reference point. Use the same step and rise/drop
// tolerance as the road scan, but only walk to the requested point. A deck
// overhead, a lower road or a gap must not provide a shortcut to another layer.
float FollowGround(const CollisionWorld& world, XMFLOAT3 from, float x, float z, float& height,
                   bool* rise = nullptr, XMFLOAT2* edge = nullptr)
{
    const float dx = x - from.x, dz = z - from.z;
    const float distance = std::sqrt(dx * dx + dz * dz);
    height = from.y;
    XMFLOAT3 last = from;
    float covered = 0.0f;
    while (covered < distance)
    {
        const float next = std::min(distance, covered + 0.5f);
        const float t = next / distance;
        float y;
        const float px = from.x + t * dx, pz = from.z + t * dz;
        if (!(edge ? world.ContinueSurface(last, px, pz, y, *edge) : world.SurfaceHeight(px, pz, height, y)) ||
            y < height - 0.5f) break;
        if (y > height + 0.35f)
        {
            if (rise) *rise = true;
            break;
        }
        height = y;
        last = {px, y, pz};
        covered = next;
    }
    return distance - covered;
}

bool FollowSupport(const CollisionWorld& world, XMFLOAT3 from, XMFLOAT3& to, XMFLOAT2& edge)
{
    if (from.x == to.x && from.z == to.z) return world.ContinueSurface(from, to.x, to.z, to.y, edge);
    return FollowGround(world, from, to.x, to.z, to.y, nullptr, &edge) == 0;
}
} // namespace

float ArcadeDrivingModel::MaxSteer(float speed) const { return 0.55f / (1.0f + std::fabs(speed) / 15.0f); }

void ArcadeDrivingModel::Reset(const XMFLOAT3& pos, const XMFLOAT3& fwd, float speed)
{
    const uint32_t hits = st_.wallHits;
    st_ = DriveState{};
    st_.wallHits = hits;
    st_.pos = pos;
    yaw_ = std::atan2(fwd.x, fwd.z);
    yawRate_ = vy_ = steerAngle_ = drift_ = 0.0f;
    up_ = XMFLOAT3(0, 1, 0);
    sHint_ = -1.0f;
    st_.vel = XMFLOAT3(std::sin(yaw_) * speed, 0.0f, std::cos(yaw_) * speed);
    st_.speed = speed;
    Settle(1.0f / 120.0f, true, pos);
}

void ArcadeDrivingModel::SetRoadReference(float s)
{
    const auto pr = road_.Line().Project(st_.pos, s, kProjectionWindow);
    sHint_ = st_.s = pr.s;
    st_.d = pr.d;
}

void ArcadeDrivingModel::UseWheelContactPlane(float front, float rear, float halfTrack)
{
    if (front - rear < 1.0f || halfTrack < 0.25f) return;
    wheelContactPlane_ = true;
    frontContact_ = front;
    rearContact_ = rear;
    halfTrack_ = halfTrack;
}

void ArcadeDrivingModel::ApplyContact(const XMFLOAT3& push, const XMFLOAT3& dv, float dYawRate)
{
    st_.pos.x += push.x;
    st_.pos.z += push.z;
    st_.vel.x += dv.x;
    st_.vel.z += dv.z;
    yawRate_ += dYawRate;
}

void ArcadeDrivingModel::Step(const DriveInput& in, float dt)
{
    const XMFLOAT3 fwd(std::sin(yaw_), 0.0f, std::cos(yaw_));
    const XMFLOAT3 right(fwd.z, 0.0f, -fwd.x);
    const float vf = st_.vel.x * fwd.x + st_.vel.z * fwd.z;
    const float vl = st_.vel.x * right.x + st_.vel.z * right.z;
    const bool ground = !st_.airborne;
    const float throttle = Clamp(in.throttle, 0.0f, 1.0f), brake = Clamp(in.brake, 0.0f, 1.0f);

    // Slope along the heading, from the smoothed surface normal.
    const float k = fwd.x * up_.x + fwd.z * up_.z;
    XMFLOAT3 f3(fwd.x - up_.x * k, -up_.y * k, fwd.z - up_.z * k);
    const float f3len = std::sqrt(f3.x * f3.x + f3.y * f3.y + f3.z * f3.z);
    const float slopeSin = f3len > 1e-4f ? f3.y / f3len : 0.0f;

    // Longitudinal: power-limited engine, brakes, reverse, rolling resistance and drag, slope.
    float a = 0.0f;
    if (ground)
    {
        if (throttle > 0.0f)
            a += vf < -0.5f ? throttle * brakeDecel
                            : throttle * (accel * std::max(0.0f, 1.0f - vf / topSpeed) + 0.6f) *
                                  (1.0f - 0.6f * (1.0f - gripScale_)); // traction (AI: -15 % soaked)
        if (brake > 0.0f)
        {
            if (vf > 0.5f) a -= brake * brakeDecel * gripScale_;
            else if (vf > -reverseSpeed) a -= brake * 6.0f;
        }
        if (in.handbrake) a -= Sign(vf) * 3.8f;
        if (std::fabs(vf) > 0.05f) a -= Sign(vf) * (0.15f + 1.1e-4f * vf * vf);
        if (std::fabs(vf) > 0.5f || throttle > 0.0f || brake > 0.0f) a -= kG * slopeSin;
    }
    else
    {
        a -= Sign(vf) * 1.1e-4f * vf * vf;
    }
    float vfNew = vf + a * dt;
    if (vf > 0.0f && vfNew < 0.0f && throttle == 0.0f) vfNew = 0.0f; // brakes stop; held = reverse
    if (vf < 0.0f && vfNew > 0.0f && brake == 0.0f) vfNew = 0.0f;

    // Steering: the wheel angle shrinks with speed; the yaw rate is limited by the grip
    // (a little beyond it, so the car drifts at the limit; much more with the handbrake).
    steerAngle_ = Smooth(steerAngle_, Clamp(in.steer, -1.0f, 1.0f) * MaxSteer(vfNew), dt, 0.05f);
    const bool canDrift = ground && vfNew > 9.0f;
    drift_ = Smooth(drift_, canDrift && in.handbrake ? 1.0f : 0.0f, dt, in.handbrake ? 0.10f : 0.45f);
    const float gripNow = grip * gripScale_;
    const float limit = gripNow * (1.12f + 0.30f * drift_) / std::max(std::fabs(vfNew), 1.0f);
    const float yawTarget = Clamp(vfNew * std::tan(steerAngle_) / wheelbase_, -limit, limit);
    if (ground) yawRate_ = Smooth(yawRate_, yawTarget, dt, 0.07f);
    else yawRate_ *= std::exp(-dt * 0.3f);
    yaw_ = WrapAngle(yaw_ + yawRate_ * dt);

    // The velocity stays; in the new heading the tyres cancel lateral velocity up to the grip.
    const float vx = fwd.x * vfNew + right.x * vl, vz = fwd.z * vfNew + right.z * vl;
    const XMFLOAT3 fwd2(std::sin(yaw_), 0.0f, std::cos(yaw_));
    const XMFLOAT3 right2(fwd2.z, 0.0f, -fwd2.x);
    const float vf2 = vx * fwd2.x + vz * fwd2.z;
    float vl2 = vx * right2.x + vz * right2.z;
    if (ground)
    {
        const float cut = gripNow * dt * (1.0f - 0.84f * drift_);
        vl2 -= Clamp(vl2, -cut, cut);
    }
    st_.vel.x = fwd2.x * vf2 + right2.x * vl2;
    st_.vel.z = fwd2.z * vf2 + right2.z * vl2;
    const XMFLOAT3 start = st_.pos;
    st_.pos.x += st_.vel.x * dt;
    st_.pos.z += st_.vel.z * dt;

    // Visual state.
    st_.aLong = Smooth(st_.aLong, (vf2 - vf) / dt, dt, 0.08f);
    st_.aLat = Smooth(st_.aLat, vf2 * yawRate_, dt, 0.08f);
    st_.speed = vf2;
    st_.steer = steerAngle_;
    st_.slip = std::atan2(-vl2, std::max(std::fabs(vf2), 2.0f));
    st_.roll = Smooth(st_.roll, Clamp(st_.aLat * 0.004f, -0.08f, 0.08f), dt, 0.12f);
    st_.pitch = Smooth(st_.pitch, Clamp(-st_.aLong * 0.005f, -0.06f, 0.06f), dt, 0.15f);
    const float spinTarget = (ground && throttle > 0.8f && vf2 > -0.5f && vf2 < 16.0f) ? 40.0f * (1.0f - vf2 / 16.0f) : 0.0f;
    st_.wheelspin = Smooth(st_.wheelspin, spinTarget, dt, 0.2f);
    st_.braking = (brake > 0.05f && vf2 > 0.5f) || st_.aLong < -6.0f;
    if (st_.aLong > 3.0f) st_.thrust = true;
    else if (st_.aLong < 1.0f) st_.thrust = false;

    Settle(dt, false, start);
}

// Road edges, height and tilt from the surface under the car.
void ArcadeDrivingModel::Settle(float dt, bool snap, XMFLOAT3 start)
{
    const LineFrame& line = road_.Line();
    LineFrame::Projection pr = line.Project(st_.pos, sHint_, kProjectionWindow);
    sHint_ = pr.s;
    const LineFrame::Sample ls = line.At(pr.s);
    XMFLOAT3 fwd(std::sin(yaw_), 0.0f, std::cos(yaw_));
    XMFLOAT3 right(fwd.z, 0.0f, -fwd.x);

    auto wall = [&](float sign, float depth) {
        const float nx = ls.right.x * sign, nz = ls.right.z * sign; // outward
        st_.pos.x -= nx * depth;
        st_.pos.z -= nz * depth;
        pr.d -= sign * depth;
        const float vn = st_.vel.x * nx + st_.vel.z * nz;
        if (vn <= 0.0f || snap) return;
        st_.vel.x -= nx * vn * 1.2f;
        st_.vel.z -= nz * vn * 1.2f;
        const float scrub = 1.0f - std::min(0.35f, 0.012f * vn);
        st_.vel.x *= scrub;
        st_.vel.z *= scrub;
        // Turn the nose along the wall, the forgiving way.
        const float along = st_.vel.x * ls.fwd.x + st_.vel.z * ls.fwd.z >= 0.0f ? 1.0f : -1.0f;
        const float err = WrapAngle(std::atan2(ls.fwd.x * along, ls.fwd.z * along) - yaw_);
        if (std::fabs(err) < 1.2f)
        {
            yaw_ = WrapAngle(yaw_ + err * std::min(0.6f, 0.04f * vn));
            yawRate_ *= 0.5f;
        }
        if (vn > 2.0f) ++st_.wallHits;
    };
    float supportedY = ls.pos.y;
    if (ground_)
    {
        // The scene resolves the actual body against the wall mesh. The road
        // width used for guidance can stop halfway across an open verge.
        // Guard just the centre so the body reaches a barrier at a drop.
        XMFLOAT3 anchor = ls.pos;
        float y;
        if (ground_->SurfaceHeight(anchor.x, anchor.z, anchor.y, y)) anchor.y = y;
        bool rise = false;
        const float gap = FollowGround(*ground_, anchor, st_.pos.x, st_.pos.z, supportedY, &rise);
        const float depth = std::min(std::fabs(pr.d), gap);
        const float dx = st_.pos.x - start.x, dz = st_.pos.z - start.z;
        // A ridge far inside the verge may rise past the scan limit between
        // steps. Do not pull a car on the far side back through the scenery.
        // Stay on the same floor until the line scan reaches it again.
        // Check any contact displacement separately, before this step's drive.
        XMFLOAT2 edge{ls.fwd.x, ls.fwd.z};
        const bool continuing = !snap && followingSupport_;
        const bool check = continuing || (!snap && rise && depth > std::hypot(dx, dz));
        const bool connected = check && FollowSupport(*ground_, support_, start, edge);
        if (continuing || connected)
        {
            auto clear = [&](XMFLOAT3 from, XMFLOAT3 to) {
                // Use the road scan's barrier height at the body, even in flight.
                const float x = to.x - from.x, z = to.z - from.z;
                const float length = std::hypot(x, z);
                return length == 0 || ground_->RayWall({from.x, st_.pos.y + .5f, from.z},
                                                        {x / length, 0, z / length}, length) == length;
            };
            auto supported = [&](XMFLOAT3& p) {
                return FollowSupport(*ground_, start, p, edge) && clear(start, p);
            };
            // A push across a local break must not reactivate the distant
            // transverse correction. Keep the last supported position instead.
            const bool blockedPush = continuing && (!connected || !clear(support_, start));
            XMFLOAT3 next = st_.pos;
            if (blockedPush || !supported(next))
            {
                if (blockedPush) next = support_;
                else
                {
                    // Try only the supported part along the blocking edge.
                    const float along = dx * edge.x + dz * edge.y;
                    next = {start.x + along * edge.x, start.y, start.z + along * edge.y};
                    if (!supported(next)) next = start;
                    wall(Sign(pr.d), 0);
                }
                st_.pos.x = next.x;
                st_.pos.z = next.z;
                pr = line.Project(st_.pos, pr.s, kProjectionWindow);
                sHint_ = pr.s;
                followingSupport_ = true;
            }
            else followingSupport_ = gap != 0 || std::fabs(next.y - supportedY) > .0001f;
            if (followingSupport_) supportedY = next.y;
        }
        else
        {
            followingSupport_ = false;
            if (depth > 0) wall(Sign(pr.d), depth);
        }
        support_ = {st_.pos.x, supportedY, st_.pos.z};
    }
    else
    {
        // Legacy arcade driving treats the estimated edges as soft walls.
        float extL, extR;
        road_.Extent(pr.s, extL, extR);
        float dMax = -1e9f, dMin = 1e9f;
        for (float fx : {-kHalfLength, kHalfLength})
            for (float rx : {-kHalfWidth, kHalfWidth})
            {
                const float ox = fwd.x * fx + right.x * rx, oz = fwd.z * fx + right.z * rx;
                const float d = pr.d + ox * ls.right.x + oz * ls.right.z;
                dMax = std::max(dMax, d);
                dMin = std::min(dMin, d);
            }
        if (dMax > extR) wall(1.0f, dMax - extR);
        if (dMin < -extL) wall(-1.0f, -extL - dMin);
    }
    fwd = XMFLOAT3(std::sin(yaw_), 0.0f, std::cos(yaw_));
    right = XMFLOAT3(fwd.z, 0.0f, -fwd.x);
    if (!snap) st_.speed = st_.vel.x * fwd.x + st_.vel.z * fwd.z; // after the edges

    // Surface under the centre and the four sides.
    const float yTop = st_.pos.y + (snap ? 3.0f : 1.5f);
    const float yBottom = st_.pos.y - (snap || st_.airborne ? 30.0f : 6.0f);
    auto ground = [&](float x, float z) {
        if (ground_)
        {
            float y;
            FollowGround(*ground_, {st_.pos.x, supportedY, st_.pos.z}, x, z, y);
            return y;
        }
        LineFrame::Projection q = pr;
        q.d = pr.d + (x - st_.pos.x) * ls.right.x + (z - st_.pos.z) * ls.right.z;
        return road_.SurfaceHeight(x, z, yTop, yBottom, q);
    };
    const float px = st_.pos.x, pz = st_.pos.z;
    const auto contact = [&](float axle, float tread) {
        return ground(px + fwd.x * axle + right.x * tread, pz + fwd.z * axle + right.z * tread);
    };
    const float length = frontContact_ - rearContact_, width = 2.0f * halfTrack_;
    float yc, rise, bank;
    if (wheelContactPlane_)
    {
        // A crest, hollow or bank can leave the centre sample far from the plane the tyres
        // actually stand on. Fit the chassis over the model's wheel centres.
        const float fl = contact(frontContact_, -halfTrack_), fr = contact(frontContact_, halfTrack_);
        const float rl = contact(rearContact_, -halfTrack_), rr = contact(rearContact_, halfTrack_);
        rise = 0.5f * (fl + fr - rl - rr);
        bank = 0.5f * (fr + rr - fl - rl);
        yc = 0.5f * (rl + rr) - rearContact_ * rise / length;
    }
    else
    {
        yc = ground(px, pz);
        rise = contact(frontContact_, 0.0f) - contact(rearContact_, 0.0f);
        bank = contact(0.0f, halfTrack_) - contact(0.0f, -halfTrack_);
    }
    const XMVECTOR f3 = XMVector3Normalize(XMVectorSet(fwd.x * length, rise, fwd.z * length, 0.0f));
    const XMVECTOR r3 = XMVector3Normalize(XMVectorSet(right.x * width, bank, right.z * width, 0.0f));
    XMVECTOR upT = XMVector3Normalize(XMVector3Cross(f3, r3));
    if (XMVectorGetY(upT) < 0.5f) upT = XMVectorSet(0, 1, 0, 0);

    if (snap)
    {
        st_.pos.y = yc;
        vy_ = 0.0f;
        st_.airborne = false;
        XMStoreFloat3(&up_, upT);
    }
    else
    {
        // Glued to the road unless it drops away faster than a ballistic arc (sharp crests).
        const float gAir = 1.6f * kG; // arcade: short hops
        const float yBall = st_.pos.y + vy_ * dt - 0.5f * gAir * dt * dt;
        if (yBall > yc + (st_.airborne ? 0.0f : 0.15f))
        {
            st_.pos.y = yBall;
            vy_ -= gAir * dt;
            st_.airborne = true;
        }
        else
        {
            vy_ = Clamp((yc - st_.pos.y) / dt, -20.0f, 20.0f);
            st_.pos.y = yc;
            st_.airborne = false;
            const XMVECTOR up = XMLoadFloat3(&up_);
            XMStoreFloat3(&up_, XMVector3Normalize(up + (upT - up) * (1.0f - std::exp(-dt / 0.05f))));
        }
    }
    st_.vel.y = vy_;

    // Chassis: heading on the plane of the (smoothed) surface normal.
    const XMVECTOR up = XMLoadFloat3(&up_);
    const XMVECTOR fwdFlat = XMVectorSet(fwd.x, 0.0f, fwd.z, 0.0f);
    const XMVECTOR fwdC = XMVector3Normalize(fwdFlat - up * XMVector3Dot(fwdFlat, up));
    const XMVECTOR rightC = XMVector3Cross(up, fwdC);
    XMMATRIX m = XMMatrixIdentity();
    m.r[0] = XMVectorSetW(rightC, 0.0f);
    m.r[1] = XMVectorSetW(up, 0.0f);
    m.r[2] = XMVectorSetW(fwdC, 0.0f);
    XMStoreFloat4(&st_.rot, XMQuaternionNormalize(XMQuaternionRotationMatrix(m)));
    st_.s = pr.s;
    st_.d = pr.d;
}

void S2ResetProgress::Contact(const DriveState& st, const XMFLOAT3& dv, float dYawRate)
{
    if (phase_ != Phase::Checking && phase_ != Phase::Separated && !FollowingPair()) return;
    // The scene can infer a turn from the reset itself. Keep any actual impulse.
    const bool stationary = st.vel.x == 0 && st.vel.y == 0 && st.vel.z == 0;
    const bool separationOnly = dv.x == 0 && dv.y == 0 && dv.z == 0 && dYawRate == 0;
    if (!stationary || !separationOnly) phase_ = Phase::Inactive;
    else phase_ = FollowingPair() ? Phase::PairSeparated : Phase::Separated;
}

void S2ResetProgress::BeforeStep(const LineFrame& line, const DriveState& st, float& previous, bool placementOnly,
                                 bool stationaryPair)
{
    if (phase_ == Phase::Pair && stationaryPair) return; // quiet interval between spring corrections
    if ((phase_ == Phase::Separated && placementOnly) || (phase_ == Phase::PairSeparated && stationaryPair))
    {
        // ApplyContact moves the car but leaves its station at the pre-contact value.
        // Project the settled pose before the next input can earn real distance.
        const float settled = line.Project(st.pos, st.s, kProjectionWindow).s;
        const float length = line.Length();
        float delta = settled - previous;
        if (delta > 0.5f * length) delta -= length;
        if (delta < -0.5f * length) delta += length;
        // A backward correction must still leave that distance to drive again.
        if (delta > 0)
        {
            previous = settled;
            if (stationaryPair)
            {
                phase_ = Phase::Pair;
                return;
            }
        }
    }
    phase_ = phase_ == Phase::Placed ? Phase::Checking : Phase::Inactive;
}

DriveInput Autopilot::Drive(const DriveState& st, const IDrivingModel& model, float wheelbase)
{
    CancelHold();
    DriveInput in;
    if (!line_ || line_->Empty()) return in;
    XMFLOAT3 f;
    XMStoreFloat3(&f, XMVector3Rotate(XMVectorSet(0, 0, 1, 0), XMLoadFloat4(&st.rot)));
    const float fl = std::max(1e-4f, std::sqrt(f.x * f.x + f.z * f.z));
    const float fx = f.x / fl, fz = f.z / fl, rx = fz, rz = -fx;
    const LineFrame::Projection pr = line_->Project(st.pos, hint_, 30.0f);
    hint_ = pr.s;
    const float v = std::max(0.0f, st.speed);

    // Pure pursuit on the line.
    const float look = PursuitLook(v);
    const XMFLOAT3 target = line_->At(pr.s + look).pos;
    const float dx = target.x - st.pos.x, dz = target.z - st.pos.z;
    const float dist = std::max(1.0f, std::sqrt(dx * dx + dz * dz));
    const float ang = std::atan2(dx * rx + dz * rz, dx * fx + dz * fz);
    const float wheel = std::atan(wheelbase * 2.0f * std::sin(ang) / dist);
    in.steer = Clamp(wheel / std::max(1e-3f, model.MaxSteer(v)), -1.0f, 1.0f);

    // Target speed: every corner ahead must be reachable with the planned braking.
    float vt = maxSpeed;
    for (float ahead = 0.0f; ahead <= 120.0f; ahead += 4.0f)
    {
        const float kap = std::fabs(line_->Curvature(pr.s + ahead));
        if (kap < 1e-4f) continue;
        const float vmax = std::sqrt(grip * gripScale / kap);
        vt = std::min(vt, std::sqrt(vmax * vmax + 2.0f * decel * gripScale * ahead));
    }
    if (std::fabs(ang) > 1.2f) vt = std::min(vt, 8.0f); // facing the wrong way: turn slowly
    if (v < vt - 0.5f) in.throttle = 1.0f;
    else if (v > vt + 1.0f) in.brake = Clamp((v - vt) / 5.0f, 0.25f, 1.0f);
    else in.throttle = 0.4f;
    return in;
}

DriveInput Autopilot::DriveS2(const DriveState& st, const IDrivingModel& model, float wheelbase,
                              const CollisionWorld& world, const CollisionWorld::Box& car, float impactSpeed)
{
    const Hold previous = hold_;
    DriveInput in = Drive(st, model, wheelbase);
    if (!line_ || line_->Empty() || st.airborne || !(st.speed > impactSpeed && wheelbase > 0 && car.halfL > 0)) return in;

    // Pure pursuit can cut across the end of a barrier on the inside of a bend.
    // Check the finite arc of this command with the actual footprint and height band.
    const float look = PursuitLook(st.speed);
    // The projected box keeps its current pitch. On a grade that can put its nose
    // through a lip that the real chassis clears as the road levels out.
    const bool grade = std::fabs(car.fwd.y) * look > car.clearance;
    const float maxSteer = model.MaxSteer(st.speed);
    if (grade && !(maxSteer > 0)) return in;
    const float fl = std::max(1e-4f, std::hypot(car.fwd.x, car.fwd.z));
    const float fx = car.fwd.x / fl, fz = car.fwd.z / fl;
    const auto destination = line_->At(hint_ + look).pos;
    const float x = destination.x - st.pos.x, z = destination.z - st.pos.z;
    if (x * fx + z * fz <= 0) return in; // leave a turnaround to the normal driver
    const float chord = std::hypot(x, z);
    const float bend = std::fabs(std::tan(in.steer * maxSteer) / wheelbase);
    const float horizon = bend == 0 ? chord : 2 * std::asin(std::min(1.0f, 0.5f * chord * bend)) / bend;
    const float count = std::ceil(horizon / car.halfL);
    if (!(count >= 1 && count <= 16)) return in; // bound the queries without leaving long gaps
    const int steps = int(count);
    const float refY = line_->At(hint_).pos.y;
    const float ox = car.base.x - st.pos.x, oz = car.base.z - st.pos.z;
    std::vector<uint32_t> faces;
    float entry = 0; // Arc distance to the latest successful contact query.
    auto blocked = [&](float steer, bool impactsOnly, int density = 1, float endpoint = -1.0f,
                       float extraClearance = 0.0f) {
        const float k = std::tan(steer * maxSteer) / wheelbase;
        float closing = 0;
        auto touches = [&](float i) {
            const float s = horizon * i / steps;
            const float snHalf = std::sin(0.5f * k * s), csHalf = std::cos(0.5f * k * s);
            const float cs = 1 - 2 * snHalf * snHalf, sn = 2 * snHalf * csHalf;
            auto turn = [&](XMFLOAT3 v) { return XMFLOAT3(cs * v.x + sn * v.z, v.y, cs * v.z - sn * v.x); };
            const float ahead = k == 0 ? s : sn / k;
            const float across = k == 0 ? 0 : 2 * snHalf * snHalf / k;
            auto box = car;
            box.right = turn(car.right);
            box.fwd = turn(car.fwd);
            box.up = turn(car.up);
            box.base.x = st.pos.x + fx * ahead + fz * across + cs * ox + sn * oz;
            box.base.z = st.pos.z + fz * ahead - fx * across + cs * oz - sn * ox;
            box.base.y += line_->At(hint_ + look * i / steps).pos.y - refY;
            box.clearance += extraClearance;
            world.GatherWalls(box, 0, faces);
            CollisionWorld::WallContact hit{};
            if (!world.DeepestWallContact(box, faces, hit)) return false;
            const float n = std::hypot(hit.dir.x, hit.dir.z);
            const float approach = (fx * cs + fz * sn) * hit.dir.x + (fz * cs - fx * sn) * hit.dir.z;
            entry = s;
            closing = n > 0 ? -st.speed * approach / n : 0;
            return true;
        };
        if (endpoint >= 0) return touches(endpoint * steps / horizon);
        for (int i = 1; i <= steps * density; ++i)
        {
            if (!touches(float(i) / density)) continue;
            if (!impactsOnly) return true;

            // Deep inside a panel the shortest separation may already be sideways.
            // Refine the entry within this interval to 1/32 of the step. Ignore a
            // graze unless even the slowest corner closes at impact speed.
            float lo = float(i - 1) / density, hi = float(i) / density;
            for (int j = 0; j < 5; ++j)
            {
                const float mid = 0.5f * (lo + hi);
                if (touches(mid)) hi = mid;
                else lo = mid;
            }
            const float spin = st.speed * std::fabs(k) * std::hypot(car.halfW, car.halfL);
            return closing - spin > impactSpeed;
        }
        return false;
    };
    const float limit = grip * gripScale / (st.speed * st.speed);
    const bool legal = maxSteer > 0 && std::fabs(st.steer) <= maxSteer &&
                       std::fabs(std::tan(st.steer) / wheelbase) <= limit;
    const float current = legal ? st.steer / maxSteer : 0;
    // Do not turn back into the rail while passing it. Recheck both
    // arcs on every step, cancelling if the normal path has cleared.
    constexpr int density = 16; // Subdivide each half-length to check clearance past the tip.
    if (!grade && previous == Hold::Wheel && legal && blocked(in.steer, false, density) &&
        !blocked(current, false, density))
    {
        in.steer = current;
        hold_ = Hold::Wheel;
        return in;
    }
    // A turn already in progress may have reduced a hit to a graze. Continue
    // only if the wheel is still legal and the obstacle survives a raised sill.
    auto tall = [&](bool impactsOnly) {
        if (!blocked(in.steer, impactsOnly, density)) return false;
        const float first = entry;
        if (!blocked(in.steer, impactsOnly, density, -1.0f, car.clearance)) return false;
        // A later rail cannot justify steering around a low lip. Allow one
        // refined sample for the change in height on a pitched chassis.
        return entry <= first + horizon / (steps * density);
    };
    const bool carry = grade && previous == Hold::NearTarget && legal && tall(false);
    if (!carry && !blocked(in.steer, true)) return in;
    float initial = entry;

    // Only shorten the target on this same line if the alternative clears the
    // obstacle over the original horizon. Preserve the existing speed plan.
    const auto target = line_->At(hint_ + look * 0.5f).pos;
    const float dx = target.x - st.pos.x, dz = target.z - st.pos.z;
    if (dx * fx + dz * fz <= 0) return in;
    const float k = 2 * (dx * fz - dz * fx) / std::max(1.0f, dx * dx + dz * dz);
    const float wheel = std::atan(wheelbase * Clamp(k, -limit, limit));
    const float steer = Clamp(wheel / std::max(1e-3f, maxSteer), -1.0f, 1.0f);
    if (grade)
    {
        if (blocked(steer, false) || blocked(steer, false, density)) return in;
        if (!carry)
        {
            // Require a sharper turn in the same direction. Do not start a
            // correction for a low lip or if the present angle already clears.
            if (st.steer * steer <= 0 || in.steer * steer <= 0 || std::fabs(steer) <= std::fabs(in.steer)) return in;
            if (!tall(true)) return in;
            initial = std::max(initial, entry);
            if (!blocked(st.steer / maxSteer, true, density)) return in;
        }

        // Match the constant chassis pitch to the line samples used by the
        // projection. A change of slope beyond a passing obstacle is irrelevant
        // once the turn has started. A new turn must also fit the near target.
        const float contact = look * initial / horizon;
        const float nearDistance = look * 0.5f;
        const float through = carry ? contact : std::max(contact, nearDistance);
        auto fits = [&](float distance) {
            const float rise = line_->At(hint_ + distance).pos.y - refY;
            return std::fabs(rise - car.fwd.y * distance) <= car.clearance;
        };
        if (!fits(contact) || (through >= nearDistance && !fits(nearDistance))) return in;
        for (int i = 1; i <= steps; ++i)
        {
            const float distance = look * i / steps;
            if (distance < through && !fits(distance)) return in;
        }
        in.steer = steer;
        hold_ = Hold::NearTarget;
        return in;
    }
    if (!blocked(steer, false))
    {
        in.steer = steer;
        return in;
    }

    // Both targets would hit the rail. Hold the wheel only if both hits
    // are within the nearer waypoint radius and this arc clears the tip.
    // Check the endpoint too when a sample interval straddles that radius.
    const float radius = std::hypot(dx, dz);
    auto imminent = [&](float command, float first) {
        const float turn = std::fabs(std::tan(command * maxSteer) / wheelbase);
        const float u = 0.5f * radius * turn;
        if (!(u <= 1)) return false;
        const float end = turn == 0 ? radius : 2 * std::asin(u) / turn;
        return end <= horizon && (first <= end || blocked(command, false, 1, end));
    };
    if (!legal || !imminent(in.steer, initial) || !blocked(steer, true)) return in;
    if (blocked(steer, true, density) && imminent(steer, entry) && !blocked(current, false, density))
    {
        hold_ = Hold::Wheel;
        in.steer = current;
    }
    return in;
}
