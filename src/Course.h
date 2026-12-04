#pragma once

#include "Common.h"

#include <cstdint>
#include <string>
#include <vector>

// Coast-to-coast course (tools/route_builder.py writes course.txt next to the legs' .scrm):
// point-to-point legs joined by forks or single successors. Every leg lives in its own frame
// (metres), with a child-to-leg transform that puts the next leg's entrance at the seam.
// A terminal leg ends at a finish line.
//
// This module is CPU only (no device): the data, the rules (fork choice and detection, clock
// and checkpoints, finish, time out) and the residency schedule (which legs must be loaded).
// CourseScene drives it; --sim-only runs it headless.

struct CourseLine
{
    std::vector<DirectX::XMFLOAT4> pts; // x, y, z (leg frame, metres), bank (rad, + = right lower)
    std::vector<float> dist;            // cumulative, pts.size() entries (open line)
    float length = 0.0f;
};

// A plane across the road: the point and the driving direction (leg frame, xz).
struct CoursePlane
{
    DirectX::XMFLOAT2 p = {};
    DirectX::XMFLOAT2 dir = {0.0f, 1.0f};
    bool valid = false;
    // Signed distance of a point past the plane (> 0: beyond it), and the sideways offset
    // (> 0: right of the plane's point as seen driving).
    float Along(float x, float z) const { return (x - p.x) * dir.x + (z - p.y) * dir.y; }
    float Side(float x, float z) const { return (x - p.x) * dir.y - (z - p.y) * dir.x; }
};

struct CourseArm
{
    int child = -1;                     // leg index, -1 = not in the course
    DirectX::XMFLOAT4X4 childToLeg = {}; // row-vector matrix: child frame -> this leg's frame
};

struct CourseLeg
{
    int index = 0;
    std::string id;       // "k-i"
    int stage = 1, row = 1;
    std::string library;  // original track the pieces come from (MAP1..MAP6)
    std::wstring scrm;    // full path
    float length = 0.0f;  // m (via the left arm)
    float time = 0.0f;    // s on the clock for this leg
    int sets = 1;         // racing-line sets: 2 on a fork leg (left arm, right arm)
    DirectX::XMFLOAT2 map = {}; // lon, lat of the leg's end on the route map
    std::string name, region;
    float gridStart = -1.0f; // first leg: start line distance (m)
    CoursePlane decision, nose, finish;
    CourseArm arms[2]; // [0] holds the only exit of a linked single-set leg
    std::vector<CourseLine> lines; // sets * 10 (set s, car k: lines[s * 10 + k])

    bool Fork() const { return sets == 2; }
    bool Terminal() const { return !Fork() && arms[0].child < 0; }
    const CourseLine& Line(int set, size_t car) const
    {
        const size_t per = lines.size() / static_cast<size_t>(std::max(1, sets));
        return lines[std::min(lines.size() - 1, size_t(std::min(set, sets - 1)) * per + car % std::max<size_t>(1, per))];
    }
};

struct CourseEvent
{
    double time = 0.0;
    int car = -1;
    std::string text;
};

class Course
{
public:
    static constexpr int kLinesPerSet = 10;

    // Reads course.txt and every leg's racing lines (seeking to the lines at the end of each
    // .scrm: no geometry is read).
    bool Load(const std::wstring& path);

    const std::vector<CourseLeg>& Legs() const { return legs_; }
    const CourseLeg& Leg(int i) const { return legs_[static_cast<size_t>(i)]; }
    int LegCount() const { return static_cast<int>(legs_.size()); }
    const std::string& Title() const { return title_; }
    const std::string& StartName() const { return startName_; }
    DirectX::XMFLOAT2 StartMap() const { return startMap_; }
    int Parent(int leg, int* arm = nullptr) const; // one parent (left-arm parent first), -1 = none
    int Sibling(int leg, int parent) const;        // the other child of parent

    // ---- Run state ----------------------------------------------------------------------
    struct Car
    {
        int leg = 0;
        int set = 0;           // line set followed on this leg (0 left arm, 1 right arm)
        int intent = -1;       // arm wanted (0 / 1), -1 = undecided
        bool decided = false;  // past the decision point: set locked
        int detected = -1;     // arm the car was on at the nose (-1 = not yet)
        float s = 0.0f;        // distance along its line on this leg (m)
        std::vector<int> route; // legs driven (indices)
        bool finished = false;
        bool stopped = false;  // finished or out of time: braking to a stop
        double finishTime = 0.0;
        uint32_t rng = 1;
    };

    // seed: AI fork choices; playerRoute: "LRRL..." arms of the followed car (empty: key /
    // AI choice). clockScale: multiplies the reference speed of the clock (> 1: less time).
    void Start(size_t cars, size_t player, uint32_t seed, const std::string& playerRoute, float clockScale);

    // Per simulation step, after the cars moved: car k at leg-local position (x, z) and line
    // distance s on its current leg. Applies the decision, the nose detection, the
    // checkpoint (leg end) and the finish; returns true when car k moved to another leg (or
    // its set changed), so its line must be rebuilt. steerFork locks the arm by the car's
    // position at the divider, used by the local player's directly driven car.
    bool Advance(size_t car, float x, float z, float s, double time, bool steerFork = false);
    void TickClock(double dt, double time); // the player's clock

    // The player's choice before the decision point (keys); ignored once decided.
    void SetIntent(size_t car, int arm);

    const Car& CarState(size_t k) const { return cars_[k]; }
    Car& CarState(size_t k) { return cars_[k]; }
    size_t Player() const { return player_; }
    double TimeLeft() const { return timeLeft_; }
    bool TimeOut() const { return timeOut_; }
    bool Over() const { return timeOut_ || cars_[player_].finished; }
    double ElapsedAtFinish() const { return cars_[player_].finishTime; }
    double LastCheckpointBonus() const { return lastBonus_; }
    double LastCheckpointTime() const { return lastCheckpoint_; }
    const std::vector<CourseEvent>& Events() const { return events_; }
    std::string RouteText(size_t car) const;

    // Legs the followed car needs loaded now: its leg; early in a leg (< kKeepBehind m) the
    // previous leg and the sibling it did not take; later the fork exits. A single successor
    // can already be loaded alongside the previous leg and takes precedence over the sibling.
    std::vector<int> WantedLegs() const;
    static constexpr float kKeepBehind = 600.0f;

private:
    int ChooseArm(size_t car);
    void Log(double time, int car, const char* fmt, ...);

    std::vector<CourseLeg> legs_;
    std::string title_ = "Coast to Coast", startName_ = "Start";
    DirectX::XMFLOAT2 startMap_ = {};

    std::vector<Car> cars_;
    size_t player_ = 0;
    uint32_t seed_ = 1;
    std::string playerRoute_;
    double timeLeft_ = 0.0;
    bool timeOut_ = false;
    float clockScale_ = 1.0f;
    double lastBonus_ = 0.0, lastCheckpoint_ = -100.0;
    std::vector<CourseEvent> events_;
};
