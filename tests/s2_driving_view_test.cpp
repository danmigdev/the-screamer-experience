#include "S2DrivingView.h"
#include "S2Canopy.h"
#include "S2Instruments.h"
#include "S2Bonnet.h"

#include <cassert>
#include <cmath>
#include <cstdio>

using namespace DirectX;

int main()
{
    std::vector<Vertex> vertices(13);
    std::vector<uint32_t> indices(18);
    const s2view::Canopy low{true,{0,.96f,-1.27f},{0,1.35f,-.2f},
        {.9f,.94f,-1.14f},{-.88f,.94f,-1.11f},{.70f,1.33f,-.23f},{-.68f,1.33f,-.21f},
        1.15f,.84f,-.81f,1.41f};
    const s2view::Canopy tall{true,{0,1.35f,-.91f},{0,1.94f,-.12f},
        {1.02f,1.35f,-.89f},{-1.02f,1.35f,-.89f},{.78f,1.94f,-.12f},{-.78f,1.94f,-.12f},
        1.97f,1.02f,-1.02f,2.1f};
    assert(!s2view::Build(vertices,indices,{},{}).valid);
    assert(vertices.size()==13 && indices.size()==18);
    const CockpitModel view = s2view::Build(vertices,indices,low,{true,1.49f,.85f,.15f,true});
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
        assert(std::isfinite(v.pos.x + v.pos.y + v.pos.z) && v.pos.z < view.eye.z && v.texBase == carFinish::kS2InteriorTag);
        assert(std::abs(XMVectorGetX(XMVector3LengthSq(XMLoadFloat3(&v.normal)))-1) < .001f);
    }
    DrawItem body{};
    XMStoreFloat4x4(&body.world, XMMatrixTranslation(3, 5, 7));
    body.cabin = {.8f, 1.6f, .5f, .9f};
    const auto instrument = [](const CockpitModel& m, uint32_t kind) {
        for (const auto& p : m.parts) if (p.kind == kind) return p;
        assert(false);
        return CockpitPart{};
    };
    const auto tallView = s2view::Build(vertices,indices,tall,{true,1.69f,.78f,.42f,false});
    for (const auto* m : {&tallView, &view})
    {
        const auto& g = m == &view ? low : tall;
        assert(m->eye.x > 0 && m->eye.x < g.leftX && m->eye.y > g.cowl.y && m->eye.y < g.roofY);
        assert(m->eye.z > g.header.z && m->eye.z < g.rearZ && m->wheelCentre.x == m->eye.x);
        assert(m->wheelCentre.z > g.cowl.z && m->wheelCentre.z < m->eye.z);
        const auto speed = instrument(*m,kCockpitNeedleSpeed), rpm = instrument(*m,kCockpitNeedleRpm);
        assert((speed.p[0] < rpm.p[0]) == (m == &view));
        assert(speed.p[1] > rpm.p[1] && speed.p[2] < m->wheelCentre.z);
        assert(CockpitDashLight(*m,body.world,1).valid && !CockpitDashLight(*m,body.world,0).valid);
        bool hasLeft = false, hasRight = false;
        const auto& part = m->parts.front().mesh;
        for (size_t j = 0; j < part.indexCount; ++j)
        {
            const auto v = vertices[indices[part.indexStart+j]].pos;
            const auto onCorner = [&](XMFLOAT3 p) {
                return XMVectorGetX(XMVector3LengthSq(XMLoadFloat3(&v)-XMLoadFloat3(&p))) < 1e-8f;
            };
            hasLeft |= onCorner(g.bottomLeft);
            hasRight |= onCorner(g.bottomRight);
        }
        assert(hasLeft && hasRight);
    }
    assert(tallView.eye.y > view.eye.y && tallView.wheelAxis.y > view.wheelAxis.y);
    const auto inferred = s2view::Build(vertices,indices,low,{});
    assert(inferred.valid && inferred.eye.x == view.eye.x && inferred.wheelCentre.z == view.wheelCentre.z);
    const auto& first = inferred.parts.front().mesh;
    assert(first.indexStart > tallView.parts.back().mesh.indexStart);
    const auto cam = InteriorCamera(view,{},body.world,1.f,{},{});
    assert(std::abs(cam.eye.x-(view.eye.x+3)) < 1e-5f && std::abs(cam.eye.z-(view.eye.z+7)) < 1e-5f);
    assert(cam.target.z < cam.eye.z && cam.target.y < cam.eye.y);
    s2view::ShowBonnet(body,true,low.cowl.z);
    assert(body.extra.x == carFinish::kS2Bonnet && body.extra.y == low.cowl.z);
    s2view::ShowBonnet(body,true,0);
    assert(body.flags & kDrawNoRaster);
    s2view::ShowBonnet(body,false,low.cowl.z);
    assert(body.extra.x == 0 && !(body.flags & kDrawNoRaster));

    std::vector<DrawItem> draws;
    AppendCockpitDraws(view, body, draws);
    assert(draws.size() == view.parts.size());
    for (const auto& d : draws) assert(d.flags & kDrawHidden);
    assert(draws.front().extra.x == carFinish::kFinishCabin);
    assert(draws.back().extra.x == carFinish::kFinishWheel);
    CockpitInput in{};
    in.body = body.world;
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
