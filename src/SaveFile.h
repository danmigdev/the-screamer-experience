#pragma once

// Player files only. Inspect the destination at save time, even if this session never loaded it.
#include "Common.h"

#include <cerrno>
#include <cstring>

namespace savefile
{
enum class State { Missing, Valid, Damaged, Incompatible, Newer, Unreadable };

template<class Validate>
State CheckBinary(const std::wstring& path, const void* magic, size_t magicSize, uint32_t version, Validate validate)
{
    FILE* f = nullptr;
    const errno_t err = _wfopen_s(&f, path.c_str(), L"rb");
    if (err) return err == ENOENT ? State::Missing : State::Unreadable;
    std::vector<uint8_t> tag(magicSize);
    uint32_t found = 0;
    const bool header = std::fread(tag.data(), 1, tag.size(), f) == tag.size() &&
                        std::memcmp(tag.data(), magic, magicSize) == 0 && std::fread(&found, sizeof(found), 1, f) == 1;
    const bool failed = std::ferror(f) != 0;
    std::fclose(f);
    if (failed) return State::Unreadable;
    if (!header || found < version) return State::Damaged;
    if (found > version) return State::Newer;
    return validate();
}

// Move a damaged or incompatible file aside only after the new data is complete. Never replace an earlier backup.
inline bool Preserve(const std::wstring& path, State state)
{
    if (state == State::Missing) return true;
    const DWORD attributes = GetFileAttributesW(path.c_str());
    if (attributes == INVALID_FILE_ATTRIBUTES ||
        (attributes & (FILE_ATTRIBUTE_READONLY | FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)))
        state = State::Unreadable;
    if (state == State::Valid) return true;
    if (state != State::Damaged && state != State::Incompatible)
    {
        LogWarn("Leaving %s save untouched: %s", state == State::Newer ? "newer" : "unreadable", WideToUtf8(path).c_str());
        return false;
    }
    const std::wstring base = path + L".bak";
    for (unsigned i = 0; i < 1000; ++i)
    {
        const std::wstring backup = i == 0 ? base : base + L"." + std::to_wstring(i);
        if (MoveFileExW(path.c_str(), backup.c_str(), MOVEFILE_WRITE_THROUGH))
        {
            LogWarn(state == State::Incompatible ? "Incompatible recording preserved in %s" : "Damaged save preserved in %s",
                    WideToUtf8(backup).c_str());
            return true;
        }
        const DWORD error = GetLastError();
        if (error != ERROR_FILE_EXISTS && error != ERROR_ALREADY_EXISTS) break;
    }
    LogWarn("Could not back up %s, leaving the save untouched", WideToUtf8(path).c_str());
    return false;
}

template<class WriteData, class Inspect>
bool Write(const std::wstring& path, WriteData writeData, Inspect inspect)
{
    if (path.empty()) return false;
    const std::wstring tmp = path + L".tmp." + std::to_wstring(GetCurrentProcessId()) + L"." + std::to_wstring(GetCurrentThreadId());
    FILE* f = nullptr;
    if (_wfopen_s(&f, tmp.c_str(), L"wbx") != 0)
    {
        LogWarn("Cannot create temporary save for %s", WideToUtf8(path).c_str());
        return false;
    }
    const bool written = writeData(f);
    if (std::fclose(f) == 0 && written)
    {
        const State state = inspect();
        if (!Preserve(path, state))
        {
            DeleteFileW(tmp.c_str());
            return false;
        }
        const DWORD flags = MOVEFILE_WRITE_THROUGH | (state == State::Valid ? MOVEFILE_REPLACE_EXISTING : 0);
        if (MoveFileExW(tmp.c_str(), path.c_str(), flags)) return true;
    }
    LogWarn("Cannot finish writing save %s", WideToUtf8(path).c_str());
    DeleteFileW(tmp.c_str());
    return false;
}

template<class Inspect>
bool WriteBytes(const std::wstring& path, const void* bytes, size_t count, Inspect inspect)
{
    return Write(path, [&](FILE* f) { return std::fwrite(bytes, 1, count, f) == count; }, inspect);
}

template<class Inspect>
bool Remove(const std::wstring& path, Inspect inspect)
{
    const State state = inspect();
    return Preserve(path, state) && (state != State::Valid || DeleteFileW(path.c_str()));
}
} // namespace savefile
