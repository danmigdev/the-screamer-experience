#pragma once

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <string>
#include <vector>

enum class OriginalStatus { NotFound, Missing, Unreadable, Damaged, UnknownEdition, Verified };

struct OriginalCheck
{
    OriginalStatus status = OriginalStatus::NotFound;
    std::string file; // Relative path of the problem archive, empty for NotFound and Verified.
    size_t checked = 0, total = 0;
};

struct OriginalArchive
{
    std::string path;
    uint64_t size = 0;
    std::string sha256;
};

// The build takes these identities from the default generation recipe.
const std::vector<OriginalArchive>& OriginalArchives();

// Read-only preflight. The generator still verifies the inputs again and checks decoded members.
OriginalCheck CheckOriginals(const std::filesystem::path& root,
                             const std::function<void(size_t, size_t)>& progress = {},
                             const std::vector<OriginalArchive>& archives = OriginalArchives());
