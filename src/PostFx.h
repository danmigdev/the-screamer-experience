#pragma once

#include "Common.h"
#include "Device.h"

// Post-processing after DLSS, at display resolution (shaders/PostFx.hlsl; plan:
// docs/plans/20261129_173946_postfx.md): light motion blur (tile max, neighbour max, depth-aware
// gather; the camera's own car masked), energy-conserving dual-filter bloom, and the optional
// vignette, chromatic aberration at speed and film grain. DLSS keeps getting the sharp scene; the
// effects overlay, lamp glows, rain streaks and the HUD are drawn afterwards, sharp.
struct PostFxSettings
{
    float motionBlur = 0.5f; // 0..1: shutter = 0.5 x strength of a 60 Hz frame (default 0.25), 0 = off
    int samples = 10;        // gather taps per blurred pixel (even, 4..16)
    float blurRadius = 1.2f; // maximum half blur length, % of the display height (set before Resize)
    float carBlur = 0.15f;   // share of its blur the camera's own car keeps (chase, interior, orbit)
    float bloom = 0.5f;      // 0..1 (0 = off)
    // Night bloom (darkness / night tracks): threshold of the bright part and the gain of the bloom
    // source. The scene compresses its lamps below 1 (Scene.hlsl Highlight), so the gain gives back
    // some of their energy; with HDR lamps (feat/lighting-tuning) retune: threshold up, gain to 1.
    float bloomNightThreshold = 0.5f;
    float bloomNightGain = 2.5f;
    // A fixed bloom threshold for an unlit scene whose brightest texels are its highlights (the original S1 menu's
    // white letters, --bloom-threshold T): replaces the day / night threshold, gain 1. < 0: day / night (default).
    float bloomThreshold = -1.0f;
    float vignette = 0.25f;  // 0..1 (0 = off): 10 % darker corners by default
    float chroma = 0.0f;     // 0..1 chromatic aberration at the screen edges, at speed (0 = off)
    float grain = 0.0f;      // 0..1 film grain (0 = off)
    float speedFov = 0.0f;   // degrees added to the chase camera's vertical FOV at speed (ScreamerScene)
    bool enabled = true;     // U: every post effect (A/B against the plain blit)
    bool blurOn = true;      // K
    bool bloomOn = true;     // J
    int debug = 0;           // 1 = camera-car mask (magenta), 2 = neighbour max tiles
};

// --motion-blur S, --motion-blur-samples N, --motion-blur-car S, --bloom S, --vignette S,
// --chromatic S, --grain S, --speed-fov DEG, --no-postfx, --postfx-debug mask|tiles.
bool ParsePostFxArg(int argc, wchar_t** argv, int& i, PostFxSettings& s);
const char* PostFxUsage();
// One line for the log: the settings in effect.
std::string PostFxSummary(const PostFxSettings& s);

// What a frame gives the post passes (Renderer::Render).
struct PostFxFrame
{
    ID3D12GraphicsCommandList* cmd = nullptr;
    float frameDt = 0.0f;     // seconds since the previous frame (0 = unknown)
    bool cut = false;         // camera cut or history reset: no blur this frame
    float cameraSpeed = 0.0f; // m/s (chromatic aberration)
    float night = 0.0f;       // 0 day .. 1 night or a night track (bloom threshold)
    bool maskDrawn = false;   // the camera-car mask holds this frame's car
    uint32_t frame = 0;
};

class PostFx
{
public:
    PostFxSettings settings;

    // Per-session race orientation is independent of the optional lens effects.
    bool flipHorizontal = false;
    bool flipVertical = false;

    struct PictureMapping
    {
        int origin[2], step[2];
    };
    PictureMapping PicturePixels(UINT width, UINT height) const
    {
        return {{flipHorizontal ? int(width) - 1 : 0, flipVertical ? int(height) - 1 : 0},
                {flipHorizontal ? -1 : 1, flipVertical ? -1 : 1}};
    }

    // Pipelines. The camera-car mask PSO uses the scene's root signature, vertex shader and
    // input layout (only needed during the call).
    void Init(Device& device, ID3D12RootSignature* sceneRootSig, D3D12_SHADER_BYTECODE sceneVs,
              const D3D12_INPUT_LAYOUT_DESC& sceneLayout, DXGI_FORMAT depthDsv);
    void Shutdown();
    // Resolution-dependent targets and descriptors; call with the GPU idle (Renderer::CreateTargets).
    // color: display-size HDR colour (the DLSS output, or the scene colour without DLSS); every
    // resource rests in PIXEL | NON_PIXEL_SHADER_RESOURCE between passes.
    void Resize(ID3D12Resource* color, ID3D12Resource* motion, ID3D12Resource* depth, UINT renderW, UINT renderH,
                UINT displayW, UINT displayH, float nearZ, float farZ);

    bool Ready() const { return ready_; }
    bool BlurOn() const { return settings.enabled && settings.blurOn && settings.motionBlur > 0.0f; }
    bool BloomOn() const { return settings.enabled && settings.bloomOn && settings.bloom > 0.0f; }
    // Any effect: the final composite replaces the plain blit.
    bool Active() const
    {
        return ready_ && settings.enabled &&
               (BlurOn() || BloomOn() || settings.vignette > 0.0f || settings.chroma > 0.0f ||
                settings.grain > 0.0f || settings.debug != 0);
    }
    bool WantsMask() const { return ready_ && BlurOn() && settings.carBlur < 1.0f; }

    // Scene pass (render targets of the scene bound, scene root signature bound): binds the mask
    // target with the scene depth (test EQUAL, no write), clears it, sets the mask PSO. The caller
    // draws the camera car, then EndMask (mask -> shader resource).
    void BeginMask(ID3D12GraphicsCommandList* cmd, D3D12_CPU_DESCRIPTOR_HANDLE dsv);
    void EndMask(ID3D12GraphicsCommandList* cmd);

    // The shutter interval and speed for chromatic aberration belong to this shot.
    void ResetHistory() { dtAverage_ = speedAverage_ = 0.0f; }

    // After DLSS: tile max, neighbour max, bloom pyramid (compute). Sets its own heap.
    void Record(const PostFxFrame& f);
    // Composite into the bound render target (back buffer, viewport set). Sets its own heap and
    // root signature: the caller binds its heap again afterwards.
    void RecordFinal(const PostFxFrame& f);

    // Capture the complete world including sharp effects, then copy to the back buffer before the HUD.
    bool FlipsPicture() const { return ready_ && (flipHorizontal || flipVertical); }
    D3D12_CPU_DESCRIPTOR_HANDLE BeginPicture(ID3D12GraphicsCommandList* cmd);
    void FinishPicture(ID3D12GraphicsCommandList* cmd, D3D12_CPU_DESCRIPTOR_HANDLE backBuffer);

    // Expected cost: taps and passes of this resolution (logged at Resize).
    std::string CostSummary() const;

private:
    struct Constants
    {
        float displaySize[2], renderSize[2], srcSize[2], dstSize[2];
        float velScale, maxRadius, carScale, hasMask;
        uint32_t tileSize, samples;
        float nearZ, farZ;
        float blur, bloom, threshold, knee;
        float scatter, vignette, chroma, grain;
        uint32_t frame, debug, prefilter;
        float sourceGain;
        PictureMapping picture;
    };
    static_assert(sizeof(Constants) == 32 * 4, "matches PostCB in PostFx.hlsl");
    static constexpr UINT kMaxLevels = 6; // bloom pyramid: 1/2 .. 1/64
    static constexpr UINT kBlock = 6;     // descriptors per pass: t0..t3, u0..u1
    static constexpr UINT kPictureBlock = 2 * kMaxLevels + 2;

    void Release();
    ComPtr<ID3D12Resource> Texture(DXGI_FORMAT fmt, UINT w, UINT h, D3D12_RESOURCE_FLAGS flags, const wchar_t* name,
                                   const D3D12_CLEAR_VALUE* clear = nullptr);
    D3D12_CPU_DESCRIPTOR_HANDLE Cpu(UINT block, UINT entry) const;
    D3D12_GPU_DESCRIPTOR_HANDLE Gpu(UINT block, UINT entry) const;
    void Srv(UINT block, UINT entry, ID3D12Resource* res, DXGI_FORMAT fmt);
    void Uav(UINT block, UINT entry, ID3D12Resource* res, DXGI_FORMAT fmt);
    void Bind(ID3D12GraphicsCommandList* cmd, UINT block, const Constants& c, bool compute);

    Device* dev_ = nullptr;
    bool ready_ = false;
    ComPtr<ID3D12RootSignature> rootSig_;
    ComPtr<ID3D12PipelineState> preparePso_, neighborPso_, downPso_, upPso_, finalPso_, maskPso_, picturePso_;
    ComPtr<ID3D12DescriptorHeap> heap_, rtvHeap_;
    UINT stride_ = 0;

    // Render size: camera-car mask (R8), packed blur vector / distance / mask (RGBA16F);
    // tile grid: tile max, neighbour max; bloom: down levels and blended up levels.
    ComPtr<ID3D12Resource> mask_, packed_, tileMax_, neighborMax_, picture_;
    ComPtr<ID3D12Resource> down_[kMaxLevels], up_[kMaxLevels - 1];
    UINT levelW_[kMaxLevels] = {}, levelH_[kMaxLevels] = {};
    UINT levels_ = 0;
    UINT renderW_ = 0, renderH_ = 0, displayW_ = 0, displayH_ = 0;
    UINT tile_ = 16, tilesX_ = 0, tilesY_ = 0;
    float maxRadius_ = 16.0f, nearZ_ = 0.1f, farZ_ = 1000.0f;

    // Per frame (Record -> RecordFinal).
    Constants frame_ = {};
    bool blurNow_ = false, bloomNow_ = false;
    float dtAverage_ = 0.0f, speedAverage_ = 0.0f;
};
