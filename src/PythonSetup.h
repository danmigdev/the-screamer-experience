#pragma once

#include <filesystem>
#include <functional>
#include <string>
#include <vector>

namespace PythonSetup
{
struct Resource
{
    const char* name;
    const wchar_t* url;
    size_t bytes;
    const char* sha256;
};

// Read the same pinned file from an offline directory or from its official HTTPS URL.
using Progress = std::function<void(size_t)>;
std::vector<unsigned char> FetchVerified(const Resource& resource, const std::filesystem::path& archives,
                                         const Progress& progress = {});
size_t DownloadBytes();
std::filesystem::path Install(const std::filesystem::path& archives = {}, const Progress& progress = {});
} // namespace PythonSetup
