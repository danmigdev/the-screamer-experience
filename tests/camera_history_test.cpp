#include "CameraHistory.h"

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
    std::puts("Camera history tests passed.");
}
