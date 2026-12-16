#pragma once

// The plumbing of Screamer 1's own binary files (S1-072): the replays of increment 6 (src/S1Replay.*) and the TIME ATTACK
// ghosts of increment 7a (src/S1Attack.*). A CRC-32 of the raw data, the packing that makes small frame-to-frame changes
// compress well, little-endian header fields, and the whole file read at once. The formats themselves are the files'.

#include "SaveFile.h"
#include <compressapi.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <string>
#include <type_traits>
#include <vector>

namespace s1file
{
using savefile::State;

inline uint32_t Crc32(const uint8_t* p, size_t n)
{
    static uint32_t table[256];
    static bool ready = false;
    if (!ready)
    {
        for (uint32_t i = 0; i < 256; ++i)
        {
            uint32_t c = i;
            for (int k = 0; k < 8; ++k) c = (c & 1u) ? 0xEDB88320u ^ (c >> 1) : c >> 1;
            table[i] = c;
        }
        ready = true;
    }
    uint32_t c = 0xFFFFFFFFu;
    for (size_t i = 0; i < n; ++i) c = table[(c ^ p[i]) & 0xFFu] ^ (c >> 8);
    return c ^ 0xFFFFFFFFu;
}

// Each 32-bit word XORed with the word one record earlier (stride words), then its four bytes split into planes: values that
// change little from frame to frame become runs of zero bytes for the codec. Undo restores the block exactly.
inline void Pack(uint8_t* data, size_t bytes, size_t strideWords)
{
    const size_t words = bytes / 4;
    std::vector<uint32_t> w(words);
    std::memcpy(w.data(), data, words * 4);
    for (size_t i = words; i-- > strideWords;) w[i] ^= w[i - strideWords];
    for (size_t j = 0; j < words; ++j)
        for (size_t p = 0; p < 4; ++p) data[p * words + j] = uint8_t(w[j] >> (8 * p));
}

inline void Unpack(uint8_t* data, size_t bytes, size_t strideWords)
{
    const size_t words = bytes / 4;
    std::vector<uint32_t> w(words, 0u);
    for (size_t j = 0; j < words; ++j)
        for (size_t p = 0; p < 4; ++p) w[j] |= uint32_t(data[p * words + j]) << (8 * p);
    for (size_t i = strideWords; i < words; ++i) w[i] ^= w[i - strideWords];
    std::memcpy(data, w.data(), words * 4);
}

// The header block: little-endian fields, strings as a 16-bit length and their bytes.
struct Writer
{
    std::vector<uint8_t> b;
    void Raw(const void* p, size_t n) { b.insert(b.end(), static_cast<const uint8_t*>(p), static_cast<const uint8_t*>(p) + n); }
    void U32(uint32_t v) { Raw(&v, 4); }
    void U64(uint64_t v) { Raw(&v, 8); }
    void F64(double v) { Raw(&v, 8); }
    void Str(const std::string& s)
    {
        const uint16_t n = uint16_t(std::min<size_t>(s.size(), 255));
        Raw(&n, 2);
        Raw(s.data(), n);
    }
};

struct Reader
{
    const uint8_t* p = nullptr;
    size_t n = 0, at = 0;
    bool ok = true;
    bool Raw(void* out, size_t k)
    {
        if (!ok || at + k > n) return ok = false;
        std::memcpy(out, p + at, k);
        at += k;
        return true;
    }
    uint32_t U32()
    {
        uint32_t v = 0;
        Raw(&v, 4);
        return v;
    }
    uint64_t U64()
    {
        uint64_t v = 0;
        Raw(&v, 8);
        return v;
    }
    double F64()
    {
        double v = 0.0;
        Raw(&v, 8);
        return v;
    }
    std::string Str()
    {
        uint16_t k = 0;
        if (!Raw(&k, 2) || k > 255) return ok = false, std::string();
        std::string s(k, '\0');
        Raw(s.data(), k);
        return s;
    }
};

inline void Fail(std::string* error, const std::string& why)
{
    if (error) *error = why;
}

inline std::vector<uint8_t> ReadAll(const std::wstring& path, bool& ok)
{
    std::vector<uint8_t> data;
    ok = false;
    FILE* f = nullptr;
    if (_wfopen_s(&f, path.c_str(), L"rb") != 0 || !f) return data;
    const long size = std::fseek(f, 0, SEEK_END) == 0 ? std::ftell(f) : -1;
    if (size > 0 && size < (1L << 30) && std::fseek(f, 0, SEEK_SET) == 0)
    {
        try { data.resize(size_t(size)); }
        catch (const std::bad_alloc&) { std::fclose(f); return {}; }
        ok = std::fread(data.data(), 1, data.size(), f) == data.size();
    }
    if (std::fclose(f) != 0) ok = false;
    return data;
}

// Check the compressed block's own length against the bounded frame counts before allocating.
// Resource failures must leave the player's file in place, even when checking it before a save.
inline State Inflate(const uint8_t* block, size_t size, size_t expected, std::vector<uint8_t>& raw)
{
    DECOMPRESSOR_HANDLE d = nullptr;
    if (!CreateDecompressor(COMPRESS_ALGORITHM_XPRESS_HUFF, nullptr, &d)) return State::Unreadable;
    std::unique_ptr<std::remove_pointer_t<DECOMPRESSOR_HANDLE>, decltype(&CloseDecompressor)> closer(d, CloseDecompressor);
    SIZE_T got = 0;
    if (Decompress(d, block, size, nullptr, 0, &got)) return State::Damaged;
    const DWORD error = GetLastError();
    if (error != ERROR_INSUFFICIENT_BUFFER) return error == ERROR_BAD_COMPRESSION_BUFFER ? State::Damaged : State::Unreadable;
    if (got != expected) return State::Damaged;
    raw.resize(expected);
    if (!Decompress(d, block, size, raw.data(), raw.size(), &got))
        return GetLastError() == ERROR_BAD_COMPRESSION_BUFFER ? State::Damaged : State::Unreadable;
    return got == expected ? State::Valid : State::Damaged;
}
} // namespace s1file
