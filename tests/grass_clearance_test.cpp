#include "Scene.h"
#include "Vegetation.h"

#include <cstdio>

using namespace DirectX;

namespace
{
// Two triangles of turf and a finite, two-sided wall standing across
// the middle of the patch. No other objects can cover the roots.
struct Patch
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    GrassField field;

    void Point(float x, float y, float z, uint32_t pattern)
    {
        Vertex v = {};
        v.pos = {x, y, z};
        v.pattern = pattern;
        v.color = 0xFFFFFFFFu;
        indices.push_back(uint32_t(vertices.size()));
        vertices.push_back(v);
    }

    Patch(float bottom, uint32_t pattern, bool withWall = true)
    {
        Point(-9, 0, -9, 5);
        Point(-9, 0, 9, 5);
        Point(9, 0, 9, 5);
        Point(-9, 0, -9, 5);
        Point(9, 0, 9, 5);
        Point(9, 0, -9, 5);
        if (withWall)
        {
            Point(0, bottom, -4, pattern);
            Point(0, bottom + 2, -4, pattern);
            Point(0, bottom + 2, 4, pattern);
            Point(0, bottom, -4, pattern);
            Point(0, bottom + 2, 4, pattern);
            Point(0, bottom, 4, pattern);
        }
        field.Build(vertices, indices, {0, 1}, uint32_t(indices.size()));
    }
};
}

int main()
{
    int failed = 0;
    auto check = [&](bool ok, const char* text) {
        std::printf("%s %s\n", ok ? "PASS" : "FAIL", text);
        if (!ok) ++failed;
    };
    Patch plain(0, 5, false);
    check(plain.field.MaskedCells() == 0 && plain.field.FarClearance()[0] == 0, "open grass grows in both bands");
    for (uint32_t pattern : {0u, 5u, 6u})
    {
        Patch verge(0, pattern);
        std::vector<GrassTile> tiles;
        XMFLOAT4X4 view;
        XMStoreFloat4x4(&view, XMMatrixScaling(0.05f, 0.05f, 0.05f));
        verge.field.Select({0, 1, 0}, view, tiles, 1024);
        int left = 0, right = 0, beyond = 0, leaked = 0;
        for (const auto& t : tiles)
        {
            for (int i = 0; i < 64; ++i)
            {
                if (((i < 32 ? t.maskLo : t.maskHi) >> (i % 32)) & 1u) continue;
                float x, z;
                uint32_t hash;
                GrassCellPoint(t.cellX + i % 8, t.cellZ + i / 8, x, z, hash);
                if (std::abs(x) > 8 || std::abs(z) > 8) continue;
                const bool first = x < z;
                if (first != (t.tri == 0)) continue;
                if (std::abs(z) < 4 && std::abs(x) < 1) ++leaked;
                if (std::abs(z) > 6 && std::abs(x) < 1) ++beyond;
                if (x < -3) ++left;
                if (x > 3) ++right;
            }
        }
        check(!leaked && verge.field.MaskedCells() > 0, "roots on both sides leave room for moving tips");
        check(left && right && beyond, "the wall ends and the open verge still grow grass");
        check(verge.field.FarClearance()[0] > 0 && verge.field.FarClearance()[3] > 0, "far cards respect the wall");
        check(verge.field.GroundTriangles() == plain.field.GroundTriangles(), "the ground material remains visible");
    }
    for (float height : {-6.0f, 5.0f})
    {
        Patch other(height, 5);
        check(!other.field.MaskedCells() && !other.field.FarClearance()[0], "a barrier on another level has no effect");
    }
    return failed ? 1 : 0;
}
