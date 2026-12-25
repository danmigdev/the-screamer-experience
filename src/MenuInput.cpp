#include "MenuInput.h"

#include "MenuView.h"
#include "MenuPointer.h"
#include "DrivingPad.h"

#include <Xinput.h>

std::vector<MenuEvent> MenuInput::Poll(MenuRawInput& raw, HWND hwnd, const MenuView* view, bool menuActive, bool inRace,
                                       bool lobby, double dt, const MenuPointer* pointer, bool binding, bool match)
{
    std::vector<MenuEvent> out;
    auto push = [&](MenuAction a, bool repeat = false) {
        pointing_ = false;
        out.push_back(MenuEvent{a, 0, -1, 0, repeat});
    };
    const bool focus = hwnd && GetForegroundWindow() == hwnd;
    if (!menuActive || !raw.keys.empty()) pointing_ = false;
    const float x = raw.clicks ? raw.clickX : raw.mouseX, y = raw.clicks ? raw.clickY : raw.mouseY;
    MenuEvent hit;
    // A client-area press can itself activate the window. Only polled devices
    // require a foreground check. Mouse messages are addressed to the window.
    if (menuActive && pointer && (raw.moved || raw.clicks || raw.wheel))
    {
        hit = pointer->Hit(x, y);
        if (view && hit.action == MenuAction::None)
        {
            int part = 0;
            const int row = view->HitTest(x, y, part);
            if (row >= 0) hit = {MenuAction::Click, 0, row, part};
        }
        pointing_ = true;
    }

    constexpr int dz = 16000; // menu stick threshold
    // While binding, never also treat a key as navigation, a character or a second choice.
    if (binding)
    {
        for (size_t i = 0; focus && i < raw.keys.size(); ++i)
        {
            if (i < raw.repeats.size() && raw.repeats[i]) continue;
            const UINT key = raw.keys[i];
            push(key == VK_ESCAPE ? MenuAction::Back : MenuAction::BindKey);
            out.back().control = int(key);
            boundKey_ = key;
            break;
        }
        if (focus && (raw.rightClicks || (raw.clicks && hit.action == MenuAction::Back)) && out.empty()) push(MenuAction::Back);
        raw.Clear();
    }

    // Keyboard.
    for (size_t i = 0; i < raw.keys.size(); ++i)
    {
        const UINT k = raw.keys[i];
        const bool repeat = i < raw.repeats.size() && raw.repeats[i] != 0;
        if (k == boundKey_)
        {
            if (repeat) continue;
            boundKey_ = 0;
        }
        if (k == VK_PAUSE)
        {
            if (!repeat) push(MenuAction::Settings);
            continue;
        }
        if (!menuActive)
        {
            if (k == VK_ESCAPE && inRace && !repeat) push(MenuAction::Pause);
            continue;
        }
        switch (k)
        {
        case VK_UP: push(MenuAction::Up, repeat); break;
        case VK_DOWN: push(MenuAction::Down, repeat); break;
        case VK_LEFT: push(MenuAction::Left, repeat); break;
        case VK_RIGHT: push(MenuAction::Right, repeat); break;
        case VK_RETURN: push(MenuAction::Accept, repeat); break;
        case VK_ESCAPE: if (!inRace || !repeat) push(inRace ? MenuAction::Pause : MenuAction::Back); break;
        case VK_BACK: if (!inRace || !repeat) push(MenuAction::Erase); break;
        case VK_PRIOR: push(MenuAction::PagePrev); break;
        case VK_NEXT: push(MenuAction::PageNext); break;
        default: break;
        }
    }
    if (menuActive)
        for (const auto& [c, repeat] : raw.chars)
            if (c >= 32 && c < 127) out.push_back(MenuEvent{MenuAction::Char, char(c), -1, 0, repeat});

    // Mouse.
    if (menuActive && pointer && out.empty())
    {
        const MenuEvent action = MenuPointer::Action(hit, raw.moved, raw.clicks > 0, raw.rightClicks > 0);
        if (action.action != MenuAction::None) out.push_back(action);
        if (!raw.clicks && !raw.rightClicks && (view || hit.action != MenuAction::None))
        {
            for (int i = 0; i < raw.wheel; ++i) push(MenuAction::Up);
            for (int i = 0; i < -raw.wheel; ++i) push(MenuAction::Down);
        }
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
        waitForCentre_ = false;
        lastControls_ = 0;
        lastButtons_ = 0;
        return out;
    }
    const XINPUT_GAMEPAD& g = s.Gamepad;
    const WORD b = focus ? g.wButtons : 0;
    const WORD pressed = WORD(b & ~lastButtons_);
    lastButtons_ = b;
    // A held activation button cannot be captured until it is released and pressed again.
    const uint32_t controls = DrivingPad(g, 0.5f).Pressed();
    const uint32_t fresh = controls & ~lastControls_;
    lastControls_ = controls;
    if (!focus) return out;
    if (binding)
    {
        heldDir_ = 0;
        waitForCentre_ = (b & (XINPUT_GAMEPAD_DPAD_UP | XINPUT_GAMEPAD_DPAD_DOWN |
                               XINPUT_GAMEPAD_DPAD_LEFT | XINPUT_GAMEPAD_DPAD_RIGHT)) != 0 ||
                         std::abs(int(g.sThumbLX)) > dz || std::abs(int(g.sThumbLY)) > dz;
        if (out.empty() && (pressed & XINPUT_GAMEPAD_BACK)) push(MenuAction::Back);
        for (int i = 0; out.empty() && i < DrivingBindings::PadCount; ++i)
            if (fresh & (1u << i))
            {
                push(MenuAction::BindPad);
                out.back().control = i;
            }
        if (out.empty() && (pressed & (XINPUT_GAMEPAD_START | XINPUT_GAMEPAD_B | XINPUT_GAMEPAD_Y)))
            push(MenuAction::BindPad); // reserved
        return out;
    }
    if (!menuActive)
    {
        if (match)
        {
            if (pressed & XINPUT_GAMEPAD_A) push(MenuAction::Accept);
            if (pressed & XINPUT_GAMEPAD_B) push(MenuAction::Back);
            if (pressed & XINPUT_GAMEPAD_RIGHT_SHOULDER) push(MenuAction::PageNext);
            if (pressed & XINPUT_GAMEPAD_LEFT_SHOULDER) push(MenuAction::PagePrev);
        }
        if ((pressed & XINPUT_GAMEPAD_START) && inRace && !lobby) push(MenuAction::Pause);
        if ((pressed & XINPUT_GAMEPAD_BACK) && inRace && !lobby) push(MenuAction::CockpitPause);
        heldDir_ = 0;
        return out;
    }
    if (pressed & XINPUT_GAMEPAD_A) push(MenuAction::Accept);
    if (pressed & XINPUT_GAMEPAD_B) push(inRace ? MenuAction::Pause : MenuAction::Back);
    if (pressed & XINPUT_GAMEPAD_START) push(inRace ? MenuAction::Pause : MenuAction::Accept);
    if (pressed & XINPUT_GAMEPAD_LEFT_SHOULDER) push(MenuAction::PagePrev);
    if (pressed & XINPUT_GAMEPAD_RIGHT_SHOULDER) push(MenuAction::PageNext);
    // Direction: d-pad or the left stick, auto-repeat after 0.4 s every 0.09 s.
    int dir = 0;
    if ((b & XINPUT_GAMEPAD_DPAD_UP) || g.sThumbLY > dz) dir = 1;
    else if ((b & XINPUT_GAMEPAD_DPAD_DOWN) || g.sThumbLY < -dz) dir = 2;
    else if ((b & XINPUT_GAMEPAD_DPAD_LEFT) || g.sThumbLX < -dz) dir = 3;
    else if ((b & XINPUT_GAMEPAD_DPAD_RIGHT) || g.sThumbLX > dz) dir = 4;
    // A direction just assigned to driving must not move or edit a menu row.
    if (waitForCentre_)
    {
        if (dir) return out;
        waitForCentre_ = false;
    }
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
