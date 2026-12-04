// Renderer: texture array of contributed content packs (src/ContentPack.*), sampled by
// Scene.hlsl pattern 7 through t6 with the wrapping anisotropic sampler s1. Kept in its own
// file so Renderer.cpp only gains the descriptor slot, the sampler and one call.

#include "Renderer.h"

#include <cmath>
#include <cstring>

namespace
{
// 2x2 box filter of one RGBA8 level.
std::vector<uint8_t> Downsample(const std::vector<uint8_t>& src, UINT size)
{
    const UINT half = std::max(1u, size / 2);
    std::vector<uint8_t> out(size_t(half) * half * 4);
    for (UINT y = 0; y < half; ++y)
        for (UINT x = 0; x < half; ++x)
            for (UINT c = 0; c < 4; ++c)
            {
                const UINT x0 = std::min(2 * x, size - 1), x1 = std::min(2 * x + 1, size - 1);
                const UINT y0 = std::min(2 * y, size - 1), y1 = std::min(2 * y + 1, size - 1);
                const UINT s = src[(size_t(y0) * size + x0) * 4 + c] + src[(size_t(y0) * size + x1) * 4 + c] +
                               src[(size_t(y1) * size + x0) * 4 + c] + src[(size_t(y1) * size + x1) * 4 + c];
                out[(size_t(y) * half + x) * 4 + c] = static_cast<uint8_t>((s + 2) / 4);
            }
    return out;
}

float Coverage(const std::vector<uint8_t>& rgba, float scale)
{
    size_t n = 0;
    for (size_t i = 3; i < rgba.size(); i += 4) n += std::min(255.0f, rgba[i] * scale) >= 127.5f;
    return float(n) / float(rgba.size() / 4);
}

// Alpha-tested foliage thins out in box-filtered mips: scale each mip's alpha so the share
// of texels above the cutoff (0.5) stays what it is at full resolution.
void PreserveCoverage(std::vector<uint8_t>& mip, float target)
{
    float lo = 0.0f, hi = 4.0f;
    for (int i = 0; i < 12; ++i)
    {
        const float mid = 0.5f * (lo + hi);
        (Coverage(mip, mid) < target ? lo : hi) = mid;
    }
    const float scale = 0.5f * (lo + hi);
    for (size_t i = 3; i < mip.size(); i += 4)
        mip[i] = static_cast<uint8_t>(std::min(255.0f, mip[i] * scale + 0.5f));
}
} // namespace

void Renderer::CreatePackTextures(const IScene& scene)
{
    ID3D12Device* d = dev_->Get();
    D3D12_CPU_DESCRIPTOR_HANDLE slot = srvHeap_->GetCPUDescriptorHandleForHeapStart();
    slot.ptr += static_cast<SIZE_T>(kPackSrvSlot) * srvStride_;
    D3D12_SHADER_RESOURCE_VIEW_DESC view = {};
    view.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    view.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2DARRAY;
    view.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    view.Texture2DArray.MipLevels = 1;
    view.Texture2DArray.ArraySize = 1;

    const PackTextureArray* tex = scene.PackTextures();
    if (!tex || tex->layers == 0 || tex->size == 0 ||
        tex->rgba.size() < size_t(tex->size) * tex->size * 4 * tex->layers)
    {
        d->CreateShaderResourceView(nullptr, &view, slot); // null view keeps the table valid
        return;
    }

    UINT levels = 1;
    while ((tex->size >> levels) > 0) ++levels;
    const size_t layerBytes = size_t(tex->size) * tex->size * 4;

    D3D12_RESOURCE_DESC rd = Tex2DDesc(DXGI_FORMAT_R8G8B8A8_UNORM, tex->size, tex->size, D3D12_RESOURCE_FLAG_NONE);
    rd.DepthOrArraySize = static_cast<UINT16>(tex->layers);
    rd.MipLevels = static_cast<UINT16>(levels);
    const D3D12_HEAP_PROPERTIES hp = HeapProps(D3D12_HEAP_TYPE_DEFAULT);
    CHECK_HR(d->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rd, D3D12_RESOURCE_STATE_COPY_DEST, nullptr,
                                        IID_PPV_ARGS(&packTex_)));
    packTex_->SetName(L"PackTextures");

    const UINT subresources = levels * tex->layers;
    std::vector<D3D12_PLACED_SUBRESOURCE_FOOTPRINT> fp(subresources);
    UINT64 total = 0;
    d->GetCopyableFootprints(&rd, 0, subresources, 0, fp.data(), nullptr, nullptr, &total);
    ComPtr<ID3D12Resource> upload;
    const D3D12_HEAP_PROPERTIES up = HeapProps(D3D12_HEAP_TYPE_UPLOAD);
    const D3D12_RESOURCE_DESC bd = BufferDesc(total);
    CHECK_HR(d->CreateCommittedResource(&up, D3D12_HEAP_FLAG_NONE, &bd, D3D12_RESOURCE_STATE_GENERIC_READ, nullptr,
                                        IID_PPV_ARGS(&upload)));
    uint8_t* mapped = nullptr;
    D3D12_RANGE none = {0, 0};
    CHECK_HR(upload->Map(0, &none, reinterpret_cast<void**>(&mapped)));
    for (UINT layer = 0; layer < tex->layers; ++layer)
    {
        std::vector<uint8_t> level(tex->rgba.begin() + layer * layerBytes, tex->rgba.begin() + (layer + 1) * layerBytes);
        bool masked = false;
        for (size_t i = 3; i < level.size() && !masked; i += 4) masked = level[i] < 255;
        const float coverage = masked ? Coverage(level, 1.0f) : 1.0f;
        UINT size = tex->size;
        for (UINT mip = 0; mip < levels; ++mip)
        {
            if (mip > 0)
            {
                level = Downsample(level, size);
                size = std::max(1u, size / 2);
                if (masked) PreserveCoverage(level, coverage);
            }
            const D3D12_PLACED_SUBRESOURCE_FOOTPRINT& f = fp[mip + layer * levels];
            for (UINT y = 0; y < size; ++y)
                std::memcpy(mapped + f.Offset + size_t(y) * f.Footprint.RowPitch, level.data() + size_t(y) * size * 4,
                            size_t(size) * 4);
        }
    }
    upload->Unmap(0, nullptr);

    ComPtr<ID3D12CommandAllocator> alloc;
    ComPtr<ID3D12GraphicsCommandList> list;
    CHECK_HR(d->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
    CHECK_HR(d->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr, IID_PPV_ARGS(&list)));
    for (UINT s = 0; s < subresources; ++s)
    {
        D3D12_TEXTURE_COPY_LOCATION dst = {};
        dst.pResource = packTex_.Get();
        dst.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
        dst.SubresourceIndex = s;
        D3D12_TEXTURE_COPY_LOCATION src = {};
        src.pResource = upload.Get();
        src.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
        src.PlacedFootprint = fp[s];
        list->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
    }
    D3D12_RESOURCE_BARRIER b =
        TransitionBarrier(packTex_.Get(), D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE);
    list->ResourceBarrier(1, &b);
    CHECK_HR(list->Close());
    ID3D12CommandList* lists[] = {list.Get()};
    dev_->Queue()->ExecuteCommandLists(1, lists);
    dev_->WaitIdle();

    view.Texture2DArray.MipLevels = levels;
    view.Texture2DArray.ArraySize = tex->layers;
    d->CreateShaderResourceView(packTex_.Get(), &view, slot);
    LogInfo("Pack textures uploaded: %u layers of %ux%u, %u mips (%.1f MB)", tex->layers, tex->size, tex->size, levels,
            double(total) / 1048576.0);
}
