#include "Cockpit.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace DirectX;

int main()
{
    const XMFLOAT4 cabin{0.7f, 1.8f, 0.75f, 0.8f};
    const XMMATRIX pose = XMMatrixRotationRollPitchYaw(0.12f, -0.8f, 0.2f) * XMMatrixTranslation(5, 6, 9);
    XMFLOAT4X4 body;
    XMStoreFloat4x4(&body, pose);
    const auto centre = InteriorCameraFromCabin(cabin, body, 1.2f, CabinSeat::Centre);
    const auto side = InteriorCameraFromCabin(cabin, body, 1.2f, CabinSeat::Side);
    const XMMATRIX inverse = XMMatrixInverse(nullptr, pose);
    auto local = [inverse](const XMFLOAT3& p) {
        return XMVector3TransformCoord(XMLoadFloat3(&p), inverse);
    };
    auto same = [](float a, float b) { return std::fabs(a - b) < 1e-5f; };
    const XMVECTOR eye = local(centre.eye);
    const XMVECTOR seat = local(side.eye);
    assert(same(XMVectorGetX(eye), 0) && same(XMVectorGetX(local(centre.target)), 0));
    assert(same(XMVectorGetX(seat), 0.36f) && same(XMVectorGetX(local(side.target)), 0.36f));
    assert(same(XMVectorGetY(eye), XMVectorGetY(seat)) && same(XMVectorGetZ(eye), XMVectorGetZ(seat)));
    assert(same(centre.fovY, 1.2f) && same(centre.fovY, side.fovY));
    const auto unknown = InteriorCameraFromCabin({}, body, 1.2f, CabinSeat::Centre);
    assert(same(XMVectorGetX(local(unknown.eye)), 0));
    std::puts("Cabin seat tests passed");
}
