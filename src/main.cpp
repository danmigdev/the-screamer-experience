// The Screamer Experience - GPU (Direct3D 12 + DLSS) engine for Screamer (1995), runs on the original game data.
// Renders a procedural test track until the original Screamer data can be loaded.

#include "Common.h"
#include "ContentPack.h"
#include "Installation.h"
#include "Device.h"
#include "LoadingScreen.h"
#include "WindowTiming.h"
#include "FrameStalls.h"
#include "Effects.h"
#include "EffectsRenderer.h"
#include "Renderer.h"
#include "ScreamerScene.h"
#include "RouteMap.h" // coast-to-coast course: CourseScene, route map and clock
#include "RouteSelect.h" // world routes: --route-set NAME / select
#include "RouteArt.h" // illustrated route maps (tools/route_art.py)
#include "StreamlineDlss.h"
#include "Music.h"
#include "TestScene.h"
#include "FrontEndDiag.h"
#include "FrontEndPack.h"
#include "HoleCheck.h"
#include "Overlay.h"
#include "Race.h"
#include "SplitScreen.h"
#include "DestructionMatch.h"
#include "DrivingChoice.h"
#include "VideoWriter.h"
#include "EnvironmentTools.h"
#include <filesystem>
#include "Frontend.h"   // front end: menus, settings, content index (docs/plans/*_frontend.md)
#include "MenuInput.h"
#include "MenuPointer.h"
#include "MenuView.h"
#include "Records.h"
#include "ProfileSession.h"
#include "S2Replay.h"
#include "S1Intro.h"     // the original S1 intro: timeline (S1-072 increment 1)
#include "S1Attract.h"   // the original S1 attract cameras (S1-072 increment 2)
#include "S1FrontView.h" // its logos and credits, the S1 main page, on the overlay
#include "S1Menu.h"      // the original S1 letter-cube menu: its model (S1-072 increment 3a)
#include "S1MenuScene.h" // ... and its scene kind on the engine
#include "S1SoundPlay.h" // the original S1 menu sounds (S1-072 increment 3b)
#include "S1RaceCars.h"  // the race cars of CAR SELECTION (S1-072 increment 4b)
#include "S1Select.h"    // the car row, LOADING and the race start (increment 4b)
#include "S1RaceEnd.h"   // the start lights, the end screen and PLAY AGAIN? (increment 5a)
#include "S1Replay.h"    // the replay and the kept replays (increment 6)
#include "S1Attack.h"    // SPECIAL MODES' TIME ATTACK: its ghost and its end (increment 7a)

#include <objbase.h>

#include <cstring>

#include <cwchar>
#include <exception>
#include <chrono>
#include <future>
#include <memory>
#include <stdexcept>

// Ask hybrid-graphics drivers for the discrete GPU.
extern "C" {
__declspec(dllexport) DWORD NvOptimusEnablement = 0x00000001;
__declspec(dllexport) int AmdPowerXpressRequestHighPerformance = 1;
}

namespace
{
struct Options
{
    UINT width = 1600;
    UINT height = 900;
    bool modeGiven = false;
    UpscaleMode mode = UpscaleMode::DLAA;
    int adapter = -1;
    bool debugLayer = false;
    bool verbose = false;
    bool vsync = true;
    int frames = 0; // 0 = run until the window is closed
    std::wstring screenshot;
    std::wstring holeCheck;    // --hole-check track | cars: magenta background, camera sweep, counts
    std::wstring holeCheckPng; // folder for the frames with holes
    bool holeCheckPngAll = false; // capture every flagged frame, including one-pixel defects
    float holeCheckStep = 20.0f;
    int holeCheckFrom = 0;      // first view
    int holeCheckCar = -1;      // selected car slot, including roof and underside views
    bool holeCheckBody = false; // isolate the body from intentional wheel clearance
    bool holeCheckHold = false; // stay on the first view (screenshots)
    bool holeCheckLook = false; // normal sky and fog, chase views only (before / after)
    CameraMode camera = CameraMode::Chase;
    DebugView view = DebugView::Color;
    // Realistic vegetation (VEG1 in the .scrm): --veg-classic draws the previous plants instead,
    // --no-grass leaves the grass out, --check-veg runs the headless checks (no window, no
    // device). The wind (--wind, V) is the Environment's (lighting / weather).
    bool vegClassic = false;
    bool noGrass = false;
    bool checkVeg = false;
    // feat/grass-far: A/B switches (far grass cards, grass-ground shading, tree impostors, the
    // time-based dithered fades) and --check-veg's camera path for tools/grass_far.py.
    bool noGrassFar = false, noGrassGround = false, noImpostors = false, noVegFades = false;
    std::wstring vegPath; // CSV: chase camera per 1/60 s (with --check-veg)
    bool paused = false;
    bool noStreamline = false;
    EnvironmentOptions env; // time of day, weather, look parameters (EnvironmentTools.h)
    bool flipJitter = false;
    bool nearestTexels = false;
    bool noDamage = false;    // car damage off (original meshes)
    bool damageTest = false;  // scripted impacts on the cars
    std::wstring damageDump;  // directory for deformed car meshes (PLY) and damage statistics
    bool noScorch = false;    // jet scorch off (damage on)
    bool scorchTest = false;  // the followed car held right behind the Bullet at full thrust
    double repairAt = -1.0;   // repair every car once at this time (s), as Backspace (tests)
    bool noEnvDamage = false;   // environment damage off (marks, bent walls, trampled grass)
    bool envDamageTest = false; // scripted wall scrape, rail and concrete impacts, a car over grass
    std::wstring envDamageDump; // directory for patch meshes (PLY), trample previews, report
    float grassRecover = 1200.0f; // s until flattened grass stands up again (0 = never)
    std::string envView;          // camera parked at an --env-damage-test site
    bool flipCars = false;
    bool noRaytracing = false;
    bool forceRaster = false;
    bool allowUmaDxr = false;
    bool noReflections = false;
    bool noGlass = false;
    float wetness = 0.0f; // rain 0..1 (test hook; the weather drives it): wet road reflections
    float rain = 0.0f;    // rain 0..1 on the car glass and the wipers (test hook; the weather drives it)
    std::wstring cockpit; // cockpit.bin (tools/cockpit3d.py); empty = <track>_cockpit.bin
    float interiorFov = 58.0f; // interior camera, vertical degrees
    float cockpitLod = 45.0f;  // other cars' cockpits and drivers drawn within this distance (m)
    std::wstring headlessDump; // CSV of the cockpit animation, no window or GPU (needs --frames)
    bool rainRamp = false;     // headless: rain 0 -> 1 over the run
    int follow = 0;        // car followed by the camera and the HUD
    bool carsOnly = false; // inspection: hide the track
    bool noHud = false;
    bool hudFlat = false; // original HUD without the slight 3D
    bool noHd = false;
    carFinish::Request finishMode = carFinish::Request::Automatic;
    bool crashTest = false; // scripted collisions on the start straight
    int crashSlot = -1;     // put --player-car in this scripted AI role
    double simOnly = 0.0;   // > 0: simulate this many seconds without window or GPU, then exit
    bool traceDisplayWheels = false;
    bool traceWheelSurfaces = false;
    std::wstring physicsTrace; // per-frame poses and contact measurements (src/PhysicsTrace.cpp)
    bool physicsLegacy = false; // the collision branch's first round (before / after comparisons)
    float orbitRadius = 0.0f, orbitHeight = 0.0f; // --orbit R H (0 = default)
    float cameraPitch = 0.0f; // --camera-pitch DEG: chase / orbit / trackside view raised (sky shots)
    std::vector<float> cameraFix; // --camera-fix EX,EY,EZ,TX,TY,TZ[,EX2,EY2,EZ2,SECONDS]
    std::wstring skyHd;       // --sky-hd FILE: HD sky panorama (default <track>_skyhd.png)
    double seconds = 0.0; // > 0: run in real time for this long, then exit
    bool fullscreen = false;
    bool split = false;
    HWND splitParent = nullptr;
    bool waitable = false; // measured: hurts windowed pacing on mixed-refresh multi-monitor setups
    bool coursePlayer = false; // directly drive the followed car in a streamed course
    std::wstring course;     // coast-to-coast course.txt (tools/route_builder.py)
    std::string route;       // course: the followed car's arms, e.g. LRRL
    uint32_t seed = 1;       // course: AI fork choices
    float clockScale = 1.0f; // course: > 1 = less time on the clock
    std::string routeSet;    // world routes: a route's name (its course.txt), or "select" (src/RouteSelect.*)
    std::wstring routeArt;   // course: route_art.txt (or its folder); default RouteArt::Find
    bool noRouteArt = false; // course: the vector route map of route_map.txt only
    std::wstring frameLog;   // CSV: frame, sim time, frame time (ms), for pacing analysis
    bool gpuValidation = false; // debug layer with GPU-based validation
    bool gpuTimings = false;
    bool gpuCountdownTimings = false;
    std::wstring record;  // .mp4 output (needs --frames)
    std::wstring ffmpeg; // ffmpeg.exe path; empty = search PATH
    MusicOptions music;  // --music original|off ... (src/Music.h)
    double startTime = 0.0;
    std::wstring track; // .scrm exported by tools/export_track.py; empty = procedural test scene
    // Contributed content packs (.scpk, tools/content/pack_build.py, src/ContentPack.*).
    std::wstring trackPack;
    std::vector<std::wstring> carPacks;
    bool packCarsOnly = false;
    std::wstring checkPack; // validate a pack headless (no window, no GPU) and exit
    std::wstring destruction, circuitRule;
    bool playoffs = false;
    RaceOptions race;   // player car, multiplayer (src/Race.h)
    bool effects = true;      // tyre smoke, skid marks, sparks (F12)
    bool effectsTest = false; // synthetic contact events (sparks) on the followed car
    EffectsQuality effectsQuality = EffectsQuality::High;
    std::wstring effectsDump; // directory for smoke flipbook previews
    WaterfallSettings waterfalls; // falling water, pool, mist (src/Waterfalls.h, shaders/Water.hlsli)
    bool noAnim = false;       // animated textures frozen on frame 0 (as before the flipbooks)
    bool originalAnim = false; // every animated texture as the original's flipbook, waterfalls included
    PostFxSettings postFx;    // motion blur, bloom, lens effects after DLSS (src/PostFx.h; K, J, U)
    // Front end (src/Frontend.*, src/MenuView.*, docs/plans/<date>_frontend.md). A start without a
    // race (no track, course or pack, nothing scripted) opens the menus; --menu forces them.
    bool menu = false;           // --menu
    bool testScene = false;      // --test-scene: the procedural test scene (what a bare start ran before)
    // Original S1 front-end assets (S1-072, src/FrontEndDiag.*): developer-only diagnostic of the locally
    // generated pack; --s1-front FILE names its manifest, else the content index's s1_frontend.
    bool s1FrontDiag = false;    // --s1-front-diag
    std::wstring s1Front;        // --s1-front FILE (frontend/S1_frontend.json)
    // The original S1 intro over the attract race of --track (S1-072 increment 1; the selector's SCREAMER
    // starts it): logos and credits from the pack, display fades, ESC / ENTER / SPACE / pad skip.
    bool s1Intro = false;          // --s1-intro
    std::wstring s1IntroPreview;   // --s1-intro-preview DIR: CPU previews of the intro and the S1 page, no window
    // The original attract cameras (S1-072 increment 2): the track's camera posts (<track>_cameras.json; default: the
    // content index's, else the file next to the track) and, with --sim-only, a headless log of every shot.
    std::wstring s1Cameras;        // --s1-cameras FILE
    std::wstring s1AttractLog;     // --s1-attract-log FILE (CSV, with --s1-intro --sim-only S)
    // The original letter-cube menu scene (S1-072 increment 3a): the S1 menu pages' session (the front end starts it);
    // alone, one page of it for screenshots (--s1-menu-page main|options, --s1-menu-line N: the chosen line).
    bool s1Menu = false;           // --s1-menu
    // How far the scene is drawn (m along the view axis; 0 = everything): Screamer 1's DETAIL LOW / MID (S1-072
    // increment 3b; the front end passes it for the S1 races started from the S1 pages).
    float viewDistance = 0.0f;     // --view-distance M
    int s1Detail = 2;              // moving scenery, including in attract and replay sessions
    // The session's sound (music and the S1 menu sounds) rendered with the frames into a WAV (--frames recordings:
    // the milestone videos' sound track), instead of the audio device.
    std::wstring audioCapture;     // --audio-capture FILE.wav
    bool enhancedAudio = false, noSpeech = false;
    std::string s1MenuPage = "main";
    int s1MenuLine = 0;
    // CAR SELECTION alone (--s1-menu --s1-menu-page car): the .scrm whose race cars it shows (S1-072 increment 4b).
    std::wstring s1Cars;           // --s1-cars FILE.scrm
    // Hidden developer inputs. Forced results use the normal championship save path.
    bool s1TestReverse = false;
    s1championship::TestResults championshipResults;
    bool s1UnlockAll = false;
    // Screamer 1's NORMAL GAME race after its LOADING picture (increment 4b; the front end passes it): the track's
    // layout (1..12), whose forward LOADnH stays up until the race is ready, fades out, then the race fades in.
    int s1RaceStart = 0;           // --s1-race-start N
    // PLAY AGAIN?'s YES (increment 5a): the same race again without its LOADING picture (black, then the fade-in).
    bool s1RaceAgain = false;      // --s1-race-again
    // The headless S1 race (--s1-race-start N --sim-only S): PLAY AGAIN?'s keys at session times ("T:KEY,...": pause up
    // down accept back) and a CSV of every frame.
    std::string s1RaceKeys;        // --s1-race-keys LIST
    std::wstring s1RaceLog;        // --s1-race-log FILE
    // Screamer 1's replay (increment 6): the race writes its replay to --s1-replay-out FILE (the front end passes the S1
    // profile's file); --s1-replay FILE plays a kept one (VIEW RECORDS; with --sim-only S headless, its checks);
    // --s1-pose-log FILE: every car's place and drawn body at every recorded frame (the tests' divergence check).
    std::wstring s1ReplayOut;      // --s1-replay-out FILE
    std::wstring s1Replay;         // --s1-replay FILE
    std::wstring s1PoseLog;        // --s1-pose-log FILE
    std::wstring s1SceneryLog;     // --s1-scenery-log FILE
    // Screamer 1's TIME ATTACK run (increment 7a; with --s1-race-start N): one lap, alone (--opponents 0 --grid-line S),
    // against the ghost of --s1-attack-ghost FILE (none: no ghost); a run that beats it (or runs without one) is kept in
    // --s1-attack-out FILE at the end screen's end; no replay; its end texts YOU MADE IT! / TRY AGAIN / TIME OVER.
    bool s1Attack = false;         // --s1-attack
    std::wstring s1AttackGhost;    // --s1-attack-ghost FILE
    std::wstring s1AttackOut;      // --s1-attack-out FILE
    std::wstring menuScript;     // --menu-script FILE: timed menu input (recordings of the menus)
    std::wstring menuTest;       // --menu-test FILE: scripted menu test, no window
    std::wstring menuPreview;    // --menu-preview DIR: CPU previews of every screen, no window
    std::wstring menuBackdrop;   // --menu-preview-backdrop FILE: the image behind the previews
    std::wstring settingsFile;   // --settings FILE (default %APPDATA%\TheScreamerExperience\settings.json)
    const FrontendSettings* profileSettings = nullptr; // owned by the explicit local session in wmain
    const s2replay::Request* s2Replay = nullptr;       // explicit developer replay operation only
    std::wstring contentIndex;   // --content-index FILE (default work\content_index.json, ...)
    std::wstring resultsPreview; // --results-preview FILE.png: --sim-only player race, results screen
    int opponents = -1;          // --opponents N: AI cars (cars = N + 1; -1 = every racing line)
    int playerCar = 0;           // --player-car N: the player's car model (index in the .scrm)
    float orbitSpeed = 0.45f;    // --orbit-speed W: orbit camera rad/s
    bool skyHdOff = false;       // --sky-hd off: no HD sky panorama (Classic)
};

// The window, Streamline and the device, kept across the front end's sessions (menu backdrop,
// races); a plain command-line run makes its own and closes it at the end.
struct Platform
{
    HWND hwnd = nullptr;
    StreamlineDlss dlss;
    Device device;
    bool ready = false;
    VideoWriter video;   // --record: one video over every session
    int frame = 0;       // frames rendered over every session (--frames)
    std::vector<float> audio; // --audio-capture: the sound of every session's frames (stereo, kMusicRate)
    double runStart = -1.0;
};

// The front end's side of a session: the menus over the backdrop, or the pause menu and the
// results over a race, and how the session ended.
struct SessionLink
{
    Frontend* fe = nullptr;
    const ContentIndex* index = nullptr;
    LoadingScreen loading;
    MenuInput input;
    bool backdrop = false;       // the menu session
    bool staticBackdrop = false; // ... over the static backdrop (no 3D)
    LaunchRequest launched;      // the race session's request
    destruction::Playoffs bracket;
    enum class End { None, Launch, Restart, PlayAgain, Menu, Quit, IntroDone } end = End::None;
    bool loaded = false;         // the session got as far as its window loop
    std::vector<MenuScriptLine> script; // --menu-script, timed over every session
    size_t scriptPos = 0;
    bool autopilot = false;      // the script asked the next race to drive itself
};

struct WindowState
{
    bool resized = false;
    WindowTiming timing;
    UINT width = 0;
    UINT height = 0;
    std::vector<UINT> keys;
};
WindowState g_window;
MenuRawInput g_menuRaw; // the front end's keys (with auto-repeat), characters and mouse

void PrintUsage()
{
    std::printf("%s", EnvironmentUsage()); // lighting / weather (EnvironmentTools.cpp)
    std::printf(
        "tse.exe [options]\n"
        "  --install-stage DIR     stage a reviewed local package; needs --local-content DIR, --originals DIR\n"
        "  --install-generated     validate and activate local content with this engine; requires --install-root,\n"
        "                          --local-content and --originals directories\n"
        "  --install-root DIR      explicit installation root (developer/maintenance commands)\n"
        "  --install-python        prepare the isolated Python runtime for local generation\n"
        "  --python-archives DIR   use local copies of the four pinned files with --install-python\n"
        "  --install-realesrgan    prepare the verified Upscayl backend and Standard 4x model\n"
        "  --realesrgan-files DIR  read the four pinned files locally with --install-realesrgan\n"
        "  --install-activate ID   validate and activate an already staged version\n"
        "  --install-music-cue FILE  remember an external CD image for this installation\n"
        "  --install-rollback      validate and return to the previous version; keep profiles\n"
        "  --install-check         verify the selected installed version without starting graphics\n"
        "  --install-status        report installation selection without starting graphics\n"
#ifdef TSE_S2_SETUP
        "  --install-s2-ui         open the local setup window, optionally prefill the same paths and tier\n"
        "  --install-s2            prepare a separate local S2 index with --install-root DIR --originals SOURCE\n"
        "                          [--s2-select ROOT] choose a listed relative installation inside SOURCE\n"
        "                          [--s2-tier cpu|offline-hd|gpu] [--local-content PREPARED]\n"
        "                          gpu requires offline HD PREPARED and --s2-gpu-overlay DIR\n"
        "  --install-s2-check      verify the staged S2 index and files under --install-root DIR\n"
        "  --install-s2-cancel     cancel preparation before publication under --install-root DIR\n"
        "  --install-s2-detach     deselect the local S2 index without erasing any files\n"
        "  --s2-replay-out NEW.s2rp --track FILE --sim-only N  finish with --autopilot or --input-script FILE\n"
        "  --s2-replay FILE.s2rp --track FILE  play local poses, or add --verify-s2-replay for a full headless check\n"
#endif
        "  --track FILE.scrm        original Screamer track exported by tools/export_track.py\n"
        "  --course FILE            coast-to-coast course.txt (tools/route_builder.py): legs, forks, clock\n"
        "  --course-player           drive the course car (optional --autopilot or --input-script FILE)\n"
        "  --route LRRL             course: arms the followed car takes (default: Left / Right keys, else seeded)\n"
        "  --seed N                 course: seed of the AI cars' fork choices\n"
        "  --clock-scale X          course: clock reference speed x X (> 1 = less time)\n"
        "  --route-set NAME         world route: usa, europe, asia, samerica, africa (work\\agent_routes\\routes.txt),\n"
        "                           or select: the selection screen (Left / Right, Enter)\n"
        "  --route-art PATH         course: illustrated map (route_art.txt or its folder; default\n"
        "                           work\\agent_routemaps\\<route>\\, tools/route_art.py); --no-route-art: vector map\n"
        "  --frame-log FILE.csv     write frame times to CSV and report stages for stalls over 100 ms\n"
        "  --gpu-timings            log GPU stages for the first four rendered frames per session\n"
        "  --gpu-countdown-timings  log GPU stages and fence links for 180 frames with --frame-log\n"
        "  --debug-layer, --gbv     D3D12 debug layer (messages printed to the console), --gbv with\n"
        "                           GPU-based validation\n"
        "  --nearest                nearest texels (original look) instead of bilinear\n"
        "  --hud-flat               original HUD without the slight 3D (tilt, bevel, shadow)\n"
        "  --width N --height N     window client size (default 1600x900)\n"
        "  --fullscreen             borderless fullscreen on the rendering GPU's monitor\n"
        "  --seconds N              run in real time for N seconds, then print frame pacing\n"
        "  --mode M                 off|dlaa|quality|balanced|performance|ultraperf (default dlaa if available)\n"
        "  --adapter N              adapter index in high-performance order (default: prefer NVIDIA)\n"
        "  --no-vsync               present without vsync\n"
        "  --camera chase|static|orbit|interior  camera mode (default chase; interior = driver's eye)\n"
        "  --view color|motion|depth|coverage  debug view\n"
        "  --paused                 start with animation paused\n"
        "  --time T                 start time in seconds\n"
        "  --veg-classic            previous 3D plants without grass (S2 always uses shader trees)\n"
        "  --no-grass               realistic trees without the grass blades (B toggles them)\n"
        "  --check-veg              headless vegetation checks and statistics along the race, then exit\n"
        "  --veg-path FILE.csv      with --check-veg: the chase camera every 1/60 s (tools/grass_far.py)\n"
        "  --no-grass-far           no grass cards in the far band (36-250 m at 3840 x 1600)\n"
        "  --no-grass-ground        no grass-ground shading\n"
        "  --no-impostors           far trees stay LOD1 meshes\n"
        "  --no-veg-fades           trees switch LODs as before (12 m band, fixed dither, no impostors); no temporal dither\n"
        "  --frames N               render N frames with a fixed 1/60 s step, then exit\n"
        "  --screenshot FILE.png    save the last frame (use with --frames)\n"
        "  --hole-check track|cars  see-through check: magenta background, no fog, camera sweep along\n"
        "                           racing line 0 (track) or car orbits (cars), holes counted per frame\n"
        "  --hole-check-png DIR     existing output folder; save up to 80 frames with >=20 hole pixels\n"
        "  --hole-check-png-all     with --hole-check-png: save every nonzero failure; counts unchanged\n"
        "  --hole-check-step M      track sweep step (default 20 m)\n"
        "  --hole-check-car N       with cars: 792 full-sphere views of slot N, including the underside\n"
        "  --hole-check-body        omit wheels to distinguish body holes from wheel clearance\n"
        "  --hole-check-from K      start at view K;  --hole-check-hold stay on it;  --hole-check-look\n"
        "                           normal sky and fog (before / after); a step < 5 m = chase drive-through\n"
        "  --record FILE.mp4        record every frame to H.264 via ffmpeg (use with --frames)\n"
        "  --ffmpeg PATH            ffmpeg.exe to use (default: search PATH)\n"
        "  --no-damage              no car damage (original car meshes); Backspace repairs all cars\n"
        "  --damage-test            scripted impacts: front, side, rear, heavy hits and a scrape on the\n"
        "                           followed car, one hit on every other car\n"
        "  --damage-dump DIR        write deformed car meshes (PLY) and damage statistics to DIR\n"
        "  --no-scorch              no jet scorch: the Bullet's exhaust does not char or smoke the cars behind it\n"
        "  --scorch-test            the Bullet ahead of the grid at full thrust, the followed car held right\n"
        "                           behind it for 7 s (paint charred, glass smoked; AI race only)\n"
        "  --repair-at T            repair every car once at T seconds, as Backspace (tests)\n"
        "  --no-env-damage          no environment damage (marks on walls, bent rails, chipped concrete,\n"
        "                           leaning fences, trampled grass, mud); Shift+Backspace restores the track\n"
        "  --env-damage-test        scripted: a hard hit into a guard rail, a scrape along a wall, a car\n"
        "                           across grass, hits into concrete and a fence or post (cars 0-4)\n"
        "  --env-damage-dump DIR    write wall patch meshes (PLY), trample map previews and a report to DIR\n"
        "  --grass-recover S        seconds until trampled grass stands up again (default 1200, 0 = never)\n"
        "  --env-view SITE          with --env-damage-test: camera parked at the rail|scrape|grass|concrete|\n"
        "                           fence|post|impact site, looking from the road (screenshots, videos)\n"
        "  --no-streamline          do not load Streamline (DLSS disabled)\n"
        "  --flip-jitter            negate the jitter passed to DLSS (convention check)\n"
        MUSIC_USAGE
        "  --debug                  enable the D3D12 debug layer\n"
        "  --verbose                verbose Streamline logging, contacts and lamps of the followed car\n"
        "  --crash-test             scripted collisions (rear-end, wall, T-bone, side swipe) at the start\n"
        "  --crash-test-slot N      swap --player-car into AI slot 0..6 (--crash-test --sim-only)\n"
        "  --sim-only S             simulate S seconds (1/60 s frames) without window or GPU, then exit\n"
        "                           (with --player / --host / --join: the race, in real time when networked)\n"
        "  --wheel-view-trace FILE  like --physics-trace with displayed wheel positions for clearance checks\n"
        "  --physics-trace FILE     write every frame's car poses and contact measurements to FILE\n"
#ifdef TSE_S2_SETUP
        "  --wheel-surface-trace    add FILE.surfaces.csv for headless S2 wheel observations\n"
#endif
        "  --physics-legacy         first-round collisions: rigid road plane, wheels fixed to the chassis\n"
        "  --orbit R H              orbit camera radius and height in metres (default 5.8 1.7)\n"
        "  --camera-pitch DEG       chase / orbit / trackside view raised by DEG (sky, moon, stars)\n"
        "  --camera-fix EX,EY,EZ,TX,TY,TZ[,EX2,EY2,EZ2,S]  fixed camera (track metres): eye, target; with\n"
        "                           EX2.. the eye moves there over S seconds (shots and videos of a place)\n"
        "  --no-car-finish          disable detailed materials on fitted HD cars\n"
        "  --car-finish             also preview them on compatible earlier HD shells\n"
        "  --sky-hd FILE.png        HD sky panorama (tools/sky_hd.py; default <track>_skyhd.png)\n"
        "Keys: Pause/Break shared settings in menus and menu-launched races.\n"
        "      F1 mode, F2 vsync, F3 debug view, F4 flip DLSS jitter sign, F5 jitter on/off,\n"
        "      F6 nearest/bilinear texels, F7 ray-traced shadows, F9 ray-traced reflections,\n"
        "      G glass look, C camera (chase, trackside, orbit, interior), P pause, Esc quit\n"
        "      Local S1 races use C to cycle views and M for radar. Esc pauses a live menu race.\n"
        "      Hold OEM 3 (grave on US keyboards) for the renderer shortcuts F1-F4 and music mute M.\n"
        "  --no-rt                  start with ray-traced shadows off\n"
        "  --allow-uma-dxr          allow supported ray tracing on a shared memory GPU (can be slow)\n"
        "  --force-raster           disable DXR throughout the session, including ray-tracing resource creation\n"
        "  --no-reflections         start with ray-traced reflections off (F9 toggles)\n"
        "  --no-glass               start without the glass look (G toggles): car windows and building\n"
        "                           panes show their texture under the plain reflection blend\n"
        "  --no-effects             start with tyre smoke, skid marks, sparks and the jet flame off\n"
        "                           (F12 toggles, Shift+F12 cycles the quality)\n"
        "  --effects-quality Q      low|medium|high (default high)\n"
        "  --effects-test           synthetic scrapes and impacts on the followed car (sparks)\n"
        "  --effects-dump DIR       write smoke flipbook previews to DIR\n"
        "  --no-waterfalls          the waterfalls as the original's first frame: no flowing water, pool or mist\n"
        "  --waterfall-flow S       flow speed of the falls and the pool (default 1)\n"
        "  --waterfall-foam S       aerated white water and foam (default 1)\n"
        "  --waterfall-ripple S     ripples and streak relief (default 1)\n"
        "  --waterfall-mist S       mist, spray and droplets at the foot of the falls (default 1; 0 = none)\n"
        "  --no-rainbow             no rainbow in the waterfall mist\n"
        "  --original-anim          step through the source texture frames and S1 scenery poses\n"
        "                           (waterfalls use their flipbook without the pool or mist)\n"
        "  --no-anim                animated textures (flags, banners, screens, the sea) frozen on frame 0\n"
        "  --wetness W              road wetness 0..1 (default 0 = dry): wet road reflections, water spray,\n"
        "                           mist and tyre tracks in the water instead of tyre smoke and rubber marks\n"
        "  --track-pack FILE.scpk   contributed track (replaces --track's track, or runs without game data)\n"
        "  --car-pack FILE.scpk     contributed car (repeatable; joins the original cars in the first slots)\n"
        "  --pack-cars-only         contributed cars in every slot\n"
        "  --check-pack FILE.scpk   validate a pack, simulate a race on the CPU (--seconds N), no window;\n"
        "                           a car pack races on --track FILE.scrm or --track-pack FILE.scpk\n"
        "  --rain R                 rain on the car glass at least R (0..1; the weather's rain drives the drops\n"
        "                           and the wipers: off / intermittent / normal / fast); not the road (--wetness)\n"
        "  --cockpit FILE           cockpits, drivers and wipers (tools/cockpit3d.py; default <track>_cockpit.bin)\n"
        "  --interior-fov DEG       interior camera vertical field of view (default 58: 74 horizontal at 4:3)\n"
        "  --cockpit-lod M          other cars show cockpit and driver within M metres (default 45; 0 = never)\n"
        "  --headless-dump FILE.csv run --frames N of the simulation without window or GPU and write the\n"
        "                           followed car's cockpit animation (steering, needles, wipers, head);\n"
        "                           --rain-ramp raises the rain from 0 to 1 over the run\n");
    std::printf("%s", RaceUsage());
    std::printf("%s", PostFxUsage());
    std::printf(
        "Front end (menus; docs/plans/*_frontend.md):\n"
        "  (no race given)          tse.exe alone opens the start menu (a race, a course, a pack or a\n"
        "                           scripted run on the command line skips it, as before)\n"
        "  --menu                   open the menus even with other options (--frames / --record: a recording)\n"
        "  --test-scene             the procedural test scene (what a start without options ran before)\n"
        "  --s1-front-diag          developer diagnostic: the original S1 front-end assets of the content on the GPU\n"
        "  --s1-front FILE          the front-end pack manifest (default: the content index's s1_frontend)\n"
        "  --s1-intro               the original S1 intro over the AI race of --track (logos, credits, fades, skip)\n"
        "  --s1-intro-preview DIR   headless: CPU previews of the S1 intro and main page at 4:3 .. 21:9 (--height)\n"
        "  --s1-menu                the original S1 letter-cube menu scene (the front end's S1 pages); alone: one page\n"
        "  --s1-menu-page P         with --s1-menu alone: main | options | name | track | car | loading | records (default\n"
        "                           main); --s1-menu-line N: the chosen line (car: the car's entry; loading, records: the track)\n"
        "  --s1-cars FILE           with --s1-menu-page car: the .scrm whose race cars the car row shows\n"
        "  --s1-race-start N        the S1 NORMAL GAME race's start: track N's LOADING picture, then the race fades in;\n"
        "                           its start lights, end screen, end camera (the track's replay posts) and PLAY AGAIN?\n"
        "                           (with --sim-only S: headless, its checks; --s1-race-keys \"T:KEY,...\" PLAY AGAIN?'s\n"
        "                           keys pause up down accept back at session times, --s1-race-log FILE a CSV per frame)\n"
        "  --s1-race-again          with --s1-race-start: PLAY AGAIN?'s YES, the same race without the LOADING picture\n"
        "  --s1-replay-out FILE     with --s1-race-start: where the race's replay is written (after a finished race the\n"
        "                           replay follows the end screen: the whole race on the replay posts, the blinking R)\n"
        "  --s1-replay FILE         a kept S1 replay (VIEW RECORDS): with --track, --opponents, --player-slot, --player-car\n"
        "                           and --s1-race-start N as the race had them (with --sim-only S: headless, its checks)\n"
        "  --s1-pose-log FILE       with the S1 race or replay headless: every car's place and drawn body per frame (CSV)\n"
        "  --s1-carnage | --s1-slalom  solo S1 object challenge on a track with special checkpoint times\n"
        "  --s1-attack              with --s1-race-start: the S1 TIME ATTACK run (one lap, alone: --opponents 0, --grid-line)\n"
        "  --s1-attack-ghost FILE   its ghost (the kept run it races against); --s1-attack-out FILE where a run that beats it\n"
        "                           is kept at the end screen's end (then PLAY AGAIN?, no replay)\n"
        "  --player-slot N          a single-player race: the player's grid slot (default 0, the pole)\n"
        "  --view-distance M        draw the scene to M metres along the view axis (S1 DETAIL LOW / MID; 0 = all)\n"
        "  --s1-scenery-log FILE    S1 race, replay or attract animation and draw eligibility per frame (CSV)\n"
        "  --s1-detail N            moving scenery detail (0 low, 1 mid, 2 high)\n"
        "  --enhanced-audio         optional layered car sounds in S1 and Destruction\n"
        "  --no-speech              silence the S1 commentator for this session\n"
        "  --audio-capture FILE     with --frames: the session's music and S1 effects into a WAV, frame by frame\n"
        "  --s1-cameras FILE        the track's original camera posts for the intro's attract cameras (default: the\n"
        "                           content index's, else <track>_cameras.json next to the track)\n"
        "  --s1-attract-log FILE    with --s1-intro --sim-only S: headless attract cameras, every shot to a CSV, checks\n"
        "  --menu-script FILE       timed menu input: 'seconds action', actions up down left right accept back\n"
        "                           pause prev next erase, type TEXT, autopilot (the next race drives itself)\n"
        "  --settings FILE          settings file (default %%APPDATA%%\\TheScreamerExperience\\settings.json)\n"
        "  --profile-root DIR --profile-slot N --profile-game s1|s2 --content-index FILE\n"
        "    --profile-track ID --profile-car ID   local choices for this indexed entry, no records or awards\n"
        "    --profile-show | --profile-recover | --player | --autopilot [--sim-only SECONDS]\n"
        "    --profile-set [--profile-key ACTION=KEY] [--profile-pad ACTION=BUTTON]\n"
        "      [--profile-camera chase|static|orbit|interior] [--profile-vsync on|off] [--profile-fullscreen on|off]\n"
        "  --content-index FILE     content index (tools/content_index.py; default work\\content_index.json, then\n"
        "                           work\\agent_frontend\\content_index.json)\n"
        "  --menu-test FILE         headless: run a scripted menu test (tests\\menu\\*.txt), no window or GPU\n"
        "  --menu-preview DIR       headless: CPU previews of every menu screen at --width x --height\n"
        "  --menu-preview-backdrop FILE  the image behind the previews (e.g. a GPU screenshot)\n"
        "  --results-preview FILE   with --sim-only and a player race: the results screen as a CPU preview\n"
        "  --destruction stadium|docks|bowl    last car standing with the installed cars from --track\n"
        "  --destruction cross|merge          combat circuit, with --circuit-rule penalty|qualify\n"
        "  --playoffs              head-to-head arena bracket (menu or --sim-only)\n"
        "  --opponents N            AI cars on the grid (default: one per racing line, up to 9)\n"
        "  --player-car N           the player's car: model N of the track (the car slots 0 and N swap models)\n"
        "  --orbit-speed W          orbit camera speed in rad/s (default 0.45)\n"
        "  --sky-hd off             no HD sky panorama (Classic look)\n");
}

bool ParseArgs(int argc, wchar_t** argv, Options& o)
{
    for (int i = 1; i < argc; ++i)
    {
        std::wstring a = argv[i];
        auto next = [&](std::wstring& out) {
            if (i + 1 >= argc) return false;
            out = argv[++i];
            return true;
        };
        std::wstring v;
        std::string envError;
        if (a == L"--car-finish" || a == L"--no-car-finish")
        {
            o.finishMode = a == L"--car-finish" ? carFinish::Request::Preview : carFinish::Request::Disabled;
            continue;
        }
        if (a == L"--destruction" && next(v)) { o.destruction = v; continue; }
        if (a == L"--playoffs") { o.playoffs = true; continue; }
        if (a == L"--circuit-rule" && next(v)) { o.circuitRule = v; continue; }
#ifdef TSE_S2_SETUP
        if (a == L"--wheel-surface-trace") { o.traceWheelSurfaces = true; continue; }
#endif
        // The S1 front end's options (S1-072), outside the chain below (the compiler's nesting limit).
        if (a == L"--s1-intro")
        {
            o.s1Intro = true;
            continue;
        }
        if (a == L"--s1-intro-preview" && next(v))
        {
            o.s1IntroPreview = v;
            continue;
        }
        if (a == L"--s1-cameras" && next(v))
        {
            o.s1Cameras = v;
            continue;
        }
        if (a == L"--s1-attract-log" && next(v))
        {
            o.s1AttractLog = v;
            continue;
        }
        if (a == L"--s1-menu")
        {
            o.s1Menu = true;
            continue;
        }
        if (a == L"--s1-menu-page" && next(v))
        {
            o.s1MenuPage = WideToUtf8(v);
            continue;
        }
        if (a == L"--s1-menu-line" && next(v))
        {
            o.s1MenuLine = _wtoi(v.c_str());
            continue;
        }
        if (a == L"--s1-cars" && next(v))
        {
            o.s1Cars = v;
            continue;
        }
        if (a == L"--s1-test-reverse")
        {
            o.s1TestReverse = true;
            continue;
        }
        if (a == L"--s1-championship-results")
        {
            if (!next(v) || !o.championshipResults.Parse(v)) return false;
            continue;
        }
        if (a == L"--s1-unlock-all")
        {
            o.s1UnlockAll = true;
            continue;
        }
        if (a == L"--s1-race-start" && next(v))
        {
            o.s1RaceStart = _wtoi(v.c_str());
            if (o.s1RaceStart < 1 || o.s1RaceStart > S1Profile::kLayouts) return false;
            continue;
        }
        if (a == L"--s1-race-again")
        {
            o.s1RaceAgain = true;
            continue;
        }
        if (a == L"--s1-race-keys" && next(v))
        {
            o.s1RaceKeys = WideToUtf8(v);
            continue;
        }
        if (a == L"--s1-race-log" && next(v))
        {
            o.s1RaceLog = v;
            continue;
        }
        if (a == L"--s1-replay-out" && next(v))
        {
            o.s1ReplayOut = v;
            continue;
        }
        if (a == L"--s1-replay" && next(v))
        {
            o.s1Replay = v;
            continue;
        }
        if (a == L"--s1-scenery-log" && next(v))
        {
            o.s1SceneryLog = v;
            continue;
        }
        if (a == L"--s1-pose-log" && next(v))
        {
            o.s1PoseLog = v;
            continue;
        }
        if (a == L"--s1-carnage" || a == L"--s1-slalom")
        {
            if (o.race.challenge != S1Challenge::None) return false;
            o.race.challenge = a == L"--s1-carnage" ? S1Challenge::Carnage : S1Challenge::Slalom;
            continue;
        }
        if (a == L"--s1-attack")
        {
            o.s1Attack = true;
            continue;
        }
        if (a == L"--s1-attack-ghost" && next(v))
        {
            o.s1AttackGhost = v;
            continue;
        }
        if (a == L"--s1-attack-out" && next(v))
        {
            o.s1AttackOut = v;
            continue;
        }
        if (a == L"--crash-test-slot" && next(v))
        {
            if (v.size() != 1 || v[0] < L'0' || v[0] > L'6') return false;
            o.crashSlot = int(v[0] - L'0');
            continue;
        }
        if (a == L"--player-slot" && next(v))
        {
            o.race.playerSlot = std::clamp(_wtoi(v.c_str()), 0, 15);
            continue;
        }
        if (a == L"--s1-detail" && next(v))
        {
            if (v != L"0" && v != L"1" && v != L"2") return false;
            o.s1Detail = int(v[0] - L'0');
            continue;
        }
        if (a == L"--view-distance" && next(v))
        {
            o.viewDistance = std::max(0.0f, float(_wtof(v.c_str())));
            continue;
        }
        if (a == L"--enhanced-audio") { o.enhancedAudio = true; continue; }
        if (a == L"--no-speech") { o.noSpeech = true; continue; }
        if (a == L"--audio-capture" && next(v))
        {
            o.audioCapture = v;
            continue;
        }
        if (a == L"--gpu-timings") { o.gpuTimings = true; continue; }
        if (a == L"--gpu-countdown-timings") { o.gpuTimings = o.gpuCountdownTimings = true; continue; }
        if (a == L"--help" || a == L"-h") { PrintUsage(); return false; }
        if (a == L"--split-screen") { o.split = true; continue; }
        else if (a == L"--split-view" && next(v))
        {
            o.splitParent = reinterpret_cast<HWND>(_wcstoui64(v.c_str(), nullptr, 10));
            if (!next(v) || !o.splitParent || (v != L"1" && v != L"2")) return false;
            o.race.splitSeat = _wtoi(v.c_str());
            continue;
        }
        if (a == L"--width" && next(v)) o.width = static_cast<UINT>(_wtoi(v.c_str()));
        else if (a == L"--height" && next(v)) o.height = static_cast<UINT>(_wtoi(v.c_str()));
        else if (ParseEnvironmentOption(argc, argv, i, o.env, envError))
        {
            if (!envError.empty()) { LogError("%s", envError.c_str()); return false; }
        }
        else if (a == L"--mode" && next(v))
        {
            if (!ParseUpscaleMode(WideToUtf8(v), o.mode)) { LogError("Unknown mode %s", WideToUtf8(v).c_str()); return false; }
            o.modeGiven = true;
        }
        else if (a == L"--adapter" && next(v)) o.adapter = _wtoi(v.c_str());
        else if (a == L"--hole-check" && next(v) && (v == L"track" || v == L"cars")) o.holeCheck = v;
        else if (a == L"--hole-check-png" && next(v)) o.holeCheckPng = v;
        else if (a == L"--hole-check-png-all") o.holeCheckPngAll = true;
        else if (a == L"--hole-check-step" && next(v)) o.holeCheckStep = static_cast<float>(_wtof(v.c_str()));
        else if (a == L"--hole-check-from" && next(v)) o.holeCheckFrom = std::max(0, _wtoi(v.c_str()));
        else if (a == L"--hole-check-car" && next(v)) o.holeCheckCar = std::max(0, _wtoi(v.c_str()));
        else if (a == L"--hole-check-hold") o.holeCheckHold = true;
        else if (a == L"--hole-check-body") o.holeCheckBody = true;
        else if (a == L"--hole-check-look") o.holeCheckLook = true;
        else if (a == L"--no-vsync") o.vsync = false;
        else if (a == L"--camera" && next(v))
            o.camera = v == L"static" ? CameraMode::Static
                       : v == L"orbit"    ? CameraMode::Orbit
                       : v == L"interior" ? CameraMode::Interior
                                          : CameraMode::Chase;
        else if (a == L"--view" && next(v))
            o.view = v == L"motion" ? DebugView::MotionVectors : v == L"depth" ? DebugView::Depth
                     : v == L"coverage" ? DebugView::Coverage : DebugView::Color;
        else if (a == L"--paused") o.paused = true;
        else if (a == L"--time" && next(v)) o.startTime = _wtof(v.c_str());
        else if (a == L"--frames" && next(v)) o.frames = _wtoi(v.c_str());
        else if (a == L"--veg-classic") o.vegClassic = true;
        else if (a == L"--no-grass") o.noGrass = true;
        else if (a == L"--check-veg") o.checkVeg = true;
        else if (a == L"--veg-path" && next(v)) o.vegPath = v;
        else if (a == L"--no-grass-far") o.noGrassFar = true;
        else if (a == L"--no-grass-ground") o.noGrassGround = true;
        else if (a == L"--no-impostors") o.noImpostors = true;
        else if (a == L"--no-veg-fades") o.noVegFades = true;
        else if (a == L"--screenshot" && next(v)) o.screenshot = v;
        else if (a == L"--no-streamline") o.noStreamline = true;
        else if (a == L"--flip-jitter") o.flipJitter = true;
        else if (a == L"--track" && next(v)) o.track = v;
        else if (a == L"--nearest") o.nearestTexels = true;
        else if (a == L"--flip-cars") o.flipCars = true;
        else if (a == L"--no-damage") o.noDamage = true;
        else if (a == L"--damage-test") o.damageTest = true;
        else if (a == L"--damage-dump" && next(v)) o.damageDump = v;
        else if (a == L"--no-scorch") o.noScorch = true;
        else if (a == L"--scorch-test") o.scorchTest = true;
        else if (a == L"--repair-at" && next(v)) o.repairAt = _wtof(v.c_str());
        else if (a == L"--no-env-damage") o.noEnvDamage = true;
        else if (a == L"--env-damage-test") o.envDamageTest = true;
        else if (a == L"--env-damage-dump" && next(v)) o.envDamageDump = v;
        else if (a == L"--env-view" && next(v)) o.envView = WideToUtf8(v);
        else if (a == L"--grass-recover" && next(v)) o.grassRecover = std::max(0.0f, static_cast<float>(_wtof(v.c_str())));
        else if (a == L"--follow" && next(v)) o.follow = _wtoi(v.c_str());
        else if (a == L"--cars-only") o.carsOnly = true;
        else if (a == L"--no-hud") o.noHud = true;
        else if (a == L"--hud-flat") o.hudFlat = true;
        else if (a == L"--no-hd") o.noHd = true;
        else if (a == L"--crash-test") o.crashTest = true;
        else if (a == L"--sim-only" && next(v)) o.simOnly = _wtof(v.c_str());
        else if ((a == L"--physics-trace" || a == L"--wheel-view-trace") && next(v))
        {
            if (!o.physicsTrace.empty()) return false;
            o.physicsTrace = v;
            o.traceDisplayWheels = a == L"--wheel-view-trace";
        }
        else if (a == L"--physics-legacy") o.physicsLegacy = true;
        else if (a == L"--orbit" && i + 2 < argc)
        {
            o.orbitRadius = static_cast<float>(_wtof(argv[++i]));
            o.orbitHeight = static_cast<float>(_wtof(argv[++i]));
        }
        else if (a == L"--camera-pitch" && next(v)) o.cameraPitch = static_cast<float>(_wtof(v.c_str()));
        else if (a == L"--sky-hd" && next(v))
        {
            o.skyHdOff = v == L"off" || v == L"none";
            if (!o.skyHdOff) o.skyHd = v;
        }
        else if (a == L"--menu") o.menu = true;
        else if (a == L"--test-scene") o.testScene = true;
        else if (a == L"--s1-front-diag") o.s1FrontDiag = true;
        else if (a == L"--s1-front" && next(v)) o.s1Front = v;
        else if (a == L"--menu-script" && next(v)) o.menuScript = v;
        else if (a == L"--menu-test" && next(v)) o.menuTest = v;
        else if (a == L"--menu-preview" && next(v)) o.menuPreview = v;
        else if (a == L"--menu-preview-backdrop" && next(v)) o.menuBackdrop = v;
        else if (a == L"--settings" && next(v)) o.settingsFile = v;
        else if (a == L"--content-index" && next(v)) o.contentIndex = v;
        else if (a == L"--results-preview" && next(v)) o.resultsPreview = v;
        else if (a == L"--opponents" && next(v)) o.opponents = std::clamp(_wtoi(v.c_str()), 0, 9);
        else if (a == L"--player-car" && next(v)) o.playerCar = std::clamp(_wtoi(v.c_str()), 0, 15);
        else if (a == L"--orbit-speed" && next(v)) o.orbitSpeed = static_cast<float>(_wtof(v.c_str()));
        else if (a == L"--camera-fix" && next(v))
        {
            o.cameraFix.clear();
            size_t p = 0;
            while (p <= v.size())
            {
                const size_t q = std::min(v.find(L',', p), v.size());
                o.cameraFix.push_back(static_cast<float>(_wtof(v.substr(p, q - p).c_str())));
                p = q + 1;
            }
            if (o.cameraFix.size() != 6 && o.cameraFix.size() != 10)
            {
                std::printf("--camera-fix needs 6 or 10 numbers\n");
                return false;
            }
        }
        else if (a == L"--no-rt") o.noRaytracing = true;
        else if (a == L"--allow-uma-dxr") o.allowUmaDxr = true;
        else if (a == L"--force-raster") o.forceRaster = true;
        else if (a == L"--no-reflections") o.noReflections = true;
        else if (a == L"--no-glass") o.noGlass = true;
        else if (a == L"--no-effects") o.effects = false;
        else if (a == L"--effects-test") o.effectsTest = true;
        else if (a == L"--effects-dump" && next(v)) o.effectsDump = v;
        else if (a == L"--no-waterfalls") o.waterfalls.enabled = false;
        else if (a == L"--waterfall-flow" && next(v)) o.waterfalls.flow = std::clamp(static_cast<float>(_wtof(v.c_str())), 0.0f, 4.0f);
        else if (a == L"--waterfall-foam" && next(v)) o.waterfalls.foam = std::clamp(static_cast<float>(_wtof(v.c_str())), 0.0f, 3.0f);
        else if (a == L"--waterfall-ripple" && next(v)) o.waterfalls.ripple = std::clamp(static_cast<float>(_wtof(v.c_str())), 0.0f, 4.0f);
        else if (a == L"--waterfall-mist" && next(v)) o.waterfalls.mist = std::clamp(static_cast<float>(_wtof(v.c_str())), 0.0f, 4.0f);
        else if (a == L"--no-rainbow") o.waterfalls.rainbow = false;
        else if (a == L"--no-anim") o.noAnim = true;
        else if (a == L"--original-anim")
        {
            o.originalAnim = true;
            o.waterfalls.enabled = false;
        }
        else if (a == L"--effects-quality" && next(v))
            o.effectsQuality = v == L"low" ? EffectsQuality::Low
                                           : (v == L"medium" ? EffectsQuality::Medium : EffectsQuality::High);
        else if (a == L"--wetness" && next(v)) o.wetness = std::clamp(static_cast<float>(_wtof(v.c_str())), 0.0f, 1.0f);
        else if (a == L"--rain" && next(v)) o.rain = std::clamp(static_cast<float>(_wtof(v.c_str())), 0.0f, 1.0f);
        else if (a == L"--cockpit" && next(v)) o.cockpit = v;
        else if (a == L"--interior-fov" && next(v)) o.interiorFov = std::clamp(static_cast<float>(_wtof(v.c_str())), 20.0f, 120.0f);
        else if (a == L"--cockpit-lod" && next(v)) o.cockpitLod = std::max(0.0f, static_cast<float>(_wtof(v.c_str())));
        else if (a == L"--headless-dump" && next(v)) o.headlessDump = v;
        else if (a == L"--rain-ramp") o.rainRamp = true;
        else if (a == L"--record" && next(v)) o.record = v;
        else if (a == L"--seconds" && next(v)) o.seconds = _wtof(v.c_str());
        else if (ParseMusicArg(argc, argv, i, o.music)) {}
        else if (a == L"--fullscreen") o.fullscreen = true;
        else if (a == L"--waitable") o.waitable = true;
        else if (a == L"--course" && next(v)) o.course = v;
        else if (a == L"--course-player") o.coursePlayer = true;
        else if (a == L"--route" && next(v)) o.route = WideToUtf8(v);
        else if (a == L"--seed" && next(v)) o.seed = static_cast<uint32_t>(_wtoi(v.c_str()));
        else if (a == L"--clock-scale" && next(v)) o.clockScale = static_cast<float>(_wtof(v.c_str()));
        else if (a == L"--route-set" && next(v)) o.routeSet = WideToUtf8(v);
        else if (a == L"--route-art" && next(v)) o.routeArt = v;
        else if (a == L"--no-route-art") o.noRouteArt = true;
        else if (a == L"--frame-log" && next(v)) o.frameLog = v;
        else if (a == L"--debug-layer") o.debugLayer = true;
        else if (a == L"--gbv") o.debugLayer = o.gpuValidation = true;
        else if (a == L"--ffmpeg" && next(v)) o.ffmpeg = v;
        else if (a == L"--debug") o.debugLayer = true;
        else if (a == L"--verbose") o.verbose = true;
        else if (a == L"--track-pack" && next(v)) o.trackPack = v;
        else if (a == L"--car-pack" && next(v)) o.carPacks.push_back(v);
        else if (a == L"--pack-cars-only") o.packCarsOnly = true;
        else if (a == L"--check-pack" && next(v)) o.checkPack = v;
        else if (ParseRaceArg(argc, argv, i, o.race)) {}
        else if (ParsePostFxArg(argc, argv, i, o.postFx)) {}
        else
        {
            LogError("Unknown or incomplete argument: %s", WideToUtf8(a).c_str());
            PrintUsage();
            return false;
        }
    }
    const bool circuit = o.destruction == L"cross" || o.destruction == L"merge";
    if (circuit ? (o.circuitRule != L"penalty" && o.circuitRule != L"qualify") || o.playoffs
                : !o.circuitRule.empty() || (o.playoffs && o.destruction.empty()))
    {
        LogError("Combat circuits require --circuit-rule penalty|qualify. Playoffs require an arena.");
        return false;
    }
    if (!o.destruction.empty() &&
        ((!circuit && o.destruction != L"stadium" && o.destruction != L"docks" && o.destruction != L"bowl") ||
         o.track.empty() || o.opponents == 0 || !o.race.host.empty() || !o.race.join.empty() ||
         o.race.timeTrial || !o.race.testDriver.empty() ||
         o.s1Intro || o.s1RaceStart || !o.s1Replay.empty() || !o.course.empty() || !o.routeSet.empty() ||
         o.crashTest || o.noDamage || o.damageTest || o.repairAt >= 0 || o.envDamageTest || !o.headlessDump.empty()))
    {
        LogError("--destruction needs a venue, --track, damage and at least one opponent, without a standard race");
        return false;
    }
    if (o.race.timeTrial && o.opponents < 0) o.opponents = 0; // a time trial is run alone
    if (o.crashSlot >= 0 && (!o.crashTest || !(o.simOnly > 0) || o.track.empty() || o.race.Enabled() ||
                             o.s1Intro || !o.s1Replay.empty() || o.race.challenge != S1Challenge::None ||
                             !o.trackPack.empty() || !o.carPacks.empty() || !o.course.empty() || !o.routeSet.empty()))
    {
        LogError("--crash-test-slot needs a headless AI run with --track, --sim-only and --crash-test");
        return false;
    }
    if (!o.holeCheck.empty() && o.track.empty()) { LogError("--hole-check needs --track"); return false; }
    if (o.width < 64 || o.height < 64) { LogError("Window size too small"); return false; }
    if (o.gpuCountdownTimings && o.frameLog.empty()) { LogError("--gpu-countdown-timings needs --frame-log"); return false; }
    o.env.wetness = o.wetness; // --wetness: the Environment's road is at least this wet (film, spray, driving)
    if (!o.record.empty() && o.frames <= 0) { LogError("--record needs --frames N"); return false; }
    if (!o.carPacks.empty() && o.track.empty() && o.trackPack.empty() && o.checkPack.empty())
    {
        LogError("--car-pack needs a track: --track FILE.scrm or --track-pack FILE.scpk");
        return false;
    }
    if (!o.headlessDump.empty() && (o.frames <= 0 || o.track.empty()))
    {
        LogError("--headless-dump needs --track and --frames N");
        return false;
    }
    const bool standalone = o.split || !o.race.host.empty() || !o.race.join.empty() || !o.destruction.empty();
    if (o.traceWheelSurfaces && (o.physicsTrace.empty() || o.traceDisplayWheels || o.physicsLegacy ||
        !(o.simOnly > 0) || !std::isfinite(o.simOnly) || o.track.empty() || !o.course.empty() ||
        !o.routeSet.empty() || !o.trackPack.empty() || !o.carPacks.empty() || standalone || o.s1Intro ||
        !o.s1Replay.empty() || !o.headlessDump.empty() || !o.holeCheck.empty()))
    {
        LogError("--wheel-surface-trace needs a local S2 --track, --sim-only and --physics-trace FILE");
        return false;
    }
    if (standalone && !o.track.empty() && !StandaloneTrackAllowed(o.track))
    {
        LogError("Standalone modes require a readable track roster without Screamer 2 cars");
        return false;
    }
    return true;
}

LRESULT CALLBACK WndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg)
    {
    case WM_SIZE:
        g_window.width = LOWORD(lp);
        g_window.height = HIWORD(lp);
        g_window.timing.OnSize(wp == SIZE_MINIMIZED);
        g_window.resized = true;
        return 0;
    case WM_KEYDOWN:
        if ((lp & (1 << 30)) == 0) g_window.keys.push_back(static_cast<UINT>(wp)); // ignore auto-repeat
        if (wp == VK_CONTROL) g_menuRaw.keys.push_back(lp & (1 << 24) ? VK_RCONTROL : VK_LCONTROL);
        else if (wp == VK_SHIFT) g_menuRaw.keys.push_back(MapVirtualKeyW((lp >> 16) & 255, MAPVK_VSC_TO_VK_EX));
        else g_menuRaw.keys.push_back(static_cast<UINT>(wp));
        g_menuRaw.repeats.push_back((lp & (1 << 30)) ? 1 : 0);                      // (the S1 car row ignores it)
        return 0;
    case WM_CHAR:
        g_menuRaw.chars.push_back({static_cast<wchar_t>(wp), (lp & (1 << 30)) != 0});
        return 0;
    case WM_MOUSEMOVE:
        // Windows also sends a move when the cursor has not moved (e.g. on resize).
        if (g_menuRaw.mouseX != float(short(LOWORD(lp))) || g_menuRaw.mouseY != float(short(HIWORD(lp))))
            g_menuRaw.moved = true;
        g_menuRaw.mouseX = float(short(LOWORD(lp)));
        g_menuRaw.mouseY = float(short(HIWORD(lp)));
        return 0;
    case WM_LBUTTONDOWN:
        // Use the coordinates of the press, even if a move follows before Poll.
        if (!g_menuRaw.clicks)
        {
            g_menuRaw.clickX = g_menuRaw.mouseX = float(short(LOWORD(lp)));
            g_menuRaw.clickY = g_menuRaw.mouseY = float(short(HIWORD(lp)));
        }
        ++g_menuRaw.clicks;
        return 0;
    case WM_RBUTTONDOWN: ++g_menuRaw.rightClicks; return 0;
    case WM_MOUSEWHEEL: g_menuRaw.wheel += GET_WHEEL_DELTA_WPARAM(wp) / WHEEL_DELTA; return 0;
    case WM_SYSKEYUP:
        if (wp == VK_MENU) return 0; // shifting up must not activate a window menu
        return DefWindowProcW(hwnd, msg, wp, lp);
    case WM_SYSKEYDOWN:
        if (wp == VK_MENU)
        {
            g_menuRaw.keys.push_back(lp & (1 << 24) ? VK_RMENU : VK_LMENU);
            g_menuRaw.repeats.push_back((lp & (1 << 30)) ? 1 : 0);
            return 0;
        }
        // F10 is a system key (menu activation): take it as an ordinary key.
        if (wp == VK_F10)
        {
            if ((lp & (1 << 30)) == 0) g_window.keys.push_back(VK_F10);
            return 0;
        }
        return DefWindowProcW(hwnd, msg, wp, lp);
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    default:
        return DefWindowProcW(hwnd, msg, wp, lp);
    }
}

// placeOn: desktop rectangle of the monitor to centre the window on, or null for the default.
// fullscreen: borderless window covering that monitor (lets Windows flip it directly).
HWND CreateAppWindow(UINT width, UINT height, const RECT* placeOn, bool fullscreen, HWND splitParent, int seat)
{
    WNDCLASSEXW wc = {};
    wc.cbSize = sizeof(wc);
    wc.style = CS_HREDRAW | CS_VREDRAW;
    wc.lpfnWndProc = WndProc;
    wc.hInstance = GetModuleHandleW(nullptr);
    wc.hCursor = LoadCursor(nullptr, IDC_ARROW);
    wc.lpszClassName = L"TheScreamerExperience";
    RegisterClassExW(&wc);
    if (splitParent) return MakeSplitView(wc, splitParent, seat);

    DWORD style = WS_OVERLAPPEDWINDOW;
    int x = CW_USEDEFAULT, y = CW_USEDEFAULT, w = 0, h = 0;
    if (fullscreen)
    {
        RECT m = {};
        if (placeOn)
        {
            m = *placeOn;
        }
        else
        {
            MONITORINFO mi = {sizeof(mi)};
            GetMonitorInfoW(MonitorFromPoint(POINT{0, 0}, MONITOR_DEFAULTTOPRIMARY), &mi);
            m = mi.rcMonitor;
        }
        style = WS_POPUP;
        x = m.left;
        y = m.top;
        w = m.right - m.left;
        h = m.bottom - m.top;
    }
    else
    {
        RECT r = {0, 0, LONG(width), LONG(height)};
        AdjustWindowRect(&r, WS_OVERLAPPEDWINDOW, FALSE);
        w = r.right - r.left;
        h = r.bottom - r.top;
        if (placeOn)
        {
            x = placeOn->left + std::max(0, int(placeOn->right - placeOn->left) - w) / 2;
            y = placeOn->top + std::max(0, int(placeOn->bottom - placeOn->top) - h) / 2;
        }
    }
    HWND hwnd = CreateWindowExW(0, wc.lpszClassName, L"The Screamer Experience", style, x, y, w, h, nullptr, nullptr,
                                wc.hInstance, nullptr);
    if (!hwnd) throw std::runtime_error("CreateWindow failed");
    ShowWindow(hwnd, SW_SHOW);
    return hwnd;
}

// Runs the simulation without window or GPU and writes the followed car's cockpit animation, one
// row per frame (fixed 1/60 s steps): the CPU check of steering, needles, wipers and head motion.
int RunHeadless(const Options& opt, ScreamerScene& scene)
{
    FILE* f = nullptr;
    if (_wfopen_s(&f, opt.headlessDump.c_str(), L"w") != 0 || !f)
    {
        LogError("Cannot write %s", WideToUtf8(opt.headlessDump).c_str());
        return 1;
    }
    std::fprintf(f, "t,rain,speed_kmh,rpm,gear,steer_rad,wheel_deg,needle_speed_deg,needle_rpm_deg,wiper_deg,wiper_mode,"
                    "head_x,head_y,head_z,ik_err_mm,instruments,lamps_lit,dash_light\n");
    double t = opt.startTime;
    for (int frame = 0; frame < opt.frames; ++frame)
    {
        // --rain-ramp: rain from 0 to 1 over the run (every wiper speed in one run).
        // It also ramps the lamp switch (the instrument lights, cockpit round 2).
        if (opt.rainRamp)
        {
            scene.rain_ = static_cast<float>(frame) / static_cast<float>(std::max(1, opt.frames - 1));
            scene.lampsOn_ = scene.rain_;
        }
        scene.Update(t, opt.camera);
        const CockpitDebug& d = scene.Cockpit();
        constexpr float kDeg = 57.2957795f;
        std::fprintf(f, "%.4f,%.3f,%.2f,%.1f,%d,%.5f,%.3f,%.3f,%.3f,%.3f,%d,%.5f,%.5f,%.5f,%.3f,%.3f,%d,%d\n", t, scene.rain_,
                     d.kmh, d.rpm, d.gear, d.steer, d.wheel * kDeg, d.needleSpeed * kDeg, d.needleRpm * kDeg,
                     d.wiper * kDeg, d.wiperMode, d.head.x, d.head.y, d.head.z, d.ikError * 1000.0f, d.instruments,
                     d.lampsLit, scene.DashLight().valid ? 1 : 0);
        t += 1.0 / 60.0;
    }
    std::fclose(f);
    LogInfo("Headless: %d frames written to %s (cockpit %s)", opt.frames, WideToUtf8(opt.headlessDump).c_str(),
            scene.Cockpit().hasCockpit ? "yes" : "missing");
    return scene.Cockpit().hasCockpit ? 0 : 1;
}

UpscaleMode NextMode(UpscaleMode m)
{
    return static_cast<UpscaleMode>((static_cast<int>(m) + 1) % static_cast<int>(UpscaleMode::Count));
}

// The results screen of a race: positions, times, best laps and the lap record, with the car
// names of the content index when the track is in it.
RaceResultsView MakeResultsView(const RaceResults& r, const ScreamerScene& scene, const std::wstring& trackFile,
                                const ContentIndex* index, const LaunchRequest* launched)
{
    RaceResultsView v;
    v.title = r.timeTrial ? "TIME TRIAL" : "RACE RESULTS";
    const ContentTrack::CarSet* set = nullptr;
    const ContentTrack* track = nullptr;
    wchar_t full[MAX_PATH * 2];
    const DWORD fl = GetFullPathNameW(trackFile.c_str(), DWORD(std::size(full)), full, nullptr);
    const std::wstring file = fl > 0 && fl < std::size(full) ? std::wstring(full, fl) : trackFile;
    if (index)
        for (const ContentTrack& t : index->tracks)
            for (const ContentTrack::CarSet& s : t.sets)
                if (!set && _wcsicmp(s.file.c_str(), file.c_str()) == 0)
                {
                    set = &s;
                    track = &t;
                }
    if (index && !set && launched && !launched->trackId.empty())
        if ((track = index->Track(launched->trackId)) != nullptr) set = &track->sets[0];
    auto gap = [](double g) {
        char b[32];
        if (g < 60.0) std::snprintf(b, sizeof(b), "+%.2f", g);
        else std::snprintf(b, sizeof(b), "+%s", FormatLapTime(g).c_str());
        return std::string(b);
    };
    auto name = [&](int slot) {
        const size_t model = scene.OriginalModel(size_t(slot));
        if (set)
            if (const ContentCar* c = index->Car(set->RecordingCar(int(model)))) return c->title;
        return "CAR " + std::to_string(model + 1);
    };
    if (track) v.track = (track->game == "s1" ? "S1 " : track->game == "s2" ? "S2 " : "RALLY ") + track->title;
    else
    {
        const size_t slash = trackFile.find_last_of(L"/\\");
        v.track = WideToUtf8(slash == std::wstring::npos ? trackFile : trackFile.substr(slash + 1));
    }
    double winner = -1.0;
    for (const RaceResults::Car& c : r.cars)
        if (c.finish >= 0.0)
        {
            winner = c.finish;
            break;
        }
    int pos = 0;
    for (const RaceResults::Car& c : r.cars)
    {
        if (r.timeTrial && !c.you) continue;
        RaceResultsView::Row row;
        row.position = ++pos;
        // The player's row: YOU, or the player's name of Screamer 1's NORMAL GAME (S1-072 increment 4b, its profile's).
        const std::string you = launched && !launched->playerName.empty() ? launched->playerName : std::string("YOU");
        row.name = name(c.slot) + (c.you ? "  (" + you + ")" : c.human ? "  (P" + std::to_string(c.slot + 1) + ")" : "");
        if (c.you) v.car = name(c.slot);
        if (c.finish >= 0.0) row.time = winner >= 0.0 && c.finish > winner + 1e-3 ? gap(c.finish - winner) : FormatLapTime(c.finish);
        else if (r.finished && c.laps < r.laps)
        {
            const int behind = std::max(1, r.laps - c.laps);
            row.time = behind == 1 && c.progress > float(r.laps) - 1.0f ? "RUNNING" : "+" + std::to_string(behind) + (behind == 1 ? " LAP" : " LAPS");
        }
        else row.time = "LAP " + std::to_string(std::min(r.laps, c.laps + 1));
        row.best = FormatLapTime(c.best);
        row.you = c.you;
        v.rows.push_back(row);
    }
    for (float t : r.yourLaps) v.lapTimes.push_back(FormatLapTime(t));
    v.bestLap = r.bestLap > 0.0f ? FormatLapTime(r.bestLap) : std::string();
    v.record = r.previousRecord > 0.0f ? FormatLapTime(r.previousRecord) : std::string();
    v.newRecord = r.newRecord;
    v.ghostSaved = r.ghostSaved;
    if (r.timeTrial) v.note = r.ghostSaved ? "The ghost of this lap races with you next time" : "Beat the best lap to save a new ghost";
    return v;
}

// ---- The original S1 attract cameras (S1-072 increment 2, src/S1Attract.h) ---------------------------------------

// The camera posts of an S1 intro session: --s1-cameras, else the content index's for the track, else
// <track>_cameras.json next to it. Empty when there are none (older content: the intro's stand-in view).
std::wstring FindAttractPosts(const Options& opt)
{
    if (!opt.s1Cameras.empty()) return opt.s1Cameras;
    ContentIndex index;
    const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
    if (!ip.empty() && index.Load(ip))
    {
        const std::wstring c = index.CamerasFor(opt.track);
        if (!c.empty()) return c;
    }
    const size_t dot = opt.track.find_last_of(L'.');
    const std::wstring sibling = (dot == std::wstring::npos ? opt.track : opt.track.substr(0, dot)) + L"_cameras.json";
    return GetFileAttributesW(sibling.c_str()) != INVALID_FILE_ATTRIBUTES ? sibling : std::wstring();
}

std::vector<S1AttractCar> AttractCars(const ScreamerScene& s)
{
    const std::vector<DirectX::XMFLOAT3>& p = s.CarPositions();
    const std::vector<DirectX::XMFLOAT3>& v = s.CarVelocities();
    std::vector<S1AttractCar> cars(p.size());
    for (size_t k = 0; k < p.size(); ++k)
    {
        cars[k].pos = p[k];
        if (k < v.size()) cars[k].vel = v[k];
    }
    return cars;
}

// One frame of the attract cameras on the scene: its camera, the filmed car, and a history reset at every cut (the
// DLSS / TAA history and the motion blur restart, or the cut would smear). Shared by the window and the headless
// check below, so the check covers what the picture does.
void ApplyAttractShot(const S1AttractShot& shot, ScreamerScene& s, const std::function<void()>& resetHistory)
{
    s.SetCamera(shot.Camera());
    s.followCar_ = shot.car;
    if (shot.cut) resetHistory();
}

// --s1-intro --sim-only S [--s1-attract-log FILE]: the attract race and its cameras without window or GPU, the intro's
// clock (the cars set off when the picture is up), every frame logged; checks the measured rules: a change of filmed
// car every 10.02 s from 9.38 s, every change of car or post on a cut, a history reset at each cut, no jump of the
// picture without a cut, the tenth grid slot never filmed.
int RunS1AttractHeadless(const Options& opt, ScreamerScene& s)
{
    const std::wstring file = FindAttractPosts(opt);
    S1CameraPosts posts;
    std::string err;
    if (file.empty() || !LoadS1CameraPosts(file, posts, err))
    {
        LogError("[s1-attract] no camera posts for %s: %s", WideToUtf8(opt.track).c_str(), file.empty() ? "none found" : err.c_str());
        return 1;
    }
    LogInfo("[s1-attract] %s (%s), %zu cars", posts.Summary().c_str(), WideToUtf8(file).c_str(), s.CarCount());
    S1AttractDirector d;
    d.Reset(posts.attract, s.CarCount());
    FILE* log = nullptr;
    if (!opt.s1AttractLog.empty() && _wfopen_s(&log, opt.s1AttractLog.c_str(), L"w") == 0 && log)
        std::fprintf(log, "time,race_time,shown_car,chosen_car,post,close_in,cut,why,flying,history_reset,eye_x,eye_y,eye_z,"
                          "target_x,target_y,target_z,eye_to_car\n");
    const int frames = static_cast<int>(opt.simOnly * 60.0);
    int resets = 0, carNoCut = 0, postNoCut = 0, resetMismatch = 0, lastShown = -1, lastPost = -1;
    size_t lastChosen = 0, maxShown = 0;
    size_t checks = 0, held = 0, wrongChoice = 0;
    double nextChoice = s1attract::kFirstChange;
    std::vector<double> choices;
    double maxStep = 0.0;
    DirectX::XMFLOAT3 lastEye = {};
    for (int i = 0; i <= frames; ++i)
    {
        const double t = i / 60.0;
        const double race = std::max(0.0, t - s1intro::kFadeIn);
        s.SetScenery(opt.startTime + race, opt.s1Detail);
        s.Update(opt.startTime + race, CameraMode::Static);
        const S1AttractShot shot = d.Update(race, AttractCars(s));
        const int before = resets;
        ApplyAttractShot(shot, s, [&] { ++resets; });
        s.TraceScenery("attract");
        const bool reset = resets > before;
        if (reset != shot.cut) ++resetMismatch;
        if (lastShown >= 0 && int(shot.car) != lastShown && !shot.cut) ++carNoCut;
        if (lastPost >= 0 && int(shot.car) == lastShown && shot.post != lastPost && !shot.cut) ++postNoCut;
        const float dx = shot.eye.x - lastEye.x, dy = shot.eye.y - lastEye.y, dz = shot.eye.z - lastEye.z;
        if (i > 0 && !shot.cut) maxStep = std::max(maxStep, double(std::sqrt(dx * dx + dy * dy + dz * dz)));
        // A scheduled choice keeps the current car when the whole field shares a post.
        // Verify the exact eligible car on the grid, including every such hold.
        size_t want = lastChosen;
        if (race >= nextChoice)
        {
            ++checks;
            nextChoice += s1attract::kChangePeriod;
            const size_t filmed = std::min(s1attract::kFilmedCars, s.CarCount());
            for (size_t step = 1; step < filmed; ++step)
            {
                const size_t car = (lastChosen + step) % filmed;
                if (d.PostOf(car) == d.PostOf(lastChosen)) continue;
                want = car;
                break;
            }
            if (want == lastChosen) ++held;
        }
        if (d.Chosen() != want) ++wrongChoice;
        if (d.Chosen() != lastChosen)
        {
            choices.push_back(race);
            LogInfo("[s1-attract] %.2f s: the 10 s rule chooses car %zu (post %d)", race, d.Chosen(), posts.attract[size_t(d.PostOf(d.Chosen()))].id);
            lastChosen = d.Chosen();
        }
        if (shot.cut)
            LogInfo("[s1-attract] %.2f s: cut (%s) to car %zu at post %d%s; history reset", race, shot.why, shot.car,
                    posts.attract[size_t(shot.post)].id, shot.closeIn ? ", closing in" : "");
        maxShown = std::max(maxShown, shot.car);
        const DirectX::XMFLOAT3& c = s.CarPositions()[shot.car];
        if (log)
            std::fprintf(log, "%.4f,%.4f,%zu,%zu,%d,%d,%d,%s,%d,%d,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f\n", t, race, shot.car, d.Chosen(),
                         posts.attract[size_t(shot.post)].id, shot.closeIn ? 1 : 0, shot.cut ? 1 : 0, shot.why, shot.flying ? 1 : 0,
                         reset ? 1 : 0, shot.eye.x, shot.eye.y, shot.eye.z, shot.target.x, shot.target.y, shot.target.z,
                         std::sqrt((c.x - shot.eye.x) * (c.x - shot.eye.x) + (c.y - shot.eye.y) * (c.y - shot.eye.y) +
                                   (c.z - shot.eye.z) * (c.z - shot.eye.z)));
        lastShown = int(shot.car);
        lastPost = shot.post;
        lastEye = shot.eye;
    }
    if (log) std::fclose(log);
    // The 10 s rule: each choice on the measured grid of times (a slot passes when every car shares one post).
    int offGrid = 0;
    for (double c : choices)
    {
        const double n = std::round((c - s1attract::kFirstChange) / s1attract::kChangePeriod);
        if (n < 0.0 || std::fabs(c - (s1attract::kFirstChange + n * s1attract::kChangePeriod)) > 1.0 / 60.0 + 1e-6) ++offGrid;
    }
    const S1AttractDirector::Stats& st = d.GetStats();
    const double race = std::max(0.0, frames / 60.0 - s1intro::kFadeIn);
    const size_t expected = race >= s1attract::kFirstChange ? size_t((race - s1attract::kFirstChange) / s1attract::kChangePeriod) + 1 : 0;
    const bool enough = wrongChoice == 0 && checks == expected && choices.size() + held == checks;
    if (held || wrongChoice)
        LogInfo("[s1-attract] %zu scheduled choices, %zu at a shared post, %zu incorrect frames", checks, held, wrongChoice);
    const bool ok = offGrid == 0 && carNoCut == 0 && postNoCut == 0 && resetMismatch == 0 && resets == st.cuts &&
                    maxStep <= 3.0 && maxShown < s1attract::kFilmedCars && enough && (race < 20.0 || st.cuts > 1);
    LogInfo("[s1-attract] %d frames, %.1f s of race: %d cuts (%d post, %d car), %zu car changes (expected about %zu, %d off the "
            "10.02 s grid), %d fly-acrosses, longest hand-over %.2f s; %d history resets; picture jumps without a cut: %d car, "
            "%d post, largest step without a cut %.2f m; highest car filmed %zu [%s]",
            frames + 1, race, st.cuts, st.postCuts, st.carCuts, choices.size(), expected - std::min(held, expected), offGrid, st.flyAcross, st.longestHandoff,
            resets, carNoCut, postNoCut, maxStep, maxShown, ok ? "PASS" : "FAIL");
    return ok ? 0 : 1;
}

// ---- Screamer 1's NORMAL GAME race end (S1-072 increment 5a, src/S1RaceEnd.h) -----------------------------------

// The race's end after each frame's scene update: the end screen's clock from the frame the race is over for the player's
// car, the end camera from the next frame (flying across from the race's camera; every post change a cut that restarts
// the picture's history), and the frame PLAY AGAIN? is due (the end screen's 5 s over). Shared by the window's loop and the
// headless check below, so the check covers what the picture does.
struct S1RaceFlow
{
    S1RaceEnd end;
    S1EndCamera camera;
    bool cameraReady = false; // the track's replay posts
    bool asked = false;       // the end screen opened PLAY AGAIN?
    int overFrame = -1;       // the frame the race was over (the caller's count)
    // running: the race is not stopped (PLAY AGAIN?, LOADING). Returns true on the frame the question is due.
    bool Step(int frame, double dt, bool running, const RaceHudInfo& info, ScreamerScene& s, size_t slot,
              const std::function<void()>& resetHistory, bool speechPending = false)
    {
        if (!end.Active())
        {
            if (!running || !(info.finished || info.timeOver)) return false;
            end.Begin(info.finished, info.finishPosition, info.finishTime);
            overFrame = frame;
            if (cameraReady) camera.Begin(s.Camera().eye); // the end camera takes over on the next frame (measured)
            LogInfo("[s1-race] the race is over (%s%s): the end screen for %.0f s%s", info.finished ? "finished, position " : "time over",
                    info.finished ? std::to_string(info.finishPosition).c_str() : "", s1race::kEndHold,
                    cameraReady ? ", the end camera on the replay posts" : " (no replay posts: the race's own camera)");
            return false;
        }
        if (running) end.Advance(dt);
        if (cameraReady && camera.Started() && slot < s.CarPositions().size())
        {
            const S1AttractShot& shot = camera.Update(running ? dt : 0.0, s.CarPositions()[slot]);
            s.SetCamera(shot.Camera());
            if (shot.cut) resetHistory();
        }
        if (!asked && running && end.AskDue(speechPending))
        {
            asked = true;
            return true;
        }
        return false;
    }
};

// PLAY AGAIN?'s keys of a headless S1 race: "T:KEY" pairs (session seconds; KEY pause up down accept back), comma separated.
std::vector<std::pair<double, MenuAction>> S1RaceKeys(const std::string& list)
{
    std::vector<std::pair<double, MenuAction>> out;
    size_t p = 0;
    while (p < list.size())
    {
        size_t comma = list.find(',', p);
        if (comma == std::string::npos) comma = list.size();
        const std::string item = list.substr(p, comma - p);
        const size_t colon = item.find(':');
        if (colon != std::string::npos)
        {
            const std::string key = item.substr(colon + 1);
            const MenuAction a = key == "pause" ? MenuAction::Pause : key == "up" ? MenuAction::Up : key == "down" ? MenuAction::Down
                               : key == "accept" ? MenuAction::Accept : key == "back" ? MenuAction::Back : MenuAction::None;
            if (a != MenuAction::None) out.push_back({std::atof(item.substr(0, colon).c_str()), a});
            else LogWarn("[s1-race] unknown key '%s'", key.c_str());
        }
        p = comma + 1;
    }
    std::stable_sort(out.begin(), out.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
    return out;
}

// ---- Screamer 1's TIME ATTACK (S1-072 increment 7a, src/S1Attack.h) ------------------------------------------------

// Both loops draw the ghost at its recorded pose without collisions and record the player's car as drawn.
// Keep a qualifying run on the first result frame. Escape can open PLAY AGAIN? before the result timer expires.
struct S1AttackFlow
{
    bool on = false;      // a TIME ATTACK run (--s1-attack)
    S1Ghost ghost;        // the kept run it races against (empty: none)
    S1Ghost rec;          // this run as drawn
    bool decided = false; // the run is over: beaten decided
    bool beaten = false, kept = false;
    bool shown = false;   // the ghost was drawn on the last frame
    std::vector<size_t> draws;
    std::vector<S1GhostWorld> parts;
    std::vector<DirectX::XMFLOAT4X4> worlds;

    // Before the scene's first update: the ghost's file (refused: the run has no ghost) and its car's draws.
    void Init(const Options& opt, ScreamerScene& s)
    {
        on = opt.s1Attack && opt.s1RaceStart > 0;
        if (!on) return;
        // Reserve hidden slots before upload even on the first attempt. The next
        // run can race this car's recording without another upload.
        s.ConfigureGhost(0, ScreamerScene::GhostStyle::S1Attack);
        std::string err;
        if (!opt.s1AttackGhost.empty())
        {
            if (!ghost.Load(opt.s1AttackGhost, &err)) LogWarn("[s1-attack] %s: %s: the run has no ghost", WideToUtf8(opt.s1AttackGhost).c_str(), err.c_str());
            else if (ghost.header.track != opt.s1RaceStart || size_t(ghost.header.carModel) >= s.ModelCount())
            {
                LogWarn("[s1-attack] %s: another track's or car's ghost: the run has no ghost", WideToUtf8(opt.s1AttackGhost).c_str());
                ghost.Clear();
            }
        }
        if (!ghost.Empty())
        {
            const size_t model = s.ModelIndexOf(size_t(ghost.header.carModel));
            if (!s.SelectGhostPaint(opt.track, model, ghost.header.manual))
            {
                // Older content can have the same car without its optional finish. Dropping
                // that rival would let a slower solo lap overwrite the faster recording.
                if (!ghost.header.manual || !s.SelectGhostPaint(opt.track, model, false))
                {
                    LogWarn("[s1-attack] cannot select the ghost car");
                    ghost.Clear();
                    return;
                }
                LogWarn("[s1-attack] missing manual paint, using the same car's standard paint");
            }
            s.ConfigureGhost(model, ScreamerScene::GhostStyle::S1Attack);
            LogInfo("[s1-attack] against the ghost of %s (%.2f s, car model %d, from grid place %d): %zu frames over %.2f s",
                    ghost.header.name.c_str(), ghost.header.total, ghost.header.carModel, ghost.header.slot + 1, ghost.Frames(),
                    ghost.LastClock() - ghost.FirstClock());
        }
        else LogInfo("[s1-attack] no ghost: the run alone");
    }
    bool HasGhost() const { return on && !ghost.Empty(); }
    // Every frame after the scene's update: the ghost at the run's clock (hidden before its first frame and after its last),
    // this run's car recorded (record: the run runs and is not over).
    void Frame(ScreamerScene& s, size_t slot, double clock, float progress, bool record)
    {
        if (!on) return;
        if (record)
        {
            s.CarPoseDraws(slot, draws);
            parts.resize(draws.size());
            for (size_t i = 0; i < draws.size(); ++i) std::memcpy(parts[i].data(), &s.Draws()[draws[i]].world, sizeof(S1GhostWorld));
            rec.Append(clock, progress, parts);
        }
        if (ghost.Empty()) return;
        const bool show = ghost.Sample(clock, parts) && parts.size() == s.GhostDrawCount();
        if (show)
        {
            worlds.resize(parts.size());
            for (size_t i = 0; i < parts.size(); ++i) std::memcpy(&worlds[i], parts[i].data(), sizeof(S1GhostWorld));
        }
        s.PlaceGhost(show ? &worlds : nullptr, !shown); // its first frame shown: no motion from a pose before
        shown = show;
    }
    void Retry(ScreamerScene& s)
    {
        if (!on) return;
        if (kept)
        {
            ghost = std::move(rec);
            s.UsePlayerGhost();
        }
        rec.Clear();
        decided = beaten = kept = shown = false;
    }
    // The HUD's POSITION (measured: 2 while the ghost is further round the lap).
    int Position(double clock, float progress) const
    {
        return S1AttackPosition(HasGhost(), HasGhost() ? ghost.ProgressAt(clock) : 0.0f, progress);
    }
    std::vector<S1EndLine> EndLines(const std::vector<std::string>& words, bool finished) const
    {
        return S1AttackEndLines(words, finished, beaten);
    }
    // Decide and write once. The retry switches grid places only if the new ghost was saved.
    bool Finish(const Options& opt, const S1ReplayHeader& race, bool finished, double total, const ContentTrack* installed = nullptr)
    {
        if (!on || decided) return kept;
        decided = true;
        beaten = S1AttackBeats(finished, total, HasGhost(), ghost.header.total);
        LogInfo("[s1-attack] the run is over: %s%s", !finished ? "out of time" : beaten ? "it beat " : "slower than ",
                !finished ? "" : HasGhost() ? ("the ghost's " + S1RaceClockText(ghost.header.total)).c_str() : "no ghost");
        if (!beaten || opt.s1AttackOut.empty()) return false;
        rec.header.track = race.track;
        rec.header.trackId = race.trackId;
        rec.header.trackFile = race.trackFile;
        rec.header.trackBytes = race.trackBytes;
        rec.header.carId = race.carId;
        rec.header.carModel = race.playerModel;
        rec.header.manual = race.manual;
        rec.header.slot = opt.race.gridLine >= 0 ? opt.race.gridLine : s1attack::kFirstSlot;
        rec.header.total = total;
        rec.header.name = race.name;
        std::string err;
        kept = rec.Save(opt.s1AttackOut, &err, installed);
        if (kept)
            LogInfo("[s1-attack] the run is kept as the track's ghost: %s from grid place %d, %zu frames, %zu bytes in %s",
                    S1RaceClockText(total).c_str(), rec.header.slot + 1, rec.Frames(), rec.savedBytes, WideToUtf8(opt.s1AttackOut).c_str());
        else LogWarn("[s1-attack] %s: %s", WideToUtf8(opt.s1AttackOut).c_str(), err.c_str());
        return kept;
    }
};

// ---- Screamer 1's replay (S1-072 increment 6, src/S1Replay.h) -------------------------------------------------------

// The content index of a session: the front end's, else --content-index, else the default one (null: none).
const ContentIndex* SessionIndex(const Options& opt, const SessionLink* link, ContentIndex& own)
{
    if (link && link->index) return link->index;
    const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
    return !ip.empty() && own.Load(ip) ? &own : nullptr;
}

// What a race's replay needs to set the scene up again, and what the VIEW RECORDS checks compare: the track (its number, the
// content's id, the .scrm's name and size), the player's car (its content id), the grid, the race's laps and difficulty.
S1ReplayHeader S1RaceReplayHeader(const Options& opt, const ScreamerScene& s, const ContentIndex* index, const std::string& trackId,
                                  const std::string& name)
{
    S1ReplayHeader h;
    h.track = std::clamp(opt.s1RaceStart, 1, S1Profile::kLayouts);
    h.propLayout = s.PropLayout();
    const size_t slash = opt.track.find_last_of(L"/\\");
    h.trackFile = WideToUtf8(slash == std::wstring::npos ? opt.track : opt.track.substr(slash + 1));
    WIN32_FILE_ATTRIBUTE_DATA fa = {};
    if (GetFileAttributesExW(opt.track.c_str(), GetFileExInfoStandard, &fa))
        h.trackBytes = (uint64_t(fa.nFileSizeHigh) << 32) | fa.nFileSizeLow;
    h.cars = int(s.CarCount());
    h.playerSlot = int(std::min(s.followCar_, s.CarCount() > 0 ? s.CarCount() - 1 : 0));
    h.playerModel = std::max(0, opt.playerCar);
    h.manual = opt.race.manual;
    h.laps = opt.race.laps > 0 ? opt.race.laps : 3;
    h.difficulty = opt.race.difficulty;
    h.name = name;
    h.trackId = trackId;
    if (index)
    {
        // The track of this .scrm in the index (the front end's id when it launched the race), and the player's car there.
        wchar_t full[MAX_PATH * 2];
        const DWORD fl = GetFullPathNameW(opt.track.c_str(), DWORD(std::size(full)), full, nullptr);
        const std::wstring file = fl > 0 && fl < std::size(full) ? std::wstring(full, fl) : opt.track;
        for (const ContentTrack& t : index->tracks)
            for (const ContentTrack::CarSet& set : t.sets)
                if ((!trackId.empty() && t.id == trackId && &set == &t.sets[0]) ||
                    (trackId.empty() && _wcsicmp(set.file.c_str(), file.c_str()) == 0))
                {
                    h.trackId = t.id;
                    h.carId = set.RecordingCar(h.playerModel);
                }
    }
    return h;
}

// The race's end as the replay's header keeps it (the end screen's lines are drawn again at the end of the replay).
void S1ReplayResult(S1ReplayHeader& h, const S1RaceEnd& end, double overClock, const S1RaceResult& r)
{
    h.finished = end.Active() && end.Finished();
    h.position = end.Position();
    h.total = end.Total();
    h.bestLap = r.bestLap;
    h.overClock = end.Active() ? overClock : 1e9;
}

// Every car's place and drawn body (the divergence check's rows): phase, clock, car, x, y, z and the body's 12 world values.
void S1PoseRows(FILE* f, const char* phase, double clock, const ScreamerScene& s)
{
    if (!f) return;
    const std::vector<DirectX::XMFLOAT3>& p = s.CarPositions();
    for (size_t k = 0; k < p.size() && k < s.CarDrawStarts().size(); ++k)
    {
        const DirectX::XMFLOAT4X4& w = s.Draws()[s.CarDrawStarts()[k]].world;
        std::fprintf(f, "%s,%.9g,%zu,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g\n", phase, clock, k,
                     p[k].x, p[k].y, p[k].z, w._11, w._12, w._13, w._21, w._22, w._23, w._31, w._32, w._33, w._41, w._42, w._43);
    }
}

// A fingerprint of every car's drawn pose (body, wheels and glass of each, as the ghost records them): FNV-1a of the bits.
uint64_t S1PoseHash(const ScreamerScene& s)
{
    uint64_t h = 1469598103934665603ull;
    std::vector<size_t> draws;
    for (size_t k = 0; k < s.CarCount(); ++k)
    {
        s.CarPoseDraws(k, draws);
        for (size_t d : draws)
        {
            const uint8_t* b = reinterpret_cast<const uint8_t*>(&s.Draws()[d].world);
            for (size_t i = 0; i < sizeof(DirectX::XMFLOAT4X4); ++i) h = (h ^ b[i]) * 1099511628211ull;
        }
    }
    return h;
}

// --s1-replay FILE --sim-only S [--s1-race-keys LIST] [--s1-pose-log FILE]: a kept replay of VIEW RECORDS without window or
// GPU, through the same steps as the window: the LOADING picture's hold and fade-out, then the replay fading in, the replay
// camera, the R, the end screen's lines from the race's end, and its way out (ESC, the key "back" or "pause", or its last
// frame: the picture stops, 0.33 s later the 0.5 s fade). Checks: the recording drawn exactly at every recorded frame (the
// cars' places against the file's), every post change of the camera a cut with a history reset, the way out's timing.
int RunS1ReplayHeadless(const Options& opt, ScreamerScene& s)
{
    S1Replay rec;
    std::string err;
    if (!rec.Load(opt.s1Replay, &err))
    {
        LogError("[s1-replay] %s: %s (refused)", WideToUtf8(opt.s1Replay).c_str(), err.c_str());
        return 1;
    }
    if (!s.MatchesProps(rec.header))
    {
        LogError("[s1-replay] the recorded course objects do not match this track (refused)");
        return 1;
    }
    if (rec.CarCount() != s.CarCount())
    {
        LogError("[s1-replay] the replay has %zu cars, the scene %zu (refused)", rec.CarCount(), s.CarCount());
        return 1;
    }
    LogInfo("[s1-replay] %s: track %d (%s), %zu cars, player in slot %d, %zu frames over %.2f s, %s", WideToUtf8(opt.s1Replay).c_str(),
            rec.header.track, rec.header.trackFile.c_str(), rec.CarCount(), rec.header.playerSlot, rec.Frames(), rec.Length(),
            rec.header.finished ? ("finished " + std::to_string(rec.header.position) + ", " + S1RaceClockText(rec.header.total)).c_str()
                                : "not finished");
    S1ReplayCamera cam;
    {
        const std::wstring file = FindAttractPosts(opt);
        S1CameraPosts posts;
        if (!file.empty() && LoadS1CameraPosts(file, posts, err) && !posts.replay.empty()) cam.Reset(posts.replay);
        else LogWarn("[s1-replay] no replay posts: the camera is not checked");
    }
    const size_t slot = std::min(size_t(std::max(0, rec.header.playerSlot)), s.CarCount() - 1);
    const std::vector<std::pair<double, MenuAction>> keys = S1RaceKeys(opt.s1RaceKeys);
    size_t nextKey = 0;
    FILE* poses = nullptr;
    if (!opt.s1PoseLog.empty() && _wfopen_s(&poses, opt.s1PoseLog.c_str(), L"w") == 0 && poses)
        std::fprintf(poses, "phase,clock,car,x,y,z,m11,m12,m13,m21,m22,m23,m31,m32,m33,m41,m42,m43\n");
    S1RaceStart start;
    start.Begin(true, true); // its LOADING picture (measured: as CAR SELECTION's ENTER)
    S1ReplayRun run;
    constexpr double kStep = 1.0 / 60.0;
    const int frames = static_cast<int>(opt.simOnly * 60.0);
    int failures = 0, compared = 0, posMismatch = 0, cuts = 0, resets = 0, postChanges = 0, lastPost = -1, startFrame = -1,
        leaveFrame = -1, leftFrame = -1, stopFrame = -1;
    double lastClock = -1e9;
    std::string how = "none";
    for (int i = 0; i <= frames; ++i)
    {
        const double t = i * kStep;
        start.Advance(i == 0 ? 0.0 : kStep);
        if (!run.Active() && start.RaceRuns())
        {
            run.Kept(rec.FirstClock(), rec.LastClock());
            startFrame = i;
        }
        while (nextKey < keys.size() && keys[nextKey].first <= t + 1e-9)
        {
            const MenuAction a = keys[nextKey++].second;
            if ((a == MenuAction::Pause || a == MenuAction::Back) && run.Leave())
            {
                leaveFrame = i;
                how = "esc";
            }
        }
        bool restart = false;
        if (run.Active() && i != startFrame) restart = run.Advance(kStep);
        if (run.GetPhase() == S1ReplayRun::Phase::Over && leaveFrame < 0)
        {
            stopFrame = i;
            run.Leave(); // measured: the end of a kept replay leaves it as ESC does
            leaveFrame = i;
            how = "end";
        }
        const double clock = run.Active() ? run.Clock() : rec.FirstClock();
        s.ShowReplay(&rec, clock);
        s.SetScenery(clock - rec.FirstClock(), opt.s1Detail);
        s.Update(rec.SceneTime(clock), CameraMode::Static);
        if (cam.Ready())
        {
            const S1AttractShot& shot = cam.Update(s.CarPositions()[slot], i == startFrame || restart);
            s.SetCamera(shot.Camera());
            if (shot.cut) ++resets; // the window restarts the picture's history on every cut
            if (shot.cut) ++cuts;
            if (lastPost >= 0 && shot.post != lastPost)
            {
                ++postChanges;
                if (!shot.cut)
                {
                    ++failures;
                    LogError("[s1-replay] FAILED at %.3f s: a post change without a cut", t);
                }
            }
            lastPost = shot.post;
        }
        s.TraceScenery("replay");
        // At a recorded frame the scene draws it exactly.
        size_t a = 0, b = 0;
        float f = 0.0f;
        if (run.Shows() && clock != lastClock && rec.Locate(clock, a, b, f) && f == 0.0f)
        {
            ++compared;
            for (size_t k = 0; k < rec.CarCount(); ++k)
            {
                const S1ReplayCar& c = rec.Car(a, k);
                const DirectX::XMFLOAT3& p = s.CarPositions()[k];
                if (p.x != c.pos[0] || p.y != c.pos[1] || p.z != c.pos[2]) ++posMismatch;
            }
            S1PoseRows(poses, "replay", clock, s);
        }
        // Loading already points at the first pose. Count it once playback starts.
        if (run.Shows()) lastClock = clock;
        if (run.GetPhase() == S1ReplayRun::Phase::Left)
        {
            leftFrame = i;
            break;
        }
    }
    if (poses) std::fclose(poses);
    if (posMismatch) ++failures, LogError("[s1-replay] FAILED: %d car places differ from the recording", posMismatch);
    if (cuts != resets) ++failures;
    if (leaveFrame >= 0 && leftFrame >= 0 &&
        std::abs((leftFrame - leaveFrame) - int(std::lround((s1replay::kLeaveDelay + s1replay::kLeaveFade) * 60.0))) > 1)
        ++failures, LogError("[s1-replay] FAILED: the way out did not take 0.33 + 0.5 s");
    if (startFrame < 0) ++failures, LogError("[s1-replay] FAILED: the replay never started");
    LogInfo("[s1-replay] played from frame %d after LOADING: %d recorded frames drawn and compared (%d car places off), %d cuts "
            "(%d post changes), %d history resets; the end %s; left by %s at frame %d (%d frames after the stop) [%s]",
            startFrame, compared, posMismatch, cuts, postChanges, resets, stopFrame >= 0 ? "reached" : "not reached", how.c_str(),
            leftFrame, leftFrame >= 0 && leaveFrame >= 0 ? leftFrame - leaveFrame : -1, failures ? "FAIL" : "PASS");
    return failures ? 1 : 0;
}

// --s1-race-start N --sim-only S [--s1-race-again] [--s1-race-keys LIST] [--s1-race-log FILE]: Screamer 1's NORMAL GAME race
// without window or GPU on the window's fixed steps (a recording's LOADING hold, its fade-out and the race's fade-in, or
// with --s1-race-again black and the fade-in), through the same race flow as the window and a front end in race mode for
// PLAY AGAIN?. Checks the measured rules: the start lights on the race's clock (one sprite per 2 s from the fade-in, green
// at GO, gone 2 s later); the race's clock stopped under LOADING and under PLAY AGAIN?, running through the end screen; the
// end screen's lines (TIME OVER, or GREAT! for first place only, the ordinal and POSITION, the total time) and its 5 s;
// the end camera from the frame after the race is over, flying across (0.95 per 1/50 s), at the nearest replay post
// within 1500 units of the car, every history reset on a cut; the question 0.33 s after the race stops; YES: the same
// launch with --s1-race-again after the 0.5 s fade; NO / ESC: the S1 main page.
int RunS1RaceHeadless(const Options& opt, ScreamerScene& s, RaceSession& race, S1AttackFlow& attack)
{
    // The user's GAME.TXT (the front-end pack of the content) and the track's replay posts.
    std::vector<std::string> words;
    {
        std::wstring manifest = opt.s1Front;
        if (manifest.empty())
        {
            ContentIndex index;
            const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
            if (!ip.empty() && index.Load(ip)) manifest = index.frontEnd;
        }
        FrontEndPack pack;
        std::string err;
        if (!manifest.empty() && pack.Load(manifest, &err)) words = pack.TextLines("GAME.TXT");
        else LogWarn("[s1-race] no front-end pack (%s): the end screen's lines are not checked", err.c_str());
    }
    S1RaceFlow flow;
    S1ReplayCamera rcam; // the replay's (increment 6)
    {
        const std::wstring file = FindAttractPosts(opt);
        S1CameraPosts posts;
        std::string err;
        if (!file.empty() && LoadS1CameraPosts(file, posts, err) && !posts.replay.empty())
        {
            flow.camera.Reset(posts.replay);
            flow.cameraReady = true;
            rcam.Reset(posts.replay);
            LogInfo("[s1-race] %s (%s)", posts.Summary().c_str(), WideToUtf8(file).c_str());
        }
        else LogWarn("[s1-race] no replay posts for %s: the end camera is not checked", WideToUtf8(opt.track).c_str());
    }
    FrontendSettings settings;
    Frontend fe;
    fe.Init(nullptr, &settings, std::wstring());
    LaunchRequest launched;
    const bool challenge = opt.race.challenge != S1Challenge::None;
    const bool cones = opt.race.challenge == S1Challenge::Carnage;
    launched.kind = attack.on ? "s1attack" : challenge ? (cones ? "s1carnage" : "s1slalom") : "quick";
    launched.s1Track = std::max(1, opt.s1RaceStart);
    launched.args = {L"--track", opt.track, L"--s1-race-start", std::to_wstring(launched.s1Track)};
    if (attack.on) // TIME ATTACK (increment 7a): its run's own arguments (PLAY AGAIN?'s YES keeps or changes them)
    {
        launched.args.insert(launched.args.end(), {L"--s1-attack", L"--grid-line", std::to_wstring(std::max(0, opt.race.gridLine)),
                                                   L"--s1-best-lap", std::to_wstring(std::max(0.0, opt.race.s1LapToBeat))});
        if (!opt.s1AttackOut.empty()) launched.args.insert(launched.args.end(), {L"--s1-attack-out", opt.s1AttackOut});
        if (!opt.s1AttackGhost.empty()) launched.args.insert(launched.args.end(), {L"--s1-attack-ghost", opt.s1AttackGhost});
    }
    if (challenge) launched.args.push_back(cones ? L"--s1-carnage" : L"--s1-slalom");
    if (opt.s1RaceAgain) launched.args.push_back(L"--s1-race-again");
    fe.EnterRace(launched);
    const std::vector<std::pair<double, MenuAction>> keys = S1RaceKeys(opt.s1RaceKeys);
    size_t nextKey = 0;
    FILE* log = nullptr;
    if (!opt.s1RaceLog.empty() && _wfopen_s(&log, opt.s1RaceLog.c_str(), L"w") == 0 && log)
        std::fprintf(log, "frame,session_s,start_phase,race_clock,light,paused,over,end_s,question,level,cam_x,cam_y,cam_z,car_x,car_y,"
                          "car_z,cam_car_m,post,cut,history_reset,flying,total,lap_time,best_lap,hud_lap,hud_position,instruments,"
                          "replay,replay_clock,replay_level,mark_lit,end_lines\n");
    // Screamer 1's replay (increment 6): the race recorded frame by frame as drawn; after a finished race's end screen the
    // replay, checked against the race at every recorded frame (exact: the scene draws the recorded states), its camera's
    // cuts, the R, the end screen's lines from the race's end, PLAY AGAIN? after its last frame.
    ContentIndex rindexOwn;
    S1Replay rec;
    rec.header = S1RaceReplayHeader(opt, s, SessionIndex(opt, nullptr, rindexOwn), std::string(), S1Profile::kFreshName);
    S1ReplayRun run;
    std::vector<DirectX::XMFLOAT3> racePos;     // per recorded frame, per car
    std::vector<DirectX::XMFLOAT4X4> raceBody;  // the drawn bodies
    std::vector<uint64_t> raceHash;             // every car's drawn pose (body, wheels, glass)
    FILE* poses = nullptr;
    if (!opt.s1PoseLog.empty() && _wfopen_s(&poses, opt.s1PoseLog.c_str(), L"w") == 0 && poses)
        std::fprintf(poses, "phase,clock,car,x,y,z,m11,m12,m13,m21,m22,m23,m31,m32,m33,m41,m42,m43\n");
    int replayStart = -1, replayOverFrame = -1, compared = 0, posOff = 0, bodyOff = 0, hashOff = 0, rcuts = 0, rresets = 0,
        rposts = 0, rlastPost = -1, endLineFrames = 0, markChanges = 0;
    int ghostFrames = 0, ghostOff = 0, positionTwo = 0; // TIME ATTACK (increment 7a)
    double maxOff = 0.0, overClock = 0.0, lastReplayClock = -1e9;
    bool saved = false, lastMark = false;
    auto saveReplay = [&]() {
        if (saved || rec.Frames() < 2) return;
        saved = true;
        S1ReplayResult(rec.header, flow.end, overClock, race.S1Result());
        std::string err;
        if (!opt.s1ReplayOut.empty())
        {
            if (rec.Save(opt.s1ReplayOut, &err)) fe.SetS1RaceReplay(opt.s1ReplayOut);
            else LogWarn("[s1-replay] %s: %s", WideToUtf8(opt.s1ReplayOut).c_str(), err.c_str());
        }
    };

    S1RaceStart start;
    start.Begin(true, !opt.s1RaceAgain);
    constexpr double kStep = 1.0 / 60.0;
    const int frames = static_cast<int>(opt.simOnly * 60.0);
    int failures = 0, resets = 0, cuts = 0;
    auto fail = [&](const char* what, double t) {
        ++failures;
        LogError("[s1-race] FAILED at %.3f s: %s", t, what);
    };
    // Lights: the race clock at each change of sprite; the fade-in's first frame and the race clock then.
    int lastLight = -2;
    double fadeInClock = 1e9;
    std::vector<std::pair<int, double>> lightChanges;
    double clockAtOver = 0.0, clockAtAsk = 0.0, lastClock = -1e9;
    int askFrame = -1, openFrame = -1, askedFrame = -1, acceptFrame = -1, commandFrame = -1, stoppedClockFrames = 0;
    double prevOffset = -1.0, minRatio = 9.0, maxRatio = 0.0, endDistance = -1.0;
    bool firstCamFrame = true, menuOk = false, againOk = false;
    std::string command;
    const size_t slot = s.followCar_;
    // Screamer 1's race clocks (increment 5b): the HUD's TOTAL / LAP TIME / BEST LAP / LAP / POSITION every frame.
    const double lapToBeatStart = race.S1Clocks().LapToBeat();
    double lastBest = lapToBeatStart, overTotal = -1.0, overLap = -1.0;
    int overPosition = -1, overLapShown = -1, clockFrames = 0;
    bool clocksChecked = race.S1ClocksOn();
    for (int i = 0; i <= frames; ++i)
    {
        const double t = i * kStep;
        start.Advance(i == 0 ? 0.0 : kStep);
        if (start.GetPhase() == S1RaceStart::Phase::FadeIn && fadeInClock > 1e8) fadeInClock = race.HudInfo().raceClock;
        const bool held = start.Active() && !start.RaceRuns();
        while (nextKey < keys.size() && keys[nextKey].first <= t + 1e-9)
        {
            MenuEvent e;
            e.action = keys[nextKey++].second;
            if (e.action == MenuAction::Pause && start.Active() && !start.RaceRuns()) continue; // as the window: ESC waits
            if (e.action == MenuAction::Accept && fe.Screen() == ScreenId::S1PlayAgain && fe.S1Question().Asked()) acceptFrame = i;
            if (e.action == MenuAction::Back && fe.Screen() == ScreenId::S1PlayAgain && fe.S1Question().Asked()) acceptFrame = i;
            fe.Handle(e);
            if (e.action == MenuAction::Pause && fe.Screen() == ScreenId::S1PlayAgain && openFrame < 0) openFrame = i;
        }
        const bool paused = fe.Active() && fe.Screen() == ScreenId::S1PlayAgain;
        const double simT = race.Advance(kStep, paused || held || run.Active());
        // The replay (increment 6): its clock, the recording on the scene, its camera (each cut a history reset).
        const bool replayStarted = run.Active() && run.Advance(paused ? 0.0 : kStep);
        if (replayStarted) replayStart = i;
        if (run.Shows())
        {
            s.ShowReplay(&rec, run.Clock());
            s.SetScenery(run.Clock() - rec.FirstClock(), opt.s1Detail);
            s.Update(rec.SceneTime(run.Clock()), CameraMode::Static);
            if (rcam.Ready())
            {
                const S1AttractShot& shot = rcam.Update(s.CarPositions()[s.followCar_], replayStarted);
                s.SetCamera(shot.Camera());
                if (shot.cut) ++rresets, ++rcuts;
                if (rlastPost >= 0 && shot.post != rlastPost)
                {
                    ++rposts;
                    if (!shot.cut) fail("the replay camera changed post without a cut", t);
                }
                rlastPost = shot.post;
            }
            // At a recorded frame the scene draws exactly what the race drew.
            size_t a = 0, b = 0;
            float f = 0.0f;
            if (run.Clock() != lastReplayClock && rec.Locate(run.Clock(), a, b, f) && f == 0.0f && a < raceHash.size())
            {
                ++compared;
                const size_t n = s.CarCount();
                for (size_t k = 0; k < n; ++k)
                {
                    const DirectX::XMFLOAT3& p = s.CarPositions()[k];
                    const DirectX::XMFLOAT3& q = racePos[a * n + k];
                    if (p.x != q.x || p.y != q.y || p.z != q.z) ++posOff;
                    maxOff = std::max(maxOff, double(std::sqrt((p.x - q.x) * (p.x - q.x) + (p.y - q.y) * (p.y - q.y) + (p.z - q.z) * (p.z - q.z))));
                    if (std::memcmp(&s.Draws()[s.CarDrawStarts()[k]].world, &raceBody[a * n + k], sizeof(DirectX::XMFLOAT4X4)) != 0) ++bodyOff;
                }
                if (S1PoseHash(s) != raceHash[a]) ++hashOff;
                S1PoseRows(poses, "replay", run.Clock(), s);
            }
            lastReplayClock = run.Clock();
            const bool lit = run.MarkLit(t);
            if (lit != lastMark) ++markChanges;
            lastMark = lit;
            if (run.Clock() >= rec.header.overClock) ++endLineFrames;
            if (run.GetPhase() == S1ReplayRun::Phase::Over && replayOverFrame < 0)
            {
                // Its last frame: it stops, PLAY AGAIN? follows (measured: as after ESC in it).
                replayOverFrame = i;
                fe.OpenS1PlayAgain();
                if (openFrame < 0) openFrame = i;
            }
        }
        else
        {
            s.SetScenery(launched.IsS1Special() ? race.Clock() + opt.race.countdown : rec.Empty() ? 0.0 : race.Clock() - rec.FirstClock(),
                          opt.s1Detail);
            s.Update(simT, CameraMode::Chase);
            race.AfterSceneUpdate(CameraMode::Chase, kStep);
            s.RefreshSceneryVisibility();
        }
        s.TraceScenery(run.Shows() ? "replay" : "race");
        // TIME ATTACK (increment 7a): the ghost at the run's clock, the run recorded as drawn until it is over.
        if (attack.on)
        {
            const RaceHudInfo now = race.HudInfo();
            const size_t recorded = attack.rec.Frames();
            attack.Frame(s, slot, race.Clock(), race.Progress(), !held && !paused && !now.finished && !now.timeOver);
            if (attack.rec.Frames() > recorded) S1PoseRows(poses, "race", race.Clock(), s); // the run as its ghost will be
            if (attack.shown)
            {
                ++ghostFrames;
                if (poses)
                {
                    const DirectX::XMFLOAT4X4& w = s.Draws()[s.GhostDrawStart()].world;
                    std::fprintf(poses, "ghost,%.9g,0,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g\n",
                                 race.Clock(), w._41, w._42, w._43, w._11, w._12, w._13, w._21, w._22, w._23, w._31, w._32, w._33,
                                 w._41, w._42, w._43);
                }
                // At a recorded frame the ghost is drawn exactly as its run drew its car.
                std::vector<S1GhostWorld> want;
                if (attack.ghost.Sample(race.Clock(), want))
                    for (size_t d = 0; d < want.size(); ++d)
                    {
                        const auto& part = s.Draws()[s.GhostDrawStart() + d];
                        if (part.tint.x != 1 || part.tint.y != 1 || part.tint.z != 1 || part.tint.w != 1 ||
                            std::memcmp(&part.world, want[d].data(), sizeof(S1GhostWorld)) != 0) ++ghostOff;
                    }
            }
        }
        // The race recorded as drawn (its running frames).
        if (!held && !paused && !run.Active() && !launched.IsS1Special())
        {
            const size_t before = rec.Frames();
            s.CaptureReplay(rec, race.Clock(), simT);
            if (rec.Frames() > before)
            {
                for (size_t k = 0; k < s.CarCount(); ++k)
                {
                    racePos.push_back(s.CarPositions()[k]);
                    raceBody.push_back(s.Draws()[s.CarDrawStarts()[k]].world);
                }
                raceHash.push_back(S1PoseHash(s));
                S1PoseRows(poses, "race", race.Clock(), s);
            }
        }
        if (paused && !saved && race.HudInfo().finished && !launched.IsS1Special()) saveReplay(); // PLAY AGAIN? over a finished race: its replay
        const RaceHudInfo info = race.HudInfo();
        // The start lights on the race's clock.
        const int light = S1StartLight(info.raceClock);
        if (light != lastLight)
        {
            lightChanges.push_back({light, info.raceClock});
            LogInfo("[s1-race] %.3f s: start light %d at race clock %+.3f s", t, light, info.raceClock);
            lastLight = light;
        }
        // The race's clock: frozen under LOADING and PLAY AGAIN?.
        if ((held || paused) && lastClock > -1e8 && std::fabs(info.raceClock - lastClock) > 1e-6) fail("the race's clock moved while stopped", t);
        if (paused) ++stoppedClockFrames;
        lastClock = info.raceClock;
        fe.SetS1RaceResult(race.S1Result());
        CarTelemetry tel = s.Telemetry();
        if (attack.on) tel.position = attack.Position(race.Clock(), race.Progress()); // 2 while the ghost leads (7a)
        race.S1Hud(tel);
        if (attack.on && tel.position == 2) ++positionTwo;
        if (clocksChecked && !held && !paused && !run.Active())
        {
            ++clockFrames;
            const S1RaceClocks& c = race.S1Clocks();
            const double now = std::max(0.0, double(info.raceClock));
            if (info.raceClock <= 0.0f && tel.checkpointClock != ClassicCheckpointClock::kStart)
                fail("the grid did not show the full checkpoint allowance", t);
            if (!c.Started() && (tel.totalTime != 0.0f || tel.lapTime != 0.0f)) fail("TOTAL or LAP TIME ran before the first crossing", t);
            if (c.Started() && !c.IsOver() && std::fabs(double(tel.totalTime) - (now - race.S1FirstLine())) > 1e-3)
                fail("TOTAL is not the time since the first crossing of the line", t);
            if (tel.bestLap > lastBest + 1e-4f) fail("the BEST LAP clock went up", t);
            lastBest = tel.bestLap;
            if (c.IsOver())
            {
                if (overTotal < 0.0)
                {
                    overTotal = tel.totalTime;
                    overLap = tel.lapTime;
                    overPosition = tel.position;
                    overLapShown = tel.lap;
                    if (c.Finished() && (tel.lapTime != 0.0f || std::fabs(tel.totalTime - float(info.finishTime)) > 1e-3f))
                        fail("at the finish LAP TIME is not zero or TOTAL is not the end screen's time", t);
                }
                else if (tel.totalTime != overTotal || tel.lapTime != overLap || tel.position != overPosition || tel.lap != overLapShown)
                    fail("the HUD's TOTAL, LAP TIME, POSITION or LAP moved after the race was over", t);
            }
        }
        const bool wasActive = flow.end.Active();
        const DirectX::XMFLOAT3 eyeBefore = s.Camera().eye;
        const bool due = !run.Shows() && flow.Step(i, kStep, !paused && !held && !run.Active(), info, s, slot, [&] { ++resets; });
        if (!wasActive && flow.end.Active())
        {
            clockAtOver = info.raceClock;
            overClock = race.Clock();
            if (attack.on) fe.SetS1AttackKept(attack.Finish(opt, rec.header, flow.end.Finished(), race.S1Result().total));
        }
        if (flow.cameraReady && flow.camera.Started() && flow.end.Active() && i > flow.overFrame && !run.Active())
        {
            const S1AttractShot& shot = flow.camera.Shot();
            if (shot.cut) ++cuts;
            if (firstCamFrame && (eyeBefore.x != shot.eye.x || eyeBefore.y != shot.eye.y || eyeBefore.z != shot.eye.z) &&
                i != flow.overFrame + 1)
                fail("the end camera did not start on the frame after the race was over", t);
            const DirectX::XMFLOAT3 car = s.CarPositions()[slot];
            const DirectX::XMFLOAT3 place = flow.camera.PlaceFor(car);
            const double off = std::sqrt(double(shot.eye.x - place.x) * (shot.eye.x - place.x) + double(shot.eye.y - place.y) * (shot.eye.y - place.y) +
                                         double(shot.eye.z - place.z) * (shot.eye.z - place.z));
            if (!paused && prevOffset > 0.5 && off > 0.0 && !shot.cut) // (float places: the ratio of small offsets is noise)
            {
                minRatio = std::min(minRatio, off / prevOffset);
                maxRatio = std::max(maxRatio, off / prevOffset);
            }
            if (firstCamFrame && shot.cut) fail("the end camera cut at the switch (measured: a fly-across)", t);
            firstCamFrame = false;
            prevOffset = off;
            endDistance = std::sqrt(double(shot.eye.x - car.x) * (shot.eye.x - car.x) + double(shot.eye.y - car.y) * (shot.eye.y - car.y) +
                                    double(shot.eye.z - car.z) * (shot.eye.z - car.z));
        }
        if (due)
        {
            askFrame = i;
            clockAtAsk = info.raceClock;
            if (attack.on)
            {
                fe.OpenS1PlayAgain();
                if (openFrame < 0) openFrame = i;
            }
            else if (flow.end.Finished() && rec.Frames() >= 2)
            {
                // A finished race (measured): the race stops, the picture fades out, then the replay of the whole race.
                saveReplay();
                run.AfterRace(rec.FirstClock(), rec.LastClock());
                LogInfo("[s1-race] %.3f s: the end screen is over: %.1f s fade-out, %.1f s black, then the replay (%zu frames, %.2f s)",
                        t, s1replay::kFadeOut, s1replay::kBlack, rec.Frames(), rec.Length());
            }
            else
            {
                fe.OpenS1PlayAgain();
                if (openFrame < 0) openFrame = i;
            }
        }
        fe.Tick(kStep);
        if (askedFrame < 0 && fe.Screen() == ScreenId::S1PlayAgain && fe.S1Question().Asked()) askedFrame = i;
        for (FrontendCommand c = fe.TakeCommand(); c.kind != FrontendCommand::Kind::None; c = fe.TakeCommand())
        {
            if (commandFrame >= 0) continue;
            commandFrame = i;
            if (c.kind == FrontendCommand::Kind::Launch)
            {
                command = "launch";
                std::vector<std::wstring> want = launched.args;
                if (std::find(want.begin(), want.end(), std::wstring(L"--s1-race-again")) == want.end()) want.push_back(L"--s1-race-again");
                auto setArg = [&](const std::wstring& name, const std::wstring& value) {
                    for (size_t k = 0; k + 1 < want.size(); ++k)
                        if (want[k] == name)
                        {
                            want[k + 1] = value;
                            return;
                        }
                    want.insert(want.end(), {name, value});
                };
                if (!launched.IsS1Special()) // its BEST LAP clock: the last race's best lap when it was finished, else as it stood (5b)
                    want.insert(want.end(), {L"--s1-best-lap", std::to_wstring(S1NextLapToBeat(race.S1Result()))});
                else if (attack.kept) // TIME ATTACK (7a): against the run just kept, from the other of the last two places
                {
                    setArg(L"--s1-attack-ghost", opt.s1AttackOut);
                    setArg(L"--grid-line", std::to_wstring(opt.race.gridLine == s1attack::kSecondSlot ? s1attack::kFirstSlot : s1attack::kSecondSlot));
                    setArg(L"--s1-best-lap", std::to_wstring(race.S1Result().total));
                }
                againOk = fe.Launch().args == want && fe.Launch().s1Track == launched.s1Track;
                LogInfo("[s1-race] %.3f s: PLAY AGAIN? YES: the same race again: tse.exe %s", t, fe.Launch().CommandLine().c_str());
            }
            else if (c.kind == FrontendCommand::Kind::QuitToMenu)
            {
                command = "menu";
                fe.EnterMenu();
                menuOk = fe.Screen() == ScreenId::S1Main;
                // After a TIME ATTACK run the main page on SPECIAL MODES (increment 7a, measured).
                if (launched.IsS1Special()) menuOk = menuOk && fe.Focus() >= 0 && size_t(fe.Focus()) < fe.Rows().size() && fe.Rows()[size_t(fe.Focus())].key == "special";
                LogInfo("[s1-race] %.3f s: PLAY AGAIN? NO: the menu opens on %s", t, fe.Title().c_str());
            }
            else command = "other";
        }
        if (log)
        {
            const S1AttractShot& shot = flow.camera.Shot();
            const DirectX::XMFLOAT3 car = s.CarPositions()[slot];
            const DirectX::XMFLOAT3 eye = s.Camera().eye;
            const char* q = fe.Screen() != ScreenId::S1PlayAgain ? "" : fe.S1Question().Leaving() ? "leaving"
                          : fe.S1Question().Asked() ? (fe.S1Question().LitNow() ? "asked-lit" : "asked-dim") : "waiting";
            std::fprintf(log, "%d,%.4f,%d,%.4f,%d,%d,%d,%.4f,%s,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,%d,%d,%d,%d,%.4f,%.4f,%.4f,%d,%d,%d,"
                              "%d,%.4f,%.3f,%d,%d\n",
                         i, t, int(start.GetPhase()), info.raceClock, light, paused ? 1 : 0, flow.end.Active() ? 1 : 0, flow.end.Time(), q,
                         fe.S1RaceLevel(), eye.x, eye.y, eye.z, car.x, car.y, car.z,
                         std::sqrt((eye.x - car.x) * (eye.x - car.x) + (eye.y - car.y) * (eye.y - car.y) + (eye.z - car.z) * (eye.z - car.z)),
                         shot.post, shot.cut ? 1 : 0, shot.cut ? 1 : 0, shot.flying ? 1 : 0, // the window resets on every cut
                         tel.totalTime, tel.lapTime, tel.bestLap, tel.lap, tel.position,
                         flow.cameraReady && flow.camera.Arrived() ? 0 : 1, // the window's instruments
                         int(run.GetPhase()), run.Active() ? run.Clock() : 0.0, run.Active() ? run.Level() : 1.0f,
                         run.MarkLit(t) ? 1 : 0, run.Shows() && run.Clock() >= rec.header.overClock ? 1 : 0);
        }
        if (commandFrame >= 0) break; // the session ends (the next one is the launch's or the menu's)
    }
    if (log) std::fclose(log);
    if (poses) std::fclose(poses);
    // The replay (increment 6).
    {
        const double minutes = rec.Length() / 60.0;
        const bool finished = flow.end.Active() && flow.end.Finished();
        if (finished && askFrame >= 0 && !run.Active() && !launched.IsS1Special()) fail("no replay after the finished race", 0.0);
        if (!finished && replayStart >= 0) fail("a replay after a race that was not finished", 0.0);
        if (replayStart >= 0 && askFrame >= 0 && std::abs((replayStart - askFrame) - int(std::lround(s1replay::kPlaybackDelay * 60.0))) > 1)
            fail("the replay did not start after the fade-out and black interval", 0.0);
        if (posOff || bodyOff) fail("the replay's cars differ from the race's", 0.0);
        if (rcuts != rresets) fail("a replay cut without a history reset", 0.0);
        if (replayOverFrame >= 0 && askedFrame >= 0 && std::abs((askedFrame - replayOverFrame) - int(std::ceil(s1race::kAskDelay * 60.0 - 1e-9))) > 1)
            fail("PLAY AGAIN? did not come 0.33 s after the replay's end", 0.0);
        LogInfo("[s1-replay] recorded %zu frames over %.2f s of the race's clock (%zu cars): %.2f MB in memory, file %s; replay %s: "
                "%d recorded frames compared, car places off %d (largest %.6f m), drawn bodies off %d, every car's drawn pose off in "
                "%d frames; camera %d cuts (%d post changes), %d history resets; the R changed %d times; the end screen's lines on "
                "%d frames; its end %s",
                rec.Frames(), rec.Length(), rec.CarCount(), double(rec.RawBytes()) / 1048576.0,
                rec.savedBytes ? (std::to_string(rec.savedBytes) + " bytes, " +
                                  std::to_string(minutes > 0.0 ? double(rec.savedBytes) / 1048576.0 / minutes : 0.0).substr(0, 5) + " MB per minute")
                                     .c_str()
                               : "not written",
                replayStart >= 0 ? ("from frame " + std::to_string(replayStart)).c_str() : "none", compared, posOff, maxOff, bodyOff,
                hashOff, rcuts, rposts, rresets, markChanges, endLineFrames,
                replayOverFrame >= 0 ? ("at frame " + std::to_string(replayOverFrame) + ", PLAY AGAIN? next").c_str() : "not reached");
    }

    // The start lights: one change per kLightStep on the race's clock from -kCountdown (its start with the fade-in).
    const double step = 1.0 / 60.0 + 1e-6;
    std::string lights;
    for (const auto& c : lightChanges)
    {
        char item[48];
        std::snprintf(item, sizeof(item), " %d@%+.3f", c.first, c.second);
        lights += item;
    }
    if (std::fabs(fadeInClock + s1race::kCountdown) > step) fail("the race's clock did not start at -6 s with the fade-in", 0.0);
    for (const auto& c : lightChanges)
    {
        if (c.first == 0) continue;
        const double want = c.first < 0 ? double(s1race::kLightStep) : -double(s1race::kCountdown) + c.first * double(s1race::kLightStep);
        if (std::fabs(c.second - want) > step) fail("a start light changed off its 2 s step", 0.0);
    }
    // The end screen.
    std::string lines;
    if (flow.end.Active() && challenge)
    {
        const auto& score = race.Challenge();
        const auto result = score.EndLines(words, flow.end.Finished());
        for (const auto& x : result) lines += " [" + x.text + " @" + std::to_string(int(x.y)) + "]";
        if (!words.empty() && result.size() != 1) fail("missing challenge result", 0.0);
        if (replayStart >= 0 || rec.Frames()) fail("unexpected challenge replay", 0.0);
        LogInfo("[s1-special] %s: %zu/%zu, %zu objects down, perfect %s", cones ? "cones" : "gates",
                score.Score(), score.Targets(), score.Hits(), flow.end.Finished() && score.Perfect() ? "yes" : "no");
    }
    else if (flow.end.Active() && attack.on)
    {
        // TIME ATTACK (increment 7a): YOU MADE IT! after a run that beat the ghost (or ran without one), TRY AGAIN after a slower
        // one, TIME OVER out of time; a run kept exactly when it beat the ghost, from its own grid place, with its time; no replay.
        const std::vector<S1EndLine> l = attack.EndLines(words, flow.end.Finished());
        for (const S1EndLine& x : l) lines += " [" + x.text + " @" + std::to_string(int(x.y)) + "]";
        auto word = [&](size_t k) { return k < words.size() ? words[k] : std::string("?"); };
        const std::string want = !flow.end.Finished() ? word(s1race::kTimeOver) : attack.beaten ? word(s1attack::kMadeIt) : word(s1attack::kTryAgain);
        if (!words.empty() && (l.size() != 1 || l[0].text != want || l[0].y != s1attack::kEndY)) fail("the run's end text", 0.0);
        if (attack.beaten != S1AttackBeats(flow.end.Finished(), race.S1Result().total, attack.HasGhost(), attack.ghost.header.total))
            fail("beaten or not", 0.0);
        if (replayStart >= 0) fail("a replay after a TIME ATTACK run (measured: none)", 0.0);
        if (attack.beaten && !opt.s1AttackOut.empty())
        {
            S1GhostHeader h;
            if (!attack.kept || !S1Ghost::ReadHeader(opt.s1AttackOut, h, nullptr, true) ||
                h.slot != std::max(0, opt.race.gridLine) || h.total != race.S1Result().total)
                fail("the run that beat the ghost was not kept with its grid place and time", 0.0);
        }
        if (!attack.beaten && attack.kept) fail("a run that did not beat the ghost was kept", 0.0);
        if (attack.HasGhost() && ghostOff) fail("the ghost was not drawn as its run drew its car", 0.0);
        if (askFrame >= 0 && std::abs((askFrame - flow.overFrame) - int(std::lround(s1race::kEndHold * 60.0))) > 1)
            fail("the end screen did not last 5 s", 0.0);
    }
    else if (flow.end.Active())
    {
        const std::vector<S1EndLine> l = S1EndScreenLines(words, flow.end.Finished(), flow.end.Position(), flow.end.Total());
        for (const S1EndLine& x : l) lines += " [" + x.text + " @" + std::to_string(int(x.y)) + "]";
        if (!words.empty())
        {
            const bool great = std::any_of(l.begin(), l.end(), [&](const S1EndLine& x) { return x.text == words[std::min(s1race::kGreat, words.size() - 1)]; });
            const bool timeOver = std::any_of(l.begin(), l.end(), [&](const S1EndLine& x) { return x.text == words[std::min(s1race::kTimeOver, words.size() - 1)]; });
            if (great != (flow.end.Finished() && flow.end.Position() == 1)) fail("GREAT! is shown for first place only", 0.0);
            if (timeOver == flow.end.Finished()) fail("TIME OVER is shown for a race out of time only", 0.0);
            if (flow.end.Finished() && (l.empty() || l.back().text != S1RaceClockText(flow.end.Total()))) fail("the total time line", 0.0);
        }
        if (askFrame >= 0 && std::abs((askFrame - flow.overFrame) - int(std::lround(s1race::kEndHold * 60.0))) > 1)
            fail("the end screen did not last 5 s", 0.0);
        if (askFrame >= 0 && clockAtAsk - clockAtOver < s1race::kEndHold - 0.05) fail("the race did not run on under the end screen", 0.0);
        if (flow.cameraReady)
        {
            const double k = std::pow(double(s1attract::kFlyBase), 50.0 / 60.0);
            if (minRatio < 8.0 && (std::fabs(minRatio - k) > 1e-3 || std::fabs(maxRatio - k) > 1e-3))
                fail("the end camera's fly-across is not 0.95 per 1/50 s", 0.0);
            if (endDistance > double(s1end::kEndReach) + 0.01) fail("the end camera is farther than 1500 units from the car", 0.0);
            if (resets != cuts) fail("a history reset without a cut, or a cut without one", 0.0);
        }
    }
    // PLAY AGAIN?: the question kAskDelay after the race stopped; the way out after the 0.5 s fade.
    if (openFrame >= 0 && askedFrame >= 0 && std::abs((askedFrame - openFrame) - int(std::ceil(s1race::kAskDelay * 60.0 - 1e-9))) > 1)
        fail("the question did not come 0.33 s after the race stopped", 0.0);
    if (acceptFrame >= 0 && (commandFrame < 0 || std::abs((commandFrame - acceptFrame) - int(std::lround(s1race::kLeaveFade * 60.0))) > 1))
        fail("PLAY AGAIN? was not left after its 0.5 s fade", 0.0);
    if (command == "launch" && !againOk) fail("YES did not launch the same race with --s1-race-again and its BEST LAP", 0.0);
    if (clocksChecked && clockFrames == 0) fail("no frame of the race's clocks was checked", 0.0);
    const S1RaceClocks& clocks = race.S1Clocks();
    char clockText[256];
    std::snprintf(clockText, sizeof(clockText), "first crossing %s, %d laps at the line, BEST LAP %.2f -> %.2f s, HUD total %s",
                  race.S1FirstLine() >= 0.0 ? ("at race clock " + std::to_string(race.S1FirstLine()).substr(0, 6) + " s").c_str() : "none",
                  clocks.LapsDone(), lapToBeatStart, clocks.LapToBeat(), overTotal >= 0.0 ? S1RaceClockText(overTotal).c_str() : "running");
    if (command == "menu" && !menuOk) fail("NO did not lead to the S1 main page", 0.0);
    if (attack.on)
        LogInfo("[s1-attack] ghost %s; the run %s; %d frames recorded (%zu parts each); the ghost drawn on %d frames (%d draws off "
                "its run's), POSITION 2 on %d frames",
                attack.HasGhost() ? ("from grid place " + std::to_string(attack.ghost.header.slot + 1) + ", " + S1RaceClockText(attack.ghost.header.total)).c_str()
                                  : "none",
                !attack.decided ? "not over" : attack.kept ? "beat it and was kept" : attack.beaten ? "beat it (not kept: no file)" : "did not beat it",
                int(attack.rec.Frames()), attack.rec.Parts(), ghostFrames, ghostOff, positionTwo);
    LogInfo("[s1-race] lights:%s; over at race clock %+.2f s (%s, total %s), end lines:%s; question due after %.2f s of end "
            "screen (race clock %+.2f s), up %d frames after the race stopped, %d frames stopped; end camera: fly ratio %.4f..%.4f "
            "per 1/60 s, %d cuts, %d history resets, last distance to the car %.2f m; clocks: %s; leaving: %s [%s]",
            lights.c_str(), clockAtOver,
            (flow.end.Finished() ? "finished, position " + std::to_string(flow.end.Position()) : flow.end.Active() ? std::string("time over")
                                                                                                                  : std::string("not over")).c_str(),
            S1RaceClockText(flow.end.Total()).c_str(), lines.c_str(),
            askFrame >= 0 ? (askFrame - flow.overFrame) / 60.0 : -1.0, clockAtAsk,
            askedFrame >= 0 && openFrame >= 0 ? askedFrame - openFrame : -1, stoppedClockFrames, minRatio < 8.0 ? minRatio : 0.0,
            maxRatio, cuts, resets, endDistance, clockText, command.empty() ? "none" : command.c_str(), failures ? "FAIL" : "PASS");
    race.Shutdown();
    return failures ? 1 : 0;
}

bool ParseArgList(const std::vector<std::wstring>& args, Options& o);

int Run(Options opt, Platform* platform = nullptr, SessionLink* link = nullptr, destruction::Playoffs* testDraw = nullptr)
{
    // Separate session loading from steady frame intervals and encoder shutdown.
    LARGE_INTEGER sessionStart{}, firstPresent{};
    if (!opt.frameLog.empty()) QueryPerformanceCounter(&sessionStart);
    auto* bracket = opt.playoffs ? (link ? &link->bracket : testDraw) : nullptr;
    if (opt.playoffs)
    {
        if (!bracket)
        {
            LogError("For playoffs, select the event in the menu or use --sim-only");
            return 1;
        }
        const size_t field = opt.opponents < 0 ? 10 : size_t(opt.opponents) + 1;
        if (!bracket->Active() && !bracket->Start(field)) return 1;
        opt.opponents = 1;
    }
    // COM first (WIC decodes the optional HD texture pack while the scene loads).
    CHECK_HR(CoInitializeEx(nullptr, COINIT_MULTITHREADED));
    if (!opt.music.soundTestWav.empty()) // the S1 menu sounds over the menu song: no window, no GPU
    {
        std::wstring manifest = opt.s1Front;
        if (manifest.empty())
        {
            ContentIndex index;
            const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
            if (!ip.empty() && index.Load(ip)) manifest = index.frontEnd;
        }
        return RunS1SoundTest(opt.music, manifest);
    }
    if (opt.music.HeadlessTest())
    {
        FrontEndPack pack;
        if (opt.music.oplTestWav.empty() && opt.music.cue.empty())
        {
            std::wstring manifest = opt.s1Front;
            ContentIndex index;
            if (manifest.empty())
            {
                if (const auto* content = SessionIndex(opt, link, index)) manifest = content->frontEnd;
            }
            std::string err;
            if (!manifest.empty() && pack.Load(manifest, &err)) opt.music.front = &pack;
            else if (!err.empty()) LogWarn("Music: %s", err.c_str());
        }
        return RunMusicTest(opt.music, opt.track);
    }

    // World routes: --route-set NAME plays that route's course; "select" shows the selection
    // screen on the test scene (with --sim-only and --screenshot: its CPU preview, select:NAME).
    const bool routeSelecting = opt.routeSet.rfind("select", 0) == 0;
    if (!opt.routeSet.empty() && !routeSelecting && opt.course.empty())
    {
        opt.course = RouteSelect::CoursePath(opt.routeSet);
        LogInfo("Route set %s: %s", opt.routeSet.c_str(), WideToUtf8(opt.course).c_str());
    }
    if (routeSelecting && opt.simOnly > 0.0)
    {
        const std::string name = opt.routeSet.size() > 7 ? opt.routeSet.substr(7) : std::string();
        if (opt.screenshot.empty()) return 0;
        return RouteSelect::PreviewPng(RouteSelect::DefaultFile(), name, opt.width, opt.height, opt.screenshot) ? 0 : 1;
    }

    if (opt.coursePlayer && (opt.course.empty() || !opt.race.host.empty() || !opt.race.join.empty() || opt.race.timeTrial))
    {
        LogError("--course-player needs a local course (--course FILE or --route-set NAME)");
        return 1;
    }

    const bool challenge = opt.race.challenge != S1Challenge::None;
    if (challenge)
    {
        if (opt.s1Attack || !opt.s1Replay.empty() || opt.s1RaceStart <= 0 || opt.track.empty() || !opt.race.host.empty() ||
            !opt.race.join.empty() || opt.race.timeTrial || !opt.course.empty() || !opt.trackPack.empty())
        {
            LogError("[s1-special] choose one solo mode on a Screamer 1 track");
            return 1;
        }
        opt.opponents = 0;
        opt.race.player = true;
        opt.race.playerSlot = 0;
        opt.race.laps = 1;
        opt.race.gridLine = s1attack::kFirstSlot;
        opt.race.s1LapToBeat = 0.0;
    }
    LoadingScreen direct;
    const auto* s2Playback = opt.s2Replay && opt.s2Replay->output.empty() ? &opt.s2Replay->playback.poses : nullptr;
    LoadingScreen& loading = link ? link->loading : direct;
    using LoadStep = LoadingScreen::Step;
    // Load content first so a bad file fails before any device is created.
    if (link && !link->backdrop && (opt.s1RaceStart > 0 || !opt.s1Replay.empty()))
        opt.race.effects = link->fe->RaceEffects();
    uint32_t propLayout = 0;
    std::unique_ptr<DestructionMatch> match;
    std::unique_ptr<IScene> scene;
    ScreamerScene* screamer = nullptr; // original content: drives HUD and smoke
    CourseScene* course = nullptr;     // coast-to-coast course: legs, forks, clock
    FrontEndPack frontPack;            // --s1-front-diag: the original S1 front-end assets
    FrontEndDiagOverlay frontOverlay;
    bool frontDiag = false;
    FrontEndPack s1MenuPack;            // --s1-menu: the pack of the letter-cube menu scene
    S1MenuScene* s1MenuScene = nullptr; // the original S1 menu pages on the engine (S1-072 increment 3a)
    if (opt.s1FrontDiag)
    {
        std::wstring manifest = opt.s1Front;
        if (manifest.empty())
        {
            ContentIndex index;
            std::string err;
            const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
            if (ip.empty() || !index.Load(ip, &err))
            {
                LogError("[s1-front] no content index (%s): pass --s1-front FILE or --content-index FILE", err.c_str());
                return 1;
            }
            manifest = index.frontEnd;
        }
        std::string err;
        if (manifest.empty())
        {
            LogError("[s1-front] the content has no original S1 front-end pack (generate it with the current recipe)");
            return 1;
        }
        if (!frontPack.Load(manifest, &err))
        {
            LogError("[s1-front] %s: %s", WideToUtf8(manifest).c_str(), err.c_str());
            return 1;
        }
        LogInfo("[s1-front] pack %s: %s; methods: sprites %s, fonts %s, pictures %s, menu textures %s",
                WideToUtf8(manifest).c_str(), frontPack.Summary().c_str(), frontPack.Method("sprites").c_str(),
                frontPack.Method("fonts").c_str(), frontPack.Method("pictures").c_str(),
                frontPack.Method("menu_textures").c_str());
        auto s = std::make_unique<FrontEndDiagScene>();
        if (!s->Load(frontPack, &err) || !frontOverlay.Prepare(frontPack, &err))
        {
            LogError("[s1-front] %s", err.c_str());
            return 1;
        }
        scene = std::move(s);
        frontDiag = true;
    }
    else if (!opt.course.empty())
    {
        CourseOptions co;
        co.follow = static_cast<size_t>(std::max(0, opt.follow));
        co.seed = opt.seed;
        co.route = opt.route;
        co.clockScale = opt.clockScale;
        co.headless = opt.simOnly > 0.0;
        co.hd = !opt.noHd;
        co.damage = !opt.noDamage;
        co.verbose = opt.verbose;
        co.playerDrive = opt.coursePlayer;
        co.autopilot = opt.race.autopilot;
        co.inputScript = opt.race.inputScript;
        co.originalAnim = opt.originalAnim;
        auto s = std::make_unique<CourseScene>();
        if (!s->Load(opt.course, co)) return 1;
        if (opt.flipCars) s->Cars().carFacing_ = -s->Cars().carFacing_;
        s->Cars().logLamps_ = opt.verbose;
        s->Cars().logContacts_ = opt.verbose;
        if (opt.noScorch) s->Cars().ConfigureScorch(false, false); // jet scorch (on by default with the damage)
        if (!opt.physicsTrace.empty()) s->Cars().OpenTrace(opt.physicsTrace, opt.traceDisplayWheels, opt.frames); // world space, every car
        course = s.get();
        screamer = &s->Cars();
        scene = std::move(s);
    }
    else if (!opt.track.empty() || !opt.trackPack.empty())
    {
        auto s = std::make_unique<ScreamerScene>();
        if (opt.traceWheelSurfaces) s->TraceSurfaceEntries();
        s->physicsLegacy_ = opt.physicsLegacy; // before Load: it cleans the racing lines
        if (opt.opponents >= 0) s->maxCars_ = size_t(opt.opponents) + 1; // --opponents (front end)
        s->dashboardFree_ = opt.race.effects.vertical;
        s->originalAnim_ = opt.originalAnim;   // before Load: the waterfalls back to the flipbook
        std::wstring propFile;
        char rivalDifficulty = 0;
        if (!opt.s1Replay.empty())
        {
            S1ReplayHeader h;
            if (S1Replay::ReadHeader(opt.s1Replay, h))
            {
                propLayout = h.propLayout;
                opt.race.manual = h.manual;
                rivalDifficulty = ClassicDifficultyLetter(size_t(h.difficulty));
            }
        }
        else if (opt.s1RaceStart > 0 && opt.race.player && opt.race.host.empty() && opt.race.join.empty())
        {
            rivalDifficulty = ClassicDifficultyLetter(size_t(opt.race.difficulty));
            propLayout = opt.race.challenge == S1Challenge::Carnage ? s1replay::kCarnageProps
                       : opt.race.challenge == S1Challenge::Slalom ? s1replay::kSlalomProps : s1replay::NormalPropLayout(opt.race.effects.props);
        }
        if (propLayout)
        {
            ContentIndex own;
            const auto* index = SessionIndex(opt, link, own);
            if (index || opt.contentIndex.empty()) propFile = ResolveS1PropsPath(index, opt.track);
            if (!opt.s1Replay.empty() && !propFile.empty())
            {
                if (opt.race.drivingData.empty() && index) opt.race.drivingData = index->DrivingDataFor(opt.track);
                if (opt.race.drivingData.empty() && !index)
                    opt.race.drivingData = std::filesystem::path(opt.track).replace_extension().wstring() + L"_drive.json";
            }
        }
        if (!opt.track.empty() && !loading.Prepare([&] { return s->Load(opt.track, propFile); })) return 1;
        if (opt.s2Replay && (!s->Surfaces() || s->Surfaces()->game != 2 || size_t(opt.playerCar) >= s->ModelCount() ||
            size_t(opt.race.playerSlot) >= s->CarCount() || (opt.opponents >= 0 && s->CarCount() != size_t(opt.opponents + 1))))
        {
            LogError("[s2-replay] This S2 pack does not have the requested player, slot or grid.");
            return 1;
        }
        loading.Completed(LoadStep::Scene);
        if (propLayout && !s->SelectCourseProps(s1replay::PropSet(propLayout)))
        {
            // Older packs have no alternate meshes. They keep the ordinary set for live races.
            if (!opt.s1Replay.empty()) return 1;
            propLayout = s1replay::kNormalProps;
            LogWarn("[s1] alternative objects require updated content");
        }
        if ((!opt.trackPack.empty() || !opt.carPacks.empty()) &&
            !s->LoadPacks(opt.trackPack, opt.carPacks, opt.packCarsOnly))
            return 1;
        // --player-car: the player's model in its slot's place of the model list (slot 0, or --player-slot's).
        const size_t playerAt = (opt.race.player || !opt.s1Replay.empty() || s2Playback) && opt.race.playerSlot > 0 &&
                                        size_t(opt.race.playerSlot) < s->CarCount() &&
                                        s->ModelCount() > 0 ? size_t(opt.race.playerSlot) % s->ModelCount() : 0;
        // The nine filmed cars in the intro always skip the first entry, even
        // after another choice is saved. The unfilmed last slot stands in for it.
        const bool attract = opt.s1Intro && !opt.race.player && opt.s1Replay.empty() && s->CarCount() > 1;
        const bool roster = loading.Prepare([&] {
            if (bracket) return false;
            return attract ? s->TryS1RivalGrid(s->CarCount() - 1, 0, 'A')
                           : s->TryS1RivalGrid(size_t(std::max(0, opt.race.playerSlot)), size_t(opt.playerCar),
                                               rivalDifficulty, opt.race.manual);
        });
        if (opt.crashSlot >= 0)
        {
            // SetupCrashTest scripts seven cars. Swap only the requested model and its chosen role.
            if (roster || s->CarCount() < 7 || size_t(opt.crashSlot) >= s->ModelCount() ||
                size_t(opt.playerCar) >= s->ModelCount())
            {
                LogError("Crash test requires seven cars and valid model and slot indices");
                return 1;
            }
            if (!s->PutModelAt(size_t(opt.crashSlot), size_t(opt.playerCar))) return 1;
        }
        else if (!roster && (opt.playerCar > 0 || playerAt > 0) && !s->PutModelAt(playerAt, size_t(opt.playerCar))) return 1;
        if (opt.s2Replay && s->OriginalModel(size_t(opt.race.playerSlot)) != size_t(opt.playerCar))
        {
            LogError("[s2-replay] The selected player model does not match this grid.");
            return 1;
        }
        if (attract && roster)
        {
            ContentIndex own;
            const auto* index = SessionIndex(opt, link, own);
            const auto file = index ? index->DrivingDataFor(opt.track) : opt.race.drivingData;
            ClassicDriveData data;
            std::string error;
            if (!file.empty() && LoadClassicDriveData(file, data, error))
                s->SetS1Pace(data, ClassicDriveData::kDefaultFile, s->CarCount() - 1);
        }
        s->orbitSpeed_ = opt.orbitSpeed;
        if (opt.flipCars) s->carFacing_ = -s->carFacing_;
        s->followCar_ = static_cast<size_t>(std::max(0, opt.follow));
        // A kept S1 replay (increment 6): the player's car is the one the cameras film.
        if (!opt.s1Replay.empty()) s->followCar_ = static_cast<size_t>(std::max(0, opt.race.playerSlot));
        if (s2Playback)
        {
            s->followCar_ = size_t(opt.race.playerSlot);
            s->ShowReplay(s2Playback, s2Playback->FirstClock());
            if (!s->Replaying()) return 1;
            LogInfo("[s2-replay] loaded %zu frames, %zu cars, model %d, slot %d, first %.6f, final %.6f",
                    s2Playback->Frames(), s2Playback->CarCount(), opt.playerCar, opt.race.playerSlot,
                    s2Playback->FirstClock(), s2Playback->LastClock());
        }
        s->ConfigureDamage(!opt.noDamage, opt.damageTest, opt.damageDump);
        s->ConfigureScorch(!opt.noScorch, opt.scorchTest && !opt.race.Enabled()); // jet scorch (ScreamerScorch.cpp)
        if (opt.scorchTest && opt.race.Enabled()) LogWarn("--scorch-test: AI races only (ignored with a player car)");
        s->repairAt_ = opt.repairAt;
        s->ConfigureEnvDamage(!opt.noEnvDamage, opt.envDamageTest, opt.envDamageDump, opt.grassRecover, opt.verbose);
        s->envView_ = opt.envDamageTest ? opt.envView : std::string();
        s->debugCarsOnly_ = opt.carsOnly;
        s->logLamps_ = opt.verbose;
        s->crashTest_ = opt.crashTest;
        s->logContacts_ = opt.verbose;
        s->hideThrusterLamps_ = opt.effects; // the effects draw the Bullet's flame
        if (opt.traceWheelSurfaces)
        {
            if (!s->OpenWheelSurfaceTrace(opt.physicsTrace)) return 1;
        }
        else if (!opt.physicsTrace.empty()) s->OpenTrace(opt.physicsTrace, opt.traceDisplayWheels, opt.frames);
        if (opt.orbitRadius > 0.0f)
        {
            s->orbitRadius_ = opt.orbitRadius;
            s->orbitHeight_ = opt.orbitHeight;
        }
        s->cameraPitch_ = opt.cameraPitch;
        if (!opt.cameraFix.empty())
        {
            const std::vector<float>& f = opt.cameraFix;
            s->fixedCamera_ = true;
            s->fixedEye_ = DirectX::XMFLOAT3(f[0], f[1], f[2]);
            s->fixedTarget_ = DirectX::XMFLOAT3(f[3], f[4], f[5]);
            s->fixedEye2_ = f.size() == 10 ? DirectX::XMFLOAT3(f[6], f[7], f[8]) : s->fixedEye_;
            s->fixedTravel_ = f.size() == 10 ? std::max(0.0f, f[9]) : 0.0f;
        }
        s->carFinish_ = opt.noHd ? carFinish::Request::Disabled : opt.finishMode;
        screamer = s.get();
        scene = std::move(s);
        if (!opt.destruction.empty())
        {
            match = std::make_unique<DestructionMatch>();
            if (bracket && !match->SetDuel(*screamer, *bracket)) return 1;
            match->TraceImpacts(opt.simOnly > 0 || !opt.physicsTrace.empty());
            match->SetCircuitRules(opt.race.laps > 0 ? unsigned(opt.race.laps) : 2, opt.circuitRule == L"qualify");
            if (!loading.Prepare([&] { return match->Init(*screamer, opt.destruction, opt.race.autopilot, opt.seed, opt.race.inputScript); }))
            {
                LogError("Cannot create the Destruction field with these installed cars");
                return 1;
            }
        }
        // Cockpits, drivers and wipers (tools/cockpit3d.py); rain on the glass; interior camera.
        loading.Prepare([&] { screamer->LoadCockpits(opt.cockpit, opt.track); });
        const size_t manualPlayer = opt.race.manual ? size_t(std::max(0, opt.race.playerSlot)) : SIZE_MAX;
        if (!screamer->SelectGridPaint(opt.track, manualPlayer))
        {
            LogError("[s1] the selected car requires a matching second paint and cockpit");
            return 1;
        }
        if (!opt.s1SceneryLog.empty() && !screamer->OpenSceneryLog(opt.s1SceneryLog))
        {
            LogError("Cannot write the scenery log");
            return 1;
        }
        // HD sky panorama (tools/sky_hd.py): --sky-hd FILE, else <track>_skyhd.png next to it;
        // --sky-hd off: none (the Classic look).
        if (!opt.skyHdOff)
        {
            std::wstring sky = opt.skyHd;
            if (sky.empty() && !opt.track.empty())
            {
                const auto folder = std::filesystem::path(opt.track).parent_path();
                sky = (folder / (S1TrackArtStem(opt.track) + L"_skyhd.png")).wstring();
            }
            loading.Prepare([&] { screamer->LoadSkyHd(sky); });
        }
        screamer->rainMin_ = opt.rain; // the weather's rain drives the glass (EnvironmentFrame), at least --rain
        screamer->rain_ = opt.rain;
        screamer->interiorFov_ = opt.interiorFov * 3.14159265f / 180.0f;
        screamer->cockpitLodDistance_ = opt.cockpitLod;
        if (!opt.headlessDump.empty())
        {
            const int rc = RunHeadless(opt, *screamer);
            CoUninitialize();
            return rc;
        }
    }
    else if (opt.s1Menu)
    {
        // The original S1 letter-cube menu (S1-072 increment 3a): the pack's letter cube over its picture. A pack
        // without them fails here: the front end then shows the S1 page over the static scene (its flat fallback).
        std::wstring manifest = opt.s1Front;
        if (manifest.empty() && link && link->index) manifest = link->index->frontEnd;
        if (manifest.empty())
        {
            ContentIndex index;
            const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
            if (!ip.empty() && index.Load(ip)) manifest = index.frontEnd;
        }
        std::string err;
        auto s = std::make_unique<S1MenuScene>();
        if (manifest.empty() || !loading.Prepare([&] {
                return s1MenuPack.Load(manifest, &err) && s->Load(s1MenuPack, &err);
            }))
        {
            LogError("[s1-menu] no letter-cube scene (%s): %s", WideToUtf8(manifest).c_str(),
                     manifest.empty() ? "the content has no original front-end pack" : err.c_str());
            return 1;
        }
        // CAR SELECTION alone (screenshots): the race cars of --s1-cars at once (the front end's sessions add them later).
        if (!link && !opt.s1Cars.empty())
        {
            S1RaceCars cars;
            if (!LoadS1RaceCars(opt.s1Cars, cars, &err) || !s->AddCars(cars, &err))
            {
                LogError("[s1-menu] the race cars of %s: %s", WideToUtf8(opt.s1Cars).c_str(), err.c_str());
                return 1;
            }
        }
        s1MenuScene = s.get();
        scene = std::move(s);
    }
    else
    {
        auto s = std::make_unique<TestScene>();
        s->Build();
        scene = std::move(s);
    }
    if (screamer) screamer->speedFovDeg_ = opt.postFx.speedFov; // chase camera (post-processing)
    if (opt.env.lookList || !opt.env.envDump.empty()) // lighting / weather, CPU only
    {
        if (opt.env.lookList) opt.env.look.Print(stdout);
        if (opt.env.envDump.empty()) return 0;
        return DumpEnvironment(*scene, screamer, opt.env) == 0 ? 0 : 1;
    }
    std::unique_ptr<RaceSession> race; // player car / multiplayer
    // A kept S1 replay (--s1-replay, increment 6) draws its recording: no race, whatever else the arguments ask.
    if (!match && opt.race.Enabled() && !opt.coursePlayer && opt.s1Replay.empty())
    {
        if (!screamer)
        {
            LogError("--player / --host / --join need --track");
            return 1;
        }
        if (course)
        {
            LogError("Use --course-player to drive a local course");
            return 1;
        }
        race = std::make_unique<RaceSession>();
        opt.race.trackFile = opt.track; // lap records: the track file and the player's car model
        opt.race.carModel = opt.playerCar;
        // Screamer 1's NORMAL GAME race (S1-072 increment 5b): the original's race clocks (TOTAL from the line, the laps
        // at the line, BEST LAP from the lap to beat, the HUD stopped at the race's end).
        opt.race.s1Clocks = opt.s1RaceStart > 0;
        if (link && !link->backdrop && opt.race.s1Clocks && opt.race.player && opt.race.host.empty() && opt.race.join.empty())
        {
            const auto& settings = link->fe->Settings();
            opt.race.s1Assists = {settings.s1SteeringAssist, settings.s1BrakingAssist};
        }
        // The content's classic S1 driving data (src/DrivingChoice.*): a race started with a content
        // index (the installed tse.exe passes its version's) and without --driving-data takes the
        // data the index lists for its track file. The menus pass --driving-data themselves.
        // Explicit profiles already looked this up in the verified index, including the empty result.
        if (!opt.race.isolatedProfile && opt.race.drivingData.empty() && !opt.contentIndex.empty())
        {
            ContentIndex index;
            std::string err;
            if (!index.Load(opt.contentIndex, &err))
                LogWarn("[race] content index %s: %s", WideToUtf8(opt.contentIndex).c_str(), err.c_str());
            else if (!(opt.race.drivingData = index.DrivingDataFor(opt.track)).empty())
                LogInfo("[race] classic driving data of the track from the content index: %s",
                        WideToUtf8(opt.race.drivingData).c_str());
        }
        if (!loading.Prepare([&] { return race->Init(*screamer, opt.race); })) return 1;
        if (!challenge && propLayout && race->S1ClocksOn() && !screamer->BuildCourseProps(propLayout)) return 1;
    }
    else if (screamer && propLayout && !opt.s1Replay.empty() && !opt.race.drivingData.empty())
    {
        if (!RaceSession::SetUpReplayLamps(*screamer, opt.track, opt.race.drivingData) ||
            !screamer->BuildCourseProps(propLayout)) return 1;
    }
    // Screamer 1's TIME ATTACK run (increment 7a): its ghost's draws before the scene's first update.
    S1AttackFlow s1Attack;
    if (race && screamer && !race->Networked()) s1Attack.Init(opt, *screamer);
    if (opt.simOnly > 0.0 && opt.s1Intro && screamer && !race && !course) // the S1 attract cameras, headless
    {
        const int rc = RunS1AttractHeadless(opt, *screamer);
        CoUninitialize();
        return rc;
    }
    if (opt.simOnly > 0.0) // the simulation alone (no window, no GPU), same frame times as --frames
    {
        int exitCode = 0;
        // The effects' CPU side on the same frames (no flipbook, no draws): tyre contacts, engine
        // smoke and the contact events that reach them, and what they spawn (summary line).
        Effects simEffects;
        uint64_t simGround = 0; // version of the course legs' ground the effects have
        const bool simFx = screamer && opt.effects && !race;
        if (race)
        {
            // Player / network race (real time when networked) with the environment's start state:
            // road wetness (the player's and the AI's grip), lamp switch; no per-frame weather.
            const EnvironmentParams e = MakeEnvironment(opt.env, opt.startTime).Compute(*scene);
            screamer->lampsOn_ = e.headlights;
            screamer->tailLevel_ = e.look.tailLevel;
            screamer->SetWetness(e.wetness, e.look.wetGrip);
            screamer->rain_ = std::max(screamer->rainMin_, e.rain); // the car glass (feat/cockpit)
            if (e.wetness > 0.0f) LogInfo("Race: road wetness %.2f, grip x%.3f", e.wetness, screamer->GripScale());
            // Screamer 1's NORMAL GAME race (S1-072 increment 5a): its start, end and PLAY AGAIN? with their checks.
            if (opt.s1RaceStart > 0 && !race->Networked()) exitCode = RunS1RaceHeadless(opt, *screamer, *race, s1Attack);
            else exitCode = race->RunHeadless(opt.simOnly, opt.camera, opt.s2Replay ? opt.s2Replay->output : std::wstring());
            if (!opt.resultsPreview.empty()) // the results screen of this race (CPU preview)
            {
                ContentIndex index;
                const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
                const bool haveIndex = !ip.empty() && index.Load(ip);
                const RaceResults rr = race->Results();
                FrontendSettings settings;
                Frontend fe;
                fe.Init(haveIndex ? &index : nullptr, &settings, std::wstring());
                fe.EnterRace(LaunchRequest());
                fe.ShowResults(MakeResultsView(rr, *screamer, opt.track, haveIndex ? &index : nullptr, nullptr));
                fe.Tick(2.0);
                for (const RaceResultsView::Row& row : fe.Results().rows)
                    LogInfo("Results: %d  %-24s %10s  best %s", row.position, row.name.c_str(), row.time.c_str(), row.best.c_str());
                if (!MenuView::PreviewPng(fe, opt.width, opt.height, opt.menuBackdrop, opt.resultsPreview)) exitCode = 1;
            }
        }
#ifdef TSE_S2_SETUP
        else if (screamer && s2Playback)
            exitCode = RaceSession::CheckS2Replay(*screamer, *s2Playback, &opt.camera) ? 0 : 1;
#endif
        else if (screamer && !opt.s1Replay.empty()) // a kept S1 replay (increment 6), headless: its checks
        {
            exitCode = RunS1ReplayHeadless(opt, *screamer);
        }
        else
        {
            // 1/60 s frames with the environment (time of day, weather, wet driving) and the car
            // lamps along, the light list checked every frame (feat/lighting-weather), and the
            // effects fed after each scene update with the road's wetness.
            exitCode = SimOnlyLighting(
                *scene, screamer, opt.env, opt.startTime, opt.simOnly, opt.camera, [&](int i, double t, float wetness) {
                    if (!simFx) return;
                    if (i == 0)
                    {
                        simEffects.Init(*screamer);
                        simEffects.settings.quality = opt.effectsQuality;
                        simEffects.settings.test = opt.effectsTest;
                        simEffects.settings.log = opt.verbose || opt.effectsTest;
                        simEffects.settings.waterfalls = opt.waterfalls.enabled;
                        simEffects.settings.waterfallMist = opt.waterfalls.mist;
                        simEffects.settings.rainbow = opt.waterfalls.rainbow;
                    }
                    simEffects.SetWetness(wetness);
                    simEffects.settings.rain = wetness; // the falls carry more water in the rain
                    if (course) // the legs' ground grids, placed in the world (course mode)
                    {
                        uint64_t version = 0;
                        const auto& parts = course->EffectsGround(version);
                        if (version != simGround) simEffects.SetGroundParts(parts), simGround = version;
                    }
                    simEffects.Update(i == 0 ? 0.0f : 1.0f / 60.0f, t, screamer->Tyres(), screamer->Emitters(),
                                      SceneContacts(*screamer), screamer->Thrusters(), screamer->Camera(),
                                      static_cast<uint32_t>(screamer->followCar_));
                });
        }
        if (simFx) simEffects.LogSummary();
        if (course) course->LogSummary();
        if (screamer)
        {
            if (opt.traceWheelSurfaces && !screamer->FinishWheelSurfaceTrace()) exitCode = 1;
            // Every car's body as drawn stays on its chassis (the suspension's heave: a few cm).
            const ScreamerScene::BodyCheck& bc = screamer->GetBodyCheck();
            const bool ok = bc.over == 0;
            LogInfo("Body check: drawn body vs chassis mean %.1f mm, max %.1f mm (car %zu at %.2f s), %llu of %llu "
                    "car-frames beyond %.0f mm [%s]",
                    bc.samples ? 1000.0 * bc.sumM / double(bc.samples) : 0.0, 1000.0 * bc.maxM, bc.car, bc.at,
                    static_cast<unsigned long long>(bc.over), static_cast<unsigned long long>(bc.samples),
                    1000.0 * ScreamerScene::kBodyCheckLimit, ok ? "PASS" : "FAIL");
            if (!ok && exitCode == 0) exitCode = 1;
        }
        if (course && !opt.screenshot.empty()) // CPU preview of the course HUD at the last step
            RouteMap::PreviewPng(*course, opt.course, opt.startTime + static_cast<int>(opt.simOnly * 60.0) / 60.0,
                                 opt.width, opt.height, opt.screenshot, opt.noRouteArt ? L"-" : opt.routeArt);
        if (screamer) screamer->FinishDamage(); // damage cost, --damage-dump: final meshes and statistics
        if (screamer) screamer->FinishEnvDamage(); // environment damage statistics, test checks, dumps
        if (screamer && exitCode == 0) exitCode = screamer->EnvDamageExitCode();
        if (bracket)
        {
            if (bracket->InProgress()) exitCode = 1;
            CoUninitialize();
        }
        return exitCode;
    }

    // The original S1 front end of this session (S1-072): the intro over the attract race (--s1-intro),
    // or Screamer 1's main page in a menu session opened inside S1. The pack comes from --s1-front, the
    // front end's content index, or the default one.
    const bool s1Intro = opt.s1Intro && screamer != nullptr;
    const bool s1PageSession = link && link->backdrop && link->fe->InS1();
    FrontEndPack s1Pack;
    S1FrontView s1View;
    bool s1ViewOk = false;
    std::vector<S1CreditBlock> s1Credits;
    S1IntroTimeline s1Timeline;
    // A kept S1 replay of VIEW RECORDS (increment 6): its session shows the track's LOADING picture as the race does.
    const bool s1ReplaySession = !opt.s1Replay.empty() && screamer != nullptr && !race;
    const bool s1RaceStart = opt.s1RaceStart > 0 && screamer != nullptr && (opt.race.Enabled() || s1ReplaySession);
    loading.Completed(LoadStep::Grid);
    const std::string s1LoadingPicture = "LOAD" + std::to_string(S1ForwardTrack(std::max(1, opt.s1RaceStart))) + "H.PCX";
    if (s1Intro || s1PageSession || s1MenuScene || s1RaceStart || match)
    {
        std::wstring manifest = opt.s1Front;
        if (manifest.empty() && link && link->index) manifest = link->index->frontEnd;
        if (manifest.empty())
        {
            ContentIndex index;
            const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
            if (!ip.empty() && index.Load(ip)) manifest = index.frontEnd;
        }
        std::string err;
        if (manifest.empty()) LogWarn("[s1-front] no original front-end pack in the content: the intro shows no logos or credits");
        // The flat page's picture only without the letter-cube scene (whose screen backdrop shows it); the S1 NORMAL
        // GAME race's first frames: its LOADING picture.
        else if (!loading.Prepare([&] {
            const bool picture = (s1PageSession && !s1MenuScene) || (s1RaceStart && !opt.s1RaceAgain);
            return s1Pack.Load(manifest, &err) &&
                   s1View.Prepare(s1Pack, picture, &err, s1RaceStart ? s1LoadingPicture.c_str() : nullptr);
        }))
            LogWarn("[s1-front] %s: %s", WideToUtf8(manifest).c_str(), err.c_str());
        else s1ViewOk = true;
        if (s1Intro)
        {
            if (s1ViewOk) s1Credits = ParseCreditBlocks(s1Pack.TextLines("ATTR.TXT"));
            s1Timeline.Reset(s1Credits.size());
            LogInfo("[s1-intro] %zu credit blocks; the credits end at %.2f s, black at %.2f s", s1Credits.size(),
                    s1Timeline.EndTime(), s1Timeline.BlackAt());
        }
    }
    // The original attract cameras (S1-072 increment 2): the track's camera posts film the intro's race; content
    // without them keeps the stand-in view of the launch (the chase view of the last car on the grid).
    S1CameraPosts s1Posts;
    S1AttractDirector s1Director;
    bool s1Attract = false;
    if (s1Intro)
    {
        const std::wstring file = FindAttractPosts(opt);
        std::string err;
        if (file.empty()) LogWarn("[s1-attract] the content has no camera posts for this track: the intro keeps the stand-in view");
        else if (!LoadS1CameraPosts(file, s1Posts, err)) LogWarn("[s1-attract] %s: the intro keeps the stand-in view", err.c_str());
        else
        {
            s1Director.Reset(s1Posts.attract, screamer->CarCount());
            s1Attract = s1Director.Ready();
            LogInfo("[s1-attract] %s (%s); %zu cars, %zu filmed", s1Posts.Summary().c_str(), WideToUtf8(file).c_str(),
                    screamer->CarCount(), std::min(screamer->CarCount(), s1attract::kFilmedCars));
        }
    }

    // Physical pixels: avoid DWM bitmap scaling, which would blur the AA comparison.
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    // Realistic vegetation (VEG1): the classic plants instead (A/B), or the headless checks.
    if (screamer)
    {
        if (opt.trackPack.empty()) screamer->ClosePortalCorners();
        screamer->UseClassicVegetation(opt.vegClassic);
        if (opt.s1Detail == 0 && !screamer->UseLowDetail())
            LogInfo("S1 LOW: old track without a static layout. Regenerate local content for reduced scenery.");
        if (opt.checkVeg)
            return screamer->CheckVegetation(float(opt.width) / float(opt.height), 180.0, 1.0, WideToUtf8(opt.vegPath),
                                             float(opt.height));
    }

    // The window, Streamline and the device: this run's own, or the front end's (made by its first
    // session and kept for the next ones: menu backdrop, races).
    std::unique_ptr<Platform> ownPlatform;
    if (!platform)
    {
        ownPlatform = std::make_unique<Platform>();
        platform = ownPlatform.get();
    }
    if (link) link->loaded = true;
    if (!platform->ready)
    {
        // Open the window on a monitor driven by the GPU that renders. A monitor on another GPU
        // (e.g. the iGPU of a hybrid laptop) gets every frame through a cross-adapter copy, which
        // was measured to drop one frame every ~1.75 s here.
        RECT renderOutput = {};
        GpuAdapterInfo renderGpu;
        const bool onRenderGpu = Device::FindRenderOutput(opt.adapter, renderOutput, renderGpu);
        if (onRenderGpu)
            LogInfo("Window placed on the monitor of %s", WideToUtf8(renderGpu.name).c_str());
        else
            LogWarn("%s drives no monitor: frames are copied to another GPU's display (possible stutter)",
                    WideToUtf8(renderGpu.name).c_str());
        platform->hwnd = CreateAppWindow(opt.width, opt.height, onRenderGpu ? &renderOutput : nullptr, opt.fullscreen, opt.splitParent, opt.race.splitSeat);

        // Streamline must be initialized before the device is created.
        StreamlineDlss& sl = platform->dlss;
        // The driver can take hundreds of milliseconds to open. Service the window
        // during setup, keeping swap-chain creation on the thread that owns the HWND.
        loading.Prepare([&] {
            // DLSS is the only requested plugin. On hybrid systems the selected
            // renderer can differ from both the preferred GPU and the display.
            if (!opt.noStreamline && renderGpu.IsNvidia()) sl.Initialize(GetExecutableDir(), opt.verbose);

            DeviceCallbacks callbacks;
            callbacks.forceRaster = opt.forceRaster;
            callbacks.allowUmaDxr = opt.allowUmaDxr;
            if (sl.Initialized())
            {
                // slSetD3DDevice must run before any hooked call (queue / swap chain creation).
                callbacks.onDeviceCreated = [&sl](ID3D12Device* d, const GpuAdapterInfo& a) { sl.AttachDevice(d, a.luid); };
                callbacks.upgradeInterface = [&sl](void** iface) { return sl.UpgradeInterface(iface); };
            }
            platform->device.gpuBasedValidation = opt.gpuValidation;
            platform->device.InitAdapter(opt.adapter, opt.debugLayer, callbacks);
        }, link != nullptr);
        platform->device.InitDisplay(platform->hwnd, opt.waitable);
        LogInfo("DLSS status: %s", opt.noStreamline ? "disabled by --no-streamline" :
                !renderGpu.IsNvidia() ? "unavailable on selected adapter" : sl.Status().c_str());
        platform->ready = true;
        if (link) loading.Begin(platform->device, LoadingScreen::View::Start);
    }
    HWND hwnd = platform->hwnd;
    StreamlineDlss& dlss = platform->dlss;
    Device& device = platform->device;
    bool enhancedAudio = opt.enhancedAudio;
    auto configureDriving = [&](const FrontendSettings& settings) {
        enhancedAudio = opt.enhancedAudio || settings.enhancedAudio;
        if (match) match->SetWindow(hwnd, settings);
        if (race) race->SetWindow(hwnd, settings);
        if (course) course->SetWindow(hwnd, settings);
    };
    if (link) configureDriving(link->fe->Settings());
    else if (opt.profileSettings) configureDriving(*opt.profileSettings);
    else if (race || course || match)
    {
        FrontendSettings settings;
        if (!opt.settingsFile.empty()) settings.Load(opt.settingsFile);
        configureDriving(settings);
    }

    // Time of day and weather: lighting, sky, fog, car lamps, rain (EnvironmentTools.cpp).
    EnvironmentFrame lighting;
    const bool lowEffects = opt.effectsQuality == EffectsQuality::Low;
    if (screamer && RenderFallback::LimitLampGroups(device.SharedMemory(), lowEffects, opt.env.look.lightCarsGiven))
    {
        opt.env.look.lightCars = 2.0f;
        LogInfo("Low effects on shared memory: two nearest light groups (--look lightCars=5 for full lighting)");
    }
    loading.Completed(LoadStep::Art);
    CameraMode cameraMode = opt.camera;
    loading.Prepare([&] {
        lighting.Init(opt.env, opt.startTime, *scene, screamer);
        if (screamer) screamer->SetScenery(race ? 0.0 : opt.startTime, opt.s1Detail);
        scene->Update(race ? 0.0 : opt.startTime, cameraMode);
    });
    loading.Completed(LoadStep::Lighting);

    // See-through check (--hole-check): the renderer draws a wrapper of the scene (magenta
    // background, no fog, track or cars only, automatic camera sweep); every frame is counted.
    std::unique_ptr<HoleCheckScene> hole;
    if (screamer && !opt.holeCheck.empty())
    {
        hole = std::make_unique<HoleCheckScene>(
            *screamer, opt.holeCheck == L"cars" ? HoleCheckScene::Mode::Cars : HoleCheckScene::Mode::Track,
            opt.holeCheckStep, opt.holeCheckLook, opt.holeCheckCar, opt.holeCheckBody);
        const int views = static_cast<int>(hole->ViewCount());
        if (!opt.holeCheckLook && opt.view == DebugView::Color) opt.view = DebugView::Coverage;
        if (views == 0)
        {
            LogError("Hole check has no views; check --hole-check-car against the loaded car slots");
            return 1;
        }
        if (opt.frames <= 0) opt.frames = opt.holeCheckHold ? 60 : std::max(1, views - opt.holeCheckFrom);
        LogInfo("Hole check (%s): %zu views, %d frames", WideToUtf8(opt.holeCheck).c_str(), hole->ViewCount(),
                opt.frames);
    }
    size_t holeViews = 0, holePixels = 0, holePngs = 0, holeWorst = 0, holeSamples = 0;
    std::string holeWorstName;

    Renderer renderer;
    // Build the smoke flipbook before the large scene uploads and ray-tracing builds.
    // Several seconds of CPU work after them can leave the GPU idle until the first race frames.
    Effects effects;
    uint64_t effectsGround = 0; // version of the course legs' ground the effects have
    EffectsRenderer effectsRenderer;
    if (screamer)
    {
        loading.Prepare([&] { effects.Init(*screamer); });
        effects.settings.enabled = opt.effects && !hole; // no smoke over the hole check's images
        effects.settings.quality = opt.effectsQuality;
        effects.settings.test = opt.effectsTest;
        effects.settings.log = opt.verbose || opt.effectsTest;
        effects.SetWetness(opt.wetness); // then every frame from the Environment (rain, --wetness)
        effects.settings.waterfalls = opt.waterfalls.enabled;
        effects.settings.waterfallMist = opt.waterfalls.mist;
        effects.settings.rainbow = opt.waterfalls.rainbow;
        if (opt.wetness > 0.0f) LogInfo("Effects: road wetness %.2f", opt.wetness);
        effectsRenderer.flipbookQuality = opt.effectsQuality;
        effectsRenderer.dumpDir = opt.effectsDump;
        effectsRenderer.SetSource(&effects);
        loading.Prepare([&] { renderer.InitEffects(device, effectsRenderer); });
    }
    loading.Completed(LoadStep::Effects);

    // Post-processing (src/PostFx.*), before Init (its targets are sized for the blur radius); none
    // over the hole check's counted images.
    renderer.postFx.settings = opt.postFx;
    renderer.postFx.flipHorizontal = opt.race.effects.horizontal;
    renderer.postFx.flipVertical = opt.race.effects.vertical;
    if (hole) renderer.postFx.settings.enabled = false;
    LogInfo("%s", PostFxSummary(renderer.postFx.settings).c_str());
    // A streamed course uses each leg's classic plants. The first leg's VEG1 is not shared.
    const auto* vegetation = screamer && !course ? screamer->Vegetation() : nullptr;
    loading.Prepare([&] {
        renderer.Init(device, dlss, *scene, vegetation, !opt.noGrass, opt.verbose || !opt.frameLog.empty());
    });
    loading.Completed(LoadStep::Renderer);
    renderer.debugView = opt.view;
    renderer.textureFilter = !opt.nearestTexels;
    renderer.rtShadows = !opt.noRaytracing;
    renderer.rtReflections = !opt.noReflections;
    renderer.wetness = opt.wetness;
    renderer.glass = !opt.noGlass;
    renderer.hdTextures = !opt.noHd;
    renderer.waterfalls = opt.waterfalls;
    renderer.animateTextures = !opt.noAnim;
    renderer.interpolateTextures = screamer && !course && screamer->HasS1Scenery() && !opt.originalAnim;
    // One wind (the Environment's): direction and gusts for the trees, grass, smoke and spray; the
    // trees keep at least their track's sway (VEG1 default) unless the wind is forced (--wind, V).
    const WindParams trackWind = renderer.wind;
    uint64_t courseSkyVersion = 0; // course: blended panorama the sky mask was taken from
    renderer.verboseVegetation = opt.verbose;
    renderer.grassFar = !opt.noGrassFar;
    renderer.grassGround = !opt.noGrassGround;
    renderer.vegImpostors = !opt.noImpostors;
    renderer.vegFades = !opt.noVegFades;

    // Overlay after upscaling: HUD and tyre smoke (original content only).
    FontAtlas font;
    HudArt hudArt; // original HUD graphics (tools/hud_assets.py), merged into the font texture
    Hud hud;
    OverlayFrame overlay;
    RouteMap routeMap; // course: route map, clock and fork panel (route_map.txt next to course.txt)
    RouteArt routeArt; // course: illustrated map, progress map and node medallions (tools/route_art.py)
    RouteSelect routeSelect; // --route-set select: the world-route selection screen over the test scene
    const bool selecting = routeSelecting && !course && routeSelect.Load(RouteSelect::DefaultFile());
    if (course)
    {
        const size_t slash = opt.course.find_last_of(L"/\\");
        routeMap.Load((slash == std::wstring::npos ? std::wstring() : opt.course.substr(0, slash + 1)) + L"route_map.txt");
        const std::wstring artPath = RouteArt::Find(opt.course, opt.routeArt);
        if (!opt.noRouteArt && !routeArt.Load(artPath))
            LogInfo("Route art: none for this course (%s), vector map", WideToUtf8(artPath).c_str());
        hud.course = true; // no laps: no lap counter, lap times or track map
    }
    bool showHud = !opt.noHud;
    MenuInput matchPad;
    hud.SetFlat(opt.hudFlat);
    MenuView menuView; // the front end's screens over this session (menus, pause, results)
    MenuPointer pointer;
    SetupJob setupJob;
    if ((screamer || link || s1MenuScene) && loading.Prepare([&] { return font.Build(64); }))
    {
        loading.Prepare([&] {
            // The route art first: HudArt appends below it and keeps its rows (pixel rectangles).
            if (routeArt.Loaded()) routeArt.MergeInto(font);
            if (link) menuView.Init(font, link->fe->NeedsSetup()); // HudArt::MergeInto rescales the glyphs
            // The S1 front end's atlas, palette ramps (and the main page's picture): its uv follow the final
            // texture size, so later merges may append below it.
            if (s1ViewOk && !s1View.MergeInto(font)) s1ViewOk = false;
            if (screamer && !s1Intro)
            {
                // The installed set selects the atlas and radar together. Direct launches can
                // still find a standalone table beside the track without a content index.
                ContentIndex own;
                const auto* index = opt.track.empty() ? nullptr : SessionIndex(opt, link, own);
                const auto table = index ? index->HudFor(opt.track) : std::wstring();
                if (hudArt.Load(!opt.track.empty() ? opt.track : opt.course, table) && hudArt.MergeInto(font))
                    hud.SetArt(&hudArt);
            }
            renderer.InitOverlay(font);
            routeMap.SetArt(&routeArt);
            routeMap.progressTopRight = hud.OriginalArt(); // the original HUD's radar is bottom left
        });
    }
    else if (frontDiag && font.Build(64)) // --s1-front-diag: the pack's atlas, ramps and picture
    {
        if (!frontOverlay.MergeInto(font)) return 1;
        renderer.InitOverlay(font);
    }
    else if (selecting && font.Build(64)) // route selection screen: the HUD font (and the routes' maps)
    {
        routeSelect.LoadArt();
        routeSelect.MergeArt(font);
        renderer.InitOverlay(font);
    }
    loading.Completed(LoadStep::Overlay);
    if (opt.flipJitter) renderer.jitterSignDlss = -1.0f;
    UpscaleMode wanted = opt.modeGiven ? opt.mode : (dlss.Available() ? UpscaleMode::DLAA : UpscaleMode::Off);
    renderer.SetMode(wanted);
    auto renderFallback = [&] {
        return RenderFallback::Detect(device.LightingPath(), opt.noStreamline,
                                      dlss.Available(), wanted != renderer.Mode());
    };
    const RenderFallback initial = renderFallback();
    if (initial.lighting) LogInfo("Rendering: %s", initial.lighting);
    if (initial.upscaling) LogInfo("Rendering: %s", initial.upscaling);

    bool vsync = opt.vsync;
    bool paused = opt.paused;
    double simTime = opt.startTime;
    double s2Elapsed = 0.0;
    MusicPlayer music; // starts with the race (src/Music.h)
    S1Stereo stereo;
    if (link && s1ViewOk) music.SetLevels(link->fe->S1Prof().stereo);
    if (s1Intro) music.SetFade(0.0f); // the intro brings the song up with the picture
    // A player / network race starts the music with its countdown (the original starts the CD at
    // the race start); the AI race and the course start it now. At the finish (the local player's,
    // or the course over) it crossfades to the menu music.
    const bool musicScripted = opt.frames > 0 || opt.seconds > 0.0;
    bool musicStarted = false, musicFinished = false;
    // Screamer 1's menu pages play the original menu's sounds (S1-072 increment 3b): the player runs for them even
    // with the music off, and mixes them under the music. --audio-capture (with --frames): the mix goes to a WAV.
    const bool audioOffline = !opt.audioCapture.empty() && opt.frames > 0;
    std::vector<S1SoundRow> s1SoundTable;
    bool s1Sounds = false;
    MusicOptions musicOptions = opt.music;
    if (s1ViewOk && !match) musicOptions.front = &s1Pack;
    const bool propSounds = s1RaceStart && screamer && screamer->PropLayout();
    const bool engineSound = match || (s1RaceStart && race && race->S1ClocksOn());
    bool engineReady = false;
    S1RaceAudio raceAudio;
    const bool raceEffects = match || s1Intro || s1ReplaySession || (s1RaceStart && race && !race->Networked());
    bool raceSounds = false;
    musicOptions.effects = (s1PageSession || s1MenuScene || propSounds || engineSound || raceEffects) && s1ViewOk;
    const bool delayedAudio = race || s1ReplaySession;
    const bool titleMusic = !delayedAudio && (s1Intro || (link && link->backdrop));
    // Reading the tables and decoding a whole bank on the first countdown frame
    // stalls the render thread. Prepare them now, but keep the race clock stopped.
    music.Prepare(musicOptions, titleMusic ? std::wstring() : opt.track, musicScripted);
    auto prepareEffects = [&] {
        if (!musicOptions.effects) return;
        std::string err;
        if (raceEffects)
        {
            raceSounds = raceAudio.Load(s1Pack, opt.track, music, opt.frames > 0 ? opt.seed : GetTickCount());
            if (raceSounds && !match) return;
            if (!raceSounds) LogInfo("[s1-race] no race sound tables, using the earlier pack's effects");
        }
        if (engineSound)
        {
            engineReady = LoadS1EngineSound(s1Pack, music, &err);
            if (!engineReady) LogWarn("[race] no engine sound: %s", err.c_str());
        }
        if (propSounds)
        {
            s1Sounds = LoadS1PropSounds(s1Pack, music, &err);
            if (!s1Sounds) LogWarn("[race] no course object sounds: %s", err.c_str());
        }
        if (engineSound || propSounds || raceEffects) return;
        s1Sounds = LoadS1MenuSounds(s1Pack, music, s1SoundTable, &err);
        if (s1Sounds) LogInfo("[s1-menu] the original menu sounds: MENU1-9 and MENU.DTR's SOUND_FX (%zu rows)", s1SoundTable.size());
        else LogWarn("[s1-menu] no menu sounds: %s", err.c_str());
    };
    prepareEffects();
    auto startMusic = [&] {
        if (music.Active()) music.RestartRace();
        else music.StartPrepared(audioOffline);
        musicStarted = true;
    };
    if (!delayedAudio) startMusic();
    if (opt.viewDistance > 0.0f)
    {
        renderer.SetViewDistance(opt.viewDistance);
        LogInfo("View distance: the scene is drawn to %.1f m along the view axis (--view-distance)", opt.viewDistance);
    }
    if (s1RaceStart)
    {
        const char* level = opt.s1Detail == 0 ? "LOW" : opt.s1Detail == 1 ? "MID" : "HI";
        LogInfo("[s1-race] DETAIL %s, track %d, moving scenery %s, %s", level, opt.s1RaceStart,
                opt.s1Detail == 0 ? "off" : "on", opt.viewDistance > 0.0f ? "limited distance" : "full distance");
    }
    auto applyResize = [&] {
        if (g_window.resized)
        {
            g_window.resized = false;
            if (device.Resize(g_window.width, g_window.height)) renderer.OnDisplayResized();
        }
    };
    loading.Complete();
    if (screamer && !s1MenuScene)
    {
        // A resize pending during loading must be applied before the final targets are prepared.
        MSG size;
        while (PeekMessageW(&size, hwnd, WM_SIZE, WM_SIZE, PM_REMOVE))
        {
            if (size.message == WM_QUIT) { PostQuitMessage(int(size.wParam)); break; }
            DispatchMessageW(&size);
        }
        applyResize();
        renderer.PrepareRace(*scene, lighting.params, race ? 0.0f : float(opt.startTime));
    }
    if (opt.gpuTimings) renderer.gpuTimings.Init(device, opt.gpuCountdownTimings);
    LARGE_INTEGER freq, last, titleTime;
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&last);
    titleTime = last;
    uint64_t framesSinceTitle = 0;
    // Frames and the video run on over the front end's sessions (--frames, --record).
    int& frame = platform->frame;
    const int sessionFirstFrame = frame;
    int exitCode = 0;
    const bool recording = !opt.record.empty();
    VideoWriter& video = platform->video;
    // Front end: the menus of this session, the race's results, how it ends.
    double finishedAt = -1.0; // sim time the local player finished / the course was over
    bool resultsShown = false;
    bool endAfterFrame = false; // a loading screen is drawn, then the session ends
    if (link)
    {
        if (platform->runStart < 0.0)
        {
            LARGE_INTEGER c;
            QueryPerformanceCounter(&c);
            platform->runStart = double(c.QuadPart) / double(freq.QuadPart);
        }
        g_menuRaw.Clear();
        if (link->fe->Active()) renderer.ResetHistory();
    }
    std::vector<uint8_t> capturePixels, videoPixels;
    bool screenshotSaved = false;
    FrameStalls stalls;
    stalls.captureFence = opt.gpuCountdownTimings && renderer.gpuTimings.Pending();
    FrameStalls* timings = opt.frameLog.empty() ? nullptr : &stalls;
    std::vector<float> frameTimesMs; // real-time frame pacing statistics
    std::vector<double> frameSimTimes; // sim time of each entry of frameTimesMs
    const double runStart = link ? platform->runStart : double(last.QuadPart) / double(freq.QuadPart);
    double menuDt = 1.0 / 60.0;  // last frame's step, for the menu input's auto-repeat
    bool menuPaused = false;     // the pause menu paused the race
    // S1 intro: its own input (the original's skip keys; standalone runs) and the camera cut check;
    // S1 main page: its fade-in when the session opens on it.
    MenuInput s1Input;
    S1IntroFrame s1Frame = s1Timeline.At(0.0);
    DirectX::XMFLOAT3 s1LastEye = {};
    bool s1HaveEye = false;
    float s1PageFade = s1PageSession && Frontend::IsS1Page(link->fe->Screen()) ? 0.0f : 1.0f;
    // The original letter-cube menu (S1-072 increment 3a): its model, the page it shows, how it got there.
    S1MenuModel s1MenuModel;
    ScreenId s1MenuPageId = ScreenId::Title;
    int s1MenuEntries = -1;
    bool s1MenuWasPage = false;
    const std::vector<std::string> s1MenuWords = s1MenuScene && s1ViewOk ? s1Pack.TextLines("MENU.TXT") : std::vector<std::string>();
    if (s1MenuScene) renderer.ResetHistory();
    // ENTER YOUR NAME and TRACK SELECTION in the same scene (S1-072 increment 4a): their models, the screen the scene
    // showed last (a new one opens its model), the picture uploaded last.
    S1NameRing s1Ring;
    S1TrackRow s1Row;
    const std::vector<std::string> s1TrackWords = s1MenuScene && s1ViewOk ? S1TrackNames(s1Pack.TextLines("TRACKDAT.TXT"))
                                                                        : std::vector<std::string>();
    ScreenId s1SceneShown = ScreenId::Title;
    uint32_t s1BackdropVersion = s1MenuScene ? s1MenuScene->BackdropVersion() : 0u;
    // CAR SELECTION (S1-072 increment 4b): the row's model, and the race cars of the chosen track's content, read on a
    // worker thread from the moment NORMAL GAME opens its name ring (the .scrm and its HD atlas are large: about two
    // seconds of reading and decoding) and added to the scene at the car row's first, black frame (the scene uploaded
    // again there, as the original goes black at the key). Ray-traced shadows and the paint's reflections on that
    // screen only.
    S1CarRow s1CarRow;
    struct S1CarsResult
    {
        std::shared_ptr<S1RaceCars> cars;
        std::string error;
        double seconds = 0.0;
    };
    std::wstring s1CarsJobTrack;
    std::future<S1CarsResult> s1CarsJob;
    auto startCarsJob = [&](const std::wstring& track) {
        if (track.empty() || (s1CarsJob.valid() && s1CarsJobTrack == track)) return;
        if (s1CarsJob.valid()) s1CarsJob.wait(); // another track's: let it end first
        s1CarsJobTrack = track;
        s1CarsJob = std::async(std::launch::async, [track] {
            SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
            const HRESULT co = CoInitializeEx(nullptr, COINIT_MULTITHREADED); // WIC decodes the HD atlas
            LARGE_INTEGER f, a, b;
            QueryPerformanceFrequency(&f);
            QueryPerformanceCounter(&a);
            S1CarsResult r;
            r.cars = std::make_shared<S1RaceCars>();
            if (!LoadS1RaceCars(track, *r.cars, &r.error)) r.cars.reset();
            QueryPerformanceCounter(&b);
            r.seconds = double(b.QuadPart - a.QuadPart) / double(f.QuadPart);
            if (SUCCEEDED(co)) CoUninitialize();
            return r;
        });
        LogInfo("[s1-menu] reading the race cars of %s in the background", WideToUtf8(track).c_str());
    };
    bool s1CarsPending = false; // the car row's first frame was drawn black: its cars are added on the next one
    std::wstring s1CarsFailed;  // a track whose cars could not be read: not tried again in this session
    const bool rtShadowsMenu = renderer.rtShadows, rtReflectionsMenu = renderer.rtReflections;
    // Screamer 1's NORMAL GAME race (increment 4b): its LOADING picture held until the race's frames are steady, its
    // 0.5 s fade-out, then the race fading in over 0.5 s, picture and sound; the race's clock starts with the fade-in.
    S1RaceStart s1Start;
    std::string s1LoadingWord;
    if (s1RaceStart && (race || s1ReplaySession) && s1ViewOk)
    {
        const std::vector<std::string> words = s1Pack.TextLines("MENU.TXT");
        s1LoadingWord = s1words::kLoading < words.size() ? words[s1words::kLoading] : std::string();
        s1Start.Begin(opt.frames > 0, !opt.s1RaceAgain);
        if (opt.s1RaceAgain)
            LogInfo("[s1-race] PLAY AGAIN?'s YES: black until the race is ready, then its %.1f s fade-in (no LOADING)",
                    s1loading::kRaceFadeIn);
        else
            LogInfo("[s1-race] LOADING (track %d's picture) until the race is ready, then its %.1f s fade-out and the race's "
                    "%.1f s fade-in", opt.s1RaceStart, s1loading::kFadeOut, s1loading::kRaceFadeIn);
    }
    S1RaceStart::Phase s1StartPhase = s1Start.GetPhase();
    // Its start lights, end screen, end camera and PLAY AGAIN? (increment 5a): the user's GAME.TXT, the track's replay posts.
    S1RaceFlow s1Flow;
    std::vector<std::string> s1GameText;
    // Screamer 1's replay (increment 6, src/S1Replay.h): the race recorded frame by frame as drawn; after a finished race's
    // end screen the race stops, fades out, and the whole race is shown again on the replay posts with the blinking R (ESC:
    // PLAY AGAIN?, its end: PLAY AGAIN?); a kept replay of VIEW RECORDS (--s1-replay) plays after its LOADING picture (ESC or
    // its end: the way out to the records screen).
    S1Replay s1Rec;
    S1ReplayRun s1Run;
    S1ReplayCamera s1ReplayCam;
    bool s1RecSaved = false, s1ReplayOverSeen = false, s1ReplayFailed = false;
    double s1OverClock = 1e9;
    if (s1RaceStart && (race || s1ReplaySession))
    {
        if (s1ViewOk) s1GameText = s1Pack.TextLines("GAME.TXT");
        ContentIndex own;
        if (s1ReplaySession)
        {
            std::string err;
            if (!s1Rec.Load(opt.s1Replay, &err) || s1Rec.CarCount() != screamer->CarCount() ||
                !screamer->MatchesProps(s1Rec.header))
            {
                LogError("[s1-replay] %s: %s (refused)", WideToUtf8(opt.s1Replay).c_str(),
                         err.empty() ? "the cars or course objects differ" : err.c_str());
                s1ReplayFailed = true;
                s1Rec.Clear();
            }
            else
                LogInfo("[s1-replay] %s: %zu frames over %.2f s, the player in slot %d", WideToUtf8(opt.s1Replay).c_str(), s1Rec.Frames(),
                        s1Rec.Length(), s1Rec.header.playerSlot);
        }
        else
            s1Rec.header = S1RaceReplayHeader(opt, *screamer, SessionIndex(opt, link, own), link ? link->launched.trackId : std::string(),
                                              link && !link->launched.playerName.empty() ? link->launched.playerName
                                                                                        : std::string(S1Profile::kFreshName));
        const std::wstring file = FindAttractPosts(opt);
        S1CameraPosts posts;
        std::string err;
        if (!file.empty() && LoadS1CameraPosts(file, posts, err) && !posts.replay.empty())
        {
            s1Flow.camera.Reset(posts.replay);
            s1Flow.cameraReady = true;
            s1ReplayCam.Reset(posts.replay);
        }
        else LogWarn("[s1-race] no replay posts for the end camera (%s): the race's own camera stays", err.c_str());
        LogInfo("[s1-race] start lights %s; end screen %s; %zu replay posts", s1View.HasRaceArt() ? "from the pack" : "of the HUD",
                s1View.HasRaceArt() && !s1GameText.empty() ? "from the pack" : "not drawn (the pack has no race-screen art)",
                posts.replay.size());
    }
    int s1RaceFrame = 0; // the race session's frames (the end's frame count)

    // Keep an explicit command-line camera until the player requests a race view.
    const bool s1Keys = race && !race->Networked() &&
                        (s1RaceStart || DrivingChoiceIsS1Track(DrivingChoiceTrackStem(opt.track)));
    int fittedModel = -1, fittedMirrors = 0;
    MirrorTargets mirrorTargets;
    const MirrorTarget* preview = nullptr;
    S1RaceView raceView;
    bool usingRaceView = false;
    if (s1Keys && link)
    {
        raceView = link->fe->S1Prof().raceView;
        usingRaceView = race->SelectS1Camera(raceView.Camera(), true);
        hud.radarZoom = raceView.radar;
    }
    uint32_t cameraResets = race ? race->CameraResets() : 0;

    // Retain the posts, art, replay metadata and track resources from the first start.
    // The frontend has already chosen the next lap to beat and the ghost's grid place.
    const S1RaceFlow initialFlow = s1Flow;
    const S1ReplayCamera initialReplayCam = s1ReplayCam;
    const S1ReplayHeader initialHeader = s1Rec.header;
    const Hud initialHud = hud;
    auto retryS1 = [&](Frontend& fe) {
        if (!race || !screamer || !s1RaceStart || !s1ViewOk || fe.Screen() != ScreenId::S1PlayAgain ||
            fe.S1Question().Chosen() != S1PlayAgain::Choice::Yes) return false;
        const LaunchRequest& next = fe.Launch();
        Options again;
        if (next.s1Track != link->launched.s1Track || next.kind != link->launched.kind ||
            !ParseArgList(next.args, again) || !again.s1RaceAgain || again.track != opt.track ||
            !race->RestartS1(again.race.s1LapToBeat, again.race.gridLine, link->autopilot)) return false;
        opt.race.s1LapToBeat = again.race.s1LapToBeat;
        opt.race.gridLine = again.race.gridLine;
        s1Attack.Retry(*screamer);
        link->launched = next;
        fe.EnterRace(link->launched);
        s1Rec.Clear();
        s1Rec.header = initialHeader;
        s1Flow = initialFlow;
        s1Run = S1ReplayRun{};
        s1ReplayCam = initialReplayCam;
        s1RecSaved = s1ReplayOverSeen = s1ReplayFailed = false;
        s1OverClock = 1e9;
        finishedAt = -1.0;
        resultsShown = false;
        s1RaceFrame = 0;
        s1Start.Retry();
        s1StartPhase = s1Start.GetPhase();
        simTime = 0.0;
        effects.Reset();
        lighting = EnvironmentFrame{};
        lighting.Init(opt.env, opt.startTime, *scene, screamer);
        screamer->SetScenery(0.0, opt.s1Detail);
        cameraMode = opt.camera;
        scene->Update(0.0, cameraMode);
        hud = initialHud;
        musicStarted = musicFinished = false;
        if (s1Keys) fe.SaveS1RaceView(raceView);
        hud.radarZoom = raceView.radar;
        usingRaceView = race->SelectS1Camera(raceView.Camera(), true);
        cameraResets = race->CameraResets();
        renderer.ResetHistory();
        g_menuRaw.Clear();
        g_window.keys.clear();
        LogInfo("[s1-race] PLAY AGAIN? YES in place at frame %d, grid line %d, previous recording cleared",
                frame - sessionFirstFrame, opt.race.gridLine);
        return true;
    };

    bool running = true;
    while (running)
    {
        MSG msg;
        while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE))
        {
            if (msg.message == WM_QUIT) running = false;
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        if (!running) break;

        // The S1 intro takes only the original's skip keys: ESC, ENTER, SPACE or a pad button (and the
        // recording script's actions); the rest of the keys do nothing meanwhile.
        if (s1Intro)
        {
            bool skip = g_menuRaw.clicks > 0;
            if (link)
            {
                LARGE_INTEGER nowC;
                QueryPerformanceCounter(&nowC);
                const double tScript = opt.frames > 0 ? frame / 60.0 : double(nowC.QuadPart) / double(freq.QuadPart) - runStart;
                while (link->scriptPos < link->script.size() && link->script[link->scriptPos].t <= tScript)
                {
                    const MenuScriptLine& l = link->script[link->scriptPos++];
                    if (l.verb == "autopilot") link->autopilot = true;
                    else if (!ScriptEvents(l).empty()) skip = true;
                }
            }
            MenuInput& in = link ? link->input : s1Input;
            for (const MenuEvent& e : in.Poll(g_menuRaw, hwnd, nullptr, true, false, false, menuDt))
                if (e.action == MenuAction::Accept || e.action == MenuAction::Back || e.action == MenuAction::Pause ||
                    (e.action == MenuAction::Char && e.ch == ' '))
                    skip = true;
            if (skip && s1Timeline.Skip()) LogInfo("[s1-intro] skipped at %.2f s", s1Timeline.Time());
            g_window.keys.clear();
        }
        // Front end: the menu script (recordings), the menu input (keys with repeat, characters,
        // mouse, pad), the commands; a menu that is up takes the keys from the game.
        // A live S1 race keeps the renderer and music device while the stereo owns input.
        const bool panelKey = std::find(g_window.keys.begin(), g_window.keys.end(), unsigned('P')) != g_window.keys.end();
        const bool canOpen = s1Keys && s1RaceStart && s1ViewOk && !s1Intro && !s1ReplaySession &&
                             !s1Run.Active() && !s1Flow.end.Active() && (!s1Start.Active() || s1Start.RaceRuns()) &&
                             (!link || (!link->fe->Active() && link->fe->InRace())) && !paused;
        // Shared Settings temporarily covers the stereo. Keep its selection and
        // unsaved levels until Play or Back actually dismisses the panel.
        if ((stereo.open && !(link && link->fe->Active())) || (panelKey && canOpen))
        {
            if (!stereo.open)
            {
                stereo = music.OpenStereo();
                LogInfo("[stereo] open at race clock %.3f, %zu tracks", race->Clock(), stereo.numbers.size());
                g_menuRaw.Clear();
            }
            else
            {
                stereo.elapsed += menuDt;
                const auto f = S1Frame::For(device.Width(), device.Height());
                g_menuRaw.FilterPointer(hwnd && GetForegroundWindow() == hwnd);
                if (g_menuRaw.rightClicks) stereo.open = false;
                else if (g_menuRaw.moved || g_menuRaw.clicks)
                {
                    const auto x = g_menuRaw.clicks ? g_menuRaw.clickX : g_menuRaw.mouseX;
                    const auto y = g_menuRaw.clicks ? g_menuRaw.clickY : g_menuRaw.mouseY;
                    const int hit = S1Stereo::Hit((x - f.x0) / f.sx, y / f.sy);
                    if (hit >= 0)
                    {
                        stereo.focus = hit;
                        if (g_menuRaw.clicks) stereo.Activate();
                    }
                }
                g_menuRaw.clicks = 0;
                MenuInput& in = link ? link->input : s1Input;
                for (const MenuEvent& e : in.Poll(g_menuRaw, hwnd, nullptr, true, false, false, menuDt))
                {
                    if (!stereo.open) break;
                    if (e.action == MenuAction::Settings && link)
                    {
                        link->fe->Handle(e);
                        if (link->fe->Active())
                        {
                            menuPaused = true;
                            LogInfo("[stereo] settings at race clock %.3f", race->Clock());
                            break;
                        }
                    }
                    switch (e.action)
                    {
                    case MenuAction::Left: stereo.Move(-1); break;
                    case MenuAction::Right: stereo.Move(1); break;
                    case MenuAction::Up: stereo.Adjust(1); break;
                    case MenuAction::Down: stereo.Adjust(-1); break;
                    case MenuAction::Accept: stereo.Activate(e.repeat); break;
                    case MenuAction::Back:
                    case MenuAction::Pause: stereo.open = false; break;
                    default: break;
                    }
                }
                if (panelKey && !menuPaused) stereo.open = false;
                if (!stereo.open)
                {
                    music.CloseStereo(stereo);
                    if (link) link->fe->SaveStereo(stereo.levels);
                    LogInfo("[stereo] resume at race clock %.3f, levels %d/%d/%d", race->Clock(),
                            stereo.levels[0], stereo.levels[1], stereo.levels[2]);
                }
            }
            paused = stereo.open;
            race->SetInputBlocked(stereo.open);
            g_window.keys.clear();
        }
        else if (link && !s1Intro)
        {
            Frontend& fe = *link->fe;
            // Make the fitted cockpit available from the starting grid, in any driving view.
            const bool canAdjust = (s1Keys || (match && !match->Damage().Get(0).disabled)) &&
                screamer && menuView.Ready() && fe.InRace() &&
                !screamer->dashboardFree_ && screamer->HasDashboard() &&
                !s1ReplaySession && !s1Run.Active() && !s1Flow.end.Active() && (!race || !race->HudInfo().finished) &&
                !(s1Start.Active() && !s1Start.RaceRuns());
            if (canAdjust)
            {
                const int model = int(screamer->OriginalModel(screamer->followCar_));
                if (fittedModel != model)
                {
                    fittedModel = model;
                    fittedMirrors = screamer->CockpitMirrors(&mirrorTargets);
                }
            }
            fe.SetCockpit(canAdjust ? fittedModel : -1, fittedMirrors);
            LARGE_INTEGER nowC;
            QueryPerformanceCounter(&nowC);
            const double tScript = opt.frames > 0 ? frame / 60.0 : double(nowC.QuadPart) / double(freq.QuadPart) - runStart;
            // No new menu over the race's LOADING picture or the black restart.
            const bool s1Waiting = s1Start.Active() && !s1Start.RaceRuns();
            auto blocked = [s1Waiting](MenuAction a) {
                return s1Waiting && (a == MenuAction::Pause || a == MenuAction::Settings);
            };
            while (link->scriptPos < link->script.size() && link->script[link->scriptPos].t <= tScript)
            {
                const MenuScriptLine& l = link->script[link->scriptPos++];
                if (l.verb == "autopilot") link->autopilot = true;
                for (const MenuEvent& e : ScriptEvents(l))
                    if (!blocked(e.action)) fe.Handle(e);
            }
            const bool lobby = race && race->HudInfo().banner == RaceHudInfo::Banner::WaitingForPlayers;
            // Click only what was visible on this screen at this size.
            const bool custom = (Frontend::IsS1Scene(fe.Screen()) && s1ViewOk) || fe.Screen() == ScreenId::S1PlayAgain;
            const MenuPointer* targets = fe.Active() && pointer.Matches(fe.Screen(), device.Width(), device.Height())
                                         ? &pointer : nullptr;
            for (const MenuEvent& e : link->input.Poll(g_menuRaw, hwnd, custom ? nullptr : &menuView, fe.Active(),
                                                        fe.InRace(), lobby, menuDt, targets, fe.BindingControl(), match != nullptr))
            {
                if (match && !fe.Active())
                {
                    if (e.action == MenuAction::PageNext) g_window.keys.push_back(VK_TAB);
                    if (e.action == MenuAction::PagePrev) g_window.keys.push_back('C');
                    if (match->Round().Over() && e.action == MenuAction::Accept) g_window.keys.push_back(VK_RETURN);
                    if (match->CanExit() && e.action == MenuAction::Back) g_window.keys.push_back('Q');
                }
                if (match && match->Round().Over() && e.action == MenuAction::Pause) continue;
                if (!blocked(e.action)) fe.Handle(e);
            }
            // Handle Esc before a completed automatic download can advance to generation.
            setupJob.Update(fe, hwnd, device.Adapter().IsNvidia());
            // The original menu's sounds of the actions just handled (S1 pages; src/S1Sound.h).
            for (S1Sfx sfx = fe.TakeSound(); sfx != S1Sfx::None; sfx = fe.TakeSound())
                if (s1Sounds) music.PlayEffect(S1SfxCue(sfx, s1SoundTable));
            for (FrontendCommand c = fe.TakeCommand(); c.kind != FrontendCommand::Kind::None; c = fe.TakeCommand())
            {
                using K = FrontendCommand::Kind;
                if (c.kind == K::Launch && retryS1(fe)) continue;
                if (c.kind == K::Launch || c.kind == K::Restart || c.kind == K::QuitToMenu)
                {
                    link->end = c.kind == K::Launch ? SessionLink::End::Launch
                              : c.kind == K::Restart ? SessionLink::End::Restart : SessionLink::End::Menu;
                    // The S1 main page's idle return: the page has faded to black, the attract race fades in next
                    // (no loading screen between them, as the original).
                    const bool s1Return = c.kind == K::Launch && fe.Launch().kind == "s1intro" && fe.Screen() == ScreenId::S1Main;
                    // PLAY AGAIN?'s way out (increment 5a): its fade has made the picture black; no loading screen (YES:
                    // the same race again fades in from black, measured; NO: the S1 main page fades in).
                    const bool s1Left = fe.Screen() == ScreenId::S1PlayAgain;
                    if (!s1Return && !s1Left)
                        fe.ShowLoading(c.kind == K::Launch ? fe.Launch().summary
                                       : c.kind == K::Restart ? link->launched.summary : std::string("BACK TO THE MENU"));
                    endAfterFrame = true; // this frame draws the loading screen
                }
                else if (c.kind == K::Generate)
                {
                    if (StartGenerationSetup(fe.Setup(), device.Adapter().luid, c.value == "auto"))
                    {
                        link->end = SessionLink::End::Quit;
                        running = false;
                    }
                    else MessageBoxW(hwnd, L"Could not start setup. Extract the complete Windows ZIP and try again.",
                                     L"The Screamer Experience", MB_ICONERROR);
                }
                else if (c.kind == K::Quit)
                {
                    link->end = SessionLink::End::Quit;
                    running = false;
                }
                else if (c.kind == K::Camera)
                {
                    usingRaceView = false;
                    cameraMode = c.value == "interior" ? CameraMode::Interior : c.value == "trackside" ? CameraMode::Static
                               : c.value == "orbit"    ? CameraMode::Orbit    : CameraMode::Chase;
                    renderer.ResetHistory();
                }
                else if (c.kind == K::Settings) // Apply controls, HUD and vsync immediately.
                {
                    const FrontendSettings& s = fe.Settings();
                    configureDriving(s);
                    vsync = s.vsync;
                    if (!link->backdrop) showHud = s.hud != "off";
                    hud.SetFlat(s.hud == "flat");
                }
            }
            // The pause menu stops a single-player race (a network race runs on); the car gets no
            // input while any menu is up.
            const bool pauseMenu = fe.InRace() && fe.Active() && fe.Screen() != ScreenId::Results && fe.Screen() != ScreenId::Loading;
            // A key closing the pause menu belongs to that menu as well.
            if (menuPaused || fe.Active()) g_window.keys.clear();
            if (pauseMenu != menuPaused)
            {
                menuPaused = pauseMenu;
                if (!(race && race->Networked())) paused = pauseMenu || stereo.open;
            }
            if (race) race->SetInputBlocked(fe.Active() || stereo.open);
            // A kept S1 replay (increment 6): ESC leaves it (the picture stops, then the fade).
            if (s1ReplaySession && fe.TakeS1ReplayLeave()) s1Run.Leave();
        }

        if (match && !link)
        {
            // Direct venue previews use the same pad edges as the installed menu.
            // Keyboard shortcuts are already queued by the window procedure.
            MenuRawInput empty;
            for (const MenuEvent& e : matchPad.Poll(empty, hwnd, nullptr, false, true, false, menuDt, nullptr, false, true))
            {
                if (e.action == MenuAction::Pause && !match->Round().Over()) g_window.keys.push_back(VK_ESCAPE);
                if (e.action == MenuAction::PageNext) g_window.keys.push_back(VK_TAB);
                if (e.action == MenuAction::PagePrev) g_window.keys.push_back('C');
                if (e.action == MenuAction::Accept && (paused || match->Round().Over())) g_window.keys.push_back(paused ? 'R' : VK_RETURN);
                if (e.action == MenuAction::Back && (paused || match->CanExit())) g_window.keys.push_back('Q');
            }
        }

        // OEM 3 (grave on US keyboards) is outside the assignable driving controls.
        const bool s1Shortcuts = s1Keys && !(GetKeyState(VK_OEM_3) & 0x8000);
        for (UINT key : g_window.keys)
        {
            if (match)
            {
                if (key == VK_ESCAPE) { if (!link && !match->Round().Over()) paused = !paused; continue; }
                if (key == VK_TAB) { match->Spectate(); continue; }
                if ((paused || match->CanExit()) && key == 'Q')
                {
                    if (link) link->end = SessionLink::End::Menu;
                    running = false;
                    continue;
                }
                if ((paused && key == 'R') || (match->Round().Over() && key == VK_RETURN))
                {
                    // Rebuild the scene only for a new lighting draw or a playoff duel.
                    // A retry and subsequent rounds in the same bracket keep their sky.
                    const bool redraw = link && link->launched.randomDestructionTime &&
                                        match->Round().Over() && (!bracket || !bracket->Active());
                    if (redraw || (bracket && link))
                    {
                        link->end = redraw ? SessionLink::End::PlayAgain : SessionLink::End::Restart;
                        running = false;
                        continue;
                    }
                    match->Restart();
                    if (raceSounds) music.RaceSounds({}, {}, false);
                    effects.Reset();
                    simTime = 0;
                    paused = false;
                    renderer.ResetHistory();
                    continue;
                }
            }
            // C is the only camera shortcut. Keep renderer hotkeys behind the modifier.
            if (s1Shortcuts && key >= VK_F1 && key <= VK_F4) continue;
            if (s1Shortcuts && key == 'M')
            {
                if (paused || (s1Start.Active() && !s1Start.RaceRuns()) || s1Flow.end.Active() || s1Run.Active()) continue;
                raceView.NextRadar();
                hud.radarZoom = raceView.radar;
                LogInfo("[s1-race] radar zoom %d", hud.radarZoom);
                continue;
            }
            switch (key)
            {
            case VK_ESCAPE:
                if (!link) running = false; // the front end: Esc opens the pause menu (MenuInput)
                break;
            case VK_F1:
                if (dlss.Available())
                {
                    wanted = NextMode(renderer.Mode());
                    renderer.SetMode(wanted);
                }
                else LogWarn("DLSS unavailable: %s", dlss.Status().c_str());
                break;
            case VK_F2:
                vsync = !vsync;
                LogInfo("VSync %s", vsync ? "on" : "off");
                break;
            case VK_F3:
                renderer.debugView = static_cast<DebugView>((static_cast<uint32_t>(renderer.debugView) + 1) %
                                                            static_cast<uint32_t>(DebugView::Count));
                LogInfo("View: %s", DebugViewName(renderer.debugView));
                break;
            case VK_F4:
                renderer.jitterSignDlss = -renderer.jitterSignDlss;
                renderer.ResetHistory();
                LogInfo("Jitter sign passed to DLSS: %+.0f", renderer.jitterSignDlss);
                break;
            case VK_F5:
                renderer.jitterEnabled = !renderer.jitterEnabled;
                renderer.ResetHistory();
                LogInfo("Jitter %s", renderer.jitterEnabled ? "on" : "off");
                break;
            case VK_F10:
                lighting.env.NextPreset();
                LogInfo("Time of day %.1f h", lighting.env.hour);
                break;
            case VK_F11:
                lighting.env.NextWeather();
                LogInfo("Weather: %s", WeatherName(lighting.env.weather));
                break;
            case VK_F6:
                renderer.textureFilter = !renderer.textureFilter;
                LogInfo("Texels: %s", renderer.textureFilter ? "bilinear" : "nearest (original)");
                break;
            case VK_F7:
                renderer.rtShadows = !renderer.rtShadows;
                LogInfo("Ray-traced shadows %s%s", renderer.rtShadows ? "on" : "off",
                        renderer.RaytracingAvailable() ? "" : " (not available)");
                break;
            case 'V': // wind: calm, breeze, strong, storm (forces the Environment's wind)
                lighting.env.windForce = renderer.wind.strength < 0.1f ? 0.35f : renderer.wind.strength < 0.5f ? 0.7f
                                       : renderer.wind.strength < 0.85f ? 1.0f : 0.0f;
                LogInfo("Wind strength %.2f", lighting.env.windForce);
                break;
            case 'B':
                renderer.grassEnabled = !renderer.grassEnabled;
                LogInfo("Grass %s%s", renderer.grassEnabled ? "on" : "off",
                        renderer.VegetationAvailable() ? "" : " (no realistic vegetation)");
                break;
            case VK_F8:
                renderer.hdTextures = !renderer.hdTextures;
                LogInfo("Textures: %s%s", renderer.hdTextures ? "HD pack" : "original",
                        renderer.HdAvailable() ? "" : " (no HD pack for this track)");
                break;
            case VK_F9:
                renderer.rtReflections = !renderer.rtReflections;
                LogInfo("Ray-traced reflections %s%s", renderer.rtReflections ? "on" : "off",
                        renderer.RaytracingAvailable() ? "" : " (not available)");
                break;
            case 'G':
                renderer.glass = !renderer.glass;
                LogInfo("Glass look %s", renderer.glass ? "on" : "off");
                break;
            case 'C': // the race may step through views of its own first (the classic chase views)
                if (s1Keys)
                {
                    if (paused || (s1Start.Active() && !s1Start.RaceRuns()) || s1Flow.end.Active() ||
                        s1Run.Active() || race->S1CameraBusy()) break;
                    S1RaceView next = raceView;
                    if (!usingRaceView && cameraMode == CameraMode::Static)
                        cameraMode = CameraMode::Orbit;
                    else if (usingRaceView && !next.NextDrivingView())
                    {
                        cameraMode = CameraMode::Static;
                        usingRaceView = false;
                    }
                    else
                    {
                        if (!usingRaceView) next.key = S1RaceView{}.key;
                        if (!race->SelectS1Camera(next.Camera(), !usingRaceView || race->Clock() < 0.0)) break;
                        raceView = next;
                        usingRaceView = true;
                    }
                    renderer.ResetHistory();
                    break;
                }
                cameraMode = race ? race->NextCamera(cameraMode)
                                  : static_cast<CameraMode>((static_cast<int>(cameraMode) + 1) % static_cast<int>(CameraMode::Count));
                renderer.ResetHistory();
                break;
            case VK_BACK: // cars repaired; with Shift the environment too (walls, grass, marks)
                if (match) break;
                if (screamer) screamer->RepairDamage();
                if (screamer && (GetKeyState(VK_SHIFT) & 0x8000)) screamer->ResetEnvironment();
                break;
            case 'P': if (!match && (!link || !s1Keys)) paused = !paused; break;
            case VK_LEFT: // course: the arm to take at the next fork
            case VK_RIGHT:
                if (course) course->SetPlayerIntent(key == VK_LEFT ? 0 : 1);
                if (selecting) routeSelect.Step(key == VK_LEFT ? -1 : 1);
                break;
            case VK_RETURN: // route selection: start the route chosen (a new process) and quit
                if (selecting && routeSelect.Launch()) running = false;
                break;
            case 'H': showHud = !showHud; break;
            case 'K': // post-processing: motion blur, bloom, everything (A/B)
            case 'J':
            case 'U':
            {
                PostFxSettings& p = renderer.postFx.settings;
                if (key == 'K') p.blurOn = !p.blurOn;
                else if (key == 'J') p.bloomOn = !p.bloomOn;
                else p.enabled = !p.enabled;
                LogInfo("%s", PostFxSummary(p).c_str());
                break;
            }
            case VK_F12:
                if (GetKeyState(VK_SHIFT) & 0x8000)
                    effects.settings.quality =
                        static_cast<EffectsQuality>((static_cast<int>(effects.settings.quality) + 2) % 3);
                else
                    effects.settings.enabled = !effects.settings.enabled;
                LogInfo("Effects %s, quality %s", effects.settings.enabled ? "on" : "off",
                        EffectsQualityName(effects.settings.quality));
                break;
            default: break;
            }
        }
        for (UINT key : g_window.keys)
            if (key != 'M' || !s1Shortcuts) music.OnKey(key);
        // The music pauses with the game; under Screamer 1's PLAY AGAIN? the race's song plays on (measured: the CD goes on
        // until the race is left, increment 5a).
        const bool s1Asking = link && link->fe->Screen() == ScreenId::S1PlayAgain;
        music.Update(paused && !s1Asking);
        g_window.keys.clear();
        if (!running) break;

        if (g_window.timing.Minimized())
        {
            Sleep(16);
            continue;
        }
        applyResize();
        if (renderer.ConsumeFallbackRequest())
        {
            LogWarn("DLSS evaluation failed; switching to Off");
            renderer.SetMode(UpscaleMode::Off);
            if (opt.frames > 0) exitCode = 2;
        }

        // The S1 menu scene can run for hours unattended: at most 60 frames per second there (risk 15 of the flow
        // inventory). Scripted runs (--frames) keep their fixed steps.
        if (s1MenuScene && opt.frames <= 0)
        {
            static HANDLE capTimer = CreateWaitableTimerExW(nullptr, nullptr, 0x00000002 /* HIGH_RESOLUTION */, TIMER_ALL_ACCESS);
            const double cap = 1.0 / 60.0;
            for (;;)
            {
                LARGE_INTEGER c;
                QueryPerformanceCounter(&c);
                const double left = cap - double(c.QuadPart - last.QuadPart) / double(freq.QuadPart);
                if (left <= 0.0) break;
                if (capTimer && left > 0.0015)
                {
                    LARGE_INTEGER due;
                    due.QuadPart = -LONGLONG((left - 0.001) * 1e7); // relative, 100 ns units
                    if (SetWaitableTimer(capTimer, &due, 0, nullptr, nullptr, FALSE)) WaitForSingleObject(capTimer, 50);
                }
                else YieldProcessor();
            }
        }
        LARGE_INTEGER now;
        QueryPerformanceCounter(&now);
        double dt = g_window.timing.Elapsed(last.QuadPart, now.QuadPart, freq.QuadPart);
        last = now;
        if (frame > sessionFirstFrame)
        {
            frameTimesMs.push_back(static_cast<float>(dt * 1000.0));
            frameSimTimes.push_back(simTime);
        }
        if (timings) timings->Tick(frameTimesMs.size(), dt, now.QuadPart, freq.QuadPart);
        if (opt.seconds > 0.0 && double(now.QuadPart) / double(freq.QuadPart) - runStart >= opt.seconds)
        {
            if (link) link->end = SessionLink::End::Quit;
            break;
        }
        if (opt.frames > 0) dt = 1.0 / 60.0; // deterministic scripted runs
        if (frame == sessionFirstFrame) dt = std::min(dt, 1.0 / 30.0); // not the loading time
        menuDt = dt;
        if (s1Start.Active()) s1Start.Advance(frame == sessionFirstFrame ? 0.0 : dt);
        const bool s1Held = s1Start.Active() && !s1Start.RaceRuns(); // under LOADING: the race waits
        // Screamer 1's replay (increment 6): a kept one starts with its picture's fade-in (after LOADING); its clock runs but
        // under PLAY AGAIN?.
        bool s1ReplayStarted = false;
        if (s1ReplaySession && !s1Run.Active() && !s1Rec.Empty() && (s1Start.RaceRuns() || !s1Start.Active()))
        {
            s1Run.Kept(s1Rec.FirstClock(), s1Rec.LastClock());
            s1ReplayStarted = true;
        }
        else if (s1Run.Active()) s1ReplayStarted = s1Run.Advance(menuPaused ? 0.0 : dt);
        if (s1ReplayStarted)
        {
            startMusic(); // the race's song from its beginning (measured)
            LogInfo("[s1-replay] the replay starts (%zu frames, %.2f s)", s1Rec.Frames(), s1Rec.Length());
        }
        if (s1ReplayFailed && frame == sessionFirstFrame)
        {
            if (link) link->end = SessionLink::End::Menu; // back to the records screen
            else exitCode = 1;
            endAfterFrame = true;
        }
        if (s1Intro)
        {
            // The intro's clock; the cars set off once the picture is fully up.
            s1Timeline.Advance(frame == sessionFirstFrame ? 0.0 : dt);
            s1Frame = s1Timeline.Frame();
            simTime = opt.startTime + s1Frame.raceTime;
        }
        else if (!paused && !s1Held) simTime += dt;
        if (race) simTime = race->Advance(dt, paused || s1Held || s1Run.Active()); // race clock (countdown, network)
        if (race && !musicFinished)
        {
            const RaceHudInfo info = race->HudInfo();
            if (!musicStarted && !s1Held && (info.banner == RaceHudInfo::Banner::Countdown || info.raceClock >= 0.0f))
            {
                startMusic();
            }
            // Screamer 1's NORMAL GAME race keeps its song through the end screen and PLAY AGAIN? (measured, increment 5a).
            if (musicStarted && info.finished && !s1RaceStart)
            {
                music.RaceFinished();
                musicFinished = true;
            }
        }
        else if (course && musicStarted && !musicFinished && course->GetCourse().Over())
        {
            music.RaceFinished(); // finished, or out of time
            musicFinished = true;
        }
        if (screamer) // the jet flame replaces the lit exhaust frame
            screamer->hideThrusterLamps_ = effects.settings.enabled && effects.HasFlames();
        // The replay on the scene (increment 6): the recording at the replay's clock (a kept one: its first frame under LOADING).
        const bool s1ShowReplay = screamer && !s1Rec.Empty() && (s1Run.Shows() || s1ReplaySession);
        // Physics holds the cars at scene time zero on the grid. Scenery is already running.
        // Anchor to the first recorded frame so a kept replay needs no new header field.
        double sceneryTime = simTime;
        if (s1ShowReplay)
        {
            const double clock = s1Run.Active() ? s1Run.Clock() : s1Rec.FirstClock();
            screamer->ShowReplay(&s1Rec, clock);
            simTime = s1Rec.SceneTime(clock);
            sceneryTime = clock - s1Rec.FirstClock();
        }
        else if (s2Playback)
        {
            // In fixed-frame captures use the exact sampled clocks, including the first and final frames.
            if (frame > sessionFirstFrame && !paused) s2Elapsed += dt;
            const auto index = std::min(s2Playback->Frames() - 1, size_t(frame - sessionFirstFrame));
            const double clock = opt.frames > 0 ? s2Playback->Frame(index).clock :
                                 std::min(s2Playback->LastClock(), s2Playback->FirstClock() + s2Elapsed);
            screamer->ShowReplay(s2Playback, clock);
            simTime = s2Playback->SceneTime(clock);
            sceneryTime = simTime;
            if (clock >= s2Playback->LastClock()) endAfterFrame = true;
        }
        else if (s1RaceStart && race)
            sceneryTime = (challenge || s1Attack.on) ? race->Clock() + opt.race.countdown :
                          s1Rec.Empty() ? 0.0 : race->Clock() - s1Rec.FirstClock();
        if (screamer) screamer->SetScenery(sceneryTime, opt.s1Detail);
        renderer.sceneryTime = sceneryTime;
        const bool endCamera = s1Flow.end.Active() && s1Flow.cameraReady;
        if (usingRaceView)
        {
            const CameraMode next = endCamera ? CameraMode::Chase : race->S1CameraMode();
            if (cameraMode != next) renderer.ResetHistory();
            cameraMode = next;
        }
        // An exterior view can open the same editor. Render from the seat
        // for its duration without replacing the player's chosen camera.
        const bool editingSeat = link && (match || s1Keys) && link->fe->Screen() == ScreenId::CockpitSetup;
        const CameraMode drawCamera = editingSeat ? CameraMode::Interior : cameraMode;
        if (link && (match || s1Keys) && screamer)
        {
            const bool interior = drawCamera == CameraMode::Interior && !s1ShowReplay;
            const auto view = interior ? link->fe->CockpitView() : CockpitAdjustment{};
            const auto* focus = interior && paused ? mirrorTargets.Find(link->fe->CockpitFocus()) : nullptr;
            if (view.steps != screamer->cockpitView_.steps || focus != preview) renderer.ResetHistory();
            preview = focus;
            screamer->cockpitView_ = renderer.cockpitView = view;
        }
        if (timings) timings->Mark(FrameStalls::Controls);
        const auto beforeScene = timings && screamer ? screamer->TimingCounters() : SceneCounters{};
        scene->Update(simTime, s1ShowReplay ? CameraMode::Static : drawCamera);
        if (timings && screamer) timings->SceneDelta(beforeScene, screamer->TimingCounters());
        if (timings) timings->Mark(FrameStalls::Scene);
        if (race && !s1ShowReplay) race->AfterSceneUpdate(drawCamera, dt);
        if (engineReady && music.Active() && match)
            music.SetEngine(screamer->Telemetry().rpm01, !(raceSounds && enhancedAudio) && !paused &&
                            !match->Round().Over() && !match->Damage().Get(0).disabled);
        else if (engineReady && music.Active())
            music.SetEngine(race->EngineRpm01(), !paused && !s1Held && !s1Asking && !s1Run.Active() &&
                            !s1ShowReplay && !race->HudInfo().finished);
        if (propSounds && s1Sounds && music.Active())
            for (auto count = screamer->TakePropCues(); count; --count)
                music.PlayEffect(S1PropCue(false));
        if (challenge && race && s1Sounds && music.Active())
            for (auto count = race->TakeGateCues(); count; --count)
                music.PlayEffect(S1PropCue(true));
        bool audioCut = s1ReplayStarted;
        if (s1ShowReplay && s1ReplayCam.Ready())
        {
            // Its camera: the player's car from the replay posts; each cut (the start, a post change) restarts the history.
            const S1AttractShot& shot = s1ReplayCam.Update(screamer->CarPositions()[std::min(screamer->followCar_, screamer->CarCount() - 1)],
                                                           s1ReplayStarted || (s1ReplaySession && !s1Run.Active() && frame == sessionFirstFrame));
            screamer->SetCamera(shot.Camera());
            audioCut = shot.cut;
            if (shot.cut) renderer.ResetHistory();
        }
        if (s1Run.GetPhase() == S1ReplayRun::Phase::Over && !s1ReplayOverSeen)
        {
            // Its last frame (measured): after a race PLAY AGAIN? follows as after ESC; a kept one leaves as after ESC.
            s1ReplayOverSeen = true;
            if (s1ReplaySession) s1Run.Leave();
            else if (link) link->fe->OpenS1PlayAgain();
            LogInfo("[s1-replay] the replay's end: %s", s1ReplaySession ? "back to the records" : "PLAY AGAIN?");
        }
        if (s1ReplaySession && s1Run.GetPhase() == S1ReplayRun::Phase::Left && !endAfterFrame)
        {
            if (link) link->end = SessionLink::End::Menu; // the records screen opens again (Frontend::EnterMenu)
            endAfterFrame = true;
        }
        if (s1RaceStart && race)
        {
            // Screamer 1's NORMAL GAME race (increment 5a): the end screen's clock, the end camera (each cut restarts the
            // picture's history), PLAY AGAIN? once the end screen's 5 s are over.
            const bool s1Running = !paused && !s1Held && !s1Run.Active();
            if (link) link->fe->SetS1RaceResult(race->S1Result()); // the records and PLAY AGAIN?'s next race (increment 5b)
            // The race recorded as drawn, frame by frame while it runs (increment 6); a TIME ATTACK run (increment 7a) has no
            // replay: its ghost at the run's clock instead, and its car recorded as drawn until it is over.
            if (s1Running && !s1Attack.on && !challenge && !(link && link->fe->InChampionship())) screamer->CaptureReplay(s1Rec, race->Clock(), simTime);
            if (s1Attack.on)
            {
                const RaceHudInfo runNow = race->HudInfo();
                s1Attack.Frame(*screamer, screamer->followCar_, race->Clock(), race->Progress(),
                               s1Running && !runNow.finished && !runNow.timeOver);
            }
            auto saveReplay = [&]() {
                if (s1RecSaved || s1Rec.Frames() < 2) return;
                s1RecSaved = true;
                S1ReplayResult(s1Rec.header, s1Flow.end, s1OverClock, race->S1Result());
                std::string err;
                if (opt.s1ReplayOut.empty()) return;
                if (s1Rec.Save(opt.s1ReplayOut, &err))
                {
                    if (link) link->fe->SetS1RaceReplay(opt.s1ReplayOut);
                    const double minutes = std::max(1e-6, s1Rec.Length() / 60.0);
                    LogInfo("[s1-replay] the race's replay: %zu frames over %.2f s, %zu bytes (%.2f MB per minute) in %s", s1Rec.Frames(),
                            s1Rec.Length(), s1Rec.savedBytes, double(s1Rec.savedBytes) / 1048576.0 / minutes, WideToUtf8(opt.s1ReplayOut).c_str());
                }
                else LogWarn("[s1-replay] %s: %s", WideToUtf8(opt.s1ReplayOut).c_str(), err.c_str());
            };
            const bool s1WasOver = s1Flow.end.Active();
            if (!s1Run.Shows() &&
                s1Flow.Step(s1RaceFrame, frame == sessionFirstFrame ? 0.0 : dt, s1Running, race->HudInfo(), *screamer, screamer->followCar_, [&] {
                    renderer.ResetHistory();
                    LogInfo("[s1-race] the end camera cut to another post: DLSS/TAA history reset");
                }, s1WasOver && raceSounds && music.SpeechPending()))
            {
                // The end screen is over (the records come at PLAY AGAIN?'s answer, increment 5b): a finished race's replay
                // (increment 6, measured: the race stops, the picture fades out, the whole race again), else PLAY AGAIN?.
                // TIME ATTACK goes straight from the result to PLAY AGAIN? without a replay.
                if (s1Attack.on)
                {
                    if (link) link->fe->OpenS1PlayAgain();
                }
                else if (s1Flow.end.Finished() && s1Rec.Frames() >= 2 && !(link && link->fe->InChampionship()))
                {
                    saveReplay();
                    s1Run.AfterRace(s1Rec.FirstClock(), s1Rec.LastClock());
                    LogInfo("[s1-race] the end screen is over: %.1f s fade-out, %.1f s black, then the replay",
                            s1replay::kFadeOut, s1replay::kBlack);
                }
                else if (!link) LogInfo("[s1-race] the end screen is over (PLAY AGAIN? needs the front end)");
                // On a Championship finish the fade below returns to the standings.
                else if (!s1Flow.end.Finished() || !link->fe->InChampionship()) link->fe->OpenS1PlayAgain();
            }
            if (!s1WasOver && s1Flow.end.Active())
            {
                s1OverClock = race->Clock();
                if (s1Attack.on)
                {
                    const ContentTrack* installed = link ? link->fe->S1InstalledTrack(s1Rec.header.track) : nullptr;
                    const bool kept = s1Attack.Finish(opt, s1Rec.header, s1Flow.end.Finished(), race->S1Result().total, installed);
                    if (link) link->fe->SetS1AttackKept(kept);
                }
            }
            if (s1Asking && race->HudInfo().finished && !s1Attack.on && !challenge) saveReplay(); // PLAY AGAIN? over a finished race: its replay
            ++s1RaceFrame;
        }
        if (s1Keys)
        {
            const bool hideCar = usingRaceView && !s1ShowReplay && drawCamera == CameraMode::Chase &&
                                 (!endCamera || !s1Flow.camera.Arrived()) && race->HideS1CameraCar(endCamera);
            if (renderer.hideCameraCar != hideCar) renderer.ResetHistory();
            renderer.hideCameraCar = hideCar;
        }
        // A recovery can snap the chase camera in any race, regardless of the active view controls.
        if (race && cameraResets != race->CameraResets())
        {
            renderer.ResetHistory();
            cameraResets = race->CameraResets();
        }
        if (s1Attract)
        {
            // The attract cameras: the shot of this frame; each cut restarts the picture's history.
            const S1AttractShot shot = s1Director.Update(s1Frame.raceTime, AttractCars(*screamer));
            audioCut = shot.cut;
            ApplyAttractShot(shot, *screamer, [&] {
                renderer.ResetHistory();
                LogInfo("[s1-attract] %.2f s: cut (%s) to car %zu at post %d%s; DLSS/TAA history reset", s1Frame.raceTime,
                        shot.why, shot.car, s1Posts.attract[size_t(shot.post)].id, shot.closeIn ? ", closing in" : "");
            });
        }
        if (raceSounds && music.Active() && screamer && (!paused || s1Asking))
        {
            const bool local = race && !s1ShowReplay;
            S1AudioContext context;
            context.race = local ? race.get() : nullptr;
            context.damage = match ? &match->Damage() : nullptr;
            context.interior = drawCamera == CameraMode::Interior && !s1ShowReplay && !endCamera;
            context.trackside = drawCamera == CameraMode::Static;
            context.enhanced = enhancedAudio && !s1Intro;
            context.speech = !opt.noSpeech && (!link || link->fe->S1Prof().speech);
            context.attackLost = s1Attack.on && s1Attack.decided && !s1Attack.beaten;
            context.carnage = opt.race.challenge == S1Challenge::Carnage;
            context.replay = s1ShowReplay;
            context.replayClock = s1Run.Clock();
            const bool audioRunning = !s1Held && !s1Asking && (s1Intro || s1ShowReplay ||
                                      (local && !s1Run.Active()) || (match && enhancedAudio && !match->Round().Over()));
            raceAudio.Update(music, *screamer, sceneryTime, float(dt),
                             local ? race->EffectContacts() : screamer->Contacts(),
                             local || match ? screamer->followCar_ : SIZE_MAX,
                             local ? race->EngineRpm01() : screamer->Telemetry().rpm01,
                             screamer->TakePropCues(), local && challenge ? race->TakeGateCues() : 0,
                             audioRunning, audioCut, context);
        }
        if (screamer && race) screamer->RefreshSceneryVisibility();
        if (screamer) screamer->TraceScenery(s1ShowReplay ? "replay" : opt.s1Intro ? "attract" : "race");
        if (timings) timings->Mark(FrameStalls::CameraAudio);
        overlay.particles.clear();
        overlay.hud.clear();
        if (screamer)
        {
            // The Environment's road wetness and wind (set by lighting.Update, one frame late).
            effects.SetWetness(screamer->Wetness());
            const EnvironmentParams& ep = lighting.params;
            effects.settings.wind = DirectX::XMFLOAT3(ep.windDir.x * ep.windSpeed, 0.0f, ep.windDir.y * ep.windSpeed);
            effects.settings.rain = ep.rain; // the waterfalls carry more water in the rain
            if (course) // the legs' ground grids, placed in the world (course mode)
            {
                uint64_t version = 0;
                const auto& parts = course->EffectsGround(version);
                if (version != effectsGround) effects.SetGroundParts(parts), effectsGround = version;
            }
            effects.Update(paused ? 0.0f : static_cast<float>(dt), simTime, screamer->Tyres(), screamer->Emitters(),
                           race ? race->EffectContacts() : SceneContacts(*screamer), screamer->Thrusters(),
                           screamer->Camera(), static_cast<uint32_t>(screamer->followCar_));
        }
        if (link) pointer.Begin(link->fe->Screen(), device.Width(), device.Height());
        if (screamer && font.width > 0)
        {
            RaceHudInfo raceHud; // player / network race: the original start lights follow its countdown
            if (race) raceHud = race->HudInfo();
            // Screamer 1's PLAY AGAIN? (increment 5a, measured): once the question is up the picture is the race's 3D view
            // alone (no HUD, no end texts), darkened, with the question over it.
            const bool s1Asked = s1Asking && link->fe->S1Question().Asked();
            hud.SetRace(race ? &raceHud : nullptr);
            // Screamer 1's NORMAL GAME race (increment 5b): its start lights come from the front-end pack alone (one source,
            // one drawing path; the HUD art's own lights only with an older pack without them), its HUD shows the original's
            // clocks (TOTAL and LAP TIME from the line, BEST LAP the lap to beat, all stopped at the race's end) and leaves
            // the outside-view instruments out once the end camera has arrived at its post (measured).
            const bool s1PackLights = s1RaceStart && race && s1ViewOk && s1View.HasRaceArt();
            hud.lights = !s1PackLights;
            hud.instruments = !(s1RaceStart && race && s1Flow.cameraReady && s1Flow.camera.Arrived());
            // The replay (increment 6, measured): no instruments, clocks, laps, position or radar.
            const bool s1ReplayShown = s1Run.Shows() || s1ReplaySession;
            if (match && (showHud || match->Round().Over() || match->ShowingBracket()))
            {
                hud.interior = drawCamera == CameraMode::Interior && screamer->HasDashboard();
                const bool signal = s1ViewOk && s1View.HasRaceArt();
                hud.lights = !signal;
                match->BuildHud(hud, overlay, font, device.Width(), device.Height(), paused && !link);
                if (signal && !paused && !match->ShowingBracket() && !match->Round().Over() && match->Round().Clock() < 1.0)
                    s1View.BuildRaceLights(overlay, font, std::clamp(int(3 + match->Round().Clock()), 0, 3),
                                           device.Width(), device.Height());
            }
            else if (showHud && !s1Asked && !s1ReplayShown)
            {
                hud.interior = drawCamera == CameraMode::Interior && !opt.race.effects.vertical &&
                               (screamer->HasDashboard() || screamer->UsingS2Instruments());
                CarTelemetry tel = screamer->Telemetry();
                if (s1Attack.on && race) tel.position = s1Attack.Position(race->Clock(), race->Progress()); // 7a: 2 while the ghost leads
                if (s1RaceStart && race) race->S1Hud(tel);
                hud.Build(overlay, font, tel, *screamer, device.Width(), device.Height());
            }
            hud.SetRace(nullptr);
            // Screamer 1's NORMAL GAME race shows the original's start lights instead of the countdown's digits and GO!; the
            // remaster's races too when the HUD art has the lights (the developer atlas; the generated one leaves them to the
            // front-end pack, increment 5b: those races keep the countdown's digits).
            const bool hudLights = hud.OriginalArt() && hudArt.Find("spr_3") != nullptr;
            if (showHud && race && !s1Asked && !s1ReplayShown)
                race->BuildHud(overlay, font, device.Width(), device.Height(), hudLights || s1PackLights,
                               !(s1RaceStart && s1View.HasRaceArt())); // its own lights and end screen (older packs: none)
            if (s1RaceStart && (race || s1ReplaySession) && s1ViewOk && s1ReplayShown)
            {
                // The replay: the start lights on its clock, the end screen's lines from the race's end, the blinking R.
                if (!s1Asked && s1Run.Active() && s1View.HasRaceArt())
                {
                    s1View.BuildRaceLights(overlay, font, S1StartLight(s1Run.Clock()), device.Width(), device.Height());
                    if (s1Run.Clock() >= s1Rec.header.overClock)
                        s1View.BuildEndScreen(overlay, font,
                                              S1EndScreenLines(s1GameText, s1Rec.header.finished, s1Rec.header.position, s1Rec.header.total),
                                              device.Width(), device.Height());
                    const double appSeconds = opt.frames > 0 ? frame / 60.0 : double(now.QuadPart) / double(freq.QuadPart) - runStart;
                    if (s1Run.MarkLit(appSeconds)) s1View.BuildReplayMark(overlay, font, device.Width(), device.Height());
                }
                if (s1Asked) s1View.BuildPlayAgain(overlay, font, s1GameText, link->fe->S1Question(), device.Width(), device.Height(), &pointer);
            }
            else if (s1RaceStart && race && s1ViewOk)
            {
                // Its start lights, the end screen's lines, PLAY AGAIN?.
                if (showHud && !s1Asked && s1PackLights)
                    s1View.BuildRaceLights(overlay, font, S1StartLight(raceHud.raceClock), device.Width(), device.Height());
                if (s1Flow.end.Active() && !s1Asked)
                    s1View.BuildEndScreen(overlay, font,
                                          challenge ? race->Challenge().EndLines(s1GameText, s1Flow.end.Finished()) :
                                          s1Attack.on ? s1Attack.EndLines(s1GameText, s1Flow.end.Finished()) // 7a: YOU MADE IT!, ...
                                                      : S1EndScreenLines(s1GameText, s1Flow.end.Finished(), s1Flow.end.Position(),
                                                                         s1Flow.end.Total()),
                                          device.Width(), device.Height());
                if (s1Asked) s1View.BuildPlayAgain(overlay, font, s1GameText, link->fe->S1Question(), device.Width(), device.Height(), &pointer);
                if (stereo.open && !menuPaused) s1View.BuildStereo(overlay, font, stereo, device.Width(), device.Height());
            }
            renderer.SetOverlay(&overlay);
        }
        if (selecting)
        {
            overlay.hud.clear();
            routeSelect.Build(overlay, font, simTime, device.Width(), device.Height());
            renderer.SetOverlay(&overlay);
        }
        if (frontDiag && font.width > 0)
        {
            overlay.hud.clear();
            frontOverlay.Build(overlay, font, simTime, device.Width(), device.Height());
            renderer.SetOverlay(&overlay);
        }
        if (s1Intro)
        {
            // Logos and credits over the attract race, the fades of the whole frame and of the song; a
            // jump of the trackside camera is a cut (DLSS history and motion blur restart).
            if (s1ViewOk && font.width > 0)
            {
                overlay.hud.clear();
                s1View.BuildIntro(overlay, font, s1Frame, s1Credits, device.Width(), device.Height());
                renderer.SetOverlay(&overlay);
            }
            renderer.SetDisplayFade(s1Frame.picture);
            music.SetFade(s1Frame.music);
            const DirectX::XMFLOAT3 eye = scene->Camera().eye;
            const float jx = eye.x - s1LastEye.x, jy = eye.y - s1LastEye.y, jz = eye.z - s1LastEye.z;
            if (s1HaveEye && jx * jx + jy * jy + jz * jz > 25.0f * 25.0f) renderer.ResetHistory();
            s1LastEye = eye;
            s1HaveEye = true;
            if (s1Frame.done)
            {
                if (link) link->end = SessionLink::End::IntroDone; // the S1 main page next
                endAfterFrame = true;
            }
        }
        if (s1StartPhase != S1RaceStart::Phase::Done)
        {
            // Screamer 1's NORMAL GAME race: its LOADING picture over everything until the race is ready and while it
            // fades out (display space, as the original's palette fades), then the race and its music fading in.
            if (s1Start.ShowsPicture())
            {
                overlay.hud.clear();
                overlay.particles.clear();
                s1View.BuildLoading(overlay, font, S1ForwardTrack(opt.s1RaceStart), s1LoadingWord, device.Width(), device.Height());
                renderer.SetOverlay(&overlay);
                renderer.SetDisplayFade(s1Start.PictureLevel());
                music.SetFade(0.0f);
            }
            else
            {
                renderer.SetDisplayFade(s1Start.RaceLevel());
                music.SetFade(s1Start.RaceLevel());
            }
            if (s1Start.GetPhase() != s1StartPhase)
            {
                if (s1Start.GetPhase() == S1RaceStart::Phase::FadeIn) renderer.ResetHistory(); // the race appears: a cut
                LogInfo("[s1-race] %s at frame %d", s1Start.GetPhase() == S1RaceStart::Phase::FadeOut ? "the race is ready: LOADING fades out"
                                                    : s1Start.GetPhase() == S1RaceStart::Phase::FadeIn ? "the race fades in" : "the race is up",
                        frame - sessionFirstFrame);
                s1StartPhase = s1Start.GetPhase();
            }
        }
        if (s1Run.Active())
        {
            // The replay's fades of picture and music (increment 6): the race's fade-out, the replay's fade-in, the way out.
            renderer.SetDisplayFade(s1Run.Level());
            music.SetFade(s1Run.Level());
        }
        if (link && link->fe->InChampionship() && s1Flow.end.Finished() && s1Flow.end.Active())
        {
            const double fade = (s1Flow.end.Time() * s1championship::kHz - 369.0) / 34.0;
            const float light = float(std::clamp(1.0 - fade, 0.0, 1.0));
            renderer.SetDisplayFade(light);
            music.SetFade(light);
            if (fade >= 1.0)
            {
                link->end = SessionLink::End::Menu;
                endAfterFrame = true;
            }
        }
        if (course && showHud && font.width > 0 && routeMap.Loaded())
        {
            // The start / finish screens replace the lap HUD meanwhile (overlay.hud holds only
            // the HUD so far: smoke goes to overlay.particles).
            if (routeMap.FullMap(*course, simTime)) overlay.hud.clear();
            routeMap.Build(overlay, font, *course, simTime, device.Width(), device.Height());
        }
        if (link && !link->backdrop)
        {
            // Results: 3 s after the player's finish (the race runs on behind them, the autopilot
            // drives the car), 8 s after the course is over (its full map first); refreshed while
            // the AI cars finish.
            Frontend& fe = *link->fe;
            const bool over = (race && (race->HudInfo().finished || race->HudInfo().timeOver)) ||
                              (course && course->GetCourse().Over());
            if (over && finishedAt < 0.0) finishedAt = simTime;
            const bool due = over && simTime - finishedAt > (course ? 8.0 : 3.0);
            // Screamer 1's NORMAL GAME race: the original's end screen and PLAY AGAIN? instead (increment 5a, s1Flow).
            if (due && !resultsShown && !fe.Active() && !fe.S1Race())
            {
                resultsShown = true;
                if (race) fe.ShowResults(MakeResultsView(race->Results(), *screamer, opt.track, link->index, &link->launched));
                else if (course)
                {
                    const Course& c = course->GetCourse();
                    RaceResultsView v;
                    v.title = "WORLD TOUR";
                    v.track = link->launched.summary;
                    RaceResultsView::Row row;
                    row.position = course->PlayerPosition();
                    row.name = "ROUTE " + c.RouteText(c.Player());
                    row.time = c.CarState(c.Player()).finished ? FormatLapTime(c.ElapsedAtFinish()) : "OUT OF TIME";
                    row.you = true;
                    v.rows.push_back(row);
                    fe.ShowResults(v);
                }
            }
            else if (resultsShown && race && fe.Screen() == ScreenId::Results && (frame - sessionFirstFrame) % 30 == 0)
                fe.UpdateResults(MakeResultsView(race->Results(), *screamer, opt.track, link->index, &link->launched));
        }
        // Screamer 1's menu pages: the front end's clock first (it may leave the pages: a game screen, the attract race).
        const bool s1PageBefore = link && link->fe->Active() && Frontend::IsS1Scene(link->fe->Screen()) && s1ViewOk;
        if (s1PageBefore)
        {
            link->fe->Tick(dt);
            pointer.Begin(link->fe->Screen(), device.Width(), device.Height());
        }
        const bool s1PageNow = link && link->fe->Active() && Frontend::IsS1Scene(link->fe->Screen()) && s1ViewOk;
        const ScreenId s1Screen = link ? link->fe->Screen() : opt.s1MenuPage == "name" ? ScreenId::S1Name
                                                            : opt.s1MenuPage == "track" ? ScreenId::S1Track
                                                            : opt.s1MenuPage == "car" ? ScreenId::S1Car
                                                            : opt.s1MenuPage == "loading" ? ScreenId::S1Loading
                                                            : opt.s1MenuPage == "records" ? ScreenId::S1Records : ScreenId::S1Main;
        const bool s1CarScreen = s1MenuScene && s1ViewOk && (s1PageNow || !link) && s1Screen == ScreenId::S1Car;
        if (s1MenuScene)
        {
            // Ray-traced shadows and the paint's reflections on the car row only (the letter cubes and maquettes keep the
            // original's flat look; the idle menu stays light).
            renderer.rtShadows = s1CarScreen ? true : rtShadowsMenu;
            renderer.rtReflections = s1CarScreen ? true : rtReflectionsMenu;
        }
        if (s1MenuScene && s1PageNow && s1Screen == ScreenId::S1Career)
        {
            const Frontend& fe = *link->fe;
            S1MenuFrame mf;
            mf.screen = 6;
            mf.loadingTrack = s1championship::Picture(fe.CareerPage(), fe.Standings().league);
            mf.picture = fe.CareerLevel();
            mf.cut = s1SceneShown != s1Screen;
            s1SceneShown = s1Screen;
            s1MenuWasPage = false;
            s1MenuScene->Apply(mf);
            if (s1MenuScene->BackdropVersion() != s1BackdropVersion)
            {
                s1BackdropVersion = s1MenuScene->BackdropVersion();
                renderer.RefreshBackdrop(*s1MenuScene);
                mf.cut = true;
            }
            if (mf.cut) renderer.ResetHistory();
            overlay.hud.clear();
            s1View.BuildCareer(overlay, font, fe.CareerPage(), fe.Standings(), fe.CareerPrompt(), device.Width(), device.Height());
            if (mf.picture >= 1.0f) pointer.Enable();
            renderer.SetOverlay(&overlay);
            renderer.SetDisplayFade(mf.picture);
            music.SetFade(1.0f);
        }
        else if (s1MenuScene && s1ViewOk && (s1PageNow || !link) && s1Screen == ScreenId::S1Records)
        {
            // VIEW RECORDS' track screen (S1-072 increment 5b): the track's LOADnH picture as the scene's backdrop (no cubes),
            // the box darkened in display space under the texts, the track's name, the headings and the tables (the profile's,
            // fresh ones alone); it fades in over 0.5 s after the pages' leave (measured).
            const int track = link ? std::max(1, link->fe->S1RecordsTrack()) : std::clamp(opt.s1MenuLine, 1, 6);
            S1MenuFrame mf;
            mf.screen = 5;
            mf.loadingTrack = track;
            mf.picture = link ? link->fe->S1RecordsLevel() : 1.0f;
            mf.cut = s1SceneShown != ScreenId::S1Records;
            s1SceneShown = s1Screen;
            s1MenuWasPage = false; // back on the list later: it opens from outside (its fade-in, the logos)
            s1MenuScene->Apply(mf);
            if (s1MenuScene->BackdropVersion() != s1BackdropVersion)
            {
                s1BackdropVersion = s1MenuScene->BackdropVersion();
                renderer.RefreshBackdrop(*s1MenuScene); // the track's LOADnH
            }
            if (mf.cut) renderer.ResetHistory();
            auto word = [&](size_t i) { return i < s1MenuWords.size() ? s1MenuWords[i] : std::string(); };
            S1FrontView::RecordsLayer layer;
            layer.track = track;
            layer.title = word(s1words::kRecordTracks + size_t(track - 1));
            layer.totalsHeading = word(s1words::kBestTotal);
            layer.lapsHeading = word(s1words::kBestLap);
            const S1TrackRecords records = link ? link->fe->S1Prof().Records(track) : S1TrackRecords::Fresh();
            for (int i = 0; i < s1records::kRows; ++i)
            {
                layer.totals.push_back(S1RecordLine(i, records.totals[i]));
                layer.laps.push_back(S1RecordLine(i, records.laps[i]));
            }
            layer.chosen = link ? link->fe->S1RecordRow() : 0;
            overlay.hud.clear();
            const std::string noHint;
            if (link && mf.picture >= 1.0f) pointer.Enable();
            s1View.BuildRecords(overlay, font, layer, link ? link->fe->S1RecordsLine() : noHint, device.Width(), device.Height(), &pointer);
            renderer.SetOverlay(&overlay);
            renderer.SetDisplayFade(mf.picture);
            music.SetFade(1.0f);
        }
        else if (s1MenuScene && s1ViewOk && (s1PageNow || !link) && (s1Screen == ScreenId::S1Car || s1Screen == ScreenId::S1Loading))
        {
            // CAR SELECTION and LOADING (S1-072 increment 4b): the race cars in a row, turning, the camera on the slide;
            // LOADING: the track's picture and the word, at once (no fade into it), the menu session's last frame.
            S1FrontView::SelectLayer layer;
            S1MenuFrame mf;
            const double step = frame == sessionFirstFrame ? 0.0 : std::min(dt, 0.05);
            bool black = false;
            if (s1Screen == ScreenId::S1Car)
            {
                const ContentTrack* t = link ? link->fe->S1CarTrack() : nullptr;
                const std::wstring track = t && !t->sets.empty() ? t->sets[0].file : std::wstring();
                if (link && !track.empty() && s1MenuScene->CarsTrack() != track && s1CarsFailed != track)
                {
                    // The cars of this track are not in the scene yet: this frame black (the screen change), the next
                    // one takes them (waiting for the worker if it is still reading).
                    if (!s1CarsPending)
                    {
                        if (!s1CarsJob.valid()) startCarsJob(track);
                        s1CarsPending = true;
                        black = true;
                    }
                    else
                    {
                        s1CarsPending = false;
                        LARGE_INTEGER w0, w1;
                        QueryPerformanceCounter(&w0);
                        loading.Begin(device, LoadingScreen::View::Start);
                        const int loadingTrack = S1ForwardTrack(S1TrackNumber(*t));
                        S1CarsResult r = loading.Prepare([&] {
                            // A previous prediction may still be reading a different layout.
                            startCarsJob(track);
                            s1MenuScene->PrepareCarPictures(loadingTrack);
                            return s1CarsJob.get();
                        });
                        loading.Completed(LoadStep::Grid);
                        QueryPerformanceCounter(&w1);
                        std::string err;
                        if (!r.cars || !loading.Prepare([&] { return s1MenuScene->AddCars(*r.cars, &err); }))
                        {
                            LogWarn("[s1-menu] the race cars of %s: %s (the row shows the stats only)", WideToUtf8(track).c_str(),
                                    (r.cars ? err : r.error).c_str());
                            s1CarsFailed = track;
                        }
                        else
                        {
                            loading.Completed(LoadStep::Lighting);
                            loading.Prepare([&] { renderer.ReloadScene(*s1MenuScene); });
                            LogInfo("[s1-menu] the race cars read in %.2f s (waited %.2f s for them at the car row)", r.seconds,
                                    double(w1.QuadPart - w0.QuadPart) / double(freq.QuadPart));
                        }
                        loading.Complete();
                        s1CarsJobTrack.clear();
                        s1SceneShown = ScreenId::Title; // the row opens now
                    }
                }
                const S1CarChoice row = link ? link->fe->S1CarState() : [&] {
                    S1CarChoice c;
                    std::vector<int> all;
                    for (int k = 0; k < s1car::kFreshCars; ++k) all.push_back(k);
                    c.Open(all, opt.s1MenuLine);
                    return c;
                }();
                if (!s1CarRow.IsOpen() || s1SceneShown != ScreenId::S1Car)
                {
                    s1CarRow.Open(row.cars, row.CameraIndex());
                    if (!black) LogInfo("[s1-menu] CAR SELECTION opens (%zu cars, on car %d)", row.cars.size(), row.Car() + 1);
                }
                else s1CarRow.Follow(row.cars, row.CameraIndex());
                if (!black) s1CarRow.Advance(step);
                mf = s1CarRow.Frame();
                layer.screen = 4;
                layer.title = s1words::kCarTitle < s1MenuWords.size() ? s1MenuWords[s1words::kCarTitle] : std::string();
                std::vector<S1CarStats> standalone;
                if (!link) standalone = S1CarStatsFrom(s1Pack.TextLines("CARDAT.TXT"));
                const std::vector<S1CarStats>& cars = link ? link->fe->S1Cars() : standalone;
                const int entry = row.Car();
                if (entry >= 0 && size_t(entry) < cars.size())
                {
                    const S1CarStats& c = cars[size_t(entry)];
                    layer.carName = c.name;
                    const size_t gear = s1words::kAutomatic + (c.manual ? 1 : 0);
                    layer.transmission = gear < s1MenuWords.size() ? s1MenuWords[gear] : std::string();
                    layer.maxSpeed = c.maxSpeed;
                    layer.grip = c.grip;
                    layer.accel = c.accel;
                }
                auto word = [&](size_t i) { return i < s1MenuWords.size() ? s1MenuWords[i] : std::string(); };
                layer.maxSpeedLabel = word(s1words::kMaxSpeed);
                layer.gripLabel = word(s1words::kGrip);
                layer.accelLabel = word(s1words::kAcceleration);
                layer.left = row.index > 0;
                layer.right = row.index + 1 < int(row.cars.size());
                layer.lit = row.Lit();
            }
            else
            {
                mf.screen = 5;
                mf.loadingTrack = S1ForwardTrack(link ? std::max(1, link->fe->S1LoadingTrack()) : std::max(1, opt.s1MenuLine));
                mf.picture = 1.0f;
                layer.screen = 5;
                layer.loadingTrack = mf.loadingTrack;
                layer.title = s1words::kLoading < s1MenuWords.size() ? s1MenuWords[s1words::kLoading] : std::string();
                if (s1SceneShown != ScreenId::S1Loading) mf.cut = true;
            }
            s1SceneShown = black ? ScreenId::Title : s1Screen;
            s1MenuWasPage = false;
            if (black) s1MenuScene->Clear();
            else s1MenuScene->Apply(mf);
            if (s1MenuScene->BackdropVersion() != s1BackdropVersion)
            {
                s1BackdropVersion = s1MenuScene->BackdropVersion();
                renderer.RefreshBackdrop(*s1MenuScene); // the screen's own picture (MENU4H, the track's LOADnH)
            }
            if (mf.cut) renderer.ResetHistory();
            overlay.hud.clear();
            const std::string noHint;
            const auto& hint = link && s1Screen == ScreenId::S1Car ? link->fe->S1GhostLine() : noHint;
            if (link && !black && mf.picture >= 1.0f && s1Screen == ScreenId::S1Car && link->fe->S1CarState().Ready())
                pointer.Enable();
            if (!black) s1View.BuildSelect(overlay, font, layer, hint, device.Width(), device.Height(), &pointer);
            renderer.SetOverlay(&overlay);
            renderer.SetDisplayFade(black ? 0.0f : mf.picture);
            music.SetFade(1.0f);
        }
        else if (s1MenuScene && s1ViewOk && (s1PageNow || !link) && (s1Screen == ScreenId::S1Name || s1Screen == ScreenId::S1Track))
        {
            // Predict the initial row as the name ring opens. Follow a changed selection
            // only after the slide and the previous read finish. Never wait during a slide.
            if (link && link->fe->S1Original() && (!s1CarsJob.valid() ||
                (s1Screen == ScreenId::S1Track && link->fe->S1TrackState().Ready() &&
                 s1CarsJob.wait_for(std::chrono::seconds(0)) == std::future_status::ready)))
                if (const ContentTrack* t = link->fe->S1LikelyCarTrack(); t && !t->sets.empty() &&
                                                                           s1MenuScene->CarsTrack() != t->sets[0].file &&
                                                                           s1CarsFailed != t->sets[0].file)
                    startCarsJob(t->sets[0].file);
            // ENTER YOUR NAME and TRACK SELECTION (S1-072 increment 4a): the ring of letter cubes and the row of track
            // maquettes in the same scene, their models following the front end's state; alone, one of them.
            const double step = frame == sessionFirstFrame ? 0.0 : std::min(dt, 0.05); // a picture upload is no jump
            S1FrontView::SelectLayer layer;
            S1MenuFrame mf;
            if (s1Screen == ScreenId::S1Name)
            {
                const S1NameEntry name = link ? link->fe->S1NameState() : [] { S1NameEntry n; n.Open(S1Profile::kFreshName); return n; }();
                if (!s1Ring.IsOpen() || s1SceneShown != ScreenId::S1Name)
                {
                    s1Ring.Open(name.walk, name.Ring());
                    LogInfo("[s1-menu] ENTER YOUR NAME opens (the ring on %c)", char('A' + name.Ring()));
                }
                else s1Ring.Follow(name.walk, name.Ring());
                s1Ring.Advance(step);
                mf = s1Ring.Frame();
                layer.screen = 2;
                layer.title = s1words::kNameTitle < s1MenuWords.size() ? s1MenuWords[s1words::kNameTitle] : std::string();
                layer.name = name.name;
                layer.position = name.position;
            }
            else
            {
                const S1TrackChoice row = link ? link->fe->S1TrackState() : [] { S1TrackChoice c; c.Open({1, 2, 3}, 0); return c; }();
                if (!s1Row.IsOpen() || s1SceneShown != ScreenId::S1Track)
                {
                    s1Row.Open(row.tracks, row.CameraIndex());
                    LogInfo("[s1-menu] TRACK SELECTION opens (%zu tracks, on track %d)", row.tracks.size(), row.Track());
                }
                else s1Row.Follow(row.tracks, row.CameraIndex());
                s1Row.Advance(step);
                mf = s1Row.Frame();
                layer.screen = 3;
                layer.title = s1words::kTrackTitle < s1MenuWords.size() ? s1MenuWords[s1words::kTrackTitle] : std::string();
                if (link && link->fe->S1TrackNotice() && s1words::kNewTrack < s1MenuWords.size())
                    layer.trackNotice = s1MenuWords[s1words::kNewTrack];
                layer.trackName = link ? link->fe->S1TrackName(row.Track())
                                : row.Track() >= 1 && size_t(row.Track()) <= s1TrackWords.size() ? s1TrackWords[size_t(row.Track() - 1)]
                                                                                              : std::string();
                layer.left = row.index > 0;
                layer.right = row.index + 1 < int(row.tracks.size());
                layer.lit = row.Lit();
            }
            s1SceneShown = s1Screen;
            s1MenuWasPage = false; // back on a page later: it opens from outside (its fade-in, the logos)
            s1MenuScene->Apply(mf);
            if (s1MenuScene->BackdropVersion() != s1BackdropVersion)
            {
                s1BackdropVersion = s1MenuScene->BackdropVersion();
                renderer.RefreshBackdrop(*s1MenuScene); // the screen's own picture (MENU2H, MENU3H)
            }
            if (mf.cut) renderer.ResetHistory();
            overlay.hud.clear();
            if (link && mf.picture >= 1.0f)
            {
                if (s1Screen == ScreenId::S1Name && link->fe->S1NameState().Arrived())
                {
                    pointer.Enable();
                    s1MenuScene->AddRingTargets(pointer, device.Width(), device.Height());
                }
                if (s1Screen == ScreenId::S1Track && link->fe->S1TrackState().Ready()) pointer.Enable();
            }
            s1View.BuildSelect(overlay, font, layer, std::string(), device.Width(), device.Height(), &pointer);
            renderer.SetOverlay(&overlay);
            renderer.SetDisplayFade(mf.picture);
            music.SetFade(1.0f);
        }
        else if (s1MenuScene && s1ViewOk && (s1PageNow || !link))
        {
            // The original letter-cube menu (S1-072 increment 3a): the model follows the front end's page (a page
            // opened, a line chosen, a value changed, the pages left, NETWORK NOT FOUND); alone, one page of it.
            s1SceneShown = s1Screen;
            if (link)
            {
                Frontend& fe = *link->fe;
                std::vector<std::string> labels;
                for (const MenuRow& r : fe.Rows()) labels.push_back(r.label);
                if (!s1MenuModel.IsOpen() || fe.Screen() != s1MenuPageId || fe.S1PageEntries() != s1MenuEntries)
                {
                    // From outside the pages (this session's first page, back from a game screen): the fade-in and
                    // the logos; between the pages only the fly-in.
                    const bool outside = !s1MenuModel.IsOpen() || !s1MenuWasPage;
                    s1MenuModel.Open(labels, fe.Focus(), outside, fe.S1PageEntries() - 1);
                    LogInfo("[s1-menu] %s opens (%s, the fly-in from %s)", fe.Title().c_str(), outside ? "from outside" : "between the pages",
                            s1MenuModel.FromBehind() ? "behind" : "the front");
                }
                else
                {
                    if (fe.Focus() != s1MenuModel.Chosen()) s1MenuModel.Choose(fe.Focus());
                    for (size_t i = 0; i < labels.size() && i < s1MenuModel.Lines(); ++i) s1MenuModel.Change(int(i), labels[i]);
                }
                s1MenuPageId = fe.Screen();
                s1MenuEntries = fe.S1PageEntries();
                if (fe.S1LeavingToGame()) s1MenuModel.Leave();
                s1MenuModel.SetNotFound(fe.S1NetworkNotFound());
            }
            else if (!s1MenuModel.IsOpen())
            {
                // Alone (screenshots): the main page or the options page with the original's default values.
                auto word = [&](size_t i) { return i < s1MenuWords.size() ? s1MenuWords[i] : std::string("ITEM"); };
                std::vector<std::string> lines;
                if (opt.s1MenuPage == "options")
                    lines = {word(s1words::kDetail + 2), word(s1words::kDifficulty + 1), word(s1words::kLaps), word(s1words::kSpeech + 1),
                             word(s1words::kMusic + 1), word(s1words::kRecords)};
                else
                    for (size_t i = 0; i < 5; ++i) lines.push_back(word(s1words::kMain + i));
                s1MenuModel.Open(lines, opt.s1MenuLine, true, 0);
            }
            s1MenuModel.Advance(frame == sessionFirstFrame ? 0.0 : dt);
            const S1MenuFrame mf = s1MenuModel.Frame();
            if (link && !link->fe->S1Leaving() && s1MenuModel.CanPoint()) pointer.Enable(&s1MenuModel);
            s1MenuScene->Apply(mf);
            if (s1MenuScene->BackdropVersion() != s1BackdropVersion)
            {
                s1BackdropVersion = s1MenuScene->BackdropVersion();
                renderer.RefreshBackdrop(*s1MenuScene); // back from the name ring or the track row: the pages' picture
            }
            if (mf.cut) renderer.ResetHistory(); // a new page at once: no history across it
            overlay.hud.clear();
            s1View.BuildMenu(overlay, font, mf, s1MenuWords.size() > s1words::kNetworkNotFound ? s1MenuWords[s1words::kNetworkNotFound]
                                                                                               : std::string(),
                             std::string(), device.Width(), device.Height());
            renderer.SetOverlay(&overlay);
            // The page's own fade-in, and its fade-out (idle return, leaving for a game screen: Frontend::Tick's clock).
            const float leave = link ? link->fe->S1PageLevel() : 1.0f;
            renderer.SetDisplayFade(mf.picture * leave);
            music.SetFade(link && link->fe->S1Leaving() && !link->fe->S1LeavingToGame() ? leave : 1.0f);
            s1MenuWasPage = true;
        }
        else if (s1PageNow)
        {
            // Content without the letter cubes: the flat page over the static scene (increment 1's) and its fade-in.
            Frontend& fe = *link->fe;
            std::vector<S1FrontView::PageRow> rows;
            for (const MenuRow& r : fe.Rows()) rows.push_back({r.label, r.enabled});
            overlay.hud.clear();
            if (s1PageFade >= 1.0f && !fe.S1Leaving()) pointer.Enable();
            s1View.BuildMainPage(overlay, font, rows, fe.Focus(), std::string(), device.Width(), device.Height(), &pointer);
            renderer.SetOverlay(&overlay);
            s1PageFade = std::min(1.0f, s1PageFade + float(dt / s1intro::kMenuFadeIn));
            // Its fade-out before the idle return to the attract race (Frontend::Tick runs that clock).
            renderer.SetDisplayFade(s1PageFade * fe.S1PageLevel());
            music.SetFade(fe.S1PageLevel());
        }
        else if (link && link->fe->Screen() == ScreenId::S1PlayAgain)
        {
            // Screamer 1's PLAY AGAIN? over its race (increment 5a; its overlay is built with the HUD above): the question's
            // clock, and the way out's 0.5 s fade of picture and music (R1).
            link->fe->Tick(dt);
            renderer.SetDisplayFade(link->fe->S1RaceLevel());
            music.SetFade(link->fe->S1RaceLevel());
        }
        else if (link && link->fe->Active() && menuView.Ready())
        {
            // The menus over the backdrop, or the pause menu / results over the race. In the S1 menu session another
            // screen (the remaster's race setup) covers the pages: no cubes, the menus' own background.
            if (s1MenuScene)
            {
                s1MenuScene->Clear();
                // Settings temporarily cover the same page. Keep the ring and
                // row positions and their animations until the return.
                if (s1Screen != ScreenId::Options && s1Screen != ScreenId::OptionsPage)
                {
                    s1MenuWasPage = false;
                    s1SceneShown = ScreenId::Title;
                }
            }
            if (!s1PageBefore) link->fe->Tick(dt);
            menuView.Build(overlay, font, *link->fe, device.Width(), device.Height(),
                           link->staticBackdrop || s1MenuScene != nullptr, renderFallback());
            if (link->fe->Screen() != ScreenId::Loading && link->fe->Screen() != ScreenId::S1Loading) pointer.Enable();
            renderer.SetOverlay(&overlay);
            renderer.SetDisplayFade(1.0f);
        }

        if (link && link->fe->Active() && !s1Intro)
            menuView.BuildNavigation(overlay, font, *link->fe, device.Width(), device.Height(), pointer,
                                     link->input.Pointing() ? g_menuRaw.mouseX : -1.0f, g_menuRaw.mouseY);

        if (hole)
        {
            hole->Select(static_cast<size_t>(opt.holeCheckFrom + (opt.holeCheckHold ? 0 : frame)));
            renderer.SetOverlay(nullptr); // no HUD / smoke over the counted image
            if (!opt.holeCheckHold && !opt.holeCheckLook) renderer.ResetHistory(); // camera cuts
        }
        const bool lastFrame = opt.frames > 0 && frame == opt.frames - 1;
        const bool wantScreenshot = lastFrame && !opt.screenshot.empty();
        const bool capture = recording || wantScreenshot || hole;
        if (capture) renderer.RequestScreenshot();
        // Lighting / weather of this frame (EnvironmentTools.cpp): clock, weather, car lamps,
        // light list, rain streaks, lamp glows, spray; the tyre smoke's light for the next frame.
        // The effects draw the water spray and the jet flame: no overlay spray or exhaust glow then.
        lighting.overlaySpray = !(screamer && effects.settings.enabled);
        lighting.exhaustGlow = !(screamer && effects.settings.enabled && effects.HasFlames());
        if (course)
        {
            uint64_t version = 0;
            const std::vector<uint8_t>* sky = course->Sky(version);
            if (sky && version != courseSkyVersion) lighting.RefreshSkyline(*sky); // the legs' blended sky
            courseSkyVersion = version;
            const float blend = frame == 0 ? 1.0f : 1.0f - std::exp(-float(dt) * 2.0f);
            lighting.env.city += blend * (course->LocalLightPollution() - lighting.env.city);
        }
        lighting.Update(simTime, paused ? 0.0f : static_cast<float>(dt), *scene, screamer, renderer,
                        screamer && font.width > 0 ? &overlay : nullptr);
        if (hole && !opt.holeCheckLook) renderer.ClearEnvironment(); // the wrapper's magenta sky, no fog, no lamps
        {
            const EnvironmentParams& ep = lighting.params;
            const bool forced = lighting.env.windForce >= 0.0f;
            renderer.wind.dir = ep.windDir;
            renderer.wind.strength = forced ? ep.windStrength : std::max(trackWind.strength, ep.windStrength);
            renderer.wind.gust = forced ? ep.windGustiness : std::max(trackWind.gust, ep.windGustiness);
        }

        if (timings) timings->Mark(FrameStalls::Overlay);
        device.BeginFrame(timings);
        const auto inset = preview && screamer ?
            screamer->PreviewMirror(*preview, float(device.Width()) / float(device.Height())) : MirrorInset{};
        const IScene& frameScene = hole ? static_cast<const IScene&>(*hole) : *scene;
        renderer.Render(frameScene, static_cast<float>(simTime), inset.mask ? &inset : nullptr);
        if (link && endAfterFrame)
        {
            // Keep the original dark transitions, including PLAY AGAIN?.
            using View = LoadingScreen::View;
            const auto page = link->fe->Screen();
            loading.Begin(device, page == ScreenId::Loading ? View::Selector
                                : page == ScreenId::S1Loading ? View::Picture : View::Black);
        }
        device.EndFrame(vsync, timings);
        if (timings)
        {
            if (frame == sessionFirstFrame) QueryPerformanceCounter(&firstPresent);
            if (timings->captureFence)
            {
                renderer.gpuTimings.Submitted({frameTimesMs.size(), timings->deviceFrame, timings->slot,
                                              timings->target, timings->completed, device.SlotFence(timings->slot)});
                timings->captureFence = renderer.gpuTimings.Pending();
            }
        }
        ++frame;
        ++framesSinceTitle;
        if (audioOffline) // this frame's 1/60 s of the session's sound (silence when the session has none)
        {
            std::vector<float>& a = platform->audio;
            const size_t want = size_t(frame) * kMusicRate / 60 * 2, have = a.size();
            if (want > have)
            {
                a.resize(want, 0.0f);
                if (music.Active()) music.RenderOffline(a.data() + have, (want - have) / 2);
            }
        }

        if (capture)
        {
            device.WaitIdle();
            UINT cw = 0, ch = 0;
            if (renderer.ReadCapture(capturePixels, cw, ch))
            {
                if (hole && !opt.holeCheckLook && renderer.debugView == DebugView::Coverage)
                {
                    ++holeSamples;
                    const HoleCheckScene::Counts c = hole->Measure(capturePixels, cw, ch);
                    if (opt.holeCheck == L"cars" && c.magenta == size_t(cw) * ch)
                    {
                        LogError("Hole check: the selected car has no visible coverage");
                        exitCode = 1;
                        running = false;
                    }
                    LogInfo("Hole check %d %s: background %zu, holes %zu", frame - 1, hole->ViewName().c_str(),
                            c.magenta, c.holes);
                    holePixels += c.holes;
                    if (c.holes > 0) ++holeViews;
                    if (c.holes > holeWorst)
                    {
                        holeWorst = c.holes;
                        holeWorstName = hole->ViewName();
                    }
                    // Evidence selection only: never change counts or the strict exit status.
                    if (!opt.holeCheckPng.empty() && c.holes > 0 &&
                        (opt.holeCheckPngAll || (c.holes >= 20 && holePngs < 80)))
                    {
                        wchar_t name[64];
                        swprintf_s(name, L"\\holecheck_%04d.png", frame - 1);
                        if (Renderer::WritePng(opt.holeCheckPng + name, capturePixels, cw, ch)) ++holePngs;
                    }
                }
                if (recording)
                {
                    const bool ready = video.Started() || video.Start(opt.ffmpeg, opt.record, cw & ~1u, ch & ~1u, 60);
                    const auto* pixels = &capturePixels;
                    if (ready && (cw != video.Width() || ch != video.Height()))
                    {
                        // The encoder size stays fixed across window resizes and menu sessions.
                        // Preserve the top-left crop and pad uncovered rows or columns with black.
                        const size_t stride = size_t(video.Width()) * 4;
                        const size_t copy = size_t(std::min(cw, video.Width())) * 4;
                        videoPixels.assign(stride * video.Height(), 0);
                        for (UINT y = 0; y < std::min(ch, video.Height()); ++y)
                            std::memcpy(videoPixels.data() + size_t(y) * stride,
                                        capturePixels.data() + size_t(y) * cw * 4, copy);
                        pixels = &videoPixels;
                    }
                    if (!ready || !video.WriteFrame(*pixels))
                    {
                        LogError("Recording stopped at frame %d", frame);
                        exitCode = 1;
                        if (link) link->end = SessionLink::End::Quit;
                        break;
                    }
                }
                if (wantScreenshot && !Renderer::WritePng(opt.screenshot, capturePixels, cw, ch)) exitCode = 1;
                else if (wantScreenshot)
                {
                    screenshotSaved = true;
                    const CameraState& c = frameScene.Camera();
                    LogInfo("Screenshot camera: eye %.3f %.3f %.3f target %.3f %.3f %.3f fovY %.4f", c.eye.x, c.eye.y,
                            c.eye.z, c.target.x, c.target.y, c.target.z, c.fovY);
                }
            }
            else if (recording)
            {
                LogError("Missing video capture at frame %d", frame);
                exitCode = 1;
                if (link) link->end = SessionLink::End::Quit;
                break;
            }
        }

        const double sinceTitle = double(now.QuadPart - titleTime.QuadPart) / double(freq.QuadPart);
        if (sinceTitle > 0.5)
        {
            wchar_t title[768];
            const RenderFallback status = renderFallback();
            swprintf_s(title, L"The Screamer Experience (%.260s) | %hs%hs%hs | %ux%u -> %ux%u | %.0f fps | %s | vsync %s | %hs",
                       opt.track.empty() ? L"test scene" : opt.track.c_str(),
                       status.upscaling ? status.upscaling : UpscaleModeName(renderer.Mode()),
                       status.lighting ? " | " : "", status.lighting ? status.lighting : "", renderer.RenderWidth(), renderer.RenderHeight(),
                       device.Width(), device.Height(), double(framesSinceTitle) / sinceTitle,
                       device.Adapter().name.c_str(), vsync ? L"on" : L"off", DebugViewName(renderer.debugView));
            lighting.AppendTitle(title, sizeof(title) / sizeof(title[0]));
            SetWindowTextW(hwnd, title);
            titleTime = now;
            framesSinceTitle = 0;
        }

        if (timings) timings->Mark(FrameStalls::Finish);
        if (lastFrame)
        {
            running = false;
            if (link) link->end = SessionLink::End::Quit; // --frames: the whole front end's run
        }
        // A recorded bracket uses the same scene transitions as confirming
        // each result. Leave the final board up for the rest of the film.
        if (running && bracket && link && opt.race.autopilot && match->Round().Over() &&
            bracket->Active() && !paused && simTime > match->Round().Clock() + 8.5)
        {
            link->end = SessionLink::End::Restart;
            running = false;
        }
        if (endAfterFrame) running = false; // the loading screen is up: the next session takes over
    }

    device.WaitIdle();
    if (opt.gpuTimings) renderer.gpuTimings.Report(frameTimesMs.size());
    if (s1Keys && link) link->fe->SaveS1RaceView(raceView);
    if (hole && holeSamples)
        LogInfo("Hole check summary (%s): %zu frames, %zu with holes, %zu hole pixels, worst %zu (%s)",
                WideToUtf8(opt.holeCheck).c_str(), holeSamples, holeViews, holePixels, holeWorst, holeWorstName.c_str());
    else if (hole)
        LogInfo("Hole check visual capture only: no depth-coverage measurements");
    if (hole && !opt.holeCheckLook && opt.view == DebugView::Coverage &&
        (holeSamples == 0 || (opt.holeCheckBody && holePixels != 0))) exitCode = 1;
    if (recording && !link && !video.Finish()) exitCode = 1; // the front end finishes its video at the end
    if (audioOffline && !link && !WriteWavStereo16(opt.audioCapture, platform->audio)) exitCode = 1;
    if (!opt.screenshot.empty() && !screenshotSaved && (!link || link->end == SessionLink::End::Quit))
    {
        LogError("No screenshot was captured");
        exitCode = 1;
    }
    if (firstPresent.QuadPart)
        LogInfo("Session start to first present (frame %d): %.3f ms", sessionFirstFrame,
                1000.0 * double(firstPresent.QuadPart - sessionStart.QuadPart) / double(freq.QuadPart));
    LogInfo("Rendered %d frames, final mode %s, render %ux%u", frame, UpscaleModeName(renderer.Mode()),
            renderer.RenderWidth(), renderer.RenderHeight());
    if (screamer) screamer->FinishDamage(); // damage cost statistics (and dumps with --damage-dump)
    if (screamer) screamer->FinishEnvDamage(); // environment damage statistics (and dumps with --env-damage-dump)
    if (frameTimesMs.size() > 10)
    {
        std::vector<float> sorted = frameTimesMs;
        std::sort(sorted.begin(), sorted.end());
        const float median = sorted[sorted.size() / 2];
        double sum = 0.0;
        for (float t : frameTimesMs) sum += t;
        size_t hitches = 0;
        for (float t : frameTimesMs)
            if (t > 1.5f * median) ++hitches;
        LogInfo("Frame times: avg %.2f ms, median %.2f, p99 %.2f, max %.2f, hitches (>1.5x median) %zu of %zu",
                sum / frameTimesMs.size(), median, sorted[sorted.size() * 99 / 100], sorted.back(), hitches,
                frameTimesMs.size());
        std::string where;
        double elapsed = 0.0;
        size_t listed = 0;
        for (float t : frameTimesMs)
        {
            elapsed += t;
            if (t > 1.5f * median && listed++ < 12)
            {
                char item[48];
                snprintf(item, sizeof(item), " %.0fms@%.2fs", t, elapsed / 1000.0);
                where += item;
            }
        }
        if (!where.empty()) LogInfo("Hitches:%s", where.c_str());
    }
    if (!opt.frameLog.empty())
    {
        // Defer output until the session ends so the log does not stall the following frame.
        for (const auto& s : stalls.samples)
        {
            using F = FrameStalls;
            const auto& t = s.ms;
            const double update = t[F::Controls] + t[F::Scene] + t[F::CameraAudio] + t[F::Overlay];
            LogInfo("Frame stall %zu: %.3f ms (main thread wall ms: update %.3f, acquire %.3f, fence %.3f, "
                    "record %.3f, submit %.3f, present %.3f, finish %.3f, events %.3f)",
                    s.frame, frameTimesMs[s.frame - 1], update, t[F::Acquire], t[F::Fence], t[F::Record],
                    t[F::Submit], t[F::Present], t[F::Finish], t[F::Events]);
            LogInfo("Frame %zu: update wall ms: controls %.3f, scene %.3f, camera/audio %.3f, overlay/effects %.3f, "
                    "whole frame main thread CPU %.3f ms (coarse, -1 if unavailable)",
                    s.frame, t[F::Controls], t[F::Scene], t[F::CameraAudio], t[F::Overlay], s.threadMs);
            if (screamer)
                LogInfo("Frame %zu: within scene wall ms: physics %.3f, trace measurement %.3f, trace write %.3f, other %.3f",
                        s.frame, s.physicsMs, s.measureMs, s.writeMs,
                        t[F::Scene] - s.physicsMs - s.measureMs - s.writeMs);
        }
        FILE* f = nullptr;
        if (_wfopen_s(&f, opt.frameLog.c_str(), L"w") == 0 && f)
        {
            std::fprintf(f, "frame,sim_s,frame_ms\n");
            for (size_t i = 0; i < frameTimesMs.size(); ++i)
                std::fprintf(f, "%zu,%.4f,%.3f\n", i + 1, frameSimTimes[i], frameTimesMs[i]);
            std::fclose(f);
        }
    }

    if (race) race->Shutdown(); // says goodbye to the other players
    if (effects.settings.log && effects.Stats().frames) effects.LogSummary();
    // The device is idle. Free the session's resources while the window
    // thread keeps processing events, including at the menu-to-race handoff.
    loading.Prepare([&] {
        effectsRenderer.Shutdown();
        renderer.Shutdown();
    }, link && IsWindow(hwnd));
    if (ownPlatform)
    {
        dlss.Shutdown();  // slShutdown before the device and DXGI objects are destroyed
        device.Shutdown(); // releases the Streamline proxies (swap chain, factory, device)
        dlss.Unload();     // sl.interposer.dll holds the proxy code: unload it last
        if (IsWindow(hwnd)) DestroyWindow(hwnd);
    }
    else
    {
        dlss.FreeResources(); // the next session's renderer makes its own DLSS feature
    }
    CoUninitialize();
    return exitCode;
}

// The front end's own options of a session's command line: presentation and recording options
// of the real command line are kept for every session; content and race options come from the
// menus (src/Frontend.cpp builds them).
std::vector<std::wstring> FrontendBaseArgs(int argc, wchar_t** argv)
{
    static const struct
    {
        const wchar_t* name;
        int values;
    } keep[] = {{L"--width", 1},        {L"--height", 1},    {L"--fullscreen", 0}, {L"--adapter", 1},   {L"--mode", 1},
                {L"--frames", 1},       {L"--record", 1},    {L"--ffmpeg", 1},     {L"--verbose", 0},   {L"--debug-layer", 0},
                {L"--gbv", 0},          {L"--debug", 0},     {L"--no-streamline", 0}, {L"--waitable", 0}, {L"--frame-log", 1},
                {L"--seconds", 1},      {L"--no-vsync", 0},  {L"--screenshot", 1}, {L"--look", 1},      {L"--look-file", 1},
                {L"--records", 1},      {L"--ghost-dir", 1}, {L"--music-cue", 1}, {L"--force-raster", 0},
                {L"--allow-uma-dxr", 0}, {L"--gpu-timings", 0}, {L"--gpu-countdown-timings", 0},
                {L"--no-car-finish", 0}, {L"--car-finish", 0}, {L"--no-hd", 0},
                {L"--no-waterfalls", 0}, {L"--waterfall-flow", 1}, {L"--waterfall-foam", 1},
                {L"--waterfall-ripple", 1}, {L"--waterfall-mist", 1}, {L"--no-rainbow", 0},
                {L"--no-anim", 0}, {L"--original-anim", 0}, {L"--camera-fix", 1}, {L"--audio-capture", 1}};
    std::vector<std::wstring> out;
    for (int i = 1; i < argc; ++i)
    {
        bool kept = false;
        for (const auto& k : keep)
            if (argv[i] == std::wstring(k.name) && i + k.values < argc)
            {
                for (int j = 0; j <= k.values; ++j) out.push_back(argv[i + j]);
                i += k.values;
                kept = true;
                break;
            }
        if (!kept && std::wstring(argv[i]) == L"--seed" && i + 1 < argc) { ++i; continue; }
        if (!kept && std::wstring(argv[i]).rfind(L"--", 0) == 0 && argv[i] != std::wstring(L"--menu") &&
            argv[i] != std::wstring(L"--menu-script") && argv[i] != std::wstring(L"--settings") &&
            argv[i] != std::wstring(L"--content-index"))
            LogInfo("Front end: %s is left to the menus' choices", WideToUtf8(argv[i]).c_str());
    }
    return out;
}

bool ParseArgList(const std::vector<std::wstring>& args, Options& o)
{
    std::vector<wchar_t*> argv;
    static wchar_t exe[] = L"tse.exe";
    argv.push_back(exe);
    std::vector<std::wstring> copy = args;
    for (std::wstring& a : copy) argv.push_back(a.data());
    return ParseArgs(int(argv.size()), argv.data(), o);
}

// The menus: one window and device for the whole run, a session per backdrop or race (src/
// Frontend.* decides, Run draws). Settings in %APPDATA%\TheScreamerExperience\settings.json.
int RunFrontend(int argc, wchar_t** argv, const Options& cli)
{
    CHECK_HR(CoInitializeEx(nullptr, COINIT_MULTITHREADED));
    FrontendSettings settings;
    const std::wstring settingsPath = !cli.settingsFile.empty() ? cli.settingsFile : FrontendSettings::DefaultFile();
    if (settings.Load(settingsPath)) LogInfo("Front end: settings %s", WideToUtf8(settingsPath).c_str());
    else LogInfo("Front end: default settings (saved to %s on change)", WideToUtf8(settingsPath).c_str());
    ContentIndex index;
    std::wstring indexPath = cli.contentIndex;
    if (indexPath.empty() && !settings.contentIndex.empty()) indexPath = Utf8ToWide(settings.contentIndex);
    if (indexPath.empty()) indexPath = ContentIndex::FindDefault();
    std::string err;
    const bool haveIndex = !indexPath.empty() && index.Load(indexPath, &err);
    if (haveIndex) LogInfo("Front end: content index %s: %s", WideToUtf8(indexPath).c_str(), index.Summary().c_str());
    else LogInfo("Front end: no content index (%s)", err.empty() ? "not found" : err.c_str());

    Frontend fe;
    if (!cli.race.records.empty()) fe.recordsFile = cli.race.records;
    fe.Init(haveIndex ? &index : nullptr, &settings, settingsPath);
    fe.SetS1ReverseTest(cli.s1TestReverse);
    if (cli.s1UnlockAll) fe.UnlockS1ForSession();
    fe.SetChampionshipTestResults(cli.championshipResults);
    std::vector<std::wstring> base = FrontendBaseArgs(argc, argv);
    if (settings.fullscreen && std::find(base.begin(), base.end(), L"--fullscreen") == base.end()) base.push_back(L"--fullscreen");
    Platform platform;
    SessionLink link;
    link.fe = &fe;
    link.index = haveIndex ? &index : nullptr;
    if (!cli.menuScript.empty() && !LoadMenuScript(cli.menuScript, link.script, true)) return 1;

    bool inMenu = true;
    bool staticFallback = false; // the backdrop track did not load: the static backdrop
    LaunchRequest current;
    unsigned matchOffset = 0;
    int rc = 0;
    for (int sessions = 0;; ++sessions)
    {
        LaunchRequest req = inMenu ? fe.BackdropRequest() : current;
        if (inMenu && staticFallback) req.args = {L"--test-scene", L"--no-hud"};
        std::vector<std::wstring> args = base;
        args.insert(args.end(), req.args.begin(), req.args.end());
        if (!inMenu && link.autopilot && req.kind != "join" && req.kind != "host" && req.kind != "s1intro" && req.kind != "s1replay")
            args.push_back(L"--autopilot");
        Options o;
        if (!ParseArgList(args, o))
        {
            LogError("Front end: cannot start %s", LaunchRequest{args, "", "", "", "", ""}.CommandLine().c_str());
            if (!inMenu)
            {
                inMenu = true;
                continue;
            }
            rc = 1;
            break;
        }
        link.backdrop = inMenu;
        link.staticBackdrop = inMenu && o.testScene;
        // Keep ordinary races on their own seed. A scripted Destruction session
        // can replay a complete bracket or precise spawn rotation.
        if (!o.destruction.empty()) o.seed = cli.seed + matchOffset;
        link.launched = req;
        link.end = SessionLink::End::None;
        link.loaded = false;
        if (inMenu) { link.bracket.Leave(); fe.EnterMenu(); }
        else
        {
            fe.EnterRace(req);
            if (fe.ForceCareerResult())
            {
                inMenu = true;
                continue;
            }
        }
        LogInfo("Front end: %s session: tse.exe %s", inMenu ? "menu" : req.kind.c_str(),
                LaunchRequest{args, "", "", "", "", ""}.CommandLine().c_str());
        int r = 0;
        try
        {
            if (o.split)
            {
                link.loading.Reset();
                r = RunSplitScreen(args, o.width, o.height, o.fullscreen, platform.hwnd);
                link.end = SessionLink::End::Menu;
                g_menuRaw = {};
                g_window.keys.clear();
            }
            else r = Run(o, &platform, &link);
        }
        catch (const LoadingScreen::Closed&)
        {
            link.loading.Reset();
            break;
        }
        catch (const std::exception& e)
        {
            LogError("Front end: session failed: %s", e.what());
            r = 1;
            if (!platform.ready) break;
        }
        if (r != 0) link.loading.Reset();
        if (link.end == SessionLink::End::Launch)
        {
            current = fe.Launch();
            matchOffset = 0;
            inMenu = false;
        }
        else if (link.end == SessionLink::End::PlayAgain)
        {
            fe.RerollDestructionTime(current);
            ++matchOffset; // Preserve the usual slot rotation when reloading the scene.
            inMenu = false;
        }
        else if (link.end == SessionLink::End::Restart) inMenu = false;
        else if (link.end == SessionLink::End::Menu) inMenu = true;
        else if (link.end == SessionLink::End::IntroDone) inMenu = true; // Screamer 1's main page
        else if (link.end == SessionLink::End::Quit) break;
        else if (!link.loaded && !inMenu) // the race did not load (bad file): back to the menus
        {
            LogError("Front end: the race could not be loaded (exit %d): back to the menu", r);
            inMenu = true;
        }
        else if (!link.loaded && inMenu && !staticFallback)
        {
            LogWarn("Front end: the backdrop did not load (exit %d): static backdrop", r);
            staticFallback = true;
        }
        else
        {
            rc = r; // the window was closed
            break;
        }
    }
    link.loading.Reset();
    if (platform.video.Started() && !platform.video.Finish()) rc = 1;
    if (!cli.audioCapture.empty() && !platform.audio.empty())
    {
        if (WriteWavStereo16(cli.audioCapture, platform.audio))
            LogInfo("Audio capture: %.2f s written to %s", double(platform.audio.size() / 2) / kMusicRate,
                    WideToUtf8(cli.audioCapture).c_str());
        else rc = 1;
    }
    if (platform.hwnd) // also release a partially created adapter on close during startup
    {
        platform.dlss.Shutdown();
        platform.device.Shutdown();
        platform.dlss.Unload();
        if (IsWindow(platform.hwnd)) DestroyWindow(platform.hwnd);
    }
    settings.Save(settingsPath);
    CoUninitialize();
    return rc;
}
} // namespace

int wmain(int argc, wchar_t** argv)
{
    int installationExitCode = 0;
    if (HandleInstallation(argc, argv, installationExitCode)) return installationExitCode;
    Options opt;
    profiles::Session profile;
    const bool explicitSlot = std::any_of(argv + 1, argv + argc, [](const wchar_t* a) {
        return std::wcsncmp(a, L"--profile-", 10) == 0;
    });
#ifdef TSE_S2_SETUP
    s2replay::Request replay;
    if (std::any_of(argv + 1, argv + argc, [](const wchar_t* a) {
            return !std::wcscmp(a, L"--s2-replay") || !std::wcscmp(a, L"--s2-replay-out");
        }))
    {
        std::string error;
        if (!s2replay::Prepare(std::vector<std::wstring>(argv + 1, argv + argc), replay, error))
        {
            LogError("[s2-replay] %s", error.c_str());
            return 1;
        }
        if (!ParseArgList(replay.args, opt)) return 1;
        opt.s2Replay = &replay;
        opt.race.isolatedProfile = true;
    }
    else
#endif
    if (explicitSlot)
    {
        if (!profiles::Prepare(std::vector<std::wstring>(argv + 1, argv + argc), profile))
        {
            std::fprintf(stderr, "Profile: %s\n", profile.message.c_str());
            return 1;
        }
        std::printf("%s\n", profile.message.c_str());
        std::fflush(stdout);
        if (profile.raceArgs.empty()) return 0;
        if (!ParseArgList(profile.raceArgs, opt)) return 1;
        opt.profileSettings = &profile.settings;
        opt.race.drivingData = profile.drivingData;
        opt.race.isolatedProfile = true;
    }
    else if (!ParseArgs(argc, argv, opt)) return 1;
    if (!opt.checkPack.empty())
        return CheckContentPack(opt.checkPack, opt.track, opt.trackPack, opt.carPacks,
                                opt.seconds > 0.0 ? opt.seconds : 60.0);
    try
    {
        // The S1 intro and main page as CPU previews (the content's front-end pack), no window.
        if (!opt.s1IntroPreview.empty())
        {
            CHECK_HR(CoInitializeEx(nullptr, COINIT_MULTITHREADED));
            std::wstring manifest = opt.s1Front;
            if (manifest.empty())
            {
                ContentIndex index;
                const std::wstring ip = !opt.contentIndex.empty() ? opt.contentIndex : ContentIndex::FindDefault();
                if (!ip.empty() && index.Load(ip)) manifest = index.frontEnd;
            }
            const int rc = RunS1IntroPreview(opt.s1IntroPreview, manifest, opt.height, opt.menuBackdrop);
            CoUninitialize();
            return rc;
        }
        // Front end checks without a window: scripted menu tests, CPU previews of the screens.
        if (!opt.menuTest.empty() || !opt.menuPreview.empty())
        {
            CHECK_HR(CoInitializeEx(nullptr, COINIT_MULTITHREADED));
            const int rc = !opt.menuTest.empty()
                               ? RunMenuTest(opt.menuTest, opt.contentIndex, opt.settingsFile, opt.s1UnlockAll, opt.championshipResults)
                               : RunMenuPreview(opt.menuPreview, opt.contentIndex, opt.width, opt.height, opt.menuBackdrop,
                                                opt.race.records, opt.forceRaster, opt.noStreamline);
            CoUninitialize();
            return rc;
        }
        // A start without a race opens the menus; anything that names content or scripts a run
        // (track, course, pack, test scene, frames, screenshots, headless modes) skips them as before.
        const bool content = !opt.track.empty() || !opt.course.empty() || !opt.trackPack.empty() || opt.testScene ||
                             opt.s1FrontDiag || opt.s1Menu;
        const bool scripted = opt.frames > 0 || opt.seconds > 0.0 || opt.simOnly > 0.0 || !opt.screenshot.empty() ||
                              !opt.headlessDump.empty() || !opt.env.envDump.empty() || opt.env.lookList ||
                              opt.music.HeadlessTest() || opt.race.Enabled() || !opt.holeCheck.empty() || opt.checkVeg;
        if (opt.split)
        {
            if (opt.splitParent || opt.track.empty() || !opt.race.host.empty() || !opt.race.join.empty()) return 1;
            return RunSplitScreen(std::vector<std::wstring>(argv + 1, argv + argc), opt.width, opt.height, opt.fullscreen, nullptr);
        }
        if (opt.menu || (!content && !scripted)) return RunFrontend(argc, argv, opt);
        if (opt.playoffs && opt.simOnly > 0)
        {
            destruction::Playoffs bracket;
            for (int attempt = 0; attempt < 64; ++attempt)
            {
                const int code = Run(opt, nullptr, nullptr, &bracket);
                if (code || bracket.Champion() >= 0) return code;
            }
            LogError("Playoff simulation reached the rematch limit");
            return 1;
        }
        return Run(opt);
    }
    catch (const std::exception& e)
    {
        LogError("Fatal: %s", e.what());
        return 1;
    }
}
