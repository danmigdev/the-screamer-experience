#pragma once

#include "Common.h"

#include <array>
#include <memory>

class Device;

// Each command list owns a separate row until the session's normal idle wait.
class GpuTimings
{
public:
    static constexpr UINT kFrames = 4; // two trips through the frame slots
    static constexpr UINT kCountdownFrames = 180;
    enum Stamp : UINT { Start, Scene, Upscale, Post, Composite, End, Count };
    using Durations = std::array<double, Count - 1>;

    struct Submission
    {
        size_t startSample;
        uint64_t deviceFrame;
        UINT slot;
        uint64_t target, completed, signal;

        // A CSV interval ends at the next clock sample. Zero means no such sample.
        size_t Interval(size_t samples) const { return startSample < samples ? startSample + 1 : 0; }
        bool Waited() const { return completed < target; }
        int WaitSource(const Submission* rows, UINT earlier) const
        {
            if (Waited())
                for (UINT i = 0; i < earlier; ++i)
                    if (rows[i].slot == slot && rows[i].signal == target) return int(i);
            return -1; // already complete or a signal outside the measured session
        }
    };

    static bool Decode(const UINT64* ticks, UINT64 frequency, Durations& ms)
    {
        if (!frequency || ticks[End] <= ticks[Start]) return false;
        for (UINT i = 1; i < Count; ++i)
        {
            if (ticks[i] < ticks[i - 1]) return false;
            ms[i - 1] = double(ticks[i] - ticks[i - 1]) * 1000.0 / double(frequency);
        }
        return true;
    }

    void Init(Device& device, bool countdown);
    bool Pending() const { return readback_ && frames_ < limit_; }
    void Mark(ID3D12GraphicsCommandList* cmd, Stamp stamp) const
    {
        cmd->EndQuery(heap_.Get(), D3D12_QUERY_TYPE_TIMESTAMP, frames_ * Count + stamp);
    }
    void Finish(ID3D12GraphicsCommandList* cmd);
    void Submitted(const Submission& row)
    {
        // Finish advanced the query row before EndFrame signalled this submission.
        if (submissions_ && frames_) submissions_[frames_ - 1] = row;
    }
    void Report(size_t samples) const;

private:
    ComPtr<ID3D12QueryHeap> heap_;
    ComPtr<ID3D12Resource> readback_;
    UINT64 frequency_ = 0;
    UINT frames_ = 0;
    UINT limit_ = kFrames;
    std::unique_ptr<Submission[]> submissions_;
};
