// The same executable acts as a slow or failing encoder subprocess. Use a real Windows pipe
// to check ownership, backpressure and close ordering without loading a codec or renderer.
#include "VideoWriter.h"

namespace
{
constexpr UINT kWidth = 1024, kHeight = 512;
constexpr DWORD kBytes = kWidth * kHeight * 4;
constexpr int kFrames = 41;

int Encoder(const std::wstring& mode)
{
    if (mode == L"abort")
    {
        Sleep(100);
        return 0; // a broken pipe must fail even when the child returns success
    }

    const bool gated = mode != L"single" && mode != L"error";
    if (gated)
    {
        HANDLE gate = OpenEventW(SYNCHRONIZE, FALSE, mode.c_str());
        if (!gate) return 2;
        const DWORD wait = WaitForSingleObject(gate, 5000);
        CloseHandle(gate);
        if (wait != WAIT_OBJECT_0) return 3;
        if (mode.find(L"-late") != std::wstring::npos) return 0;
    }
    HANDLE input = GetStdHandle(STD_INPUT_HANDLE);
    std::vector<uint8_t> frame(kBytes);
    const int count = gated ? kFrames : 1;
    for (int i = 0; i < count; ++i)
    {
        if (gated) Sleep(3);
        DWORD have = 0;
        while (have < kBytes)
        {
            DWORD n = 0;
            if (!ReadFile(input, frame.data() + have, kBytes - have, &n, nullptr) || !n) return 4;
            have += n;
        }
        for (uint8_t pixel : frame)
            if (pixel != uint8_t(i + 1)) return 5;
    }
    DWORD extra = 0;
    if (ReadFile(input, frame.data(), 1, &extra, nullptr) || GetLastError() != ERROR_BROKEN_PIPE) return 6;
    return mode == L"error" ? 7 : 0;
}

int failures = 0;
void Check(bool ok, const char* message)
{
    if (!ok)
    {
        ++failures;
        std::printf("FAILED: %s\n", message);
    }
}
}

int wmain(int argc, wchar_t** argv)
{
    if (argc > 1 && std::wstring(argv[1]) == L"-hide_banner") return Encoder(argv[argc - 1]);
    wchar_t exe[MAX_PATH];
    DWORD length = GetModuleFileNameW(nullptr, exe, MAX_PATH);
    if (!length || length >= MAX_PATH) return 1;
    const std::wstring name = L"Local\\tse-video-test-" + std::to_wstring(GetCurrentProcessId());
    HANDLE gate = CreateEventW(nullptr, TRUE, FALSE, name.c_str());
    if (!gate) return 1;

    VideoWriter video;
    std::vector<uint8_t> pixels(kBytes + 1, 0xff);
    auto start = [&](const std::wstring& mode) { return video.Start(exe, mode, kWidth, kHeight, 60); };
    Check(!video.Started() && !video.WriteFrame(pixels) && !video.Finish(), "idle");
    Check(!video.Start(exe, name, UINT_MAX, UINT_MAX, 60), "overflow");
    Check(!video.Start(L".\\*missing*.exe", name, kWidth, kHeight, 60), "missing encoder");
    Check(start(name) && video.Started(), "start");
    Check(!start(name), "no simultaneous start");
    Check(video.Width() == kWidth && video.Height() == kHeight, "size");
    for (int i = 0; i < kFrames; ++i)
    {
        std::fill_n(pixels.data(), kBytes, uint8_t(i + 1));
        Check(video.WriteFrame(pixels), "enqueue");
        // Five frames exceed the pipe capacity. A synchronous writer stalls here until timeout.
        if (i == 4) SetEvent(gate);
    }
    std::fill(pixels.begin(), pixels.end(), uint8_t(0));
    Check(video.Frames() == kFrames && video.Finish(), "exact order, byte count and drain across wraparound");
    Check(video.Frames() == kFrames && !video.Started() && !video.Finish(), "finish only once");
    CloseHandle(gate);

    const std::wstring late = name + L"-late";
    gate = CreateEventW(nullptr, TRUE, FALSE, late.c_str());
    if (!gate) return 1;
    Check(start(late), "start delayed failure");
    for (int i = 0; i < 12; ++i) Check(video.WriteFrame(pixels), "all frames accepted before child exits");
    SetEvent(gate);
    Check(!video.Finish() && video.Frames() < 12, "late failure reported even after last enqueue succeeds");
    CloseHandle(gate);

    Check(start(L"abort"), "start early exit");
    int queued = 0;
    while (queued < kFrames && video.WriteFrame(pixels)) ++queued;
    Check(queued < kFrames, "pipe failure wakes producer");
    Check(!video.Finish(), "pipe failure survives until finish");
    std::fill(pixels.begin(), pixels.end(), uint8_t(1));
    Check(start(L"error") && video.WriteFrame(pixels) && !video.Finish(), "encoder nonzero exit");
    Check(start(L"single") && video.WriteFrame(pixels) && !video.WriteFrame({1}) && !video.Finish(),
          "short input fails recording, drains earlier frame");
    Check(start(L"single") && video.Frames() == 0 && video.WriteFrame(pixels) && video.Finish(),
          "reuse after failure");
    std::printf("Video writer: %d failures\n", failures);
    return failures ? 1 : 0;
}
