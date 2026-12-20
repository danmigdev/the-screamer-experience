#pragma once

#include "CarFinish.h"
#include "Environment.h"

#include <algorithm>
#include <cmath>

namespace roadBounce
{
#include "../shaders/RoadBounce.hlsli"

// Estimate the light falling on the road under this draw. Use the same
// fixture cone and range window as the road pass, with Lambertian incidence.
// Car beams and other emissive vehicle parts cannot illuminate this probe.
inline DirectX::XMFLOAT4 Sample(const DrawItem& item, const LocalLightConstants& lights,
                                const EnvironmentParams& env)
{
    using DirectX::XMFLOAT3;
    using DirectX::XMFLOAT4;
    if (env.darkness <= 0.0f || (item.flags & (kDrawGhost | kDrawGlassOverlay | kDrawCarGlass))) return {};
    const float role = item.extra.x;
    const bool body = carFinish::FinishShell(role);
    const bool wheel = role == carFinish::kFinishTyre || role == carFinish::kFinishHub;
    if (!body && !wheel && role != carFinish::kArchWheel) return {};

    // A shell's origin is at road level. A spinning hub has no stable local
    // up axis, so use the centre and measured radius for the wheel probe.
    const auto m = item.DisplayWorld();
    const float radius = body ? 0.0f : (wheel ? item.extra.y : item.extra.w);
    const XMFLOAT3 road(m._41, m._42 - radius, m._43);
    const XMFLOAT3 up = body ? XMFLOAT3(m._21, m._22, m._23) : XMFLOAT3(0, 1, 0);
    XMFLOAT3 sum{};
    auto add = [&](const XMFLOAT4& pos, const XMFLOAT4& dir, const XMFLOAT4& colour) {
        const float x = pos.x - road.x, y = pos.y - road.y, z = pos.z - road.z;
        const float d2 = x * x + y * y + z * z;
        const float r2 = pos.w * pos.w;
        const float incidence = x * up.x + y * up.y + z * up.z;
        if (d2 >= r2 || incidence <= 0.0f || colour.w <= dir.w) return;
        const float inv = 1.0f / std::sqrt(d2);
        const float facing = -(x * dir.x + y * dir.y + z * dir.z) * inv;
        if (facing <= dir.w) return;
        const float t = std::min(1.0f, (facing - dir.w) / (colour.w - dir.w));
        const float cone = t * t * (3.0f - 2.0f * t);
        const float q = d2 / r2, window = 1.0f - q * q;
        const float flux = incidence * inv * cone * window * window / (1.0f + env.look.lampFalloff * q);
        sum.x += colour.x * flux;
        sum.y += colour.y * flux;
        sum.z += colour.z * flux;
    };
    for (uint32_t k = 0; k < lights.count; ++k)
        if (lights.params[k].z == float(LampKind::Fixture))
            add(lights.posRange[k], lights.dirCos[k], lights.colorCos[k]);
    for (uint32_t k = 0; k < lights.poolCount; ++k)
        add(lights.poolPosRange[k], lights.poolDirCos[k], lights.poolColorCos[k]);

    // Bound the return of overlapping lights without clipping the tint.
    const float peak = std::max({sum.x, sum.y, sum.z});
    if (peak <= 0.0f) return {};
    // On the shell the clear coat attenuates the diffuse return. Let it
    // rise sooner, bounded by the width of the shadow fade so that a
    // brighter surface never finishes darker. Keep rubber and hubs subdued.
    const float response = body ? 0.42f / (0.20f + peak) : 0.28f / (1.0f + peak);
    const float gain = response * env.darkness * env.darkness * (1.0f - 0.25f * env.wetness);
    return XMFLOAT4(sum.x * gain, sum.y * gain, sum.z * gain, road.y);
}
}
