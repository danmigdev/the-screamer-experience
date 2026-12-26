#include "TerrainBlend.h"

#include <cstring>
#include <iostream>
#include <stdexcept>

static size_t checks = 0;
static void Check(bool value)
{
    ++checks;
    if (!value) throw std::runtime_error("terrain contract check failed");
}
static void Put(std::vector<uint8_t>& data, size_t offset, uint32_t value)
{
    std::memcpy(data.data() + offset, &value, 4);
}
static std::vector<uint8_t> Fixture()
{
    std::vector<uint8_t> data(68, 0);
    std::memcpy(data.data(), "BLND", 4);
    Put(data, 4, 1); Put(data, 8, 68); Put(data, 12, 1);
    data[36] = kBlendDust; data[38] = kGroundAsphalt; data[39] = kGroundDirt;
    Put(data, 48, 0x40800000); Put(data, 52, 0x40800000); Put(data, 64, 0xff00ff00);
    return data;
}
int main()
{
    for (uint32_t tag = 0; tag < 8; ++tag)
        for (uint32_t hd : {0u, 1u, 344u, 8191u})
        {
            uint32_t pattern = (tag << 29) | (hd << 16) | 0xC205u;
            Check(HasTerrainBlend(pattern) == (tag == 4));
            Check(((pattern >> 16) & kHdMaterialMask) == hd);
            uint32_t tagged = (pattern & ~(kHdMaterialMask << 16)) | (17u << 16);
            Check((tagged >> 29) == tag && (tagged & 0xFFFFu) == 0xC205u);
            if (HasTerrainBlend(tagged)) tagged &= ~kPatternBlend;
            Check((tagged >> 29) == (tag == 4 ? 0u : tag));
        }
    const auto valid = Fixture();
    std::vector<BlendLayer> layers;
    Check(FindBlendChunk(valid.data(), valid.size(), layers) && layers.size() == 1);
    const auto reject = [&](const std::vector<uint8_t>& data, size_t size) {
        layers.resize(1);
        Check(!FindBlendChunk(data.data(), size, layers) && layers.empty());
    };
    for (size_t size = 0; size < valid.size(); ++size) reject(valid, size);
    const std::pair<size_t, uint32_t> mutations[] = {
        {4, 2}, {8, 0}, {8, 67}, {8, 69}, {12, 256}, {16, 1},
        {36, 255}, {36, 0x00000401}, {36, 0x00ff0001}, {44, 0x01000000},
        {48, 0}, {48, 0x7fc00000}, {48, 0x7f800000}, {48, 0xbf800000},
        {48, 0x47800000}, {52, 0x47800000}, {56, 0x7fc00000}
    };
    for (const auto& mutation : mutations)
    {
        auto data = valid; Put(data, mutation.first, mutation.second); reject(data, data.size());
    }
    auto duplicate = valid; duplicate.insert(duplicate.end(), valid.begin(), valid.end());
    reject(duplicate, duplicate.size());
    auto stray = valid; stray.push_back(0); reject(stray, stray.size());
    Check(FindBlendChunk(valid.data(), valid.size(), layers));
    std::vector<uint32_t> rects(8, 0x12345678u);
    const auto original = rects;
    std::unordered_map<uint64_t, uint32_t> index;
    Check(WriteBlendDescriptors(rects, 2, layers, index, 0) == 1);
    Check(std::equal(original.begin(), original.end(), rects.begin()));
    Check(rects.size() == 4096 && rects[4093] == kBlendMagic);
    const auto preserved = rects;
    Check(WriteBlendDescriptors(rects, 0xffffffffu, layers, index, 0) == 0 && rects == preserved);
    Vertex a{}, b{}, c{}; a.color = b.color = c.color = 0x1ffu;
    a.pattern = 7u << 29;
    Check(BlendDustAt(a, b, c, 0, 0, layers) == 0);
    a.pattern = kPatternBlend;
    Check(BlendDustAt(a, b, c, 0, 0, layers) == 1);
    BlendLayer left = layers.front();
    left.style = kBlendPatchy;
    left.ownClass = left.nbrClass = kGroundGravel;
    left.ownBase = 11; left.ownSize = 12;
    left.nbrBase = 27; left.nbrSize = 31;
    left.edge = 128;
    BlendLayer right = left;
    right.ownBase = left.nbrBase; right.ownSize = left.nbrSize;
    right.nbrBase = left.ownBase; right.nbrSize = left.ownSize;
    right.flags = kBlendFlagNbrCover;
    const auto pairing = [&](std::vector<BlendLayer> input, bool enabled, uint32_t materials = 0u) {
        const auto count = WriteBlendDescriptors(rects, materials, input, index, 0, enabled);
        std::vector<uint32_t> ids;
        for (uint32_t n = 0; n < count; ++n)
            ids.push_back(rects[4 * (kBlendRange - 1 - 3 * (count - n)) + 10]);
        return ids;
    };
    using Ids = std::vector<uint32_t>;
    Check(pairing({left, right}, true) == Ids({2, 1}));
    Check(pairing({left, right}, false) == Ids({0, 0}));
    Check(pairing({right, left}, true, kBlendRange - 4) == Ids({0}));
    Check(pairing({left, right, right}, true) == Ids({0, 0, 0}));
    auto other = right; other.flags = 0;
    Check(pairing({left, other}, true) == Ids({0, 0}));
    other = right; ++other.nbrSize;
    Check(pairing({left, other}, true) == Ids({0, 0}));
    other = right; ++other.edge;
    Check(pairing({left, other}, true) == Ids({0, 0}));
    other = right; other.ownClass = kGroundSand;
    Check(pairing({left, other}, true) == Ids({0, 0}));
    right.style = left.style = kBlendDust;
    Check(pairing({left, right}, true) == Ids({0, 0}));
    std::cout << "Terrain native checks passed: " << checks << '\n';
    return 0;
}
