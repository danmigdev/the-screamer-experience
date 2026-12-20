#pragma once

#include <DirectXMath.h>

#include <cstdint>
#include <vector>

namespace destruction
{
// Metres either side of the drive origin, including the wheels. Use the
// larger reach on each axis for a footprint whose origin is off-centre.
struct GridFootprint
{
    float halfWidth, halfLength;
};

struct GridPose
{
    DirectX::XMFLOAT3 position, forward;
    unsigned slot;
};

// The flat, clear disc has centre (0,0,0) and radius up to the nearest
// barrier. Results stay in car order. Increment match only for a new bout.
bool BuildGrid(const std::vector<GridFootprint>& cars, float radius, uint32_t seed, uint32_t match,
               std::vector<GridPose>& out, float cameraBack = 9.0f);

// Project a driver or camera into the disc, keeping Y. For a driver reserve
// the footprint's corner radius, for a camera its near-plane clearance.
DirectX::XMFLOAT3 ClampToArena(DirectX::XMFLOAT3 point, float radius, float inset = 0.5f);
}
