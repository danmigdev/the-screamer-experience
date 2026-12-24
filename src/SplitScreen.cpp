#include "SplitScreen.h"
#include <winsock2.h>
#include <stdexcept>

namespace
{
constexpr wchar_t kClass[] = L"TSE.LocalRace";

LRESULT CALLBACK FrameProc(HWND hwnd, UINT msg, WPARAM w, LPARAM l)
{
    if (msg == WM_SIZE && w != SIZE_MINIMIZED)
    {
        const int half = HIWORD(l) / 2;
        for (int id : {1, 2})
            if (HWND view = GetDlgItem(hwnd, id))
                SetWindowPos(view, nullptr, 0, id == 1 ? 0 : half + 1, LOWORD(l),
                             id == 1 ? half : HIWORD(l) - half - 1, SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS);
        return 0;
    }
    if (msg == WM_CLOSE || (msg == WM_KEYDOWN && w == VK_ESCAPE))
    {
        SetPropW(hwnd, L"Finished", reinterpret_cast<HANDLE>(1));
        return 0;
    }
    return DefWindowProcW(hwnd, msg, w, l);
}

// Loopback only. Ask Winsock for a free port so independent PCs and LAN
// sessions on this machine don't compete for the user's normal host port.
int LocalPort()
{
    WSADATA data = {};
    if (WSAStartup(MAKEWORD(2, 2), &data)) return 0;
    SOCKET s = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    sockaddr_in a = {};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int size = sizeof(a);
    int port = 0;
    if (s != INVALID_SOCKET)
    {
        if (bind(s, reinterpret_cast<sockaddr*>(&a), size) == 0 &&
            getsockname(s, reinterpret_cast<sockaddr*>(&a), &size) == 0) port = ntohs(a.sin_port);
        closesocket(s);
    }
    WSACleanup();
    return port;
}

std::wstring Arg(const std::wstring& value)
{
    std::wstring out = L"\"";
    size_t slash = 0;
    for (wchar_t ch : value)
    {
        if (ch == L'\\') { ++slash; continue; }
        out.append(ch == L'"' ? 2 * slash + 1 : slash, L'\\');
        out += ch;
        slash = 0;
    }
    out.append(2 * slash, L'\\');
    return out + L"\"";
}

HANDLE Seat(const std::vector<std::wstring>& args, HWND frame, int seat, int port)
{
    wchar_t exe[32768] = {};
    if (!GetModuleFileNameW(nullptr, exe, DWORD(std::size(exe)))) return nullptr;
    std::wstring line = Arg(exe);
    for (size_t i = 0; i < args.size(); ++i)
    {
        const auto& a = args[i];
        if (a == L"--split-screen" || a == L"--fullscreen" || a == L"--menu") continue;
        if (a == L"--record" || a == L"--audio-capture" || a == L"--frame-log" || a == L"--screenshot" || a == L"--trace")
        {
            if (seat == 2) { ++i; continue; }
        }
        line += L" " + Arg(a);
    }
    line += L" --split-view " + std::to_wstring(reinterpret_cast<uintptr_t>(frame)) + L" " + std::to_wstring(seat);
    line += seat == 1 ? L" --autostart 2 --host 127.0.0.1:" : L" --music off --join 127.0.0.1:";
    line += std::to_wstring(port);
    STARTUPINFOW start = {};
    start.cb = sizeof(start);
    PROCESS_INFORMATION process = {};
    if (!CreateProcessW(exe, line.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &start, &process))
        return nullptr;
    CloseHandle(process.hThread);
    return process.hProcess;
}
}

HWND MakeSplitView(WNDCLASSEXW wc, HWND container, int seat)
{
    wchar_t name[64] = {};
    if (!GetClassNameW(container, name, int(std::size(name))) || wcscmp(name, kClass) != 0 ||
        (seat != 1 && seat != 2)) throw std::runtime_error("Invalid split-screen frame");
    RECT rect{};
    GetClientRect(container, &rect);
    const int half = rect.bottom / 2;
    const int y = seat == 1 ? 0 : half + 1;
    HWND view = CreateWindowExW(WS_EX_NOPARENTNOTIFY, wc.lpszClassName, L"Race", WS_CHILD | WS_VISIBLE,
                                0, y, rect.right, seat == 1 ? half : rect.bottom - y, container,
                                reinterpret_cast<HMENU>(INT_PTR(seat)), wc.hInstance, nullptr);
    if (!view) throw std::runtime_error("Split-screen view failed");
    return view;
}

int RunSplitScreen(const std::vector<std::wstring>& args, UINT width, UINT height, bool fullscreen, HWND owner)
{
    const int port = LocalPort();
    if (!port) return 1;
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    WNDCLASSEXW wc = {};
    wc.cbSize = sizeof(wc);
    wc.hInstance = GetModuleHandleW(nullptr);
    wc.lpszClassName = kClass;
    wc.hbrBackground = static_cast<HBRUSH>(GetStockObject(BLACK_BRUSH));
    wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
    wc.lpfnWndProc = FrameProc;
    RegisterClassExW(&wc);
    MONITORINFO mi = {sizeof(mi)};
    GetMonitorInfoW(MonitorFromWindow(owner, MONITOR_DEFAULTTOPRIMARY), &mi);
    const RECT bounds = fullscreen ? mi.rcMonitor : mi.rcWork;
    const DWORD style = (fullscreen ? WS_POPUP : WS_OVERLAPPEDWINDOW) | WS_CLIPCHILDREN;
    RECT rect = {0, 0, LONG(width), LONG(height)};
    AdjustWindowRect(&rect, style, FALSE);
    const int w = std::min(rect.right - rect.left, bounds.right - bounds.left);
    const int h = std::min(rect.bottom - rect.top, bounds.bottom - bounds.top);
    HWND frame = CreateWindowExW(0, kClass, L"Split screen    P1  Arrows    P2  WASD or gamepad    Esc  Return", style,
                                 fullscreen ? bounds.left : bounds.left + (bounds.right - bounds.left - w) / 2,
                                 fullscreen ? bounds.top : bounds.top + (bounds.bottom - bounds.top - h) / 2,
                                 fullscreen ? bounds.right - bounds.left : w, fullscreen ? bounds.bottom - bounds.top : h,
                                 nullptr, nullptr, wc.hInstance, nullptr);
    if (!frame) return 1;
    if (owner) ShowWindow(owner, SW_HIDE);
    ShowWindow(frame, SW_SHOW);
    SetForegroundWindow(frame);
    HANDLE seats[] = {Seat(args, frame, 1, port), Seat(args, frame, 2, port)};
    int result = !seats[0] || !seats[1];
    bool closing = false;
    ULONGLONG until = 0;
    for (;;)
    {
        MSG m;
        while (PeekMessageW(&m, nullptr, 0, 0, PM_REMOVE))
        {
            if (m.message == WM_QUIT) SetPropW(frame, L"Finished", reinterpret_cast<HANDLE>(1));
            TranslateMessage(&m);
            DispatchMessageW(&m);
        }
        int live = 0;
        for (HANDLE& p : seats)
        {
            if (!p) continue;
            if (WaitForSingleObject(p, 0) == WAIT_TIMEOUT) { ++live; continue; }
            DWORD code = 1;
            GetExitCodeProcess(p, &code);
            if (code && !closing) result = 1;
            CloseHandle(p);
            p = nullptr;
        }
        if (!live) break;
        if (!closing && (live != 2 || GetPropW(frame, L"Finished") ||
            (GetAncestor(GetForegroundWindow(), GA_ROOT) == frame && (GetAsyncKeyState(VK_ESCAPE) & 0x8000))))
        {
            closing = true;
            until = GetTickCount64() + 8000;
        }
        if (closing)
        {
            for (int id : {1, 2})
                if (HWND child = GetDlgItem(frame, id)) PostMessageW(child, WM_CLOSE, 0, 0);
            if (GetTickCount64() > until)
                for (HANDLE p : seats) if (p) TerminateProcess(p, 1); // only our own hung child
        }
        MsgWaitForMultipleObjects(0, nullptr, FALSE, 20, QS_ALLINPUT);
    }
    DestroyWindow(frame);
    if (owner)
    {
        ShowWindow(owner, SW_SHOW);
        SetForegroundWindow(owner);
    }
    return result;
}
