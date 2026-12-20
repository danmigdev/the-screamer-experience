#pragma once

#include "DestructionAI.h"
#include "DestructionGrid.h"
#include "DestructionStadium.h"

namespace destruction
{
// One cross-section of a drivable strip. All coordinates are in metres.
struct Section
{
    DirectX::XMFLOAT2 centre, right; // horizontal x,z and unit direction across the road
    float halfWidth;
};

struct Circuit
{
    struct Leg
    {
        std::vector<Section> line, alternate;
    };
    Stadium venue;
    float radius = 0; // broad phase around the origin
    std::vector<Leg> legs; // each ends at the gate with the same index

    unsigned GateCount() const { return unsigned(legs.size()); }
    bool Grid(const std::vector<GridFootprint>& cars, uint32_t seed, uint32_t match, std::vector<GridPose>& out) const;
    bool Crossed(unsigned gate, DirectX::XMFLOAT3 from, DirectX::XMFLOAT3 to) const;
    Gate Guide(unsigned gate, DirectX::XMFLOAT3 position, float speed, unsigned route = 0) const;
    float Progress(unsigned gate, DirectX::XMFLOAT3 position) const;
};

namespace circuit
{
using V = DirectX::XMFLOAT2;
using P = DirectX::XMFLOAT3;
inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y}; }
inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y}; }
inline V operator*(V a, float b) { return {a.x * b, a.y * b}; }
inline V Forward(const Section& s) { return {-s.right.y, s.right.x}; }
inline P Point(V a, float y = 0) { return {a.x, y, a.y}; }
inline P At(const Section& s, float across, float y = 0, float along = 0)
{
    return Point(s.centre + s.right * across + Forward(s) * along, y);
}
constexpr uint32_t Paint(unsigned r, unsigned g, unsigned b) { return 0xff000000u | r | g << 8 | b << 16; }
constexpr ArenaSurface steel{Paint(62, 76, 84)}, dark{Paint(32, 38, 48)}, cream{Paint(225, 219, 196)};
constexpr ArenaSurface lamp{Paint(245, 249, 255), kPatternPack, UINT32_MAX, 6};
constexpr ArenaSurface amber{Paint(255, 164, 52), kPatternPack, UINT32_MAX, 6};

struct Strip
{
    Section a, b;
    ArenaSurface accent;
    bool walls = true;
};

// Generate the physical range first. Append the venue's landmarks before
// closing the combined draw range.
void Pave(Circuit& course, ArenaMesh mesh, const std::vector<Strip>& strips, std::vector<uint8_t>* atlas);
void Portal(ArenaMesh mesh, const Section& s, ArenaSurface accent, bool finish);
void Arrow(ArenaMesh mesh, const Section& s, ArenaSurface accent);
void Straight(Circuit& course, Section end);
} // namespace circuit
} // namespace destruction
