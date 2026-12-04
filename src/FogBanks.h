#pragma once

#include <DirectXMath.h>

#include <array>
#include <cstdint>

// Fog banks: patches of dense ground fog along a track (fog weather, rain and fog), where the
// visibility drops to a few metres. Each bank is a soft ellipsoid (long axis roughly along the
// road, a half height over the ground) with the density sigma * (1 - q)^3 inside it, q the squared
// normalised distance from its centre: densest at the centre, smoothly 0 at its edge and exactly
// 0 outside, so everything outside the banks (fog, lamps, the AI's speed) is as without them.
// The layout comes from the weather seed (Environment::SetBankLine); the banks drift slowly with
// the wind, thinning out at the end of their drift and forming again upwind (Environment::Compute).
// Scene.hlsl / Vegetation.hlsl integrate the same density in closed form (FogBankDepth).
struct FogBank
{
    DirectX::XMFLOAT3 center = {};       // world, near the ground (m)
    float sigma = 0.0f;                  // extra fog density at the centre now (1/m); 0 = gone
    float axisX = 1.0f, axisZ = 0.0f;    // long axis (unit, horizontal)
    float along = 100.0f, across = 40.0f; // half extents along / across (m)
    float height = 12.0f;                // half height (m)
};

constexpr uint32_t kMaxFogBanks = 16; // per track (Environment); the GPU gets the 8 nearest
using FogBankSet = std::array<FogBank, kMaxFogBanks>;

// Density of the banks at a point (1/m, without the weather's own fog).
float FogBankDensity(const FogBank& b, const DirectX::XMFLOAT3& p);
float FogBankDensity(const FogBankSet& banks, uint32_t count, const DirectX::XMFLOAT3& p);
// Optical depth of the banks along o + d t, t in [0, T] (d unit length): the closed form
// Scene.hlsl uses.
float FogBankDepth(const FogBank& b, const DirectX::XMFLOAT3& o, const DirectX::XMFLOAT3& d, float T);
float FogBankDepth(const FogBankSet& banks, uint32_t count, const DirectX::XMFLOAT3& o, const DirectX::XMFLOAT3& d,
                   float T);
// Visibility-limited speed (m/s) of an AI driver at visibility V (m): it can stop within what it
// sees plus a margin (look bankCaution scales the margin's caution; 0 = no limit).
float FogVisibilitySpeed(float visibility, float caution);
