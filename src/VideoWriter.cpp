#include "VideoWriter.h"

#include <condition_variable>
#include <cstring>
#include <mutex>
#include <thread>

struct VideoWriter::Recording
{
    HANDLE pipe = nullptr;
    PROCESS_INFORMATION process = {};
    std::thread worker;
    std::mutex mutex;
    std::condition_variable changed;
    std::unique_ptr<uint8_t[]> pixels;
    size_t bytes = 0, capacity = 0, head = 0, pending = 0;
    uint64_t written = 0;
    bool closing = false, failed = false;

    bool Send(const uint8_t* frame)
    {
        size_t done = 0;
        while (done < bytes)
        {
            DWORD n = 0;
            const DWORD chunk = static_cast<DWORD>(std::min<size_t>(bytes - done, 1 << 20));
            if (!WriteFile(pipe, frame + done, chunk, &n, nullptr) || n == 0)
            {
                LogError("Writing to ffmpeg failed (%lu)", GetLastError());
                return false;
            }
            done += n;
        }
        return true;
    }

    void Run()
    {
        std::unique_lock<std::mutex> lock(mutex);
        for (;;)
        {
            changed.wait(lock, [&] { return pending || closing; });
            if (!pending) return;
            // Count the frame in flight so the producer cannot reuse this slot during a slow write.
            lock.unlock();
            const bool ok = Send(pixels.get() + head * bytes);
            lock.lock();
            if (!ok)
            {
                failed = true;
                changed.notify_one();
                return;
            }
            ++written;
            head = (head + 1) % capacity;
            --pending;
            changed.notify_one();
        }
    }
};

VideoWriter::VideoWriter() = default;
VideoWriter::~VideoWriter() { Finish(); }

bool VideoWriter::Start(const std::wstring& ffmpeg, const std::wstring& outPath, UINT width, UINT height, UINT fps)
{
    // At most 16 frames (4 at 4K). Allocate once and touch slots as frames arrive.
    constexpr size_t budget = 128 * 1024 * 1024;
    if (Started() || !width || !height || !fps || width > budget / 4 / height)
    {
        LogError("Invalid video start or frame too large (%ux%u @ %u fps)", width, height, fps);
        return false;
    }
    std::wstring exe = ffmpeg;
    if (exe.empty())
    {
        wchar_t found[MAX_PATH];
        const DWORD length = SearchPathW(nullptr, L"ffmpeg.exe", nullptr, MAX_PATH, found, nullptr);
        if (!length || length >= MAX_PATH)
        {
            LogError("ffmpeg.exe not found on PATH (use --ffmpeg PATH)");
            return false;
        }
        exe = found;
    }

    wchar_t size[64];
    swprintf_s(size, L"%ux%u", width, height);
    std::wstring cmd = L"\"" + exe + L"\" -hide_banner -loglevel error -y -f rawvideo -pix_fmt rgba -s " +
                       std::wstring(size) + L" -r " + std::to_wstring(fps) +
                       L" -i - -c:v libx264 -preset veryfast -crf 18 -threads 4 -pix_fmt yuv420p -movflags +faststart \"" +
                       outPath + L"\"";
    std::vector<wchar_t> cmdBuf(cmd.begin(), cmd.end());
    cmdBuf.push_back(0);
    auto rec = std::make_unique<Recording>();
    rec->bytes = size_t(width) * height * 4;
    rec->capacity = std::min<size_t>(16, budget / rec->bytes);
    rec->pixels.reset(new (std::nothrow) uint8_t[rec->bytes * rec->capacity]);
    if (!rec->pixels)
    {
        LogError("Cannot allocate the video frame queue");
        return false;
    }

    SECURITY_ATTRIBUTES sa = {sizeof(sa), nullptr, TRUE};
    HANDLE readEnd = nullptr;
    if (!CreatePipe(&readEnd, &rec->pipe, &sa, 8 * 1024 * 1024) ||
        !SetHandleInformation(rec->pipe, HANDLE_FLAG_INHERIT, 0))
    {
        LogError("Cannot create the ffmpeg pipe (%lu)", GetLastError());
        if (readEnd) CloseHandle(readEnd);
        if (rec->pipe) CloseHandle(rec->pipe);
        return false;
    }
    STARTUPINFOW si = {};
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = readEnd;
    si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
    si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    const BOOL ok = CreateProcessW(exe.c_str(), cmdBuf.data(), nullptr, nullptr, TRUE, 0, nullptr, nullptr, &si,
                                   &rec->process);
    const DWORD error = GetLastError();
    CloseHandle(readEnd);
    if (!ok)
    {
        CloseHandle(rec->pipe);
        LogError("Cannot start ffmpeg (%lu): %s", error, WideToUtf8(exe).c_str());
        return false;
    }
    CloseHandle(rec->process.hThread);
    recording_ = std::move(rec);
    frames_ = 0;
    try
    {
        recording_->worker = std::thread(&Recording::Run, recording_.get());
    }
    catch (const std::exception& e)
    {
        LogError("Cannot start the video writer: %s", e.what());
        Finish();
        return false;
    }
    width_ = width;
    height_ = height;
    LogInfo("Recording %ux%u @ %u fps to %s", width, height, fps, WideToUtf8(outPath).c_str());
    return true;
}

bool VideoWriter::WriteFrame(const std::vector<uint8_t>& rgba)
{
    if (!Started()) return false;
    Recording& r = *recording_;
    std::unique_lock<std::mutex> lock(r.mutex);
    if (rgba.size() < r.bytes)
    {
        LogError("Incomplete RGBA frame for ffmpeg");
        r.failed = true;
        return false;
    }
    r.changed.wait(lock, [&] { return r.pending < r.capacity || r.failed; });
    if (r.failed) return false;
    // Only the producer advances the tail. Publish it after the copy is complete.
    const size_t tail = (r.head + r.pending) % r.capacity;
    lock.unlock();
    std::memcpy(r.pixels.get() + tail * r.bytes, rgba.data(), r.bytes);
    lock.lock();
    if (r.failed) return false;
    ++r.pending;
    ++frames_;
    r.changed.notify_one();
    return true;
}

bool VideoWriter::Finish()
{
    if (!Started()) return false;
    Recording& r = *recording_;
    {
        std::lock_guard<std::mutex> lock(r.mutex);
        r.closing = true;
    }
    r.changed.notify_one();
    if (r.worker.joinable()) r.worker.join();
    CloseHandle(r.pipe);
    DWORD code = 1;
    if (WaitForSingleObject(r.process.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(r.process.hProcess, &code);
    CloseHandle(r.process.hProcess);
    const bool success = !r.failed && r.written == frames_ && code == 0;
    frames_ = r.written;
    recording_.reset();
    LogInfo("Video finished: %llu frames, ffmpeg exit code %lu", static_cast<unsigned long long>(frames_), code);
    return success;
}
