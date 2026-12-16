#pragma once

#include "Json.h"
#include "SaveFile.h"

namespace savefile
{
// Older profiles can omit the version. Recognise a newer version before checking this build's schema.
inline State CheckJson(const Json& j, const char* format, int version, bool allowSnippet = false)
{
    if (!j.IsObject()) return State::Damaged;
    if (j.Has("version"))
    {
        const double found = j["version"].Number();
        if (found > version) return State::Newer;
        if (found != version) return State::Damaged;
    }
    if (allowSnippet && !j.Has("format") && !j.Has("version") && j.Size()) return State::Valid;
    return j["format"].String() == format ? State::Valid : State::Damaged;
}

inline State ReadJson(const std::wstring& path, Json& j, const char* format, int version, bool allowSnippet = false)
{
    if (path.empty()) return State::Missing;
    FILE* f = nullptr;
    const errno_t err = _wfopen_s(&f, path.c_str(), L"rb");
    if (err) return err == ENOENT ? State::Missing : State::Unreadable;
    // Profile documents are small. A file too large to inspect safely stays untouched.
    constexpr size_t limit = 16 * 1024 * 1024;
    std::string text;
    char buf[16384];
    while (text.size() <= limit)
    {
        const size_t n = std::fread(buf, 1, sizeof(buf), f);
        text.append(buf, n);
        if (n < sizeof(buf)) break;
    }
    const bool failed = std::ferror(f) != 0 || text.size() > limit;
    std::fclose(f);
    if (failed) return State::Unreadable;
    if (!Json::Parse(text, j)) return State::Damaged;
    return CheckJson(j, format, version, allowSnippet);
}
} // namespace savefile
