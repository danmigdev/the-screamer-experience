#include "Device.h"
#include "FrameStalls.h"

#include <stdexcept>

namespace
{
struct Candidate
{
    ComPtr<IDXGIAdapter1> adapter;
    GpuAdapterInfo info;
};

// Hardware D3D12 adapters in high-performance order (on hybrid laptops the discrete GPU first).
std::vector<Candidate> EnumerateAdapters(IDXGIFactory6* factory, bool log)
{
    std::vector<Candidate> candidates;
    for (UINT i = 0;; ++i)
    {
        ComPtr<IDXGIAdapter1> a;
        if (factory->EnumAdapterByGpuPreference(i, DXGI_GPU_PREFERENCE_HIGH_PERFORMANCE, IID_PPV_ARGS(&a)) ==
            DXGI_ERROR_NOT_FOUND)
            break;
        DXGI_ADAPTER_DESC1 desc = {};
        a->GetDesc1(&desc);
        if (desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE) continue;
        if (FAILED(D3D12CreateDevice(a.Get(), D3D_FEATURE_LEVEL_11_0, __uuidof(ID3D12Device), nullptr))) continue;
        Candidate c;
        c.adapter = a;
        c.info.name = desc.Description;
        c.info.luid = desc.AdapterLuid;
        c.info.vendorId = desc.VendorId;
        c.info.dedicatedVideoMemory = desc.DedicatedVideoMemory;
        if (log)
            LogInfo("Adapter %zu: %s (vendor 0x%04X, %zu MB)", candidates.size(), WideToUtf8(c.info.name).c_str(),
                    desc.VendorId, desc.DedicatedVideoMemory / (1024 * 1024));
        candidates.push_back(c);
    }
    return candidates;
}

// Explicit index, otherwise the first NVIDIA adapter (DLSS), otherwise the first one.
size_t PickAdapter(const std::vector<Candidate>& candidates, int adapterOverride)
{
    if (adapterOverride >= 0)
    {
        if (static_cast<size_t>(adapterOverride) >= candidates.size())
            throw std::runtime_error("--adapter index out of range");
        return static_cast<size_t>(adapterOverride);
    }
    for (size_t i = 0; i < candidates.size(); ++i)
        if (candidates[i].info.IsNvidia()) return i;
    return 0;
}
} // namespace

bool Device::FindRenderOutput(int adapterOverride, RECT& desktopRect, GpuAdapterInfo& adapter)
{
    ComPtr<IDXGIFactory6> factory;
    if (FAILED(CreateDXGIFactory2(0, IID_PPV_ARGS(&factory)))) return false;
    const auto candidates = EnumerateAdapters(factory.Get(), false);
    if (candidates.empty()) return false;
    const Candidate& c = candidates[PickAdapter(candidates, adapterOverride)];
    adapter = c.info;
    ComPtr<IDXGIOutput> output;
    if (FAILED(c.adapter->EnumOutputs(0, &output))) return false; // no display on this GPU
    DXGI_OUTPUT_DESC od = {};
    if (FAILED(output->GetDesc(&od)) || !od.AttachedToDesktop) return false;
    desktopRect = od.DesktopCoordinates;
    return true;
}

void Device::InitAdapter(int adapterOverride, bool debugLayer, const DeviceCallbacks& callbacks)
{
    const auto& upgrade = callbacks.upgradeInterface;
    UINT factoryFlags = 0;
    if (debugLayer)
    {
        ComPtr<ID3D12Debug> debug;
        if (SUCCEEDED(D3D12GetDebugInterface(IID_PPV_ARGS(&debug))))
        {
            debug->EnableDebugLayer();
            factoryFlags |= DXGI_CREATE_FACTORY_DEBUG;
            ComPtr<ID3D12Debug1> debug1;
            if (gpuBasedValidation && SUCCEEDED(debug.As(&debug1))) debug1->SetEnableGPUBasedValidation(TRUE);
            LogInfo("D3D12 debug layer enabled%s", gpuBasedValidation ? " with GPU-based validation" : "");
        }
        else
        {
            LogWarn("D3D12 debug layer requested but not available (install Graphics Tools)");
        }
    }

    CHECK_HR(CreateDXGIFactory2(factoryFlags, IID_PPV_ARGS(&factory_)));

    {
        ComPtr<IDXGIFactory5> f5;
        BOOL allow = FALSE;
        if (SUCCEEDED(factory_.As(&f5)) &&
            SUCCEEDED(f5->CheckFeatureSupport(DXGI_FEATURE_PRESENT_ALLOW_TEARING, &allow, sizeof(allow))))
        {
            tearingSupported_ = allow == TRUE;
        }
    }

    // Prefer NVIDIA so DLSS is available (see PickAdapter).
    const auto candidates = EnumerateAdapters(factory_.Get(), true);
    if (candidates.empty()) throw std::runtime_error("No D3D12 hardware adapter found");
    const size_t pick = PickAdapter(candidates, adapterOverride);
    dxgiAdapter_ = candidates[pick].adapter;
    adapter_ = candidates[pick].info;
    LogInfo("Using adapter %zu: %s", pick, WideToUtf8(adapter_.name).c_str());

    CHECK_HR(D3D12CreateDevice(dxgiAdapter_.Get(), D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device_)));
    if (debugLayer && SUCCEEDED(device_.As(&infoQueue_)))
    {
        infoQueue_->SetMuteDebugOutput(FALSE);
        infoQueue_->SetMessageCountLimit(4096);
    }
    if (callbacks.onDeviceCreated) callbacks.onDeviceCreated(device_.Get(), adapter_);

    // DXR 1.1 (inline ray queries) for the ray-traced effects.
    D3D12_FEATURE_DATA_D3D12_OPTIONS5 o5 = {};
    const bool dxr = !callbacks.forceRaster && SUCCEEDED(device_.As(&device5_)) &&
                     SUCCEEDED(device_->CheckFeatureSupport(D3D12_FEATURE_D3D12_OPTIONS5, &o5, sizeof(o5))) &&
                     o5.RaytracingTier >= D3D12_RAYTRACING_TIER_1_1;
    // A shared-memory GPU can advertise DXR while spending hundreds of milliseconds on a frame.
    D3D12_FEATURE_DATA_ARCHITECTURE arch = {};
    sharedMemory_ = SUCCEEDED(device_->CheckFeatureSupport(D3D12_FEATURE_ARCHITECTURE, &arch, sizeof(arch))) && arch.UMA;
    lighting_ = RenderFallback::ChooseLighting(callbacks.forceRaster, dxr, sharedMemory_, callbacks.allowUmaDxr);
    if (!SupportsInlineRaytracing()) device5_.Reset();
    LogInfo("DXR inline ray tracing (tier 1.1): %s",
            callbacks.forceRaster ? "disabled by --force-raster" :
            lighting_ == RenderFallback::Lighting::SharedMemory ? "off on shared memory GPU (use --allow-uma-dxr to enable)" :
            dxr ? "supported" : "not supported");

    // Streamline manual hooking: queue creation, swap chain creation and the swap chain
    // methods must go through proxies; all other calls use the native interfaces.
    if (upgrade)
    {
        ID3D12Device* d = device_.Get();
        d->AddRef(); // reference handed over to the proxy
        if (upgrade(reinterpret_cast<void**>(&d)))
        {
            deviceProxy_.Attach(d);
        }
        else
        {
            d->Release();
        }

        IDXGIFactory6* f = factory_.Detach();
        if (!upgrade(reinterpret_cast<void**>(&f)))
            LogWarn("Could not upgrade the DXGI factory; Streamline will not observe Present");
        factory_.Attach(f);
    }

    D3D12_COMMAND_QUEUE_DESC qd = {};
    qd.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    ID3D12Device* queueCreator = deviceProxy_ ? deviceProxy_.Get() : device_.Get();
    CHECK_HR(queueCreator->CreateCommandQueue(&qd, IID_PPV_ARGS(&queue_)));
}

void Device::InitDisplay(HWND hwnd, bool waitableSwapChain)
{
    RECT rc;
    GetClientRect(hwnd, &rc);
    width_ = std::max<UINT>(1, static_cast<UINT>(rc.right - rc.left));
    height_ = std::max<UINT>(1, static_cast<UINT>(rc.bottom - rc.top));

    DXGI_SWAP_CHAIN_DESC1 sd = {};
    sd.Width = width_;
    sd.Height = height_;
    sd.Format = kBackBufferFormat;
    sd.SampleDesc.Count = 1;
    sd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    sd.BufferCount = kBackBufferCount;
    sd.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    // Waitable swap chain: each frame starts when this swap chain can take a new image,
    // so pacing follows the presentation queue rather than CPU/GPU fences alone.
    swapFlags_ = (waitableSwapChain ? DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT : 0u) |
                 (tearingSupported_ ? DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING : 0u);
    sd.Flags = swapFlags_;
    ComPtr<IDXGISwapChain1> sc1;
    CHECK_HR(factory_->CreateSwapChainForHwnd(queue_.Get(), hwnd, &sd, nullptr, nullptr, &sc1));
    CHECK_HR(sc1.As(&swapChain_));
    factory_->MakeWindowAssociation(hwnd, DXGI_MWA_NO_ALT_ENTER);
    if (waitableSwapChain)
    {
        CHECK_HR(swapChain_->SetMaximumFrameLatency(1));
        latencyWaitable_ = swapChain_->GetFrameLatencyWaitableObject();
    }

    D3D12_DESCRIPTOR_HEAP_DESC hd = {};
    hd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_RTV;
    hd.NumDescriptors = kBackBufferCount;
    CHECK_HR(device_->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&rtvHeap_)));
    rtvStride_ = device_->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_RTV);
    CreateBackBufferViews();

    for (UINT i = 0; i < kFramesInFlight; ++i)
        CHECK_HR(device_->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocators_[i])));
    CHECK_HR(device_->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocators_[0].Get(), nullptr,
                                        IID_PPV_ARGS(&cmd_)));
    CHECK_HR(cmd_->Close());

    CHECK_HR(device_->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence_)));
    fenceEvent_ = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!fenceEvent_) throw std::runtime_error("CreateEvent failed");

    LogInfo("Swap chain %ux%u, tearing %s", width_, height_, tearingSupported_ ? "supported" : "not supported");
}

void Device::Shutdown()
{
    if (queue_ && fence_) SignalAndWait();
    for (auto& b : backBuffers_) b.Reset();
    cmd_.Reset();
    for (auto& a : allocators_) a.Reset();
    fence_.Reset();
    if (fenceEvent_)
    {
        CloseHandle(fenceEvent_);
        fenceEvent_ = nullptr;
    }
    rtvHeap_.Reset();
    if (latencyWaitable_)
    {
        CloseHandle(latencyWaitable_);
        latencyWaitable_ = nullptr;
    }
    swapChain_.Reset();
    queue_.Reset();
    deviceProxy_.Reset();
    if (infoQueue_)
    {
        DrainDebugMessages();
        LogInfo("D3D12 debug layer: %zu warnings / errors in total", debugMessages_);
    }
    infoQueue_.Reset();
    device5_.Reset();
    device_.Reset();
    dxgiAdapter_.Reset();
    factory_.Reset();
}

void Device::CreateBackBufferViews()
{
    D3D12_CPU_DESCRIPTOR_HANDLE h = rtvHeap_->GetCPUDescriptorHandleForHeapStart();
    for (UINT i = 0; i < kBackBufferCount; ++i)
    {
        CHECK_HR(swapChain_->GetBuffer(i, IID_PPV_ARGS(&backBuffers_[i])));
        device_->CreateRenderTargetView(backBuffers_[i].Get(), nullptr, h);
        h.ptr += rtvStride_;
    }
}

D3D12_CPU_DESCRIPTOR_HANDLE Device::BackBufferRtv() const
{
    D3D12_CPU_DESCRIPTOR_HANDLE h = rtvHeap_->GetCPUDescriptorHandleForHeapStart();
    h.ptr += static_cast<SIZE_T>(backBufferIndex_) * rtvStride_;
    return h;
}

bool Device::Resize(UINT width, UINT height)
{
    if (width == 0 || height == 0) return false;
    if (width == width_ && height == height_) return false;
    WaitIdle();
    for (auto& b : backBuffers_) b.Reset();
    CHECK_HR(swapChain_->ResizeBuffers(kBackBufferCount, width, height, kBackBufferFormat, swapFlags_));
    width_ = width;
    height_ = height;
    CreateBackBufferViews();
    LogInfo("Swap chain resized to %ux%u", width_, height_);
    return true;
}

bool Device::HasLocalBudget(UINT64 bytes) const
{
    ComPtr<IDXGIAdapter3> adapter;
    DXGI_QUERY_VIDEO_MEMORY_INFO info{};
    if (FAILED(dxgiAdapter_.As(&adapter)) ||
        FAILED(adapter->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &info))) return false;
    // Leave room for dynamic resources and the upscaler. A cache that evicts textures hurts pacing.
    return info.CurrentUsage < info.Budget && bytes <= (info.Budget - info.CurrentUsage) / 2;
}

void Device::AcquireBackBuffer()
{
    if (latencyWaitable_) WaitForSingleObjectEx(latencyWaitable_, 1000, TRUE);
    backBufferIndex_ = swapChain_->GetCurrentBackBufferIndex();
}

void Device::BeginFrame(FrameStalls* timings)
{
    AcquireBackBuffer();
    if (timings) timings->Mark(FrameStalls::Acquire);
    const UINT slot = FrameSlot();
    const uint64_t completed = fence_->GetCompletedValue();
    const uint64_t target = slotFenceValues_[slot];
    if (completed < target)
    {
        CHECK_HR(fence_->SetEventOnCompletion(target, fenceEvent_));
        WaitForSingleObject(fenceEvent_, INFINITE);
    }
    if (timings)
    {
        timings->Mark(FrameStalls::Fence);
        if (timings->captureFence)
        {
            timings->deviceFrame = frameNumber_;
            timings->slot = slot;
            timings->target = target;
            timings->completed = completed;
        }
    }
    CHECK_HR(allocators_[slot]->Reset());
    CHECK_HR(cmd_->Reset(allocators_[slot].Get(), nullptr));
}

void Device::EndFrame(bool vsync, FrameStalls* timings)
{
    if (timings) timings->Mark(FrameStalls::Record);
    CHECK_HR(cmd_->Close());
    ID3D12CommandList* lists[] = {cmd_.Get()};
    queue_->ExecuteCommandLists(1, lists);

    if (timings) timings->Mark(FrameStalls::Submit);
    Present(vsync);
    if (timings) timings->Mark(FrameStalls::Present);

    ++fenceCounter_;
    CHECK_HR(queue_->Signal(fence_.Get(), fenceCounter_));
    slotFenceValues_[FrameSlot()] = fenceCounter_;
    ++frameNumber_;
    if (infoQueue_) DrainDebugMessages();
}

void Device::Present(bool vsync)
{
    const UINT flags = (!vsync && tearingSupported_) ? DXGI_PRESENT_ALLOW_TEARING : 0;
    HRESULT hr = swapChain_->Present(vsync ? 1 : 0, flags);
    if (hr == DXGI_ERROR_DEVICE_REMOVED || hr == DXGI_ERROR_DEVICE_RESET)
    {
        HRESULT reason = device_->GetDeviceRemovedReason();
        LogError("Device removed, reason 0x%08X", static_cast<unsigned>(reason));
        ThrowHr(reason, "Present (device removed)", __FILE__, __LINE__);
    }
    CHECK_HR(hr);
}

size_t Device::DrainDebugMessages()
{
    if (!infoQueue_) return 0;
    const UINT64 n = infoQueue_->GetNumStoredMessages();
    size_t counted = 0;
    for (UINT64 i = 0; i < n; ++i)
    {
        SIZE_T len = 0;
        if (FAILED(infoQueue_->GetMessage(i, nullptr, &len)) || len == 0) continue;
        std::vector<uint8_t> buf(len);
        auto* m = reinterpret_cast<D3D12_MESSAGE*>(buf.data());
        if (FAILED(infoQueue_->GetMessage(i, m, &len))) continue;
        if (m->Severity > D3D12_MESSAGE_SEVERITY_WARNING) continue; // info / message
        ++counted;
        int* times = nullptr;
        for (auto& e : debugSeen_)
            if (e.first == static_cast<int>(m->ID)) times = &e.second;
        if (!times)
        {
            debugSeen_.push_back({static_cast<int>(m->ID), 0});
            times = &debugSeen_.back().second;
        }
        if ((*times)++ < 3)
        {
            const char* sev = m->Severity == D3D12_MESSAGE_SEVERITY_CORRUPTION ? "CORRUPTION"
                              : m->Severity == D3D12_MESSAGE_SEVERITY_ERROR    ? "ERROR"
                                                                                : "WARNING";
            if (m->Severity == D3D12_MESSAGE_SEVERITY_WARNING)
                LogWarn("D3D12 %s #%d (frame %llu): %s", sev, static_cast<int>(m->ID),
                        static_cast<unsigned long long>(frameNumber_), m->pDescription);
            else
                LogError("D3D12 %s #%d (frame %llu): %s", sev, static_cast<int>(m->ID),
                         static_cast<unsigned long long>(frameNumber_), m->pDescription);
        }
    }
    infoQueue_->ClearStoredMessages();
    debugMessages_ += counted;
    return counted;
}

void Device::SignalAndWait()
{
    ++fenceCounter_;
    if (FAILED(queue_->Signal(fence_.Get(), fenceCounter_))) return;
    if (fence_->GetCompletedValue() < fenceCounter_)
    {
        fence_->SetEventOnCompletion(fenceCounter_, fenceEvent_);
        WaitForSingleObject(fenceEvent_, INFINITE);
    }
}

void Device::WaitIdle()
{
    SignalAndWait();
    if (infoQueue_) DrainDebugMessages();
}
