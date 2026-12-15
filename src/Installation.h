#pragma once

#include <filesystem>
#include <functional>

// Called on the setup worker. Throw from progress to cancel, up to "Activating version".
// The content directory contains the completed generator receipt and its inventoried files.
using InstallProgress = std::function<void(const char* stage, size_t done, size_t total)>;
void InstallGeneratedContent(const std::filesystem::path& root, const std::filesystem::path& content,
                             const std::filesystem::path& originals, const InstallProgress& progress = {});

// For setup and maintenance on an initialized installation. Throws on failure.
void SetInstalledMusicCue(const std::filesystem::path& root, const std::filesystem::path& file);

// Handles native installation commands and dispatch from an installed root tse.exe.
// Returns false for an ordinary development/runtime executable without an install marker.
bool HandleInstallation(int argc, wchar_t** argv, int& exitCode);
