#include "DestructionMerge.h"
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
        std::fprintf(stderr, "Merge failure: %s\n", message);
        std::exit(1);
    }
}

void Lap(const Circuit& c)
{
    CircuitScore s;
    Check(s.Reset(2, c.GateCount(), 2), "ordered two-lap race");
    uint64_t tick = 0;
    for (unsigned lap = 0; lap < 2; ++lap)
        for (unsigned g = 0; g < c.GateCount(); ++g)
        {
            const auto& leg = c.legs[g];
            for (unsigned slot : {0u, 1u})
            {
                const auto& line = (slot != lap && !leg.alternate.empty()) ? leg.alternate : leg.line;
                const auto& gate = line.back();
                const auto start = At(gate, 0, 0, -0.5f), end = At(gate, 0, 0, 0.5f);
                Check(c.Crossed(g, start, end) && !c.Crossed(g, end, start), "legal forward crossing on either road");
                Check(s.NextGate(slot) == int(g) && !s.Cross(slot, g+1, tick) && s.Cross(slot, g, ++tick),
                      "skip blocked and correct gate credited");
                const float f = c.Progress(g, At(line[line.size()/2], 0));
                Check(f > 0.26f && f < 0.78f, "fractional position measured on actual branch");
            }
        }
    Check(s.Complete() && s.CompletedLaps(0) == 2 && s.CompletedLaps(1) == 2, "both branches count equally");
    Check(s.Classify(CircuitRule::Penalty, 1).winner == 0 &&
          s.Classify(CircuitRule::RequireKnockout, 1).result == CircuitResult::NoQualifier, "same scoring rules");
    const P approach{-116, 0, 46};
    const auto outer = c.Guide(0, approach, 25, 0), inner = c.Guide(0, approach, 25, 1);
    Check(outer.centre.y > 46 && inner.centre.y < 46, "choice visible before entering fork");
    Check(c.Guide(0, approach, 10, 0).centre.x < outer.centre.x, "more lookahead at speed");
    const auto& middle = c.legs[3];
    const auto& a = middle.line.back();
    const auto& b = middle.alternate.back();
    Check(c.Guide(4, At(a, 0), 24, 1).centre.y > 46 &&
          c.Guide(4, At(b, 0), 24, 0).centre.y < 46, "do not retarget through the divider");
    Check(!c.Crossed(3, {-1, 0, 55}, {1, 0, 55}), "route gap cannot count as a checkpoint");
}

void Recovery(const Circuit& c)
{
    for (unsigned g = 2; g <= 5; ++g)
        for (unsigned route : {0u, 1u})
        {
            const auto& leg = c.legs[g];
            const auto& gate = (route ? leg.alternate : leg.line).back();
            const float edge = (route ? 1 : -1) * (gate.halfWidth + 1);
            const P outside = At(gate, edge, 0, -2), beyond = At(gate, edge, 0, 2);
            Check(!c.Crossed(g, outside, beyond), "miss outside actual branch");
            const P aim = Point(c.Guide(g, beyond, 27, 1 - route).centre);
            Check(aim.x < gate.centre.x && std::abs(aim.z - gate.centre.y) < gate.halfWidth &&
                  !c.Crossed(g, beyond, aim), "return without crossing divider or receiving credit");
            Check(c.Crossed(g, aim, Point(c.Guide(g, aim, 22, 1 - route).centre)),
                  "forward guidance resumes on actual branch");
        }
}

void Geometry(const Circuit& c, const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
              const std::vector<uint8_t>& atlas)
{
    Check(c.venue.mesh.indexStart == 3 && c.venue.mesh.indexCount == indices.size()-3 &&
          c.venue.collision.indexCount < c.venue.mesh.indexCount, "append venue without overwriting cars");
    Check(atlas.size() == 1024*514 && std::all_of(atlas.begin(), atlas.begin()+1024,
          [](uint8_t v) { return v == 27; }), "append asphalt, water and valley grain after existing texels");
    size_t water = 0, valley = 0;
    std::vector<unsigned> uses(vertices.size());
    float peaks[4] = {};
    for (size_t i = 3; i < indices.size(); i += 3)
    {
        using namespace DirectX;
        const auto& a = vertices.at(indices.at(i));
        const auto& b = vertices.at(indices.at(i+1));
        const auto& d = vertices.at(indices.at(i+2));
        const auto v = XMLoadFloat3(&a.pos);
        const auto n = XMVector3Cross(XMLoadFloat3(&b.pos)-v, XMLoadFloat3(&d.pos)-v);
        Check(XMVectorGetX(XMVector3Dot(n, XMLoadFloat3(&a.normal))) > 1e-6f, "visible winding and finite area");
        if (a.pattern == kPatternWaterfall)
        {
            ++water;
            Check(a.texBase == 257*256 && a.texSize == 255, "water remains in its own row");
            Check(i >= c.venue.collision.indexStart+c.venue.collision.indexCount, "water outside physical range");
        }
        if (a.pattern == (kPatternAtlas | 0x4000u))
        {
            ++valley;
            for (size_t j = i; j < i+3; ++j) ++uses[indices[j]];
            Check(i >= c.venue.collision.indexStart+c.venue.collision.indexCount, "hills are decorative");
            for (const auto* corner : {&a, &b, &d})
            {
                Check(corner->texBase == 258*256 && corner->texSize == (255u | (255u<<16)),
                      "valley grain uses a separate atlas tile");
                const auto p = corner->pos;
                const auto normal = XMLoadFloat3(&corner->normal);
                Check(std::abs(XMVectorGetX(XMVector3Length(normal))-1) < .001f &&
                      XMVectorGetX(XMVector3Dot(normal,n)) > 0, "smooth hillside normal faces up");
                if (p.x > -248 && p.x < 224 && p.z > -88 && p.z < 112)
                    Check(p.y < 0, "terrain clear of both roads and machinery");
                const int side = std::abs(p.x) > std::abs(p.z) ? int(p.x > 0) : 2+int(p.z > 0);
                peaks[side] = std::max(peaks[side], p.y);
            }
        }
    }
    Check(std::count(uses.begin(),uses.end(),6u) > int(valley/3), "adjacent hills share slope normals");
    Check(valley > 0 && *std::min_element(peaks, peaks+4) > 40, "rocky skyline in each direction");
    Check(water && !c.venue.lamps.empty(), "animated landmark and night lighting");
    std::vector<Vertex> plain(3);
    std::vector<uint32_t> fallback{0,1,2};
    const auto flat = BuildMerge(plain, fallback);
    Check(flat.venue.collision.indexCount == c.venue.collision.indexCount && fallback == indices,
          "untextured fallback retains physical topology");
    for (const auto& vertex : plain)
        Check((vertex.pattern & 255) != kPatternWaterfall && (vertex.pattern & 255) != kPatternAtlas, "no unbound material");
}

void Physics(const Circuit& c, const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices)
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
          "all barriers and road sections registered");
    for (const auto& leg : c.legs)
        for (const auto* path : {&leg.line, &leg.alternate})
            for (const auto& section : *path)
                for (float lateral : {-7.0f, 0.0f, 7.0f})
                {
                    float height;
                    const auto p = At(section, lateral);
                    Check(world.SurfaceHeight(p.x, p.z, 0, height) && height == 0, "clear passing lane");
                    Check(world.TyreSupport(p, Point(section.right), {0,1,0}, Point(Forward(section)),
                                            -0.10f, 0.10f, 0.31f, height) && std::abs(height-0.31f) < 0.001f,
                          "wheel support through both routes");
                }
    for (const auto* path : {&c.legs[3].line, &c.legs[3].alternate})
        for (float side : {-1.0f, 1.0f})
        {
            const auto& s = path->back();
            const float distance = world.RayWall(At(s, 0, 0.7f), Point(s.right * side), 20);
            Check(std::abs(distance-s.halfWidth) < 0.01f, "physical wall aligns to the painted edge");
        }
    for (float x : {-95.f, 95.f})
        Check(world.RayWall({x,0.7f,38}, {0,0,1}, 16) == 16, "common apron leaves room for a lane change");
    for (size_t n = 2; n <= 10; ++n)
    {
        std::vector<GridPose> grid;
        const float halfL = n == 10 ? 3.45f : 2.45f;
        Check(c.Grid(std::vector<GridFootprint>(n, {1.15f, halfL}), 15, 2, grid) && grid.size() == n,
              "field fits grid");
        for (const auto& car : grid)
        {
            float height;
            Check(world.SurfaceHeight(car.position.x, car.position.z, 0, height) && car.forward.x == 1,
                  "grid placed on start straight");
            const auto& straight = c.legs.back().line;
            Check(car.position.x - halfL > straight.front().centre.x && car.position.x + halfL < straight.back().centre.x,
                  "full footprint contained on straight");
        }
    }
}

void Compare(const Circuit& c)
{
    // This curvature bound compares the two designs. It is not a lap simulation.
    float time[2] = {};
    for (int route = 0; route < 2; ++route)
    {
        std::vector<V> path;
        for (size_t i = 2; i <= 5; ++i)
        {
            const auto& leg = route ? c.legs[i].alternate : c.legs[i].line;
            for (size_t j = path.empty() ? 0 : 1; j < leg.size(); ++j) path.push_back(leg[j].centre);
        }
        float distance = 0;
        for (size_t j = 1; j < path.size(); ++j)
        {
            const V d = path[j] - path[j-1];
            const float length = std::hypot(d.x, d.y);
            const V next = j+1 < path.size() ? path[j+1]-path[j] : V{1,0};
            const float turn = std::abs(std::atan2(d.y, d.x) - std::atan2(next.y, next.x));
            const float limit = std::sqrt(18 * length / std::max(turn, 0.001f));
            distance += length;
            time[route] += length / std::min(limit, 31.0f);
        }
        std::printf("Route %d: %.2f m, nominal %.2f s\n", route, distance, time[route]);
    }
    Check(time[0] < time[1] && time[1] < time[0]*1.15f, "quicker outside route with comparable travel time");
}
} // namespace

int main()
{
    std::vector<Vertex> vertices(3);
    std::vector<uint32_t> indices{0, 1, 2};
    std::vector<uint8_t> atlas(1024, 27);
    const auto course = BuildMerge(vertices, indices, &atlas);
    Lap(course);
    Recovery(course);
    Geometry(course, vertices, indices, atlas);
    Physics(course, vertices, indices);
    Compare(course);
    std::printf("Merge: %u gates, %zu triangles, %zu fixtures\n", course.GateCount(), indices.size()/3-1,
                course.venue.lamps.size());
    return 0;
}
