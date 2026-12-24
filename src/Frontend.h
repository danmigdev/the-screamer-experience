#pragma once

// The front end: the game selector (Screamer, Screamer 2, Screamer Rally, Screamer World, the shared
// settings), the Screamer 1 boot (its original intro, then its main page: S1-071 / S1-072), Screamer
// World with its multiplayer, the pause menu and the results screen, as a state machine with a screen stack. Pure
// logic (no window, no device): input actions in, rows to draw and commands out. A race is
// started as a command line (LaunchRequest::args) that main.cpp parses with the same parser as
// the real command line, so every menu choice is an existing engine option (and the log shows
// the equivalent command). Tested headless with scripted input (--menu-test, tests\menu\*.txt).

#include "ContentIndex.h"
#include "FirstRunSetup.h"
#include "S1Attack.h"
#include "S1Menu.h"
#include "S1Profile.h"
#include "S1RaceEffects.h"
#include "S1RaceEnd.h"
#include "S1Select.h"
#include "S1Sound.h"
#include "Settings.h"

#include <array>
#include <cmath>
#include <optional>
#include <string>
#include <vector>

enum class MenuAction
{
    None,
    Up,
    Down,
    Left,
    Right,
    Accept,   // Enter, pad A, click
    Back,     // Esc / Backspace (when not typing), pad B, right click
    Pause,    // Esc in a race, pad Start
    Settings, // physical Pause/Break, separate from the race's P shortcut
    CockpitPause, // pad Back, only in a live race with a fitted cockpit
    PagePrev, // pad LB, Page Up
    PageNext, // pad RB, Page Down
    BindKey, BindPad, // new physical input while choosing a driving assignment
    Char,     // typed character (text rows)
    Erase,    // Backspace on a text row
    Point,    // mouse moved onto row `row`
    Click,    // mouse click on row `row` (part: -1 left arrow, 1 right arrow, 0 the row)
    RingLetter, // a visible letter cube in the name ring
};

struct MenuEvent
{
    MenuAction action = MenuAction::None;
    char ch = 0;
    int row = -1;
    int part = 0;
    bool repeat = false; // a held key's auto-repeat (the keyboard's or the pad's), not a new press
    int control = -1; // virtual key or DrivingBindings::Pad
};

enum class ScreenId
{
    Title,      // the game selector
    FirstRun,   // locate and check the user's originals, before any content is installed
    Game,       // one original game: its race modes (the remaster's page; S1 without its front-end pack)
    S1Main,     // Screamer 1's main page after its intro (the original letter-cube menu, S1-072 inc 3a)
    S1Options,  // Screamer 1's OPTIONS page (DETAIL, DIFFICULTY, LAP NUMBER, SPEECH, MUSIC, VIEW RECORDS)
    S1Champ,    // NEW and RESUME
    S1Career,   // picture screens between scheduled races
    S1Special,  // Screamer 1's SPECIAL MODES page (TIME ATTACK, CONE CARNAGE, SLALOM; S1-072 increment 7a)
    S1Attack,   // TIME ATTACK's NEW / RESUME page (increment 7a): the name, track and car screens, then the run
    S1Name,     // Screamer 1's ENTER YOUR NAME ring (NORMAL GAME's first screen, S1-072 increment 4a)
    S1Track,    // Screamer 1's TRACK SELECTION row (increment 4a; ENTER opens CAR SELECTION, increment 4b)
    S1Car,      // Screamer 1's CAR SELECTION row (increment 4b; ENTER starts LOADING and the NORMAL GAME race)
    S1Loading,  // Screamer 1's LOADING picture (increment 4b): the menu session's last screen before the race
    S1PlayAgain, // Screamer 1's PLAY AGAIN? over its NORMAL GAME race (increment 5a): ESC in the race, or the end screen's end
    S1RecordsList, // Screamer 1's VIEW RECORDS (increment 5b): the letter-cube page of the six tracks
    S1Records,     // one track's records screen: its LOADnH picture, the darkened box, the two tables
    World,      // Screamer World: its modes
    RaceSetup,  // quick race, time trial, host, join (the draft's mode)
    WorldTour,  // route picker with the world map
    Multiplayer,
    Options,
    OptionsPage, // one options page (page_)
    Picker,      // list of tracks or cars for the setup row being picked
    Pause,
    CockpitSetup,
    Results,
    Loading,
};

struct MenuRow
{
    enum class Kind
    {
        Button,
        Binding, // keyboard and pad, capture on Accept
        Choice, // value changed with Left / Right (a list picker on Accept when `list`)
        Text,   // typed value (join address)
        Header,
        Info,
    };
    Kind kind = Kind::Button;
    std::string key;
    std::string label;
    std::string value;
    std::string hint;    // footer line while focused
    bool enabled = true;
    bool list = false;   // Accept opens a picker
    int index = 0, count = 0; // choice position (value index, number of values)
    CockpitAdjustment::Axis cockpitAxis = CockpitAdjustment::Count;
    bool Selectable() const { return enabled && kind != Kind::Header && kind != Kind::Info; }
};

// What the front end asks main.cpp to do.
struct FrontendCommand
{
    enum class Kind
    {
        None,
        Launch,     // start a session with args (a race, a time trial, World Tour, host, join)
        Resume,     // close the pause menu
        Restart,    // the same session again
        QuitToMenu, // back to the menu session
        Quit,       // exit the program
        Generate,   // hand off to first-run generation (value = auto for Install and play)
        Camera,     // pause menu: camera mode changed (value = chase|interior|trackside|orbit)
        Settings,   // settings changed (apply what can be applied live: HUD, vsync, music volume)
    };
    Kind kind = Kind::None;
    std::string value;
};

struct LaunchRequest
{
    std::vector<std::wstring> args; // engine command line of the session (no executable)
    std::string kind;               // Includes s1attack, s1carnage and s1slalom for the three special modes.
    std::string summary;            // "QUICK RACE  TRACK 1  CAR 3  3 LAPS" (loading screen, logs)
    std::string trackId, carId, routeId;
    // Screamer 1's race started from CAR SELECTION: layout 1..12 (0 = another race), the player's name.
    int s1Track = 0;
    std::string playerName;
    bool randomDestructionTime = false;
    bool IsS1Special() const { return kind == "s1attack" || kind == "s1carnage" || kind == "s1slalom"; }
    std::string CommandLine() const; // args joined, quoted where needed (logs, the plan)
};

// Results of a finished race, shown by the results screen (filled by main.cpp from the race).
struct RaceResultsView
{
    struct Row
    {
        int position = 0;
        std::string name;  // car title
        std::string time;  // total time, or "+1 LAP", or "DNF"
        std::string best;  // best lap
        bool you = false;
    };
    std::string title;     // QUICK RACE RESULTS | TIME TRIAL
    std::string track, car;
    std::vector<Row> rows;
    std::vector<std::string> lapTimes; // the player's laps
    std::string bestLap, record;       // this race's best lap, the stored record before it
    bool newRecord = false;
    bool ghostSaved = false;
    std::string note;
};

class Frontend
{
public:
    // index may be empty (no exports yet): the menus say so and the games have no tracks.
    void Init(const ContentIndex* index, FrontendSettings* settings, const std::wstring& settingsPath,
              const std::wstring& profilePath = {});

    // Menu session: the start menu (or where the last race was started from).
    void EnterMenu(bool firstRun = true);
    bool NeedsSetup() const;
    const SetupReport& Setup() const { return setup_; }
    bool SetupOptions() const { return setupOptions_; }
    bool SetupCpu() const { return !setup_.nvidia || settings_->generationQuality == "cpu"; }
    std::string SetupAdvice() const;
    void SetSetup(const SetupReport& report);
    void SetupProgress(size_t checked, size_t total)
    {
        if (setup_.Downloading()) setup_.downloaded = checked;
        else { setup_.check.checked = checked; setup_.check.total = total; }
    }
    // Race session started from the menu: no screen until Pause / results.
    void EnterRace(const LaunchRequest& launched);
    void OpenPause();
    void SetCockpit(int model, int mirrors) { cockpitModel_ = model; cockpitMirrors_ = mirrors; }
    CockpitAdjustment CockpitView() const;
    CockpitAdjustment::Axis CockpitFocus() const;
    void ShowResults(const RaceResultsView& results);
    void UpdateResults(const RaceResultsView& results) { results_ = results; } // the screen stays as it is
    void ShowLoading(const std::string& what);

    void Handle(const MenuEvent& e);
    FrontendCommand TakeCommand();
    const LaunchRequest& Launch() const { return launch_; }     // of the last Launch command
    const LaunchRequest& Launched() const { return launched_; } // the session running now

    // The menu is drawn (and takes the input) while this is true.
    bool Active() const { return !stack_.empty(); }
    bool CanGoBack() const;
    bool InRace() const { return inRace_; }
    // Backdrop of the menu session (3D orbit of a car on a track, or the static backdrop; inside
    // Screamer 1 the static scene under its main page, with the menu song).
    LaunchRequest BackdropRequest() const;
    // Screamer 1 boots like the original (its intro, then its main page) when the content has the
    // original front-end pack (src/FrontEndPack.h); without it SCREAMER opens the remaster's S1 page.
    bool S1Original() const;
    // The menu shows a Screamer 1 screen (its main page or a page opened from it).
    bool InS1() const;
    // A Screamer 1 menu page (the original's letter-cube pages: main, options, championship).
    static bool IsS1Page(ScreenId id)
    {
        return id == ScreenId::S1Main || id == ScreenId::S1Options || id == ScreenId::S1Champ || id == ScreenId::S1RecordsList ||
               id == ScreenId::S1Special || id == ScreenId::S1Attack;
    }
    // A screen of the original's menu scene: the letter-cube pages, the name ring, the track row (increment 4a), the car
    // row and LOADING (increment 4b).
    static bool IsS1Scene(ScreenId id)
    {
        return IsS1Page(id) || id == ScreenId::S1Name || id == ScreenId::S1Track || id == ScreenId::S1Car || id == ScreenId::S1Loading ||
               id == ScreenId::S1Records || id == ScreenId::S1Career;
    }

    // ---- What the view draws ----
    ScreenId Screen() const { return stack_.empty() ? ScreenId::Title : stack_.back().id; }
    std::string Title() const;
    std::string Subtitle() const;
    std::string Breadcrumb() const;
    std::vector<MenuRow> Rows() const;
    int Focus() const { return stack_.empty() ? 0 : stack_.back().focus; }
    std::string Footer() const; // hint of the focused row
    double Age() const { return age_; } // seconds since the screen opened (animations)
    // Advances the screen's clock. On Screamer 1's main page it also runs the original's idle return: left
    // untouched for 29.8 s after its 1.6 s fade-in, the page fades to black over 0.5 s, then the attract race of
    // the next track of the rotation starts (a Launch command; measured on the original, S1-072 increment 2). Leaving
    // the pages for a game screen (NORMAL GAME, TIME ATTACK's NEW and RESUME) the page fades out over 0.5 s too, with
    // the camera's pull-back (increment 3a), then the game screen opens.
    void Tick(double dt);
    // The S1 page's picture level while it fades out (idle return, leaving for a game screen; 1 otherwise).
    float S1PageLevel() const;
    bool S1Leaving() const { return s1Leave_ >= 0.0; }
    bool S1LeavingToGame() const { return s1Leave_ >= 0.0 && !s1LeaveTo_.empty(); }
    double S1Idle() const { return s1Idle_; }
    // NETWORK GAME without a network: NETWORK NOT FOUND blinks on the main page until the next input.
    bool S1NetworkNotFound() const { return s1NetworkNotFound_; }
    // How many times an S1 page came to the front (the original's fly-in styles alternate with it).
    int S1PageEntries() const { return s1Entries_; }
    // The original menu's sounds of the actions handled since the last call (S1-072 increment 3b, src/S1Sound.h):
    // a page that opens (or comes back with ESC), the chosen line moving, an OPTIONS value changing, the pages left for a
    // game. Oldest first; None when there is none. main.cpp plays them, the tests check them.
    S1Sfx TakeSound();
    const S1RaceEffects& RaceEffects() const { return effects_; }
    void SetS1WordHandler(const S1TypedWords::Handler& handler) { s1WordHandler_ = handler; }
    // The session arguments of Screamer 1's OPTIONS for an S1 session started from the S1 pages (increment 3b): the
    // difficulty file of the classic race, DETAIL's view distance, MUSIC (off: the session's music silent). Laps:
    // BuildLaunch. Without the original front end (or outside the S1 pages) nothing is added.
    std::vector<std::wstring> S1SessionArgs(bool race) const;
    void ApplyS1RaceSettings(std::vector<std::wstring>& args, bool fromPages = true) const;
    // The draft was started from the S1 pages (its race takes the S1 OPTIONS).
    bool FromS1Pages() const { return fromS1Main_ && draft_.section == "s1"; }
    // The user's MENU.TXT line i (comment lines removed; a synthetic stand-in when the pack's text is shorter).
    std::string S1Word(size_t i) const;
    // ENTER YOUR NAME (increment 4a): the name being entered, the letter position, the ring's letter.
    const S1NameEntry& S1NameState() const { return s1Name_; }
    // TRACK SELECTION: the row's layouts (1..12: the unlocked ones that are installed, owner decision 9), the
    // current one, the slide's input gate.
    const S1TrackChoice& S1TrackState() const { return s1Track_; }
    bool S1TrackNotice() const { return showTrackNotice_ && std::fmod(age_, 0.64) < 0.32; }
    // Test only: show all installed layouts for this process without granting a profile award.
    void SetS1ReverseTest(bool enabled) { s1ReverseTest_ = enabled; }
    void SetChampionshipTestResults(const s1championship::TestResults& results) { forcedResults_ = results; }
    void UnlockS1ForSession() { s1Profile_.UnlockAllForSession(); }
    // The name of original layout n (1..12) from the user's TRACKDAT.TXT (a stand-in when the pack has none).
    std::string S1TrackName(int track) const;
    // The installed content track of original track n (the first one of the S1 index tracks; null: not installed).
    const ContentTrack* S1InstalledTrack(int track) const;
    // CAR SELECTION (increment 4b): the row's cars (the user's CARDAT.TXT entries), the current one, the slide's gate.
    const S1CarChoice& S1CarState() const { return s1Car_; }
    // The cars of the user's CARDAT.TXT (pack), in order; empty without the pack's text.
    const std::vector<S1CarStats>& S1Cars() const;
    // The track of the car row (its content: the race cars shown, the race started), null outside it.
    const ContentTrack* S1CarTrack() const;
    // The track whose race cars CAR SELECTION most likely shows next: the profile's last NORMAL GAME track when it is
    // installed, else the first installed track of the row (the menu session reads its cars in the background).
    const ContentTrack* S1LikelyCarTrack() const;
    // Whether a car can be driven now, so that CAR SELECTION shows it (owner decision 9: only those are shown): unlocked, its
    // HD race model in the track's installed content, the track's classic driving data installed, an automatic (the manual
    // gearbox is not in the classic model yet). why: the reason it cannot (logs, tests).
    bool S1CarDrivable(int entry, std::string* why = nullptr) const;
    // The LOADING screen's layout (1..12; 0: none).
    int S1LoadingTrack() const { return Screen() == ScreenId::S1Loading ? launch_.s1Track : 0; }
    // Races started from CAR SELECTION use the original retry prompt on ESC and after the end screen.
    bool S1Race() const { return inRace_ && launched_.s1Track > 0 && launched_.kind != "s1replay"; }
    // PLAY AGAIN? (increment 5a, src/S1RaceEnd.h): main.cpp opens it when the end screen's 5 s are over (ESC in the race
    // opens it here). The race stops at once; kAskDelay later the question is up; UP / DOWN choose (silent), ENTER leaves
    // with the choice, ESC with NO, through the 0.5 s fade (S1RaceLevel); then YES launches the same race again without
    // LOADING (--s1-race-again), NO goes back to the S1 main page (QuitToMenu).
    void OpenS1PlayAgain();
    bool InChampionship() const { return inRace_ && launched_.kind == "s1championship"; }
    bool ForceCareerResult();
    const s1championship::TestResults& RemainingCareerResults() const { return forcedResults_; }
    s1championship::Page CareerPage() const { return careerPage_; }
    const s1championship::Progress& Standings() const { return careerDecision_.standings; }
    float CareerLevel() const;
    bool CareerPrompt() const { return careerBlink_ < 50.0; }
    const S1PlayAgain& S1Question() const { return s1Again_; }
    float S1RaceLevel() const { return Screen() == ScreenId::S1PlayAgain ? s1Again_.Level() : 1.0f; }
    // The user's GAME.TXT lines (comment lines removed; empty without the pack's text).
    const std::vector<std::string>& S1GameText() const;
    // A launch of the same race again from PLAY AGAIN?'s YES: its arguments with --s1-race-again (no LOADING picture).
    static LaunchRequest S1RaceAgain(const LaunchRequest& race);
    // The S1 race's result as it stands (increment 5b; main.cpp sets it every frame of the race, the headless check and the
    // tests too): when PLAY AGAIN? is answered a finished race enters the track's tables in Screamer 1's profile under its
    // name (S1EnterResult: measured, at the answer), and YES starts the same race with the BEST LAP clock at
    // S1NextLapToBeat (--s1-best-lap).
    void SetS1RaceResult(const S1RaceResult& r) { if (!forcedRace_) s1Result_ = r; }
    const S1RaceResult& S1Result() const { return s1Result_; }
    // VIEW RECORDS (increment 5b): the track whose records screen is up (1..6; 0 none), the chosen total row (0..4), the
    // records screen's picture level (its 0.5 s fade-in, measured).
    int S1RecordsTrack() const { return Screen() == ScreenId::S1Records ? s1RecordsTrack_ : 0; }
    int S1RecordRow() const { return s1RecordRow_; }
    float S1RecordsLevel() const;
    // Screamer 1's replays (S1-072 increment 6, src/S1Replay.h). The race session writes its replay to S1ReplayLastFile (its
    // launch passes --s1-replay-out) and says so (SetS1RaceReplay: the file, empty when none); when PLAY AGAIN? is answered
    // and the race's total enters a table the replay is kept with the row (s1kept::Keep: a numbered file in the profile's
    // folder, the row's "R"). On a records screen ENTER on a total with an R plays it: its file checked (another version, a
    // damaged file: the row loses its R), its track and car installed (else a short line, S1RecordsLine), then a replay
    // session (kind "s1replay": --s1-replay FILE) after the track's LOADING picture; ESC in it, or its end, leaves it
    // (S1ReplayLeave, main.cpp runs the fade) and the records screen opens again on that row.
    std::wstring S1ReplayFolder() const;
    std::wstring S1ReplayLastFile() const;
    void SetS1RaceReplay(const std::wstring& file) { s1RaceReplay_ = file; }
    const std::string& S1RecordsLine() const { return s1RecordsLine_.empty() ? s1ReplayHints_[s1RecordRow_] : s1RecordsLine_; }
    bool S1ReplaySession() const { return inRace_ && launched_.kind == "s1replay"; }
    bool TakeS1ReplayLeave()
    {
        const bool v = s1ReplayLeave_;
        s1ReplayLeave_ = false;
        return v;
    }
    // A records screen's rows with replays whose files are missing, of another version or damaged lose their R (full: every
    // byte checked). Returns how many lost it.
    int CheckS1Replays(int track, bool full);
    // The lap record of layout n (1..12): the BEST LAP clock's start of a race from CAR SELECTION.
    double S1LapRecord(int track) const { return s1Profile_.Records(track).LapRecord(); }
    // SPECIAL MODES keeps its chosen line. The two prop modes go straight to the name ring.
    // Only TIME ATTACK opens NEW / RESUME, records a ghost and can race one on retry.
    bool S1AttackRun() const { return inRace_ && launched_.kind == "s1attack"; }
    // The track's kept ghost (s1_ghost_t<n>.s1gh in the profile's folder) and whether it can be raced against now: its file
    // whole and of this version, its track's .scrm installed as it was, its car in that track's content.
    std::wstring S1GhostFile(int track) const;
    const std::string& S1GhostLine() const { return s1GhostLine_; }
    bool S1GhostUsable(int track, S1GhostHeader* header = nullptr, std::string* why = nullptr) const;
    // main.cpp: the run just ended was kept as the track's ghost (PLAY AGAIN?'s YES races against it).
    void SetS1AttackKept(bool kept) { s1AttackKept_ = kept; }
    // Screamer 1's own profile (s1_profile.json next to the settings): the attract rotation.
    const S1Profile& S1Prof() const { return s1Profile_; }
    void SaveStereo(const S1Levels& levels);
    void SaveS1RaceView(S1RaceView view);
    std::wstring S1ProfilePath() const { return s1ProfilePath_; }
    const ContentIndex* Index() const { return index_; }
    bool BindingControl() const { return binding_ >= 0; }
    const FrontendSettings& Settings() const { return *settings_; }
    // Setup draft (track / car / route info panels).
    const ContentTrack* DraftTrack() const;
    const ContentCar* DraftCar() const;
    const ContentRoute* DraftRoute() const;
    std::string DraftGame() const { return draft_.section; }
    std::string DraftMode() const { return draft_.mode; }
    int DraftDrivers() const { return draft_.opponents + 1; }
    std::string VenueName() const;
    int VenueIndex() const { return draft_.venue; }
    bool PlayoffDraft() const { return draft_.playoff; }
    bool QualifyDraft() const { return draft_.qualify; }
    bool RerollDestructionTime(LaunchRequest& req);
    std::string RecordText() const; // best lap stored for the draft's track and car
    const RaceResultsView& Results() const { return results_; }
    std::string PickerKind() const { return stack_.empty() ? std::string() : stack_.back().picker; }
    std::string OptionsPageName() const { return page_; }
    std::string LoadingText() const { return loading_; }

    // Lap records (records.json in the settings folder, written by the race: src/Ghost.cpp).
    std::wstring recordsFile;

    // ---- Tests and tools ----
    std::string DumpScreen() const; // title, rows and focus as text
    static std::vector<std::wstring> GraphicsPresetArgs(const std::string& preset);
    static std::vector<std::wstring> TimeOfDayArgs(const std::string& tod, bool dayCycle);
    std::vector<std::wstring> S1TimeOfDayArgs(const std::string& tod) const;

private:
    struct Draft
    {
        std::string section = "s1"; // s1 | s2 | rally | world
        std::string mode = "quick"; // quick | timetrial | host | join | destruction
        int venue = 0;
        bool playoff = false, qualify = false;
        int track = -1;             // ContentIndex::tracks
        std::string car;
        int laps = 3, opponents = 7;
        std::string timeOfDay = "track", weather = "clear";
        bool ghost = true;
        int route = 0;
        std::string address = "127.0.0.1:27600";
        int port = 27600;
    };
    struct Frame
    {
        ScreenId id;
        int focus = 0;
        std::string picker; // Picker: "track" | "car"
        double returnAge = 0.0; // screen clock suspended by shared settings
    };

    void Push(ScreenId id, const std::string& picker = std::string());
    void Pop();
    void Command(FrontendCommand::Kind k, const std::string& value = std::string());
    void MoveFocus(int d);
    void FixFocus();
    void Change(const MenuRow& row, int d);
    void Activate(const MenuRow& row);
    void StartDraft(const std::string& section, const std::string& mode);
    void SaveDraft();
    void SaveSettings();
    std::vector<int> DraftTracks() const;          // tracks of the draft's section
    std::vector<std::string> DraftCars() const;    // cars of the draft's track
    int MaxOpponents() const;
    LaunchRequest BuildLaunch();
    LaunchRequest BuildWorldTour() const;
    LaunchRequest BuildS1Intro(const ContentTrack& t) const;
    // Screamer 1's intro over the attract race of the rotation's next track; the rotation moves on and is saved.
    void LaunchS1Attract();
    void LeaveS1Pages(const std::string& destination);
    bool MenuOpensInS1() const;              // the next menu session opens on the S1 main page
    const std::vector<std::string>& S1MenuWords() const; // the user's MENU.TXT lines (pack), cached
    void CommonArgs(std::vector<std::wstring>& a) const;

    std::vector<MenuRow> TitleRows() const;
    std::vector<MenuRow> GameRows() const;
    std::vector<MenuRow> S1MainRows() const;
    std::vector<MenuRow> S1OptionsRows() const;
    std::vector<MenuRow> S1ChampRows() const;
    std::vector<MenuRow> S1SpecialRows() const;
    std::vector<MenuRow> S1AttackRows() const;
    std::vector<MenuRow> S1NameRows() const;
    std::vector<MenuRow> S1TrackRows() const;
    // TRACK SELECTION's row (the original numbers of the tracks it shows) and where it starts.
    std::vector<int> S1RowTracks(bool requireProps = false) const;
    void OpenS1Track(int current);
    // ENTER on the track row: CAR SELECTION on the chosen track's cars (increment 4b), or refused (not installed).
    void S1TrackEnter();
    // CAR SELECTION's row (the user's CARDAT entries the profile's unlock level offers) and where it starts.
    std::vector<int> S1RowCars() const;
    std::vector<MenuRow> S1CarRows() const;
    // ENTER on the car row: the NORMAL GAME race (LOADING first), or refused with the remaster's line.
    void S1CarEnter();
    // The NORMAL GAME race of the car row's track and car: the classic race with the S1 OPTIONS' laps, difficulty, DETAIL
    // and MUSIC, nine opponents, the player behind them (the original's grid), the track's own sky.
    LaunchRequest BuildS1Normal(const ContentTrack& t, int entry) const;
    // Each special mode starts one lap alone from the same grid slot unless racing a ghost.
    LaunchRequest BuildS1Special(const ContentTrack& t, int entry) const;
    const std::vector<std::string>& S1TrackNames() const; // the user's TRACKDAT.TXT names (pack), cached
    std::vector<MenuRow> WorldRows() const;
    std::vector<MenuRow> SetupRows() const;
    std::vector<MenuRow> TourRows() const;
    std::vector<MenuRow> MultiplayerRows() const;
    std::vector<MenuRow> OptionsRows() const;
    std::vector<MenuRow> PageRows() const;
    std::vector<MenuRow> PickerRows() const;
    std::vector<MenuRow> PauseRows() const;
    std::vector<MenuRow> CockpitRows() const;
    std::vector<MenuRow> ResultsRows() const;

    const ContentIndex* index_ = nullptr;
    ContentIndex empty_;
    SetupReport setup_;
    enum class AutoInstall { None, Cpu, RealEsrgan };
    AutoInstall autoInstall_ = AutoInstall::None;
    AutoInstall failedInstall_ = AutoInstall::None; // explicit retry only
    bool setupOptions_ = false;
    void SaveSetup(AutoInstall request);
    FrontendSettings* settings_ = nullptr;
    int binding_ = -1;
    std::string bindingHint_;
    std::wstring settingsPath_;
    std::vector<Frame> stack_;
    std::vector<FrontendCommand> commands_;
    Draft draft_;
    std::string lobbyAddress_ = "127.0.0.1:27601";
    int lastDestructionTime_ = 0; // previous match's lighting, kept out of the saved settings
    std::string page_;
    LaunchRequest launch_, launched_;
    RaceResultsView results_;
    std::string loading_;
    std::string pauseCamera_; // camera chosen in the pause menu (empty: the launch's)
    int cockpitModel_ = -1, cockpitMirrors_ = 0;
    CockpitAdjustment cockpitEdit_;
    bool cockpitSaveError_ = false;
    bool inRace_ = false;
    double age_ = 0.0;
    bool fromS1Main_ = false; // the draft was started from the S1 main page (the race returns there)
    bool s1Exit_ = false;     // ESC on the S1 main page: the next menu is the selector
    mutable bool s1WordsLoaded_ = false;
    mutable std::vector<std::string> s1Words_;
    mutable S1TypedWords s1TypedWords_;
    S1TypedWords::Handler s1WordHandler_;
    void ApplyS1Word(size_t row);
    S1RaceEffects effects_;
    int difficultyLabel_ = -1;
    S1Profile s1Profile_;
    void OpenCareer(s1championship::Page page, double black = 21.0 / s1championship::kHz);
    void LeaveCareer();
    void BeginCareer();
    void ReturnFromCareer();
    void CareerInput(MenuAction action);
    s1championship::Page careerPage_ = s1championship::Page::Welcome;
    s1championship::Progress career_;
    std::optional<s1championship::Progress> liveCareer_;
    s1championship::Decision careerDecision_;
    double careerBlink_ = 0.0;
    double careerBlack_ = 0.0;
    int careerFocus_ = 0;
    bool resumeCareer_ = false;
    bool forcedRace_ = false;
    s1championship::TestResults forcedResults_;
    bool showTrackNotice_ = false;
    bool s1ReverseTest_ = false;
    std::wstring s1ProfilePath_;
    double s1Idle_ = 0.0;   // seconds on the S1 main page since it opened or since the last input
    double s1Leave_ = -1.0; // the page's fade-out (idle return, leaving for a game screen): seconds into it (< 0: none)
    std::string s1LeaveTo_; // mode key or records during fade-out, empty on the idle return
    std::vector<S1Sfx> sounds_; // the original menu's sounds not yet taken (TakeSound)
    void Sound(S1Sfx s) { sounds_.push_back(s); }
    // The value of an argument of a command line (added when it is not there yet); SetArgs: pairs of them.
    static void SetArg(std::vector<std::wstring>& a, const std::wstring& name, const std::wstring& value);
    static void SetArgs(std::vector<std::wstring>& a, const std::vector<std::wstring>& pairs);
    bool s1Launched_ = false;
    bool s1NetworkNotFound_ = false;
    int s1Entries_ = 0;
    S1NameEntry s1Name_;
    S1TrackChoice s1Track_;
    S1CarChoice s1Car_;
    int s1CarTrack_ = -1;        // the car row's track (index into ContentIndex::tracks)
    mutable bool s1CarsLoaded_ = false;
    mutable std::vector<S1CarStats> s1Cars_;
    mutable bool s1TrackNamesLoaded_ = false;
    mutable std::vector<std::string> s1TrackNames_;
    mutable bool s1GameTextLoaded_ = false;
    mutable std::vector<std::string> s1GameText_;
    S1PlayAgain s1Again_;            // PLAY AGAIN? of the S1 race (increment 5a)
    bool s1AgainDone_ = false;       // its command has been issued
    std::vector<MenuRow> S1PlayAgainRows() const;
    // Increment 5b: the race's result, VIEW RECORDS' track and chosen total row.
    S1RaceResult s1Result_;
    int s1RecordsTrack_ = 1;
    int s1RecordRow_ = 0;
    std::vector<MenuRow> S1RecordsListRows() const;
    std::vector<MenuRow> S1RecordsRows() const;
    void EnterS1Result();
    // Increment 6: the race's replay file, the records screen's refusal line, a replay session's ESC.
    std::wstring s1RaceReplay_;
    std::string s1RecordsLine_;
    std::array<std::string, s1records::kRows> s1ReplayHints_;
    bool s1ReplayLeave_ = false;
    void S1RecordsEnter();
    // The chosen mode survives leaving the pages for the name ring and both selection rows.
    std::string s1Game_ = "normal";
    int s1SpecialFocus_ = 0;
    mutable std::array<std::optional<bool>, S1Profile::kLayouts> s1PropSupport_{};
    bool s1AttackResume_ = false;
    std::string s1GhostLine_;
    int s1AttackFocus_ = 0;
    bool s1AttackKept_ = false;
};

// The S1 main page's idle return (measured on the original's palette: DOSBox recordings of 2026-12-03).
namespace s1menu
{
constexpr double kIdleReturn = 29.8; // s untouched after the page's fade-in (s1intro::kMenuFadeIn) completes
constexpr double kFadeOut = 0.5;     // then the picture fades to black, linearly
} // namespace s1menu

// Scripted menu input: "time action [count | text]" per line (# comments), for the headless
// tests (--menu-test: times ignored, plus expectations) and for recordings (--menu-script:
// actions at session time). Actions: up down left right accept back pause prev next,
// type TEXT, erase, wait; recordings also take "autopilot" (the race started from the menu
// drives itself) and "results S" (open the results after S seconds of race).
struct MenuScriptLine
{
    double t = 0.0;
    std::string verb;
    std::string arg;
    int count = 1;
};
bool LoadMenuScript(const std::wstring& path, std::vector<MenuScriptLine>& lines, bool timed);
// Turns a script action into events (empty for a non-action verb).
std::vector<MenuEvent> ScriptEvents(const MenuScriptLine& l);

// --menu-test FILE: runs a test script against the real settings logic and content index, no
// window or GPU. Returns the exit code (0 = every expectation met).
int RunMenuTest(const std::wstring& script, const std::wstring& indexPath, const std::wstring& settingsPath,
                bool unlockS1 = false, const s1championship::TestResults& forced = {});
// --menu-preview DIR: CPU previews of every screen at width x height (src/FrontendTest.cpp).
int RunMenuPreview(const std::wstring& dir, const std::wstring& indexPath, unsigned width, unsigned height,
                   const std::wstring& backdrop, const std::wstring& records, bool forceRaster = false, bool noStreamline = false);
