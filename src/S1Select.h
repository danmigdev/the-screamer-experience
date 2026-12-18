#pragma once

// The original Screamer 1's ENTER YOUR NAME ring and TRACK SELECTION row (S1-072 increment 4a), CAR SELECTION row and
// LOADING (increment 4b) as models: the state the front end keeps (the name, the letter position, the ring's letter and
// the camera's walk to it, the rows' choices, their slides and input gates, the user's car data) and the scene at one
// moment (where every cube, maquette or car is and how it is turned, where the camera is, how far the picture has
// faded), and the race's start after LOADING, independent of any device. src/S1MenuScene.* turns the scene into engine
// meshes, src/S1FrontView.* draws the 2D layer, src/Frontend.* takes the input.
//
// Every number below was measured on the original running under DOSBox (guest-memory reads of the screens' object
// records and camera, its palette DAC, its own audio, screenshots of the DOSBox window: docs/plans/
// 20261204_002509_s1_front_inc4a_name_track.md); none comes from the original's code. Positions are in the original's
// units (256 per metre), angles in radians, times in seconds (the original's 50 frames per second).

#include "S1Menu.h"
#include "S1RaceGrid.h"

#include <string>
#include <vector>

namespace s1select
{
constexpr float kTurn = 6.28318531f;
constexpr float kUnit = kTurn / 2048.0f; // the original's angle unit
// Both screens open at once (the screen before goes black at the key) and fade in linearly from 0 to full in kFadeIn on
// their own clock; the original shows its first frame kShown into that clock (its loading).
constexpr double kFadeIn = 0.67;
constexpr double kShown = 0.15;
// The camera looks down by kPitch on both screens.
constexpr float kPitch = -204.0f * kUnit;
} // namespace s1select

namespace s1ring
{
using s1select::kTurn;
constexpr int kLetters = 26;       // A..Z around the ring, A at angle 0, each the next 1/26 turn on
constexpr float kRadius = 3500.0f; // the cubes' centres
constexpr float kRest = 160.0f;    // a cube's centre height at rest
// The drop-in: the cube of letter n starts kFirst + n kStep into the screen's clock, kDropOdd (B, D, F ...) or kDropEven
// (A, C, E ...) above its rest height, falls in half an arc and bounces in arcs of kArc, each arc's height kKeep of the
// one before less kLose (measured: 2900 -> 1064 -> 329 -> 35, 2400 -> 864 -> 249 -> 3, then at rest).
constexpr float kDropOdd = 2900.0f, kDropEven = 2400.0f;
constexpr double kArc = 0.90;
constexpr float kKeep = 0.4f, kLose = 96.0f;
constexpr double kFirst = 0.02, kStep = 0.0408;
// The ring's cubes are turned kTilt about their horizontal axis (their dim face up and out); the chosen letter turns to
// the camera's own angles (its bright face to the camera), both at kTiltRate, from the key on.
constexpr float kTilt = 716.0f * s1select::kUnit;
constexpr float kTiltRate = 4100.0f * s1select::kUnit; // radians per second (the pages' turn rate)
// The camera: on the chosen letter's side of the ring, kCamRadius from its centre, kCamHeight up, looking inwards and
// down; it walks from letter to letter in a straight line at kWalkRate letters per second, its angle turning evenly.
constexpr float kCamRadius = 4500.0f;
constexpr float kCamHeight = 1800.0f;
constexpr double kWalkRate = 8.0;
// The angle of letter n (0 = A), any integer (the ring wraps round).
inline float LetterAngle(double n) { return float(n / double(kLetters)) * kTurn; }
inline int Wrap(int n) { return ((n % kLetters) + kLetters) % kLetters; }
} // namespace s1ring

namespace s1row
{
constexpr int kTracks = 6;
// The maquettes stand kSpacing apart along -x (the row's first at 0), at height kModelY and depth kModelZ, all turning
// together at kSpin about their vertical axis; the camera stands kCamHeight up at depth kCamZ in front of the current
// one, looking down (s1select::kPitch).
constexpr float kSpacing = 40000.0f;
constexpr float kModelY = 0.0f, kModelZ = 2900.0f;
constexpr float kSpin = 256.0f * s1select::kUnit; // radians per second (one turn in 8 s)
constexpr float kSpinStart = 512.0f * s1select::kUnit; // their turn when the screen opens (each time)
constexpr float kCamHeight = 4800.0f, kCamZ = 13000.0f;
// The slide to another maquette: a quartic ease-out, 1 - (1 - t / kSlide)^4 (measured to 1e-5 of the way).
constexpr double kSlide = 1.053;
// The arrow of the side pressed lights for kLit; the next press is taken only after it (the slide 85 % done).
constexpr double kLit = 0.4;
constexpr double kGate = kLit;
// The share of the slide done t seconds after the press.
double SlideShare(double t);
} // namespace s1row

// CAR SELECTION (S1-072 increment 4b; docs/plans/20261204_013717_s1_front_inc4b_car_loading_race.md, measured on the
// original under DOSBox: 4a's session 2 and 4b's session 3, the car screen's object records and camera block, its
// framebuffers, DAC and audio).
namespace s1car
{
// The cars stand kSpacing apart along -x (the row's first at 0), at height kModelY and depth kModelZ, all turning
// together at kSpin about their vertical axis (one turn in 4 s) from kSpinStart each time the screen opens (the spin
// starts at the screen's first frame); the camera stands kCamHeight up at depth kCamZ in front of the current one,
// looking down by kPitch, and slides to the next car as on the track row (the same quartic ease-out over 1.053 s,
// measured to the unit over 4000 units). Entry k of the row is the original's car k: model k / 2 (the menu's records
// 1, 1, 2, 2 ... 7, 7), the automatic with the model's first paint job, then the manual with its second.
constexpr float kSpacing = 4000.0f;
constexpr float kModelY = 0.0f, kModelZ = 2900.0f;
constexpr float kSpin = 512.0f * s1select::kUnit;
constexpr float kSpinStart = 512.0f * s1select::kUnit;
constexpr float kCamHeight = 500.0f, kCamZ = 4100.0f;
constexpr float kPitch = -128.0f * s1select::kUnit;
// The original's projection puts the eye kEyeBack behind its camera point along the view axis (its race projection's,
// src/ClassicCamera.h [5]); on the car row, the nearest object of the menu scene, it shows: the race car's height on
// screen within -4 .. +5 % of the original's at five angles (the camera point alone: +3 .. +10 %).
constexpr float kEyeBack = 128.0f;
// The arrow of the side pressed lights for kLit (measured: lit 0.1-0.42 s after the key); a second press 0.12 s after
// a move is not taken and a held key moves once (measured); the gate's length is the track row's (inferred: kLit).
constexpr double kLit = 0.4;
constexpr double kGate = kLit;
inline int Model(int entry) { return entry / 2; }
inline int Paint(int entry) { return entry % 2; }
// The share of the slide done t seconds after the press (the track row's slide, measured again on the cars).
inline double SlideShare(double t) { return s1row::SlideShare(t); }
} // namespace s1car

// The user's TRACKDAT.TXT (comment lines removed): the track names, one per track, the six forward tracks first. The
// numeric lines between them are skipped.
std::vector<std::string> S1TrackNames(const std::vector<std::string>& trackdatLines);

// One car of the user's CARDAT.TXT: six lines each, its name, its gearbox (0 automatic, 1 manual), its MAX SPEED in
// km/h, its GRIP and ACCELERATION (0..4: the bars' 1..5 lit steps), and a flag the Bullet carries (locked until the
// championship unlocks it).
struct S1CarStats
{
    std::string name;
    bool manual = false;
    int maxSpeed = 0;
    int grip = 0, accel = 0;
    bool special = false;
};
// The cars of CARDAT.TXT's lines (comment lines removed), in order; a group that is not six well-formed lines ends the
// list (the cars before it are kept).
std::vector<S1CarStats> S1CarStatsFrom(const std::vector<std::string>& cardatLines);

// ---- The front end's state -------------------------------------------------------------------------------------

// ENTER YOUR NAME: three letters, the position being entered (0..2) and the ring's letter, which the three positions
// share: LEFT / RIGHT turn the ring one letter (round past Z and A) and put its letter at the position; UP / DOWN move
// the position (no wrap) and leave the ring where it is. The camera walks to the ring's letter at 8 letters a second;
// a key while it walks is taken when it arrives (one is kept: a held key walks on without stopping, as measured).
struct S1NameEntry
{
    std::string name = "AAA";
    int position = 0;
    int target = 0;     // the ring's letter, unwrapped (the camera's walk runs on round the ring)
    double walk = 0.0;  // the camera's place in letters (unwrapped)
    int pending = 0;    // a turn taken when the camera arrives (-1, 0, +1)
    void Open(const std::string& n); // the profile's name, the first position, the ring and the camera on its letter
    int Ring() const { return s1ring::Wrap(target); }
    bool Arrived() const { return walk == double(target); }
    bool Up();                       // false: the position did not move (the first)
    bool Down();                     // false: the last
    void Turn(int d);                // LEFT -1, RIGHT +1
    void Advance(double dt);
};

// TRACK SELECTION: the layouts of the row (1..6 forward, 7..12 reverse), the current one and the slide since the last move
// (a press is taken only once the arrow's light is over).
struct S1TrackChoice
{
    std::vector<int> tracks;
    int index = 0, from = 0;
    double slide = 1e9; // seconds since the last move
    int lit = 0;        // the arrow of the last move: -1 left, +1 right
    void Open(const std::vector<int>& row, int current);
    bool Ready() const { return slide >= s1row::kGate; }
    bool Left();  // false: refused (the first track, or too soon)
    bool Right(); // false: the last track, or too soon
    void Advance(double dt) { slide += dt; }
    int Track() const { return index >= 0 && size_t(index) < tracks.size() ? tracks[size_t(index)] : 0; }
    int Lit() const { return slide < s1row::kLit ? lit : 0; }
    double CameraIndex() const; // where the camera is along the row (index units)
};

// CAR SELECTION: the row's entries (CARDAT indices 0..), the current one and the slide since the last move. A press is
// taken only once the arrow's light is over; a held key (its repeats) does not move the row (measured).
struct S1CarChoice
{
    std::vector<int> cars;
    int index = 0, from = 0;
    double slide = 1e9; // seconds since the last move
    int lit = 0;        // the arrow of the last move: -1 left, +1 right
    void Open(const std::vector<int>& row, int current);
    bool Ready() const { return slide >= s1car::kGate; }
    bool Left();  // false: refused (the first car, or too soon)
    bool Right(); // false: the last car, or too soon
    void Advance(double dt) { slide += dt; }
    int Car() const { return index >= 0 && size_t(index) < cars.size() ? cars[size_t(index)] : -1; }
    int Lit() const { return slide < s1car::kLit ? lit : 0; }
    double CameraIndex() const; // where the camera is along the row (index units)
};

// ---- The scenes ------------------------------------------------------------------------------------------------

class S1NameRing
{
public:
    // The screen opens: the cubes drop in; the camera on the walk's place.
    void Open(double walk, int chosen);
    // The camera's place (letters, unwrapped) and the chosen letter (0..25) now.
    void Follow(double walk, int chosen);
    void Advance(double dt);
    S1MenuFrame Frame(); // the moment now (clears the cut flag)
    S1MenuFrame At() const;
    double Clock() const { return clock_; }
    bool IsOpen() const { return open_; }
    float Tilt(int letter) const { return tilt_[s1ring::Wrap(letter)]; }
    // Height of letter n's cube above its rest place t seconds after its own drop started.
    static float DropHeight(int n, double t);
    // The camera's place and angle for a walk position (letters, unwrapped): on the straight line between the two
    // letters' camera points.
    static void CameraAt(double walk, float& x, float& z, float& yaw);

private:
    bool open_ = false, cut_ = false;
    double clock_ = 0.0, walk_ = 0.0;
    int chosen_ = 0;
    float tilt_[s1ring::kLetters] = {};
};

class S1TrackRow
{
public:
    void Open(const std::vector<int>& tracks, double cameraIndex);
    void Follow(const std::vector<int>& tracks, double cameraIndex)
    {
        // A live unlock changes the displayed row without restarting its spin or fade.
        if (tracks_ != tracks)
        {
            tracks_ = tracks;
            cut_ = true;
        }
        camera_ = cameraIndex;
    }
    void Advance(double dt);
    S1MenuFrame Frame();
    S1MenuFrame At() const;
    double Clock() const { return clock_; }
    bool IsOpen() const { return open_; }

private:
    bool open_ = false, cut_ = false;
    double clock_ = 0.0, camera_ = 0.0;
    std::vector<int> tracks_;
};

// The car row: the row's cars (CARDAT entries), each at its place, all turning together; the camera on the slide.
class S1CarRow
{
public:
    void Open(const std::vector<int>& cars, double cameraIndex);
    void Follow(const std::vector<int>& cars, double cameraIndex)
    {
        // A live unlock changes the displayed row without restarting its spin or fade.
        if (cars_ != cars)
        {
            cars_ = cars;
            cut_ = true;
        }
        camera_ = cameraIndex;
    }
    void Advance(double dt);
    S1MenuFrame Frame();
    S1MenuFrame At() const;
    double Clock() const { return clock_; }
    bool IsOpen() const { return open_; }
    // The cars' turn now (radians, the cubes' sense).
    float Spin() const;

private:
    bool open_ = false, cut_ = false;
    double clock_ = 0.0, camera_ = 0.0;
    std::vector<int> cars_;
};

// LOADING (S1-072 increment 4b, measured on the original): the track's own LOADnH picture appears at once at the key
// (no fade into it) with LOADING in the big menu font over it; it is held while the race loads; then the picture
// fades out over kFadeOut, and the race fades in over kRaceFadeIn, picture and sound (R1), its clock starting then.
namespace s1loading
{
constexpr double kFadeOut = 0.5;
constexpr double kRaceFadeIn = 0.5;
// A recording with fixed frame steps (--frames) has no loading time to show: the picture is held for kRecordedHold
// before its fade-out (the stand-in of the real hold, which lasts as long as the race takes to load).
constexpr double kRecordedHold = 0.5;
} // namespace s1loading

// The start of a classic NORMAL GAME race after LOADING: the picture held while the race's first frames are not yet
// steady (its GPU work settling; at least one frame, at most kMaxHold), its fade-out, then the race fading in. Times
// are the session's real frame times (a recording's fixed steps: the hold is s1loading::kRecordedHold).
class S1RaceStart
{
public:
    static constexpr double kSteady = 0.05; // a frame faster than this: the race is ready
    static constexpr double kMaxHold = 3.0; // held at most this long
    enum class Phase
    {
        Hold,
        FadeOut,
        FadeIn,
        Done
    };
    // fixedSteps: a recording (--frames). picture false: PLAY AGAIN?'s YES (increment 5a, measured: no LOADING): black while
    // the race's first frames settle, then straight to the race's fade-in.
    void Begin(bool fixedSteps, bool picture = true);
    // PLAY AGAIN? with the scene already resident. The original holds black
    // for 0.05 s after the fade, then the countdown and fade-in start together.
    void Retry();
    // One frame of dt seconds (the previous frame's length).
    void Advance(double dt);
    bool Active() const { return phase_ != Phase::Done; }
    bool ShowsPicture() const { return picture_ && (phase_ == Phase::Hold || phase_ == Phase::FadeOut); }
    bool RaceRuns() const { return phase_ == Phase::FadeIn || phase_ == Phase::Done; } // the race's clock runs
    float PictureLevel() const; // the LOADING picture's level while it shows
    float RaceLevel() const;    // the race's picture and sound level (0 .. 1)
    Phase GetPhase() const { return phase_; }
    double PhaseTime() const { return time_; }

private:
    Phase phase_ = Phase::Done;
    double time_ = 0.0;
    bool fixed_ = false, picture_ = true, retry_ = false;
    int frames_ = 0;
};
