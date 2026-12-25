#pragma once

#include "Common.h"

enum class UpscaleMode
{
    Off,              // native resolution, no temporal AA
    DLAA,             // DLSS at native resolution (anti-aliasing only)
    Quality,
    Balanced,
    Performance,
    UltraPerformance,
    Count
};

const char* UpscaleModeName(UpscaleMode m);
bool ParseUpscaleMode(const std::string& s, UpscaleMode& out);

struct DlssFrameInputs
{
    ID3D12GraphicsCommandList* cmd = nullptr;

    // Resources and the state each one is in when Evaluate() records the DLSS dispatch.
    ID3D12Resource* color = nullptr;
    D3D12_RESOURCE_STATES colorState = D3D12_RESOURCE_STATE_COMMON;
    ID3D12Resource* depth = nullptr;
    D3D12_RESOURCE_STATES depthState = D3D12_RESOURCE_STATE_COMMON;
    ID3D12Resource* motion = nullptr;
    D3D12_RESOURCE_STATES motionState = D3D12_RESOURCE_STATE_COMMON;
    ID3D12Resource* output = nullptr;
    D3D12_RESOURCE_STATES outputState = D3D12_RESOURCE_STATE_COMMON;

    UINT renderWidth = 0, renderHeight = 0;
    UINT outputWidth = 0, outputHeight = 0;

    // Camera data. Row-major, row-vector matrices (DirectXMath convention), no jitter.
    DirectX::XMFLOAT4X4 viewToClip;
    DirectX::XMFLOAT4X4 clipToView;
    DirectX::XMFLOAT4X4 clipToPrevClip;
    DirectX::XMFLOAT4X4 prevClipToClip;
    DirectX::XMFLOAT3 cameraPos, cameraUp, cameraRight, cameraFwd;
    float nearZ = 0.1f, farZ = 1000.0f, fovY = 1.0f, aspect = 1.0f;

    float jitterX = 0.0f, jitterY = 0.0f; // pixels
    bool reset = false;
};

// DLSS Super Resolution / DLAA through NVIDIA Streamline (manual hooking mode).
// sl.interposer.dll is loaded at runtime, so the app still runs where it is missing.
class StreamlineDlss
{
public:
    // Call before creating the D3D12 device.
    bool Initialize(const std::wstring& pluginDir, bool verboseLog);
    // Wraps slUpgradeInterface: swaps a native DXGI/D3D12 interface for a Streamline proxy.
    bool UpgradeInterface(void** iface);
    bool Initialized() const { return initialized_; }
    // Call once the device exists; checks DLSS support for that adapter.
    bool AttachDevice(ID3D12Device* device, const LUID& adapterLuid);

    bool Available() const { return available_; }
    const std::string& Status() const { return status_; }

    bool GetRenderSize(UpscaleMode mode, UINT outW, UINT outH, UINT& renderW, UINT& renderH);
    bool SetOptions(UpscaleMode mode, UINT outW, UINT outH);
    // Allocation needs a tagged view and constants, but must not evaluate temporal history.
    bool Evaluate(const DlssFrameInputs& in, bool allocateOnly);

    // GPU must be idle (no pending Evaluate) when calling these.
    void FreeResources();
    // slShutdown: call before the D3D12 device and DXGI objects are destroyed.
    void Shutdown();
    // Unloads sl.interposer.dll: call last, after every proxy interface has been released.
    void Unload();

private:
    void* Proc(const char* name);

    uint32_t nextToken_ = 0;
    HMODULE module_ = nullptr;
    bool initialized_ = false;
    bool deviceAttached_ = false;
    bool available_ = false;
    std::string status_ = "not initialized";

    // Core API (from sl.interposer.dll)
    void* slInit_ = nullptr;
    void* slShutdown_ = nullptr;
    void* slIsFeatureSupported_ = nullptr;
    void* slSetD3DDevice_ = nullptr;
    void* slGetFeatureFunction_ = nullptr;
    void* slGetFeatureVersion_ = nullptr;
    void* slGetNewFrameToken_ = nullptr;
    void* slSetConstants_ = nullptr;
    void* slSetTagForFrame_ = nullptr;
    void* slEvaluateFeature_ = nullptr;
    void* slFreeResources_ = nullptr;
    void* slUpgradeInterface_ = nullptr;

    // DLSS feature API (from sl.dlss.dll via slGetFeatureFunction)
    void* slDLSSGetOptimalSettings_ = nullptr;
    void* slDLSSSetOptions_ = nullptr;
};
