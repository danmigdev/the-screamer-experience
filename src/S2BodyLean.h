#pragma once

#include "CollisionWorld.h"
#include "Surfaces.h"

#include <algorithm>
#include <cmath>

namespace s2lean
{
// A pack may replace the road but leave the original SURF table in the
// scene, or add its own cars to the original grid. Pack vertices keep
// their material tag even when the pack contains no textures.
inline bool Applies(const SurfaceData& tags, MeshRange track, MeshRange shell,
                    const std::vector<uint32_t>& indices, const std::vector<Vertex>& vertices)
{
    if (tags.game != 2 || !tags.perFace || !track.indexCount || tags.trackStart != track.indexStart ||
        !shell.indexCount || size_t(shell.indexStart) + shell.indexCount > indices.size())
        return false;
    const uint32_t first = indices[shell.indexStart];
    return first < vertices.size() && (vertices[first].pattern & 0xffu) != kPatternPack;
}

// Only the additional acceleration lean is adjustable. The supplied pose
// includes facing, roll, spring travel and the rotation about the body pivot.
template<class Pose>
DirectX::XMMATRIX Limit(float amount, const std::vector<DirectX::XMFLOAT3>& points,
                        const CollisionWorld& road, DirectX::FXMMATRIX chassis, const Pose& pose)
{
    using namespace DirectX;
    const XMMATRIX requested = pose(amount);
    const float up = XMVectorGetY(chassis.r[1]);
    if (amount == 0 || !std::isfinite(amount) || !(up > 0) || points.empty()) return requested;

    // Project vertically onto the tilted chassis plane before looking up the
    // floor. An overhead bridge or a distant lower deck must not steer the pose.
    const float band = CollisionWorld::Box{}.clearance;
    // A shell edge can cross a road seam between its two sampled ends.
    constexpr float skin = 0.005f;
    auto clearance = [&](FXMMATRIX local) {
        const XMMATRIX world = local * chassis;
        float gap = skin;
        for (const XMFLOAT3& p : points)
        {
            const XMVECTOR v = XMLoadFloat3(&p);
            const float distance = XMVectorGetY(XMVector3TransformCoord(v, local)) / up;
            if (distance > band + gap) continue;
            XMFLOAT3 q;
            XMStoreFloat3(&q, XMVector3TransformCoord(v, world));
            const float plane = q.y - distance;
            float floor;
            if (road.SurfaceHeight(q.x, q.z, plane, floor) && std::fabs(floor - plane) <= band)
                gap = std::min(gap, q.y - floor);
        }
        return gap;
    };

    const float current = clearance(requested);
    if (current >= skin) return requested;
    XMMATRIX best = pose(0);
    const float neutral = clearance(best);
    if (neutral < skin)
    {
        // The two ends can dip in opposite directions. Probe the interior
        // as well and never deepen a deficit when both endpoints are low.
        float score = std::max(neutral, current);
        float t = neutral > current ? 0.0f : 1.0f;
        for (float step = .5f; step >= 1.0f / 1024; step *= .5f)
        {
            const float centre = t;
            for (float candidate : {centre + step, centre - step})
            {
                if (candidate < 0 || candidate > 1) continue;
                const float value = clearance(pose(candidate * amount));
                if (value > score || (value == score && candidate > t))
                {
                    score = value;
                    t = candidate;
                }
            }
        }
        return pose(t * amount);
    }
    float low = 0, high = amount;
    for (int step = 0; step < 10; ++step)
    {
        const float mid = (low + high) * 0.5f;
        const XMMATRIX trial = pose(mid);
        if (clearance(trial) >= skin)
        {
            low = mid;
            best = trial;
        }
        else high = mid;
    }
    return best;
}
}
