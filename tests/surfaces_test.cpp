#include "Surfaces.h"

#include <cstdint>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <vector>

void LogInfo(const char*, ...) {}

static void Check(bool value, const char* message)
{
    if (!value) throw std::runtime_error(message);
}

static void Put(std::vector<uint8_t>& bytes, size_t offset, uint32_t value)
{
    std::memcpy(bytes.data() + offset, &value, sizeof(value));
}

static std::vector<uint8_t> Fixture()
{
    std::vector<uint8_t> bytes(104, 0);
    std::memcpy(bytes.data(), "SURF", 4);
    Put(bytes, 4, 1); Put(bytes, 8, 104); Put(bytes, 12, 1);
    Put(bytes, 24, 3); Put(bytes, 28, 1);
    bytes[32] = 0; bytes[33] = kSurfaceRoad; bytes[39] = 255;
    for (size_t offset = 40; offset < 64; offset += 4) Put(bytes, offset, 0x3f800000);
    std::memcpy(bytes.data() + 64, "asphalt", 7);
    Put(bytes, 80, 1); Put(bytes, 84, 3u << 8);
    Put(bytes, 88, 1); Put(bytes, 92, 7); Put(bytes, 96, 8);
    return bytes;
}

int main()
{
    size_t checks = 0;
    const auto valid = Fixture();
    SurfaceData out;
    size_t used = 99;
    Check(ParseSurfaceChunk(valid.data(), valid.size(), out, used), "valid chunk rejected");
    Check(used == valid.size() && out.faceIds.size() == 3 && out.entries.size() == 1,
          "valid chunk decoded incorrectly");
    Check(out.materialKeys.size() == 1 && out.materialKeys[0] == ((uint64_t(7) << 32) | 8),
          "material key decoded incorrectly");
    ++checks;
    const auto reject = [&](const std::vector<uint8_t>& bytes, size_t size) {
        out = SurfaceData{}; out.faceIds = {1}; used = 99;
        Check(!ParseSurfaceChunk(bytes.data(), size, out, used), "malformed chunk accepted");
        Check(used == 0 && out.Empty() && out.faceIds.empty(), "failed parse exposed partial output");
        ++checks;
    };
    for (size_t size = 0; size < valid.size(); ++size) reject(valid, size);
    const std::pair<size_t, uint32_t> mutations[] = {
        {4, 2}, {8, 0}, {8, 103}, {8, 105}, {32, 1}, {12, 4}, {16, 3},
        {24, 0xffffffff}, {28, 0}, {28, 256}, {32, 255},
        {40, 0x7fc00000}, {40, 0x7f800000}, {40, 0xbf800000}, {52, 0xbf800000},
        {80, 0xffffffff}, {84, 0}, {84, (3u << 8) | 1}, {84, 2u << 8},
        {84, 4u << 8}, {84, 0xffffff00}, {88, 0xffffffff}, {100, 1}, {100, 0x10000}
    };
    for (const auto& mutation : mutations)
    {
        auto bytes = valid; Put(bytes, mutation.first, mutation.second); reject(bytes, bytes.size());
    }
    auto duplicate = valid;
    duplicate.insert(duplicate.end(), valid.begin() + 92, valid.end());
    Put(duplicate, 8, static_cast<uint32_t>(duplicate.size())); Put(duplicate, 88, 2);
    reject(duplicate, duplicate.size());
    auto following = valid; following.push_back(0);
    Check(ParseSurfaceChunk(following.data(), following.size(), out, used) && used == valid.size(),
          "parser consumed the following chunk");
    ++checks;
    auto unspecified = valid; Put(unspecified, 12, 0);
    Check(ParseSurfaceChunk(unspecified.data(), unspecified.size(), out, used), "unspecified legacy game rejected");
    ++checks;
    Check(!ParseSurfaceChunk(nullptr, 104, out, used) && used == 0 && out.Empty(), "null input accepted");
    ++checks;
    std::cout << "SURF native checks passed: " << checks << '\n';
    return 0;
}
