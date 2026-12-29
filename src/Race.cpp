#include "Race.h"
#include "DrivingChoice.h"
#include "S2Chase.h"
#include "Json.h"

#include "Records.h"
#ifdef TSE_S2_SETUP
#include "S2Replay.h"
#endif

#include <cctype>
#include <cmath>
#include <cstdio>
#include <cwchar>
#include <limits>

#ifndef CREATE_WAITABLE_TIMER_HIGH_RESOLUTION
#define CREATE_WAITABLE_TIMER_HIGH_RESOLUTION 0x00000002
#endif

using namespace DirectX;

namespace
{
constexpr double kInterpDelay = 0.1;       // remote cars are shown at least this far in the past (s)
constexpr double kMaxInterpDelay = 0.3;    // ... and at most this far (s)
constexpr double kSnapshotPeriod = 1.0 / 30.0;
constexpr double kStatePeriod = 1.0 / 60.0;
constexpr float kKmh = 256.0f * 340.0f / 21000.0f; // speed as the HUD shows it (ScreamerScene.cpp)

float Smooth(float current, float target, float dt, float tau)
{
    return tau <= 0.0f ? target : current + (target - current) * (1.0f - std::exp(-dt / tau));
}
float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }

XMFLOAT3 FlatForward(const XMFLOAT4& rot)
{
    XMFLOAT3 f;
    XMStoreFloat3(&f, XMVector3Rotate(XMVectorSet(0, 0, 1, 0), XMLoadFloat4(&rot)));
    const float l = std::sqrt(f.x * f.x + f.z * f.z);
    return l > 1e-4f ? XMFLOAT3(f.x / l, 0.0f, f.z / l) : XMFLOAT3(0, 0, 1);
}

// Chassis axes of a car driven from outside, from its orientation (+X right, +Y up, +Z
// forward): the scene draws it and the contact pass (feat/physics) collides it with them.
void ChassisAxes(const XMFLOAT4& rot, XMFLOAT3& fwd, XMFLOAT3& right, XMFLOAT3& up)
{
    const XMMATRIX m = XMMatrixRotationQuaternion(XMLoadFloat4(&rot));
    XMStoreFloat3(&right, m.r[0]);
    XMStoreFloat3(&up, m.r[1]);
    XMStoreFloat3(&fwd, m.r[2]);
}

// Turn rate between two headings (rad/s, + = nose to the right) over dt; 0 without a step.
float YawRate(const XMFLOAT3& fwdBefore, const XMFLOAT3& fwdNow, float dt)
{
    if (dt <= 0.0f) return 0.0f;
    float d = std::atan2(fwdNow.x, fwdNow.z) - std::atan2(fwdBefore.x, fwdBefore.z);
    if (d > XM_PI) d -= XM_2PI;
    if (d < -XM_PI) d += XM_2PI;
    return d / dt;
}

uint32_t Fnv(uint32_t h, const void* data, size_t n)
{
    const uint8_t* p = static_cast<const uint8_t*>(data);
    for (size_t i = 0; i < n; ++i) h = (h ^ p[i]) * 16777619u;
    return h;
}

} // namespace

// ---- Options ------------------------------------------------------------------------------

bool ParseRaceArg(int argc, wchar_t** argv, int& i, RaceOptions& o)
{
    const std::wstring a = argv[i];
    std::wstring v;
    auto value = [&]() {
        if (i + 1 >= argc) return false;
        v = argv[++i];
        return true;
    };
    if (a == L"--player") o.player = true;
    else if (a == L"--overdrive") o.overdrive = true;
    else if (a == L"--s1-manual") o.manual = true;
    else if (a == L"--autopilot") o.player = o.autopilot = true;
    else if (a == L"--autopilot-shifts") o.autopilotShifts = true;
    else if (a == L"--input-script" && value()) { o.inputScript = v; o.player = true; }
    else if (a == L"--host" && value()) { o.host = WideToUtf8(v); o.player = true; }
    else if (a == L"--join" && value()) { o.join = WideToUtf8(v); o.player = true; }
    else if (a == L"--match" && value()) { o.join = WideToUtf8(v); o.player = o.matchmaking = true; }
    else if (a == L"--autostart" && value()) o.autostart = _wtoi(v.c_str());
    else if (a == L"--countdown" && value()) o.countdown = std::max(0.0f, float(_wtof(v.c_str())));
    else if (a == L"--net-sim" && value())
    {
        const size_t comma = v.find(L',');
        o.netLossPercent = float(_wtof(v.c_str()));
        o.netLagMs = comma == std::wstring::npos ? 0.0f : float(_wtof(v.c_str() + comma + 1));
    }
    else if (a == L"--net-no-bye") o.netSilentExit = true;
    else if (a == L"--trace" && value()) o.trace = v;
#ifdef TSE_S2_SETUP
    else if (a == L"--verify-s2-replay") o.verifyS2Replay = true;
#endif
    else if (a == L"--driving" && value()) o.driving = WideToUtf8(v);
    else if (a == L"--driving-data" && value()) o.drivingData = v;
    else if (a == L"--classic-camera" && value()) o.classicCamera = WideToUtf8(v);
    else if (a == L"--difficulty" && value())
    {
        const int file = ClassicDifficultyFile(WideToUtf8(v));
        if (file < 0) LogWarn("--difficulty %s: expected a difficulty file's letter, A..E", WideToUtf8(v).c_str());
        else o.difficulty = file;
    }
    else if (a == L"--test-driver" && value()) { o.testDriver = WideToUtf8(v); o.player = true; }
    else if (a == L"--test-ref-points" && value()) o.testRefPoints = v;
    else if (a == L"--test-step-log" && value()) o.testStepLog = v;
    else if (a == L"--laps" && value()) o.laps = std::clamp(_wtoi(v.c_str()), 1, 99);
    else if (a == L"--time-trial") o.timeTrial = o.player = true;
    else if (a == L"--ghost" && value()) o.ghost = v != L"off" && v != L"0";
    else if (a == L"--records" && value()) { o.records = v; o.recordsGiven = true; }
    else if (a == L"--ghost-dir" && value()) { o.ghostDir = v; o.recordsGiven = true; }
    else if (a == L"--s1-best-lap" && value()) o.s1LapToBeat = std::max(0.0, _wtof(v.c_str()));
    else if (a == L"--grid-line" && value()) o.gridLine = std::clamp(_wtoi(v.c_str()), 0, 63);
    else return false;
    return true;
}

const char* RaceUsage()
{
    return "Race (original tracks):\n"
           "  --player                 drive car 1 yourself (AI for the rest); 3 s countdown\n"
           "  --host [IP:]PORT         host a multiplayer race on UDP PORT (implies --player); IP binds one\n"
           "                           interface only (127.0.0.1: local tests without a firewall prompt)\n"
           "  --join IP:PORT           join a hosted race (implies --player)\n"
           "  --match HOST:PORT[/ROOM] connect to the online lobby and match by track and laps\n"
           "  --split-screen           two local drivers on one display (arrows and WASD or a gamepad)\n"
           "  --autostart N            host: start the countdown once N players are in (default: Enter)\n"
           "  --countdown S            countdown length (default 3)\n"
           "  --autopilot              the player car drives itself (tests)\n"
           "  --autopilot-shifts       with --autopilot and --s1-manual, press the gear keys (tests)\n"
           "  --input-script FILE      timed 'time throttle brake steer [reset] [handbrake]' lines (tests)\n"
           "  --net-sim LOSS,MS        simulate LOSS % packet loss and MS ms one-way delay on send (tests)\n"
           "  --net-no-bye             quit without telling the others, as if crashed (tests)\n"
           "  --trace FILE             CSV of every car's position per frame (tests)\n"
#ifdef TSE_S2_SETUP
           "  --verify-s2-replay        check every car pose through the finish in an S2 --autopilot --sim-only race\n"
#endif
           "  --driving arcade|classic driving model of your car; by default an original S1 track with the\n"
           "                           classic driving data of its content (--driving-data) uses classic, the\n"
           "                           original S1 handling; content without it, other tracks and network races\n"
           "                           use arcade (the log says why); --driving arcade forces arcade (development)\n"
           "  --driving-data FILE      classic model data (MAPn_drive.json of the local generation, or\n"
           "                           tools/s1_drive_data.py); the installed tse.exe and its menus add it\n"
           "  --difficulty A..E        the original's difficulty file of a classic race (default B; the S1\n"
           "                           OPTIONS use A, B, C and the earned E): checkpoint bonus and opponents' pace\n"
           "  --overdrive              remaster rival pace with --difficulty E on an S1 normal race\n"
           "  --classic-camera near|far|engine  chase view with --driving classic: the original's near (default)\n"
           "                           or far chase view, or the race's own chase camera; key C: near -> far -> next\n"
           "  --test-driver follower|taps  with --driving classic: the original's automatic test driver (tests);\n"
           "                           needs --test-ref-points FILE (x,z,dir: original units and heading convention)\n"
           "  --test-step-log FILE     with --test-driver: CSV of every 50 Hz step it drove\n"
           "  --laps N                 race length in laps (default 3)\n"
           "  --time-trial             alone against the clock (with --opponents 0): best laps, the ghost of the best lap\n"
           "  --ghost on|off           time trial: show the ghost car (default on)\n"
           "  --records FILE           lap records (default %APPDATA%\\TheScreamerExperience\\records.json)\n"
           "                           autopilot laps are kept only with --records or --ghost-dir\n"
           "  --ghost-dir DIR          ghost laps (default %APPDATA%\\TheScreamerExperience\\ghosts)\n"
           "  --s1-best-lap S          Screamer 1's NORMAL GAME race (--s1-race-start): the BEST LAP clock's start, the\n"
           "                           lap to beat (default the fresh record, 180 s; the S1 pages pass the track's record)\n"
           "  --grid-line N            a single-player race alone (--opponents 0): start on racing line N (S1 TIME ATTACK)\n"
           "Driving: arrows / WASD, Space handbrake, R reset to the road, Enter start (host);\n"
           "         gamepad: RT/A throttle, LT/X brake, left stick steer, B handbrake, Y/Back reset, Start\n";
}

// ---- Session --------------------------------------------------------------------------------

RaceSession::~RaceSession() { Shutdown(); }

double RaceSession::WallNow() const
{
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    return double(c.QuadPart) / double(freq_.QuadPart);
}

bool RaceSession::Init(ScreamerScene& scene, const RaceOptions& opt)
{
    scene_ = &scene;
    opt_ = opt;
    input_.SetSplitSeat(opt.splitSeat);
    input_.SetLocalS2(scene.surfaces_.game == 2 && !opt.splitSeat && opt.host.empty() &&
                      opt.join.empty() && !opt.matchmaking);
    QueryPerformanceFrequency(&freq_);

    std::vector<std::vector<XMFLOAT3>> lines;
    std::vector<std::vector<float>> banks;
    uint32_t hash = 2166136261u;
    for (const auto& p : scene.paths_)
    {
        lines.push_back(p.points);
        banks.push_back(p.bank);
        const uint32_t n = uint32_t(p.points.size());
        hash = Fnv(hash, &n, sizeof(n));
        hash = Fnv(hash, p.points.data(), p.points.size() * sizeof(XMFLOAT3));
    }
    LARGE_INTEGER t0, t1;
    QueryPerformanceCounter(&t0);
    if (!road_.Build(scene.vertices_, scene.indices_, scene.track_, lines, banks, scene.world_.FordSheets()))
    {
        LogError("[race] cannot build the road model");
        return false;
    }
    QueryPerformanceCounter(&t1);
    LogInfo("[race] road model built in %.0f ms", double(t1.QuadPart - t0.QuadPart) * 1000.0 / double(freq_.QuadPart));
    const size_t cars = scene.cars_.size();
    lines_.resize(cars);
    // --grid-line (S1 TIME ATTACK, increment 7a): a single-player car alone starts on that racing line.
    const bool alone = opt.gridLine >= 0 && cars == 1 && opt.host.empty() && opt.join.empty() && size_t(opt.gridLine) < lines.size();
    if (opt.gridLine >= 0 && !alone) LogWarn("[race] --grid-line %d: only a single-player race alone on a track with that line", opt.gridLine);
    for (size_t k = 0; k < cars; ++k)
    {
        const size_t line = alone && k == 0 ? size_t(opt.gridLine) : k;
        lines_[k].Build(lines[line], banks[line]);
    }
    if (alone) LogInfo("[race] the car alone starts on racing line %d", opt.gridLine);
    remote_.assign(cars, false);
    lastTouch_.assign(cars, -10.0);
    interpDelay_.assign(cars, kInterpDelay);
    arrivalAge_.assign(cars, 0.0);
    lastNewest_.assign(cars, -1e9);
    if (opt.laps > 0) scene.SetLaps(opt.laps);
    laps_ = scene.telemetry_.laps;
    if (!opt.inputScript.empty() && !input_.LoadScript(opt.inputScript)) return false;
    if (!SelectDrivingModel()) return false;
    if (!SetUpTestDriver()) return false;
    // Screamer 1's NORMAL GAME race clocks (increment 5b): the classic model's line (its marker 0), single player.
    if (opt.s1Clocks)
    {
        s1ClocksOn_ = classicCar_ != nullptr && classicData_ != nullptr && opt.host.empty() && opt.join.empty();
        s1Clocks_.Start(opt.s1LapToBeat >= 0.0 ? opt.s1LapToBeat : s1records::kFreshLap, laps_);
        if (s1ClocksOn_)
            LogInfo("[race] Screamer 1's race clocks: TOTAL and LAP TIME from the first crossing of the line, %d laps at the "
                    "line, BEST LAP from %.2f s", laps_, s1Clocks_.LapToBeat());
        else LogWarn("[race] Screamer 1's race clocks need the classic model on a single-player race: the race's own clocks");
    }
    if (opt.challenge != S1Challenge::None)
    {
        const auto layout = opt.challenge == S1Challenge::Carnage ? s1replay::kCarnageProps : s1replay::kSlalomProps;
        checkpointSeconds_ = scene.SpecialSeconds(size_t(opt.difficulty));
        if (!s1ClocksOn_ || cars != 1 || laps_ != 1 || !(checkpointSeconds_ > 0) || !scene.BuildCourseProps(layout) ||
            !challenge_.Start(opt.challenge, scene.Knock(), scene.CourseGates()))
        {
            LogError("[s1-special] need a solo classic lap with a supported layout and refill");
            return false;
        }
        LogInfo("[s1-special] %s: %zu targets, %.2f s at checkpoints",
                opt.challenge == S1Challenge::Carnage ? "cones" : "gates", challenge_.Targets(), checkpointSeconds_);
    }
    // Lap records (any race with a car of ours; autopilot and scripted laps only when the files
    // are given) and the time trial's ghost (single player).
    if (!opt.isolatedProfile && !opt.trackFile.empty())
    {
        recordKey_ = RecordBook::Key(opt.trackFile, opt.carModel);
        if (classicCar_) recordKey_ += "|classic"; // its own lap records and ghost
        recordsPath_ = opt.records.empty() ? RecordBook::DefaultFile() : opt.records;
        const std::wstring ghostDir = opt.ghostDir.empty() ? RecordBook::GhostFolder() : opt.ghostDir + L"\\";
        if (!opt.ghostDir.empty()) CreateDirectoryW(opt.ghostDir.c_str(), nullptr);
        ghostPath_ = ghostDir + GhostFileName(recordKey_);
        keepRecords_ = opt.challenge == S1Challenge::None &&
                       ((!opt.autopilot && opt.inputScript.empty() && opt.testDriver.empty()) || opt.recordsGiven);
        RecordBook book;
        book.Load(recordsPath_);
        if (const LapRecord* r = book.Find(recordKey_)) previousRecord_ = r->bestLap;
        const bool single = opt.host.empty() && opt.join.empty();
        if (opt.timeTrial && single)
        {
            ghostLap_ = std::make_unique<GhostLap>();
            ghostBest_ = std::make_unique<GhostLap>();
            if (opt.ghost) scene.ConfigureGhost(0); // the player's car is slot 0, model 0
            if (opt.ghost && ghostBest_->Load(ghostPath_, recordKey_))
                LogInfo("[race] ghost of %s: %.2f s lap, %zu frames (%s)", recordKey_.c_str(), ghostBest_->LapTime(),
                        ghostBest_->Frames(), WideToUtf8(ghostPath_).c_str());
            else if (opt.ghost)
                LogInfo("[race] no ghost lap yet for %s: the first lap makes it", recordKey_.c_str());
        }
        LogInfo("[race] records %s (key %s, best lap %s)%s", WideToUtf8(recordsPath_).c_str(), recordKey_.c_str(),
                FormatLapTime(previousRecord_).c_str(), keepRecords_ ? "" : ", not kept (autopilot / script)");
    }

    if (opt.matchmaking)
    {
        if (!opt.host.empty() || !net_.StartMatch(opt.join, hash, int(cars), laps_)) return false;
        if (!opt_.autostart) opt_.autostart = 2;
    }
    else if (!opt.host.empty())
    {
        if (!net_.StartHost(opt.host, hash, int(cars), laps_)) return false;
    }
    else if (!opt.join.empty())
    {
        if (!net_.StartClient(opt.join, hash)) return false;
    }
    scene.networkRace_ = net_.GetRole() != net::Session::Role::None;
    net_.SetSimulation(opt.netLagMs, opt.netLossPercent);
    net_.SetSilentExit(opt.netSilentExit);
    if (!opt.trace.empty())
    {
        const wchar_t* mode = L"w";
#ifdef TSE_S2_SETUP
        // A second capture may have claimed this fresh trace name during scene loading.
        if (opt.isolatedProfile && opt.verifyS2Replay) mode = L"wx";
#endif
        if (_wfopen_s(&trace_, opt.trace.c_str(), mode) != 0 || !trace_)
        {
            LogError("[race] cannot write %s", WideToUtf8(opt.trace).c_str());
            return false;
        }
        // wall = QPC seconds (shared by the processes of one machine); kind: L local player,
        // A AI simulated here, R remote (interpolated, shown `delay` ms in the past).
        std::fprintf(trace_, "wall,clock,phase,local");
        for (size_t k = 0; k < cars; ++k) std::fprintf(trace_, ",kind%zu,x%zu,y%zu,z%zu,delay%zu", k, k, k, k, k);
        // --driving classic: the player's classic model state (SI; steering angle and lock in rad;
        // state letters S slide, P spin, B brake lock, L launch).
        if (classicCar_)
            std::fprintf(trace_, ",c_speed,c_rpm,c_gear,c_throttle,c_brake,c_steer,c_lock,c_slide,c_body,c_load,c_limit,c_k,"
                                 "c_state,c_heading,c_readout,c_steps,cam_view,cam_x,cam_y,cam_z,cam_yaw,cam_pitch,cam_roll");
        std::fprintf(trace_, "\n");
    }

    scene.onStep = [this](float dt) { OnStep(dt); };
    scene.onReset = [this]() { OnReset(); };
    scene.onExternalContact = [this](size_t k, const XMFLOAT3& push, const XMFLOAT3& dv, float dYawRate) {
        OnExternalContact(k, push, dv, dYawRate);
    };
    // The player's slot: the pole, or (single-player) --player-slot (S1 NORMAL GAME: behind the opponents).
    if (net_.GetRole() == net::Session::Role::None && opt_.playerSlot > 0 && size_t(opt_.playerSlot) < scene.cars_.size())
        SetLocalSlot(opt_.playerSlot);
    else if (net_.GetRole() != net::Session::Role::Client) SetLocalSlot(0);
    // The difficulty file's pace on the AI cars of a classic single-player race (the default file B: untouched).
    const bool overdrive = opt_.overdrive && s1ClocksOn_ && ClassicDifficultyLetter(size_t(opt_.difficulty)) == 'E' &&
                           opt_.challenge == S1Challenge::None && !opt_.timeTrial && cars > 1;
    if (overdrive) LogInfo("[s1] Overdrive: rival target speed x%.3f", S1RivalPace::kOverdriveSpeed);
    const bool individual = s1ClocksOn_ && scene.SetS1Pace(*classicData_, size_t(opt_.difficulty), size_t(localSlot_), overdrive);
    if (!individual && classicData_ && net_.GetRole() == net::Session::Role::None && opt_.difficulty != int(ClassicDriveData::kDefaultFile))
    {
        // The acceleration only downwards: the remaster's AI already launches harder (12.5 m/s2, its own) than the
        // original's opponents accelerate; a faster file keeps the AI's own acceleration.
        const ClassicPace pace = ClassicDifficultyPace(*classicData_, size_t(opt_.difficulty));
        const float accel = std::min(1.0f, pace.accel);
        for (size_t k = 0; k < scene.cars_.size(); ++k)
            if (int(k) != localSlot_)
            {
                scene.cars_[k].topSpeed *= pace.speed;
                if (overdrive) scene.cars_[k].topSpeed *= S1RivalPace::kOverdriveSpeed;
                scene.cars_[k].pace = accel;
            }
        if (classicData_->opponents.empty())
            LogInfo("[race] difficulty file %c: the classic data has no opponents (version 3): they race at file B's pace",
                    ClassicDifficultyLetter(size_t(opt_.difficulty)));
        else
            LogInfo("[race] difficulty file %c: the opponents at %.3f of file B's top speed and %.3f of its acceleration (file %.3f)",
                    ClassicDifficultyLetter(size_t(opt_.difficulty)), pace.speed, accel, pace.accel);
    }
    phase_ = net_.GetRole() == net::Session::Role::None ? net::kCountdown : net::kLobby;
    clock_ = -double(opt.countdown);
    LogInfo("[race] %s, %d laps, %zu cars%s", net_.GetRole() == net::Session::Role::Host ? "hosting"
                                            : net_.GetRole() == net::Session::Role::Client ? "joining"
                                                                                           : "single player",
            laps_, cars, opt.autopilot ? ", autopilot" : (input_.HasScript() ? ", input script" : (testDriver_ ? ", test driver" : "")));
    return true;
}

bool RaceSession::RestartS1(double lapToBeat, int gridLine, bool autopilot)
{
    if (!scene_ || !s1ClocksOn_ || Networked() || localSlot_ < 0 || !classic_ || testDriver_) return false;
    if (gridLine != opt_.gridLine)
    {
        // A newly kept TIME ATTACK ghost occupies our previous grid place.
        if (lines_.size() != 1 || gridLine < 0 || size_t(gridLine) >= scene_->paths_.size()) return false;
        const auto& path = scene_->paths_[size_t(gridLine)];
        lines_[0].Build(path.points, path.bank);
        opt_.gridLine = gridLine;
    }
    if (autopilot)
    {
        opt_.autopilot = true;
        if (!opt_.recordsGiven) keepRecords_ = false;
    }
    opt_.s1LapToBeat = lapToBeat;
    if (newRecord_) previousRecord_ = bestLap_;
    newRecord_ = false;
    phase_ = net::kCountdown;
    clock_ = -double(opt_.countdown);
    sceneTime_ = frameDt_ = finishTime_ = 0.0;
    stepDt_ = 0.0f;
    lastWall_ = -1.0;
    finishPosition_ = 0;
    resets_ = contacts_ = propsKnocked_ = 0;
    lastBanner_ = RaceHudInfo::Banner::None;
    std::fill(lastTouch_.begin(), lastTouch_.end(), -10.0);
    classicContactCar_ = -1;
    classicZone_ = -2;
    classicSliding_ = classicSpinning_ = classicLocked_ = classicLaunch_ = classicTumbling_ = false;
    nextClassicLog_ = nextStateLog_ = 0.0;
    lastWallLog_ = lastContactLog_ = lastEnvTouch_ = -10.0;
    maxOutside_ = -1e9f;
    classicCam_ = ClassicChaseCamera{};
    classicCam_.SetView(opt_.classicCamera == "far" ? ClassicView::Far : ClassicView::Near);
    classicCamShown_ = classicCrashView_ = s1ViewSelected_ = false;
    classicCamResets_ = 0;
    input_.RestartRace();
    frameInput_ = {};
    inputBlocked_ = false;
    autopilot_ = Autopilot{};
    // Construct a clean driver on the same road. The scene's onReset places it on the grid
    // and resets laps, checkpoints, challenge targets and clocks with the standing props.
    SetLocalSlot(localSlot_);
    scene_->RestartRace();
    return true;
}

void RaceSession::Shutdown()
{
    if (scene_)
    {
        scene_->onStep = nullptr;
        scene_->onReset = nullptr;
        scene_->onExternalContact = nullptr;
        scene_->onTelemetry = nullptr;
        scene_->onCockpit = nullptr;
    }
    net_.Shutdown();
    if (trace_) std::fclose(trace_);
    trace_ = nullptr;
    if (testLog_) std::fclose(testLog_);
    testLog_ = nullptr;
}

static bool LocalS2Driver(const RaceOptions& opt, int game)
{
    return game == 2 && opt.player && !opt.autopilot && opt.testDriver.empty() && !opt.splitSeat &&
           opt.host.empty() && opt.join.empty() && !opt.matchmaking;
}

void RaceSession::SetLocalSlot(int slot)
{
    if (slot < 0 || size_t(slot) >= scene_->cars_.size()) return;
    localSlot_ = slot;
    remote_[size_t(slot)] = false;
    net_.ClearHistory(slot);
    scene_->cars_[size_t(slot)].external = true;
    scene_->followCar_ = size_t(slot);
    wheelbase_ = scene_->models_[size_t(slot) % scene_->models_.size()].wheelbase;
    classic_ = nullptr;
    scene_->onCockpit = nullptr;
    if (classicCar_)
    {
        // The model's wheels in the chassis frame (+Z forward): turning geometry, corner probes,
        // road contact.
        // The geometry is the original car model's: its wheel anchors from the sidecar (the turning
        // geometry, the corner probes, the rough-ground wheels and the wheel heights; c6: the
        // remaster's drawn body may be wider); the drawn wheels give the launch's wheel rate only.
        const ScreamerScene::CarModel& m = scene_->models_[size_t(slot) % scene_->models_.size()];
        const float facing = scene_->carFacing_ < 0.0f ? -1.0f : 1.0f;
        ClassicGeometry g;
        g.frontAxle = classicCar_->frontAxle;
        g.rearAxle = classicCar_->rearAxle;
        g.wheelbase = g.frontAxle - g.rearAxle;
        g.halfTrack = classicCar_->halfTrack;
        for (const ScreamerScene::Wheel& w : m.wheels)
            if (!w.front && w.radius > 0.1f) g.rearWheelRadius = w.radius;
        auto classic = std::make_unique<ClassicDrivingModel>(road_, *classicCar_, g, classicData_->zones, &classicData_->area);
        classic_ = classic.get();
        // Its contacts are the original's [6.10, 6.11] on the car as drawn (c7): the wall lines of
        // the drivable area and the remaster's drawn walls and objects in the model (the original
        // wall response), other cars here (ClassicCarContacts). In the engine's contact pass it is
        // an obstacle: the other cars give way to it, the walls only push its drawn box back.
        for (size_t k = 0; k < scene_->cars_.size(); ++k) scene_->cars_[k].ownContacts = k == size_t(slot);
        classicKnock_.assign(scene_->cars_.size(), XMFLOAT2(0.0f, 0.0f));
        classicTouch_.assign(scene_->cars_.size(), -10.0);
        classic_->contactHook = [this](float dt) { ClassicCarContacts(dt); };
        classic_->drawnWalls = [this](const ClassicWallBox& q, ClassicWallHit& hit) { return ClassicDrawnWall(q, hit); };
        classic_->drawnSurface = [this](float x, float z, float yNear, float& y) {
            return localSlot_ >= 0 && scene_->CarInWorld(size_t(localSlot_)) && scene_->world_.SurfaceHeight(x, z, yNear, y);
        };
        classic_->drawnCeiling = [this](float x, float z, float yLo, float yHi, float& y) {
            return localSlot_ >= 0 && scene_->CarInWorld(size_t(localSlot_)) && scene_->world_.SurfaceAbove(x, z, yLo, yHi, y);
        };
        // The chase camera follows each fixed step; the HUD shows the model's own gauges.
        classic_->onStep = [this](const ClassicCarView& car) {
            OnClassicStep(car);
            if (testDriver_) LogTestStep();
        };
        if (testDriver_) classic_->inputHook = [this](const DriveInput& given) { return TestDriverInput(given); };
        else if (opt_.autopilot && opt_.autopilotShifts && opt_.manual)
            classic_->inputHook = [this](const DriveInput& given) {
                // Decide once per simulation step. Several rendered frames can precede one shift.
                classic_->QueueShift(classic_->Core().AutopilotShift(given));
                return given;
            };
        classicCamReady_ = false;
        scene_->onTelemetry = [this](size_t car, CarTelemetry& t) {
            if (!classic_ || int(car) != localSlot_) return;
            const ClassicCore& c = classic_->Core();
            t.speedKmh = float(ClassicReadout(c.Speed())); // the panel's digits [feel 8]
            t.gear = c.Gear();                             // 0 = neutral
            t.rpm01 = EngineRpm01();
            t.checkpointClock = Networked() ? -1.0f : classicClock_.HudSeconds();
        };
        if (s1ClocksOn_)
            scene_->onCockpit = [this](size_t car, CockpitInput& in) {
                if (!classic_ || int(car) != localSlot_) return;
                in.rpm01 = EngineRpm01();
                in.gear = classic_->Core().Gear();
            };
        driver_ = std::move(classic);
        LogInfo("[race] classic geometry (the original model's wheel anchors): wheelbase %.4f m, axles %+.3f / %+.3f m, "
                "half track %.3f m (the drawn model: axles %+.3f / %+.3f m, half track %.3f m)",
                g.wheelbase, g.frontAxle, g.rearAxle, g.halfTrack, facing * m.wheelFrontZ, facing * m.wheelRearZ, m.wheelX);
    }
    else
    {
        const bool localS2 = LocalS2Driver(opt_, scene_->surfaces_.game);
        driver_ = std::make_unique<ArcadeDrivingModel>(road_, wheelbase_, localS2 ? &scene_->world_ : nullptr);
        scene_->onTelemetry = nullptr;
        for (ScreamerScene::CarState& c : scene_->cars_) c.ownContacts = false; // the contact pass for every car
    }
    autopilot_.SetLine(&lines_[size_t(slot)]);
    // Human assistance uses the curve planner without a straight-line speed cap.
    if (s1ClocksOn_ && !opt_.autopilot && opt_.s1Assists.Enabled())
        autopilot_.maxSpeed = std::numeric_limits<float>::max();
    PlaceOnGrid();
    camInit_ = false;
    LogInfo("[race] you drive car %d (P%d), grid position at %.1f m along the line", slot, slot + 1,
            driver_->State().s);
    if (classic_)
    {
        classic_->SetDrawnBox(ClassicDrawnBoxNow());
        const ClassicDrawnBox& b = classic_->DrawnBox();
        LogInfo("[race] classic contacts on the car as drawn: box %.3f x %.3f m, centre %+.3f / %+.3f m, roof %.3f m "
                "(walls: its corners on the wall lines and the drawn walls; other cars: the footprints)",
                2.0f * b.halfW, 2.0f * b.halfL, b.x, b.z, b.height);
    }
}

// The classic car's box as drawn: the engine's footprint of its slot (body and wheels as the
// suspension and the steering place them, ScreamerScene::CarBox) in its chassis frame.
ClassicDrawnBox RaceSession::ClassicDrawnBoxNow() const
{
    ClassicDrawnBox b;
    if (localSlot_ < 0 || size_t(localSlot_) >= scene_->cars_.size()) return b;
    const ScreamerScene::CarState& c = scene_->cars_[size_t(localSlot_)];
    const CollisionWorld::Box box = scene_->CarBox(size_t(localSlot_));
    const XMVECTOR d = XMLoadFloat3(&box.base) - XMLoadFloat3(&c.pos);
    b.x = XMVectorGetX(XMVector3Dot(d, XMLoadFloat3(&c.right)));
    b.z = XMVectorGetX(XMVector3Dot(d, XMLoadFloat3(&c.fwd)));
    b.halfW = box.halfW;
    b.halfL = box.halfL;
    b.height = box.height;
    return b;
}

// The remaster's drawn walls for a box of the classic model (the collision world's wall faces, the
// test of the engine's contact pass): the deepest contact.
bool RaceSession::ClassicDrawnWall(const ClassicWallBox& q, ClassicWallHit& hit)
{
    if (localSlot_ < 0 || !scene_->CarInWorld(size_t(localSlot_)) || scene_->world_.Empty()) return false;
    CollisionWorld::Box box;
    box.base = q.base;
    box.right = q.right;
    box.up = q.up;
    box.fwd = q.fwd;
    box.halfW = q.halfW;
    box.halfL = q.halfL;
    box.clearance = q.clearance;
    box.height = q.height;
    scene_->world_.GatherWalls(box, 0.5f, classicWallFaces_);
    CollisionWorld::WallContact wc;
    if (!scene_->world_.DeepestWallContact(box, classicWallFaces_, wc)) return false;
    hit.dir = wc.dir;
    hit.depth = wc.depth;
    hit.point = wc.point;
    return true;
}

// The driving model of the player's car (src/DrivingChoice.*): an explicit --driving wins; else an
// original S1 track whose content supplies the classic driving data (--driving-data, added by the
// installed version or its content index) uses the classic S1 model, and S1 content without that
// data keeps the arcade model (unchanged) with one log line saying so. A classic race whose data
// does not load or belongs to another track does not start: there is no silent fallback.
bool RaceSession::SelectDrivingModel()
{
    const std::string stem = DrivingChoiceTrackStem(opt_.trackFile);
    DrivingChoiceInput in;
    in.requested = opt_.driving;
    in.haveData = !opt_.drivingData.empty();
    in.s1Track = !opt_.trackFile.empty() && DrivingChoiceIsS1Track(stem);
    in.network = !opt_.host.empty() || !opt_.join.empty();
    const DrivingChoice choice = ChooseDrivingModel(in);
    if (choice.model == DrivingModelKind::Error)
    {
        LogError("[race] %s", choice.reason.c_str());
        return false;
    }
    if (!opt_.testDriver.empty() && choice.model != DrivingModelKind::Classic)
    {
        LogError("[race] --test-driver drives the classic model only (--driving classic)");
        return false;
    }
    if (choice.model == DrivingModelKind::Arcade)
    {
        if (choice.dataIgnored) LogWarn("[race] --driving-data is not used: %s", choice.reason.c_str());
        if (opt_.classicCamera != "near") LogWarn("[race] --classic-camera is only used with the classic model");
        LogInfo("[race] driving model: arcade (%s)", choice.reason.c_str());
        return true;
    }
    LogInfo("[race] driving model decision: classic S1 (%s)", choice.reason.c_str());
    const std::string file = WideToUtf8(opt_.drivingData);
    if (opt_.classicCamera != "near" && opt_.classicCamera != "far" && opt_.classicCamera != "engine")
    {
        LogError("[race] unknown classic camera '%s' (--classic-camera near|far|engine)", opt_.classicCamera.c_str());
        return false;
    }
    auto data = std::make_unique<ClassicDriveData>();
    std::string error;
    if (!LoadClassicDriveData(opt_.drivingData, *data, error))
    {
        LogError("[race] classic driving data %s: %s", file.c_str(), error.c_str());
        return false;
    }
    // The zones belong to one track: a sidecar of another original track is refused.
    const std::string& track = stem;
    const bool original = in.s1Track;
    if (original && track != data->track)
    {
        LogError("[race] classic driving data %s is for track %s, the race is on %s", file.c_str(), data->track.c_str(),
                 track.c_str());
        return false;
    }
    if (!original) LogWarn("[race] classic driving data for %s used on track file %s", data->track.c_str(), track.c_str());
    const ClassicCarSpec* car = data->Find(opt_.carModel, !opt_.manual);
    if (!car)
    {
        LogError("[race] classic driving data %s has no %s-gearbox record for car model %d", file.c_str(),
                 opt_.manual ? "manual" : "automatic",
                 opt_.carModel);
        return false;
    }
    classicData_ = std::move(data);
    classicCar_ = car;
    if (size_t(opt_.difficulty) >= classicData_->checkpointBonus.size())
    {
        LogWarn("[race] the classic data has no difficulty file %c: file B", ClassicDifficultyLetter(size_t(opt_.difficulty)));
        opt_.difficulty = int(ClassicDriveData::kDefaultFile);
    }
    LogInfo("[race] classic checkpoint clock: %.0f s at the green light, at the line and the checkpoints what is left / 5 "
            "+ %.0f s (difficulty file %c); %zu road-direction points; car wheel anchors %+.3f / %+.3f m, half track %.3f m",
            ClassicCheckpointClock::kStart, classicData_->checkpointBonus[size_t(opt_.difficulty)],
            ClassicDifficultyLetter(size_t(opt_.difficulty)), classicData_->area.DirectionCount(), car->frontAxle,
            car->rearAxle, car->halfTrack);
    classicCamera_ = opt_.classicCamera != "engine";
    classicCam_.SetView(opt_.classicCamera == "far" ? ClassicView::Far : ClassicView::Near);
    LogInfo("[race] classic camera: %s",
            classicCamera_ ? ClassicViewName(classicCam_.View()) : "the race's chase camera");
    SetUpKnockProps(*scene_, opt_.trackFile, classicData_->area);
    LogInfo("[race] driving model: classic S1 (car model %d, record %d, %s, %d gears, top speed %.2f m/s, "
            "redline %.0f rpm, grip %.2f), track %s, %zu slide zones, %zu road polygons (%zu rough), %zu wall lines, "
            "data %s",
            car->model, car->index, car->automatic ? "automatic" : "manual", car->gears, car->vmax, car->redline, car->grip, classicData_->track.c_str(),
            classicData_->zones.size(), classicData_->area.PolygonCount(), classicData_->area.RoughCount(),
            classicData_->area.Walls().size(), file.c_str());
    return true;
}

bool RaceSession::SetUpReplayLamps(ScreamerScene& scene, const std::wstring& track, const std::wstring& driving)
{
    ClassicDriveData data;
    std::string error;
    if (!LoadClassicDriveData(driving, data, error))
    {
        LogError("[s1-replay] cannot reconstruct the course: %s", error.c_str());
        return false;
    }
    SetUpKnockProps(scene, track, data.area);
    return true;
}

void RaceSession::SetUpKnockProps(ScreamerScene& scene, const std::wstring& track, const ClassicTrackArea& area)
{
    if (area.Empty() || track.empty()) return;
    const size_t dot = track.find_last_of(L'.');
    const std::wstring path = (dot == std::wstring::npos ? track : track.substr(0, dot)) + L"_lamps.json";
    Json doc;
    std::string error;
    if (!Json::ReadFile(path, doc, &error) || !doc.IsObject())
    {
        LogInfo("[race] knock-over props: no street lamps (%s: %s)", WideToUtf8(path).c_str(), error.c_str());
        return;
    }
    const Json& list = doc["placements"];
    std::vector<KnockPropSource> sources;
    for (size_t i = 0; i < list.Size(); ++i)
    {
        const Json& p = list[i];
        const Json& pos = p["pos"];
        if (!pos.IsArray() || pos.Size() != 3 || !p["tris"].IsNumber()) continue;
        const float x = float(pos[size_t(0)].Number()), y = float(pos[size_t(1)].Number()), z = float(pos[size_t(2)].Number());
        float wall = 0.0f;
        if (!ClassicKnockPropSpot(area, x, z, &wall)) continue;
        KnockPropSource src;
        src.base = XMFLOAT3(x, y, z);
        src.triangles = uint32_t(std::max(0, p["tris"].Int()));
        char name[160];
        std::snprintf(name, sizeof(name), "street lamp %zu (%s, %.1f m along its line, %.2f m from a wall line)", i,
                      p["model"].String("?").c_str(), p["s"].Number(0.0), wall);
        src.name = name;
        sources.push_back(src);
    }
    std::vector<std::string> skipped;
    const size_t made = scene.BuildKnockProps(sources, &skipped);
    LogInfo("[race] knock-over props: %zu of %zu street lamps stand where the original has no collision (on its drivable "
            "area, > %.1f m from its wall lines); %zu made; a car that knocks one over keeps %.2f of its speed",
            sources.size(), list.Size(), kKnockPropWallMargin, made, KnockProps::kKeep);
    for (size_t i = 0; i < scene.Knock().Count(); ++i)
    {
        const KnockProps::Prop& p = scene.Knock().Get(i);
        LogInfo("[race] knock-over prop %zu: %s at (%.2f, %.2f, %.2f), foot %.2f m, height %.2f m, %u triangles", i,
                p.name.c_str(), p.base.x, p.base.y, p.base.z, p.radius, p.height, p.triangleCount);
    }
    for (const std::string& s : skipped) LogWarn("[race] knock-over prop not made: %s", s.c_str());
}

// Classic model events (zone entered, slide / spin / brake lock start and end) and, in scripted
// runs, its state every 0.5 s of race time.
void RaceSession::LogClassic()
{
    const ClassicCore& c = classic_->Core();
    const DriveState& st = classic_->State();
    const double t = clock_;
    if (classic_->Zone() != classicZone_)
    {
        classicZone_ = classic_->Zone();
        LogInfo("[race] classic: zone %d entered at %.2f s (line %.1f m), slide factor %.2f%s", classicZone_, t, st.s,
                classic_->SlideFactor(), classic_->InTunnel() ? ", tunnel" : "");
    }
    auto edge = [&](bool now, bool& was, const char* what) {
        if (now == was) return;
        was = now;
        LogInfo("[race] classic: %s %s at %.2f s (line %.1f m, lateral %+.2f m), %.0f km/h, load %.0f / %.0f, "
                "slide %+.2f m/s, body %+.3f rad",
                what, now ? "starts" : "ends", t, st.s, st.d, st.speed * kKmh, c.Load(), c.LoadLimit(), c.SlideVelocity(),
                c.BodyOffset());
    };
    edge(c.Sliding(), classicSliding_, "slide");
    edge(c.Spinning(), classicSpinning_, "spin");
    edge(c.BrakeLock() > 0.0f, classicLocked_, "brake lock");
    edge(c.Launching(), classicLaunch_, "launch");
    edge(c.Tumbling(), classicTumbling_, "crash tumble");
    if ((opt_.autopilot || input_.HasScript() || testDriver_) && phase_ == net::kRace && t >= nextClassicLog_)
    {
        nextClassicLog_ = std::floor(t / 0.5) * 0.5 + 0.5;
        LogInfo("[race] classic t %5.2f s: line %6.1f m, lateral %+5.2f m, %3.0f km/h, gear %d, %4.0f rpm, "
                "steer %+.4f rad, k %.2f, load %5.0f / %.0f, slide %+5.2f m/s, body %+.3f rad%s%s%s%s",
                t, st.s, st.d, st.speed * kKmh, c.Gear(), c.Rpm(), c.SteerAngle(), classic_->SlideFactor(), c.Load(),
                c.LoadLimit(), c.SlideVelocity(), c.BodyOffset(), c.Sliding() ? ", sliding" : "",
                c.Spinning() ? ", spinning" : "", c.BrakeLock() > 0.0f ? ", brake lock" : "",
                c.Launching() ? ", launch" : "");
    }
}

// ---- Test driver (--test-driver, tests) -------------------------------------------------------

// The original's automatic test driver (src/ClassicTestDriver.*) on the classic model: refused
// without the classic model, with another driver (autopilot, script, network) or without a valid
// reference-point file. The file is checked against the original's heading convention.
bool RaceSession::SetUpTestDriver()
{
    if (opt_.testDriver.empty())
    {
        if (!opt_.testRefPoints.empty() || !opt_.testStepLog.empty())
            LogWarn("[race] --test-ref-points and --test-step-log are only used with --test-driver");
        return true;
    }
    ClassicTestDriver::Mode mode = ClassicTestDriver::Mode::Follower;
    if (opt_.testDriver == "taps") mode = ClassicTestDriver::Mode::Taps;
    else if (opt_.testDriver != "follower")
    {
        LogError("[race] unknown test driver '%s' (--test-driver follower|taps)", opt_.testDriver.c_str());
        return false;
    }
    if (!classicCar_)
    {
        LogError("[race] --test-driver drives the classic model only (--driving classic)");
        return false;
    }
    if (opt_.autopilot || !opt_.inputScript.empty() || !opt_.host.empty() || !opt_.join.empty())
    {
        LogError("[race] --test-driver drives alone: not with --autopilot, --input-script, --host or --join");
        return false;
    }
    if (opt_.testRefPoints.empty())
    {
        LogError("[race] --test-driver needs --test-ref-points FILE (x,z,dir)");
        return false;
    }
    std::vector<ClassicRefPoint> points;
    std::string error;
    const std::string file = WideToUtf8(opt_.testRefPoints);
    if (!LoadClassicRefPoints(opt_.testRefPoints, points, error))
    {
        LogError("[race] test reference points %s: %s", file.c_str(), error.c_str());
        return false;
    }
    const ClassicRefCheck check = CheckClassicRefPoints(points);
    LogInfo("[race] test driver: %s, %zu reference points (%s); dir against the heading toward the next point "
            "along the track (original convention, order rebuilt from x/z): %d checked, median %.4f rad, max %.4f rad "
            "at row %d, %d over %.2f rad; steps median %.0f, max %.0f units",
            ClassicTestDriverModeName(mode), points.size(), file.c_str(),
            check.checked, check.medianError, check.maxError, check.worst + 2, check.over, kRefDirTolerance,
            check.medianStep, check.maxStep);
    if (check.checked < 2 || check.over * 2 > check.checked)
    {
        LogError("[race] test reference points %s: most dir values do not match the original's heading convention",
                 file.c_str());
        return false;
    }
    if (check.over > 0) LogWarn("[race] test reference points: %d dir values off by more than %.2f rad", check.over,
                                kRefDirTolerance);
    if (!opt_.testStepLog.empty())
    {
        if (_wfopen_s(&testLog_, opt_.testStepLog.c_str(), L"w") != 0 || !testLog_)
        {
            LogError("[race] cannot write %s", WideToUtf8(opt_.testStepLog).c_str());
            return false;
        }
        // One row per 50 Hz step the driver drove (state after the step, keys used in it). Original
        // units (256 per metre) and conventions: heading h (forward (sin h, -cos h)), angles,
        // steering, slide, load and wall_side + = left (wall_side: the edge hit, 0 none); speeds in
        // units/s; wall_corners 1 FL, 2 FR, 4 RL, 8 RR. t = steps x 0.02 s since the race start.
        std::fprintf(testLog_, "step,t,x,z,heading,speed,steer,lock,keys,phase,nearest,track_dir,err,bend,k,zone,"
                               "slide_vel,slide_speed,body,load,limit,state,gear,rpm,wall_corners,wall_side,"
                               "wall_speed_before,wall_speed_after,wall_counted,line_s,line_d,rough,grass_load,"
                               "brake_spin,wall_obliqueness,crash,misalignment,car_contact,clock,tumble_height\n");
    }
    testDriver_ = std::make_unique<ClassicTestDriver>(mode, std::move(points));
    return true;
}

// Before every fixed step of the classic model in the race: the driver decides from the previous
// step's state; its keys go through the keyboard's classic raw-input mapping. It presses the
// steering keys only while the car is in its normal state (not launching, spinning or tumbling;
// the measurement controller's rule). After the finish it keeps steering under the race's end
// controls (ClassicEndControls). Before the start (the engine only revs, Accelerate held) the given
// input.
DriveInput RaceSession::TestDriverInput(const DriveInput& given)
{
    testDecided_ = false;
    if (given.startHold || phase_ != net::kRace || !classic_ || !testDriver_) return given;
    const ClassicCore& c = classic_->Core();
    testKeys_ = testDriver_->Decide(c.X(), c.Z(), c.Yaw(), classic_->SlideFactor());
    if (c.Launching() || c.Spinning() || c.Tumbling()) testKeys_.left = testKeys_.right = false;
    testDecided_ = true;
    return ClassicEndControls(ClassicKeyInput(testKeys_.accelerate, testKeys_.brake, testKeys_.left, testKeys_.right));
}

// The classic model's controls once the race is over for the car [S1 c6]: after the finish line, or
// once the checkpoint clock has run out and the car has stopped, Accelerate is off and the brake is
// held. In the two timed object challenges braking already starts when the clock expires.
// Other events keep their rolling coast. The player keeps steering in both cases.
DriveInput RaceSession::ClassicEndControls(const DriveInput& in) const
{
    if (finished_ || classicTimeOver_) return ClassicRaceOverInput(in, finished_);
    if (classicClock_.TimeUp()) return ClassicTimeOutInput(in, opt_.challenge != S1Challenge::None);
    return in;
}

// The checkpoint clock after every fixed step of the classic model while racing (single player).
void RaceSession::AwardChallenge(size_t index, unsigned seconds, bool gate)
{
    if (!seconds || !classicClock_.Running()) return;
    classicClock_.Award(seconds);
    if (gate) ++gateCues_;
    LogInfo("[s1-special] %s %zu at %.3f s, +%u s, %.2f s left, %zu/%zu", gate ? "gate" : "cone",
            index, clock_, seconds, classicClock_.Left(), challenge_.Score(), challenge_.Targets());
}

void RaceSession::ClassicClockStep()
{
    if (!classic_ || !classicData_ || phase_ != net::kRace || net_.GetRole() != net::Session::Role::None) return;
    if (!classicClock_.Started())
    {
        std::vector<bool> checkpoints;
        for (const ClassicZone& z : classicData_->zones) checkpoints.push_back(z.checkpoint);
        classicClock_.Start(opt_.challenge == S1Challenge::None ? classicData_->checkpointBonus[size_t(opt_.difficulty)]
                                                               : checkpointSeconds_, std::move(checkpoints));
    }
    if (finished_ || classicTimeOver_)
    {
        classicClock_.Stop();
        return;
    }
    const float before = classicClock_.Left();
    if (classicClock_.Step(opt_.effects.ClockStep(ClassicDrivingModel::kStep), classic_->MarkerInside()))
        LogInfo("[race] classic checkpoint clock: %.2f s left at marker %d (race time %.2f s) -> %.2f s", before,
                classic_->MarkerInside(), clock_, classicClock_.Left());
    if (s1ClocksOn_) S1ClocksStep();
    if (finished_) return; // Screamer 1's race finished at the line in this step
    if (classicClock_.TimeUp() && !classicTimeUpLogged_)
    {
        classicTimeUpLogged_ = true;
        LogInfo("[race] classic checkpoint clock ran out at race time %.2f s, %.0f km/h: Accelerate is off", clock_,
                classic_->Core().Speed() * kKmh);
    }
    else if (!classicClock_.TimeUp()) classicTimeUpLogged_ = false;
    // Out of time and stopped (below 1 unit/s): the race is over for the car.
    if (classicClock_.TimeUp() && classic_->Core().Speed() < 1.0f / 256.0f)
    {
        classicTimeOver_ = true;
        classicClock_.Stop();
        if (s1ClocksOn_)
            s1Clocks_.Over(scene_->simTime_ + stepDt_ - double(classic_->StepFraction()) * ClassicDrivingModel::kStep,
                           scene_->telemetry_.position);
        LogInfo("[race] P%d time over: stopped at race time %.2f s, %d laps done", localSlot_ + 1, clock_, lapsDone_);
    }
}

// Screamer 1's race clocks (increment 5b), after the checkpoint clock's fixed step: the line's crossings it saw. The first
// one starts TOTAL and LAP TIME; each later one (after every other marker of the lap) completes a lap at the race time of
// this step (inside the scene step being simulated); the last lap's ends the race for the car at the line.
void RaceSession::S1ClocksStep()
{
    if (s1Clocks_.IsOver()) return;
    const double t = scene_->simTime_ + stepDt_ - double(classic_->StepFraction()) * ClassicDrivingModel::kStep;
    if (!s1Clocks_.Started() && classicClock_.LineSeen())
    {
        s1Clocks_.Line(t);
        s1FirstLine_ = t;
        lapStartClock_ = t;
        s1Lines_ = classicClock_.Lines();
        LogInfo("[race] P%d crossed the line the first time at race time %.3f s: TOTAL and LAP TIME start", localSlot_ + 1, t);
        return;
    }
    if (!s1Clocks_.Started() || classicClock_.Lines() <= s1Lines_) return;
    s1Lines_ = classicClock_.Lines();
    const double lap = s1Clocks_.Line(t);
    lapsDone_ = s1Clocks_.LapsDone();
    lapTimes_.push_back(float(lap));
    if (bestLap_ <= 0.0f || lap < bestLap_) bestLap_ = float(lap);
    lapQueue_.push_back(float(lap)); // the remaster's own lap records (UpdateGhost)
    lapStartClock_ = t;
    const int position = scene_->telemetry_.position;
    LogInfo("[race] P%d lap %d/%d at the line: %.2f s (best %.2f s, BEST LAP clock %.2f s), race time %.2f s, total %.2f s, "
            "position %d", localSlot_ + 1, lapsDone_, laps_, lap, bestLap_, s1Clocks_.LapToBeat(), t, s1Clocks_.Total(t), position);
    if (s1Clocks_.Finished())
    {
        finished_ = true;
        finishTime_ = t;
        finishPosition_ = position;
        s1Clocks_.Over(t, position);
        classicClock_.Stop();
        LogInfo("[race] P%d finished: total %.2f s from the first crossing of the line (race time %.2f s), position %d, best lap "
                "%.2f s", localSlot_ + 1, s1Clocks_.FinishTotal(), t, position, bestLap_);
    }
}

float RaceSession::EngineRpm01() const
{
    if (!classic_) return 0.0f;
    const ClassicCore& c = classic_->Core();
    return Clamp(c.Rpm() / std::max(1.0f, c.Car().redline), 0.0f, 1.0f);
}

void RaceSession::S1Hud(CarTelemetry& t) const
{
    if (!s1ClocksOn_) return;
    const double now = std::max(0.0, clock_);
    t.clock = t.totalTime; // the scene clock keeps the checkpoint display still on the grid
    t.totalTime = float(s1Clocks_.Total(now));
    t.lapTime = float(s1Clocks_.LapTime(now));
    t.bestLap = float(s1Clocks_.LapToBeat());
    t.lap = s1Clocks_.Lap();
    t.laps = laps_;
    t.position = s1Clocks_.Position(t.position);
}

S1RaceResult RaceSession::S1Result() const
{
    S1RaceResult r;
    r.finished = s1ClocksOn_ && finished_;
    r.laps = laps_;
    r.total = s1Clocks_.FinishTotal();
    r.bestLap = s1Clocks_.BestLap();
    r.lapToBeat = s1Clocks_.LapToBeat();
    r.position = finishPosition_;
    r.timeOver = classicTimeOver_;
    r.racedRivals = r.finished && lines_.size() > 1 && !opt_.autopilot && !input_.HasScript() && !testDriver_ &&
                    !opt_.timeTrial && !opt_.effects.stopClock && opt_.challenge == S1Challenge::None;
    return r;
}

// After a fixed step the driver drove: its wall contact (every one) and the step log's row.
void RaceSession::LogTestStep()
{
    if (!testDecided_ || !classic_) return;
    testDecided_ = false;
    const ClassicCore& c = classic_->Core();
    const ClassicDrivingModel::WallContact& w = classic_->LastWall();
    const double u = ClassicTestDriver::kUnitsPerMetre;
    const uint64_t step = testDriver_->Steps();
    const double t = double(step) * double(ClassicDrivingModel::kStep);
    const DriveState& st = classic_->State();
    if (w.counted)
    {
        ++testWallHits_;
        LogInfo("[race] test wall hit %u at %.2f s (step %llu): x %.0f z %.0f units (%.2f, %.2f m), %s edge, corners %s%s%s%s, "
                "%.2f -> %.2f m/s (%.0f -> %.0f units/s), obliqueness %.3f, line %.1f m",
                testWallHits_, t, (unsigned long long)step, c.X() * u, c.Z() * u, c.X(), c.Z(), w.side < 0 ? "left" : "right",
                (w.corners & 1) ? "FL " : "", (w.corners & 2) ? "FR " : "", (w.corners & 4) ? "RL " : "",
                (w.corners & 8) ? "RR" : "", w.speedBefore, w.speedAfter, w.speedBefore * u, w.speedAfter * u,
                w.obliqueness, st.s);
    }
    if (!testLog_) return;
    const char keys[4] = {testKeys_.accelerate ? 'A' : '-', testKeys_.left ? 'L' : (testKeys_.right ? 'R' : '-'),
                          testKeys_.brake ? 'B' : '-', 0};
    char state[5] = {};
    {
        int n = 0;
        if (c.Sliding()) state[n++] = 'S';
        if (c.Spinning()) state[n++] = 'P';
        if (c.BrakeLock() > 0.0f) state[n++] = 'B';
        if (c.Launching()) state[n++] = 'L';
        if (c.Tumbling() && n < 4) state[n++] = 'T';
        if (n == 0) state[n++] = '-';
    }
    std::fprintf(testLog_,
                 "%llu,%.2f,%.1f,%.1f,%.5f,%.1f,%.5f,%.5f,%s,%c,%d,%.5f,%.5f,%d,%.2f,%d,%.1f,%.1f,%.5f,%.1f,%.1f,%s,%d,%.0f,"
                 "%u,%d,%.1f,%.1f,%d,%.2f,%.3f,%u,%.1f,%d,%.4f,%d,%.4f,%d,%.3f,%.1f\n",
                 (unsigned long long)step, t, c.X() * u, c.Z() * u, OriginalHeading(c.Yaw()), c.Speed() * u,
                 -c.SteerAngle(), c.SteerLock(c.Speed()), keys, char(testDriver_->LastPhase()), testDriver_->Nearest(),
                 testDriver_->TrackDir(), testDriver_->Error(), testDriver_->BendSign(), classic_->SlideFactor(),
                 classic_->Zone(), -c.SlideVelocity() * u, -c.SlideSpeed() * u, -c.BodyOffset(), -c.Load(), c.LoadLimit(),
                 state, c.Gear(), c.Rpm(), unsigned(w.corners), w.hit ? (w.side < 0 ? 1 : -1) : 0, w.speedBefore * u,
                 w.speedAfter * u, w.counted ? 1 : 0, st.s, st.d, unsigned(classic_->RoughWheels()), -c.GrassLoad(),
                 c.Spinning() && c.BrakeSpin() ? 1 : 0, w.obliqueness, w.crash ? 1 : 0, w.misalignment,
                 classicContactCar_, classicClock_.Started() ? classicClock_.Left() : -1.0f, c.TumbleHeight() * u);
}

void RaceSession::PlaceOnGrid()
{
    autopilot_.CancelHold();
    resetProgress_.Place(false);
    effectContacts_.clear();
    if (localSlot_ < 0 || !driver_) return;
    const LineFrame::Sample g = lines_[size_t(localSlot_)][0];
    driver_->Reset(g.pos, g.fwd, 0.0f);
    if (classic_) classic_->StartRace(); // marker 0 is the current one [feel 6.4]
    sPrev_ = driver_->State().s;
    sUnwrapped_ = progress_ = maxProgress_ = 0.0f;
    lapsDone_ = 0;
    lapStartClock_ = std::max(0.0, clock_);
    bestLap_ = 0.0f;
    lapTimes_.clear();
    finished_ = false;
    classicClock_ = ClassicCheckpointClock{};
    if (opt_.challenge != S1Challenge::None)
    {
        challenge_.Start(opt_.challenge, scene_->Knock(), scene_->CourseGates());
        gateCues_ = 0;
    }
    classicTimeOver_ = classicTimeUpLogged_ = false;
    if (s1ClocksOn_)
    {
        s1Clocks_.Start(opt_.s1LapToBeat >= 0.0 ? opt_.s1LapToBeat : s1records::kFreshLap, laps_);
        s1Lines_ = 0;
        s1FirstLine_ = -1.0;
    }
    stuckTime_ = 0.0f;
    lapQueue_.clear();
    carLaps_.clear(); // TrackCars starts again
    if (ghostLap_) ghostLap_->Clear();
    ApplyDriveState(0.0f);
}

// A client joining a race in progress takes over the AI car of its slot where it is, at its
// speed and with its progress (laps); the lap it joins in is not timed.
bool RaceSession::TakeOver()
{
    net::CarRecord r;
    if (localSlot_ < 0 || !driver_ || !net_.OwnRecord(r)) return false;
    autopilot_.CancelHold();
    const net::CarSample s = net::Decode(r);
    driver_->Reset(s.pos, FlatForward(s.rot), std::max(0.0f, s.speed));
    const float len = road_.Line().Length();
    sPrev_ = driver_->State().s;
    sUnwrapped_ = progress_ = maxProgress_ = s.progress;
    sUnwrapped_ *= len;
    lapsDone_ = static_cast<int>(std::floor(s.progress));
    lapStartClock_ = -1.0; // partial lap
    stuckTime_ = 0.0f;
    camInit_ = false;
    ApplyDriveState(0.0f);
    LogInfo("[race] joined the race in progress: took over car %d at %.1f m, %.0f km/h, lap %d (%.2f laps), "
            "race time %.2f s",
            localSlot_, driver_->State().s, s.speed * kKmh, lapsDone_ + 1, s.progress, clock_);
    return true;
}

void RaceSession::OnReset() { PlaceOnGrid(); }

void RaceSession::ResetToRoad()
{
    autopilot_.CancelHold();
    if (!driver_) return;
    const DriveState& st = driver_->State();
    const LineFrame::Sample g = road_.Line().At(st.s);
    float extL, extR;
    road_.Extent(st.s, extL, extR);
    const bool localS2 = LocalS2Driver(opt_, scene_->surfaces_.game);
    const float d = localS2 ? 0.0f :
                    Clamp(st.d, -std::max(0.0f, extL - 2.0f), std::max(0.0f, extR - 2.0f));
    const XMFLOAT3 pos(g.pos.x + g.right.x * d, g.pos.y, g.pos.z + g.right.z * d);
    const float s0 = st.s, d0 = st.d;
    driver_->Reset(pos, g.fwd, 0.0f);
    resetProgress_.Place(localS2 && !classic_ && !finished_);
    sPrev_ = driver_->State().s;
    stuckTime_ = 0.0f;
    camInit_ = false;
    ++resets_;
    const DriveState& now = driver_->State();
    LogInfo("[race] car reset to the road at %.0f m (lateral %+.1f m -> %+.1f m, road %.1f m left / %.1f m right), "
            "race time %.2f s",
            s0, d0, now.d, extL, extR, clock_);
}

// On the first driver step the scene still holds the pre-reset poses. Require a clear
// gap between every pair. A chain of contacts can involve a car away from the player.
bool RaceSession::StaticResetGrid(bool beforePlacement) const
{
    const auto& cars = scene_->cars_;
    if (cars.size() < 2 || (!beforePlacement && scene_->bodies_.size() != cars.size())) return false;
    for (size_t i = 0; i < cars.size(); ++i)
    {
        const auto& c = cars[i];
        if (c.v != 0 || c.latVel != 0 || c.yawRate != 0 || c.extYawRate != 0 ||
            c.extVel.x != 0 || c.extVel.y != 0 || c.extVel.z != 0) return false;
        if (beforePlacement)
        {
            const auto box = scene_->CarBox(i);
            for (size_t j = 0; j < i; ++j)
                if (!(FootprintGap(box, scene_->CarBox(j)) > 0)) return false;
        }
        else
        {
            // Advance chooses one substep when the grid is at rest and the player stays
            // still. Check the actual solver velocities too, in case an AI started moving.
            if (!c.stepSources.Stationary(scene_->bodies_[i])) return false;
            if (int(i) != localSlot_ && (c.stepSources.bits & CarBody::WallPush))
            {
                // A stationary pair can separate sideways as the wall pushes both
                // cars forward. A wall acting on a different link in a chain is ambiguous.
                if (cars.size() != 2 || !c.stepSources.StationaryWallAndCar(scene_->bodies_[i]) ||
                    !cars[localSlot_].stepSources.StationaryWallAndCar(scene_->bodies_[localSlot_])) return false;
            }
        }
    }
    return true;
}

// On a stationary two-car grid the ordinary solver sees the placement overlap.
// Later spring corrections move the boxes in a temporary copy. Any new ordinary
// response, obstacle or third participant ends attribution to that same pair.
bool RaceSession::SettlingResetPair() const
{
    const auto& cars = scene_->cars_;
    if (cars.size() != 2 || finished_ || phase_ != net::kRace) return false;
    const bool following = resetProgress_.FollowingPair();
    if (following && !scene_->stepContacts_.empty()) return false;
    const auto bits = cars[0].stepSources.bits;
    if (bits != cars[1].stepSources.bits || (bits != CarBody::CarPush && !(following && bits == 0))) return false;
    for (const CarBody& body : scene_->bodies_)
        if (!body.active || body.obstacle || body.sources != (following ? 0 : CarBody::CarPush)) return false;
    return true;
}

void RaceSession::WheelRadii(int k, float& front, float& rear) const
{
    front = rear = 0.4f;
    for (const auto& w : scene_->models_[size_t(k) % scene_->models_.size()].wheels) (w.front ? front : rear) = w.radius;
}

void RaceSession::TrackProgress(float dt)
{
    const DriveState& st = driver_->State();
    const float len = road_.Line().Length();
    float ds = st.s - sPrev_;
    if (ds > 0.5f * len) ds -= len;
    if (ds < -0.5f * len) ds += len;
    sPrev_ = st.s;
    sUnwrapped_ += ds;
    progress_ = sUnwrapped_ / len;
    if (progress_ <= maxProgress_) return;
    const float before = maxProgress_;
    maxProgress_ = progress_;
    if (s1ClocksOn_) return; // Screamer 1's race counts its laps at the line (S1ClocksStep)
    if (finished_ || maxProgress_ < float(lapsDone_ + 1)) return;

    // Crossed the line: time it within the step.
    const double stepEnd = scene_->simTime_ + dt;
    const float f = (float(lapsDone_ + 1) - before) / std::max(1e-6f, maxProgress_ - before);
    const double crossing = stepEnd - dt * (1.0 - Clamp(f, 0.0f, 1.0f));
    const bool timed = lapStartClock_ >= 0.0;
    const double lapTime = timed ? crossing - lapStartClock_ : 0.0;
    ++lapsDone_;
    if (timed)
    {
        lapTimes_.push_back(float(lapTime));
        if (bestLap_ <= 0.0f || lapTime < bestLap_) bestLap_ = float(lapTime);
        lapQueue_.push_back(float(lapTime)); // records and the ghost (UpdateGhost)
    }
    lapStartClock_ = crossing;
    const int position = scene_->telemetry_.position;
    if (timed)
        LogInfo("[race] P%d lap %d/%d: %.2f s (best %.2f s), race time %.2f s, position %d, wall hits %u, contacts %u",
                localSlot_ + 1, lapsDone_, laps_, lapTime, bestLap_, crossing, position, st.wallHits, contacts_);
    else
        LogInfo("[race] P%d lap %d/%d done (joined during it, not timed), race time %.2f s, position %d", localSlot_ + 1,
                lapsDone_, laps_, crossing, position);
    if (lapsDone_ >= laps_)
    {
        finished_ = true;
        finishTime_ = crossing;
        finishPosition_ = position;
        LogInfo("[race] P%d finished: %.2f s, position %d, best lap %.2f s (%s)", localSlot_ + 1, crossing, position,
                bestLap_, classic_ ? "the driver keeps the steering, Accelerate off, the brake held" : "autopilot takes the car");
    }
}

// Thruster flame of a car driven from outside (the effects smooth it): full while it
// accelerates, the cruise share of its top speed otherwise (as ScreamerScene::Step's demand).
static float CruiseThrottle(bool thrust, float speed, float topSpeed)
{
    const float r = speed / std::max(1.0f, topSpeed);
    return thrust ? 1.0f : std::min(1.0f, 0.5f * r * r);
}

void RaceSession::ApplyDriveState(float dt)
{
    const size_t car = static_cast<size_t>(localSlot_);
    scene_->ApplyDriveState(car, driver_->State(), maxProgress_ * scene_->paths_[car].length, dt);
}

void ScreamerScene::ApplyDriveState(size_t car, const ::DriveState& st, float s, float dt)
{
    CarState& c = cars_[car];
    const XMFLOAT3 fwdBefore = c.fwd;
    c.external = true;
    c.pos = st.pos;
    c.rot = st.rot;
    ChassisAxes(st.rot, c.fwd, c.right, c.up);
    // For the contact pass: the driver's velocity and turn rate (dt = 0: a contact or a reset
    // moved the car within the step, the turn rate stays).
    c.extVel = st.vel;
    if (dt > 0.0f) c.extYawRate = YawRate(fwdBefore, c.fwd, dt);
    c.v = std::fabs(st.speed);
    c.aLong = st.aLong;
    c.slip = st.slip;
    c.roll = st.roll;
    c.pitch = st.pitch;
    c.steer = st.steer;
    c.wheelspin = st.wheelspin;
    c.braking = st.braking;
    c.thrust = st.thrust;
    c.thrown = st.thrown;
    c.throttle = CruiseThrottle(c.thrust, c.v, c.topSpeed);
    c.s = s;
    float rf = 0.4f, rr = 0.4f;
    for (const auto& w : models_[car % models_.size()].wheels) (w.front ? rf : rr) = w.radius;
    c.spinFront -= st.speed / rf * dt;
    c.spinRear -= (st.speed / rr + st.wheelspin) * dt;
}

void RaceSession::ApplyRemote(int k, const net::CarSample& s, float dt)
{
    ScreamerScene::CarState& c = scene_->cars_[size_t(k)];
    const XMFLOAT3 fwdBefore = c.fwd;
    c.external = true;
    c.pos = s.pos;
    c.rot = s.rot;
    ChassisAxes(s.rot, c.fwd, c.right, c.up);
    c.extVel = s.vel; // the contact pass pushes the local cars off it; its own side is its owner's
    c.extYawRate = YawRate(fwdBefore, c.fwd, dt);
    c.v = std::fabs(s.speed);
    c.slip = s.slip;
    c.roll = s.roll;
    c.pitch = s.pitch;
    c.steer = s.steer;
    c.braking = (s.flags & net::kFlagBraking) != 0;
    c.thrust = (s.flags & net::kFlagThrust) != 0;
    c.throttle = CruiseThrottle(c.thrust, c.v, c.topSpeed);
    c.s = s.progress * scene_->paths_[size_t(k)].length;
    float rf, rr;
    WheelRadii(k, rf, rr);
    c.spinFront -= s.speed / rf * dt;
    c.spinRear -= s.speed / rr * dt;
}

void RaceSession::MakeAi(int k)
{
    ScreamerScene::CarState& c = scene_->cars_[size_t(k)];
    if (!c.external) return;
    c.external = false;
    c.lateral = 0.0f;
    // Back on its racing line for the AI and the contact pass: no slide or yaw left over, its
    // own line, the chassis placed, and the contact velocity starting from there.
    c.latVel = c.yawOfs = c.yawRate = 0.0f;
    c.extVel = XMFLOAT3(0.0f, 0.0f, 0.0f);
    c.extYawRate = 0.0f;
    c.path = size_t(k);
    scene_->PlaceCar(size_t(k));
    c.prevBase = scene_->CarBox(size_t(k)).base;
    c.prevYaw = std::atan2(c.fwd.x, c.fwd.z);
    remote_[size_t(k)] = false;
    LogInfo("[race] car %d is driven by the AI again", k);
}

net::CarSample RaceSession::LocalSample() const
{
    const DriveState& st = driver_->State();
    net::CarSample s;
    s.t = static_cast<float>(clock_);
    s.pos = st.pos;
    s.rot = st.rot;
    s.vel = st.vel;
    s.speed = st.speed;
    s.steer = st.steer;
    s.slip = st.slip;
    s.roll = st.roll;
    s.pitch = st.pitch;
    s.progress = maxProgress_;
    s.flags = net::kFlagHuman | (st.braking ? net::kFlagBraking : 0) | (st.thrust ? net::kFlagThrust : 0) |
              (finished_ ? net::kFlagFinished : 0) | (st.airborne ? net::kFlagAirborne : 0);
    return s;
}

net::CarSample RaceSession::AiSample(int k) const
{
    const ScreamerScene::CarState& c = scene_->cars_[size_t(k)];
    net::CarSample s;
    s.t = static_cast<float>(clock_);
    s.pos = scene_->carPositions_[size_t(k)];
    s.rot = c.rot;
    const XMFLOAT3 f = FlatForward(c.rot);
    s.vel = XMFLOAT3(f.x * c.v, 0.0f, f.z * c.v);
    s.speed = c.v;
    s.steer = c.steer;
    s.slip = c.slip;
    s.roll = c.roll;
    s.pitch = c.pitch;
    s.progress = c.s / scene_->paths_[size_t(k)].length;
    s.flags = (c.braking ? net::kFlagBraking : 0) | (c.thrust ? net::kFlagThrust : 0);
    return s;
}

double RaceSession::Advance(double frameDt, bool paused)
{
    effectContacts_.clear();
    using Role = net::Session::Role;
    const double now = WallNow();
    const Role role = net_.GetRole();
    double dt = frameDt;
    if (role != Role::None) dt = lastWall_ < 0.0 ? frameDt : std::min(0.25, now - lastWall_); // real time
    lastWall_ = now;
    frameDt_ = dt;

    frameInput_ = input_.Poll(clock_, static_cast<float>(dt));
    if (inputBlocked_) frameInput_ = InputFrame(); // the pause menu has the keys
    net_.Poll(now);
    const uint8_t phaseBefore = phase_;

    if (role == Role::Host && net_.HostLost() && !offline_)
    {
        offline_ = true;
        hostLostAt_ = now;
        for (size_t k = 0; k < remote_.size(); ++k)
            if (remote_[k]) { remote_[k] = false; MakeAi(int(k)); }
        if (phase_ == net::kLobby) phase_ = net::kCountdown;
        LogWarn("[race] relay unavailable: continuing offline with the AI");
    }
    if (role == Role::Host)
    {
        for (int k : net_.TakeJoined())
            if (size_t(k) < remote_.size()) remote_[size_t(k)] = true; // external once its state arrives
        for (int k : net_.TakeLeft())
            if (size_t(k) < remote_.size())
            {
                remote_[size_t(k)] = false;
                MakeAi(k);
            }
        if (phase_ == net::kLobby)
        {
            const int players = net_.PlayerCount();
            if (frameInput_.start || (opt_.autostart > 0 && players >= opt_.autostart))
            {
                phase_ = net::kCountdown;
                LogInfo("[race] countdown started with %d player(s) at wall %.4f s", players, now);
            }
        }
        else
        {
            clock_ += dt;
        }
    }
    else if (role == Role::Client)
    {
        // Our car once the host answered and its first snapshot gave the clock: on the grid, or
        // taking over the AI car of our slot when the race is already running.
        if (localSlot_ < 0 && net_.Welcomed() && net_.ClockValid())
        {
            const bool running = net_.HostPhase() != net::kLobby && net_.HostClock(now) > 0.0;
            clock_ = net_.HostClock(now);
            SetLocalSlot(net_.LocalSlot());
            if (running) TakeOver();
        }
        if (net_.HostLost() && !offline_)
        {
            if (localSlot_ < 0) SetLocalSlot(0);
            offline_ = true;
            hostLostAt_ = now;
            for (size_t k = 0; k < remote_.size(); ++k)
                if (remote_[k]) MakeAi(int(k));
            if (phase_ == net::kLobby) phase_ = net::kCountdown; // a race of our own
            LogWarn("[race] lost the host: continuing offline with the AI");
        }
        if (offline_)
        {
            clock_ += dt;
        }
        else if (net_.ClockValid())
        {
            clock_ = net_.HostClock(now);
            phase_ = net_.HostPhase();
            for (size_t k = 0; k < remote_.size(); ++k)
                if (int(k) != localSlot_ && net_.HasData(int(k))) remote_[k] = true;
        }
    }
    else if (!paused)
    {
        clock_ += dt;
    }
    if (phase_ != net::kLobby) phase_ = clock_ < 0.0 ? net::kCountdown : net::kRace;
    // Classic model on the grid: the simulation holds still until GO, so the engine's revving
    // before the start [S1 6.1] is stepped here on the frame time (the car does not move).
    if (classic_ && localSlot_ >= 0 && phase_ == net::kCountdown && !paused)
    {
        DriveInput hold;
        hold.throttle = opt_.autopilot || testDriver_ ? 1.0f : frameInput_.raw.throttle; // the test driver holds Accelerate
        hold.startHold = true;
        driver_->Step(hold, static_cast<float>(dt));
    }
    if (phase_ == net::kRace && phaseBefore != net::kRace)
        LogInfo("[race] GO: race clock %.4f s at wall %.4f s -> clock zero at wall %.4f s", clock_, now, now - clock_);

    if (frameInput_.reset && localSlot_ >= 0 && phase_ == net::kRace && !finished_) ResetToRoad();

    if (classic_ && opt_.manual && phase_ == net::kRace && !paused && !finished_ &&
        !opt_.autopilot && !testDriver_ && !frameInput_.reset)
    {
        // Only a direction still held at green counts. A released grid tap has expired.
        const bool atGreen = phaseBefore == net::kCountdown && !input_.HasScript();
        classic_->QueueShift(atGreen ? frameInput_.gearHeld : frameInput_.gearStep);
    }

    // Scripted runs: the car's state every 2 s of race time, for the logs.
    if ((opt_.autopilot || input_.HasScript() || testDriver_) && driver_ && phase_ == net::kRace && clock_ >= nextStateLog_)
    {
        nextStateLog_ = std::floor(clock_ / 2.0) * 2.0 + 2.0;
        const DriveState& st = driver_->State();
        float extL, extR;
        road_.Extent(st.s, extL, extR);
        LogInfo("[race] t %5.1f s: line %6.1f m, lateral %+5.1f m (road -%.1f..+%.1f), %3.0f km/h, slip %+.2f%s, "
                "wall hits %u, contacts %u, position %d",
                clock_, st.s, st.d, extL, extR, st.speed * kKmh, st.slip, st.airborne ? ", airborne" : "", st.wallHits,
                contacts_, scene_->telemetry_.position);
    }

    // Remote cars: interpolated between their states, interpDelay_ in the past.
    for (size_t k = 0; k < remote_.size(); ++k)
    {
        if (!remote_[k] || !net_.HasData(int(k)))
        {
            lastNewest_[k] = -1e9; // a new stream starts from the default delay
            continue;
        }
        UpdateInterpDelay(int(k), dt);
        net::CarSample s;
        if (net_.Sample(int(k), clock_ - interpDelay_[k], s)) ApplyRemote(int(k), s, static_cast<float>(dt));
    }

    // Scene time: monotonic and >= 0 (the countdown holds everything on the grid). A client
    // joining a race in progress skips the elapsed time instead of simulating it.
    const double t = std::max(sceneTime_, std::max(0.0, clock_));
    if (role == Role::Client && !offline_ && scene_->simTime_ >= 0.0 && t - scene_->simTime_ > 1.0)
    {
        scene_->simTime_ = t;
        scene_->lapStart_ = static_cast<float>(t);
    }
    sceneTime_ = t;
    return t;
}

// Remote states arrive with an age (latency, snapshot period, relay through the host): the
// delay follows the largest age a car's newest state reached before the next one came (up
// quickly, down slowly; between kInterpDelay and kMaxInterpDelay). Outages (no state for
// 0.25 s and more: a player gone, heavy loss) are not jitter and do not raise it.
void RaceSession::UpdateInterpDelay(int k, double dt)
{
    const double newest = net_.NewestTime(k);
    double& last = lastNewest_[size_t(k)];
    double& peak = arrivalAge_[size_t(k)];
    double& d = interpDelay_[size_t(k)];
    if (last < -1e8)
    {
        peak = 0.0;
        d = kInterpDelay;
    }
    else if (newest > last)
    {
        const double age = clock_ - last; // how old the previous newest state had become
        if (age < 0.25) peak = std::max(peak, age);
    }
    last = newest;
    peak = std::max(0.0, peak - 0.02 * dt);
    const double target = std::min(kMaxInterpDelay, std::max(kInterpDelay, peak + 0.012));
    d += (target - d) * (1.0 - std::exp(-dt / (target > d ? 0.25 : 2.0)));
}

void RaceSession::OnStep(float dt)
{
    if (localSlot_ >= 0 && driver_)
    {
        if (resetProgress_.Active())
        {
            const auto& sources = scene_->cars_[size_t(localSlot_)].stepSources;
            if (resetProgress_.Placed()) resetGridClear_ = StaticResetGrid(true);
            const bool stationaryCars = !resetProgress_.Placed() && resetGridClear_ &&
                                        (resetProgress_.FollowingPair() || (sources.bits & CarBody::CarPush)) &&
                                        StaticResetGrid(false);
            resetProgress_.BeforeStep(road_.Line(), driver_->State(), sPrev_, sources.WallOnly() || stationaryCars,
                                      stationaryCars && SettlingResetPair());
        }
        // The classic model's contacts act on the car as drawn now (c7).
        if (classic_) classic_->SetDrawnBox(ClassicDrawnBoxNow());
        DriveInput in;
        if (phase_ != net::kRace)
        {
            in.brake = 1.0f;
            if (classic_)
            {
                // Before the start the classic model only revs the engine [S1 6.1]: the player's
                // Accelerate (the autopilot holds it down), the car stays on the grid.
                in = DriveInput{};
                in.throttle = opt_.autopilot || testDriver_ ? 1.0f : frameInput_.raw.throttle;
                in.startHold = true;
            }
        }
        else if (classic_)
        {
            // The classic model eases the raw controls itself; at the race's end the driver (the
            // player, the autopilot) keeps the steering under the end controls (no autopilot takes over).
            if (opt_.autopilot)
            {
                autopilot_.gripScale = scene_->GripScale();
                in = autopilot_.Drive(driver_->State(), *driver_, wheelbase_);
            }
            else
            {
                in = frameInput_.raw;
                in.steer = opt_.effects.Steering(in.steer);
                if (opt_.s1Assists.Enabled() && s1ClocksOn_ && !finished_ && !classicTimeOver_ &&
                    !classicClock_.TimeUp() && !testDriver_ && !input_.HasScript() && !driver_->State().airborne)
                {
                    autopilot_.gripScale = scene_->GripScale();
                    const DriveInput guide = autopilot_.Drive(driver_->State(), *driver_, wheelbase_);
                    in = opt_.s1Assists.Apply(in, classic_->Core(), guide);
                }
            }
            in = ClassicEndControls(in);
        }
        else if (finished_ || opt_.autopilot)
        {
            autopilot_.gripScale = scene_->GripScale();
            if (opt_.autopilot && !finished_ && scene_->surfaces_.game == 2 && !opt_.splitSeat &&
                opt_.host.empty() && opt_.join.empty() && !opt_.matchmaking)
                in = autopilot_.DriveS2(driver_->State(), *driver_, wheelbase_, scene_->world_,
                                         scene_->CarBox(size_t(localSlot_)), scene_->contactParams_.impactSpeed);
            else in = autopilot_.Drive(driver_->State(), *driver_, wheelbase_);
        }
        else in = frameInput_.drive;
        if (!classic_ && !opt_.autopilot) in.steer = opt_.effects.Steering(in.steer);
        const float speedBefore = driver_->State().speed;
        const uint32_t hitsBefore = driver_->State().wallHits;
        // Wet road: the scene's grip scale (the Environment's wetness, as for the AI cars).
        driver_->SetGripScale(scene_->GripScale());
        stepDt_ = dt; // the classic model's fixed steps inside it know their race time (S1ClocksStep)
        driver_->Step(in, dt);
        TrackProgress(dt);
        if (classic_) LogClassic();

        // Road edges: hits (logged at most twice a second) and how far the body got past them.
        const DriveState& st = driver_->State();
        float extL, extR;
        road_.Extent(st.s, extL, extR);
        maxOutside_ = std::max(maxOutside_, std::max(st.d - extR, -extL - st.d));
        if (st.wallHits != hitsBefore && scene_->simTime_ - lastWallLog_ > 0.5)
        {
            lastWallLog_ = scene_->simTime_;
            LogInfo("[race] wall hit %u at %.0f m, lateral %+.1f m (road -%.1f..+%.1f): %.0f -> %.0f km/h, race time %.2f s",
                    st.wallHits, st.s, st.d, extL, extR, speedBefore * kKmh, st.speed * kKmh, scene_->simTime_);
        }

        // The autopilot recovers from being stuck (e.g. pushed into a wall); not a classic car the race
        // has stopped.
        if ((finished_ || opt_.autopilot) && phase_ == net::kRace && !(classic_ && (finished_ || classicTimeOver_)))
        {
            stuckTime_ = std::fabs(driver_->State().speed) < 1.0f ? stuckTime_ + dt : 0.0f;
            if (stuckTime_ > 3.0f) ResetToRoad();
        }
    }
    if (localSlot_ >= 0 && driver_) ApplyDriveState(dt);
}

// Contact response from the scene's contact pass (feat/physics, ScreamerCollision.cpp) for a
// car driven from outside: the local player's driver takes it on its own pose and velocity,
// and the pose goes back to the scene at once (the next substeps see it). A remote player's
// car is resolved by its owner on its own machine; the AI side of a contact is the scene's.
void RaceSession::OnExternalContact(size_t k, const XMFLOAT3& push, const XMFLOAT3& dv, float dYawRate)
{
    if (int(k) != localSlot_ || !driver_) return;
    if (resetProgress_.Active()) resetProgress_.Contact(driver_->State(), dv, dYawRate);
    driver_->ApplyContact(push, dv, dYawRate);
    ApplyDriveState(0.0f);
}

// Contacts of the local car during the last scene update (ScreamerScene::Contacts(), every
// step): another car counts once until the two have been apart for 0.3 s; impacts are logged
// at most once a second.
void RaceSession::CountContacts()
{
    if (localSlot_ < 0) return;
    const double now = scene_->simTime_;
    for (const ContactEvent& e : scene_->Contacts())
    {
        if (int(e.carA) != localSlot_) continue;
        const bool wall = e.carB == 0xFFFFFFFFu;
        bool fresh = false;
        if (!wall && e.carB < lastTouch_.size())
        {
            fresh = now - lastTouch_[e.carB] > 0.3;
            if (fresh) ++contacts_;
            lastTouch_[e.carB] = now;
        }
        else if (wall)
        {
            fresh = now - lastEnvTouch_ > 0.3;
            lastEnvTouch_ = now;
        }
        // Test driver: every contact (a car again after 0.3 s apart), with its place and speed.
        if (testDriver_ && fresh && phase_ == net::kRace)
            LogInfo("[race] test contact %s at race time %.3f s: x %.0f z %.0f units, closing %.2f m/s, type %u, "
                    "speed %.2f m/s",
                    wall ? "environment" : ("car " + std::to_string(e.carB)).c_str(), now, e.position.x * 256.0f,
                    e.position.z * 256.0f, e.relSpeed, e.type, driver_ ? driver_->State().speed : 0.0f);
        if (e.type == 2 || e.relSpeed < 3.0f || now - lastContactLog_ <= 1.0) continue;
        lastContactLog_ = now;
        if (wall)
            LogInfo("[race] contact P%d with a wall or object, closing %.1f m/s, race time %.2f s", localSlot_ + 1,
                    e.relSpeed, now);
        else
            LogInfo("[race] contact P%d with car %u (%s), closing %.1f m/s, race time %.2f s", localSlot_ + 1, e.carB,
                    scene_->cars_[e.carB].external ? "player or remote" : "AI", e.relSpeed, now);
    }
}

void RaceSession::UpdateCamera(float dt)
{
    const size_t follow = std::min(scene_->followCar_, scene_->cars_.size() - 1);
    const ScreamerScene::CarState& c = scene_->cars_[follow];
    if (!c.external) return;
    const XMFLOAT3 pos = c.pos;
    const XMFLOAT3 f = FlatForward(c.rot);
    const float jump = std::sqrt((pos.x - camCarPos_.x) * (pos.x - camCarPos_.x) + (pos.z - camCarPos_.z) * (pos.z - camCarPos_.z));
    const float eyeYTarget = pos.y + 2.6f;
    if (!camInit_ || jump > 25.0f)
    {
        camDir_ = f;
        camEyeY_ = eyeYTarget;
        camInit_ = true;
    }
    else
    {
        const float a = 1.0f - std::exp(-dt / 0.15f);
        float x = camDir_.x + (f.x - camDir_.x) * a, z = camDir_.z + (f.z - camDir_.z) * a;
        const float l = std::sqrt(x * x + z * z);
        if (l > 1e-4f) camDir_ = XMFLOAT3(x / l, 0.0f, z / l);
        camEyeY_ = Smooth(camEyeY_, eyeYTarget, dt, 0.06f);
    }
    camCarPos_ = pos;
    const bool localS2 = scene_->surfaces_.game == 2 && !scene_->networkRace_ && int(follow) == localSlot_;
    const float back = localS2 ? s2chase::Distance(scene_->CarBox(follow), pos) : 8.6f;
    XMFLOAT3 eye(pos.x - camDir_.x * back, camEyeY_, pos.z - camDir_.z * back);
    float ground;
    if (road_.Height(eye.x, eye.z, eye.y + 3.0f, eye.y - 12.0f, ground)) eye.y = std::max(eye.y, ground + 1.2f);
    CameraState& cam = scene_->camera_;
    cam.eye = eye;
    cam.target = XMFLOAT3(pos.x + camDir_.x * 6.0f, pos.y + 1.0f, pos.z + camDir_.z * 6.0f);
    cam.fovY = (62.0f + 8.0f * Clamp(c.v / 60.0f, 0.0f, 1.0f)) * 3.14159265f / 180.0f;
}

// The classic chase camera [S1 feel 2]: one update after every fixed step of the model, with the
// step's car (the original updates its camera once per frame after all physics).
void RaceSession::OnClassicStep(const ClassicCarView& car)
{
    ClassicClockStep();
    if (!classicCamReady_ || classicCamResets_ != classic_->Resets())
    {
        SnapClassicCamera();
        return;
    }
    // A crash tumble [S1 feel 2.2, 6.2]: the crash view (blended in); at the end the view before it
    // (blended back).
    const bool tumbling = classic_->Core().Tumbling();
    if (tumbling && !classicCrashView_)
    {
        classicCrashView_ = true;
        classicViewBeforeCrash_ = classicCam_.View();
        classicCam_.Switch(ClassicView::Crash, car);
    }
    else if (!tumbling && classicCrashView_)
    {
        classicCrashView_ = false;
        classicCam_.Switch(classicViewBeforeCrash_, car);
    }
    classicCamPrev_ = classicCam_.Current();
    classicCam_.Step(car, ClassicDrivingModel::kStep);
    classicCamCur_ = classicCam_.Current();
}

// The classic model's car contacts [S1 6.11, feel 6.3], in every fixed step after the walls, on the
// cars as drawn (c7; the original's two circles per car do not cover the remaster's larger bodies).
// The classic car's drawn box at this step's pose against each other car's footprint (the engine's
// box) as it will be when this step is shown (moved on by its velocity for the rest of the step).
// An overlap moves the other car apart along the separating axis, unless that would put it off the
// drivable area or into a wall: then the classic car is moved instead and nothing else happens.
// While the footprints touch (kTouch) the original-style responses act: an AI car the player runs
// into or touches beside it is knocked on at half the player's speed (fading like the player's
// knockback) and turned as the touch would turn it, by min(0.0001 v, pi/2) rad (v in units/s); the
// player is knocked back 0.21 v and turned away from it, its speed x 0.95 per step
// (ClassicCore::CarContact). An AI car that runs into the player from behind loses 30 % of its
// speed per step. Between the steps the engine's contact pass keeps every other car off the drawn
// classic car (CarBody::obstacle), also a car arriving at it standing after the finish. The AI cars'
// own driving and their contacts with one another stay the scene's.
void RaceSession::ClassicCarContacts(float dt)
{
    classicContactCar_ = -1;
    if (!classic_ || localSlot_ < 0) return;
    // The scene treats the classic player as an obstacle. Its contact pass only corrects
    // the pose, so capture the model's real wall response here, before contacts with cars.
    const auto& wall = classic_->LastWall();
    if (wall.hit && !wall.tumbling && scene_->CarInWorld(size_t(localSlot_)))
    {
        ContactEvent e;
        e.carA = uint32_t(localSlot_);
        e.position = wall.point;
        e.normal = wall.normal;
        e.relSpeed = wall.closing;
        e.impulse = wall.impulse;
        e.type = wall.counted && wall.closing > scene_->contactParams_.impactSpeed ? 1u : 2u;
        if (e.type == 1) scene_->mirrorContacts_.push_back(e);
        // The wall push itself can make a slow touch look fast in the interpolated tyre poses.
        if (e.type == 1 || wall.slideSpeed >= kWallScrapeMinSpeed) effectContacts_.push_back(e);
    }
    const bool tumbling = classic_->Core().Tumbling(); // a tumbling car touches no other car [feel 6.3]
    constexpr float kUnits = 256.0f;                  // world units per metre
    constexpr float kKnockShare = 0.5f;               // the AI car's knock: x the player's speed
    constexpr float kKnockBase = 0.955f;              // fades as the player's knockback
    constexpr float kKnockDrop = 250.0f / kUnits;
    constexpr float kTurnPerSpeed = 0.0001f * kUnits; // rad per m/s
    constexpr float kRearEnded = 0.7f;                // speed of an AI car that ran into the player
    constexpr float kTouch = 0.03f;                   // footprints this close touch (m)
    const size_t n = scene_->cars_.size();
    if (classicKnock_.size() != n) classicKnock_.assign(n, XMFLOAT2(0.0f, 0.0f));
    if (classicTouch_.size() != n) classicTouch_.assign(n, -10.0);
    const ClassicTrackArea* area = classic_->Area();
    const ClassicCore& me = classic_->Core();
    const float fade = std::pow(kKnockBase, 50.0f * dt);
    // Our drawn box at this step; the others as when the step is shown (the pose shown lags the
    // step by the rest of it: ClassicDrivingModel interpolates between its last two steps).
    const bool drawn = classic_->DrawnBox().Valid();
    CollisionWorld::Box mine;
    if (drawn)
    {
        const ClassicWallBox q = classic_->DrawnBoxAt(me.X(), me.Z());
        mine.base = q.base;
        mine.right = q.right;
        mine.up = q.up;
        mine.fwd = q.fwd;
        mine.halfW = q.halfW;
        mine.halfL = q.halfL;
        mine.height = q.height;
    }
    const float lead = ClassicDrivingModel::kStep * std::max(0.0f, 1.0f - classic_->StepFraction());
    const bool scoring = drawn && !finished_ && !classicTimeOver_ && phase_ == net::kRace && classicClock_.Running();
    if (scoring && opt_.challenge == S1Challenge::Slalom)
        challenge_.Move(mine.base, classic_->Resets(),
                        [this](size_t gate, unsigned seconds) { AwardChallenge(gate, seconds, true); });
    // Knock-over props (c7): its drawn box reaching a standing one tips it over, along its travel
    // and away from it. Only a lamp costs speed.
    if (drawn)
        for (size_t i = 0; i < scene_->knock_.Count(); ++i)
        {
            if (!scene_->knock_.Reaches(i, mine.base.x, mine.base.y, mine.base.z, mine.right.x, mine.right.z, mine.fwd.x,
                                        mine.fwd.z, mine.halfW, mine.halfL))
                continue;
            const KnockProps::Prop& p = scene_->knock_.Get(i);
            const float vx = me.VelocityX(), vz = me.VelocityZ(), sp = std::sqrt(vx * vx + vz * vz);
            const float ax = p.base.x - mine.base.x, az = p.base.z - mine.base.z;
            const float al = std::max(1e-4f, std::sqrt(ax * ax + az * az));
            const float before = me.Speed();
            scene_->KnockProp(i, (sp > 0.1f ? vx / sp : 0.0f) + 0.5f * ax / al, (sp > 0.1f ? vz / sp : 0.0f) + 0.5f * az / al,
                              sp, size_t(localSlot_));
            if (!p.Loose())
            {
                classic_->PropHit(KnockProps::kKeep);
                // Only standing street lamps get this one-shot contact. Loose course
                // objects (cones, signs and gates) have no evidence of a metal impact.
                ContactEvent e;
                e.carA = uint32_t(localSlot_);
                e.normal = {-ax / al, 0.0f, -az / al};
                e.position = {p.base.x + e.normal.x * p.radius, p.base.y + 0.4f, p.base.z + e.normal.z * p.radius};
                e.relSpeed = std::max(0.0f, -vx * e.normal.x - vz * e.normal.z);
                e.impulse = (1.0f - KnockProps::kKeep) * e.relSpeed;
                e.type = 1;
                effectContacts_.push_back(e);
                scene_->mirrorContacts_.push_back(e);
            }
            else if (scoring && opt_.challenge != S1Challenge::None)
                AwardChallenge(p.placement, challenge_.Hit(p.placement), false);
            ++propsKnocked_;
            if (testDriver_)
                LogInfo("[race] test prop %zu knocked over (classic) at race time %.3f s: x %.0f z %.0f units, speed %.2f -> "
                        "%.2f m/s",
                        i, scene_->simTime_, me.X() * kUnits, me.Z() * kUnits, before, me.Speed());
        }
    for (size_t k = 0; k < n; ++k)
    {
        if (int(k) == localSlot_) continue;
        const ScreamerScene::CarState& o = scene_->cars_[k];
        if (o.external) continue;
        XMFLOAT2& knock = classicKnock_[k];
        if (knock.x != 0.0f || knock.y != 0.0f)
        {
            scene_->NudgeCar(k, XMFLOAT2(knock.x * dt, knock.y * dt), 1.0f, 0.0f);
            knock.x *= fade;
            knock.y *= fade;
            if (knock.x * knock.x + knock.y * knock.y < kKnockDrop * kKnockDrop) knock = XMFLOAT2(0.0f, 0.0f);
        }
        if (tumbling || !drawn || !scene_->CarInWorld(k)) continue;
        const float oyaw = std::atan2(o.fwd.x, o.fwd.z);
        CollisionWorld::Box them = scene_->CarBox(k);
        const CollisionWorld::Box at = them;
        XMFLOAT2 vel(o.fwd.x * o.v + o.right.x * o.latVel, o.fwd.z * o.v + o.right.z * o.latVel);
        if (scene_->bodies_.size() == n) vel = scene_->bodies_[k].vel; // its footprint's motion in the contact pass
        them.base.x += vel.x * lead;
        them.base.z += vel.y * lead;
        if (std::fabs(them.base.y - mine.base.y) > 1.5f) continue; // another level (bridge)
        const float reach = std::sqrt(mine.halfW * mine.halfW + mine.halfL * mine.halfL) +
                            std::sqrt(them.halfW * them.halfW + them.halfL * them.halfL) + kTouch;
        const float cx = them.base.x - mine.base.x, cz = them.base.z - mine.base.z;
        if (cx * cx + cz * cz > reach * reach) continue;
        XMFLOAT2 axis;
        const float gap = FootprintGap(mine, them, axis); // the axis points from them towards us
        if (gap > kTouch) continue;
        const float dirX = axis.x, dirZ = axis.y, depth = std::max(0.0f, -gap);
        // The classic player is an obstacle in the impulse solver. Its own response
        // starts just before contact, so only a real, closing overlap may take a mirror.
        if (depth > 0.0f)
        {
            const float closing = (vel.x - me.VelocityX()) * dirX + (vel.y - me.VelocityZ()) * dirZ;
            if (closing > scene_->contactParams_.impactSpeed)
            {
                ContactEvent e;
                e.carA = uint32_t(localSlot_);
                e.carB = uint32_t(k);
                e.normal = {dirX, 0.0f, dirZ};
                e.position = FootprintContact(mine, them);
                e.relSpeed = closing;
                scene_->mirrorContacts_.push_back(e);
            }
        }
        classicContactCar_ = int(k);
        const double now = scene_->simTime_;
        const bool fresh = now - classicTouch_[k] > 0.3;
        classicTouch_[k] = now;
        if (fresh) ++contacts_;
        const float vx = me.VelocityX() - o.fwd.x * o.v, vz = me.VelocityZ() - o.fwd.z * o.v;
        const float fx = std::sin(me.Yaw()), fz = std::cos(me.Yaw());
        const bool behind = (o.pos.x - me.X()) * fx + (o.pos.z - me.Z()) * fz < 0.0f; // it ran into us
        if (testDriver_ && fresh && phase_ == net::kRace)
            LogInfo("[race] test contact car %zu (classic, %s) at race time %.3f s: x %.0f z %.0f units, closing %.2f m/s, "
                    "overlap %.2f m, speed %.2f m/s",
                    k, behind ? "it ran into the player" : "the player ran into it", now, me.X() * kUnits, me.Z() * kUnits,
                    -(vx * dirX + vz * dirZ), depth, me.Speed());
        if (depth > 0.0f)
        {
            // Apart by the overlap and 2 mm: the other car gives way, unless that puts it off the
            // drivable area or deeper into a drawn wall; then ours moves and nothing else happens.
            const float sep = depth + 0.002f;
            bool blocked = area && area->At(o.pos.x - dirX * sep, o.pos.z - dirZ * sep) == ClassicSurface::Off;
            if (!blocked && !scene_->world_.Empty())
            {
                CollisionWorld::Box moved = at;
                moved.base.x -= dirX * sep;
                moved.base.z -= dirZ * sep;
                CollisionWorld::WallContact wallNow, wallMoved;
                scene_->world_.GatherWalls(moved, 0.5f, classicWallFaces_);
                const float d0 = scene_->world_.DeepestWallContact(at, classicWallFaces_, wallNow) ? wallNow.depth : 0.0f;
                const float d1 = scene_->world_.DeepestWallContact(moved, classicWallFaces_, wallMoved) ? wallMoved.depth : 0.0f;
                blocked = d1 > d0 + 0.005f;
            }
            if (blocked)
            {
                classic_->CarContact(dirX * sep, dirZ * sep, false, 0.0f, 0.0f, 0);
                continue;
            }
            scene_->NudgeCar(k, XMFLOAT2(-dirX * sep, -dirZ * sep), behind ? kRearEnded : 1.0f, 0.0f);
        }
        else if (behind)
        {
            scene_->NudgeCar(k, XMFLOAT2(0.0f, 0.0f), kRearEnded, 0.0f);
        }
        if (behind) continue;
        // Which side of it the player is on (its right: +1), and whether behind its middle.
        const float orx = std::cos(oyaw), orz = -std::sin(oyaw);
        const float relX = me.X() - o.pos.x, relZ = me.Z() - o.pos.z;
        const int side = relX * orx + relZ * orz > 0.0f ? 1 : -1;
        const bool fromBehind = relX * o.fwd.x + relZ * o.fwd.z < 0.0f;
        // Touched behind its middle on its left, it turns left (the tail is pushed right), and so on.
        const float turn = std::min(kTurnPerSpeed * me.Speed(), 0.5f * XM_PI) * float(side) * (fromBehind ? 1.0f : -1.0f);
        classic_->CarContact(0.0f, 0.0f, true, dirX, dirZ, side); // the player turns away, to its side of the other car
        knock = XMFLOAT2(-dirX * kKnockShare * me.Speed(), -dirZ * kKnockShare * me.Speed());
        scene_->NudgeCar(k, XMFLOAT2(0.0f, 0.0f), 1.0f, turn);
    }
}

ClassicCarView RaceSession::CameraCar() const
{
    if (classic_) return classic_->View();
    // An older installation can supply S1 tracks without classic driving data.
    const auto& c = scene_->cars_[size_t(localSlot_)];
    return {c.pos.x, c.pos.z, c.pos.y, std::atan2(c.fwd.x, c.fwd.z), std::asin(Clamp(c.fwd.y, -1.0f, 1.0f)),
            std::atan2(c.right.y, c.up.y)};
}

// Placed directly [S1 feel 1]: race start, reset, entering the chase view.
void RaceSession::SnapClassicCamera()
{
    if (s1ViewSelected_ && classicCrashView_ && classic_ && !classic_->Core().Tumbling())
    {
        classicCam_.SetView(classicViewBeforeCrash_);
        classicCrashView_ = false;
    }
    classicCam_.Snap(CameraCar());
    classicCamPrev_ = classicCamCur_ = classicCam_.Current();
    classicCamResets_ = CameraResets();
    classicCamReady_ = true;
}

// Shown between the camera's last two updates, at the car's interpolated position (the camera's
// horizontal place has no lag of its own: the car stays on the optical axis).
void RaceSession::UpdateClassicCamera(float dt)
{
    if (!camInit_ || !classicCamReady_ || classicCamResets_ != CameraResets())
    {
        SnapClassicCamera();
        camInit_ = true;
    }
    if (!classic_) classicCam_.Step(CameraCar(), dt);
    const ClassicChaseCamera::State s = classic_
        ? ClassicChaseCamera::Lerp(classicCamPrev_, classicCamCur_, Clamp(classic_->StepFraction(), 0.0f, 1.0f))
        : classicCam_.Current();
    const DriveState& st = driver_->State();
    classicPose_ = ClassicChaseCamera::PoseOf(s, classicCam_.View(), st.pos.x, st.pos.z);
    scene_->camera_ = ClassicChaseCamera::ToEngine(classicPose_);
    classicCamShown_ = true;
}

bool RaceSession::SelectS1Camera(ClassicView view, bool snap)
{
    if (!driver_ || localSlot_ < 0 || int(scene_->followCar_) != localSlot_ || classicCrashView_) return false;
    if (snap || !classicCamReady_ || !classicCamera_)
    {
        classicCam_.SetView(view);
        SnapClassicCamera();
    }
    else
    {
        if (!classicCam_.SelectS1(view, CameraCar())) return false;
        classicCamPrev_ = classicCamCur_ = classicCam_.Current();
    }
    s1ViewSelected_ = classicCamera_ = camInit_ = true;
    LogInfo("[s1-race] view %s", ClassicViewName(view));
    return true;
}

bool RaceSession::HideS1CameraCar(bool endCamera) const
{
    // Called for exterior rendering. Keep the final approach frame clear until the next
    // frame actually draws the 3D cockpit, even if a simulation step just completed the glide.
    if (!endCamera && classicCam_.FirstPerson()) return true;
    if ((!endCamera && !classicCam_.Current().blending) || localSlot_ < 0) return false;
    // The eye can still be inside the body as it flies out to a chase view or the finish camera.
    const auto box = scene_->CarBox(size_t(localSlot_));
    const auto& eye = scene_->Camera().eye;
    const float dx = eye.x - box.base.x, dz = eye.z - box.base.z;
    return dx * dx + dz * dz < box.halfL * box.halfL + box.halfW * box.halfW;
}

CameraMode RaceSession::NextCamera(CameraMode mode)
{
    if (mode == CameraMode::Chase && classic_ && classicCamera_ && int(scene_->followCar_) == localSlot_)
    {
        if (classicCam_.View() == ClassicView::Near && classicCamReady_)
        {
            // Near -> far: the old pose blends into the new one [S1 feel 4].
            classicCam_.Switch(ClassicView::Far, classic_->View());
            classicCamPrev_ = classicCamCur_ = classicCam_.Current();
            LogInfo("[race] classic camera: %s", ClassicViewName(classicCam_.View()));
            return mode;
        }
        classicCam_.SetView(ClassicView::Near); // the chase view starts near again (placed directly)
    }
    return static_cast<CameraMode>((static_cast<int>(mode) + 1) % static_cast<int>(CameraMode::Count));
}

void RaceSession::AfterSceneUpdate(CameraMode mode, double frameDt)
{
    CountContacts();
    if (!effectContacts_.empty())
        effectContacts_.insert(effectContacts_.begin(), scene_->Contacts().begin(), scene_->Contacts().end());
    using Role = net::Session::Role;
    const double now = WallNow();
    // The frame step of Advance (real time in a network session).
    const float dt = static_cast<float>(net_.GetRole() == Role::None ? frameDt : frameDt_);
    classicCamShown_ = false;
    if (mode == CameraMode::Chase && classicCamera_ && int(scene_->followCar_) == localSlot_)
        UpdateClassicCamera(dt);
    else if (mode == CameraMode::Chase) UpdateCamera(dt);
    else camInit_ = false;

    if (net_.GetRole() == Role::Host && (lastSend_ < 0.0 || now - lastSend_ >= kSnapshotPeriod - 0.002))
    {
        std::vector<net::CarRecord> recs;
        for (size_t k = 0; k < scene_->cars_.size(); ++k)
        {
            net::CarRecord r;
            if (int(k) == localSlot_) r = net::Encode(LocalSample(), uint8_t(k));
            else if (remote_[k] && net_.LatestRecord(int(k), r)) {}
            else r = net::Encode(AiSample(int(k)), uint8_t(k));
            recs.push_back(r);
        }
        // The race clock now (it was read at the start of the frame): the clients' clock sync.
        const double raceNow = phase_ == net::kLobby ? clock_ : clock_ + (now - lastWall_);
        net_.SendSnapshots(now, phase_, static_cast<float>(raceNow), recs);
        lastSend_ = now;
    }
    else if (net_.GetRole() == Role::Client && localSlot_ >= 0 &&
             (lastSend_ < 0.0 || now - lastSend_ >= kStatePeriod - 0.002))
    {
        net_.SendState(now, net::Encode(LocalSample(), uint8_t(localSlot_)));
        lastSend_ = now;
    }
    net_.LogStats(now, 2.0);
    if (net_.GetRole() != Role::None && now >= nextDelayLog_)
    {
        nextDelayLog_ = now + 10.0;
        std::string list;
        for (size_t k = 0; k < remote_.size(); ++k)
        {
            if (!remote_[k] || !net_.HasData(int(k))) continue;
            char item[40];
            snprintf(item, sizeof(item), " %zu:%.0f", k, interpDelay_[k] * 1000.0);
            list += item;
        }
        if (!list.empty()) LogInfo("[net] interpolation delay per car (ms):%s", list.c_str());
    }

    // HUD state changes, for the logs (the HUD itself is checked on screen).
    const RaceHudInfo::Banner banner = HudInfo().banner;
    if (banner != lastBanner_)
    {
        LogInfo("[hud] %s -> %s at race clock %.2f s", RaceBannerName(lastBanner_), RaceBannerName(banner), clock_);
        lastBanner_ = banner;
    }
    if (trace_) WriteTrace(lastWall_); // the wall time the race clock was read at
    TrackCars();
    UpdateGhost();
}

// Every car's laps from its progress along its line (the local car's from its own lap logic):
// lap times, best laps and finish times for the results screen.
void RaceSession::TrackCars()
{
    const size_t n = scene_->cars_.size();
    if (carLaps_.size() != n)
    {
        carLaps_.assign(n, 0);
        carLapStart_.assign(n, 0.0);
        carFinish_.assign(n, -1.0);
        carBest_.assign(n, 0.0f);
    }
    if (phase_ != net::kRace) return;
    for (size_t k = 0; k < n; ++k)
    {
        if (int(k) == localSlot_)
        {
            carLaps_[k] = lapsDone_;
            carBest_[k] = bestLap_;
            carFinish_[k] = finished_ ? finishTime_ : -1.0;
            continue;
        }
        const float len = std::max(1.0f, scene_->paths_[k].length);
        const int laps = static_cast<int>(std::floor(scene_->cars_[k].s / len));
        if (laps <= carLaps_[k]) continue;
        const double lapTime = clock_ - carLapStart_[k];
        if (lapTime > 1.0 && (carBest_[k] <= 0.0f || lapTime < carBest_[k])) carBest_[k] = float(lapTime);
        carLaps_[k] = laps;
        carLapStart_[k] = clock_;
        if (laps >= laps_ && carFinish_[k] < 0.0) carFinish_[k] = clock_;
    }
}

// Lap records of the local car and the time trial's ghost: the pose of the car every frame of a
// lap (its draws as drawn), kept as the ghost when the lap beats it, replayed from the lap start.
void RaceSession::UpdateGhost()
{
    if (localSlot_ < 0 || !driver_) return;
    const bool racing = phase_ == net::kRace;
    // Laps completed since the last frame: records (and the ghost of a time trial).
    if (!lapQueue_.empty())
    {
        const float lap = lapQueue_.back();
        lapQueue_.clear();
        if (ghostLap_ && racing)
        {
            scene_->CarPoseDraws(size_t(localSlot_), poseDraws_);
            poseWorlds_.clear();
            for (size_t d : poseDraws_) poseWorlds_.push_back(scene_->draws_[d].world);
            ghostLap_->Append(float(clock_ - (lapStartClock_ - lap)), poseWorlds_); // the frame past the line
            ghostLap_->Finish(lap);
        }
        bool beatGhost = false;
        if (ghostLap_ && ghostLap_->Frames() > 10 && (ghostBest_->Empty() || lap < ghostBest_->LapTime()))
        {
            std::swap(ghostBest_, ghostLap_);
            beatGhost = true;
        }
        if (keepRecords_ && !recordKey_.empty())
        {
            RecordBook book;
            book.Load(recordsPath_);
            bool saved = false;
            if (beatGhost && ghostBest_->Save(ghostPath_, recordKey_))
            {
                saved = true;
                ghostSaved_ = true;
            }
            const size_t slash = ghostPath_.find_last_of(L"/\\");
            const std::string ghostName = saved ? WideToUtf8(ghostPath_.substr(slash + 1)) : std::string();
            const float was = book.Find(recordKey_) ? book.Find(recordKey_)->bestLap : 0.0f;
            if (book.OfferLap(recordKey_, lap, ghostName))
            {
                newRecord_ = true;
                LogInfo("[race] new lap record %s: %s (was %s)%s", recordKey_.c_str(), FormatLapTime(lap).c_str(),
                        FormatLapTime(was).c_str(), saved ? ", ghost saved" : "");
            }
            else if (saved) // the ghost file of a lap that is not the record (record kept elsewhere)
                LogInfo("[race] ghost saved (%s), record stays %s", FormatLapTime(lap).c_str(),
                        FormatLapTime(book.Find(recordKey_) ? book.Find(recordKey_)->bestLap : 0.0f).c_str());
            if (finished_) book.OfferRace(recordKey_, float(finishTime_), laps_);
            book.Save(recordsPath_);
        }
        else if (beatGhost)
            LogInfo("[race] ghost lap %s (not saved: autopilot / script without --records or --ghost-dir)",
                    FormatLapTime(lap).c_str());
        if (ghostLap_) ghostLap_->Clear();
    }
    if (!ghostLap_) return;
    if (racing && !finished_ && lapStartClock_ >= 0.0)
    {
        scene_->CarPoseDraws(size_t(localSlot_), poseDraws_);
        poseWorlds_.clear();
        for (size_t d : poseDraws_) poseWorlds_.push_back(scene_->draws_[d].world);
        ghostLap_->Append(float(clock_ - lapStartClock_), poseWorlds_);
    }
    // Replay: the best lap from this lap's start (hidden past its end and before GO).
    std::vector<XMFLOAT4X4> worlds;
    const bool show = opt_.ghost && racing && !finished_ && !ghostBest_->Empty() &&
                      ghostBest_->Sample(float(clock_ - lapStartClock_), worlds);
    if (show)
    {
        // Check of the replay: the ghost's body stays on the road and at road height.
        const XMFLOAT3 gp(worlds[0]._41, worlds[0]._42, worlds[0]._43);
        const LineFrame::Projection pr = road_.Line().Project(gp, ghostHint_, ghostHint_ < 0.0f ? 40.0f : 60.0f);
        ghostHint_ = pr.s;
        float extL, extR;
        road_.Extent(pr.s, extL, extR);
        ghostMaxOff_ = std::max(ghostMaxOff_, std::max(pr.d - extR, -extL - pr.d));
        ghostMaxDy_ = std::max(ghostMaxDy_, std::fabs(gp.y - pr.y));
        ++ghostFrames_;
        // Gap to the player's car this lap (a lap driven exactly like the ghost's: 0).
        if (!poseDraws_.empty())
        {
            const XMFLOAT4X4& me = scene_->draws_[poseDraws_[0]].world;
            const float dx = gp.x - me._41, dy = gp.y - me._42, dz = gp.z - me._43;
            ghostGapSum_ += std::sqrt(dx * dx + dy * dy + dz * dz);
            ++ghostGapN_;
        }
    }
    if (ghostLapsSeen_ != lapsDone_ && ghostGapN_ > 0) // per lap, in the log
    {
        LogInfo("[race] ghost during lap %d: mean distance to the player's car %.2f m over %llu frames", ghostLapsSeen_ + 1,
                ghostGapSum_ / double(ghostGapN_), static_cast<unsigned long long>(ghostGapN_));
        ghostGapSum_ = 0.0;
        ghostGapN_ = 0;
    }
    // A new lap restarts the ghost at the line: no motion vectors across that jump.
    scene_->PlaceGhost(show ? &worlds : nullptr, !ghostShown_ || ghostLapsSeen_ != lapsDone_);
    ghostShown_ = show;
    ghostLapsSeen_ = lapsDone_;
}

RaceResults RaceSession::Results() const
{
    RaceResults r;
    r.laps = laps_;
    r.clock = clock_;
    r.timeTrial = opt_.timeTrial;
    r.yourLaps = lapTimes_;
    r.bestLap = bestLap_;
    r.previousRecord = previousRecord_;
    r.newRecord = newRecord_;
    r.ghostSaved = ghostSaved_;
    r.finished = finished_;
    for (size_t k = 0; k < scene_->cars_.size(); ++k)
    {
        RaceResults::Car c;
        c.slot = int(k);
        c.you = int(k) == localSlot_;
        c.human = c.you || (k < remote_.size() && remote_[k]);
        c.laps = k < carLaps_.size() ? carLaps_[k] : 0;
        c.finish = k < carFinish_.size() ? carFinish_[k] : -1.0;
        c.best = k < carBest_.size() ? carBest_[k] : 0.0f;
        c.progress = c.you ? maxProgress_ : scene_->cars_[k].s / std::max(1.0f, scene_->paths_[k].length);
        r.cars.push_back(c);
    }
    std::stable_sort(r.cars.begin(), r.cars.end(), [](const RaceResults::Car& a, const RaceResults::Car& b) {
        if ((a.finish >= 0.0) != (b.finish >= 0.0)) return a.finish >= 0.0;
        if (a.finish >= 0.0) return a.finish < b.finish;
        return a.progress > b.progress;
    });
    return r;
}

void RaceSession::WriteTrace(double now)
{
    std::fprintf(trace_, "%.5f,%.5f,%d,%d", now, clock_, int(phase_), localSlot_);
    for (size_t k = 0; k < scene_->cars_.size(); ++k)
    {
        const ScreamerScene::CarState& c = scene_->cars_[k];
        const char kind = int(k) == localSlot_ ? 'L' : (c.external ? 'R' : 'A');
        const XMFLOAT3& p = scene_->carPositions_[k];
        std::fprintf(trace_, ",%c,%.3f,%.3f,%.3f,%.1f", kind, p.x, p.y, p.z,
                     kind == 'R' ? interpDelay_[k] * 1000.0 : 0.0);
    }
    if (classicCar_)
    {
        if (classic_)
        {
            const ClassicCore& c = classic_->Core();
            std::fprintf(trace_, ",%.4f,%.1f,%d,%.3f,%.4f,%.5f,%.5f,%.4f,%.4f,%.1f,%.1f,%.2f,%s%s%s%s%s", c.Speed(), c.Rpm(),
                         c.Gear(), c.Throttle(), c.Brake(), c.SteerAngle(), c.SteerLock(c.Speed()), c.SlideVelocity(),
                         c.BodyOffset(), c.Load(), c.LoadLimit(), classic_->SlideFactor(), c.Sliding() ? "S" : "",
                         c.Spinning() ? "P" : "", c.BrakeLock() > 0.0f ? "B" : "", c.Launching() ? "L" : "",
                         c.Tumbling() ? "T" : "");
            std::fprintf(trace_, ",%.5f,%d,%llu", c.Yaw(), ClassicReadout(c.Speed()),
                         static_cast<unsigned long long>(classic_->Steps()));
            if (classicCamShown_)
                std::fprintf(trace_, ",%s,%.4f,%.4f,%.4f,%.5f,%.5f,%.5f",
                             classicCam_.FirstPerson() ? ClassicViewName(classicCam_.View()) :
                             classicCam_.View() == ClassicView::Far ? "far" : classicCam_.View() == ClassicView::Crash ? "crash" : "near",
                             classicPose_.point.x,
                             classicPose_.point.y, classicPose_.point.z, classicPose_.yaw, classicPose_.pitch,
                             classicPose_.roll);
            else
                std::fprintf(trace_, ",,,,,,,");
        }
        else
        {
            std::fprintf(trace_, ",,,,,,,,,,,,,,,,,,,,,,,");
        }
    }
    std::fprintf(trace_, "\n");
}

RaceHudInfo RaceSession::HudInfo() const
{
    using Role = net::Session::Role;
    using Banner = RaceHudInfo::Banner;
    RaceHudInfo h;
    h.raceClock = static_cast<float>(clock_);
    const Role role = net_.GetRole();
    if (role == Role::Client && net_.Rejected()) h.banner = Banner::JoinRefused;
    else if (role == Role::Client && localSlot_ < 0 && !offline_) h.banner = Banner::Connecting;
    else if (phase_ == net::kLobby)
    {
        h.banner = role == Role::Host ? Banner::WaitingForPlayers : Banner::WaitingForHost;
        h.playersIn = net_.PlayerCount();
        h.playersMax = std::min(net::kMaxPlayers, int(scene_->cars_.size()));
        h.autostart = opt_.autostart;
    }
    else if (clock_ < 0.0)
    {
        h.banner = Banner::Countdown;
        h.countdown = int(std::ceil(-clock_));
        h.countdownFrac = float(std::ceil(-clock_) + clock_);
    }
    else if (clock_ < 1.2 && !finished_)
    {
        h.banner = Banner::Go;
    }
    h.finished = finished_ && localSlot_ >= 0;
    h.timeOver = classicTimeOver_ && localSlot_ >= 0;
    h.finishPosition = finishPosition_;
    // Screamer 1's race (increment 5b): the end screen's time is its TOTAL, from the first crossing of the line.
    h.finishTime = s1ClocksOn_ ? s1Clocks_.FinishTotal() : finishTime_;
    h.hostLost = offline_ && WallNow() - hostLostAt_ < 6.0;
    h.controlsHint = role == Role::None && clock_ < 0.0 && !opt_.autopilot && !input_.HasScript();
    h.padConnected = input_.PadConnected();
    if (role != Role::None && (role == Role::Host || localSlot_ >= 0) && !offline_)
    {
        for (int k = 0; k < net::kMaxPlayers && size_t(k) < scene_->cars_.size(); ++k)
        {
            if (!net_.IsHumanSlot(k)) continue;
            RaceHudInfo::Player p;
            p.slot = k;
            p.you = k == localSlot_;
            p.host = k == 0 && role == Role::Client;
            p.pingMs = p.host ? int(net_.RttMs() + 0.5f) : int(net_.PingMs(k));
            h.players.push_back(p);
            if (!p.you && size_t(k) < scene_->carPositions_.size())
                h.tags.push_back({k, scene_->carPositions_[size_t(k)]});
        }
    }
    return h;
}

void RaceSession::BuildHud(OverlayFrame& out, const FontAtlas& font, UINT width, UINT height, bool startLights,
                           bool endBanners) const
{
    DrawRaceHud(out, font, HudInfo(), scene_->camera_, width, height, startLights, endBanners);
}

int RaceSession::RunHeadless(double seconds, CameraMode mode, [[maybe_unused]] const std::wstring& saveReplay)
{
    using Role = net::Session::Role;
    const bool realTime = net_.GetRole() != Role::None;
#ifdef TSE_S2_SETUP
    S1Replay recording;
    // Alternate inputs are confined to the isolated local capture command.
    const bool scriptedCapture = !saveReplay.empty() && input_.HasScript() && !opt_.autopilot;
    if (opt_.verifyS2Replay && (realTime || (!opt_.autopilot && !scriptedCapture) || scene_->surfaces_.game != 2 || !driver_))
    {
        LogError("Replay verification requires an offline S2 autopilot race or scripted capture");
        Shutdown();
        return 1;
    }
    if (opt_.verifyS2Replay)
    {
        if (localSlot_ != opt_.playerSlot || localSlot_ < 0 || size_t(localSlot_) >= scene_->CarCount() ||
            opt_.carModel < 0 || size_t(opt_.carModel) >= scene_->ModelCount() ||
            scene_->OriginalModel(size_t(localSlot_)) != size_t(opt_.carModel))
        {
            LogError("[s2-check] The player slot or assigned model differs from the requested grid.");
            Shutdown();
            return 1;
        }
        // A position trace identifies the driver slot, even when two different models follow the same path.
        LogInfo("[s2-check] player slot %d, assigned model %zu", localSlot_, scene_->OriginalModel(size_t(localSlot_)));
    }
#endif
    const int frames = static_cast<int>(seconds * 60.0);
    HANDLE timer = nullptr;
    if (realTime)
    {
        timer = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
        if (!timer) timer = CreateWaitableTimerExW(nullptr, nullptr, 0, TIMER_ALL_ACCESS);
    }
    LogInfo("[race] headless: %d frames of 1/60 s%s, no window, no GPU", frames, realTime ? " in real time" : "");
    LARGE_INTEGER c0, c1;
    QueryPerformanceCounter(&c0);
    const double start = WallNow();
    int exitCode = 0;
    for (int i = 0; i <= frames; ++i)
    {
        if (realTime)
        {
            const double wait = start + i / 60.0 - WallNow();
            if (wait > 0.0005 && timer)
            {
                LARGE_INTEGER due;
                due.QuadPart = -static_cast<LONGLONG>(wait * 1e7);
                SetWaitableTimer(timer, &due, 0, nullptr, nullptr, FALSE);
                WaitForSingleObject(timer, INFINITE);
            }
        }
        const double t = Advance(1.0 / 60.0, false);
        scene_->Update(t, mode);
        AfterSceneUpdate(mode, 1.0 / 60.0);
#ifdef TSE_S2_SETUP
        if (opt_.verifyS2Replay)
        {
            scene_->CaptureReplay(recording, clock_, t);
            if (!recording.Complete() || recording.Frames() != size_t(i + 1))
            {
                LogError("Incomplete recording at player frame %d", i);
                exitCode = 1;
                break;
            }
            if (finished_) break;
        }
#endif
        if (net_.GetRole() == Role::Client && net_.Rejected())
        {
            exitCode = 3;
            break;
        }
    }
    QueryPerformanceCounter(&c1);
    if (timer) CloseHandle(timer);
    LogInfo("[race] headless run took %.2f s", double(c1.QuadPart - c0.QuadPart) / double(freq_.QuadPart));
    if (net_.GetRole() == Role::Client && localSlot_ < 0 && !offline_) exitCode = 3; // never got in
    LogSummary();
#ifdef TSE_S2_SETUP
    if (opt_.verifyS2Replay)
    {
        const bool finished = !exitCode && finished_ && !recording.Empty() && recording.Complete() &&
                              recording.FirstClock() <= 0.0 && recording.LastClock() >= finishTime_;
        if (!finished)
        {
            LogInfo("[s2-check] replay %zu frames, %zu cars, 0 poses [FAIL]", recording.Frames(), recording.CarCount());
            exitCode = 1;
        }
        else if (!CheckS2Replay(*scene_, recording)) exitCode = 1;
        else if (!saveReplay.empty())
        {
            std::string error;
            s2replay::Recording reopened;
            const s2replay::Identity id{opt_.carModel, localSlot_, laps_, finishTime_};
            if (!s2replay::SaveNew(saveReplay, opt_.trackFile, id, recording, error) ||
                !s2replay::Open(saveReplay, opt_.trackFile, reopened, error) ||
                !s2replay::Same(recording, reopened.poses))
            {
                LogError("[s2-replay] %s", error.empty() ? "Recorded data differed after re-opening." : error.c_str());
                exitCode = 1;
            }
            else LogInfo("[s2-replay] saved and reopened %zu frames, first %.6f, final %.6f, all poses and events identical",
                         recording.Frames(), recording.FirstClock(), recording.LastClock());
        }
    }
#endif
    Shutdown();
    return exitCode;
}

#ifdef TSE_S2_SETUP
// An independently opened recording takes the full scene path. The in-memory finish check avoids
// counting a second draw in the measured race's suspension statistics.
bool RaceSession::CheckS2Replay(ScreamerScene& scene, const S1Replay& recording, const CameraMode* playback)
{
    bool ok = !recording.Empty() && recording.Complete() && scene.surfaces_.game == 2;
    size_t checked = 0;
    for (size_t i = 0; ok && i < recording.Frames(); ++i)
    {
        const auto& frame = recording.Frame(i);
        scene.ShowReplay(&recording, frame.clock);
        if (!scene.Replaying()) { ok = false; break; }
        if (playback) scene.Update(frame.sceneTime, *playback);
        else
        {
            scene.contacts_.clear();
            scene.ApplyReplay(frame.sceneTime);
        }
        for (size_t k = 0; k < recording.CarCount(); ++k)
        {
            const auto& pose = recording.Car(i, k);
            const auto& car = scene.cars_[k];
            const auto& spring = scene.susp_[k];
            auto same = [](const XMFLOAT3& a, const float (&b)[3]) {
                return a.x == b[0] && a.y == b[1] && a.z == b[2];
            };
            ok = same(car.pos, pose.pos) && same(car.fwd, pose.fwd) && same(car.up, pose.up) &&
                 same(car.right, pose.right) && car.steer == pose.steer && car.spinFront == pose.spinFront &&
                 car.spinRear == pose.spinRear && spring.heave == pose.heave &&
                 spring.pitch == pose.bodyPitch && spring.roll == pose.bodyRoll &&
                 std::equal(pose.wheelY, pose.wheelY + 4, spring.wheelY);
            if (!ok) break;
            ++checked;
        }
    }
    scene.ShowReplay(nullptr, 0.0);
    LogInfo("[s2-check] replay %zu frames, %zu cars, %zu poses [%s]", recording.Frames(),
            recording.CarCount(), checked, ok ? "PASS" : "FAIL");
    return ok;
}
#endif

void RaceSession::LogSummary() const
{
    using Role = net::Session::Role;
    const Role role = net_.GetRole();
    if (!driver_ || localSlot_ < 0)
    {
        LogInfo("[race] summary: no car driven (%s)", net_.Rejected() ? "join refused" : "never joined");
        return;
    }
    const DriveState& st = driver_->State();
    std::string laps;
    for (float t : lapTimes_)
    {
        char item[24];
        snprintf(item, sizeof(item), "%s%.2f", laps.empty() ? "" : " / ", t);
        laps += item;
    }
    float extL, extR;
    road_.Extent(st.s, extL, extR);
    const char* who = role == Role::Host ? "host" : (role == Role::Client ? (offline_ ? "client (offline)" : "client") : "player");
    LogInfo("[race] summary: %s P%d, race clock %.2f s, %d/%d laps (progress %.2f), timed laps %s, best %.2f s, %s, "
            "wall hits %u, resets %u, car contacts %u, on the road: %s (lateral %+.1f m, road -%.1f..+%.1f m), "
            "car centre to the nearest road edge %+.2f m at worst (- = inside, 0 = never moved)",
            who, localSlot_ + 1, clock_, lapsDone_, laps_, maxProgress_, laps.empty() ? "-" : laps.c_str(), bestLap_,
            finished_ ? "finished" : "not finished", st.wallHits, resets_, contacts_,
            (st.d >= -extL - 0.1f && st.d <= extR + 0.1f) ? "yes" : "NO", st.d, extL, extR,
            maxOutside_ < -1e8f ? 0.0f : maxOutside_);
    if (scene_->Knock().Count() > 0)
    {
        size_t down = 0;
        for (size_t i = 0; i < scene_->Knock().Count(); ++i)
            down += scene_->Knock().Get(i).state != KnockProps::Prop::State::Standing ? 1 : 0;
        LogInfo("[race] knock-over props: %u knocked over by the player, %zu of %zu down", propsKnocked_, down,
                scene_->Knock().Count());
    }
    if (finished_) LogInfo("[race] summary: finished in %.2f s, position %d", finishTime_, finishPosition_);
    if (ghostBest_)
        LogInfo("[race] ghost: best lap %s (%zu frames, %u draws), shown %llu frames, its centre at most %+.2f m past a "
                "road edge (- = inside), at most %.2f m off the line's height; record %s -> %s%s",
                FormatLapTime(ghostBest_->LapTime()).c_str(), ghostBest_->Frames(), ghostBest_->Draws(),
                static_cast<unsigned long long>(ghostFrames_), ghostFrames_ ? ghostMaxOff_ : 0.0f, ghostMaxDy_,
                FormatLapTime(previousRecord_).c_str(), FormatLapTime(bestLap_).c_str(), newRecord_ ? " (new record)" : "");
}
