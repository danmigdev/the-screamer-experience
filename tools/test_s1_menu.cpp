// Headless test of the original S1 letter-cube menu's model (src/S1Menu.*): the page layout, the ripple, the line and
// value changes, the two fly-in styles and their alternation, the page fade-in and the logos, leaving the pages (the
// camera's pull-back and roll), NETWORK NOT FOUND's blink; and Screamer 1's profile with the original's options (their
// defaults, the measured value order, the file's round trip, older files); the OPTIONS' effects (increment 3b): DETAIL's
// view distance per level and DIFFICULTY's data file; ENTER YOUR NAME's ring and TRACK SELECTION's row (increment 4a,
// src/S1Select.*): the ring's layout, drop-in and camera walk, the name's input rules, the row's layout, slide and input
// gate, the track names; the profile's name and unlock level (fresh values, round trip, an increment 3b file); CAR
// SELECTION (increment 4b): CARDAT's cars, the row's input rules, slide, layout, spin and camera, the LOADING start's
// hold and fades, the profile's last car and track (an increment 4a file); the race's start lights, end screen and PLAY
// AGAIN? (increment 5a, src/S1RaceEnd.*): the lights on the race's clock, the centring, the clock text, the end lines
// from invented GAME.TXT lines, the 5 s hold, the question's delay, keys, blink, darkening and way out, the start again
// without LOADING; the race clocks, the record tables and BEST LAP (increment 5b, src/S1Records.*): TOTAL and LAP TIME from
// the first crossing of the line, the laps at the line, the HUD stopped at the race's end, the lap to beat, the fresh
// tables, the entry rules, the rows' text, the profile's tables (round trip, an increment 5a file unchanged, bad tables
// left fresh); the profile's difficulty as its file's letter, an unknown value read as the default with the rest of the
// profile kept (issue #84). The expected values are the measurements of the original under DOSBox (plans docs/plans/
// 20261203_203025_s1_front_inc3a_menu_scene.md, 20261203_215011_s1_front_inc3b_sounds_options.md,
// 20261204_002509_s1_front_inc4a_name_track.md, 20261204_013717_s1_front_inc4b_car_loading_race.md,
// 20261204_030633_s1_front_inc5a_lights_end_playagain.md, 20261204_043930_s1_front_inc5b_hud_records.md). Synthetic words and
// invented times only.
// Built and run by tools/test_s1_menu.bat.

#include "ContentIndex.h"
#include "S1Detail.h"
#include "S1Menu.h"
#include "S1Profile.h"
#include "S1RaceEffects.h"
#include "S1RaceEnd.h"
#include "S1Records.h"
#include "S1Select.h"
#include "S1MenuScene.h"
#include "MenuInput.h"
#include "MenuPointer.h"

#include <Xinput.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace
{
int g_checks = 0, g_failed = 0;
constexpr float kPi = 3.14159265f;

void Check(bool ok, const char* what, double got = 0.0, double want = 0.0)
{
    ++g_checks;
    if (!ok)
    {
        ++g_failed;
        std::printf("FAILED: %s (got %.4f, want %.4f)\n", what, got, want);
    }
}

void Near(double got, double want, double tol, const char* what) { Check(std::fabs(got - want) <= tol, what, got, want); }

// Five invented lines of the main page's lengths (11, 12, 13, 12, 7 letters, spaces included).
const std::vector<std::string> kMain = {"ABCDEF GHIJ", "KLMNOPQRSTUV", "WXYZABC DEFGH", "IJKLMNO PQRS", "TUVWXYZ"};
// Six invented lines of the options page.
const std::vector<std::string> kOptions = {"AB CDEFGH", "IJKLM NOPQRS", "TUV WXYZAB: 3", "CDEFGH IJ", "KLMNO PQ", "RSTU VWXYZAB"};

const S1MenuCube* Cube(const S1MenuFrame& f, int line, int letter)
{
    for (const S1MenuCube& c : f.cubes)
        if (c.slot == line * s1scene::kMaxLetters + letter) return &c;
    return nullptr;
}

S1MenuModel Settled(const std::vector<std::string>& lines, int chosen, bool outside = true, int entry = 0)
{
    S1MenuModel m;
    m.Open(lines, chosen, outside, entry);
    for (int i = 0; i < 300; ++i) m.Advance(0.01); // 3 s: fly-in over, fade-in over
    return m;
}

void Pointer()
{
    MenuRawInput raw;
    raw.moved = true;
    raw.wheel = 1;
    raw.clicks = 1;
    raw.clickX = 71;
    raw.mouseX = 420;
    raw.FilterPointer(false);
    Check(!raw.moved && !raw.wheel && raw.clicks == 1 && raw.clickX == 71,
          "background movement cannot steal focus but a window activation click keeps its own coordinates");
    raw.Clear();
    raw.moved = true;
    raw.wheel = -1;
    raw.FilterPointer(true);
    Check(raw.moved && raw.wheel == -1 && !raw.clicks, "the next foreground move or wheel is live without repeating the click");

    MenuRaceKeys keys;
    for (UINT key : {VK_UP, VK_DOWN, VK_LEFT, VK_RIGHT, VK_PRIOR, VK_NEXT, VK_RETURN})
    {
        keys.Clear();
        Check(!keys.Allow(key, true) && !keys.Allow(key, true), "a driving key cannot repeat into a race menu");
        Check(keys.Allow(key, false) && keys.Allow(key, true), "a fresh menu key and its repeats are live");
        keys.Clear();
        Check(!keys.Allow(key, true), "the previous menu cannot arm a held key on re-entry");
    }
    Check(keys.Allow(VK_DOWN, false) && !keys.Allow(VK_UP, true) && keys.Allow(VK_DOWN, true),
          "a different fresh direction cannot release a held driving key");

    MenuPadState pad;
    Check(pad.Update(1, false, true, false) == 1, "first activation is a press");
    Check(!pad.Update(1, true, false, false) && !pad.Update(1, true, true, false) && pad.waitForCentre,
          "reactivating with a button and direction held neither accepts again nor repeats the direction");
    Check(!pad.Update(3, false, false, false) && !pad.Update(3, false, true, false) && !pad.waitForCentre,
          "a button first held in another window stays quiet on return");
    pad.Update(2, false, true, false);
    Check(pad.Update(3, false, true, false) == 1, "only the released and re-pressed button has an edge");
    pad.Update(0, true, true, true);
    pad.Update(0, true, true, false);
    Check(pad.waitForCentre, "a direction held through binding cannot edit the selected row");
    pad.Update(0, false, true, false);
    Check(!pad.waitForCentre, "centering restores directional input");

    const auto backClick = MenuPointer::Action({MenuAction::Back}, false, true, false);
    Check(!pad.Update(XINPUT_GAMEPAD_B, true, true, false, backClick.action) && pad.waitForCentre,
          "Back click consumes a simultaneous B press and stick deflection");
    Check(!pad.Update(XINPUT_GAMEPAD_B, true, true, false) && pad.waitForCentre,
          "held B and stick do not navigate the parent page");
    pad.Update(0, false, true, false);
    Check(!pad.waitForCentre && pad.Update(XINPUT_GAMEPAD_B, false, true, false) == XINPUT_GAMEPAD_B,
          "a fresh B press works after release and centering");
    const auto rightClick = MenuPointer::Action({}, false, false, true);
    Check(!pad.Update(XINPUT_GAMEPAD_A, false, true, false, rightClick.action) &&
          !pad.Update(XINPUT_GAMEPAD_A, false, true, false), "right click neither accepts nor defers a simultaneous A press");
    const MenuEvent row{MenuAction::Click, 0, 3};
    Check(!pad.Update(XINPUT_GAMEPAD_B, false, true, false, MenuPointer::Action(row, true, true, false).action),
          "clicking a row cannot also back out");
    Check(pad.Update(XINPUT_GAMEPAD_A, false, true, false, MenuPointer::Action(row, true, false, false).action) == XINPUT_GAMEPAD_A,
          "hover alone allows a simultaneous pad press");
    Check(pad.Update(XINPUT_GAMEPAD_B, false, true, false, MenuPointer::Action({}, false, true, false).action) == XINPUT_GAMEPAD_B,
          "a missed click leaves the pad live");

    pad.Disconnect();
    const WORD held = XINPUT_GAMEPAD_A | XINPUT_GAMEPAD_START;
    Check(!pad.Update(held, true, true, false) && pad.waitForCentre && !pad.NewControls(3),
          "reconnection cannot accept, unpause, navigate or bind held controls");
    Check(!pad.Update(held, true, true, true) && pad.waitForCentre && !pad.NewControls(3),
          "continuing to hold through a page change stays quiet");
    Check(!pad.Update(XINPUT_GAMEPAD_A, false, true, true) && !pad.waitForCentre && !pad.NewControls(1),
          "centering and a partial release arm only the released controls");
    Check(pad.Update(held, false, true, false) == XINPUT_GAMEPAD_START && pad.NewControls(3) == 2,
          "a fresh press on the reconnected pad is accepted once");
    pad.Disconnect();
    Check(!pad.Update(0, false, true, false) && !pad.waitForCentre && !pad.NewControls(0) &&
          pad.Update(XINPUT_GAMEPAD_A, false, true, false) == XINPUT_GAMEPAD_A && pad.NewControls(1) == 1,
          "a neutral reconnect allows the next press immediately");

    for (WORD button : {WORD(XINPUT_GAMEPAD_START), WORD(XINPUT_GAMEPAD_BACK)})
    {
        MenuPadState race;
        race.Update(0, false, true, false, MenuAction::None, true);
        Check(race.Update(button, true, true, false, MenuAction::None, true) == button && race.waitForCentre,
              "a fresh pause button works while steering");
        Check(!race.Update(button, true, true, false) && race.waitForCentre &&
                  !race.Update(0, true, true, false) && race.waitForCentre,
              "releasing the pause button alone cannot move focus");
        Check(race.Update(XINPUT_GAMEPAD_A, true, true, false) == XINPUT_GAMEPAD_A && race.waitForCentre,
              "a fresh confirmation still works while the direction is latched");
        race.Update(0, false, true, false);
        Check(!race.waitForCentre && race.Update(XINPUT_GAMEPAD_DPAD_DOWN, true, true, false) == XINPUT_GAMEPAD_DPAD_DOWN &&
                  !race.waitForCentre,
              "centering restores fresh menu directions");
    }

    for (unsigned w : {960u, 1280u, 1680u})
    {
        MenuPointer p;
        p.Begin(ScreenId::S1Options, w, 720);
        auto page = Settled(kOptions, 0);
        const float y = 360 - S1MenuModel::RowY(3, 6) * 360 * s1scene::kFocalRows / (s1scene::kEyeZ + s1scene::kEyeBack);
        Check(!p.Matches(ScreenId::S1Options, w, 720), "input gated until page has settled");
        p.Enable(&page);
        Check(!p.Matches(ScreenId::S1Options, w + 1, 720), "discard previous size on resize");
        Check(!p.Matches(ScreenId::S1Main, w, 720), "discard previous screen on entry");
        const MenuEvent hit = p.Hit(float(w) * 0.5f, y);
        Check(hit.row == 3 && hit.action == MenuAction::Click, "projected option row hit");
        Check(MenuPointer::Action(hit, false, false, false).action == MenuAction::None, "still cursor leaves keys in control");
        Check(MenuPointer::Action(hit, true, false, false).action == MenuAction::Point, "motion alone changes focus");
        Check(MenuPointer::Action(hit, false, true, false).action == MenuAction::Click, "click without motion");
        Check(MenuPointer::Action(hit, true, true, false).action == MenuAction::Click, "motion plus press is one click");
        Check(MenuPointer::Action({}, false, false, true).action == MenuAction::Back, "right button on empty space goes back");
        const float scale = std::min(720.0f / 1080.0f, float(w) / 1600.0f);
        const float backX = 96 * scale, backY = 720 - 50 * scale;
        std::vector<MenuPointer::Region> painted;
        auto paint = [&](const MenuPointer::Region& region, float, float, const char*) { painted.push_back(region); };
        for (auto screen : {ScreenId::S1Main, ScreenId::S1Options, ScreenId::S1Champ, ScreenId::S1Career,
                            ScreenId::S1RecordsList, ScreenId::S1Records, ScreenId::S1Special, ScreenId::S1Attack,
                            ScreenId::S1PlayAgain, ScreenId::S1Name, ScreenId::S1Car, ScreenId::S1Track})
        {
            p.Begin(screen, w, 720);
            painted.clear();
            p.AddNavigation(true, scale, paint);
            Check(painted.empty(), "no navigation while a new scene is settling");
            p.Enable();
            p.AddNavigation(true, scale, paint);
            Check(!painted.empty() && painted[0].Contains(backX, backY) && painted[0].event.action == MenuAction::Back,
                  "the visible Back arrow is in the lower left of every interactive scene");
            const auto back = p.Hit(backX, backY);
            Check(MenuPointer::Action(back, true, false, false).action == MenuAction::None &&
                  MenuPointer::Action(back, false, true, false).action == MenuAction::Back,
                  "hover alone never exits and a stationary click triggers Back");
            for (const auto& region : painted)
            {
                const float cx = (region.left + region.right) * 0.5f, cy = (region.top + region.bottom) * 0.5f;
                Check(region.left >= 0 && region.right <= float(w) && region.top >= 0 && region.bottom <= 720 &&
                      p.Hit(cx, cy).action == region.event.action, "each visible control has its own reachable centre");
            }
        }
        Check(p.Hit(173 * scale, backY).action == MenuAction::None, "empty margin beside Back");
        Check(p.Hit(float(w) - backX, backY).action == MenuAction::Accept, "the opposite corner advances the track row");
        p.Add(float(w) - 155, 360, float(w) - 10, 455, MenuAction::Right);
        Check(p.Hit(float(w) - 50, 406).action == MenuAction::Right, "arrow follows right edge");
        Check(p.Hit(50, 406).action == MenuAction::None, "no invisible left arrow");
        Check(p.Hit(float(w) * 0.5f, y).action == MenuAction::None, "no old page target");
        p.Begin(ScreenId::OptionsPage, w, 720);
        p.Enable();
        p.AddNavigation(true, scale, paint);
        Check(p.Hit(51 * scale, 91 * scale).action == MenuAction::Back && !p.At(backX, backY),
              "settings move Back to the title strip and remove the previous scene's control");
        for (auto screen : {ScreenId::Title, ScreenId::S1PlayAgain, ScreenId::S1Loading, ScreenId::Loading})
        {
            p.Begin(screen, w, 720);
            painted.clear();
            p.Enable();
            p.AddNavigation(screen == ScreenId::S1Loading || screen == ScreenId::Loading, scale, paint);
            Check(painted.empty() && !p.At(backX, backY), "no invisible Back target during loading or when disabled");
        }
    }

    S1NameEntry n;
    n.Open("ZED");
    Check(!n.Pick(-1) && !n.Pick(26), "only visible ring indices are legal");
    Check(n.Pick(1) && n.name == "BED" && n.target == 27, "click across the wrap takes the short route");
    Check(!n.Pick(9), "ignore another letter during the camera walk");
    n.Advance(0.5);
    n.Down();
    Check(n.Pick(25) && n.name == "BZD" && n.target == 25, "click affects the edited initial only");
}

void Layout()
{
    // Rows 768 apart around y = -608: the main page's measured 928 .. -2144, the options page's 1312 .. -2528.
    const float main[5] = {928, 160, -608, -1376, -2144};
    for (int i = 0; i < 5; ++i) Near(S1MenuModel::RowY(i, 5), main[i], 1e-3, "main page row y (measured)");
    const float opts[6] = {1312, 544, -224, -992, -1760, -2528};
    for (int i = 0; i < 6; ++i) Near(S1MenuModel::RowY(i, 6), opts[i], 1e-3, "options page row y (measured)");
    // Letters 640 apart, centred, the first at +x (on the left of the picture): 11 letters from 3200 to -3200.
    Near(S1MenuModel::LetterX(0, 11), 3200, 1e-3, "first letter of an 11-letter line at x 3200");
    Near(S1MenuModel::LetterX(1, 11), 2560, 1e-3, "second at 2560 (measured record)");
    Near(S1MenuModel::LetterX(10, 11), -3200, 1e-3, "last at -3200");
    Near(S1MenuModel::LetterX(0, 12), 3520, 1e-3, "a 12-letter line from 3520 (measured)");
    Near(S1MenuModel::LetterX(0, 13), 3840, 1e-3, "a 13-letter line from 3840 (measured)");

    // The projected centres of a settled page must all be reachable, including with a row removed.
    for (int n : {4, 5})
    {
        auto lines = kMain;
        if (n == 4) lines.erase(lines.begin() + 1);
        S1MenuModel page;
        page.Open(lines, 0, true, 0);
        Check(page.HitTest(640, 360, 1280, 720) == -1, "no target during fly-in");
        for (int i = 0; i < 120; ++i) page.Advance(0.02);
        // Project the resting plane with the scene's actual camera, independently
        // of the inverse math in HitTest. World +x appears on the left.
        using namespace DirectX;
        const auto camera = S1MenuScene::CameraFor(page.At());
        const auto view = XMMatrixLookAtLH(XMLoadFloat3(&camera.eye), XMLoadFloat3(&camera.target), XMLoadFloat3(&camera.up));
        for (float w : {960.0f, 1152.0f, 1280.0f, 1680.0f})
        {
            const auto lens = XMMatrixPerspectiveFovLH(camera.fovY, w / 720 * camera.pixelAspect, 0.1f, 1000.0f);
            const auto units = XMMatrixScalingFromVector(XMVectorReplicate(1.0f / s1scene::kUnitsPerMetre));
            for (int i = 0; i < n; ++i)
            {
                const float extent = S1MenuModel::LetterX(0, int(lines[i].size())) + 0.5f * s1scene::kLetterPitch;
                const auto edge = XMVector3Project(XMVectorSet(extent, S1MenuModel::RowY(i, n), 0, 1),
                                                   0, 0, w, 720, 0, 1, lens, view, units);
                const float left = XMVectorGetX(edge), right = w - left, y = XMVectorGetY(edge);
                Check(left < right && page.HitTest(w / 2, y, w, 720) == i, "visible line centre selects its own row");
                Check(page.HitTest(left + 1, y, w, 720) == i && page.HitTest(right - 1, y, w, 720) == i,
                      "last pixel inside both projected edges selects the visible word");
                Check(page.HitTest(left - 1, y, w, 720) == -1 && page.HitTest(right + 1, y, w, 720) == -1,
                      "both margins beside the word are inactive");
            }
        }
        Check(page.HitTest(640, 0, 1280, 720) == -1, "logo is inactive");
        page.Leave();
        Check(page.HitTest(640, 428, 1280, 720) == -1, "no target on departure");
    }

    S1MenuModel m = Settled(kMain, 0);
    const S1MenuFrame f = m.At();
    size_t letters = 0;
    for (const std::string& s : kMain) letters += s.size();
    Check(f.cubes.size() == letters, "one cube per letter, the spaces too", double(f.cubes.size()), double(letters));
    const S1MenuCube* c = Cube(f, 1, 0);
    Check(c && c->ch == 'K' && std::fabs(c->x - 3520) < 1e-3 && std::fabs(c->y - 160) < 1e-3, "line 1's first cube at (3520, 160)");
    Check(c && std::fabs(c->rx - kPi) < 1e-4, "the other lines show their dim face (180 degrees)", c ? c->rx : 0, kPi);
    c = Cube(f, 0, 6);
    Check(c && c->ch == ' ' && std::fabs(c->rx) < 1e-6, "the chosen line shows its bright face, the space is a cube");
    Check(f.eyeZ == s1scene::kEyeZ && f.roll == 0.0f, "camera at z 4100, no roll");
    Near(S1MenuScene::CameraFor(f).eye.z * s1scene::kUnitsPerMetre, 4228.0, 1e-3, "page eye behind the camera point");
    Near(2.0 * std::atan(1.0 / s1scene::kFocalRows) * 180.0 / kPi, 76.0, 0.01, "lens: focal 256 of the 400 lines (76.0 degrees high)");
    Check(f.picture == 1.0f && f.logoTime > 2.0, "faded in, logos at rest");
}

void Ripple()
{
    // Other lines: amplitude 150, period 0.670 s, the phase shifting over the page; the chosen line: 2.675 s, in phase.
    float lo = 1e9f, hi = -1e9f;
    for (int i = 0; i < 670; ++i)
    {
        const float z = S1MenuModel::RippleOther(i * 0.001, 960.0f, 160.0f);
        lo = std::min(lo, z), hi = std::max(hi, z);
    }
    Near(hi, 150.0, 0.5, "ripple amplitude 150 (measured)");
    Near(lo, -150.0, 0.5, "ripple amplitude 150 (measured)");
    Near(S1MenuModel::RippleOther(0.3, 960.0f, 160.0f), S1MenuModel::RippleOther(0.97, 960.0f, 160.0f), 1e-2, "period 0.670 s (measured)");
    Near(S1MenuModel::RippleChosen(0.3, 160.0f), S1MenuModel::RippleChosen(2.975, 160.0f), 1e-2, "chosen period 2.675 s (measured)");
    // The measured phase step from one letter to the next: 0.0695 of a turn.
    const double a = std::asin(S1MenuModel::RippleOther(0.0, 0.0f, 0.0f) / 150.0);
    Near(a, 0.0, 1e-6, "phase 0 at the origin, time 0");
    Near(S1MenuModel::RippleOther(0.0, 640.0f, 0.0f), 150.0 * std::sin(2.0 * kPi * 0.0695), 0.3, "phase + 0.0695 turn per letter");
    Near(S1MenuModel::RippleOther(0.0, 0.0f, 768.0f), 150.0 * std::sin(2.0 * kPi * 0.092), 0.3, "phase + 0.092 turn per line");
    S1MenuModel m = Settled(kMain, 0);
    const S1MenuFrame f = m.At();
    const S1MenuCube *a0 = Cube(f, 0, 0), *a5 = Cube(f, 0, 5);
    Check(a0 && a5 && std::fabs(a0->z - a5->z) < 1e-3, "the chosen line's cubes move together");
    const S1MenuCube *b0 = Cube(f, 1, 0), *b5 = Cube(f, 1, 5);
    Check(b0 && b5 && std::fabs(b0->z - b5->z) > 1.0f, "the other lines ripple along the line");
}

void LineAndValueChanges()
{
    S1MenuModel m = Settled(kMain, 0);
    m.Choose(1);
    m.Advance(0.125);
    Near(m.Turn(0), 0.5 * kPi, 3e-3, "the old line half way at 0.125 s");
    Near(m.Turn(1), 0.5 * kPi, 3e-3, "the new line half way at 0.125 s");
    m.Advance(0.125);
    Near(m.Turn(0), kPi, 2e-3, "the old line shows its dim face after 0.25 s (measured)");
    Near(m.Turn(1), 0.0, 2e-3, "the new line its bright face after 0.25 s (measured)");
    m.Choose(4);
    m.Choose(4);
    for (int i = 0; i < 30; ++i) m.Advance(0.01);
    Near(m.Turn(4), 0.0, 1e-3, "the bottom line chosen");

    // A value change: the line turns a quarter round (0.125 s), takes the new word there, and comes back (0.125 s).
    S1MenuModel o = Settled(kOptions, 0);
    o.Change(0, "XY ZABCDEF");
    o.Advance(0.0625);
    Check(o.Text(0) == kOptions[0], "the old word while turning away");
    Near(o.Turn(0), 0.25 * kPi, 1e-3, "turning away at the measured rate");
    o.Advance(0.0625);
    Check(o.Text(0) == "XY ZABCDEF", "the new word at the quarter turn (measured: at 512 of 2048)");
    Near(o.Turn(0), 0.5 * kPi, 1e-3, "the new word at the quarter turn");
    const S1MenuFrame f = o.At();
    Check(Cube(f, 0, 9) && Cube(f, 0, 9)->ch == 'F', "one cube per letter of the new word");
    o.Advance(0.125);
    Near(o.Turn(0), 0.0, 1e-3, "back round 0.125 s later");
    o.Change(0, "XY ZABCDEF");
    o.Advance(0.05);
    Near(o.Turn(0), 0.0, 1e-6, "the same word: no turn");
}

void FlyIns()
{
    // The two styles alternate from one page entry to the next, the first from behind (measured over five entries).
    for (int e = 0; e < 5; ++e)
    {
        S1MenuModel m;
        m.Open(kMain, 0, false, e);
        Check(m.FromBehind() == (e % 2 == 0), "fly-in styles alternate: behind, front, behind, front, behind");
    }
    // Behind: the page as a block, far behind (z -4450), tiny, growing and coming in; at rest after 0.935 s.
    S1MenuModel b;
    b.Open(kMain, 0, false, 0);
    S1MenuFrame f = b.At();
    Check(f.cut, "a new page is a cut (history restarts)");
    Check(b.Frame().cut, "Frame() hands the cut on");
    Check(!b.At().cut, "only once");
    const S1MenuCube *first = Cube(f, 1, 0), *last = Cube(f, 1, 11);
    Check(first && last && std::fabs(first->x - last->x) < 1.0f, "behind: the block starts as a point");
    Check(first && first->z < -4000.0f, "behind: far behind the page", first ? first->z : 0, -4450);
    Near(S1MenuModel::BehindScale(0.191), 0.222, 0.05, "behind: block scale at u 0.19 (measured 0.222)");
    Near(S1MenuModel::BehindScale(0.489), 0.621, 0.05, "behind: block scale at u 0.49 (measured 0.621)");
    Near(S1MenuModel::BehindScale(0.749), 0.872, 0.05, "behind: block scale at u 0.75 (measured 0.872)");
    Near(S1MenuModel::BehindDepth(0.341), -2405, 250, "behind: block depth at u 0.34 (measured -2405)");
    Near(S1MenuModel::BehindDepth(0.639), -1000, 250, "behind: block depth at u 0.64 (measured -1000)");
    for (int i = 0; i < 93; ++i) b.Advance(0.01);
    f = b.At();
    Check(Cube(f, 1, 0) && std::fabs(Cube(f, 1, 0)->x - 3520) > 1.0f, "behind: still flying at 0.93 s");
    b.Advance(0.006);
    f = b.At();
    Check(Cube(f, 1, 0) && std::fabs(Cube(f, 1, 0)->x - 3520) < 1e-3, "behind: at rest after 0.935 s (measured)");
    // Front: each line from an arc in front of the page, straight in; at rest after 0.93 s.
    S1MenuModel fr;
    fr.Open(kOptions, 0, false, 1);
    f = fr.At();
    const S1MenuCube *c0 = Cube(f, 1, 0), *c1 = Cube(f, 1, 1), *c2 = Cube(f, 1, 2);
    Check(c0 && c0->z > 1200.0f, "front: the lines start in front of the page", c0 ? c0->z : 0, 1300);
    if (c0 && c1 && c2)
    {
        Near(std::hypot(c1->x - c0->x, c1->y - c0->y), 381.0, 1.0, "front: 381 between the letters at the start (measured)");
        const double a1 = std::atan2(c1->y - c0->y, c1->x - c0->x), a2 = std::atan2(c2->y - c1->y, c2->x - c1->x);
        double d = std::fabs(a2 - a1);
        if (d > kPi) d = 2.0 * kPi - d;
        Near(d * 180.0 / kPi, 5.3, 0.1, "front: the line bent 5.3 degrees per letter (measured)");
        const double cx = 0.0, cy = S1MenuModel::RowY(1, 6);
        const double dist = std::hypot(0.5 * (c0->x + c2->x) - cx, 0.5 * (c0->y + c2->y) - cy);
        Check(dist > 2500.0 && dist < 5500.0, "front: 3100-4700 aside (measured)", dist, 3900);
    }
    Near(S1MenuModel::FrontRemaining(0.25), 0.67, 0.06, "front: way left at u 0.25 (measured 0.67)");
    Near(S1MenuModel::FrontRemaining(0.5), 0.33, 0.05, "front: way left at u 0.5 (measured 0.33)");
    Near(S1MenuModel::FrontRemaining(0.82), 0.045, 0.03, "front: way left at u 0.82 (measured 0.045)");
    for (int i = 0; i < 94; ++i) fr.Advance(0.01);
    f = fr.At();
    Check(Cube(f, 1, 0) && std::fabs(Cube(f, 1, 0)->x - 3520) < 1e-3 && std::fabs(Cube(f, 1, 0)->y - 544) < 1e-3,
          "front: at rest after 0.93 s");
    // The turns run during the fly-in: the chosen line stays bright, the others dim.
    Check(Cube(f, 0, 0) && Cube(f, 0, 0)->rx == 0.0f && Cube(f, 2, 0) && std::fabs(Cube(f, 2, 0)->rx - kPi) < 1e-5,
          "faces during the fly-in");
}

void OutsideAndLogos()
{
    // From outside the pages: the 1.6 s linear fade-in and the logos; between the pages neither.
    S1MenuModel m;
    m.Open(kMain, 0, true, 0);
    m.Advance(0.8);
    Near(m.At().picture, 0.5, 1e-6, "fade-in linear over 1.6 s (measured)");
    m.Advance(0.8);
    Near(m.At().picture, 1.0, 1e-6, "faded in at 1.6 s");
    S1MenuModel in;
    in.Open(kOptions, 0, false, 1);
    Check(in.At().picture == 1.0f && in.At().logoTime > 100.0, "between the pages: no fade, the logos at rest");
    // Logos (4:3, left edge 0): MENUH.SPR/15 at 700 units/s, the band at 1400, both at rest after 1.063 s.
    Near(S1MenuModel::LogoX(0, 1.063, 0.0f, 485.0f), 86.0, 1e-3, "logo at (86, 0) at 1.063 s (measured)");
    Near(S1MenuModel::LogoX(1, 1.063, 0.0f, 640.0f), 0.0, 1e-3, "band at (0, 32) at 1.063 s (measured)");
    Near(S1MenuModel::LogoX(0, 0.0, 0.0f, 485.0f), 86.0 - 700.0 * 1.063, 1e-3, "logo starts 744 units left (constant 700/s)");
    Near(S1MenuModel::LogoX(1, 0.0, 0.0f, 640.0f), -1488.2, 0.5, "band starts at -1488 (measured)");
    Near(S1MenuModel::LogoX(1, 0.5, 0.0f, 640.0f) - S1MenuModel::LogoX(1, 0.4, 0.0f, 640.0f), 140.0, 1e-3, "band 1400 units/s");
    Near(S1MenuModel::LogoX(0, 0.5, 0.0f, 485.0f) - S1MenuModel::LogoX(0, 0.4, 0.0f, 485.0f), 70.0, 1e-3, "logo 700 units/s");
    // A very wide screen (left edge at -500): the logo still starts past it, at the same speed, arriving later.
    const float x0 = S1MenuModel::LogoX(0, 0.0, -500.0f, 485.0f);
    Check(x0 + 485.0f <= -500.0f + 1e-3f, "super-wide: the logo starts past the real left edge", x0 + 485.0, -500.0);
    Near(S1MenuModel::LogoX(0, 1.0, -500.0f, 485.0f) - S1MenuModel::LogoX(0, 0.9, -500.0f, 485.0f), 70.0, 1e-3, "super-wide: 700/s");
}

void Leaving()
{
    // Leaving the pages for a game screen: pull-back z = 4100 + 19590 (1 - e^(-t/0.523)) and a roll of 180.2 degrees/s.
    Near(S1MenuModel::LeaveEyeZ(0.0), 4100.0, 1e-3, "pull-back from z 4100");
    Near(S1MenuModel::LeaveEyeZ(0.02), 4849.0, 30.0, "first step 749 (measured)");
    Near(S1MenuModel::LeaveEyeZ(0.12), 8207.0, 250.0, "z 8207 after 0.12 s (measured)");
    Near(S1MenuModel::LeaveEyeZ(0.24), 11463.0, 250.0, "z 11463 after 0.24 s (measured)");
    Near(S1MenuModel::LeaveEyeZ(0.5), 16182.0, 400.0, "z 16182 after 0.5 s (measured)");
    Near(S1MenuModel::LeaveRoll(0.5) * 180.0 / kPi, 90.1, 0.2, "roll 90 degrees in 0.5 s (measured 513 of 2048)");
    S1MenuModel m = Settled(kMain, 0);
    m.Leave();
    m.Advance(0.25);
    const S1MenuFrame f = m.At();
    Check(f.leaving && f.eyeZ > 9000.0f && f.roll > 0.7f, "the model pulls back and rolls", f.eyeZ, 10000);
}

void Blink()
{
    // NETWORK NOT FOUND: 0.79 s lit, 0.50 s dark, on a free-running clock.
    Check(S1MenuModel::BlinkOn(0.0) && S1MenuModel::BlinkOn(0.78) && !S1MenuModel::BlinkOn(0.80) && !S1MenuModel::BlinkOn(1.28) &&
              S1MenuModel::BlinkOn(1.29),
          "blink 0.79 s on, 0.50 s off (measured)");
    S1MenuModel m = Settled(kMain, 3);
    Check(!m.At().notFound, "no message before NETWORK GAME");
    m.SetNotFound(true);
    int on = 0;
    for (int i = 0; i < 1288; ++i)
    {
        m.Advance(0.001);
        on += m.At().notFound ? 1 : 0;
    }
    Near(on / 1000.0, 0.79, 0.01, "lit 0.79 s of every 1.288 s");
    m.Open(kOptions, 0, false, 1);
    Check(!m.At().notFound, "another page clears it");
}

void Profile()
{
    // The original's defaults (measured on a fresh copy): HI DETAIL, the second difficulty (file B), LAP NUMBER 3, SPEECH
    // ON, MUSIC ON.
    S1Profile p;
    Check(p.detail == 2 && p.difficulty == 1 && p.laps == 3 && p.speech && p.music, "the original's option defaults");
    // ENTER steps each value on, round (measured): HI -> LOW -> MID -> HI, the difficulties second -> third -> first (files
    // B -> C -> A), 3 -> 5 -> 10 -> 25 -> 3.
    p.NextDetail();
    Check(p.detail == 0, "HI -> LOW");
    p.NextDetail();
    Check(p.detail == 1, "LOW -> MID");
    p.NextDetail();
    Check(p.detail == 2, "MID -> HI");
    p.NextDifficulty();
    Check(p.difficulty == 2, "difficulty file B -> C");
    p.NextDifficulty();
    Check(p.difficulty == 0, "difficulty file C -> A (the unlockable one stays locked)");
    const int laps[] = {5, 10, 25, 3};
    for (int want : laps)
    {
        p.NextLaps();
        Check(p.laps == want, "laps 3 -> 5 -> 10 -> 25 -> 3", p.laps, want);
    }
    // The file's round trip, and older files (increment 2: the attract counter only) keep the defaults.
    p.detail = 1, p.difficulty = 0, p.laps = 25, p.speech = false, p.music = false, p.attractTrack = 5;
    S1Profile q;
    Check(q.FromJson(p.ToJson()), "the profile reads back");
    Check(q.detail == 1 && q.difficulty == 0 && q.laps == 25 && !q.speech && !q.music && q.attractTrack == 5, "every option kept");
    S1Profile old;
    old.detail = 0, old.music = false;
    Check(old.FromJson("{\"format\": \"tse-s1-profile\", \"version\": 1, \"attract_track\": 4}"), "an increment 2 file reads");
    Check(old.attractTrack == 4 && old.detail == 2 && old.difficulty == 1 && old.laps == 3 && old.speech && old.music,
          "an increment 2 file: the options at the original's defaults");
    Check(old.raceView.Camera() == ClassicView::Near && old.raceView.radar == 1, "an older profile opens near at first zoom");
    const ClassicView views[] = {ClassicView::Bumper, ClassicView::Cockpit, ClassicView::Near, ClassicView::Far};
    const int zooms[] = {2, 3, 0, 1};
    for (int i = 0; i < 4; ++i)
    {
        p.raceView.key = i + 1;
        p.raceView.NextRadar();
        Check(q.FromJson(p.ToJson()) && q.raceView.Camera() == views[i] && q.raceView.radar == zooms[i],
              "the selected view and radar step survive a profile round trip");
    }
    Check(q.FromJson(R"({"format":"tse-s1-profile","race_view":1.5,"radar":-2})") &&
              q.raceView.Camera() == ClassicView::Near && q.raceView.radar == 1,
          "invalid camera and radar fields fall back independently");
    S1Profile bad;
    Check(bad.FromJson("{\"format\": \"tse-s1-profile\", \"laps\": 7, \"detail\": \"ultra\", \"speech\": 1}") && bad.laps == 3 &&
              bad.detail == 2 && bad.speech,
          "values the original does not have fall back to the defaults");
}
// DETAIL and DIFFICULTY on the S1 races (increment 3b): the original's far depths per level (measured in guest memory at
// a HI race on MAP1: 27808 / 27808 / 43808 units) as the engine's view distance (HI: the engine's full drawing, the
// default race unchanged), the difficulty files A / B / C.
void DetailLayout()
{
    // One omitted span, one alternate placement and two omitted plant slots.
    uint32_t words[] = {0, 1, 21, 1, 1, 2, 3, 6, 12, 3, 1, 0, 0, 0, 0, 0, 2};
    std::memcpy(words, "SLOD", 4);
    S1DetailLayout layout;
    auto read = [&](size_t bytes) { return layout.Read(reinterpret_cast<uint8_t*>(words), bytes, 21, 3); };
    Check(read(sizeof(words)) == sizeof(words) && layout.omitted.size() == 1 && layout.extra.size() == 1 &&
          layout.plants.size() == 2, "LOW layout with static and instanced scenery");
    for (size_t n = 0; n < sizeof(words); ++n)
        Check(!read(n), "reject a truncated LOW layout");
    auto reject = [&](size_t slot, uint32_t value) {
        const auto old = words[slot];
        words[slot] = value;
        Check(!read(sizeof(words)), "reject invalid LOW layout index, count or placement");
        words[slot] = old;
    };
    reject(1, 8);
    reject(2, 30);
    reject(3, UINT32_MAX);
    reject(4, UINT32_MAX);
    reject(6, 1);
    reject(7, 0);
    reject(8, 21);
    reject(9, UINT32_MAX);
    reject(10, 4);
    reject(11, 0x7f800000);
    reject(15, 2);
    reject(16, 3);
    Check(layout.indices == 21 && layout.plants[1] == 2, "malformed data cannot replace a validated layout");
}

void OptionEffects()
{
    Near(s1detail::ViewDistance(0), 27808.0 / 256.0, 1e-4, "LOW draws to the original's 27808 units (108.6 m)");
    Near(s1detail::ViewDistance(1), 27808.0 / 256.0, 1e-4, "MID draws to the original's 27808 units too (measured)");
    Near(s1detail::ViewDistance(2), 0.0, 0.0, "HI: the engine's full drawing (the default race as before)");
    Check(s1detail::kDepthUnits[2] == 43808.0f, "the original's HI depth (measured, in use at HI)");
    Check(!s1detail::ShowsScenery(0, 0.0f), "LOW still omits moving scenery");
    for (float direction : {-1.0f, 1.0f})
    {
        const float mid = s1detail::ViewDistance(1);
        Check(s1detail::ShowsScenery(1, direction * mid), "MID includes the depth boundary");
        Check(!s1detail::ShowsScenery(1, direction * (mid + 1.0f)), "MID keeps the chosen draw distance");
        Check(s1detail::ShowsScenery(2, direction * 2500.0f), "HI keeps distant objects and their reflections");
    }
    Check(s1detail::ViewDistance(0) < s1detail::kDepthUnits[2] / s1detail::kUnitsPerMetre, "LOW / MID draw less far than the original's HI");
    Check(s1difficulty::File(0) == 'A' && s1difficulty::File(1) == 'B' && s1difficulty::File(2) == 'C',
          "the OPTIONS' three difficulties in order: files A, B, C (the race's --difficulty)");
    S1Profile p;
    Check(s1detail::ViewDistance(p.detail) == 0.0f && p.difficulty == 1 && p.laps == 3, "the defaults change nothing (HI, file B, 3 laps)");
}

// ---- Increment 4a: ENTER YOUR NAME, TRACK SELECTION ------------------------------------------------------------

constexpr float kUnit = 6.28318531f / 2048.0f;

const S1MenuCube* Letter(const S1MenuFrame& f, int n)
{
    for (const S1MenuCube& c : f.cubes)
        if (c.slot == n) return &c;
    return nullptr;
}

void RingLayout()
{
    S1NameRing r;
    r.Open(6.0, 6); // the ring on G
    for (int i = 0; i < 600; ++i) r.Advance(0.01); // 6 s: every cube at rest, the chosen one turned
    const S1MenuFrame f = r.Frame();
    Check(f.cubes.size() == 26, "26 letter cubes", double(f.cubes.size()), 26);
    Check(f.screen == 2, "the name ring's picture (MENU2H)");
    // Measured (guest memory): letter n at angle n/26 of a turn, radius 3500, at rest 160 up; B at (-837, 3398), N at
    // (0, -3500), Z at (837, 3398).
    const S1MenuCube* b = Letter(f, 1);
    const S1MenuCube* n = Letter(f, 13);
    const S1MenuCube* z = Letter(f, 25);
    Check(b && std::fabs(b->x + 837.0f) < 1.0f && std::fabs(b->z - 3398.0f) < 1.0f && b->ch == 'B', "B at (-837, 3398)");
    Check(n && std::fabs(n->x) < 1.0f && std::fabs(n->z + 3500.0f) < 1.0f, "N across the ring at (0, -3500)");
    Check(z && std::fabs(z->x - 837.0f) < 1.0f && std::fabs(z->z - 3398.0f) < 1.0f, "Z at (837, 3398)");
    Check(b && std::fabs(b->y - 160.0f) < 1e-3f, "at rest 160 up", b ? b->y : 0, 160);
    Near(b ? b->ry : 0, 78.77 * kUnit, 1e-3, "B turned 1/26 of a turn");
    // The ring's cubes: 716 of 2048 (dim face up and out); the chosen G: the camera's angles (bright face to it).
    Near(b ? b->rx : 0, 716 * kUnit, 1e-4, "the ring's cubes at 716 of 2048");
    Near(Letter(f, 6) ? Letter(f, 6)->rx : 0, -204 * kUnit, 1e-4, "the chosen letter turned to the camera (-204 of 2048)");
    // The camera on G: measured at (-4467, 1800, 542), yaw 472 of 2048, pitch -204.
    Check(f.freeCamera && std::fabs(f.eyeX + 4467.0f) < 2.0f && f.eyeY == 1800.0f && std::fabs(f.eyeZ - 542.0f) < 2.0f,
          "the camera on G's side (-4467, 1800, 542)", f.eyeX, -4467);
    Near(f.yaw, 6.0 / 26.0 * 6.28318531, 1e-4, "its yaw on G's angle");
    const auto ringEye = S1MenuScene::CameraFor(f).eye;
    Near(ringEye.x * s1scene::kUnitsPerMetre, f.eyeX - 128 * std::cos(f.pitch) * std::sin(f.yaw), 1e-3,
         "ring eye follows the yaw as well as pitch");
    Near(f.pitch, -204 * kUnit, 1e-5, "looking down 204 of 2048");
    Check(f.picture == 1.0f, "faded in");
    // Between G and H the camera goes in a straight line (measured: x stays at -4467 while z runs 542 -> -542).
    float x = 0, zc = 0, yaw = 0;
    S1NameRing::CameraAt(6.5, x, zc, yaw);
    Check(std::fabs(x + 4467.0f) < 3.0f && std::fabs(zc) < 1.0f, "half way G -> H: on the chord", x, -4467);
    Near(yaw, 6.5 / 26.0 * 6.28318531, 1e-4, "the yaw half way");
}

void RingDrop()
{
    // Odd letters (B, D ...) fall from 2900 above their rest, even ones (A, C ...) from 2400; half an arc of 0.9 s down,
    // then arcs each 0.4 of the one before less 96 (measured: 1064, 329, 35; 864, 249, 3).
    Near(S1NameRing::DropHeight(1, 0.0), 2900, 1e-3, "B starts 2900 up");
    Near(S1NameRing::DropHeight(2, 0.0), 2400, 1e-3, "C starts 2400 up");
    Near(S1NameRing::DropHeight(1, 0.45), 0, 1.0, "lands after half an arc (0.45 s)");
    Near(S1NameRing::DropHeight(1, 0.90), 1064, 1.0, "first bounce 1064 (measured)");
    Near(S1NameRing::DropHeight(2, 0.90), 864, 1.0, "even letters: 864 (measured)");
    Near(S1NameRing::DropHeight(1, 1.80), 329.6, 1.0, "second bounce 329 (measured)");
    Near(S1NameRing::DropHeight(2, 1.80), 249.6, 1.0, "even letters: 249 (measured)");
    Near(S1NameRing::DropHeight(1, 2.70), 35.8, 1.0, "third bounce 35 (measured)");
    Near(S1NameRing::DropHeight(1, 3.60), 0, 1e-3, "then at rest");
    // Every cube 0.0408 s after the one before, A first; the screen shows its first frame 0.15 s into its clock, faded in
    // linearly over 0.67 s.
    S1NameRing r;
    r.Open(0.0, 0);
    S1MenuFrame f = r.Frame();
    Check(f.cut, "the ring appears at once (the history restarts)");
    Check(Letter(f, 0) && Letter(f, 3) && !Letter(f, 4), "at its first frame A to D have started, E not yet",
          double(f.cubes.size()), 4);
    Near(f.picture, 0.15 / 0.67, 1e-3, "the first frame 0.22 of the way in");
    for (int i = 0; i < 120; ++i) r.Advance(0.01);
    f = r.Frame();
    Check(f.cubes.size() == 26 && !f.cut, "after 1.35 s every cube is on the ring");
    Check(f.picture == 1.0f, "faded in after 0.67 s");
    Check(Letter(f, 25) && Letter(f, 25)->y > 1000.0f, "Z still falling at 1.35 s", Letter(f, 25) ? Letter(f, 25)->y : 0, 2000);
}

void NameRules()
{
    S1NameEntry n;
    n.Open("KLM");
    Check(n.name == "KLM" && n.position == 0 && n.Ring() == 10 && n.walk == 10.0, "opens on the first letter, the ring there");
    Check(!n.Up() && n.position == 0, "UP at the first position: no move (no wrap)");
    n.Turn(1);
    Check(n.name == "LLM" && n.Ring() == 11, "RIGHT: the next letter at the position");
    n.Advance(0.0625);
    Near(n.walk, 10.5, 1e-9, "the camera walks 8 letters a second");
    n.Turn(1); // while walking: kept until the camera arrives
    Check(n.name == "LLM" && n.pending == 1, "a key while the camera walks is kept");
    n.Advance(0.0625);
    Check(n.name == "MLM" && n.Ring() == 12 && n.pending == 0, "and taken when it arrives");
    n.Advance(0.2);
    Check(n.Down() && n.position == 1, "DOWN: the next position");
    n.Turn(1);
    Check(n.name == "MNM" && n.Ring() == 13, "the position takes the ring's next letter (shared), not its own");
    n.Advance(0.2);
    Check(n.Down() && n.position == 2 && !n.Down() && n.position == 2, "no wrap past the last position");
    // Round the ring: past A to Z and on.
    n.Open("BXY");
    n.Turn(-1);
    n.Advance(0.2);
    n.Turn(-1);
    Check(n.name == "ZXY" && n.Ring() == 25, "LEFT past A: Z");
    n.Advance(0.2);
    n.Turn(1);
    Check(n.name == "AXY", "RIGHT past Z: A");
    Near(double(n.target), 0.0, 1e-9, "the camera's walk runs on round the ring (unwrapped)");
    // A held key (a press every frame): the camera walks on without stopping, 8 letters a second (measured: 13 letters
    // for a 1.5 s hold).
    n.Open("DAA");
    for (int i = 0; i < 76; ++i)
    {
        n.Turn(-1);
        n.Advance(0.02);
    }
    Check(n.Ring() == s1ring::Wrap(3 - 13), "1.5 s held: 13 letters (D -> Q)", n.Ring(), s1ring::Wrap(3 - 13));
    S1NameEntry bad;
    bad.Open("a1");
    Check(bad.name == "AAA", "a malformed name opens as AAA");
}

void TrackRow()
{
    // The names: the user's TRACKDAT.TXT without its number lines (invented text here).
    const std::vector<std::string> names = S1TrackNames({"QUIET BAY", "0", "0", " ", "STONE HILL\r", "12", "-1"});
    Check(names.size() == 2 && names[0] == "QUIET BAY" && names[1] == "STONE HILL", "the names without the number lines");
    // The input: no wrap, a press taken once the arrow's 0.4 s light is over (the slide 85 % done).
    S1TrackChoice c;
    c.Open({1, 2, 3}, 0);
    Check(c.Track() == 1 && !c.Left() && c.index == 0, "LEFT at the first track: no move");
    Check(c.Right() && c.Track() == 2 && c.Lit() == 1, "RIGHT: the next track, the right arrow lit");
    Check(!c.Right() && c.Track() == 2, "too soon: not taken");
    c.Advance(0.39);
    Check(!c.Right() && c.Lit() == 1, "still lit at 0.39 s");
    c.Advance(0.02);
    Check(c.Lit() == 0 && c.Right() && c.Track() == 3, "taken after 0.4 s");
    c.Advance(0.5);
    Check(!c.Right() && c.Track() == 3, "no wrap past the last track");
    c.Advance(2.0);
    Check(c.Left() && c.Lit() == -1, "LEFT lights the left arrow");
    // The slide: a quartic ease-out over 1.053 s (measured to 1e-5 of the way).
    Near(s1row::SlideShare(0.0), 0.0, 1e-12, "the slide starts at once");
    Near(s1row::SlideShare(1.053 / 2.0), 1.0 - 1.0 / 16.0, 1e-9, "half the time: 15/16 of the way");
    Near(s1row::SlideShare(1.053), 1.0, 1e-12, "done after 1.053 s");
    Near(c.CameraIndex(), 2.0, 1e-9, "the camera at the old track when the slide starts");
    c.Advance(1.2);
    Near(c.CameraIndex(), 1.0, 1e-9, "and at the new one when it ends");
    // The scene: the maquettes 40000 apart along -x, 2900 deep, turning together 256 of 2048 a second from 512; the
    // camera 4800 up at depth 13000, looking down 204.
    S1TrackRow row;
    row.Open({1, 2, 3}, 1.0);
    S1MenuFrame f = row.Frame();
    Check(f.models.size() == 3 && f.screen == 3 && f.cut, "three maquettes, the track row's picture (MENU3H)");
    Check(f.models[2].track == 3 && f.models[2].x == -80000.0f && f.models[2].z == 2900.0f && f.models[2].y == 0.0f,
          "the third at (-80000, 0, 2900) (measured)");
    Check(f.eyeX == -40000.0f && f.eyeY == 4800.0f && f.eyeZ == 13000.0f && f.yaw == 0.0f, "the camera at the second");
    Near(S1MenuScene::CameraFor(f).eye.z * s1scene::kUnitsPerMetre, f.eyeZ + 128 * std::cos(f.pitch), 1e-3,
         "the track camera uses the same eye distance");
    Near(f.models[0].ry, (512.0 + 256.0 * 0.15) * kUnit, 1e-4, "turning 256 a second from 512");
    row.Advance(1.0);
    Near(row.Frame().models[1].ry, (512.0 + 256.0 * 1.15) * kUnit, 1e-4, "together");
}

void ProfileSelect()
{
    S1Profile p;
    Check(p.name == "GRA" && p.tracks == 3, "a fresh profile: GRA, three tracks (measured on a fresh copy)");
    p.name = "XYZ";
    p.tracks = 5;
    S1Profile q;
    Check(q.FromJson(p.ToJson()) && q.name == "XYZ" && q.tracks == 5, "the name and the unlock level read back");
    // A file with increment 3b's fields only (no name, no unlock level) loads unchanged, with the fresh name and three tracks.
    S1Profile old;
    Check(old.FromJson("{\n  \"format\": \"tse-s1-profile\",\n  \"version\": 1,\n  \"attract_track\": 4,\n  \"detail\": \"mid\",\n"
                       "  \"difficulty\": \"C\",\n  \"laps\": 10,\n  \"speech\": false,\n  \"music\": false\n}"),
          "an increment 3b file reads");
    Check(old.attractTrack == 4 && old.detail == 1 && old.difficulty == 2 && old.laps == 10 && !old.speech && !old.music,
          "its values unchanged");
    Check(old.name == "GRA" && old.tracks == 3, "the fresh name and unlock level");
    S1Profile again;
    Check(again.FromJson(old.ToJson()) && again.ToJson() == old.ToJson(), "written back and read again: the same file");
    S1Profile bad;
    Check(bad.FromJson("{\"format\": \"tse-s1-profile\", \"name\": \"ab\", \"tracks\": 9}") && bad.name == "GRA" && bad.tracks == 3,
          "a malformed name or unlock level: the fresh values");
    S1Profile bad2;
    Check(bad2.FromJson("{\"format\": \"tse-s1-profile\", \"name\": \"ABCD\", \"tracks\": 0}") && bad2.name == "GRA" && bad2.tracks == 3,
          "four letters, no track: the fresh values");
    Check(S1Profile::ValidName("QBA") && !S1Profile::ValidName("Qba") && !S1Profile::ValidName("Q-A"), "names: three letters A..Z");
}
void ProfileUnlocks()
{
    S1Profile p;
    const std::string fresh = p.ToJson();
    Check(!p.HasSpecialCar() && !p.HasExtraDifficulty() && !p.HasReverseTracks() &&
          fresh.find("special_car") == std::string::npos && fresh.find("extra_difficulty") == std::string::npos,
          "a fresh profile keeps the previous format and starts without awards");
    p.UnlockTracks(-1);
    p.UnlockTracks(S1Profile::kTracks + 1);
    Check(p.ToJson() == fresh, "invalid track grants do nothing");
    p.UnlockSpecialCar();
    p.UnlockSpecialCar();
    Check(p.FromJson(p.ToJson()) && p.HasSpecialCar() && !p.HasExtraDifficulty() && p.UnlockedTracks() == 3,
          "the special car can be awarded alone");
    p.UnlockTracks();
    Check(p.FromJson(p.ToJson()) && p.UnlockedTracks() == 6 && p.HasSpecialCar() && !p.HasExtraDifficulty(),
          "all forward tracks keep the earlier car award");
    S1Profile difficulty;
    difficulty.UnlockExtraDifficulty();
    Check(difficulty.FromJson(difficulty.ToJson()) && difficulty.HasExtraDifficulty() && !difficulty.HasSpecialCar() &&
          difficulty.UnlockedTracks() == 3 && difficulty.difficulty == S1Profile().difficulty,
          "the difficulty can be awarded independently without selecting it");
    S1Profile reverse;
    reverse.UnlockReverseTracks();
    reverse.UnlockTracks(4);
    Check(reverse.FromJson(reverse.ToJson()) && reverse.tracks == 6 && reverse.UnlockedTracks() == 12 &&
          !reverse.HasExtraDifficulty() && !reverse.HasSpecialCar(), "the reverse award includes all forward tracks");
    Check(p.FromJson(R"({"format":"tse-s1-profile","version":1,"tracks":6,"reverse_tracks":true,"track":10})") &&
          p.UnlockedTracks() == 12 && p.track == 10 && !p.HasSpecialCar() && !p.HasExtraDifficulty(),
          "a previous reverse award survives without granting new awards");
    Check(p.FromJson(R"({"format":"tse-s1-profile","tracks":5.9,"reverse_tracks":true,"special_car":1,"extra_difficulty":"true"})") &&
          p.ToJson() == fresh, "rounded levels and incorrectly typed awards stay locked");
    Check(p.FromJson(R"({"format":"tse-s1-profile","tracks":4,"special_car":true,"extra_difficulty":[]})") &&
          p.UnlockedTracks() == 4 && p.HasSpecialCar() && !p.HasExtraDifficulty(),
          "a damaged award leaves valid progress intact");
    const std::string earned = p.ToJson();
    p.UnlockAllForSession();
    Check(p.UnlockedTracks() == 12 && p.HasSpecialCar() && p.HasExtraDifficulty() && p.ToJson() == earned,
          "developer access leaves earned progress alone");
    p.track = 11;
    p.AwardLeague(2);
    Check(p.FromJson(p.ToJson()) && p.UnlockedTracks() == 5 && p.track == 0 &&
          p.HasSpecialCar() && !p.HasExtraDifficulty(), "only genuine awards survive the developer session");
}

void ReverseLayouts()
{
    S1Profile p;
    Check(p.UnlockedTracks() == 3, "a new profile has only three layouts");
    const std::string fresh = p.ToJson();
    p.AwardLeague(0);
    p.AwardLeague(5);
    Check(p.ToJson() == fresh, "invalid awards leave the profile alone");
    p.car = 2;
    p.difficulty = 2;
    for (int league = 1; league <= 4; ++league)
    {
        p.AwardLeague(league);
        const int unlocked = league == 4 ? 12 : 3 + league;
        Check(p.UnlockedTracks() == unlocked, "the current league opens its layouts");
        const std::string awarded = p.ToJson();
        p.AwardLeague(league);
        p.AwardLeague(1);
        Check(p.ToJson() == awarded, "repeated or earlier victories do not change progress");
        Check(p.FromJson(awarded) && p.UnlockedTracks() == unlocked && p.car == 2 && p.difficulty == 2,
              "the award survives a reload without changing the car or difficulty");
        Check(p.HasSpecialCar() == (league == 4) && p.HasExtraDifficulty() == (league == 4),
              "only the final victory awards the special car and extra difficulty");
    }
    S1Profile earlier;
    Check(earlier.FromJson(R"({"format":"tse-s1-profile","tracks":6,"track":6})") &&
              earlier.UnlockedTracks() == 6 && earlier.track == 6,
          "an older profile with all forward tracks has no reverse award");
    earlier.track = 10;
    Check(earlier.FromJson(earlier.ToJson()) && earlier.track == 0 && earlier.UnlockedTracks() == 6,
          "a test selection neither awards a reverse layout nor becomes a different track");
    Check(earlier.FromJson(R"({"format":"tse-s1-profile","tracks":6,"reverse_tracks":1})") && earlier.UnlockedTracks() == 6,
          "a malformed award does not unlock reverse layouts");
    Check(earlier.FromJson(R"({"format":"tse-s1-profile","tracks":3,"reverse_tracks":true})") && earlier.UnlockedTracks() == 3,
          "an inconsistent award does not unlock reverse layouts");

    ContentIndex index;
    ContentTrack t;
    t.game = "s1";
    t.variant = "original";
    t.sets.emplace_back();
    std::vector<int> layouts;
    std::vector<std::string> lines;
    for (int n = 1; n <= 12; ++n)
    {
        const int forward = (n - 1) % 6 + 1;
        t.base = "MAP" + std::to_string(forward) + (n > 6 ? "I" : "");
        Check(S1TrackNumber(t) == n && S1ForwardTrack(n) == forward, "archive identity and shared art");
        if (n > 6) index.tracks.push_back(t);
        layouts.push_back(n);
        lines.push_back("TEST " + std::to_string(n));
        lines.push_back("123");
        S1RaceResult r;
        r.finished = true;
        r.laps = 3;
        r.bestLap = 25.0 + n;
        r.total = 120.0 + n;
        S1EnterResult(p.Records(n), r, "XYZ");
        p.Records(n).totals[0].replay = n;
    }
    const auto names = S1TrackNames(lines);
    Check(names.size() == 12 && names[6] == "TEST 7" && names[11] == "TEST 12", "reverse labels use their own keys");
    int number = 0;
    Check(!S1AttractTrack(index, 1, number) && number == 0, "an attract race never uses an installed reverse layout");
    for (const char* base : {"MAP0I", "MAP7I", "MAP1II", "MAP1X", "MAP", "XAP1I"})
    {
        t.base = base;
        Check(S1TrackNumber(t) == 0, "unknown layouts are excluded");
    }
    t.base = "map3i";
    Check(S1TrackNumber(t) == 9, "reverse file names ignore case");
    t.variant = "other";
    Check(S1TrackNumber(t) == 0, "a different variant cannot pose as the original");
    t.variant = "original";
    t.sets.clear();
    Check(S1TrackNumber(t) == 0, "a missing set cannot be raced");
    p.track = 12;
    p.attractTrack = 6;
    S1Profile q;
    Check(q.FromJson(p.ToJson()) && q.track == 12 && q.attractTrack == 6 && S1NextAttract(q.attractTrack) == 1,
          "the last race and the six-track attract rotation are independent");
    S1TrackRow row;
    row.Open(layouts, 0.0);
    for (int n : layouts)
    {
        Check(q.Records(n).LapRecord() == 25.0 + n && q.Records(n).totals[0].time == 120.0 + n &&
                  q.Records(n).totals[0].replay == n,
              "the layout keeps its own lap, total and replay after a reload");
        row.Follow(layouts, n - 1.0);
        const S1MenuFrame f = row.Frame();
        Check(f.models.size() == 6 && f.models[(n - 1) % 6].x == f.eyeX && f.models[(n - 1) % 6].track == (n - 1) % 6 + 1,
              "the shared preview model is at the selected layout without duplicating its draw slot");
    }
    row.Advance(1.0);
    row.Follow({3, 5, 6}, 2.0);
    const auto changed = row.Frame();
    Check(changed.cut && changed.picture == 1.0f && changed.models.size() == 3 &&
              changed.models.back().track == 6 && changed.models.back().x == changed.eyeX,
          "changing the selection updates the preview without a second fade");
    row.Follow({3, 5, 6}, 1.0);
    Check(!row.Frame().cut, "moving along the same row keeps the slide continuous");
    row.Open({3, 9, 12}, 1.0);
    const S1MenuFrame sparse = row.Frame();
    Check(sparse.models.size() == 2 && sparse.models[0].track == 3 && sparse.models[0].x == sparse.eyeX,
          "a partially installed pair still puts its model at the selected position");
}

void CarData()
{
    // CARDAT.TXT: six lines per car (name, gearbox, MAX SPEED, GRIP, ACCELERATION, the special flag); invented data.
    const std::vector<std::string> lines = {"ALPHA CAR", "0", "301", "2", "1", "0", "ALPHA CAR\r", " 1", "305 ", "2", "1", "0",
                                            "BETA", "0", "288", "4", "0", "0", "OMEGA", "0", "399", "4", "4", "1",
                                            "BROKEN", "0", "300", "7", "1", "0"};
    const std::vector<S1CarStats> cars = S1CarStatsFrom(lines);
    Check(cars.size() == 4, "four well-formed cars, the malformed fifth ends the list", double(cars.size()), 4);
    Check(cars.size() > 1 && cars[0].name == "ALPHA CAR" && !cars[0].manual && cars[0].maxSpeed == 301 && cars[0].grip == 2 &&
              cars[0].accel == 1 && !cars[0].special,
          "the first car's name and stats");
    Check(cars.size() > 1 && cars[1].name == "ALPHA CAR" && cars[1].manual && cars[1].maxSpeed == 305, "the manual (spaces, CR trimmed)");
    Check(cars.size() > 3 && cars[3].special && cars[3].grip == 4 && cars[3].accel == 4, "the special flag (the Bullet's)");
    Check(S1CarStatsFrom({"ONLY", "0", "300"}).empty(), "a group cut short: no car");
    Check(S1CarStatsFrom({"12", "0", "300", "1", "1", "0"}).empty(), "a number where the name is: no car");
    // Entry k of the row: model k / 2, the automatic (first paint) then the manual (second paint) (measured records).
    Check(s1car::Model(0) == 0 && s1car::Model(1) == 0 && s1car::Model(2) == 1 && s1car::Model(11) == 5 && s1car::Model(12) == 6,
          "entries to models: 0 0 1 ... 5 6");
    Check(s1car::Paint(0) == 0 && s1car::Paint(1) == 1 && s1car::Paint(10) == 0, "automatic: first paint, manual: second");
}

void CarRow()
{
    // The input: no wrap, a press taken once the arrow's 0.4 s light is over, a held key's repeats ignored (the front end).
    S1CarChoice c;
    std::vector<int> all;
    for (int k = 0; k < s1car::kFreshCars; ++k) all.push_back(k);
    c.Open(all, 0);
    Check(c.Car() == 0 && !c.Left(), "LEFT at the first car: no move");
    Check(c.Right() && c.Car() == 1 && c.Lit() == 1, "RIGHT: the next car, the right arrow lit");
    Check(!c.Right() && c.Car() == 1, "too soon: not taken (measured: a second press 0.12 s after)");
    c.Advance(0.12);
    Check(!c.Right(), "still not at 0.12 s");
    c.Advance(0.29);
    Check(c.Lit() == 0 && c.Right() && c.Car() == 2, "taken after 0.4 s");
    S1CarChoice end;
    end.Open(all, 11);
    Check(!end.Right() && end.Car() == 11, "no wrap past the last car");
    Check(end.Left() && end.Lit() == -1, "LEFT lights the left arrow");
    S1CarChoice back;
    back.Open(all, 40);
    Check(back.Car() == 11, "a profile's car past the row: the last one");
    // The slide: the track row's quartic ease-out over 1.053 s (measured again: 295 of 4000 units after one frame).
    Near(s1car::SlideShare(0.02) * 4000.0, 295.0, 3.0, "one frame into the slide: 295 of 4000 units (measured)");
    Near(s1car::SlideShare(10 * 0.02) * 4000.0, 2278.0, 6.0, "ten frames: 2278 (measured)");
    Near(s1car::SlideShare(1.053), 1.0, 1e-12, "done after 1.053 s");
    Near(c.CameraIndex(), 1.0, 1e-9, "the camera at the old car when the slide starts");
    c.Advance(1.2);
    Near(c.CameraIndex(), 2.0, 1e-9, "and at the new one when it ends");
    // The scene: the cars 4000 apart along -x, 2900 deep, at height 0, turning together 512 of 2048 a second from 512
    // (the screen's first frame); the camera 500 up at depth 4100 in front of the current one, looking down 128.
    S1CarRow row;
    row.Open({0, 1, 2, 3}, 2.0);
    S1MenuFrame f = row.Frame();
    Check(f.cars.size() == 4 && f.screen == 4 && f.cut && f.models.empty() && f.cubes.empty(), "four cars, the car row's picture");
    Check(f.cars[3].entry == 3 && f.cars[3].model == 1 && f.cars[3].paint == 1, "entry 3: the second model's manual");
    Check(f.cars[3].x == -12000.0f && f.cars[3].y == 0.0f && f.cars[3].z == 2900.0f, "the fourth at (-12000, 0, 2900) (measured)");
    // The camera block measured at (-4000 k, 500, 4100); the eye 128 units behind it along the view axis (the original's
    // projection, as its race camera's).
    Check(f.freeCamera && f.eyeX == -8000.0f && f.yaw == 0.0f, "the camera at the third");
    const auto carEye = S1MenuScene::CameraFor(f).eye;
    Near(carEye.y * s1scene::kUnitsPerMetre, 500.0 + 128.0 * std::sin(128 * kUnit), 1e-3, "the eye above the camera block");
    Near(carEye.z * s1scene::kUnitsPerMetre, 4100.0 + 128.0 * std::cos(128 * kUnit), 1e-3, "the car offset applied once");
    Near(f.pitch, -128 * kUnit, 1e-6, "looking down 128 of 2048 (measured)");
    Near(f.cars[0].ry, 512 * kUnit, 1e-5, "the spin starts at 512 on the first frame (measured)");
    Near(f.picture, 0.15 / 0.67, 1e-3, "the first frame 0.15 s into the 0.67 s fade-in (measured again)");
    row.Advance(1.0);
    f = row.Frame();
    Near(f.cars[2].ry, 1024 * kUnit, 1e-4, "a quarter turn a second (measured 511-512 of 2048)");
    Check(!f.cut && f.picture == 1.0f, "faded in, no cut");
    row.Advance(3.0);
    Near(row.Frame().cars[1].ry, 512 * kUnit, 1e-4, "a whole turn in 4 s");
    row.Advance(0.5);
    const float spin = row.Spin();
    row.Follow({0, 1, 2, 3, 12}, 4.0);
    f = row.Frame();
    Check(f.cut && f.cars.size() == 5 && f.cars.back().entry == 12 && f.cars.back().x == f.eyeX &&
              f.cars.back().ry == spin && f.picture == 1.0f, "a live grant adds the extra car at the current spin");
    row.Follow({0, 1, 2, 3, 12}, 3.0);
    Check(!row.Frame().cut, "following the same cars does not cut on each frame");
}

void RaceStart()
{
    // Real time: the picture held until a frame is faster than 50 ms (at least two frames), its 0.5 s fade-out, the
    // race's 0.5 s fade-in (measured: LOADING fades out over 0.5 s, the race in over 0.5 s, its clock with it).
    S1RaceStart r;
    Check(!r.Active() && r.RaceLevel() == 1.0f, "idle: the race at full level");
    r.Begin(false);
    Check(r.Active() && r.ShowsPicture() && !r.RaceRuns() && r.PictureLevel() == 1.0f && r.RaceLevel() == 0.0f, "held at first");
    r.Advance(0.0);   // the first frame
    r.Advance(0.30);  // a slow frame (the race's GPU work settling)
    r.Advance(0.08);
    Check(r.GetPhase() == S1RaceStart::Phase::Hold, "still held while the frames are slow");
    r.Advance(0.016);
    Check(r.GetPhase() == S1RaceStart::Phase::FadeOut && r.PictureLevel() == 1.0f, "a steady frame: the fade-out starts");
    for (int i = 0; i < 5; ++i) r.Advance(0.05);
    Near(r.PictureLevel(), 0.5, 1e-6, "half way out after 0.25 s");
    Check(!r.RaceRuns(), "the race still waits");
    for (int i = 0; i < 5; ++i) r.Advance(0.05);
    Check(r.GetPhase() == S1RaceStart::Phase::FadeIn && r.RaceRuns() && !r.ShowsPicture() && r.RaceLevel() < 1e-6f,
          "then the race fades in, its clock running");
    r.Advance(0.05);
    r.Advance(0.05);
    Near(r.RaceLevel(), 0.2, 1e-6, "0.2 after 0.1 s");
    for (int i = 0; i < 8; ++i) r.Advance(0.05);
    Check(!r.Active() && r.RaceLevel() == 1.0f, "up after 0.5 s");
    // A slow machine: held at most 3 s.
    S1RaceStart slow;
    slow.Begin(false);
    for (int i = 0; i < 40; ++i) slow.Advance(0.1);
    Check(slow.GetPhase() != S1RaceStart::Phase::Hold, "never held past 3 s");
    // A recording (fixed steps): held 0.5 s.
    S1RaceStart rec;
    rec.Begin(true);
    int frames = 0;
    while (rec.GetPhase() == S1RaceStart::Phase::Hold && frames < 1000)
    {
        rec.Advance(1.0 / 60.0);
        ++frames;
    }
    Check(frames == 30, "a recording holds 30 frames (0.5 s)", frames, 30);
    // A long frame during a fade is no jump (a tenth of a second at most).
    S1RaceStart jump;
    jump.Begin(true);
    for (int i = 0; i < 30; ++i) jump.Advance(1.0 / 60.0);
    jump.Advance(2.0);
    Near(jump.PictureLevel(), 0.8, 1e-6, "a 2 s frame advances the fade by 0.1 s");
}

void ProfileCar()
{
    S1Profile p;
    Check(p.car == 0 && p.track == 0, "a fresh profile: the first car, no race yet");
    p.car = 7;
    p.track = 2;
    S1Profile q;
    Check(q.FromJson(p.ToJson()) && q.car == 7 && q.track == 2, "the last car and track read back");
    // A file with increment 4a's fields only (no car, no track) loads with its values unchanged and the fresh car and track.
    S1Profile old;
    Check(old.FromJson("{\n  \"format\": \"tse-s1-profile\",\n  \"version\": 1,\n  \"attract_track\": 3,\n  \"detail\": \"low\",\n"
                       "  \"difficulty\": \"A\",\n  \"laps\": 5,\n  \"speech\": true,\n  \"music\": false,\n"
                       "  \"name\": \"QBA\",\n  \"tracks\": 4\n}"),
          "an increment 4a file reads");
    Check(old.attractTrack == 3 && old.detail == 0 && old.difficulty == 0 && old.laps == 5 && old.speech && !old.music &&
              old.name == "QBA" && old.tracks == 4,
          "its values unchanged");
    Check(old.car == 0 && old.track == 0, "the fresh car and track");
    S1Profile again;
    Check(again.FromJson(old.ToJson()) && again.ToJson() == old.ToJson(), "written back and read again: the same file");
    S1Profile bad;
    Check(bad.FromJson("{\"format\": \"tse-s1-profile\", \"car\": -3, \"track\": 9}") && bad.car == 0 && bad.track == 0,
          "a malformed car or track: the fresh values");
}

// ---- S1-072 increment 5a: the start lights, the end screen, PLAY AGAIN? (src/S1RaceEnd.*) ----------------------------

// Invented GAME.TXT lines in the user's file's order (no original word): 0 the position word, 1..10 the ordinals, 11 the
// first place's line, 12..18 others, 19 the question, 20 / 21 the answers, 22 the out-of-time line.
std::vector<std::string> InventedGameText()
{
    std::vector<std::string> t = {"PLACE"};
    for (int k = 1; k <= 10; ++k) t.push_back("N" + std::to_string(k));
    t.push_back("TOP!");
    for (int k = 12; k <= 18; ++k) t.push_back("OTHER" + std::to_string(k));
    t.insert(t.end(), {"AGAIN?", "AYE", "NAY", "NO CLOCK"});
    return t;
}

void StartLights()
{
    using namespace s1race;
    Check(S1StartLight(-kCountdown) == 0 && S1StartLight(-6.5) == 0, "the lights: off from the race's start (and before)");
    Check(S1StartLight(-4.001) == 0 && S1StartLight(-4.0) == 1, "one red 2 s after the start");
    Check(S1StartLight(-2.001) == 1 && S1StartLight(-2.0) == 2, "two red 2 s later");
    Check(S1StartLight(-0.001) == 2 && S1StartLight(0.0) == 3, "green at GO (6 s after the start)");
    Check(S1StartLight(1.999) == 3 && S1StartLight(2.0) == -1 && S1StartLight(60.0) == -1, "gone 2 s after GO (8 s)");
    // Centring (measured: every end and PLAY AGAIN? line starts at 2 floor((320 - w / 2) / 2)).
    Near(S1CentredX(275.0f), 182.0, 1e-6, "centred line, width 275 (odd half)");
    Near(S1CentredX(91.0f), 274.0, 1e-6, "centred line, width 91");
    Near(S1CentredX(66.0f), 286.0, 1e-6, "centred line, width 66");
    Near(S1CentredX(333.0f), 152.0, 1e-6, "centred line, width 333");
    Near(S1CentredX(382.0f), 128.0, 1e-6, "centred line, width 382");
    Check(S1RaceClockText(112.55) == "01:52:55", "the total time as mm:ss:hh");
    Check(S1RaceClockText(43.05) == "00:43:05" && S1RaceClockText(59.999) == "00:59:99", "hundredths truncated");
    Check(S1RaceClockText(-1.0) == "00:00:00" && S1RaceClockText(7000.0) == "99:40:00", "out of range: clamped");
}

void EndScreen()
{
    using namespace s1race;
    const std::vector<std::string> t = InventedGameText();
    std::vector<S1EndLine> l = S1EndScreenLines(t, false, 4, 80.0);
    Check(l.size() == 1 && l[0].text == "NO CLOCK" && l[0].y == kEndLineY, "out of time: the out-of-time line alone at 180");
    l = S1EndScreenLines(t, true, 10, 112.55);
    Check(l.size() == 2 && l[0].text == "N10 PLACE" && l[0].y == kEndLineY, "tenth: the ordinal and the position word at 180");
    Check(l.size() == 2 && l[1].text == "01:52:55" && l[1].y == kEndTimeY, "the total time at 240");
    l = S1EndScreenLines(t, true, 1, 95.0);
    Check(l.size() == 3 && l[0].text == "TOP!" && l[0].y == kGreatY && l[1].text == "N1 PLACE", "first: the first place's line above");
    l = S1EndScreenLines(t, true, 2, 95.0);
    Check(l.size() == 2 && l[0].text == "N2 PLACE", "second: no first place's line");
    l = S1EndScreenLines(std::vector<std::string>(t.begin(), t.begin() + 5), true, 9, 95.0);
    Check(l.size() == 2 && l[0].text == "PLACE" && l[1].text == "01:35:00", "a short text: the missing ordinal left out");
    Check(S1EndScreenLines({}, false, 1, 0.0).empty(), "no text, out of time: nothing");

    S1RaceEnd e;
    Check(!e.Active() && !e.AskDue(), "the race end: not before the race is over");
    e.Begin(true, 3, 101.5);
    Check(e.Active() && e.Finished() && e.Position() == 3 && e.Total() == 101.5, "the race end: its result");
    for (int i = 0; i < 300; ++i) e.Advance(1.0 / 60.0);
    Check(!e.AskDue(), "the end screen holds 5.02 s (not yet at 5.00 s)");
    e.Advance(0.02);
    Check(e.AskDue(), "the question due after 5.02 s (measured)");
    Check(!e.AskDue(true), "an active commentary queue still owns the end screen at the boundary");
    e.Advance(2.0);
    Check(!e.AskDue(true) && e.AskDue(false), "the question is due immediately when the last commentary finishes");
    e.Begin(false, 0, 0.0);
    e.Advance(0.0);
    Check(!e.Finished() && !e.AskDue() && e.Time() == 0.0, "a later time-out starts a new hold");
    e.Advance(s1race::kEndHold);
    Check(!e.AskDue(true) && e.AskDue(false), "a time-out uses the same hold and commentary gate");
}

void PlayAgain()
{
    using namespace s1race;
    Near(S1PlayAgain::Darkening(), 0.421875, 1e-6, "the darkening: 75 % three times");
    S1PlayAgain q;
    Check(!q.IsOpen() && !q.Asked() && q.Level() == 1.0f, "closed: no question, full level");
    q.Open();
    Check(q.IsOpen() && !q.Asked() && q.Chosen() == S1PlayAgain::Choice::Yes, "opened: YES chosen, not asked yet");
    Check(!q.Down() && !q.Accept() && !q.Escape(), "no key before the question is up");
    for (int i = 0; i < 19; ++i) q.Advance(1.0 / 60.0);
    Check(!q.Asked(), "not up 0.32 s after the race stopped");
    q.Advance(1.0 / 60.0);
    Check(q.Asked() && q.AskTime() < 1.0 / 60.0, "up 0.33 s after");
    Check(!q.LitNow(), "the chosen word dim first");
    q.Advance(0.16);
    Check(q.LitNow(), "lit after 0.16 s");
    q.Advance(0.16);
    Check(!q.LitNow(), "dim again after 0.32 s");
    Check(!q.Up() && q.Chosen() == S1PlayAgain::Choice::Yes, "UP on YES: nothing (no wrap)");
    Check(q.Down() && q.Chosen() == S1PlayAgain::Choice::No, "DOWN: NO");
    Check(!q.Down(), "DOWN on NO: nothing (no wrap)");
    q.Advance(0.08);
    const bool phase = q.LitNow();
    Check(q.Up() && q.Chosen() == S1PlayAgain::Choice::Yes && q.LitNow() == phase, "UP: YES, the blink keeps its phase");
    Check(q.Accept() && q.Leaving() && !q.Left(), "ENTER: the way out begins");
    Check(!q.Down() && !q.Accept() && !q.Escape(), "no key once leaving");
    q.Advance(0.1);
    q.Advance(0.1);
    q.Advance(0.05);
    Near(q.Level(), 0.5, 1e-6, "the fade: half way after 0.25 s");
    q.Advance(0.1);
    q.Advance(0.1);
    q.Advance(0.049);
    Check(!q.Left(), "not left before 0.5 s");
    q.Advance(0.002);
    Check(q.Left() && q.Level() == 0.0f && q.Chosen() == S1PlayAgain::Choice::Yes, "left after 0.5 s: YES");
    S1PlayAgain e;
    e.Open();
    e.Advance(0.4);
    Check(e.Escape() && e.Leaving() && e.Chosen() == S1PlayAgain::Choice::No, "ESC: leaves with NO (measured)");
    e.Advance(0.1);
    e.Advance(0.1);
    e.Advance(0.1);
    e.Advance(0.1);
    e.Advance(0.1);
    e.Advance(0.01);
    Check(e.Left(), "ESC: left after its fade");
    S1PlayAgain slow;
    slow.Open();
    slow.Advance(0.5);
    slow.Accept();
    slow.Advance(0.3); // a slow frame counts a tenth of a second at most
    Near(slow.Level(), 0.8, 1e-6, "a slow frame is no jump in the fade");

    for (int hz : {60, 120})
    {
        S1RaceStart warm;
        warm.Retry();
        warm.Advance(0.0);
        for (int i = 1; i < hz / 20; ++i) warm.Advance(1.0 / hz);
        Check(!warm.ShowsPicture() && !warm.RaceRuns() && warm.RaceLevel() == 0.0f, "retry holds black");
        warm.Advance(1.0 / hz);
        Check(warm.RaceRuns() && warm.GetPhase() == S1RaceStart::Phase::FadeIn, "retry starts at 50 ms");
        for (int i = 0; i < hz / 4; ++i) warm.Advance(1.0 / hz);
        Near(warm.RaceLevel(), 0.5, 1e-6, "retry fades in linearly");
        for (int i = 0; i < hz / 4; ++i) warm.Advance(1.0 / hz);
        Check(!warm.Active() && warm.RaceLevel() == 1.0f, "retry finishes fading after 0.5 s");
        warm.Begin(true);
        warm.Advance(0.05);
        Check(warm.ShowsPicture(), "a subsequent cold start still waits for loading");
    }
    // A standalone --s1-race-again session still waits for loading.
    S1RaceStart again;
    again.Begin(true, false);
    Check(!again.ShowsPicture() && again.PictureLevel() == 0.0f && again.RaceLevel() == 0.0f && !again.RaceRuns(),
          "again: black, no picture, the race held");
    for (int i = 0; i < 30; ++i) again.Advance(1.0 / 60.0);
    Check(again.GetPhase() == S1RaceStart::Phase::FadeIn && again.RaceRuns() && !again.ShowsPicture(),
          "again: straight to the race's fade-in after the hold (no LOADING fade-out)");
    for (int i = 0; i < 31; ++i) again.Advance(1.0 / 60.0);
    Check(!again.Active() && again.RaceLevel() == 1.0f, "again: the race up after its 0.5 s fade-in");
    S1RaceStart first;
    first.Begin(true);
    Check(first.ShowsPicture() && first.PictureLevel() == 1.0f, "the first start: LOADING as before");
}
} // namespace

void RaceClocks()
{
    // A race of three laps from the grid (behind the line): nothing runs until the first crossing.
    S1RaceClocks c;
    c.Start(180.0, 3);
    Check(!c.Started() && c.Total(4.0) == 0.0 && c.LapTime(4.0) == 0.0, "TOTAL and LAP TIME stay at zero on the grid");
    Check(c.Lap() == 1 && c.LapToBeat() == 180.0, "LAP 1 / 3, BEST LAP the record on the grid");
    Check(c.Line(5.25) == 0.0 && c.Started(), "the first crossing starts the clocks, no lap");
    Near(c.Total(10.0), 4.75, 1e-9, "TOTAL from the first crossing");
    Near(c.LapTime(10.0), 4.75, 1e-9, "LAP TIME from the first crossing");
    Near(c.Line(47.25), 42.0, 1e-9, "the first lap");
    Check(c.LapsDone() == 1 && c.Lap() == 2, "lap 1 done, LAP 2 shown");
    Near(c.LapToBeat(), 42.0, 1e-9, "a lap under the record takes the BEST LAP clock");
    Near(c.LapTime(50.0), 2.75, 1e-9, "LAP TIME again from the line");
    Near(c.Line(91.25), 44.0, 1e-9, "the second lap");
    Near(c.LapToBeat(), 42.0, 1e-9, "a slower lap leaves the BEST LAP clock");
    Near(c.BestLap(), 42.0, 1e-9, "the race's best lap");
    Check(!c.IsOver() && c.Lap() == 3, "LAP 3 / 3");
    Near(c.Line(132.25), 41.0, 1e-9, "the third lap");
    Check(c.Finished() && c.IsOver(), "the last lap's line ends the race");
    Near(c.FinishTotal(), 127.0, 1e-9, "the total: first crossing to the finish");
    Near(c.Total(140.0), 127.0, 1e-9, "TOTAL stops at the finish");
    Check(c.LapTime(140.0) == 0.0, "LAP TIME shows zero after the finish (measured)");
    Check(c.Lap() == 3, "LAP 3 / 3 after the finish");
    c.SetFinishPosition(4);
    Check(c.Position(1) == 4, "POSITION stays the finishing place");
    Check(c.Line(170.0) == 0.0 && c.LapsDone() == 3, "no lap after the race is over");
    // Out of time: everything stops where it is.
    S1RaceClocks o;
    o.Start(33.5, 3);
    o.Line(5.0);
    o.Over(30.0, 10);
    Near(o.Total(50.0), 25.0, 1e-9, "out of time: TOTAL stops");
    Near(o.LapTime(50.0), 25.0, 1e-9, "out of time: LAP TIME stops");
    Check(o.Position(3) == 10 && !o.Finished() && o.FinishTotal() == 0.0, "out of time: the position stays, no total");
    S1RaceClocks g;
    g.Start(180.0, 3);
    g.Over(21.0, 10);
    Check(g.Total(25.0) == 0.0 && g.LapTime(25.0) == 0.0, "out of time before the line: zero clocks");
}

void RecordTables()
{
    const S1TrackRecords fresh;
    Check(fresh.IsFresh(), "a default table is fresh");
    bool rows = true;
    for (int i = 0; i < s1records::kRows; ++i)
        rows = rows && fresh.laps[i].time == 180.0 && fresh.totals[i].time == 900.0 && fresh.laps[i].name == "GRA" &&
               fresh.totals[i].name == "GRA" && fresh.totals[i].replay == 0;
    Check(rows, "fresh rows: 03.00.00 and 15.00.00 under GRA (measured)");
    Check(S1RecordTimeText(180.0) == "03.00.00" && S1RecordTimeText(900.0) == "15.00.00", "mm.ss.hh with dots");
    Check(S1RecordTimeText(108.1339) == "01.48.13" && S1RecordTimeText(34.4806) == "00.34.48", "hundredths truncated");
    Check(S1RecordTimeText(43.05) == "00.43.05", "43.05 s stays 00.43.05");
    S1RecordRow r{117.29, "XYZ", 2};
    Check(S1RecordLine(1, r) == "2. XYZ 01.57.29 R", "a row with a kept replay: 17 cells, R last");
    Check(S1RecordLine(4, fresh.laps[4]) == "5. GRA 03.00.00  " && S1RecordLine(4, fresh.laps[4]).size() == 17,
          "a row without: 17 cells, the last blank");
    // Entry rules.
    S1TrackRecords t;
    S1RaceResult race;
    race.finished = true;
    race.laps = 3;
    race.total = 120.5;
    race.bestLap = 38.25;
    int lapRow = -9, totalRow = -9;
    S1EnterResult(t, race, "ABC", &lapRow, &totalRow);
    Check(lapRow == 0 && totalRow == 0, "a finished three-lap race: its best lap and total take row 1");
    Check(t.laps[0].name == "ABC" && t.totals[0].name == "ABC" && t.laps[1].time == 180.0 && t.totals[4].time == 900.0,
          "the name; the fresh rows move down");
    S1RaceResult slower = race;
    slower.total = 130.0;
    slower.bestLap = 40.0;
    S1EnterResult(t, slower, "DEF", &lapRow, &totalRow);
    Check(lapRow == 1 && totalRow == 1, "a slower race takes row 2");
    S1RaceResult five = race;
    five.laps = 5;
    five.bestLap = 37.0;
    five.total = 100.0;
    S1EnterResult(t, five, "GHI", &lapRow, &totalRow);
    Check(lapRow == 0 && totalRow == -1 && t.totals[0].time == 120.5, "a five-lap race: its best lap only");
    S1RaceResult left = race;
    left.finished = false;
    left.bestLap = 30.0;
    S1EnterResult(t, left, "JKL", &lapRow, &totalRow);
    Check(lapRow == -1 && totalRow == -1 && t.laps[0].time == 37.0, "a race not finished (out of time, left) enters nothing");
    S1TrackRecords full;
    for (int i = 0; i < 6; ++i) full.EnterLap(50.0 + i, "MNO");
    Check(full.laps[4].time == 54.0 && full.EnterLap(60.0, "PQR") == -1, "five rows: the slowest drops out, a slower one stays out");
    Check(full.EnterLap(52.0, "STU") == 2 && full.laps[3].time == 52.0 && full.laps[2].name == "STU",
          "a time goes above an equal one");
    // The BEST LAP clock of PLAY AGAIN?'s next race.
    S1RaceResult b;
    b.finished = true;
    b.bestLap = 37.48;
    b.lapToBeat = 34.48;
    Near(S1NextLapToBeat(b), 37.48, 1e-9, "after a finished race: its best lap, even slower than the record (measured)");
    b.finished = false;
    Near(S1NextLapToBeat(b), 34.48, 1e-9, "after a race not finished: the clock as it stood");
}

void ProfileRecords()
{
    // A profile with increment 5a's fields only (no tables) loads with fresh tables and writes no tables.
    const std::string old5a = "{\"format\": \"tse-s1-profile\", \"version\": 1, \"attract_track\": 2, \"detail\": \"mid\", "
                              "\"difficulty\": \"C\", \"laps\": 5, \"speech\": false, \"music\": true, \"name\": \"QWE\", "
                              "\"tracks\": 3, \"car\": 2, \"track\": 1}";
    S1Profile p;
    Check(p.FromJson(old5a), "an increment 5a profile loads");
    Check(p.attractTrack == 2 && p.detail == 1 && p.difficulty == 2 && p.laps == 5 && !p.speech && p.name == "QWE" && p.car == 2 &&
              p.track == 1, "its values unchanged");
    bool fresh = true;
    for (int t = 1; t <= S1Profile::kTracks; ++t) fresh = fresh && p.Records(t).IsFresh();
    Check(fresh, "an increment 5a profile has the fresh tables");
    Check(p.ToJson().find("records") == std::string::npos, "fresh tables are not written (the file as before)");
    S1Profile again;
    Check(again.FromJson(p.ToJson()) && again.ToJson() == p.ToJson(), "round trip without tables");
    // Tables round trip.
    S1RaceResult race;
    race.finished = true;
    race.laps = 3;
    race.total = 111.613;
    race.bestLap = 36.0806;
    S1EnterResult(p.Records(1), race, p.name);
    p.Records(1).totals[0].replay = 1;
    S1EnterResult(p.Records(4), race, "ZZZ");
    S1Profile back;
    Check(back.FromJson(p.ToJson()), "a profile with tables loads");
    Check(back.ToJson() == p.ToJson(), "tables round trip");
    Check(std::fabs(back.Records(1).laps[0].time - 36.0806) < 1e-6 && back.Records(1).laps[0].name == "QWE" &&
              back.Records(1).totals[0].replay == 1 && back.Records(4).totals[0].name == "ZZZ" && back.Records(2).IsFresh(),
          "every table's rows, names and replay marks kept");
    // A bad table stays fresh; a bad name reads as the fresh name.
    const std::string bad = "{\"format\": \"tse-s1-profile\", \"records\": [{\"track\": 1, \"laps\": [{\"time\": 40, \"name\": \"AB\"}], "
                            "\"totals\": []}, {\"track\": 2, \"laps\": [{\"time\": 50, \"name\": \"A1C\"}, {\"time\": 40, \"name\": "
                            "\"ABC\"}, {\"time\": 60, \"name\": \"ABC\"}, {\"time\": 70, \"name\": \"ABC\"}, {\"time\": 80, \"name\": "
                            "\"ABC\"}], \"totals\": [{\"time\": 1}, {\"time\": 2}, {\"time\": 3}, {\"time\": 4}, {\"time\": 5}]}, "
                            "{\"track\": 3, \"laps\": [{\"time\": 50, \"name\": \"a1\"}, {\"time\": 60}, {\"time\": 70}, {\"time\": 80}, "
                            "{\"time\": 90}], \"totals\": [{\"time\": 100, \"replay\": 3}, {\"time\": 200}, {\"time\": 300}, "
                            "{\"time\": 400}, {\"time\": 500}]}]}";
    S1Profile b;
    Check(b.FromJson(bad), "a profile with bad tables loads");
    Check(b.Records(1).IsFresh() && b.Records(2).IsFresh(), "a short table or rows out of order stay fresh");
    Check(!b.Records(3).IsFresh() && b.Records(3).laps[0].name == "GRA" && b.Records(3).totals[0].replay == 3,
          "a good table kept, a bad name read as the fresh name");
}

// ---- Issue #84: the profile's difficulty as its file's letter -----------------------------------------------------------

// The file keeps the difficulty as its difficulty file's letter, A / B / C for the OPTIONS' three values. A value that is
// none of them (what an older build wrote, another file's letter, anything else) is not converted: the profile loads
// with the default difficulty (file B), the loader is told (Load logs it), and every other field is kept. Invented values.
void ProfileDifficulty()
{
    for (int d = 0; d < 3; ++d)
    {
        S1Profile p;
        p.difficulty = d;
        const std::string want = std::string("\"difficulty\": \"") + s1difficulty::File(d) + "\"";
        Check(p.ToJson().find(want) != std::string::npos, "the file holds the difficulty file's letter", d, d);
        S1Profile q;
        bool unknown = true;
        Check(q.FromJson(p.ToJson(), &unknown) && q.difficulty == d && !unknown, "each letter reads back", q.difficulty, d);
    }
    S1Profile lower;
    bool unknown = true;
    Check(lower.FromJson("{\"format\": \"tse-s1-profile\", \"difficulty\": \"c\"}", &unknown) && lower.difficulty == 2 && !unknown,
          "a letter in either case");
    S1Profile none;
    unknown = true;
    Check(none.FromJson("{\"format\": \"tse-s1-profile\", \"attract_track\": 4}", &unknown) && none.difficulty == 1 && !unknown,
          "no difficulty (an increment 2 file): the default, nothing to report");
    S1Profile notProfile;
    unknown = true;
    Check(!notProfile.FromJson("{\"format\": \"another\", \"difficulty\": \"x\"}", &unknown) && !unknown,
          "not a profile: refused as before, no difficulty reported");

    // A profile with every field: the options, the name and unlock level, the last car and track, a table with a kept
    // replay. Its difficulty replaced by an unknown value: the same profile at the default difficulty.
    S1Profile full;
    full.attractTrack = 5, full.detail = 0, full.difficulty = 2, full.laps = 10, full.speech = false, full.music = false;
    full.name = "QWE", full.tracks = 4, full.car = 3, full.track = 2;
    S1RaceResult race;
    race.finished = true;
    race.laps = 3;
    race.total = 123.456;
    race.bestLap = 40.125;
    S1EnterResult(full.Records(2), race, full.name);
    full.Records(2).totals[0].replay = 2;
    const std::string text = full.ToJson();
    const std::string letter = "\"difficulty\": \"C\"";
    const size_t at = text.find(letter);
    Check(at != std::string::npos, "the profile holds its letter");
    if (at == std::string::npos) return;
    S1Profile kept = full;
    kept.difficulty = 1;
    const char* const unknownValues[] = {"\"steady\"", "\"D\"", "\"E\"", "\"\"", "\"CB\"", "2", "null", "true", "{}"};
    for (const char* v : unknownValues)
    {
        const std::string changed = text.substr(0, at) + "\"difficulty\": " + v + text.substr(at + letter.size());
        S1Profile r;
        unknown = false;
        Check(r.FromJson(changed, &unknown), "a profile with an unknown difficulty loads");
        Check(unknown, "the unknown difficulty is reported");
        Check(r.difficulty == 1, "the default difficulty (file B)", r.difficulty, 1);
        Check(r.name == "QWE" && r.detail == 0 && r.laps == 10 && r.car == 3 && r.Records(2).totals[0].replay == 2 &&
                  r.ToJson() == kept.ToJson(),
              "every other field kept: written back, the file with difficulty B");
    }
    // The same through Load, from a file (it logs the default once and keeps the profile).
    const std::wstring path = (std::filesystem::temp_directory_path() / L"tse_s1_menu_test_profile.json").wstring();
    {
        std::ofstream f(path, std::ios::binary);
        f << text.substr(0, at) << "\"difficulty\": \"steady\"" << text.substr(at + letter.size());
    }
    S1Profile loaded;
    Check(loaded.Load(path) && loaded.difficulty == 1 && loaded.ToJson() == kept.ToJson(),
          "Load: the default difficulty, the rest of the profile kept");
    std::error_code ec;
    std::filesystem::remove(path, ec);
}

void TypedWords()
{
    const std::string menu = "OTHER\r\nsFALSE\r\nEND_LIST\r\n"
                             " * unrelated list above\r\nCHEATS\r\nsZUFLO\r\n"
                             "\tsBEPKI\r\n\r\n * comment\r\nsZUFRA\r\nEND_LIST\r\n";
    S1TypedWords words;
    std::vector<size_t> rows;
    auto type = [&](const std::string& keys) {
        size_t matches = 0;
        for (char c : keys)
            if (words.Type(c, [&](size_t row) { rows.push_back(row); })) ++matches;
        return matches;
    };
    Check(words.Load(menu), "typed words read a list with comments, tabs and CRLF");
    Check(type("FALSE") == 0 && rows.empty(), "words outside the list ignored");
    Check(type("ZuFl") == 0 && rows.empty(), "no event before the final letter");
    Check(type("o") == 1 && rows == std::vector<size_t>{0}, "first completion dispatches the first row");
    Check(type("BEPKIBEPKI") == 2 && rows == std::vector<size_t>{0, 1, 1}, "each repetition dispatches once");
    Check(type("ZU 4F") == 0 && type("ra") == 1 && rows.back() == 2, "shared prefix and intervening nonletters");
    rows.clear();
    Check(type("Z") == 0 && !words.Type('Z', {}, true) && type("UFLO") == 1, "held letter counts only once");
    rows.clear();
    Check(type("ZUQFLO") == 0 && rows.empty(), "wrong letter interrupts the prefix");
    Check(type("ZZUFLO") == 0 && rows.empty(), "a mismatch cannot restart the same word");
    Check(type("ZBEPKI") == 0 && rows.empty(), "a mismatch cannot start a second word");
    Check(type("ZUF") == 0, "partial input");
    words.Reset();
    Check(type("LO") == 0 && rows.empty(), "new menu session starts without a prefix");
    Check(type("ZUFLO") == 1 && rows == std::vector<size_t>{0}, "a fresh attempt works");
    Check(words.Load("CHEATS\nsWOPUX\nEND_LIST"), "LF table without final newline");
    Check(type("ZUFLObepki") == 0, "replacement table drops the old words");
    Check(type("WOPU") == 0 && words.Type('X', {}), "a completion still sounds without a registered effect");

    for (const char* invalid : {"", "CHEATS\nEND_LIST", "CHEATS\nsZUFLO", "CHEATS\nsZUFLO\nd1\nEND_LIST",
                                "CHEATS\nsZUFLO\nsZUFL0\nEND_LIST", "CHEATS\nsZUFLO\nsZUFLO\nEND_LIST",
                                "CHEATS\nsZUFLO\nsBE\nEND_LIST", "CHEATS\nsZUFLO extra\nEND_LIST"})
    {
        Check(words.Load(menu) && type("ZU") == 0, "valid prefix before reloading");
        Check(!words.Load(invalid), "malformed or missing typed-word table rejected");
        Check(type("FLOZUFLO") == 0, "invalid table neither keeps an old prefix nor enables a partial list");
    }
}

void Championship()
{
    using namespace s1championship;
    const League sample{38, 3, 'A'};
    const League strict{54, 1, 'B'};
    const Progress start{};
    const auto third = Decide(start, sample, {3, 15345});
    Check(third.outcome == Outcome::Advance && third.standings.Total() == 5 && third.resume.Track() == 2,
          "third place earns five and opens the second course");
    const auto second = Decide(third.resume, sample, {2, 14137});
    Check(second.outcome == Outcome::Advance && second.standings.Total() == 12 && second.resume.Track() == 3,
          "second place earns seven more");
    const auto win = Decide(second.resume, sample, {1, 14220});
    Check(win.outcome == Outcome::Advance && win.standings.Total() == 21, "first place earns nine more");
    const auto abort = Decide(second.resume, sample, {});
    Check(abort.outcome == Outcome::Aborted && abort.standings.Track() == 3 && abort.resume.Total() == 12,
          "escape leaves standings and saved race untouched");
    const auto timeout = Decide(third.resume, sample, {kGrid, 0});
    Check(timeout.outcome == Outcome::Lost && timeout.standings.rows.size() == 2 &&
          timeout.standings.rows.back().hundredths == 0 && timeout.standings.Total() == 5 &&
          timeout.resume.Track() == 2, "expiry shows a temporary last row and retries the lost race");
    for (int p = 4; p <= kGrid; ++p)
    {
        const auto loss = Decide(start, sample, {p, 15137});
        Check(loss.outcome == Outcome::Lost && !loss.standings.Total() && loss.resume.Track() == 1,
              "finishing outside qualifying places loses even with enough races left");
    }
    Check(Decide(start, strict, {2, 14998}).outcome == Outcome::Lost, "requiring a win rejects a second");
    const Progress duel{kLeagues - 1, {}};
    const auto finalRules = Rules(duel.league);
    const auto expired = Decide(duel, finalRules, {kGrid, 0});
    Check(finalRules.opponents == 1 && expired.outcome == Outcome::Lost &&
          expired.standings.rows.front().place == kGrid && expired.standings.Total() == 0,
          "a duel still uses the general timeout marker");
    Check(Decide(duel, finalRules, {3, 7800}).outcome == Outcome::Invalid,
          "a two-car race cannot finish third");
    Progress just{};
    for (int i = 0; i < 4; ++i) just = Decide(just, sample, {3, 7800 + i}).resume;
    Check(just.Track() == 5 && just.Total() == 20, "two remaining wins still reach the exact target");
    const auto early = Decide(just, sample, {2, 8721});
    Check(early.outcome == Outcome::Lost && early.standings.Total() == 27 && early.resume.Track() == 5,
          "out of reach with a race remaining, previous score preserved");
    const auto last = Decide(just, sample, {1, 7890});
    const auto shortfall = Decide(last.resume, sample, {2, 8675});
    Check(shortfall.outcome == Outcome::Lost && shortfall.resume.Track() == 6 &&
          shortfall.standings.Total() == 36, "loss on last race, can try again");
    const auto qualified = Decide(shortfall.resume, sample, {1, 7898});
    Check(qualified.outcome == Outcome::WonLeague && qualified.standings.Total() == 38 &&
          qualified.resume.league == 1 && qualified.resume.Track() == 1, "target met exactly");
    Progress progress{};
    for (int l = 0; l < kLeagues; ++l)
        for (int r = 0; r < kRounds; ++r)
        {
            Check(progress.league == l && progress.Track() == r + 1, "race order");
            const auto next = Decide(progress, Rules(l), {1, 6000 + r});
            Check(next.outcome == (r + 1 < kRounds ? Outcome::Advance :
                  l + 1 < kLeagues ? Outcome::WonLeague : Outcome::WonAll), "complete championship");
            progress = next.resume;
        }
    Check(progress.Complete() && progress.Restorable() && !progress.Playable(finalRules) &&
          Decide(progress, finalRules, {1, 9000}).outcome == Outcome::Invalid,
          "a completed career has a victory screen but no seventh race");
    S1Profile champion, restored;
    champion.championship = progress;
    const auto victory = champion.ToJson();
    Check(restored.FromJson(victory) && restored.championship.Complete() &&
          restored.ToJson() == victory, "resume the final picture after saving");
    S1Profile pending;
    pending.OfferLeagueAwards(kLeagues);
    Check(pending.UnlockedTracks() == S1Profile::kLayouts && pending.HasSpecialCar() &&
          pending.HasExtraDifficulty(), "final rewards are live at victory");
    Check(restored.FromJson(pending.ToJson()) && !restored.HasSpecialCar() &&
          !restored.HasExtraDifficulty() && !restored.HasReverseTracks(), "ordinary edits do not commit awards");
    pending.SaveCareer(progress);
    Check(restored.FromJson(pending.ToJson()) && restored.championship.Complete() &&
          restored.HasSpecialCar() && restored.HasExtraDifficulty() && restored.HasReverseTracks(),
          "a normal save commits the victory and all awards");
    restored.SaveCareer({});
    Check(!restored.championship.Complete() && restored.HasSpecialCar() &&
          restored.HasExtraDifficulty() && restored.HasReverseTracks(), "new careers keep awards");
    Progress damaged = progress;
    damaged.rows.back().place = 2;
    Check(!damaged.Restorable(), "a second place cannot complete the final league");
    damaged.rows.back() = {1, 0};
    Check(!damaged.Restorable(), "a winning row needs a valid time");
    damaged = progress;
    --damaged.league;
    Check(!damaged.Restorable(), "only the final league can keep a full table");
    damaged = progress;
    damaged.rows.push_back({1, 6500});
    Check(!damaged.Restorable(), "reject a seventh result");
    Check(Decide(start, sample, {-1, 42}).outcome == Outcome::Invalid &&
          Decide(start, sample, {1, 0}).outcome == Outcome::Invalid &&
          Decide(start, sample, {kGrid + 1, 42}).outcome == Outcome::Invalid &&
          Decide(start, sample, {0, 100}).outcome == Outcome::Invalid &&
          Decide(start, sample, {3, 600000}).outcome == Outcome::Invalid &&
          Decide(third.resume, strict, {1, 100}).outcome == Outcome::Invalid &&
          Decide(start, {60, 2, 'Z'}, {1, 100}).outcome == Outcome::Invalid, "reject impossible data");

    TestResults forced;
    Result result;
    Check(!forced.Take(result) && forced.Parse(L"escape,timeout,10,3,1") &&
          forced.Take(result) && !result.place && !result.hundredths &&
          forced.Take(result) && result.place == kGrid && !result.hundredths &&
          forced.Take(result) && result.place == kGrid && result.hundredths > 0 &&
          forced.Take(result) && result.place == 3 && forced.Take(result) && result.place == 1 &&
          !forced.Take(result), "test input queue consumed once, then return to real results");
    for (const auto* bad : {L"", L"0", L"11", L"01", L"1,", L"2,,1", L"1,quit", L" 3", L"-1"})
        Check(!forced.Parse(bad) && !forced.Take(result), "reject malformed test input");

    S1Profile profile;
    profile.name = "XYZ";
    profile.speech = false;
    const auto old = profile.ToJson();
    Check(old.find("championship") == std::string::npos, "older profiles need no new fields");
    profile.championship = second.resume;
    profile.championship.league = 1;
    const auto text = profile.ToJson();
    S1Profile saved;
    Check(saved.FromJson(text) && saved.championship.Track() == 3 && saved.championship.league == 1 &&
          saved.championship.Total() == 12 && saved.championship.rows.back().hundredths == 14137 &&
          saved.ToJson() == text, "round trip positions, league and times");
    Check(saved.FromJson(old) && saved.championship.Track() == 1 && saved.championship.league == 0 &&
          saved.ToJson() == old, "an older file clears stale progress");
    for (const auto& pair : {std::pair<std::string, std::string>{"15345", "-1"}, {"15345", "123.5"},
                             {"15345", "0"}, {"15345", "null"}, {"15345", "1e10"},
                             {"\"league\": 1", "\"league\": 4"}, {"\"position\": 3", "\"position\": 0"}})
    {
        std::string bad = text;
        const auto at = bad.find(pair.first);
        if (at != std::string::npos) bad.replace(at, pair.first.size(), pair.second);
        Check(at != std::string::npos && saved.FromJson(bad) && saved.ToJson() == old,
              "bad progress leaves other profile fields intact");
    }
    profile.championship.league = kLeagues - 1;
    Check(profile.ToJson() == old, "a nonwinning duel cannot become a resume point");
    profile.championship = qualified.resume;
    Check(saved.FromJson(profile.ToJson()) && saved.championship.league == 1 && saved.championship.Track() == 1,
          "a new league keeps its number even before the first score");
}

void SparseCarModels()
{
    const auto id = std::to_string(std::chrono::steady_clock::now().time_since_epoch().count());
    const auto dir = std::filesystem::temp_directory_path() / ("tse-s1-cars-" + id);
    if (!std::filesystem::create_directory(dir)) { Check(false, "temporary car directory"); return; }
    const auto path = dir / "index.json";
    {
        // Only existence of the referenced file matters for an index without driving data.
        std::ofstream(dir / "track.scrm") << "test";
        std::ofstream out(path);
        out << R"({"format":"openscreamer-content-index",
            "cars":[{"id":"a","game":"s1","part":"auto00"},{"id":"b","game":"s1","part":"auto02"}],
            "tracks":[{"id":"course","game":"s1","sets":[{"file":"track.scrm","cars":["a","b"],"s1_models":[0,2]}]},
                      {"id":"legacy","game":"s1","sets":[{"file":"track.scrm","cars":["a","b"]}]}]})";
    }
    ContentIndex index;
    Check(index.Load(path.wstring()), "read a sparse installed car set");
    {
        std::ofstream out(path);
        out << R"({"format":"openscreamer-content-index","cars":[{"id":"a","game":"s1","part":"auto00"}],
            "tracks":[{"id":"course","game":"s1","sets":[{"file":"track.scrm","cars":["a"],"s1_models":[1]}]}]})";
    }
    ContentIndex mismatch;
    Check(!mismatch.Load(path.wstring()), "reject a sparse index pointing to the wrong model");
    std::error_code ec;
    std::filesystem::remove(path, ec);
    std::filesystem::remove(dir / "track.scrm", ec);
    std::filesystem::remove(dir, ec);
    const auto* t = index.Track("course");
    size_t set = 99;
    int model = -1;
    Check(t && t->FindCar("b", set, model) && set == 0 && model == 2, "launch the selected body after a gap");
    const auto* legacy = index.Track("legacy");
    Check(legacy && legacy->FindCar("b", set, model) && model == 1, "preserve model positions for partial exports");
    if (!t || t->sets.empty()) return;
    const auto& cars = t->sets[0];
    Check(cars.RecordingCar(0) == "a" && cars.RecordingCar(1).empty() && cars.RecordingCar(2) == "b",
          "recordings resolve the original model and reject the missing one");
}

void TrackGrants()
{
    S1Profile p;
    Check(!p.TakeTrackNotice(), "no announcement at first boot");
    for (int l = 1; l <= s1championship::kLeagues; ++l)
    {
        p.AwardLeague(l);
        Check(p.FromJson(p.ToJson()) && p.TakeTrackNotice(), "new course survives shutdown until track selection");
        p.AwardLeague(l);
        Check(!p.TakeTrackNotice() && p.FromJson(p.ToJson()) && !p.TakeTrackNotice(),
              "same grant and later visit are silent");
    }
    p.track = 10;
    p.SelectForwardTracks();
    Check(!p.HasReverseTracks() && p.UnlockedTracks() == 6 && p.track == 0, "forward selection clears a reversed choice");
    p.UnlockReverseTracks();
    Check(p.TakeTrackNotice() && p.UnlockedTracks() == 12, "reverse layouts reappear with an announcement");
    p.difficulty = 2;
    p.NextDifficulty();
    Check(p.difficulty == 3 && p.FromJson(p.ToJson()) && p.difficulty == 3, "earned bonus difficulty is selectable");
    p.NextDifficulty();
    Check(!p.difficulty && p.HasExtraDifficulty(), "earned difficulty remains available");
    S1Profile quick;
    quick.SelectExtraDifficulty();
    quick.SelectExtraDifficulty();
    Check(quick.FromJson(quick.ToJson()) && quick.difficulty == 3 && quick.HasExtraDifficulty(),
          "a repeated shortcut selects the bonus entry across starts");
    for (int i = 0; i < 6; ++i)
    {
        quick.NextDifficulty();
        Check(quick.difficulty == i % 3 && !quick.HasExtraDifficulty(), "leaving the shortcut returns to the ordinary choices");
    }
    p.SelectExtraDifficulty();
    p.NextDifficulty();
    Check(p.HasExtraDifficulty(), "shortcut does not remove a league award");
}

void Overdrive()
{
    S1RaceResult win;
    win.finished = win.racedRivals = true;
    win.position = 1;
    win.laps = 3;
    win.total = 121.5;
    S1Profile p;
    p.CheckOverdriveWin(win);
    Check(!p.HasOverdrive() && p.ToJson().find("overdrive") == std::string::npos, "a regular win keeps the old save format");
    p.SelectExtraDifficulty();
    p.CheckOverdriveWin(win);
    Check(!p.HasOverdrive(), "temporary shortcut access cannot earn the remaster level");
    p.AwardLeague(4);
    p.Records(1).EnterLap(45.75, "ABC");
    Check(!p.HasOverdrive() && p.difficulty == 3, "the league award alone cannot unlock the remaster level");
    for (int reason = 0; reason < 4; ++reason)
    {
        S1RaceResult other = win;
        if (reason == 0) other.position = 2;
        if (reason == 1) other.timeOver = true;
        if (reason == 2) other.finished = false;
        if (reason == 3) other.racedRivals = false;
        p.CheckOverdriveWin(other);
        Check(!p.HasOverdrive(), "only a first-place finish against rivals qualifies");
    }
    p.CheckOverdriveWin(win);
    Check(p.HasOverdrive() && p.difficulty == 3, "winning awards the extra choice without auto-selecting it");
    p.detail = 1;
    p.laps = 5;
    p.stereo = {23, 45, 67};
    p.speech = p.music = false;
    p.raceView.key = 4;
    p.raceView.radar = 2;
    p.NextDifficulty();
    Check(p.difficulty == S1Profile::kOverdrive && s1difficulty::File(p.difficulty) == 'E', "new choice follows the bonus");
    S1Profile saved;
    Check(saved.FromJson(p.ToJson()) && saved.HasOverdrive() && saved.difficulty == S1Profile::kOverdrive &&
              saved.Records(1).LapRecord() == 45.75 && saved.UnlockedTracks() == 12 && saved.HasSpecialCar(),
          "selection, records and existing rewards survive restart");
    saved.NextDifficulty();
    Check(saved.difficulty == 0 && saved.HasOverdrive() && saved.ToJson().find("overdrive_selected") == std::string::npos,
          "stepping past Overdrive restores A and preserves access");
    S1Profile lower;
    Check(lower.FromJson(saved.ToJson()) && lower.HasOverdrive() && lower.difficulty == 0 &&
          lower.detail == p.detail && lower.laps == p.laps && lower.stereo == p.stereo && !lower.speech && !lower.music &&
          lower.raceView.key == 4 && lower.raceView.radar == 2 && lower.Records(1).LapRecord() == 45.75,
          "switching back to A and restarting preserves the earned option, race view, audio and records");
    Check(saved.FromJson(R"({"format":"tse-s1-profile","difficulty":"E","extra_difficulty":true,"selected_extra":true,"overdrive_unlocked":true,"overdrive_selected":true})") &&
          !saved.HasOverdrive() && saved.difficulty == 3, "a shortcut save cannot restore a permanent Overdrive flag");
    saved.CheckOverdriveWin(win);
    saved.NextDifficulty();
    Check(!saved.HasOverdrive() && !saved.HasExtraDifficulty() && saved.difficulty == 0,
          "reloaded shortcut access is still temporary and a win cannot turn it into an award");
    Check(saved.FromJson(R"({"format":"tse-s1-profile","difficulty":"E","extra_difficulty":true,"overdrive_selected":true})") &&
              !saved.HasOverdrive() && saved.difficulty == 3, "a stale selection alone never grants access");
    S1Profile test;
    test.UnlockAllForSession();
    test.difficulty = 3;
    test.CheckOverdriveWin(win);
    test.NextDifficulty();
    Check(test.difficulty == S1Profile::kOverdrive && saved.FromJson(test.ToJson()) && !saved.HasOverdrive() &&
              !saved.HasExtraDifficulty(), "the developer override grants access for one session only");
}

void TestStereo()
{
    S1Stereo box;
    box.open = true;
    box.Step(-1);
    Check(box.selected == 0 && box.numbers.empty(), "empty disc does not advance");
    box.numbers = {3, 5, 9};
    box.focus = S1Stereo::Eject;
    box.Activate();
    Check(box.open && box.ejected, "eject keeps the panel open");
    box.Activate(true);
    Check(box.ejected, "held Enter cannot undo eject");
    box.focus = S1Stereo::Mode;
    box.Activate(true);
    Check(box.channel == 0, "holding Enter does not cycle channels");
    box.focus = S1Stereo::Quieter;
    box.Activate(true);
    Check(box.levels == S1Levels{70, 75, 75}, "held volume control repeats");
    box.focus = S1Stereo::Louder;
    box.Activate(true);
    Check(box.levels == S1Levels{75, 75, 75}, "held volume control can raise the same channel");
    box.focus = S1Stereo::Previous;
    box.Activate();
    Check(box.selected == 2 && !box.ejected, "previous wraps to last available song");
    box.Activate(true);
    Check(box.selected == 2, "one track step for a held press");
    box.Move(1);
    box.Activate();
    Check(box.selected == 0, "next wraps to first available song");
    box.focus = S1Stereo::Play;
    box.Move(-1);
    box.Activate();
    box.Adjust(10);
    Check(box.levels == S1Levels{75, 100, 75}, "effects and voice share a bounded control");
    box.Activate();
    box.Adjust(-20);
    box.Activate();
    box.Adjust(-2);
    Check(box.levels == S1Levels{65, 100, 0}, "FM and CD controls are independent");
    box.Move(1);
    box.Activate();
    Check(!box.open && !box.ejected, "play resumes the race");
    Check(S1Stereo::Hit(0, 0) < 0 && S1Stereo::Hit(140, 230) < 0, "outside the player");
    for (int k = 0; k < S1Stereo::Count; ++k)
        Check(S1Stereo::Hit(float(S1Stereo::x[k]), 210) == k, "each button selects its action");
    S1Profile p, q;
    p.stereo = box.levels;
    Check(q.FromJson(p.ToJson()) && q.stereo == p.stereo, "three stereo levels round trip");
    Check(q.FromJson(R"({"format":"tse-s1-profile"})") && q.stereo == S1Levels{75, 75, 75}, "legacy profile gets default levels");
    Check(q.FromJson(R"({"format":"tse-s1-profile","cd_volume":-2,"effects_volume":12,"fm_volume":110})") &&
          q.stereo == S1Levels{75, 12, 75}, "invalid levels are repaired independently");
}

int main()
{
    TestStereo();
    Pointer();
    TypedWords();
    Layout();
    Ripple();
    LineAndValueChanges();
    FlyIns();
    OutsideAndLogos();
    Leaving();
    Blink();
    Profile();
    OptionEffects();
    DetailLayout();
    RingLayout();
    RingDrop();
    NameRules();
    TrackRow();
    ProfileSelect();
    ProfileUnlocks();
    SparseCarModels();
    TrackGrants();
    {
        S1RaceEffects effects;
        S1Profile profile;
        Check(effects.Steering(-0.25f) == -0.25f && effects.ClockStep(0.1f) == 0.1f, "unchanged controls");
        Check(!effects.Apply(7, profile) && effects.Steering(-0.25f) == 0.25f, "mirror steering");
        Check(!effects.Apply(8, profile) && effects.vertical && effects.Steering(-0.25f) == 0.25f, "independent axes");
        Check(!effects.Apply(4, profile) && !effects.ClockStep(0.1f), "pause clock step");
        Check(!effects.Apply(4, profile) && effects.ClockStep(0.1f) == 0.1f, "resume clock");
        Check(!effects.Apply(99, profile) && effects.horizontal && effects.vertical, "ignore unknown rows");
    }
    Championship();
    ReverseLayouts();
    CarData();
    CarRow();
    RaceStart();
    ProfileCar();
    StartLights();
    EndScreen();
    PlayAgain();
    RaceClocks();
    RecordTables();
    ProfileRecords();
    ProfileDifficulty();
    Overdrive();
    std::printf("S1 menu model: %d checks, %d failed\n", g_checks, g_failed);
    return g_failed == 0 ? 0 : 1;
}
