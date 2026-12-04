#include "Input.h"

#include "ClassicDriving.h"

#include <Xinput.h>

#include <cmath>
#include <fstream>
#include <sstream>

namespace
{
bool Down(int vk) { return (GetAsyncKeyState(vk) & 0x8000) != 0; }

float Axis(SHORT v, SHORT deadzone)
{
    const float x = float(v);
    if (std::fabs(x) <= deadzone) return 0.0f;
    const float a = (std::fabs(x) - deadzone) / (32767.0f - deadzone);
    return (x < 0.0f ? -1.0f : 1.0f) * std::min(1.0f, a * a * 0.5f + a * 0.5f); // finer near the centre
}
} // namespace

bool InputDevice::LoadScript(const std::wstring& path)
{
    std::ifstream f(path);
    if (!f)
    {
        LogError("Cannot open input script %s", WideToUtf8(path).c_str());
        return false;
    }
    std::string text;
    while (std::getline(f, text))
    {
        const size_t hash = text.find('#');
        if (hash != std::string::npos) text.resize(hash);
        std::istringstream ss(text);
        Line l = {};
        if (!(ss >> l.t >> l.drive.throttle >> l.drive.brake >> l.drive.steer)) continue;
        std::string word;
        while (ss >> word)
        {
            if (word == "reset") l.reset = true;
            else if (word == "handbrake") l.drive.handbrake = true;
        }
        script_.push_back(l);
    }
    std::stable_sort(script_.begin(), script_.end(), [](const Line& a, const Line& b) { return a.t < b.t; });
    LogInfo("Input script %s: %zu lines", WideToUtf8(path).c_str(), script_.size());
    return !script_.empty();
}

InputFrame InputDevice::Script(double raceTime)
{
    InputFrame f;
    size_t line = SIZE_MAX;
    for (size_t i = 0; i < script_.size() && script_[i].t <= raceTime; ++i) line = i;
    if (line == SIZE_MAX) return f;
    f.drive = script_[line].drive;
    f.raw = f.drive;
    f.raw.brakeKey = true; // classic: a script brake is a held key (see Input.h)
    if (line != scriptLine_)
    {
        // Lines skipped within one frame still fire their reset.
        for (size_t i = scriptLine_ == SIZE_MAX ? 0 : scriptLine_ + 1; i <= line; ++i) f.reset |= script_[i].reset;
        scriptLine_ = line;
    }
    return f;
}

InputFrame InputDevice::Poll(double raceTime, float dt)
{
    if (!script_.empty()) return Script(raceTime);

    InputFrame f;
    if (!hwnd_) return f; // headless (--sim-only): no keyboard, no pad
    const bool focus = hwnd_ && GetForegroundWindow() == hwnd_;
    bool reset = false, start = false;
    float keyTarget = 0.0f;
    bool steerKey = false;
    if (focus)
    {
        if (Down(VK_UP) || Down('W')) f.drive.throttle = 1.0f;
        if (Down(VK_DOWN) || Down('S')) f.drive.brake = 1.0f;
        const bool left = Down(VK_LEFT) || Down('A'), right = Down(VK_RIGHT) || Down('D');
        if (left) keyTarget -= 1.0f;
        if (right) keyTarget += 1.0f;
        steerKey = left || right;
        f.drive.handbrake = Down(VK_SPACE);
        reset = Down('R');
        start = Down(VK_RETURN);
    }
    // Digital steering ramps in, and returns to the centre faster.
    const float rate = (keyTarget == 0.0f || keyTarget * keySteer_ < 0.0f) ? 7.0f : 3.5f;
    const float step = rate * dt;
    keySteer_ += std::max(-step, std::min(step, keyTarget - keySteer_));
    f.drive.steer = keySteer_;

    // Unfiltered for the classic model [S1 spec 4]: the steering keys are the full-scale target at
    // once, the brake key is flagged (the model ramps it in), throttle 0 or 1.
    f.raw = ClassicKeyInput(f.drive.throttle > 0.0f, f.drive.brake > 0.0f, keyTarget < 0.0f, keyTarget > 0.0f);
    f.raw.handbrake = f.drive.handbrake;
    if (steerKey) padSteers_ = false;

    // XInput: right trigger / A throttle, left trigger / X brake, left stick steer, B handbrake,
    // Y or Back reset, Start starts the race. Disconnected pads are rescanned every 2 s.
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
                LogInfo("Gamepad connected (XInput user %lu)", i);
                break;
            }
        }
    }
    if (pad_ >= 0)
    {
        XINPUT_STATE s = {};
        if (XInputGetState(DWORD(pad_), &s) != ERROR_SUCCESS)
        {
            LogInfo("Gamepad disconnected");
            pad_ = -1;
            padSteers_ = false;
        }
        else if (focus)
        {
            const XINPUT_GAMEPAD& g = s.Gamepad;
            const float rt = g.bRightTrigger > XINPUT_GAMEPAD_TRIGGER_THRESHOLD ? g.bRightTrigger / 255.0f : 0.0f;
            const float lt = g.bLeftTrigger > XINPUT_GAMEPAD_TRIGGER_THRESHOLD ? g.bLeftTrigger / 255.0f : 0.0f;
            f.drive.throttle = std::max({f.drive.throttle, rt, (g.wButtons & XINPUT_GAMEPAD_A) ? 1.0f : 0.0f});
            f.drive.brake = std::max({f.drive.brake, lt, (g.wButtons & XINPUT_GAMEPAD_X) ? 1.0f : 0.0f});
            const float stick = Axis(g.sThumbLX, XINPUT_GAMEPAD_LEFT_THUMB_DEADZONE);
            if (std::fabs(stick) > std::fabs(f.drive.steer)) f.drive.steer = stick;
            f.drive.handbrake = f.drive.handbrake || (g.wButtons & XINPUT_GAMEPAD_B) != 0;
            reset = reset || (g.wButtons & (XINPUT_GAMEPAD_Y | XINPUT_GAMEPAD_BACK)) != 0;
            start = start || (g.wButtons & XINPUT_GAMEPAD_START) != 0;

            // Classic model: X is a brake button, the left trigger an analog brake axis; the stick
            // sets the steering angle directly (S1 dead zone and clamp, no response curve). The
            // stick steers from the moment it leaves its dead zone until a steering key is pressed,
            // so a centred stick holds the wheels straight and does not cut the key easing short.
            // The triggers are half axes [S1 feel 7]: the axis dead zone, full scale beyond half travel.
            // Accelerate is a switch in the classic model (pressed above 200 of 1023).
            f.raw.throttle = std::max({f.raw.throttle, ClassicHalfAxis(g.bRightTrigger / 255.0f),
                                       (g.wButtons & XINPUT_GAMEPAD_A) ? 1.0f : 0.0f});
            if (g.wButtons & XINPUT_GAMEPAD_X)
            {
                f.raw.brake = 1.0f;
                f.raw.brakeKey = true;
            }
            else if (!f.raw.brakeKey)
            {
                f.raw.brake = ClassicHalfAxis(g.bLeftTrigger / 255.0f);
            }
            f.raw.handbrake = f.drive.handbrake;
            const float axis = ClassicAxis(float(g.sThumbLX) / 32767.0f);
            if (!steerKey && axis != 0.0f) padSteers_ = true;
            if (padSteers_)
            {
                f.raw.steer = axis;
                f.raw.steerAxis = true;
            }
        }
    }
    f.reset = reset && !resetHeld_;
    f.start = start && !startHeld_;
    resetHeld_ = reset;
    startHeld_ = start;
    return f;
}
