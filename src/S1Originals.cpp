#include "S1Originals.h"
#include "Common.h"

#include <bcrypt.h>
#include <cstring>
#include <fstream>
#include <set>

#pragma comment(lib, "bcrypt.lib")

const std::vector<OriginalArchive>& OriginalArchives()
{
    static const std::vector<OriginalArchive> inputs = {
#include "S1Originals.inc"
    };
    return inputs;
}

namespace
{
namespace fs = std::filesystem;
constexpr uint32_t kMiB = 1024 * 1024;
constexpr uint32_t kMaxMembers = 8192;

uint32_t Read32(const uint8_t* p)
{
    uint32_t value;
    std::memcpy(&value, p, sizeof(value)); // DAT and Windows are little-endian.
    return value;
}

bool MemberName(const uint8_t* entry, std::string& name)
{
    for (size_t i = 0; i < 16; ++i)
    {
        char c = char(entry[i] ^ 0x3a);
        if (!c) break;
        if (c >= 'a' && c <= 'z') c -= 'a' - 'A';
        if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || (i && (c == '.' || c == '-'))))
            return false;
        name += c;
    }
    if (name.empty()) return true; // Directory terminator.
    if (name.size() == 16 || name.back() == '.') return false;
    const auto base = name.substr(0, name.find('.'));
    if (base == "CON" || base == "PRN" || base == "AUX" || base == "NUL") return false;
    return !(base.size() == 4 && (base.substr(0, 3) == "COM" || base.substr(0, 3) == "LPT") &&
             base[3] >= '0' && base[3] <= '9');
}

// The same directory checks and bounds as tools/safe_scrdat.py. A different hash alone
// cannot distinguish a damaged file from an unfamiliar edition or a player's modification.
bool ValidDirectory(const std::vector<uint8_t>& data)
{
    const size_t footer = data.size() - 4;
    const uint32_t bytes = Read32(data.data() + footer);
    if (!bytes || bytes > footer || bytes % 32 || bytes / 32 > kMaxMembers + 1) return false;
    const size_t start = footer - bytes;
    std::set<std::string> names;
    std::vector<std::pair<uint32_t, uint32_t>> ranges;
    uint64_t total = 0;
    bool ended = false;
    for (size_t pos = start; pos < footer; pos += 32)
    {
        const auto* entry = data.data() + pos;
        std::string name;
        if (!MemberName(entry, name)) return false;
        if (name.empty()) { ended = true; continue; }
        if (ended || !names.insert(name).second || names.size() > kMaxMembers) return false;
        const uint32_t offset = Read32(entry + 16), packed = Read32(entry + 20);
        const uint32_t size = Read32(entry + 24), flags = Read32(entry + 28);
        total += size;
        if (flags > 3 || !packed || !size || size > 64 * kMiB || total > 512 * kMiB ||
            offset > start || packed > start - offset || (!(flags & 2) && packed != size)) return false;
        ranges.emplace_back(offset, offset + packed);
    }
    std::sort(ranges.begin(), ranges.end());
    for (size_t i = 1; i < ranges.size(); ++i)
        if (ranges[i].first < ranges[i - 1].second) return false;
    return !ranges.empty();
}

OriginalStatus CheckFile(const fs::path& path, const OriginalArchive& archive, std::string& hashes)
{
    fs::path current = path.root_path();
    for (const auto& part : path.relative_path())
    {
        current /= part;
        const DWORD attr = GetFileAttributesW(current.c_str());
        if (attr == INVALID_FILE_ATTRIBUTES)
        {
            const auto code = GetLastError();
            return code == ERROR_FILE_NOT_FOUND || code == ERROR_PATH_NOT_FOUND ?
                   OriginalStatus::Missing : OriginalStatus::Unreadable;
        }
        if (attr & FILE_ATTRIBUTE_REPARSE_POINT) return OriginalStatus::Unreadable;
    }
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    const std::streamoff size = in.tellg();
    if (!in || size < 0) return OriginalStatus::Unreadable;
    if (size < 4 || size > 128 * kMiB) return OriginalStatus::Damaged;
    std::vector<uint8_t> data(static_cast<size_t>(size));
    if (!in.seekg(0).read(reinterpret_cast<char*>(data.data()), size)) return OriginalStatus::Unreadable;
    if (!ValidDirectory(data)) return OriginalStatus::Damaged;

    uint8_t digest[32];
    if (BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0, data.data(), ULONG(data.size()), digest, sizeof(digest)) < 0)
        return OriginalStatus::Unreadable;
    const char* hex = "0123456789abcdef";
    std::string hash;
    for (uint8_t b : digest) { hash += hex[b >> 4]; hash += hex[b & 15]; }
    hashes += hash;
    return data.size() == archive.size && hash == archive.sha256 ? OriginalStatus::Verified : OriginalStatus::UnknownEdition;
}
} // namespace

OriginalCheck CheckOriginals(const std::filesystem::path& root, const std::function<void(size_t, size_t)>& progress,
                             const std::vector<OriginalArchive>& archives)
{
    OriginalCheck result;
    result.total = archives.size();
    if (progress) progress(0, result.total);
    if (root.empty() || !result.total) return result;
    std::error_code ec;
    const auto folder = fs::absolute(root, ec).lexically_normal();
    if (ec) { result.status = OriginalStatus::Unreadable; return result; }
    result.status = OriginalStatus::Verified;
    size_t missing = 0;
    for (const auto& archive : archives)
    {
        const auto status = CheckFile(folder / fs::u8path(archive.path), archive, result.hashes);
        if (status == OriginalStatus::Missing) ++missing;
        if (status == OriginalStatus::UnknownEdition) ++result.differences;
        // A missing or broken archive takes precedence over an edition warning.
        if (status != OriginalStatus::Verified && (result.status == OriginalStatus::Verified ||
            (result.status == OriginalStatus::UnknownEdition && status != OriginalStatus::UnknownEdition)))
        {
            result.status = status;
            result.file = archive.path;
        }
        ++result.checked;
        if (progress) progress(result.checked, result.total);
    }
    if (missing == result.total) { result.status = OriginalStatus::NotFound; result.file.clear(); }
    if (!result.CanTry()) result.hashes.clear();
    return result;
}
