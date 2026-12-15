#pragma once

#include <filesystem>

// For setup and maintenance on an initialized installation. Throws on failure.
void SetInstalledMusicCue(const std::filesystem::path& root, const std::filesystem::path& file);

// Handles native installation commands and dispatch from an installed root tse.exe.
// Returns false for an ordinary development/runtime executable without an install marker.
bool HandleInstallation(int argc, wchar_t** argv, int& exitCode);
