#include "MenuInput.h"

#include "MenuView.h"

#include <Xinput.h>

std::vector<MenuEvent> MenuInput::Poll(MenuRawInput& raw, HWND hwnd, const MenuView* view, bool menuActive, bool inRace,
                                       bool lobby, double dt, int sceneRow)
{
    std::vector<MenuEvent> out;
    auto push = [&](MenuAction a, bool repeat = false) { out.push_back(MenuEvent{a, 0, -1, 0, repeat}); };
    const bool focus = hwnd && GetForegroundWindow() == hwnd;

    // Keyboard.
    for (size_t i = 0; i < raw.keys.size(); ++i)
    {
        const UINT k = raw.keys[i];
        const bool repeat = i < raw.repeats.size() && raw.repeats[i] != 0;
        if (!menuActive)
        {
            if (k == VK_ESCAPE && inRace) push(MenuAction::Pause);
            continue;
        }
        switch (k)
        {
        case VK_UP: push(MenuAction::Up, repeat); break;
        case VK_DOWN: push(MenuAction::Down, repeat); break;
        case VK_LEFT: push(MenuAction::Left, repeat); break;
        case VK_RIGHT: push(MenuAction::Right, repeat); break;
        case VK_RETURN: push(MenuAction::Accept, repeat); break;
        case VK_ESCAPE: push(inRace ? MenuAction::Pause : MenuAction::Back); break;
        case VK_BACK: push(MenuAction::Erase); break;
        case VK_PRIOR: push(MenuAction::PagePrev); break;
        case VK_NEXT: push(MenuAction::PageNext); break;
        default: break;
        }
    }
    if (menuActive)
        for (const auto& [c, repeat] : raw.chars)
            if (c >= 32 && c < 127) out.push_back(MenuEvent{MenuAction::Char, char(c), -1, 0, repeat});

    // Mouse.
    if (menuActive && (view || sceneRow >= 0))
    {
        int part = 0;
        const int row = view ? view->HitTest(raw.mouseX, raw.mouseY, part) : sceneRow;
        if (raw.moved && row >= 0) out.push_back(MenuEvent{MenuAction::Point, 0, row, 0});
        for (int i = 0; i < raw.clicks && row >= 0; ++i) out.push_back(MenuEvent{MenuAction::Click, 0, row, part});
        for (int i = 0; i < raw.rightClicks; ++i) push(inRace ? MenuAction::Pause : MenuAction::Back);
        for (int i = 0; i < raw.wheel; ++i) push(MenuAction::Up);
        for (int i = 0; i < -raw.wheel; ++i) push(MenuAction::Down);
    }
    raw.Clear();

    // Pad: rescanned every 2 s while none is connected.
    padProbe_ -= dt;
    if (pad_ < 0 && padProbe_ <= 0.0)
    {
        padProbe_ = 2.0;
        for (DWORD i = 0; i < XUSER_MAX_COUNT; ++i)
        {
            XINPUT_STATE s = {};
            if (XInputGetState(i, &s) == ERROR_SUCCESS)
            {
                pad_ = int(i);
                break;
            }
        }
    }
    if (pad_ < 0) return out;
    XINPUT_STATE s = {};
    if (XInputGetState(DWORD(pad_), &s) != ERROR_SUCCESS)
    {
        pad_ = -1;
        return out;
    }
    const XINPUT_GAMEPAD& g = s.Gamepad;
    const WORD b = focus ? g.wButtons : 0;
    const WORD pressed = WORD(b & ~lastButtons_);
    lastButtons_ = b;
    if (!focus) return out;
    if (!menuActive)
    {
        if ((pressed & XINPUT_GAMEPAD_START) && inRace && !lobby) push(MenuAction::Pause);
        heldDir_ = 0;
        return out;
    }
    if (pressed & XINPUT_GAMEPAD_A) push(MenuAction::Accept);
    if (pressed & XINPUT_GAMEPAD_B) push(inRace ? MenuAction::Pause : MenuAction::Back);
    if (pressed & XINPUT_GAMEPAD_START) push(inRace ? MenuAction::Pause : MenuAction::Accept);
    if (pressed & XINPUT_GAMEPAD_LEFT_SHOULDER) push(MenuAction::PagePrev);
    if (pressed & XINPUT_GAMEPAD_RIGHT_SHOULDER) push(MenuAction::PageNext);
    // Direction: d-pad or the left stick, auto-repeat after 0.4 s every 0.09 s.
    const SHORT dz = 16000;
    int dir = 0;
    if ((b & XINPUT_GAMEPAD_DPAD_UP) || g.sThumbLY > dz) dir = 1;
    else if ((b & XINPUT_GAMEPAD_DPAD_DOWN) || g.sThumbLY < -dz) dir = 2;
    else if ((b & XINPUT_GAMEPAD_DPAD_LEFT) || g.sThumbLX < -dz) dir = 3;
    else if ((b & XINPUT_GAMEPAD_DPAD_RIGHT) || g.sThumbLX > dz) dir = 4;
    const MenuAction acts[] = {MenuAction::None, MenuAction::Up, MenuAction::Down, MenuAction::Left, MenuAction::Right};
    if (dir != heldDir_)
    {
        heldDir_ = dir;
        heldTime_ = 0.0;
        repeatAt_ = 0.4;
        if (dir) push(acts[dir]);
    }
    else if (dir)
    {
        heldTime_ += dt;
        if (heldTime_ >= repeatAt_)
        {
            repeatAt_ += 0.09;
            push(acts[dir], true);
        }
    }
    return out;
}
