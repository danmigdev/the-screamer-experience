#pragma once

#include "ClassicDriving.h"
#include "ClassicTestDriver.h"
#include "Ghost.h"
#include "Input.h"
#include "Net.h"
#include "Overlay.h"
#include "PlayerCar.h"
#include "RaceHud.h"
#include "S1Records.h"
#include "S1Challenge.h"
#include "S1RaceEffects.h"
#include "ScreamerScene.h"

#include <memory>

// Command line options of the race (player car, multiplayer, scripted tests).
struct RaceOptions
{
    bool player = false;       // --player: car slot 0 (or the slot the host assigns) is driven by the player
    bool autopilot = false;    // --autopilot: the player car drives itself (tests)
    bool autopilotShifts = false; // opt in to simulated gear presses for manual test runs
    std::wstring inputScript;  // --input-script FILE: timed throttle / brake / steer (tests)
    bool matchmaking = false;
    int splitSeat = 0; // 1 keyboard, 2 gamepad, 0 ordinary race
    std::string host;          // --host [IP:]PORT
    std::string join;          // --join IP:PORT
    int autostart = 0;         // --autostart N: the host starts the countdown once N players are in
    float countdown = 3.0f;    // --countdown S
    float netLagMs = 0.0f;     // --net-sim LOSS,MS: simulated loss (%) and one-way delay on send (tests)
    float netLossPercent = 0;
    bool netSilentExit = false; // --net-no-bye: quit without the goodbye, as if crashed (tests)
    std::wstring trace;        // --trace FILE: CSV of every car's position per frame (tests)
#ifdef TSE_S2_SETUP
    bool verifyS2Replay = false; // headless installation check through the finish
#endif
    // Driving model of the local car (src/DrivingChoice.*): "" chooses by the content (the classic
    // S1 model, src/ClassicDriving.*, on an original S1 track with its local driving data; else the
    // arcade model), "arcade" or "classic" force one.
    std::string driving;      // --driving classic|arcade
    std::wstring drivingData; // --driving-data FILE (the content's MAPn_drive.json, tools/s1_drive_data.py)
    // Chase camera of the classic model (src/ClassicCamera.*): "near" (default) or "far", the
    // original's chase views, or "engine", the race's own chase camera.
    std::string classicCamera = "near"; // --classic-camera near|far|engine
    // The original's difficulty file of a classic race (S1-072 increment 3b): 0..4 for files A..E, 1 (B) by default:
    // the checkpoint clock's bonus and the opponents' pace (ClassicDifficultyPace). Screamer 1's OPTIONS set it (their
    // three values in order: A, B, C).
    int difficulty = 1; // --difficulty A..E
    bool overdrive = false; // extra rival pace on an S1 normal race using file E
    // Tests with --driving classic (src/ClassicTestDriver.*): the original's automatic test driver
    // steering by a local reference-point file, and a CSV of every fixed step it drove.
    std::string testDriver;     // --test-driver follower|taps
    std::wstring testRefPoints; // --test-ref-points FILE (x,z,dir in original units and heading convention)
    std::wstring testStepLog;   // --test-step-log FILE
    // Front end (src/Frontend.*): race length, the time trial's ghost, lap records.
    int laps = 0;              // --laps N (0 = the track's 3)
    bool timeTrial = false;    // --time-trial: alone on the track (with --opponents 0), the ghost of the best lap
    bool ghost = true;         // --ghost on|off (time trial)
    std::wstring records;      // --records FILE (default: records.json in the settings folder)
    std::wstring ghostDir;     // --ghost-dir DIR (default: ghosts\ in the settings folder)
    bool recordsGiven = false; // records / ghosts written for autopilot laps only when given (tests)
    // Filled by main.cpp: the track file and the player's car model in it (record key).
    std::wstring trackFile;
    int carModel = 0;
    bool manual = false; // the chosen entry in the local S1 driving data
    // --player-slot N (single-player races): the player's grid slot (0 = the pole, as before). Screamer 1's NORMAL GAME
    // (S1-072 increment 4b) passes the last one: the original's player starts behind the opponents (measured: place 10,
    // on the last racing line's start).
    int playerSlot = 0;
    // --grid-line N (a single-player race alone, --opponents 0): the player's car starts on racing line N (its start point;
    // the autopilot follows it) instead of the first. Screamer 1's TIME ATTACK (S1-072 increment 7a) passes one of the last
    // two grid places (measured). -1: the first line, as before.
    int gridLine = -1;
    // Screamer 1's NORMAL GAME race (S1-072 increment 5b; main.cpp sets s1Clocks with --s1-race-start): the original's
    // race clocks (src/S1Records.h S1RaceClocks): TOTAL and LAP TIME from the first crossing of the line, the laps
    // counted at the line, the BEST LAP clock starting at the lap to beat (--s1-best-lap; < 0: the fresh record), the HUD's
    // clocks and position stopped when the race is over. Needs the classic model (the line is its marker 0).
    S1Challenge challenge = S1Challenge::None;
    S1RaceEffects effects;
    S1DrivingAssists s1Assists;
    bool s1Clocks = false;
    double s1LapToBeat = -1.0;
    bool isolatedProfile = false; // opt-in local profiles never read or write the default player's files
    bool Enabled() const { return player || !host.empty() || !join.empty(); }
};

// The race's results for the results screen (main.cpp turns them into RaceResultsView).
struct RaceResults
{
    struct Car
    {
        int slot = 0;
        int laps = 0;          // laps completed
        double finish = -1.0;  // race clock at the finish (< 0: not finished)
        float best = 0.0f;     // best lap (s)
        float progress = 0.0f; // laps, fractional
        bool you = false;
        bool human = false;
    };
    std::vector<Car> cars; // in race order
    std::vector<float> yourLaps;
    float bestLap = 0.0f;
    float previousRecord = 0.0f; // the stored best lap before this race (0 = none)
    bool newRecord = false;
    bool ghostSaved = false;
    bool finished = false;
    bool timeTrial = false;
    int laps = 3;
    double clock = 0.0;
};
// Parses the race option at argv[i] (advancing i past its value); false if it is not one.
bool ParseRaceArg(int argc, wchar_t** argv, int& i, RaceOptions& o);
const char* RaceUsage();

// The race around ScreamerScene: the local player's car (input -> driving model -> CarState),
// lap counting, reset, the contact response of the scene's contact pass for it (feat/physics),
// the countdown, the chase camera, extra HUD
// and the network session (host: race clock, AI and relay of the players; client: own car,
// interpolated remote cars). Hooks into the scene through onStep / onReset /
// onExternalContact and external cars.
class RaceSession
{
public:
    ~RaceSession();
    bool Init(ScreamerScene& scene, const RaceOptions& opt);
    // PLAY AGAIN? retains this event's loaded track, cars and driver data.
    bool RestartS1(double lapToBeat, int gridLine, bool autopilot = false);
    static bool SetUpReplayLamps(ScreamerScene& scene, const std::wstring& track, const std::wstring& driving);
    void SetWindow(HWND hwnd, const FrontendSettings& settings) { input_.SetWindow(hwnd, settings); }
    // Input, network and race clock for this frame; returns the scene time to simulate to.
    double Advance(double frameDt, bool paused);
    // After scene Update: chase camera, network send, statistics.
    void AfterSceneUpdate(CameraMode mode, double frameDt);
    // Scene contacts plus any player wall and lamp effects produced by the classic fixed steps.
    const std::vector<ContactEvent>& EffectContacts() const
    {
        return effectContacts_.empty() ? scene_->Contacts() : effectContacts_;
    }
    // The race's HUD information (data) and its default drawing (src/RaceHud.cpp).
    RaceHudInfo HudInfo() const;
    // startLights: the original HUD shows the countdown (no countdown digits / GO! banner); endBanners false: another
    // screen shows the race's end (no FINISHED / TIME OVER banner; Screamer 1's end screen).
    void BuildHud(OverlayFrame& out, const FontAtlas& font, UINT width, UINT height, bool startLights = false,
                  bool endBanners = true) const;
    // --sim-only: no window, no GPU. Runs `seconds` of 1/60 s frames (paced in real time in a
    // network session), logs, says goodbye and returns the exit code.
    int RunHeadless(double seconds, CameraMode mode, const std::wstring& saveReplay = {});
#ifdef TSE_S2_SETUP
    static bool CheckS2Replay(ScreamerScene& scene, const S1Replay& recording, const CameraMode* playback = nullptr);
#endif
    void Shutdown();
    // Front end: the menu has the keys (pause menu): the car gets no input meanwhile.
    void SetInputBlocked(bool blocked) { inputBlocked_ = blocked; }
    RaceResults Results() const;
    bool Networked() const { return net_.GetRole() != net::Session::Role::None; }
    // The camera after `mode` (key C). With the classic model's chase views the near view goes to
    // the far one first (blended, as the original's view switch), then on to the next mode.
    CameraMode NextCamera(CameraMode mode);
    // The local S1 race keeps the driver's selection separate from temporary and debug cameras.
    bool SelectS1Camera(ClassicView view, bool snap);
    bool S1CameraBusy() const { return classicCrashView_ || classicCam_.Current().blending; }
    CameraMode S1CameraMode() const { return classicCam_.Interior() ? CameraMode::Interior : CameraMode::Chase; }
    bool HideS1CameraCar(bool endCamera) const;
    uint32_t CameraResets() const { return classic_ ? classic_->Resets() : resets_; }
    // Screamer 1's NORMAL GAME race clocks (RaceOptions::s1Clocks, increment 5b): on, the HUD's values (S1Hud: LAP n,
    // POSITION, TOTAL, LAP TIME, BEST LAP; the telemetry's own clock kept in t.clock for the HUD's easing), the race's
    // result for the records and PLAY AGAIN? (S1Result), the clock of the first crossing of the line (< 0: not yet).
    const S1ChallengeRun& Challenge() const { return challenge_; }
    uint32_t TakeGateCues()
    {
        const auto count = gateCues_;
        gateCues_ = 0;
        return count;
    }
    bool S1ClocksOn() const { return s1ClocksOn_; }
    float EngineRpm01() const; // local player's tachometer and engine loop
    float EngineLoad() const { return classic_ ? classic_->Core().Throttle() : frameInput_.raw.throttle; }
    int CheckpointRefills() const { return classicClock_.Refills(); }
    int BendMarker() const
    {
        const int zone = classic_ ? classic_->Zone() : -1;
        return classicData_ && size_t(zone) < classicData_->zones.size() && classicData_->zones[size_t(zone)].bend ? zone : -1;
    }
    void S1Hud(CarTelemetry& t) const;
    S1RaceResult S1Result() const;
    const S1RaceClocks& S1Clocks() const { return s1Clocks_; }
    double S1FirstLine() const { return s1FirstLine_; }
    // The race clock (s; negative during the countdown): the S1 replay's frames are recorded on it (S1-072 increment 6).
    double Clock() const { return clock_; }
    // The local car's progress round the track (laps since the grid; S1 TIME ATTACK's POSITION against its ghost, 7a).
    float Progress() const { return progress_; }

private:
    void OnStep(float dt);
    void OnReset();
    void SetLocalSlot(int slot);
    bool SelectDrivingModel();
    // Knock-over props of a classic race (c7): the street lamps of the track's local generation
    // (<track>_lamps.json beside the track file) that stand where the original has no collision
    // (ClassicKnockPropSpot), made props of the scene (ScreamerScene::BuildKnockProps).
    static void SetUpKnockProps(ScreamerScene& scene, const std::wstring& track, const ClassicTrackArea& area);
    void LogClassic();
    void PlaceOnGrid();
    bool TakeOver();
    void ResetToRoad();
    bool StaticResetGrid(bool beforePlacement) const;
    bool SettlingResetPair() const;
    void TrackProgress(float dt);
    void ApplyDriveState(float dt);
    void ApplyRemote(int k, const net::CarSample& s, float dt);
    void MakeAi(int k);
    void OnExternalContact(size_t k, const DirectX::XMFLOAT3& push, const DirectX::XMFLOAT3& dv, float dYawRate);
    void CountContacts();
    void UpdateCamera(float dt);
    void OnClassicStep(const ClassicCarView& car);
    void ClassicCarContacts(float dt);
    ClassicDrawnBox ClassicDrawnBoxNow() const;
    bool ClassicDrawnWall(const ClassicWallBox& q, ClassicWallHit& hit);
    bool SetUpTestDriver();
    DriveInput TestDriverInput(const DriveInput& given);
    DriveInput ClassicEndControls(const DriveInput& in) const;
    void ClassicClockStep();
    void LogTestStep();
    void SnapClassicCamera();
    void UpdateClassicCamera(float dt);
    ClassicCarView CameraCar() const;
    void UpdateInterpDelay(int k, double dt);
    void WheelRadii(int k, float& front, float& rear) const;
    net::CarSample LocalSample() const;
    net::CarSample AiSample(int k) const;
    double WallNow() const;
    void WriteTrace(double now);
    void LogSummary() const;

    ScreamerScene* scene_ = nullptr;
    RaceOptions opt_;
    RoadModel road_;
    std::vector<LineFrame> lines_; // racing line of every car slot (grid, autopilot)
    std::unique_ptr<IDrivingModel> driver_;
    // --driving classic: the sidecar, the player's car record, the driver as the classic model
    // (logs), its last logged state.
    std::unique_ptr<ClassicDriveData> classicData_;
    const ClassicCarSpec* classicCar_ = nullptr;
    ClassicDrivingModel* classic_ = nullptr;
    int classicZone_ = -2;
    bool classicSliding_ = false, classicSpinning_ = false, classicLocked_ = false, classicLaunch_ = false;
    double nextClassicLog_ = 0.0;
    // The classic model's car contacts [S1 6.11]: per car, the knock speed an AI car took from
    // the player (m/s, x and z; it decays and moves the car each step), the race time it last
    // touched the player, and the car touched in the last step (-1 none; step log).
    std::vector<DirectX::XMFLOAT2> classicKnock_;
    std::vector<double> classicTouch_;
    int classicContactCar_ = -1;
    std::vector<uint32_t> classicWallFaces_; // drawn walls near the classic car's box (scratch)
    std::vector<ContactEvent> effectContacts_; // this frame only, separate from damage, scoring and replay
    // The original's checkpoint clock (classic model, single player): started at GO, stepped with
    // the model; out of time and stopped, the race is over for the car (classicTimeOver_).
    ClassicCheckpointClock classicClock_;
    S1ChallengeRun challenge_;
    uint32_t gateCues_ = 0;
    float checkpointSeconds_ = 0;
    void AwardChallenge(size_t index, unsigned seconds, bool gate);
    bool classicTimeUpLogged_ = false, classicTimeOver_ = false, classicTumbling_ = false;
    // Screamer 1's race clocks (increment 5b): the model, on, the line crossings seen (the checkpoint clock's), the scene
    // step being simulated (a fixed step's race time inside it), the first crossing's clock.
    S1RaceClocks s1Clocks_;
    bool s1ClocksOn_ = false;
    int s1Lines_ = 0;
    float stepDt_ = 0.0f;
    double s1FirstLine_ = -1.0;
    void S1ClocksStep();
    // The chase view to go back to after a crash tumble's crash view.
    ClassicView classicViewBeforeCrash_ = ClassicView::Near;
    bool classicCrashView_ = false;
    // --test-driver: the driver, whether it decided the step just taken and with which keys, its
    // step log, the time of the last environment contact logged.
    std::unique_ptr<ClassicTestDriver> testDriver_;
    bool testDecided_ = false;
    ClassicTestDriver::Keys testKeys_;
    FILE* testLog_ = nullptr;
    uint32_t testWallHits_ = 0;
    double lastEnvTouch_ = -10.0;
    Autopilot autopilot_;
    InputDevice input_;
    InputFrame frameInput_;
    net::Session net_;
    int localSlot_ = -1;
    float wheelbase_ = 2.8f;
    int laps_ = 3;

    uint8_t phase_ = net::kLobby;
    double clock_ = 0.0;     // race clock (s), negative during the countdown
    double sceneTime_ = 0.0; // what the scene simulated to (monotonic, >= 0)
    double lastWall_ = -1.0;
    double frameDt_ = 0.0;
    LARGE_INTEGER freq_ = {};
    bool offline_ = false; // client that lost its host: AI simulated locally again
    std::vector<bool> remote_;

    // Progress of the local car along the reference line.
    float sPrev_ = 0.0f, sUnwrapped_ = 0.0f, progress_ = 0.0f, maxProgress_ = 0.0f;
    int lapsDone_ = 0;
    S2ResetProgress resetProgress_;
    bool resetGridClear_ = false;
    double lapStartClock_ = 0.0;
    float bestLap_ = 0.0f;
    std::vector<float> lapTimes_;
    bool finished_ = false;
    double finishTime_ = 0.0;
    int finishPosition_ = 0;
    float stuckTime_ = 0.0f;
    uint32_t resets_ = 0;
    float maxOutside_ = -1e9f; // how far the car's centre got past a road edge (m)
    double lastWallLog_ = -10.0;

    // Contact statistics.
    uint32_t contacts_ = 0;
    uint32_t propsKnocked_ = 0; // knock-over props the classic car tipped over (c7)
    std::vector<double> lastTouch_; // per car: scene time of the last contact with it
    double lastContactLog_ = -10.0;

    // Chase camera.
    bool camInit_ = false;
    DirectX::XMFLOAT3 camDir_ = {0, 0, 1};
    DirectX::XMFLOAT3 camCarPos_ = {};
    float camEyeY_ = 0.0f;
    // The classic chase camera (--driving classic): updated after every fixed step of the model,
    // shown between its last two states; snapped at the start and after a reset.
    bool classicCamera_ = false; // used for the chase view
    bool s1ViewSelected_ = false;
    ClassicChaseCamera classicCam_;
    ClassicChaseCamera::State classicCamPrev_, classicCamCur_;
    bool classicCamReady_ = false;
    uint32_t classicCamResets_ = 0;
    bool classicCamShown_ = false; // this frame's camera is the classic one (trace)
    ClassicChaseCamera::Pose classicPose_;

    double lastSend_ = -1.0;
    double hostLostAt_ = -1.0;
    double nextStateLog_ = 0.0;
    // Remote cars are shown interpDelay_ in the past: at least kInterpDelay, more when their
    // states arrive older (relayed players, latency), so that they stay interpolated.
    std::vector<double> interpDelay_;
    std::vector<double> arrivalAge_; // decaying max of the newest state's age (s)
    std::vector<double> lastNewest_; // race time of the newest state seen last frame (-1e9: none)
    double nextDelayLog_ = 0.0;
    FILE* trace_ = nullptr;
    RaceHudInfo::Banner lastBanner_ = RaceHudInfo::Banner::None;

    // Front end: input blocked by the pause menu; every car's laps (results); lap records and
    // the time trial's ghost (src/Ghost.*, src/Records.*).
    bool inputBlocked_ = false;
    void TrackCars();
    void UpdateGhost();
    std::vector<float> lapQueue_; // timed laps of the local car not yet taken by UpdateGhost
    std::vector<int> carLaps_;
    std::vector<double> carLapStart_, carFinish_;
    std::vector<float> carBest_;
    std::string recordKey_;
    std::wstring recordsPath_, ghostPath_;
    bool keepRecords_ = false;
    float previousRecord_ = 0.0f;
    bool newRecord_ = false, ghostSaved_ = false;
    std::unique_ptr<GhostLap> ghostBest_, ghostLap_;
    std::vector<size_t> poseDraws_;
    std::vector<DirectX::XMFLOAT4X4> poseWorlds_;
    int ghostLapsSeen_ = 0;
    bool ghostShown_ = false;
    // Ghost replay check (logged): frames shown, how far its centre got past a road edge (- =
    // inside), its height off the reference line.
    uint64_t ghostFrames_ = 0;
    float ghostMaxOff_ = -1e9f, ghostMaxDy_ = 0.0f, ghostHint_ = -1.0f;
    double ghostGapSum_ = 0.0; // distance ghost - player's car this lap (log)
    uint64_t ghostGapN_ = 0;
};
