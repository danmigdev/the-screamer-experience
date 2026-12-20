#pragma once

#include "Scene.h"

namespace destruction
{
// Inradius of the inner barrier. The floor is flat at world Y zero.
constexpr float kStadiumRadius = 64.0f;

struct Stadium
{
    MeshRange collision, mesh;
    std::vector<CarLamp> lamps;
};

// Shared primitives for native venues. Surface colours use Vertex RGBA8.
struct ArenaSurface
{
    uint32_t color, pattern = kPatternFlat, texBase = 0, texSize = 0;
};

struct ArenaMesh
{
    using Point = DirectX::XMFLOAT3;
    std::vector<Vertex>& vertices;
    std::vector<uint32_t>& indices;

    // Clockwise faces as seen from the front. u0..u1 span the last edge.
    void Quad(Point a, Point b, Point c, Point d, ArenaSurface surface, float u0 = 0, float u1 = 256);
    void Beam(Point a, Point b, float width, float depth, ArenaSurface surface);
    // Feet at base, facing (-sin(angle), 0, -cos(angle)). Shirt is RGBA8.
    void Spectator(Point base, float angle, uint32_t seed, uint32_t shirt);
    // Competition paint and trackside structures are outside the contact range.
    void Trackside(float radius, float lip, float gridRadius, std::vector<uint8_t>* atlas);
    // Flat clear disc and contiguous vertical inner wall, sharing the
    // same rim. Return the exact range to use for physical contacts.
    MeshRange Bowl(float radius, float height, ArenaSurface floor, ArenaSurface wall);
};

// Append after the cars. Draw mesh once at identity, use collision for
// CollisionWorld with keepNear at the origin and radius covering the disc.
// The optional RGBA8 atlas is 256 texels wide. Refresh its height afterwards.
Stadium BuildStadium(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                     std::vector<uint8_t>* atlas = nullptr);
}
