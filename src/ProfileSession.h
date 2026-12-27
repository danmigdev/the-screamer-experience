#pragma once

#include "Settings.h"

// Explicit local profiles only. No fallback to the user's default directory.
namespace profiles
{
struct Session
{
    FrontendSettings settings;
    std::vector<std::wstring> raceArgs;
    std::wstring drivingData;
    std::string message;
};

// Returns false with a printable refusal. A successful management operation has no race args.
bool Prepare(const std::vector<std::wstring>& args, Session& out);
}
