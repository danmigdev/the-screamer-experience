#include "Music.h"

#include <cmath>
#include <fstream>

bool WriteWavStereo16(const std::wstring& path, const std::vector<float>& lr, int rate)
{
    std::ofstream f(path, std::ios::binary);
    if (!f) return false;
    const uint32_t dataBytes = uint32_t(lr.size() * 2);
    auto u32 = [&](uint32_t v) { f.write(reinterpret_cast<const char*>(&v), 4); };
    auto u16 = [&](uint16_t v) { f.write(reinterpret_cast<const char*>(&v), 2); };
    f.write("RIFF", 4);
    u32(36 + dataBytes);
    f.write("WAVEfmt ", 8);
    u32(16);
    u16(1);
    u16(2);
    u32(uint32_t(rate));
    u32(uint32_t(rate) * 4);
    u16(4);
    u16(16);
    f.write("data", 4);
    u32(dataBytes);
    std::vector<int16_t> pcm(lr.size());
    for (size_t i = 0; i < lr.size(); ++i) pcm[i] = int16_t(std::lround(std::clamp(lr[i], -1.0f, 1.0f) * 32767.0f));
    f.write(reinterpret_cast<const char*>(pcm.data()), std::streamsize(pcm.size() * 2));
    return bool(f);
}
