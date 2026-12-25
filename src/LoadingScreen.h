#pragma once

#include "Device.h"
#include "LoadingProgress.h"

#include <chrono>
#include <future>

// Lives on the window thread across front-end sessions. A job exclusively
// owns the objects it prepares until its future returns. Only this thread
// touches the message queue, swap chain and loading command list.
class LoadingScreen
{
public:
    using Step = LoadingProgress::Step;
    enum class View { Selector, Picture, Black, Start };
    struct Closed {};

    void Begin(Device& device, View view);
    void Complete();
    void Reset();
    void Completed(Step step) { progress_.Completed(step); }

    template<class Work>
    auto Prepare(Work work, bool pumpWithoutDisplay = false) -> decltype(work())
    {
        if (!device_ && !pumpWithoutDisplay) return work(); // direct command-line runs
        if (!device_) next_ = Clock::now();
        auto job = std::async(std::launch::async, [&] {
            // MSVC expands __FILE__ in this header to the workstation's absolute path.
            const HRESULT init = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
            if (FAILED(init)) ThrowHr(init, "CoInitializeEx", "LoadingScreen.h", __LINE__);
            struct Apartment { ~Apartment() { CoUninitialize(); } } apartment;
            return work();
        });
        // A future from launch::async joins on destruction, including on
        // close or device failure. Captured session objects stay alive.
        while (job.wait_until(next_) != std::future_status::ready) Update();
        return job.get();
    }

private:
    using Clock = std::chrono::steady_clock;
    Device* device_ = nullptr;
    View view_ = View::Black;
    LoadingProgress progress_;
    Clock::time_point last_, next_;
    ComPtr<ID3D12Resource> image_;
    ComPtr<ID3D12CommandAllocator> allocator_;
    ComPtr<ID3D12GraphicsCommandList> list_;
    ComPtr<ID3D12Fence> fence_;
    uint64_t submitted_ = 0;

    void Update();
    void Draw();
    void Wait();
};
