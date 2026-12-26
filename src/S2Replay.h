#pragma once

#include "S1Replay.h"
#include <memory>

// Developer recordings of fixed-step local player runs. The in-memory scene poses are shared
// with S1. The files are specific to this tool and are never opened as original recordings.
namespace s2replay
{
constexpr unsigned kMaxSeconds = 1800;
constexpr unsigned kMaxCars = 10;

struct Identity
{
    int model = 0, slot = 0, laps = 1;
    double finish = 0;
};

struct Recording
{
    S1Replay poses;
    Identity player;
};

struct Request
{
    std::shared_ptr<void> packGuard; // keep the selected pack read-only during capture and verification
    std::wstring output;
    Recording playback;
    bool verify = false;
    std::vector<std::wstring> args;
};

// Only direct, offline developer operations. Resolve playback metadata before loading the scene.
bool Prepare(const std::vector<std::wstring>& args, Request& result, std::string& error);

bool SaveNew(const std::wstring& file, const std::wstring& pack, const Identity& player,
             const S1Replay& poses, std::string& error);
bool Open(const std::wstring& file, const std::wstring& pack, Recording& result, std::string& error);
bool Same(const S1Replay& a, const S1Replay& b);
}
