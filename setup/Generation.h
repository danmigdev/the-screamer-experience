#pragma once

#include "GenerationProgress.h"

#include <functional>

namespace Generation
{
struct Result
{
    std::filesystem::path launcher;
    bool music;
};

// Throw from a progress callback to stop work. The last callback closes cancellation
// immediately before the installer atomically switches the active version.
using Report = std::function<void(const Progress&, bool finalizing)>;
Result Run(unsigned long parent, const std::filesystem::path& originals, bool cpu,
           const std::filesystem::path& chosenCue, const Report& report);
}
