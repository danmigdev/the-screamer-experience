#pragma once

#include <cwchar>
#include <filesystem>

namespace s2lighting
{
// The exporter copies the track before attaching the two car sets.
// Both scenes use the original track's fixture list. Texture packs
// and surface data still belong to each scene separately.
inline std::wstring FixtureScene(const std::wstring& file, bool secondGame)
{
    if (!secondGame) return file;
    std::filesystem::path path(file);
    auto stem = path.stem().wstring();
    constexpr wchar_t suffix[] = L"_cars2";
    constexpr size_t length = sizeof(suffix) / sizeof(*suffix) - 1;
    if (stem.size() <= length || _wcsicmp(stem.c_str() + stem.size() - length, suffix)) return file;
    stem.resize(stem.size() - length);
    path.replace_filename(stem + path.extension().wstring());
    return path.wstring();
}
}
