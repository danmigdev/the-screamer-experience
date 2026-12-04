#include "Surfaces.h"

#include "Common.h"

#include <algorithm>
#include <cmath>
#include <cstring>

namespace
{
struct ChunkBytes
{
    const uint8_t* d;
    size_t n, p = 0;
    bool ok = true;

    void Bytes(void* dst, size_t k)
    {
        if (!ok || p > n || k > n - p)
        {
            ok = false;
            return;
        }
        std::memcpy(dst, d + p, k);
        p += k;
    }
    uint32_t U32()
    {
        uint32_t v = 0;
        Bytes(&v, 4);
        return v;
    }
    uint8_t U8()
    {
        uint8_t v = 0;
        Bytes(&v, 1);
        return v;
    }
    float F32()
    {
        float v = 0;
        Bytes(&v, 4);
        return v;
    }
};

const char* const kClassNames[] = {"none", "asphalt", "asphalt_wet", "asphalt_broken", "asphalt_snowy", "concrete",
                                   "cobbles", "cobbles_icy", "gravel", "dirt", "hard_earth", "grass", "grass_wet",
                                   "grass_dirt", "mud", "sand", "snow", "wood", "water", "rock", "metal"};
static_assert(sizeof(kClassNames) / sizeof(kClassNames[0]) == size_t(SurfaceClass::Count), "class names");
} // namespace

const char* SurfaceClassName(SurfaceClass c)
{
    const size_t i = static_cast<size_t>(c);
    return i < size_t(SurfaceClass::Count) ? kClassNames[i] : "?";
}

uint8_t SurfaceData::EntryOfMaterial(uint32_t texBase, uint32_t texSize) const
{
    const uint64_t key = (uint64_t(texBase) << 32) | texSize;
    const auto it = std::lower_bound(materialKeys.begin(), materialKeys.end(), key);
    if (it == materialKeys.end() || *it != key) return 0;
    return static_cast<uint8_t>(materialEntries[size_t(it - materialKeys.begin())]);
}

uint8_t SurfaceData::EntryOfTriangle(uint32_t tri, uint32_t texBase, uint32_t texSize) const
{
    if (perFace && tri < faceIds.size()) return faceIds[tri];
    return EntryOfMaterial(texBase, texSize);
}

bool ParseSurfaceChunk(const uint8_t* data, size_t size, SurfaceData& out, size_t& used)
{
    used = 0;
    out = SurfaceData{};
    if (!data) return false;
    SurfaceData parsed;
    ChunkBytes r{data, size};
    char magic[4] = {};
    r.Bytes(magic, 4);
    if (!r.ok || std::memcmp(magic, "SURF", 4) != 0) return false;
    const uint32_t version = r.U32();
    const uint32_t bytes = r.U32();
    if (!r.ok || version != 1 || bytes < 12 || bytes > size) return false;
    r.n = bytes; // never read past the chunk
    parsed.game = r.U32();
    parsed.defaultTyre = r.U32();
    parsed.trackStart = r.U32();
    parsed.trackTriangles = r.U32();
    const uint32_t entries = r.U32();
    if (!r.ok || parsed.game > 3 || parsed.defaultTyre > 2 ||
        parsed.trackTriangles > 10000000 || entries == 0 || entries > 255 ||
        size_t(entries) * 48 > r.n - r.p) return false;
    parsed.entries.resize(entries);
    for (SurfaceEntry& e : parsed.entries)
    {
        e.cls = static_cast<SurfaceClass>(r.U8());
        e.flags = r.U8();
        e.smoke = r.U8();
        e.dispersion = r.U8();
        e.rollSound = r.U8();
        e.skidSound = r.U8();
        e.bump = r.U8();
        e.kind = static_cast<int8_t>(r.U8());
        for (float& g : e.grip) g = r.F32();
        for (float& g : e.gripRaw) g = r.F32();
        char name[17] = {};
        r.Bytes(name, 16);
        e.name = name;
        if (!r.ok || static_cast<size_t>(e.cls) >= size_t(SurfaceClass::Count)) return false;
        for (float g : e.grip) if (!std::isfinite(g) || g < 0) return false;
        for (float g : e.gripRaw) if (!std::isfinite(g) || g < 0) return false;
    }
    if (parsed.entries.front().cls != SurfaceClass::None) return false;
    const uint32_t runs = r.U32();
    if (!r.ok || size_t(runs) * 4 > r.n - r.p) return false;
    const size_t runStart = r.p;
    size_t faces = 0;
    // Validate compressed totals before allocating the expanded per-face table.
    for (uint32_t k = 0; k < runs; ++k)
    {
        const uint32_t run = r.U32();
        const uint32_t count = run >> 8;
        const uint8_t entry = static_cast<uint8_t>(run & 0xFF);
        if (count == 0 || entry >= entries || count > parsed.trackTriangles - faces) return false;
        faces += count;
    }
    if (faces != parsed.trackTriangles) return false;
    const uint32_t materials = r.U32();
    if (!r.ok || size_t(materials) * 12 > r.n - r.p) return false;
    std::vector<std::pair<uint64_t, uint16_t>> mats(materials);
    for (auto& m : mats)
    {
        const uint32_t base = r.U32();
        const uint32_t texSize = r.U32();
        const uint32_t e = r.U32(); // u16 entry, u16 0
        m = {(uint64_t(base) << 32) | texSize, static_cast<uint16_t>(e & 0xFFFF)};
        if (e >= entries) return false;
    }
    if (!r.ok || r.p != bytes) return false;
    std::sort(mats.begin(), mats.end());
    for (const auto& m : mats)
    {
        if (!parsed.materialKeys.empty() && parsed.materialKeys.back() == m.first) return false;
        parsed.materialKeys.push_back(m.first);
        parsed.materialEntries.push_back(m.second);
    }
    ChunkBytes encoded{data + runStart, size_t(runs) * 4};
    parsed.faceIds.reserve(faces);
    for (uint32_t k = 0; k < runs; ++k)
    {
        const uint32_t run = encoded.U32();
        parsed.faceIds.insert(parsed.faceIds.end(), run >> 8, static_cast<uint8_t>(run & 0xFF));
    }
    out = std::move(parsed);
    used = bytes;
    return true;
}

void LogSurfaceTable(const SurfaceData& s)
{
    static const char* const kGames[] = {"?", "Screamer", "Screamer 2", "Screamer Rally"};
    static const char* const kTyres[] = {"slick", "rain", "snow"};
    std::vector<uint32_t> count(s.entries.size(), 0);
    for (uint8_t id : s.faceIds) ++count[id];
    LogInfo("Surfaces (SURF): %s, default tyre %s, %zu entries, %zu material fallbacks, per-face ids for %u track "
            "triangles (%s)",
            kGames[s.game < 4 ? s.game : 0], kTyres[s.defaultTyre % 3], s.entries.size(), s.materialKeys.size(),
            s.trackTriangles, s.perFace ? "match the track part" : "track part changed: material fallback");
    for (size_t k = 0; k < s.entries.size(); ++k)
    {
        const SurfaceEntry& e = s.entries[k];
        std::string flags;
        if (e.flags & kSurfaceRoad) flags += " road";
        if (e.flags & kSurfaceVerge) flags += " verge";
        if (e.flags & kSurfaceCovered) flags += " covered";
        if (e.flags & kSurfaceOffroad) flags += " offroad";
        if (e.flags & kSurfaceRough) flags += " rough";
        if (e.flags & kSurfaceDerived) flags += " derived";
        LogInfo("  surface %2zu %-15s %-14s kind %3d grip %.2f %.2f %.2f bump %u smoke %u/%u sound %u/%u%s: %u triangles",
                k, e.name.c_str(), SurfaceClassName(e.cls), int(e.kind), e.grip[0], e.grip[1], e.grip[2],
                unsigned(e.bump), unsigned(e.smoke), unsigned(e.dispersion), unsigned(e.rollSound),
                unsigned(e.skidSound), flags.c_str(), count[k]);
    }
}
