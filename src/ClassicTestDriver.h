#pragma once

// The automatic test driver of the classic S1 model (--test-driver follower|taps, tests only,
// board card S1-066): the same scripted driver that measured the original game, so lap times,
// wall contacts and slides of the remaster compare like for like with the original's traces.
//
// It steers by a list of reference points around the track (a local CSV file x,z,dir in the
// original's world units, 256 per metre, on the engine's x and z axes; dir is a heading in the
// original's convention). Nothing of it is part of the source: the file is read at run time.
//
// Heading conventions: the original's heading h increases when the car turns left and its forward
// direction is (sin h, -cos h) in (x, z); the engine's yaw increases to the right and its forward
// direction is (sin yaw, cos yaw). So h = pi - yaw (wrapped).
//
// Decisions are taken once per 50 Hz fixed step of the classic model, from the previous step's
// state (the keys act in the step that follows that state), and give digital full-scale keys that
// go through the classic raw-input path as a keyboard player's would (ClassicKeyInput).
//   follower: track direction = dir of the nearest reference point (squared x/z distance);
//             err = wrap(track direction - heading), original convention (+ = the track turns left
//             of the car); Left while err > 0.035, Right while err < -0.035, else no steering key.
//             Accelerate always held, never the brake.
//   taps:     as follower, except in every stretch with slide factor k > 0: on entering it the
//             track direction is remembered; once the track direction has turned more than 0.04
//             rad from it, the bend has started (bend sign = the sign of that turn, + = left).
//             Then the key toward the bend is tapped in a 0.45 s on / 0.15 s off cycle while
//             err x bend sign > -0.10, the opposite key is held while err x bend sign < -0.25 (and
//             no steering key between). When k returns to 0 it is the follower again.

#include <cstdint>
#include <string>
#include <vector>

// One reference point: position in original world units, heading in the original's convention.
struct ClassicRefPoint
{
    double x = 0.0, z = 0.0;
    double dir = 0.0;
};

// Check of a reference-point file against the original's heading convention: every point's dir
// against the heading from it toward the next point along the track, atan2(dx, -dz). The file
// need not be in track order (the driver only uses the nearest point): the order is rebuilt from
// x and z alone (nearest-neighbour chains), and of its two directions the one that fits the dir
// column better is taken. A step half again as long as both its neighbours (the way back of an
// open line) is left out.
struct ClassicRefCheck
{
    double maxError = 0.0;  // rad, over the checked points
    int worst = -1;         // its point (file row, 0 = the first point)
    int checked = 0;        // points with a next point
    int over = 0;           // of them, off by more than kRefDirTolerance
    double medianError = 0.0;
    double medianStep = 0.0, maxStep = 0.0; // chain steps (original units), the left-out ones included
};

constexpr double kRefDirTolerance = 0.02; // rad

// Reads a CSV with the header x,z,dir (at least two points, finite values); false with a message.
bool LoadClassicRefPoints(const std::wstring& path, std::vector<ClassicRefPoint>& out, std::string& error);
bool ParseClassicRefPoints(const std::string& text, std::vector<ClassicRefPoint>& out, std::string& error);
ClassicRefCheck CheckClassicRefPoints(const std::vector<ClassicRefPoint>& points);

// Heading conversion (rad, wrapped to -pi..pi).
double OriginalHeading(double engineYaw);
double EngineYaw(double originalHeading);
double WrapPi(double a);

class ClassicTestDriver
{
public:
    enum class Mode
    {
        Follower,
        Taps
    };
    // What the driver did in a step (the step log's phase column).
    enum class Phase : char
    {
        Follow = 'F',  // follower rule
        Wait = 'W',    // taps: in a k > 0 stretch, the bend has not started (follower rule)
        TapOn = 'T',   // taps: the key toward the bend, on part of the cycle
        TapOff = 'O',  // taps: off part of the cycle
        Hold = 'N',    // taps: between the tap and counter-steer thresholds, no steering key
        Counter = 'C'  // taps: counter-steer
    };
    struct Keys
    {
        bool accelerate = true;
        bool brake = false;
        bool left = false;
        bool right = false;
    };

    static constexpr double kUnitsPerMetre = 256.0;
    static constexpr double kFollowBand = 0.035;    // rad
    static constexpr double kBendStart = 0.04;      // rad of track direction turned since the stretch began
    static constexpr double kTapLimit = -0.10;      // tap while err x bend sign is above this
    static constexpr double kCounterLimit = -0.25;  // counter-steer while err x bend sign is below this
    static constexpr int kTapOnMs = 450, kTapOffMs = 150;
    static constexpr int kStepMs = 20;              // the classic model's fixed step

    ClassicTestDriver(Mode mode, std::vector<ClassicRefPoint> points);

    // One decision from the previous step's state: position (engine metres), engine yaw (the
    // travel heading, rad), the current stretch's slide factor.
    Keys Decide(double xMetres, double zMetres, double engineYaw, float slideFactor);
    // Steps decided so far.
    uint64_t Steps() const { return steps_; }

    // The last decision: nearest point, track direction, heading and err (original convention),
    // phase, bend sign (+1 left, -1 right, 0 none yet / outside a k > 0 stretch).
    int Nearest() const { return nearest_; }
    double TrackDir() const { return trackDir_; }
    double Heading() const { return heading_; }
    double Error() const { return err_; }
    Phase LastPhase() const { return phase_; }
    int BendSign() const { return bendSign_; }
    Mode GetMode() const { return mode_; }
    const std::vector<ClassicRefPoint>& Points() const { return points_; }

private:
    Mode mode_;
    std::vector<ClassicRefPoint> points_;
    uint64_t steps_ = 0;
    bool inStretch_ = false;
    double entryDir_ = 0.0;
    int bendSign_ = 0;
    uint64_t cycleStart_ = 0;
    int nearest_ = -1;
    double trackDir_ = 0.0, heading_ = 0.0, err_ = 0.0;
    Phase phase_ = Phase::Follow;
};

const char* ClassicTestDriverModeName(ClassicTestDriver::Mode mode);
