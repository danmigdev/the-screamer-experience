// Headless checks of the front end (no window, no device): --menu-test runs a scripted input
// sequence with expectations (tests\menu\*.txt), --menu-preview writes CPU previews of every
// screen (src/MenuView.cpp).

#include "Frontend.h"
#include "FrontEndPack.h"
#include "Json.h"
#include "MenuView.h"
#include "Records.h"
#include "S1Attack.h"
#include "S1Replay.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <sstream>

namespace
{
bool FocusRow(Frontend& fe, const std::string& key, MenuAction action = MenuAction::Point)
{
    const auto rows = fe.Rows();
    for (size_t i = 0; i < rows.size(); ++i)
        if (rows[i].key == key)
        {
            fe.Handle(MenuEvent{action, 0, int(i), 0});
            return true;
        }
    return false;
}

std::vector<std::string> Words(const std::string& s)
{
    std::vector<std::string> w;
    std::istringstream in(s);
    std::string x;
    while (in >> x) w.push_back(x);
    return w;
}

std::string Lower(std::string s)
{
    for (char& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return s;
}

const char* CommandName(FrontendCommand::Kind k)
{
    switch (k)
    {
    case FrontendCommand::Kind::None: return "none";
    case FrontendCommand::Kind::Launch: return "launch";
    case FrontendCommand::Kind::Resume: return "resume";
    case FrontendCommand::Kind::Restart: return "restart";
    case FrontendCommand::Kind::QuitToMenu: return "menu";
    case FrontendCommand::Kind::Quit: return "quit";
    case FrontendCommand::Kind::Generate: return "generate";
    case FrontendCommand::Kind::Camera: return "camera";
    case FrontendCommand::Kind::Settings: return "settings";
    }
    return "?";
}

// Every check of a settings round trip: save, load into fresh settings, compare; and a file
// with unknown keys and bad values keeps the defaults for those.
bool SettingsRoundTrip(const FrontendSettings& s, const std::wstring& file, std::string& why)
{
    if (!s.Save(file))
    {
        why = "cannot save";
        return false;
    }
    FrontendSettings back;
    if (!back.Load(file))
    {
        why = "cannot load";
        return false;
    }
    if (!(back == s))
    {
        why = "loaded settings differ from the saved ones";
        return false;
    }
    FrontendSettings bad;
    if (!bad.FromJson("{\"graphics\":{\"preset\":\"insane\",\"vsync\":3},\"audio\":{\"music_volume\":250},\"zzz\":1}"))
    {
        why = "a valid JSON with bad values was refused";
        return false;
    }
    if (bad.preset != "high" || !bad.vsync || bad.musicVolume != 100)
    {
        why = "bad values were not replaced by the defaults / clamped";
        return false;
    }
    FrontendSettings broken;
    if (broken.FromJson("{ not json"))
    {
        why = "broken JSON accepted";
        return false;
    }
    return true;
}
} // namespace

int RunMenuTest(const std::wstring& scriptPath, const std::wstring& indexPath, const std::wstring& settingsPath,
                bool unlockS1, const s1championship::TestResults& forced)
{
    std::vector<MenuScriptLine> lines;
    if (!LoadMenuScript(scriptPath, lines, false)) return 1;
    ContentIndex index;
    std::string err;
    const std::wstring ip = indexPath.empty() ? ContentIndex::FindDefault() : indexPath;
    if (ip.empty() || !index.Load(ip, &err)) LogWarn("Menu test: no content index (%s)", err.c_str());
    else LogInfo("Menu test: content index %s: %s", WideToUtf8(ip).c_str(), index.Summary().c_str());
    // Scripts deliberately damage recordings. Never use the player's files next to --settings.
    namespace fs = std::filesystem;
    const auto dir = fs::temp_directory_path() / (L"tse-menu-" + std::to_wstring(GetCurrentProcessId()) +
                                                   L"-" + std::to_wstring(GetTickCount64()));
    if (!fs::create_directory(dir)) return 1;
    const std::wstring file = settingsPath.empty() ? (dir / "settings.json").wstring() : settingsPath;
    const std::wstring profile = (dir / "s1_profile.json").wstring();
    FrontendSettings settings;
    Frontend fe;
    fe.recordsFile = (dir / "records.json").wstring();
    fe.Init(&index, &settings, file, profile);
    if (unlockS1) fe.UnlockS1ForSession();
    fe.SetChampionshipTestResults(forced);
    fe.EnterMenu();
    int failures = 0, checks = 0;
    FrontendCommand last;
    auto fail = [&](const MenuScriptLine& l, const std::string& why) {
        ++failures;
        LogError("Menu test FAILED: '%s %s': %s\n%s", l.verb.c_str(), l.arg.c_str(), why.c_str(), fe.DumpScreen().c_str());
    };
    auto argValue = [&](const std::string& token, std::string& value) {
        const std::vector<std::wstring>& a = fe.Launch().args;
        for (size_t i = 0; i < a.size(); ++i)
            if (WideToUtf8(a[i]) == token)
            {
                value = i + 1 < a.size() ? WideToUtf8(a[i + 1]) : std::string();
                return true;
            }
        return false;
    };
    for (const MenuScriptLine& l : lines)
    {
        const std::vector<MenuEvent> events = ScriptEvents(l);
        if (!events.empty())
        {
            for (const MenuEvent& e : events) fe.Handle(e);
            continue;
        }
        const std::vector<std::string> w = Words(l.arg);
        if (l.verb == "print") std::printf("%s", fe.DumpScreen().c_str());
        else if (l.verb == "wait") {}
        else if (l.verb == "setup-folder" && fe.Screen() == ScreenId::FirstRun)
        {
            // Supply a local choice without a shell dialog.
            SetupReport report = CheckSetupFolders({std::filesystem::absolute(std::filesystem::u8path(l.arg))});
            report.nvidia = fe.Setup().nvidia;
            fe.SetSetup(report);
        }
        else if (l.verb == "setup-cancel-folder" && fe.Screen() == ScreenId::FirstRun &&
                 fe.Setup().phase == SetupReport::Phase::Browse)
        {
            SetupReport report = fe.Setup();
            report.phase = SetupReport::Phase::Result;
            fe.SetSetup(report);
        }
        else if (l.verb == "setup-cue" && fe.Screen() == ScreenId::FirstRun && fe.Setup().pickingCd)
        {
            SetupReport report = fe.Setup();
            report.ChooseCd(l.arg.empty() ? std::filesystem::path{} : std::filesystem::absolute(std::filesystem::u8path(l.arg)));
            fe.SetSetup(report);
        }
        else if (l.verb == "setup-wait" && fe.Screen() == ScreenId::FirstRun &&
                 fe.Setup().phase != SetupReport::Phase::Browse && !fe.Setup().pickingCd)
        {
            // Drive the asynchronous job without launching a shell dialog.
            SetupJob job;
            while (fe.Setup().Busy())
            {
                job.Update(fe, nullptr, fe.Setup().nvidia);
                if (l.arg == "cancel" && fe.Setup().Downloading() && fe.Setup().downloaded)
                    fe.Handle(MenuEvent{MenuAction::Back});
                Sleep(1);
            }
        }
        else if (l.verb == "setup-tool-ready" && fe.Screen() == ScreenId::FirstRun && fe.Setup().Downloading())
        {
            // Return a successful tool check without network access or running the companion.
            SetupReport report = fe.Setup();
            report.phase = report.phase == SetupReport::Phase::PythonDownload
                ? SetupReport::Phase::PythonReady : SetupReport::Phase::UpscalerReady;
            fe.SetSetup(report);
        }
        else if ((l.verb == "setup-verified" || l.verb == "setup-verified-amd" || l.verb == "setup-python-ready") &&
                 fe.Screen() == ScreenId::FirstRun)
        {
            // Exercise the post-check decision without requiring a copy of the game.
            SetupReport report = CheckSetupFolders({});
            report.source = l.arg.empty() ? std::filesystem::path(L"Sample") : std::filesystem::absolute(std::filesystem::u8path(l.arg));
            if (!l.arg.empty()) report.cd = CheckSetupCd(report.destination, report.source);
            report.check.status = OriginalStatus::Verified;
            report.nvidia = l.verb != "setup-verified-amd";
            if (l.verb == "setup-python-ready") report.phase = SetupReport::Phase::PythonReady;
            fe.SetSetup(report);
        }
        else if (l.verb == "tick") // the screen's clock runs on for S seconds (1/60 s steps): the S1 page's idle return
        {
            const int steps = int(std::lround(std::atof(l.arg.c_str()) * 60.0));
            for (int i = 0; i < steps; ++i) fe.Tick(1.0 / 60.0);
        }
        else if (l.verb == "s1-settings-track" && w.size() == 1)
        {
            const auto* t = fe.S1InstalledTrack(std::atoi(w.front().c_str()));
            if (!t) fail(l, "layout unavailable");
            else settings.lastTrack[SettingsSection("s1")] = t->id;
        }
        else if (l.verb == "s1-profile-unlocked" && l.arg.empty())
        {
            // Seed only the harness's temporary profile. The next relaunch reads it through the normal save loader.
            S1Profile unlocked = fe.S1Prof();
            unlocked.UnlockTracks();
            unlocked.name = "TST"; // the invented driver of s1-replay-made
            if (!unlocked.Save(profile)) fail(l, "cannot save the unlocked test profile");
        }
        else if (l.verb == "s1-award-league" && w.size() == 1)
        {
            // Supply a championship result to the temporary profile. Relaunch reads the actual saved award.
            S1Profile awarded = fe.S1Prof();
            awarded.AwardLeague(std::atoi(w[0].c_str()));
            if (!awarded.Save(profile)) fail(l, "cannot save the league award");
        }
        else if (l.verb == "s1-test-reverse" && l.arg.empty()) fe.SetS1ReverseTest(true);
        else if (l.verb == "relaunch") // the program starts again on the same files (settings, S1 profile)
        {
            const auto remaining = fe.RemainingCareerResults();
            const std::wstring records = fe.recordsFile;
            fe = Frontend();
            fe.recordsFile = records;
            fe.Init(&index, &settings, file, profile);
            fe.SetChampionshipTestResults(remaining);
            fe.EnterMenu();
        }
        else if (l.verb == "drain") // forget the commands and the S1 menu sounds not checked (e.g. settings changes)
        {
            while (fe.TakeCommand().kind != FrontendCommand::Kind::None) {}
            while (fe.TakeSound() != S1Sfx::None) {}
        }
        else if (l.verb == "play") // a timed --menu-script, its actions in order (times ignored)
        {
            std::vector<MenuScriptLine> timed;
            if (!LoadMenuScript(Utf8ToWide(l.arg), timed, true)) fail(l, "cannot read the script");
            for (const MenuScriptLine& t : timed)
                for (const MenuEvent& e : ScriptEvents(t)) fe.Handle(e);
            LogInfo("Menu test: played %zu timed lines of %s", timed.size(), l.arg.c_str());
        }
        else if (l.verb == "select" || l.verb == "click-key") // mouse input by key, including disabled rows
        {
            if (!FocusRow(fe, l.arg, l.verb == "select" ? MenuAction::Point : MenuAction::Click))
                fail(l, "no row with that key");
        }
        else if (l.verb == "select-label") // focus the first row with this label (track pickers)
        {
            const std::vector<MenuRow> rows = fe.Rows();
            int row = -1;
            for (size_t i = 0; i < rows.size() && row < 0; ++i)
                if (rows[i].label == l.arg && rows[i].Selectable()) row = int(i);
            if (row < 0) fail(l, "no row with that label");
            else fe.Handle(MenuEvent{MenuAction::Point, 0, row, 0});
        }
        else if (l.verb == "loading") // main.cpp drew the loading screen of the launch (the S1 car row's: LOADING)
        {
            fe.ShowLoading(fe.Launch().summary);
        }
        else if (l.verb == "cockpit-race" && w.size() == 2)
        {
            // Stand in for a live scene with an invented model slot and fitted mirror mask.
            LaunchRequest session;
            session.s1Track = 1;
            fe.EnterRace(session);
            fe.SetCockpit(std::atoi(w[0].c_str()), std::atoi(w[1].c_str()));
        }
        else if (l.verb == "race") // main.cpp started the launched session
        {
            fe.EnterRace(fe.Launch());
            if (fe.ForceCareerResult()) fe.EnterMenu();
        }
        else if (l.verb == "menu") // main.cpp went back to the menu session
        {
            fe.EnterMenu();
        }
        else if (l.verb == "play-again") // main.cpp: the S1 race's end screen is over, PLAY AGAIN? opens (increment 5a)
        {
            fe.OpenS1PlayAgain();
        }
        else if (l.verb == "s1-result") // main.cpp: the S1 race's result as it stands (increment 5b): finished|left LAPS TOTAL
        {                               // BEST LAPTOBEAT (seconds; invented times)
            S1RaceResult r;
            r.finished = !w.empty() && w[0] == "finished";
            r.laps = w.size() > 1 ? std::atoi(w[1].c_str()) : 3;
            r.total = w.size() > 2 ? std::atof(w[2].c_str()) : 0.0;
            r.bestLap = w.size() > 3 ? std::atof(w[3].c_str()) : 0.0;
            r.lapToBeat = w.size() > 4 ? std::atof(w[4].c_str()) : 0.0;
            r.position = w.size() > 5 ? std::atoi(w[5].c_str()) : 0;
            r.racedRivals = r.position > 0;
            r.timeOver = !w.empty() && w[0] == "timeout";
            fe.SetS1RaceResult(r);
        }
        else if (l.verb == "s1-replay-made") // main.cpp wrote the race's replay (increment 6): an invented one (no original data)
        {                                    // for track N on the installed track's file and car: s1-replay-made N [other-track|
            S1Replay r;                      // other-size|other-car] (a file the installed content does not have)
            const int track = w.empty() ? 1 : std::atoi(w[0].c_str());
            const std::string twist = w.size() > 1 ? w[1] : std::string();
            const ContentTrack* t = fe.S1InstalledTrack(track);
            r.header.track = track;
            r.header.cars = 2;
            r.header.playerSlot = 1;
            r.header.finished = true;
            r.header.position = 2;
            r.header.total = 120.5;
            r.header.name = "TST";
            if (t && !t->sets.empty())
            {
                const std::wstring& f = t->sets[0].file;
                const size_t slash = f.find_last_of(L"/\\");
                r.header.trackFile = WideToUtf8(slash == std::wstring::npos ? f : f.substr(slash + 1));
                WIN32_FILE_ATTRIBUTE_DATA fa = {};
                if (GetFileAttributesExW(f.c_str(), GetFileExInfoStandard, &fa))
                    r.header.trackBytes = (uint64_t(fa.nFileSizeHigh) << 32) | fa.nFileSizeLow;
                r.header.carId = t->sets[0].cars.empty() ? std::string() : t->sets[0].cars[0];
                r.header.trackId = t->id;
            }
            if (twist == "other-track") r.header.trackFile = "NOT_THIS_TRACK.scrm";
            if (twist == "other-size") ++r.header.trackBytes;
            if (twist == "other-car") r.header.carId = "not-this-car";
            for (int f = 0; f < 3; ++f)
            {
                r.Begin(-6.0 + f / 60.0, 0.0, 2);
                for (int k = 0; k < 2; ++k)
                {
                    S1ReplayCar c;
                    c.pos[0] = float(k * 3 + f);
                    c.fwd[2] = c.right[0] = c.up[1] = 1.0f;
                    r.AddCar(c);
                }
            }
            std::string werr;
            const std::wstring rfile = fe.S1ReplayLastFile();
            if (rfile.empty() || !r.Save(rfile, &werr)) fail(l, "cannot write the replay: " + werr);
            else fe.SetS1RaceReplay(rfile);
        }
        else if (l.verb == "s1-replay-spoil") // a kept replay's file spoilt: s1-replay-spoil TRACK NUMBER damaged|version|missing
        {
            const int track = w.empty() ? 1 : std::atoi(w[0].c_str());
            const int number = w.size() > 1 ? std::atoi(w[1].c_str()) : 1;
            const std::string how = w.size() > 2 ? w[2] : std::string("damaged");
            const std::wstring rfile = s1kept::FileName(fe.S1ReplayFolder(), track, number);
            if (how == "missing") DeleteFileW(rfile.c_str());
            else
            {
                FILE* f = nullptr;
                if (_wfopen_s(&f, rfile.c_str(), L"r+b") != 0 || !f) fail(l, "no such replay file");
                else
                {
                    // version: the field after the 8-byte mark; damaged: bytes of the compressed data near the end.
                    const long at = how == "version" ? 8L : -12L;
                    std::fseek(f, at, at < 0 ? SEEK_END : SEEK_SET);
                    const unsigned char bad[4] = {0x7F, 0x5A, 0xA5, 0x13};
                    std::fwrite(bad, 1, 4, f);
                    std::fclose(f);
                }
            }
        }
        else if (l.verb == "s1-ghost-made") // a track's kept TIME ATTACK ghost (increment 7a): an invented one (no original
        {                                   // data) on the installed track's file and car: s1-ghost-made N [SLOT [TOTAL]]
            S1Ghost g;                      // [other-track|other-size|other-car] (a file the installed content does not have)
            const int track = w.empty() ? 1 : std::atoi(w[0].c_str());
            const int slot = w.size() > 1 && std::isdigit(static_cast<unsigned char>(w[1][0])) ? std::atoi(w[1].c_str()) : s1attack::kFirstSlot;
            const double total = w.size() > 2 && std::isdigit(static_cast<unsigned char>(w[2][0])) ? std::atof(w[2].c_str()) : 61.25;
            const std::string twist = w.size() > 1 && !std::isdigit(static_cast<unsigned char>(w.back()[0])) ? w.back() : std::string();
            const ContentTrack* t = fe.S1InstalledTrack(track);
            g.header.track = track;
            g.header.slot = slot;
            g.header.total = total;
            g.header.name = "TST";
            if (t && !t->sets.empty())
            {
                const std::wstring& f = t->sets[0].file;
                const size_t slash = f.find_last_of(L"/\\");
                g.header.trackFile = WideToUtf8(slash == std::wstring::npos ? f : f.substr(slash + 1));
                WIN32_FILE_ATTRIBUTE_DATA fa = {};
                if (GetFileAttributesExW(f.c_str(), GetFileExInfoStandard, &fa))
                    g.header.trackBytes = (uint64_t(fa.nFileSizeHigh) << 32) | fa.nFileSizeLow;
                g.header.carId = t->sets[0].cars.empty() ? std::string() : t->sets[0].cars[0];
                g.header.trackId = t->id;
            }
            if (twist == "other-track") g.header.trackFile = "NOT_THIS_TRACK.scrm";
            if (twist == "other-size") ++g.header.trackBytes;
            if (twist == "other-car") g.header.carId = "not-this-car";
            std::vector<S1GhostWorld> parts(3);
            for (int f = 0; f < 4; ++f)
            {
                for (S1GhostWorld& p : parts)
                {
                    p.fill(0.0f);
                    p[0] = p[5] = p[10] = p[15] = 1.0f;
                    p[12] = float(f);
                }
                g.Append(-6.0 + f / 60.0, 0.01f * float(f), parts);
            }
            std::string werr;
            const std::wstring gfile = fe.S1GhostFile(track);
            if (gfile.empty() || !g.Save(gfile, &werr)) fail(l, "cannot write the ghost: " + werr);
        }
        else if (l.verb == "s1-ghost-spoil") // the kept ghost spoilt: s1-ghost-spoil TRACK damaged|version|missing
        {
            const int track = w.empty() ? 1 : std::atoi(w[0].c_str());
            const std::string how = w.size() > 1 ? w[1] : std::string("damaged");
            const std::wstring gfile = fe.S1GhostFile(track);
            if (how == "missing") DeleteFileW(gfile.c_str());
            else
            {
                FILE* f = nullptr;
                if (_wfopen_s(&f, gfile.c_str(), L"r+b") != 0 || !f) fail(l, "no such ghost file");
                else
                {
                    const long at = how == "version" ? 8L : -12L; // the version after the mark; the compressed data near the end
                    std::fseek(f, at, at < 0 ? SEEK_END : SEEK_SET);
                    const unsigned char bad[4] = {0x7F, 0x5A, 0xA5, 0x13};
                    std::fwrite(bad, 1, 4, f);
                    std::fclose(f);
                }
            }
        }
        else if (l.verb == "s1-attack-kept") // main.cpp: the TIME ATTACK run just ended was kept as the track's ghost (7a)
        {
            fe.SetS1AttackKept(true);
        }
        else if (l.verb == "results")
        {
            RaceResultsView r;
            r.title = "RACE RESULTS";
            r.track = "TEST";
            r.rows.push_back({1, "CAR 1", "1:58.20", "0:38.90", true});
            r.rows.push_back({2, "CAR 2", "+1.35", "0:39.10", false});
            fe.ShowResults(r);
        }
        else if (l.verb == "reload-settings")
        {
            ++checks;
            settings = {};
            if (!settings.Load(file)) fail(l, "cannot reload saved settings");
        }
        else if (l.verb == "roundtrip")
        {
            ++checks;
            std::string why;
            if (!SettingsRoundTrip(settings, file, why)) fail(l, why);
            else LogInfo("Menu test: settings round trip OK (%s)", WideToUtf8(file).c_str());
        }
        else if (l.verb == "check-index")
        {
            ++checks;
            size_t missing = 0;
            for (const ContentTrack& t : index.tracks)
                for (const ContentTrack::CarSet& s : t.sets)
                {
                    if (GetFileAttributesW(s.file.c_str()) == INVALID_FILE_ATTRIBUTES) ++missing;
                    for (const std::string& c : s.cars)
                        if (!index.Car(c)) ++missing;
                }
            for (const ContentRoute& r : index.routes)
                if (GetFileAttributesW(r.course.c_str()) == INVALID_FILE_ATTRIBUTES) ++missing;
            const int want = w.empty() ? 1 : std::atoi(w[0].c_str());
            if (missing || int(index.tracks.size()) < want) fail(l, std::to_string(missing) + " missing files / cars, " + std::to_string(index.tracks.size()) + " tracks");
            else
            {
                LogInfo("Menu test: content index OK: %s, world map %zu regions", index.Summary().c_str(), index.world.regions.size());
                for (const ContentGame& g : index.games)
                    LogInfo("  %-15s %3zu tracks, %3zu cars", g.title.c_str(), g.tracks.size(), g.cars.size());
            }
        }
        else if (l.verb == "expect" && !w.empty())
        {
            ++checks;
            const std::string what = w[0];
            const std::string rest = l.arg.size() > what.size() ? l.arg.substr(what.size() + 1) : std::string();
            if (what == "screen")
            {
                if (fe.Title() != rest) fail(l, "screen is '" + fe.Title() + "'");
            }
            else if (what == "setup")
            {
                if (fe.Screen() != ScreenId::FirstRun || fe.Setup().Heading() != rest)
                    fail(l, "setup says '" + fe.Setup().Heading() + "'");
            }
            else if (what == "rows")
            {
                const auto count = std::to_string(fe.Rows().size());
                if (count != rest) fail(l, "row count is " + count);
            }
            else if (what == "focus")
            {
                const std::vector<MenuRow> rows = fe.Rows();
                const std::string got = fe.Focus() >= 0 && size_t(fe.Focus()) < rows.size() ? rows[size_t(fe.Focus())].label : "";
                if (got != rest) fail(l, "focus is on '" + got + "'");
            }
            else if (what == "key") // the focused row's key (the S1 page's items are the user's words)
            {
                const std::vector<MenuRow> rows = fe.Rows();
                const std::string got = fe.Focus() >= 0 && size_t(fe.Focus()) < rows.size() ? rows[size_t(fe.Focus())].key : "";
                if (got != rest) fail(l, "focus is on key '" + got + "'");
            }
            else if (what == "enabled" || what == "no-key" || what == "hint")
            {
                const std::string key = w.size() > 1 ? w[1] : "";
#ifdef TSE_S2_SETUP
                if (what == "hint" && key == "s2") fe.WaitForS2MenuCheck();
#endif
                const MenuRow* found = nullptr;
                const std::vector<MenuRow> rows = fe.Rows();
                for (const MenuRow& r : rows)
                    if (r.key == key) found = &r;
                if (what == "no-key")
                {
                    if (found) fail(l, "the row exists");
                }
                else if (!found) fail(l, "no row with that key");
                else if (what == "hint")
                {
                    if (w.size() < 3 || found->hint != rest.substr(key.size() + 1)) fail(l, "hint is " + found->hint);
                }
                else if (found->enabled != (w.size() > 2 && w[2] == "yes")) fail(l, found->enabled ? "enabled" : "disabled");
            }
            else if (what == "backdrop" || what == "no-backdrop") // the next menu session's backdrop command line
            {
                const LaunchRequest b = fe.BackdropRequest();
                const std::string token = w.size() > 1 ? w[1] : "";
                bool has = false;
                std::string value;
                for (size_t i = 0; i < b.args.size(); ++i)
                    if (WideToUtf8(b.args[i]) == token)
                    {
                        has = true;
                        value = i + 1 < b.args.size() ? WideToUtf8(b.args[i + 1]) : std::string();
                    }
                if (what == "no-backdrop" && has) fail(l, "unexpected " + token + " in: " + b.CommandLine());
                else if (what == "backdrop" && !has) fail(l, "no " + token + " in: " + b.CommandLine());
                else if (what == "backdrop" && w.size() > 2 && Lower(value) != Lower(w[2])) fail(l, "value is '" + value + "'");
            }
            else if (what == "row")
            {
                // expect row LABEL = VALUE  |  expect row LABEL ~ PART
                const size_t eq = rest.find(" = "), tl = rest.find(" ~ ");
                const size_t cut = eq != std::string::npos ? eq : tl;
                const std::string label = rest.substr(0, cut);
                const std::string value = cut == std::string::npos ? "" : rest.substr(cut + 3);
                bool found = false;
                for (const MenuRow& r : fe.Rows())
                    if (r.label == label)
                    {
                        found = true;
                        const bool ok = eq != std::string::npos ? r.value == value : r.value.find(value) != std::string::npos;
                        if (!ok) fail(l, "row value is '" + r.value + "'");
                    }
                if (!found) fail(l, "no such row");
            }
            else if (what == "command")
            {
                last = fe.TakeCommand();
                if (CommandName(last.kind) != (w.size() > 1 ? w[1] : std::string()))
                    fail(l, std::string("command is ") + CommandName(last.kind));
                else if (w.size() > 2 && last.value != w[2]) fail(l, "command value is " + last.value);
            }
            else if (what == "kind")
            {
                if (fe.Launch().kind != rest) fail(l, "launch kind is " + fe.Launch().kind);
            }
            else if (what == "arg")
            {
                std::string v;
                if (!argValue(w.size() > 1 ? w[1] : "", v)) fail(l, "no " + (w.size() > 1 ? w[1] : "") + " in: " + fe.Launch().CommandLine());
                else if (w.size() > 2 && Lower(v).find(Lower(w[2])) == std::string::npos)
                    fail(l, "value is '" + v + "' in: " + fe.Launch().CommandLine());
            }
            else if (what == "no-arg")
            {
                std::string v;
                if (argValue(w.size() > 1 ? w[1] : "", v)) fail(l, "unexpected " + w[1] + " in: " + fe.Launch().CommandLine());
            }
            else if (what == "setting")
            {
                // expect setting KEY VALUE (a JSON path of the saved file, e.g. game.look.s2)
                Json j;
                Json::Parse(settings.ToJson(), j);
                const Json* node = &j;
                std::string path = w.size() > 1 ? w[1] : "";
                size_t p0 = 0;
                while (p0 <= path.size())
                {
                    const size_t dot = path.find('.', p0);
                    node = &(*node)[path.substr(p0, dot == std::string::npos ? std::string::npos : dot - p0)];
                    if (dot == std::string::npos) break;
                    p0 = dot + 1;
                }
                std::string got = node->IsString() ? node->String() : node->IsBool() ? (node->Bool() ? "true" : "false")
                                                                       : node->IsNumber() ? std::to_string(node->Int()) : "null";
                if (got != (w.size() > 2 ? w[2] : "")) fail(l, "setting is '" + got + "'");
            }
            else if (what == "s1-level") // expect s1-level V: the S1 main page's picture level (fade-out), +-0.04
            {
                const float want = float(std::atof(w.size() > 1 ? w[1].c_str() : "1"));
                if (std::fabs(fe.S1PageLevel() - want) > 0.04f) fail(l, "level is " + std::to_string(fe.S1PageLevel()));
            }
            else if (what == "profile") // expect profile attract N | detail low|mid|hi | difficulty A|B|C (its file's
            {                            //   letter) | laps N | speech on|off | music on|off: the S1 profile (as saved)
                const S1Profile& p = fe.S1Prof();
                const std::string field = w.size() > 1 ? w[1] : "", want = w.size() > 2 ? w[2] : "";
                static const char* const detail[3] = {"low", "mid", "hi"};
                std::string got;
                if (field == "attract") got = std::to_string(p.attractTrack);
                else if (field == "detail") got = detail[std::clamp(p.detail, 0, 2)];
                else if (field == "difficulty") got = std::string(1, s1difficulty::File(p.difficulty));
                else if (field == "laps") got = std::to_string(p.laps);
                else if (field == "speech") got = p.speech ? "on" : "off";
                else if (field == "music") got = p.music ? "on" : "off";
                else if (field == "name") got = p.name;                    // increment 4a: the name, the unlock level
                else if (field == "tracks") got = std::to_string(p.tracks);
                else if (field == "career-league") got = std::to_string(p.championship.league + 1);
                else if (field == "career-track") got = std::to_string(p.championship.Track());
                else if (field == "career-points") got = std::to_string(p.championship.Total());
                else if (field == "league") got = std::to_string(p.championship.league + 1);
                else if (field == "layouts") got = std::to_string(p.UnlockedTracks());
                else if (field == "special-car") got = p.HasSpecialCar() ? "on" : "off";
                else if (field == "extra-difficulty") got = p.HasExtraDifficulty() ? "on" : "off";
                else if (field == "overdrive") got = p.HasOverdrive() ? "on" : "off";
                else if (field == "car") got = std::to_string(p.car + 1);   // increment 4b: the last car (1..), track
                else if (field == "track") got = std::to_string(p.track);
                else fail(l, "unknown profile field");
                if (got != want) fail(l, "the profile's " + field + " is " + got);
            }
            else if (what == "s1-name") // expect s1-name ABC [P]: ENTER YOUR NAME's name now (and its letter position)
            {
                const S1NameEntry& n = fe.S1NameState();
                std::string got = n.name;
                if (w.size() > 2) got += " " + std::to_string(n.position);
                const std::string want = w.size() > 2 ? w[1] + " " + w[2] : (w.size() > 1 ? w[1] : "");
                if (got != want) fail(l, "the name is '" + got + "'");
            }
            else if (what == "s1-effects")
            {
                const auto& effects = fe.RaceEffects();
                const std::string got = std::to_string(effects.props) + " " + std::to_string(int(effects.stopClock)) + " " +
                                        std::to_string(int(effects.horizontal)) + " " + std::to_string(int(effects.vertical));
                if (l.arg != "s1-effects " + got) fail(l, "effects are " + got);
            }
            else if (what == "s1-notice")
            {
                const bool on = w.size() > 1 && w[1] == "on";
                if (on != fe.S1TrackNotice()) fail(l, on ? "no course announcement" : "unexpected course announcement");
            }
            else if (what == "standings")
            {
                const auto& table = fe.Standings();
                const std::string got = std::to_string(table.league + 1) + " " + std::to_string(table.rows.size()) + " " +
                                        std::to_string(table.Total());
                if (l.arg != "standings " + got || fe.Screen() != ScreenId::S1Career ||
                    fe.CareerPage() != s1championship::Page::Standings) fail(l, "standing is " + got);
            }
            else if (what == "s1-prefetch")
            {
                const auto* t = fe.S1InstalledTrack(std::atoi(w.size() > 1 ? w[1].c_str() : "0"));
                if (!t || fe.S1LikelyCarTrack() != t) fail(l, "wrong layout for car prefetch");
            }
            else if (what == "s1-track") // expect s1-track N: TRACK SELECTION's current layout (1..12)
            {
                const int want = std::atoi(w.size() > 1 ? w[1].c_str() : "0");
                if (fe.S1TrackState().Track() != want) fail(l, "the track is " + std::to_string(fe.S1TrackState().Track()));
            }
            else if (what == "s1-row") // expect s1-row N: how many tracks TRACK SELECTION's row shows
            {
                const int want = std::atoi(w.size() > 1 ? w[1].c_str() : "0");
                if (int(fe.S1TrackState().tracks.size()) != want) fail(l, "the row has " + std::to_string(fe.S1TrackState().tracks.size()));
            }
            else if (what == "s1-track-labels") // the actual TRACKDAT entries for each installed selection, no fallback
            {
                FrontEndPack pack;
                if (!pack.Load(index.frontEnd, &err)) fail(l, "cannot read the front-end pack");
                else
                {
                    const auto names = S1TrackNames(pack.TextLines("TRACKDAT.TXT"));
                    const auto rows = fe.Rows();
                    const auto& tracks = fe.S1TrackState().tracks;
                    if (tracks.empty() || rows.size() != tracks.size()) fail(l, "missing track rows");
                    else for (size_t i = 0; i < tracks.size(); ++i)
                    {
                        const int n = tracks[i];
                        if (n < 1 || size_t(n) > names.size() || rows[i].key != "track" + std::to_string(n) ||
                            rows[i].label != names[size_t(n - 1)])
                            fail(l, "wrong TRACKDAT key for layout " + std::to_string(n));
                    }
                }
            }
            else if (what == "s1-car") // expect s1-car N: CAR SELECTION's current car (the CARDAT entry, 1..)
            {
                const int want = std::atoi(w.size() > 1 ? w[1].c_str() : "0");
                if (fe.S1CarState().Car() + 1 != want) fail(l, "the car is " + std::to_string(fe.S1CarState().Car() + 1));
            }
            else if (what == "s1-cars") // expect s1-cars N: how many cars CAR SELECTION's row shows
            {
                const int want = std::atoi(w.size() > 1 ? w[1].c_str() : "0");
                if (int(fe.S1CarState().cars.size()) != want) fail(l, "the row has " + std::to_string(fe.S1CarState().cars.size()));
            }
            else if (what == "s1-drivable") // expect s1-drivable N yes|no: whether CARDAT entry N (1..) can be raced now
            {
                const int entry = std::atoi(w.size() > 1 ? w[1].c_str() : "0") - 1;
                const bool want = w.size() > 2 && w[2] == "yes";
                std::string why;
                const bool drivable = fe.S1CarDrivable(entry, &why);
                if (drivable != want) fail(l, drivable ? "drivable" : "not drivable: " + why);
            }
            else if (what == "s1-loading") // expect s1-loading N: the LOADING screen's track (0: not on it)
            {
                const int want = std::atoi(w.size() > 1 ? w[1].c_str() : "0");
                if (fe.S1LoadingTrack() != want) fail(l, "the LOADING track is " + std::to_string(fe.S1LoadingTrack()));
            }
            else if (what == "player-name") // expect player-name ABC: the launch's player name (the race's results)
            {
                if (fe.Launch().playerName != rest) fail(l, "the player's name is '" + fe.Launch().playerName + "'");
            }
            else if (what == "s1-leaving") // expect s1-leaving game|idle|no: the S1 page's fade-out and where it leads
            {
                const std::string want = w.size() > 1 ? w[1] : "";
                const std::string got = fe.S1LeavingToGame() ? "game" : fe.S1Leaving() ? "idle" : "no";
                if (got != want) fail(l, "leaving: " + got);
            }
            else if (what == "s1-network") // expect s1-network yes|no: NETWORK NOT FOUND blinking on the main page
            {
                const bool want = w.size() > 1 && w[1] == "yes";
                if (fe.S1NetworkNotFound() != want) fail(l, fe.S1NetworkNotFound() ? "the message blinks" : "no message");
            }
            else if (what == "s1-entries") // expect s1-entries N: S1 pages opened so far (the fly-in styles alternate)
            {
                const int want = std::atoi(w.size() > 1 ? w[1].c_str() : "0");
                if (fe.S1PageEntries() != want) fail(l, "S1 page entries: " + std::to_string(fe.S1PageEntries()));
            }
            else if (what == "s1-race") // expect s1-race yes|no: the race session is Screamer 1's NORMAL GAME race (increment 5a)
            {
                const bool want = w.size() > 1 && w[1] == "yes";
                if (fe.S1Race() != want) fail(l, fe.S1Race() ? "an S1 race" : "not an S1 race");
            }
            else if (what == "s1-question") // expect s1-question asked|waiting|leaving|left: PLAY AGAIN?'s state
            {
                const S1PlayAgain& q = fe.S1Question();
                const std::string got = !q.IsOpen() ? "closed" : q.Left() ? "left" : q.Leaving() ? "leaving" : q.Asked() ? "asked" : "waiting";
                if (got != (w.size() > 1 ? w[1] : "")) fail(l, "the question is " + got);
            }
            else if (what == "s1-records-track") // expect s1-records-track N: the records screen's track (0: none)
            {
                if (fe.S1RecordsTrack() != std::atoi(w.size() > 1 ? w[1].c_str() : "0"))
                    fail(l, "the records screen's track is " + std::to_string(fe.S1RecordsTrack()));
            }
            else if (what == "s1-records-row") // expect s1-records-row N: the chosen total (1..5)
            {
                if (fe.S1RecordRow() + 1 != std::atoi(w.size() > 1 ? w[1].c_str() : "0"))
                    fail(l, "the chosen total is " + std::to_string(fe.S1RecordRow() + 1));
            }
            else if (what == "s1-records-level") // expect s1-records-level V: the records screen's fade-in, +-0.04
            {
                const float want = float(std::atof(w.size() > 1 ? w[1].c_str() : "1"));
                if (std::fabs(fe.S1RecordsLevel() - want) > 0.04f) fail(l, "level is " + std::to_string(fe.S1RecordsLevel()));
            }
            else if (what == "s1-record") // expect s1-record TRACK lap|total ROW SECONDS NAME [R]: a row of the profile's tables
            {                              // (the time within 0.005 s; R: a total with a kept replay, none without)
                const int track = w.size() > 1 ? std::atoi(w[1].c_str()) : 1;
                const bool laps = w.size() > 2 && w[2] == "lap";
                const int row = w.size() > 3 ? std::atoi(w[3].c_str()) - 1 : 0;
                const S1TrackRecords& t = fe.S1Prof().Records(track);
                if (track < 1 || track > S1Profile::kLayouts || row < 0 || row >= s1records::kRows) fail(l, "no such row");
                else
                {
                    const S1RecordRow& r = laps ? t.laps[row] : t.totals[row];
                    const double want = w.size() > 4 ? std::atof(w[4].c_str()) : 0.0;
                    const std::string name = w.size() > 5 ? w[5] : std::string();
                    const bool replay = w.size() > 6 && w[6] == "R";
                    if (std::fabs(r.time - want) > 0.005 || r.name != name || (r.replay > 0) != replay)
                        fail(l, "the row is " + S1RecordLine(row, r) + " (" + std::to_string(r.time) + " s, replay " +
                                    std::to_string(r.replay) + ")");
                }
            }
            else if (what == "s1-replay-file") // expect s1-replay-file TRACK NUMBER yes|no: a kept replay's file exists
            {
                const int track = w.size() > 1 ? std::atoi(w[1].c_str()) : 1;
                const int number = w.size() > 2 ? std::atoi(w[2].c_str()) : 1;
                const bool want = w.size() > 3 && w[3] == "yes";
                const bool has = GetFileAttributesW(s1kept::FileName(fe.S1ReplayFolder(), track, number).c_str()) != INVALID_FILE_ATTRIBUTES;
                if (has != want) fail(l, has ? "the file is there" : "no such file");
            }
            else if (what == "s1-records-line" || what == "s1-ghost-line") // none | LINE on records or car selection
            {
                const std::string want = rest;
                const auto& hint = what == "s1-records-line" ? fe.S1RecordsLine() : fe.S1GhostLine();
                const std::string got = hint.empty() ? std::string("none") : hint;
                if (got != want) fail(l, "the line is '" + got + "'");
            }
            else if (what == "s1-replay-leave") // expect s1-replay-leave yes|no: a kept replay's session was asked to leave
            {
                const bool got = fe.TakeS1ReplayLeave();
                if (got != (w.size() > 1 && w[1] == "yes")) fail(l, got ? "it was" : "it was not");
            }
            else if (what == "s1-ghost") // expect s1-ghost N yes|no: track N's kept ghost can be raced against (7a)
            {
                std::string why;
                const bool usable = fe.S1GhostUsable(w.size() > 1 ? std::atoi(w[1].c_str()) : 1, nullptr, &why);
                if (usable != (w.size() > 2 && w[2] == "yes")) fail(l, usable ? "usable" : "not usable: " + why);
            }
            else if (what == "s1-choice") // expect s1-choice yes|no: PLAY AGAIN?'s chosen answer
            {
                const std::string got = fe.S1Question().Chosen() == S1PlayAgain::Choice::Yes ? "yes" : "no";
                if (got != (w.size() > 1 ? w[1] : "")) fail(l, "the choice is " + got);
            }
            else if (what == "s1-race-level") // expect s1-race-level V: the S1 race's picture and music level (PLAY AGAIN?'s
            {                                  // way out), +-0.04
                const float want = float(std::atof(w.size() > 1 ? w[1].c_str() : "1"));
                if (std::fabs(fe.S1RaceLevel() - want) > 0.04f) fail(l, "level is " + std::to_string(fe.S1RaceLevel()));
            }
            else if (what == "sound") // expect sound NAME [NAME ...] | expect sound none: the original menu's sounds since
            {                          // the last check or drain, in order (src/S1Sound.h names: page line value leave ...)
                std::vector<std::string> got, want(w.begin() + 1, w.end());
                for (S1Sfx x = fe.TakeSound(); x != S1Sfx::None; x = fe.TakeSound()) got.push_back(S1SfxName(x));
                if (want.size() == 1 && want[0] == "none") want.clear();
                if (got != want)
                {
                    std::string list;
                    for (const std::string& g : got) list += " " + g;
                    fail(l, "sounds:" + (list.empty() ? std::string(" none") : list));
                }
            }
            else if (what == "active")
            {
                const bool want = w.size() > 1 && w[1] == "yes";
                if (fe.Active() != want) fail(l, fe.Active() ? "menu is active" : "menu is not active");
            }
            else fail(l, "unknown expectation");
        }
        else if (l.verb == "launch") // print the launch command line
        {
            LogInfo("Menu test: launch %s: %s", fe.Launch().kind.c_str(), fe.Launch().CommandLine().c_str());
        }
        else
        {
            LogError("Menu test: unknown verb '%s'", l.verb.c_str());
            ++failures;
        }
    }
    std::error_code ec;
    fs::remove_all(dir, ec);
    LogInfo("Menu test %s: %d checks, %d failed", WideToUtf8(scriptPath).c_str(), checks, failures);
    return failures ? 1 : 0;
}

// --menu-preview DIR: every screen as a PNG at width x height (CPU only).
int RunMenuPreview(const std::wstring& dir, const std::wstring& indexPath, UINT width, UINT height,
                   const std::wstring& backdrop, const std::wstring& records, bool forceRaster, bool noStreamline)
{
    // A CPU preview can show the explicitly disabled paths without probing a GPU.
    const auto lighting = RenderFallback::ChooseLighting(forceRaster, true, false, false);
    const auto fallback = RenderFallback::Detect(lighting, noStreamline, true, false);
    ContentIndex index;
    std::string err;
    const std::wstring ip = indexPath.empty() ? ContentIndex::FindDefault() : indexPath;
    if (ip.empty() || !index.Load(ip, &err)) LogWarn("Menu preview: no content index (%s)", err.c_str());
    CreateDirectoryW(dir.c_str(), nullptr);
    struct Shot
    {
        const char* name;
        const char* script; // actions from the start menu, ';' separated
        bool staticBackdrop;
        ScreenId installedPage = ScreenId::Title;
    };
    const Shot shots[] = {
        {"01_title", "", false},
        {"02_title_static", "", true},
        {"03_s1_game", "accept", false, ScreenId::S1Main},
        {"04_s1_quick_race", "accept;accept", false, ScreenId::S1Name},
        {"05_s1_track_picker", "accept;accept;accept;down 3", false, ScreenId::S1Track},
        {"06_s1_car_picker", "accept;accept;down;accept;down 6", false, ScreenId::S1Car},
        // Optional titles change the number of enabled rows above Settings.
        {"14_settings", "select settings;accept", false},
        {"15_settings_graphics", "select settings;accept;select graphics;accept", false},
        {"16_settings_game", "select settings;accept;select game;accept", false},
        {"17_settings_controls", "select settings;accept;select controls;accept", false},
        {"18_pause", "@pause", false},
        {"19_results", "@results", false},
        {"20_loading", "@loading", false},
        {"21_setup", "@setup", true},
        {"22_setup_verified", "@verified", true},
        {"23_setup_replace", "@replace", true},
        {"24_setup_python", "@python", true},
        {"25_setup_download", "@download", true},
        {"26_setup_quality", "@quality", true},
        {"27_setup_upscaler", "@upscaler", true},
        {"28_setup_options", "@setup-options", true},
    };
    int written = 0;
    for (const Shot& shot : shots)
    {
        FrontendSettings settings; // defaults, nothing saved
        Frontend fe;
        fe.recordsFile = records; // Init resolves a development default only without an explicit path.
        const std::string script = shot.script;
        const bool setup = script == "@setup" || script == "@setup-options" || script == "@verified" || script == "@replace" ||
                           script == "@python" || script == "@download" || script == "@quality" || script == "@upscaler";
        fe.Init(setup ? nullptr : &index, &settings, std::wstring());
        fe.EnterMenu(setup);
        if (setup)
        {
            SetupReport report;
            report.phase = SetupReport::Phase::Result;
            report.destination = L"%LOCALAPPDATA%\\The Screamer Experience\\installation";
            if (script != "@setup")
            {
                report.source = L"GOG Games\\Screamer\\SCREAMER";
                report.nvidia = true;
                report.check.status = OriginalStatus::Verified;
                report.check.checked = report.check.total = OriginalArchives().size();
                report.existing = script == "@replace";
                if (script == "@python") report.phase = SetupReport::Phase::Saved;
                if (script == "@quality") report.phase = SetupReport::Phase::PythonReady;
                if (script == "@download" || script == "@upscaler")
                {
                    report.phase = script == "@download" ? SetupReport::Phase::PythonDownload : SetupReport::Phase::UpscalerDownload;
                    report.downloaded = report.DownloadBytes() / 2;
                }
            }
            fe.SetSetup(report);
            if (report.existing) fe.Handle(MenuEvent{MenuAction::Accept});
            if (script == "@setup-options")
            {
                fe.Handle(MenuEvent{MenuAction::Down});
                fe.Handle(MenuEvent{MenuAction::Accept});
            }
            if (script == "@python" || script == "@quality") fe.Handle(MenuEvent{MenuAction::Down});
        }
        else if (shot.installedPage != ScreenId::Title && fe.S1Original())
        {
            // With a front-end pack, selecting S1 starts the intro. Complete that
            // session before stepping through the original NORMAL GAME screens.
            const auto accept = [&]() { fe.Handle(MenuEvent{MenuAction::Accept}); };
            if (!FocusRow(fe, "s1")) return 1;
            accept();
            if (fe.Launch().kind != "s1intro") return 1;
            fe.EnterRace(fe.Launch());
            fe.EnterMenu();
            if (shot.installedPage != ScreenId::S1Main)
            {
                accept();
                for (int i = 0; i < 33; ++i) fe.Tick(1.0 / 60.0);
                if (shot.installedPage != ScreenId::S1Name) accept();
                if (shot.installedPage == ScreenId::S1Car) accept();
            }
            if (fe.Screen() != shot.installedPage)
            {
                LogError("Menu preview %s reached the wrong page (%s)", shot.name, fe.Title().c_str());
                return 1;
            }
        }
        else if (script == "@pause")
        {
            // The shared pause menu belongs to a generic race. In a normal S1
            // race the same action opens the original PLAY AGAIN question.
            fe.EnterRace(LaunchRequest());
            fe.Handle(MenuEvent{MenuAction::Pause});
            if (fe.Screen() != ScreenId::Pause) return 1;
        }
        else if (script == "@results")
        {
            RaceResultsView r;
            r.title = "RACE RESULTS";
            r.track = "S1 TRACK 1";
            r.car = "CAR 3";
            const char* names[] = {"CAR 3", "CAR 1", "CAR 6", "CAR 2", "CAR 7", "CAR 4", "CAR 5", "CAR 1"};
            const char* times[] = {"2:01.84", "+0.92", "+3.40", "+7.15", "+11.02", "+15.66", "+1 LAP", "+1 LAP"};
            const char* best[] = {"0:39.62", "0:39.80", "0:40.21", "0:40.44", "0:40.90", "0:41.37", "0:41.80", "0:42.05"};
            for (int k = 0; k < 8; ++k) r.rows.push_back({k + 1, names[k], times[k], best[k], k == 0});
            r.lapTimes = {"0:42.10", "0:39.62", "0:40.12"};
            r.bestLap = "0:39.62";
            r.record = "0:40.05";
            r.newRecord = true;
            r.note = "Preview sample: a real race fills this screen (--sim-only ... --results-preview)";
            fe.EnterRace(LaunchRequest());
            fe.ShowResults(r);
        }
        else if (script == "@loading")
        {
            fe.ShowLoading("QUICK RACE  S1 TRACK 5  CAR 3  3 LAPS");
        }
        else
        {
            std::istringstream all(script);
            std::string step;
            while (std::getline(all, step, ';'))
            {
                MenuScriptLine l;
                std::istringstream in(step);
                in >> l.verb;
                std::getline(in, l.arg);
                if (!l.arg.empty() && l.arg[0] == ' ') l.arg.erase(0, 1);
                if (l.verb == "select")
                {
                    if (!FocusRow(fe, l.arg))
                    {
                        LogError("Menu preview %s missing row %s", shot.name, l.arg.c_str());
                        return 1;
                    }
                    continue;
                }
                l.count = std::isdigit(static_cast<unsigned char>(l.arg.empty() ? 'x' : l.arg[0])) ? std::atoi(l.arg.c_str()) : 1;
                for (const MenuEvent& e : ScriptEvents(l)) fe.Handle(e);
            }
        }
        fe.Tick(2.0); // animations settled
        wchar_t name[96];
        swprintf_s(name, L"\\%hs_%ux%u.png", shot.name, width, height);
        if (MenuView::PreviewPng(fe, width, height, backdrop, dir + name, shot.staticBackdrop, fallback)) ++written;
        LogInfo("  %s: %s", shot.name, fe.Title().c_str());
    }
    LogInfo("Menu previews: %d of %zu written to %s", written, std::size(shots), WideToUtf8(dir).c_str());
    return written == int(std::size(shots)) ? 0 : 1;
}
