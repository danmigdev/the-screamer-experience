#pragma once

// Optional generated SLOD chunk. Track-relative index spans are independent
// of the draw order of cars, scenery and vegetation prototypes.
#include <cmath>
#include <cstdint>
#include <cstring>
#include <utility>
#include <vector>

struct S1DetailLayout
{
    struct Span { uint32_t first, count; };
    struct Extra
    {
        Span span;
        uint32_t plant; // VEG1 slot plus one, or zero for a static mesh
        float yaw, x, y, z;
    };

    std::vector<Span> omitted;
    std::vector<Extra> extra;
    std::vector<uint32_t> plants;
    uint32_t indices = 0;

    // Windows and the generated file both use little-endian 32-bit words.
    size_t Read(const uint8_t* bytes, size_t size, uint32_t trackCount, size_t plantCount)
    {
        static_assert(sizeof(Span) == 8 && sizeof(Extra) == 28, "SLOD layout");
        uint32_t header[6];
        if (size < sizeof(header) || std::memcmp(bytes, "SLOD", 4)) return 0;
        std::memcpy(header, bytes, sizeof(header));
        if (header[1] != 1 || !trackCount || header[2] != trackCount || trackCount % 3 ||
            header[3] > trackCount / 3 || header[4] > 65536 || header[5] > plantCount)
            return 0;
        const size_t used = sizeof(header) + sizeof(Span) * header[3] + sizeof(Extra) * header[4] +
                            sizeof(uint32_t) * header[5];
        if (used > size) return 0;
        size_t pos = sizeof(header);
        auto read = [&](auto& value) {
            std::memcpy(&value, bytes + pos, sizeof(value));
            pos += sizeof(value);
        };
        auto valid = [trackCount](Span s) {
            return s.first % 3 == 0 && s.count && s.count % 3 == 0 &&
                   s.first < trackCount && s.count <= trackCount - s.first;
        };
        S1DetailLayout layout;
        layout.indices = trackCount;
        uint32_t end = 0;
        for (uint32_t i = 0; i < header[3]; ++i)
        {
            Span s;
            read(s);
            if (!valid(s) || s.first < end) return 0;
            layout.omitted.push_back(s);
            end = s.first + s.count;
        }
        for (uint32_t i = 0; i < header[4]; ++i)
        {
            Extra e;
            read(e);
            if (!valid(e.span) || e.plant > plantCount || !std::isfinite(e.yaw) || !std::isfinite(e.x) ||
                !std::isfinite(e.y) || !std::isfinite(e.z)) return 0;
            layout.extra.push_back(e);
        }
        for (uint32_t i = 0; i < header[5]; ++i)
        {
            uint32_t slot;
            read(slot);
            if (slot >= plantCount || (i && slot <= layout.plants.back())) return 0;
            layout.plants.push_back(slot);
        }
        *this = std::move(layout);
        return used;
    }
};
