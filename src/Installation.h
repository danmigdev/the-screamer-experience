#pragma once

#include <filesystem>
#include <functional>

class ContentIndex;

// Resolve an S1 layout's optional race props. Pass null for a standalone track.
// A nonempty path still requires validation by LoadS1Props against the SCRM.
std::wstring ResolveS1PropsPath(const ContentIndex* index, const std::wstring& trackFile);

struct SetupCd
{
    std::filesystem::path cue;
    bool installed = false; // An existing installation can be relinked without generating.
    bool linked = false;
};

// Inspect the saved choice first. Only search alongside verified originals.
SetupCd CheckSetupCd(const std::filesystem::path& root, const std::filesystem::path& originals);

// Called on the setup worker. Throw from progress to cancel, up to "Activating version".
// The content directory contains the completed generator receipt and its inventoried files.
// Returns whether CD music is available. Installation failures throw.
using InstallProgress = std::function<void(const char* stage, size_t done, size_t total)>;
bool InstallGeneratedContent(const std::filesystem::path& root, const std::filesystem::path& content,
                             const std::filesystem::path& originals, const InstallProgress& progress = {},
                             const std::filesystem::path& chosenCue = {});

// For setup and maintenance on an initialized installation. Throws on failure.
void SetInstalledMusicCue(const std::filesystem::path& root, const std::filesystem::path& file);

// Handles native installation commands and dispatch from an installed root tse.exe.
// Returns false for an ordinary development/runtime executable without an install marker.
bool HandleInstallation(int argc, wchar_t** argv, int& exitCode);

#ifdef TSE_S2_SETUP
bool LoadInstalledS2Index(const std::wstring& file, ContentIndex& index, std::string* error);

enum class S2MenuStatus { Unlisted, Checking, Detached, Invalid, Verified };
enum class S2MenuQuery { Enter, Poll, Wait };
// No probe for a loose catalogue. Only the headless harness waits for completion.
using S2MenuProbe = std::function<S2MenuStatus(S2MenuQuery)>;
S2MenuProbe InstalledS2MenuProbe(const ContentIndex& index);
#endif
