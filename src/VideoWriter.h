#pragma once

#include "Common.h"

#include <memory>

// Single producer. The encoder thread owns each queued RGBA frame until the pipe accepts it.
class VideoWriter
{
public:
    VideoWriter();
    ~VideoWriter();

    // ffmpeg: path to ffmpeg.exe, or empty to search PATH.
    bool Start(const std::wstring& ffmpeg, const std::wstring& outPath, UINT width, UINT height, UINT fps);
    // Copies the frame before returning. Waits for space if the encoder falls behind.
    bool WriteFrame(const std::vector<uint8_t>& rgba);
    // Drains accepted frames and waits for ffmpeg. Also reports asynchronous write failures.
    bool Finish();

    bool Started() const { return recording_ != nullptr; }
    UINT Width() const { return width_; }
    UINT Height() const { return height_; }
    uint64_t Frames() const { return frames_; }

private:
    struct Recording;
    std::unique_ptr<Recording> recording_;
    UINT width_ = 0, height_ = 0;
    uint64_t frames_ = 0;
};
