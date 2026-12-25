// Environment damage in the renderer (src/EnvDamage.*, shaders/EnvDamage.hlsl, feat/env-damage):
//  - static buffer edits: the scene writes the wall patch pool and hides original triangles in
//    its vertex / index arrays; the renderer copies the edited ranges into its static buffers (upload
//    heaps, mapped). The scene only rewrites ranges no frame in flight still reads (a patch slot is
//    reused several updates after it was retired; originals disappear a few updates after their
//    patch first drew). The static BLAS keeps the original triangles: their indices now point at a
//    transparent alpha-tested vertex, so ray queries pass through them (CandidateCoverage). The
//    patches are deform instances: per-slot records, a BLAS each (RendererDamage.cpp).
//  - decals: the marks and mud tracks within reach of the camera, in the scene pass after the
//    opaque draws, vegetation, sky and skid marks; scene depth read as a texture (state switched
//    around the pass), colour target 0 with dual-source blending (out = src0 + dst * src1).
//  - trample map: blocks of 8 x 8 grass cells in an upload buffer per frame slot (changed blocks
//    copied), their index in each grass tile (GrassTile::pad) for the grass compute pass (t15).

#include "Renderer.h"

#include "EnvDamage.h"

#include <cmath>
#include <cstring>

#include "EnvDecalPS.h"
#include "EnvDecalVS.h"

using namespace DirectX;

namespace
{
constexpr DXGI_FORMAT kEnvColorFormat = DXGI_FORMAT_R16G16B16A16_FLOAT; // Renderer.cpp kColorFormat
constexpr DXGI_FORMAT kEnvDepthSrvFormat = DXGI_FORMAT_R32_FLOAT;
constexpr D3D12_RESOURCE_STATES kEnvSrvState =
    D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE | D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE;
constexpr float kMarkReach = 260.0f; // m: marks drawn up to here
constexpr float kMudReach = 150.0f;

struct DecalConstants // DecalCB in shaders/EnvDamage.hlsl
{
    XMFLOAT4X4 viewProj;
    XMFLOAT4X4 invViewProj;
    XMFLOAT3 cameraPos;
    float time;
    XMFLOAT3 fogColor;
    float fogDensity;
    XMFLOAT2 jitterClip;
    XMFLOAT2 renderSize;
    float markFade;
    float mudFade;
    float pad[2];
};
static_assert(sizeof(DecalConstants) == 192, "DecalConstants must match DecalCB in EnvDamage.hlsl");

ComPtr<ID3D12Resource> EnvUpload(ID3D12Device* d, size_t size, const wchar_t* name)
{
    ComPtr<ID3D12Resource> buf;
    const D3D12_HEAP_PROPERTIES hp = HeapProps(D3D12_HEAP_TYPE_UPLOAD);
    const D3D12_RESOURCE_DESC rd = BufferDesc(std::max<size_t>(size, 256));
    CHECK_HR(d->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rd, D3D12_RESOURCE_STATE_GENERIC_READ, nullptr,
                                        IID_PPV_ARGS(&buf)));
    if (name) buf->SetName(name);
    return buf;
}
} // namespace

struct Renderer::EnvDamageGpu
{
    struct Ring
    {
        ComPtr<ID3D12Resource> buf;
        uint8_t* mapped = nullptr;
        size_t size = 0;
    };
    ComPtr<ID3D12RootSignature> rootSig;
    ComPtr<ID3D12PipelineState> decalPso;
    ComPtr<ID3D12DescriptorHeap> heap; // per frame slot: scene depth SRV
    UINT srvStride = 0;
    Ring decals[Device::kFramesInFlight], constants[Device::kFramesInFlight];
    std::vector<EnvDecalGpu> visible;
    // The renderer's static buffers (upload heaps), mapped for the edits.
    uint8_t* vbMapped = nullptr;
    uint8_t* ibMapped = nullptr;
    size_t vbBytes = 0, ibBytes = 0;
    uint64_t editsApplied = 0;
    uint64_t rangesCopied = 0, bytesCopied = 0, fullCopies = 0;
    // Trample map per frame slot.
    Ring trample[Device::kFramesInFlight];
    std::vector<uint64_t> trampleUploaded[Device::kFramesInFlight];
    uint64_t frames = 0;
    uint32_t lastVisible = 0;
    bool logged = false;
};

void Renderer::InitEnvDamage(const IScene& scene)
{
    const EnvDamageView* view = scene.EnvDamage();
    if (!view) return;
    ID3D12Device* d = dev_->Get();
    auto g = std::make_shared<EnvDamageGpu>();

    // Root signature: b0 constants, t0 decals (root SRV), t1 depth (table), b2 the scene's LightCB.
    D3D12_DESCRIPTOR_RANGE range = {};
    range.RangeType = D3D12_DESCRIPTOR_RANGE_TYPE_SRV;
    range.NumDescriptors = 1;
    range.BaseShaderRegister = 1;
    D3D12_ROOT_PARAMETER params[4] = {};
    params[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_CBV;
    params[0].Descriptor.ShaderRegister = 0;
    params[0].ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
    params[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_SRV;
    params[1].Descriptor.ShaderRegister = 0;
    params[1].ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
    params[2].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
    params[2].DescriptorTable.NumDescriptorRanges = 1;
    params[2].DescriptorTable.pDescriptorRanges = &range;
    params[2].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    // b2: the scene's LightCB (fog banks and lamp beams in front of the marks, feat/lighting-tuning).
    params[3].ParameterType = D3D12_ROOT_PARAMETER_TYPE_CBV;
    params[3].Descriptor.ShaderRegister = 2;
    params[3].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    D3D12_ROOT_SIGNATURE_DESC rs = {};
    rs.NumParameters = 4;
    rs.pParameters = params;
    ComPtr<ID3DBlob> blob, error;
    if (FAILED(D3D12SerializeRootSignature(&rs, D3D_ROOT_SIGNATURE_VERSION_1, &blob, &error)))
    {
        if (error) LogError("Environment damage root signature: %s", static_cast<const char*>(error->GetBufferPointer()));
        return;
    }
    CHECK_HR(d->CreateRootSignature(0, blob->GetBufferPointer(), blob->GetBufferSize(), IID_PPV_ARGS(&g->rootSig)));

    // Decals: back faces of the box, no depth target, colour target 0 only, dual-source blending.
    D3D12_GRAPHICS_PIPELINE_STATE_DESC pd = {};
    pd.pRootSignature = g->rootSig.Get();
    pd.VS = {g_EnvDecalVS, sizeof(g_EnvDecalVS)};
    pd.PS = {g_EnvDecalPS, sizeof(g_EnvDecalPS)};
    pd.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
    pd.RasterizerState.CullMode = D3D12_CULL_MODE_FRONT;
    pd.RasterizerState.DepthClipEnable = FALSE; // the far side of a box the camera is in stays drawn
    pd.SampleMask = UINT_MAX;
    pd.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
    pd.SampleDesc.Count = 1;
    pd.NumRenderTargets = 1;
    pd.RTVFormats[0] = kEnvColorFormat;
    pd.DSVFormat = DXGI_FORMAT_UNKNOWN;
    pd.DepthStencilState.DepthEnable = FALSE;
    auto& b0 = pd.BlendState.RenderTarget[0];
    b0.BlendEnable = TRUE;
    b0.SrcBlend = D3D12_BLEND_ONE;
    b0.DestBlend = D3D12_BLEND_SRC1_COLOR;
    b0.BlendOp = D3D12_BLEND_OP_ADD;
    b0.SrcBlendAlpha = D3D12_BLEND_ZERO;
    b0.DestBlendAlpha = D3D12_BLEND_ONE;
    b0.BlendOpAlpha = D3D12_BLEND_OP_ADD;
    b0.RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
    CHECK_HR(d->CreateGraphicsPipelineState(&pd, IID_PPV_ARGS(&g->decalPso)));

    g->srvStride = d->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV);
    D3D12_DESCRIPTOR_HEAP_DESC hd = {};
    hd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV;
    hd.NumDescriptors = Device::kFramesInFlight;
    hd.Flags = D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE;
    CHECK_HR(d->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&g->heap)));

    // The static buffers: edits are copied straight into them (streamed course content has none).
    if (!stages_ && vertexBuffer_ && indexBuffer_)
    {
        D3D12_RANGE none = {0, 0};
        CHECK_HR(vertexBuffer_->Map(0, &none, reinterpret_cast<void**>(&g->vbMapped)));
        CHECK_HR(indexBuffer_->Map(0, &none, reinterpret_cast<void**>(&g->ibMapped)));
        g->vbBytes = vbView_.SizeInBytes;
        g->ibBytes = ibView_.SizeInBytes;
    }
    g->editsApplied = view->editSerial; // the buffers were just created from the current arrays
    envDamage_ = g;
    LogInfo("Environment damage: decal pass, static buffer edits (%s), trample map for the grass (%u blocks)",
            g->vbMapped ? "mapped" : "none: streamed content", view->trampleBlocks);
}

void Renderer::ReleaseEnvDamage()
{
    if (!envDamage_) return;
    EnvDamageGpu& g = *envDamage_;
    if (g.vbMapped && vertexBuffer_) vertexBuffer_->Unmap(0, nullptr);
    if (g.ibMapped && indexBuffer_) indexBuffer_->Unmap(0, nullptr);
    for (UINT s = 0; s < Device::kFramesInFlight; ++s)
        for (EnvDamageGpu::Ring* r : {&g.decals[s], &g.constants[s], &g.trample[s]})
            if (r->buf && r->mapped) r->buf->Unmap(0, nullptr);
    if (g.frames > 0)
        LogInfo("Environment damage (renderer): %llu frames, %llu edit ranges copied (%.1f MB), %llu full copies",
                (unsigned long long)g.frames, (unsigned long long)g.rangesCopied, g.bytesCopied / 1048576.0,
                (unsigned long long)g.fullCopies);
    envDamage_.reset();
}

void Renderer::ApplyEnvEdits(const IScene& scene)
{
    if (!envDamage_) return;
    EnvDamageGpu& g = *envDamage_;
    ++g.frames;
    const EnvDamageView* view = scene.EnvDamage();
    if (!view || !view->edits || !g.vbMapped || !g.ibMapped || view->editSerial <= g.editsApplied) return;
    const std::vector<Vertex>& vertices = scene.Vertices();
    const std::vector<uint32_t>& indices = scene.Indices();
    bool vbChanged = false, ibChanged = false;
    auto copy = [&](uint8_t* dst, size_t dstBytes, const void* src, size_t srcBytes, size_t offset, size_t bytes) {
        if (offset >= dstBytes || offset >= srcBytes) return;
        bytes = std::min({bytes, dstBytes - offset, srcBytes - offset});
        std::memcpy(dst + offset, static_cast<const uint8_t*>(src) + offset, bytes);
        if (localVertices_ && bytes)
        {
            const bool indicesChanged = dst == g.ibMapped;
            ID3D12Resource* local = indicesChanged ? localIndices_.Get() : localVertices_.Get();
            ID3D12Resource* upload = indicesChanged ? indexBuffer_.Get() : vertexBuffer_.Get();
            dev_->Cmd()->CopyBufferRegion(local, offset, upload, offset, bytes);
            (indicesChanged ? ibChanged : vbChanged) = true;
        }
        ++g.rangesCopied;
        g.bytesCopied += bytes;
    };
    if (g.editsApplied < view->editFloor)
    {
        // Edits were dropped before this renderer saw them: everything again.
        copy(g.vbMapped, g.vbBytes, vertices.data(), vertices.size() * sizeof(Vertex), 0, vertices.size() * sizeof(Vertex));
        copy(g.ibMapped, g.ibBytes, indices.data(), indices.size() * sizeof(uint32_t), 0, indices.size() * sizeof(uint32_t));
        ++g.fullCopies;
        beamCasters_.clear();
        beamTrack_.groups.clear();
    }
    else
    {
        for (const EnvBufferEdit& e : *view->edits)
        {
            if (e.serial <= g.editsApplied) continue;
            // Recompute only boxes whose source data may have changed.
            for (auto& caster : beamCasters_) caster.Invalidate(e.indexBuffer != 0, e.first, e.count);
            for (auto& group : beamTrack_.groups) group.Invalidate(e.indexBuffer != 0, e.first, e.count);
            if (e.indexBuffer)
                copy(g.ibMapped, g.ibBytes, indices.data(), indices.size() * sizeof(uint32_t), size_t(e.first) * sizeof(uint32_t),
                     size_t(e.count) * sizeof(uint32_t));
            else
                copy(g.vbMapped, g.vbBytes, vertices.data(), vertices.size() * sizeof(Vertex), size_t(e.first) * sizeof(Vertex),
                     size_t(e.count) * sizeof(Vertex));
        }
    }
    // Only the edited buffers were promoted to COPY_DEST. Make all reads, including BLAS
    // construction and ray queries, see these edits before drawing this frame.
    auto finish = [&](ID3D12Resource* buffer) {
        const auto ready = TransitionBarrier(buffer, D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_GENERIC_READ);
        dev_->Cmd()->ResourceBarrier(1, &ready);
    };
    if (vbChanged) finish(localVertices_.Get());
    if (ibChanged) finish(localIndices_.Get());
    g.editsApplied = view->editSerial;
}

void Renderer::RecordEnvDecals(const IScene& scene, ID3D12GraphicsCommandList* cmd, UINT slot, const XMMATRIX& viewProj,
                               const XMFLOAT3& eye, const XMFLOAT3& fogColor, float fogDensity, const XMFLOAT2& jitterClip,
                               float time)
{
    if (!envDamage_ || !envDamage_->decalPso) return;
    EnvDamageGpu& g = *envDamage_;
    const EnvDamageView* view = scene.EnvDamage();
    if (!view || !view->enabled || !view->decals || view->decalCount == 0) return;

    // The marks within reach and inside the view (bounding spheres against the side planes).
    XMFLOAT4X4 vp;
    XMStoreFloat4x4(&vp, viewProj);
    XMFLOAT4 planes[4];
    FrustumPlanes(vp, planes);
    g.visible.clear();
    for (uint32_t i = 0; i < view->decalCount; ++i)
    {
        const EnvDecalGpu& d = view->decals[i];
        if (d.strength <= 0.0f) continue;
        const float dx = d.centre.x - eye.x, dy = d.centre.y - eye.y, dz = d.centre.z - eye.z;
        const float radius = std::sqrt(d.halfU * d.halfU + d.halfV * d.halfV + std::max(d.front, d.back) * std::max(d.front, d.back));
        const float reach = (d.kind == kEnvDecalMud ? kMudReach : kMarkReach) + radius;
        if (dx * dx + dy * dy + dz * dz > reach * reach) continue;
        bool inside = true;
        for (int k = 0; k < 4 && inside; ++k)
            inside = planes[k].x * d.centre.x + planes[k].y * d.centre.y + planes[k].z * d.centre.z + planes[k].w >= -radius;
        if (inside) g.visible.push_back(d);
    }
    g.lastVisible = static_cast<uint32_t>(g.visible.size());
    if (g.visible.empty()) return;

    ID3D12Device* d = dev_->Get();
    auto ensure = [&](EnvDamageGpu::Ring& r, size_t bytes, const wchar_t* name) {
        if (r.buf && r.size >= bytes) return;
        if (r.buf && r.mapped) r.buf->Unmap(0, nullptr);
        r.size = std::max<size_t>(bytes + bytes / 2, 64 * 1024);
        r.buf = EnvUpload(d, r.size, name);
        D3D12_RANGE none = {0, 0};
        CHECK_HR(r.buf->Map(0, &none, reinterpret_cast<void**>(&r.mapped)));
    };
    ensure(g.decals[slot], g.visible.size() * sizeof(EnvDecalGpu), L"EnvDecals");
    std::memcpy(g.decals[slot].mapped, g.visible.data(), g.visible.size() * sizeof(EnvDecalGpu));
    ensure(g.constants[slot], 256, L"EnvDecalConstants");
    DecalConstants c = {};
    XMStoreFloat4x4(&c.viewProj, viewProj);
    XMStoreFloat4x4(&c.invViewProj, XMMatrixInverse(nullptr, viewProj));
    c.cameraPos = eye;
    c.time = time;
    c.fogColor = fogColor;
    c.fogDensity = fogDensity;
    c.jitterClip = jitterClip;
    c.renderSize = XMFLOAT2(float(renderW_), float(renderH_));
    c.markFade = kMarkReach;
    c.mudFade = kMudReach;
    std::memcpy(g.constants[slot].mapped, &c, sizeof(c));

    // Scene depth as a texture for the pass (no depth target bound), colour target 0 only.
    D3D12_SHADER_RESOURCE_VIEW_DESC sd = {};
    sd.Format = kEnvDepthSrvFormat;
    sd.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2D;
    sd.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    sd.Texture2D.MipLevels = 1;
    D3D12_CPU_DESCRIPTOR_HANDLE h = g.heap->GetCPUDescriptorHandleForHeapStart();
    h.ptr += SIZE_T(slot) * g.srvStride;
    d->CreateShaderResourceView(depth_.Get(), &sd, h);
    D3D12_RESOURCE_BARRIER toRead =
        TransitionBarrier(depth_.Get(), D3D12_RESOURCE_STATE_DEPTH_WRITE, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE);
    cmd->ResourceBarrier(1, &toRead);
    D3D12_CPU_DESCRIPTOR_HANDLE rtvs[2];
    rtvs[0] = rtvHeap_->GetCPUDescriptorHandleForHeapStart();
    rtvs[1] = rtvs[0];
    rtvs[1].ptr += rtvStride_;
    cmd->OMSetRenderTargets(1, &rtvs[0], FALSE, nullptr);
    ID3D12DescriptorHeap* heaps[] = {g.heap.Get()};
    cmd->SetDescriptorHeaps(1, heaps);
    cmd->SetGraphicsRootSignature(g.rootSig.Get());
    cmd->SetGraphicsRootConstantBufferView(0, g.constants[slot].buf->GetGPUVirtualAddress());
    cmd->SetGraphicsRootShaderResourceView(1, g.decals[slot].buf->GetGPUVirtualAddress());
    D3D12_GPU_DESCRIPTOR_HANDLE table = g.heap->GetGPUDescriptorHandleForHeapStart();
    table.ptr += UINT64(slot) * g.srvStride;
    cmd->SetGraphicsRootDescriptorTable(2, table);
    cmd->SetGraphicsRootConstantBufferView(3, lightCb_->GetGPUVirtualAddress() + slot * kLightCbStride); // b2
    cmd->SetPipelineState(g.decalPso.Get());
    cmd->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    cmd->DrawInstanced(36, static_cast<UINT>(g.visible.size()), 0, 0);
    D3D12_RESOURCE_BARRIER toWrite =
        TransitionBarrier(depth_.Get(), D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE, D3D12_RESOURCE_STATE_DEPTH_WRITE);
    cmd->ResourceBarrier(1, &toWrite);
    const D3D12_CPU_DESCRIPTOR_HANDLE dsv = dsvHeap_->GetCPUDescriptorHandleForHeapStart();
    cmd->OMSetRenderTargets(2, rtvs, FALSE, &dsv);
    if (!g.logged)
    {
        LogInfo("Environment damage: first decal pass, %u marks drawn", g.lastVisible);
        g.logged = true;
    }
    (void)kEnvSrvState;
}

void Renderer::EnvTrampleTiles(const IScene& scene, std::vector<GrassTile>& tiles) const
{
    for (GrassTile& t : tiles) t.pad = 0xFFFFFFFFu; // no trample data: the compute pass reads none
    const EnvDamageView* view = scene.EnvDamage();
    if (!envDamage_ || !view || !view->enabled || !view->trampleIndex || view->trampleIndex->empty()) return;
    for (GrassTile& t : tiles)
    {
        // Tiles start at multiples of kGrassTileCells: exact division.
        auto it = view->trampleIndex->find(EnvDamageView::TrampleKey(t.cellX / kGrassTileCells, t.cellZ / kGrassTileCells));
        if (it != view->trampleIndex->end() && it->second < view->trampleBlocks) t.pad = it->second;
    }
}

void Renderer::EnvTrampleFarTiles(const IScene& scene, std::vector<GrassTile>& farTiles) const
{
    // Far grass cards over trampled near cells come up to 60 % lower (CSGrassFar): each far tile's
    // quadrant summary from the near cells' flattening (grass-far's merge notes; 0 without a block).
    const EnvDamageView* view = scene.EnvDamage();
    if (!envDamage_ || !view || !view->enabled || !view->trample || !view->trampleIndex || view->trampleIndex->empty())
        return; // SelectFar leaves pad 0: untouched
    const auto& index = *view->trampleIndex;
    const uint32_t* map = view->trample;
    const uint32_t blocks = view->trampleBlocks;
    GrassField::SetFarTrample(farTiles, [&](int cx, int cz) -> uint32_t {
        // Blocks of 8 x 8 near cells (floor division: the arithmetic shift, as cx & 7 below).
        const auto it = index.find(EnvDamageView::TrampleKey(cx >> 3, cz >> 3));
        if (it == index.end() || it->second >= blocks) return 0u;
        return map[size_t(it->second) * 64 + size_t(cx & 7) + 8 * size_t(cz & 7)] & 255u;
    });
}

D3D12_GPU_VIRTUAL_ADDRESS Renderer::EnvTrampleBuffer(const IScene& scene, UINT slot)
{
    if (!envDamage_) return 0;
    EnvDamageGpu& g = *envDamage_;
    const EnvDamageView* view = scene.EnvDamage();
    if (!view || !view->trample || view->trampleBlocks == 0) return 0;
    EnvDamageGpu::Ring& r = g.trample[slot];
    const size_t bytes = size_t(view->trampleBlocks) * 64 * sizeof(uint32_t);
    if (!r.buf || r.size < bytes)
    {
        if (r.buf && r.mapped) r.buf->Unmap(0, nullptr);
        r.size = bytes;
        r.buf = EnvUpload(dev_->Get(), bytes, L"EnvTrample");
        D3D12_RANGE none = {0, 0};
        CHECK_HR(r.buf->Map(0, &none, reinterpret_cast<void**>(&r.mapped)));
        g.trampleUploaded[slot].assign(view->trampleBlocks, ~0ull);
    }
    std::vector<uint64_t>& uploaded = g.trampleUploaded[slot];
    for (uint32_t b = 0; b < view->trampleBlocks; ++b)
        if (uploaded[b] != view->trampleVersions[b])
        {
            std::memcpy(r.mapped + size_t(b) * 64 * sizeof(uint32_t), view->trample + size_t(b) * 64, 64 * sizeof(uint32_t));
            uploaded[b] = view->trampleVersions[b];
        }
    return r.buf->GetGPUVirtualAddress();
}
