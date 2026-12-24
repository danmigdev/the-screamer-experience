#include "Settings.h"

#include "Common.h"
#include "SaveJson.h"

#include <filesystem>
#include <utility>
#include <cstring>

namespace
{
constexpr const char* kFormat = "openscreamer-settings";
constexpr int kVersion = 1;

savefile::State ReadSettings(const std::wstring& path, Json& j)
{
    // Hand-written settings can consist of just one section.
    const auto state = savefile::ReadJson(path, j, kFormat, kVersion, true);
    if (state != savefile::State::Valid) return state;
    bool recognised = false;
    for (const char* section : {"graphics", "game", "weather_time", "assists", "controls", "audio", "menu", "last"})
    {
        if (!j.Has(section)) continue;
        if (!j[section].IsObject()) return savefile::State::Damaged;
        recognised = true;
    }
    return recognised ? state : savefile::State::Damaged;
}

bool OneOf(const std::string& v, std::initializer_list<const char*> allowed)
{
    for (const char* a : allowed)
        if (v == a) return true;
    return false;
}

void Pick(std::string& field, const Json& v, std::initializer_list<const char*> allowed)
{
    if (v.IsString() && OneOf(v.String(), allowed)) field = v.String();
}

void PickBool(bool& field, const Json& v)
{
    if (v.IsBool()) field = v.Bool();
}

void PickInt(int& field, const Json& v, int lo, int hi)
{
    if (v.IsNumber()) field = std::clamp(v.Int(), lo, hi);
}

void PickText(std::string& field, const Json& v, size_t maxLength = 256)
{
    if (v.IsString() && v.String().size() <= maxLength) field = v.String();
}

constexpr int kDefaultKeys[] = {VK_UP, VK_DOWN, VK_LEFT, VK_RIGHT, VK_LMENU, VK_LCONTROL};

std::string KeyName(int vk)
{
    // Keep pause, handbrake, reset, view, audio and renderer shortcuts available.
    if (vk >= 'A' && vk <= 'Z' && !std::strchr("BCGHJKMNPRUV", vk)) return std::string(1, char(vk));
    if (vk >= '0' && vk <= '9') return std::string(1, char(vk));
    if (vk >= VK_NUMPAD0 && vk <= VK_NUMPAD9) return "NUM " + std::to_string(vk - VK_NUMPAD0);
    switch (vk)
    {
    case VK_UP: return "UP";
    case VK_DOWN: return "DOWN";
    case VK_LEFT: return "LEFT";
    case VK_RIGHT: return "RIGHT";
    case VK_LMENU: return "L ALT";
    case VK_RMENU: return "R ALT";
    case VK_LCONTROL: return "L CTRL";
    case VK_RCONTROL: return "R CTRL";
    case VK_LSHIFT: return "L SHIFT";
    case VK_RSHIFT: return "R SHIFT";
    case VK_TAB: return "TAB";
    case VK_HOME: return "HOME";
    case VK_END: return "END";
    case VK_PRIOR: return "PG UP";
    case VK_NEXT: return "PG DOWN";
    case VK_INSERT: return "INSERT";
    case VK_DELETE: return "DELETE";
    case VK_OEM_COMMA: return ",";
    case VK_OEM_PERIOD: return ".";
    default: return {};
    }
}

const char* const kSections[4] = {"s1", "s2", "rally", "world"};

bool MoveLegacyProfile(const std::filesystem::path& legacy, const std::filesystem::path& dir)
{
    // Concurrent launches can both open the same directory for rename. Check again under the lock.
    HANDLE lock = CreateMutexW(nullptr, FALSE, L"Local\\TheScreamerExperience.ProfileMigration");
    if (!lock) return false;
    const DWORD wait = WaitForSingleObject(lock, 3000);
    bool moved = false;
    if (wait == WAIT_OBJECT_0 || wait == WAIT_ABANDONED)
    {
        moved = GetFileAttributesW(dir.c_str()) == INVALID_FILE_ATTRIBUTES && GetLastError() == ERROR_FILE_NOT_FOUND &&
                MoveFileExW(legacy.c_str(), dir.c_str(), MOVEFILE_WRITE_THROUGH);
        ReleaseMutex(lock);
    }
    CloseHandle(lock);
    return moved;
}
} // namespace

DrivingBindings::DrivingBindings() : pad{RT, LT, LeftNeg, LeftPos, RB, LB}
{
    std::copy_n(kDefaultKeys, Count, keys.begin());
}

int DrivingBindings::OtherKey(int action) const
{
    constexpr int alternatives[] = {'W', 'S', 'A', 'D', 0, 0};
    return keys[action] == kDefaultKeys[action] ? alternatives[action] : 0;
}

int DrivingBindings::OtherButton(int action) const
{
    if (action == Throttle && pad[action] == RT) return A;
    if (action == Brake && pad[action] == LT) return X;
    return -1;
}

std::string DrivingBindings::Description(int action) const
{
    std::string key = KeyName(keys[action]), button = pads[pad[action]];
    if (const int other = OtherKey(action)) key += "/" + KeyName(other);
    if (OtherButton(action) >= 0) button += "/" + std::string(pads[OtherButton(action)]);
    return key + "  |  " + button;
}

bool DrivingBindings::Valid() const
{
    for (int i = 0; i < Count; ++i)
    {
        if (KeyName(keys[i]).empty() || pad[i] < 0 || pad[i] >= PadCount) return false;
        for (int j = 0; j < Count; ++j)
            if (i != j && (keys[i] == keys[j] || keys[i] == OtherKey(j) ||
                           pad[i] == pad[j] || pad[i] == OtherButton(j))) return false;
    }
    return true;
}

DrivingBindings::Result DrivingBindings::Assign(int action, bool gamepad, int code)
{
    if (action < 0 || action >= Count || (gamepad ? code < 0 || code >= PadCount : KeyName(code).empty()))
        return Result::Reserved;
    DrivingBindings next = *this;
    auto& target = gamepad ? next.pad : next.keys;
    const auto found = std::find(target.begin(), target.end(), code);
    if (found != target.end()) std::swap(*found, target[action]);
    else target[action] = code;
    // Do not silently drop a WASD or face-button alternative on another action.
    if (!next.Valid()) return Result::Conflict;
    *this = next;
    return Result::Assigned;
}

int SettingsSection(const std::string& game)
{
    for (int k = 0; k < 4; ++k)
        if (game == kSections[k]) return k;
    return 3;
}

std::wstring FrontendSettings::Folder()
{
    wchar_t buf[MAX_PATH];
    const DWORD n = GetEnvironmentVariableW(L"APPDATA", buf, MAX_PATH);
    if (n > 0 && n < MAX_PATH && std::filesystem::path(buf).is_absolute())
    {
        const auto root = std::filesystem::path(buf);
        const auto dir = root / L"TheScreamerExperience";
        const auto legacy = root / L"OpenScreamerRTX";
        const auto ready = [&] {
            const DWORD a = GetFileAttributesW(dir.c_str());
            return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
        };
        if (ready()) return dir.wstring() + L"\\";

        // Rename the whole directory on the same volume. Never replace or merge a second profile.
        const DWORD old = GetFileAttributesW(legacy.c_str());
        if (old != INVALID_FILE_ATTRIBUTES && (old & FILE_ATTRIBUTE_DIRECTORY))
        {
            if (!(old & FILE_ATTRIBUTE_REPARSE_POINT) && MoveLegacyProfile(legacy, dir))
                LogInfo("Moved the development profile to %s", WideToUtf8(dir.wstring()).c_str());
            if (ready()) return dir.wstring() + L"\\"; // another process can win the rename
            // A locked profile must not be hidden by creating an empty replacement.
            LogWarn("Cannot move the development profile. Continuing with %s", WideToUtf8(legacy.wstring()).c_str());
            return legacy.wstring() + L"\\";
        }
        if (old != INVALID_FILE_ATTRIBUTES || GetLastError() == ERROR_FILE_NOT_FOUND)
            CreateDirectoryW(dir.c_str(), nullptr);
        if (ready()) return dir.wstring() + L"\\";
    }
    return GetExecutableDir() + L"\\";
}

std::string FrontendSettings::ToJson() const
{
    Json j = Json::MakeObject();
    j.Set("format", kFormat);
    j.Set("version", kVersion);
    Json g = Json::MakeObject();
    g.Set("preset", preset);
    g.Set("upscaling", upscaling);
    g.Set("vsync", vsync);
    g.Set("fullscreen", fullscreen);
    j.Set("graphics", g);
    Json game = Json::MakeObject();
    game.Set("hud", hud);
    game.Set("camera", camera);
    game.Set("s1_damage", s1Damage);
    if (!cockpit.empty())
    {
        Json views = Json::MakeArray();
        for (const auto& [model, view] : cockpit)
        {
            Json item = Json::MakeObject(), offsets = Json::MakeArray();
            item.Set("model", model);
            for (int step : view.steps) offsets.Push(step);
            item.Set("steps", offsets);
            views.Push(item);
        }
        game.Set("cockpit", views);
    }
    j.Set("game", game);
    Json env = Json::MakeObject();
    env.Set("time_of_day", timeOfDay);
    env.Set("weather", weather);
    env.Set("day_cycle", dayCycle);
    env.Set("s1_day_minutes", s1DayMinutes);
    j.Set("weather_time", env);
    Json as = Json::MakeObject();
    as.Set("steering", steeringAssist);
    as.Set("braking", brakingAssist);
    as.Set("traction", tractionControl);
    as.Set("s1_steering", s1SteeringAssist);
    as.Set("s1_braking", s1BrakingAssist);
    j.Set("assists", as);
    Json ctl = Json::MakeObject();
    ctl.Set("pad_deadzone", double(padDeadzone));
    for (int i = 0; i < DrivingBindings::Count; ++i)
    {
        Json binding = Json::MakeObject();
        binding.Set("key", bindings.keys[i]);
        binding.Set("pad", DrivingBindings::pads[bindings.pad[i]]);
        ctl.Set(DrivingBindings::names[i], binding);
    }
    j.Set("controls", ctl);
    Json au = Json::MakeObject();
    au.Set("enhanced_audio", enhancedAudio);
    au.Set("music", music);
    au.Set("music_volume", musicVolume);
    j.Set("audio", au);
    Json menu = Json::MakeObject();
    menu.Set("backdrop", backdrop);
    menu.Set("backdrop_track", backdropTrack);
    menu.Set("content_index", contentIndex);
    if (!originals.empty()) menu.Set("originals", originals);
    menu.Set("generation_quality", generationQuality);
    j.Set("menu", menu);
    Json last = Json::MakeObject();
    last.Set("game", lastGame);
    for (int k = 0; k < 4; ++k)
    {
        Json s = Json::MakeObject();
        s.Set("track", lastTrack[k]);
        s.Set("car", lastCar[k]);
        last.Set(kSections[k], s);
    }
    last.Set("laps", laps);
    last.Set("opponents", opponents);
    last.Set("time_trial_laps", timeTrialLaps);
    last.Set("ghost", ghost);
    last.Set("route", lastRoute);
    last.Set("host_port", hostPort);
    last.Set("join_address", joinAddress);
    j.Set("last", last);
    return j.Dump(2);
}

bool FrontendSettings::FromJson(const std::string& text)
{
    Json j;
    if (!Json::Parse(text, j) || savefile::CheckJson(j, kFormat, kVersion, true) != savefile::State::Valid) return false;
    Apply(j);
    return true;
}

void FrontendSettings::Apply(const Json& j)
{
    const Json& g = j["graphics"];
    Pick(preset, g["preset"], {"low", "medium", "high", "ultra"});
    Pick(upscaling, g["upscaling"], {"auto", "dlaa", "quality", "balanced", "performance", "ultraperf", "off"});
    PickBool(vsync, g["vsync"]);
    PickBool(fullscreen, g["fullscreen"]);
    const Json& game = j["game"];
    Pick(hud, game["hud"], {"original", "flat", "off"});
    Pick(camera, game["camera"], {"chase", "interior", "trackside", "orbit"});
    PickBool(s1Damage, game["s1_damage"]);
    cockpit.clear();
    for (const auto& item : game["cockpit"].Items())
    {
        const double model = item["model"].Number(-1);
        const Json& offsets = item["steps"];
        if (!(model >= 0 && model <= 65535 && int(model) == model) ||
            !offsets.IsArray() || offsets.Size() != CockpitAdjustment::Count) continue;
        CockpitAdjustment view;
        for (int i = 0; i < CockpitAdjustment::Count; ++i)
        {
            const double n = offsets[i].Number();
            if (n >= -view.limit && n <= view.limit && int(n) == n) view.steps[i] = int(n);
        }
        cockpit[int(model)] = view;
    }
    const Json& env = j["weather_time"];
    Pick(timeOfDay, env["time_of_day"], {"track", "dawn", "morning", "noon", "afternoon", "sunset", "night"});
    Pick(weather, env["weather"], {"track", "clear", "cloudy", "overcast", "rain", "fog", "dynamic"});
    PickBool(dayCycle, env["day_cycle"]);
    // Older profiles wrote day_cycle even though it never controlled the S1 pages.
    const Json& period = env["s1_day_minutes"];
    if (period.IsNumber())
        for (int minutes : s1DayPeriods)
            if (period.Number() == minutes) s1DayMinutes = minutes;
    PickBool(steeringAssist, j["assists"]["steering"]);
    PickBool(brakingAssist, j["assists"]["braking"]);
    PickBool(tractionControl, j["assists"]["traction"]);
    s1SteeringAssist = j["assists"]["s1_steering"].Bool();
    s1BrakingAssist = j["assists"]["s1_braking"].Bool();
    if (j["controls"]["pad_deadzone"].IsNumber())
        padDeadzone = std::clamp(float(j["controls"]["pad_deadzone"].Number()), 0.05f, 0.6f);
    // A swap is one change. Validate the complete mapping before applying any part of it.
    DrivingBindings next;
    for (int i = 0; i < DrivingBindings::Count; ++i)
    {
        const auto& binding = j["controls"][DrivingBindings::names[i]];
        if (!j["controls"].Has(DrivingBindings::names[i])) continue;
        const double key = binding["key"].Number(-1);
        next.keys[i] = key >= 0 && key <= 255 && int(key) == key ? int(key) : -1;
        const auto& pads = DrivingBindings::pads;
        next.pad[i] = int(std::find(std::begin(pads), std::end(pads), binding["pad"].String()) - std::begin(pads));
    }
    bindings = next.Valid() ? next : DrivingBindings{};
    PickBool(enhancedAudio, j["audio"]["enhanced_audio"]);
    // A profile using the retired folder source must not start a different soundtrack.
    if (j["audio"]["music"].String() == "new") music = "off";
    else Pick(music, j["audio"]["music"], {"original", "off"});
    PickInt(musicVolume, j["audio"]["music_volume"], 0, 100);
    Pick(backdrop, j["menu"]["backdrop"], {"track", "static"});
    PickText(backdropTrack, j["menu"]["backdrop_track"], 64);
    PickText(contentIndex, j["menu"]["content_index"], 1024);
    PickText(originals, j["menu"]["originals"], 32768);
    Pick(generationQuality, j["menu"]["generation_quality"], {"realesrgan", "cpu"});
    const Json& last = j["last"];
    Pick(lastGame, last["game"], {"s1", "s2", "rally", "world"});
    for (int k = 0; k < 4; ++k)
    {
        PickText(lastTrack[k], last[kSections[k]]["track"], 64);
        PickText(lastCar[k], last[kSections[k]]["car"], 64);
    }
    PickInt(laps, last["laps"], 1, 50);
    PickInt(opponents, last["opponents"], 0, 9);
    PickInt(timeTrialLaps, last["time_trial_laps"], 1, 50);
    PickBool(ghost, last["ghost"]);
    PickText(lastRoute, last["route"], 64);
    PickInt(hostPort, last["host_port"], 1024, 65535);
    PickText(joinAddress, last["join_address"], 64);
}

bool FrontendSettings::Load(const std::wstring& path)
{
    *this = FrontendSettings();
    Json j;
    if (ReadSettings(path, j) != savefile::State::Valid) return false;
    Apply(j);
    return true;
}

bool FrontendSettings::Save(const std::wstring& path) const
{
    const std::string text = ToJson();
    return savefile::WriteBytes(path, text.data(), text.size(), [&] {
        Json old;
        return ReadSettings(path, old);
    });
}
