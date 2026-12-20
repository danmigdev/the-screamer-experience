#include "DestructionBowl.h"
#include "DestructionGrid.h"
#include "CollisionWorld.h"
#include "Flipbook.h"

#include <cmath>
#include <cstdio>
#include <set>

namespace
{
using namespace destruction;
using P = DirectX::XMFLOAT3;
int failures = 0;
void Check(bool ok, const char* message)
{
    if (!ok && failures++ < 10) std::fprintf(stderr, "Quarry: %s\n", message);
}

void Approaches(const CollisionWorld& world)
{
    for (unsigned count : {2u, 10u})
    {
        std::vector<GridPose> poses;
        Check(BuildGrid(std::vector<GridFootprint>(count, {1.25f, 2.7f}), kBowlGridRadius, 13, 0, poses),
              "field fits the quarry");
        for (const auto& pose : poses)
        {
            const auto p = pose.position;
            const auto f = pose.forward;
            const float distance = std::hypot(p.x, p.z);
            float previous = 100;
            for (float r = distance; r > 0; r -= 0.25f)
            {
                float height = 0;
                Check(world.SurfaceHeight(-r*f.x, -r*f.z, BowlHeight(r), height), "open descent");
                Check(height <= previous + 0.0001f, "no uphill excursion when charging");
                Check(std::abs(height-BowlHeight(r)) < 0.004f, "same descent profile at each slot");
                previous = height;
            }
        }
    }
}

void Bank(const CollisionWorld& world)
{
    float maxError = 0, maxSlope = 0, maxStep = 0, tyreError = 0;
    for (int j = 0; j < 96; ++j)
    {
        const float a = (float(j)+0.137f)*6.28318530718f/96, x = std::sin(a), z = std::cos(a);
        const P forward{x, 0, z}, right{z, 0, -x};
        const float wall = world.RayWall({0, BowlHeight(kBowlRadius)+0.65f, 0}, forward, kBowlRadius+1);
        Check(std::abs(wall-kBowlRadius) < 0.011f, "wall follows the crest");
        float prior = 0;
        for (float r = 0; r < kBowlRadius; r += 0.5f)
        {
            float h = 0;
            P normal{};
            if (!world.SurfaceHeight(r*x, r*z, BowlHeight(r), h, &normal))
            {
                Check(false, "gap between floor strips");
                continue;
            }
            const float slope = -(normal.x*x + normal.z*z)/normal.y;
            maxSlope = std::max(maxSlope, slope);
            maxStep = std::max(maxStep, std::abs(slope-prior));
            maxError = std::max(maxError, std::abs(h-BowlHeight(r)));
            prior = slope;
            if (r <= 30) Check(h == 0, "level central floor");
            for (const float radius : {0.26f, 0.43f})
            {
                float y = 0;
                Check(world.TyreSupport({r*x,h,r*z}, right, normal, {x*normal.y,-normal.x*x-normal.z*z,z*normal.y},
                                        -0.15f, 0.15f, radius, y), "tread has support");
                tyreError = std::max(tyreError, std::abs(y-radius));
            }
        }
        Check(std::abs(prior) < 0.01f, "level apron beside the wall");
    }
    Check(maxSlope < 0.19f && maxSlope > 0.15f, "useful but shallow bank");
    Check(maxStep < 0.018f, "gradual changes between strips");
    Check(maxError < 0.004f, "debris profile follows the mesh");
    Check(tyreError < 0.002f, "cylindrical tread follows slope");
    std::printf("Max slope %.5f, change %.5f, profile %.3f mm, support %.3f mm\n",
                maxSlope, maxStep, maxError*1000, tyreError*1000);
}

void Surfaces(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, MeshRange collision,
              size_t columns)
{
    using namespace DirectX;
    if (!columns) { Check(false, "missing rim"); return; }
    std::vector<P> crest(columns);
    std::set<uint32_t> gravel, stone;
    float low = 100, high = 0, leastAlignment = 1;
    P prior{};
    size_t faces = 0, shelves = 0, cuts = 0;
    for (size_t j = 0; j < indices.size(); j += 3)
    {
        const auto& a = vertices.at(indices[j]);
        if (!(a.pattern & 0x4000u)) continue;
        const auto& b = vertices.at(indices[j+1]);
        const auto& c = vertices.at(indices[j+2]);
        for (auto v : {&a, &b, &c})
            Check(v->uv.x >= -0.001f && v->uv.y >= -0.001f &&
                  v->uv.x <= 256.001f && v->uv.y <= 256.001f, "texture stays inside its tile");
        if (j < collision.indexCount)
        {
            gravel.insert(a.color);
            continue;
        }
        stone.insert(a.color);
        for (auto v : {&a, &b, &c})
        {
            const auto p = v->pos;
            const float angle = std::atan2(p.x, p.z);
            auto& top = crest[size_t(std::lround((1 + angle/XM_2PI)*float(columns)))%columns];
            if (p.y > top.y) top = p;
        }
        const auto start = XMLoadFloat3(&a.pos);
        const auto n = XMVector3Normalize(XMVector3Cross(XMLoadFloat3(&b.pos)-start, XMLoadFloat3(&c.pos)-start));
        Check(XMVectorGetX(XMVector3Dot(n, XMLoadFloat3(&a.normal))) > 0.999f, "individual rock face normals");
        if (cuts++%2)
            leastAlignment = std::min(leastAlignment, XMVectorGetX(XMVector3Dot(n, XMLoadFloat3(&prior))));
        prior = a.normal;
        if (a.normal.y > 0.75f) ++shelves;
        if (std::abs(a.normal.y) < 0.35f) ++faces;
        const float h = std::max({a.pos.y, b.pos.y, c.pos.y});
        low = std::min(low, h);
        high = std::max(high, h);
    }
    Check(faces && shelves && high > low + 12, "broken vertical faces and horizontal benches");
    std::printf("Minimum alignment across a cut %.6f\n", leastAlignment);
    Check(leastAlignment > 0.97f, "a rock cut has continuous lighting across its diagonal");
    Check(gravel.size() > 32 && stone.size() > 32, "gravel wear and local weathering");
    float step = 0, nearRadius = 1000, farRadius = 0;
    for (size_t j = 0; j < columns; ++j)
    {
        const auto p = crest[j];
        const float radius = std::hypot(p.x, p.z);
        step = std::max(step, std::abs(p.y - crest[(j+1)%columns].y));
        nearRadius = std::min(radius, nearRadius);
        farRadius = std::max(radius, farRadius);
    }
    std::printf("Crest step %.2f m, radius %.2f to %.2f m\n", step, nearRadius, farRadius);
    Check(step < 3.5f, "adjacent cuts form shoulders without isolated spires");
    Check(nearRadius > kBowlRadius && farRadius-nearRadius > 15, "deep cuts between buttresses");
}
}

int main()
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<uint8_t> atlas;
    const auto arena = BuildBowl(vertices, indices, &atlas);
    Check(arena.collision.indexCount < arena.mesh.indexCount && arena.mesh.indexCount == indices.size(),
          "physical terrain separate from industry");
    const auto books = FindFlipbooks(atlas, 256, UINT(atlas.size()/1024));
    Check(books.size() == 1, "one conveyor animation");
    size_t moving = 0;
    for (size_t j = 0; j < indices.size(); ++j)
    {
        const auto& v = vertices.at(indices[j]);
        const auto n = v.normal;
        Check(std::abs(n.x*n.x + n.y*n.y + n.z*n.z-1) < 1e-4f, "finite, normalized geometry");
        if (j >= arena.collision.indexCount)
            Check(std::hypot(v.pos.x, v.pos.z) >= kBowlRadius-0.001f, "readable interior");
        if (IsFlipbookVertex(v))
        {
            const auto table = books.find(FlipbookKey(v.texBase, v.texSize));
            Check(table != books.end() && v.color == FlipbookColour(table->second), "belt references a valid table");
            ++moving;
        }
    }
    Check(moving > 0 && !arena.lamps.empty(), "working machinery and real lights");
    CollisionWorld world;
    CollisionWorld::BuildInput input;
    input.vertices = &vertices;
    input.indices = &indices;
    input.range = arena.collision;
    input.keepNear = {{0, 0, 0}};
    input.radius = kBowlRadius + 1;
    world.Build(input);
    const auto& stats = world.GetStats();
    Surfaces(vertices, indices, arena.collision, stats.wallFaces/2);
    Check((stats.wallFaces + stats.surfaceFaces)*3 == arena.collision.indexCount, "all support geometry registered");
    Approaches(world);
    Bank(world);
    std::vector<Vertex> other;
    std::vector<uint32_t> order;
    std::vector<uint8_t> repeat;
    BuildBowl(other, order, &repeat);
    Check(indices == order && atlas == repeat, "deterministic materials and topology");
    std::printf("Destruction quarry: %zu triangles, %zu fixtures, %d failures\n",
                indices.size()/3, arena.lamps.size(), failures);
    return failures ? 1 : 0;
}
