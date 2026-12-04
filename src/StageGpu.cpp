#include "StageGpu.h"

#include <cstring>

using DirectX::XMUINT2;

namespace
{
constexpr D3D12_RESOURCE_STATES kTexState =
    D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE | D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE;
constexpr UINT kHdLevels = 5; // as Renderer::CreateHdTextures (the sampler's MaxLOD is 4)
constexpr UINT kSkyBytes = 512 * 256 * 4;

ComPtr<ID3D12Resource> Buffer(ID3D12Device* d, UINT64 size, D3D12_HEAP_TYPE heap, D3D12_RESOURCE_STATES state,
                              D3D12_RESOURCE_FLAGS flags = D3D12_RESOURCE_FLAG_NONE)
{
    ComPtr<ID3D12Resource> r;
    const D3D12_HEAP_PROPERTIES hp = HeapProps(heap);
    D3D12_RESOURCE_DESC rd = BufferDesc(std::max<UINT64>(size, 256));
    rd.Flags = flags;
    CHECK_HR(d->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rd, state, nullptr, IID_PPV_ARGS(&r)));
    return r;
}

ComPtr<ID3D12Resource> Upload(ID3D12Device* d, UINT64 size, uint8_t** mapped)
{
    ComPtr<ID3D12Resource> r = Buffer(d, size, D3D12_HEAP_TYPE_UPLOAD, D3D12_RESOURCE_STATE_GENERIC_READ);
    D3D12_RANGE none = {0, 0};
    CHECK_HR(r->Map(0, &none, reinterpret_cast<void**>(mapped)));
    return r;
}

D3D12_RESOURCE_BARRIER Uav(ID3D12Resource* r)
{
    D3D12_RESOURCE_BARRIER b = {};
    b.Type = D3D12_RESOURCE_BARRIER_TYPE_UAV;
    b.UAV.pResource = r;
    return b;
}

// 2x2 box down-sampling (as Renderer::CreateHdTextures).
void Downsample(const uint8_t* src, UINT pw, UINT ph, std::vector<uint8_t>& dst, UINT& w, UINT& h)
{
    w = std::max(1u, pw / 2);
    h = std::max(1u, ph / 2);
    dst.resize(size_t(w) * h * 4);
    for (UINT y = 0; y < h; ++y)
    {
        const size_t r0 = size_t(std::min(2 * y, ph - 1)) * pw, r1 = size_t(std::min(2 * y + 1, ph - 1)) * pw;
        for (UINT x = 0; x < w; ++x)
        {
            const size_t x0 = std::min(2 * x, pw - 1), x1 = std::min(2 * x + 1, pw - 1);
            for (UINT c = 0; c < 4; ++c)
            {
                const UINT s = src[(r0 + x0) * 4 + c] + src[(r0 + x1) * 4 + c] + src[(r1 + x0) * 4 + c] + src[(r1 + x1) * 4 + c];
                dst[(size_t(y) * w + x) * 4 + c] = static_cast<uint8_t>((s + 2) / 4);
            }
        }
    }
}
} // namespace

StageGpu::~StageGpu()
{
    for (Slot& s : slots_)
        if (s.job.work.valid()) s.job.work.wait();
}

void StageGpu::Init(Device& device, ID3D12DescriptorHeap* heap, UINT srvStride, UINT atlasSlot, UINT hdSlot,
                    IStagedContent& content, bool raytracing)
{
    dev_ = &device;
    content_ = &content;
    layout_ = content.Layout();
    raytracing_ = raytracing && device.Get5() != nullptr;
    ID3D12Device* d = device.Get();
    const UINT slots = layout_.slots;
    const uint64_t nv = layout_.vertexBase.back() + layout_.vertexCapacity.back();
    const uint64_t ni = layout_.indexBase.back() + layout_.indexCapacity.back();
    vb_ = Upload(d, nv * sizeof(Vertex), &vbMapped_);
    ib_ = Upload(d, ni * 4, &ibMapped_);
    vb_->SetName(L"StageVertexArena");
    ib_->SetName(L"StageIndexArena");
    vbView_.BufferLocation = vb_->GetGPUVirtualAddress();
    vbView_.SizeInBytes = static_cast<UINT>(nv * sizeof(Vertex));
    vbView_.StrideInBytes = sizeof(Vertex);
    ibView_.BufferLocation = ib_->GetGPUVirtualAddress();
    ibView_.SizeInBytes = static_cast<UINT>(ni * 4);
    ibView_.Format = DXGI_FORMAT_R32_UINT;

    const D3D12_HEAP_PROPERTIES def = HeapProps(D3D12_HEAP_TYPE_DEFAULT);
    D3D12_RESOURCE_DESC ad = Tex2DDesc(DXGI_FORMAT_R8G8B8A8_UNORM, 256 * slots, StageLayout::kPageRows, D3D12_RESOURCE_FLAG_NONE);
    CHECK_HR(d->CreateCommittedResource(&def, D3D12_HEAP_FLAG_NONE, &ad, D3D12_RESOURCE_STATE_COMMON, nullptr,
                                        IID_PPV_ARGS(&atlas_)));
    atlas_->SetName(L"StageAtlas");
    if (layout_.hdWidth > 0 && layout_.hdHeight > 0)
    {
        D3D12_RESOURCE_DESC hd = Tex2DDesc(DXGI_FORMAT_R8G8B8A8_UNORM, layout_.hdWidth, layout_.hdHeight, D3D12_RESOURCE_FLAG_NONE);
        hd.MipLevels = kHdLevels;
        CHECK_HR(d->CreateCommittedResource(&def, D3D12_HEAP_FLAG_NONE, &hd, D3D12_RESOURCE_STATE_COMMON, nullptr,
                                            IID_PPV_ARGS(&hd_)));
        hd_->SetName(L"StageHdAtlas");
    }
    uint8_t* rm = nullptr;
    rects_ = Upload(d, uint64_t(slots) * StageLayout::kHdMaterialsPerSlot * 16, &rm);
    rectsMapped_ = reinterpret_cast<uint32_t*>(rm);
    std::memset(rectsMapped_, 0, size_t(slots) * StageLayout::kHdMaterialsPerSlot * 16);
    for (UINT i = 0; i < Device::kFramesInFlight; ++i) skyStaging_[i] = Upload(d, kSkyBytes, &skyMapped_[i]);

    // Views: atlas, HD atlas, HD rectangles (the scene's descriptor table, Renderer.h).
    D3D12_CPU_DESCRIPTOR_HANDLE base = heap->GetCPUDescriptorHandleForHeapStart();
    D3D12_CPU_DESCRIPTOR_HANDLE h = base;
    h.ptr += SIZE_T(atlasSlot) * srvStride;
    D3D12_SHADER_RESOURCE_VIEW_DESC tv = {};
    tv.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    tv.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2D;
    tv.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    tv.Texture2D.MipLevels = 1;
    d->CreateShaderResourceView(atlas_.Get(), &tv, h);
    h = base;
    h.ptr += SIZE_T(hdSlot) * srvStride;
    tv.Texture2D.MipLevels = hd_ ? kHdLevels : 1;
    d->CreateShaderResourceView(hd_.Get(), &tv, h);
    h.ptr += srvStride;
    D3D12_SHADER_RESOURCE_VIEW_DESC bv = {};
    bv.Format = DXGI_FORMAT_UNKNOWN;
    bv.ViewDimension = D3D12_SRV_DIMENSION_BUFFER;
    bv.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    bv.Buffer.StructureByteStride = 16;
    bv.Buffer.NumElements = slots * StageLayout::kHdMaterialsPerSlot;
    d->CreateShaderResourceView(rects_.Get(), &bv, h);

    // Every slot that already has data, before the first frame.
    slots_.resize(slots);
    ComPtr<ID3D12CommandAllocator> alloc;
    ComPtr<ID3D12GraphicsCommandList> list;
    ComPtr<ID3D12GraphicsCommandList4> list4;
    CHECK_HR(d->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
    CHECK_HR(d->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr, IID_PPV_ARGS(&list)));
    if (raytracing_ && FAILED(list.As(&list4))) raytracing_ = false;
    D3D12_RESOURCE_BARRIER b[2] = {TransitionBarrier(atlas_.Get(), D3D12_RESOURCE_STATE_COMMON, kTexState)};
    UINT nb = 1;
    if (hd_) b[nb++] = TransitionBarrier(hd_.Get(), D3D12_RESOURCE_STATE_COMMON, kTexState);
    list->ResourceBarrier(nb, b);
    for (UINT s = 0; s < slots; ++s)
    {
        Job& job = slots_[s].job;
        job.data = content.Slot(s);
        job.generation = job.data.generation;
        if (job.generation == 0) continue;
        job.started = true;
        if (PrepareSlot(s, job))
        {
            PlanSteps(job);
            for (const Step& step : job.steps) RecordStep(s, job, step, list.Get(), list4.Get(), 0);
            FinishSlot(s, job);
        }
        else
        {
            LogError("Stage slot %u: data does not fit its region", s);
        }
    }
    RecordSky(list.Get(), 0);
    CHECK_HR(list->Close());
    ID3D12CommandList* lists[] = {list.Get()};
    device.Queue()->ExecuteCommandLists(1, lists);
    device.WaitIdle();
    retired_.clear();
    for (Slot& s : slots_)
    {
        Job done;
        done.generation = s.job.generation;
        s.job = std::move(done);
    }
    LogInfo("Stages on the GPU: %u slots, arenas %.0f + %.0f MB, atlas %ux%u, HD %ux%u (%u levels)", slots,
            nv * sizeof(Vertex) / 1048576.0, ni * 4 / 1048576.0, 256 * slots, StageLayout::kPageRows, layout_.hdWidth,
            layout_.hdHeight, hd_ ? kHdLevels : 0);
}

// Worker thread (or Init): copies the slot's geometry into the arenas and prepares the
// texture staging buffers and rectangles. The region is not read by the GPU meanwhile.
bool StageGpu::PrepareSlot(UINT slot, Job& job)
{
    const StageSlotData& d = job.data;
    if (!d.vertices || !d.indices || d.vertices->size() > layout_.vertexCapacity[slot] ||
        d.indices->size() > layout_.indexCapacity[slot])
        return false;
    std::memcpy(vbMapped_ + layout_.vertexBase[slot] * sizeof(Vertex), d.vertices->data(), d.vertices->size() * sizeof(Vertex));
    std::memcpy(ibMapped_ + layout_.indexBase[slot] * 4, d.indices->data(), d.indices->size() * 4);
    ID3D12Device* dv = dev_->Get();
    if (d.atlas && d.atlasRows > 0)
    {
        const UINT rows = std::min(d.atlasRows, slot == 0 ? layout_.skyRow : StageLayout::kPageRows);
        uint8_t* m = nullptr;
        job.atlasStaging = Upload(dv, uint64_t(rows) * 1024, &m);
        std::memcpy(m, d.atlas->data(), size_t(rows) * 1024);
        job.atlasStaging->Unmap(0, nullptr);
        job.atlasRows = rows;
    }
    const XMUINT2 origin = layout_.hdOrigin[slot], size = layout_.hdSize[slot];
    if (hd_ && d.hd && !d.hd->rgba.empty() && d.hd->width <= size.x && d.hd->height <= size.y &&
        d.hd->rects.size() / 4 <= StageLayout::kHdMaterialsPerSlot)
    {
        D3D12_RESOURCE_DESC td = Tex2DDesc(DXGI_FORMAT_R8G8B8A8_UNORM, d.hd->width, d.hd->height, D3D12_RESOURCE_FLAG_NONE);
        td.MipLevels = kHdLevels;
        UINT64 total = 0;
        D3D12_PLACED_SUBRESOURCE_FOOTPRINT fp[kHdLevels] = {};
        UINT rowsN[kHdLevels] = {};
        UINT64 rowBytes[kHdLevels] = {};
        dv->GetCopyableFootprints(&td, 0, kHdLevels, 0, fp, rowsN, rowBytes, &total);
        uint8_t* m = nullptr;
        job.hdStaging = Upload(dv, total, &m);
        std::vector<uint8_t> cur, next;
        const uint8_t* src = d.hd->rgba.data();
        UINT w = d.hd->width, h = d.hd->height;
        for (UINT l = 0; l < kHdLevels; ++l)
        {
            if (l > 0)
            {
                UINT nw = 0, nh = 0;
                Downsample(src, w, h, next, nw, nh);
                cur.swap(next);
                src = cur.data();
                w = nw;
                h = nh;
            }
            for (UINT y = 0; y < h; ++y)
                std::memcpy(m + fp[l].Offset + size_t(y) * fp[l].Footprint.RowPitch, src + size_t(y) * w * 4, size_t(w) * 4);
        }
        job.hdStaging->Unmap(0, nullptr);
        std::memcpy(job.hdFootprints, fp, sizeof(fp));
        job.hdLevels = kHdLevels;
        job.rects.resize(d.hd->rects.size());
        // Only the HD rectangles move into the slot's region; the terrain blend descriptors after
        // them (HdTexturePack::materials, src/TerrainBlend.h) are copied as they are.
        const size_t moved = d.hd->materials ? size_t(d.hd->materials) * 4 : d.hd->rects.size();
        for (size_t i = 0; i + 3 < d.hd->rects.size(); i += 4)
        {
            const bool rect = i < moved;
            job.rects[i] = d.hd->rects[i] + (rect ? origin.x : 0u);
            job.rects[i + 1] = d.hd->rects[i + 1] + (rect ? origin.y : 0u);
            job.rects[i + 2] = d.hd->rects[i + 2];
            job.rects[i + 3] = d.hd->rects[i + 3];
        }
    }
    return true;
}

void StageGpu::PlanSteps(Job& job) const
{
    constexpr UINT64 kStepBytes = 16ull << 20; // ~1 ms of PCIe copy per frame
    job.steps.clear();
    job.next = 0;
    if (job.atlasStaging) job.steps.push_back(Step{Step::Atlas});
    for (UINT l = 0; job.hdStaging && l < job.hdLevels; ++l)
    {
        const D3D12_SUBRESOURCE_FOOTPRINT& f = job.hdFootprints[l].Footprint;
        const UINT band = static_cast<UINT>(std::max<UINT64>(1, kStepBytes / std::max<UINT>(1, f.RowPitch)));
        for (UINT y = 0; y < f.Height; y += band)
        {
            Step s;
            s.kind = Step::Hd;
            s.level = l;
            s.y0 = y;
            s.y1 = std::min(f.Height, y + band);
            job.steps.push_back(s);
        }
    }
    for (size_t i = 0; raytracing_ && i < job.data.meshes.size(); ++i)
    {
        if (job.data.meshes[i].indexCount == 0) continue;
        Step s;
        s.kind = Step::Blas;
        s.mesh = i;
        job.steps.push_back(s);
    }
}

void StageGpu::RecordStep(UINT slot, Job& job, const Step& step, ID3D12GraphicsCommandList* cmd,
                          ID3D12GraphicsCommandList4* cmd4, uint64_t frame)
{
    if (step.kind == Step::Atlas && job.atlasStaging)
    {
        D3D12_RESOURCE_BARRIER b = TransitionBarrier(atlas_.Get(), kTexState, D3D12_RESOURCE_STATE_COPY_DEST);
        cmd->ResourceBarrier(1, &b);
        D3D12_TEXTURE_COPY_LOCATION dst = {};
        dst.pResource = atlas_.Get();
        dst.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
        D3D12_TEXTURE_COPY_LOCATION src = {};
        src.pResource = job.atlasStaging.Get();
        src.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
        src.PlacedFootprint.Footprint = {DXGI_FORMAT_R8G8B8A8_UNORM, 256, job.atlasRows, 1, 1024};
        cmd->CopyTextureRegion(&dst, 256 * slot, 0, 0, &src, nullptr);
        std::swap(b.Transition.StateBefore, b.Transition.StateAfter);
        cmd->ResourceBarrier(1, &b);
        Retire(std::move(job.atlasStaging), frame);
        return;
    }
    if (step.kind == Step::Hd && job.hdStaging)
    {
        // Rows y0..y1 of one mip level into the slot's region.
        const XMUINT2 origin = layout_.hdOrigin[slot];
        const D3D12_PLACED_SUBRESOURCE_FOOTPRINT& fp = job.hdFootprints[step.level];
        D3D12_RESOURCE_BARRIER b = TransitionBarrier(hd_.Get(), kTexState, D3D12_RESOURCE_STATE_COPY_DEST);
        cmd->ResourceBarrier(1, &b);
        D3D12_TEXTURE_COPY_LOCATION dst = {};
        dst.pResource = hd_.Get();
        dst.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
        dst.SubresourceIndex = step.level;
        D3D12_TEXTURE_COPY_LOCATION src = {};
        src.pResource = job.hdStaging.Get();
        src.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
        src.PlacedFootprint = fp;
        const D3D12_BOX box = {0, step.y0, 0, fp.Footprint.Width, step.y1, 1};
        cmd->CopyTextureRegion(&dst, origin.x >> step.level, (origin.y >> step.level) + step.y0, 0, &src, &box);
        std::swap(b.Transition.StateBefore, b.Transition.StateAfter);
        cmd->ResourceBarrier(1, &b);
        const bool last = step.level + 1 == job.hdLevels && step.y1 == fp.Footprint.Height;
        if (last) Retire(std::move(job.hdStaging), frame);
        return;
    }
    if (step.kind != Step::Blas || step.mesh >= job.data.meshes.size()) return;

    // Acceleration structure of one slot mesh (a chunk of a leg, or a car model).
    Slot& st = slots_[slot];
    ID3D12Device5* d5 = dev_->Get5();
    if (raytracing_ && cmd4 && d5)
    {
        {
            const MeshRange& m = job.data.meshes[step.mesh];
            D3D12_RAYTRACING_GEOMETRY_DESC g = {};
            g.Type = D3D12_RAYTRACING_GEOMETRY_TYPE_TRIANGLES;
            g.Triangles.VertexBuffer.StartAddress = vbView_.BufferLocation;
            g.Triangles.VertexBuffer.StrideInBytes = sizeof(Vertex);
            g.Triangles.VertexFormat = DXGI_FORMAT_R32G32B32_FLOAT;
            g.Triangles.VertexCount = vbView_.SizeInBytes / sizeof(Vertex);
            g.Triangles.IndexBuffer = ibView_.BufferLocation + UINT64(m.indexStart) * 4;
            g.Triangles.IndexCount = m.indexCount;
            g.Triangles.IndexFormat = DXGI_FORMAT_R32_UINT;
            D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_INPUTS in = {};
            in.Type = D3D12_RAYTRACING_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL;
            in.Flags = D3D12_RAYTRACING_ACCELERATION_STRUCTURE_BUILD_FLAG_PREFER_FAST_TRACE;
            in.NumDescs = 1;
            in.DescsLayout = D3D12_ELEMENTS_LAYOUT_ARRAY;
            in.pGeometryDescs = &g;
            D3D12_RAYTRACING_ACCELERATION_STRUCTURE_PREBUILD_INFO info = {};
            d5->GetRaytracingAccelerationStructurePrebuildInfo(&in, &info);
            ComPtr<ID3D12Resource> result = Buffer(d5, info.ResultDataMaxSizeInBytes, D3D12_HEAP_TYPE_DEFAULT,
                                                   D3D12_RESOURCE_STATE_RAYTRACING_ACCELERATION_STRUCTURE,
                                                   D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
            // Buffers are created in COMMON (an initial UNORDERED_ACCESS is ignored, debug layer
            // warning #1328) and promoted to UNORDERED_ACCESS by the build.
            ComPtr<ID3D12Resource> scratch = Buffer(d5, info.ScratchDataSizeInBytes, D3D12_HEAP_TYPE_DEFAULT,
                                                    D3D12_RESOURCE_STATE_COMMON,
                                                    D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
            D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC desc = {};
            desc.Inputs = in;
            desc.DestAccelerationStructureData = result->GetGPUVirtualAddress();
            desc.ScratchAccelerationStructureData = scratch->GetGPUVirtualAddress();
            cmd4->BuildRaytracingAccelerationStructure(&desc, 0, nullptr);
            const D3D12_RESOURCE_BARRIER u = Uav(result.Get());
            cmd4->ResourceBarrier(1, &u);
            st.blas.push_back({m.indexStart, result});
            Retire(std::move(scratch), frame);
        }
    }
}

void StageGpu::FinishSlot(UINT slot, Job& job)
{
    // The slot's rectangles: its previous content is no longer drawn by any frame in flight.
    uint32_t* r = rectsMapped_ + size_t(slot) * StageLayout::kHdMaterialsPerSlot * 4;
    std::memset(r, 0, size_t(StageLayout::kHdMaterialsPerSlot) * 16);
    if (!job.rects.empty()) std::memcpy(r, job.rects.data(), job.rects.size() * 4);
    job.rects.clear();
    job.steps.clear();
    job.next = 0;
    slots_[slot].uploaded = job.generation;
    content_->SetSlotReady(slot, job.generation);
}

void StageGpu::RecordSky(ID3D12GraphicsCommandList* cmd, uint64_t frame)
{
    uint64_t version = 0;
    const std::vector<uint8_t>* sky = content_->Sky(version);
    if (!sky || sky->size() < kSkyBytes || version == skyVersion_) return;
    skyVersion_ = version;
    const UINT ring = static_cast<UINT>(frame % Device::kFramesInFlight);
    std::memcpy(skyMapped_[ring], sky->data(), kSkyBytes);
    D3D12_RESOURCE_BARRIER b = TransitionBarrier(atlas_.Get(), kTexState, D3D12_RESOURCE_STATE_COPY_DEST);
    cmd->ResourceBarrier(1, &b);
    D3D12_TEXTURE_COPY_LOCATION dst = {};
    dst.pResource = atlas_.Get();
    dst.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
    D3D12_TEXTURE_COPY_LOCATION src = {};
    src.pResource = skyStaging_[ring].Get();
    src.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
    src.PlacedFootprint.Footprint = {DXGI_FORMAT_R8G8B8A8_UNORM, 256, 512, 1, 1024};
    cmd->CopyTextureRegion(&dst, 0, layout_.skyRow, 0, &src, nullptr);
    std::swap(b.Transition.StateBefore, b.Transition.StateAfter);
    cmd->ResourceBarrier(1, &b);
}

void StageGpu::Retire(ComPtr<ID3D12Resource> r, uint64_t frame)
{
    if (r) retired_.push_back({frame, std::move(r)});
}

void StageGpu::Update(ID3D12GraphicsCommandList* cmd, ID3D12GraphicsCommandList4* cmd4, uint64_t frame)
{
    // Resources of frames that have completed.
    retired_.erase(std::remove_if(retired_.begin(), retired_.end(),
                                  [&](const auto& e) { return e.first + Device::kFramesInFlight + 1 <= frame; }),
                   retired_.end());
    const bool urgent = content_->UploadUrgent();
    for (UINT s = 0; s < layout_.slots; ++s)
    {
        Slot& st = slots_[s];
        StageSlotData d = content_->Slot(s);
        if (d.generation != st.job.generation)
        {
            if (st.job.work.valid()) st.job.work.wait(); // an unfinished copy of content that has gone
            Retire(std::move(st.job.atlasStaging), frame); // steps of the old content may be recorded
            Retire(std::move(st.job.hdStaging), frame);
            st.job = Job{};
            st.job.generation = d.generation;
            st.job.seenFrame = frame;
            st.job.data = std::move(d);
            // The slot's old content is no longer drawn: its acceleration structures go.
            for (auto& e : st.blas) Retire(e.second, frame);
            st.blas.clear();
            st.uploaded = 0;
        }
        Job& job = st.job;
        if (job.generation == 0 || st.uploaded == job.generation) continue;
        if (!job.started)
        {
            // The frames in flight may still read the region's previous content.
            if (frame < job.seenFrame + Device::kFramesInFlight) continue;
            job.started = true;
            job.work = std::async(std::launch::async, [this, s] { return PrepareSlot(s, slots_[s].job); });
        }
        if (!job.prepared && job.work.valid() &&
            (urgent || job.work.wait_for(std::chrono::seconds(0)) == std::future_status::ready))
        {
            if (job.work.get())
            {
                job.prepared = true;
                PlanSteps(job);
            }
            else
            {
                LogError("Stage slot %u: data does not fit its region", s);
                st.uploaded = job.generation;
            }
            job.data.owner.reset();
        }
    }
    // One step per frame (a 16 MB copy band or one BLAS chunk), everything when urgent.
    size_t budget = urgent ? SIZE_MAX : 1;
    for (UINT s = 0; s < layout_.slots && budget > 0; ++s)
    {
        Slot& st = slots_[s];
        Job& job = st.job;
        if (!job.prepared || st.uploaded == job.generation) continue;
        while (budget > 0 && job.next < job.steps.size())
        {
            RecordStep(s, job, job.steps[job.next++], cmd, cmd4, frame);
            --budget;
        }
        if (job.next == job.steps.size()) FinishSlot(s, job);
    }
    RecordSky(cmd, frame);
}

D3D12_GPU_VIRTUAL_ADDRESS StageGpu::Blas(uint32_t indexStart) const
{
    for (const Slot& s : slots_)
        for (const auto& e : s.blas)
            if (e.first == indexStart) return e.second->GetGPUVirtualAddress();
    return 0;
}
