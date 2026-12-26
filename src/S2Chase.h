#pragma once

#include "CollisionWorld.h"

#include <algorithm>
#include <cmath>

namespace s2chase
{
// The measured stationary rear view places the lower edge near 87% of
// the picture height. Hold this composition independently of the grid
// spacing. Speed FOV and suspension movement are applied afterwards.
constexpr float kEyeHeight = 2.6f;
constexpr float kAimHeight = 1.0f;
constexpr float kLookAhead = 6.0f;

inline float Distance(float rear)
{
    const float slope = (2.0f * 0.87f - 1.0f) * std::tan(DirectX::XMConvertToRadians(31.0f));
    // The pitch depends slightly on the eye distance. Refine the
    // perspective projection from a level-road estimate.
    float back = rear + kEyeHeight;
    for (int i = 0; i < 3; ++i)
    {
        const float pitch = (kEyeHeight - kAimHeight) / (back + kLookAhead);
        back = rear + kEyeHeight * (1.0f - pitch * slope) / (slope + pitch);
    }
    return back;
}

inline float Distance(const CollisionWorld::Box& box, const DirectX::XMFLOAT3& centre)
{
    using namespace DirectX;
    const auto offset = XMLoadFloat3(&box.base) - XMLoadFloat3(&centre);
    const float rear = box.halfL - XMVectorGetX(XMVector3Dot(offset, XMLoadFloat3(&box.fwd)));
    return Distance(std::max(0.0f, rear));
}
}
