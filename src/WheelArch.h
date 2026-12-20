#pragma once

#include "CarFinish.h"
#include <DirectXMath.h>

namespace wheelArch
{
// A ray can hit another car's wheel. Inline queries reserve hit-group
// contributions 0 for ordinary geometry and 1 for transmitting car glass.
struct Table
{
    struct Pose { DirectX::XMFLOAT4 rotation, arch; };
    Pose wheel[carFinish::kArchSlots];

    template<class Draw>
    unsigned Capture(const Draw& draw, unsigned& used)
    {
        if (draw.extra.x != carFinish::kArchWheel || used >= carFinish::kArchSlots) return 0;
        wheel[used] = {draw.cabin, draw.extra};
        return 2u + used++;
    }
};
static_assert(sizeof(Table) == carFinish::kArchSlots * 32, "Per-wheel constants must match FrameCB");

// The original steering pivot can sit close to one sidewall. In a hard
// turn the tread can reach through the visual arch as the body rolls.
// Encode the opening in wheel space without moving either draw.
template<class Draw, class Model, class Wheel>
void Apply(Draw& draw, const DirectX::XMFLOAT4X4& body, const Model& model, const Wheel& wheel)
{
    if (!model.finishCandidate || model.reconstructed || !model.contactShell.indexCount ||
        wheel.smoke || !(wheel.radius > 0.0f)) return;
    using namespace DirectX;
    const XMMATRIX b = XMLoadFloat4x4(&body);
    const XMMATRIX w = XMLoadFloat4x4(&draw.world);
    const XMMATRIX inverse = XMMatrixTranspose(b);
    const XMVECTOR delta = XMVector3TransformNormal(w.r[3] - b.r[3], inverse) - XMLoadFloat3(&wheel.offset);
    XMVECTOR q = XMQuaternionNormalize(XMQuaternionRotationMatrix(w * inverse));
    if (XMVectorGetW(q) < 0.0f) q = XMVectorNegate(q);
    const XMVECTOR p = XMVectorScale(q, 1.0f / (1.0f + XMVectorGetW(q)));
    XMStoreFloat4(&draw.cabin, XMVectorSetW(p, 0.0f));
    draw.extra = XMFLOAT4(carFinish::kArchWheel, XMVectorGetY(delta), XMVectorGetZ(delta), wheel.radius);
}
}
