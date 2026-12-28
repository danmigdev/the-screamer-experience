#pragma once

#include "Common.h"
#include "RenderFallback.h"

#include <functional>

struct FrameStalls;

struct GpuAdapterInfo
{
    std::wstring name;
    LUID luid = {};
    UINT vendorId = 0;
    size_t dedicatedVideoMemory = 0;
    bool IsNvidia() const { return vendorId == 0x10DE; }
};

// Optional integration points used by Streamline's manual-hooking mode.
struct DeviceCallbacks
{
    // Called right after the native device is created, before any hooked API is used.
    std::function<void(ID3D12Device*, const GpuAdapterInfo&)> onDeviceCreated;
    // Replaces a native DXGI/D3D12 interface pointer with a proxy. The proxy takes ownership
    // of the reference passed in. Returns false to keep the native interface.
    std::function<bool(void** iface)> upgradeInterface;
    // Test the same pipelines and allocations as an adapter without inline ray tracing.
    bool forceRaster = false;
    bool allowUmaDxr = false;
};

// Owns the D3D12 device, direct queue, swap chain and per-frame command recording.
class Device
{
public:
    static constexpr UINT kFramesInFlight = 2;
    static constexpr UINT kBackBufferCount = 3;
    static constexpr DXGI_FORMAT kBackBufferFormat = DXGI_FORMAT_R8G8B8A8_UNORM;

    // adapterOverride: index in high-performance order, or -1 for automatic (prefers NVIDIA).
    // Queue creation, swap chain creation and Present go through the proxies returned by
    // callbacks.upgradeInterface when provided (Streamline manual hooking).
    void InitAdapter(int adapterOverride, bool debugLayer, const DeviceCallbacks& callbacks);
    // Must run on the window thread once the adapter and command queue are ready.
    void InitDisplay(HWND hwnd, bool waitableSwapChain);
    void Shutdown();

    // Desktop rectangle of the first monitor driven by the adapter Init would pick. Returns
    // false when that GPU drives no display (frames then reach the screen through another GPU,
    // a cross-adapter copy that can drop frames periodically).
    // The adapter is identified even if its output is on a different GPU.
    static bool FindRenderOutput(int adapterOverride, RECT& desktopRect, GpuAdapterInfo& adapter);

    // Returns true when the swap chain was actually resized.
    bool Resize(UINT width, UINT height);

    // Also used by the loading screen, which records on its own list
    // and leaves the simulation frame counter and slots alone.
    void AcquireBackBuffer();
    void Present(bool vsync);
    void BeginFrame(FrameStalls* timings = nullptr);
    void EndFrame(bool vsync, FrameStalls* timings = nullptr);
    void WaitIdle();
    // Debug layer: prints the queued warnings / errors (the first 3 of each id) and returns how
    // many there were since the last call. Called by EndFrame and WaitIdle.
    size_t DrainDebugMessages();
    size_t DebugMessageCount() const { return debugMessages_; }

    bool gpuBasedValidation = false; // with the debug layer: GPU-based validation (set before Init)

    ID3D12Device* Get() const { return device_.Get(); }
    ID3D12Device5* Get5() const { return device5_.Get(); }
    RenderFallback::Lighting LightingPath() const { return lighting_; }
    bool SharedMemory() const { return sharedMemory_; }
    bool SupportsInlineRaytracing() const { return lighting_ == RenderFallback::Lighting::RayTracing; }
    ID3D12CommandQueue* Queue() const { return queue_.Get(); }
    ID3D12GraphicsCommandList* Cmd() const { return cmd_.Get(); }
    ID3D12Resource* BackBuffer() const { return backBuffers_[backBufferIndex_].Get(); }
    D3D12_CPU_DESCRIPTOR_HANDLE BackBufferRtv() const;

    UINT Width() const { return width_; }
    UINT Height() const { return height_; }
    UINT FrameSlot() const { return static_cast<UINT>(frameNumber_ % kFramesInFlight); }
    uint64_t FrameNumber() const { return frameNumber_; }
    uint64_t SlotFence(UINT slot) const { return slotFenceValues_[slot]; }
    const GpuAdapterInfo& Adapter() const { return adapter_; }
    bool HasLocalBudget(UINT64 bytes) const;
    bool TearingSupported() const { return tearingSupported_; }

private:
    void CreateBackBufferViews();
    void SignalAndWait();

    ComPtr<IDXGIFactory6> factory_;
    ComPtr<IDXGIAdapter1> dxgiAdapter_;
    ComPtr<ID3D12Device> device_;      // native device, used for everything not hooked
    ComPtr<ID3D12Device5> device5_;    // same device, DXR interface
    RenderFallback::Lighting lighting_ = RenderFallback::Lighting::Unavailable;
    ComPtr<ID3D12Device> deviceProxy_; // Streamline proxy (only for CreateCommandQueue)
    ComPtr<ID3D12CommandQueue> queue_;
    ComPtr<IDXGISwapChain3> swapChain_;
    ComPtr<ID3D12DescriptorHeap> rtvHeap_;
    UINT rtvStride_ = 0;
    ComPtr<ID3D12Resource> backBuffers_[kBackBufferCount];
    ComPtr<ID3D12CommandAllocator> allocators_[kFramesInFlight];
    ComPtr<ID3D12GraphicsCommandList> cmd_;
    ComPtr<ID3D12Fence> fence_;
    HANDLE fenceEvent_ = nullptr;
    uint64_t fenceCounter_ = 0;
    uint64_t slotFenceValues_[kFramesInFlight] = {};

    GpuAdapterInfo adapter_;
    UINT width_ = 0;
    UINT height_ = 0;
    UINT backBufferIndex_ = 0;
    uint64_t frameNumber_ = 0;
    bool sharedMemory_ = false;
    bool tearingSupported_ = false;
    UINT swapFlags_ = 0;
    HANDLE latencyWaitable_ = nullptr;
    ComPtr<ID3D12InfoQueue> infoQueue_;           // debug layer messages
    std::vector<std::pair<int, int>> debugSeen_; // message id -> times printed
    size_t debugMessages_ = 0;
};
