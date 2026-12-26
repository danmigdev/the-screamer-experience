#include "Input.h"

#include "ClassicDriving.h"
#include "DrivingSticks.h"

#include <Xinput.h>

#include <cmath>
#include <fstream>
#include <sstream>

namespace
{
bool Down(int vk) { return (GetAsyncKeyState(vk) & 0x8000) != 0; }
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
            else if (word == "upshift") l.gearStep = 1;
            else if (word == "downshift") l.gearStep = -1;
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
        f.gearStep = script_[line].gearStep;
        scriptLine_ = line;
    }
    return f;
}

InputFrame InputDevice::Poll(double raceTime, float dt)
{
    if (!script_.empty()) return Script(raceTime);

    InputFrame f;
    if (!hwnd_) return f; // headless (--sim-only): no keyboard, no pad
    const bool focus = GetForegroundWindow() == (splitSeat_ ? GetAncestor(hwnd_, GA_ROOT) : hwnd_);
    bool reset = false, start = false;
    std::array<bool, DrivingBindings::Count> keys{};
    if (focus && splitSeat_)
    {
        const bool first = splitSeat_ == 1;
        keys[DrivingBindings::Left] = Down(first ? VK_LEFT : 'A');
        keys[DrivingBindings::Right] = Down(first ? VK_RIGHT : 'D');
        keys[DrivingBindings::Throttle] = Down(first ? VK_UP : 'W');
        keys[DrivingBindings::Brake] = Down(first ? VK_DOWN : 'S');
        reset = Down(first ? VK_DELETE : 'R');
    }
    else if (focus)
    {
        for (int i = 0; i < DrivingBindings::Count; ++i)
            keys[i] = bindings_.Held(i, Down);
        reset = Down('R');
        start = Down(VK_RETURN);
    }

    // Disconnected pads are rescanned every two seconds.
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
    XINPUT_STATE state{};
    if (pad_ >= 0 && XInputGetState(DWORD(pad_), &state) != ERROR_SUCCESS)
    {
        LogInfo("Gamepad disconnected");
        pad_ = -1;
        padSteers_ = false;
    }
    return Sample(keys, state.Gamepad, dt, focus, splitSeat_ != 1 && pad_ >= 0, reset, start,
                  focus && Down(splitSeat_ == 2 ? VK_LSHIFT : VK_SPACE));
}

InputFrame InputDevice::Sample(const std::array<bool, DrivingBindings::Count>& keys, const XINPUT_GAMEPAD& pad,
                               float dt, bool focus, bool connected, bool reset, bool start, bool handbrake)
{
    // On a focus or device change a held button is not a new press.
    // Steering and pedals should still work immediately on the grid.
    const bool sync = localS2_ && (!focused_ || connected != connected_);
    focused_ = focus;
    connected_ = connected;
    if (localS2_ && !focus)
    {
        keySteer_ = 0.0f;
        padSteers_ = false;
        return {};
    }
    if (localS2_ && !connected) padSteers_ = false;
    const XINPUT_GAMEPAD g = focus && connected ? pad : XINPUT_GAMEPAD{};
    InputFrame f = Map(keys, g, dt);
    f.drive.handbrake = f.raw.handbrake = handbrake || (g.wButtons & XINPUT_GAMEPAD_B) != 0;
    reset = reset || (g.wButtons & (XINPUT_GAMEPAD_Y | XINPUT_GAMEPAD_BACK)) != 0;
    start = start || (g.wButtons & XINPUT_GAMEPAD_START) != 0;
    f.reset = reset && !resetHeld_;
    f.start = start && !startHeld_;
    resetHeld_ = reset;
    startHeld_ = start;
    if (sync)
    {
        f.reset = f.start = false;
        f.gearStep = 0;
    }
    return f;
}

InputFrame InputDevice::Map(const std::array<bool, DrivingBindings::Count>& keys, const XINPUT_GAMEPAD& g, float dt)
{
    using B = DrivingBindings;
    const DrivingPad pad(g, deadzone_);
    const auto& assigned = bindings_.pad;
    auto button = [&](int i) {
        const int other = bindings_.OtherButton(i);
        return keys[i] || (other >= 0 && pad.value[other].linear > 0) ||
               (assigned[i] < B::LT && pad.value[assigned[i]].linear > 0);
    };
    auto analog = [&](int i) -> DrivingSticks::Axis {
        return assigned[i] >= B::LT ? pad.value[assigned[i]] : DrivingSticks::Axis{};
    };

    InputFrame f;
    const bool left = button(B::Left), right = button(B::Right);
    const bool brake = button(B::Brake), throttle = button(B::Throttle);
    const float target = float(right) - float(left);
    // Arcade keys ramp in. Classic keys stay digital and the model eases them.
    const float rate = (target == 0.0f || target * keySteer_ < 0.0f) ? 7.0f : 3.5f;
    keySteer_ += std::clamp(target - keySteer_, -rate * dt, rate * dt);
    f.drive.steer = keySteer_;
    const float stick = analog(B::Right).curved - analog(B::Left).curved;
    if (std::fabs(stick) > std::fabs(f.drive.steer)) f.drive.steer = stick;
    f.drive.throttle = throttle ? 1.0f : analog(B::Throttle).curved;
    f.drive.brake = brake ? 1.0f : analog(B::Brake).curved;

    f.raw = ClassicKeyInput(throttle, brake, left, right);
    if (!throttle) f.raw.throttle = ClassicHalfAxis(analog(B::Throttle).linear);
    if (!brake) f.raw.brake = ClassicHalfAxis(analog(B::Brake).linear);
    // The configured threshold gates the raw position before the original
    // model's own dead band. A centred stick cannot interrupt key easing.
    const float axis = ClassicAxis(analog(B::Right).linear - analog(B::Left).linear);
    if (left || right) padSteers_ = false;
    else if (axis != 0.0f) padSteers_ = true;
    if (padSteers_)
    {
        f.raw.steer = axis;
        f.raw.steerAxis = true;
    }
    const bool up = button(B::GearUp) || analog(B::GearUp).linear > 0.5f;
    const bool down = button(B::GearDown) || analog(B::GearDown).linear > 0.5f;
    f.gearHeld = int(up) - int(down);
    if (up != down) f.gearStep = int(up && !upHeld_) - int(down && !downHeld_);
    upHeld_ = up;
    downHeld_ = down;
    return f;
}
