#include "S2TreeClearance.h"

#include "CollisionWorld.h"
#include "Vegetation.h"

#include <cmath>
#include <cfloat>

namespace s2trees
{
namespace
{
using DirectX::XMFLOAT3;

struct Bounds
{
    float x0 = FLT_MAX, z0 = FLT_MAX, x1 = -FLT_MAX, z1 = -FLT_MAX;
    void Add(float x, float z)
    {
        x0 = std::min(x0, x);
        z0 = std::min(z0, z);
        x1 = std::max(x1, x);
        z1 = std::max(z1, z);
    }
};

struct Footprint
{
    float scale = FLT_MAX, bottom = FLT_MAX;
    Bounds root, low;
};

// Clip both meshes at car and chase-camera height, including sloping branches whose
// upper endpoint is above the cut. The smallest instance covers all scales of this species.
void Measure(Footprint& f, const VegetationPrototype& p, const std::vector<Vertex>& vertices,
             const std::vector<uint32_t>& indices)
{
    auto visit = [&](auto edge) {
        auto mesh = [&](size_t start, size_t count) {
            if (start > indices.size() || count > indices.size() - start) return;
            for (size_t j = 0; j + 2 < count; j += 3)
                for (size_t k = 0; k < 3; ++k)
                {
                    uint32_t a = indices[start + j + k], b = indices[start + j + (k + 1) % 3];
                    if (a < vertices.size() && b < vertices.size()) edge(vertices[a].pos, vertices[b].pos);
                }
        };
        mesh(p.lod0Start, p.lod0Count);
        mesh(p.lod1Start, p.lod1Count);
    };
    visit([&](XMFLOAT3 a, XMFLOAT3) { f.bottom = std::min(f.bottom, a.y); });
    const float top = f.bottom + 3.5f / f.scale;
    visit([&](XMFLOAT3 a, XMFLOAT3 b) {
        if (a.y <= f.bottom + 0.1f / f.scale) f.root.Add(a.x, a.z);
        if (a.y <= top) f.low.Add(a.x, a.z);
        if ((a.y > top) == (b.y > top)) return;
        const float u = (top - a.y) / (b.y - a.y);
        f.low.Add(a.x + u * (b.x - a.x), a.z + u * (b.z - a.z));
    });
}

// Project onto segments, including the closing segment. A nearby bridge deck must
// not pull a tree from a different level across the bridge.
float Nearest(const std::vector<XMFLOAT3>& line, XMFLOAT3 root, CollisionWorld::Box& slab)
{
    float best = FLT_MAX;
    XMFLOAT3 a = line.back();
    for (const XMFLOAT3& b : line)
    {
        const float x = b.x - a.x, z = b.z - a.z, len2 = x * x + z * z;
        if (len2 > 1e-6f)
        {
            const float t = std::clamp(((root.x - a.x) * x + (root.z - a.z) * z) / len2, 0.0f, 1.0f);
            const XMFLOAT3 q{a.x + t * x, a.y + t * (b.y - a.y), a.z + t * z};
            const float dx = root.x - q.x, dz = root.z - q.z, d2 = dx * dx + dz * dz;
            if (d2 < best && std::fabs(root.y - q.y) <= 3.0f)
            {
                best = d2;
                const float inv = 1.0f / std::sqrt(len2);
                slab.base = q;
                slab.fwd = {x * inv, 0, z * inv};
                slab.right = {slab.fwd.z, 0, -slab.fwd.x};
                slab.up = {0, 1, 0};
            }
        }
        a = b;
    }
    return std::sqrt(best);
}
}

size_t ClearRoad(VegetationData& veg, const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                 const std::vector<XMFLOAT3>& line, const CollisionWorld& world)
{
    if (veg.Empty() || line.size() < 2 || world.Empty()) return 0;
    std::vector<Footprint> feet(veg.prototypes.size());
    for (const auto& inst : veg.instances)
        if (inst.proto < feet.size() && inst.scale > 0)
            feet[inst.proto].scale = std::min(feet[inst.proto].scale, inst.scale);
    for (size_t k = 0; k < feet.size(); ++k)
        if (feet[k].scale < FLT_MAX && veg.prototypes[k].kind != 4) // never slide an entire hedge strip
            Measure(feet[k], veg.prototypes[k], vertices, indices);

    size_t moved = 0;
    for (auto& inst : veg.instances)
    {
        if (inst.proto >= feet.size() || !(inst.scale > 0)) continue;
        const Footprint& f = feet[inst.proto];
        if (f.root.x0 > f.root.x1) continue;
        const float x = (f.root.x0 + f.root.x1) * 0.5f, z = (f.root.z0 + f.root.z1) * 0.5f;
        const float c = inst.cosYaw * inst.scale, s = inst.sinYaw * inst.scale;
        XMFLOAT3 root{inst.pos.x + x * c - z * s, inst.pos.y + f.bottom * inst.scale, inst.pos.z + x * s + z * c};
        CollisionWorld::Box slab;
        const float distance = Nearest(line, root, slab);
        constexpr float reach = 24.0f; // local verge search, including the outside of a bend
        if (distance > reach + inst.scale * veg.prototypes[inst.proto].radius + 1.0f) continue;
        const auto& r = slab.right;
        const float sign = ((root.x - slab.base.x) * r.x + (root.z - slab.base.z) * r.z < 0) ? -1.0f : 1.0f;
        const float dx = sign * r.x, dz = sign * r.z;
        const float u = dx * c + dz * s, v = dz * c - dx * s;
        const float width = u * (x - (u > 0 ? f.low.x0 : f.low.x1)) + v * (z - (v > 0 ? f.low.z0 : f.low.z1));
        const float padding = width + 0.65f; // lower branch sway and leaf flutter in Vegetation.hlsl
        if (distance >= reach + padding) continue;
        float left, right;
        world.SideRoom(slab, reach, left, right);
        float edge = sign < 0 ? left : right;
        if (edge >= reach)
        {
            // No barrier: follow connected ground until the verge ends or the layer changes.
            float y = slab.base.y;
            edge = 0;
            for (float d = 1.0f; d <= reach; d += 1.0f)
            {
                float next;
                if (!world.SurfaceHeight(slab.base.x + d * dx, slab.base.z + d * dz, y, next) ||
                    std::fabs(next - y) > 0.4f) break;
                y = next;
                edge = d;
            }
        }
        float move = edge + padding - distance;
        if (edge <= 0 || move <= 0.001f) continue;
        // Stop at the divider between adjacent stretches of the circuit.
        CollisionWorld::Box other;
        XMFLOAT3 dest{root.x + move * dx, root.y, root.z + move * dz};
        if (Nearest(line, dest, other) + 0.25f < distance + move) continue;
        inst.pos.x += move * dx;
        inst.pos.z += move * dz;
        ++moved;
    }
    return moved;
}
}
