#include "StreamlineDlss.h"

#include <sl.h>
#include <sl_consts.h>
#include <sl_dlss.h>
#include <sl_helpers.h>
// sl_security.h defines non-inline functions: include it in this translation unit only.
#include <sl_security.h>

namespace
{
constexpr uint32_t kViewportId = 0;
// Project GUID used to initialize NGX for a custom engine (development builds).
constexpr const char* kProjectId = "6f1c2a9e-4d7b-4e2a-9b0c-5c3e8a1d7f42";

sl::DLSSMode ToSlMode(UpscaleMode m)
{
    switch (m)
    {
    case UpscaleMode::DLAA: return sl::DLSSMode::eDLAA;
    case UpscaleMode::Quality: return sl::DLSSMode::eMaxQuality;
    case UpscaleMode::Balanced: return sl::DLSSMode::eBalanced;
    case UpscaleMode::Performance: return sl::DLSSMode::eMaxPerformance;
    case UpscaleMode::UltraPerformance: return sl::DLSSMode::eUltraPerformance;
    default: return sl::DLSSMode::eOff;
    }
}

void SlLogCallback(sl::LogType type, const char* msg)
{
    std::string s = msg ? msg : "";
    while (!s.empty() && (s.back() == '\n' || s.back() == '\r')) s.pop_back();
    switch (type)
    {
    case sl::LogType::eError: LogError("[sl] %s", s.c_str()); break;
    case sl::LogType::eWarn: LogWarn("[sl] %s", s.c_str()); break;
    default: LogInfo("[sl] %s", s.c_str()); break;
    }
}

sl::float4x4 ToSl(const DirectX::XMFLOAT4X4& m)
{
    sl::float4x4 r;
    for (int i = 0; i < 4; ++i) r.setRow(i, sl::float4(m.m[i][0], m.m[i][1], m.m[i][2], m.m[i][3]));
    return r;
}

sl::float3 ToSl(const DirectX::XMFLOAT3& v) { return sl::float3(v.x, v.y, v.z); }

template <typename F>
F* As(void* p) { return reinterpret_cast<F*>(p); }
} // namespace

const char* UpscaleModeName(UpscaleMode m)
{
    switch (m)
    {
    case UpscaleMode::Off: return "Off";
    case UpscaleMode::DLAA: return "DLAA";
    case UpscaleMode::Quality: return "DLSS Quality";
    case UpscaleMode::Balanced: return "DLSS Balanced";
    case UpscaleMode::Performance: return "DLSS Performance";
    case UpscaleMode::UltraPerformance: return "DLSS Ultra Performance";
    default: return "?";
    }
}

bool ParseUpscaleMode(const std::string& s, UpscaleMode& out)
{
    struct { const char* name; UpscaleMode mode; } table[] = {
        {"off", UpscaleMode::Off},
        {"dlaa", UpscaleMode::DLAA},
        {"quality", UpscaleMode::Quality},
        {"balanced", UpscaleMode::Balanced},
        {"performance", UpscaleMode::Performance},
        {"ultraperf", UpscaleMode::UltraPerformance},
    };
    for (auto& e : table)
    {
        if (s == e.name)
        {
            out = e.mode;
            return true;
        }
    }
    return false;
}

void* StreamlineDlss::Proc(const char* name)
{
    void* p = reinterpret_cast<void*>(GetProcAddress(module_, name));
    if (!p) LogError("Streamline: missing export %s", name);
    return p;
}

bool StreamlineDlss::Initialize(const std::wstring& pluginDir, bool verboseLog)
{
    const std::wstring interposer = pluginDir + L"\\sl.interposer.dll";
    if (GetFileAttributesW(interposer.c_str()) == INVALID_FILE_ATTRIBUTES)
    {
        status_ = "sl.interposer.dll not found";
        LogWarn("Streamline: %s in %s", status_.c_str(), WideToUtf8(pluginDir).c_str());
        return false;
    }
    if (!sl::security::verifyEmbeddedSignature(interposer.c_str()))
    {
        status_ = "sl.interposer.dll signature check failed";
        LogError("Streamline: %s", status_.c_str());
        return false;
    }

    module_ = LoadLibraryW(interposer.c_str());
    if (!module_)
    {
        status_ = "failed to load sl.interposer.dll";
        LogError("Streamline: %s (error %lu)", status_.c_str(), GetLastError());
        return false;
    }

    slInit_ = Proc("slInit");
    slShutdown_ = Proc("slShutdown");
    slIsFeatureSupported_ = Proc("slIsFeatureSupported");
    slSetD3DDevice_ = Proc("slSetD3DDevice");
    slGetFeatureFunction_ = Proc("slGetFeatureFunction");
    slGetFeatureVersion_ = Proc("slGetFeatureVersion");
    slGetNewFrameToken_ = Proc("slGetNewFrameToken");
    slSetConstants_ = Proc("slSetConstants");
    slSetTagForFrame_ = Proc("slSetTagForFrame");
    slEvaluateFeature_ = Proc("slEvaluateFeature");
    slFreeResources_ = Proc("slFreeResources");
    slUpgradeInterface_ = Proc("slUpgradeInterface");
    if (!slInit_ || !slShutdown_ || !slIsFeatureSupported_ || !slSetD3DDevice_ || !slGetFeatureFunction_ ||
        !slGetFeatureVersion_ || !slGetNewFrameToken_ || !slSetConstants_ || !slSetTagForFrame_ ||
        !slEvaluateFeature_ || !slFreeResources_ || !slUpgradeInterface_)
    {
        status_ = "sl.interposer.dll is missing required exports";
        FreeLibrary(module_);
        module_ = nullptr;
        return false;
    }

    static const sl::Feature kFeatures[] = {sl::kFeatureDLSS};
    const wchar_t* paths[] = {pluginDir.c_str()};

    sl::Preferences pref{};
    pref.showConsole = false;
    pref.logLevel = verboseLog ? sl::LogLevel::eVerbose : sl::LogLevel::eDefault;
    pref.logMessageCallback = SlLogCallback;
    pref.pathsToPlugins = paths;
    pref.numPathsToPlugins = 1;
    pref.pathToLogsAndData = nullptr;
    // Manual hooking: we create the device ourselves and restore command list state.
    // OTA updates are left disabled so the build is reproducible and works offline.
    pref.flags = sl::PreferenceFlags::eDisableCLStateTracking | sl::PreferenceFlags::eUseManualHooking |
                 sl::PreferenceFlags::eUseFrameBasedResourceTagging;
    pref.featuresToLoad = kFeatures;
    pref.numFeaturesToLoad = 1;
    pref.applicationId = 0;
    pref.engine = sl::EngineType::eCustom;
    pref.engineVersion = "0.1.0";
    pref.projectId = kProjectId;
    pref.renderAPI = sl::RenderAPI::eD3D12;

    sl::Result r = As<PFun_slInit>(slInit_)(pref, sl::kSDKVersion);
    if (r != sl::Result::eOk)
    {
        status_ = std::string("slInit failed: ") + sl::getResultAsStr(r);
        LogError("Streamline: %s", status_.c_str());
        FreeLibrary(module_);
        module_ = nullptr;
        return false;
    }
    initialized_ = true;
    status_ = "initialized";
    LogInfo("Streamline %u.%u.%u initialized", SL_VERSION_MAJOR, SL_VERSION_MINOR, SL_VERSION_PATCH);
    return true;
}

bool StreamlineDlss::UpgradeInterface(void** iface)
{
    if (!initialized_) return false;
    sl::Result r = As<PFun_slUpgradeInterface>(slUpgradeInterface_)(iface);
    if (r != sl::Result::eOk)
    {
        LogError("slUpgradeInterface failed: %s", sl::getResultAsStr(r));
        return false;
    }
    return true;
}

bool StreamlineDlss::AttachDevice(ID3D12Device* device, const LUID& adapterLuid)
{
    if (!initialized_) return false;

    sl::Result r = As<PFun_slSetD3DDevice>(slSetD3DDevice_)(device);
    if (r != sl::Result::eOk)
    {
        status_ = std::string("slSetD3DDevice failed: ") + sl::getResultAsStr(r);
        LogError("Streamline: %s", status_.c_str());
        return false;
    }
    deviceAttached_ = true;

    LUID luid = adapterLuid;
    sl::AdapterInfo ai{};
    ai.deviceLUID = reinterpret_cast<uint8_t*>(&luid);
    ai.deviceLUIDSizeInBytes = sizeof(LUID);
    r = As<PFun_slIsFeatureSupported>(slIsFeatureSupported_)(sl::kFeatureDLSS, ai);
    if (r != sl::Result::eOk)
    {
        status_ = std::string("DLSS not supported on this adapter: ") + sl::getResultAsStr(r);
        LogWarn("Streamline: %s", status_.c_str());
        return false;
    }

    auto getFn = As<PFun_slGetFeatureFunction>(slGetFeatureFunction_);
    if (getFn(sl::kFeatureDLSS, "slDLSSGetOptimalSettings", slDLSSGetOptimalSettings_) != sl::Result::eOk ||
        getFn(sl::kFeatureDLSS, "slDLSSSetOptions", slDLSSSetOptions_) != sl::Result::eOk ||
        !slDLSSGetOptimalSettings_ || !slDLSSSetOptions_)
    {
        status_ = "could not resolve DLSS feature functions";
        LogError("Streamline: %s", status_.c_str());
        return false;
    }

    sl::FeatureVersion ver{};
    if (As<PFun_slGetFeatureVersion>(slGetFeatureVersion_)(sl::kFeatureDLSS, ver) == sl::Result::eOk)
    {
        LogInfo("DLSS plugin: SL %s, NGX %s", ver.versionSL.toStr().c_str(), ver.versionNGX.toStr().c_str());
    }

    available_ = true;
    status_ = "DLSS available";
    return true;
}

bool StreamlineDlss::GetRenderSize(UpscaleMode mode, UINT outW, UINT outH, UINT& renderW, UINT& renderH)
{
    renderW = outW;
    renderH = outH;
    if (!available_ || mode == UpscaleMode::Off) return true;

    sl::DLSSOptions opts{};
    opts.mode = ToSlMode(mode);
    opts.outputWidth = outW;
    opts.outputHeight = outH;
    sl::DLSSOptimalSettings settings{};
    sl::Result r = As<PFun_slDLSSGetOptimalSettings>(slDLSSGetOptimalSettings_)(opts, settings);
    if (r != sl::Result::eOk || settings.optimalRenderWidth == 0 || settings.optimalRenderHeight == 0)
    {
        LogError("slDLSSGetOptimalSettings failed: %s", sl::getResultAsStr(r));
        return false;
    }
    renderW = settings.optimalRenderWidth;
    renderH = settings.optimalRenderHeight;
    return true;
}

bool StreamlineDlss::SetOptions(UpscaleMode mode, UINT outW, UINT outH)
{
    if (!available_) return false;
    sl::DLSSOptions opts{};
    opts.mode = ToSlMode(mode);
    opts.outputWidth = outW;
    opts.outputHeight = outH;
    // The scene is rendered in display-referred (LDR) values stored in a float target.
    opts.colorBuffersHDR = sl::Boolean::eFalse;
    opts.useAutoExposure = sl::Boolean::eFalse;
    sl::Result r = As<PFun_slDLSSSetOptions>(slDLSSSetOptions_)(sl::ViewportHandle(kViewportId), opts);
    if (r != sl::Result::eOk)
    {
        LogError("slDLSSSetOptions failed: %s", sl::getResultAsStr(r));
        return false;
    }
    return true;
}

bool StreamlineDlss::Evaluate(const DlssFrameInputs& in, bool allocateOnly)
{
    if (!available_) return false;

    // The allocator looks up frame zero without taking a frame token. After
    // earlier menu or race frames, let the first evaluation use its own tags.
    if (allocateOnly && nextToken_ != 0) return false;

    sl::FrameToken* token = nullptr;
    // Preparation and the first visible frame need separate constants.
    // Start at zero for resource allocation and never consume a simulation frame.
    const uint32_t tokenIndex = nextToken_++;
    sl::Result r = As<PFun_slGetNewFrameToken>(slGetNewFrameToken_)(token, &tokenIndex);
    if (r != sl::Result::eOk || !token)
    {
        LogError("slGetNewFrameToken failed: %s", sl::getResultAsStr(r));
        return false;
    }

    const sl::ViewportHandle viewport(kViewportId);

    sl::Constants c{};
    c.cameraViewToClip = ToSl(in.viewToClip);
    c.clipToCameraView = ToSl(in.clipToView);
    c.clipToPrevClip = ToSl(in.clipToPrevClip);
    c.prevClipToClip = ToSl(in.prevClipToClip);
    for (int i = 0; i < 4; ++i)
        c.clipToLensClip.setRow(i, sl::float4(i == 0 ? 1.f : 0.f, i == 1 ? 1.f : 0.f, i == 2 ? 1.f : 0.f,
                                              i == 3 ? 1.f : 0.f));
    c.jitterOffset = sl::float2(in.jitterX, in.jitterY);
    c.mvecScale = sl::float2(1.0f, 1.0f); // motion vectors are stored in UV units
    c.cameraPinholeOffset = sl::float2(0.0f, 0.0f);
    c.cameraPos = ToSl(in.cameraPos);
    c.cameraUp = ToSl(in.cameraUp);
    c.cameraRight = ToSl(in.cameraRight);
    c.cameraFwd = ToSl(in.cameraFwd);
    c.cameraNear = in.nearZ;
    c.cameraFar = in.farZ;
    c.cameraFOV = in.fovY;
    c.cameraAspectRatio = in.aspect;
    c.depthInverted = sl::Boolean::eTrue;
    c.cameraMotionIncluded = sl::Boolean::eTrue;
    c.motionVectors3D = sl::Boolean::eFalse;
    c.reset = in.reset ? sl::Boolean::eTrue : sl::Boolean::eFalse;
    c.orthographicProjection = sl::Boolean::eFalse;
    c.motionVectorsDilated = sl::Boolean::eFalse;
    c.motionVectorsJittered = sl::Boolean::eFalse;

    r = As<PFun_slSetConstants>(slSetConstants_)(c, *token, viewport);
    if (r != sl::Result::eOk)
    {
        LogError("slSetConstants failed: %s", sl::getResultAsStr(r));
        return false;
    }

    sl::Resource color(sl::ResourceType::eTex2d, in.color, static_cast<uint32_t>(in.colorState));
    sl::Resource depth(sl::ResourceType::eTex2d, in.depth, static_cast<uint32_t>(in.depthState));
    sl::Resource motion(sl::ResourceType::eTex2d, in.motion, static_cast<uint32_t>(in.motionState));
    sl::Resource output(sl::ResourceType::eTex2d, in.output, static_cast<uint32_t>(in.outputState));

    sl::Extent renderExtent{0, 0, in.renderWidth, in.renderHeight};
    sl::Extent outputExtent{0, 0, in.outputWidth, in.outputHeight};

    sl::ResourceTag tags[] = {
        sl::ResourceTag(&color, sl::kBufferTypeScalingInputColor, sl::ResourceLifecycle::eValidUntilPresent,
                        &renderExtent),
        sl::ResourceTag(&depth, sl::kBufferTypeDepth, sl::ResourceLifecycle::eValidUntilPresent, &renderExtent),
        sl::ResourceTag(&motion, sl::kBufferTypeMotionVectors, sl::ResourceLifecycle::eValidUntilPresent,
                        &renderExtent),
        sl::ResourceTag(&output, sl::kBufferTypeScalingOutputColor, sl::ResourceLifecycle::eValidUntilPresent,
                        &outputExtent),
    };
    r = As<PFun_slSetTagForFrame>(slSetTagForFrame_)(*token, viewport, tags, _countof(tags), in.cmd);
    if (r != sl::Result::eOk)
    {
        LogError("slSetTagForFrame failed: %s", sl::getResultAsStr(r));
        return false;
    }

    if (allocateOnly)
    {
        auto* allocate = reinterpret_cast<PFun_slAllocateResources*>(GetProcAddress(module_, "slAllocateResources"));
        if (!allocate) return false;
        r = allocate(in.cmd, sl::kFeatureDLSS, viewport);
        if (r != sl::Result::eOk)
            LogWarn("DLSS resource preparation deferred to first use: %s", sl::getResultAsStr(r));
        return r == sl::Result::eOk;
    }

    const sl::BaseStructure* inputs[] = {&viewport};
    r = As<PFun_slEvaluateFeature>(slEvaluateFeature_)(sl::kFeatureDLSS, *token, inputs, _countof(inputs), in.cmd);
    if (r != sl::Result::eOk)
    {
        LogError("slEvaluateFeature(DLSS) failed: %s", sl::getResultAsStr(r));
        return false;
    }
    return true;
}

void StreamlineDlss::FreeResources()
{
    if (available_)
        As<PFun_slFreeResources>(slFreeResources_)(sl::kFeatureDLSS, sl::ViewportHandle(kViewportId));
}

void StreamlineDlss::Shutdown()
{
    if (initialized_)
    {
        FreeResources();
        sl::Result r = As<PFun_slShutdown>(slShutdown_)();
        if (r != sl::Result::eOk) LogWarn("slShutdown: %s", sl::getResultAsStr(r));
        initialized_ = false;
    }
    available_ = false;
    deviceAttached_ = false;
}

void StreamlineDlss::Unload()
{
    if (initialized_) Shutdown();
    if (module_)
    {
        FreeLibrary(module_);
        module_ = nullptr;
    }
}
