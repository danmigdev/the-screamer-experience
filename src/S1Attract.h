#pragma once

// The original Screamer 1 attract cameras (S1-072 increment 2): the trackside camera posts of a track, each car's
// own camera on them, the change of filmed car every 10 s and the cuts and fly-acrosses of the picture. Pure logic,
// independent of any device: main.cpp feeds it the cars of the attract race and puts its camera into the scene.
//
// Every rule and number below was measured on the original running under DOSBox (guest memory read during two
// attract races, screenshots of its window; docs/plans/20261203_190423_s1_front_inc2_attract_cameras.md), and the
// posts come from the user's own MAPnCAM.SPL through the local generation (tools/s1_cameras.py). None comes from
// the original's code; the design is this project's own.

#include "Scene.h"

#include <string>
#include <vector>

// How a post's camera closes in on its car (the post's code in the user's data).
enum class S1CloseIn
{
    Never = 0,       // it stays on the post
    Always = 1,      // it stays near the car
    Receding = 2,    // while the car moves away from the post
    Approaching = 4, // while the car comes nearer
};
const char* S1CloseInName(S1CloseIn c);

struct S1CameraPost
{
    int id = 0;                  // the post's number in the user's file
    DirectX::XMFLOAT3 pos = {};  // engine metres (x, y up, z)
    S1CloseIn closeIn = S1CloseIn::Never;
};

// <track>_cameras.json of the local content (format tse-s1-cameras, version 1).
struct S1CameraPosts
{
    std::string track;                 // MAP1
    std::vector<S1CameraPost> attract; // CAM.SPL: the attract race
    std::vector<S1CameraPost> replay;  // RPL.SPL: the end-of-race and replay cameras (later increments)
    std::string Summary() const;       // "MAP1: 14 attract posts (...), 11 replay posts"
};
// Reads and checks the file (format, version, track name, every post). False with a message otherwise.
bool LoadS1CameraPosts(const std::wstring& path, S1CameraPosts& out, std::string& error);

namespace s1attract
{
constexpr float kUnitsPerMetre = 256.0f;
constexpr float kCloseIn = 1490.0f / kUnitsPerMetre; // camera to car while closing in (m)
constexpr float kCloseInLead = 0.02f;                // s: from where the car is one 50 Hz step later
constexpr double kFirstChange = 9.38;                // race clock of the first change of filmed car (s)
constexpr double kChangePeriod = 10.02;              // then every (s)
constexpr size_t kFilmedCars = 9;                    // the nine opponents; the tenth grid slot is never filmed
constexpr float kFlyBase = 0.95f;                    // fly-across: share of the offset left after 1/50 s
constexpr float kFlyEnd = 0.01f;                     // m: the fly-across ends below this offset
// Ours (not measured): the longest wait for a cut to hand the picture to the next car. The original always found
// one within 3.1 s on its tracks; a slower race here must not keep the old car for ever.
constexpr double kHandoffLimit = 5.0;
} // namespace s1attract

// One car of the attract race as the cameras see it.
struct S1AttractCar
{
    DirectX::XMFLOAT3 pos = {}; // its road point (m)
    DirectX::XMFLOAT3 vel = {}; // m/s
};

// The picture of one frame.
struct S1AttractShot
{
    DirectX::XMFLOAT3 eye = {}, target = {}; // the rendered camera and the point it looks at (the filmed car)
    size_t car = 0;      // the car on screen
    int post = -1;       // its camera's post (index into the posts)
    bool closeIn = false;
    bool cut = false;    // a cut this frame: the picture's history (DLSS/TAA, motion blur) must restart
    bool flying = false; // a fly-across runs (the camera eases from its old place to the new one)
    const char* why = ""; // the cut's cause: "start", "post" (the camera's post changed), "car" (hand-over)
    // The engine camera: the original lens (focal 256 px of the 400-line frame, the optical axis 65 % down: the
    // car's road point sits there), keeping the vertical extent on any aspect ratio (Hor+).
    CameraState Camera() const;
};

class S1AttractDirector
{
public:
    void Reset(const std::vector<S1CameraPost>& posts, size_t cars);
    bool Ready() const { return !posts_.empty() && !cams_.empty(); }
    // One frame: t = race clock (s since the cars set off, 0 before), the cars of the race.
    const S1AttractShot& Update(double t, const std::vector<S1AttractCar>& cars);
    const S1AttractShot& Shot() const { return shot_; }
    size_t Chosen() const { return chosen_; } // the car the 10 s rule chose (the picture may still show the last one)
    int PostOf(size_t car) const { return car < cams_.size() ? cams_[car].post : -1; }
    bool CloseInOf(size_t car) const { return car < cams_.size() && cams_[car].closeIn; }
    const std::vector<S1CameraPost>& Posts() const { return posts_; }

    struct Stats
    {
        int cuts = 0, postCuts = 0, carCuts = 0, choices = 0, flyAcross = 0;
        double longestHandoff = 0.0; // s from a choice to its cut
    };
    const Stats& GetStats() const { return stats_; }

private:
    struct CarCam
    {
        int post = -1;
        float lastDist = -1.0f;     // plan distance to its post last frame (m)
        bool receding = false;      // the car moves away from the post
        bool closeIn = false;
        bool cut = false;           // its post changed this frame
        bool closeInChanged = false; // its close-in started or stopped this frame (same post)
        DirectX::XMFLOAT3 point = {}; // where the camera is
    };
    std::vector<S1CameraPost> posts_;
    std::vector<CarCam> cams_;
    std::vector<DirectX::XMFLOAT3> lastPos_;
    size_t chosen_ = 0, shown_ = 0;
    double nextChange_ = s1attract::kFirstChange;
    double chosenAt_ = 0.0, lastT_ = -1.0;
    DirectX::XMFLOAT3 offset_ = {}; // rendered camera minus the shown camera (the fly-across still to go)
    bool started_ = false;
    S1AttractShot shot_;
    Stats stats_;
};

// The end camera (S1-072 increment 5a, measured on the original under DOSBox: a race out of time and a finished one,
// docs/plans/20261204_030633_s1_front_inc5a_lights_end_playagain.md): from the frame after the race is over for the
// player's car, the camera goes to the replay post (RPL.SPL) nearest the car in plan, on the line from the car's road
// point to the post, kEndReach from the car (on the post when it is nearer), looking at the car; it gets there by the
// attract cameras' fly-across from where the picture's camera was (the offset left falls by 0.95 per 1/50 s: no cut), and
// follows the car (place and post every frame) as it rolls to a stop. A change of post on the way is a cut, as every post
// change of the attract cameras (not seen on the original: its cars stopped near one post).
// The fly-across ends (the camera is at its place) once less than kArrive is left (increment 5b, measured: in both races
// the rendered camera jumped to its place from 3.5 and 4.3 units left, and the outside-view instruments were gone from
// that frame on).
namespace s1end
{
constexpr float kEndReach = 1500.0f / s1attract::kUnitsPerMetre; // m
constexpr float kArrive = 4.0f / s1attract::kUnitsPerMetre;      // m
} // namespace s1end

class S1EndCamera
{
public:
    void Reset(const std::vector<S1CameraPost>& replayPosts);
    bool Ready() const { return !posts_.empty(); }
    bool Started() const { return started_; }
    // The race is over: the camera flies across from eye (the picture's camera this frame) to its post.
    void Begin(const DirectX::XMFLOAT3& eye);
    // One frame of dt seconds with the car's road point; shot.car is left 0 (the caller's slot).
    const S1AttractShot& Update(double dt, const DirectX::XMFLOAT3& car);
    const S1AttractShot& Shot() const { return shot_; }
    // Where the camera goes for a car at this place (its post: index into the posts), without the fly-across.
    DirectX::XMFLOAT3 PlaceFor(const DirectX::XMFLOAT3& car, int* post = nullptr) const;
    int Cuts() const { return cuts_; }
    // The camera has arrived at its place (the fly-across is over): from then on the race screen shows no outside-view
    // instruments (measured, increment 5b).
    bool Arrived() const { return started_ && post_ >= 0 && !shot_.flying; }

private:
    std::vector<S1CameraPost> posts_;
    bool started_ = false;
    DirectX::XMFLOAT3 offset_ = {}, startEye_ = {};
    int post_ = -1, cuts_ = 0;
    S1AttractShot shot_;
};

// The replay camera (S1-072 increment 6, measured on the original under DOSBox: the replays of five finished races, a kept
// one among them; docs/plans/20261204_062618_s1_front_inc6_replay.md): the player's car alone, filmed from the end camera's
// place (S1EndCamera::PlaceFor: the replay post nearest it in plan, s1end::kEndReach from it toward the post, on the post
// when nearer), placed at once on the replay's first frame (no fly-across: a cut) and following the car; every change of
// post a cut (the picture's history restarts).
class S1ReplayCamera
{
public:
    void Reset(const std::vector<S1CameraPost>& replayPosts);
    bool Ready() const { return place_.Ready(); }
    // One frame with the car's road point; start: the replay (re)starts on this frame (a cut).
    const S1AttractShot& Update(const DirectX::XMFLOAT3& car, bool start);
    const S1AttractShot& Shot() const { return shot_; }
    int Cuts() const { return cuts_; } // the post changes (the starts not counted)

private:
    S1EndCamera place_;
    int post_ = -1, cuts_ = 0;
    S1AttractShot shot_;
};
