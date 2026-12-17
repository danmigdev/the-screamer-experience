#pragma once

#include "CollisionWorld.h"

#include <algorithm>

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
