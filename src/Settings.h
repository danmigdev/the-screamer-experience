#pragma once

// Front-end settings, saved as JSON in %APPDATA%\TheScreamerExperience\settings.json (next to the
// executable when APPDATA is not set; --settings FILE for another file). Unknown or bad values
// fall back to the defaults. Saving preserves damaged files and refuses newer versions.
// Lap records and ghost laps live in the same folder (records.json, ghosts\).

#include "CockpitAdjustment.h"

#include <array>
#include <map>
#include <string>
#include <vector>

// Six driving actions. Race commands and menu controls are independent of these assignments.
struct DrivingBindings
{
    enum Action { Throttle, Brake, Left, Right, GearUp, GearDown, Count };
    enum Pad { A, X, DUp, DDown, DLeft, DRight, LB, RB, L3, R3, LT, RT,
               LeftNeg, LeftPos, LeftDown, LeftUp, RightNeg, RightPos, RightDown, RightUp, PadCount };
    static constexpr const char* names[Count] = {"accelerate", "brake", "left", "right", "gear-up", "gear-down"};
    static constexpr const char* labels[Count] = {"ACCELERATE", "BRAKE", "LEFT", "RIGHT", "GEAR UP", "GEAR DOWN"};
    static constexpr const char* pads[PadCount] = {"A", "X", "DPAD UP", "DPAD DOWN", "DPAD LEFT", "DPAD RIGHT",
        "LB", "RB", "L3", "R3", "LT", "RT", "LS LEFT", "LS RIGHT", "LS DOWN", "LS UP",
        "RS LEFT", "RS RIGHT", "RS DOWN", "RS UP"};

    DrivingBindings();
    std::array<int, Count> keys; // virtual keys
    std::array<int, Count> pad;
    int OtherKey(int action) const;
    template<class Down>
    bool Held(int action, Down down) const
    {
        const int other = OtherKey(action);
        return down(keys[action]) || (other && down(other));
    }
    int OtherButton(int action) const;
    std::string Description(int action) const;
    bool Valid() const;
    enum class Result { Assigned, Reserved, Conflict };
    Result Assign(int action, bool gamepad, int code);
};

struct FrontendSettings
{
    // Graphics.
    std::string preset = "high";    // low | medium | high | ultra (see GraphicsPresetArgs)
    std::string upscaling = "auto"; // auto | dlaa | quality | balanced | performance | ultraperf | off
    bool vsync = true;
    bool fullscreen = false;
    // Game.
    std::string hud = "original"; // original (slight 3D) | flat | off
    std::string camera = "chase"; // chase | interior | trackside | orbit
    bool s1Damage = true; // visual damage to the cars and course in Screamer 1
    std::map<int, CockpitAdjustment> cockpit; // original model slot, independent of grid order and paint
    // Weather and time defaults of new races.
    std::string timeOfDay = "track"; // track | dawn | morning | noon | afternoon | sunset | night
    std::string weather = "track";   // track | clear | cloudy | overcast | rain | fog | dynamic
    bool dayCycle = false;           // legacy switch outside local Screamer 1 races
    static constexpr std::array<int, 4> s1DayPeriods = {0, 12, 36, 72};
    int s1DayMinutes = 72;           // race minutes per day, zero holds the start hour
    // Older builds stored inactive placeholders. Keep them on disk so an
    // update never silently opts an existing player into assisted driving.
    bool steeringAssist = false;
    bool brakingAssist = false;
    bool tractionControl = false;
    bool s1SteeringAssist = false;
    bool s1BrakingAssist = false;
    // Driving controls.
    DrivingBindings bindings;
    float padDeadzone = 0.24f;
    // Audio.
    bool enhancedAudio = false;     // opt-in layers from the local race recordings
    std::string music = "original"; // original | off
    int musicVolume = 80;           // 0..100
    // Menu.
    std::string backdrop = "track"; // track (3D orbit) | static
    std::string backdropTrack;      // content index track id; empty = the first track of Screamer
    std::string contentIndex;       // content index file; empty = default search
    std::string originals;          // user-selected S1 folder, rechecked on every setup
    std::string generationQuality = "realesrgan"; // CPU bicubic requires explicit selection
    // Last choices (restored when the menus open).
    std::string lastGame = "s1";
    std::string lastTrack[4];       // per section: s1, s2, rally, world
    std::string lastCar[4];
    int laps = 3;
    int opponents = 7;
    int timeTrialLaps = 5;
    bool ghost = true;
    std::string lastRoute = "usa";
    int hostPort = 27600;
    std::string joinAddress = "127.0.0.1:27600";

    bool Load(const std::wstring& path); // false: missing or unreadable (the defaults stay)
    bool Save(const std::wstring& path) const;
    std::string ToJson() const;
    bool FromJson(const std::string& text);
    bool operator==(const FrontendSettings& o) const { return ToJson() == o.ToJson(); }

    // The development profile under %APPDATA%\TheScreamerExperience\ or the executable folder.
    // Ends with a separator. Installed builds pass explicit profile paths.
    static std::wstring Folder();
    static std::wstring DefaultFile() { return Folder() + L"settings.json"; }

private:
    void Apply(const class Json& j);
};

// Section index of the "last choices" arrays.
int SettingsSection(const std::string& game); // s1 0, s2 1, rally 2, world 3
