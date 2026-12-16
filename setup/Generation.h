#pragma once

#include "GenerationProgress.h"

#include <functional>

namespace Generation
{
struct Request
{
    unsigned long parent = 0;
    bool cpu = false;
    std::filesystem::path originals, cue;
    std::string sourceHashes, gpuLuid;
};

struct Result
{
    std::filesystem::path launcher;
    bool music;
};

// Throw from a progress callback to stop work. The last callback closes cancellation
// immediately before the installer atomically switches the active version.
using Report = std::function<void(const Progress&, bool finalizing)>;
Result Run(const Request& request, const Report& report);
}
