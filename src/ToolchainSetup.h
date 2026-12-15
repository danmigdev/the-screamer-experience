#pragma once

#include <filesystem>
#include <functional>
#include <string>
#include <vector>

namespace ToolchainSetup
{
enum class Tool { Python, RealEsrgan };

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
void VerifyResources(const std::filesystem::path& root, const std::vector<Resource>& expected,
                     const char* changed = "Real-ESRGAN files changed. Move the tool folder aside and retry.");
size_t DownloadBytes(Tool tool);
// Revalidate the chosen tool without initiating any download.
std::filesystem::path Verified(Tool tool);
std::filesystem::path Install(Tool tool, const std::filesystem::path& archives = {}, const Progress& progress = {});
} // namespace ToolchainSetup
