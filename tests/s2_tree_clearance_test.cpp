// Invented terrain and plants only. No renderer or installed content is needed.
#include "CollisionWorld.h"
#include "S2TreeClearance.h"
#include "S2TreeModel.h"
#include "S2Trees.h"

#include <cstdio>
#include <cstdlib>

namespace
{
using V = DirectX::XMFLOAT3;

void Check(bool ok, const char* message)
{
    if (!ok)
    {
        std::fprintf(stderr, "FAIL: %s\n", message);
        std::exit(1);
    }
}

void Placement()
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    auto quad = [&](V a, V b, V c, V d) {
        const auto start = uint32_t(vertices.size());
        for (V p : {a, b, c, d}) vertices.push_back({p, {}, {}, 0xffffffffu, kPatternFlat});
        for (auto k : {0u, 1u, 2u, 2u, 1u, 3u}) indices.push_back(start + k);
    };
    // The accessible deck ends on the left. The two other layers continue past it.
    quad({-18, 0, -12}, {-18, 0, 12}, {18, 0, -12}, {18, 0, 12});
    for (float y : {-1.25f, 1.25f})
        quad({-30, y, -12}, {-30, y, 12}, {30, y, -12}, {30, y, 12});
    quad({12, 0, -10}, {12, 2, -10}, {12, 0, 10}, {12, 2, 10});
    quad({5, 5, -10}, {5, 8, -10}, {5, 5, 10}, {5, 8, 10}); // overhead
    CollisionWorld world;
    CollisionWorld::BuildInput input;
    input.vertices = &vertices;
    input.indices = &indices;
    input.range = {0, uint32_t(indices.size())};
    input.keepNear = {{0, 0, 0}};
    world.Build(input);

    // Offset foot at (2,-4,3). Only LOD1 has a low branch reaching z=7.
    // The high crown must not inflate the low footprint.
    vertices.clear();
    for (V p : {V{2,-4,2}, V{2,-4,4}, V{2,7,3}, V{2,-3,7}, V{2,5,-12}, V{2,6,16}})
        vertices.push_back({p, {}, {}, 0xffffffffu, kPatternFlat});
    indices = {0,1,2, 2,4,5, 1,3,2};
    VegetationData veg;
    veg.prototypes = {{0, 0, 6, 6, 3, {}, 16, 11}, {4, 0, 6, 6, 3, {}, 16, 11}};
    auto tree = [](float x) { return VegetationInstance{{x, 6, -3}, 0, 1, 1.5f, 0, 123}; };
    veg.instances = {tree(13), tree(-5.5f), tree(13), tree(13), tree(42)};
    veg.instances[2].pos.y += 10;
    veg.instances[3].proto = 1;
    const std::vector<V> line = {{0, 0, -60}, {0, 0, 60}};
    Check(s2trees::ClearRoad(veg, vertices, indices, line, world) == 2, "one plant per side moved");
    const auto& right = veg.instances[0];
    const float branch = right.pos.x - 7 * right.scale;
    const float foot = veg.instances[1].pos.x - 2 * veg.instances[1].scale;
    Check(branch > 12.4f && branch < 13, "rotated low branch clears barrier with wind room");
    Check(foot < -18.4f && foot > -19, "left root clears the connected verge only");
    Check(right.pos.y == 6 && right.pos.z == -3 && right.tint == 123, "height, station and tint retained");
    Check(veg.instances[2].pos.x == 13 && veg.instances[3].pos.x == 13 && veg.instances[4].pos.x == 42,
          "other deck, hedge and distant tree stay in place");
    Check(s2trees::ClearRoad(veg, vertices, indices, line, world) == 0, "repeated placement is stable");
    veg.instances = {tree(13)};
    const std::vector<V> parallel = {{0, 0, -60}, {0, 0, 60}, {18, 0, 60}, {18, 0, -60}};
    Check(s2trees::ClearRoad(veg, vertices, indices, parallel, world) == 0 && veg.instances.front().pos.x == 13,
          "do not push a tree across the divider onto a return straight");
}

void ElevatedBank()
{
    auto place = [](float offset, uint32_t material, bool shelf, float lean, bool fill = false, float divider = 0) {
        std::vector<Vertex> vertices;
        std::vector<uint32_t> indices;
        auto quad = [&](V a, V b, V c, V d, uint32_t pattern) {
            const auto start = uint32_t(vertices.size());
            for (V p : {a, b, c, d}) vertices.push_back({p, {}, {}, 0xffffffffu, pattern});
            for (auto k : {0u, 1u, 2u, 2u, 1u, 3u}) indices.push_back(start + k);
        };
        quad({-16,0,-12}, {-16,0,12}, {16,0,-12}, {16,0,12}, kPatternAtlas);
        if (shelf) quad({5,6,-3}, {5,6,3}, {7,6,-3}, {7,6,3}, kPatternAtlas);
        if (fill)
            for (size_t j = 4; j < vertices.size(); ++j) vertices[j].color = 0xfeffffffu;
        if (divider > 0) quad({divider,4,-3}, {divider,4,3}, {divider,9,-3}, {divider,9,3}, kPatternAtlas);
        const float bottom = 6 + offset + lean, top = 6 + offset - lean;
        quad({bottom,0,-5}, {bottom,0,5}, {top,12,-5}, {top,12,5}, material);
        CollisionWorld world;
        CollisionWorld::BuildInput input;
        input.vertices = &vertices;
        input.indices = &indices;
        input.range = {0, uint32_t(indices.size())};
        input.keepNear = {{0, 0, 0}};
        world.Build(input);
        // A rotated prototype with its root away from the origin. Both feet start at (6,6,0).
        quad({2,-4,2.8f}, {2,-4,3.2f}, {2,4,2.8f}, {2,4,3.2f}, kPatternFlat);
        VegetationData veg;
        veg.prototypes = {{0, input.range.indexCount, 6, 0, 0, {}, 10, 8}};
        veg.instances.assign(2, VegetationInstance{{10.5f,12,-3}, 0, 1, 1.5f, 0, 123});
        const std::vector<V> line = {{0,0,-8}, {0,0,8}};
        s2trees::ClearRoad(veg, vertices, indices, line, world, input.range, 1);
        Check(veg.instances.size() == 2 && veg.instances[0].pos.x == 10.5f, "leave the original tree alone");
        const auto& tree = veg.instances.back();
        Check(tree.pos.y == 12 && tree.pos.z == -3 && tree.tint == 123, "height and station retained");
        return tree.pos.x - 4.5f;
    };
    Check(std::abs(place(2, kPatternAtlas, false, 1) - 8.3f) < .001f, "seat the floating replacement on its bank");
    Check(std::abs(place(2, kPatternAtlas | (7u << 16), false, 1) - 8.3f) < .001f, "HD uses the same bank");
    Check(place(2, kPatternAtlas, true, 1, true) == 6, "retain a shelf omitted from the driving mesh");
    Check(place(2, kPatternAtlas, false, 1, false, 7) == 6, "never cross a divider to find support");
    Check(place(2, kPatternAtlas, false, 1, false, 8.15f) == 6, "never cross a divider while seating the foot");
    Check(std::abs(place(2, kPatternAtlas, false, 1, false, 9) - 8.3f) < .001f, "stop short of a distant divider");
    Check(place(2, kPatternAtlas, true, 1) == 6, "leave a supported root on its shelf");
    Check(place(2, kPatternAtlas | 0x4000u, false, 1) == 6, "preserve non-HD flags");
    Check(place(2, kPatternAtlasAlpha, false, 1) == 6, "ignore foliage and cutouts");
    Check(place(2, kPatternAtlas, false, 0) == 6, "ignore vertical walls");
    Check(place(7, kPatternAtlas, false, 1) == 6, "ignore distant banks");
    Check(place(-2, kPatternAtlas, false, 1) == 6, "never move toward the road");
}

void Conversion()
{
    uint32_t rows = 64;
    std::vector<uint8_t> atlas(256 * rows * 4);
    for (unsigned y = 0; y < rows; ++y)
        for (unsigned x = 0; x < 128; ++x)
        {
            // An irregular crown and thin stem, then a solid green sign.
            const unsigned half = y > 45 ? 3 : 8 + (y % 13);
            if (x < 64 && (x < 32-half || x > 32+half)) continue;
            atlas[4*(y*256+x)+1] = 170;
            atlas[4*(y*256+x)+3] = 255;
        }
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    auto card = [&](float x, float z, float dx, float dz, uint32_t base, uint32_t pattern) {
        const auto start = uint32_t(vertices.size());
        for (V p : {V{x-dx,0,z-dz}, V{x-dx,12,z-dz}, V{x+dx,0,z+dz}, V{x+dx,12,z+dz}})
            vertices.push_back({p, {}, {}, 0xffffffffu, pattern, base, 63 | (63 << 16)});
        for (auto k : {0u,1u,2u,2u,1u,3u}) indices.push_back(start + k);
    };
    for (float z : {0.f, 14.f})
    {
        card(4,z,0,4,0,kPatternAtlasAlpha);
        card(4,z,4,0,0,kPatternAtlasAlpha);
    }
    card(5,-16,0,9,0,kPatternAtlasAlpha);
    // Narrow brown stem with an elevated crown in a different material.
    for (unsigned y = 0; y < rows; ++y)
        for (unsigned x = 138; x < 182; ++x)
        {
            atlas[4*(y*256+x)] = 150;
            atlas[4*(y*256+x)+3] = 255;
        }
    card(24,16,1,1,128,kPatternAtlasAlpha);
    card(24,16,-4,4,0,kPatternAtlasAlpha);
    for (size_t j = vertices.size()-4; j < vertices.size(); ++j)
        vertices[j].pos.y = 11 + vertices[j].pos.y*.6f;
    const uint32_t keep = uint32_t(indices.size());
    card(6,22,0,5,64,kPatternAtlasAlpha);
    card(12,0,0,9,0,kPatternFlat);
    // Two perpendicular opaque signs must not be interpreted as a tree.
    card(40,8,0,6,64,kPatternAtlasAlpha);
    card(40,8,6,0,64,kPatternAtlasAlpha);
    const auto original = indices;
    const MeshRange range{0, uint32_t(indices.size())};
    auto hit = [&]() {
        CollisionWorld world;
        CollisionWorld::BuildInput input;
        input.vertices = &vertices;
        input.indices = &indices;
        input.range = range;
        input.keepNear = {{0,0,1}};
        world.Build(input);
        return world.RayWall({0,1,1}, {1,0,0}, 16);
    };
    Check(hit() == 4, "legacy tree face obstructs the test route");
    VegetationData veg;
    auto report = s2trees::Convert(veg, vertices, indices, range, atlas, 256, rows);
    Check(report.crossed == 2 && report.panels == 1 && report.solids == 1 && report.planted == 5 &&
          report.retired == keep/3 && veg.instances.size() == 5, "two crosses, a group and a joined tree converted");
    for (size_t i = 0; i < keep; i += 3)
        Check(indices[i] == indices[i+1] && indices[i] == indices[i+2], "no surviving tree plane");
    Check(std::equal(original.begin()+keep, original.end(), indices.begin()+keep) && hit() == 12,
          "sign and physical barrier retained at their original offsets");

    // Keep an unrelated face before the optional backup geometry.
    const auto tail = uint32_t(indices.size());
    const uint32_t unrelated = original[keep];
    indices.insert(indices.end(), {unrelated,unrelated+1,unrelated+2, 1,2,3});
    veg.classicCount = 3;
    veg.classicStart = tail;
    MeshRange extra{tail,6};
    Check(!s2trees::Convert(veg,vertices,indices,extra,atlas,256,rows).retired && indices.back() == 3,
          "ignore an invalid backup range");
    veg.classicStart += 3;
    Check(s2trees::Convert(veg,vertices,indices,extra,atlas,256,rows).retired == 1 &&
          indices[tail+2] == unrelated+2 && indices.back() == 1, "retire only the backup surface");
}

void Models(bool snow)
{
    VegetationData veg;
    std::vector<Vertex> vertices(3);
    std::vector<uint32_t> indices = {0, 1, 2};
    uint32_t rows = 1;
    std::vector<uint8_t> atlas(256 * 4, 37);
    Check(s2trees::AddModels(veg, vertices, indices, atlas, rows, snow), "create fallback models");
    Check(veg.vertexStart == 3 && veg.vertexCount + 3 == vertices.size() && veg.wind.size() == veg.vertexCount,
          "wind data covers appended vertices only");
    Check(atlas.size() == size_t(rows) * 256 * 4 && atlas.front() == 37 && indices[2] == 2,
          "existing scene and atlas retained");
    bool leaves = false;
    for (const auto& w : veg.wind)
    {
        Check(w.layer < veg.layerTexBase.size(), "wind layer is present");
        if (w.flags & 1)
        {
            Check(bool(w.flags & 8) == snow, "seasonal leaf flag");
            leaves = true;
        }
    }
    Check(leaves && veg.prototypes.size() == 4, "broadleaf and fir variants have leaves");
    for (const auto& p : veg.prototypes)
    {
        auto mesh = [&](size_t start, size_t count) {
            Check(start >= 3 && count && count % 3 == 0 && start + count <= indices.size(), "valid LOD range");
            for (size_t i = start; i < start + count; ++i)
                Check(indices[i] >= veg.vertexStart && indices[i] < vertices.size(), "LOD uses appended vertices");
        };
        mesh(p.lod0Start, p.lod0Count);
        mesh(p.lod1Start, p.lod1Count);
    }
    Check(!s2trees::AddModels(veg, vertices, indices, atlas, rows, snow), "keep existing model library");
}
}

int main()
{
    Placement();
    ElevatedBank();
    Conversion();
    Models(false);
    Models(true);
    std::puts("PASS: roadside tree clearance and fallback models");
}
