#pragma once

#include "Common.h"

// Streams raw RGBA frames into an ffmpeg process (stdin pipe) that encodes H.264 MP4.
class VideoWriter
{
public:
    ~VideoWriter() { Finish(); }

    // ffmpeg: path to ffmpeg.exe, or empty to search PATH.
    bool Start(const std::wstring& ffmpeg, const std::wstring& outPath, UINT width, UINT height, UINT fps);
    bool WriteFrame(const std::vector<uint8_t>& rgba);
    // Closes the pipe and waits for the encoder. Returns true when ffmpeg exited with 0.
    bool Finish();

    bool Started() const { return running_; }
    UINT Width() const { return width_; }
    UINT Height() const { return height_; }
    uint64_t Frames() const { return frames_; }

private:
    HANDLE pipeWrite_ = nullptr;
    PROCESS_INFORMATION proc_ = {};
    UINT width_ = 0, height_ = 0;
    uint64_t frames_ = 0;
    bool running_ = false;
};
