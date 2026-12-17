#pragma once

#include <cstdint>
#include <DirectXMath.h>

// Visual wall scrapes require sliding along the barrier (m/s).
constexpr float kWallScrapeMinSpeed = 2.0f;

// Contact between a car and another car or the environment, reported by the collision step
// (one entry per contact per simulation step). Shared by physics, effects and damage.
struct ContactEvent
{
    uint32_t carA = 0;               // car index
    uint32_t carB = 0xFFFFFFFFu;     // other car index, 0xFFFFFFFF = environment (wall, barrier, object)
    DirectX::XMFLOAT3 position = {}; // contact point, world space (m)
    DirectX::XMFLOAT3 normal = {};   // unit normal, from B / the wall towards A
    float relSpeed = 0.0f;           // closing speed along the normal before the response (m/s)
    float impulse = 0.0f;            // speed change applied to car A along the normal (m/s)
    uint32_t type = 0;               // 0 = impact car-car, 1 = impact car-wall, 2 = sliding/scraping contact
};
