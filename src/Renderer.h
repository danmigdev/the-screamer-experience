#pragma once

#include "Common.h"
#include "Device.h"
#include "Environment.h"
#include "PostFx.h"
#include "RendererBeam.h"
#include "Scene.h"
#include "CockpitAdjustment.h"
#include "StageGpu.h"
#include "StreamlineDlss.h"
#include "Vegetation.h"
#include "Waterfalls.h"

#include <memory>

struct OverlayFrame;
struct MirrorInset;
struct FontAtlas;
class EffectsRenderer;
namespace wheelArch { struct Table; }

enum class DebugView : uint32_t
{
    Color = 0,
    MotionVectors = 1,
    Depth = 2,
    Coverage = 3,
    Count
};

const char* DebugViewName(DebugView v);

class Renderer
{
public:
    // Optional before Init. The effects own their pipelines and upload buffers.
    void InitEffects(Device& device, EffectsRenderer& effects);
    void Init(Device& device, StreamlineDlss& dlss, const IScene& scene,
              const VegetationData* vegetation, bool grass);
    // Prepare the race after loading the scene and choosing the output mode.
    void PrepareRace(const IScene& scene, const EnvironmentParams& light, float time);
    // Overlay drawn after upscaling at display resolution (smoke, HUD).
    void InitOverlay(const FontAtlas& font);
    void SetOverlay(const OverlayFrame* frame) { overlay_ = frame; }
    // Display-space fade of the whole final image, overlay included (the original S1's palette fades):
    // every pixel times level (1 untouched, 0 black), drawn after everything else. Needs InitOverlay.
    void SetDisplayFade(float level) { displayFade_ = level < 0.0f ? 0.0f : (level > 1.0f ? 1.0f : level); }
    // How far the scene is drawn (m along the view axis; 0 = everything, the default): nothing beyond it is drawn (track,
    // props, cars, trees, grass), the sky shows there. Screamer 1's DETAIL LOW / MID (S1-072 increment 3b, --view-distance).
    void SetViewDistance(float metres) { viewDistance_ = metres > 0.0f ? metres : 0.0f; }
    float ViewDistance() const { return viewDistance_; }
    float DisplayFade() const { return displayFade_; }
    void Shutdown();
    // Time of day / weather and the local lights (car lamps) of the next frame. Without it the
    // renderer draws the original day look with the scene's fog.
    void SetEnvironment(const EnvironmentParams& env, const LocalLightConstants& lights)
    {
        env_ = env;
        lights_ = lights;
        hasEnv_ = true;
    }
    // Back to the scene's own sky, fog and sun, no lamps (feat/glitch-fixes' --hole-check: the
    // wrapper's magenta background must reach the sky pass).
    void ClearEnvironment() { hasEnv_ = false; }

    // Applies an upscaling mode. Falls back to Off when DLSS is unavailable or fails.
    UpscaleMode SetMode(UpscaleMode mode);
    // Recreates resolution-dependent resources after the swap chain was resized.
    void OnDisplayResized();

    // Records the whole frame into the device command list (between BeginFrame/EndFrame).
    void Render(const IScene& scene, float time, const MirrorInset* inset = nullptr);

    // Captures the back buffer of the next rendered frame; read it after the GPU is idle.
    void RequestScreenshot() { screenshotRequested_ = true; }
    // Copies the captured frame as tightly packed RGBA8. Returns false if nothing was captured.
    bool ReadCapture(std::vector<uint8_t>& rgba, UINT& width, UINT& height);
    static bool WritePng(const std::wstring& path, const std::vector<uint8_t>& rgba, UINT width, UINT height);
    bool SaveScreenshot(const std::wstring& path);

    void ResetHistory() { resetHistory_ = true; }
    // The scene's screen backdrop (IScene::Backdrop) is another picture now (the original S1 menu's screens): uploads
    // it again. Waits for the GPU first; call it between frames (it happens at a screen change, under a fade).
    void RefreshBackdrop(const IScene& scene);
    // The scene's geometry, atlas and HD textures changed (the original S1 menu scene took the race cars of a track,
    // S1-072 increment 4b): uploads them again and drops the ray-tracing structures built from the old buffers (the
    // draws' BLAS are built again as they are first traced). Waits for the GPU first; call it between frames, with
    // the same number of draws as at Init (the TLAS is sized for them). Not for streamed content.
    void ReloadScene(const IScene& scene);

    UpscaleMode Mode() const { return mode_; }
    UINT RenderWidth() const { return renderW_; }
    UINT RenderHeight() const { return renderH_; }

    // True once after a DLSS evaluation failed; the caller should switch to Off between frames.
    bool ConsumeFallbackRequest()
    {
        bool r = fallbackRequested_;
        fallbackRequested_ = false;
        return r;
    }

    DebugView debugView = DebugView::Color;
    bool textureFilter = true; // bilinear inside each atlas material (false: original nearest texels)
    bool rtShadows = true;     // ray-traced sun shadows (when supported and the scene allows)
    bool rtReflections = true; // ray-traced reflections: car paint, glass, reflective HD texels (F9)
    float wetness = 0.0f;      // 0..1 rain: reflective water film on the road (set by the weather; 0 = dry)
    bool glass = true;         // glass look: car windows and building panes as tinted glass (G)
    bool RaytracingAvailable() const { return rtSupported_; }
    float jitterSignDlss = 1.0f; // debug: flips the jitter sign passed to DLSS only
    bool jitterEnabled = true;
    bool hideCameraCar = false; // first-person glide and bumper. The car still casts shadows and reflects.
    bool hdTextures = true; // HD texture pack when the scene has one (F8)
    bool crowdAnimation = true; // spectators (pattern 9) posed in the vertex shader; false = rest pose
    WaterfallSettings waterfalls; // falling water and pools (patterns 10, 11; shaders/Water.hlsli)
    bool animateTextures = true;  // the original's animated textures run their frames (tools/flipbook.py)
    bool interpolateTextures = false; // S1 renders intermediate frames at the display rate
    double sceneryTime = -1.0;   // includes the starting grid, or negative to follow scene time
    CockpitAdjustment cockpitView; // camera car only, zero away from the driver's eye
    bool HdAvailable() const { return hdAvailable_; }

    // Realistic vegetation (src/RendererVegetation.cpp): instanced procedural trees and GPU grass
    // from the scene's VEG1 data (tools/veg_export.py). The data must outlive
    // the renderer. wind is driven by the weather (feat/lighting-weather) or the V key.
    bool VegetationAvailable() const { return veg_ != nullptr; }
    WindParams wind;
    bool vegetationEnabled = true; // realistic trees (when InitVegetation ran)
    bool grassEnabled = true;      // grass blades (B)
    bool verboseVegetation = false;
    // feat/grass-far (with grassEnabled): grass cards in the far band, the grass-ground shading;
    // tree impostors beyond VegetationImpostorDistance; time-based dithered fades with a
    // per-frame threshold (false: feat/vegetation's LOD switch, a 12 m band with a fixed dither,
    // no impostors, no far fade: the popping A/B).
    bool grassFar = true;
    bool grassGround = true;
    bool vegImpostors = true;
    bool vegFades = true;

    // Post-processing after DLSS (src/PostFx.*): motion blur, bloom, vignette, chromatic
    // aberration, grain; settings from the command line and keys (K, J, U). Colour view only.
    PostFx postFx;

private:
    void RecordFrame(const IScene& scene, float time, const MirrorInset* inset, UINT slot, bool preparing);
    void CreatePipelines();
    void CreateGeometry(const IScene& scene);
    void CreateAtlas(const IScene& scene);
    void CreateHdTextures(const IScene& scene);
    void CreatePackTextures(const IScene& scene); // src/PackTextures.cpp
    ComPtr<ID3D12Resource> UploadTexture(const uint8_t* rgba, UINT w, UINT h, UINT srvSlot, const wchar_t* name);
    void CreateRaytracing(const IScene& scene);
    void BuildTlas(const IScene& scene, UINT slot, wheelArch::Table& arches);
    size_t PrepareCasters(const IScene& scene);
    void DrawBeamShadows(const IScene& scene, size_t track);
    void CreateTargets(UINT renderW, UINT renderH, bool withUpscaleOutput);
    void ReleaseTargets();
    void ClearSceneTargets(ID3D12GraphicsCommandList* cmd, D3D12_CPU_DESCRIPTOR_HANDLE (&rtvs)[2],
                           D3D12_CPU_DESCRIPTOR_HANDLE dsv);
    void FinishSceneTargets(ID3D12GraphicsCommandList* cmd);

    // Realistic vegetation (src/RendererVegetation.cpp).
    void InitVegetation(const VegetationData& veg, const IScene& scene, bool grass);
    void BindVegetationAtlas();
    void CreateVegetationRaytracing();
    struct VegetationGpu;
    std::shared_ptr<VegetationGpu> veg_;
    void ReleaseVegetation();
    void RenderVegetation(const IScene& scene, ID3D12GraphicsCommandList* cmd, UINT slot,
                          D3D12_GPU_VIRTUAL_ADDRESS frameCb, const DirectX::XMMATRIX& viewProj, bool rtActive, float time,
                          bool preparing);
    UINT AppendVegetationTlas(D3D12_RAYTRACING_INSTANCE_DESC* inst, UINT n); // TLAS: one instance per plant

    // Environment damage (src/RendererEnvDamage.cpp, feat/env-damage): the scene's edits of the
    // static buffers (wall patch pool, hidden originals) copied into them, the decal pass (marks,
    // mud tracks) in the scene pass, the trample map for the grass compute pass. The patches
    // themselves are deform instances (RendererDamage.cpp).
    struct EnvDamageGpu;
    std::shared_ptr<EnvDamageGpu> envDamage_;
    void InitEnvDamage(const IScene& scene);
    void ReleaseEnvDamage();
    void ApplyEnvEdits(const IScene& scene);
    void RecordEnvDecals(const IScene& scene, ID3D12GraphicsCommandList* cmd, UINT slot, const DirectX::XMMATRIX& viewProj,
                         const DirectX::XMFLOAT3& eye, const DirectX::XMFLOAT3& fogColor, float fogDensity,
                         const DirectX::XMFLOAT2& jitterClip, float time);
    void EnvTrampleTiles(const IScene& scene, std::vector<GrassTile>& tiles) const;
    // Far grass tiles (feat/grass-far): GrassTile::pad = the flattening of each quadrant (0 untouched).
    void EnvTrampleFarTiles(const IScene& scene, std::vector<GrassTile>& farTiles) const;
    D3D12_GPU_VIRTUAL_ADDRESS EnvTrampleBuffer(const IScene& scene, UINT slot);

    Device* dev_ = nullptr;
    StreamlineDlss* dlss_ = nullptr;

    ComPtr<ID3D12RootSignature> sceneRootSig_;
    ComPtr<ID3D12RootSignature> blitRootSig_;
    ComPtr<ID3D12PipelineState> scenePso_;     // no culling (procedural test scene)
    ComPtr<ID3D12PipelineState> interiorPso_, interiorPsoRT_; // reflected clip coordinates reverse the winding
    ComPtr<ID3D12PipelineState> scenePsoCull_; // back-face culling (original content)
    ComPtr<ID3D12PipelineState> scenePsoCullRT_; // same + ray-traced sun shadows (DXR 1.1)
    ComPtr<ID3D12PipelineState> glassPso_, glassPsoRT_; // car glass blended over the cockpits
    ComPtr<ID3D12PipelineState> beamPso_, beamOpaquePso_;
    ComPtr<ID3D12Resource> beamDepth_; // raster headlight shadows, 4 by 4 depth tiles
    std::vector<beamShadow::Caster> beamCasters_;
    beamShadow::Track beamTrack_;
    bool beamStatsLogged_ = false;

    // Ray tracing: one BLAS per mesh (keyed by its first index), a TLAS per frame slot.
    bool rtSupported_ = false;
    ComPtr<ID3D12GraphicsCommandList4> cmd4_;
    std::vector<ComPtr<ID3D12Resource>> blas_;
    std::vector<std::pair<uint32_t, D3D12_GPU_VIRTUAL_ADDRESS>> blasByMesh_;

    // Car damage (src/RendererDamage.cpp): the scene's per-instance vertex records (vertex
    // shader: t7, base / first vertex in b3), separate body and glass BLAS built from them, and BLAS
    // for meshes first drawn after init (debris), keyed by start and count.
    struct DeformSlot
    {
        ComPtr<ID3D12Resource> records; // upload heap, every instance's records
        uint8_t* mapped = nullptr;
        size_t capacity = 0;                        // records
        std::vector<uint64_t> uploaded;             // version copied per instance
        std::vector<uint64_t> built;                // version built per draw
        std::vector<ComPtr<ID3D12Resource>> blas, scratch; // per draw, opaque then glass
    };
    void CreateDeform(const IScene& scene);
    void ReleaseDeform();
    // Appends the two damage root parameters to the scene root signature (copied into storage).
    void AppendDeformParameters(D3D12_ROOT_SIGNATURE_DESC& rs, D3D12_ROOT_PARAMETER* storage, UINT capacity);
    UINT deformRootSrv_ = 0, deformRootConstants_ = 0; // their root parameter indices
    void BindDeform(const IScene& scene, UINT slot);     // copies changed records, binds t7
    D3D12_GPU_VIRTUAL_ADDRESS deformBound_ = 0;          // t7 as BindDeform last bound it
    void SetDeformConstants(const IScene& scene, const DrawItem& item); // b3 of one draw
    D3D12_GPU_VIRTUAL_ADDRESS BlasFor(const IScene& scene, const DrawItem& item, UINT slot); // TLAS: a draw's BLAS
    bool SyncDeformRecords(const DeformSet& set, UINT slot, uint32_t instance);
    bool DeformDrawValid(const IScene& scene, const DrawItem& item);
    DeformSlot deform_[Device::kFramesInFlight];
    std::vector<uint8_t> deformValid_;                         // per instance: records in range
    std::vector<ComPtr<ID3D12Resource>> deformIndexBuffers_;   // indices rebased to each instance's records
    std::vector<D3D12_GPU_VIRTUAL_ADDRESS> deformIndexAddress_; // per draw (0 = no BLAS of its own)
    std::vector<std::pair<uint64_t, bool>> deformDrawChecked_;  // (mesh, instance) -> indices within the records
    std::vector<std::pair<uint32_t, uint32_t>> initMeshCount_;  // BLAS of CreateRaytracing: start -> count
    std::vector<std::pair<uint64_t, ComPtr<ID3D12Resource>>> lateBlas_; // (start << 32 | count) -> BLAS
    std::vector<std::pair<uint64_t, ComPtr<ID3D12Resource>>> retiredScratch_; // (frame, buffer) freed later
    bool deformErrorLogged_ = false;
    ComPtr<ID3D12Resource> tlas_[Device::kFramesInFlight];
    ComPtr<ID3D12Resource> tlasScratch_[Device::kFramesInFlight];
    ComPtr<ID3D12Resource> instances_[Device::kFramesInFlight];
    D3D12_RAYTRACING_INSTANCE_DESC* instancesMapped_[Device::kFramesInFlight] = {};
    UINT maxInstances_ = 0;
    ComPtr<ID3D12PipelineState> skyPso_;
    ComPtr<ID3D12PipelineState> blitPso_;

    ComPtr<ID3D12Resource> vertexBuffer_;
    ComPtr<ID3D12Resource> indexBuffer_;
    ComPtr<ID3D12Resource> localVertices_, localIndices_;
    D3D12_VERTEX_BUFFER_VIEW vbView_ = {};
    D3D12_INDEX_BUFFER_VIEW ibView_ = {};

    ComPtr<ID3D12Resource> frameCb_;
    uint8_t* frameCbMapped_ = nullptr;
    static constexpr UINT kFrameCbStride = 4608; // FrameConstants, 256-byte aligned

    // Lighting / weather: environment of the frame, local lights (cbuffer LightCB, b2).
    EnvironmentParams env_;
    LocalLightConstants lights_;
    bool hasEnv_ = false;
    ComPtr<ID3D12Resource> lightCb_;
    uint8_t* lightCbMapped_ = nullptr;
    static constexpr UINT kLightCbStride = (sizeof(LocalLightConstants) + 255) & ~255u;
    ComPtr<ID3D12PipelineState> rainPso_, glowPso_; // overlay: rain streaks, lamp glows

    // Render-resolution targets.
    ComPtr<ID3D12Resource> sceneColor_;
    ComPtr<ID3D12Resource> motion_;
    ComPtr<ID3D12Resource> depth_;
    // Display-resolution DLSS output (only when DLSS is active).
    ComPtr<ID3D12Resource> upscaled_;

    ComPtr<ID3D12DescriptorHeap> rtvHeap_; // 0 color, 1 motion
    ComPtr<ID3D12DescriptorHeap> dsvHeap_; // 0 scene depth, 1 headlight shadows
    ComPtr<ID3D12Resource> atlas_; // scene texture atlas (1x1 white when the scene has none)
    ComPtr<ID3D12Resource> fontTex_;
    static constexpr UINT kFontSrvSlot = 5;
    ComPtr<ID3D12RootSignature> overlayRootSig_;
    ComPtr<ID3D12PipelineState> particlePso_, hudPso_;
    ComPtr<ID3D12Resource> overlayVb_[Device::kFramesInFlight];
    uint8_t* overlayMapped_[Device::kFramesInFlight] = {};
    size_t overlayCap_[Device::kFramesInFlight] = {};
    const OverlayFrame* overlay_ = nullptr;
    float displayFade_ = 1.0f;
    float viewDistance_ = 0.0f; // SetViewDistance
    float solidU_ = 0.0f, solidV_ = 0.0f; // a texel of the overlay texture's solid glyph (the fade quad)
    EffectsRenderer* effects_ = nullptr;
    ComPtr<ID3D12DescriptorHeap> srvHeap_; // shader visible: 0 color, 1 upscaled, 2 motion, 3 depth, 4 atlas,
                                           // 5 font, 6 HD atlas, 7 HD rectangles
    static constexpr UINT kAtlasSrvSlot = 4;
    static constexpr UINT kHdAtlasSrvSlot = 6; // + 7: HD rectangles
    ComPtr<ID3D12Resource> hdAtlas_, hdRects_;
    static constexpr UINT kPackSrvSlot = 8; // content pack texture array (t6), see CreatePackTextures
    static constexpr UINT kSkyHdSrvSlot = 9; // HD sky panorama (t8), see CreateSkyHd
    static constexpr UINT kBeamSrvSlot = 10; // raster headlight depth (t9)
    ComPtr<ID3D12Resource> skyHd_;
    void CreateSkyHd(const IScene& scene);
    // The scene's screen backdrop (IScene::Backdrop) in the sky's slot: the sky pass draws it instead of the sky.
    bool backdrop_ = false;
    float backdropCore0_ = 0.0f, backdropCore1_ = 1.0f;
    ComPtr<ID3D12Resource> packTex_;
    bool hdAvailable_ = false;
    UINT rtvStride_ = 0;
    UINT srvStride_ = 0;

    // Content streamed in slots (Staged.h): arenas, paged atlas, HD regions, per-slot BLAS.
    std::unique_ptr<StageGpu> stages_;

    UINT renderW_ = 0, renderH_ = 0;
    UpscaleMode mode_ = UpscaleMode::Off;
    bool dlssActive_ = false;
    bool resetHistory_ = true;
    bool fallbackRequested_ = false;
    uint32_t jitterIndex_ = 0;

    bool hasPrevCamera_ = false;
    DirectX::XMFLOAT4X4 prevViewProj_ = {};
    // Post-processing: last frame's time and eye (frame time, camera speed).
    float postLastTime_ = 0.0f;
    DirectX::XMFLOAT3 postLastEye_ = {};
    // Animated crowd: last frame's car positions (by car) and time, for the previous pose.
    std::vector<DirectX::XMFLOAT3> crowdLastCars_;
    float crowdLastTime_ = 0.0f;
    bool hasCrowdLast_ = false;

    bool screenshotRequested_ = false;
    bool screenshotPending_ = false;
    ComPtr<ID3D12Resource> readback_;
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT readbackFootprint_ = {};
    UINT readbackW_ = 0, readbackH_ = 0;
};
