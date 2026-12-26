#pragma once

#include "CollisionWorld.h"

#include <algorithm>
#include <cmath>

namespace suspension
{
constexpr float kBump = 0.08f;   // compression to the bump stop (m)
constexpr float kDroop = 0.12f;  // extension to full droop (m)
constexpr float kKerbRise = 0.12f; // classic wheel probe above the bump stop (m)

// For a driver which supplies its own chassis height, the floor may be far
// below a wheel in flight, or a wall top may be above the reachable kerb.
inline float DrivenWheelSupport(float sample, float rest, bool thrown)
{
    return thrown ? rest : std::max(rest - kDroop, std::min(sample, rest + kBump + kKerbRise));
}

// Travel includes the extra support under each tread. Find the smallest
// change of roll that lets both sides of each axle share one stroke.
// Then pitch only as far as the two axles require. A twisted surface may
// have no solution without lifting an opposite wheel off its support.
inline bool KerbPlane(const float (&travel)[4], const float (&x)[4], const float (&z)[4],
                      float& heave, float& pitch, float& roll)
{
    if (std::fabs(z[0] - z[2]) < .001f) return false;
    float low = -1e9f, high = 1e9f;
    for (int i : {0, 2})
    {
        const float span = x[i] - x[i + 1];
        if (std::fabs(span) < .001f || z[i] != z[i + 1]) return false;
        const float slope = (travel[i] - travel[i + 1]) / span;
        const float range = (kBump + kDroop) / std::fabs(span);
        low = std::max(low, slope - range);
        high = std::min(high, slope + range);
    }
    if (low > high) return false;
    roll = std::clamp(0.0f, low, high);
    float rise[2];
    for (int i : {0, 2})
    {
        const float left = travel[i] - roll * x[i], right = travel[i + 1] - roll * x[i + 1];
        rise[i / 2] = std::max(std::max(left, right) - kBump, std::min(0.0f, std::min(left, right) + kDroop));
    }
    pitch = (rise[0] - rise[1]) / (z[0] - z[2]);
    heave = rise[0] - pitch * z[0];
    return true;
}
}

// Least squares plane through the wheel heights. The result gives heave
// at the chassis origin and rise per metre forward and to the right.
inline int SuspensionPlane(const float (&need)[4], const float (&rest)[4], const float (&X)[4], const float (&Z)[4],
                           const bool (&has)[4], float (&target)[3])
{
    double m[3][3] = {}, v[3] = {};
    int corners = 0;
    for (int i = 0; i < 4; ++i)
    {
        if (!has[i]) continue;
        ++corners;
        const double row[3] = {1.0, Z[i], X[i]};
        const double d = need[i] - rest[i];
        for (int a = 0; a < 3; ++a)
        {
            v[a] += row[a] * d;
            for (int b = 0; b < 3; ++b) m[a][b] += row[a] * row[b];
        }
    }
    target[0] = target[1] = target[2] = 0.0f;
    const double det = m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) -
                       m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) +
                       m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
    if (corners >= 3 && std::fabs(det) > 1e-9)
    {
        for (int col = 0; col < 3; ++col)
        {
            double mc[3][3];
            for (int a = 0; a < 3; ++a)
                for (int b = 0; b < 3; ++b) mc[a][b] = b == col ? v[a] : m[a][b];
            const double dc = mc[0][0] * (mc[1][1] * mc[2][2] - mc[1][2] * mc[2][1]) -
                              mc[0][1] * (mc[1][0] * mc[2][2] - mc[1][2] * mc[2][0]) +
                              mc[0][2] * (mc[1][0] * mc[2][1] - mc[1][1] * mc[2][0]);
            target[col] = float(dc / det);
        }
    }
    else if (corners > 0)
    {
        target[0] = float(v[0] / double(corners));
    }
    return corners;
}

// A sliding car can meet the lip of a verge between tread samples or above
// the normal wheel probe. Repeat the search from the axle at rest.
// Retain the sampled height whenever both probes are within ordinary reach.
inline bool VergeSupport(const CollisionWorld& world, DirectX::XMFLOAT3 origin, DirectX::XMFLOAT3 axle,
                         DirectX::XMFLOAT3 up, DirectX::XMFLOAT3 rolling, float x0, float x1, float radius,
                         float reach, float rest, float& need)
{
    origin.x += rest * up.x;
    origin.y += rest * up.y;
    origin.z += rest * up.z;
    float contact;
    if (!world.TyreSupport(origin, axle, up, rolling, x0, x1, radius, contact)) return false;
    contact += rest;
    if (need <= reach && contact <= reach) return false;
    need = contact;
    return true;
}

// A bank can meet the tyre between samples. Use extension back to
// neutral, then raise the drawn shell with the tyre. A loaded wheel
// already close to its arch must not compress any further.
inline float FitTreadSupport(float sampled, float support, float mount, float droop, float availableLift, float& lift)
{
    // At course-scale coordinates the two probes can disagree by roundoff.
    if (support <= std::max(sampled, mount - droop) + 0.0001f) return sampled;
    const float loaded = std::max(sampled, mount);
    lift = std::max(lift, std::min(availableLift, support - loaded));
    return std::min(support, loaded + lift);
}

// A tilted car can raise one wheel much farther than it can lift the whole
// body. Bound the common lift at each bump stop after fitting that tilt.
// Refit the mean height at the same pitch and roll for the four springs.
inline void LimitVergeTravel(float (&need)[4], const float (&rest)[4], const float (&x)[4], const float (&z)[4],
                             float (&target)[3], float lift, float bump)
{
    float excess = 0.0f;
    for (int i = 0; i < 4; ++i)
    {
        const float limit = rest[i] + target[1] * z[i] + target[2] * x[i] + lift + bump;
        const float clamped = std::min(need[i], limit);
        excess += need[i] - clamped;
        need[i] = clamped;
    }
    target[0] = std::min(target[0] - excess * 0.25f, lift);
}

// Even if all four wheels fit within one stroke, a lagging tilt can still
// put a single stop above the common lift limit. Take up only that angle.
inline float VergeTiltBlend(const float (&current)[4], const float (&fitted)[4], float reach)
{
    float blend = 0.0f;
    for (int i = 0; i < 4; ++i)
        if (current[i] > reach && fitted[i] < current[i])
            blend = std::max(blend, (current[i] - reach) / (current[i] - fitted[i]));
    return std::min(blend, 1.0f);
}

// The chassis can descend faster than the springs follow it. Take up the
// excess lift using the remaining compression at the most loaded corner.
inline float VergeHeaveMove(float heave, float limit, float move, float bumpFloor)
{
    return std::max(bumpFloor, std::min(move, limit - heave));
}

// A single high tread can leave the other three wheels at full droop.
// Tilt the drawn car towards the supported plane only as far as necessary
// to bring the body back within one stroke. A twisted surface can still
// require more lift. In that case the highest bump stop takes precedence.
inline void FitBankedBody(const float (&need)[4], const float (&rest)[4], const float (&x)[4], const float (&z)[4],
                          float slope, float bank, float limit, float bump, float& heave, float& pitch, float& roll)
{
    if (heave <= limit) return;
    float current[4], fitted[4];
    for (int i = 0; i < 4; ++i)
    {
        current[i] = need[i] - rest[i] - pitch * z[i] - roll * x[i];
        fitted[i] = need[i] - rest[i] - slope * z[i] - bank * x[i];
    }
    const float blend = VergeTiltBlend(current, fitted, limit + bump);
    pitch += blend * (slope - pitch);
    roll += blend * (bank - roll);
    heave = limit;
    for (int i = 0; i < 4; ++i)
        heave = std::max(heave, need[i] - rest[i] - pitch * z[i] - roll * x[i] - bump);
}

// Opposite corners on a twisted bank can demand incompatible body heights.
// Fit their common bank first, then bound only the unreachable part of each
// probe, as on a sliding verge. Preserve the spring pose inside its stroke.
inline void FitRivalTravel(float (&need)[4], const float (&rest)[4], const float (&x)[4], const float (&z)[4],
                           float limit, float bump, float& heave, float& pitch, float& roll)
{
    if (heave <= limit) return;
    const bool all[4] = {true, true, true, true};
    float plane[3];
    SuspensionPlane(need, rest, x, z, all, plane);
    LimitVergeTravel(need, rest, x, z, plane, limit, bump);
    FitBankedBody(need, rest, x, z, plane[1], plane[2], limit, bump, heave, pitch, roll);
}

// On a sharp crest the frame can turn faster than the springs. Bring
// the unloaded axle back to full droop while the loaded axle keeps its
// support. Only a twisted or unreachable bank needs the verge fallback.
inline void FitCrestTravel(float (&need)[4], const float (&rest)[4], const float (&x)[4], const float (&z)[4],
                           float limit, float& heave, float& pitch, float& roll)
{
    if (heave <= limit) return;
    // Each wheel has its own longitudinal offset. A shared axle line
    // can miss one tread even when the four measured heights are flat.
    const bool all[4] = {true, true, true, true};
    float plane[3];
    SuspensionPlane(need, rest, x, z, all, plane);
    if (plane[0] < limit)
    {
        float blend = (heave - limit) / (heave - plane[0]);
        bool reachable = true;
        for (int i = 0; i < 4; ++i)
        {
            const float current = need[i] - (rest[i] + heave + pitch * z[i] + roll * x[i]);
            const float fitted = need[i] - (rest[i] + plane[0] + plane[1] * z[i] + plane[2] * x[i]);
            const float stop = std::clamp(current, -suspension::kDroop, suspension::kBump);
            if (fitted < -suspension::kDroop || fitted > suspension::kBump)
            {
                reachable = false;
                break;
            }
            if (current != stop)
                blend = std::max(blend, (current - stop) / (current - fitted));
        }
        if (reachable)
        {
            // Stay inside the stop through the float round trip to wheelY.
            blend = std::min(1.0f, blend + 1e-6f);
            heave += blend * (plane[0] - heave);
            pitch += blend * (plane[1] - pitch);
            roll += blend * (plane[2] - roll);
            return;
        }
    }
    FitRivalTravel(need, rest, x, z, limit, suspension::kBump, heave, pitch, roll);
}

// The lip can be higher than the surface used for spring integration.
// Take up the compression first, then fit the tilt to the new contacts.
inline void FitLedgeBody(const float (&need)[4], const float (&rest)[4], const float (&x)[4], const float (&z)[4],
                         float limit, float bump, float& heave, float& pitch, float& roll)
{
    for (int i = 0; i < 4; ++i)
        heave = std::max(heave, need[i] - rest[i] - pitch * z[i] - roll * x[i] - bump);
    if (heave <= limit) return;
    const bool all[4] = {true, true, true, true};
    float plane[3];
    SuspensionPlane(need, rest, x, z, all, plane);
    FitBankedBody(need, rest, x, z, plane[1], plane[2], limit, bump, heave, pitch, roll);
}
