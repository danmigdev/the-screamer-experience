#pragma once

#include "OplPlayer.h"

#include <string>

namespace S1Fm
{
struct Song
{
    std::vector<Opl::Write> writes;
    size_t frames = 0, notes = 0, releases = 0, maxVoices = 0;
};

// The order belongs to the local MENU.DTR. Its entries select MUSICn.HMP.
bool ReadOrder(const std::string& table, std::vector<int>& order);

// HMP revision 013195 and HMI's two version-zero AdLib instrument banks.
bool Compile(const std::vector<uint8_t>& hmp, const std::vector<uint8_t>& melodic,
             const std::vector<uint8_t>& drum, Song& song, std::string& error);
} // namespace S1Fm
