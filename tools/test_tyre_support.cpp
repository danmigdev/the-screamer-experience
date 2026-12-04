#include "CollisionWorld.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>

using namespace DirectX;

namespace
{
struct Fixture
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    CollisionWorld world;

    void Quad(float x0, float x1, float z0, float z1, float height, float slope = 0.0f)
    {
        const uint32_t first = static_cast<uint32_t>(vertices.size());
        for (XMFLOAT3 p : {XMFLOAT3(x0, height + slope * z0, z0), XMFLOAT3(x1, height + slope * z0, z0),
                          XMFLOAT3(x1, height + slope * z1, z1), XMFLOAT3(x0, height + slope * z1, z1)})
        {
            Vertex v = {};
            v.pos = p;
            v.normal = {0, 1, 0};
            v.color = 0xFFFFFFFFu;
            vertices.push_back(v);
        }
        for (uint32_t i : {0u, 2u, 1u, 0u, 3u, 2u}) indices.push_back(first + i);
    }

    void Build()
    {
        CollisionWorld::BuildInput input;
        input.vertices = &vertices;
        input.indices = &indices;
        input.range = {0, static_cast<uint32_t>(indices.size())};
        input.keepNear.push_back({0, 0, 0});
        world.Build(input);
    }
};

void Expect(bool condition, const char* message)
{
    if (!condition)
    {
        std::fprintf(stderr, "FAIL: %s\n", message);
        std::exit(1);
    }
}

float Support(Fixture& f, XMFLOAT3 up = {0, 1, 0}, XMFLOAT3 axle = {1, 0, 0})
{
    f.Build();
    float height = 0;
    Expect(f.world.TyreSupport({0, 0, 0}, axle, up, {0, 0, 1}, -.2f, .2f, .4f, height), "support exists");
    return height;
}
}

int main()
{
    Fixture flat;
    flat.Quad(-2, 2, -2, 2, 0);
    Expect(std::fabs(Support(flat) - .4f) < 1e-5f, "flat road: tyre radius");

    Fixture slope;
    slope.Quad(-2, 2, -2, 2, 0, .3f);
    Expect(std::fabs(Support(slope) - .4f * std::sqrt(1.09f)) < 1e-5f, "incline: analytic circular contact");

    Fixture kerb;
    kerb.Quad(-2, 2, -2, 2, 0);
    kerb.Quad(-.3f, .3f, .11f, .12f, .2f);
    Expect(std::fabs(Support(kerb) - (.2f + std::sqrt(.16f - .11f * .11f))) < 1e-5f,
           "narrow kerb between the old seven longitudinal samples");

    Fixture bank;
    bank.Quad(-2, 2, -2, 2, 0);
    const float s = std::sin(.35f), c = std::cos(.35f);
    for (Vertex& v : bank.vertices)
    {
        const float x = v.pos.x;
        v.pos.x = c * x;
        v.pos.y = s * x;
    }
    Expect(std::fabs(Support(bank, {-s, c, 0}, {c, s, 0}) - .4f) < 1e-5f,
           "banked road: support uses the chassis frame, not world vertical");

    Fixture bridge;
    bridge.Quad(-2, 2, -2, 2, 5);
    bridge.Build();
    float height = 0;
    Expect(!bridge.world.TyreSupport({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}, -.2f, .2f, .4f, height),
           "overhead bridge is not a contact under the wheel");
    Expect(!flat.world.TyreSupport({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}, -.2f, .2f, 0, height),
           "invalid radius rejected");
    std::puts("PASS: six tyre support checks (no game assets or GPU)");
    return 0;
}
