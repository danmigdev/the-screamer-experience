#pragma once

#include <cstdint>
#include <DirectXMath.h>

// State of one tyre's contact patch, reported by the scene every frame (all cars, all tyres).
// The effects system derives tyre smoke, dust and skid marks from it.
struct TyreContact
{
    uint32_t car = 0;                 // car index
    uint32_t wheel = 0;               // wheel index within the car (stable while racing)
    bool front = false;
    DirectX::XMFLOAT3 position = {};  // contact patch centre, world space (m), on the road
    DirectX::XMFLOAT3 normal = {};    // road / chassis up
    DirectX::XMFLOAT3 heading = {};   // rolling direction of the tyre (unit, in the road plane)
    DirectX::XMFLOAT3 velocity = {};  // velocity of the car at the wheel (m/s)
    DirectX::XMFLOAT3 slip = {};      // sliding velocity of the tread over the road (m/s)
    float width = 0.3f;               // tread width (m)
    float radius = 0.35f;             // wheel radius (m)
};
