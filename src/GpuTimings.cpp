#include "GpuTimings.h"
#include "Device.h"

void GpuTimings::Init(Device& device)
{
    D3D12_QUERY_HEAP_DESC desc = {};
    desc.Type = D3D12_QUERY_HEAP_TYPE_TIMESTAMP;
    desc.Count = kFrames * Count;
    const auto heap = HeapProps(D3D12_HEAP_TYPE_READBACK);
    const auto buffer = BufferDesc(desc.Count * sizeof(UINT64));
    if (FAILED(device.Queue()->GetTimestampFrequency(&frequency_)) || !frequency_ ||
        FAILED(device.Get()->CreateQueryHeap(&desc, IID_PPV_ARGS(&heap_))) ||
        FAILED(device.Get()->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &buffer,
                                                       D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&readback_))))
        LogWarn("GPU timestamps unavailable for this session");
}

void GpuTimings::Finish(ID3D12GraphicsCommandList* cmd)
{
    Mark(cmd, End);
    const UINT first = frames_ * Count;
    cmd->ResolveQueryData(heap_.Get(), D3D12_QUERY_TYPE_TIMESTAMP, first, Count, readback_.Get(), first * sizeof(UINT64));
    ++frames_;
}

void GpuTimings::Report() const
{
    if (!frames_) return;
    const D3D12_RANGE read = {0, frames_ * Count * sizeof(UINT64)};
    void* data = nullptr;
    if (FAILED(readback_->Map(0, &read, &data)))
    {
        LogWarn("GPU timestamp readback failed");
        return;
    }
    for (UINT frame = 0; frame < frames_; ++frame)
    {
        const auto* ticks = static_cast<const UINT64*>(data) + frame * Count;
        Durations ms;
        if (!Decode(ticks, frequency_, ms))
        {
            LogWarn("Invalid GPU timestamps at session frame %u", frame);
            continue;
        }
        LogInfo("[gpu-timings] session frame %u ms: scene=%.3f upscale=%.3f post=%.3f composite=%.3f tail=%.3f total=%.3f",
                frame, ms[0], ms[1], ms[2], ms[3], ms[4], double(ticks[End] - ticks[Start]) * 1000.0 / double(frequency_));
    }
    const D3D12_RANGE noWrites = {0, 0};
    readback_->Unmap(0, &noWrites);
}
