#pragma once

// Ghost car of the time trial: the pose of the player's car (body, wheels and glass draws, as
// drawn) every frame of a lap, saved as a file per track and car model and replayed on the
// next laps as a translucent car (ScreamerScene's ghost draws: dithered coverage, not ray
// traced). Binary file "SCGH" v1: header, lap time per frame, position + rotation per draw.

#include "Common.h"

#include <string>
#include <vector>

namespace savefile { enum class State; }

class GhostLap
{
public:
    void Clear();
    bool Empty() const { return times_.empty(); }
    // A frame of the lap being recorded (t = lap time, s); worlds = the car's draws this frame.
    void Append(float t, const std::vector<DirectX::XMFLOAT4X4>& worlds);
    // Frames past the line are dropped and the lap time set (the crossing within the step).
    void Finish(float lapTime);
    float LapTime() const { return lapTime_; }
    size_t Frames() const { return times_.size(); }
    uint32_t Draws() const { return draws_; }
    // The pose at lap time t (interpolated); false outside the lap.
    bool Sample(float t, std::vector<DirectX::XMFLOAT4X4>& worlds) const;

    bool Save(const std::wstring& path, const std::string& key) const;
    bool Load(const std::wstring& path, const std::string& key);

private:
    savefile::State Read(const std::wstring& path, const std::string& key);

    uint32_t draws_ = 0;
    float lapTime_ = 0.0f;
    std::vector<float> times_;
    std::vector<DirectX::XMFLOAT3> pos_; // frames x draws
    std::vector<DirectX::XMFLOAT4> rot_;
};

// File name of the ghost of a record key ("MAP1|3" -> "MAP1_3.ghost").
std::wstring GhostFileName(const std::string& key);
