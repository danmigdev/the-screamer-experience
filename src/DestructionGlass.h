#pragma once

#include "Scene.h"

#include <array>

namespace destruction
{
inline constexpr DirectX::XMFLOAT3 kChipHalf{0.045f, 0.003f, 0.028f};

// Window, headlamp and tail lamp. Each shard has two shallow, faceted faces
// meeting at a sharp edge. Split normals keep glints moving as the shard tumbles.
inline std::array<MeshRange, 3> AddGlassChips(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices)
{
    using namespace DirectX;
    struct Shard
    {
        XMFLOAT2 outline[5]; // in the XZ plane, in units of the collision half extents
        uint32_t face, shade, edge;
    };
    constexpr auto rgb = [](uint32_t r, uint32_t g, uint32_t b) { return r | (g << 8) | (b << 16) | 0xff000000u; };
    static constexpr Shard shapes[] = {
        {{{-1, -0.77f}, {-0.48f, -1}, {1, 0.32f}, {0.55f, 0.68f}, {-0.18f, 1}},
         rgb(137, 189, 199), rgb(55, 102, 119), rgb(222, 255, 249)},
        {{{-1, -0.28f}, {-0.13f, -1}, {1, -0.80f}, {0.28f, 0.78f}, {-0.38f, 1}},
         rgb(205, 215, 229), rgb(105, 121, 142), rgb(255, 252, 235)},
        {{{-1, 0.66f}, {-0.68f, -1}, {0.55f, -0.33f}, {1, 0.03f}, {0.66f, 1}},
         rgb(207, 27, 21), rgb(104, 7, 17), rgb(255, 138, 99)},
    };

    auto corner = [](XMFLOAT2 p) { return XMFLOAT3(p.x * kChipHalf.x, 0, p.y * kChipHalf.z); };
    auto facet = [&](XMFLOAT3 a, XMFLOAT3 b, float height, uint32_t colour, uint32_t edge) {
        const XMFLOAT3 tip(0, height, 0);
        const XMVECTOR p = XMLoadFloat3(&a);
        XMFLOAT3 n;
        XMStoreFloat3(&n, XMVector3Normalize(XMVector3Cross(XMLoadFloat3(&tip) - p, XMLoadFloat3(&b) - p)));
        const auto first = uint32_t(vertices.size());
        vertices.push_back({a, n, {}, edge, kPatternFlat});
        vertices.push_back({tip, n, {}, colour, kPatternFlat});
        vertices.push_back({b, n, {}, colour, kPatternFlat});
        indices.insert(indices.end(), {first, first + 1, first + 2});
    };
    std::array<MeshRange, 3> meshes{};
    for (size_t i = 0; i < meshes.size(); ++i)
    {
        const auto& shard = shapes[i];
        const auto start = uint32_t(indices.size());
        for (size_t j = 0; j < std::size(shard.outline); ++j)
        {
            const auto a = corner(shard.outline[j]);
            const auto b = corner(shard.outline[(j + 1) % std::size(shard.outline)]);
            facet(a, b, kChipHalf.y, j == 1 ? shard.shade : shard.face, shard.edge);
            facet(b, a, -kChipHalf.y, j == 3 ? shard.shade : shard.face, shard.edge);
        }
        meshes[i] = {start, uint32_t(indices.size()) - start};
    }
    return meshes;
}
}
