#pragma once

#include "Common.h"
#include "ContentIndex.h"

// The two recording formats describe a generated track by ID, filename and size. The directory
// can move. A different model in the same slot cannot play the recorded car's poses.
enum class S1Mismatch { None, Track, Car };

template<class Header>
S1Mismatch CheckS1Recording(const ContentTrack* installed, const Header& h, int model)
{
    if (!installed || installed->sets.empty() || !h.trackBytes || (!h.trackId.empty() && h.trackId != installed->id))
        return S1Mismatch::Track;
    const auto& set = installed->sets.front();
    const size_t slash = set.file.find_last_of(L"/\\");
    const std::string name = WideToUtf8(slash == std::wstring::npos ? set.file : set.file.substr(slash + 1));
    WIN32_FILE_ATTRIBUTE_DATA fa = {};
    if (_stricmp(name.c_str(), h.trackFile.c_str()) != 0 ||
        !GetFileAttributesExW(set.file.c_str(), GetFileExInfoStandard, &fa) || (fa.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) ||
        ((uint64_t(fa.nFileSizeHigh) << 32) | fa.nFileSizeLow) != h.trackBytes)
        return S1Mismatch::Track;
    if (model < 0 || size_t(model) >= set.cars.size() || set.cars[size_t(model)] != h.carId)
        return S1Mismatch::Car;
    return S1Mismatch::None;
}
