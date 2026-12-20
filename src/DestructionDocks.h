#pragma once

#include "DestructionStadium.h"

#include <array>

namespace destruction
{
constexpr float kDocksRadius = 84.0f;
constexpr float kDocksGridRadius = 60.0f;

struct DockCover
{
    float x, z, halfX, halfZ;
};

// World-space footprints shared by the visible boxes, collision and AI.
inline constexpr std::array<DockCover, 4> kDocksCover{{
    {0, 68, 6.1f, 2.6f}, {68, 0, 2.6f, 6.1f}, {0, -68, 6.1f, 2.6f}, {-68, 0, 2.6f, 6.1f}
}};

// Fraction of the segment from the camera anchor to the eye that stays
// clear of the stacks. A ray passing above the roof stays unobstructed.
float DockSight(DirectX::XMFLOAT3 here, DirectX::XMFLOAT3 eye, float margin = 0.4f);

// First bend around cover in world space. Re-evaluate as the target moves.
// False leaves waypoint untouched when the direct approach is clear.
bool DockDetour(DirectX::XMFLOAT3 here, DirectX::XMFLOAT3 target, float margin, DirectX::XMFLOAT3& waypoint);

Stadium BuildDocks(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                   std::vector<uint8_t>* atlas = nullptr);
}
