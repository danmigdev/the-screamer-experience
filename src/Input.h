#pragma once

#include "PlayerCar.h"
#include "Settings.h"
#include "DrivingPad.h"

// One frame of player input.
struct InputFrame
{
    DriveInput drive; // filtered controls (keyboard steering ramped in): the arcade model
    // The same controls unfiltered, for the classic S1 model (--driving classic), which eases them
    // itself: the steering keys as a full-scale target (-1, 0, +1), the stick as an axis position
    // (steerAxis, with the S1 dead zone of ClassicAxis), brake keys and buttons flagged brakeKey,
    // the analog trigger as an axis.
    DriveInput raw;
    int gearStep = 0; // +1 or -1 on a new press, zero when held or both pressed
    int gearHeld = 0; // the direction currently down when the starting grid releases
    bool reset = false; // edge: put the car back on the road
    bool start = false; // edge: host starts the race countdown
};

// Keyboard (arrows / WASD, Space handbrake, R reset, Enter start) and the first connected XInput
// pad, read only while our window has the focus (two instances on one machine; none without a
// window); or a script:
//   # race time (s)  throttle  brake  steer  [reset] [handbrake] [upshift|downshift]
//   0.0              1         0      0
//   12.5             0.6       0      -0.4
// Each line holds from its time until the next one; "reset" fires once when the line starts.
// The arcade model takes script values as they are. The classic model reads a script like keys:
// steer is a target (+-1 = a steering key, full lock; a fraction = that part of the lock) that the
// model eases toward; brake is a held brake key that ramps in toward the value (0 releases it at
// once); throttle is applied as given.
class InputDevice
{
public:
    void SetWindow(HWND hwnd, const FrontendSettings& settings)
    {
        hwnd_ = hwnd;
        deadzone_ = settings.padDeadzone;
        bindings_ = settings.bindings;
    }
    void SetSplitSeat(int seat) { splitSeat_ = seat; }
    void SetLocalS2(bool enabled) { localS2_ = enabled; }
    bool LoadScript(const std::wstring& path);
    bool HasScript() const { return !script_.empty(); }
    void RestartRace()
    {
        scriptLine_ = SIZE_MAX;
        keySteer_ = 0.0f;
        upHeld_ = downHeld_ = padSteers_ = resetHeld_ = startHeld_ = false;
        focused_ = false;
    }
    // raceTime selects the script line; dt ramps the keyboard steering.
    InputFrame Poll(double raceTime, float dt);
    // A snapshot avoids polling devices in the mapping tests.
    InputFrame Map(const std::array<bool, DrivingBindings::Count>& keys, const XINPUT_GAMEPAD& g, float dt);
    InputFrame Sample(const std::array<bool, DrivingBindings::Count>& keys, const XINPUT_GAMEPAD& pad,
                      float dt, bool focus, bool connected, bool reset, bool start, bool handbrake);
    bool PadConnected() const { return pad_ >= 0; }

private:
    struct Line
    {
        double t;
        DriveInput drive;
        int gearStep;
        bool reset;
    };
    InputFrame Script(double raceTime);

    int splitSeat_ = 0;
    HWND hwnd_ = nullptr;
    std::vector<Line> script_;
    size_t scriptLine_ = SIZE_MAX;
    float deadzone_ = 0.24f;
    DrivingBindings bindings_;
    bool upHeld_ = false, downHeld_ = false;
    float keySteer_ = 0.0f;
    bool padSteers_ = false; // raw: the stick (not the keys) was the last steering control used
    bool resetHeld_ = false, startHeld_ = false;
    bool localS2_ = false, focused_ = false, connected_ = false;
    int pad_ = -1;          // connected XInput user index
    double padProbe_ = 0.0; // countdown to the next scan for a pad (s)
};
