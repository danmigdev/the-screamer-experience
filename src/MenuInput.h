#pragma once

// Menu input: keyboard (arrows, Enter, Esc, Backspace, Page Up / Down, typed characters), the
// first XInput pad (d-pad or left stick with auto-repeat, A, B, Start, LB / RB) and the mouse
// (point, click, right click = back, wheel) turned into MenuEvents for src/Frontend.*.

#include "Common.h"
#include "Frontend.h"

#include <bitset>

class MenuView;
class MenuPointer;

// What the window procedure collected since the last frame (main.cpp fills it).
struct MenuRawInput
{
    std::vector<UINT> keys;     // WM_KEYDOWN including auto-repeat
    std::vector<uint8_t> repeats; // per key: 1 = the keyboard's auto-repeat of a held key
    struct Character
    {
        wchar_t value;
        bool repeat;
    };
    std::vector<Character> chars; // WM_CHAR
    bool moved = false;
    float mouseX = 0.0f, mouseY = 0.0f;
    float clickX = 0.0f, clickY = 0.0f;
    int clicks = 0, rightClicks = 0, wheel = 0; // wheel in notches, + = up

    // Windows can send passive movement and wheel messages to a background
    // window. A button press can itself bring this window to the foreground.
    void FilterPointer(bool foreground)
    {
        if (foreground) return;
        moved = false;
        wheel = 0;
    }

    void Clear()
    {
        keys.clear();
        repeats.clear();
        chars.clear();
        moved = false;
        clicks = rightClicks = wheel = 0;
    }
};

// WM_KEYDOWN marks the first press after key-up as a non-repeat. Only keys
// first pressed in this race menu may repeat here.
struct MenuRaceKeys
{
    std::bitset<256> pressed; // Windows virtual keys
    void Clear() { pressed.reset(); }
    bool Allow(UINT key, bool repeat)
    {
        if (key >= pressed.size()) return false;
        if (!repeat) pressed.set(key);
        return pressed.test(key);
    }
};

// Sample actual buttons even when inactive. Losing focus is not a physical
// release, and a held direction must settle before menu repeat starts again.
struct MenuPadState
{
    WORD lastButtons = 0;
    uint32_t lastControls = 0;
    bool waitForCentre = false;

    void Disconnect()
    {
        // On reconnect the first sample establishes what was already held.
        lastButtons = 0xffff;
        lastControls = UINT32_MAX;
        waitForCentre = true;
    }

    uint32_t NewControls(uint32_t controls)
    {
        const uint32_t fresh = controls & ~lastControls;
        lastControls = controls;
        return fresh;
    }

    WORD Update(WORD buttons, bool directional, bool foreground, bool binding, MenuAction mouse = MenuAction::None,
                bool driving = false)
    {
        // A click can change the page. Latch simultaneous pad input without
        // acting on the new page. Hover and missed clicks leave the pad live.
        const bool active = foreground && (mouse == MenuAction::None || mouse == MenuAction::Point);
        const WORD pressed = WORD(buttons & ~lastButtons);
        lastButtons = buttons;
        // A direction held through pause belongs to the race. Start and Back still need their edges.
        if (!directional) waitForCentre = false;
        else if (!active || binding || driving) waitForCentre = true;
        return active ? pressed : 0;
    }
};

class MenuInput
{
public:
    // inRace: Esc / pad Start open the pause menu when no menu is shown; lobby: pad Start is the
    // host's countdown key there (no pause).
    std::vector<MenuEvent> Poll(MenuRawInput& raw, HWND hwnd, const MenuView* view, bool menuActive, bool inRace,
                                bool lobby, double dt, const MenuPointer* pointer = nullptr, bool binding = false, bool match = false);
    bool Pointing() const { return pointing_; }

private:
    bool pointing_ = false;
    int pad_ = -1;
    double padProbe_ = 0.0;
    MenuPadState padState_;
    MenuRaceKeys raceKeys_;
    UINT boundKey_ = 0;
    int heldDir_ = 0;      // 1 up, 2 down, 3 left, 4 right
    double heldTime_ = 0.0, repeatAt_ = 0.0;
};
