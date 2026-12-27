#pragma once

#include "Common.h"

#include <array>

class Device;

// Two trips through the frame slots. Each command list owns a separate row
// until the session's normal idle wait has completed.
class GpuTimings
{
public:
    static constexpr UINT kFrames = 4;
    enum Stamp : UINT { Start, Scene, Upscale, Post, Composite, End, Count };
    using Durations = std::array<double, Count - 1>;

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

    void Init(Device& device);
    bool Pending() const { return readback_ && frames_ < kFrames; }
    void Mark(ID3D12GraphicsCommandList* cmd, Stamp stamp) const
    {
        cmd->EndQuery(heap_.Get(), D3D12_QUERY_TYPE_TIMESTAMP, frames_ * Count + stamp);
    }
    void Finish(ID3D12GraphicsCommandList* cmd);
    void Report() const;

private:
    ComPtr<ID3D12QueryHeap> heap_;
    ComPtr<ID3D12Resource> readback_;
    UINT64 frequency_ = 0;
    UINT frames_ = 0;
};
