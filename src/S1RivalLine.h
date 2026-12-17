#pragma once

#include "ClassicDriving.h"
#include <algorithm>
#include <cmath>

// A line can run outside the drivable faces for a whole bend. Find room
// for the car on the same road, then ease onto that parallel line before
// the verge. The input is a closed line sampled in metres, with its final
// (wrap) distance in the extra element of dist.
inline bool S1KeepLineOnRoad(const ClassicTrackArea& road, float halfWidth,
                             const std::vector<DirectX::XMFLOAT3>& points, const std::vector<float>& dist,
                             std::vector<DirectX::XMFLOAT3>& result)
{
    using namespace DirectX;
    const size_t n = points.size();
    if (n < 4 || dist.size() != n + 1 || road.Empty() || !(dist.back() > 0)) return false;
    auto normal = [&](size_t i) {
        const auto& a = points[(i + n - 1) % n];
        const auto& b = points[(i + 1) % n];
        const float dx = b.x - a.x, dz = b.z - a.z;
        const float scale = 1.0f / std::max(0.001f, std::sqrt(dx * dx + dz * dz));
        return XMFLOAT2(dz * scale, -dx * scale);
    };
    std::vector<float> offsets;
    const float clearance = halfWidth + 0.5f;
    for (size_t i = 0; i < n; ++i)
    {
        const auto& p = points[i];
        if (road.At(p.x, p.z) != ClassicSurface::Off) continue;
        const auto r = normal(i);
        float shift = 0.0f;
        for (float d = 0.25f; d <= 8.0f && !shift; d += 0.25f)
            for (float side : {1.0f, -1.0f})
            {
                const float x = p.x + side * d * r.x, z = p.z + side * d * r.y;
                float y;
                if (road.At(x, z) == ClassicSurface::Road && road.Height(x, z, p.y, y) &&
                    std::fabs(y - p.y) < 2.0f && road.WallLineDistance(x, z) >= clearance)
                {
                    shift = side * d;
                    break;
                }
            }
        if (!shift) return false;
        if (offsets.empty()) offsets.resize(n);
        // Spread the change over the approach, using distance along the
        // line rather than the number of samples on either side.
        const float span = 15.0f * std::fabs(shift);
        for (size_t j = 0; j < n; ++j)
        {
            const float delta = std::fabs(dist[j] - dist[i]);
            const float t = std::min(delta, dist.back() - delta) / span;
            if (t >= 1.0f) continue;
            const float v = shift * (1.0f - t * t * (3.0f - 2.0f * t));
            if (std::fabs(v) > std::fabs(offsets[j])) offsets[j] = v;
        }
    }
    if (offsets.empty()) return false;
    auto corrected = points;
    for (size_t i = 0; i < n; ++i)
    {
        if (!offsets[i]) continue;
        auto& p = corrected[i];
        const auto r = normal(i);
        p.x += offsets[i] * r.x;
        p.z += offsets[i] * r.y;
        float y;
        if (road.At(p.x, p.z) == ClassicSurface::Off || !road.Height(p.x, p.z, p.y, y) ||
            std::fabs(y - p.y) >= 2.0f) return false;
        // Keep the original line height at the two joins.
        p.y += (y - p.y) * std::min(1.0f, std::fabs(offsets[i]) / clearance);
    }
    result = std::move(corrected);
    return true;
}
