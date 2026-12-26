#include "S2DrivingView.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace DirectX;

int main()
{
    std::vector<Vertex> vertices(13);
    std::vector<uint32_t> indices(18);
    const CockpitModel view = s2view::Build(vertices, indices);
    size_t cursor = 18;
    for (const auto& p : view.parts)
    {
        assert(p.mesh.indexStart == cursor && p.mesh.indexCount && p.mesh.indexCount % 3 == 0);
        cursor += p.mesh.indexCount;
    }
    assert(view.valid && cursor == indices.size());
    for (size_t i = 18; i < indices.size(); ++i)
    {
        assert(indices[i] >= 13 && indices[i] < vertices.size());
        const auto& v = vertices[indices[i]];
        assert(std::isfinite(v.pos.x + v.pos.y + v.pos.z) && v.pos.z < -.1f);
        assert(std::isfinite(v.normal.x + v.normal.y + v.normal.z));
    }
    DrawItem body{};
    XMStoreFloat4x4(&body.world, XMMatrixTranslation(3, 5, 7));
    body.cabin = {.8f, 1.6f, .5f, .9f};
    const auto centre = s2view::Frame(body, CabinSeat::Centre);
    const auto side = s2view::Frame(body, CabinSeat::Side);
    assert(centre._41 == 3 && side._41 > centre._41 && side._41 < 3.9f);
    assert(centre._42 > 5.8f && centre._42 < 6.6f);
    body.cabin = {};
    assert(std::isfinite(s2view::Frame(body, CabinSeat::Side)._42));

    std::vector<DrawItem> draws;
    AppendCockpitDraws(view, body, draws);
    assert(draws.size() == view.parts.size());
    for (const auto& d : draws) assert(d.flags & kDrawHidden);
    CockpitInput in{};
    in.body = side;
    in.steer = .2f;
    in.dt = 1.0f / 60;
    CockpitAnim anim{};
    const auto update = [&] {
        AnimateCockpit(view, anim, in, WiperTiming::ForRain(0));
        PlaceCockpitDraws(view, anim, in, draws.data(), true, false, true);
    };
    update();
    assert(anim.speedAngle == 0 && anim.wheelAngle > 0);
    const auto idle = anim.rpmAngle;
    in.steer = -.2f;
    in.kmh = 112;
    in.speed = in.kmh / 3.6f;
    for (int j = 0; j < 90; ++j) update();
    assert(anim.wheelAngle < 0 && anim.speedAngle > 0 && anim.rpmAngle > idle);
    int displayed = 0;
    for (size_t j = 0; j < view.parts.size(); ++j)
    {
        const auto& p = view.parts[j];
        if (p.kind == kCockpitLamp && p.p[6] == kLampGear && !(draws[j].flags & kDrawHidden))
        {
            assert(int(p.p[7]) == anim.gear);
            ++displayed;
        }
    }
    assert(displayed == 1);
    std::puts("S2 interior geometry, placement, steering, needles and gear passed");
}
