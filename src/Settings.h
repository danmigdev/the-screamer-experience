#pragma once

// Front-end settings, saved as JSON in %APPDATA%\TheScreamerExperience\settings.json (next to the
// executable when APPDATA is not set; --settings FILE for another file). Unknown or bad values
// fall back to the defaults. Saving preserves damaged files and refuses newer versions.
// Lap records and ghost laps live in the same folder (records.json, ghosts\).

#include <string>
#include <vector>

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
    // Weather and time defaults of new races.
    std::string timeOfDay = "track"; // track | dawn | morning | noon | afternoon | sunset | night
    std::string weather = "track";   // track | clear | cloudy | overcast | rain | fog | dynamic
    bool dayCycle = false;           // the clock runs (72 real minutes per day)
    // Assists: stored, wired with the new physics (docs/plans/*_game_modes_physics.md, step 5).
    bool steeringAssist = false;
    bool brakingAssist = false;
    bool tractionControl = false;
    // Controls (shown; the bindings are fixed for now).
    float padDeadzone = 0.24f;
    // Audio (placeholder: the music source and volume are wired).
    std::string music = "original"; // original | new | off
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
