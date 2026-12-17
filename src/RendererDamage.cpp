// Car damage in the renderer (src/Damage.*, shaders/Damage.hlsli):
//  - the scene's per-instance vertex records (DeformSet) in an upload buffer per frame slot,
//    copied when an instance's version changes, read by the vertex shader (t7; record base and
//    first vertex of the draw in b3);
//  - one BLAS per deformed draw and frame slot, built from that slot's records with the draw's
//    indices rebased to them, so ray-traced shadows (and reflections) see the dented shape; the
//    TLAS instance keeps InstanceID = first triangle of the static range, so the shader's
//    InstanceID + PrimitiveIndex still finds the uv / material of the triangle;
//  - BLAS built on demand for meshes first drawn after init (debris panels, lamps first lit),
//    keyed by start and count.
// Everything is range-checked on the CPU first: nothing out of bounds reaches the GPU.

#include "Renderer.h"

#include <cstring>
#include <stdexcept>

namespace
{
constexpr uint32_t kNoDeform = 0xFFFFFFFFu;

ComPtr<ID3D12Resource> MakeBuffer(ID3D12Device* device, UINT64 size, D3D12_HEAP_TYPE heap, D3D12_RESOURCE_STATES state,
                                  bool uav, const wchar_t* name)
{
    const D3D12_HEAP_PROPERTIES hp = HeapProps(heap);
    D3D12_RESOURCE_DESC rd = BufferDesc(std::max<UINT64>(size, 256));
    if (uav) rd.Flags = D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS;
    ComPtr<ID3D12Resource> buf;
    CHECK_HR(device->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rd, state, nullptr, IID_PPV_ARGS(&buf)));
    if (name) buf->SetName(name);
    return buf;
}

D3D12_RESOURCE_BARRIER AccelerationBarrier(ID3D12Resource* res)
{
    D3D12_RESOURCE_BARRIER b = {};
    b.Type = D3D12_RESOURCE_BARRIER_TYPE_UAV;
    b.UAV.pResource = res;
    return b;
}

uint64_t MeshKey(const MeshRange& m) { return (uint64_t(m.indexStart) << 32) | m.indexCount; }

D3D12_RAYTRACING_GEOMETRY_DESC TriangleGeometry(D3D12_GPU_VIRTUAL_ADDRESS vertices, UINT stride, UINT vertexCount,
                                                D3D12_GPU_VIRTUAL_ADDRESS indices, UINT indexCount)
{
    D3D12_RAYTRACING_GEOMETRY_DESC g = {};
    g.Type = D3D12_RAYTRACING_GEOMETRY_TYPE_TRIANGLES;
    g.Flags = D3D12_RAYTRACING_GEOMETRY_FLAG_NONE; // non-opaque: the shadow query alpha-tests
    g.Triangles.VertexBuffer.StartAddress = vertices;
    g.Triangles.VertexBuffer.StrideInBytes = stride;
    g.Triangles.VertexFormat = DXGI_FORMAT_R32G32B32_FLOAT;
    g.Triangles.VertexCount = vertexCount;
    g.Triangles.IndexBuffer = indices;
    g.Triangles.IndexCount = indexCount;
    g.Triangles.IndexFormat = DXGI_FORMAT_R32_UINT;
    return g;
}

D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_INPUTS BottomLevel(const D3D12_RAYTRACING_GEOMETRY_DESC* g)
{
    D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_INPUTS in = {};
    in.Type = D3D12_RAYTRACING_ACCELERATION_STRUCTURE_TYPE_BOTTOM_LEVEL;
    in.Flags = D3D12_RAYTRACING_ACCELERATION_STRUCTURE_BUILD_FLAG_PREFER_FAST_TRACE;
    in.NumDescs = 1;
    in.DescsLayout = D3D12_ELEMENTS_LAYOUT_ARRAY;
    in.pGeometryDescs = g;
    return in;
}
} // namespace

void Renderer::AppendDeformParameters(D3D12_ROOT_SIGNATURE_DESC& rs, D3D12_ROOT_PARAMETER* storage, UINT capacity)
{
    if (rs.NumParameters + 2 > capacity) throw std::runtime_error("scene root signature: no room for the damage parameters");
    for (UINT k = 0; k < rs.NumParameters; ++k) storage[k] = rs.pParameters[k];
    deformRootSrv_ = rs.NumParameters;
    deformRootConstants_ = rs.NumParameters + 1;
    D3D12_ROOT_PARAMETER& srv = storage[deformRootSrv_];
    srv = {};
    srv.ParameterType = D3D12_ROOT_PARAMETER_TYPE_SRV;
    srv.Descriptor.ShaderRegister = 7; // t7: DeformRecord[]
    srv.ShaderVisibility = D3D12_SHADER_VISIBILITY_VERTEX;
    D3D12_ROOT_PARAMETER& constants = storage[deformRootConstants_];
    constants = {};
    constants.ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
    constants.Constants.ShaderRegister = 3; // b3: record base, first vertex
    constants.Constants.Num32BitValues = 2;
    constants.ShaderVisibility = D3D12_SHADER_VISIBILITY_VERTEX;
    rs.NumParameters += 2;
    rs.pParameters = storage;
}

void Renderer::CreateDeform(const IScene& scene)
{
    // The BLAS CreateRaytracing built: the first draw of each start, with its count.
    initMeshCount_.clear();
    for (const DrawItem& item : scene.Draws())
    {
        if (item.mesh.indexCount == 0) continue;
        bool seen = false;
        for (const auto& e : initMeshCount_) seen |= e.first == item.mesh.indexStart;
        if (!seen) initMeshCount_.push_back({item.mesh.indexStart, item.mesh.indexCount});
    }

    const DeformSet* set = scene.Deformations();
    if (!set || set->instances.empty() || set->vertices.empty()) return;
    ID3D12Device* d = dev_->Get();
    const size_t staticVertices = scene.Vertices().size();
    const std::vector<uint32_t>& indices = scene.Indices();

    deformValid_.assign(set->instances.size(), 0);
    for (size_t i = 0; i < set->instances.size(); ++i)
    {
        const DeformInstance& inst = set->instances[i];
        const bool ok = inst.vertexCount > 0 && size_t(inst.offset) + inst.vertexCount <= set->vertices.size() &&
                        size_t(inst.firstVertex) + inst.vertexCount <= staticVertices;
        deformValid_[i] = ok ? 1 : 0;
        if (!ok)
            LogError("Deform instance %zu out of range (offset %u, first vertex %u, %u vertices; %zu records, %zu "
                     "vertices): drawn undeformed",
                     i, inst.offset, inst.firstVertex, inst.vertexCount, set->vertices.size(), staticVertices);
    }

    // Opaque and glass draws need independent masks in the TLAS. They share
    // one upload but each builds its own BLAS when that upload changes.
    const size_t drawCount = 2 * set->instances.size();
    const size_t bytes = set->vertices.size() * sizeof(DeformVertex);
    for (UINT s = 0; s < Device::kFramesInFlight; ++s)
    {
        DeformSlot& slot = deform_[s];
        slot.records = MakeBuffer(d, bytes, D3D12_HEAP_TYPE_UPLOAD, D3D12_RESOURCE_STATE_GENERIC_READ, false,
                                  L"DeformRecords");
        D3D12_RANGE none = {0, 0};
        CHECK_HR(slot.records->Map(0, &none, reinterpret_cast<void**>(&slot.mapped)));
        slot.capacity = set->vertices.size();
        slot.uploaded.assign(set->instances.size(), 0);
        slot.built.assign(drawCount, 0);
        slot.blas.assign(drawCount, nullptr);
        slot.scratch.assign(drawCount, nullptr);
    }

    deformIndexAddress_.assign(drawCount, 0);
    if (!rtSupported_ || !cmd4_)
    {
        LogInfo("Car damage: %zu deform instances, %.1f MB of records per frame slot (no ray tracing)",
                set->instances.size(), bytes / 1048576.0);
        return;
    }
    ID3D12Device5* d5 = dev_->Get5();
    std::vector<std::pair<uint64_t, size_t>> indexBufferOf; // (first vertex << 32 | index start) -> buffer
    UINT64 blasBytes = 0;
    for (size_t draw = 0; draw < drawCount; ++draw)
    {
        const size_t i = draw / 2;
        const DeformInstance& inst = set->instances[i];
        const MeshRange& mesh = inst.RayMesh(draw % 2 != 0);
        if (!deformValid_[i] || mesh.indexCount < 3 || size_t(mesh.indexStart) + mesh.indexCount > indices.size()) continue;
        const uint64_t key = (uint64_t(inst.firstVertex) << 32) | mesh.indexStart;
        size_t ib = SIZE_MAX;
        for (const auto& e : indexBufferOf)
            if (e.first == key) ib = e.second;
        if (ib == SIZE_MAX)
        {
            std::vector<uint32_t> rebased(mesh.indexCount);
            bool inside = true;
            for (uint32_t k = 0; k < mesh.indexCount; ++k)
            {
                const uint32_t v = indices[mesh.indexStart + k];
                inside &= v >= inst.firstVertex && v - inst.firstVertex < inst.vertexCount;
                rebased[k] = v - inst.firstVertex;
            }
            if (!inside)
            {
                LogError("Deform instance %zu: body triangles outside its records, no BLAS of its own", i);
                continue;
            }
            ComPtr<ID3D12Resource> buf = MakeBuffer(d, rebased.size() * sizeof(uint32_t), D3D12_HEAP_TYPE_UPLOAD,
                                                    D3D12_RESOURCE_STATE_GENERIC_READ, false, L"DeformIndices");
            void* p = nullptr;
            D3D12_RANGE none = {0, 0};
            CHECK_HR(buf->Map(0, &none, &p));
            std::memcpy(p, rebased.data(), rebased.size() * sizeof(uint32_t));
            buf->Unmap(0, nullptr);
            ib = deformIndexBuffers_.size();
            deformIndexBuffers_.push_back(buf);
            indexBufferOf.push_back({key, ib});
        }
        deformIndexAddress_[draw] = deformIndexBuffers_[ib]->GetGPUVirtualAddress();

        const D3D12_RAYTRACING_GEOMETRY_DESC g =
            TriangleGeometry(deform_[0].records->GetGPUVirtualAddress() + UINT64(inst.offset) * sizeof(DeformVertex),
                             sizeof(DeformVertex), inst.vertexCount, deformIndexAddress_[draw], mesh.indexCount);
        const D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_INPUTS in = BottomLevel(&g);
        D3D12_RAYTRACING_ACCELERATION_STRUCTURE_PREBUILD_INFO info = {};
        d5->GetRaytracingAccelerationStructurePrebuildInfo(&in, &info);
        if (info.ResultDataMaxSizeInBytes == 0)
        {
            LogError("Deform instance %zu: no BLAS size from the driver", i);
            deformIndexAddress_[draw] = 0;
            continue;
        }
        for (UINT s = 0; s < Device::kFramesInFlight; ++s)
        {
            deform_[s].blas[draw] = MakeBuffer(d5, info.ResultDataMaxSizeInBytes, D3D12_HEAP_TYPE_DEFAULT,
                                            D3D12_RESOURCE_STATE_RAYTRACING_ACCELERATION_STRUCTURE, true, L"DeformBlas");
            deform_[s].scratch[draw] = MakeBuffer(d5, std::max<UINT64>(info.ScratchDataSizeInBytes, info.UpdateScratchDataSizeInBytes),
                                               D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_UNORDERED_ACCESS, true,
                                               L"DeformBlasScratch");
            blasBytes += info.ResultDataMaxSizeInBytes + info.ScratchDataSizeInBytes;
        }
    }
    LogInfo("Car damage: %zu deform instances, %.1f MB of records per frame slot, %.1f MB of BLAS and scratch",
            set->instances.size(), bytes / 1048576.0, blasBytes / 1048576.0);
}

void Renderer::ReleaseDeform()
{
    for (DeformSlot& s : deform_)
    {
        if (s.records && s.mapped) s.records->Unmap(0, nullptr);
        s = DeformSlot{};
    }
    deformValid_.clear();
    deformIndexBuffers_.clear();
    deformIndexAddress_.clear();
    deformDrawChecked_.clear();
    initMeshCount_.clear();
    lateBlas_.clear();
    retiredScratch_.clear();
}

bool Renderer::SyncDeformRecords(const DeformSet& set, UINT slot, uint32_t instance)
{
    DeformSlot& s = deform_[slot];
    if (!s.mapped || instance >= s.uploaded.size() || instance >= set.instances.size() || !deformValid_[instance])
        return false;
    const DeformInstance& inst = set.instances[instance];
    if (size_t(inst.offset) + inst.vertexCount > s.capacity || size_t(inst.offset) + inst.vertexCount > set.vertices.size())
        return false;
    if (s.uploaded[instance] != inst.version)
    {
        std::memcpy(s.mapped + size_t(inst.offset) * sizeof(DeformVertex), &set.vertices[inst.offset],
                    size_t(inst.vertexCount) * sizeof(DeformVertex));
        s.uploaded[instance] = inst.version;
    }
    return true;
}

void Renderer::BindDeform(const IScene& scene, UINT slot)
{
    // Scratch of BLAS built on demand in earlier frames: free once those frames have finished.
    const uint64_t frame = dev_->FrameNumber();
    retiredScratch_.erase(std::remove_if(retiredScratch_.begin(), retiredScratch_.end(),
                                         [&](const auto& e) { return e.first + Device::kFramesInFlight <= frame; }),
                          retiredScratch_.end());

    const DeformSet* set = scene.Deformations();
    D3D12_GPU_VIRTUAL_ADDRESS records = vbView_.BufferLocation; // any valid buffer: not read without records
    if (set && deform_[slot].mapped)
    {
        if (set->instances.size() == deform_[slot].uploaded.size())
        {
            for (uint32_t i = 0; i < static_cast<uint32_t>(set->instances.size()); ++i) SyncDeformRecords(*set, slot, i);
            records = deform_[slot].records->GetGPUVirtualAddress();
        }
        else if (!deformErrorLogged_)
        {
            LogError("Deform set changed after init (%zu instances, %zu at init): cars drawn undeformed",
                     set->instances.size(), deform_[slot].uploaded.size());
            deformErrorLogged_ = true;
        }
    }
    dev_->Cmd()->SetGraphicsRootShaderResourceView(deformRootSrv_, records);
    deformBound_ = records;
}

bool Renderer::DeformDrawValid(const IScene& scene, const DrawItem& item)
{
    const DeformSet* set = scene.Deformations();
    if (item.deform == kNoDeform || !set || item.deform >= set->instances.size() || item.deform >= deformValid_.size() ||
        !deformValid_[item.deform] || !deform_[0].mapped || set->instances.size() != deform_[0].uploaded.size())
        return false;
    if (item.mesh.indexCount == 0) return true;
    // Once per (mesh, instance): every index of the draw must address the instance's records.
    const uint64_t key = (uint64_t(item.mesh.indexStart) << 32) ^ (uint64_t(item.mesh.indexCount) << 8) ^ item.deform;
    for (const auto& e : deformDrawChecked_)
        if (e.first == key) return e.second;
    const DeformInstance& inst = set->instances[item.deform];
    const std::vector<uint32_t>& indices = scene.Indices();
    bool ok = size_t(item.mesh.indexStart) + item.mesh.indexCount <= indices.size();
    for (uint32_t k = 0; ok && k < item.mesh.indexCount; ++k)
    {
        const uint32_t v = indices[item.mesh.indexStart + k];
        ok = v >= inst.firstVertex && v - inst.firstVertex < inst.vertexCount;
    }
    if (!ok)
        LogError("Draw of indices %u..%u uses vertices outside deform instance %u: drawn undeformed",
                 item.mesh.indexStart, item.mesh.indexStart + item.mesh.indexCount, item.deform);
    deformDrawChecked_.push_back({key, ok});
    return ok;
}

void Renderer::SetDeformConstants(const IScene& scene, const DrawItem& item)
{
    uint32_t c[2] = {kNoDeform, 0u};
    if (item.deform != kNoDeform && DeformDrawValid(scene, item))
    {
        const DeformInstance& inst = scene.Deformations()->instances[item.deform];
        c[0] = inst.offset;
        c[1] = inst.firstVertex;
    }
    dev_->Cmd()->SetGraphicsRoot32BitConstants(deformRootConstants_, 2, c, 0);
}

D3D12_GPU_VIRTUAL_ADDRESS Renderer::BlasFor(const IScene& scene, const DrawItem& item, UINT slot)
{
    // Deformed car: its own BLAS for this slot, rebuilt when the records changed.
    const DeformSet* set = scene.Deformations();
    if (item.deform != kNoDeform && DeformDrawValid(scene, item))
    {
        const uint32_t i = item.deform;
        const DeformInstance& inst = set->instances[i];
        const bool isGlass = (item.flags & kDrawCarGlass) != 0;
        const MeshRange& mesh = inst.RayMesh(isGlass);
        if (item.mesh.indexStart != mesh.indexStart || item.mesh.indexCount != mesh.indexCount)
            return 0; // lamps drawn over a deformed body: the body's BLAS covers the shape
        const size_t draw = size_t(i) * 2 + size_t(isGlass);
        DeformSlot& s = deform_[slot];
        if (draw < deformIndexAddress_.size() && deformIndexAddress_[draw] && s.blas[draw] && SyncDeformRecords(*set, slot, i))
        {
            if (s.built[draw] != inst.version)
            {
                const D3D12_RAYTRACING_GEOMETRY_DESC g =
                    TriangleGeometry(s.records->GetGPUVirtualAddress() + UINT64(inst.offset) * sizeof(DeformVertex),
                                     sizeof(DeformVertex), inst.vertexCount, deformIndexAddress_[draw], mesh.indexCount);
                D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC desc = {};
                desc.Inputs = BottomLevel(&g);
                desc.DestAccelerationStructureData = s.blas[draw]->GetGPUVirtualAddress();
                desc.ScratchAccelerationStructureData = s.scratch[draw]->GetGPUVirtualAddress();
                cmd4_->BuildRaytracingAccelerationStructure(&desc, 0, nullptr);
                const D3D12_RESOURCE_BARRIER b = AccelerationBarrier(s.blas[draw].Get());
                cmd4_->ResourceBarrier(1, &b);
                s.built[draw] = inst.version;
            }
            return s.blas[draw]->GetGPUVirtualAddress();
        }
        // No BLAS of its own: the static shape below.
    }

    // Static meshes: the BLAS built at init when start and count match it.
    for (const auto& e : initMeshCount_)
    {
        if (e.first != item.mesh.indexStart) continue;
        if (e.second == item.mesh.indexCount)
            for (const auto& b : blasByMesh_)
                if (b.first == item.mesh.indexStart) return b.second;
        break;
    }
    // Otherwise one built now from the static buffers (debris panels: parts of a body range).
    const uint64_t key = MeshKey(item.mesh);
    for (const auto& e : lateBlas_)
        if (e.first == key) return e.second->GetGPUVirtualAddress();
    if (item.mesh.indexCount < 3 || size_t(item.mesh.indexStart) + item.mesh.indexCount > scene.Indices().size()) return 0;
    ID3D12Device5* d5 = dev_->Get5();
    const D3D12_RAYTRACING_GEOMETRY_DESC g =
        TriangleGeometry(vbView_.BufferLocation, sizeof(Vertex), vbView_.SizeInBytes / sizeof(Vertex),
                         ibView_.BufferLocation + UINT64(item.mesh.indexStart) * sizeof(uint32_t), item.mesh.indexCount);
    D3D12_BUILD_RAYTRACING_ACCELERATION_STRUCTURE_DESC desc = {};
    desc.Inputs = BottomLevel(&g);
    D3D12_RAYTRACING_ACCELERATION_STRUCTURE_PREBUILD_INFO info = {};
    d5->GetRaytracingAccelerationStructurePrebuildInfo(&desc.Inputs, &info);
    if (info.ResultDataMaxSizeInBytes == 0) return 0;
    ComPtr<ID3D12Resource> result = MakeBuffer(d5, info.ResultDataMaxSizeInBytes, D3D12_HEAP_TYPE_DEFAULT,
                                               D3D12_RESOURCE_STATE_RAYTRACING_ACCELERATION_STRUCTURE, true, L"LateBlas");
    ComPtr<ID3D12Resource> scratch = MakeBuffer(d5, info.ScratchDataSizeInBytes, D3D12_HEAP_TYPE_DEFAULT,
                                                D3D12_RESOURCE_STATE_UNORDERED_ACCESS, true, L"LateBlasScratch");
    desc.DestAccelerationStructureData = result->GetGPUVirtualAddress();
    desc.ScratchAccelerationStructureData = scratch->GetGPUVirtualAddress();
    cmd4_->BuildRaytracingAccelerationStructure(&desc, 0, nullptr);
    const D3D12_RESOURCE_BARRIER b = AccelerationBarrier(result.Get());
    cmd4_->ResourceBarrier(1, &b);
    lateBlas_.push_back({key, result});
    retiredScratch_.push_back({dev_->FrameNumber(), scratch});
    if (lateBlas_.size() <= 8 || lateBlas_.size() % 50 == 0)
        LogInfo("Ray tracing: BLAS built on demand for indices %u..%u (%zu so far)", item.mesh.indexStart,
                item.mesh.indexStart + item.mesh.indexCount, lateBlas_.size());
    return result->GetGPUVirtualAddress();
}
