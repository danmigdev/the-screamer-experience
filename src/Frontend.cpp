#include "Frontend.h"

#include "ClassicDriving.h"
#include "Common.h"
#include "FrontEndPack.h"
#include "Installation.h"
#include "Json.h"
#include "Records.h"
#include "S1Intro.h"
#include "S1Menu.h"
#include "S1Props.h"
#include "S1Paint.h"
#include "S1Recording.h"
#include "S1Replay.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <random>
#include <sstream>

namespace
{
using Kind = MenuRow::Kind;

MenuRow Button(const std::string& key, const std::string& label, const std::string& hint, bool enabled = true,
               const std::string& value = std::string())
{
    MenuRow r;
    r.kind = Kind::Button;
    r.key = key;
    r.label = label;
    r.hint = hint;
    r.enabled = enabled;
    r.value = value;
    return r;
}

MenuRow Choice(const std::string& key, const std::string& label, const std::vector<std::string>& values, int index,
               const std::string& hint, bool enabled = true)
{
    MenuRow r;
    r.kind = Kind::Choice;
    r.key = key;
    r.label = label;
    r.count = int(values.size());
    r.index = values.empty() ? 0 : std::clamp(index, 0, int(values.size()) - 1);
    r.value = values.empty() ? std::string() : values[size_t(r.index)];
    r.hint = hint;
    r.enabled = enabled;
    return r;
}

MenuRow Info(const std::string& label, const std::string& value = std::string())
{
    MenuRow r;
    r.kind = Kind::Info;
    r.label = label;
    r.value = value;
    r.enabled = false;
    return r;
}

MenuRow Header(const std::string& label)
{
    MenuRow r;
    r.kind = Kind::Header;
    r.label = label;
    r.enabled = false;
    return r;
}

int IndexOf(const std::vector<std::string>& v, const std::string& s)
{
    for (size_t i = 0; i < v.size(); ++i)
        if (v[i] == s) return int(i);
    return 0;
}

std::string Upper(std::string s)
{
    for (char& c : s) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return s;
}

const std::vector<std::string> kVenues = {"stadium", "docks", "bowl", "cross", "merge"};
const std::vector<std::string> kVenueNames = {"OPEN STADIUM", "DOCKYARD", "QUARRY BOWL", "THE CROSSING", "SPLIT RUN"};
const std::vector<std::string> kTimes = {"track", "dawn", "morning", "noon", "afternoon", "sunset", "night"};
const std::vector<std::string> kTimeNames = {"TRACK DEFAULT", "DAWN", "MORNING", "NOON", "AFTERNOON", "SUNSET", "NIGHT"};
const std::vector<std::string> kWeathers = {"track", "clear", "cloudy", "overcast", "rain", "fog", "dynamic"};
const std::vector<std::string> kWeatherNames = {"TRACK DEFAULT", "CLEAR", "CLOUDY", "OVERCAST", "RAIN", "FOG", "CHANGING"};
const std::vector<std::string> kCameras = {"chase", "interior", "trackside", "orbit"};
const std::vector<std::string> kCameraNames = {"CHASE", "INTERIOR", "TRACKSIDE", "ORBIT"};
const std::vector<std::string> kPresets = {"low", "medium", "high", "ultra"};
const std::vector<std::string> kUpscalers = {"auto", "dlaa", "quality", "balanced", "performance", "ultraperf", "off"};
const std::vector<std::string> kUpscalerNames = {"AUTO", "DLAA", "DLSS QUALITY", "DLSS BALANCED", "DLSS PERFORMANCE",
                                                 "DLSS ULTRA PERF.", "OFF (NATIVE)"};
const std::vector<std::string> kHuds = {"original", "flat", "off"};
const std::vector<std::string> kHudNames = {"ORIGINAL 3D", "ORIGINAL FLAT", "OFF"};
const std::vector<std::string> kMusic = {"original", "off"};
const std::vector<std::string> kMusicNames = {"ORIGINAL", "OFF"};
const std::vector<std::string> kOnOff = {"OFF", "ON"};

std::string GameTitle(const std::string& id)
{
    if (id == "s1") return "SCREAMER (1995)";
    if (id == "s2") return "SCREAMER 2 (1996)";
    if (id == "rally") return "SCREAMER RALLY (1997)";
    return "SCREAMER WORLD";
}

std::string GameShort(const std::string& id)
{
    if (id == "s1") return "S1";
    if (id == "s2") return "S2";
    if (id == "rally") return "RALLY";
    return "WORLD";
}

bool StandaloneMode(const std::string& mode)
{
    return mode == "host" || mode == "join" || mode == "online" || mode == "split" || mode == "destruction";
}

// Each standalone choice needs its own S1 field, even when another layout is usable.
bool StandaloneField(const ContentIndex& index, const ContentTrack& track)
{
    if (track.game != "s1" || track.grid < 2) return false;
    // A first match is ambiguous if another section claims the same identity.
    const auto unique = [](const auto& items, const std::string& id) {
        return std::count_if(items.begin(), items.end(), [&](const auto& item) { return item.id == id; }) == 1;
    };
    const auto listed = [&](size_t position, auto member) {
        for (const auto& game : index.games)
        {
            const auto& entries = game.*member;
            if (std::count(entries.begin(), entries.end(), position) != (game.id == "s1" ? 1 : 0)) return false;
        }
        return true;
    };
    if (!unique(index.games, track.game) || !unique(index.tracks, track.id) ||
        !listed(size_t(&track - index.tracks.data()), &ContentGame::tracks)) return false;
    bool hasCar = false;
    for (const auto& set : track.sets)
    {
        // The launch passes only the resolved pack path to the race.
        for (const auto& other : index.tracks)
            if (other.game != track.game)
                for (const auto& foreign : other.sets)
                    if (!_wcsicmp(set.file.c_str(), foreign.file.c_str())) return false;
        for (const auto& id : set.cars)
        {
            const auto* car = index.Car(id);
            if (id.empty() || !car || car->game != "s1" || !unique(index.cars, id) ||
                !listed(size_t(car - index.cars.data()), &ContentGame::cars)) return false;
            hasCar = true;
        }
    }
    return hasCar;
}

std::wstring W(const std::string& s) { return Utf8ToWide(s); }
std::wstring W(int v) { return std::to_wstring(v); }
std::wstring W(float v)
{
    wchar_t buf[32];
    swprintf_s(buf, L"%g", double(v));
    return buf;
}

std::wstring MusicVolumeArg(int percent)
{
    // --music-volume accepts fractions too, so a bare 1 means full volume.
    return percent == 1 ? L"0.01" : W(percent);
}
} // namespace

std::string LaunchRequest::CommandLine() const
{
    std::string s;
    for (const std::wstring& a : args)
    {
        std::string u = WideToUtf8(a);
        if (!s.empty()) s += ' ';
        s += u.find(' ') != std::string::npos ? "\"" + u + "\"" : u;
    }
    return s;
}

// ---- Option mappings --------------------------------------------------------------------------

std::vector<std::wstring> Frontend::GraphicsPresetArgs(const std::string& preset)
{
    if (preset == "low")
        return {L"--no-rt", L"--no-reflections", L"--no-grass", L"--effects-quality", L"low", L"--no-postfx"};
    if (preset == "medium")
        return {L"--no-reflections", L"--no-grass-far", L"--effects-quality", L"medium", L"--motion-blur", L"0"};
    if (preset == "ultra") return {L"--effects-quality", L"high", L"--motion-blur-samples", L"16"};
    return {L"--effects-quality", L"high"}; // high: the engine's defaults
}

std::vector<std::wstring> Frontend::TimeOfDayArgs(const std::string& tod, bool dayCycle)
{
    std::vector<std::wstring> a;
    if (tod == "dawn") a = {L"--sky-run", L"sunrise"};
    else if (tod == "sunset") a = {L"--sky-run", L"sunset"};
    else if (tod == "morning") a = {L"--time-of-day", L"9"};
    else if (tod == "noon") a = {L"--time-of-day", L"12"};
    else if (tod == "afternoon") a = {L"--time-of-day", L"16"};
    else if (tod == "night") a = {L"--time-of-day", L"23"};
    if (dayCycle && tod != "dawn" && tod != "sunset") a.insert(a.end(), {L"--day-cycle", L"72"});
    return a;
}

std::vector<std::wstring> Frontend::S1TimeOfDayArgs(const std::string& tod) const
{
    auto a = TimeOfDayArgs(tod, false);
    if (tod == "track") a = {L"--sky-run", L"track"};
    // Keep the starting sun position, but replace the short profile's clock.
    // Pass zero explicitly to hold even a sunrise or sunset at its first frame.
    a.insert(a.end(), {L"--day-cycle", W(settings_->s1DayMinutes)});
    return a;
}

void Frontend::CommonArgs(std::vector<std::wstring>& a) const
{
    const FrontendSettings& s = *settings_;
    const std::vector<std::wstring> preset = GraphicsPresetArgs(s.preset);
    a.insert(a.end(), preset.begin(), preset.end());
    std::string mode = s.upscaling;
    if (mode == "auto") mode = s.preset == "low" ? "performance" : s.preset == "medium" ? "quality" : s.preset == "ultra" ? "dlaa" : "";
    if (!mode.empty()) a.insert(a.end(), {L"--mode", W(mode)});
    if (!s.vsync) a.push_back(L"--no-vsync");
    if (s.hud == "off") a.push_back(L"--no-hud");
    else if (s.hud == "flat") a.push_back(L"--hud-flat");
    a.insert(a.end(), {L"--camera", s.camera == "trackside" ? L"static" : W(s.camera)});
    a.insert(a.end(), {L"--music", W(s.music)});
    a.insert(a.end(), {L"--music-volume", MusicVolumeArg(s.musicVolume)});
}

// ---- Setup ------------------------------------------------------------------------------------

void Frontend::Init(const ContentIndex* index, FrontendSettings* settings, const std::wstring& settingsPath,
                    const std::wstring& profilePath)
{
    index_ = index ? index : &empty_;
#ifdef TSE_S2_SETUP
    s2Menu_ = InstalledS2MenuProbe(*index_);
#endif
    settings_ = settings;
    settingsPath_ = settingsPath;
    if (recordsFile.empty()) recordsFile = RecordBook::DefaultFile();
    // Screamer 1's own profile: a fresh one when there is none yet (owner decision 5).
    s1ProfilePath_ = profilePath.empty() ? S1Profile::PathFor(settingsPath) : profilePath;
    s1Profile_ = S1Profile();
    if (!s1ProfilePath_.empty() && s1Profile_.Load(s1ProfilePath_))
        LogInfo("Front end: S1 profile %s (next attract on track %d)", WideToUtf8(s1ProfilePath_).c_str(), s1Profile_.attractTrack);
}

void Frontend::Tick(double dt)
{
    age_ += dt;
    if (dt > 0) careerBlink_ = std::fmod(careerBlink_ + dt * s1championship::kHz, 90.0);
    if (!stack_.empty() && Screen() == ScreenId::S1Track && dt > 0.0) s1Track_.Advance(dt); // the slide's input gate
    if (!stack_.empty() && Screen() == ScreenId::S1Name && dt > 0.0) s1Name_.Advance(dt);   // the camera's walk
    if (!stack_.empty() && Screen() == ScreenId::S1Car && dt > 0.0) s1Car_.Advance(dt);     // the car row's gate
    if (!stack_.empty() && Screen() == ScreenId::S1PlayAgain && dt > 0.0)
    {
        // PLAY AGAIN?: the question's clock (its delay, the blink, the way out's fade); once the fade is over the race is
        // left: YES the same race again without LOADING, NO the S1 main page.
        s1Again_.Advance(dt);
        if (s1Again_.Left() && !s1AgainDone_)
        {
            s1AgainDone_ = true;
            if (!InChampionship()) EnterS1Result();
            if (s1Again_.Chosen() == S1PlayAgain::Choice::Yes && launched_.kind == "s1attack")
            {
                // TIME ATTACK (increment 7a, measured): the same run again without LOADING; when the run just ended was kept
                // as the ghost, against it (its file), from the other of the last two grid places, the BEST LAP clock at its
                // time; otherwise against the same ghost as before (or none), from the same place.
                launch_ = S1RaceAgain(launched_);
                if (s1AttackKept_)
                {
                    std::wstring out, line;
                    for (size_t i = 0; i + 1 < launched_.args.size(); ++i)
                    {
                        if (launched_.args[i] == L"--s1-attack-out") out = launched_.args[i + 1];
                        if (launched_.args[i] == L"--grid-line") line = launched_.args[i + 1];
                    }
                    const int slot = line.empty() ? s1attack::kFirstSlot : _wtoi(line.c_str());
                    SetArg(launch_.args, L"--s1-attack-ghost", out);
                    SetArg(launch_.args, L"--grid-line", W(slot == s1attack::kSecondSlot ? s1attack::kFirstSlot : s1attack::kSecondSlot));
                    SetArg(launch_.args, L"--s1-best-lap", std::to_wstring(s1Result_.total));
                }
                LogInfo("[s1] PLAY AGAIN? YES: the same run again, no LOADING (%s)",
                        s1AttackKept_ ? "against the run just kept" : "against the same ghost as before, if any");
                Command(FrontendCommand::Kind::Launch);
            }
            else if (s1Again_.Chosen() == S1PlayAgain::Choice::Yes)
            {
                launch_ = S1RaceAgain(launched_);
                // Only a normal race carries its best lap into the next start. Both prop modes keep zero.
                if (!launched_.IsS1Special())
                    SetArg(launch_.args, L"--s1-best-lap", std::to_wstring(S1NextLapToBeat(s1Result_)));
                LogInfo("[s1] PLAY AGAIN? YES: the same race again, no LOADING");
                Command(FrontendCommand::Kind::Launch);
            }
            else
            {
                LogInfo("[s1] PLAY AGAIN? NO: back to %s", InChampionship() ? "the championship" : "the S1 main page");
                Command(FrontendCommand::Kind::QuitToMenu);
            }
        }
        return;
    }
    if (stack_.empty() || !IsS1Page(Screen()) || dt <= 0.0) return;
    if (s1Leave_ >= 0.0)
    {
        s1Leave_ += dt;
        if (s1Leave_ >= s1menu::kFadeOut && !s1Launched_)
        {
            s1Launched_ = true;
            if (s1LeaveTo_.empty())
            {
                LogInfo("[s1] main page idle for %.1f s: back to the attract race", s1Idle_);
                LaunchS1Attract();
            }
            else if (s1LeaveTo_ == "records")
            {
                // VIEW RECORDS (increment 5b): the pages are left (the camera pulled back, the picture black), the track's
                // records screen fades in (S1RecordsLevel) on its first total.
                s1RecordRow_ = 0;
                s1RecordsLine_.clear();
                CheckS1Replays(s1RecordsTrack_, false); // a kept replay that cannot be read loses its R (increment 6)
                Push(ScreenId::S1Records);
            }
            else
            {
                // Keep the launching page on the stack so backing out of the name ring returns to its selected line.
                fromS1Main_ = true;
                s1Game_ = s1LeaveTo_;
                Push(ScreenId::S1Name);
            }
        }
        return;
    }
    if (Screen() != ScreenId::S1Main) return; // only the main page returns to the attract race
    s1Idle_ += dt;
    if (s1Idle_ >= s1intro::kMenuFadeIn + s1menu::kIdleReturn) s1Leave_ = 0.0;
}

float Frontend::S1RecordsLevel() const
{
    if (Screen() != ScreenId::S1Records) return 1.0f;
    return float(std::clamp(age_ / s1recview::kFadeIn, 0.0, 1.0));
}

float Frontend::S1PageLevel() const
{
    if (stack_.empty() || !IsS1Page(Screen()) || s1Leave_ < 0.0) return 1.0f;
    return float(std::max(0.0, 1.0 - s1Leave_ / s1menu::kFadeOut));
}

bool Frontend::NeedsSetup() const
{
    const ContentGame* game = index_->Game("s1");
    return !game || std::none_of(game->tracks.begin(), game->tracks.end(), [this](size_t k) {
        const auto& track = index_->tracks[k];
        // A reverse layout alone cannot boot the original's attract rotation. Keep older unnumbered sets usable.
        return track.game == "s1" && !track.sets.empty() && S1TrackNumber(track) <= S1Profile::kTracks;
    });
}

void Frontend::SaveSetup(AutoInstall request)
{
    using Phase = SetupReport::Phase;
    autoInstall_ = AutoInstall::None;
    setupOptions_ = false;
    failedInstall_ = AutoInstall::None;
    // Remember the folder, never permission to install or replace content.
    FrontendSettings next = *settings_;
    next.originals = setup_.source.u8string();
    if (settingsPath_.empty() || !next.Save(settingsPath_))
    {
        setup_.phase = Phase::SaveFailed;
        return;
    }
    settings_->originals = next.originals;
    setup_.changingSource = false;
    if (request == AutoInstall::None) setup_.phase = Phase::Saved;
    else
    {
        autoInstall_ = request;
        setup_.BeginDownload(Phase::PythonDownload);
    }
}

std::string Frontend::SetupAdvice() const
{
    using Phase = SetupReport::Phase;
    if (setup_.Busy() || !setup_.cdError.empty()) return setup_.Advice();
    if (setup_.phase == Phase::Confirm && autoInstall_ != AutoInstall::None)
        return setup_.existing ? "Install a new version and keep the previous one for rollback?"
                               : "Install from this folder instead of the saved copy?";
    if (setupOptions_ && setup_.phase == Phase::Result)
        return "Choose a different source, music disc or installation method.";
    if (setup_.CanRequestInstall())
        return SetupCpu() ? "Setup will prepare textures on the CPU and start the game."
                           : "Setup will prepare HD textures on your NVIDIA GPU and start the game.";
    if (setup_.CanPickAndInstall() && setup_.source.empty())
        return "Choose the folder with DATA and GFX. Setup will check it, install and start the game.";
    return setup_.Advice();
}

void Frontend::SetSetup(const SetupReport& report)
{
    using Phase = SetupReport::Phase;
    const Phase before = setup_.phase;
    const bool cancelled = setup_.cancelDownload;
    const bool picked = setup_.pickingCd;
    // Only the next expected step may consume a one-shot install request.
    const AutoInstall request = autoInstall_;
    autoInstall_ = AutoInstall::None;
    if (!picked)
    {
        failedInstall_ = AutoInstall::None;
        setupOptions_ = false;
    }
    setup_ = report;
    setup_.changingSource = !settings_->originals.empty() && settings_->originals != setup_.source.u8string();
    if (Screen() == ScreenId::FirstRun) stack_.back().focus = 0;
    if (Screen() == ScreenId::FirstRun && before == Phase::Browse &&
        request != AutoInstall::None && setup_.CanRequestInstall() &&
        !setup_.NeedsConfirmation())
    {
        SaveSetup(request);
        return;
    }
    if (cancelled)
    {
        // Esc may arrive after the final progress callback.
        setup_.cancelDownload = false;
        setup_.phase = request != AutoInstall::None ? Phase::Result :
                       before == Phase::UpscalerDownload ? Phase::PythonReady : Phase::Saved;
        return;
    }
    if (!picked && (report.phase == Phase::PythonFailed || report.phase == Phase::UpscalerFailed))
        failedInstall_ = request;
    const bool advance = request != AutoInstall::None &&
        ((before == Phase::PythonDownload && report.phase == Phase::PythonReady) ||
         (before == Phase::UpscalerDownload && report.phase == Phase::UpscalerReady));
    if (advance && report.phase == Phase::PythonReady)
    {
        if (request == AutoInstall::RealEsrgan)
        {
            autoInstall_ = request;
            setup_.BeginDownload(Phase::UpscalerDownload);
            return;
        }
        setup_.phase = Phase::CpuReady;
    }
    if (!picked && setup_.CanGenerate())
    {
        FrontendSettings next = *settings_;
        next.generationQuality = setup_.phase == Phase::CpuReady ? "cpu" : "realesrgan";
        if (!settingsPath_.empty() && next.Save(settingsPath_))
        {
            settings_->generationQuality = next.generationQuality;
            if (advance) Command(FrontendCommand::Kind::Generate, "auto");
        }
        else setup_.phase = Phase::QualitySaveFailed;
    }
}

void Frontend::EnterMenu(bool firstRun)
{
    s1TypedWords_.Reset();
    inRace_ = false;
    stack_.clear();
    commands_.clear();
    sounds_.clear();
    Push(ScreenId::Title);
    if (firstRun && launched_.kind.empty() && NeedsSetup())
    {
        Push(ScreenId::FirstRun);
        return;
    }
    if (s1Exit_) // ESC on Screamer 1's main page: back at the selector, on SCREAMER
    {
        s1Exit_ = false;
        fromS1Main_ = false;
        const std::vector<MenuRow> rows = Rows();
        for (size_t i = 0; i < rows.size(); ++i)
            if (rows[i].key == "s1") stack_.back().focus = int(i);
        launched_ = LaunchRequest();
        return;
    }
    if (launched_.kind == "s1intro") // the intro is over (or skipped): the main page, on its first item
    {
        Push(ScreenId::S1Main);
        launched_ = LaunchRequest();
        return;
    }
    // After a kept replay of VIEW RECORDS (increment 6, measured): its track's records screen again, fading in, on the row
    // that was played (under it the list, OPTIONS and the main page, as when it was opened).
    if (launched_.kind == "s1replay" && fromS1Main_)
    {
        const int track = std::clamp(launched_.s1Track, 1, S1Profile::kTracks);
        auto focusKey = [&](const std::string& key) {
            const std::vector<MenuRow> rows = Rows();
            for (size_t i = 0; i < rows.size(); ++i)
                if (rows[i].key == key) stack_.back().focus = int(i);
        };
        Push(ScreenId::S1Main);
        focusKey("options");
        Push(ScreenId::S1Options);
        focusKey("records");
        Push(ScreenId::S1RecordsList);
        focusKey("track" + std::to_string(track));
        s1RecordsTrack_ = track;
        s1RecordsLine_.clear();
        CheckS1Replays(track, false);
        Push(ScreenId::S1Records);
        stack_.back().focus = s1RecordRow_;
        sounds_.clear();
        launched_ = LaunchRequest();
        return;
    }
    if (launched_.kind == "s1championship")
    {
        Push(ScreenId::S1Main);
        ReturnFromCareer();
        sounds_.clear();
        launched_ = {};
        return;
    }
    // Declining a retry returns to the main page with the parent of the chosen mode selected.
    if (launched_.s1Track > 0 && fromS1Main_)
    {
        Push(ScreenId::S1Main);
        if (launched_.IsS1Special())
        {
            const std::vector<MenuRow> rows = Rows();
            for (size_t i = 0; i < rows.size(); ++i)
                if (rows[i].key == "special") stack_.back().focus = int(i);
        }
        launched_ = LaunchRequest();
        return;
    }
    // Back where the last race was started from: the game (or World) and its setup screen.
    if (!launched_.kind.empty() && launched_.kind != "backdrop")
    {
        const std::string sec = draft_.section;
        if (draft_.mode == "host" || draft_.mode == "join" || draft_.mode == "online" || draft_.mode == "split")
        {
            Push(ScreenId::Multiplayer);
        }
        else if (sec == "world") Push(ScreenId::World);
        else if (sec == "s1" && fromS1Main_) Push(ScreenId::S1Main);
        else if (draft_.mode != "destruction") Push(ScreenId::Game);
        if (launched_.kind == "worldtour") Push(ScreenId::WorldTour);
        else Push(ScreenId::RaceSetup);
        sounds_.clear(); // the S1 page under the setup screen does not open: no sound
        stack_.back().focus = 0;
        // Focus the start row.
        const std::vector<MenuRow> rows = Rows();
        for (size_t i = 0; i < rows.size(); ++i)
            if (rows[i].key == "start") stack_.back().focus = int(i);
    }
    launched_ = LaunchRequest();
}

void Frontend::EnterRace(const LaunchRequest& launched)
{
    launched_ = launched;
    forcedRace_ = false;
    inRace_ = true;
    pauseCamera_.clear();
    SetCockpit(-1, 0);
    stack_.clear();
    commands_.clear();
    s1Again_ = S1PlayAgain();
    s1AgainDone_ = false;
    s1Result_ = S1RaceResult(); // the race's result: main.cpp keeps it up to date (increment 5b)
    s1RaceReplay_.clear();      // its replay: main.cpp names it once written (increment 6)
    s1ReplayLeave_ = false;
    s1AttackKept_ = false;      // a TIME ATTACK run: main.cpp says when it is kept as the ghost (increment 7a)
    if (launched.s1Track > 0)
    {
        // All S1 races launched from car selection return to the original pages.
        fromS1Main_ = true;
        draft_.section = "s1";
    }
}

void Frontend::OpenPause()
{
    if (!inRace_ || !stack_.empty()) return;
    Push(ScreenId::Pause);
}

bool Frontend::CanGoBack() const
{
    if (!Active() || S1Leaving()) return false;
    switch (Screen())
    {
    case ScreenId::Title:
    case ScreenId::Loading:
    case ScreenId::S1Loading: return false;
    case ScreenId::FirstRun: return setup_.Downloading() || !setup_.Busy();
    case ScreenId::S1PlayAgain: return s1Again_.Asked() && !s1Again_.Leaving();
    case ScreenId::S1Career:
        return careerPage_ == s1championship::Page::Welcome || careerPage_ == s1championship::Page::Next;
    default: return true;
    }
}

void Frontend::OpenS1PlayAgain()
{
    if (!S1Race() || (!stack_.empty() && Screen() == ScreenId::S1PlayAgain)) return;
    stack_.clear();
    s1Again_ = S1PlayAgain();
    s1Again_.Open();
    s1AgainDone_ = false;
    Push(ScreenId::S1PlayAgain);
    LogInfo("[s1] PLAY AGAIN?: the race stops; the question in %.2f s", s1race::kAskDelay);
}

const std::vector<std::string>& Frontend::S1GameText() const
{
    if (!s1GameTextLoaded_)
    {
        s1GameTextLoaded_ = true;
        FrontEndPack pack;
        std::string err;
        if (!index_->frontEnd.empty() && pack.Load(index_->frontEnd, &err)) s1GameText_ = pack.TextLines("GAME.TXT");
        else LogWarn("Front end: no S1 game texts (%s)", err.c_str());
    }
    return s1GameText_;
}

LaunchRequest Frontend::S1RaceAgain(const LaunchRequest& race)
{
    LaunchRequest r = race;
    if (std::find(r.args.begin(), r.args.end(), std::wstring(L"--s1-race-again")) == r.args.end())
        r.args.push_back(L"--s1-race-again");
    return r;
}

std::vector<MenuRow> Frontend::S1PlayAgainRows() const
{
    // The two answers (the user's GAME.TXT words; without the pack neutral stand-ins, as S1Word): the measured keys only.
    const std::vector<std::string>& t = S1GameText();
    auto word = [&](size_t i) { return i < t.size() && !t[i].empty() ? t[i] : "ITEM " + std::to_string(i + 1); };
    return {Button("yes", word(s1race::kYes), "The same race again"), Button("no", word(s1race::kNo), "Back to the menu")};
}

void Frontend::ShowResults(const RaceResultsView& results)
{
    results_ = results;
    stack_.clear();
    Push(ScreenId::Results);
}

void Frontend::ShowLoading(const std::string& what)
{
    loading_ = what;
    // CAR SELECTION's race: the original's LOADING picture (the menu scene draws it; measured: no fade into it).
    const bool s1 = !stack_.empty() && (Screen() == ScreenId::S1Car || Screen() == ScreenId::S1Records) && launch_.s1Track > 0;
    stack_.clear();
    Push(s1 ? ScreenId::S1Loading : ScreenId::Loading);
}

void Frontend::Push(ScreenId id, const std::string& picker)
{
#ifdef TSE_S2_SETUP
    if (id == ScreenId::Title && s2Menu_) s2Menu_(S2MenuQuery::Enter);
#endif
    if (id == ScreenId::FirstRun)
    {
        setup_ = SetupReport(); // recheck on every visit
        autoInstall_ = AutoInstall::None;
        failedInstall_ = AutoInstall::None;
        setupOptions_ = false;
    }
    Frame f;
    f.id = id;
    f.picker = picker;
    f.returnAge = age_;
    stack_.push_back(f);
    age_ = 0.0;
    s1Idle_ = 0.0; // the S1 main page's idle clock restarts whenever a screen opens or closes
    s1Leave_ = -1.0;
    s1LeaveTo_.clear();
    s1Launched_ = false;
    s1NetworkNotFound_ = false;
    if (IsS1Page(id))
    {
        ++s1Entries_;
        Sound(S1Sfx::Page); // measured: every page that opens sounds MENU1
    }
    if (id == ScreenId::S1Special)
    {
        s1PropSupport_ = {};
        stack_.back().focus = s1SpecialFocus_;
    }
    if (id == ScreenId::S1Options) difficultyLabel_ = -1;
    if (id == ScreenId::S1Champ) stack_.back().focus = careerFocus_;
    if (id == ScreenId::S1Attack) stack_.back().focus = s1AttackFocus_;
    if (id == ScreenId::S1Name)
    {
        // ENTER YOUR NAME: the profile's name, its first letter, the ring on that letter.
        s1Name_.Open(s1Profile_.name);
        stack_.back().focus = s1Name_.position;
    }
    if (id == ScreenId::S1Track) stack_.back().focus = s1Track_.index;
    if (id == ScreenId::S1Car) stack_.back().focus = s1Car_.index;
    FixFocus();
}

void Frontend::Pop()
{
#ifdef TSE_S2_SETUP
    if (s2Menu_ && stack_.size() > 1 && stack_[stack_.size() - 2].id == ScreenId::Title)
        s2Menu_(S2MenuQuery::Enter);
#endif
    const ScreenId from = Screen();
    if (from == ScreenId::Options)
    {
        // A temporary settings screen must not restart the name ring, reset a row,
        // consume an unlock notice or replay an opening sound on return.
        age_ = stack_.back().returnAge;
        stack_.pop_back();
        if (stack_.empty() && inRace_) Command(FrontendCommand::Kind::Resume);
        return;
    }
    if (from == ScreenId::S1Track) showTrackNotice_ = false;
    if (from == ScreenId::S1Champ) careerFocus_ = Focus();
    if (from == ScreenId::S1Special) s1SpecialFocus_ = Focus();
    if (!stack_.empty()) stack_.pop_back();
    age_ = 0.0;
    s1Idle_ = 0.0;
    s1Leave_ = -1.0;
    s1LeaveTo_.clear();
    s1Launched_ = false;
    s1NetworkNotFound_ = false;
    if (!stack_.empty() && IsS1Page(Screen()))
    {
        ++s1Entries_;
        Sound(S1Sfx::Page); // measured: ESC back to a page sounds as a page that opens
    }
    if (!stack_.empty() && Screen() == ScreenId::S1Name && from == ScreenId::S1Track)
    {
        // Back from the track row: the ring again, on the name's first letter.
        s1Name_.Open(s1Name_.name);
        stack_.back().focus = s1Name_.position;
    }
    if (!stack_.empty() && Screen() == ScreenId::S1Track)
    {
        // A grant can arrive on the car page. Consume the notice only on return.
        OpenS1Track(s1Track_.Track());
        stack_.back().focus = s1Track_.index;
    }
    FixFocus();
}

S1Sfx Frontend::TakeSound()
{
    if (sounds_.empty()) return S1Sfx::None;
    const S1Sfx s = sounds_.front();
    sounds_.erase(sounds_.begin());
    return s;
}

void Frontend::SetArg(std::vector<std::wstring>& a, const std::wstring& name, const std::wstring& value)
{
    for (size_t i = 0; i + 1 < a.size(); ++i)
        if (a[i] == name)
        {
            a[i + 1] = value;
            return;
        }
    a.insert(a.end(), {name, value});
}

void Frontend::SetArgs(std::vector<std::wstring>& a, const std::vector<std::wstring>& pairs)
{
    for (size_t i = 0; i + 1 < pairs.size(); i += 2) SetArg(a, pairs[i], pairs[i + 1]);
}

// Screamer 1's OPTIONS on a session started from its pages (S1-072 increment 3b). DIFFICULTY: the classic race's
// difficulty file (A / B / C: the checkpoint clock's bonus, the opponents' pace); DETAIL: LOW and MID draw to the
// original's measured depth (s1detail), HI the engine's full drawing (no argument: the default race as before); MUSIC
// OFF: the session's music silent (measured on the original: the option does not stop a song already playing, so it
// applies from the next session on). Laps: BuildLaunch (NORMAL GAME's quick race only).
std::vector<std::wstring> Frontend::S1SessionArgs(bool race) const
{
    std::vector<std::wstring> a;
    if (!S1Original()) return a;
    const S1Profile& p = s1Profile_;
    // LOW and MID have the same depth but only MID shows the moving models.
    if (p.detail != 2) a.insert(a.end(), {L"--s1-detail", std::to_wstring(p.detail)});
    if (race)
    {
        a.insert(a.end(), {L"--difficulty", W(std::string(1, s1difficulty::File(p.difficulty)))});
        SetArgs(a, S1TimeOfDayArgs(settings_->timeOfDay));
        const float view = s1detail::ViewDistance(p.detail);
        if (view > 0.0f) a.insert(a.end(), {L"--view-distance", W(view)});
    }
    if (!p.music) a.insert(a.end(), {L"--music", L"off"});
    return a;
}

void Frontend::ApplyS1RaceSettings(std::vector<std::wstring>& args, bool fromPages) const
{
    if (fromPages) SetArgs(args, S1SessionArgs(true));
    // These are switches without values. Keep them out of the name/value pairs used by SetArgs.
    if (!settings_->s1Damage) args.insert(args.end(), {L"--no-damage", L"--no-env-damage"});
}

void Frontend::Command(FrontendCommand::Kind k, const std::string& value)
{
    FrontendCommand c;
    c.kind = k;
    c.value = value;
    commands_.push_back(c);
}

FrontendCommand Frontend::TakeCommand()
{
    if (commands_.empty()) return FrontendCommand();
    FrontendCommand c = commands_.front();
    commands_.erase(commands_.begin());
    return c;
}

void Frontend::FixFocus()
{
    if (stack_.empty()) return;
    const std::vector<MenuRow> rows = Rows();
    int& f = stack_.back().focus;
    if (rows.empty())
    {
        f = 0;
        return;
    }
    f = std::clamp(f, 0, int(rows.size()) - 1);
    if (rows[size_t(f)].Selectable()) return;
    for (size_t i = 0; i < rows.size(); ++i)
        if (rows[(size_t(f) + i) % rows.size()].Selectable())
        {
            f = int((size_t(f) + i) % rows.size());
            return;
        }
}

void Frontend::MoveFocus(int d)
{
    if (stack_.empty()) return;
    const std::vector<MenuRow> rows = Rows();
    const int n = int(rows.size());
    int& f = stack_.back().focus;
    const bool wrap = !IsS1Page(Screen()); // the original's lists stop at their ends (measured: MAIN and OPTIONS)
    for (int i = 1; i <= n; ++i)
    {
        if (!wrap && (f + d * i < 0 || f + d * i >= n)) return;
        const int k = ((f + d * i) % n + n) % n;
        if (rows[size_t(k)].Selectable())
        {
            f = k;
            return;
        }
    }
}

std::vector<int> Frontend::DraftTracks() const
{
    std::vector<int> out;
    const bool standalone = StandaloneMode(draft_.mode);
    for (size_t k = 0; k < index_->tracks.size(); ++k)
    {
        const auto& track = index_->tracks[k];
        if (standalone && !StandaloneField(*index_, track)) continue;
        if (draft_.section == "world" || track.game == draft_.section) out.push_back(int(k));
    }
    return out;
}

std::vector<std::string> Frontend::DraftCars() const
{
    // The track's own cars (every .scrm of it): mixing cars across games needs the cars of
    // another game loaded into the track, a later step (docs/plans/<date>_frontend.md).
    const ContentTrack* t = DraftTrack();
    return t ? t->AllCars() : std::vector<std::string>();
}

const ContentTrack* Frontend::DraftTrack() const
{
    return draft_.track >= 0 && size_t(draft_.track) < index_->tracks.size() ? &index_->tracks[size_t(draft_.track)] : nullptr;
}

const ContentCar* Frontend::DraftCar() const { return index_->Car(draft_.car); }

const ContentRoute* Frontend::DraftRoute() const
{
    return draft_.route >= 0 && size_t(draft_.route) < index_->routes.size() ? &index_->routes[size_t(draft_.route)] : nullptr;
}

std::string Frontend::VenueName() const { return kVenueNames[size_t(draft_.venue)]; }

int Frontend::MaxOpponents() const
{
    const ContentTrack* t = DraftTrack();
    return t ? std::max(0, std::min(t->grid, 10) - 1) : 0;
}

std::string Frontend::RecordText() const
{
    const ContentTrack* t = DraftTrack();
    size_t set = 0;
    int model = 0;
    if (!t || !t->FindCar(draft_.car, set, model)) return std::string();
    RecordBook book;
    if (!book.Load(recordsFile)) return std::string();
    const LapRecord* r = book.Find(RecordBook::Key(t->sets[set].file, model));
    if (!r || r->bestLap <= 0.0f) return "NO RECORD YET";
    return FormatLapTime(r->bestLap) + (r->ghost.empty() ? "" : "  (GHOST)");
}

void Frontend::StartDraft(const std::string& section, const std::string& mode)
{
    const FrontendSettings& s = *settings_;
    draft_.section = section;
    draft_.mode = mode;
    const int sec = SettingsSection(section);
    const std::vector<int> tracks = DraftTracks();
    draft_.track = tracks.empty() ? -1 : tracks[0];
    const int last = index_->TrackIndex(s.lastTrack[sec]);
    if (last >= 0 && std::find(tracks.begin(), tracks.end(), last) != tracks.end()) draft_.track = last;
    const std::vector<std::string> cars = DraftCars();
    draft_.car = cars.empty() ? std::string() : cars[0];
    if (std::find(cars.begin(), cars.end(), s.lastCar[sec]) != cars.end()) draft_.car = s.lastCar[sec];
    draft_.laps = mode == "timetrial" ? s.timeTrialLaps : s.laps;
    // NORMAL GAME's stand-in (the quick race started from the S1 pages): the S1 OPTIONS' LAP NUMBER.
    if (FromS1Pages() && mode == "quick") draft_.laps = s1Profile_.laps;
    draft_.opponents = std::clamp(s.opponents, 0, MaxOpponents());
    draft_.timeOfDay = s.timeOfDay;
    draft_.weather = s.weather;
    draft_.ghost = s.ghost;
    draft_.port = s.hostPort;
    draft_.address = mode == "online" ? lobbyAddress_ : s.joinAddress;
    draft_.route = 0;
    for (size_t k = 0; k < index_->routes.size(); ++k)
        if (index_->routes[k].id == s.lastRoute) draft_.route = int(k);
}

void Frontend::SaveDraft()
{
    FrontendSettings& s = *settings_;
    const int sec = SettingsSection(draft_.section);
    if (const ContentTrack* t = DraftTrack()) s.lastTrack[sec] = t->id;
    s.lastCar[sec] = draft_.car;
    if (draft_.section != "world") s.lastGame = draft_.section;
    if (draft_.mode == "timetrial") s.timeTrialLaps = draft_.laps;
    else if (!(FromS1Pages() && draft_.mode == "quick")) s.laps = draft_.laps; // the S1 laps are the S1 OPTIONS' own
    if (draft_.mode == "quick") s.opponents = draft_.opponents;
    s.ghost = draft_.ghost;
    s.hostPort = draft_.port;
    if (draft_.mode == "online") lobbyAddress_ = draft_.address;
    else s.joinAddress = draft_.address;
    if (const ContentRoute* r = DraftRoute()) s.lastRoute = r->id;
    SaveSettings();
}

void Frontend::SaveSettings()
{
    if (!settingsPath_.empty()) settings_->Save(settingsPath_);
}

// ---- Launch requests --------------------------------------------------------------------------

bool Frontend::RerollDestructionTime(LaunchRequest& req)
{
    if (req.kind != "destruction" || !req.randomDestructionTime) return false;
    // Skip TRACK DEFAULT and the last lighting used, without touching the driving seed.
    std::random_device rng;
    const int count = int(kTimes.size()) - 1;
    int pick = std::uniform_int_distribution<int>(1, count - (lastDestructionTime_ != 0))(rng);
    if (lastDestructionTime_ && pick >= lastDestructionTime_) ++pick;
    lastDestructionTime_ = pick;
    // Dawn and sunset use a sky profile instead of a clock hour.
    auto& a = req.args;
    const auto old = std::find_if(a.begin(), a.end(), [](const auto& key) {
        return key == L"--time-of-day" || key == L"--sky-run";
    });
    if (old != a.end() && old + 1 != a.end()) a.erase(old, old + 2);
    const auto tod = TimeOfDayArgs(kTimes[size_t(pick)], false);
    a.insert(a.end(), tod.begin(), tod.end());
    return true;
}

LaunchRequest Frontend::BuildLaunch()
{
    LaunchRequest r;
    const ContentTrack* t = DraftTrack();
    if (!t) return r;
    size_t set = 0;
    int model = 0;
    const bool found = t->FindCar(draft_.car, set, model);
    // The chosen file can change after the index loads. Check it at Start before saving the draft.
    if (StandaloneMode(draft_.mode) &&
        (!found || !StandaloneField(*index_, *t) || !StandaloneTrackAllowed(t->sets[set].file))) return {};
    if (!found)
    {
        set = 0;
        model = 0;
    }
    std::vector<std::wstring>& a = r.args;
    a = {L"--track", t->sets[set].file};
    if (model != 0) a.insert(a.end(), {L"--player-car", W(model)});
    if (draft_.mode == "destruction")
    {
        if (draft_.opponents < 1 || draft_.opponents > MaxOpponents()) return {};
        a.insert(a.end(), {L"--destruction", W(kVenues[size_t(draft_.venue)]), L"--opponents", W(draft_.opponents)});
        if (draft_.venue >= 3)
            a.insert(a.end(), {L"--circuit-rule", draft_.qualify ? L"qualify" : L"penalty", L"--laps", W(draft_.laps)});
        else if (draft_.playoff) a.push_back(L"--playoffs");
        CommonArgs(a);
        r.kind = draft_.mode;
        r.randomDestructionTime = draft_.timeOfDay == "random";
        if (!RerollDestructionTime(r))
        {
            lastDestructionTime_ = IndexOf(kTimes, draft_.timeOfDay);
            const auto tod = TimeOfDayArgs(draft_.timeOfDay, false);
            a.insert(a.end(), tod.begin(), tod.end());
        }
        r.carId = draft_.car;
        r.summary = "DESTRUCTION   /   " + VenueName() + "   /   " + std::to_string(draft_.opponents + 1) + " DRIVERS";
        return r;
    }
    if (draft_.mode == "quick") a.push_back(L"--player");
    else if (draft_.mode == "timetrial") a.insert(a.end(), {L"--time-trial", L"--ghost", draft_.ghost ? L"on" : L"off"});
    else if (draft_.mode == "host") a.insert(a.end(), {L"--host", W(draft_.port)});
    else if (draft_.mode == "join") a.insert(a.end(), {L"--join", W(draft_.address)});
    else if (draft_.mode == "online") a.insert(a.end(), {L"--match", W(draft_.address)});
    else if (draft_.mode == "split") a.push_back(L"--split-screen");
    const bool s1Pages = FromS1Pages() && (draft_.mode == "quick" || draft_.mode == "timetrial");
    const int laps = s1Pages && draft_.mode == "quick" ? s1Profile_.laps : draft_.laps;
    a.insert(a.end(), {L"--laps", W(laps)});
    // The content's classic S1 driving data (installed index): S1 races drive the classic model.
    // All network peers use the same arcade driving model.
    if (!t->sets[set].drivingData.empty() && (draft_.mode == "quick" || draft_.mode == "timetrial"))
        a.insert(a.end(), {L"--driving-data", t->sets[set].drivingData});
    // Opponents: the AI cars of a quick race; none in a time trial. A network race keeps the
    // whole grid (the AI drives the free cars; every peer must have the same cars).
    if (draft_.mode == "quick") a.insert(a.end(), {L"--opponents", W(draft_.opponents)});
    else if (draft_.mode == "timetrial") a.insert(a.end(), {L"--opponents", L"0"});
    CommonArgs(a);
    const bool localS1 = draft_.section == "s1" && (draft_.mode == "quick" || draft_.mode == "timetrial");
    if (!s1Pages)
    {
        const auto tod = localS1 ? S1TimeOfDayArgs(draft_.timeOfDay) : TimeOfDayArgs(draft_.timeOfDay, settings_->dayCycle);
        a.insert(a.end(), tod.begin(), tod.end());
    }
    if (draft_.weather != "track") a.insert(a.end(), {L"--weather", W(draft_.weather)});
    if (t->game == "s1" && (draft_.mode == "quick" || draft_.mode == "timetrial"))
        ApplyS1RaceSettings(a, s1Pages);
    r.kind = draft_.mode;
    r.trackId = t->id;
    r.carId = draft_.car;
    const ContentCar* car = index_->Car(draft_.car);
    const char* modeName = draft_.mode == "timetrial" ? "TIME TRIAL" : draft_.mode == "host" ? "HOSTING" : draft_.mode == "join" ? "JOINING"
                         : draft_.mode == "online" ? "MATCHMAKING" : draft_.mode == "split" ? "SPLIT SCREEN" : "QUICK RACE";
    r.summary = std::string(modeName) + "  " + GameShort(t->game) + " " + t->title + "  " + (car ? car->title : std::string("CAR")) +
                "  " + std::to_string(laps) + (laps == 1 ? " LAP" : " LAPS");
    return r;
}

LaunchRequest Frontend::BuildWorldTour() const
{
    LaunchRequest r;
    const ContentRoute* route = DraftRoute();
    if (!route) return r;
    r.args = {L"--course", route->course, L"--course-player"};
    CommonArgs(r.args);
    const std::vector<std::wstring> tod = TimeOfDayArgs(draft_.timeOfDay, settings_->dayCycle);
    r.args.insert(r.args.end(), tod.begin(), tod.end());
    if (draft_.weather != "track") r.args.insert(r.args.end(), {L"--weather", W(draft_.weather)});
    r.kind = "worldtour";
    r.routeId = route->id;
    r.summary = "WORLD TOUR  " + Upper(route->title) + "  " + std::to_string(route->stages) + " STAGES";
    return r;
}

// Screamer 1's intro over the attract race of track t (the rotation's: LaunchS1Attract). The race has no player,
// the track's own sky and weather, no HUD; the quality preset's effects; the title song (CD track 2). The original's
// attract cameras film it (src/S1Attract.h) when the content has the track's camera posts (--s1-cameras); content
// generated before them keeps increment 1's stand-in, the classic chase view of the last car on the grid. main.cpp
// runs it with --s1-intro (src/S1Intro.h).
LaunchRequest Frontend::BuildS1Intro(const ContentTrack& track) const
{
    LaunchRequest r;
    const ContentTrack* t = &track;
    if (t->sets.empty()) return r;
    const FrontendSettings& s = *settings_;
    r.args = {L"--track", t->sets[0].file, L"--s1-intro", L"--no-hud"};
    if (!t->sets[0].cameras.empty()) r.args.insert(r.args.end(), {L"--camera", L"static", L"--s1-cameras", t->sets[0].cameras});
    else r.args.insert(r.args.end(), {L"--camera", L"chase", L"--follow", L"9"});
    const std::vector<std::wstring> preset = GraphicsPresetArgs(s.preset);
    r.args.insert(r.args.end(), preset.begin(), preset.end());
    std::string mode = s.upscaling;
    if (mode == "auto") mode = s.preset == "low" ? "performance" : s.preset == "medium" ? "quality" : s.preset == "ultra" ? "dlaa" : "";
    if (!mode.empty()) r.args.insert(r.args.end(), {L"--mode", W(mode)});
    if (!s.vsync) r.args.push_back(L"--no-vsync");
    r.args.insert(r.args.end(), {L"--music", W(s.music), L"--music-volume", MusicVolumeArg(s.musicVolume), L"--music-slot", L"title"});
    SetArgs(r.args, S1SessionArgs(false)); // MUSIC OFF: the intro's song silent
    r.kind = "s1intro";
    r.trackId = t->id;
    r.summary = GameTitle("s1");
    return r;
}

// The rotation (S1Profile.h): the first installed S1 track at or after the profile's counter; the counter moves to
// the next of the six and is saved at once. Content whose S1 tracks carry no original number (MAP1..MAP6) plays its
// first S1 track and leaves the counter as it is.
void Frontend::LaunchS1Attract()
{
    int number = 0;
    const ContentTrack* t = S1AttractTrack(*index_, s1Profile_.attractTrack, number);
    if (!t)
        for (const ContentTrack& c : index_->tracks)
            if (c.game == "s1" && !c.sets.empty() && S1TrackNumber(c) == 0)
            {
                t = &c;
                break;
            }
    if (!t) return;
    launch_ = BuildS1Intro(*t);
    if (launch_.args.empty()) return;
    if (number > 0)
    {
        s1Profile_.attractTrack = S1NextAttract(number);
        if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
        LogInfo("[s1] attract race on track %d (%s); the next attract: track %d", number, t->id.c_str(), s1Profile_.attractTrack);
    }
    Command(FrontendCommand::Kind::Launch);
}

bool Frontend::S1Original() const
{
    const ContentGame* g = index_->Game("s1");
    return g && !g->tracks.empty() && !index_->frontEnd.empty();
}

bool Frontend::InS1() const
{
    for (const Frame& f : stack_)
        if (f.id == ScreenId::S1Main) return true;
    return false;
}

bool Frontend::MenuOpensInS1() const
{
    if (s1Exit_) return false;
    if (launched_.kind == "s1intro") return true;
    // Back from a race, a kept replay or one of the special modes.
    return fromS1Main_ && draft_.section == "s1" &&
           (launched_.kind == "quick" || launched_.kind == "timetrial" || launched_.kind == "s1replay" ||
            launched_.kind == "s1championship" || launched_.IsS1Special());
}

void Frontend::ApplyS1Word(size_t row)
{
    const int oldLevel = s1Profile_.UnlockedTracks();
    const int oldDifficulty = s1Profile_.difficulty;
    const bool saved = effects_.Apply(row, s1Profile_);
    if (Screen() == ScreenId::S1Track && oldLevel != s1Profile_.UnlockedTracks())
    {
        OpenS1Track(s1Track_.Track());
        stack_.back().focus = s1Track_.index;
    }
    else if (Screen() == ScreenId::S1Car && row == 0)
    {
        const auto entries = S1RowCars();
        const auto current = std::find(entries.begin(), entries.end(), s1Car_.Car());
        s1Car_.Open(entries, current == entries.end() ? 0 : int(current - entries.begin()));
        stack_.back().focus = s1Car_.index;
    }
    else if (Screen() == ScreenId::S1Options && row == 5 && difficultyLabel_ < 0)
        difficultyLabel_ = oldDifficulty;
    if (saved && !s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
    if (s1WordHandler_) s1WordHandler_(row);
}

const std::vector<std::string>& Frontend::S1MenuWords() const
{
    if (!s1WordsLoaded_)
    {
        s1WordsLoaded_ = true;
        FrontEndPack pack;
        std::string err;
        if (!index_->frontEnd.empty() && pack.Load(index_->frontEnd, &err))
        {
            s1Words_ = pack.TextLines("MENU.TXT");
            s1Cars_ = S1CarStatsFrom(pack.TextLines("CARDAT.TXT"));
            // Typed input also works with the sound device disabled.
            const auto* menu = pack.Table("MENU.DTR");
            std::vector<uint8_t> data;
            if (menu && FrontEndPack::ReadMember(*menu, data, 1u << 20))
                s1TypedWords_.Load(std::string(data.begin(), data.end()));
            s1TrackNames_ = ::S1TrackNames(pack.TextLines("TRACKDAT.TXT")); // the track row's names (increment 4a)
        }
        else LogWarn("Front end: no S1 menu texts (%s)", err.c_str());
        s1TrackNamesLoaded_ = true;
    }
    return s1Words_;
}

const std::vector<std::string>& Frontend::S1TrackNames() const
{
    if (!s1TrackNamesLoaded_) S1MenuWords();
    return s1TrackNames_;
}

std::string Frontend::S1TrackName(int track) const
{
    const std::vector<std::string>& names = S1TrackNames();
    return track >= 1 && size_t(track) <= names.size() ? names[size_t(track - 1)] : "TRACK " + std::to_string(track);
}

const ContentTrack* Frontend::S1InstalledTrack(int track) const
{
    if (track < 1) return nullptr;
    for (const ContentTrack& t : index_->tracks)
        if (S1TrackNumber(t) == track) return &t;
    return nullptr;
}

// TRACK SELECTION's row: forward layouts then reverse. The ones past the profile's unlock level are not offered
// (see the plan's measurements), nor are the ones that are not installed (owner decision 9, 2026-12-04: what cannot be
// raced is not shown; with MAP1 alone the row holds one track and no arrow).
std::vector<int> Frontend::S1RowTracks(bool requireProps) const
{
    std::vector<int> row;
    const int unlocked = s1ReverseTest_ ? S1Profile::kLayouts : s1Profile_.UnlockedTracks();
    for (int n = 1; n <= unlocked; ++n)
    {
        const auto* t = S1InstalledTrack(n);
        if (!t) continue;
        if (requireProps)
        {
            if (t->sets.empty() || t->sets.front().drivingData.empty()) continue;
            // Legacy installations can require file verification. Check once per visit, never on every redraw.
            auto& available = s1PropSupport_[size_t(n - 1)];
            if (!available.has_value()) available = HasSpecialProps(ResolveS1PropsPath(index_, t->sets.front().file));
            if (!*available) continue;
        }
        row.push_back(n);
    }
    return row;
}

void Frontend::OpenS1Track(int current)
{
    // Reducing the limit does not eject a reverse selection already in use.
    if (!s1ReverseTest_ && current > S1Profile::kTracks && current > s1Profile_.UnlockedTracks() &&
        current == s1Track_.Track())
    {
        s1Track_.slide = 1e9;
        return;
    }
    const std::vector<int> row = S1RowTracks(s1Game_ == "cones" || s1Game_ == "slalom");
    int index = 0;
    for (size_t i = 0; i < row.size(); ++i)
        if (row[i] == current) index = int(i);
    s1Track_.Open(row, index);
    if (!row.empty() && s1Profile_.TakeTrackNotice())
    {
        showTrackNotice_ = true;
        if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
    }
}

// ENTER on the track row (every track it shows is installed and unlocked): CAR SELECTION on that track's cars (increment
// 4b; measured: the key is silent, the screen goes black at once and the car row fades in on the last car started).
void Frontend::S1TrackEnter()
{
    const int track = s1Track_.Track();
    const ContentTrack* t = S1InstalledTrack(track);
    if (!t) return; // an empty row (no S1 track installed): nothing to choose
    showTrackNotice_ = false;
    s1CarTrack_ = -1;
    for (size_t k = 0; k < index_->tracks.size(); ++k)
        if (&index_->tracks[k] == t) s1CarTrack_ = int(k);
    const std::vector<int> row = S1RowCars();
    int index = 0;
    for (size_t i = 0; i < row.size(); ++i)
        if (row[i] == s1Profile_.car) index = int(i);
    s1Car_.Open(row, index);
    s1GhostLine_.clear();
    if (s1Game_ == "attack")
    {
        // Both NEW and RESUME can replace the kept run. Inspect once when entering car selection.
        S1GhostHeader h;
        const auto file = S1GhostFile(track);
        if (!file.empty() && S1Ghost::ReadHeader(file, h))
        {
            const auto mismatch = h.track == track ? CheckS1Recording(t, h, h.carModel) : S1Mismatch::Track;
            if (mismatch == S1Mismatch::Track) s1GhostLine_ = "GHOST TRACK CHANGED - SOLO RUN, BACKUP ON SAVE";
            if (mismatch == S1Mismatch::Car) s1GhostLine_ = "GHOST CAR CHANGED - SOLO RUN, BACKUP ON SAVE";
        }
    }
    LogInfo("[s1] CAR SELECTION on track %d (%s): %zu cars, on car %d", track, S1TrackName(track).c_str(), row.size(), s1Car_.Car());
    Push(ScreenId::S1Car);
}

const std::vector<S1CarStats>& Frontend::S1Cars() const
{
    S1MenuWords();
    return s1Cars_;
}

const ContentTrack* Frontend::S1CarTrack() const
{
    return s1CarTrack_ >= 0 && size_t(s1CarTrack_) < index_->tracks.size() ? &index_->tracks[size_t(s1CarTrack_)] : nullptr;
}

int Frontend::S1InitialTrack() const
{
    if (s1Profile_.track >= 1 && s1Profile_.track <= S1Profile::kLayouts) return s1Profile_.track;
    if (const ContentTrack* t = index_->Track(settings_->lastTrack[SettingsSection("s1")]))
        if (S1TrackNumber(*t) > 0) return S1TrackNumber(*t);
    return 1;
}

const ContentTrack* Frontend::S1LikelyCarTrack() const
{
    if (Screen() == ScreenId::S1Track) return S1InstalledTrack(s1Track_.Track());
    const auto row = S1RowTracks(s1Game_ == "cones" || s1Game_ == "slalom");
    if (row.empty()) return nullptr;
    const int first = S1InitialTrack();
    return S1InstalledTrack(std::find(row.begin(), row.end(), first) == row.end() ? row.front() : first);
}

// All entries on one row use the same track. Read each sidecar once, including
// failed reads. A subsequent visit or launch validates the files afresh.
struct Frontend::S1CarFiles
{
    ClassicDriveData driving;
    S1Paint paint;
    std::optional<bool> haveDriving, havePaint;

    bool HasDrive(const std::wstring& path, int model, bool automatic)
    {
        if (!haveDriving.has_value())
        {
            std::string error;
            haveDriving = LoadClassicDriveData(path, driving, error);
        }
        return *haveDriving && driving.Find(model, automatic);
    }

    bool HasPaint(const std::wstring& track, int model)
    {
        if (!havePaint.has_value()) havePaint = paint.Load(track);
        return *havePaint && paint.HasCockpit(size_t(model));
    }
};

std::vector<int> Frontend::S1RowCars() const
{
    const int cars = std::min(int(S1Cars().size()), s1car::kFreshCars + (s1Profile_.HasSpecialCar() ? 1 : 0));
    std::vector<int> row;
    S1CarFiles files;
    for (int k = 0; k < cars; ++k)
        if (S1CarDrivable(k, files, nullptr)) row.push_back(k);
    return row;
}

bool Frontend::S1CarDrivable(int entry, std::string* why) const
{
    S1CarFiles files;
    return S1CarDrivable(entry, files, why);
}

bool Frontend::S1CarDrivable(int entry, S1CarFiles& files, std::string* why) const
{
    auto no = [&](const char* reason) {
        if (why) *why = reason;
        return false;
    };
    const std::vector<S1CarStats>& cars = S1Cars();
    const ContentTrack* t = S1CarTrack();
    if (!t || t->sets.empty() || entry < 0 || size_t(entry) >= cars.size()) return no("not in the track's content");
    const auto& set = t->sets.front();
    if (entry == s1car::kFreshCars || cars[size_t(entry)].special)
    {
        if (!s1Profile_.HasSpecialCar() || entry != s1car::kFreshCars || !cars[size_t(entry)].special)
            return no("locked");
        if (cars[size_t(entry)].manual) return no("a manual gearbox");
        if (set.s1SpecialCar.empty()) return no("its race model is not installed");
        if (!files.HasDrive(set.drivingData, s1car::kSpecialModel, true))
            return no("the track has no automatic driving data for this model");
        return true;
    }
    // Its HD race model in the track's installed content (the set's cars name the .scrm's models by their part).
    const int model = s1car::Model(entry);
    const auto part = S1CarPart(model);
    bool installed = false;
    for (const std::string& id : set.cars)
        if (const ContentCar* c = index_->Car(id)) installed = installed || c->part == part;
    if (!installed) return no("its HD race model is not installed");
    if (set.drivingData.empty()) return no("the track has no classic driving data");
    const bool manual = cars[size_t(entry)].manual;
    if (manual && !files.HasPaint(set.file, model)) return no("its second paint is not installed");
    if (!files.HasDrive(set.drivingData, model, !manual))
        return no(manual ? "the track has no manual driving data for this model"
                         : "the track has no automatic driving data for this model");
    return true;
}

// The car row's rows (menu tests, logs): one per car, its name and gearbox as its label.
std::vector<MenuRow> Frontend::S1CarRows() const
{
    std::vector<MenuRow> rows;
    const std::vector<S1CarStats>& cars = S1Cars();
    for (int entry : s1Car_.cars)
    {
        const S1CarStats* c = size_t(entry) < cars.size() ? &cars[size_t(entry)] : nullptr;
        const std::string label = c ? c->name + " " + S1Word(s1words::kAutomatic + (c->manual ? 1u : 0u)) : "CAR " + std::to_string(entry + 1);
        rows.push_back(Button("car" + std::to_string(entry + 1), label, "ENTER: LOADING, then the race"));
    }
    return rows;
}

// ENTER on the car row (every car it shows is drivable): the race (measured: silent; LOADING at once); the profile keeps the
// car and the track (the original keeps the last car).
void Frontend::S1CarEnter()
{
    const int entry = s1Car_.Car();
    const ContentTrack* t = S1CarTrack();
    if (!t || !S1CarDrivable(entry)) return; // an empty row: nothing to choose
    s1Profile_.car = entry;
    const bool championship = s1Game_ == "championship";
    if (liveCareer_) s1Profile_.SaveCareer(*liveCareer_);
    if (!championship) s1Profile_.track = S1TrackNumber(*t);
    if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
    fromS1Main_ = true;
    draft_.section = "s1";
    draft_.mode = "quick";
    draft_.track = s1CarTrack_;
    launch_ = championship || s1Game_ == "normal" ? BuildS1Normal(*t, entry) : BuildS1Special(*t, entry);
    if (launch_.args.empty()) return;
    if (S1Cars()[size_t(entry)].manual) launch_.args.push_back(L"--s1-manual");
    // The remaster's settings remember the S1 track too (its other screens).
    FrontendSettings& st = *settings_;
    st.lastTrack[SettingsSection("s1")] = t->id;
    st.lastGame = "s1";
    SaveSettings();
    Command(FrontendCommand::Kind::Launch);
}

LaunchRequest Frontend::BuildS1Normal(const ContentTrack& t, int entry) const
{
    LaunchRequest r;
    if (t.sets.empty()) return r;
    const ContentTrack::CarSet& set = t.sets[0];
    const int model = s1car::Model(entry);
    std::vector<std::wstring>& a = r.args;
    a = {L"--track", set.file, L"--player"};
    if (model != 0) a.insert(a.end(), {L"--player-car", W(model)});
    const bool championship = s1Game_ == "championship";
    const int laps = championship ? s1championship::kLaps : s1Profile_.laps;
    a.insert(a.end(), {L"--laps", W(laps)});
    a.insert(a.end(), {L"--driving-data", set.drivingData});
    // The final league is a duel. The player starts behind the field on either grid.
    const auto rules = s1championship::Rules(career_.league);
    const int opponents = std::clamp(t.grid, 1, championship ? rules.opponents + 1 : 10) - 1;
    a.insert(a.end(), {L"--opponents", W(opponents), L"--player-slot", W(opponents)});
    CommonArgs(a);
    // The track's own sky and weather (the original has no time of day); the S1 OPTIONS: difficulty, DETAIL, MUSIC.
    ApplyS1RaceSettings(a);
    if (championship) SetArg(a, L"--difficulty", std::wstring(1, rules.difficulty));
    else if (s1Profile_.difficulty == S1Profile::kOverdrive) a.push_back(L"--overdrive");
    // The original's start lights (increment 5a, measured): the race's clock starts 6 s before GO (off, one red, two red at
    // 2 s steps, green at GO), not the remaster's 3 s countdown.
    a.insert(a.end(), {L"--countdown", W(s1race::kCountdown)});
    // LOADING before the race: the track's own picture, held until the race is ready, then the 0.5 s fades (R1).
    a.insert(a.end(), {L"--s1-race-start", W(S1TrackNumber(t))});
    // Its BEST LAP clock: the track's lap record, the time to beat (increment 5b, measured).
    a.insert(a.end(), {L"--s1-best-lap", std::to_wstring(s1Profile_.Records(S1TrackNumber(t)).LapRecord())});
    // Its replay (increment 6): written next to the profile, kept with a total that enters the records.
    if (!championship && !S1ReplayLastFile().empty()) a.insert(a.end(), {L"--s1-replay-out", S1ReplayLastFile()});
    r.kind = championship ? "s1championship" : "quick";
    r.trackId = t.id;
    r.s1Track = S1TrackNumber(t);
    r.playerName = s1Profile_.name;
    const std::vector<S1CarStats>& cars = S1Cars();
    const std::string car = size_t(entry) < cars.size() ? cars[size_t(entry)].name : "CAR " + std::to_string(entry + 1);
    r.summary = (championship ? S1Word(s1words::kMain + 1) + "  " : "NORMAL GAME  ") +
                S1TrackName(S1TrackNumber(t)) + "  " + car + "  " + std::to_string(laps) + (laps == 1 ? " LAP" : " LAPS");
    return r;
}

std::wstring Frontend::S1GhostFile(int track) const
{
    const std::wstring folder = S1ReplayFolder();
    return folder.empty() || track < 1 || track > S1Profile::kLayouts ? std::wstring() : s1attack::GhostFile(folder, track);
}

bool Frontend::S1GhostUsable(int track, S1GhostHeader* header, std::string* why) const
{
    const std::wstring file = S1GhostFile(track);
    S1GhostHeader h;
    std::string err;
    if (file.empty() || GetFileAttributesW(file.c_str()) == INVALID_FILE_ATTRIBUTES)
    {
        if (why) *why = "no ghost kept";
        return false;
    }
    if (!S1Ghost::ReadHeader(file, h, &err, true) || h.track != track)
    {
        if (why) *why = err.empty() ? "another track's ghost" : err;
        return false;
    }
    const auto mismatch = CheckS1Recording(S1InstalledTrack(track), h, h.carModel);
    if (mismatch != S1Mismatch::None)
    {
        if (why) *why = mismatch == S1Mismatch::Track ? "its track changed" : "its car changed";
        return false;
    }
    if (header) *header = h;
    return true;
}

LaunchRequest Frontend::BuildS1Special(const ContentTrack& t, int entry) const
{
    LaunchRequest r;
    if (t.sets.empty()) return r;
    const int track = S1TrackNumber(t);
    const bool attack = s1Game_ == "attack";
    const bool withGhost = attack && s1AttackResume_;
    S1GhostHeader ghost;
    std::string why;
    const bool usable = withGhost && S1GhostUsable(track, &ghost, &why);
    if (withGhost && !usable) LogInfo("[s1] TIME ATTACK on track %d: no ghost to race against (%s)", track, why.c_str());
    const S1AttackPlan plan = S1AttackSetUp(usable, ghost);
    const ContentTrack::CarSet& set = t.sets[0];
    const int model = s1car::Model(entry);
    std::vector<std::wstring>& a = r.args;
    a = {L"--track", set.file, L"--player"};
    if (model != 0) a.insert(a.end(), {L"--player-car", W(model)});
    a.insert(a.end(), {L"--laps", W(s1attack::kLaps)});
    a.insert(a.end(), {L"--driving-data", set.drivingData});
    // Alone, from the grid place the ghost leaves (measured: place 9 without a ghost; the two recordings alternate between
    // the last two places).
    a.insert(a.end(), {L"--opponents", L"0", L"--grid-line", W(plan.playerSlot)});
    CommonArgs(a);
    ApplyS1RaceSettings(a); // the track's sky; the S1 OPTIONS: difficulty (the checkpoint clock's bonus), DETAIL, MUSIC
    a.insert(a.end(), {L"--countdown", W(s1race::kCountdown)});              // the normal start lights (measured)
    a.insert(a.end(), {L"--s1-race-start", W(track)});                      // LOADING, then the run fades in
    a.insert(a.end(), {L"--s1-best-lap", std::to_wstring(plan.lapToBeat)}); // the ghost's time (0 without one, measured)
    if (attack)
    {
        a.push_back(L"--s1-attack");
        if (!S1GhostFile(track).empty()) a.insert(a.end(), {L"--s1-attack-out", S1GhostFile(track)});
        if (usable) a.insert(a.end(), {L"--s1-attack-ghost", S1GhostFile(track)});
        r.kind = "s1attack";
    }
    else
    {
        const bool cones = s1Game_ == "cones";
        a.push_back(cones ? L"--s1-carnage" : L"--s1-slalom");
        r.kind = cones ? "s1carnage" : "s1slalom";
    }
    r.trackId = t.id;
    r.s1Track = track;
    r.playerName = s1Profile_.name;
    const std::vector<S1CarStats>& cars = S1Cars();
    const std::string car = size_t(entry) < cars.size() ? cars[size_t(entry)].name : "CAR " + std::to_string(entry + 1);
    const size_t mode = attack ? 0u : s1Game_ == "cones" ? 1u : 2u;
    r.summary = S1Word(s1words::kSpecial + mode) + "  " + S1TrackName(track) + "  " + car + (usable ? "  AGAINST THE GHOST" : "");
    return r;
}

LaunchRequest Frontend::BackdropRequest() const
{
    LaunchRequest r;
    r.kind = "backdrop";
    const FrontendSettings& s = *settings_;
    if (MenuOpensInS1())
    {
        // Screamer 1's menu pages: the original's letter-cube scene on the engine (--s1-menu: the pack's letter cubes
        // over its picture; unlit, no ray tracing, no vignette, framed at 60 per second), the menu song (CD track 3).
        r.args = {L"--s1-menu", L"--no-hud", L"--no-rt", L"--no-reflections", L"--vignette", L"0", L"--bloom-threshold",
                  L"0.7", L"--music", W(s.music), L"--music-volume", MusicVolumeArg(s.musicVolume), L"--music-slot", L"menu"};
        SetArgs(r.args, S1SessionArgs(false)); // MUSIC OFF: the menu song silent (the menu's sounds still play)
        if (!s.vsync) r.args.push_back(L"--no-vsync");
        r.summary = "SCREAMER MAIN PAGE";
        return r;
    }
    const ContentTrack* t = index_->Track(s.backdropTrack);
    if (!t)
        for (const ContentTrack& c : index_->tracks)
            if (c.game == "s1")
            {
                t = &c;
                break;
            }
    if (!t && !index_->tracks.empty()) t = &index_->tracks[0];
    if (s.backdrop == "static" || !t || NeedsSetup())
    {
        r.args = {L"--test-scene", L"--no-hud"};
        r.summary = "STATIC BACKDROP";
        return r;
    }
    // A slow orbit around the leading car of an AI race, at the default time of day and weather.
    r.args = {L"--track", t->sets[0].file, L"--camera", L"orbit", L"--orbit", L"9", L"2.2", L"--orbit-speed", L"0.12",
              L"--no-hud", L"--follow", L"0"};
    const std::vector<std::wstring> preset = GraphicsPresetArgs(s.preset);
    r.args.insert(r.args.end(), preset.begin(), preset.end());
    if (!s.vsync) r.args.push_back(L"--no-vsync");
    r.args.insert(r.args.end(), {L"--music", W(s.music), L"--music-volume", MusicVolumeArg(s.musicVolume)});
    const std::vector<std::wstring> tod = TimeOfDayArgs(s.timeOfDay, false);
    r.args.insert(r.args.end(), tod.begin(), tod.end());
    if (s.weather != "track") r.args.insert(r.args.end(), {L"--weather", W(s.weather)});
    r.trackId = t->id;
    r.summary = "BACKDROP " + t->id;
    return r;
}

// ---- Screens ----------------------------------------------------------------------------------

std::string Frontend::Title() const
{
    switch (Screen())
    {
    case ScreenId::Title: return "THE SCREAMER EXPERIENCE";
    case ScreenId::FirstRun:
        return setupOptions_ && setup_.phase == SetupReport::Phase::Result ? "MORE OPTIONS" : "FIRST-RUN SETUP";
    case ScreenId::Game: return GameTitle(draft_.section);
    case ScreenId::S1Main: return "S1 MAIN PAGE";
    case ScreenId::S1Options: return "S1 OPTIONS PAGE";
    case ScreenId::S1Champ: return "S1 CHAMPIONSHIP PAGE";
    case ScreenId::S1Career:
        switch (careerPage_)
        {
        case s1championship::Page::Welcome: return "S1 LEAGUE WELCOME";
        case s1championship::Page::Standings: return "S1 STANDINGS";
        case s1championship::Page::Next: return "S1 NEXT RACE";
        case s1championship::Page::Lost: return "S1 LEAGUE LOST";
        case s1championship::Page::Won: return "S1 LEAGUE WON";
        case s1championship::Page::Complete: return "S1 CHAMPION";
        }
        return "S1 CAREER";
    case ScreenId::S1Special: return "S1 SPECIAL MODES PAGE";
    case ScreenId::S1Attack: return "S1 TIME ATTACK PAGE";
    case ScreenId::S1Name: return "S1 NAME RING";
    case ScreenId::S1Track: return "S1 TRACK ROW";
    case ScreenId::S1Car: return "S1 CAR ROW";
    case ScreenId::S1Loading: return "S1 LOADING";
    case ScreenId::S1PlayAgain: return "S1 PLAY AGAIN";
    case ScreenId::S1RecordsList: return "S1 RECORDS LIST";
    case ScreenId::S1Records: return "S1 RECORDS";
    case ScreenId::World: return "SCREAMER WORLD";
    case ScreenId::RaceSetup:
        if (draft_.mode == "destruction") return "DESTRUCTION";
        return draft_.mode == "timetrial" ? "TIME TRIAL" : draft_.mode == "host" ? "HOST A RACE" : draft_.mode == "join" ? "JOIN A RACE"
             : draft_.mode == "online" ? "ONLINE RACE" : draft_.mode == "split" ? "SPLIT SCREEN" : "QUICK RACE";
    case ScreenId::WorldTour: return "WORLD TOUR";
    case ScreenId::Multiplayer: return "MULTIPLAYER";
    case ScreenId::Options: return "SETTINGS";
    case ScreenId::OptionsPage:
        return page_ == "graphics" ? "GRAPHICS" : page_ == "game" ? "GAME" : page_ == "time" ? "WEATHER AND TIME"
             : page_ == "assists" ? "ASSISTS" : page_ == "controls" ? "CONTROLS" : page_ == "audio" ? "AUDIO" : "MENU BACKDROP";
    case ScreenId::Picker: return PickerKind() == "car" ? "CHOOSE A CAR" : "CHOOSE A TRACK";
    case ScreenId::Pause: return "PAUSED";
    case ScreenId::CockpitSetup: return "SEAT AND MIRRORS";
    case ScreenId::Results: return results_.title.empty() ? "RESULTS" : results_.title;
    case ScreenId::Loading: return "LOADING";
    }
    return std::string();
}

std::string Frontend::Subtitle() const
{
    switch (Screen())
    {
    case ScreenId::Title: return {};
    case ScreenId::FirstRun: return "Screamer (1995)";
    case ScreenId::S1Main:
    case ScreenId::S1Options:
    case ScreenId::S1Champ:
    case ScreenId::S1Special:
    case ScreenId::S1Attack:
    case ScreenId::S1Name:
    case ScreenId::S1Track:
    case ScreenId::S1RecordsList:
    case ScreenId::S1Car: return GameTitle("s1");
    case ScreenId::S1Records: return S1Word(s1words::kRecordTracks + size_t(std::clamp(s1RecordsTrack_, 1, 6) - 1));
    case ScreenId::S1Loading: return loading_;
    case ScreenId::Game:
    case ScreenId::RaceSetup:
    case ScreenId::Picker:
        if (draft_.mode == "destruction")
            return draft_.venue >= 3 ? "COMBAT CIRCUIT" : draft_.playoff ? "KNOCKOUT PLAYOFFS" : "LAST CAR STANDING";
        return draft_.mode == "host" || draft_.mode == "join" || draft_.mode == "online" || draft_.mode == "split" ? "MULTIPLAYER" : GameTitle(draft_.section);
    case ScreenId::WorldTour: return "SCREAMER WORLD";
    case ScreenId::Pause: return launched_.summary;
    case ScreenId::Results: return results_.track + (results_.car.empty() ? "" : "  -  " + results_.car);
    case ScreenId::Loading: return loading_;
    default: return std::string();
    }
}

std::string Frontend::Breadcrumb() const
{
    std::string s;
    for (size_t i = 1; i + 1 < stack_.size(); ++i)
    {
        std::string t;
        switch (stack_[i].id)
        {
        case ScreenId::Game: t = GameTitle(draft_.section); break;
        case ScreenId::S1Main: t = GameTitle("s1"); break;
        case ScreenId::World: t = "SCREAMER WORLD"; break;
        case ScreenId::Multiplayer: t = "MULTIPLAYER"; break;
        case ScreenId::Options: t = "SETTINGS"; break;
        case ScreenId::RaceSetup:
            t = draft_.mode == "destruction" ? "DESTRUCTION" : draft_.mode == "timetrial" ? "TIME TRIAL" : "QUICK RACE";
            break;
        default: break;
        }
        if (t.empty()) continue;
        if (!s.empty()) s += "  /  ";
        s += t;
    }
    return s;
}

std::string Frontend::Footer() const
{
    const std::vector<MenuRow> rows = Rows();
    const int f = Focus();
    return f >= 0 && size_t(f) < rows.size() ? rows[size_t(f)].hint : std::string();
}

std::vector<MenuRow> Frontend::Rows() const
{
    switch (Screen())
    {
    case ScreenId::Title: return TitleRows();
    case ScreenId::FirstRun:
    {
        using Phase = SetupReport::Phase;
        if (setup_.Busy()) return {};
        if (setup_.phase == Phase::Confirm && setup_.check.status == OriginalStatus::UnknownEdition)
            return {Button("keep", "CANCEL", ""), Button("replace", "TRY THIS COPY ANYWAY", "")};
        if (setup_.phase == Phase::Confirm)
            return {Button("keep", "KEEP EXISTING CONTENT", ""),
                    Button("replace", autoInstall_ == AutoInstall::None ? "USE NEW COPY" : "INSTALL AND PLAY", "")};
        if (failedInstall_ != AutoInstall::None && !setupOptions_)
            return {Button("retry-install", "RETRY INSTALLATION", ""),
                    Button("options", "MORE OPTIONS", "")};
        std::vector<MenuRow> rows;
        const bool manual = setup_.phase == Phase::Saved || setup_.phase == Phase::PythonFailed || setup_.CanChooseQuality();
        if (!manual && !setupOptions_)
        {
            const char* size = SetupCpu() ? "68 MB" : "108 MB";
            if (setup_.CanRequestInstall())
                rows.push_back(Button(SetupCpu() ? "install-cpu" : "install",
                                      setup_.existing ? "UPDATE AND PLAY" : "INSTALL AND PLAY", "", true, size));
            else if (setup_.CanPickAndInstall())
                rows.push_back(Button("browse-install", "CHOOSE AND INSTALL", "", true, size));
            else if (setup_.check.status == OriginalStatus::UnknownEdition)
                rows.push_back(Button("try", "TRY UNVERIFIED COPY", ""));
            else if (setup_.check.status == OriginalStatus::Verified)
                rows.push_back(Button("save", "USE THIS FOLDER", ""));
            else
                rows.push_back(Button("browse", "CHOOSE FOLDER", ""));
            rows.push_back(Button("options", "MORE OPTIONS", ""));
            return rows;
        }
        if (manual)
        {
            if (setupOptions_) rows.push_back(Button("basic", "BACK", ""));
            else rows.push_back(Button("quit", "FINISH AND EXIT", ""));
            if (setup_.CanGenerate() && !setup_.destination.empty())
                rows.push_back(Button("generate", "GENERATE AND INSTALL", ""));
            if (setup_.CanChooseQuality())
            {
                if (setup_.phase != Phase::UpscalerReady)
                    rows.push_back(Button("realesrgan", "INSTALL REAL-ESRGAN (40 MB)", ""));
                if (setup_.phase != Phase::CpuReady)
                    rows.push_back(Button("cpu", settings_->generationQuality == "cpu"
                                               ? "CPU BICUBIC (SELECTED)" : "USE CPU BICUBIC", ""));
            }
            else
                rows.push_back(Button("python", "INSTALL PYTHON (68 MB)", ""));
        }
        else
        {
            rows.push_back(Button("basic", "BACK", ""));
            rows.push_back(Button("browse", "CHOOSE FOLDER", ""));
            if (setup_.CanRequestInstall() && setup_.nvidia)
                rows.push_back(SetupCpu() ? Button("install", "INSTALL WITH HD TEXTURES", "", true, "108 MB")
                                         : Button("install-cpu", "INSTALL WITH CPU", "", true, "68 MB"));
            if (setup_.check.status == OriginalStatus::Verified)
                rows.push_back(Button("save", "MANUAL SETUP", ""));
        }
        if (setup_.cd.installed || setup_.check.CanTry())
        {
            const auto& cd = setup_.cd;
            rows.push_back(Button("cd", cd.installed ? "SET INSTALLED MUSIC CD" : "CHOOSE MUSIC CD",
                "Choose a CUE file beside its BIN. CD music is optional.", true,
                cd.linked ? "LINKED" : setup_.pickedCd ? "SELECTED" : cd.cue.empty() ? "NOT FOUND" : "FOUND"));
        }
        if (manual) rows.push_back(Button("browse", "CHOOSE FOLDER", ""));
        if (!setup_.source.empty()) rows.push_back(Button("retry", "CHECK AGAIN", ""));
        rows.push_back(Button("search", "SEARCH AGAIN", ""));
        if (manual && !setupOptions_) rows.push_back(Button("back", "GAME SELECTOR", ""));
        return rows;
    }
    case ScreenId::Game: return GameRows();
    case ScreenId::S1Main: return S1MainRows();
    case ScreenId::S1Options: return S1OptionsRows();
    case ScreenId::S1Champ: return S1ChampRows();
    case ScreenId::S1Career: return {};
    case ScreenId::S1Special: return S1SpecialRows();
    case ScreenId::S1Attack: return S1AttackRows();
    case ScreenId::S1Name: return S1NameRows();
    case ScreenId::S1Track: return S1TrackRows();
    case ScreenId::S1Car: return S1CarRows();
    case ScreenId::S1Loading: return {};
    case ScreenId::S1PlayAgain: return S1PlayAgainRows();
    case ScreenId::S1RecordsList: return S1RecordsListRows();
    case ScreenId::S1Records: return S1RecordsRows();
    case ScreenId::World: return WorldRows();
    case ScreenId::RaceSetup: return SetupRows();
    case ScreenId::WorldTour: return TourRows();
    case ScreenId::Multiplayer: return MultiplayerRows();
    case ScreenId::Options: return OptionsRows();
    case ScreenId::OptionsPage: return PageRows();
    case ScreenId::Picker: return PickerRows();
    case ScreenId::Pause: return PauseRows();
    case ScreenId::CockpitSetup: return CockpitRows();
    case ScreenId::Results: return ResultsRows();
    case ScreenId::Loading: return {};
    }
    return {};
}

// The game selector (S1-071, owner option B): the four games and the settings they share.
// Screamer 2, Rally and Screamer World are greyed and skipped by the focus.
// Multiplayer has a separate route so World can remain unavailable.
std::vector<MenuRow> Frontend::TitleRows() const
{
    std::vector<MenuRow> rows;
    {
        const char* hint = S1Original() ? "The original game: its intro over the attract race, then its own menus"
                                        : "The remaster's S1 races (this content has no original front end: regenerate it)";
        if (!NeedsSetup()) rows.push_back(Button("s1", "SCREAMER", hint, true, "1995"));
        else rows.push_back(Button("setup", "FIRST-RUN SETUP", "Find and check your copy of Screamer (1995)"));
    }
    const bool field = std::any_of(index_->tracks.begin(), index_->tracks.end(), [this](const ContentTrack& track) {
        return StandaloneField(*index_, track);
    });
    if (!NeedsSetup() && field)
        rows.push_back(Button("destruction", "DESTRUCTION", "A single-player contest. Keep your car running to win.", true, "NEW"));
    // A separate installation can exist outside this menu's index.
    const ContentGame* s2 = index_->Game("s2");
    const bool listed = s2 && std::any_of(s2->tracks.begin(), s2->tracks.end(), [this](size_t k) {
        return index_->tracks[k].game == "s2" && !index_->tracks[k].sets.empty();
    });
    const char* notice = listed ? "Launch disabled in this build." : "Launch disabled in this build. No S2 tracks listed.";
#ifdef TSE_S2_SETUP
    if (s2Menu_)
        switch (s2Menu_(S2MenuQuery::Poll))
        {
        case S2MenuStatus::Checking: notice = "Launch disabled. Checking S2 installation."; break;
        case S2MenuStatus::Detached: notice = "Launch disabled. No S2 installation selected."; break;
        case S2MenuStatus::Invalid: notice = "Launch disabled. S2 installation needs repair."; break;
        case S2MenuStatus::Verified: notice = "S2 installation verified. Launch disabled in this build."; break;
        case S2MenuStatus::Unlisted: break;
        }
#endif
    rows.push_back(Button("s2", "SCREAMER 2", notice, false, "1996"));
    const ContentGame* rally = index_->Game("rally");
    rows.push_back(Button("rally", "SCREAMER RALLY", rally && !rally->tracks.empty()
                         ? "Frozen while Screamer 1995 comes first" : "Original game data required.", false, "1997"));
    rows.push_back(Button("world", "SCREAMER WORLD", index_->tracks.empty() && index_->routes.empty()
                              ? "Export original game data to unlock races and routes"
                              : "Frozen while Screamer 1995 comes first: World Tour and races across games",
                          false, "2027"));
    if (!NeedsSetup() && field)
        rows.push_back(Button("multi", "MULTIPLAYER", "Two local drivers, direct connection or an online lobby", true, "2-7"));
    rows.push_back(Button("settings", "SETTINGS", "Graphics, display, upscaling, audio and controls, shared by every game"));
    rows.push_back(Button("quit", "QUIT", "Leave The Screamer Experience"));
    return rows;
}

std::string Frontend::S1Word(size_t i) const
{
    const std::vector<std::string>& words = S1MenuWords();
    return i < words.size() && !words[i].empty() ? words[i] : "ITEM " + std::to_string(i + 1);
}

// Screamer 1's main page after its intro: up to five items of the user's MENU.TXT (the original's words, read from the
// pack), as the original's letter-cube page (increment 3a). CHAMPIONSHIP opens its NEW / RESUME page and OPTIONS the
// options page, as the original; NETWORK GAME blinks NETWORK NOT FOUND (no network play: owner decision 4); NORMAL GAME
// opens the original's ENTER YOUR NAME ring and TRACK SELECTION (increment 4a), SPECIAL MODES its page (increment 7a). The
// hints are the remaster's own words, small under the page.
std::vector<MenuRow> Frontend::S1MainRows() const
{
    static const char* const keys[] = {"normal", "championship", "special", "network", "options"};
    static const char* const hints[] = {"Your name, the track, the car, then the race",
                                        "Race through the leagues",
                                        "Single-lap challenges", "", ""};
    std::vector<MenuRow> rows;
    // The championship itself grants access to later courses. Check installation independently of those awards.
    bool complete = true;
    for (int n = 1; n <= S1Profile::kTracks && complete; ++n) complete = S1InstalledTrack(n) != nullptr;
    for (size_t i = 0; i < std::size(keys); ++i)
    {
        if (i == 1 && !complete) continue;
        rows.push_back(Button(keys[i], S1Word(s1words::kMain + i), hints[i]));
    }
    return rows;
}

// The original's OPTIONS page: each line shows its value as the user's MENU.TXT words it (DETAIL, DIFF., LAP NUMBER,
// SPEECH, MUSIC) and ENTER steps it on (measured; LEFT and RIGHT do nothing there). The values are kept in Screamer 1's
// profile; their effects on the races come in increment 3b, as VIEW RECORDS.
std::vector<MenuRow> Frontend::S1OptionsRows() const
{
    const S1Profile& p = s1Profile_;
    const char* hint = "Kept in Screamer 1's profile; it applies to the races started from these pages";
    std::vector<MenuRow> rows;
    rows.push_back(Button("detail", S1Word(s1words::kDetail + size_t(std::clamp(p.detail, 0, 2))), hint));
    const int label = difficultyLabel_ >= 0 ? difficultyLabel_ : p.difficulty;
    rows.push_back(label == S1Profile::kOverdrive
                       ? Button("difficulty", "TSE OVERDRIVE", "Remaster option: faster rivals in normal races")
                       : Button("difficulty", S1Word(s1words::kDifficulty + size_t(std::clamp(label, 0, 3))), hint));
    rows.push_back(Button("laps", S1Word(s1words::kLaps + size_t(p.LapIndex())), hint));
    rows.push_back(Button("speech", S1Word(s1words::kSpeech + (p.speech ? 1u : 0u)), hint));
    rows.push_back(Button("music", S1Word(s1words::kMusic + (p.music ? 1u : 0u)), hint));
    rows.push_back(Button("records", S1Word(s1words::kRecords), "Each track's five best totals and five best laps"));
    return rows;
}

// VIEW RECORDS' list (increment 5b): the original's six tracks, all of them whatever the unlock level (measured), of which the
// installed ones only (owner decision 9, 2026-12-04; the records of the others stay in the profile, not listed).
std::vector<MenuRow> Frontend::S1RecordsListRows() const
{
    std::vector<MenuRow> rows;
    for (int i = 0; i < S1Profile::kTracks; ++i)
        if (S1InstalledTrack(i + 1))
            rows.push_back(Button("track" + std::to_string(i + 1), S1Word(s1words::kRecordTracks + size_t(i)),
                                  "The track's best totals and best laps"));
    return rows;
}

// A track's records screen: the five totals (the rows UP / DOWN choose), then the five laps (shown only), as the screen
// prints them.
std::vector<MenuRow> Frontend::S1RecordsRows() const
{
    const S1TrackRecords& r = s1Profile_.Records(s1RecordsTrack_);
    std::vector<MenuRow> rows;
    for (int i = 0; i < s1records::kRows; ++i)
        rows.push_back(Button("total" + std::to_string(i + 1), S1RecordLine(i, r.totals[i]),
                              r.totals[i].replay > 0 ? "ENTER: its replay" : ""));
    for (int i = 0; i < s1records::kRows; ++i)
    {
        MenuRow row = Button("lap" + std::to_string(i + 1), S1RecordLine(i, r.laps[i]), "");
        row.kind = MenuRow::Kind::Info;
        rows.push_back(row);
    }
    return rows;
}

// PLAY AGAIN? is answered (YES, NO or ESC): a finished race enters the track's tables in Screamer 1's profile under its
// name (measured: at the answer, the best lap always, the total of a three-lap race); the profile is saved. The row a total
// takes is where its replay will be kept (increment 6).
void Frontend::EnterS1Result()
{
    // The measured special mode finishes leave both tables untouched.
    if (launched_.IsS1Special()) return;
    if (!s1Result_.finished || launched_.s1Track < 1 || launched_.s1Track > S1Profile::kLayouts) return;
    if (launched_.kind == "quick" && !effects_.stopClock && !s1ReverseTest_) s1Profile_.CheckOverdriveWin(s1Result_);
    int lapRow = -1, totalRow = -1;
    S1TrackRecords& records = s1Profile_.Records(launched_.s1Track);
    int before[s1records::kRows] = {};
    for (int i = 0; i < s1records::kRows; ++i) before[i] = records.totals[i].replay;
    S1EnterResult(records, s1Result_, s1Profile_.name, &lapRow, &totalRow);
    // Its replay (increment 6, measured: the total's row keeps it, the "R"), a row that left the table takes its file along.
    const std::wstring folder = S1ReplayFolder();
    const int kept = folder.empty() ? 0 : s1kept::Keep(folder, launched_.s1Track, records, totalRow, before, s1RaceReplay_);
    if (totalRow >= 0)
        LogInfo("[s1] the total's replay %s", kept > 0 ? ("is kept as number " + std::to_string(kept)).c_str()
                                                        : s1RaceReplay_.empty() ? "was not recorded" : "could not be kept");
    LogInfo("[s1] the race enters the records of track %d under %s: best lap %.2f s %s, total %.2f s %s", launched_.s1Track,
            s1Profile_.name.c_str(), s1Result_.bestLap, lapRow >= 0 ? ("row " + std::to_string(lapRow + 1)).c_str() : "(not a record)",
            s1Result_.total,
            s1Result_.laps != s1records::kTotalLaps ? "(not a 3-lap race)"
            : totalRow >= 0 ? ("row " + std::to_string(totalRow + 1)).c_str() : "(not a record)");
    // The old table still owns all its recordings until the new profile is on disk.
    if (!folder.empty() && s1Profile_.Save(s1ProfilePath_)) s1kept::Prune(folder, launched_.s1Track, records, before);
}

void Frontend::SaveStereo(const S1Levels& levels)
{
    if (s1Profile_.stereo == levels) return;
    s1Profile_.stereo = levels;
    if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
}

void Frontend::SaveS1RaceView(S1RaceView view)
{
    if (s1Profile_.raceView.key == view.key && s1Profile_.raceView.radar == view.radar) return;
    s1Profile_.raceView = view;
    if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
}

std::wstring Frontend::S1ReplayFolder() const
{
    if (s1ProfilePath_.empty()) return std::wstring();
    const size_t slash = s1ProfilePath_.find_last_of(L"/\\");
    return slash == std::wstring::npos ? std::wstring(L".") : s1ProfilePath_.substr(0, slash);
}

std::wstring Frontend::S1ReplayLastFile() const
{
    const std::wstring folder = S1ReplayFolder();
    return folder.empty() ? std::wstring() : s1kept::LastFile(folder);
}

static std::string ReplayHint(const ContentTrack* track, const S1ReplayHeader& h)
{
    const auto mismatch = CheckS1Recording(track, h, h.playerModel);
    if (mismatch == S1Mismatch::Track) return "REPLAY UNAVAILABLE - TRACK CHANGED";
    if (mismatch == S1Mismatch::Car) return "REPLAY UNAVAILABLE - CAR CHANGED";
    return {};
}

int Frontend::CheckS1Replays(int track, bool full)
{
    s1ReplayHints_.fill({});
    if (track < 1 || track > S1Profile::kLayouts || S1ReplayFolder().empty()) return 0;
    S1TrackRecords& r = s1Profile_.Records(track);
    int lost = 0;
    for (int i = 0; i < s1records::kRows; ++i)
    {
        if (r.totals[i].replay <= 0) continue;
        S1ReplayHeader h;
        std::string err;
        if (S1Replay::ReadHeader(s1kept::FileName(S1ReplayFolder(), track, r.totals[i].replay), h, &err, full) && h.track == track)
        {
            s1ReplayHints_[i] = ReplayHint(S1InstalledTrack(track), h);
            continue;
        }
        LogWarn("[s1] the replay of track %d's total %d is refused (%s): the row loses its R", track, i + 1,
                err.empty() ? "another track's" : err.c_str());
        r.totals[i].replay = 0;
        ++lost;
    }
    if (lost && !s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
    return lost;
}

// ENTER on a total with a kept replay (increment 6): its file whole and of this version, its track and car installed as the
// race had them; then the replay session after the track's LOADING picture (measured: as CAR SELECTION's ENTER).
void Frontend::S1RecordsEnter()
{
    const int track = s1RecordsTrack_, row = s1RecordRow_;
    S1TrackRecords& r = s1Profile_.Records(track);
    const int number = r.totals[row].replay;
    if (number <= 0) return;
    const std::wstring file = s1kept::FileName(S1ReplayFolder(), track, number);
    S1ReplayHeader h;
    std::string err;
    if (S1ReplayFolder().empty() || !S1Replay::ReadHeader(file, h, &err, true) || h.track != track)
    {
        LogWarn("[s1] VIEW RECORDS: the replay of total %d is refused (%s): the row loses its R", row + 1, err.c_str());
        r.totals[row].replay = 0;
        s1ReplayHints_[row].clear();
        if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
        s1RecordsLine_ = "REPLAY NOT READABLE";
        return;
    }
    const ContentTrack* t = S1InstalledTrack(track);
    s1ReplayHints_[row] = ReplayHint(t, h);
    if (!s1ReplayHints_[row].empty())
    {
        LogInfo("[s1] VIEW RECORDS: total %d: %s", row + 1, s1ReplayHints_[row].c_str());
        return;
    }
    const auto& set = t->sets.front();
    LaunchRequest q;
    std::vector<std::wstring>& a = q.args;
    a = {L"--track", set.file, L"--s1-replay", file, L"--opponents", W(h.cars - 1), L"--player-slot", W(h.playerSlot)};
    if (h.playerModel != 0) a.insert(a.end(), {L"--player-car", W(h.playerModel)});
    CommonArgs(a);
    ApplyS1RaceSettings(a); // the track's sky and weather, DETAIL, MUSIC (as the race)
    a.insert(a.end(), {L"--s1-race-start", W(track)}); // its LOADING picture, then the replay fades in
    q.kind = "s1replay";
    q.trackId = t->id;
    q.s1Track = track;
    q.playerName = h.name;
    q.summary = "REPLAY  " + S1TrackName(track);
    launch_ = q;
    LogInfo("[s1] VIEW RECORDS: the replay of total %d (%s, %.2f s): tse.exe %s", row + 1, h.name.c_str(), h.total,
            q.CommandLine().c_str());
    Command(FrontendCommand::Kind::Launch);
}

// The menu uses the filtered lines of CHAMP.TXT. Each picture is a single screen
// on the stack, so backing out of car selection restores preparation.
void Frontend::OpenCareer(s1championship::Page page, double black)
{
    careerPage_ = page;
    careerBlack_ = black;
    if (Screen() != ScreenId::S1Career) Push(ScreenId::S1Career);
    else age_ = 0.0;
}

void Frontend::LeaveCareer()
{
    while (!stack_.empty() && Screen() != ScreenId::S1Main) stack_.pop_back();
    if (stack_.empty()) Push(ScreenId::S1Main);
    else
    {
        ++s1Entries_;
        Sound(S1Sfx::Page);
        age_ = s1Idle_ = 0.0;
    }
    const auto rows = Rows();
    for (size_t i = 0; i < rows.size(); ++i)
        if (rows[i].key == "championship") stack_.back().focus = int(i);
}

void Frontend::BeginCareer()
{
    using namespace s1championship;
    // A confirmed new name starts a new session. The last disk resume point
    // remains intact until a car is accepted and the next race is launched.
    const auto& saved = liveCareer_ ? *liveCareer_ : s1Profile_.championship;
    if (resumeCareer_ && !saved.Restorable())
    {
        // Never replace an unsupported resume point by accepting the first car of a new run.
        LogWarn("[s1] cannot resume championship league %d at course %d", saved.league + 1, saved.Track());
        LeaveCareer();
        return;
    }
    career_ = resumeCareer_ ? saved : Progress{};
    liveCareer_ = career_;
    careerDecision_ = {Outcome::Advance, career_, career_};
    if (career_.Complete()) OpenCareer(Page::Complete);
    else if (career_.rows.empty() && career_.league > 0)
    {
        // Resume at the start of a new league repeats the previous congratulations.
        --careerDecision_.standings.league;
        OpenCareer(Page::Won);
    }
    else OpenCareer(career_.rows.empty() ? Page::Welcome : Page::Standings);
}

void Frontend::ReturnFromCareer()
{
    using namespace s1championship;
    Result result;
    if (s1Result_.finished)
        result = {s1Result_.position, int(std::clamp(s1Result_.total * 100.0 + 0.5, 1.0, 599999.0))};
    else if (s1Result_.timeOver) result = {kGrid, 0};
    careerDecision_ = Decide(career_, Rules(career_.league), result);
    const auto outcome = careerDecision_.outcome;
    if (outcome == Outcome::Invalid || outcome == Outcome::Aborted)
    {
        OpenCareer(career_.rows.empty() ? Page::Welcome : Page::Next);
        return;
    }
    liveCareer_ = careerDecision_.resume;
    if (outcome == Outcome::WonLeague || outcome == Outcome::WonAll)
        s1Profile_.OfferLeagueAwards(career_.league + 1);
    OpenCareer(Page::Standings, 56.0 / kHz);
}

void Frontend::CareerInput(MenuAction action)
{
    using namespace s1championship;
    const bool preparation = careerPage_ == Page::Welcome || careerPage_ == Page::Next;
    if (preparation && (action == MenuAction::Back || action == MenuAction::Pause))
    {
        LeaveCareer();
        return;
    }
    if (action != MenuAction::Accept) return;
    if (preparation)
    {
        s1Track_.Open({career_.Track()}, 0);
        S1TrackEnter();
    }
    else if (careerPage_ == Page::Standings)
    {
        switch (careerDecision_.outcome)
        {
        case Outcome::Lost: OpenCareer(Page::Lost); break;
        case Outcome::WonLeague: OpenCareer(Page::Won); break;
        case Outcome::WonAll: OpenCareer(Page::Complete); break;
        case Outcome::Advance:
            career_ = careerDecision_.resume;
            OpenCareer(Page::Next, 24.0 / kHz);
            break;
        default: LeaveCareer(); break;
        }
    }
    else if (careerPage_ == Page::Won)
    {
        career_ = careerDecision_.resume;
        careerDecision_.standings = career_;
        if (career_.Playable(Rules(career_.league))) OpenCareer(Page::Welcome);
        else LeaveCareer();
    }
    else LeaveCareer();
}

float Frontend::CareerLevel() const
{
    const double frames = careerPage_ == s1championship::Page::Standings ? 33.0 : 31.0;
    return float(std::clamp((age_ - careerBlack_) * s1championship::kHz / frames, 0.0, 1.0));
}

bool Frontend::ForceCareerResult()
{
    s1championship::Result r;
    if (!InChampionship() || !forcedResults_.Take(r)) return false;
    s1Result_.position = r.place;
    s1Result_.timeOver = r.place > 0 && !r.hundredths;
    s1Result_.finished = r.hundredths > 0;
    s1Result_.total = r.hundredths / 100.0;
    s1Result_.laps = s1championship::kLaps;
    forcedRace_ = true;
    if (s1Result_.finished) return true;
    OpenS1PlayAgain();
    return false;
}

// The original's CHAMPIONSHIP page (NEW, RESUME).
std::vector<MenuRow> Frontend::S1ChampRows() const
{
    const char* hint = "Choose your name and enter the league";
    return {Button("new", S1Word(s1words::kChampionship), hint), Button("resume", S1Word(s1words::kChampionship + 1), hint)};
}

// The two prop layouts and their clock awards travel together in the same sidecar.
std::vector<MenuRow> Frontend::S1SpecialRows() const
{
    std::vector<MenuRow> rows{Button("attack", S1Word(s1words::kSpecial), "One lap alone against the ghost of your best run")};
    if (!S1RowTracks(true).empty())
    {
        rows.push_back(Button("cones", S1Word(s1words::kSpecial + 1), "Knock down cones to earn more time"));
        rows.push_back(Button("slalom", S1Word(s1words::kSpecial + 2), "Pass through gates to earn more time"));
    }
    return rows;
}

// TIME ATTACK's NEW / RESUME page (increment 7a): NEW runs without a ghost, RESUME against the track's kept ghost.
std::vector<MenuRow> Frontend::S1AttackRows() const
{
    return {Button("new", S1Word(s1words::kAttack), "A fresh run without a ghost"),
            Button("resume", S1Word(s1words::kAttack + 1), "Against the ghost of the best run kept for the track")};
}

// ENTER YOUR NAME (increment 4a): one row per letter position (the focus is the position), the letter as its label.
std::vector<MenuRow> Frontend::S1NameRows() const
{
    std::vector<MenuRow> rows;
    for (int i = 0; i < S1Profile::kNameLength; ++i)
        rows.push_back(Button("letter" + std::to_string(i + 1),
                              std::string(1, size_t(i) < s1Name_.name.size() ? s1Name_.name[size_t(i)] : 'A'),
                              "UP / DOWN: the letter position; LEFT / RIGHT: the letter; ENTER: on to the track"));
    return rows;
}

// TRACK SELECTION: one row per track of the row (the focus is the current one), the user's track name as its label.
std::vector<MenuRow> Frontend::S1TrackRows() const
{
    std::vector<MenuRow> rows;
    for (int track : s1Track_.tracks) // installed and unlocked (S1RowTracks)
        rows.push_back(Button("track" + std::to_string(track), S1TrackName(track), "ENTER: this track, then the car"));
    return rows;
}

std::vector<MenuRow> Frontend::GameRows() const
{
    std::vector<MenuRow> rows;
    rows.push_back(Button("quick", "QUICK RACE", "One race against the AI: track, car, laps, opponents, time of day, weather"));
    rows.push_back(Button("timetrial", "TIME TRIAL", "Alone on the track against the clock and the ghost of your best lap"));
    const ContentGame* g = index_->Game(draft_.section);
    // Hook: the game's own modes (championship, league...) read from its menu data, a later step.
    if (g)
        for (const std::string& m : g->modes) rows.push_back(Button("mode:" + m, Upper(m), "Original mode", false));
    rows.push_back(Info("ORIGINAL MODES", "CHAMPIONSHIP AND LEAGUE: LATER"));
    rows.push_back(Button("back", "BACK", "Back to the start menu"));
    return rows;
}

std::vector<MenuRow> Frontend::WorldRows() const
{
    std::vector<MenuRow> rows;
    rows.push_back(Button("tour", "WORLD TOUR", "The OutRun-style routes across the continents: clock, checkpoints, forks",
                          !index_->routes.empty()));
    rows.push_back(Button("quick", "QUICK RACE", "Any track of the three games, laps, opponents, time of day, weather",
                          !index_->tracks.empty()));
    rows.push_back(Button("timetrial", "TIME TRIAL", "Any track, one car, best laps and the ghost of your best lap",
                          !index_->tracks.empty()));
    rows.push_back(Button("grandtour", "GRAND TOUR", "The five routes back to back (later)", false));
    rows.push_back(Button("championship", "WORLD CHAMPIONSHIP", "A season across the three games and the routes (later)", false));
    rows.push_back(Button("stages", "RALLY STAGES", "Point-to-point timed stages (later)", false));
    rows.push_back(Button("free", "FREE DRIVE", "Any track or route, no opponents, free time and weather (later)", false));
    rows.push_back(Button("multi", "MULTIPLAYER", "Host or join a race over the network (LAN or internet, UDP)",
                          !index_->tracks.empty()));
    rows.push_back(Button("back", "BACK", "Back to the game selector"));
    return rows;
}

std::vector<MenuRow> Frontend::SetupRows() const
{
    std::vector<MenuRow> rows;
    const ContentTrack* t = DraftTrack();
    const std::vector<int> tracks = DraftTracks();
    std::vector<std::string> names;
    int ti = 0;
    for (size_t k = 0; k < tracks.size(); ++k)
    {
        const ContentTrack& c = index_->tracks[size_t(tracks[k])];
        names.push_back(draft_.section == "world" ? GameShort(c.game) + "  " + c.title : c.title);
        if (tracks[k] == draft_.track) ti = int(k);
    }
    const bool destruction = draft_.mode == "destruction";
    if (!destruction)
    {
        MenuRow tr = Choice("track", "TRACK", names, ti, "Left / Right: next track; Enter: the list of tracks");
        tr.list = true;
        rows.push_back(tr);
    }
    const std::vector<std::string> cars = DraftCars();
    std::vector<std::string> carNames;
    for (const std::string& c : cars)
    {
        const ContentCar* cc = index_->Car(c);
        carNames.push_back(cc ? cc->title : c);
    }
    MenuRow cr = Choice("car", "CAR", carNames, IndexOf(cars, draft_.car),
                        draft_.section == "world" ? "The track's own game's cars (cars from the other games: later)"
                                                  : "Left / Right: next car; Enter: the list of cars");
    cr.list = true;
    rows.push_back(cr);
    if (destruction)
    {
        rows.push_back(Choice("venue", "VENUE", kVenueNames, draft_.venue, "Three arenas and two combat circuits"));
        if (draft_.venue < 3)
            rows.push_back(Choice("format", "EVENT", {"FREE FOR ALL", "PLAYOFFS"}, draft_.playoff ? 1 : 0,
                                  "Fight the whole field or advance through head-to-head duels"));
        else
        {
            rows.push_back(Choice("rule", "VICTORY RULE", {"+10 SEC WITH NO KO", "1 KO TO WIN"}, draft_.qualify ? 1 : 0,
                                  "A knockout only counts when you put another car out of the race"));
            rows.push_back(Choice("laps", "LAPS", {"1", "2", "3"}, draft_.laps - 1, "Follow the gates in order"));
        }
        std::vector<std::string> opponents;
        for (int n = 1; n <= MaxOpponents(); ++n) opponents.push_back(std::to_string(n));
        rows.push_back(Choice("opponents", "OPPONENTS", opponents, draft_.opponents - 1,
                              "Choose one opponent for a duel or a full field for a pileup"));
        auto times = kTimeNames;
        times.push_back("RANDOM");
        const int time = draft_.timeOfDay == "random" ? int(kTimes.size()) : IndexOf(kTimes, draft_.timeOfDay);
        rows.push_back(Choice("time", "TIME OF DAY", times, time, "Random picks fresh lighting for each new match"));
        rows.push_back(Button("start", "START MATCH", draft_.venue >= 3 ? "Race for the line and score knockouts" :
                              "Keep your car running until every rival is out", t && !cars.empty()));
        rows.push_back(Button("back", "BACK", "Return to the game selector"));
        return rows;
    }
    std::vector<std::string> laps;
    for (int k = 1; k <= 20; ++k) laps.push_back(std::to_string(k));
    if (FromS1Pages() && draft_.mode == "quick") // NORMAL GAME's stand-in: Screamer 1's LAP NUMBER (OPTIONS page)
        rows.push_back(Info("LAPS", std::to_string(s1Profile_.laps) + "  (LAP NUMBER: SCREAMER OPTIONS)"));
    else if (draft_.mode != "join") rows.push_back(Choice("laps", "LAPS", laps, draft_.laps - 1, "Number of laps"));
    if (draft_.mode == "quick")
    {
        std::vector<std::string> opp;
        for (int k = 0; k <= MaxOpponents(); ++k) opp.push_back(std::to_string(k));
        rows.push_back(Choice("opponents", "OPPONENTS", opp, draft_.opponents, "AI cars on the grid"));
    }
    if (draft_.mode == "timetrial")
        rows.push_back(Choice("ghost", "GHOST", kOnOff, draft_.ghost ? 1 : 0,
                              "The translucent car of your best lap on this track with this car"));
    if (draft_.mode == "host")
    {
        MenuRow p;
        p.kind = Kind::Text;
        p.key = "port";
        p.label = "PORT";
        p.value = std::to_string(draft_.port);
        p.hint = "UDP port the others join (type digits, Backspace erases)";
        rows.push_back(p);
    }
    if (draft_.mode == "join" || draft_.mode == "online")
    {
        MenuRow p;
        p.kind = Kind::Text;
        p.key = "address";
        p.label = draft_.mode == "online" ? "LOBBY SERVER" : "HOST ADDRESS";
        p.value = draft_.address;
        p.hint = draft_.mode == "online" ? "Server:port or server:port/room. Match by track and laps."
                                         : "IP:PORT of the host (type it, Backspace erases); choose the host's track above";
        rows.push_back(p);
    }
    rows.push_back(Choice("time", "TIME OF DAY", kTimeNames, IndexOf(kTimes, draft_.timeOfDay),
                          "Track default uses the track's own sky"));
    rows.push_back(Choice("weather", "WEATHER", kWeatherNames, IndexOf(kWeathers, draft_.weather),
                          "Only rain wets the road. Fog brings fog banks."));
    const char* start = draft_.mode == "timetrial" ? "START TIME TRIAL" : draft_.mode == "host" ? "HOST THE RACE"
                      : draft_.mode == "join" ? "JOIN THE RACE" : draft_.mode == "online" ? "FIND A MATCH"
                      : draft_.mode == "split" ? "START SPLIT SCREEN" : "START RACE";
    rows.push_back(Button("start", start,
                          draft_.mode == "host" ? "The lobby waits for the others: Enter (pad Start) starts the countdown"
                                                : "Load the track and race",
                          t != nullptr && (draft_.mode != "host" || draft_.port > 0) &&
                          ((draft_.mode != "join" && draft_.mode != "online") || draft_.address.find(':') != std::string::npos)));
    rows.push_back(Button("back", "BACK", "Back"));
    return rows;
}

std::vector<MenuRow> Frontend::TourRows() const
{
    std::vector<MenuRow> rows;
    std::vector<std::string> names;
    for (const ContentRoute& r : index_->routes) names.push_back(Upper(r.title));
    rows.push_back(Choice("route", "ROUTE", names, draft_.route, "Left / Right: the routes on the world map"));
    rows.push_back(Choice("time", "TIME OF DAY", kTimeNames, IndexOf(kTimes, draft_.timeOfDay), "Start time of the run"));
    rows.push_back(Choice("weather", "WEATHER", kWeatherNames, IndexOf(kWeathers, draft_.weather), "Weather of the run"));
    rows.push_back(Info("DRIVER", "ARROWS / WASD DRIVE   SPACE HANDBRAKE   R RESET"));
    rows.push_back(Button("start", "START WORLD TOUR", "Course mode: legs, forks, the clock and the route map",
                          !index_->routes.empty()));
    rows.push_back(Button("back", "BACK", "Back"));
    return rows;
}

std::vector<MenuRow> Frontend::MultiplayerRows() const
{
    return {Button("host", "HOST A RACE", "Pick the track and car, open the lobby; the AI drives the free cars"),
            Button("join", "JOIN A RACE", "Type the host's address; pick the same track as the host"),
            Button("online", "ONLINE MATCH", "Find a compatible race or enter a shared room on a lobby server"),
            Button("split", "SPLIT SCREEN", "On this PC: P1 uses arrows. P2 uses WASD or a gamepad. Esc exits."),
            Info("NETWORK", "UP TO 7 PLAYERS"),
            Button("back", "BACK", "Back to game selection")};
}

std::vector<MenuRow> Frontend::OptionsRows() const
{
    return {Button("graphics", "GRAPHICS", "Quality preset, upscaling, vsync, display"),
            Button("game", "GAME", "HUD, camera and damage"),
            Button("time", "WEATHER AND TIME", "Default time of day, weather and day cycle of new races"),
            Button("assists", "ASSISTS", "Optional steering and braking help for Screamer 1 races"),
            Button("controls", "CONTROLS", "Keyboard and gamepad"),
            Button("audio", "AUDIO", "Music source and volume"),
            Button("menu", "MENU BACKDROP", "The 3D scene behind the menus"),
            Button("back", "BACK", "Save and go back")};
}

std::vector<MenuRow> Frontend::PageRows() const
{
    const FrontendSettings& s = *settings_;
    std::vector<MenuRow> rows;
    if (page_ == "graphics")
    {
        rows.push_back(Choice("preset", "QUALITY", {"LOW", "MEDIUM", "HIGH", "ULTRA"}, IndexOf(kPresets, s.preset),
                              "Low: no ray tracing or grass; Medium: no RT reflections; High: everything; Ultra: DLAA, finer blur"));
        rows.push_back(Choice("upscaling", "UPSCALING", kUpscalerNames, IndexOf(kUpscalers, s.upscaling),
                              "Auto follows the quality preset; DLSS needs an NVIDIA RTX GPU"));
        rows.push_back(Choice("vsync", "VSYNC", kOnOff, s.vsync ? 1 : 0, "Present with vertical sync"));
        rows.push_back(Choice("fullscreen", "DISPLAY", {"WINDOW", "FULLSCREEN"}, s.fullscreen ? 1 : 0,
                              "Borderless fullscreen: applies at the next start"));
    }
    else if (page_ == "game")
    {
        rows.push_back(Choice("hud", "HUD", kHudNames, IndexOf(kHuds, s.hud), "The original race screen, with or without the slight 3D"));
        rows.push_back(Choice("camera", "CAMERA", kCameraNames, IndexOf(kCameras, s.camera), "Starting camera (C changes it in the race)"));
        rows.push_back(Choice("damage", "DAMAGE", kOnOff, s.s1Damage ? 1 : 0,
                              "Show damage to cars and the track in Screamer 1 races and replays"));
    }
    else if (page_ == "time")
    {
        rows.push_back(Choice("time", "TIME OF DAY", kTimeNames, IndexOf(kTimes, s.timeOfDay), "Default of new races and of the menu backdrop"));
        rows.push_back(Choice("weather", "WEATHER", kWeatherNames, IndexOf(kWeathers, s.weather), "Default of new races and of the menu backdrop"));
        std::vector<std::string> periods;
        int selected = 0;
        for (int minutes : FrontendSettings::s1DayPeriods)
        {
            if (s.s1DayMinutes == minutes) selected = int(periods.size());
            periods.push_back(minutes ? std::to_string(minutes) + " MIN" : "OFF");
        }
        rows.push_back(Choice("cycle", "DAY CYCLE", periods, selected,
                              "Screamer 1 race minutes per day. Off holds the starting time."));
    }
    else if (page_ == "assists")
    {
        rows.push_back(Choice("steer", "STEERING ASSIST", kOnOff, s.s1SteeringAssist ? 1 : 0,
                              "Screamer 1 only. Gently steers toward the racing line."));
        rows.push_back(Choice("brake", "BRAKING ASSIST", kOnOff, s.s1BrakingAssist ? 1 : 0,
                              "Screamer 1 only. Brakes lightly for bends until you brake manually."));
    }
    else if (page_ == "controls")
    {
        for (int i = 0; i < DrivingBindings::Count; ++i)
        {
            const bool waiting = binding_ == i;
            rows.push_back(Button(DrivingBindings::names[i], DrivingBindings::labels[i],
                                  "Choose a new key or gamepad control. Shared keys swap places.",
                                  true, waiting ? bindingHint_ : s.bindings.Description(i)));
            rows.back().kind = Kind::Binding;
        }
        rows.push_back(Button("defaults", "RESTORE DEFAULTS", "Reset all six driving controls and the pad dead zone"));
        rows.push_back(Info("HANDBRAKE", "SPACE   |   B"));
        rows.push_back(Info("BACK ON THE ROAD", "R   |   Y, BACK"));
        rows.push_back(Info("PAUSE MENU", "ESC   |   START"));
        rows.push_back(Info("CAMERA / HUD", "C / H"));
        std::vector<std::string> dz;
        for (int k = 10; k <= 40; k += 2) dz.push_back("0." + std::to_string(k));
        rows.push_back(Choice("deadzone", "PAD DEADZONE", dz, int(std::lround((s.padDeadzone - 0.10f) / 0.02f)),
                              "Ignore stick movement inside this range while driving"));
    }
    else if (page_ == "audio")
    {
        rows.push_back(Choice("music", "MUSIC", kMusicNames, IndexOf(kMusic, s.music), "Play the CD tracks or use FM in Screamer without a CD"));
        MenuRow volume;
        volume.kind = Kind::Choice;
        volume.key = "volume";
        volume.label = "MUSIC VOLUME";
        volume.value = std::to_string(s.musicVolume);
        volume.index = s.musicVolume / 10;
        volume.count = 11;
        volume.hint = "Mute with OEM 3 + M in S1 races, M elsewhere";
        rows.push_back(volume);
        rows.push_back(Choice("engines", "CAR AUDIO", {"ORIGINAL", "ENHANCED"}, s.enhancedAudio ? 1 : 0,
                              "Enhanced uses throttle, car, camera and damage to shape the engine sounds"));
        rows.push_back(Info("SOUND EFFECTS", "SHARE THE MUSIC VOLUME"));
    }
    else // menu
    {
        rows.push_back(Choice("backdrop", "BACKDROP", {"TRACK ORBIT", "STATIC"}, s.backdrop == "static" ? 1 : 0,
                              "A slow orbit of a car racing on a track, or a still backdrop (lighter)"));
        std::vector<std::string> names;
        int sel = 0;
        for (size_t k = 0; k < index_->tracks.size(); ++k)
        {
            names.push_back(GameShort(index_->tracks[k].game) + "  " + index_->tracks[k].title);
            if (index_->tracks[k].id == s.backdropTrack) sel = int(k);
        }
        rows.push_back(Choice("backdropTrack", "BACKDROP TRACK", names, sel, "The track behind the menus (next time the menu opens)",
                              !names.empty()));
    }
    rows.push_back(Button("back", "BACK", "Save and go back"));
    return rows;
}

std::vector<MenuRow> Frontend::PickerRows() const
{
    std::vector<MenuRow> rows;
    if (PickerKind() == "car")
    {
        for (const std::string& c : DraftCars())
        {
            const ContentCar* cc = index_->Car(c);
            rows.push_back(Button("pick:" + c, cc ? cc->title : c, "Choose this car", true, cc ? cc->part : std::string()));
        }
        return rows;
    }
    std::string game;
    for (int k : DraftTracks())
    {
        const ContentTrack& t = index_->tracks[size_t(k)];
        if (draft_.section == "world" && t.game != game)
        {
            game = t.game;
            rows.push_back(Header(GameTitle(game)));
        }
        char len[32];
        std::snprintf(len, sizeof(len), "%.1f KM", t.lengthM / 1000.0f);
        rows.push_back(Button("pick:" + std::to_string(k), t.title, Upper(t.subtitle), true, len));
    }
    return rows;
}

CockpitAdjustment Frontend::CockpitView() const
{
    if (Screen() == ScreenId::CockpitSetup) return cockpitEdit_;
    const auto it = settings_->cockpit.find(cockpitModel_);
    return it == settings_->cockpit.end() ? CockpitAdjustment{} : it->second;
}

CockpitAdjustment::Axis Frontend::CockpitFocus() const
{
    if (cockpitModel_ < 0 || Screen() != ScreenId::CockpitSetup) return CockpitAdjustment::Count;
    const auto rows = CockpitRows();
    return size_t(Focus()) < rows.size() ? rows[Focus()].cockpitAxis : CockpitAdjustment::Count;
}

std::vector<MenuRow> Frontend::CockpitRows() const
{
    using C = CockpitAdjustment;
    std::vector<MenuRow> rows;
    auto axis = [&](C::Axis id, const char* label, const char* negative, const char* positive) {
        MenuRow r;
        r.kind = Kind::Choice;
        r.key = "axis-" + std::to_string(id);
        r.cockpitAxis = id;
        r.label = label;
        const int n = cockpitEdit_.steps[id];
        r.value = n == 0 ? "DEFAULT" : std::string(n < 0 ? negative : positive) + " " + std::to_string(std::abs(n));
        r.index = n + C::limit;
        r.count = C::limit * 2 + 1;
        rows.push_back(r);
    };
    axis(C::Height, "SEAT HEIGHT", "DOWN", "UP");
    axis(C::Reach, "SEAT POSITION", "BACK", "FORWARD");
    if (cockpitMirrors_ & C::Centre)
    {
        axis(C::CentreX, "INTERIOR MIRROR / PAN", "LEFT", "RIGHT");
        axis(C::CentreY, "INTERIOR MIRROR / TILT", "DOWN", "UP");
    }
    if (cockpitMirrors_ & C::Left)
    {
        axis(C::LeftX, "LEFT MIRROR / PAN", "LEFT", "RIGHT");
        axis(C::LeftY, "LEFT MIRROR / TILT", "DOWN", "UP");
    }
    if (cockpitMirrors_ & C::Right)
    {
        axis(C::RightX, "RIGHT MIRROR / PAN", "LEFT", "RIGHT");
        axis(C::RightY, "RIGHT MIRROR / TILT", "DOWN", "UP");
    }
    rows.push_back(Button("apply", cockpitSaveError_ ? "SAVE FAILED / RETRY" : "APPLY", ""));
    rows.push_back(Button("defaults", "RESTORE DEFAULTS", ""));
    rows.push_back(Button("cancel", "CANCEL", ""));
    return rows;
}

std::vector<MenuRow> Frontend::PauseRows() const
{
    const auto cockpit = Button("cockpit", "SEAT AND MIRRORS", "Adjust this car's cockpit view");
    if (S1Race() && cockpitModel_ >= 0)
        return {Button("resume", "RESUME", "Back to the race"), cockpit,
                Button("again", "RESTART OR EXIT", "Open the race retry prompt")};
    std::string cam = "chase";
    for (const std::wstring& a : launched_.args)
        if (a == L"interior" || a == L"orbit") cam = WideToUtf8(a);
        else if (a == L"static") cam = "trackside";
    std::vector<MenuRow> rows = {Button("resume", "RESUME", "Back to the race"),
            Button("restart", "RESTART", "The same race from the start"),
            Choice("camera", "CAMERA", kCameraNames, IndexOf(kCameras, pauseCamera_.empty() ? cam : pauseCamera_),
                   "Chase, interior (cockpit), trackside or orbit"),
            Button("options", "SETTINGS", "Settings (some apply to the next race)"),
            Button("menu", "QUIT TO MENU", "Leave the race"),
            Button("quit", "QUIT GAME", "Leave The Screamer Experience")};
    if (cockpitModel_ >= 0) rows.insert(rows.begin() + 3, cockpit);
    return rows;
}

std::vector<MenuRow> Frontend::ResultsRows() const
{
    return {Button("continue", "CONTINUE", "Back to the menu"), Button("restart", "RACE AGAIN", "The same race once more")};
}

// ---- Input ------------------------------------------------------------------------------------

void Frontend::Change(const MenuRow& row, int d)
{
    if (!row.enabled || row.kind != Kind::Choice || row.count <= 0) return;
    if (Screen() == ScreenId::CockpitSetup)
    {
        if (row.cockpitAxis != CockpitAdjustment::Count) cockpitEdit_.Nudge(row.cockpitAxis, d);
        return;
    }
    const int n = row.count;
    const int k = ((row.index + d) % n + n) % n;
    FrontendSettings& s = *settings_;
    const std::string& key = row.key;
    bool settingsChanged = false;
    if (Screen() == ScreenId::RaceSetup)
    {
        if (key == "track")
        {
            const std::vector<int> tracks = DraftTracks();
            if (!tracks.empty()) draft_.track = tracks[size_t(k)];
            const std::vector<std::string> cars = DraftCars();
            if (std::find(cars.begin(), cars.end(), draft_.car) == cars.end()) draft_.car = cars.empty() ? std::string() : cars[0];
            draft_.opponents = std::min(draft_.opponents, MaxOpponents());
        }
        else if (key == "car")
        {
            const std::vector<std::string> cars = DraftCars();
            if (!cars.empty()) draft_.car = cars[size_t(k)];
        }
        else if (key == "venue")
        {
            draft_.venue = k;
            if (k >= 3) draft_.playoff = false;
        }
        else if (key == "format") draft_.playoff = k == 1;
        else if (key == "rule") draft_.qualify = k == 1;
        else if (key == "laps") draft_.laps = k + 1;
        else if (key == "opponents") draft_.opponents = k + (draft_.mode == "destruction" ? 1 : 0);
        else if (key == "ghost") draft_.ghost = k == 1;
        else if (key == "time") draft_.timeOfDay = k == int(kTimes.size()) ? "random" : kTimes[size_t(k)];
        else if (key == "weather") draft_.weather = kWeathers[size_t(k)];
    }
    else if (Screen() == ScreenId::WorldTour)
    {
        if (key == "route") draft_.route = k;
        else if (key == "time") draft_.timeOfDay = kTimes[size_t(k)];
        else if (key == "weather") draft_.weather = kWeathers[size_t(k)];
    }
    else if (Screen() == ScreenId::Pause && key == "camera")
    {
        pauseCamera_ = kCameras[size_t(k)];
        Command(FrontendCommand::Kind::Camera, pauseCamera_);
    }
    else if (Screen() == ScreenId::OptionsPage)
    {
        settingsChanged = true;
        if (key == "preset") s.preset = kPresets[size_t(k)];
        else if (key == "upscaling") s.upscaling = kUpscalers[size_t(k)];
        else if (key == "vsync") s.vsync = k == 1;
        else if (key == "fullscreen") s.fullscreen = k == 1;
        else if (key == "hud") s.hud = kHuds[size_t(k)];
        else if (key == "camera") s.camera = kCameras[size_t(k)];
        else if (key == "damage") s.s1Damage = k == 1;
        else if (key == "time") s.timeOfDay = kTimes[size_t(k)];
        else if (key == "weather") s.weather = kWeathers[size_t(k)];
        else if (key == "cycle") s.s1DayMinutes = FrontendSettings::s1DayPeriods[k];
        else if (key == "steer") s.s1SteeringAssist = k == 1;
        else if (key == "brake") s.s1BrakingAssist = k == 1;
        else if (key == "deadzone") s.padDeadzone = 0.10f + 0.02f * float(k);
        else if (key == "music") s.music = kMusic[size_t(k)];
        else if (key == "volume")
        {
            // Between steps the row index already points at the next lower multiple of ten.
            s.musicVolume = (d < 0 && s.musicVolume % 10 ? row.index : k) * 10;
        }
        else if (key == "engines") s.enhancedAudio = k != 0;
        else if (key == "backdrop") s.backdrop = k == 1 ? "static" : "track";
        else if (key == "backdropTrack" && size_t(k) < index_->tracks.size()) s.backdropTrack = index_->tracks[size_t(k)].id;
        else settingsChanged = false;
    }
    if (settingsChanged) Command(FrontendCommand::Kind::Settings, key);
    FixFocus();
}

// Every departure for a game or the records screen uses the same pull-back and fade.
void Frontend::LeaveS1Pages(const std::string& destination)
{
    s1Leave_ = 0.0;
    s1LeaveTo_ = destination;
    s1Launched_ = false;
    Sound(S1Sfx::Leave);
}

void Frontend::Activate(const MenuRow& row)
{
    if (!row.enabled) return;
    const std::string& key = row.key;
    switch (Screen())
    {
    case ScreenId::Title:
        fromS1Main_ = false;
        if (key == "setup") Push(ScreenId::FirstRun);
        else if (key == "destruction")
        {
            StartDraft("s1", key);
            // The installed pack supplies the roster only. Do not select or
            // remember a championship track, lap count, record or ghost.
            for (int i : DraftTracks())
            {
                draft_.track = i;
                const auto cars = DraftCars();
                if (std::find(cars.begin(), cars.end(), draft_.car) == cars.end()) draft_.car = cars.front();
                draft_.opponents = MaxOpponents();
                draft_.laps = 2;
                draft_.venue = 0;
                draft_.qualify = draft_.playoff = false;
                draft_.timeOfDay = "noon";
                Push(ScreenId::RaceSetup);
                break;
            }
        }
        else if (key == "s1" && S1Original())
        {
            // Screamer 1 boots like the original: its intro over the rotation's attract race, then its main page.
            LaunchS1Attract();
        }
        // S2 requires a separate validated startup path even if its title row is enabled.
        else if (key == "s1" || key == "rally")
        {
            StartDraft(key, "quick");
            Push(ScreenId::Game);
        }
        else if (key == "multi") Push(ScreenId::Multiplayer);
        else if (key == "world")
        {
            StartDraft("world", "quick");
            Push(ScreenId::World);
        }
        else if (key == "settings" || key == "options") Push(ScreenId::Options);
        else if (key == "quit") Command(FrontendCommand::Kind::Quit);
        return;
    case ScreenId::FirstRun:
    {
        using Phase = SetupReport::Phase;
        const bool install = setup_.CanRequestInstall() &&
                             (key == "install-cpu" || (key == "install" && setup_.nvidia));
        if (key == "quit") { Command(FrontendCommand::Kind::Quit); return; }
        if (key == "generate" && setup_.CanGenerate()) { Command(FrontendCommand::Kind::Generate); return; }
        if (key == "back") { Pop(); return; }
        setup_.cdError.clear();
        if (key == "cd") { setup_.pickingCd = true; return; }
        if (key == "options" || key == "basic")
            setupOptions_ = key == "options";
        else if (key == "retry-install" && failedInstall_ != AutoInstall::None)
        {
            autoInstall_ = failedInstall_;
            failedInstall_ = AutoInstall::None;
            setup_.BeginDownload(setup_.phase == Phase::UpscalerFailed ? Phase::UpscalerDownload : Phase::PythonDownload);
        }
        else if (key == "browse-install" && setup_.CanPickAndInstall())
        {
            autoInstall_ = SetupCpu() ? AutoInstall::Cpu : AutoInstall::RealEsrgan;
            setup_.phase = Phase::Browse;
        }
        else if (key == "python" || key == "realesrgan")
            setup_.BeginDownload(key == "python" ? Phase::PythonDownload : Phase::UpscalerDownload);
        else if (key == "cpu")
        {
            SetupReport report = setup_;
            report.phase = Phase::CpuReady;
            SetSetup(report);
        }
        else if (key == "browse") setup_.phase = Phase::Browse;
        else if (key == "search") setup_.phase = Phase::Search;
        else if (key == "retry") setup_.phase = Phase::Retry;
        else if (key == "keep")
        {
            autoInstall_ = AutoInstall::None;
            setup_.phase = Phase::Result;
        }
        else if (key == "try") setup_.phase = Phase::Confirm;
        else if (key == "replace" && setup_.phase == Phase::Confirm && setup_.check.CanTry())
            SaveSetup(autoInstall_);
        else if ((install || key == "save") && setup_.check.status == OriginalStatus::Verified)
        {
            const AutoInstall request = !install ? AutoInstall::None :
                key == "install-cpu" ? AutoInstall::Cpu : AutoInstall::RealEsrgan;
            if (setup_.NeedsConfirmation())
            {
                autoInstall_ = request;
                setup_.phase = Phase::Confirm;
            }
            else SaveSetup(request);
        }
        stack_.back().focus = 0;
        return;
    }
    case ScreenId::S1Main:
        if (key == "normal") LeaveS1Pages(key);
        else if (key == "special") Push(ScreenId::S1Special); // its page (MENU1; increment 7a, measured)
        else if (key == "championship") Push(ScreenId::S1Champ);
        else if (key == "options") Push(ScreenId::S1Options);
        else if (key == "network") s1NetworkNotFound_ = true; // no network play (frozen): the original's message
        return;
    case ScreenId::S1Options:
        if (key == "detail") s1Profile_.NextDetail();
        else if (key == "difficulty")
        {
            difficultyLabel_ = -1;
            s1Profile_.NextDifficulty();
        }
        else if (key == "laps") s1Profile_.NextLaps();
        else if (key == "speech") s1Profile_.speech = !s1Profile_.speech;
        else if (key == "music") s1Profile_.music = !s1Profile_.music;
        else
        {
            Push(ScreenId::S1RecordsList); // VIEW RECORDS: its list page (MENU1, as every page that opens; measured)
            return;
        }
        Sound(S1Sfx::Value); // measured: MENU3 for every value changed
        if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
        return;
    case ScreenId::S1Champ:
        careerFocus_ = Focus();
        resumeCareer_ = key == "resume";
        LeaveS1Pages("championship");
        return;
    case ScreenId::S1Special:
        s1SpecialFocus_ = Focus();
        if (key == "attack") Push(ScreenId::S1Attack);
        else LeaveS1Pages(key);
        return;
    case ScreenId::S1Attack:
        // NEW / RESUME: the pages are left (the camera's pull-back, the 0.5 s fade-out; MENU4, measured), then the name ring.
        s1AttackResume_ = key == "resume";
        s1AttackFocus_ = Focus();
        LeaveS1Pages("attack");
        return;
    case ScreenId::S1RecordsList:
        // A track: the pages are left (the camera pulled back, the page faded out over 0.5 s; MENU4: measured), then the
        // track's records screen opens (Tick).
        s1RecordsTrack_ = std::clamp(std::atoi(key.c_str() + 5), 1, S1Profile::kTracks);
        LeaveS1Pages("records");
        return;
    case ScreenId::S1Name:
    {
        // ENTER: the name is kept in Screamer 1's profile, TRACK SELECTION opens on the last track raced (measured:
        // silent).
        s1Profile_.name = s1Name_.name;
        if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
        if (s1Game_ == "championship")
        {
            BeginCareer();
            return;
        }
        OpenS1Track(S1InitialTrack());
        Push(ScreenId::S1Track);
        return;
    }
    case ScreenId::S1Track: S1TrackEnter(); return;
    case ScreenId::Game:
        if (key == "quick" || key == "timetrial")
        {
            StartDraft(draft_.section, key);
            Push(ScreenId::RaceSetup);
        }
        else if (key == "look") Change(row, 1);
        else if (key == "back") Pop();
        return;
    case ScreenId::World:
        if (key == "tour")
        {
            StartDraft("world", "quick");
            Push(ScreenId::WorldTour);
        }
        else if (key == "quick" || key == "timetrial")
        {
            StartDraft("world", key);
            Push(ScreenId::RaceSetup);
        }
        else if (key == "multi") Push(ScreenId::Multiplayer);
        else if (key == "back") Pop();
        return;
    case ScreenId::RaceSetup:
        if (key == "track" || key == "car")
        {
            // The list opens on the current choice.
            Push(ScreenId::Picker, key);
            const std::string cur = "pick:" + (key == "car" ? draft_.car : std::to_string(draft_.track));
            const std::vector<MenuRow> rows = Rows();
            for (size_t i = 0; i < rows.size(); ++i)
                if (rows[i].key == cur) stack_.back().focus = int(i);
        }
        else if (row.kind == Kind::Choice) Change(row, 1);
        else if (key == "start")
        {
            launch_ = BuildLaunch();
            if (launch_.args.empty()) return;
            if (draft_.mode != "destruction") SaveDraft();
            Command(FrontendCommand::Kind::Launch);
        }
        else if (key == "back") Pop();
        return;
    case ScreenId::WorldTour:
        if (key == "start")
        {
            launch_ = BuildWorldTour();
            if (launch_.args.empty()) return;
            SaveDraft();
            Command(FrontendCommand::Kind::Launch);
        }
        else if (row.kind == Kind::Choice) Change(row, 1);
        else if (key == "back") Pop();
        return;
    case ScreenId::Multiplayer:
        if (key == "host" || key == "join" || key == "online" || key == "split")
        {
            StartDraft("s1", key);
            Push(ScreenId::RaceSetup);
        }
        else if (key == "back") Pop();
        return;
    case ScreenId::Options:
        if (key == "back")
        {
            SaveSettings();
            Pop();
        }
        else
        {
            page_ = key;
            Push(ScreenId::OptionsPage);
        }
        return;
    case ScreenId::OptionsPage:
        if (page_ == "controls")
        {
            for (int i = 0; i < DrivingBindings::Count; ++i)
                if (key == DrivingBindings::names[i])
                {
                    binding_ = i;
                    bindingHint_ = "PRESS KEY OR PAD";
                    return;
                }
            if (key == "defaults")
            {
                settings_->bindings = {};
                settings_->padDeadzone = FrontendSettings{}.padDeadzone;
                SaveSettings();
                Command(FrontendCommand::Kind::Settings, "controls");
                return;
            }
        }
        if (key == "back")
        {
            SaveSettings();
            Pop();
        }
        else if (row.kind == Kind::Choice) Change(row, 1);
        return;
    case ScreenId::Picker:
        if (key.rfind("pick:", 0) == 0)
        {
            const std::string v = key.substr(5);
            if (PickerKind() == "car") draft_.car = v;
            else
            {
                draft_.track = std::atoi(v.c_str());
                const std::vector<std::string> cars = DraftCars();
                if (std::find(cars.begin(), cars.end(), draft_.car) == cars.end())
                    draft_.car = cars.empty() ? std::string() : cars[0];
                draft_.opponents = std::min(draft_.opponents, MaxOpponents());
            }
            Pop();
        }
        return;
    case ScreenId::CockpitSetup:
        if (key == "apply" && cockpitModel_ >= 0)
        {
            FrontendSettings next = *settings_;
            if (cockpitEdit_.steps == CockpitAdjustment{}.steps) next.cockpit.erase(cockpitModel_);
            else next.cockpit[cockpitModel_] = cockpitEdit_;
            cockpitSaveError_ = !settingsPath_.empty() && !next.Save(settingsPath_);
            if (cockpitSaveError_) return;
            *settings_ = std::move(next);
            Pop();
        }
        else if (key == "cancel") Pop();
        else if (key == "defaults") cockpitEdit_ = {};
        return;
    case ScreenId::Pause:
        if (key == "resume")
        {
            stack_.clear();
            Command(FrontendCommand::Kind::Resume);
        }
        else if (key == "again" && S1Race()) OpenS1PlayAgain();
        else if (key == "restart") Command(FrontendCommand::Kind::Restart);
        else if (key == "cockpit" && cockpitModel_ >= 0)
        {
            cockpitEdit_ = CockpitView();
            cockpitSaveError_ = false;
            Push(ScreenId::CockpitSetup);
        }
        else if (key == "camera") Change(row, 1);
        else if (key == "options") Push(ScreenId::Options);
        else if (key == "menu") Command(FrontendCommand::Kind::QuitToMenu);
        else if (key == "quit") Command(FrontendCommand::Kind::Quit);
        return;
    case ScreenId::Results:
        if (key == "continue") Command(FrontendCommand::Kind::QuitToMenu);
        else if (key == "restart") Command(FrontendCommand::Kind::Restart);
        return;
    case ScreenId::Loading: return;
    case ScreenId::S1Loading:
    case ScreenId::S1PlayAgain: return; // their keys: Handle
    }
}

void Frontend::Handle(const MenuEvent& e)
{
    if (BindingControl())
    {
        if (e.action == MenuAction::Back || e.action == MenuAction::Pause)
            binding_ = -1;
        else if (!e.repeat && (e.action == MenuAction::BindKey || e.action == MenuAction::BindPad))
        {
            using Result = DrivingBindings::Result;
            const auto result = settings_->bindings.Assign(binding_, e.action == MenuAction::BindPad, e.control);
            if (result == Result::Assigned)
            {
                binding_ = -1;
                SaveSettings();
                Command(FrontendCommand::Kind::Settings, "controls");
            }
            else bindingHint_ = result == Result::Conflict ? "ALREADY IN USE"
                                                           : "RESERVED";
        }
        return;
    }
    if (e.action == MenuAction::Settings)
    {
        if (e.repeat || S1Leaving() || Screen() == ScreenId::Loading || Screen() == ScreenId::S1Loading ||
            (Screen() == ScreenId::FirstRun && setup_.Busy()) ||
            (Screen() == ScreenId::S1PlayAgain && (!s1Again_.Asked() || s1Again_.Leaving()))) return;
        if (Screen() == ScreenId::Options || Screen() == ScreenId::OptionsPage)
        {
            SaveSettings();
            if (Screen() == ScreenId::OptionsPage) Pop();
            Pop();
        }
        else if (Active() || inRace_) Push(ScreenId::Options);
        return;
    }
    if (S1ReplaySession() && stack_.empty())
    {
        // A kept replay (increment 6, measured): ESC leaves it (main.cpp: the picture stops, then the fade); ENTER and the
        // rest do nothing.
        if (e.action == MenuAction::Pause || e.action == MenuAction::Back) s1ReplayLeave_ = true;
        return;
    }
    if (e.action == MenuAction::CockpitPause)
    {
        if (inRace_ && stack_.empty() && cockpitModel_ >= 0) OpenPause();
        else if (Screen() == ScreenId::Pause && cockpitModel_ >= 0) Handle(MenuEvent{MenuAction::Back});
        return;
    }
    if (e.action == MenuAction::Pause && inRace_ && stack_.empty())
    {
        // A live fitted cockpit offers resume and adjustments before the
        // original question. Race ends and replay exits keep their own flow.
        if (S1Race() && cockpitModel_ < 0) OpenS1PlayAgain();
        else OpenPause();
        return;
    }
    if (stack_.empty() || Screen() == ScreenId::Loading || Screen() == ScreenId::S1Loading) return;
    // Holding Enter across a page transition must not apply another setting or restart.
    if (e.repeat && e.action == MenuAction::Accept &&
        (Screen() == ScreenId::Title || Screen() == ScreenId::FirstRun ||
         Screen() == ScreenId::Options || Screen() == ScreenId::OptionsPage ||
         Screen() == ScreenId::Pause || Screen() == ScreenId::CockpitSetup || Screen() == ScreenId::Results)) return;
    if (Screen() == ScreenId::FirstRun && setup_.Downloading())
    {
        if (e.action == MenuAction::Back) setup_.cancelDownload = true;
        return;
    }
    if (Screen() == ScreenId::S1PlayAgain)
    {
        // UP / DOWN choose, ENTER leaves with the choice, ESC with NO; no
        // wrap, nothing before the question is up or once the fade has begun.
        const MenuAction a = e.action;
        if ((a == MenuAction::Point || a == MenuAction::Click) && (e.row == 0 || e.row == 1))
        {
            if (e.row == 0) s1Again_.Up();
            else s1Again_.Down();
            if (a == MenuAction::Click) s1Again_.Accept();
        }
        else if (a == MenuAction::Up) s1Again_.Up();
        else if (a == MenuAction::Down) s1Again_.Down();
        else if (a == MenuAction::Accept) s1Again_.Accept();
        else if (a == MenuAction::Back || a == MenuAction::Pause) s1Again_.Escape();
        stack_.back().focus = s1Again_.Chosen() == S1PlayAgain::Choice::Yes ? 0 : 1;
        return;
    }
    if (IsS1Page(Screen()))
    {
        if (s1Leave_ >= 0.0) return; // the page is fading out (attract race, game screen): no more input
        s1Idle_ = std::min(s1Idle_, s1intro::kMenuFadeIn); // any input: the full idle time runs again
        if (e.action != MenuAction::None && e.action != MenuAction::Point) s1NetworkNotFound_ = false; // until the next key
    }
    // The menu pages, pickers and record detail share a prefix. Navigation still acts normally.
    if (e.action == MenuAction::Char && IsS1Scene(Screen()))
    {
        S1MenuWords(); // ensure the table is loaded even before the first frame is drawn
        if (s1TypedWords_.Type(e.ch, [this](size_t row) { ApplyS1Word(row); }, e.repeat)) Sound(S1Sfx::Cheat);
    }
    if (Screen() == ScreenId::S1Career)
    {
        // Escape has always reached career preparation even on a keyboard repeat.
        if (!e.repeat || e.action == MenuAction::Back) CareerInput(e.action);
        return;
    }
    if (Screen() == ScreenId::S1Car)
    {
        // The car row takes the original's keys only. A move sounds MENU7; refused presses (the ends, too soon after a
        // move, a held key's repeats: measured, a 1.5 s hold moved once) are silent; ENTER is silent (LOADING, or the
        // remaster's refusal line); ESC goes back to the track row, silent (measured).
        const MenuAction a = e.action == MenuAction::Pause ? MenuAction::Back : e.action;
        if (a == MenuAction::None || a == MenuAction::Point || a == MenuAction::Click || a == MenuAction::Char) return;
        if ((a == MenuAction::Left || a == MenuAction::Right) && e.repeat) return;
        if ((a == MenuAction::Left && s1Car_.Left()) || (a == MenuAction::Right && s1Car_.Right())) Sound(S1Sfx::Pick);
        else if (a == MenuAction::Accept) S1CarEnter();
        else if (a == MenuAction::Back) Pop();
        if (!stack_.empty() && Screen() == ScreenId::S1Car) stack_.back().focus = s1Car_.index;
        return;
    }
    if (Screen() == ScreenId::S1Records)
    {
        // Only totals are selectable. Clicking one uses the same replay check as ENTER.
        const MenuAction a = e.action == MenuAction::Pause ? MenuAction::Back : e.action;
        if (a != MenuAction::None && a != MenuAction::Point) s1RecordsLine_.clear(); // the refusal line: until the next key
        if ((a == MenuAction::Point || a == MenuAction::Click) && e.row >= 0 && e.row < s1records::kRows)
        {
            s1RecordRow_ = e.row;
            if (a == MenuAction::Click && s1Profile_.Records(s1RecordsTrack_).totals[s1RecordRow_].replay > 0)
                S1RecordsEnter();
        }
        else if (a == MenuAction::Up && s1RecordRow_ > 0)
        {
            --s1RecordRow_;
            Sound(S1Sfx::RecordRow);
        }
        else if (a == MenuAction::Down && s1RecordRow_ + 1 < s1records::kRows)
        {
            ++s1RecordRow_;
            Sound(S1Sfx::RecordRow);
        }
        else if (a == MenuAction::Accept && s1Profile_.Records(s1RecordsTrack_).totals[s1RecordRow_].replay > 0)
            S1RecordsEnter();
        else if (a == MenuAction::Back) Pop();
        if (!stack_.empty() && Screen() == ScreenId::S1Records) stack_.back().focus = s1RecordRow_;
        return;
    }
    if (Screen() == ScreenId::S1Name || Screen() == ScreenId::S1Track)
    {
        const MenuAction a = e.action == MenuAction::Pause ? MenuAction::Back : e.action;
        if (Screen() == ScreenId::S1Name)
        {
            // Clicking an initial edits that position. Hover alone must not change the
            // destination of a letter while moving between the initials and the ring.
            if (a == MenuAction::Click && e.row >= 0 && e.row < int(s1Name_.name.size()) && s1Name_.position != e.row)
            {
                s1Name_.position = e.row;
                Sound(S1Sfx::NamePosition);
            }
            else if (a == MenuAction::RingLetter && s1Name_.Pick(e.row)) Sound(S1Sfx::NameLetter);
            else if (a == MenuAction::Up && s1Name_.Up()) Sound(S1Sfx::NamePosition);         // MENU6
            else if (a == MenuAction::Down && s1Name_.Down()) Sound(S1Sfx::NamePosition);
            else if (a == MenuAction::Left || a == MenuAction::Right)
            {
                s1Name_.Turn(a == MenuAction::Left ? -1 : 1);
                Sound(S1Sfx::NameLetter); // silent in the original (measured)
            }
            else if (a == MenuAction::Accept) Activate(Button("name", s1Name_.name, ""));
            else if (a == MenuAction::Back)
            {
                // Back to the main page (MENU1: a page opens, measured); the name is kept as entered (measured: the
                // ring opens with it again).
                s1Profile_.name = s1Name_.name;
                if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
                Pop();
            }
            if (!stack_.empty() && Screen() == ScreenId::S1Name) stack_.back().focus = s1Name_.position;
        }
        else
        {
            const size_t next = size_t(s1Track_.index + 1);
            const bool canAdvance = s1ReverseTest_ || (next < s1Track_.tracks.size() &&
                                                       s1Track_.tracks[next] <= s1Profile_.UnlockedTracks());
            if ((a == MenuAction::Left && s1Track_.Left()) || (a == MenuAction::Right && canAdvance && s1Track_.Right()))
                Sound(S1Sfx::Pick); // MENU7 for every move; refused presses (the ends, the slide) are silent
            else if (a == MenuAction::Accept) Activate(Button("track", S1TrackName(s1Track_.Track()), ""));
            else if (a == MenuAction::Back)
            {
                if (s1Game_ == "normal" && s1Track_.Track() > 0) s1Profile_.track = s1Track_.Track();
                Pop();
            }
            if (!stack_.empty() && Screen() == ScreenId::S1Track) stack_.back().focus = s1Track_.index;
        }
        return;
    }
    const std::vector<MenuRow> rows = Rows();
    int& focus = stack_.back().focus;
    const MenuRow* row = focus >= 0 && size_t(focus) < rows.size() ? &rows[size_t(focus)] : nullptr;
    // Pause on a menu: Esc / Start close the pause menu, else they go back one screen.
    const MenuAction action = e.action == MenuAction::Pause ? MenuAction::Back : e.action;
    const bool s1Page = IsS1Page(Screen());
    const int focusBefore = focus;
    switch (action)
    {
    case MenuAction::Up: MoveFocus(-1); break;
    case MenuAction::Down: MoveFocus(1); break;
    case MenuAction::PagePrev:
    case MenuAction::PageNext:
        // Pickers: a page of rows; elsewhere the first / last row.
        for (int i = 0; i < (Screen() == ScreenId::Picker ? 8 : 64); ++i) MoveFocus(e.action == MenuAction::PagePrev ? -1 : 1);
        break;
    case MenuAction::Left:
    case MenuAction::Right:
        if (row) Change(*row, e.action == MenuAction::Left ? -1 : 1);
        break;
    case MenuAction::Accept:
        if (row && (!e.repeat || row->kind != Kind::Binding)) Activate(*row);
        break;
    case MenuAction::Char:
        if (row && row->kind == Kind::Text)
        {
            const char c = e.ch;
            if (row->key == "port" && c >= '0' && c <= '9')
            {
                const int v = draft_.port * 10 + (c - '0');
                draft_.port = v > 65535 ? (c - '0') : v;
            }
            else if (row->key == "address" && draft_.address.size() < 48 &&
                     (std::isalnum(static_cast<unsigned char>(c)) || c == '.' || c == ':' || c == '-' || (draft_.mode == "online" && c == '/')))
                draft_.address += c;
        }
        break;
    case MenuAction::Erase:
        if (s1Page) break; // Backspace leaves a partial word and the current menu page in place.
        if (row && row->kind == Kind::Text)
        {
            if (row->key == "port") draft_.port /= 10;
            else if (!draft_.address.empty()) draft_.address.pop_back();
            break;
        }
        [[fallthrough]];
    case MenuAction::Back:
        // A held Escape or Backspace must not leave the next settings page or
        // move the selector to Quit. Editable rows have handled Erase above.
        if (e.repeat && (Screen() == ScreenId::Title || Screen() == ScreenId::Options ||
                         Screen() == ScreenId::OptionsPage)) break;
        if (Screen() == ScreenId::FirstRun && setup_.phase == SetupReport::Phase::Confirm)
        {
            autoInstall_ = AutoInstall::None;
            setup_.phase = SetupReport::Phase::Result;
            focus = 0;
        }
        else if (Screen() == ScreenId::FirstRun && setupOptions_ && !setup_.Busy())
        {
            setupOptions_ = false;
            focus = 0;
        }
        else if (Screen() == ScreenId::Pause)
        {
            stack_.clear();
            Command(FrontendCommand::Kind::Resume);
        }
        else if (Screen() == ScreenId::Results) Command(FrontendCommand::Kind::QuitToMenu);
        else if (Screen() == ScreenId::S1Main)
        {
            // The original leaves the game here; the remaster goes back to the game selector.
            if (liveCareer_)
            {
                s1Profile_.SaveCareer(*liveCareer_);
                if (!s1ProfilePath_.empty()) s1Profile_.Save(s1ProfilePath_);
            }
            s1Exit_ = true;
            Command(FrontendCommand::Kind::QuitToMenu);
        }
        else if (Screen() == ScreenId::S1Options || Screen() == ScreenId::S1Champ || Screen() == ScreenId::S1RecordsList ||
                 Screen() == ScreenId::S1Special || Screen() == ScreenId::S1Attack)
            Pop(); // back on the item that opened it (SPECIAL MODES to the main page, NEW / RESUME to SPECIAL MODES: measured)
        else if (Screen() == ScreenId::Title)
        {
            for (size_t i = 0; i < rows.size(); ++i)
                if (rows[i].key == "quit") focus = int(i);
        }
        else if (Screen() == ScreenId::Options || Screen() == ScreenId::OptionsPage)
        {
            SaveSettings();
            Pop();
        }
        else Pop();
        break;
    case MenuAction::Point:
        if (e.row >= 0 && size_t(e.row) < rows.size() && rows[size_t(e.row)].Selectable()) focus = e.row;
        return; // not an original action: no sound
    case MenuAction::Click:
        if (e.row >= 0 && size_t(e.row) < rows.size() && rows[size_t(e.row)].Selectable())
        {
            focus = e.row;
            const MenuRow& r = rows[size_t(e.row)];
            if (e.part != 0 && r.kind == Kind::Choice) Change(r, e.part);
            else Activate(r);
        }
        break;
    default: break;
    }
    // Measured: the chosen line moving sounds MENU2; none at the ends of a list (the line stays).
    if (s1Page && (action == MenuAction::Up || action == MenuAction::Down || action == MenuAction::PagePrev ||
                   action == MenuAction::PageNext) && !stack_.empty() && IsS1Page(Screen()) && stack_.back().focus != focusBefore)
        Sound(S1Sfx::Line);
    // TIME ATTACK's NEW / RESUME keeps its chosen line (increment 7a, measured).
    if (!stack_.empty() && Screen() == ScreenId::S1Attack) s1AttackFocus_ = stack_.back().focus;
}

std::string Frontend::DumpScreen() const
{
    std::string s = "[" + Title() + "]";
    const std::string sub = Subtitle();
    if (!sub.empty()) s += " " + sub;
    s += "\n";
    const std::vector<MenuRow> rows = Rows();
    for (size_t i = 0; i < rows.size(); ++i)
    {
        const MenuRow& r = rows[i];
        s += int(i) == Focus() ? " > " : "   ";
        if (r.kind == Kind::Header) s += "-- ";
        s += r.label;
        if (!r.value.empty()) s += ": " + r.value;
        if (!r.enabled && r.kind != Kind::Header && r.kind != Kind::Info) s += "  (disabled)";
        s += "\n";
    }
    return s;
}

// ---- Scripts ----------------------------------------------------------------------------------

bool LoadMenuScript(const std::wstring& path, std::vector<MenuScriptLine>& lines, bool timed)
{
    std::ifstream f(path);
    if (!f)
    {
        LogError("Cannot open the menu script %s", WideToUtf8(path).c_str());
        return false;
    }
    std::string text;
    while (std::getline(f, text))
    {
        const size_t hash = text.find('#');
        if (hash != std::string::npos) text.resize(hash);
        std::istringstream in(text);
        MenuScriptLine l;
        if (timed && !(in >> l.t)) continue;
        if (!(in >> l.verb)) continue;
        std::getline(in, l.arg);
        const size_t a = l.arg.find_first_not_of(" \t");
        l.arg = a == std::string::npos ? std::string() : l.arg.substr(a);
        while (!l.arg.empty() && (l.arg.back() == ' ' || l.arg.back() == '\t' || l.arg.back() == '\r')) l.arg.pop_back();
        static const char* counted[] = {"up", "down", "left", "right", "accept", "back", "pause", "prev", "next", "erase",
                                        "held-left", "held-right", "held-accept", "held-back", "held-erase"};
        for (const char* c : counted)
            if (l.verb == c && !l.arg.empty() && std::isdigit(static_cast<unsigned char>(l.arg[0]))) l.count = std::atoi(l.arg.c_str());
        lines.push_back(l);
    }
    if (timed)
        std::stable_sort(lines.begin(), lines.end(), [](const MenuScriptLine& a, const MenuScriptLine& b) { return a.t < b.t; });
    return true;
}

std::vector<MenuEvent> ScriptEvents(const MenuScriptLine& l)
{
    std::vector<MenuEvent> out;
    MenuAction a = MenuAction::None;
    const std::string& v = l.verb;
    if (v == "up") a = MenuAction::Up;
    else if (v == "down") a = MenuAction::Down;
    else if (v == "left" || v == "held-left") a = MenuAction::Left;
    else if (v == "right" || v == "held-right") a = MenuAction::Right;
    else if (v == "accept" || v == "held-accept") a = MenuAction::Accept;
    else if (v == "back" || v == "held-back") a = MenuAction::Back;
    else if (v == "pause") a = MenuAction::Pause;
    else if (v == "settings") a = MenuAction::Settings;
    else if (v == "cockpit-pause") a = MenuAction::CockpitPause;
    else if (v == "prev") a = MenuAction::PagePrev;
    else if (v == "next") a = MenuAction::PageNext;
    else if (v == "erase" || v == "held-erase") a = MenuAction::Erase;
    if (a != MenuAction::None)
    {
        const bool repeat = v.compare(0, 5, "held-") == 0;
        for (int i = 0; i < std::max(1, l.count); ++i) out.push_back(MenuEvent{a, 0, -1, 0, repeat});
        return out;
    }
    if (v == "bind-key" || v == "bind-pad")
    {
        MenuEvent e{v == "bind-key" ? MenuAction::BindKey : MenuAction::BindPad};
        if (v == "bind-key") e.control = l.arg.size() == 1 ? int(l.arg[0]) : std::atoi(l.arg.c_str());
        else
            for (int i = 0; i < DrivingBindings::PadCount; ++i)
                if (l.arg == DrivingBindings::pads[i]) e.control = i;
        out.push_back(e);
    }
    else if (v == "type")
        for (char c : l.arg) out.push_back(MenuEvent{MenuAction::Char, c, -1, 0});
    else if (v == "click" || v == "point")
    {
        std::istringstream in(l.arg);
        MenuEvent e;
        e.action = v == "click" ? MenuAction::Click : MenuAction::Point;
        in >> e.row >> e.part;
        out.push_back(e);
    }
    return out;
}
