#include "Common.h"
#include "FirstRunSetup.h"
#include "Frontend.h"
#include "Music.h"
#include "ToolchainSetup.h"

#include <shobjidl.h>

namespace fs = std::filesystem;

namespace
{
using Phase = SetupReport::Phase;
using ToolchainSetup::Tool;

Tool DownloadTool(Phase phase)
{
    return phase == Phase::UpscalerDownload ? Tool::RealEsrgan : Tool::Python;
}

bool LocalDrive(const fs::path& path)
{
    if (!path.is_absolute() || path.root_name().native().size() != 2) return false;
    const UINT type = GetDriveTypeW(path.root_path().c_str());
    return type == DRIVE_FIXED || type == DRIVE_REMOVABLE || type == DRIVE_CDROM || type == DRIVE_RAMDISK;
}

fs::path LocalFolder(const wchar_t* name)
{
    wchar_t value[MAX_PATH];
    const DWORD n = GetEnvironmentVariableW(name, value, MAX_PATH);
    if (!n || n >= MAX_PATH || !LocalDrive(value)) return {};
    return value;
}

std::vector<fs::path> SearchFolders(const std::string& saved)
{
    std::vector<fs::path> roots;
    if (!saved.empty()) roots.push_back(fs::u8path(saved));
    const fs::path exe(GetExecutableDir());
    roots.push_back(exe);
    // A portable ZIP has its executable under bin. Check just the package
    // and its neighbours, without enumerating the drive or unrelated folders.
    if (exe.filename() == L"bin")
    {
        const auto package = exe.parent_path();
        roots.push_back(package);
        for (const auto& base : {package, package.parent_path()})
        {
            roots.push_back(base / L"Screamer");
            roots.push_back(base / L"game/Screamer");
        }
        if (package.parent_path().filename() == L"build")
            roots.push_back(package.parent_path().parent_path() / L"game/Screamer");
    }
    const fs::path windows = LocalFolder(L"SystemRoot");
    if (!windows.empty()) roots.push_back(windows.root_path() / L"GOG Games/Screamer");
    for (const wchar_t* name : {L"ProgramFiles(x86)", L"ProgramFiles"})
    {
        const fs::path base = LocalFolder(name);
        if (base.empty()) continue;
        roots.push_back(base / L"GOG Galaxy/Games/Screamer");
        roots.push_back(base / L"GOG.com/Screamer");
    }
    return roots;
}

HRESULT PickSource(HWND owner, bool cd, fs::path& path)
{
    ComPtr<IFileOpenDialog> picker;
    HRESULT hr = CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&picker));
    if (FAILED(hr)) return hr;
    hr = picker->SetOptions((cd ? FOS_FILEMUSTEXIST : FOS_PICKFOLDERS) | FOS_FORCEFILESYSTEM |
                            FOS_PATHMUSTEXIST | FOS_NOCHANGEDIR | FOS_DONTADDTORECENT);
    if (FAILED(hr)) return hr;
    if (cd)
    {
        const COMDLG_FILTERSPEC filter{L"CD cue sheet (*.cue)", L"*.cue"};
        hr = picker->SetFileTypes(1, &filter);
        if (FAILED(hr)) return hr;
        picker->SetTitle(L"Choose the Screamer (1995) music CUE beside its BIN file");
    }
    else picker->SetTitle(L"Choose the Screamer (1995) folder containing DATA and GFX");
    hr = picker->Show(owner);
    if (FAILED(hr)) return hr;
    ComPtr<IShellItem> item;
    hr = picker->GetResult(&item);
    if (FAILED(hr)) return hr;
    PWSTR name = nullptr;
    hr = item->GetDisplayName(SIGDN_FILESYSPATH, &name);
    if (SUCCEEDED(hr)) path = name;
    CoTaskMemFree(name);
    return hr;
}

int Rank(OriginalStatus status)
{
    switch (status)
    {
    case OriginalStatus::Verified: return 4;
    case OriginalStatus::UnknownEdition: return 3;
    case OriginalStatus::Damaged:
    case OriginalStatus::Unreadable: return 2;
    case OriginalStatus::Missing: return 1;
    default: return 0;
    }
}
} // namespace

SetupReport CheckSetupFolders(const std::vector<fs::path>& folders,
                              const std::function<void(size_t, size_t)>& progress)
{
    SetupReport best;
    best.phase = Phase::Result;
    const fs::path local = LocalFolder(L"LOCALAPPDATA");
    if (!local.empty())
    {
        best.destination = local / L"The Screamer Experience" / L"installation";
        std::error_code ec;
        best.existing = fs::exists(best.destination, ec) && !fs::is_empty(best.destination, ec);
        if (ec) best.existing = true;
    }
    for (const fs::path& folder : folders)
    {
        if (!LocalDrive(folder))
        {
            if (folders.size() == 1) best.check.status = OriginalStatus::Unreadable;
            continue;
        }
        for (fs::path root : {folder, folder / L"SCREAMER"})
        {
            OriginalCheck check = CheckOriginals(root, progress);
            if (Rank(check.status) <= Rank(best.check.status)) continue;
            best.check = std::move(check);
            best.source = root.make_preferred();
            if (best.check.status == OriginalStatus::Verified)
            {
                best.cd = CheckSetupCd(best.destination, best.source);
                return best;
            }
        }
    }
    if (folders.size() == 1 && best.source.empty()) best.source = folders.front();
    if (best.check.CanTry()) best.cd = CheckSetupCd(best.destination, best.source);
    else if (best.existing) best.cd = CheckSetupCd(best.destination, {});
    return best;
}

void SetupReport::ChooseCd(const fs::path& file)
{
    pickingCd = false;
    if (file.empty()) return; // Cancel leaves the previous choice intact.
    if (!LocalDrive(file) || !CanUseSetupCd(file.wstring()))
    {
        cdError = "Choose a local CUE with its complete audio BIN in the same folder.";
        return;
    }
    if (cd.installed)
    {
        try { SetInstalledMusicCue(destination, file); }
        catch (const std::exception&)
        {
            cdError = "Could not save your CD choice. Check installation folder access and retry.";
            return;
        }
        cd.linked = true;
    }
    cd.cue = file;
    pickedCd = true;
    cdError.clear();
}

bool StartGenerationSetup(const SetupReport& report, LUID adapter, bool autoStart)
{
    if (!report.CanGenerate() || !report.check.CanTry() || report.check.hashes.empty() ||
        report.source.empty() || report.destination.empty()) return false;
    const fs::path dir(GetExecutableDir());
    const auto host = dir / L"tse-setup.exe";
    const auto source = report.source.lexically_normal();
    if (!LocalDrive(source)) return false;
    std::wstring path = source.wstring();
    if (path.back() == L'\\') path += L'.'; // a final backslash would escape the closing quote
    std::wstring command = L"\"" + host.wstring() + L"\" --parent " + std::to_wstring(GetCurrentProcessId()) +
        L" --quality " + (report.phase == Phase::CpuReady ? L"cpu" : L"realesrgan") + L" --originals \"" + path + L"\"";
    command += L" --source-hashes " + Utf8ToWide(report.check.hashes);
    if (report.phase == Phase::UpscalerReady)
    {
        // Vulkan exposes the eight Windows LUID bytes in memory order (LowPart first).
        static_assert(sizeof(adapter) == 8);
        const auto* bytes = reinterpret_cast<const unsigned char*>(&adapter);
        const wchar_t* hex = L"0123456789abcdef";
        command += L" --gpu-luid ";
        for (size_t i = 0; i < sizeof(adapter); ++i)
        {
            command += hex[bytes[i] >> 4];
            command += hex[bytes[i] & 15];
        }
    }
    if (report.pickedCd && !report.cd.linked)
        command += L" --music-cue \"" + report.cd.cue.wstring() + L"\"";
    if (autoStart) command += L" --auto-start 1";
    STARTUPINFOW startup = {};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process = {};
    if (!CreateProcessW(host.c_str(), command.data(), nullptr, nullptr, FALSE, 0,
                        nullptr, dir.c_str(), &startup, &process)) return false;
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    return true;
}

void SetupJob::Update(Frontend& fe, HWND owner, bool nvidia)
{
    const SetupReport& current = fe.Setup();
    if (!current.Busy()) return;
    cancel_ = current.cancelDownload;
    if (!result_.valid())
    {
        if (fe.Screen() != ScreenId::FirstRun) return;
        checked_ = 0;
        result_ = std::async(std::launch::async, [this, owner, current, saved = fe.Settings().originals]() {
            if (current.Downloading())
            {
                SetupReport result = current;
                const Tool tool = DownloadTool(current.phase);
                try
                {
                    ToolchainSetup::Install(tool, {}, [this](size_t bytes) {
                        if (cancel_) throw std::runtime_error("Download cancelled.");
                        checked_ = bytes;
                    });
                    result.phase = tool == Tool::Python ? Phase::PythonReady : Phase::UpscalerReady;
                }
                catch (const std::exception& e)
                {
                    result.phase = tool == Tool::Python ? Phase::PythonFailed : Phase::UpscalerFailed;
                    result.downloadError = dynamic_cast<const fs::filesystem_error*>(&e)
                        ? "Check free disk space and access to your local app data folder, then retry." : e.what();
                    if (!cancel_) LogError("Tool setup: %s", e.what());
                }
                result.cancelDownload = false;
                return result;
            }
            std::vector<fs::path> folders;
            if (current.phase == Phase::Browse || current.pickingCd)
            {
                // The engine uses MTA. Shell dialogs need a separate STA and the engine window as owner.
                fs::path choice;
                HRESULT hr = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
                if (SUCCEEDED(hr))
                {
                    hr = PickSource(owner, current.pickingCd, choice);
                    CoUninitialize();
                }
                if (current.pickingCd)
                {
                    SetupReport result = current;
                    result.ChooseCd(choice);
                    if (FAILED(hr) && hr != HRESULT_FROM_WIN32(ERROR_CANCELLED))
                        result.cdError = "Could not open the CUE picker. Try choosing the disc again.";
                    return result;
                }
                if (FAILED(hr))
                {
                    SetupReport previous = current;
                    previous.phase = hr == HRESULT_FROM_WIN32(ERROR_CANCELLED) ? Phase::Result : Phase::PickerFailed;
                    return previous;
                }
                folders.push_back(choice);
            }
            else if (current.phase == Phase::Retry) folders.push_back(current.source);
            else folders = SearchFolders(saved);
            return CheckSetupFolders(folders, [this](size_t done, size_t) { checked_ = done; });
        });
    }
    if (result_.wait_for(std::chrono::seconds(0)) == std::future_status::ready)
    {
        try
        {
            SetupReport result = result_.get();
            result.nvidia = nvidia;
            fe.SetSetup(result);
        }
        catch (const std::exception&)
        {
            SetupReport failed;
            failed.phase = Phase::Result;
            failed.check.status = OriginalStatus::Unreadable;
            fe.SetSetup(failed);
        }
    }
    else if (!current.pickingCd) fe.SetupProgress(checked_.load(), OriginalArchives().size());
}

size_t SetupReport::DownloadBytes() const
{
    return ToolchainSetup::DownloadBytes(DownloadTool(phase));
}

std::string SetupReport::Heading() const
{
    if (pickingCd) return "Choose the music CD";
    if (Downloading())
    {
        if (cancelDownload) return "Cancelling download";
        const bool verifying = downloaded == DownloadBytes();
        if (phase == Phase::UpscalerDownload) return verifying ? "Checking Real-ESRGAN" : "Preparing Real-ESRGAN";
        return verifying ? "Checking Python" : "Preparing Python";
    }
    if (phase == Phase::PythonReady) return "Python is ready";
    if (phase == Phase::PythonFailed) return "Python setup failed";
    if (phase == Phase::UpscalerReady) return "Real-ESRGAN is ready";
    if (phase == Phase::UpscalerFailed) return "Real-ESRGAN setup failed";
    if (phase == Phase::CpuReady) return "CPU bicubic selected";
    if (phase == Phase::QualitySaveFailed) return "Could not save quality";
    if (Busy()) return phase == Phase::Browse && !check.checked ? "Choose your game folder"
                       : check.checked ? "Checking archives" : "Looking for Screamer (1995)";
    if (phase == Phase::Confirm && check.status == OriginalStatus::UnknownEdition) return "Try this unverified copy?";
    if (phase == Phase::Confirm) return existing ? "Replace existing content?" : "Change the saved game folder?";
    if (phase == Phase::Saved) return "Game folder saved";
    if (phase == Phase::SaveFailed) return "Could not save your choice";
    if (phase == Phase::PickerFailed) return "Could not open the folder picker";
    switch (check.status)
    {
    case OriginalStatus::Verified: return "All archives verified";
    case OriginalStatus::Missing: return "Missing archive";
    case OriginalStatus::Damaged: return "Damaged archive";
    case OriginalStatus::UnknownEdition: return "Unknown or modified edition";
    case OriginalStatus::Unreadable: return "Cannot read game files";
    default: return "Game folder not found";
    }
}

std::string SetupReport::Advice() const
{
    if (pickingCd) return "Select the CUE file. The music stays on your disc image.";
    if (!Busy() && phase != Phase::Confirm && !cdError.empty()) return cdError;
    if (phase == Phase::Result && cd.installed && !cd.linked && check.status == OriginalStatus::Verified)
        return "Choose a music CUE to link it to your installation now, or continue without CD music.";
    if (phase == Phase::UpscalerDownload) return "Checking the Upscayl backend and Standard 4x model from GitHub.";
    if (phase == Phase::PythonDownload) return "Checking the private runtime and packages. Your system Python stays unchanged.";
    if (phase == Phase::PythonReady) return "Real-ESRGAN needs an available NVIDIA Vulkan GPU. CPU bicubic skips the model download.";
    if (phase == Phase::PythonFailed || phase == Phase::UpscalerFailed) return downloadError;
    if (CanGenerate() && destination.empty()) return "Check your local app data folder before installing.";
    if (CanGenerate() && existing) return "Install a new version and keep the current one for rollback.";
    if (CanGenerate()) return "Build content from your copy and install it. You can cancel during generation.";
    if (phase == Phase::QualitySaveFailed) return "Check access to your settings folder and choose a quality again.";
    if (Busy()) return "Setup checks your local files without changing them.";
    if (phase == Phase::Confirm && check.status == OriginalStatus::UnknownEdition)
        return "Generation may fail or produce incorrect content. Save this folder and continue?";
    if (phase == Phase::Confirm) return "Save this source for the next install? Your existing files will stay in place.";
    if (phase == Phase::Saved) return "Optional download from python.org and PyPI for local generation. No game data is downloaded.";
    if (phase == Phase::SaveFailed) return "Check that you can write to your settings folder, then try again.";
    if (phase == Phase::PickerFailed) return "Try choosing the folder again or search the usual GOG locations.";
    switch (check.status)
    {
    case OriginalStatus::Verified: return "Save this folder, then choose the tools for local generation.";
    case OriginalStatus::Missing: return check.file + " is missing. Choose a complete copy or repair the game and retry.";
    case OriginalStatus::Damaged: return check.file + " is damaged. Repair the game from your original media and retry.";
    case OriginalStatus::UnknownEdition:
        return (check.differences == 1 ? check.file + " differs" :
                std::to_string(check.differences) + " archives differ, including " + check.file) +
               ". This copy may be incompatible.";
    case OriginalStatus::Unreadable: return "Check access to " + (check.file.empty() ? "the folder" : check.file) + " or choose a local copy.";
    default: return "Choose your Screamer (1995) folder. Look for the DATA and GFX subfolders.";
    }
}
