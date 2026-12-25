#pragma once

#include "Scene.h"

#include <cfloat>
#include <cmath>

namespace beamShadow
{
// BeamClip in Scene.hlsl uses a square, reversed infinite projection. Test the
// complete tile rather than the illuminated cone. No camera or far-distance cut.
struct Frustum
{
    DirectX::XMVECTOR origin;
    DirectX::XMVECTOR planes[5];
    bool camera = false;

    // Unjittered scene projection. x, y and w are dot products of the
    // eye-relative position with the corresponding columns of viewProj.
    Frustum(const DirectX::XMFLOAT3& eye, DirectX::FXMMATRIX viewProj)
    {
        using namespace DirectX;
        camera = true;
        origin = XMLoadFloat3(&eye);
        const XMMATRIX m = XMMatrixTranspose(viewProj);
        planes[0] = m.r[3];
        planes[1] = m.r[3] + m.r[0];
        planes[2] = m.r[3] - m.r[0];
        planes[3] = m.r[3] + m.r[1];
        planes[4] = m.r[3] - m.r[1];
    }

    Frustum(const DirectX::XMFLOAT4& lamp, const DirectX::XMFLOAT4& direction)
    {
        using namespace DirectX;
        origin = XMLoadFloat4(&lamp);
        const XMVECTOR axis = XMLoadFloat4(&direction);
        const XMVECTOR vertical = std::abs(direction.y) < 0.99f ? g_XMIdentityR1 : g_XMIdentityR2;
        const XMVECTOR right = XMVector3Normalize(XMVector3Cross(vertical, axis));
        const XMVECTOR up = XMVector3Cross(axis, right);
        planes[0] = axis;
        planes[1] = axis + right * 1.65f;
        planes[2] = axis - right * 1.65f;
        planes[3] = axis + up * 1.65f;
        planes[4] = axis - up * 1.65f;
    }
};

struct Box
{
    DirectX::XMVECTOR center{}, extent{};

    Box Transform(const DirectX::XMFLOAT4X4& pose) const
    {
        using namespace DirectX;
        const XMMATRIX m = XMLoadFloat4x4(&pose);
        return {XMVector3Transform(center, m),
                XMVectorAbs(m.r[0]) * XMVectorSplatX(extent) +
                XMVectorAbs(m.r[1]) * XMVectorSplatY(extent) +
                XMVectorAbs(m.r[2]) * XMVectorSplatZ(extent)};
    }

    bool Outside(const Frustum& beam) const
    {
        using namespace DirectX;
        const XMVECTOR delta = center - beam.origin;
        for (const XMVECTOR& plane : beam.planes)
        {
            // The plane's most positive box corner must still be outside.
            // Retain a margin for CPU/GPU rounding and ignore the near clip.
            const XMVECTOR farthest = XMVector3Dot(plane, delta) + XMVector3Dot(XMVectorAbs(plane), extent);
            if (XMVectorGetX(farthest) < -0.02f) return true;
        }
        return false;
    }
};

// Cache the indexed model-space bounds, never a camera or lamp decision.
// Moving draws get a new world box each frame, even when the mesh is unchanged.
struct Caster
{
    Box local{}, world{};
    MeshRange mesh{};
    uint32_t deform = ~0u;
    uint64_t version = 0;
    uint32_t firstVertex = 0, lastVertex = 0;
    bool valid = false, alpha = false, crowd = false;

    bool Outside(const Frustum& view) const
    {
        // VSMain displaces spectators, unlike VSBeam. Their rest pose cannot
        // reject a camera draw, even when only one triangle in the group moves.
        return valid && !(view.camera && crowd) && world.Outside(view);
    }

    bool Opaque() const { return valid && !alpha; }

    void Invalidate(bool indexBuffer, uint32_t first, uint32_t count)
    {
        if (!valid || !count) return;
        const uint64_t start = indexBuffer ? mesh.indexStart : firstVertex;
        const uint64_t end = indexBuffer ? start + mesh.indexCount : uint64_t(lastVertex) + 1;
        if (start < uint64_t(first) + count && first < end) *this = {};
    }

    bool Measure(const DrawItem& item, const std::vector<uint32_t>& indices, const std::vector<Vertex>& vertices,
                 const DeformSet* set)
    {
        using namespace DirectX;
        if (!mesh.indexCount || size_t(mesh.indexStart) + mesh.indexCount > indices.size()) return false;
        const DeformInstance* inst = set ? &set->instances[item.deform] : nullptr;
        alpha = crowd = false;
        firstVertex = ~0u;
        lastVertex = 0;
        XMVECTOR lo = XMVectorReplicate(FLT_MAX), hi = -lo;
        for (size_t i = mesh.indexStart; i < size_t(mesh.indexStart) + mesh.indexCount; ++i)
        {
            const uint32_t v = indices[i];
            if (v >= vertices.size()) return false;
            firstVertex = std::min(firstVertex, v);
            lastVertex = std::max(lastVertex, v);
            const uint32_t pattern = vertices[v].pattern & 255u;
            alpha |= pattern == kPatternAtlasAlpha;
            crowd |= pattern == kPatternCrowd;
            const XMFLOAT3* pos = &vertices[v].pos;
            if (inst)
            {
                if (v < inst->firstVertex || v - inst->firstVertex >= inst->vertexCount) return false;
                const size_t index = size_t(inst->offset) + (v - inst->firstVertex);
                if (index >= set->vertices.size()) return false;
                const DeformVertex& record = set->vertices[index];
                // DamageCulledPosition moves a hidden vertex in clip space.
                if (record.damage & (4u << 24)) return false;
                pos = &record.pos;
            }
            const XMVECTOR p = XMLoadFloat3(pos);
            lo = XMVectorMin(lo, p);
            hi = XMVectorMax(hi, p);
        }
        local = {(lo + hi) * 0.5f, (hi - lo) * 0.5f};
        return true;
    }

    void Update(const DrawItem& item, const std::vector<uint32_t>& indices, const std::vector<Vertex>& vertices,
                const DeformSet* set)
    {
        if (item.deform == ~0u) set = nullptr;
        else if (!set || item.deform >= set->instances.size())
        {
            *this = {};
            return;
        }
        const uint64_t revision = set ? set->instances[item.deform].version : 0;
        if (mesh.indexStart != item.mesh.indexStart || mesh.indexCount != item.mesh.indexCount ||
            deform != item.deform || version != revision)
        {
            mesh = item.mesh;
            deform = item.deform;
            version = revision;
            valid = Measure(item, indices, vertices, set);
        }
        if (valid) world = local.Transform(item.DisplayWorld());
    }
};

// The static track is one draw. Keep the original triangle order, vertex IDs
// and alpha tests, and combine adjacent surviving groups in each lamp pass.
struct Track
{
    static constexpr uint32_t kIndices = 1024 * 3;
    std::vector<Caster> groups;

    void Update(const DrawItem& item, const std::vector<uint32_t>& indices, const std::vector<Vertex>& vertices)
    {
        DrawItem part = item;
        groups.resize((size_t(item.mesh.indexCount) + kIndices - 1) / kIndices);
        uint32_t remaining = item.mesh.indexCount;
        for (auto& group : groups)
        {
            part.mesh.indexCount = std::min(remaining, kIndices);
            group.Update(part, indices, vertices, nullptr);
            part.mesh.indexStart += part.mesh.indexCount;
            remaining -= part.mesh.indexCount;
        }
    }

    template<class Draw>
    uint32_t Submit(const Frustum& beam, Draw draw, bool splitAlpha = false) const
    {
        uint32_t submitted = 0;
        MeshRange visible{};
        bool solid = false;
        for (const auto& group : groups)
        {
            const bool outside = group.Outside(beam);
            const bool opaque = splitAlpha && group.Opaque();
            if (visible.indexCount && (outside || solid != opaque))
            {
                draw(visible, solid);
                visible.indexCount = 0;
            }
            if (outside) continue;
            solid = opaque;
            if (!visible.indexCount) visible.indexStart = group.mesh.indexStart;
            visible.indexCount += group.mesh.indexCount;
            submitted += group.mesh.indexCount;
        }
        if (visible.indexCount) draw(visible, solid);
        return submitted;
    }
};
} // namespace beamShadow
