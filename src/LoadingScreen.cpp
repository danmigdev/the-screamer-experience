#include "LoadingScreen.h"

void LoadingScreen::Begin(Device& device, View view)
{
    device_ = &device;
    view_ = view;
    progress_ = {};
    progress_.Completed(Step::Handoff);
    last_ = next_ = Clock::now();
    if (view != View::Selector && view != View::Picture) return;

    // Save the outgoing picture on its own frame, before the swap chain
    // rotates. The next renderer can then replace all scene resources.
    const auto heap = HeapProps(D3D12_HEAP_TYPE_DEFAULT);
    const auto desc = Tex2DDesc(Device::kBackBufferFormat, device.Width(), device.Height(), D3D12_RESOURCE_FLAG_NONE);
    CHECK_HR(device.Get()->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &desc,
                                                   D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&image_)));
    auto* bb = device.BackBuffer();
    auto* cmd = device.Cmd();
    auto read = TransitionBarrier(bb, D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_COPY_SOURCE);
    cmd->ResourceBarrier(1, &read);
    cmd->CopyResource(image_.Get(), bb);
    D3D12_RESOURCE_BARRIER done[] = {
        TransitionBarrier(bb, D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT),
        TransitionBarrier(image_.Get(), D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_COPY_SOURCE)};
    cmd->ResourceBarrier(2, done);
}

void LoadingScreen::Wait()
{
    if (submitted_ && fence_->GetCompletedValue() < submitted_)
        CHECK_HR(fence_->SetEventOnCompletion(submitted_, nullptr));
}

void LoadingScreen::Reset()
{
    Wait();
    image_.Reset();
    list_.Reset();
    allocator_.Reset();
    fence_.Reset();
    submitted_ = 0;
    device_ = nullptr;
}

void LoadingScreen::Complete()
{
    if (!device_) return;
    if (submitted_ && view_ != View::Black)
    {
        progress_.Completed(Step::Ready);
        Wait(); // always submit the final progress state
        Update();
    }
    Reset();
}

void LoadingScreen::Update()
{
    MSG msg;
    while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE))
    {
        if (msg.message == WM_QUIT || msg.message == WM_CLOSE) throw Closed{};
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    const auto now = Clock::now();
    next_ = now + std::chrono::milliseconds(15);
    if (!device_) return; // process events without drawing during startup and teardown
    progress_.Advance(std::chrono::duration<float>(now - last_).count());
    last_ = now;
    Draw();
}

void LoadingScreen::Draw()
{
    // Resource uploads can use the engine's queue and idle fence. This
    // list has its own allocator and fence and never advances FrameNumber.
    if (!list_)
    {
        auto* d = device_->Get();
        CHECK_HR(d->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator_)));
        CHECK_HR(d->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator_.Get(), nullptr, IID_PPV_ARGS(&list_)));
        CHECK_HR(d->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence_)));
    }
    else
    {
        // An upload can still be ahead of us on the queue. Keep servicing
        // messages with the last picture visible until the allocator is free.
        if (submitted_ && fence_->GetCompletedValue() < submitted_) return;
        CHECK_HR(allocator_->Reset());
        CHECK_HR(list_->Reset(allocator_.Get(), nullptr));
    }
    device_->AcquireBackBuffer();
    auto* bb = device_->BackBuffer();
    const auto rtv = device_->BackBufferRtv();
    auto transition = [&](D3D12_RESOURCE_STATES before, D3D12_RESOURCE_STATES after) {
        auto barrier = TransitionBarrier(bb, before, after);
        list_->ResourceBarrier(1, &barrier);
    };
    if (image_)
    {
        transition(D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_COPY_DEST);
        list_->CopyResource(bb, image_.Get());
        transition(D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_RENDER_TARGET);
    }
    else
    {
        transition(D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_RENDER_TARGET);
        const float black[] = {0, 0, 0, 1};
        list_->ClearRenderTargetView(rtv, black, 0, nullptr);
    }
    if (view_ != View::Black)
    {
        const auto bar = LoadingProgress::Bounds(int(device_->Width()), int(device_->Height()), view_ == View::Selector);
        const int w = bar.right - bar.left;
        auto paint = [&](int a, int b, float r, float g, float blue) {
            const D3D12_RECT rect = {bar.left + std::max(0, a), bar.top, bar.left + std::min(w, b), bar.bottom};
            const float color[] = {r, g, blue, 1};
            if (rect.left < rect.right) list_->ClearRenderTargetView(rtv, color, 1, &rect);
        };
        paint(0, w, 0.16f, 0.18f, 0.21f);
        const int fill = int(w * progress_.fill);
        paint(0, fill, 1.0f, 0.39f, 0.13f);
        if (fill < w)
        {
            const int size = std::max(3, w / 10);
            const int pos = int(progress_.phase * (w + size)) - size;
            paint(pos, std::min(fill, pos + size), 1.0f, 0.75f, 0.32f);
            paint(std::max(fill, pos), pos + size, 0.53f, 0.56f, 0.60f);
        }
    }
    transition(D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_PRESENT);
    CHECK_HR(list_->Close());
    ID3D12CommandList* lists[] = {list_.Get()};
    device_->Queue()->ExecuteCommandLists(1, lists);
    CHECK_HR(device_->Queue()->Signal(fence_.Get(), submitted_ + 1));
    ++submitted_;
    device_->Present(false);
}
