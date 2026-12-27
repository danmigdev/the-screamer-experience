#pragma once

#include "Common.h"

#include <filesystem>
#include <functional>
#include <stdexcept>

namespace generation_process
{
namespace fs = std::filesystem;

inline void Require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

struct Handle
{
    HANDLE value;
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
};

// Only the private Python processes should inherit the attempt's temporary image directory.
// The installed game must keep the user's usual temporary folder.
inline std::wstring Environment(const fs::path& work)
{
    const auto temp = (work / L"temp").wstring();
    LPWCH source = GetEnvironmentStringsW();
    Require(source != nullptr, "Could not read the environment.");
    std::wstring block;
    for (auto entry = source; *entry; entry += wcslen(entry) + 1)
        if (_wcsnicmp(entry, L"TEMP=", 5) && _wcsnicmp(entry, L"TMP=", 4) && _wcsnicmp(entry, L"TMPDIR=", 7))
            block.append(entry, wcslen(entry) + 1);
    FreeEnvironmentStringsW(source);
    for (const auto key : {L"TEMP=", L"TMP=", L"TMPDIR="})
    {
        block += key + temp;
        block += L'\0';
    }
    return block; // c_str() adds the second NUL
}

// Use one child job for the entire process tree, including the converter's stage workers.
// No user-controlled text is interpreted by a command shell.
inline DWORD Execute(const fs::path& exe, const fs::path& cwd, const std::wstring& arguments, const fs::path& log,
                     const std::function<void()>& poll)
{
    poll();
    Handle job{CreateJobObjectW(nullptr, nullptr)};
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    Require(job.value && SetInformationJobObject(job.value, JobObjectExtendedLimitInformation, &limits, sizeof(limits)),
            "Could not isolate generation. Close other jobs and retry.");
    SECURITY_ATTRIBUTES security{sizeof(SECURITY_ATTRIBUTES), nullptr, TRUE};
    Handle output{CreateFileW(log.c_str(), GENERIC_WRITE, FILE_SHARE_READ, &security, CREATE_NEW, 0, nullptr)};
    Handle input{CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &security, OPEN_EXISTING, 0, nullptr)};
    Require(output.value != INVALID_HANDLE_VALUE && input.value != INVALID_HANDLE_VALUE, "Cannot open the setup log.");
    constexpr char header[] = "The Screamer Experience - private generation worker\r\n";
    DWORD written = 0;
    Require(WriteFile(output.value, header, sizeof(header) - 1, &written, nullptr) && written == sizeof(header) - 1,
            "Cannot write to the setup log.");
    STARTUPINFOW startup = {};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = input.value;
    startup.hStdOutput = startup.hStdError = output.value;
    PROCESS_INFORMATION process = {};
    auto env = Environment(cwd);
    std::wstring command = L"\"" + exe.wstring() + L"\" -I -B " + arguments;
    Require(CreateProcessW(exe.c_str(), command.data(), nullptr, nullptr, TRUE,
                           CREATE_SUSPENDED | CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS | CREATE_UNICODE_ENVIRONMENT,
                           env.data(), cwd.c_str(),
                           &startup, &process) != FALSE, "Cannot start the private Python. Run tool setup again.");
    Handle child{process.hProcess}, thread{process.hThread};
    if (!AssignProcessToJobObject(job.value, child.value))
    {
        TerminateProcess(child.value, 1);
        throw std::runtime_error("Could not isolate generation workers.");
    }
    try
    {
        Require(ResumeThread(thread.value) != DWORD(-1), "Could not start generation.");
        DWORD status;
        while ((status = WaitForSingleObject(child.value, 200)) == WAIT_TIMEOUT) poll();
        Require(status == WAIT_OBJECT_0, "Lost contact with the generation worker.");
        poll();
    }
    catch (...)
    {
        TerminateJobObject(job.value, ERROR_CANCELLED);
        WaitForSingleObject(child.value, 5000);
        throw;
    }
    DWORD code;
    Require(GetExitCodeProcess(child.value, &code) != FALSE, "Cannot read the generation result.");
    return code;
}
} // namespace generation_process
