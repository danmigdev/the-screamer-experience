// A CPU-only progress window. No Direct3D device lives alongside the GPU worker.
#include "Common.h"
#include "Generation.h"

#include <shellapi.h>
#include <shlobj.h>
#include <mutex>
#include <thread>

namespace
{
namespace fs = std::filesystem;
constexpr UINT kUpdate = WM_APP + 1;
enum class Status { Running, Activating, Cancelled, Failed, Complete };

bool ReadRequest(int argc, wchar_t** argv, Generation::Request& request)
{
    if (!argv || argc < 7 || argc % 2 == 0 || wcscmp(argv[1], L"--parent") || wcscmp(argv[3], L"--quality") ||
        (wcscmp(argv[4], L"cpu") && wcscmp(argv[4], L"realesrgan")) || wcscmp(argv[5], L"--originals")) return false;
    request.parent = wcstoul(argv[2], nullptr, 10);
    request.cpu = !wcscmp(argv[4], L"cpu");
    request.originals = fs::path(argv[6]).lexically_normal();
    for (int i = 7; i < argc; i += 2)
    {
        const auto value = argv[i + 1];
        if (!*value) return false;
        if (!wcscmp(argv[i], L"--music-cue") && request.cue.empty()) request.cue = value;
        else if (!wcscmp(argv[i], L"--auto-start") && !request.autoStart && !wcscmp(value, L"1")) request.autoStart = true;
        else if (!wcscmp(argv[i], L"--source-hashes") && request.sourceHashes.empty()) request.sourceHashes = WideToUtf8(value);
        else if (!wcscmp(argv[i], L"--gpu-luid") && request.gpuLuid.empty() &&
                 wcslen(value) == 16 && wcsspn(value, L"0123456789abcdef") == 16) request.gpuLuid = WideToUtf8(value);
        else return false;
    }
    return request.parent && request.originals.is_absolute() && request.originals.root_name().native().size() == 2 &&
           (request.cpu == request.gpuLuid.empty());
}

// Keep the shortcut on the stable launcher across upgrades and rollback. Never
// write to the real Start menu when setup is using a private local profile.
void AddStartShortcut(const fs::path& launcher)
{
    wchar_t roaming[MAX_PATH], known[MAX_PATH];
    const DWORD n = GetEnvironmentVariableW(L"APPDATA", roaming, MAX_PATH);
    if (!n || n >= MAX_PATH || FAILED(SHGetFolderPathW(nullptr, CSIDL_APPDATA, nullptr, 0, known))) return;
    fs::path menu = fs::path(roaming).lexically_normal();
    if (!menu.is_absolute() || menu.root_name().native().size() != 2 || GetDriveTypeW(menu.root_path().c_str()) != DRIVE_FIXED)
        return;
    if (fs::equivalent(menu, known))
    {
        if (FAILED(SHGetFolderPathW(nullptr, CSIDL_LOCAL_APPDATA, nullptr, 0, known)) ||
            !fs::equivalent(launcher.parent_path().parent_path().parent_path(), known)) return;
    }
    if (GetFileAttributesW(menu.c_str()) & FILE_ATTRIBUTE_REPARSE_POINT) return;
    for (const auto* part : {L"Microsoft", L"Windows", L"Start Menu", L"Programs"})
    {
        menu /= part;
        fs::create_directory(menu);
        if (GetFileAttributesW(menu.c_str()) & FILE_ATTRIBUTE_REPARSE_POINT) return;
    }
    const auto target = menu / L"The Screamer Experience.lnk";
    if (GetFileAttributesW(target.c_str()) != INVALID_FILE_ATTRIBUTES) return;

    ComPtr<IShellLinkW> link;
    ComPtr<IPersistFile> file;
    if (FAILED(CoCreateInstance(CLSID_ShellLink, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&link))) ||
        FAILED(link->SetPath(launcher.c_str())) || FAILED(link->SetWorkingDirectory(launcher.parent_path().c_str())) ||
        FAILED(link.As(&file))) return;

    // IPersistFile can replace existing files. Publish a new name only if still vacant.
    GUID id;
    wchar_t name[40];
    if (FAILED(CoCreateGuid(&id)) || !StringFromGUID2(id, name, 40)) return;
    const auto temp = menu / (std::wstring(name) + L".lnk");
    if (SUCCEEDED(file->Save(temp.c_str(), TRUE)) && MoveFileW(temp.c_str(), target.c_str())) return;
    DeleteFileW(temp.c_str());
}

void TryStartShortcut(const fs::path& launcher)
{
    if (FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED))) return;
    try { AddStartShortcut(launcher); }
    catch (const std::exception&) {} // A read-only profile cannot invalidate a successful installation.
    CoUninitialize();
}

struct Setup
{
    HWND window = nullptr;
    Generation::Request request;
    fs::path launcher;
    std::thread worker;
    std::mutex mutex;
    Generation::Progress progress;
    Status status = Status::Running;
    bool cancel = false, closing = false, offerCpu = false;

    bool Busy() const { return status == Status::Running || status == Status::Activating; }

    void Start()
    {
        if (worker.joinable()) worker.join();
        status = Status::Running;
        cancel = closing = offerCpu = false;
        progress = {"Preparing setup", "Checking the installation location", 0};
        worker = std::thread([this] {
            try
            {
                auto installed = Generation::Run(request, [this](const Generation::Progress& step, bool finalizing) {
                    std::lock_guard<std::mutex> guard(mutex);
                    if (cancel) throw std::runtime_error("Cancelled");
                    if (finalizing) status = Status::Activating;
                    if (progress.stage == step.stage && progress.detail == step.detail &&
                        progress.percent == step.percent && progress.gpu == step.gpu) return;
                    progress = step;
                    PostMessageW(window, kUpdate, 0, 0);
                });
                if (request.autoStart) TryStartShortcut(installed.launcher);
                std::lock_guard<std::mutex> guard(mutex);
                launcher = installed.launcher;
                status = Status::Complete;
                progress = {"Ready to play", installed.music ? "Installation verified. CD music is linked." :
                    "Installation verified. To add music later, reopen setup and choose Set installed music CD.", 100};
            }
            catch (const std::exception& e)
            {
                std::lock_guard<std::mutex> guard(mutex);
                status = cancel ? Status::Cancelled : Status::Failed;
                offerCpu = !cancel && !request.cpu && dynamic_cast<const Generation::GpuUnavailable*>(&e);
                progress.stage = cancel ? "Setup cancelled" : "Setup stopped";
                progress.detail = cancel ? "Your active version is unchanged. Retry to start again." :
                    dynamic_cast<const fs::filesystem_error*>(&e) ? "Check free space and access to local app data, then retry." : e.what();
            }
            PostMessageW(window, kUpdate, 0, 0);
        });
    }
};

constexpr int kWidth = 800, kHeight = 440;
constexpr RECT kPrimary{542, 350, 750, 400}, kClose{396, 350, 526, 400}, kCpu{160, 350, 380, 400};
constexpr COLORREF kPaper = RGB(245, 241, 229), kMuted = RGB(171, 183, 199), kInk = RGB(13, 18, 30);

void Paint(HDC dc, const Setup& setup)
{
    auto fill = [&](RECT rect, COLORREF color) {
        HBRUSH brush = CreateSolidBrush(color);
        FillRect(dc, &rect, brush);
        DeleteObject(brush);
    };
    auto text = [&](RECT rect, const std::wstring& line, int size, COLORREF color, bool heading = false, UINT align = DT_LEFT) {
        HFONT font = CreateFontW(-size, 0, 0, 0, heading ? FW_BLACK : FW_SEMIBOLD, heading, FALSE, FALSE,
                                 DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, heading ? L"Arial" : L"Segoe UI");
        auto old = SelectObject(dc, font);
        SetTextColor(dc, color);
        DrawTextW(dc, line.c_str(), -1, &rect, align | DT_NOPREFIX | DT_END_ELLIPSIS);
        SelectObject(dc, old);
        DeleteObject(font);
    };
    const auto& p = setup.progress;
    const bool success = setup.status == Status::Complete;
    const auto accent = success ? RGB(110, 228, 143) : RGB(255, 170, 61);
    fill({0, 0, kWidth, kHeight}, kInk);
    SetBkMode(dc, TRANSPARENT);
    text({50, 37, 740, 65}, L"THE SCREAMER EXPERIENCE     /     FIRST-RUN SETUP", 16, accent);
    text({50, 85, 680, 151}, setup.cancel && setup.Busy() ? L"Cancelling..." : Utf8ToWide(p.stage), 39, kPaper, true);
    text({660, 88, 750, 148}, std::to_wstring(p.percent) + L"%", 32, accent, true, DT_RIGHT);
    fill({50, 162, 750, 170}, RGB(50, 59, 74));
    fill({50, 162, 50 + 7 * p.percent, 170}, accent);
    text({50, 193, 750, 265}, Utf8ToWide(p.detail), 20, kPaper, false, DT_WORDBREAK);
    text({50, 273, 750, 321}, success ? L"%LOCALAPPDATA%\\The Screamer Experience\\installation\\tse.exe" :
        setup.request.cpu ? L"CPU BICUBIC    /    LOCAL GENERATION" :
        p.gpu.empty() ? L"REAL-ESRGAN    /    LOCAL GENERATION" : Utf8ToWide(p.gpu), 16, kMuted);
    fill({50, 322, 750, 323}, RGB(50, 59, 74));
    if (setup.status == Status::Activating || (setup.cancel && setup.Busy()))
    {
        text({50, 364, 750, 410}, L"Please wait while setup finishes.", 17, kMuted);
        return;
    }
    text({50, 364, 380, 410}, setup.Busy() ? L"ESC   Cancel setup" : L"ESC   Close", 16, kMuted);
    if (!setup.Busy())
    {
        if (setup.offerCpu)
        {
            fill(kCpu, RGB(41, 52, 73));
            text(kCpu, L"USE CPU BICUBIC (C)", 16, kPaper, false, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
        }
        fill(kClose, RGB(41, 52, 73));
        text(kClose, L"CLOSE", 16, kPaper, false, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    }
    fill(kPrimary, accent);
    text(kPrimary, success ? L"START GAME" : setup.Busy() ? L"CANCEL" : L"RETRY", 17, kInk, false,
         DT_CENTER | DT_VCENTER | DT_SINGLELINE);
}

void Launch(HWND hwnd, const fs::path& exe)
{
    STARTUPINFOW startup = {};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process = {};
    std::wstring command = L"\"" + exe.wstring() + L"\"";
    if (CreateProcessW(exe.c_str(), command.data(), nullptr, nullptr, FALSE, 0, nullptr,
                       exe.parent_path().c_str(), &startup, &process))
    {
        CloseHandle(process.hThread);
        CloseHandle(process.hProcess);
        DestroyWindow(hwnd);
    }
    else MessageBoxW(hwnd, L"Installation completed. Try Start Game again or open\n"
                           L"%LOCALAPPDATA%\\The Screamer Experience\\installation\\tse.exe", L"Setup", MB_ICONERROR);
}

LRESULT CALLBACK WindowProc(HWND hwnd, UINT msg, WPARAM w, LPARAM l)
{
    if (msg == WM_NCCREATE)
    {
        auto setup = static_cast<Setup*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(setup));
    }
    auto setup = reinterpret_cast<Setup*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));
    if (!setup) return DefWindowProcW(hwnd, msg, w, l);
    if (msg == WM_DESTROY) { PostQuitMessage(0); return 0; }
    if (msg == WM_PRINTCLIENT)
    {
        std::lock_guard<std::mutex> guard(setup->mutex);
        Paint(reinterpret_cast<HDC>(w), *setup);
        return 0;
    }
    if (msg == WM_PAINT)
    {
        PAINTSTRUCT paint;
        HDC dc = BeginPaint(hwnd, &paint);
        HDC buffer = CreateCompatibleDC(dc);
        auto bitmap = CreateCompatibleBitmap(dc, kWidth, kHeight);
        auto old = SelectObject(buffer, bitmap);
        {
            std::lock_guard<std::mutex> guard(setup->mutex);
            Paint(buffer, *setup);
        }
        BitBlt(dc, 0, 0, kWidth, kHeight, buffer, 0, 0, SRCCOPY);
        SelectObject(buffer, old);
        DeleteObject(bitmap);
        DeleteDC(buffer);
        EndPaint(hwnd, &paint);
        return 0;
    }
    if (msg == kUpdate)
    {
        std::unique_lock<std::mutex> guard(setup->mutex);
        if (setup->closing && !setup->Busy())
        {
            guard.unlock();
            DestroyWindow(hwnd);
            return 0;
        }
        // Several progress updates may already be queued. Consume the request
        // once, only after the worker returned a verified, activated launcher.
        const bool start = setup->status == Status::Complete && setup->request.autoStart;
        if (start) setup->request.autoStart = false;
        const auto& p = setup->progress;
        const auto title = L"The Screamer Experience - " + Utf8ToWide(p.stage) + L" (" + std::to_wstring(p.percent) + L"%)";
        guard.unlock();
        SetWindowTextW(hwnd, title.c_str());
        InvalidateRect(hwnd, nullptr, FALSE);
        if (start) Launch(hwnd, setup->launcher);
        return 0;
    }
    if (msg == WM_CLOSE || msg == WM_LBUTTONUP || msg == WM_KEYDOWN)
    {
        std::unique_lock<std::mutex> guard(setup->mutex);
        POINT point{short(LOWORD(l)), short(HIWORD(l))};
        const bool close = msg == WM_CLOSE || (msg == WM_KEYDOWN && w == VK_ESCAPE) ||
                           (!setup->Busy() && msg == WM_LBUTTONUP && PtInRect(&kClose, point));
        const bool primary = (msg == WM_LBUTTONUP && PtInRect(&kPrimary, point)) ||
                             (!setup->Busy() && msg == WM_KEYDOWN && w == VK_RETURN && !(l & (1 << 30)));
        const bool cpu = setup->offerCpu && ((msg == WM_LBUTTONUP && PtInRect(&kCpu, point)) ||
                         (msg == WM_KEYDOWN && w == 'C' && !(l & (1 << 30))));
        if (!close && !primary && !cpu) return 0;
        if (setup->Busy())
        {
            if (setup->status != Status::Activating) setup->cancel = true;
            if (msg == WM_CLOSE || (close && setup->status == Status::Activating)) setup->closing = true;
            InvalidateRect(hwnd, nullptr, FALSE);
        }
        else if (close) DestroyWindow(hwnd);
        else if (setup->status != Status::Complete)
        {
            if (cpu)
            {
                setup->request.cpu = true;
                setup->request.gpuLuid.clear();
            }
            setup->Start();
            InvalidateRect(hwnd, nullptr, FALSE);
        }
        else
        {
            setup->request.autoStart = false;
            guard.unlock();
            Launch(hwnd, setup->launcher);
        }
        return 0;
    }
    return DefWindowProcW(hwnd, msg, w, l);
}
} // namespace

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int show)
{
    int argc = 0;
    auto argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    Setup setup;
    const bool valid = ReadRequest(argc, argv, setup.request);
    LocalFree(argv);
    if (!valid)
    {
        MessageBoxW(nullptr, L"Open bin\\tse.exe to start first-run setup.", L"Setup", MB_OK);
        return 1;
    }

    WNDCLASSW cls = {};
    cls.hInstance = instance;
    cls.lpszClassName = L"TSEGenerationProgress";
    cls.hCursor = LoadCursorW(nullptr, IDC_ARROW);
    cls.lpfnWndProc = WindowProc;
    if (!RegisterClassW(&cls)) return 1;
    constexpr DWORD style = WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
    RECT rect{0, 0, kWidth, kHeight};
    AdjustWindowRect(&rect, style, FALSE);
    setup.window = CreateWindowW(cls.lpszClassName, L"The Screamer Experience - Setup", style,
        (GetSystemMetrics(SM_CXSCREEN) - kWidth) / 2, (GetSystemMetrics(SM_CYSCREEN) - kHeight) / 2,
        rect.right - rect.left, rect.bottom - rect.top, nullptr, nullptr, instance, &setup);
    if (!setup.window) return 1;
    ShowWindow(setup.window, show);
    setup.Start();
    MSG msg;
    while (GetMessageW(&msg, nullptr, 0, 0) > 0) { TranslateMessage(&msg); DispatchMessageW(&msg); }
    if (setup.worker.joinable()) setup.worker.join();
    return setup.status == Status::Complete ? 0 : 1;
}
