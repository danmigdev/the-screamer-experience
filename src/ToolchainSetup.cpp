#include "ToolchainSetup.h"
#include "Common.h"

#include <bcrypt.h>
#include <winhttp.h>
#include <fstream>
#include <map>
#include <stdexcept>

#pragma comment(lib, "bcrypt.lib")
#pragma comment(lib, "winhttp.lib")

namespace ToolchainSetup
{
namespace fs = std::filesystem;
namespace
{
// Keep the original CPython archive and the Windows AMD64 wheels in sync with both current recipes.
const std::vector<Resource> kPython = {
    {"Python", L"https://www.python.org/ftp/python/3.12.6/python-3.12.6-embed-amd64.zip",
     11061146, "a86a2e28870967745d255cc597d1e4d19ae79e65e927cdc324baa0256202231c"},
    {"NumPy", L"https://files.pythonhosted.org/packages/d1/71/b1ce51834c21020d189332979d38ba7350eb6cd7ca8c8ec424a663b0ca6f/numpy-2.5.5-cp312-cp312-win_amd64.whl",
     12580189, "919eb420662b0b4ba34889df503f3d5329775b0c1d5f7e5f5af4fba8315b1e30"},
    {"Pillow", L"https://files.pythonhosted.org/packages/ff/cd/73a79ecdc822076002eb24b5e1e4a530b0bb5310fcb6d239abbec877110b/pillow-13.0.0-cp312-cp312-win_amd64.whl",
     7272166, "ff3fe9eb621fbb9db4c4be33ab946f6bac5f98ab50ca8d3260503653656c961b"},
    {"SciPy", L"https://files.pythonhosted.org/packages/39/e7/979fd14e75008623df31ba70d6bb144700f68feadcea042021c06a05bf82/scipy-1.18.1-cp312-cp312-win_amd64.whl",
     36658278, "5e4d44984abc0020154ea81b247adeddcc3ac5527b975ff798bd1ba0adc513c2"},
};

// The four files from the official v2.15.0 tag match the Windows portable release. Resource
// names here are also the relative paths expected by the pinned generation recipe.
const std::vector<Resource> kUpscaler = {
    {"bin/upscayl-bin.exe", L"https://raw.githubusercontent.com/upscayl/upscayl/4f39acfc6f88260d105920a64deff8431d5e1544/resources/win/bin/upscayl-bin.exe",
     6467072, "704fd622984220c8c646a8dff4c7eba1cc62fbb8c47383996f38571f76b73fbf"},
    {"bin/vcomp140.dll", L"https://raw.githubusercontent.com/upscayl/upscayl/4f39acfc6f88260d105920a64deff8431d5e1544/resources/win/bin/vcomp140.dll",
     196688, "d49b394de1154176b39611c37c669ebff50aa5a818dbd5ff3d2214a299368ddd"},
    {"models/upscayl-standard-4x.param", L"https://raw.githubusercontent.com/upscayl/upscayl/4f39acfc6f88260d105920a64deff8431d5e1544/resources/models/upscayl-standard-4x.param",
     116029, "35330ececcea33b6c397a72548e788d5d53becee4734c50b7fada36e89f10a86"},
    {"models/upscayl-standard-4x.bin", L"https://raw.githubusercontent.com/upscayl/upscayl/4f39acfc6f88260d105920a64deff8431d5e1544/resources/models/upscayl-standard-4x.bin",
     33424520, "713ee713b0353afaa27976f0563a64a5043bd70b9bd8936c2e26e25ebcdbcddf"},
};
constexpr char kUpscaylCommit[] = "4f39acfc6f88260d105920a64deff8431d5e1544";

// Hash of all extracted paths and bytes, including our isolated search path. Never execute an
// existing interpreter based on a writable "installed" flag or package metadata alone.
constexpr char kTree[] = "b4f3109cde5108527cfcf457c83ccbac4b37ff51892a653adf7015275857e1fb";
constexpr char kSearchPath[] = "python312.zip\n.\nLib/site-packages\n";

void Check(bool ok, const std::string& message)
{
    if (!ok) throw std::runtime_error(message);
}

std::string Digest(const void* data, size_t length)
{
    unsigned char hash[32];
    Check(length <= MAXDWORD && BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0,
          (PUCHAR)data, ULONG(length), hash, sizeof(hash)) >= 0, "Cannot check SHA-256.");
    std::string result;
    for (unsigned char byte : hash)
    {
        constexpr char hex[] = "0123456789abcdef";
        result += hex[byte >> 4];
        result += hex[byte & 15];
    }
    return result;
}

struct Http
{
    HINTERNET handle = nullptr;
    ~Http() { if (handle) WinHttpCloseHandle(handle); }
};

void Download(const Resource& resource, std::vector<unsigned char>& data, const Progress& progress)
{
    const std::string network = std::string("Cannot download ") + resource.name + ". Check your connection and retry.";
    URL_COMPONENTS parts = {};
    parts.dwStructSize = sizeof(parts);
    parts.dwHostNameLength = parts.dwUrlPathLength = DWORD(-1);
    Check(WinHttpCrackUrl(resource.url, 0, 0, &parts) && parts.nScheme == INTERNET_SCHEME_HTTPS, "Invalid download URL.");
    Http session{WinHttpOpen(L"The Screamer Experience", WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, nullptr, nullptr, 0)};
    Check(session.handle && WinHttpSetTimeouts(session.handle, 10000, 15000, 15000, 30000), network);
    const std::wstring host(parts.lpszHostName, parts.dwHostNameLength);
    Http connection{WinHttpConnect(session.handle, host.c_str(), parts.nPort, 0)};
    Check(connection.handle != nullptr, network);
    Http request{WinHttpOpenRequest(connection.handle, L"GET", parts.lpszUrlPath, nullptr, nullptr, nullptr, WINHTTP_FLAG_SECURE)};
    DWORD policy = WINHTTP_OPTION_REDIRECT_POLICY_NEVER;
    Check(request.handle && WinHttpSetOption(request.handle, WINHTTP_OPTION_REDIRECT_POLICY, &policy, sizeof(policy)) &&
          WinHttpSendRequest(request.handle, nullptr, 0, nullptr, 0, 0, 0) && WinHttpReceiveResponse(request.handle, nullptr),
          network);
    DWORD status = 0, size = sizeof(status);
    Check(WinHttpQueryHeaders(request.handle, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, nullptr,
                              &status, &size, nullptr) && status == 200, network);

    // One extra byte detects oversized responses even without a Content-Length header.
    size_t used = 0;
    while (used < data.size())
    {
        DWORD count = 0;
        Check(WinHttpReadData(request.handle, data.data() + used, DWORD(std::min<size_t>(65536, data.size() - used)),
                              &count) != FALSE, network);
        if (!count) break;
        used += count;
        if (progress) progress(std::min(used, resource.bytes));
    }
    data.resize(used);
}

void NoLinks(const fs::path& path)
{
    fs::path part;
    for (const auto& component : path)
    {
        part /= component;
        DWORD attributes = GetFileAttributesW(part.c_str());
        Check(attributes == INVALID_FILE_ATTRIBUTES || !(attributes & FILE_ATTRIBUTE_REPARSE_POINT),
              "Setup needs a local folder without links.");
    }
}

// A few wheel members can exceed MAX_PATH in a deep profile even when the interpreter path is
// short. Use Windows extended paths for recursive operations on our absolute local directories.
fs::path Extended(fs::path path)
{
    return L"\\\\?\\" + path.make_preferred().wstring();
}

// Embedded Python resolves relative ._pth entries without the extended prefix, even when
// python.exe itself has it. The longest member of the pinned wheels adds 99 characters
// including the separator and Lib\site-packages.
std::string PythonSearchPath(const fs::path& root)
{
    if (root.native().size() + 99 < MAX_PATH) return kSearchPath;
    return "python312.zip\n.\n" + Extended(root / L"Lib/site-packages").u8string() + "\n";
}

void WriteSearchPath(const fs::path& runtime, const std::string& contents)
{
    std::ofstream paths(runtime / L"python312._pth", std::ios::binary);
    paths << contents;
    paths.close();
    Check(bool(paths), "Cannot set the private Python search path.");
}

std::map<std::string, std::string> FileHashes(const fs::path& root, const char* changed)
{
    std::map<std::string, std::string> files;
    Check(fs::is_directory(root), changed);
    for (const auto& entry : fs::recursive_directory_iterator(root))
    {
        const auto& file = entry.path();
        Check(!(GetFileAttributesW(file.c_str()) & FILE_ATTRIBUTE_REPARSE_POINT), changed);
        if (entry.is_directory()) continue;
        Check(entry.is_regular_file(), changed);
        const auto size = entry.file_size();
        Check(size <= 64 * 1024 * 1024, changed);
        std::vector<unsigned char> bytes(static_cast<size_t>(size));
        std::ifstream input(file, std::ios::binary);
        Check(input.read(reinterpret_cast<char*>(bytes.data()), bytes.size()) && input.peek() == EOF, changed);
        // The iterator appends to this exact root. MSVC lexically_relative treats the drive
        // inside an extended path as a second root name and returns an empty relative path.
        const fs::path name(file.native().substr(root.native().size() + 1));
        Check(files.emplace(name.generic_u8string(), Digest(bytes.data(), bytes.size())).second, changed);
    }
    return files;
}

// Use absolute executable paths and fixed arguments. No shell, system Python or pip.
void Run(const fs::path& exe, const fs::path& cwd, const std::wstring& args, const char* error)
{
    STARTUPINFOW startup = {};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process = {};
    std::wstring command = L"\"" + exe.wstring() + L"\" " + args;
    Check(CreateProcessW(exe.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW,
                         nullptr, cwd.c_str(), &startup, &process) != FALSE, error);
    CloseHandle(process.hThread);
    DWORD code = 1;
    const bool finished = WaitForSingleObject(process.hProcess, 120000) == WAIT_OBJECT_0;
    if (finished) GetExitCodeProcess(process.hProcess, &code);
    else TerminateProcess(process.hProcess, 1);
    CloseHandle(process.hProcess);
    Check(finished && code == 0, error);
}

void CheckRuntime(Tool tool, const fs::path& root, const Progress& progress)
{
    if (progress) progress(DownloadBytes(tool));
    if (tool == Tool::RealEsrgan)
    {
        VerifyResources(root, kUpscaler);
        if (progress) progress(DownloadBytes(tool));
        return;
    }
    const char* changed = "Python files changed. Move the private runtime aside and retry.";
    std::string inventory;
    for (auto& item : FileHashes(Extended(root), changed))
    {
        if (item.first == "python312._pth")
        {
            // Accept the original relative file or exactly this runtime's private search path.
            // Only after checking its bytes use the location-independent digest in the inventory.
            const auto relative = Digest(kSearchPath, sizeof(kSearchPath) - 1);
            const auto expected = PythonSearchPath(root);
            Check(item.second == relative || item.second == Digest(expected.data(), expected.size()), changed);
            item.second = relative;
        }
        inventory += item.first + "\t" + item.second + "\n";
    }
    Check(Digest(inventory.data(), inventory.size()) == kTree, changed);
    if (progress) progress(DownloadBytes(tool));
    Run(root / L"python.exe", root,
        L"-I -B -c \"import sys,platform,numpy,PIL.Image,scipy.ndimage,scipy.spatial; "
        L"from importlib.metadata import version; "
        L"assert sys.flags.isolated and platform.python_version()=='3.12.6' and platform.machine()=='AMD64'; "
        L"assert list(map(version,('numpy','Pillow','scipy')))==['2.5.5','13.0.0','1.18.1']\"",
        "Private Python could not load its packages. Check Windows runtime support and retry.");
    if (progress) progress(DownloadBytes(tool));
}
} // namespace

std::vector<unsigned char> FetchVerified(const Resource& resource, const fs::path& archives, const Progress& progress)
{
    std::vector<unsigned char> data(resource.bytes + 1);
    if (archives.empty()) Download(resource, data, progress);
    else
    {
        const auto file = archives / fs::path(resource.url).filename();
        std::ifstream input(file, std::ios::binary);
        Check(bool(input), std::string("Missing local file for ") + resource.name + ".");
        input.read(reinterpret_cast<char*>(data.data()), data.size());
        Check(!input.bad(), "Cannot read local file.");
        data.resize(size_t(input.gcount()));
    }
    Check(data.size() == resource.bytes, std::string(resource.name) + " size mismatch. Retry with the complete file.");
    Check(Digest(data.data(), data.size()) == resource.sha256, std::string(resource.name) + " SHA-256 mismatch. File rejected.");
    return data;
}

void VerifyResources(const fs::path& root, const std::vector<Resource>& expected, const char* changed)
{
    NoLinks(root);
    const auto files = FileHashes(Extended(root), changed);
    for (const auto& resource : expected)
    {
        auto file = files.find(resource.name);
        const auto retry = resource.url ? std::string(". Move the tool folder aside and retry.") : ". Extract the Windows ZIP again.";
        Check(file != files.end(), std::string("Missing ") + resource.name + retry);
        Check(file->second == resource.sha256 && fs::file_size(Extended(root / resource.name)) == resource.bytes,
              std::string(resource.name) + " changed" + retry);
    }
    Check(files.size() == expected.size(), changed);
}

size_t DownloadBytes(Tool tool)
{
    size_t total = 0;
    for (const auto& file : tool == Tool::Python ? kPython : kUpscaler) total += file.bytes;
    return total;
}

static fs::path ToolFolder(Tool tool)
{
    const bool python = tool == Tool::Python;
    const std::string id = python ? kTree : kUpscaylCommit;
    wchar_t local[MAX_PATH];
    const DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", local, MAX_PATH);
    Check(n && n < MAX_PATH && fs::path(local).is_absolute() && fs::path(local).root_name().native().size() == 2,
          "Set a local Windows app data folder before installing tools.");
    const auto home = fs::path(local).lexically_normal() / L"The Screamer Experience/toolchains";
    const auto target = home / ((python ? "python-3.12.6-" : "realesrgan-2.15.0-") + id.substr(0, 8));
    NoLinks(target);
    return target;
}

fs::path Verified(Tool tool)
{
    const auto target = ToolFolder(tool);
    Check(fs::is_directory(target), "A required tool is missing. Run setup again.");
    CheckRuntime(tool, target, {});
    return target;
}

fs::path Install(Tool tool, const fs::path& archives, const Progress& progress)
{
    if (progress) progress(0);
    const bool python = tool == Tool::Python;
    const std::string id = python ? kTree : kUpscaylCommit;
    const auto target = ToolFolder(tool);
    const auto home = target.parent_path();
    if (fs::exists(target))
    {
        CheckRuntime(tool, target, progress);
        return target;
    }

    fs::create_directories(home);
    // The exclusive handle is released even after a crash. Only this version's private staging
    // folder is disposable. Previous completed toolchains and the installation are never removed.
    const auto stage = home / (L"." + target.filename().wstring() + L".partial");
    NoLinks(stage);
    struct Lock
    {
        HANDLE file;
        ~Lock() { if (file != INVALID_HANDLE_VALUE) CloseHandle(file); }
    } lock{CreateFileW((home / (python ? L".python.lock" : L".realesrgan.lock")).c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                       FILE_FLAG_DELETE_ON_CLOSE, nullptr)};
    Check(lock.file != INVALID_HANDLE_VALUE, "Another setup is active or the folder is not writable.");
    if (fs::exists(stage))
    {
        // A killed process may have left an incomplete download or unpack. Never resume from it.
        std::string owner;
        NoLinks(stage / L".tse-staging");
        std::ifstream(stage / L".tse-staging") >> owner;
        Check(owner == id, "The tool staging path is already in use.");
        fs::remove_all(Extended(stage));
    }
    Check(fs::create_directory(stage), "Cannot create a private tool staging folder.");
    struct Cleanup
    {
        fs::path path;
        ~Cleanup() { std::error_code ec; fs::remove_all(path, ec); }
    } cleanup{Extended(stage)};
    std::ofstream marker(stage / L".tse-staging");
    marker << id;
    marker.close();
    Check(bool(marker), "Cannot mark the private tool staging folder.");
    const auto runtime = stage / L"runtime";
    fs::path tar;
    if (python)
    {
        fs::create_directories(runtime / L"Lib/site-packages");
        wchar_t system[MAX_PATH];
        const UINT length = GetSystemDirectoryW(system, MAX_PATH);
        Check(length && length < MAX_PATH, "Cannot find the Windows system directory.");
        tar = fs::path(system) / L"tar.exe";
    }
    size_t done = 0;
    for (const auto& file : python ? kPython : kUpscaler)
    {
        const auto data = FetchVerified(file, archives, [&](size_t bytes) { if (progress) progress(done + bytes); });
        const auto path = python ? stage / L"archive.zip" : runtime / file.name;
        if (!python) fs::create_directories(path.parent_path());
        std::ofstream output(path, std::ios::binary);
        output.write(reinterpret_cast<const char*>(data.data()), data.size());
        output.close();
        Check(bool(output), "Cannot save tool files. Check free disk space.");
        if (python)
            Run(tar, stage, &file == &kPython[0] ? L"-xf archive.zip -C runtime" : L"-xf archive.zip -C runtime/Lib/site-packages",
                "Cannot unpack Python files. Check Windows tar.exe and free disk space.");
        done += data.size();
        if (progress) progress(done);
    }
    if (python) WriteSearchPath(runtime, PythonSearchPath(runtime));
    CheckRuntime(tool, runtime, progress);
    // Never publish an absolute path back into the disposable staging folder.
    if (python && PythonSearchPath(runtime) != kSearchPath)
        WriteSearchPath(runtime, PythonSearchPath(target));
    fs::rename(runtime, target);
    return target;
}
} // namespace ToolchainSetup
