// Realistic vegetation on the GPU (feat/vegetation, feat/grass-far): instanced procedural trees
// with wind, translucency, ray-traced shadows and far impostors; grass grown by compute passes
// from the grass terrain (blades near, cards in the far band) and the grass-ground shading.
// Kept out of Renderer.cpp: the renderer calls InitVegetation (during Init), RenderVegetation
// (after the scene's draws, before the sky; same targets), AppendVegetationTlas (BuildTlas) and
// ReleaseVegetation.
//
// Root signatures are this file's own (shaders/Vegetation.hlsl lists the registers): the scene
// root signature is not touched. A small shader-visible heap holds the texture array (t8), a
// second view of the atlas (t0) and the impostor arrays (t16, t17); the renderer's heap is bound
// again afterwards.

#include "Renderer.h"
#include "RendererInitClock.h"

#include <cmath>
#include <cstring>

#include "GrassFarRT_CS.h"
#include "GrassFar_CS.h"
#include "GrassFar_PS.h"
#include "GrassFar_VS.h"
#include "GrassGround_PS.h"
#include "GrassGround_VS.h"
#include "GrassRT_CS.h"
#include "Grass_CS.h"
#include "Grass_PS.h"
#include "Grass_VS.h"
#include "VegImpRT_PS.h"
#include "VegImp_PS.h"
#include "VegImp_VS.h"
#include "VegRT_PS.h"
#include "Veg_PS.h"
#include "Veg_VS.h"

using namespace DirectX;

namespace
{
// Same formats as the scene targets (Renderer.cpp).
constexpr DXGI_FORMAT kVegColorFormat = DXGI_FORMAT_R16G16B16A16_FLOAT;
constexpr DXGI_FORMAT kVegMotionFormat = DXGI_FORMAT_R16G16_FLOAT;
constexpr DXGI_FORMAT kVegDepthFormat = DXGI_FORMAT_D32_FLOAT;
constexpr UINT kVegCbStride = 256;
constexpr float kVegFarZ = 3000.0f; // Renderer.cpp kFarZ

struct VegetationConstants // VegetationCB (b4)
{
    XMFLOAT2 windDir;
    float windStrength, windGust;
    XMFLOAT2 prevWindDir;
    float prevWindStrength, prevWindGust;
    float time, prevTime, grassCell, grassFull;
    float grassMax, grassMaxClusters, grassBlades, grassFalloff;
    // feat/grass-far
    float grassDistScale, ditherFrame, farCell, farMaxCards;
    float farStart, farFull, farEnd, farArea;
    float groundStrength, viewDistance, pad1, pad2; // viewDistance: Renderer::SetViewDistance (0 = everything)
};
static_assert(sizeof(VegetationConstants) == 112, "VegetationCB in Vegetation.hlsl");

struct DrawConstants // DrawCB (b5)
{
    uint32_t recordBase, lod;
    float protoHeight;
    uint32_t tileCount;
    XMFLOAT3 protoCentre;
    float protoRadius;
};
static_assert(sizeof(DrawConstants) == 32, "DrawCB in Vegetation.hlsl");

ComPtr<ID3D12RootSignature> MakeRootSignature(ID3D12Device* device, const D3D12_ROOT_SIGNATURE_DESC& desc)
{
    ComPtr<ID3DBlob> blob, error;
    HRESULT hr = D3D12SerializeRootSignature(&desc, D3D_ROOT_SIGNATURE_VERSION_1, &blob, &error);
    if (FAILED(hr))
    {
        if (error) LogError("Vegetation root signature: %s", static_cast<const char*>(error->GetBufferPointer()));
        ThrowHr(hr, "D3D12SerializeRootSignature", __FILE__, __LINE__);
    }
    ComPtr<ID3D12RootSignature> rs;
    CHECK_HR(device->CreateRootSignature(0, blob->GetBufferPointer(), blob->GetBufferSize(), IID_PPV_ARGS(&rs)));
    return rs;
}

ComPtr<ID3D12Resource> MakeBuffer(ID3D12Device* device, D3D12_HEAP_TYPE heap, UINT64 size, D3D12_RESOURCE_STATES state,
                                  D3D12_RESOURCE_FLAGS flags = D3D12_RESOURCE_FLAG_NONE)
{
    ComPtr<ID3D12Resource> buf;
    const D3D12_HEAP_PROPERTIES hp = HeapProps(heap);
    D3D12_RESOURCE_DESC rd = BufferDesc(std::max<UINT64>(size, 16));
    rd.Flags = flags;
    CHECK_HR(device->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rd, state, nullptr, IID_PPV_ARGS(&buf)));
    return buf;
}

D3D12_ROOT_PARAMETER RootCbv(UINT reg, D3D12_SHADER_VISIBILITY vis = D3D12_SHADER_VISIBILITY_ALL)
{
    D3D12_ROOT_PARAMETER p = {};
    p.ParameterType = D3D12_ROOT_PARAMETER_TYPE_CBV;
    p.Descriptor.ShaderRegister = reg;
    p.ShaderVisibility = vis;
    return p;
}

D3D12_ROOT_PARAMETER RootSrv(UINT reg, D3D12_SHADER_VISIBILITY vis)
{
    D3D12_ROOT_PARAMETER p = {};
    p.ParameterType = D3D12_ROOT_PARAMETER_TYPE_SRV;
    p.Descriptor.ShaderRegister = reg;
    p.ShaderVisibility = vis;
    return p;
}

D3D12_ROOT_PARAMETER RootUav(UINT reg)
{
    D3D12_ROOT_PARAMETER p = {};
    p.ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
    p.Descriptor.ShaderRegister = reg;
    p.ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
    return p;
}

D3D12_ROOT_PARAMETER RootConstants(UINT reg, UINT count)
{
    D3D12_ROOT_PARAMETER p = {};
    p.ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
    p.Constants.ShaderRegister = reg;
    p.Constants.Num32BitValues = count;
    p.ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
    return p;
}

// A mipmapped RGBA8 texture array and its levels (layer l, mip m at [l * mips + m]).
struct ArrayUpload
{
    ID3D12Resource* res = nullptr;
    UINT layers = 0, mips = 0, size = 0;
    const std::vector<std::vector<uint8_t>>* levels = nullptr;
};

ComPtr<ID3D12Resource> MakeTextureArray(ID3D12Device* d, UINT size, UINT layers, UINT mips, const wchar_t* name)
{
    ComPtr<ID3D12Resource> tex;
    const D3D12_HEAP_PROPERTIES hp = HeapProps(D3D12_HEAP_TYPE_DEFAULT);
    D3D12_RESOURCE_DESC rd = Tex2DDesc(DXGI_FORMAT_R8G8B8A8_UNORM, size, size, D3D12_RESOURCE_FLAG_NONE);
    rd.DepthOrArraySize = static_cast<UINT16>(layers);
    rd.MipLevels = static_cast<UINT16>(mips);
    CHECK_HR(d->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rd, D3D12_RESOURCE_STATE_COPY_DEST, nullptr,
                                        IID_PPV_ARGS(&tex)));
    tex->SetName(name);
    return tex;
}
} // namespace

struct Renderer::VegetationGpu
{
    const VegetationData* data = nullptr;
    bool grass = false;
    ComPtr<ID3D12RootSignature> treeRs, grassCsRs, grassRs;
    ComPtr<ID3D12PipelineState> treePso, treePsoRT, impPso, impPsoRT, grassCsPso, grassCsPsoRT, grassPso;
    ComPtr<ID3D12PipelineState> farCsPso, farCsPsoRT, farPso, groundPso;
    ComPtr<ID3D12CommandSignature> grassCmdSig;
    ComPtr<ID3D12DescriptorHeap> heap; // 0 texture array, 1 atlas, 2 impostor colour, 3 impostor normal
    ComPtr<ID3D12Resource> texArray, impColor, impNormal, vb, ib, wind, instances, grassTris, groundTris, clusters,
        grassArgs, argsReset;
    UINT groundCount = 0; // grass-ground triangles
    bool impostors = false;
    D3D12_VERTEX_BUFFER_VIEW vbView = {};
    D3D12_INDEX_BUFFER_VIEW ibView = {};
    struct Lod
    {
        uint32_t start = 0, count = 0; // in the local index buffer
    };
    std::vector<Lod> lods; // 2 per prototype
    std::vector<ComPtr<ID3D12Resource>> blas;
    std::vector<D3D12_GPU_VIRTUAL_ADDRESS> blasAddr; // per prototype (LOD1)
    UINT tlasExtra = 0;
    ComPtr<ID3D12Resource> records[Device::kFramesInFlight];
    uint8_t* recordsMapped[Device::kFramesInFlight] = {};
    size_t recordsCap[Device::kFramesInFlight] = {};
    ComPtr<ID3D12Resource> tiles[Device::kFramesInFlight]; // near tiles, then far tiles
    uint8_t* tilesMapped[Device::kFramesInFlight] = {};
    ComPtr<ID3D12Resource> cb;
    uint8_t* cbMapped = nullptr;
    GrassField field;
    VegetationDrawList list;
    VegetationLodState lodState;
    std::vector<GrassTile> tileList, farTileList;
    float prevTime = 0.0f;
    WindParams prevWind;
    bool first = true;
    uint64_t frames = 0;
};

void Renderer::InitVegetation(const VegetationData& veg, const IScene& scene, bool grass, bool logTimings)
{
    if (veg.Empty() || veg.layerTexBase.empty()) return;
    RendererInitClock timer(logTimings);
    ID3D12Device* d = dev_->Get();
    dev_->WaitIdle();
    const double wait = timer.Lap();
    auto g = std::make_shared<VegetationGpu>();
    g->data = &veg;
    wind = veg.windDefault;

    // ---- Pipelines ------------------------------------------------------------------------
    D3D12_STATIC_SAMPLER_DESC samplers[2] = {};
    samplers[0].Filter = D3D12_FILTER_ANISOTROPIC;
    samplers[0].AddressU = samplers[0].AddressV = samplers[0].AddressW = D3D12_TEXTURE_ADDRESS_MODE_WRAP;
    samplers[0].MaxAnisotropy = 8;
    samplers[0].MaxLOD = D3D12_FLOAT32_MAX;
    samplers[0].ShaderRegister = 2;
    samplers[0].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    samplers[1] = samplers[0]; // s3: impostor views are clamped (no bleeding across the square)
    samplers[1].AddressU = samplers[1].AddressV = samplers[1].AddressW = D3D12_TEXTURE_ADDRESS_MODE_CLAMP;
    samplers[1].ShaderRegister = 3;
    D3D12_DESCRIPTOR_RANGE ranges[3] = {};
    ranges[0].RangeType = D3D12_DESCRIPTOR_RANGE_TYPE_SRV;
    ranges[0].NumDescriptors = 1;
    ranges[0].BaseShaderRegister = 8; // t8 texture array (heap slot 0)
    ranges[0].OffsetInDescriptorsFromTableStart = 0;
    ranges[1].RangeType = D3D12_DESCRIPTOR_RANGE_TYPE_SRV;
    ranges[1].NumDescriptors = 1;
    ranges[1].BaseShaderRegister = 0; // t0 atlas (heap slot 1)
    ranges[1].OffsetInDescriptorsFromTableStart = 1;
    ranges[2].RangeType = D3D12_DESCRIPTOR_RANGE_TYPE_SRV;
    ranges[2].NumDescriptors = 2;
    ranges[2].BaseShaderRegister = 16; // t16 / t17 impostor colour / normal (heap slots 2, 3)
    ranges[2].OffsetInDescriptorsFromTableStart = 2;
    D3D12_ROOT_PARAMETER table = {};
    table.ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
    table.DescriptorTable.NumDescriptorRanges = 3;
    table.DescriptorTable.pDescriptorRanges = ranges;
    table.ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
    {
        // Trees: 0 b0, 1 b4, 2 b5, 3 t9, 4 t10, 5 t11, 6 table (t8, t0, t16, t17), 7 t1, 8 t2, 9 t3, 10 b2
        // (car lamps: the scene's LightCB).
        D3D12_ROOT_PARAMETER p[11] = {RootCbv(0), RootCbv(4), RootConstants(5, 8),
                                      RootSrv(9, D3D12_SHADER_VISIBILITY_VERTEX), RootSrv(10, D3D12_SHADER_VISIBILITY_VERTEX),
                                      RootSrv(11, D3D12_SHADER_VISIBILITY_VERTEX), table,
                                      RootSrv(1, D3D12_SHADER_VISIBILITY_PIXEL), RootSrv(2, D3D12_SHADER_VISIBILITY_PIXEL),
                                      RootSrv(3, D3D12_SHADER_VISIBILITY_PIXEL), RootCbv(2, D3D12_SHADER_VISIBILITY_PIXEL)};
        D3D12_ROOT_SIGNATURE_DESC rs = {};
        rs.NumParameters = 11;
        rs.pParameters = p;
        rs.NumStaticSamplers = 2;
        rs.pStaticSamplers = samplers;
        rs.Flags = D3D12_ROOT_SIGNATURE_FLAG_ALLOW_INPUT_ASSEMBLER_INPUT_LAYOUT;
        g->treeRs = MakeRootSignature(d, rs);
    }
    {
        // Grass compute (near and far): 0 b0, 1 b4, 2 b5, 3 t14 tiles, 4 t12 triangles, 5 table,
        // 6 t1, 7 t2, 8 t3, 9 u0 clusters, 10 u1 arguments, 11 t15 trample map (feat/env-damage,
        // RendererEnvDamage.cpp).
        D3D12_ROOT_PARAMETER p[12] = {RootCbv(0), RootCbv(4), RootConstants(5, 8),
                                      RootSrv(14, D3D12_SHADER_VISIBILITY_ALL), RootSrv(12, D3D12_SHADER_VISIBILITY_ALL),
                                      table, RootSrv(1, D3D12_SHADER_VISIBILITY_ALL), RootSrv(2, D3D12_SHADER_VISIBILITY_ALL),
                                      RootSrv(3, D3D12_SHADER_VISIBILITY_ALL), RootUav(0), RootUav(1),
                                      RootSrv(15, D3D12_SHADER_VISIBILITY_ALL)};
        D3D12_ROOT_SIGNATURE_DESC rs = {};
        rs.NumParameters = 12;
        rs.pParameters = p;
        g->grassCsRs = MakeRootSignature(d, rs);
    }
    {
        // Grass draws (blades, far cards, grass ground): 0 b0, 1 b4, 2 b5, 3 t13 clusters,
        // 4 t2 indices, 5 t3 vertices, 6 t18 grass-ground triangles (t15: feat/env-damage's trample map),
        // 7 b2 (car lamps, fog banks: the scene's LightCB).
        D3D12_ROOT_PARAMETER p[8] = {RootCbv(0), RootCbv(4), RootConstants(5, 8),
                                     RootSrv(13, D3D12_SHADER_VISIBILITY_VERTEX), RootSrv(2, D3D12_SHADER_VISIBILITY_VERTEX),
                                     RootSrv(3, D3D12_SHADER_VISIBILITY_VERTEX), RootSrv(18, D3D12_SHADER_VISIBILITY_VERTEX),
                                     RootCbv(2, D3D12_SHADER_VISIBILITY_PIXEL)};
        D3D12_ROOT_SIGNATURE_DESC rs = {};
        rs.NumParameters = 8;
        rs.pParameters = p;
        g->grassRs = MakeRootSignature(d, rs);
    }
    const D3D12_INPUT_ELEMENT_DESC layout[] = {
        {"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, offsetof(Vertex, pos), D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"NORMAL", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, offsetof(Vertex, normal), D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"TEXCOORD", 0, DXGI_FORMAT_R32G32_FLOAT, 0, offsetof(Vertex, uv), D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"COLOR", 0, DXGI_FORMAT_R8G8B8A8_UNORM, 0, offsetof(Vertex, color), D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"PATTERN", 0, DXGI_FORMAT_R32_UINT, 0, offsetof(Vertex, pattern), D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"TEXBASE", 0, DXGI_FORMAT_R32_UINT, 0, offsetof(Vertex, texBase), D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"TEXSIZE", 0, DXGI_FORMAT_R32_UINT, 0, offsetof(Vertex, texSize), D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
    };
    {
        D3D12_GRAPHICS_PIPELINE_STATE_DESC pd = {};
        pd.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
        pd.RasterizerState.CullMode = D3D12_CULL_MODE_NONE; // cards and fronds are two-sided
        pd.RasterizerState.DepthClipEnable = TRUE;
        for (auto& rt : pd.BlendState.RenderTarget) rt.RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
        pd.SampleMask = UINT_MAX;
        pd.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
        pd.SampleDesc.Count = 1;
        pd.DepthStencilState.DepthEnable = TRUE;
        pd.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
        pd.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_GREATER; // reversed-Z
        pd.NumRenderTargets = 2;
        pd.RTVFormats[0] = kVegColorFormat;
        pd.RTVFormats[1] = kVegMotionFormat;
        pd.DSVFormat = kVegDepthFormat;
        pd.pRootSignature = g->treeRs.Get();
        pd.InputLayout = {layout, _countof(layout)};
        pd.VS = {g_VegVS, sizeof(g_VegVS)};
        pd.PS = {g_VegPS, sizeof(g_VegPS)};
        CHECK_HR(d->CreateGraphicsPipelineState(&pd, IID_PPV_ARGS(&g->treePso)));
        if (dev_->SupportsInlineRaytracing())
        {
            pd.PS = {g_VegRTPS, sizeof(g_VegRTPS)};
            CHECK_HR(d->CreateGraphicsPipelineState(&pd, IID_PPV_ARGS(&g->treePsoRT)));
        }
        // Impostors: quads from SV_VertexID, same root signature.
        pd.InputLayout = {nullptr, 0};
        pd.VS = {g_VegImpVS, sizeof(g_VegImpVS)};
        pd.PS = {g_VegImpPS, sizeof(g_VegImpPS)};
        CHECK_HR(d->CreateGraphicsPipelineState(&pd, IID_PPV_ARGS(&g->impPso)));
        if (dev_->SupportsInlineRaytracing())
        {
            pd.PS = {g_VegImpRTPS, sizeof(g_VegImpRTPS)};
            CHECK_HR(d->CreateGraphicsPipelineState(&pd, IID_PPV_ARGS(&g->impPsoRT)));
        }
        pd.pRootSignature = g->grassRs.Get();
        pd.VS = {g_GrassVS, sizeof(g_GrassVS)};
        pd.PS = {g_GrassPS, sizeof(g_GrassPS)};
        CHECK_HR(d->CreateGraphicsPipelineState(&pd, IID_PPV_ARGS(&g->grassPso)));
        pd.VS = {g_GrassFarVS, sizeof(g_GrassFarVS)};
        pd.PS = {g_GrassFarPS, sizeof(g_GrassFarPS)};
        CHECK_HR(d->CreateGraphicsPipelineState(&pd, IID_PPV_ARGS(&g->farPso)));
        // Grass ground: the grass triangles again over the scene's shading, colour multiplied,
        // motion untouched, depth tested (>=, the same positions as the scene's draw pulled
        // towards the camera by a relative 2e-6 in VSGrassGround), not written.
        D3D12_GRAPHICS_PIPELINE_STATE_DESC gd = pd;
        gd.VS = {g_GrassGroundVS, sizeof(g_GrassGroundVS)};
        gd.PS = {g_GrassGroundPS, sizeof(g_GrassGroundPS)};
        gd.BlendState.IndependentBlendEnable = TRUE;
        gd.BlendState.RenderTarget[0].BlendEnable = TRUE;
        gd.BlendState.RenderTarget[0].SrcBlend = D3D12_BLEND_ZERO;
        gd.BlendState.RenderTarget[0].DestBlend = D3D12_BLEND_SRC_COLOR;
        gd.BlendState.RenderTarget[0].BlendOp = D3D12_BLEND_OP_ADD;
        gd.BlendState.RenderTarget[0].SrcBlendAlpha = D3D12_BLEND_ZERO;
        gd.BlendState.RenderTarget[0].DestBlendAlpha = D3D12_BLEND_ONE;
        gd.BlendState.RenderTarget[0].BlendOpAlpha = D3D12_BLEND_OP_ADD;
        gd.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_RED |
                                                              D3D12_COLOR_WRITE_ENABLE_GREEN |
                                                              D3D12_COLOR_WRITE_ENABLE_BLUE;
        gd.BlendState.RenderTarget[1].RenderTargetWriteMask = 0;
        gd.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ZERO;
        gd.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_GREATER_EQUAL;
        gd.RasterizerState.DepthBias = 0;
        gd.RasterizerState.SlopeScaledDepthBias = 0.0f;
        CHECK_HR(d->CreateGraphicsPipelineState(&gd, IID_PPV_ARGS(&g->groundPso)));
        D3D12_COMPUTE_PIPELINE_STATE_DESC cd = {};
        cd.pRootSignature = g->grassCsRs.Get();
        cd.CS = {g_GrassCS, sizeof(g_GrassCS)};
        CHECK_HR(d->CreateComputePipelineState(&cd, IID_PPV_ARGS(&g->grassCsPso)));
        cd.CS = {g_GrassFarCS, sizeof(g_GrassFarCS)};
        CHECK_HR(d->CreateComputePipelineState(&cd, IID_PPV_ARGS(&g->farCsPso)));
        if (dev_->SupportsInlineRaytracing())
        {
            cd.CS = {g_GrassRTCS, sizeof(g_GrassRTCS)};
            CHECK_HR(d->CreateComputePipelineState(&cd, IID_PPV_ARGS(&g->grassCsPsoRT)));
            cd.CS = {g_GrassFarRTCS, sizeof(g_GrassFarRTCS)};
            CHECK_HR(d->CreateComputePipelineState(&cd, IID_PPV_ARGS(&g->farCsPsoRT)));
        }
        D3D12_INDIRECT_ARGUMENT_DESC arg = {};
        arg.Type = D3D12_INDIRECT_ARGUMENT_TYPE_DRAW;
        D3D12_COMMAND_SIGNATURE_DESC sd = {};
        sd.ByteStride = sizeof(D3D12_DRAW_ARGUMENTS);
        sd.NumArgumentDescs = 1;
        sd.pArgumentDescs = &arg;
        CHECK_HR(d->CreateCommandSignature(&sd, nullptr, IID_PPV_ARGS(&g->grassCmdSig)));
    }

    const double pipelines = timer.Lap();
    // ---- Static data: geometry copies, wind, instances, texture arrays (one upload list) -----
    const auto& vertices = scene.Vertices();
    const auto& indices = scene.Indices();
    if (size_t(veg.vertexStart) + veg.vertexCount > vertices.size() || veg.wind.size() != veg.vertexCount)
    {
        LogWarn("Vegetation: vertex range outside the scene, disabled");
        return;
    }
    std::vector<uint32_t> localIdx;
    for (const VegetationPrototype& p : veg.prototypes)
    {
        for (int l = 0; l < 2; ++l)
        {
            const uint32_t s = l ? p.lod1Start : p.lod0Start, n = l ? p.lod1Count : p.lod0Count;
            VegetationGpu::Lod lod;
            lod.start = static_cast<uint32_t>(localIdx.size());
            for (uint32_t k = s; k < s + n && k < indices.size(); ++k)
            {
                const uint32_t v = indices[k];
                localIdx.push_back(v >= veg.vertexStart && v < veg.vertexStart + veg.vertexCount ? v - veg.vertexStart : 0);
            }
            lod.count = static_cast<uint32_t>(localIdx.size()) - lod.start;
            g->lods.push_back(lod);
        }
    }
    struct Upload
    {
        ID3D12Resource* dst;
        const void* src;
        size_t size;
        D3D12_RESOURCE_STATES state;
    };
    std::vector<Upload> uploads;
    // Buffers are created in COMMON (D3D12 ignores other initial states for buffers): the copy
    // promotes them to COPY_DEST, then one explicit transition; buffers without data stay COMMON.
    auto defaultBuffer = [&](ComPtr<ID3D12Resource>& out, const void* src, size_t size, D3D12_RESOURCE_STATES state,
                             D3D12_RESOURCE_FLAGS flags = D3D12_RESOURCE_FLAG_NONE) {
        out = MakeBuffer(d, D3D12_HEAP_TYPE_DEFAULT, size, D3D12_RESOURCE_STATE_COMMON, flags);
        if (src && size) uploads.push_back({out.Get(), src, size, state});
    };
    const D3D12_RESOURCE_STATES srvState =
        D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE | D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE;
    defaultBuffer(g->vb, &vertices[veg.vertexStart], size_t(veg.vertexCount) * sizeof(Vertex),
                  D3D12_RESOURCE_STATE_VERTEX_AND_CONSTANT_BUFFER);
    defaultBuffer(g->ib, localIdx.data(), localIdx.size() * 4, D3D12_RESOURCE_STATE_INDEX_BUFFER);
    defaultBuffer(g->wind, veg.wind.data(), veg.wind.size() * sizeof(VegetationWindVertex), srvState);
    defaultBuffer(g->instances, veg.instances.data(), veg.instances.size() * sizeof(VegetationInstance), srvState);
    g->grass = grass && !veg.grassTris.empty();
    if (g->grass)
    {
        g->field.Build(vertices, indices, veg.grassTris, veg.classicStart);
        if (g->field.Triangles().empty()) g->grass = false;
    }
    if (g->grass)
    {
        defaultBuffer(g->grassTris, g->field.Triangles().data(), g->field.Triangles().size() * sizeof(GrassTriangle),
                      srvState);
        g->groundCount = static_cast<UINT>(g->field.GroundTriangles().size());
        defaultBuffer(g->groundTris, g->field.GroundTriangles().data(), g->field.GroundTriangles().size() * 4, srvState);
        // Blades' clusters [0, kGrassMaxClusters), then the far cards.
        defaultBuffer(g->clusters, nullptr, size_t(kGrassMaxClusters + kFarMaxCards) * 32,
                      D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
        defaultBuffer(g->grassArgs, nullptr, 2 * sizeof(D3D12_DRAW_ARGUMENTS), D3D12_RESOURCE_STATE_UNORDERED_ACCESS,
                      D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
        const D3D12_DRAW_ARGUMENTS reset[2] = {{kGrassBlades * kGrassVertsPerBlade, 0, 0, 0}, {kFarCardVerts, 0, 0, 0}};
        g->argsReset = MakeBuffer(d, D3D12_HEAP_TYPE_UPLOAD, sizeof(reset), D3D12_RESOURCE_STATE_GENERIC_READ);
        void* p = nullptr;
        D3D12_RANGE none = {0, 0};
        CHECK_HR(g->argsReset->Map(0, &none, &p));
        std::memcpy(p, reset, sizeof(reset));
        g->argsReset->Unmap(0, nullptr);
    }
    g->vbView = {g->vb->GetGPUVirtualAddress(), static_cast<UINT>(size_t(veg.vertexCount) * sizeof(Vertex)), sizeof(Vertex)};
    g->ibView = {g->ib->GetGPUVirtualAddress(), static_cast<UINT>(localIdx.size() * 4), DXGI_FORMAT_R32_UINT};

    // Texture array: the layers out of the scene atlas (exactly the texels the ray-traced shadow
    // test reads), full mip chains.
    UINT aw = 0, ah = 0;
    const std::vector<uint8_t>* atlas = scene.Atlas(aw, ah);
    const UINT L = static_cast<UINT>(veg.layerTexBase.size()), S = veg.layerSize;
    uint32_t mips = 1;
    std::vector<std::vector<uint8_t>> levels;
    VegetationLayers(veg, atlas, aw, ah, levels, mips);
    g->texArray = MakeTextureArray(d, S, L, mips, L"VegetationLayers");

    const double geometry = timer.Lap();
    // Impostors (feat/grass-far): baked from the LOD1 meshes, then mip chains (coverage kept).
    ImpostorAtlas imp;
    std::vector<std::vector<uint8_t>> impColorLevels, impNormalLevels;
    uint32_t impMips = 1;
    while ((kImpostorSize >> impMips) >= 1 && impMips < 16) ++impMips;
    if (BakeImpostors(veg, vertices, indices, levels, S, mips, imp))
    {
        const UINT layers = imp.prototypes * imp.views;
        const size_t layerBytes = size_t(kImpostorSize) * kImpostorSize * 4;
        impColorLevels.resize(size_t(layers) * impMips);
        impNormalLevels.resize(size_t(layers) * impMips);
        for (UINT l = 0; l < layers; ++l)
        {
            std::vector<uint8_t>& c0 = impColorLevels[size_t(l) * impMips];
            std::vector<uint8_t>& n0 = impNormalLevels[size_t(l) * impMips];
            c0.assign(imp.color.begin() + l * layerBytes, imp.color.begin() + (l + 1) * layerBytes);
            n0.assign(imp.normal.begin() + l * layerBytes, imp.normal.begin() + (l + 1) * layerBytes);
            const float cov0 = CoverageOf(c0);
            for (uint32_t m = 1; m < impMips; ++m)
            {
                const uint32_t sz = std::max(1u, kImpostorSize >> (m - 1));
                DownsampleRgba(impColorLevels[size_t(l) * impMips + m - 1], sz, impColorLevels[size_t(l) * impMips + m], true,
                               cov0);
                DownsampleRgba(impNormalLevels[size_t(l) * impMips + m - 1], sz, impNormalLevels[size_t(l) * impMips + m],
                               false, 0.0f);
            }
        }
        g->impColor = MakeTextureArray(d, kImpostorSize, layers, impMips, L"VegetationImpostorColour");
        g->impNormal = MakeTextureArray(d, kImpostorSize, layers, impMips, L"VegetationImpostorNormal");
        g->impostors = true;
        double cov = 0.0;
        for (float c : imp.coverage) cov += c;
        LogInfo("Vegetation impostors: %u prototypes x %u views of %u^2, baked in %.0f ms, mean coverage %.2f, %.1f MB",
                imp.prototypes, imp.views, kImpostorSize, imp.milliseconds, imp.prototypes ? cov / imp.prototypes : 0.0,
                2.0 * layers * layerBytes * 4.0 / 3.0 / 1048576.0);
    }
    const double impostors = timer.Lap();

    {
        // One command list: buffers, the arrays' subresources, then the transitions.
        std::vector<ArrayUpload> arrays = {{g->texArray.Get(), L, mips, S, &levels}};
        if (g->impostors)
        {
            const UINT layers = imp.prototypes * imp.views;
            arrays.push_back({g->impColor.Get(), layers, impMips, kImpostorSize, &impColorLevels});
            arrays.push_back({g->impNormal.Get(), layers, impMips, kImpostorSize, &impNormalLevels});
        }
        struct Footprints
        {
            std::vector<D3D12_PLACED_SUBRESOURCE_FOOTPRINT> fp;
            UINT64 bytes = 0, base = 0;
        };
        std::vector<Footprints> fps(arrays.size());
        UINT64 texBytes = 0;
        for (size_t a = 0; a < arrays.size(); ++a)
        {
            const D3D12_RESOURCE_DESC td = arrays[a].res->GetDesc();
            const UINT subs = arrays[a].layers * arrays[a].mips;
            fps[a].fp.resize(subs);
            std::vector<UINT> rows(subs);
            std::vector<UINT64> rowBytes(subs);
            d->GetCopyableFootprints(&td, 0, subs, 0, fps[a].fp.data(), rows.data(), rowBytes.data(), &fps[a].bytes);
            fps[a].base = texBytes;
            texBytes += (fps[a].bytes + D3D12_TEXTURE_DATA_PLACEMENT_ALIGNMENT - 1) &
                        ~UINT64(D3D12_TEXTURE_DATA_PLACEMENT_ALIGNMENT - 1);
        }
        UINT64 bufBytes = 0;
        for (const Upload& u : uploads) bufBytes += (u.size + 255) & ~UINT64(255);
        ComPtr<ID3D12Resource> staging = MakeBuffer(d, D3D12_HEAP_TYPE_UPLOAD, texBytes + bufBytes,
                                                    D3D12_RESOURCE_STATE_GENERIC_READ);
        uint8_t* mapped = nullptr;
        D3D12_RANGE none = {0, 0};
        CHECK_HR(staging->Map(0, &none, reinterpret_cast<void**>(&mapped)));
        for (size_t a = 0; a < arrays.size(); ++a)
        {
            const ArrayUpload& au = arrays[a];
            for (UINT s = 0; s < au.layers * au.mips; ++s)
            {
                const UINT m = s % au.mips, l = s / au.mips;
                const UINT w = std::max(1u, au.size >> m);
                const std::vector<uint8_t>& src = (*au.levels)[size_t(l) * au.mips + m];
                fps[a].fp[s].Offset += fps[a].base;
                for (UINT y = 0; y < w; ++y)
                    std::memcpy(mapped + fps[a].fp[s].Offset + size_t(y) * fps[a].fp[s].Footprint.RowPitch,
                                src.data() + size_t(y) * w * 4, size_t(w) * 4);
            }
        }
        UINT64 off = texBytes;
        std::vector<UINT64> offsets;
        for (const Upload& u : uploads)
        {
            offsets.push_back(off);
            std::memcpy(mapped + off, u.src, u.size);
            off += (u.size + 255) & ~UINT64(255);
        }
        staging->Unmap(0, nullptr);
        ComPtr<ID3D12CommandAllocator> alloc;
        ComPtr<ID3D12GraphicsCommandList> list;
        CHECK_HR(d->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
        CHECK_HR(d->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr, IID_PPV_ARGS(&list)));
        std::vector<D3D12_RESOURCE_BARRIER> barriers;
        for (size_t a = 0; a < arrays.size(); ++a)
        {
            for (UINT s = 0; s < arrays[a].layers * arrays[a].mips; ++s)
            {
                D3D12_TEXTURE_COPY_LOCATION dst = {};
                dst.pResource = arrays[a].res;
                dst.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
                dst.SubresourceIndex = s;
                D3D12_TEXTURE_COPY_LOCATION src = {};
                src.pResource = staging.Get();
                src.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
                src.PlacedFootprint = fps[a].fp[s];
                list->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
            }
            barriers.push_back(TransitionBarrier(arrays[a].res, D3D12_RESOURCE_STATE_COPY_DEST,
                                                 D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE));
        }
        for (size_t k = 0; k < uploads.size(); ++k)
        {
            list->CopyBufferRegion(uploads[k].dst, 0, staging.Get(), offsets[k], uploads[k].size);
            barriers.push_back(TransitionBarrier(uploads[k].dst, D3D12_RESOURCE_STATE_COPY_DEST, uploads[k].state));
        }
        list->ResourceBarrier(static_cast<UINT>(barriers.size()), barriers.data());
        CHECK_HR(list->Close());
        ID3D12CommandList* lists[] = {list.Get()};
        dev_->Queue()->ExecuteCommandLists(1, lists);
        dev_->WaitIdle();
    }

    // Descriptor heap: 0 texture array, 1 atlas, 2 / 3 impostor colour / normal (null views
    // without impostors: the table is complete either way).
    {
        D3D12_DESCRIPTOR_HEAP_DESC hd = {};
        hd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV;
        hd.NumDescriptors = 4;
        hd.Flags = D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE;
        CHECK_HR(d->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&g->heap)));
        D3D12_CPU_DESCRIPTOR_HANDLE h = g->heap->GetCPUDescriptorHandleForHeapStart();
        D3D12_SHADER_RESOURCE_VIEW_DESC sv = {};
        sv.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        sv.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2DARRAY;
        sv.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
        sv.Texture2DArray.MipLevels = mips;
        sv.Texture2DArray.ArraySize = L;
        d->CreateShaderResourceView(g->texArray.Get(), &sv, h);
        h.ptr += srvStride_;
        // Slot 1 is filled by BindVegetationAtlas after the world texture upload.
        D3D12_SHADER_RESOURCE_VIEW_DESC iv = sv;
        iv.Texture2DArray.MipLevels = impMips;
        iv.Texture2DArray.ArraySize = g->impostors ? imp.prototypes * imp.views : 1;
        h.ptr += srvStride_;
        d->CreateShaderResourceView(g->impostors ? g->impColor.Get() : nullptr, &iv, h);
        h.ptr += srvStride_;
        d->CreateShaderResourceView(g->impostors ? g->impNormal.Get() : nullptr, &iv, h);
    }

    // Per-frame buffers.
    g->cb = MakeBuffer(d, D3D12_HEAP_TYPE_UPLOAD, kVegCbStride * Device::kFramesInFlight, D3D12_RESOURCE_STATE_GENERIC_READ);
    {
        D3D12_RANGE none = {0, 0};
        CHECK_HR(g->cb->Map(0, &none, reinterpret_cast<void**>(&g->cbMapped)));
    }
    for (UINT i = 0; i < Device::kFramesInFlight; ++i)
    {
        if (!g->grass) break;
        g->tiles[i] = MakeBuffer(d, D3D12_HEAP_TYPE_UPLOAD, size_t(kGrassMaxTiles + kFarMaxTiles) * sizeof(GrassTile),
                                 D3D12_RESOURCE_STATE_GENERIC_READ);
        D3D12_RANGE none = {0, 0};
        CHECK_HR(g->tiles[i]->Map(0, &none, reinterpret_cast<void**>(&g->tilesMapped[i])));
    }

    uint64_t uniq0 = 0, uniq1 = 0;
    for (const VegetationPrototype& p : veg.prototypes)
    {
        uniq0 += p.lod0Count / 3;
        uniq1 += p.lod1Count / 3;
    }
    LogInfo("Vegetation: %zu prototypes (%llu / %llu triangles LOD0 / LOD1), %zu plants, %u layers x %u mips; "
            "grass %s (%zu triangles, %.0f m2, %zu tiles, %zu far tiles, %u ground triangles)",
            veg.prototypes.size(), (unsigned long long)uniq0, (unsigned long long)uniq1, veg.instances.size(), L, mips,
            g->grass ? "on" : "off", g->field.Triangles().size(), g->field.Area(), g->field.TileCount(),
            g->field.FarTileCount(), g->groundCount);
    veg_ = g;
    if (logTimings)
        LogInfo("[renderer-init] vegetation ms: wait=%.3f pipelines=%.3f geometry-layers=%.3f impostors=%.3f upload-buffers=%.3f",
                wait, pipelines, geometry, impostors, timer.Lap());
}

void Renderer::BindVegetationAtlas()
{
    auto h = veg_->heap->GetCPUDescriptorHandleForHeapStart();
    h.ptr += srvStride_;
    D3D12_SHADER_RESOURCE_VIEW_DESC av = {};
    av.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    av.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2D;
    av.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    av.Texture2D.MipLevels = 1;
    dev_->Get()->CreateShaderResourceView(atlas_.Get(), &av, h);
}

void Renderer::CreateVegetationRaytracing()
{
    const auto& g = veg_;
    const auto& veg = *g->data;
    // ---- Ray tracing: one BLAS per prototype (LOD1, the shadow proxy), TLAS room for every plant.
    // Every plant stays in the TLAS whatever its raster LOD (LOD0, LOD1, impostor, fading out):
    // shadows never change with the fades.
    ID3D12Device5* d5 = dev_->Get5();
    ComPtr<ID3D12CommandAllocator> alloc;
    ComPtr<ID3D12GraphicsCommandList4> list;
    CHECK_HR(d5->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
    CHECK_HR(d5->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr, IID_PPV_ARGS(&list)));
    std::vector<ComPtr<ID3D12Resource>> scratch;
    UINT64 bytes = 0;
    for (const VegetationPrototype& p : veg.prototypes)
    {
        D3D12_RAYTRACING_GEOMETRY_DESC geo = {};
        geo.Type = D3D12_RAYTRACING_GEOMETRY_TYPE_TRIANGLES;
        geo.Flags = D3D12_RAYTRACING_GEOMETRY_FLAG_NONE; // non-opaque: leaves are alpha-tested
        geo.Triangles.VertexBuffer.StartAddress = vbView_.BufferLocation;
        geo.Triangles.VertexBuffer.StrideInBytes = sizeof(Vertex);
        geo.Triangles.VertexFormat = DXGI_FORMAT_R32G32B32_FLOAT;
        geo.Triangles.VertexCount = vbView_.SizeInBytes / sizeof(Vertex);
        // Main index buffer: InstanceID = first triangle lets Scene.hlsl find the vertices.
        geo.Triangles.IndexBuffer = ibView_.BufferLocation + UINT64(p.lod1Start) * 4;
        geo.Triangles.IndexCount = p.lod1Count;
        geo.Triangles.IndexFormat = DXGI_FORMAT_R32_UINT;
        D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_INPUTS in = {};
        in.Type = D3D12_RAYTRACING_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL;
        in.Flags = D3D12_RAYTRACING_ACCELERATION_STRUCTURE_BUILD_FLAG_PREFER_FAST_TRACE;
        in.NumDescs = 1;
        in.DescsLayout = D3D12_ELEMENTS_LAYOUT_ARRAY;
        in.pGeometryDescs = &geo;
        D3D12_RAYTRACING_ACCELERATION_STRUCTURE_PREBUILD_INFO info = {};
        d5->GetRaytracingAccelerationStructurePrebuildInfo(&in, &info);
        ComPtr<ID3D12Resource> result =
            MakeBuffer(d5, D3D12_HEAP_TYPE_DEFAULT, info.ResultDataMaxSizeInBytes,
                       D3D12_RESOURCE_STATE_RAYTRACING_ACCELERATION_STRUCTURE, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
        // Scratch: created in COMMON (buffers ignore other initial states), promoted by the build.
        ComPtr<ID3D12Resource> tmp = MakeBuffer(d5, D3D12_HEAP_TYPE_DEFAULT, info.ScratchDataSizeInBytes,
                                                D3D12_RESOURCE_STATE_COMMON, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
        D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC desc = {};
        desc.Inputs = in;
        desc.DestAccelerationStructureData = result->GetGPUVirtualAddress();
        desc.ScratchAccelerationStructureData = tmp->GetGPUVirtualAddress();
        list->BuildRaytracingAccelerationStructure(&desc, 0, nullptr);
        g->blasAddr.push_back(result->GetGPUVirtualAddress());
        g->blas.push_back(result);
        scratch.push_back(tmp);
        bytes += info.ResultDataMaxSizeInBytes;
    }
    D3D12_RESOURCE_BARRIER b = {};
    b.Type = D3D12_RESOURCE_BARRIER_TYPE_UAV;
    list->ResourceBarrier(1, &b);
    CHECK_HR(list->Close());
    ID3D12CommandList* lists[] = {list.Get()};
    dev_->Queue()->ExecuteCommandLists(1, lists);
    dev_->WaitIdle();

    // TLAS buffers again, with room for the plants after the scene's draws.
    g->tlasExtra = static_cast<UINT>(veg.instances.size());
    D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_INPUTS top = {};
    top.Type = D3D12_RAYTRACING_ACCELERATION_STRUCTURE_TYPE_TOP_LEVEL;
    top.Flags = D3D12_RAYTRACING_ACCELERATION_STRUCTURE_BUILD_FLAG_PREFER_FAST_BUILD;
    top.NumDescs = maxInstances_ + g->tlasExtra;
    top.DescsLayout = D3D12_ELEMENTS_LAYOUT_ARRAY;
    D3D12_RAYTRACING_ACCELERATION_STRUCTURE_PREBUILD_INFO topInfo = {};
    d5->GetRaytracingAccelerationStructurePrebuildInfo(&top, &topInfo);
    for (UINT i = 0; i < Device::kFramesInFlight; ++i)
    {
        if (instances_[i] && instancesMapped_[i]) instances_[i]->Unmap(0, nullptr);
        instancesMapped_[i] = nullptr;
        tlas_[i] = MakeBuffer(d5, D3D12_HEAP_TYPE_DEFAULT, topInfo.ResultDataMaxSizeInBytes,
                              D3D12_RESOURCE_STATE_RAYTRACING_ACCELERATION_STRUCTURE,
                              D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
        tlasScratch_[i] = MakeBuffer(d5, D3D12_HEAP_TYPE_DEFAULT, topInfo.ScratchDataSizeInBytes,
                                     D3D12_RESOURCE_STATE_COMMON, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
        instances_[i] = MakeBuffer(d5, D3D12_HEAP_TYPE_UPLOAD,
                                   sizeof(D3D12_RAYTRACING_INSTANCE_DESC) * (maxInstances_ + g->tlasExtra),
                                   D3D12_RESOURCE_STATE_GENERIC_READ);
        D3D12_RANGE none = {0, 0};
        CHECK_HR(instances_[i]->Map(0, &none, reinterpret_cast<void**>(&instancesMapped_[i])));
    }
    LogInfo("Vegetation ray tracing: %zu BLAS (LOD1, %.1f MB), TLAS for %u + %u instances", g->blas.size(),
            bytes / 1048576.0, maxInstances_, g->tlasExtra);
}

void Renderer::ReleaseVegetation()
{
    if (!veg_) return;
    if (veg_->cb && veg_->cbMapped) veg_->cb->Unmap(0, nullptr);
    for (UINT i = 0; i < Device::kFramesInFlight; ++i)
    {
        if (veg_->records[i] && veg_->recordsMapped[i]) veg_->records[i]->Unmap(0, nullptr);
        if (veg_->tiles[i] && veg_->tilesMapped[i]) veg_->tiles[i]->Unmap(0, nullptr);
    }
    veg_.reset();
}

UINT Renderer::AppendVegetationTlas(D3D12_RAYTRACING_INSTANCE_DESC* inst, UINT n)
{
    if (!veg_ || !vegetationEnabled || veg_->blasAddr.empty()) return n;
    const VegetationData& v = *veg_->data;
    for (const VegetationInstance& in : v.instances)
    {
        if (n >= maxInstances_ + veg_->tlasExtra) break;
        const VegetationPrototype& p = v.prototypes[in.proto];
        D3D12_RAYTRACING_INSTANCE_DESC d = {};
        // world = p * scale rotated about y + pos (column-vector 3x4 for DXR).
        const float c = in.cosYaw * in.scale, s = in.sinYaw * in.scale;
        d.Transform[0][0] = c;
        d.Transform[0][2] = -s;
        d.Transform[0][3] = in.pos.x;
        d.Transform[1][1] = in.scale;
        d.Transform[1][3] = in.pos.y;
        d.Transform[2][0] = s;
        d.Transform[2][2] = c;
        d.Transform[2][3] = in.pos.z;
        d.InstanceID = p.lod1Start / 3; // first triangle in the main index buffer (CandidateCoverage)
        d.InstanceMask = 0xFF;
        d.Flags = D3D12_RAYTRACING_INSTANCE_FLAG_TRIANGLE_CULL_DISABLE;
        d.AccelerationStructure = veg_->blasAddr[in.proto];
        inst[n++] = d;
    }
    return n;
}

void Renderer::RenderVegetation(const IScene& scene, ID3D12GraphicsCommandList* cmd, UINT slot,
                                D3D12_GPU_VIRTUAL_ADDRESS frameCb, const XMMATRIX& viewProj, bool rtActive, float time,
                                bool preparing)
{
    if (!veg_) return;
    VegetationGpu& g = *veg_;
    const bool trees = vegetationEnabled;
    const bool grass = grassEnabled && g.grass;
    const float prevTime = g.first ? time : g.prevTime;
    const WindParams& prevWind = g.first ? wind : g.prevWind;
    if (!trees && !grass)
    {
        if (preparing) return;
        g.first = false;
        g.prevTime = time;
        g.prevWind = wind;
        g.lodState.valid = false; // settle again when they come back
        return;
    }
    ID3D12Device* d = dev_->Get();
    XMFLOAT4X4 vp;
    XMStoreFloat4x4(&vp, viewProj);
    const XMFLOAT3 eye = scene.Camera().eye;
    const float distScale = GrassDistanceScale(vp, float(renderH_));
    if (!preparing) ++g.frames;

    // Constants: wind now and in the previous frame (motion vectors), grass parameters.
    auto norm2 = [](XMFLOAT2 v) {
        const float l = std::sqrt(v.x * v.x + v.y * v.y);
        return l > 1e-6f ? XMFLOAT2(v.x / l, v.y / l) : XMFLOAT2(1.0f, 0.0f);
    };
    VegetationConstants vc = {};
    vc.windDir = norm2(wind.dir);
    vc.windStrength = std::max(0.0f, wind.strength);
    vc.windGust = std::clamp(wind.gust, 0.0f, 1.0f);
    vc.prevWindDir = norm2(prevWind.dir);
    vc.prevWindStrength = std::max(0.0f, prevWind.strength);
    vc.prevWindGust = std::clamp(prevWind.gust, 0.0f, 1.0f);
    vc.time = time;
    vc.prevTime = prevTime;
    vc.grassCell = kGrassCell;
    vc.grassFull = kGrassFullDistance;
    vc.grassMax = kGrassMaxDistance;
    vc.grassMaxClusters = float(kGrassMaxClusters);
    vc.grassBlades = float(kGrassBlades);
    vc.grassFalloff = kGrassFalloff;
    vc.grassDistScale = distScale;
    // Temporal dither only where a temporal filter (DLAA / DLSS) resolves it into a fade.
    vc.ditherFrame = (vegFades && dlssActive_) ? float(g.frames % 4096) : 0.0f;
    vc.farCell = kFarGrassCell;
    vc.farMaxCards = float(kFarMaxCards);
    vc.farStart = kFarGrassStart;
    vc.farFull = kFarGrassFull;
    vc.farEnd = kFarGrassEnd;
    vc.farArea = kFarGrassArea;
    vc.groundStrength = grassGround ? 1.0f : 0.0f;
    vc.viewDistance = viewDistance_;
    std::memcpy(g.cbMapped + slot * kVegCbStride, &vc, sizeof(vc));
    const D3D12_GPU_VIRTUAL_ADDRESS vegCb = g.cb->GetGPUVirtualAddress() + slot * kVegCbStride;
    const bool rt = rtActive && g.treePsoRT && g.grassCsPsoRT;
    const D3D12_GPU_VIRTUAL_ADDRESS tlas = rt ? tlas_[slot]->GetGPUVirtualAddress() : vbView_.BufferLocation;

    ID3D12DescriptorHeap* heaps[] = {g.heap.Get()};
    cmd->SetDescriptorHeaps(1, heaps);
    const D3D12_GPU_DESCRIPTOR_HANDLE table = g.heap->GetGPUDescriptorHandleForHeapStart();

    // ---- Grass: compute passes (blades near, cards far) -------------------------------------
    // Buffer states: buffers decay to COMMON after every ExecuteCommandLists, so each frame starts
    // from COMMON: the copy promotes the arguments to COPY_DEST, the dispatch promotes the
    // clusters to UNORDERED_ACCESS; only the transitions inside the frame are explicit.
    UINT tileCount = 0, farCount = 0;
    if (grass)
    {
        g.field.Select(eye, vp, g.tileList, kGrassMaxTiles, distScale);
        EnvTrampleTiles(scene, g.tileList); // trample block of each tile (or none), RendererEnvDamage.cpp
        tileCount = static_cast<UINT>(g.tileList.size());
        if (grassFar)
        {
            // Effective band [start - 2, end] in metres (the cards fade in from kFarGrassStart).
            g.field.SelectFar(eye, vp, (kFarGrassStart - 2.0f) / distScale, kFarGrassEnd / distScale, g.farTileList,
                              kFarMaxTiles);
            EnvTrampleFarTiles(scene, g.farTileList); // trampled quadrants (RendererEnvDamage.cpp)
            farCount = static_cast<UINT>(g.farTileList.size());
        }
    }
    if (tileCount + farCount)
    {
        std::memcpy(g.tilesMapped[slot], g.tileList.data(), g.tileList.size() * sizeof(GrassTile));
        std::memcpy(g.tilesMapped[slot] + size_t(tileCount) * sizeof(GrassTile), g.farTileList.data(),
                    g.farTileList.size() * sizeof(GrassTile));
        cmd->CopyBufferRegion(g.grassArgs.Get(), 0, g.argsReset.Get(), 0, 2 * sizeof(D3D12_DRAW_ARGUMENTS));
        D3D12_RESOURCE_BARRIER b1 = TransitionBarrier(g.grassArgs.Get(), D3D12_RESOURCE_STATE_COPY_DEST,
                                                      D3D12_RESOURCE_STATE_UNORDERED_ACCESS);
        cmd->ResourceBarrier(1, &b1);
        cmd->SetComputeRootSignature(g.grassCsRs.Get());
        cmd->SetComputeRootConstantBufferView(0, frameCb);
        cmd->SetComputeRootConstantBufferView(1, vegCb);
        cmd->SetComputeRootShaderResourceView(3, g.tiles[slot]->GetGPUVirtualAddress());
        cmd->SetComputeRootShaderResourceView(4, g.grassTris->GetGPUVirtualAddress());
        cmd->SetComputeRootDescriptorTable(5, table);
        cmd->SetComputeRootShaderResourceView(6, tlas);
        cmd->SetComputeRootShaderResourceView(7, ibView_.BufferLocation);
        cmd->SetComputeRootShaderResourceView(8, vbView_.BufferLocation);
        cmd->SetComputeRootUnorderedAccessView(9, g.clusters->GetGPUVirtualAddress());
        cmd->SetComputeRootUnorderedAccessView(10, g.grassArgs->GetGPUVirtualAddress());
        // Trampled grass (environment damage); any valid buffer when there is none (no tile refers
        // to a block then).
        const D3D12_GPU_VIRTUAL_ADDRESS trample = EnvTrampleBuffer(scene, slot);
        cmd->SetComputeRootShaderResourceView(11, trample ? trample : g.tiles[slot]->GetGPUVirtualAddress());
        if (tileCount)
        {
            const DrawConstants dc = {0, 0, 0.0f, tileCount, {}, 0.0f};
            cmd->SetComputeRoot32BitConstants(2, 8, &dc, 0);
            cmd->SetPipelineState(rt ? g.grassCsPsoRT.Get() : g.grassCsPso.Get());
            cmd->Dispatch(tileCount, 1, 1);
        }
        if (farCount)
        {
            // Writes another range of the clusters and another counter: no barrier between.
            const DrawConstants dc = {tileCount, 0, 0.0f, farCount, {}, 0.0f};
            cmd->SetComputeRoot32BitConstants(2, 8, &dc, 0);
            cmd->SetPipelineState(rt && g.farCsPsoRT ? g.farCsPsoRT.Get() : g.farCsPso.Get());
            cmd->Dispatch(farCount, 1, 1);
        }
        D3D12_RESOURCE_BARRIER b2[2] = {
            TransitionBarrier(g.grassArgs.Get(), D3D12_RESOURCE_STATE_UNORDERED_ACCESS,
                              D3D12_RESOURCE_STATE_INDIRECT_ARGUMENT),
            TransitionBarrier(g.clusters.Get(), D3D12_RESOURCE_STATE_UNORDERED_ACCESS,
                              D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE)};
        cmd->ResourceBarrier(2, b2); // also orders the dispatches' writes before the draws
    }

    // ---- Grass ground: shades the grass terrain the scene just drew (before anything covers it)
    const bool ground = grass && grassGround && g.groundCount > 0;
    if (ground || tileCount + farCount)
    {
        cmd->SetGraphicsRootSignature(g.grassRs.Get());
        cmd->SetGraphicsRootConstantBufferView(0, frameCb);
        cmd->SetGraphicsRootConstantBufferView(1, vegCb);
        const DrawConstants dc = {0, 0, 0.0f, tileCount, {}, 0.0f};
        cmd->SetGraphicsRoot32BitConstants(2, 8, &dc, 0);
        cmd->SetGraphicsRootShaderResourceView(3, g.clusters ? g.clusters->GetGPUVirtualAddress() : vbView_.BufferLocation);
        cmd->SetGraphicsRootShaderResourceView(4, ibView_.BufferLocation);
        cmd->SetGraphicsRootShaderResourceView(5, vbView_.BufferLocation);
        cmd->SetGraphicsRootShaderResourceView(6, g.groundTris ? g.groundTris->GetGPUVirtualAddress() : vbView_.BufferLocation);
        cmd->SetGraphicsRootConstantBufferView(7, lightCb_->GetGPUVirtualAddress() + slot * kLightCbStride); // b2: fog banks
        cmd->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        if (ground)
        {
            cmd->SetPipelineState(g.groundPso.Get());
            cmd->DrawInstanced(g.groundCount * 3, 1, 0, 0);
        }
    }

    // ---- Trees: instanced per prototype and LOD (LOD0, LOD1 meshes, impostor quads) ----------
    if (trees)
    {
        VegetationSelectParams sp;
        sp.dt = std::clamp(time - prevTime, 0.0f, 0.25f);
        sp.impostors = vegImpostors && g.impostors;
        sp.drawDistance = VegetationDrawDistance(scene.FogDensity(), kVegFarZ);
        if (hasEnv_) sp.drawDistance = VegetationDrawDistance(env_.fogDensity, kVegFarZ);
        sp.legacyBand = !vegFades; // the A/B: feat/vegetation's 12 m fixed-dither band
        SelectVegetation(*g.data, eye, vp, g.list, vegFades && !preparing ? &g.lodState : nullptr, sp);
        const size_t need = std::max<size_t>(g.list.records.size(), 1) * sizeof(VegetationDrawRecord);
        if (need > g.recordsCap[slot])
        {
            if (g.records[slot] && g.recordsMapped[slot]) g.records[slot]->Unmap(0, nullptr);
            g.recordsCap[slot] = std::max<size_t>(need * 2, 4096);
            g.records[slot] = MakeBuffer(d, D3D12_HEAP_TYPE_UPLOAD, g.recordsCap[slot], D3D12_RESOURCE_STATE_GENERIC_READ);
            D3D12_RANGE none = {0, 0};
            CHECK_HR(g.records[slot]->Map(0, &none, reinterpret_cast<void**>(&g.recordsMapped[slot])));
        }
        if (!g.list.records.empty())
        {
            std::memcpy(g.recordsMapped[slot], g.list.records.data(), g.list.records.size() * sizeof(VegetationDrawRecord));
            cmd->SetGraphicsRootSignature(g.treeRs.Get());
            cmd->SetGraphicsRootConstantBufferView(0, frameCb);
            cmd->SetGraphicsRootConstantBufferView(1, vegCb);
            cmd->SetGraphicsRootShaderResourceView(3, g.instances->GetGPUVirtualAddress());
            cmd->SetGraphicsRootShaderResourceView(4, g.wind->GetGPUVirtualAddress());
            cmd->SetGraphicsRootShaderResourceView(5, g.records[slot]->GetGPUVirtualAddress());
            cmd->SetGraphicsRootDescriptorTable(6, table);
            cmd->SetGraphicsRootShaderResourceView(7, tlas);
            cmd->SetGraphicsRootShaderResourceView(8, ibView_.BufferLocation);
            cmd->SetGraphicsRootShaderResourceView(9, vbView_.BufferLocation);
            cmd->SetGraphicsRootConstantBufferView(10, lightCb_->GetGPUVirtualAddress() + slot * kLightCbStride); // b2
            cmd->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
            ID3D12PipelineState* bound = nullptr;
            for (const VegetationDrawList::Range& r : g.list.ranges)
            {
                const VegetationPrototype& pr = g.data->prototypes[r.proto];
                const DrawConstants dc = {r.first, r.lod | (r.proto << 4), pr.height, 0, pr.centre, pr.radius};
                if (r.lod == 2)
                {
                    ID3D12PipelineState* pso = rt && g.impPsoRT ? g.impPsoRT.Get() : g.impPso.Get();
                    if (pso != bound) cmd->SetPipelineState(bound = pso);
                    cmd->SetGraphicsRoot32BitConstants(2, 8, &dc, 0);
                    cmd->DrawInstanced(6, r.count, 0, 0);
                    continue;
                }
                const VegetationGpu::Lod& lod = g.lods[r.proto * 2 + r.lod];
                if (lod.count == 0) continue;
                ID3D12PipelineState* pso = rt ? g.treePsoRT.Get() : g.treePso.Get();
                if (pso != bound)
                {
                    cmd->SetPipelineState(bound = pso);
                    cmd->IASetVertexBuffers(0, 1, &g.vbView);
                    cmd->IASetIndexBuffer(&g.ibView);
                }
                cmd->SetGraphicsRoot32BitConstants(2, 8, &dc, 0);
                cmd->DrawIndexedInstanced(lod.count, r.count, lod.start, 0, 0);
            }
        }
    }

    // ---- Grass: blades from the clusters, then the far cards (indirect; front to back) ------
    if (tileCount + farCount)
    {
        cmd->SetGraphicsRootSignature(g.grassRs.Get());
        cmd->SetGraphicsRootConstantBufferView(0, frameCb);
        cmd->SetGraphicsRootConstantBufferView(1, vegCb);
        const DrawConstants dc = {0, 0, 0.0f, tileCount, {}, 0.0f};
        cmd->SetGraphicsRoot32BitConstants(2, 8, &dc, 0);
        cmd->SetGraphicsRootShaderResourceView(3, g.clusters->GetGPUVirtualAddress());
        cmd->SetGraphicsRootShaderResourceView(4, ibView_.BufferLocation);
        cmd->SetGraphicsRootShaderResourceView(5, vbView_.BufferLocation);
        cmd->SetGraphicsRootShaderResourceView(6, g.groundTris->GetGPUVirtualAddress());
        cmd->SetGraphicsRootConstantBufferView(7, lightCb_->GetGPUVirtualAddress() + slot * kLightCbStride); // b2
        cmd->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        if (tileCount)
        {
            cmd->SetPipelineState(g.grassPso.Get());
            cmd->ExecuteIndirect(g.grassCmdSig.Get(), 1, g.grassArgs.Get(), 0, nullptr, 0);
        }
        if (farCount)
        {
            cmd->SetPipelineState(g.farPso.Get());
            cmd->ExecuteIndirect(g.grassCmdSig.Get(), 1, g.grassArgs.Get(), sizeof(D3D12_DRAW_ARGUMENTS), nullptr, 0);
        }
    }

    // Back to the renderer's heap and the scene root signature: the sky is drawn next (b0, b2,
    // t0), the root views as Render() binds them.
    ID3D12DescriptorHeap* mainHeaps[] = {srvHeap_.Get()};
    cmd->SetDescriptorHeaps(1, mainHeaps);
    cmd->SetGraphicsRootSignature(sceneRootSig_.Get());
    cmd->SetGraphicsRootConstantBufferView(0, frameCb);
    // b2: car lamps (LightCB, feat/lighting-weather): the sky's lamp scatter reads it.
    cmd->SetGraphicsRootConstantBufferView(6, lightCb_->GetGPUVirtualAddress() + slot * kLightCbStride);
    D3D12_GPU_DESCRIPTOR_HANDLE atlasGpu = srvHeap_->GetGPUDescriptorHandleForHeapStart();
    atlasGpu.ptr += static_cast<UINT64>(kAtlasSrvSlot) * srvStride_;
    cmd->SetGraphicsRootDescriptorTable(2, atlasGpu);
    cmd->SetGraphicsRootShaderResourceView(3, rtActive ? tlas_[slot]->GetGPUVirtualAddress() : vbView_.BufferLocation);
    cmd->SetGraphicsRootShaderResourceView(4, ibView_.BufferLocation);
    cmd->SetGraphicsRootShaderResourceView(5, vbView_.BufferLocation);
    cmd->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    if (preparing) return;
    g.first = false;
    g.prevTime = time;
    g.prevWind = wind;
    if ((g.frames % 600) == 1 && verboseVegetation)
        LogInfo("Vegetation frame: %u plants visible, %u at LOD0, %u impostors, %u fading, %llu tree triangles, "
                "%u grass tiles, %u far tiles, distance scale %.2f",
                g.list.visible, g.list.lod0, g.list.impostors, g.list.fading, (unsigned long long)g.list.triangles,
                tileCount, farCount, distScale);
}
