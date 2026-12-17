#pragma once

#include "Scene.h"

#include <string>
#include <unordered_map>
#include <vector>

// The optional second paint of one installed body. Keep stock content usable
// when the generation predates this table or the file is incomplete.
struct S1Paint
{
    struct Colour
    {
        uint32_t index, original, alternate;
    };
    uint32_t model = 0, atlasWidth = 0, atlasHeight = 0, cockpitVertices = 0;
    std::unordered_map<uint64_t, uint32_t> materials;
    std::vector<Colour> colours;

    bool Load(const std::wstring& track);
    bool Decode(const std::vector<uint8_t>& bytes, const std::string& art);
    bool Matches(uint32_t w, uint32_t h) const { return atlasWidth == w && atlasHeight == h; }

    // Copy an index range into the same buffers, reusing unmodified vertices.
    // Apply exterior material keys or a cockpit colour change, never both.
    using MaterialIndex = std::unordered_map<uint64_t, uint32_t>;
    MeshRange Copy(MeshRange mesh, std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                   const MaterialIndex* hd, size_t cockpitStart = SIZE_MAX) const;
};
