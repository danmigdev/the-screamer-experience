#include "VideoWriter.h"

bool VideoWriter::Start(const std::wstring& ffmpeg, const std::wstring& outPath, UINT width, UINT height, UINT fps)
{
    std::wstring exe = ffmpeg;
    if (exe.empty())
    {
        wchar_t found[MAX_PATH];
        if (SearchPathW(nullptr, L"ffmpeg.exe", nullptr, MAX_PATH, found, nullptr) == 0)
        {
            LogError("ffmpeg.exe not found on PATH (use --ffmpeg PATH)");
            return false;
        }
        exe = found;
    }

    SECURITY_ATTRIBUTES sa = {sizeof(sa), nullptr, TRUE};
    HANDLE readEnd = nullptr;
    if (!CreatePipe(&readEnd, &pipeWrite_, &sa, 8 * 1024 * 1024))
    {
        LogError("CreatePipe failed (%lu)", GetLastError());
        return false;
    }
    SetHandleInformation(pipeWrite_, HANDLE_FLAG_INHERIT, 0); // only the read end goes to ffmpeg

    wchar_t size[64];
    swprintf_s(size, L"%ux%u", width, height);
    std::wstring cmd = L"\"" + exe + L"\" -hide_banner -loglevel error -y -f rawvideo -pix_fmt rgba -s " +
                       std::wstring(size) + L" -r " + std::to_wstring(fps) +
                       L" -i - -c:v libx264 -preset slow -crf 18 -threads 4 -pix_fmt yuv420p -movflags +faststart \"" +
                       outPath + L"\"";

    STARTUPINFOW si = {};
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = readEnd;
    si.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
    si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    std::vector<wchar_t> cmdBuf(cmd.begin(), cmd.end());
    cmdBuf.push_back(0);
    const BOOL ok = CreateProcessW(exe.c_str(), cmdBuf.data(), nullptr, nullptr, TRUE, 0, nullptr, nullptr, &si, &proc_);
    CloseHandle(readEnd);
    if (!ok)
    {
        LogError("Cannot start ffmpeg (%lu): %s", GetLastError(), WideToUtf8(exe).c_str());
        CloseHandle(pipeWrite_);
        pipeWrite_ = nullptr;
        return false;
    }
    width_ = width;
    height_ = height;
    running_ = true;
    LogInfo("Recording %ux%u @ %u fps to %s", width, height, fps, WideToUtf8(outPath).c_str());
    return true;
}

bool VideoWriter::WriteFrame(const std::vector<uint8_t>& rgba)
{
    if (!running_) return false;
    const size_t bytes = size_t(width_) * height_ * 4;
    if (rgba.size() < bytes) return false;
    size_t done = 0;
    while (done < bytes)
    {
        DWORD written = 0;
        const DWORD chunk = static_cast<DWORD>(std::min<size_t>(bytes - done, 1 << 20));
        if (!WriteFile(pipeWrite_, rgba.data() + done, chunk, &written, nullptr) || written == 0)
        {
            LogError("Writing to ffmpeg failed (%lu)", GetLastError());
            return false;
        }
        done += written;
    }
    ++frames_;
    return true;
}

bool VideoWriter::Finish()
{
    if (!running_) return false;
    running_ = false;
    CloseHandle(pipeWrite_);
    pipeWrite_ = nullptr;
    WaitForSingleObject(proc_.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(proc_.hProcess, &code);
    CloseHandle(proc_.hProcess);
    CloseHandle(proc_.hThread);
    proc_ = {};
    LogInfo("Video finished: %llu frames, ffmpeg exit code %lu", static_cast<unsigned long long>(frames_), code);
    return code == 0;
}
