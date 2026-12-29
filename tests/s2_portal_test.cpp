#include "S2Portal.h"

#include <cassert>
#include <cmath>
#include <cstdio>

namespace
{
struct Corner
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;

    Corner()
    {
        auto point = [this](float x, float y, float z) {
            Vertex v{};
            v.pos = {x, y, z};
            v.uv = {100 + x + y, 80 - 2 * y};
            v.pattern = kPatternAtlas;
            v.color = 0xffffffffu;
            v.texSize = 0x00ff00ff;
            vertices.push_back(v);
        };
        // Isolated triangle ending just short of an inward-facing side.
        point(-3, 6, 0);
        point(0, 0, 0);
        point(0, 3, 0);
        point(.12f, 0, 4);
        point(.12f, 3, 4);
        point(.12f, 3, -.05f);
        point(.12f, 0, -.05f);
        indices = {0, 1, 2, 3, 4, 5, 3, 5, 6};
    }

    size_t Close() { return s2portal::CloseCorners(vertices, indices, {0, uint32_t(indices.size())}); }
};

bool Near(float a, float b) { return std::abs(a - b) < 1e-5f; }
}

int main()
{
    Corner c;
    const auto old = c.indices;
    assert(c.Close() == 1);
    assert(c.indices == old && c.vertices.size() == 7);
    const auto& v = c.vertices;
    assert(Near(v[1].pos.x, v[6].pos.x) && Near(v[2].pos.x, v[5].pos.x));
    assert(Near(v[1].pos.y, -.24f) && v[2].pos.y == 3 && v[0].pos.x == -3);
    for (const auto& p : v)
    {
        assert(Near(p.uv.x, 100 + p.pos.x + p.pos.y));
        assert(Near(p.uv.y, 80 - 2 * p.pos.y));
    }
    assert(c.Close() == 0);

    Corner rotated;
    for (auto& p : rotated.vertices) std::swap(p.pos.x, p.pos.z);
    for (size_t i = 0; i < rotated.indices.size(); i += 3)
        std::swap(rotated.indices[i], rotated.indices[i + 2]);
    assert(rotated.Close() == 1 && Near(rotated.vertices[1].pos.z, .12f));

    Corner hd, tagged;
    for (auto& p : hd.vertices) p.pattern |= 23u << 16;
    assert(hd.Close() == 1 && hd.vertices[1].pattern == (kPatternAtlas | (23u << 16)));
    tagged.vertices[2].pattern |= kTerrainBlendSurfaceTag << kSurfaceTagShift;
    assert(!tagged.Close());

    Corner cutout, shared, repeated, distant, reversed, open, high, overlap, shortTrack;
    cutout.vertices[2].pattern = kPatternAtlasAlpha;
    shared.indices.insert(shared.indices.end(), {0, 2, 6});
    repeated.indices.insert(repeated.indices.end(), {3, 5, 6});
    for (size_t i = 3; i < 7; ++i) distant.vertices[i].pos.x += 1;
    std::swap(reversed.indices[7], reversed.indices[8]);
    open.vertices[5].pos.z = open.vertices[6].pos.z = .1f;
    high.vertices[5].pos.y += 1;
    overlap.vertices[5].pos.x = overlap.vertices[6].pos.x = -.03f;
    assert(!cutout.Close() && !shared.Close() && !repeated.Close() && !distant.Close());
    assert(!reversed.Close() && !open.Close() && !high.Close() && !overlap.Close());
    // Each side is valid alone. With both present the gap is ambiguous.
    Corner other, ambiguous, steep;
    for (size_t i = 3; i < 7; ++i)
    {
        other.vertices[i].pos.x = .08f;
        ambiguous.vertices.push_back(other.vertices[i]);
    }
    ambiguous.indices.insert(ambiguous.indices.end(), {7, 8, 9, 7, 9, 10});
    assert(other.Close() == 1 && Near(other.vertices[1].pos.x, .08f));
    assert(!ambiguous.Close() && ambiguous.vertices[1].pos.x == 0);
    // The gap fits but continuing this slope would lower the base too far.
    steep.vertices[0].pos.y = 12;
    assert(!steep.Close() && steep.vertices[1].pos.y == 0);
    Corner folded, masked, flipped, orphan;
    folded.vertices[4].pos.x += 1;
    masked.vertices[4].pattern = kPatternAtlasAlpha;
    std::swap(flipped.indices[4], flipped.indices[5]);
    std::rotate(orphan.indices.begin(), orphan.indices.begin() + 3, orphan.indices.end());
    assert(!folded.Close() && !masked.Close() && !flipped.Close());
    assert(!s2portal::CloseCorners(orphan.vertices, orphan.indices, {3, 6}));
    auto& t = shortTrack;
    assert(!s2portal::CloseCorners(t.vertices, t.indices, {3, 6}));
    assert(!s2portal::CloseCorners(t.vertices, t.indices, {0, 12}));
    t.indices[4] = 100;
    assert(!t.Close());
    std::puts("S2 portal corner checks passed");
}
