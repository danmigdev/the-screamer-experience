#include "S2Canopy.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <limits>

using DirectX::XMFLOAT3;

namespace
{
// Invented shell with unequal sides, a raked screen and a sloping roof.
struct Shell
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    MeshRange body{}, glass{};

    void Quad(XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 c, XMFLOAT3 d)
    {
        const auto start = uint32_t(vertices.size());
        for (auto p : {a, b, c, d})
        {
            Vertex v{};
            v.pos = p;
            vertices.push_back(v);
        }
        for (auto i : {0, 1, 2, 0, 2, 3}) indices.push_back(start + i);
    }

    explicit Shell(bool glassRoof = false)
    {
        Quad({1,.4f,0}, {-1,.4f,0}, {-1,.4f,2}, {1,.4f,2});
        Quad({1,1.65f,0}, {-1,1.65f,0}, {-1,1.85f,2}, {1,1.85f,2});
        body = {0, glassRoof ? 6u : 12u};
        Quad({1.1f,.95f,-1}, {-.9f,.95f,-1}, {-.6f,1.55f,0}, {.7f,1.55f,0});
        Quad({1,1.85f,2}, {-1,1.85f,2}, {-1,1,3}, {1,1,3});
        Quad({1,1,0}, {1,1.7f,0}, {.8f,1.7f,2}, {.8f,1,2});
        Quad({-.85f,1,0}, {-.85f,1.7f,0}, {-.65f,1.7f,2}, {-.65f,1,2});
        glass = {body.indexCount, uint32_t(indices.size()) - body.indexCount};
    }

    s2view::Canopy Measure() const { return s2view::Measure(vertices, indices, body, glass); }
};

bool Near(float a, float b) { return std::abs(a - b) < 1e-5f; }
}

int main()
{
    for (bool glassRoof : {false, true})
    {
        Shell s(glassRoof);
        const auto c = s.Measure();
        assert(c.valid && Near(c.cowl.z, -1) && Near(c.cowl.y, .95f));
        assert(Near(c.header.z, 0) && Near(c.header.y, 1.55f) && Near(c.rearZ, 2));
        assert(Near(c.bottomLeft.x, 1.1f) && Near(c.bottomRight.x, -.9f));
        assert(Near(c.topLeft.x, .7f) && Near(c.topRight.x, -.6f));
        assert(Near(c.leftX, .95f) && Near(c.rightX, -.8f) && Near(c.roofY, 1.7f));
        // Ignore shading normals and triangle order. A wider body changes the fit.
        for (auto& v : s.vertices)
        {
            v.normal = {0, 1, 0};
            v.pos.x *= 1.25f;
        }
        std::rotate(s.indices.begin() + s.glass.indexStart, s.indices.end() - 6, s.indices.end());
        const auto wider = s.Measure();
        assert(wider.valid && Near(wider.leftX, c.leftX*1.25f) && Near(wider.topRight.x, c.topRight.x*1.25f));
    }

    Shell curved;
    curved.Quad({1.3f,.93f,-.95f}, {1.1f,.95f,-1}, {.7f,1.55f,0}, {.9f,1.53f,.05f});
    curved.glass.indexCount += 6;
    const auto fit = curved.Measure();
    assert(fit.valid && Near(fit.bottomLeft.x, 1.3f) && Near(fit.topLeft.z, .05f));
    assert(Near(fit.cowl.z, -1) && Near(fit.header.z, 0));

    Shell s;
    assert(!s2view::Measure({}, {}, {}, {}).valid);
    assert(!s2view::Measure(s.vertices, s.indices, {0,6}, s.glass).valid); // floor only
    assert(!s2view::Measure(s.vertices, s.indices, s.body, {12,18}).valid); // missing right window
    assert(!s2view::Measure(s.vertices, s.indices, s.body, {12,23}).valid);
    assert(!s2view::Measure(s.vertices, s.indices, s.body, {UINT32_MAX,6}).valid);
    s.vertices[0].pos.x = std::numeric_limits<float>::quiet_NaN();
    assert(!s.Measure().valid);
    s = Shell{};
    s.indices.back() = UINT32_MAX;
    assert(!s.Measure().valid);
    s = Shell{};
    for (auto& v : s.vertices) v.pos = {};
    assert(!s.Measure().valid);
    std::puts("S2 windscreen, side windows, roof fit and invalid ranges passed");
}
