#include "DestructionCross.h"
#include "DestructionScore.h"
#include "CollisionWorld.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace
{
using namespace destruction;
using namespace destruction::circuit;

void Check(bool ok, const char* message)
{
    if (!ok)
    {
        std::fprintf(stderr, "Crossing failure: %s\n", message);
        std::exit(1);
    }
}

void Lap(const Circuit& course)
{
    CircuitScore score;
    Check(score.Reset(2, course.GateCount(), 2), "ordered checkpoints");
    const P west{-18, 0, 0}, east{19, 0, 0}, south{0, 0, -18}, north{0, 0, 19};
    Check(course.Crossed(0, west, east) && !course.Crossed(0, south, north) &&
          !course.Crossed(0, east, west), "correct eastbound exit only");
    const unsigned opposite = course.GateCount()/2;
    Check(course.Crossed(opposite, south, north) && !course.Crossed(opposite, west, east), "distinct return approach");
    const auto first = course.Guide(0, {0, 0, 0}, 18), second = course.Guide(opposite, {0, 0, 0}, 18);
    Check(first.centre.x > 0 && first.centre.y == 0 && second.centre.x == 0 && second.centre.y > 0,
          "guide does not switch loops at intersection");
    Check(!score.Cross(0, opposite, 1), "wrong loop cannot advance race");
    uint64_t tick = 2;
    for (unsigned lap = 0; lap < 2; ++lap)
        for (unsigned gate = 0; gate < course.GateCount(); ++gate)
        {
            const auto& line = course.legs[gate].line;
            const auto& s = line.back();
            const P before = At(s, 0, 0, -0.5f), after = At(s, 0, 0, 0.5f);
            Check(course.Crossed(gate, before, after) && !course.Crossed(gate, after, before), "directional gate");
            Check(!course.Crossed(gate, At(s, 12, 0, -1), At(s, 12, 0, 1)), "off-road gate rejected");
            Check(course.Progress(gate, At(line.front(), 0)) == 0 &&
                  std::abs(course.Progress(gate, At(s, 0))-1) < 0.001f, "progress within one leg");
            Check(score.Cross(0, gate, tick++) && score.Cross(1, gate, tick++), "two clean cars");
        }
    const auto places = score.Classify(CircuitRule::Penalty, 3);
    Check(places.winner == 0 && places.rows[0].finishTick + 1 == places.rows[1].finishTick,
          "close finish keeps one-tick margin");
}

void Grid(const Circuit& course)
{
    for (size_t n = 2; n <= 10; ++n)
    {
        std::vector<GridFootprint> boxes(n, {1.15f, 2.45f});
        for (unsigned round = 0; round < n; ++round)
        {
            std::vector<GridPose> grid;
            Check(course.Grid(boxes, 41, round, grid) && grid.size() == n, "grid fits");
            Check(grid[0].slot == (41+round)%n, "rotating starting slot");
            for (size_t i = 0; i < n; ++i)
            {
                const auto& p = grid[i].position;
                Check(p.x > -53 && p.x < -18.5f && std::abs(p.z) < 8 && grid[i].forward.x == 1, "grid on straight");
                for (size_t j = 0; j < i; ++j)
                {
                    const auto& q = grid[j].position;
                    Check(std::abs(p.x - q.x) > 4.9f || std::abs(p.z - q.z) > 2.3f, "distinct footprints");
                }
            }
        }
    }
    std::vector<GridPose> grid;
    constexpr float halfL = 3.45f;
    Check(course.Grid(std::vector<GridFootprint>(10, {1.15f, halfL}), 5, 1, grid) && grid.size() == 10,
          "ten long cars fit");
    const auto& straight = course.legs.back().line;
    for (size_t i = 0; i < grid.size(); ++i)
    {
        const auto& p = grid[i].position;
        Check(p.x - halfL > straight.front().centre.x && p.x + halfL < straight.back().centre.x,
              "both ends of each long car within straight");
        for (size_t j = 0; j < i; ++j)
        {
            const auto& q = grid[j].position;
            Check(std::abs(p.x - q.x) >= 2 * halfL + 0.4f || std::abs(p.z - q.z) > 2.3f,
                  "long cars retain clearance between rows");
        }
    }
    Check(!course.Grid(std::vector<GridFootprint>(10, {1, 6}), 0, 0, grid) && grid.empty(), "oversized grid rejected");
}

void Recovery(const Circuit& course)
{
    for (unsigned g = 0; g < course.GateCount(); ++g)
    {
        const auto& gate = course.legs[g].line.back();
        const P outside = At(gate, gate.halfWidth + 1, 0, -1), beyond = At(gate, gate.halfWidth + 1, 0, 2);
        Check(!course.Crossed(g, outside, beyond), "missed outside gate");
        for (P p : {outside, beyond, At(gate, 0), At(gate, 0, 0, 3)})
        {
            const P approach = Point(course.Guide(g, p, 30).centre);
            Check(!course.Crossed(g, p, approach) && course.Crossed(g, approach, At(gate, 0, 0, 1)),
                  "recovery target on approach side");
            Check(course.Crossed(g, approach, Point(course.Guide(g, approach, 18).centre)),
                  "forward guidance resumes through the gate");
        }
    }
}

void Physical(const Circuit& c, const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices)
{
    CollisionWorld world;
    CollisionWorld::BuildInput input;
    input.vertices = &vertices;
    input.indices = &indices;
    input.range = c.venue.collision;
    input.keepNear = {{0, 0, 0}};
    input.radius = c.radius;
    world.Build(input);
    const auto& stats = world.GetStats();
    Check(stats.wallFaces && stats.surfaceFaces && (stats.wallFaces + stats.surfaceFaces)*3 == input.range.indexCount,
          "road and barriers registered");
    for (const auto& leg : c.legs)
        for (const auto& s : leg.line)
            for (float lateral : {-8.0f, -3.0f, 0.0f, 3.0f, 8.0f})
            {
                const auto p = At(s, lateral);
                float height;
                Check(world.SurfaceHeight(p.x, p.z, 0, height) && height == 0, "floor under route");
                Check(world.TyreSupport(p, Point(s.right), {0,1,0}, Point(Forward(s)),
                                        -0.1f, 0.1f, 0.3f, height) && std::abs(height-0.3f) < 0.001f, "tyre support");
            }
    for (float lane : {-7.0f, 0.0f, 7.0f})
    {
        Check(world.RayWall({-36,0.6f,lane}, {1,0,0}, 72) == 72, "cross east or dodge a central wreck");
        Check(world.RayWall({lane,0.6f,-36}, {0,0,1}, 72) == 72, "cross north or dodge a central wreck");
    }
    Check(std::abs(world.RayWall({30,0.6f,0}, {0,0,1}, 14)-10) < 0.01f, "solid wall outside crossing");
}
} // namespace

int main()
{
    std::vector<Vertex> vertices(3);
    std::vector<uint32_t> indices{0, 1, 2};
    std::vector<uint8_t> atlas(1024, 17);
    const auto course = BuildCross(vertices, indices, &atlas);
    Check(course.venue.mesh.indexStart == 3 && course.venue.mesh.indexCount == indices.size()-3 &&
          course.venue.collision.indexCount < course.venue.mesh.indexCount, "separate draw and collision ranges");
    Check(atlas.size() == 1024*641 && std::all_of(atlas.begin(), atlas.begin()+1024,
          [](uint8_t v) { return v == 17; }), "road, panels, park and leaf textures append to existing atlas");
    size_t leaves[2] = {};
    for (size_t t = 513*256; t < atlas.size()/4; ++t)
        if (atlas[t*4+3]) ++leaves[(t%256)/128];
    for (auto cover : leaves)
        Check(cover > 3000 && cover < 12000, "leaf sprays retain gaps between branches");
    size_t patrons = 0, grass = 0, panels = 0, paint = 0, skyline = 0;
    const auto physicalEnd = 3 + course.venue.collision.indexCount;
    for (size_t i = 3; i < indices.size(); i += 3)
    {
        using namespace DirectX;
        const auto& a = vertices.at(indices.at(i));
        const auto& b = vertices.at(indices.at(i+1));
        const auto& c = vertices.at(indices.at(i+2));
        const auto v = XMLoadFloat3(&a.pos);
        const auto n = XMVector3Cross(XMLoadFloat3(&b.pos)-v, XMLoadFloat3(&c.pos)-v);
        const auto area = XMVectorGetX(XMVector3Dot(n, XMLoadFloat3(&a.normal)));
        if (!(area > 1e-6f)) std::printf("Invalid triangle %zu at %.4f, %.4f, %.4f\n", i/3, a.pos.x, a.pos.y, a.pos.z);
        Check(area > 1e-6f, "winding and finite area");
        if (i < physicalEnd)
        {
            Check(a.pattern == kPatternFlat || a.pattern == kPatternAtlas, "only physical road and wall");
            if (a.pattern == kPatternAtlas)
                Check(a.texBase == 256 && a.texSize == (255u | (223u<<16)), "road excludes panels");
            continue;
        }
        if (a.pattern == kPatternCrowd)
        {
            ++patrons;
            Check(std::abs(a.pos.x) > 18 && std::abs(a.pos.z) > 12, "spectators outside junction");
        }
        if (a.pattern == (kPatternAtlas | 0x4000u))
        {
            ++grass;
            Check(a.texBase == 257*256, "private grass texture");
            if (std::hypot(a.pos.x,a.pos.z) < 140) Check(a.pos.y < 0, "park below the road");
        }
        if (a.pattern == kPatternAtlas)
        {
            ++panels;
            Check((a.texBase == 225*256 || a.texBase == 225*256+128) &&
                  a.texSize == (127u | (31u<<16)), "isolated banner rectangles");
        }
        if (a.pattern == (kPatternAtlasAlpha | 0x4000u))
            Check((a.texBase == 513*256 || a.texBase == 513*256+128) &&
                  a.texSize == (127u | (127u<<16)), "isolated foliage rectangles");
        if (a.pattern == (3u << 8)) ++paint;
        if (a.pattern == kPatternPack && a.pos.y > 15 && std::hypot(a.pos.x,a.pos.z) > 160) ++skyline;
    }
    Check(patrons && grass && panels && paint == 80 && skyline, "occupied stands, park, signs, line and lit skyline");
    std::vector<Vertex> plain(3);
    std::vector<uint32_t> fallback{0,1,2};
    const auto flat = BuildCross(plain, fallback);
    Check(flat.venue.collision.indexCount == course.venue.collision.indexCount && fallback == indices,
          "untextured course retains matching topology");
    for (const auto& vertex : plain)
        Check(!IsAtlasPattern(vertex.pattern & 255), "no unbound material");
    Check(!course.venue.lamps.empty(), "night lighting");
    for (const auto& light : course.venue.lamps)
        Check(light.kind == LampKind::Fixture && light.dir.y < 0 && light.range > light.reach, "floodlight aim");
    Lap(course);
    Recovery(course);
    Grid(course);
    Physical(course, vertices, indices);
    std::printf("Cross: %u gates, %zu triangles, %zu fixtures\n", course.GateCount(), indices.size()/3-1,
                course.venue.lamps.size());
    return 0;
}
