#ifdef TSE_S2_SETUP
#include "Common.h"
#include "S2SetupWindow.h"
#include "../setup/S2SetupIds.h"

#include <commctrl.h>
#include <shobjidl.h>
#include <mutex>
#include <stdexcept>
#include <thread>

#pragma comment(lib, "comctl32.lib")
#pragma comment(linker, "\"/manifestdependency:type='win32' name='Microsoft.Windows.Common-Controls' version='6.0.0.0' processorArchitecture='*' publicKeyToken='6595b64144ccf1df' language='*'\"")

namespace
{
constexpr UINT kUpdate = WM_APP + 1;
constexpr UINT kFinished = WM_APP + 2;
constexpr COLORREF kHeader = RGB(22, 32, 52);

std::wstring Field(HWND dialog, int id)
{
    const HWND edit = GetDlgItem(dialog, id);
    std::wstring value(size_t(GetWindowTextLengthW(edit)) + 1, L'\0');
    value.resize(size_t(GetWindowTextW(edit, value.data(), int(value.size()))));
    return value;
}

void Browse(HWND dialog, int target, bool folder)
{
    ComPtr<IFileOpenDialog> picker;
    CHECK_HR(CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&picker)));
    DWORD options = 0;
    CHECK_HR(picker->GetOptions(&options));
    CHECK_HR(picker->SetOptions(options | FOS_FORCEFILESYSTEM | FOS_NOCHANGEDIR | FOS_DONTADDTORECENT |
                                (folder ? FOS_PICKFOLDERS : FOS_FILEMUSTEXIST)));
    if (!folder)
    {
        const COMDLG_FILTERSPEC types[] = {{L"Installation ZIP or disc", L"*.zip;*.iso;*.cue;*.bin"}};
        CHECK_HR(picker->SetFileTypes(1, types));
    }
    const HRESULT result = picker->Show(dialog);
    if (result == HRESULT_FROM_WIN32(ERROR_CANCELLED)) return;
    CHECK_HR(result);
    ComPtr<IShellItem> item;
    CHECK_HR(picker->GetResult(&item));
    PWSTR path = nullptr;
    CHECK_HR(item->GetDisplayName(SIGDN_FILESYSPATH, &path));
    SetDlgItemTextW(dialog, target, path);
    CoTaskMemFree(path);
}

struct Window
{
    const S2Request& initial;
    const S2Prepare& prepare;
    HBRUSH banner = CreateSolidBrush(kHeader);
    HFONT title = nullptr;
    std::thread worker;
    bool complete = false;
    std::vector<std::wstring> choices, pendingChoices;

    // The worker never touches controls. Cancellation and the transition to
    // publication share a lock so only one can win, even with queued clicks.
    std::mutex mutex;
    std::wstring message, audio;
    int percent = 0;
    bool cancel = false, finishing = false;

    Window(const S2Request& request, const S2Prepare& action) : initial(request), prepare(action) {}

    ~Window()
    {
        if (worker.joinable())
        {
            RequestCancel();
            worker.join();
        }
        DeleteObject(banner);
        if (title) DeleteObject(title);
    }

    bool RequestCancel()
    {
        std::lock_guard<std::mutex> lock(mutex);
        if (finishing) return false;
        cancel = true;
        message = L"Stopping safely. Please wait for the worker to finish.";
        return true;
    }

    void Report(HWND dialog, const std::string& stage, size_t done, size_t total, bool final)
    {
        std::lock_guard<std::mutex> lock(mutex);
        if (cancel) throw std::runtime_error("Setup cancelled. Previous selection retained.");
        if (final) finishing = true;
        if (stage.empty()) return;
        message = Utf8ToWide(stage);
        percent = total ? int(100 * done / total) : 0;
        if (total)
            message += L"   " + std::to_wstring(done) + L" of " + std::to_wstring(total) +
                       L"   (" + std::to_wstring(total - done) + L" remaining)";
        PostMessageW(dialog, kUpdate, 0, 0);
    }

    void Refresh(HWND dialog)
    {
        std::unique_lock<std::mutex> guard(mutex);
        const auto text = message;
        const auto notice = audio;
        const int position = percent;
        const bool canCancel = !cancel && !finishing;
        guard.unlock();
        SetDlgItemTextW(dialog, IDC_S2_STATUS, text.c_str());
        SetDlgItemTextW(dialog, IDC_S2_AUDIO, notice.c_str());
        SendDlgItemMessageW(dialog, IDC_S2_BAR, PBM_SETPOS, position, 0);
        EnableWindow(GetDlgItem(dialog, IDCANCEL), !worker.joinable() || canCancel);
    }

    void SetChoices(HWND dialog, std::vector<std::wstring> roots, bool prefill = false)
    {
        choices = std::move(roots);
        const HWND list = GetDlgItem(dialog, IDC_S2_SELECTION);
        SendMessageW(list, CB_RESETCONTENT, 0, 0);
        if (choices.empty())
            SendMessageW(list, CB_ADDSTRING, 0, LPARAM(L"Automatic for a single installation"));
        // Two nested copies may only differ at the end of a long path.
        const auto dc = GetDC(list);
        const auto previous = SelectObject(dc, HFONT(SendMessageW(list, WM_GETFONT, 0, 0)));
        LONG width = 0;
        for (const auto& root : choices)
        {
            SendMessageW(list, CB_ADDSTRING, 0, LPARAM(root.c_str()));
            SIZE size{};
            if (GetTextExtentPoint32W(dc, root.c_str(), int(root.size()), &size))
                width = std::max(width, size.cx);
        }
        SelectObject(dc, previous);
        ReleaseDC(list, dc);
        SendMessageW(list, CB_SETHORIZONTALEXTENT, width + 8, 0);
        if (choices.empty() || prefill) SendMessageW(list, CB_SETCURSEL, 0, 0);
        EnableWindow(list, !choices.empty() && !complete);
    }

    void OverlayControls(HWND dialog, bool busy)
    {
        const bool enabled = !busy && !complete;
        EnableWindow(GetDlgItem(dialog, IDC_S2_GPU), enabled);
        const bool gpu = enabled && IsDlgButtonChecked(dialog, IDC_S2_GPU) == BST_CHECKED;
        EnableWindow(GetDlgItem(dialog, IDC_S2_OVERLAY), gpu);
        EnableWindow(GetDlgItem(dialog, IDC_S2_OVERLAY_BROWSE), gpu);
    }

    void Controls(HWND dialog, bool busy)
    {
        OverlayControls(dialog, busy);
        for (int id = IDC_S2_SOURCE; id <= IDC_S2_BROWSE; ++id)
            EnableWindow(GetDlgItem(dialog, id), !busy && !complete);
        EnableWindow(GetDlgItem(dialog, IDC_S2_SELECTION), !busy && !complete && !choices.empty());
        const bool choosing = !busy && !complete && !choices.empty() &&
                              SendDlgItemMessageW(dialog, IDC_S2_SELECTION, CB_GETCURSEL, 0, 0) == CB_ERR;
        SetDlgItemTextW(dialog, IDCANCEL, busy ? L"Cancel" : L"Close");
        SetDlgItemTextW(dialog, IDOK, busy ? L"Working..." : complete ? L"Done" : choosing ? L"&Prepare" : L"&Retry");
        EnableWindow(GetDlgItem(dialog, IDOK), !busy);
        ShowWindow(GetDlgItem(dialog, IDCANCEL), complete ? SW_HIDE : SW_SHOW);
        const int focus = busy ? IDCANCEL : choosing ? IDC_S2_SELECTION : IDOK;
        SendMessageW(dialog, WM_NEXTDLGCTL, WPARAM(GetDlgItem(dialog, focus)), TRUE);
    }

    void Start(HWND dialog)
    {
        const bool gpu = IsDlgButtonChecked(dialog, IDC_S2_GPU) == BST_CHECKED;
        S2Request request{Field(dialog, IDC_S2_ROOT), Field(dialog, IDC_S2_SOURCE),
                          gpu ? L"gpu" :
                          IsDlgButtonChecked(dialog, IDC_S2_HD) == BST_CHECKED ? L"offline-hd" : L"cpu",
                          Field(dialog, IDC_S2_PREPARED), gpu ? Field(dialog, IDC_S2_OVERLAY) : L"", {}};
        if (request.root.empty() || request.originals.empty())
        {
            const bool source = request.originals.empty();
            SetDlgItemTextW(dialog, IDC_S2_STATUS, source ? L"Choose the original game files first." :
                                                          L"Choose a writable installation folder.");
            SendMessageW(dialog, WM_NEXTDLGCTL, WPARAM(GetDlgItem(dialog, source ? IDC_S2_SOURCE : IDC_S2_ROOT)), TRUE);
            return;
        }
        if (!choices.empty())
        {
            const auto index = SendDlgItemMessageW(dialog, IDC_S2_SELECTION, CB_GETCURSEL, 0, 0);
            if (size_t(index) >= choices.size())
            {
                SetDlgItemTextW(dialog, IDC_S2_STATUS, L"Choose a source copy to continue.");
                SendMessageW(dialog, WM_NEXTDLGCTL, WPARAM(GetDlgItem(dialog, IDC_S2_SELECTION)), TRUE);
                return;
            }
            request.selection = choices[size_t(index)];
        }
        cancel = finishing = false;
        pendingChoices.clear();
        audio.clear();
        percent = 0;
        message = L"Checking setup paths...";
        worker = std::thread([this, dialog, request] {
            bool success = false;
            try
            {
                S2Feedback feedback;
                feedback.progress = [&](const std::string& label, size_t done, size_t total, bool final) {
                    Report(dialog, label, done, total, final);
                };
                feedback.media = [&](const std::vector<std::wstring>& roots, const std::string& notice) {
                    std::lock_guard<std::mutex> guard(mutex);
                    pendingChoices = roots;
                    audio = Utf8ToWide(notice);
                    PostMessageW(dialog, kUpdate, 0, 0);
                };
                prepare(request, feedback);
                success = true;
            }
            catch (const std::exception& e)
            {
                std::lock_guard<std::mutex> guard(mutex);
                finishing = true;
                message = cancel ? L"Setup cancelled. Previous selection retained. Retry to resume." : Utf8ToWide(e.what());
            }
            PostMessageW(dialog, kFinished, success, 0);
        });
        Controls(dialog, true);
        Refresh(dialog);
    }
};

INT_PTR CALLBACK Dialog(HWND dialog, UINT msg, WPARAM w, LPARAM l)
{
    auto* window = reinterpret_cast<Window*>(GetWindowLongPtrW(dialog, DWLP_USER));
    if (msg == WM_INITDIALOG)
    {
        SetWindowLongPtrW(dialog, DWLP_USER, l);
        window = reinterpret_cast<Window*>(l);
        LOGFONTW font{};
        GetObjectW(reinterpret_cast<HFONT>(SendMessageW(dialog, WM_GETFONT, 0, 0)), sizeof(font), &font);
        font.lfWeight = FW_SEMIBOLD;
        font.lfHeight = font.lfHeight * 3 / 2;
        window->title = CreateFontIndirectW(&font);
        SendDlgItemMessageW(dialog, IDC_S2_TITLE, WM_SETFONT, WPARAM(window->title), TRUE);
        SetDlgItemTextW(dialog, IDC_S2_SOURCE, window->initial.originals.c_str());
        if (window->initial.selection.empty()) window->SetChoices(dialog, {});
        else window->SetChoices(dialog, {window->initial.selection}, true);
        SetDlgItemTextW(dialog, IDC_S2_ROOT, window->initial.root.c_str());
        SetDlgItemTextW(dialog, IDC_S2_PREPARED, window->initial.content.c_str());
        SetDlgItemTextW(dialog, IDC_S2_OVERLAY, window->initial.gpuOverlay.c_str());
        CheckDlgButton(dialog, window->initial.tier == L"gpu" ? IDC_S2_GPU :
                               window->initial.tier == L"offline-hd" ? IDC_S2_HD : IDC_S2_CPU, BST_CHECKED);
        window->OverlayControls(dialog, false);
        return TRUE;
    }
    if (!window) return FALSE;
    if (msg == WM_DESTROY)
    {
        PostQuitMessage(0);
        return TRUE;
    }
    if (msg == WM_CTLCOLORSTATIC && HWND(l) == GetDlgItem(dialog, IDC_S2_TITLE))
    {
        SetTextColor(HDC(w), RGB(255, 190, 94));
        SetBkColor(HDC(w), kHeader);
        return INT_PTR(window->banner);
    }
    const bool busy = window->worker.joinable();
    if (msg == kUpdate)
    {
        window->Refresh(dialog);
        return TRUE;
    }
    if (msg == kFinished && busy)
    {
        window->worker.join();
        window->complete = w != 0;
        if (!window->cancel && !window->pendingChoices.empty())
            window->SetChoices(dialog, std::move(window->pendingChoices));
        window->percent = window->complete ? 100 : 0;
        window->Refresh(dialog);
        window->Controls(dialog, false);
        return TRUE;
    }
    if (msg == WM_CLOSE || (msg == WM_COMMAND && LOWORD(w) == IDCANCEL))
    {
        if (!busy) DestroyWindow(dialog);
        else if (window->RequestCancel()) window->Refresh(dialog);
        return TRUE;
    }
    if (msg == WM_COMMAND && !busy && LOWORD(w) == IDC_S2_SOURCE && HIWORD(w) == EN_CHANGE)
    {
        window->SetChoices(dialog, {});
        window->audio.clear();
        SetDlgItemTextW(dialog, IDC_S2_AUDIO, L"");
        SetDlgItemTextW(dialog, IDC_S2_STATUS, L"Select your own game files and a writable installation folder.");
        SetDlgItemTextW(dialog, IDOK, L"&Prepare");
        return TRUE;
    }
    if (msg != WM_COMMAND || busy || HIWORD(w) != BN_CLICKED) return FALSE;
    try
    {
        switch (LOWORD(w))
        {
        case IDOK:
            if (window->complete) DestroyWindow(dialog);
            else window->Start(dialog);
            break;
        case IDC_S2_FILE: Browse(dialog, IDC_S2_SOURCE, false); break;
        case IDC_S2_FOLDER: Browse(dialog, IDC_S2_SOURCE, true); break;
        case IDC_S2_DEST: Browse(dialog, IDC_S2_ROOT, true); break;
        case IDC_S2_BROWSE: Browse(dialog, IDC_S2_PREPARED, true); break;
        case IDC_S2_OVERLAY_BROWSE: Browse(dialog, IDC_S2_OVERLAY, true); break;
        case IDC_S2_CPU:
        case IDC_S2_HD:
        case IDC_S2_GPU: window->OverlayControls(dialog, false); break;
        default: return FALSE;
        }
    }
    catch (const std::exception& e)
    {
        SetDlgItemTextW(dialog, IDC_S2_STATUS, Utf8ToWide(e.what()).c_str());
    }
    return TRUE;
}
} // namespace

int RunS2SetupWindow(const S2Request& initial, const S2Prepare& prepare)
{
    CHECK_HR(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED));
    struct ComCleanup { ~ComCleanup() { CoUninitialize(); } } cleanup;
    INITCOMMONCONTROLSEX controls{sizeof(controls), ICC_PROGRESS_CLASS};
    InitCommonControlsEx(&controls);
    Window state(initial, prepare);
    HWND dialog = CreateDialogParamW(GetModuleHandleW(nullptr), MAKEINTRESOURCEW(IDD_S2_SETUP),
                                     nullptr, Dialog, LPARAM(&state));
    if (!dialog) throw std::runtime_error("Could not open the local setup window");
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    GetStartupInfoW(&startup);
    ShowWindow(dialog, startup.dwFlags & STARTF_USESHOWWINDOW ? startup.wShowWindow : SW_SHOWNORMAL);
    MSG msg{};
    while (IsWindow(dialog) && GetMessageW(&msg, nullptr, 0, 0) > 0)
    {
        if (!IsDialogMessageW(dialog, &msg))
        {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }
    return state.complete ? 0 : 1;
}
#endif
