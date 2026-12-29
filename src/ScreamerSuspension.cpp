// Suspension of ScreamerScene's cars, for the drawn pose: every tyre stands on the road under its
// own tread (the wheel centre one tyre radius above the highest point of the road under it), the
// body rides on four spring-dampers over the chassis frame (heave, pitch and roll from the four
// wheel heights, with inertia: crests, dips, kerbs and seams move the wheels at once and the
// body after them), travel limited by bump stops (the body is lifted) and full droop (the wheel
// leaves the road). The chassis frame (CarState pos / fwd / right / up, the road plane under the
// wheels), the footprints and the contacts are those of the collision pass: unchanged.
#include "ScreamerScene.h"
#include "S2BodyLean.h"
#include "TyreSupport.h"
#include "WheelArch.h"

#include <cmath>

using namespace DirectX;

namespace
{
using suspension::kBump;
using suspension::kDroop;
using suspension::kKerbRise;
constexpr float kDamping = 0.7f; // damping ratio of heave, pitch and roll
constexpr float kBodyPivot = 0.55f; // the body pitches and rolls about this height (m, ScreamerScene's lean pivot)
// Natural frequencies (Hz) and the fastest change of rate the body follows without lag (the road
// under the chassis frame jumps when a wheel climbs a kerb or the contact pass moves the car:
// the body follows those on its springs, not at once).
constexpr float kHz[3] = {2.0f, 1.7f, 2.0f};         // heave, pitch, roll
constexpr float kMaxTargetAccel[3] = {50.0f, 12.0f, 12.0f}; // m/s^2, 1/s^2 (slopes)
// A chassis moving more than this up or down in one step was moved to another place (a leg's
// placement), not driven: the fastest climb on a 1/120 s step is ~0.2 m, a kerb ~0.3 m.
constexpr float kTeleport = 1.0f;
constexpr float kTeleportSlope = 0.25f; // rise per metre in one step (14 deg; a kerb: < 0.1)

float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
} // namespace

// Tyre shape and position per corner of every model (FL, FR, RL, RR: front = -Z, left = +X in
// model coordinates): the tyre's radius and tread from its mesh (vertices relative to the wheel
// centre, axle along X), the centre height at zero travel from the model.
void ScreamerScene::BuildSuspension()
{
    suspModels_.assign(models_.size(), SuspensionModel{});
    for (size_t k = 0; k < models_.size(); ++k)
    {
        const CarModel& m = models_[k];
        SuspensionModel& sm = suspModels_[k];
        sm.wheelCorner.assign(m.wheels.size(), -1);
        for (size_t w = 0; w < m.wheels.size(); ++w)
        {
            const Wheel& wh = m.wheels[w];
            const int corner = (wh.front ? 0 : 2) + (wh.offset.x > 0.0f ? 0 : 1);
            sm.wheelCorner[w] = corner;
            SuspensionCorner& c = sm.corner[corner];
            // The tyre (kind 2) gives the shape; a spinning whole wheel only if there is no tyre.
            if (c.tyre >= 0 && !(m.wheels[size_t(c.tyre)].spins && !wh.spins)) continue;
            float r = 0.0f, x0 = 1e9f, x1 = -1e9f;
            for (uint32_t i = wh.mesh.indexStart; i < wh.mesh.indexStart + wh.mesh.indexCount && i < indices_.size(); ++i)
            {
                const XMFLOAT3& p = vertices_[indices_[i]].pos;
                r = std::max(r, std::sqrt(p.y * p.y + p.z * p.z));
                x0 = std::min(x0, p.x), x1 = std::max(x1, p.x);
            }
            if (r < 0.05f || x1 < x0) continue;
            c.tyre = int(w);
            c.x = wh.offset.x;
            c.z = wh.offset.z;
            c.rest = wh.offset.y;
            c.radius = r;
            c.x0 = x0;
            c.x1 = x1;
        }
        // Both the original split wheels and the fitted front assemblies
        // need the actual lower faces, keeping the original pivot.
        for (SuspensionCorner& q : sm.corner)
        {
            if (!m.finishCandidate || (m.reconstructed && !m.flushFront) || !m.contactShell.indexCount || q.tyre < 0)
                continue;
            const Wheel& tyre = m.wheels[q.tyre];
            if (tyre.spins || tyre.smoke) continue;
            for (size_t w = 0; w < m.wheels.size(); ++w)
            {
                const Wheel& hub = m.wheels[w];
                if (!hub.spins || hub.smoke || hub.offset.x != q.x || hub.offset.y != q.rest || hub.offset.z != q.z)
                    continue;
                q.hub = int(w);
                break;
            }
            if (q.hub < 0) continue;
            const MeshRange& mesh = tyre.mesh;
            const size_t end = std::min(indices_.size(), size_t(mesh.indexStart) + mesh.indexCount);
            for (size_t i = mesh.indexStart; i + 2 < end; i += 3)
            {
                const auto& a = vertices_[indices_[i]].pos;
                const auto& b = vertices_[indices_[i + 1]].pos;
                const auto& c = vertices_[indices_[i + 2]].pos;
                if (std::min({a.y, b.y, c.y}) < 0) q.tread.insert(q.tread.end(), {a, b, c});
            }
            if (!m.reconstructed)
                q.hubLimit = wheelArch::HubLimit(q.tread, q.x > 0 ? q.x1 : q.x0, q.radius,
                                                 m.wheels[q.hub].mesh, vertices_, indices_);
            if (q.hubLimit > 0)
                q.bottom = *std::min_element(q.tread.begin(), q.tread.end(),
                                              [](const XMFLOAT3& a, const XMFLOAT3& b) { return a.y < b.y; });
        }
        // Where the body rests on a flat road: the plane through the four corners' (radius - centre
        // height), least squares, at the chassis origin (models whose wheel centres are not one
        // radius over their road ride that much higher or lower; the body check measures from it).
        {
            double mm[3][3] = {}, vv[3] = {};
            int n = 0;
            for (const SuspensionCorner& q : sm.corner)
            {
                if (q.tyre < 0) continue;
                ++n;
                const double row[3] = {1.0, q.z, q.x};
                for (int a = 0; a < 3; ++a)
                {
                    vv[a] += row[a] * (q.radius - q.rest);
                    for (int b = 0; b < 3; ++b) mm[a][b] += row[a] * row[b];
                }
            }
            auto det3 = [](const double (&a)[3][3]) {
                return a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1]) - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0]) +
                       a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]);
            };
            const double det = det3(mm);
            if (n >= 3 && std::fabs(det) > 1e-9)
            {
                double m0[3][3];
                for (int a = 0; a < 3; ++a)
                    for (int b = 0; b < 3; ++b) m0[a][b] = b == 0 ? vv[a] : mm[a][b];
                sm.restHeave = float(det3(m0) / det);
            }
            else if (n > 0)
            {
                sm.restHeave = float(vv[0] / double(n));
            }
        }
        const SuspensionCorner& f = sm.corner[0];
        const SuspensionCorner& r = sm.corner[2];
        LogInfo("Car model %zu tyres: front radius %.3f m (centre %.3f m above the model's road), rear %.3f m (%.3f "
                "m), tread %.2f / %.2f m, body at rest %+.3f m",
                k, f.radius, f.rest, r.radius, r.rest, f.x1 - f.x0, r.x1 - r.x0, sm.restHeave);
    }
}

void ScreamerScene::PresentWheels(DrawItem* body, size_t model, bool cut) const
{
    const auto& m = models_[model];
    wheelArch::Present(body, m, cut, world_);
    if (!m.flushFront || model >= suspModels_.size()) return;
    for (int i : {0, 1}) wheelArch::Retract(body, suspModels_[model].corner[i], cut, world_);
}

void ScreamerScene::FitOpponentWheels()
{
    if (physicsLegacy_ || suspModels_.empty()) return;
    const float sign = carFacing_ < 0 ? -1.f : 1.f;
    for (size_t k = 0; k < cars_.size() && k < susp_.size(); ++k)
    {
        const SuspensionState& s = susp_[k];
        if (!s.ready || cars_[k].external || !CarInWorld(k)) continue;
        const auto& model = models_[k % models_.size()];
        if (model.reconstructed) continue;
        const auto& sm = suspModels_[k % suspModels_.size()];
        DrawItem* body = &draws_[carDrawStart_[k]];
        float travel[4]{}, lift[4]{}, z[4]{};
        bool ready[4]{};
        for (int i = 0; i < 4; ++i)
        {
            const auto& q = sm.corner[i];
            if (q.hub < 0 || q.tyre < 0 || !body[1 + q.hub].mesh.indexCount || !body[1 + q.tyre].mesh.indexCount) continue;
            // Bent wheels already have their own tilt and lift.
            if (damage_.Ready() && !XMMatrixIsIdentity(damage_.WheelTilt(k, q.tyre, 0))) continue;
            // Replay records the spring plane and wheel heights, but no travel.
            const float mount = q.rest + s.heave + s.pitch * (sign * q.z) + s.roll * (sign * q.x);
            z[i] = sign * q.z;
            travel[i] = s.wheelY[i] - mount;
            lift[i] = wheelArch::RoadLift(body, model, q, travel[i], world_);
            ready[i] = true;
        }
        float front, rear, riseF, riseR;
        if (ready[0] && ready[1] && ready[2] && ready[3] &&
            wheelArch::FitAxles(z, travel, lift, front, rear, riseF, riseR))
        {
            const auto& car = cars_[k];
            wheelArch::RaiseShell(body->world, car.pos, car.right, car.up, front, rear, riseF, riseR);
            if (model.lamps.indexCount) body[1 + model.wheels.size()].world = body->world;
            for (auto& th : thrusters_)
                if (th.car == k) th.world = body->world;
        }
        for (int i = 0; i < 4; ++i)
        {
            if (!ready[i]) continue;
            wheelArch::FitRoad(body, model, sm.corner[i], travel[i], lift[i], firstUpdate_);
        }
    }
}

// One fixed step for every car: the ground under each tyre, the body's springs, the wheels.
void ScreamerScene::UpdateSuspension(float dt)
{
    if (suspModels_.empty() || physicsLegacy_) return; // legacy: wheels fixed to the chassis
    const float sgn = carFacing_ < 0.0f ? -1.0f : 1.0f; // model -> chassis axes
    const bool classicRace = std::any_of(cars_.begin(), cars_.end(), [](const CarState& car) { return car.ownContacts; });
    susp_.resize(cars_.size());
    static thread_local std::vector<uint32_t> faces;
    std::vector<float> leanTarget(cars_.size(), 1.0f);
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        const CollisionWorld::Box bk = CarBox(k);
        for (size_t j = k + 1; j < cars_.size(); ++j)
        {
            const float dx = cars_[j].pos.x - cars_[k].pos.x, dz = cars_[j].pos.z - cars_[k].pos.z;
            if (dx * dx + dz * dz > 100.0f || std::fabs(cars_[j].pos.y - cars_[k].pos.y) > 1.5f) continue;
            const float scale = std::max(0.25f, std::min(1.0f, FootprintGap(bk, CarBox(j)) / 0.3f));
            leanTarget[k] = std::min(leanTarget[k], scale);
            leanTarget[j] = std::min(leanTarget[j], scale);
        }
    }
    if (leanScale_.size() != cars_.size() || dt <= 0.0f) leanScale_ = leanTarget;
    for (size_t k = 0; k < cars_.size(); ++k) // fades out in ~30 ms, back in ~0.3 s
        leanScale_[k] += (leanTarget[k] - leanScale_[k]) *
                         (1.0f - std::exp(-dt / (leanTarget[k] < leanScale_[k] ? 0.03f : 0.3f)));
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        const CarState& c = cars_[k];
        const bool ai = classicRace && !c.external && !c.ownContacts;
        const bool reconstructed = models_[k % models_.size()].reconstructed;
        const bool opponent = ai && !reconstructed;
        const bool sliding = opponent && c.latVel != 0.0f; // sideways momentum imparted by contact
        const SuspensionModel& sm = suspModels_[k % suspModels_.size()];
        SuspensionState& s = susp_[k];
        const XMFLOAT3 P = c.pos, R = c.right, U = c.up, F = c.fwd;

        // Ground under each tyre: the wheel centre height over the chassis plane (along its up)
        // at which the tread rests on the highest point of the road under it, sampled across
        // the tread and along the lower arc of the tyre (+-0.75 r: a kerb or a step meets the
        // tyre up its arc before it is under the axle).
        float need[4], X[4], Z[4], rest[4];
        XMFLOAT3 origins[4], axles[4], directions[4];
        bool has[4];
        bool verge = false;
        for (int i = 0; i < 4; ++i)
        {
            const SuspensionCorner& q = sm.corner[i];
            has[i] = q.tyre >= 0;
            X[i] = sgn * q.x;
            Z[i] = sgn * q.z;
            rest[i] = q.rest;
            need[i] = q.radius;
            if (!has[i]) continue;
            const float st = i < 2 ? c.steer : 0.0f; // front wheels steer (XMMatrixRotationY)
            const float cs = std::cos(st), sn = std::sin(st);
            const XMFLOAT3 origin(P.x + R.x * X[i] + F.x * Z[i], P.y + R.y * X[i] + F.y * Z[i],
                                 P.z + R.z * X[i] + F.z * Z[i]);
            const XMFLOAT3 axle(sgn * (R.x * cs - F.x * sn), sgn * (R.y * cs - F.y * sn), sgn * (R.z * cs - F.z * sn));
            const XMFLOAT3 rolling(sgn * (R.x * sn + F.x * cs), sgn * (R.y * sn + F.y * cs), sgn * (R.z * sn + F.z * cs));
            origins[i] = origin;
            axles[i] = axle;
            directions[i] = rolling;
            if (reconstructed && CarInWorld(k) &&
                world_.TyreSupport(origin, axle, U, rolling, q.x0, q.x1, q.radius, need[i])) continue;
            // Legacy models keep their sampled support; also the fallback without a local road face.
            constexpr int kSamples = 21;
            float sx[kSamples], sy[kSamples], sz[kSamples], lift[kSamples];
            float xa = 1e9f, xb = -1e9f, za = 1e9f, zb = -1e9f;
            int n = 0;
            for (float u : {q.x0, 0.5f * (q.x0 + q.x1), q.x1})
                for (float a : {-0.75f, -0.5f, -0.25f, 0.0f, 0.25f, 0.5f, 0.75f})
                {
                    const float w = a * q.radius;
                    const float cx = sgn * (q.x + u * cs + w * sn), cz = sgn * (q.z - u * sn + w * cs);
                    sx[n] = P.x + R.x * cx + F.x * cz;
                    sy[n] = P.y + R.y * cx + F.y * cz;
                    sz[n] = P.z + R.z * cx + F.z * cz;
                    lift[n] = std::sqrt(q.radius * q.radius - w * w);
                    xa = std::min(xa, sx[n]), xb = std::max(xb, sx[n]);
                    za = std::min(za, sz[n]), zb = std::max(zb, sz[n]);
                    ++n;
                }
            if (CarInWorld(k)) world_.GatherSurface(xa - 0.01f, za - 0.01f, xb + 0.01f, zb + 0.01f, faces);
            else faces.clear(); // course car outside the loaded legs: its line's plane
            float best = -1e9f;
            for (int j = 0; j < n; ++j)
            {
                // The top layer under the tread (from 0.5 m below the chassis plane to below the
                // axle): a pavement or a kerb face over a road that runs on under it carries the
                // tyre (the face nearest to the plane was the hidden road).
                float h;
                if (world_.SurfaceTopIn(faces, sx[j], sz[j], sy[j] - 0.5f, sy[j] + 0.8f * q.radius, 100.0f, h) ||
                    world_.SurfaceHeightIn(faces, sx[j], sz[j], sy[j], h))
                    best = std::max(best, (h - sy[j]) * U.y + lift[j]);
            }
            if (best > -1e8f) need[i] = best;
            if (sliding && !faces.empty() &&
                VergeSupport(world_, origin, axle, U, rolling, q.x0, q.x1, q.radius, q.rest + kBump + kKerbRise,
                             q.rest, need[i]))
                verge = true;
        }
        // A car whose driver sets its ground too (the classic S1 model: the chassis rests on the
        // original's road blocks): a wheel rests on the drawn road up to a kerb's height over its
        // bump stop (c7: clamped to the bump stop, a wheel crossing a remaster kerb more than 80 mm
        // over the original faces at speed was drawn up to 18 mm into it; the springs now lift the
        // body over it, as for every other car). Its drawn box stays off the walls (src/Race.cpp).
        // While its driver throws it (the crash tumble) the wheels stay at rest in their arches.
        // Network drivers supply the chassis ground on both the sender and receivers.
        // After contact, a higher road layer beyond the tyre's reach must not lift
        // the shell away from that chassis. Use the same travel as the classic driver.
        // The local S2 driver also supplies its own height, including the
        // ballistic arc after a crest. The springs cannot reach a distant floor.
        const bool drivenS2 = surfaces_.game == 2 && c.external && !networkRace_ && !c.ownContacts;
        if (drivenS2 || c.ownContacts || (networkRace_ && c.external) || (sliding && !verge))
            for (int i = 0; i < 4; ++i)
                if (has[i])
                    need[i] = suspension::DrivenWheelSupport(need[i], rest[i], c.thrown);

        float target[3];
        const int corners = SuspensionPlane(need, rest, X, Z, has, target);

        // A wheel on a high lip can use the pitch and roll of the car as well
        // as its own travel. Allow one full stroke of body lift at the stop.
        const float vergeLift = sm.restHeave + kBump + kDroop;
        if (verge && corners == 4)
            LimitVergeTravel(need, rest, X, Z, target, vergeLift, kBump);

        const float supportPitch = target[1], supportRoll = target[2];
        if (reconstructed)
        {
            // Apply acceleration lean before the bump stops, not as a second visual
            // rotation afterwards that could push a solid fender through its tyre.
            target[1] -= std::tan(c.pitch * LeanScale(k));
            target[2] += std::tan(c.roll * LeanScale(k));
        }

        // The body on its springs, in world terms (height, slopes of the chassis frame plus the
        // body's offset over it): it follows the target with the frame's rate of change as long
        // as that rate changes smoothly (slopes, banking: no lag), and on its springs where it
        // jumps (kerbs, seams, contact pushes).
        const float fl = std::max(1e-3f, std::sqrt(F.x * F.x + F.z * F.z));
        const float rl = std::max(1e-3f, std::sqrt(R.x * R.x + R.z * R.z));
        const float frame[3] = {P.y, F.y / fl, R.y / rl};
        if (!s.ready)
        {
            for (int j = 0; j < 3; ++j)
            {
                s.body[j] = s.target[j] = frame[j] + target[j];
                s.bodyRate[j] = s.targetRate[j] = 0.0f;
            }
            s.ready = true;
        }
        else if (dt > 1e-4f)
        {
            // The chassis moved to another place in one step (course mode: a car's leg taken into
            // the player's placement of the legs, which differs per route by metres to
            // kilometres): the body goes with it, as it sits on its springs now. Followed on the
            // springs, it was drawn metres off its car for ~20 frames (round 3: LLRL / LLRR).
            // The same for the chassis' slopes: a car whose road changes from the collision world's
            // faces to its racing line's plane (or back) on a banked section turns by up to 30 deg
            // in one step (legs whose lines carry no bank there).
            // Also whenever the car's road changed between the world's faces and its line's plane.
            // And for a car whose driver places it on its own ground (the classic S1 model: the
            // chassis follows the original's road faces, as the original draws its body; its crash
            // tumble throws the whole car): the body goes with the chassis frame, the springs act on
            // the wheels' offsets only (a dip of the original's verge at speed is not a lag of the
            // body behind its car).
            const bool moved = (k < roadChanged_.size() && roadChanged_[k]) || c.thrown || c.ownContacts;
            for (int j = 0; j < 3; ++j)
            {
                const float jump = frame[j] - s.frame[j];
                if (moved || std::fabs(jump) > (j == 0 ? kTeleport : kTeleportSlope))
                {
                    s.body[j] += jump;
                    s.target[j] += jump;
                }
            }
            for (int j = 0; j < 3; ++j)
            {
                const float t = frame[j] + target[j];
                const float lim = kMaxTargetAccel[j] * dt;
                const float tRate = Clamp((t - s.target[j]) / dt, s.targetRate[j] - lim, s.targetRate[j] + lim);
                const float w = 2.0f * XM_PI * kHz[j];
                s.bodyRate[j] += (-w * w * (s.body[j] - t) - 2.0f * kDamping * w * (s.bodyRate[j] - tRate)) * dt;
                s.body[j] += s.bodyRate[j] * dt;
                s.target[j] = t;
                s.targetRate[j] = tRate;
            }
        }
        for (int j = 0; j < 3; ++j) s.frame[j] = frame[j];
        if (k < roadChanged_.size()) roadChanged_[k] = 0;
        s.heave = s.body[0] - frame[0];
        s.pitch = s.body[1] - frame[1];
        s.roll = s.body[2] - frame[2];

        // A contact can spin the car on a bank or carry the wheels onto a steep verge
        // faster than the body tilts. Take up only the excess angle before a single
        // bump stop lifts the whole car off the road.
        if (opponent && (sliding || c.yawOfs != 0.0f) && corners == 4)
        {
            float current[4], fitted[4];
            for (int i = 0; i < 4; ++i)
            {
                current[i] = need[i] - rest[i] - s.pitch * Z[i] - s.roll * X[i];
                fitted[i] = need[i] - rest[i] - target[1] * Z[i] - target[2] * X[i];
            }
            float blend = SuspensionTravelBlend(current, fitted, kBump + kDroop, sm.restHeave + kBump + kKerbRise);
            if (verge) blend = std::max(blend, VergeTiltBlend(current, fitted, vergeLift + kBump));
            if (blend > 0.0f)
            {
                s.pitch += blend * (target[1] - s.pitch);
                s.roll += blend * (target[2] - s.roll);
                s.body[1] = frame[1] + s.pitch;
                s.body[2] = frame[2] + s.roll;
            }
        }

        // Travel: a tyre beyond its bump stop lifts the body; one beyond full droop pulls it down
        // (the car is held on the road: the body does not fly off its wheels) as far as the
        // others' bump stops allow; what remains (a road twisted more than the travel) leaves
        // that tyre in the air.
        float lift = -1e9f, sink = -1e9f, room = 1e9f;
        for (int i = 0; i < 4; ++i)
        {
            if (!has[i]) continue;
            const float travel = need[i] - (rest[i] + s.heave + s.pitch * Z[i] + s.roll * X[i]);
            lift = std::max(lift, travel - kBump);
            sink = std::max(sink, -travel - kDroop);
            room = std::min(room, kBump - travel);
        }
        float move = 0.0f;
        if (lift > 0.0f) move = lift;
        else if (sink > 0.0f) move = -std::min(sink, std::max(0.0f, room));
        if (verge && corners == 4)
            move = VergeHeaveMove(s.heave, vergeLift, move, lift);
        if (move != 0.0f)
        {
            s.heave += move;
            s.body[0] += move;
            s.bodyRate[0] = move > 0.0f ? std::max(s.bodyRate[0], s.targetRate[0]) : std::min(s.bodyRate[0], s.targetRate[0]);
        }
        // The rebuilt model's sprung pose also determines its collision box.
        // Retain that pose for steering and contacts. Fit only the visible
        // shell and its wheels while the opponent recovers from an impact.
        s.contactHeave = s.heave;
        s.contactPitch = s.pitch;
        s.contactRoll = s.roll;
        // A spinning network car can still run out of stroke at one corner while
        // the springs catch up. Fit the drawn shell towards the transmitted plane
        // using the available stroke. Keep the integrated contact pose above.
        if (((networkRace_ && c.external) || drivenS2) && corners == 4)
            FitBankedBody(need, rest, X, Z, 0.0f, 0.0f, vergeLift, kBump, s.heave, s.pitch, s.roll);
        if (ai && reconstructed && corners == 4 && (c.latVel != 0.0f || c.yawOfs != 0.0f))
        {
            // Even a loaded wheel can cross a lip above the spring probe.
            // Fit only the visible pose to the full extent of the tread.
            bool ledge = false;
            for (int i = 0; i < 4 && CarInWorld(k); ++i)
            {
                const SuspensionCorner& q = sm.corner[i];
                float high = need[i];
                if (VergeSupport(world_, origins[i], axles[i], U, directions[i], q.x0, q.x1, q.radius,
                                 q.rest + kBump + kKerbRise, q.rest, high) && high > need[i])
                {
                    need[i] = high;
                    ledge = true;
                }
            }
            if (ledge) FitLedgeBody(need, rest, X, Z, vergeLift, kBump, s.heave, s.pitch, s.roll);
            else FitBankedBody(need, rest, X, Z, supportPitch, supportRoll, vergeLift, kBump, s.heave, s.pitch, s.roll);
        }
        // On a twisted bank a rival can load opposite corners even without
        // contact. Resolve the legacy height samples against the tread before
        // fitting the visual springs. The integrated contact pose stays intact.
        // A sharp change of grade on S2 can also leave the rear stops
        // carrying the shell while both fronts hang at full droop.
        const bool localS2 = surfaces_.game == 2 && !c.external && !c.ownContacts;
        if ((ai || localS2) && corners == 4 && s.heave > vergeLift && CarInWorld(k))
        {
            if (!reconstructed)
                for (int i = 0; i < 4; ++i)
                {
                    const SuspensionCorner& q = sm.corner[i];
                    float support;
                    if (world_.TyreSupport(origins[i], axles[i], U, directions[i], q.x0, q.x1, q.radius, support))
                        need[i] = support;
                }
            if (localS2)
                FitCrestTravel(need, rest, X, Z, vergeLift, s.heave, s.pitch, s.roll);
            else
                FitRivalTravel(need, rest, X, Z, vergeLift, kBump, s.heave, s.pitch, s.roll);
        }
        if (opponent && rivalPace_.At(k) && corners == 4 && CarInWorld(k))
        {
            // Legacy spring integration uses a sampled tread. Resolve narrow
            // seams against the full tyre only for the drawn body and wheels.
            const float availableLift = std::max(0.0f, vergeLift - s.heave);
            float extra = 0.0f;
            for (int i = 0; i < 4; ++i)
            {
                const SuspensionCorner& q = sm.corner[i];
                float support;
                if (!world_.TyreSupport(origins[i], axles[i], U, directions[i], q.x0, q.x1, q.radius, support)) continue;
                const float mount = rest[i] + s.heave + s.pitch * Z[i] + s.roll * X[i];
                need[i] = FitTreadSupport(need[i], support, mount, kDroop, availableLift, extra);
            }
            s.heave += extra;
        }
        for (int i = 0; i < 4; ++i)
        {
            const float attach = rest[i] + s.heave + s.pitch * Z[i] + s.roll * X[i];
            const float y = has[i] ? std::max(need[i], attach - kDroop) : attach;
            s.wheelY[i] = y;
            s.travel[i] = y - attach;
            s.onGround[i] = !has[i] || need[i] >= attach - kDroop;
        }
    }
}

// Cars touching side by side or nose to tail: their upper bodies, leaning by the acceleration
// roll / pitch about 0.55 m, would reach into each other (up to 38 mm in round 1 while the
// footprints touched): the lean drawn fades to a quarter as the footprints close in from 30 cm
// (the contacts and the footprints do not change).
float ScreamerScene::RestHeave(size_t car) const
{
    return suspModels_.empty() || physicsLegacy_ ? 0.0f : suspModels_[car % suspModels_.size()].restHeave;
}

float ScreamerScene::LeanScale(size_t car) const
{
    return car < leanScale_.size() ? leanScale_[car] : 1.0f;
}

// The body over the chassis frame: the plane of its springs (heave at the chassis origin,
// slopes forward and to the right), in chassis coordinates.
static XMMATRIX SpringPose(float heave, float pitch, float roll)
{
    XMVECTOR fwd = XMVector3Normalize(XMVectorSet(0.0f, pitch, 1.0f, 0.0f));
    XMVECTOR right = XMVector3Normalize(XMVectorSet(1.0f, roll, 0.0f, 0.0f));
    const XMVECTOR up = XMVector3Normalize(XMVector3Cross(fwd, right));
    right = XMVector3Normalize(XMVector3Cross(up, fwd));
    fwd = XMVector3Cross(right, up);
    XMMATRIX m;
    m.r[0] = XMVectorSetW(right, 0.0f);
    m.r[1] = XMVectorSetW(up, 0.0f);
    m.r[2] = XMVectorSetW(fwd, 0.0f);
    m.r[3] = XMVectorSet(0.0f, heave + kBodyPivot, 0.0f, 1.0f);
    return XMMatrixTranslation(0.0f, -kBodyPivot, 0.0f) * m;
}

XMMATRIX ScreamerScene::SuspendedBody(size_t car, bool forContacts) const
{
    if (car >= susp_.size() || !susp_[car].ready) return XMMatrixIdentity();
    const SuspensionState& s = susp_[car];
    return forContacts ? SpringPose(s.contactHeave, s.contactPitch, s.contactRoll) : SpringPose(s.heave, s.pitch, s.roll);
}

// The classic driver limits road height relative to its own chassis.
// Where a loaded wheel reaches that ceiling, the rendered kerb can still
// cross its tread. Fit the draws without changing the recorded springs.
void ScreamerScene::FitClassicPlayerWheels()
{
    if (physicsLegacy_ || suspModels_.empty()) return;
    const float sign = carFacing_ < 0 ? -1.f : 1.f;
    for (size_t k = 0; k < cars_.size() && k < susp_.size(); ++k)
    {
        const auto& car = cars_[k];
        const bool player = replay_ ? replay_->header.playerSlot == int(k) : car.ownContacts;
        if (!car.external || !player) continue;
        const auto& model = models_[k % models_.size()];
        const auto& s = susp_[k];
        if (!model.reconstructed || !model.flushFront || !s.ready || !CarInWorld(k)) continue;
        const auto& sm = suspModels_[k % suspModels_.size()];
        DrawItem* body = &draws_[carDrawStart_[k]];
        const XMVECTOR up = XMLoadFloat3(&car.up);
        float travel[4]{}, lift[4]{}, x[4]{}, z[4]{};
        bool complete = true, loaded = false;
        for (int i = 0; i < 4; ++i)
        {
            const auto& q = sm.corner[i];
            if (q.hub < 0 || !body[1 + q.hub].mesh.indexCount || !body[1 + q.tyre].mesh.indexCount ||
                (damage_.Ready() && (!XMMatrixIsIdentity(damage_.WheelTilt(k, q.tyre, 0)) ||
                                     !XMMatrixIsIdentity(damage_.WheelTilt(k, q.hub, 0)))))
            {
                complete = false;
                break;
            }
            x[i] = sign * q.x;
            z[i] = sign * q.z;
            const auto& tyre = body[1 + q.tyre];
            const float mount = q.rest + s.heave + s.pitch * z[i] + s.roll * x[i];
            const float compression = s.wheelY[i] - mount;
            if (compression > -kDroop + .0001f && s.wheelY[i] >= q.rest + kBump + kKerbRise - .0001f)
                lift[i] = world_.TreadOverlap(tyre.DisplayWorld(), q.tread, q.x0, q.x1, q.radius, .001f, kKerbRise);
            // The existing front presentation can also use a few millimetres
            // of compression when its outer shoulder reaches a seam.
            travel[i] = compression + lift[i] + XMVectorGetX(XMVector3Dot(up, XMLoadFloat3(&tyre.wheelShift)));
            loaded |= travel[i] > kBump + .0001f;
        }
        if (!complete) continue;
        float h = 0, p = 0, r = 0;
        if (loaded && suspension::KerbPlane(travel, x, z, h, p, r))
        {
            const XMMATRIX chassis(XMLoadFloat3(&car.right), up, XMLoadFloat3(&car.fwd),
                                   XMVectorSetW(XMLoadFloat3(&car.pos), 1));
            const XMMATRIX face = sign < 0 ? XMMatrixRotationY(XM_PI) : XMMatrixIdentity();
            XMStoreFloat4x4(&body->world, face * SpringPose(s.heave + h, s.pitch + p, s.roll + r) * chassis);
            if (model.lamps.indexCount) body[1 + model.wheels.size()].world = body->world;
            for (auto& th : thrusters_)
                if (th.car == k) th.world = body->world;
        }
        for (int i = 0; i < 4; ++i)
        {
            if (lift[i] <= 0) continue;
            const auto& q = sm.corner[i];
            const float room = kBump - travel[i] + lift[i] + h + p * z[i] + r * x[i];
            const auto delta = XMVectorScale(up, Clamp(room, 0, lift[i]));
            // Ghosts store the wheel world matrices and reapply the lateral shift.
            for (int part : {q.tyre, q.hub})
            {
                auto& w = body[1 + part].world;
                w._41 += XMVectorGetX(delta);
                w._42 += XMVectorGetY(delta);
                w._43 += XMVectorGetZ(delta);
            }
        }
    }
}

XMMATRIX ScreamerScene::BodyLocal(size_t car, bool forContacts) const
{
    const CarState& c = cars_[car];
    const CarModel& m = models_[car % models_.size()];
    const XMMATRIX face = carFacing_ < 0.0f ? XMMatrixRotationY(XM_PI) : XMMatrixIdentity();
    if (!forContacts && !physicsLegacy_ && !m.reconstructed && !m.contactShell.indexCount &&
        (c.pitch != 0 || c.roll != 0) && s2lean::Applies(surfaces_, track_, m.Shell(), indices_, vertices_))
    {
        const XMMATRIX chassis(XMLoadFloat3(&c.right), XMLoadFloat3(&c.up), XMLoadFloat3(&c.fwd),
                               XMVectorSetW(XMLoadFloat3(&c.pos), 1));
        const XMMATRIX springs = SuspendedBody(car, false);
        return s2lean::Limit(LeanScale(car), m.collisionPoints, world_, chassis, [&](float fraction) {
            const XMMATRIX lean = XMMatrixTranslation(0, -kBodyPivot, 0) * XMMatrixRotationZ(c.roll * fraction) *
                XMMatrixRotationX(c.pitch * fraction) * XMMatrixTranslation(0, kBodyPivot, 0);
            return face * lean * springs;
        });
    }
    const XMMATRIX lean = m.reconstructed && !physicsLegacy_ ? XMMatrixIdentity() :
        XMMatrixTranslation(0, -kBodyPivot, 0) * XMMatrixRotationZ(c.roll * LeanScale(car)) *
        XMMatrixRotationX(c.pitch * LeanScale(car)) * XMMatrixTranslation(0, kBodyPivot, 0);
    return face * lean * SuspendedBody(car, forContacts);
}

float ScreamerScene::WheelHeight(size_t car, size_t wheel) const
{
    const CarModel& m = models_[car % models_.size()];
    const float rest = wheel < m.wheels.size() ? m.wheels[wheel].offset.y : 0.0f;
    if (car >= susp_.size() || !susp_[car].ready || suspModels_.empty()) return rest;
    const SuspensionModel& sm = suspModels_[car % suspModels_.size()];
    const int corner = wheel < sm.wheelCorner.size() ? sm.wheelCorner[wheel] : -1;
    return corner < 0 ? rest : susp_[car].wheelY[corner];
}

float ScreamerScene::TyreContactHeight(size_t car, size_t wheel) const
{
    if (suspModels_.empty() || models_.empty()) return 0.0f;
    const SuspensionModel& sm = suspModels_[car % suspModels_.size()];
    const int corner = wheel < sm.wheelCorner.size() ? sm.wheelCorner[wheel] : -1;
    if (corner < 0 || sm.corner[corner].tyre < 0) return 0.0f;
    return WheelHeight(car, wheel) - sm.corner[corner].radius;
}

float ScreamerScene::TraceTravel(size_t car, size_t corner) const
{
    return car < susp_.size() && corner < 4 ? susp_[car].travel[corner] : 0.0f;
}

bool ScreamerScene::TraceOnGround(size_t car, size_t corner) const
{
    return car >= susp_.size() || corner >= 4 || susp_[car].onGround[corner];
}
