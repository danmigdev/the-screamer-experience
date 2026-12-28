#include "CameraHistory.h"
#include "Vegetation.h"

#include <cassert>
#include <cstdio>

using namespace DirectX;

static void CheckFrame(const CameraHistory::Frame& frame, bool cut, const XMMATRIX& previous, float time, float speed)
{
    assert(frame.cut == cut);
    for (int i = 0; i < 4; ++i) assert(XMVector4Equal(frame.prevViewProj.r[i], previous.r[i]));
    assert(frame.prevTime == time);
    assert(frame.cameraSpeed == speed);
}

static void CheckVegetation()
{
    CameraHistory camera;
    VegetationHistory plants;
    VegetationData data;
    auto& tree = data.prototypes.emplace_back();
    tree.lod0Count = tree.lod1Count = 3;
    data.instances.push_back({{0, 0, 0}, 1, 0, 1, 0, 0});
    VegetationDrawList draws;
    auto frame = [&](float distance, float time, float strength, float expectedPrevious, bool preparing = false) {
        const XMFLOAT3 eye{0, 0, -distance};
        const XMMATRIX view = XMMatrixTranslation(0, 0, distance) * XMMatrixPerspectiveFovLH(1, 1, 3000, 0.1f);
        const auto history = camera.Sample(time, eye, view);
        WindParams wind;
        wind.strength = strength;
        const WindParams previous = plants.BeginFrame(wind, history.cut, preparing);
        assert(previous.strength == expectedPrevious);
        XMFLOAT4X4 vp;
        XMStoreFloat4x4(&vp, view);
        VegetationSelectParams params;
        params.dt = time - history.prevTime;
        SelectVegetation(data, eye, vp, draws, preparing ? nullptr : &plants.lod, params);
        assert(draws.visible == 1);
        if (!preparing) camera.Commit(time, eye, view);
    };

    // Cross a LOD boundary without triggering the large camera jump heuristic.
    const float d = VegetationLodDistance(tree.radius);
    const float close = d - kVegLodHysteresis - 1, away = d + kVegLodHysteresis + 1;
    frame(close, 1, 0.1f, 0.1f);
    frame(away, 1.05f, 0.2f, 0.1f);
    assert(draws.fading == 1);
    // A prepared rewind must neither cancel the fade nor supply the next frame's wind.
    frame(close, 0, 0.9f, 0.9f, true);
    frame(away, 1.1f, 0.3f, 0.2f);
    assert(draws.fading == 1);

    camera.Reset();
    frame(close, 2, 0.9f, 0.9f, true);
    frame(away, 2, 0.4f, 0.4f);
    assert(draws.fading == 0 && draws.lod0 == 0);
    frame(close, 2.05f, 0.5f, 0.4f);
    assert(draws.fading == 1);
    frame(close, 0, 0.6f, 0.6f);
    assert(draws.fading == 0 && draws.lod0 == 1);
}

int main()
{
    CameraHistory history;
    const XMFLOAT3 start{1, 2, 3}, moved{4, 6, 3}, distant{81, -45, 37};
    const XMMATRIX a = XMMatrixTranslation(11, 12, 13);
    const XMMATRIX b = XMMatrixScaling(2, 3, 4);
    const XMMATRIX c = XMMatrixTranslation(-22, 23, 24);

    // Preparation can sample several views. Only a recorded frame supplies history.
    CheckFrame(history.Sample(1, start, a), true, a, 1, 0);
    CheckFrame(history.Sample(2, moved, b), true, b, 2, 0);
    history.Commit(2, start, a);
    CheckFrame(history.Sample(2.5f, moved, b), false, a, 2, 10);
    history.Commit(2.5f, moved, b);
    // A paused camera can move without advancing scene time.
    CheckFrame(history.Sample(2.5f, start, a), false, b, 2.5f, 0);

    // Cuts, recoveries and target changes all invalidate the previous view.
    history.Reset();
    history.Reset();
    CheckFrame(history.Sample(3, distant, c), true, c, 3, 0);
    CheckFrame(history.Sample(4, start, a), true, a, 4, 0);
    history.Commit(4, start, a);
    CheckFrame(history.Sample(5, moved, b), false, a, 4, 5);

    // Rewinding a replay cuts even without a separate notification.
    CheckFrame(history.Sample(1, distant, c), true, c, 1, 0);
    history.Commit(1, distant, c);
    CheckFrame(history.Sample(2, distant, b), false, c, 1, 0);
    CheckVegetation();
    std::puts("Camera history tests passed.");
}
