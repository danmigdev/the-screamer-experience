#include "S1Paint.h"
#include "S1Scenery.h"

#include <algorithm>
#include <cstring>
#include <filesystem>
#include <fstream>

namespace
{
constexpr uint32_t kHeader = 40, kMaxChanges = 131072;
constexpr size_t kMaxBytes = kHeader + 12 * (kHdMaterialMask + kMaxChanges);
uint64_t Key(uint32_t base, uint32_t size) { return (uint64_t(base) << 32) | size; }
}

bool S1Paint::Load(const std::wstring& track)
{
    const auto name = S1TrackArtStem(track);
    const auto path = std::filesystem::path(track).parent_path() / (name + L"_hd_paint.bin");
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    if (!in || in.tellg() < kHeader || uint64_t(in.tellg()) > kMaxBytes) return false;
    std::vector<uint8_t> bytes(static_cast<size_t>(in.tellg()));
    in.seekg(0);
    if (!in.read(reinterpret_cast<char*>(bytes.data()), bytes.size())) return false;
    std::string id;
    for (wchar_t c : name)
    {
        if (c > 127) return false;
        id.push_back(static_cast<char>(c));
    }
    return Decode(bytes, id);
}

bool S1Paint::Decode(const std::vector<uint8_t>& bytes, const std::string& art)
{
    if (bytes.size() < kHeader || std::memcmp(bytes.data(), "SPNT", 4) || art.empty() || art.size() >= 8) return false;
    size_t pos = 4;
    auto read = [&]() {
        uint32_t value;
        std::memcpy(&value, bytes.data() + pos, 4);
        pos += 4;
        return value;
    };
    const uint32_t version = read();
    if (version != 1 && version != 2) return false;
    std::string name = art;
    name.resize(8, 0);
    if (_strnicmp(name.c_str(), reinterpret_cast<const char*>(bytes.data() + pos), 8)) return false;
    pos += 8;
    S1Paint next;
    const uint32_t ids = read();
    if ((version == 1 && ids >= 16) || (version == 2 && (!ids || ids > 0xffff))) return false;
    next.cockpitMask = version == 1 ? 1u << ids : ids;
    next.atlasWidth = read();
    next.atlasHeight = read();
    const uint32_t count = read();
    next.cockpitVertices = read();
    const uint32_t changed = read();
    if (next.atlasWidth != 256 || next.atlasHeight == 0 || !count || count > kHdMaterialMask ||
        changed > kMaxChanges || changed > next.cockpitVertices || bytes.size() != kHeader + 12 * (count + changed))
        return false;
    const uint64_t texels = uint64_t(next.atlasWidth) * next.atlasHeight;
    uint64_t previous = 0;
    for (uint32_t i = 0; i < count; ++i)
    {
        const uint32_t base = read(), size = read(), other = read();
        // Addresses are linear. A tile may cross a row in the packed source.
        const uint32_t u = size & 65535, v = size >> 16;
        const uint64_t last = uint64_t(v) * next.atlasWidth + u;
        if (u >= next.atlasWidth || last + std::max(base, other) >= texels || other == base ||
            (i && Key(base, size) <= previous)) return false;
        previous = Key(base, size);
        next.materials.emplace(previous, other);
    }
    for (uint32_t i = 0; i < changed; ++i)
    {
        const Colour c{read(), read(), read()};
        if (c.index >= next.cockpitVertices || (i && c.index <= next.colours.back().index)) return false;
        next.colours.push_back(c);
    }
    *this = std::move(next);
    return true;
}

bool S1Paint::HasExterior(MeshRange mesh, const std::vector<Vertex>& vertices,
                          const std::vector<uint32_t>& indices) const
{
    // Test the stock atlas addresses before compacting the car row or replacing
    // any race materials. A cockpit delta alone says nothing about a body.
    const size_t end = size_t(mesh.indexStart) + mesh.indexCount;
    if (end > indices.size() || mesh.indexCount % 3) return false;
    bool found = false;
    for (size_t i = mesh.indexStart; i < end; ++i)
    {
        if (indices[i] >= vertices.size()) return false;
        const Vertex& v = vertices[indices[i]];
        if (!found && IsAtlasPattern(v.pattern & 255) && materials.count(Key(v.texBase, v.texSize))) found = true;
    }
    return found;
}

MeshRange S1Paint::Copy(MeshRange mesh, std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                        const MaterialIndex* hd, size_t cockpitStart) const
{
    if (!mesh.indexCount) return {};
    MeshRange copy{uint32_t(indices.size()), mesh.indexCount};
    std::unordered_map<uint32_t, uint32_t> moved;
    for (uint32_t i = 0; i < mesh.indexCount; ++i)
    {
        const uint32_t old = indices[mesh.indexStart + i];
        auto entry = moved.emplace(old, old);
        if (entry.second)
        {
            Vertex v = vertices[old];
            bool change = false;
            if (cockpitStart != SIZE_MAX && old >= cockpitStart)
            {
                const size_t local = old - cockpitStart;
                auto c = std::lower_bound(colours.begin(), colours.end(), local,
                    [](const Colour& a, size_t b) { return a.index < b; });
                if (c != colours.end() && c->index == local && v.color == c->original)
                {
                    v.color = c->alternate;
                    change = true;
                }
            }
            else if (cockpitStart == SIZE_MAX && IsAtlasPattern(v.pattern & 255))
            {
                auto p = materials.find(Key(v.texBase, v.texSize));
                if (p != materials.end())
                {
                    v.texBase = p->second;
                    v.pattern &= ~(kHdMaterialMask << 16);
                    if (hd)
                    {
                        auto h = hd->find(Key(v.texBase, v.texSize));
                        if (h != hd->end()) v.pattern |= h->second << 16;
                    }
                    change = true;
                }
            }
            if (change)
            {
                entry.first->second = uint32_t(vertices.size());
                vertices.push_back(v);
            }
        }
        indices.push_back(entry.first->second);
    }
    return copy;
}
