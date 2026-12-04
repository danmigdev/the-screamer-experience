#pragma once

#include "Common.h"
#include "Device.h"
#include "Effects.h"

// What the renderer hands to the effects passes each frame.
struct EffectsDrawContext
{
    ID3D12GraphicsCommandList* cmd = nullptr;
    UINT slot = 0;                   // frame-in-flight slot
    DirectX::XMFLOAT4X4 viewProj = {}; // current frame, no jitter
    DirectX::XMFLOAT3 eye = {}, target = {};
    float fovY = 1.0f;
    DirectX::XMFLOAT2 jitterClip = {}; // scene pass sub-pixel jitter (clip units)
    DirectX::XMFLOAT3 sunDir = {0, 1, 0}; // towards the sun
    DirectX::XMFLOAT3 fogColor = {}, skyTop = {};
    float fogDensity = 0.0f;
    // feat/lighting-weather: weight of the lit model (0 = the original day light, used as it
    // was) and its key light (sun or moon) and sky light.
    float lightBlend = 0.0f;
    DirectX::XMFLOAT3 envSunColor = {}, envAmbient = {};
    float nearZ = 0.1f, farZ = 1000.0f;
    UINT renderW = 0, renderH = 0, displayW = 0, displayH = 0;
    ID3D12Resource* depth = nullptr;       // render-resolution reversed-Z depth, pixel-shader readable
    DXGI_FORMAT depthSrvFormat = DXGI_FORMAT_R32_FLOAT;
    ID3D12Resource* color = nullptr;       // overlay: the colour the back buffer shows (heat haze), or null
    DXGI_FORMAT colorSrvFormat = DXGI_FORMAT_R16G16B16A16_FLOAT;
    ID3D12DescriptorHeap* rendererHeap = nullptr; // bound again after the overlay draws
    // The scene's LightCB (b2): fog banks, so marks, smoke, spray and sparks fog like the scene.
    D3D12_GPU_VIRTUAL_ADDRESS lightCb = 0;
};

// GPU side of the effects: skid marks and tyre tracks in the water film in the scene pass
// (before DLSS: depth tested, the road's motion vectors), tyre smoke and water spray, droplets,
// sparks and jet flames (with heat haze and their light on the surroundings) after upscaling at
// display resolution (soft against the scene depth). Own root signature, pipelines, descriptor
// heap and upload buffers.
class EffectsRenderer
{
public:
    // Formats of the scene pass targets; the overlay draws into the back buffer.
    void Init(Device& device, DXGI_FORMAT sceneColor, DXGI_FORMAT motion, DXGI_FORMAT depth);
    void Shutdown();
    void SetSource(const Effects* fx) { fx_ = fx; }

    void RecordScene(const EffectsDrawContext& ctx);   // scene targets bound
    void RecordOverlay(const EffectsDrawContext& ctx); // back buffer bound

    EffectsQuality flipbookQuality = EffectsQuality::High; // sprite resolution (set before Init)
    std::wstring dumpDir; // non-empty: write flipbook previews there at Init

private:
    struct UploadRing
    {
        ComPtr<ID3D12Resource> buf;
        uint8_t* mapped = nullptr;
        size_t size = 0;
    };
    void Ensure(UploadRing& r, size_t bytes);
    // index: constant slot of this frame (0 skid pass, 1 overlay, 2 tyre tracks in the water).
    D3D12_GPU_VIRTUAL_ADDRESS WriteConstants(const EffectsDrawContext& ctx, UINT index);
    ComPtr<ID3D12Resource> UploadMips(const std::vector<std::vector<uint8_t>>& mips, UINT w, UINT h,
                                      const wchar_t* name);

    Device* dev_ = nullptr;
    const Effects* fx_ = nullptr;
    ComPtr<ID3D12RootSignature> rootSig_;
    ComPtr<ID3D12PipelineState> skidPso_, smokePso_, sparkPso_, flamePso_, hazePso_, flameLightPso_;
    ComPtr<ID3D12PipelineState> wetTrackPso_, waterPso_, dropPso_;
    ComPtr<ID3D12DescriptorHeap> heap_; // per slot: smoke A, smoke B, depth, colour
    UINT srvStride_ = 0;
    ComPtr<ID3D12Resource> smokeA_, smokeB_;
    UINT flipTilesX_ = 8, flipTilesY_ = 16, flipFrames_ = 16, flipVariants_ = 8, flipMips_ = 1;
    UploadRing constants_[Device::kFramesInFlight];
    UploadRing skids_[Device::kFramesInFlight];
    UploadRing smoke_[Device::kFramesInFlight];
    UploadRing sparks_[Device::kFramesInFlight];
    UploadRing flames_[Device::kFramesInFlight];
    UploadRing wetTracks_[Device::kFramesInFlight];
    UploadRing drops_[Device::kFramesInFlight];
};
