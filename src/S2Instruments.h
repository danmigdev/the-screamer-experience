#pragma once

#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <vector>

namespace s2view
{
struct Instruments
{
    bool measured = false;
    float separation = 0.f; // horizontal distance / sum of radii
    float ratio = 1.f;      // secondary / primary radius
    float drop = 0.f;       // positive down, in primary radii
    bool reversed = false;  // secondary on the left
};

// Optional owner-ordered proportions from tools/s2/s2_instruments.py. The
// checksum covers the scene header and all part records (including the four
// wheel pivots per owner) and the sidecar payload. Missing or stale data
// always falls back to the geometric fit, including after a roster swap.
inline std::vector<Instruments> LoadInstruments(const std::filesystem::path& track,
                                              const std::filesystem::path& directory = {}) noexcept
{
    try
    {
        const auto folder = directory.empty() ? track.parent_path() : directory;
        auto file = folder / track.stem();
        file += "_instruments.bin";
        if (!std::filesystem::is_regular_file(file)) return {};
        std::ifstream side(file, std::ios::binary);
        std::uint32_t count, expected;
        char magic[4];
        if (!side.read(magic, 4) || std::memcmp(magic, "S2I1", 4) ||
            !side.read(reinterpret_cast<char*>(&count), 4) || count == 0 || count > 16 ||
            !side.read(reinterpret_cast<char*>(&expected), 4)) return {};
        std::uint32_t sum = 2166136261u;
        auto read = [&](std::ifstream& in, void* buffer, int bytes) {
            if (!in.read(static_cast<char*>(buffer), bytes)) return false;
            for (int i = 0; i < bytes; ++i) sum = (sum ^ static_cast<unsigned char*>(buffer)[i]) * 16777619u;
            return true;
        };
        std::ifstream scene(track, std::ios::binary);
        std::uint32_t header[15];
        if (!read(scene, header, 60) || std::memcmp(header, "SCRM", 4) || header[1] != 5 ||
            !header[4] || header[4] > 4096) return {};
        std::uint32_t owners = 0;
        for (std::uint32_t i = 0; i < header[4]; ++i)
        {
            std::uint32_t part[16];
            if (!read(scene, part, 64)) return {};
            if (part[10] != 1) continue;
            if (part[11] >= count || (owners & (1u << part[11]))) return {};
            owners |= 1u << part[11];
        }
        if (owners != (1u << count) - 1) return {};
        std::vector<Instruments> result(count);
        for (auto& pair : result)
        {
            std::uint32_t reversed;
            if (!read(side, &pair.separation, 4) || !read(side, &pair.ratio, 4) ||
                !read(side, &pair.drop, 4) || !read(side, &reversed, 4) || reversed > 1 ||
                !(pair.separation >= .1f && pair.separation <= 5.f && pair.ratio >= .25f &&
                  pair.ratio <= 2.f && std::abs(pair.drop) <= 2.f)) return {};
            pair.reversed = reversed != 0;
            pair.measured = true;
        }
        if (sum != expected || side.peek() != std::char_traits<char>::eof() || side.bad()) return {};
        return result;
    }
    catch (...)
    {
        return {};
    }
}
} // namespace s2view
