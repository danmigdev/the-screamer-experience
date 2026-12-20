#include "Cockpit.h"
#include "CarFinish.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>

using namespace DirectX;

static void CheckGearDisplay(int last)
{
    CockpitModel panel;
    for (int i = 0; i <= last; ++i)
    {
        CockpitPart lamp;
        lamp.kind = kCockpitLamp;
        lamp.p[6] = float(kLampGear);
        lamp.p[7] = float(i);
        lamp.p[8] = 1.0f;
        panel.parts.push_back(lamp);
    }
    CockpitPart alternate;
    alternate.kind = kCockpitLamp;
    alternate.p[6] = float(kLampManual);
    panel.parts.push_back(alternate);
    CockpitAnim anim;
    CockpitInput input;
    XMStoreFloat4x4(&input.body, XMMatrixIdentity());
    std::vector<DrawItem> draws(panel.parts.size());
    auto check = [&](int expected) {
        PlaceCockpitDraws(panel, anim, input, draws.data(), true, false, true);
        assert(anim.lampsLit == 1);
        assert(bool(draws.back().flags & kDrawHidden) != input.alternate);
        assert(draws.back().tint.w == 1.0f);
        for (int i = 0; i <= last; ++i)
            assert((draws[i].tint.w > 1.0f) == (expected == i));
    };
    anim.gear = last + 2;
    check(0);
    input.alternate = true;
    input.kmh = 230.0f;
    check(last);
    assert(anim.gear == last + 2);
    // Live neutral and coasting in an engaged gear come from the gearbox.
    input.rpm01 = .35f;
    anim.gear = 0;
    check(0);
    input.kmh = 0.0f;
    for (int i = 1; i <= last; ++i)
    {
        anim.gear = i;
        check(i);
    }
}

static void CheckCabinLight()
{
    CockpitModel panel;
    CockpitPart trim;
    trim.kind = kCockpitStatic;
    panel.parts.push_back(trim);
    CockpitPart lamp;
    lamp.kind = kCockpitLamp;
    panel.parts.push_back(lamp);
    const auto wipers = WiperTiming::ForRain(0.0f);
    CockpitInput input;
    XMStoreFloat4x4(&input.body, XMMatrixIdentity());
    input.instruments = 1.0f;
    CockpitAnim anim;
    AnimateCockpit(panel, anim, input, wipers);
    assert(anim.cover == 0.0f);
    input.inTunnel = true;
    AnimateCockpit(panel, anim, input, wipers);
    assert(anim.cover == 0.0f); // paused
    CockpitAnim slow = anim;
    input.dt = 1.0f / 30;
    for (int i = 0; i < 6; ++i) AnimateCockpit(panel, slow, input, wipers);
    input.dt = 1.0f / 60;
    for (int i = 0; i < 12; ++i) AnimateCockpit(panel, anim, input, wipers);
    assert(anim.cover > 0.5f && anim.cover < 1.0f && std::fabs(anim.cover - slow.cover) < 1e-5f);
    DrawItem draws[2]{};
    draws[0].extra.x = carFinish::kFinishCabin;
    PlaceCockpitDraws(panel, anim, input, draws, true, true, true);
    assert(draws[0].reflect == anim.cover && draws[1].reflect == 0.0f);
    anim = CockpitAnim{};
    AnimateCockpit(panel, anim, input, wipers);
    assert(anim.cover == 1.0f); // seek into a tunnel
    input.inTunnel = false;
    AnimateCockpit(panel, anim, input, wipers);
    assert(anim.cover > slow.cover && anim.cover < 1.0f);
}

int main()
{
    CheckCabinLight();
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
    using C = CockpitAdjustment;
    for (float lateral : {0.0f, 0.41f})
    {
        CockpitModel cm;
        cm.eye = {lateral, 1.35f, 0.43f};
        cm.wheelCentre = {lateral, 1.0f, -0.07f};
        cm.pitch = 0.13f;
        CockpitAnim anim;
        anim.head = {0, 0.01f, -0.025f};
        const auto initial = InteriorCamera(cm, anim, body, 1.14f);
        const auto atRest = local(initial.eye);
        // The canopy peak is ahead of the driver, but both shoulders are behind.
        auto sloping = cabin;
        sloping.z = cm.eye.z - 0.3f;
        cm.shoulderL.z = cm.eye.z + 0.12f;
        cm.shoulderR.z = cm.eye.z + 0.08f;
        float previous = XMVectorGetZ(atRest);
        for (int step = 1; step <= C::limit; ++step)
        {
            C adjust;
            adjust.steps[C::Reach] = -step;
            const auto back = local(InteriorCamera(cm, anim, body, 1.14f, adjust, sloping).eye);
            assert(same(XMVectorGetX(back), lateral) && XMVectorGetZ(back) > previous);
            assert(XMVectorGetZ(back) < cm.shoulderR.z);
            previous = XMVectorGetZ(back);
        }
        C blocked;
        blocked.steps[C::Reach] = -C::limit;
        cm.shoulderR.z = cm.eye.z;
        const auto fixed = local(InteriorCamera(cm, anim, body, 1.14f, blocked, sloping).eye);
        assert(same(XMVectorGetZ(fixed), XMVectorGetZ(atRest)));
        for (int height : {-C::limit, 0, C::limit})
        for (int reach : {-C::limit, 0, C::limit})
        {
            C view;
            view.steps[C::Height] = height;
            view.steps[C::Reach] = reach;
            const auto cam = InteriorCamera(cm, anim, body, 1.14f, view, cabin);
            for (auto axis : {C::CentreX, C::CentreY, C::LeftX, C::LeftY, C::RightX, C::RightY})
            for (int n : {-C::limit, 0, C::limit})
            {
                C aimed = view;
                aimed.steps[axis] = n;
                const auto adjusted = InteriorCamera(cm, anim, body, 1.14f, aimed, cabin);
                assert(std::memcmp(&cam, &adjusted, sizeof(cam)) == 0);
            }
            const auto point = local(cam.eye);
            const auto delta = XMVectorSubtract(point, atRest);
            assert(same(XMVectorGetX(point), lateral) && same(cam.fovY, initial.fovY));
            const float dy = XMVectorGetY(delta), dz = XMVectorGetZ(delta);
            assert(height ? dy * height > 0 : same(dy, 0));
            assert(reach ? dz * reach < 0 : same(dz, 0));
            assert(XMVectorGetY(point) > cm.wheelCentre.y && XMVectorGetY(point) < cabin.y);
            assert(XMVectorGetZ(point) > cm.wheelCentre.z && XMVectorGetZ(point) < cabin.z);
            const auto targetDelta = XMVectorSubtract(local(cam.target), local(initial.target));
            assert(same(XMVectorGetY(targetDelta), dy) && same(XMVectorGetZ(targetDelta), dz));
        }
    }
    C edit;
    for (int i = 0; i < 40; ++i) edit.Nudge(C::RightY, 1);
    assert(edit.steps[C::RightY] == C::limit && edit.steps[C::LeftY] == 0);
    for (int i = 0; i < 40; ++i) edit.Nudge(C::RightY, -1);
    assert(edit.steps[C::RightY] == -C::limit && edit.steps[C::RightX] == 0);
    CockpitModel model;
    std::vector<Vertex> vertices(4);
    vertices[0].pattern = kPatternMirror;
    vertices[1].pattern = kPatternMirror | (6u << 29);
    vertices[1].pos.x = 1.1f;
    vertices[2].pattern = kPatternMirror;
    vertices[2].pos.x = -1.1f;
    const std::vector<uint32_t> indices = {3, 0, 1, 2};
    assert(FittedMirrors(model, {0, 1}, vertices, indices) == 0);
    model.parts.push_back({kCockpitStatic, {1, 1}});
    assert(FittedMirrors(model, {2, 1}, vertices, indices) == (C::Centre | C::Left));
    assert(FittedMirrors(model, {3, 1}, vertices, indices) == (C::Centre | C::Right));
    assert(FittedMirrors(model, {2, 2}, vertices, indices) == (C::Centre | C::Left | C::Right));
    model.parts.clear();
    vertices.push_back(vertices[1]);
    vertices.push_back(vertices[2]);
    vertices[4].pos = {1.3f, 0.2f, -0.2f};
    vertices[5].pos = {-1.3f, 0.2f, -0.2f};
    MirrorTargets glass;
    assert(FittedMirrors(model, {0, 4}, vertices, {1, 4, 2, 5}, &glass) == (C::Left | C::Right));
    for (auto axis : {C::Count, C::Height, C::Reach, C::CentreX, C::CentreY}) assert(!glass.Find(axis));
    assert(glass.Find(C::LeftX) && glass.Find(C::LeftX) == glass.Find(C::LeftY));
    assert(glass.Find(C::RightX) && glass.Find(C::RightX) == glass.Find(C::RightY));
    for (auto axis : {C::LeftX, C::LeftY, C::RightX, C::RightY})
    {
        const auto& mirror = *glass.Find(axis);
        const bool left = axis == C::LeftX || axis == C::LeftY;
        const auto before = centre;
        const auto inset = MakeMirrorInset(centre, body, mirror, 16.f / 9.f);
        assert(inset.mask == (left ? C::Left : C::Right));
        const auto map = pose * XMLoadFloat4x4(&inset.viewProj);
        for (int index : {left ? 1 : 2, left ? 4 : 5})
        {
            const auto corner = XMVector3TransformCoord(XMLoadFloat3(&vertices[index].pos), map);
            const float x = XMVectorGetX(corner), y = XMVectorGetY(corner);
            assert((left ? x < 0 : x > 0) && std::fabs(x) < 1.0f);
            assert(y < 0 && y > -0.5f);
            assert(XMVectorGetZ(corner) > 0.97f && XMVectorGetZ(corner) < 1.f);
        }
        assert(std::memcmp(&centre, &before, sizeof(before)) == 0);
    }
    MirrorTarget visible{{0.f, XMVectorGetY(eye), XMVectorGetZ(eye) - 1.f}, {0.12f, 0.04f, 0.f}, C::Centre};
    assert(!MakeMirrorInset(centre, body, visible, 4.f / 3.f).mask);
    visible.centre.x = 0.9f;
    assert(MakeMirrorInset(centre, body, visible, 4.f / 3.f).mask == C::Centre);
    assert(!MakeMirrorInset(centre, body, visible, 21.f / 9.f).mask);
    assert(!MakeMirrorInset(centre, body, {}, 1.f).mask);
    assert(FittedMirrors(model, {0, 0}, vertices, {}, &glass) == 0 && !glass.Find(C::LeftX));
    CheckGearDisplay(1);
    CheckGearDisplay(3);
    std::puts("Cabin seat and instrument tests passed");
}
