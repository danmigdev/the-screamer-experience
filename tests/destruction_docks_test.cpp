#include "DestructionDocks.h"
#include "DestructionGrid.h"
#include "CollisionWorld.h"

#include <cmath>
#include <cstdio>

namespace
{
using namespace destruction;
using P = DirectX::XMFLOAT3;
int failures = 0;
void Check(bool ok, const char* message)
{
    if (!ok && failures++ < 10) std::fprintf(stderr, "Docks: %s\n", message);
}

bool Contact(const CollisionWorld& world, float x, float z, float fx, float fz)
{
    CollisionWorld::Box box;
    box.base = {x, 0, z};
    box.fwd = {fx, 0, fz};
    box.right = {fz, 0, -fx};
    box.up = {0, 1, 0};
    box.halfW = 1.25f;
    box.halfL = 2.7f;
    std::vector<uint32_t> faces;
    CollisionWorld::WallContact hit;
    world.GatherWalls(box, 0.5f, faces);
    return world.DeepestWallContact(box, faces, hit);
}

void Routes(const CollisionWorld& world)
{
    for (unsigned count : {2u, 10u})
    {
        std::vector<GridPose> poses;
        Check(BuildGrid(std::vector<GridFootprint>(count, {1.25f, 2.7f}), kDocksGridRadius, 1, 0, poses),
              "field fits the dock");
        for (const auto& pose : poses)
            for (float t = 0; t <= 1; t += 0.03125f)
                Check(!Contact(world, t*pose.position.x, t*pose.position.z, pose.forward.x, pose.forward.z),
                      "every starting lane clear");
    }
    for (const auto& b : kDocksCover)
        for (const P d : {P{0, 0, 1}, P{0, 0, -1}, P{1, 0, 0}, P{-1, 0, 0}})
        {
            const float edge = d.x ? b.halfX : b.halfZ;
            const float x = b.x + d.x*(edge+5), z = b.z + d.z*(edge+5);
            Check(std::abs(world.RayWall({x, 0.85f, z}, {-d.x, 0, -d.z}, 10)-5) < 0.001f,
                  "cover face matches planner bounds");
            for (float gap : {-0.2f, 0.2f})
                Check(Contact(world, x-d.x*(2.3f-gap), z-d.z*(2.3f-gap), -d.x, -d.z) == (gap < 0),
                      "chassis meets each visible stack face");
        }
    for (int j = 0; j < 720; ++j)
    {
        const float a = (float(j)+0.137f)*6.28318530718f/720, x = std::sin(a), z = std::cos(a);
        for (float r : {59.0f, 75.0f, 80.0f})
        {
            float y;
            Check(world.SurfaceHeight(r*x, r*z, 0, y) && y == 0, "both lanes have support");
            Check(!Contact(world, r*x, r*z, z, -x), "continuous bypass for both routes");
        }
        const auto limit = world.RayWall({75*x, 0.6f, 75*z}, {x, 0, z}, 20);
        Check(std::abs(limit-(kDocksRadius-75)) < 0.014f, "visible water barrier is continuous");
        float y;
        Check(!world.SurfaceHeight(87*x, 87*z, 0, y), "no physical water or barge");
    }
    for (const auto& b : kDocksCover)
        for (float offset : {-11.0f, 11.0f})
            for (int step = 0; step < 20; ++step)
            {
                const float distance = std::hypot(b.x, b.z);
                const float fx = b.x/distance, fz = b.z/distance, r = float(58+step);
                Check(!Contact(world, fx*r + fz*offset, fz*r - fx*offset, fx, fz), "escape past both ends");
            }
}

void Visibility(const CollisionWorld& world)
{
    const auto pass = [](P from, P to) {
        P next{};
        int bends = 0;
        while (DockDetour(from, to, 2.8f, next) && bends < 6)
        {
            Check(DockSight(from, next, 2.8f) == 1, "approach avoids inflated cover");
            Check(std::hypot(next.x, next.z) + 2.8f < kDocksRadius && next.y == from.y, "bend inside arena");
            from = next;
            ++bends;
        }
        Check(bends > 0 && bends < 6 && DockSight(from, to, 2.8f) == 1, "route rejoins target");
    };
    for (const auto& b : kDocksCover)
    {
        const float radius = std::hypot(b.x, b.z), ux = b.x/radius, uz = b.z/radius;
        const P here{ux*55, 1, uz*55}, eye{ux*79, 3, uz*79}, direction{ux, 0, uz};
        const float hit = world.RayWall(here, direction, 24);
        Check(std::abs(DockSight(here, eye)*24 - (hit-0.4f)) < 0.001f, "eye stops before the physical wall");
        Check(DockSight(eye, here) < 1, "opposite approach");
        Check(DockSight(here, {eye.x, 26, eye.z}) == 1, "overhead camera clears roof");
        Check(DockSight(here, here) == 1 && DockSight({b.x, 1, b.z}, eye) == 0, "stationary eye or initial overlap");
        Check((DockSight({here.x, 6, here.z}, {eye.x, 6, eye.z}, 0) < 1) == (b.x != 0),
              "occlusion follows stack height");
        pass(here, eye);
        pass(eye, here);
        pass(eye, {-eye.x, eye.y, -eye.z});
        for (float side : {-1.0f, 1.0f})
        {
            const P target{eye.x + side*uz*5, 0, eye.z - side*ux*5};
            P aim{};
            Check(DockDetour(here, target, 2.8f, aim) && (aim.x*uz - aim.z*ux)*side > 0,
                  "route takes the closer exit");
            pass(here, target);
        }
        P unchanged{9, 8, 7};
        Check(!DockDetour(here, {0, 0, 0}, 2, unchanged) && unchanged.x == 9 && unchanged.z == 7,
              "direct charge needs no bend");
        Check(!DockDetour({ux*64, 0, uz*64}, here, 2, unchanged), "free to exit a tight gap");
    }
}
}

int main()
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<uint8_t> atlas;
    const auto arena = BuildDocks(vertices, indices, &atlas);
    Check(arena.mesh.indexCount == indices.size() && arena.collision.indexCount < arena.mesh.indexCount,
          "scenery isolated from contacts");
    size_t water = 0, fabric = 0, signs = 0, stencils = 0, shipLights = 0;
    for (size_t j = 0; j < indices.size(); ++j)
    {
        const auto& v = vertices.at(indices[j]);
        const auto n = v.normal;
        Check(std::abs(n.x*n.x + n.y*n.y + n.z*n.z-1) < 0.001f, "finite normal");
        if (v.pattern == kPatternPool) ++water;
        if (v.pattern == kPatternCrowd) ++fabric;
        if (j < arena.collision.indexCount)
            Check(v.pattern != kPatternCrowd && v.pattern != kPatternPool, "animation behind the wall");
        if (j >= arena.collision.indexCount && v.pattern == kPatternAtlas)
        {
            ++signs;
            Check(std::hypot(v.pos.x,v.pos.z) > kDocksRadius &&
                  v.pos.x*n.x + v.pos.z*n.z < -kDocksRadius, "inward-facing sign beyond barrier");
        }
        if ((v.pattern & 255) == kPatternAtlasAlpha)
        {
            ++stencils;
            Check(v.pos.y == 0 && n.y > 0.99f && (v.pattern & 0x3f00), "paint flush with the road");
        }
        if (v.pattern == kPatternPack && std::abs(v.pos.z) > 120 && v.texSize == 6) ++shipLights;
        if ((v.pattern & 255) == kPatternAtlas || (v.pattern & 255) == kPatternAtlasAlpha)
            Check(size_t(v.texBase)+256*(1+(v.texSize>>16)) <= atlas.size()/4, "valid dock material");
    }
    Check(water && fabric && !arena.lamps.empty(), "moving water, signal flags and floodlights");
    Check(signs && stencils && shipLights, "printed signage, road paint and illuminated vessels");
    bool inside = false, outside = false;
    for (const auto& lamp : arena.lamps)
    {
        const auto d = lamp.dir;
        const float reach = lamp.reach;
        Check(std::abs(d.x*d.x+d.y*d.y+d.z*d.z-1) < 1e-5f && lamp.range > reach &&
              std::abs(lamp.pos.y+d.y*reach) < 1e-4f, "light aimed at the deck");
        const float radius = std::hypot(lamp.pos.x+d.x*reach, lamp.pos.z+d.z*reach);
        inside |= radius < 25;
        outside |= radius > 45 && radius < kDocksRadius;
    }
    Check(inside && outside, "lighting reaches both inner and outer lanes");
    CollisionWorld world;
    CollisionWorld::BuildInput input;
    input.vertices = &vertices;
    input.indices = &indices;
    input.range = arena.collision;
    input.keepNear = {{0, 0, 0}};
    input.radius = kDocksRadius+1;
    world.Build(input);
    Routes(world);
    Visibility(world);
    std::vector<Vertex> other;
    std::vector<uint32_t> order;
    std::vector<uint8_t> repeat;
    BuildDocks(other, order, &repeat);
    Check(indices == order && atlas == repeat, "deterministic export");
    other.clear();
    order.clear();
    const auto fallback = BuildDocks(other, order);
    Check(indices == order && fallback.collision.indexCount == arena.collision.indexCount, "untextured topology");
    for (const auto& v : other)
        Check((v.pattern & 255) != kPatternAtlas && (v.pattern & 255) != kPatternAtlasAlpha, "no unbound tiles");
    std::printf("Destruction docks: %zu triangles, %zu lights, %d failures\n",
                indices.size()/3, arena.lamps.size(), failures);
    return failures ? 1 : 0;
}
