#include "Generation.h"
#include "Common.h"
#include "Installation.h"
#include "S1Originals.h"
#include "ToolchainSetup.h"

#include <fstream>
#include <stdexcept>

namespace Generation
{
namespace fs = std::filesystem;
namespace
{
#include "GenerationPayload.inc"

void Require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

struct Handle
{
    HANDLE value;
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
};

void WaitForEngine(DWORD parent, const Report& report)
{
    Handle process{OpenProcess(SYNCHRONIZE, FALSE, parent)};
    if (!process.value && GetLastError() == ERROR_INVALID_PARAMETER) return; // already exited
    Require(process.value != nullptr, "Could not check the engine. Close the game and retry.");
    for (int i = 0; i < 300; ++i)
    {
        report({"Closing the engine", "Waiting for the renderer to release the GPU", 0}, false);
        if (WaitForSingleObject(process.value, 100) == WAIT_OBJECT_0) return;
    }
    throw std::runtime_error("The engine is still running. Close it and retry.");
}

// Only the private Python processes should inherit the attempt's temporary image directory.
// The installed game must keep the user's usual temporary folder.
std::wstring Environment(const fs::path& work)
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
void Python(const fs::path& exe, const fs::path& cwd, const std::wstring& arguments, const fs::path& log,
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
    if (GetExitCodeProcess(child.value, &code) && code == 0) return;
    // Keep diagnostics local. Never display raw paths, task lists or command lines.
    std::ifstream inputLog(log);
    std::string line;
    while (std::getline(inputLog, line))
    {
        if (line.find("Another non-desktop GPU job") != std::string::npos ||
            line.find("Another TSE GPU operation") != std::string::npos ||
            line.find("serial GPU turn") != std::string::npos)
            throw std::runtime_error("The GPU is busy. Close other GPU applications and retry, or select CPU bicubic in setup.");
        if (line.find("GPU resource gate") != std::string::npos)
            throw std::runtime_error("GPU or memory limits reached. Let the system cool down or free memory, then retry.");
    }
    throw std::runtime_error("Check free disk space and the logs under %LOCALAPPDATA%\\The Screamer Experience\\generation.");
}

void Unpack(const fs::path& python, const fs::path& work, const Report& report)
{
    const char* error = "Cannot verify the generator. Extract the complete Windows ZIP again.";
    const auto archive = work / L"archive";
    fs::create_directory(archive);
    std::ofstream out(archive / L"worker.zip", std::ios::binary);
    out.write(reinterpret_cast<const char*>(kGenerationZip), sizeof(kGenerationZip));
    out.close();
    Require(bool(out), "Could not write the generator. Check your free disk space.");
    ToolchainSetup::VerifyResources(archive, {{"worker.zip", nullptr, sizeof(kGenerationZip), kGenerationZipSha256}}, error);
    Python(python, work, L"-m zipfile -e archive/worker.zip worker", work / L"unpack.log", [&] {
        report({"Preparing generation", "Unpacking the verified worker", 3}, false);
    });
    std::vector<ToolchainSetup::Resource> files;
    for (const auto& file : kGenerationFiles) files.push_back({file.path, nullptr, file.size, file.sha256});
    ToolchainSetup::VerifyResources(work / L"worker", files, error);
}

void CheckFolder(const fs::path& path)
{
    const DWORD flags = GetFileAttributesW(path.c_str());
    Require(flags == INVALID_FILE_ATTRIBUTES || !(flags & FILE_ATTRIBUTE_REPARSE_POINT),
            "Setup requires a local workspace without links.");
}

// Compare whole path components, including drive roots, before creating anything under app data.
bool Contains(const fs::path& root, const fs::path& child)
{
    auto pos = child.begin();
    for (const auto& part : root)
    {
        if (part.empty()) continue;
        if (pos == child.end() || _wcsicmp(part.c_str(), pos->c_str())) return false;
        ++pos;
    }
    return true;
}

void Prepare(const fs::path& work)
{
    const auto marker = work / L".tse-generation";
    CheckFolder(work);
    if (fs::exists(work))
    {
        CheckFolder(marker);
        std::string id;
        std::ifstream(marker) >> id;
        Require(id == "generation-v1", "The generation workspace is occupied. Move it aside and retry.");
        // The lock excludes another setup. Never adopt or resume a partial worker tree.
        fs::remove_all(work);
    }
    Require(fs::create_directory(work), "Cannot create the generation workspace.");
    std::ofstream file(marker);
    file << "generation-v1\n";
    file.close();
    Require(bool(file), "Cannot identify the generation workspace.");
    fs::create_directory(work / L"temp");
}
} // namespace

Result Run(DWORD parent, const fs::path& originals, bool cpu, const fs::path& chosenCue, const Report& report)
{
    WaitForEngine(parent, report);
    Require(CheckOriginals(originals, [&](size_t n, size_t total) {
        report({"Checking your copy", std::to_string(n) + " / " + std::to_string(total) + " archives", 1}, false);
    }).status == OriginalStatus::Verified, "The original archives have changed. Run first-run setup again.");
    report({"Checking the tools", "Verifying private Python and packages", 2}, false);
    const auto pythonRoot = ToolchainSetup::Verified(ToolchainSetup::Tool::Python);
    const auto home = pythonRoot.parent_path().parent_path();
    const auto installation = home / L"installation";
    const auto work = home / L"generation";
    Require(!Contains(originals, home) && !Contains(work, originals) && !Contains(installation, originals),
            "Choose a separate original game folder outside setup and installation.");
    CheckFolder(installation);
    const auto python = pythonRoot / L"python.exe";
    auto source = originals.wstring();
    if (source.back() == L'\\') source += L'.';
    std::wstring command = L"worker/tools/s1_generate.py --out content --originals \"" + source + L"\"";
    if (cpu) command += L" --quality cpu";
    else
    {
        report({"Checking the tools", "Verifying the Real-ESRGAN backend and model", 2}, false);
        const auto upscaler = ToolchainSetup::Verified(ToolchainSetup::Tool::RealEsrgan);
        command += L" --quality realesrgan --upscaler-dir \"" + upscaler.wstring() + L"\"";
    }
    Handle lock{CreateFileW((home / L".generation.lock").c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                            FILE_FLAG_DELETE_ON_CLOSE, nullptr)};
    Require(lock.value != INVALID_HANDLE_VALUE, "Another setup is active or the workspace is not writable.");
    Prepare(work);
    Unpack(python, work, report);
    Observer observer(work);
    Python(python, work, command, work / L"generation.log", [&] { report(observer.Read(), false); });
    Require(fs::is_regular_file(work / L"content/content.json"), "The worker did not produce an installation receipt.");
    const bool music = InstallGeneratedContent(installation, work / L"content", originals,
        [&](const std::string& stage, size_t done, size_t total) {
            const bool finalizing = stage == "Activating version";
            const int start = stage == "Checking files" ? 90 : stage == "Copying files" ? 93 : finalizing ? 99 : 96;
            report({stage, finalizing ? "Saving the active version" :
                        std::to_string(done) + " / " + std::to_string(total) + " files",
                    start + (total ? int(3 * done / total) : 0)}, finalizing);
        }, chosenCue);
    std::error_code ec;
    fs::remove_all(work, ec);
    return {installation / L"tse.exe", music};
}
} // namespace Generation
