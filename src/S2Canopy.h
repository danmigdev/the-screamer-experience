#pragma once

#include "Scene.h"

#include <algorithm>
#include <cmath>

namespace s2view
{
// Body coordinates in metres, with +X to the driver's left and -Z forward.
struct Canopy
{
    bool valid = false;
    DirectX::XMFLOAT3 cowl{}, header{}, bottomLeft{}, bottomRight{}, topLeft{}, topRight{};
    float rearZ = 0, leftX = 0, rightX = 0, roofY = 0;
};

inline Canopy Measure(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                      MeshRange body, MeshRange glass)
{
    using namespace DirectX;
    constexpr float extent = 20.f; // Outside a plausible car in model space.
    // The glass range is already separated from the opaque panels. Use the
    // winding, as shading normals can span the seam between two panes.
    const auto visit = [&](MeshRange range, auto triangle) {
        const size_t end = size_t(range.indexStart) + range.indexCount;
        if (!range.indexCount || range.indexCount % 3 || end > indices.size()) return false;
        for (size_t i = range.indexStart; i < end; i += 3)
        {
            XMFLOAT3 p[3];
            for (size_t j = 0; j < 3; ++j)
            {
                const auto index = indices[i + j];
                if (index >= vertices.size()) return false;
                p[j] = vertices[index].pos;
                if (!(std::abs(p[j].x) < extent && std::abs(p[j].y) < extent && std::abs(p[j].z) < extent))
                    return false;
            }
            const XMVECTOR a = XMLoadFloat3(p);
            const XMVECTOR cross = XMVector3Cross(XMLoadFloat3(p + 1) - a, XMLoadFloat3(p + 2) - a);
            if (XMVectorGetX(XMVector3LengthSq(cross)) < 1e-12f) continue;
            XMFLOAT3 normal;
            XMStoreFloat3(&normal, XMVector3Normalize(cross));
            triangle(p, normal);
        }
        return true;
    };

    // Cut the panes on the car's centre plane. Glass roofs and rear
    // windows can be higher than the front header.
    Canopy c;
    c.cowl.z = c.rearZ = extent;
    c.header.z = -extent;
    const auto section = [&](const XMFLOAT3* p, XMFLOAT3 n) {
        if (n.y <= 0 || (n.z >= -.20f && n.z <= .15f)) return;
        for (int j = 0; j < 3; ++j)
        {
            const auto& a = p[j];
            const auto& b = p[(j + 1) % 3];
            if (a.x * b.x > 0 || a.x == b.x) continue;
            const float s = a.x / (a.x - b.x);
            const XMFLOAT3 point{0, a.y + s*(b.y - a.y), a.z + s*(b.z - a.z)};
            if (n.z > 0) c.rearZ = std::min(c.rearZ, point.z);
            else
            {
                if (point.z < c.cowl.z) c.cowl = point;
                if (point.z > c.header.z) c.header = point;
            }
        }
    };
    if (!visit(glass, section)) return {};
    const float rise = c.header.y - c.cowl.y;
    if (rise < .1f || c.header.z <= c.cowl.z || c.rearZ == extent || c.rearZ <= c.header.z) return {};

    // Sample the cabin a quarter of the way back from the header.
    // Project on YZ for the two side windows, XZ for the overhead panel.
    const float z = c.header.z + .25f*(c.rearZ - c.header.z);
    const float y = c.cowl.y + .60f*rise;
    const auto probe = [&](const XMFLOAT3* p, bool side) {
        const auto u = [side](XMFLOAT3 v) { return side ? v.y : v.x; };
        const auto depth = [side](XMFLOAT3 v) { return side ? v.x : v.y; };
        const float ax = u(p[1]) - u(p[0]), az = p[1].z - p[0].z;
        const float bx = u(p[2]) - u(p[0]), bz = p[2].z - p[0].z;
        const float dx = (side ? y : 0) - u(p[0]), dz = z - p[0].z;
        const float det = ax*bz - bx*az;
        if (std::abs(det) < 1e-8f) return;
        const float s = (dx*bz - bx*dz) / det, t = (ax*dz - dx*az) / det;
        if (s < -1e-5f || t < -1e-5f || s + t > 1.00001f) return;
        const float hit = depth(p[0])*(1-s-t) + depth(p[1])*s + depth(p[2])*t;
        if (side)
        {
            c.leftX = std::max(c.leftX, hit);
            c.rightX = std::min(c.rightX, hit);
        }
        else c.roofY = std::max(c.roofY, hit);
    };
    const auto roof = [&](const XMFLOAT3* p, XMFLOAT3 n) {
        if (n.y > .2f) probe(p, false);
    };
    const auto pane = [&](const XMFLOAT3* p, XMFLOAT3 n) {
        roof(p, n);
        if (std::abs(n.x) > .5f) probe(p, true);
        // Keep the curved corners. Exact top or bottom height alone
        // would select only the narrow central panel on some screens.
        if (n.z >= -.20f || n.y <= 0 || std::abs(n.x) > .55f) return;
        for (int j = 0; j < 3; ++j)
        {
            const auto& v = p[j];
            const bool low = v.y < c.cowl.y + .30f*rise;
            if (!low && v.y <= c.header.y - .30f*rise) continue;
            auto& left = low ? c.bottomLeft : c.topLeft;
            auto& right = low ? c.bottomRight : c.topRight;
            if (v.x > left.x) left = v;
            if (v.x < right.x) right = v;
        }
    };
    if (!visit(glass, pane) || !visit(body, roof)) return {};
    if (c.roofY <= y || c.leftX <= 0 || c.rightX >= 0 || c.bottomLeft.x <= 0 || c.bottomRight.x >= 0 ||
        c.topLeft.x <= 0 || c.topRight.x >= 0) return {};
    c.valid = true;
    return c;
}
}
