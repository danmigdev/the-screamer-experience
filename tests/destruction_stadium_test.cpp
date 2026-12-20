#include "DestructionStadium.h"
#include "CollisionWorld.h"

#include <cmath>
#include <cstring>
#include <set>

namespace
{
using namespace destruction;
using P = DirectX::XMFLOAT3;
int failures = 0;
void Check(bool ok, const char* message)
{
    if (!ok && failures++ < 10) std::fprintf(stderr, "Stadium: %s\n", message);
}

void Geometry(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
              const std::vector<uint8_t>& atlas, const Stadium& stadium)
{
    Check(stadium.mesh.indexStart == 3 && stadium.mesh.indexCount == indices.size()-3, "venue draw range");
    Check(stadium.collision.indexStart == stadium.mesh.indexStart &&
          stadium.collision.indexCount < stadium.mesh.indexCount, "shared physical mesh");
    size_t arms = 0, heads = 0, lights = 0, paint = 0;
    std::set<uint32_t> boards;
    size_t stencil = 0, highLights = 0;
    size_t sectors[4] = {};
    for (size_t i = 3; i < indices.size(); i += 3)
    {
        const auto& a = vertices.at(indices.at(i));
        const auto& b = vertices.at(indices.at(i+1));
        const auto& c = vertices.at(indices.at(i+2));
        Check(indices[i] >= 3 && indices[i+1] >= 3 && indices[i+2] >= 3, "no car vertices");
        using namespace DirectX;
        const auto p = XMLoadFloat3(&a.pos);
        const auto area = XMVector3Cross(XMLoadFloat3(&b.pos) - p, XMLoadFloat3(&c.pos) - p);
        Check(XMVectorGetX(XMVector3Dot(area, XMLoadFloat3(&a.normal))) > 1e-6f, "winding and finite area");
        if (i - 3 < stadium.collision.indexCount)
        {
            Check(a.pattern == kPatternAtlas, "physical mesh has surface texture");
            Check(a.texBase >= 256 && size_t(a.texBase) + 256*256 <= atlas.size()/4, "texture inside appended atlas");
            if (a.normal.y > 0.9f)
                Check(a.pos.y == 0 && b.pos.y == 0 && c.pos.y == 0, "flat floor");
            else Check(a.normal.x*a.pos.x + a.normal.z*a.pos.z < -kStadiumRadius+0.001f, "inward barrier");
        }
        else
        {
            for (const auto* v : {&a, &b, &c})
                Check(v->pos.y == 0 || std::hypot(v->pos.x, v->pos.z) >= kStadiumRadius, "clear interior");
            if (a.pos.y == 0 && b.pos.y == 0 && c.pos.y == 0)
                Check((a.pattern & 0x3f00) && a.pattern == b.pattern && a.pattern == c.pattern,
                      "all flush stadium markings have a depth layer above the asphalt");
            if (a.pattern == kPatternAtlas)
            {
                boards.insert(a.texBase);
                Check(a.pos.y >= 1.5f && a.normal.x*a.pos.x + a.normal.z*a.pos.z < -63,
                      "boards above wall face the arena");
            }
            if ((a.pattern & 255) == kPatternAtlasAlpha)
            {
                ++stencil;
                Check(a.pos.y == 0 && a.normal.y > 0.99f && (a.pattern & 0x3f00), "flush raised paint layer");
            }
            if (a.pattern == kPatternAtlas || (a.pattern & 255) == kPatternAtlasAlpha)
                Check(size_t(a.texBase) + 256*(1+(a.texSize>>16)) <= atlas.size()/4, "print within atlas");
        }
        if (a.pattern == kPatternCrowd)
        {
            const auto part = uint32_t(a.uv.x) & 7;
            arms += part == 1 || part == 2;
            heads += part == 4;
            Check(a.uv.x == b.uv.x && b.uv.x == c.uv.x && a.uv.x < float(1 << 24), "exact limb payload");
        }
        if (a.pattern == kPatternPack && a.texBase == UINT32_MAX && a.texSize == 6)
        {
            ++lights;
            if (a.pos.y > 23) ++highLights;
        }
        if (a.pattern == kPatternPack && a.texSize == 2 && a.pos.y > 17 && (a.color & 255) == 255)
        {
            const int quarter = a.pos.z > 0 ? (a.pos.x > 0 ? 0 : 3) : (a.pos.x > 0 ? 1 : 2);
            ++sectors[quarter];
            Check(a.normal.x*a.pos.x + a.normal.z*a.pos.z < -65, "inward-facing segment");
            Check(a.pos.y * 67 / std::hypot(a.pos.x, a.pos.z) > 16.9f, "numeral above the roofline from centre");
        }
        if (a.pattern & (1u << 8)) ++paint;
    }
    Check(arms && heads && lights && paint, "animated spectators, emitters and markings");
    Check(boards.size() == 4 && stencil && highLights, "printed panels, stencils and high lamps");
    // Two triangles per illuminated segment, including the leading zero.
    Check(sectors[0] == 16 && sectors[1] == 22 && sectors[2] == 22 && sectors[3] == 20,
          "four complete sector signs");
    Check(!stadium.lamps.empty(), "real lighting");
    for (const auto& lamp : stadium.lamps)
    {
        const auto& d = lamp.dir;
        Check(lamp.kind == LampKind::Fixture && lamp.on > 0 && lamp.range > lamp.reach &&
              lamp.cone > 0 && lamp.cone < 90, "usable fixture");
        Check(std::abs(d.x*d.x + d.y*d.y + d.z*d.z - 1) < 1e-5f, "unit lamp axis");
        Check(std::abs(lamp.pos.y + lamp.reach*d.y) < 1e-4f &&
              std::hypot(lamp.pos.x + lamp.reach*d.x, lamp.pos.z + lamp.reach*d.z) < kStadiumRadius,
              "pools aimed at road");
    }
}

void Contacts(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, MeshRange range)
{
    CollisionWorld world;
    CollisionWorld::BuildInput input;
    input.vertices = &vertices;
    input.indices = &indices;
    input.range = range;
    input.keepNear = {{0, 0, 0}};
    input.radius = kStadiumRadius + 1;
    world.Build(input);
    const auto& stats = world.GetStats();
    Check(stats.wallFaces && stats.surfaceFaces && (stats.wallFaces + stats.surfaceFaces)*3 == range.indexCount,
          "all road and wall triangles registered");
    for (int j = 0; j < 720; ++j)
    {
        const float angle = (float(j) + 0.31f) * (6.28318530718f / 720);
        const float x = std::sin(angle), z = std::cos(angle);
        const P forward{x, 0, z}, right{z, 0, -x}, up{0, 1, 0};
        const float wall = world.RayWall({0, 0.9f, 0}, forward, kStadiumRadius+1);
        Check(std::abs(wall-kStadiumRadius) < 0.01f, "continuous perimeter within a centimetre");
        for (int step = 0; step < 32; ++step)
        {
            const float r = float(step) * kStadiumRadius / 32;
            float height;
            Check(world.SurfaceHeight(x*r, z*r, 0, height) && height == 0, "flat radial route");
            Check(world.TyreSupport({x*r, 0, z*r}, right, up, forward, -0.13f, 0.13f, 0.35f, height) &&
                  std::abs(height-0.35f) < 1e-5f, "wheel support along approach");
        }
        CollisionWorld::Box box;
        box.fwd = forward; box.right = right; box.up = up;
        std::vector<uint32_t> faces;
        CollisionWorld::WallContact hit;
        for (float overlap : {-0.20f, 0.20f})
        {
            const float d = kStadiumRadius - box.halfL + overlap;
            box.base = {x*d, 0, z*d};
            world.GatherWalls(box, 0.5f, faces);
            Check(world.DeepestWallContact(box, faces, hit) == (overlap > 0), "contact at visible wall");
        }
    }
}
}

int main()
{
    std::vector<Vertex> vertices(3);
    std::vector<uint32_t> indices{0, 1, 2};
    std::vector<uint8_t> atlas(1024, 17);
    const auto stadium = BuildStadium(vertices, indices, &atlas);
    Check(indices[0] == 0 && indices[1] == 1 && indices[2] == 2, "car indices preserved");
    Check(std::all_of(atlas.begin(), atlas.begin()+1024, [](uint8_t v) { return v == 17; }), "car texels preserved");
    Geometry(vertices, indices, atlas, stadium);
    Contacts(vertices, indices, stadium.collision);
    std::vector<Vertex> again(3);
    std::vector<uint32_t> order{0, 1, 2};
    std::vector<uint8_t> texture(1024, 17);
    BuildStadium(again, order, &texture);
    Check(atlas == texture && indices == order && again.size() == vertices.size() &&
          !std::memcmp(again.data(), vertices.data(), vertices.size()*sizeof(Vertex)), "deterministic rebuild");
    again.resize(3);
    order.resize(3);
    const auto untextured = BuildStadium(again, order);
    Check(indices == order && untextured.collision.indexCount == stadium.collision.indexCount,
          "atlas fallback retains physical topology");
    for (size_t j = 3; j < again.size(); ++j)
        Check((again[j].pattern & 255) != kPatternAtlas && (again[j].pattern & 255) != kPatternAtlasAlpha &&
              !std::memcmp(&again[j].pos, &vertices[j].pos, sizeof(P)),
              "unchanged positions without an atlas");
    std::printf("Destruction stadium: %zu vertices, %zu triangles, %zu lights, %d failures\n",
                vertices.size()-3, (indices.size()-3)/3, stadium.lamps.size(), failures);
    return failures ? 1 : 0;
}
