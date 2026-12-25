#pragma once

// Classic S1 driving model (--driving classic, board card S1-065): the remaster's own
// implementation of the behaviour in the S1 driving specification
// (docs/plans/20261202_204005_s1_original_driving_model.md). There is no tyre model: the car turns
// exactly where it is steered, the steering lock shrinks with speed, and a cornering load, scaled
// by a slide factor that the track sets per stretch, decides when the car slides (power cut,
// carried outward, body yawed into the bend), spins or locks its brakes.
//
// Units are SI (m, m/s, rad, s) on the engine's axes: +X right, +Z forward at yaw 0, yaw + = nose
// to the right, steering + = right. Every easing given "per 1/50 s" in the specification is
// applied as base^(50 dt). On the track the model runs at a fixed 50 Hz step (the original's
// update rate), so the bases apply once per step and the original's per-update rules (launch
// heading swing, brake-lock body angle, the sin() body easing, the spin unwind) are exact; the
// published state is interpolated between the last two steps. Left and right turns behave the
// same.
//
// Per-car and per-track values are not part of the source: they come at run time from a local
// sidecar that tools/s1_drive_data.py writes from the user's own original files.
//
// Controls [4]: the model eases the steering itself, so it takes the controls unfiltered
// (InputFrame::raw): a steering target (keys, scripts, autopilot) is eased toward, an axis
// (DriveInput::steerAxis) sets the angle directly while the car is in shape, a brake key
// (DriveInput::brakeKey) ramps in.
//
// Contact world (sidecar version 2, candidate c5): the drivable area is the track's road blocks in
// plan view (ClassicTrackArea); a corner probe off it is in a wall and is pushed back across the
// wall line [6.10, feel 6.5]; wheels on rough ground (grass) add cornering load, jitter the
// steering, jolt the body and turn a hard brake into a spin [6.8]. Other cars touch as two circles
// each in the original (ClassicCarCircles, ClassicCore::CarContact) [6.11, feel 6.3]; the race
// resolves the contacts with the drawn footprints instead (c7) and makes the classic car an
// obstacle the engine's contact pass moves the other cars off.
// The rough-ground wheels and the wheel heights sit at the original car model's wheel anchors
// (sidecar version 3; candidate c6), not at the remaster's drawn wheels; the wall probes sit at the
// drawn box's corners (c7; without a drawn box at the anchors).
//
// Crash tumble (6.10, feel 6.2, candidate c6): a wall hit at speed x misalignment with the track
// direction over 0.3 vmax (outside tunnels) throws the drawn body up and over; the car coasts
// straight on along the track direction, out of control until the fourth landing.
//
// Race end (candidate c6): after the finish, or once the checkpoint clock has run out and the car
// has stopped, Accelerate is off and the brake is requested (ClassicRaceOverInput); the player
// keeps the steering. ClassicCheckpointClock is the original's checkpoint clock.
//
// The car as drawn (candidate c7, owner decision 2026-12-03: walls act on the real outline of the
// HD car): the remaster's drawn body and wheels are larger than the original model, so the contact
// world measures the drawn box (ClassicDrawnBox, set by the race every frame) instead of the
// original anchors' probes: its corners against the original wall lines, the box against the
// remaster's drawn walls (drawnWalls hook), the original wall response kept. The crash tumble
// turns the drawn body about the box's centre, keeps its lowest corner on or above the drawn road
// (drawnSurface hook) and eases it level before each touchdown; the core's timing is unchanged.
//
// Manual shift presses go to the next fixed step. The car stays in neutral until the first
// upshift and the manual gearbox never chooses a higher gear on its own.

#include "ClassicCamera.h"
#include "PlayerCar.h"

#include <cstdint>
#include <deque>
#include <functional>
#include <string>
#include <utility>
#include <vector>

// A joystick axis as the classic model reads it [4]: -1..1 of full scale, zero inside the dead
// zone (below 102 of 1023), clamped to full scale; no response curve.
float ClassicAxis(float value);
// A half-axis binding (a trigger, 0..1) as the classic model reads it [feel 7]: the axis dead zone,
// then full scale beyond half travel (511 of 1023).
float ClassicHalfAxis(float value);
// The classic speed readout [feel 8]: floor(0.017 x speed in world units per second).
int ClassicReadout(float speed);
// The keyboard's controls as the classic model reads them (InputFrame::raw) [4]: Accelerate 0 or
// 1, the steering keys as the full-scale target (-1 left, +1 right, 0 both or none), the brake key
// flagged (the model ramps it in). Shared by the keyboard (InputDevice) and the test driver.
DriveInput ClassicKeyInput(bool accelerate, bool brake, bool left, bool right);
// The controls once the race is over for the car (after the finish line; after the checkpoint
// clock ran out, once the car has stopped): Accelerate off and the brake held as a brake key, which
// the model ramps in to full (the original requests its brake there and the measured brake rises
// to full with the key's 0.91 per 1/50 s). Steering stays with the player.
// Only crossing the finish line suppresses new brake locks. Rolling expiry
// in timed challenges keeps the usual brake response.
DriveInput ClassicRaceOverInput(const DriveInput& player, bool crossedLine);
DriveInput ClassicTimeOutInput(const DriveInput& player, bool brakeToStop = false);

// The checkpoint clock of a race [OpenScreamer notes, measured on the original: 15 s at the green
// light, then at the line and at every checkpoint what is left / 5 + the track's bonus time]. The
// line is marker 0: the first time the car is in it the clock starts properly (the grid lies
// before it); after that it counts as the line once the car has been in every other marker of the
// lap. A checkpoint (another marker with the flag) refills it the first time in a lap. At zero the
// time is up. It stops when the race is over for the car.
class ClassicCheckpointClock
{
public:
    static constexpr float kStart = 15.0f;  // s at the green light
    static constexpr float kKeep = 0.2f;    // share of what is left that a refill keeps (1/5)

    // checkpoints: per marker, whether it refills the clock (marker 0 is the line).
    void Start(float bonus, std::vector<bool> checkpoints);
    // One fixed step of racing: dt counts down, then the marker the car is in (-1: none).
    // Returns true when the clock was refilled in this step.
    bool Step(float dt, int marker);
    void Award(unsigned seconds) { if (Running()) left_ += float(seconds); }
    void Stop() { stopped_ = true; }
    float Left() const { return left_; }
    // Show the full allowance on the grid without starting the clock before green.
    float HudSeconds() const { return started_ ? left_ : kStart; }
    bool Started() const { return started_; }
    bool Running() const { return started_ && !stopped_; }
    bool TimeUp() const { return started_ && left_ <= 0.0f; }
    int Lines() const { return lines_; }       // line crossings after the first
    bool LineSeen() const { return clockOn_; } // the car has been in the line (marker 0) once
    int Refills() const { return refills_; }

private:
    float bonus_ = 0.0f, left_ = 0.0f;
    std::vector<bool> checkpoints_, seen_;
    int seenCount_ = 0, lines_ = 0, refills_ = 0;
    bool started_ = false, clockOn_ = false, stopped_ = false;
};

// One car record of the sidecar.
struct ClassicCarSpec
{
    int index = -1;         // record number in the sidecar's source list
    int model = 0;          // engine car model (AUTO0n)
    bool automatic = true;  // gearbox
    float vmax = 0.0f;      // top-speed parameter (m/s)
    float redline = 0.0f;   // rpm
    float grip = 1.0f;      // scales every grip threshold
    float pull = 0.0f;      // engine pull (rpm/s)
    int gears = 0;          // 1..6
    float ratios[6] = {};
    // The car model's wheel anchors (sidecar version 3; +Z forward, m): the turning geometry, the
    // corner probes, the rough-ground wheels and the wheel heights sit there.
    float frontAxle = 0.0f, rearAxle = 0.0f, halfTrack = 0.0f;
};

// A track marker: entering its radius sets the current slide factor to k until another marker
// is entered.
struct ClassicZone
{
    float x = 0.0f, z = 0.0f; // centre (m)
    float radius = 0.0f;      // m
    float k = 0.0f;           // slide factor
    bool tunnel = false;
    bool checkpoint = false;  // refills the checkpoint clock (marker 0: the line)
    float pace = 1.0f;         // opponent speed factor (version 5), independent of the slide factor
    bool bend = false;         // optional commentary marker, independent of the checkpoint
};

// One face of a road block in plan view (x, z in m), rough ground or not [1.1, 6.8], and the
// heights of its corners (y, m; empty: none given).
struct ClassicRoadPolygon
{
    std::vector<DirectX::XMFLOAT2> points; // x, z
    std::vector<float> heights;
    bool rough = false;
};

// A wall line [6.10, feel 6.5]: wall segments of the track layout joined into a polyline (x, z in
// m) and per segment the side the road lies on: +1 left of the segment's direction
// (dx * pz - dz * px > 0 for an offset p), -1 right, 0 unknown (the segment is not used).
struct ClassicWallLine
{
    std::vector<DirectX::XMFLOAT2> points;
    std::vector<int8_t> roadSide;
};

// A road-direction point of the track layout: where (x, z, m) and the direction of travel there
// (engine yaw, rad).
struct ClassicDirection
{
    float x = 0.0f, z = 0.0f, yaw = 0.0f;
};

enum class ClassicSurface : uint8_t
{
    Off,   // not on any road block: a wall
    Road,
    Rough, // rough ground (grass) [6.8]
};

// The drivable area and the wall lines of a track [feel 6.5]. The on-road test buckets the
// polygons in a grid; a point on no polygon is tried again at +10, +20 and +30 units in x and z
// (the original's retries); a smooth polygon wins where a rough one overlaps it.
//
// A point off the road is pushed back (PushOut) along the normal of the nearest wall segment (the
// nearest by its middle, as the original looks it up) to 30 units inside its line, on the road
// side. A point already 30 units or more inside the line (the road surface can end short of a
// wall drawn as straight chords round a bend) is not pushed: off the surface but not at a wall.
class ClassicTrackArea
{
public:
    static constexpr float kCell = 8.0f; // grid bucket (m)

    void Build(std::vector<ClassicRoadPolygon> polygons, std::vector<ClassicWallLine> walls);
    bool Empty() const { return polygons_.empty(); }
    size_t PolygonCount() const { return polygons_.size(); }
    size_t RoughCount() const;
    const std::vector<ClassicWallLine>& Walls() const { return walls_; }
    // The surface at a point (m), with the retries.
    ClassicSurface At(float x, float z) const;
    // The height of the road face under a point (the face's plane; of several, the one nearest
    // yNear), with the retries; false if no face with heights is under it.
    bool Height(float x, float z, float yNear, float& y) const;

    struct Push
    {
        bool found = false;
        float x = 0.0f, z = 0.0f;         // move (m)
        float lineX = 0.0f, lineZ = 1.0f; // the wall line's direction (unit)
        float depth = 0.0f;               // how far inside the line the point was (m, < 0: beyond it)
    };
    // For a point off the road: the move back onto it and the wall's direction.
    Push PushOut(float x, float z) const;
    // Distance (m, plan) from a point to the nearest wall line segment (a large value without any).
    float WallLineDistance(float x, float z) const;
    // The road-direction points and the track direction at a point: the nearest one's (false
    // without any).
    void SetDirections(std::vector<ClassicDirection> points) { directions_ = std::move(points); }
    size_t DirectionCount() const { return directions_.size(); }
    bool Direction(float x, float z, float& yaw) const;

private:
    ClassicSurface Once(float x, float z) const;
    bool HeightOnce(float x, float z, float yNear, float& y) const;
    bool Inside(uint32_t polygon, float x, float z) const;
    static int64_t Key(int gx, int gz) { return int64_t((uint64_t(uint32_t(gx)) << 32) | uint64_t(uint32_t(gz))); }
    const std::vector<uint32_t>* Cell(int gx, int gz) const;

    struct Poly
    {
        std::vector<DirectX::XMFLOAT2> points;
        bool rough = false;
        float minX = 0, maxX = 0, minZ = 0, maxZ = 0;
        bool plane = false;           // heights given: y = y0 - (nx (x - x0) + nz (z - z0)) / ny
        float px = 0, py = 0, pz = 0; // a corner
        float nx = 0, ny = 1, nz = 0; // the face's normal
    };
    struct Segment
    {
        float midX, midZ;  // middle
        float ax, az;      // start
        float dx, dz;      // unit direction
        float inX, inZ;    // unit normal toward the road
    };
    std::vector<Poly> polygons_;
    std::vector<ClassicWallLine> walls_;
    std::vector<Segment> segments_; // the wall segments with a road side
    std::vector<ClassicDirection> directions_;
    std::vector<std::pair<int64_t, std::vector<uint32_t>>> cells_; // sorted by key
};

// Rough-ground pseudo-random values [6.8], the remaster's own design: a 32-bit integer hash
// (multiply and xor-shift steps, the MurmurHash3 finaliser) of the position in whole world units
// (256 per metre) and a channel number; deterministic, no state. ClassicRoughJitter: the steering
// jitter, -63..63 x 0.0008 rad; ClassicRoughJolt: a wheel's jolt, -15..15 world units (in m).
float ClassicRoughJitter(float x, float z);
float ClassicRoughJolt(float x, float z, int wheel);

// A car as two circles on its centre line [6.11, feel 6.3]: with the front and rear probes at
// `front` and `rear` along the axis (m, front > rear), the centres are a quarter of the way in from
// each and the radius is half their distance.
struct ClassicCircles
{
    float frontX = 0, frontZ = 0, rearX = 0, rearZ = 0;
    float radius = 0;
};
ClassicCircles ClassicCarCircles(float x, float z, float yaw, float front, float rear);
// The same from the axles (m along the car's axis, +Z forward): the probes 250 units ahead of the
// front axle and 150 behind the rear one, as the walls' corner probes.
ClassicCircles ClassicAxleCircles(float x, float z, float yaw, float frontAxle, float rearAxle);
// The deepest overlap of two cars' circles: false if none; else the unit direction from b's
// circle centre to a's (dirX, dirZ) and the overlap (m).
bool ClassicCirclesTouch(const ClassicCircles& a, const ClassicCircles& b, float& dirX, float& dirZ, float& depth);

struct ClassicDriveData
{
    std::string track;
    std::vector<ClassicCarSpec> cars;
    std::vector<ClassicZone> zones;
    ClassicTrackArea area; // the drivable area and the wall lines (version 2), the road directions (3)
    // Checkpoint clock refill (s) per difficulty file A..E (version 3); the race uses its difficulty file's
    // (RaceOptions::difficulty, S1-072 increment 3b), kDefaultFile by default.
    std::vector<float> checkpointBonus;
    // The original's default difficulty: file B, the second of the OPTIONS' three values (measured on a fresh copy).
    static constexpr size_t kDefaultFile = 1;
    // The opponents of each difficulty file A..E (version 4; empty from a version 3 sidecar): the mean max_spd (m/s)
    // and accel (m/s2) of its OPPONENTS rows, read from the user's own files by the local generation.
    struct Driver
    {
        float maxSpeed = 0.0f, accel = 0.0f, brake = 0.0f;
        float skill = 0.0f, sband = 0.0f;
    };
    struct OpponentPace
    {
        float maxSpeed = 0.0f, accel = 0.0f;
        std::vector<Driver> drivers; // version 5, in file order
    };
    std::vector<OpponentPace> opponents;
    // The record of an engine car model with the given gearbox (nullptr if none).
    const ClassicCarSpec* Find(int model, bool automatic) const;
};

// The opponents' pace of a difficulty file against the default file's (file B), S1-072 increment 3b: the ratios of the
// file's mean max_spd and mean accel to file B's, from the sidecar's opponents (the user's own files, read by the local
// generation). Measured on the original: in a race at the default difficulty every opponent accelerates at its file-B
// row's accel and reaches its max_spd, so the files' rows are the opponents' pace. File B, a file without data, a
// sidecar without opponents (version 3) or implausible values: 1, 1 (the opponents as before). The remaster's
// racing-line AI takes the ratios on its own top speed and acceleration, the equivalent parameters it has (the race
// applies the acceleration only downwards); the per-car rows, the catch-up ('skill'), the brakes and the lap markers'
// pace stay with the original-AI content card (R11).
struct ClassicPace
{
    float speed = 1.0f, accel = 1.0f;
};
ClassicPace ClassicDifficultyPace(const ClassicDriveData& data, size_t file);
// A difficulty is named by its file: the track's difficulty files are MAPnA..E.DTR, so the race takes the file's letter
// (--difficulty A..E) and logs it. The words the original shows for them are the user's menu text, which the S1 front
// end reads by index (s1words::kDifficulty); the race does not need them.
constexpr size_t kClassicDifficultyFiles = 5; // A..E
// A file letter A..E, either case -> the file (0..4); -1 for anything else.
int ClassicDifficultyFile(const std::string& letter);
// The file's letter 'A'..'E' ('?' beyond them).
char ClassicDifficultyLetter(size_t file);

// Reads and validates a sidecar written by tools/s1_drive_data.py (version 3: cars with their wheel
// anchors, zones with the checkpoint flag, road polygons, wall lines, the checkpoint bonus, the
// road-direction points; version 4 adds averages and 5 the individual drivers and marker pace); false with a message when the file is
// missing, of another format or version (versions 1 and 2 lack data: regenerate), or has a missing or implausible value.
bool LoadClassicDriveData(const std::wstring& path, ClassicDriveData& out, std::string& error);

// Knock-over props of a classic race (c7, owner decision 2026-12-03; src/KnockProps.h): a solid of
// the remaster qualifies where the original has no collision, i.e. its base stands on the drivable
// area and farther than kKnockPropWallMargin from every wall line (an object on a wall line has the
// original's wall there and stays a wall).
constexpr float kKnockPropWallMargin = 0.5f; // m
bool ClassicKnockPropSpot(const ClassicTrackArea& area, float x, float z, float* wallDistance = nullptr);

// The car's box as drawn (c7): the footprint of the remaster's body and wheels in the chassis
// frame (+X right, +Z forward, m) from the road plane (y = 0) up to the roof, the box the engine's
// contact pass and the physics trace use for the car. Invalid (zero): the original anchors' probes.
struct ClassicDrawnBox
{
    float x = 0.0f, z = 0.0f;         // centre of the footprint
    float halfW = 0.0f, halfL = 0.0f; // half width and half length
    float height = 0.0f;              // roof over the road
    bool Valid() const { return halfW > 0.0f && halfL > 0.0f && height > 0.0f; }
};

// A box standing on the road (world): the footprint centre at road level, its axes (orthonormal,
// up = the road normal under it) and the band of the body over the road; for the drawn walls and
// the other cars.
struct ClassicWallBox
{
    DirectX::XMFLOAT3 base = {}, right = {1, 0, 0}, up = {0, 1, 0}, fwd = {0, 0, 1};
    float halfW = 0.0f, halfL = 0.0f;
    float clearance = 0.22f, height = 1.2f; // faces below the clearance (kerbs) are not walls
};
// The deepest contact of such a box with the drawn walls: the unit push away from the wall, how
// deep (m along it) and where (world).
struct ClassicWallHit
{
    DirectX::XMFLOAT3 dir = {}, point = {};
    float depth = 0.0f;
};

// Wheel positions in the chassis frame (+Z forward, m).
struct ClassicGeometry
{
    float wheelbase = 2.6f; // turning geometry
    float frontAxle = 1.3f;
    float rearAxle = -1.3f; // the turning centre lies on this line
    float halfTrack = 0.85f;
    float rearWheelRadius = 0.33f; // turns the launch's wheelspin into a wheel rate (effects)
};

// What the road tells the planar core for one step.
struct ClassicGround
{
    float slideFactor = 0.0f; // k of the current stretch
    float pitch = 0.0f;       // slope along the heading (rad, + = uphill)
    float roll = 0.0f;        // slope across the heading (rad)
    bool blockLeft = false;   // the front-left corner is in a wall: no steering to the left
    bool blockRight = false;  // the front-right corner is in a wall: no steering to the right
    // Rough ground [6.8], from the last step's wheel positions: front and rear wheels on it, and
    // this step's steering jitter (rad, applied while a front wheel is on it).
    int roughFront = 0, roughRear = 0;
    float jitter = 0.0f;
};

// Planar dynamics of the classic model: steering, engine and gearbox, brakes, heading and
// position, grip limit, slide, spin, brake-lock yaw, and the response to walls and contacts.
// No road model: the ground arrives through ClassicGround, the walls through HitWall.
class ClassicCore
{
public:
    ClassicCore(const ClassicCarSpec& car, const ClassicGeometry& geometry);

    void Reset(float x, float z, float yaw, float speed);
    // One step. Accelerate is a switch: any throttle above kAccelerateOn counts as fully pressed.
    // in.startHold (before the start): the engine only revs, the car does not move [6.1].
    void Step(const DriveInput& in, const ClassicGround& ground, float dt, int shift = 0);
    // Tests: sets the speed (and the gear and revs an automatic box would have) without a reset.
    void SetSpeed(float speed);
    // A corner went into a wall: move by (pushX, pushZ) (m, towards the road), obliqueness =
    // |sin| of the angle between the heading and the wall, frontSide = front-right minus
    // front-left corner in the wall (-1, 0, +1).
    void HitWall(float pushX, float pushZ, float obliqueness, int frontSide);
    // Contact response of the scene's contact pass (IDrivingModel::ApplyContact).
    void Contact(const DirectX::XMFLOAT3& push, const DirectX::XMFLOAT3& dv, float dYawRate);
    // A wall while tumbling: moved back, no response.
    void Push(float pushX, float pushZ);
    // A drawn wall stops a turn (c7): the heading turned back by dyaw (rad).
    void Turn(float dyaw);
    // It knocked over a prop (c7, src/KnockProps.h): the speed x keep, nothing else (the original
    // drives through such objects).
    void PropHit(float keep);
    // A crash takes the usual wall push and speed loss, then keeps 60% of that speed on takeoff.
    // It aligns the car with the track and clears slide, spin, brake lock, wall yaw and body offset.
    // The drawn body is thrown up (3000 units/s, gravity 6000) turning over at 12 rad/s in
    // pitch and roll (each rate x 0.985 per 1/50 s). At each landing it is set level, bounces at
    // 40 % of its speed and wobbles (pitch -1 rad/s, roll 0.6 rad/s alternating in sign); the fourth
    // landing ends the tumble. Meanwhile the car coasts straight on (no throttle, the steering
    // frozen and not turning the car, no grip check, no wall response).
    void Crash(float pushX, float pushZ, float trackYaw, float obliqueness);
    // Another car touched it [6.11, feel 6.3]: moved by (pushX, pushZ) (m); with response: a
    // knockback of 0.21 v along (dirX, dirZ) (unit, away from the other car), a yaw rate of
    // 0.0002 v rad/s (v in units/s) to `side` (+1 right, -1 left: the side of the other car the
    // player is on, so the nose turns away from it), the speed x 0.95 per 1/50 s (dt: the step).
    void CarContact(float pushX, float pushZ, bool response, float dirX, float dirZ, int side, float dt);
    // Largest steering angle at this speed (rad).
    float SteerLock(float speed) const;

    float X() const { return x_; }
    float Z() const { return z_; }
    float Yaw() const { return yaw_; }                 // heading: the direction of travel
    float BodyOffset() const { return body_; }         // drawn body yaw relative to the heading (rad)
    float BodyYaw() const { return yaw_ + body_; }
    float Speed() const { return speed_; }             // m/s, never negative (no reverse)
    float SteerAngle() const { return steer_; }        // rad, + = right
    float TurnRate() const { return turnRate_; }       // yaw rate from the steering (rad/s)
    float SlideVelocity() const { return slideVel_; }  // sideways slide (m/s, + = to the car's right)
    float SlideSpeed() const { return slide_; }        // eased slide speed (m/s, signed like the turn; x the lateral scale = motion)
    float BodyTarget() const { return bodyTarget_; }   // what the drawn body offset eases toward (rad)
    float VelocityX() const;                           // horizontal world velocity (m/s)
    float VelocityZ() const;
    float Load() const { return load_; }               // cornering load (m^2/s^3, + = right turn), grass included
    float GrassLoad() const { return grassLoad_; }     // its rough-ground part [6.6, 6.8]
    bool BrakeSpin() const { return brakeSpin_; }      // the current spin began with a brake on rough ground [6.4]
    float LoadLimit() const;                           // load above which the car slides
    bool Sliding() const { return sliding_; }
    bool Spinning() const { return spinning_; }
    bool Tumbling() const { return tumble_; }
    float TumbleHeight() const { return jumpY_; }      // drawn body above the road (m)
    float TumblePitch() const { return jumpPitch_; }   // drawn body turned about its right axis (rad)
    float TumbleRoll() const { return jumpRoll_; }     // and about its forward axis (rad)
    int TumbleLandings() const { return landings_; }
    // The angles as drawn (c7): the turn eases to the nearest level orientation over the last
    // kTumbleLevelTime before each touchdown and is level for the last kTumbleLevelLead (one step
    // of the original's 50 Hz; the core snaps level at the landing), so the body lands level
    // instead of meeting the road turned over.
    static constexpr float kTumbleLevelTime = 0.25f; // s
    static constexpr float kTumbleLevelLead = 0.02f; // s
    float TumbleDrawnPitch() const { return DrawnTumbleAngle(jumpPitch_, levelPitch_); }
    float TumbleDrawnRoll() const { return DrawnTumbleAngle(jumpRoll_, levelRoll_); }
    float TumbleTimeToLand() const;                    // s until the body is down again (0: down)
    float BrakeLock() const { return lock_; }          // 0..1
    float Throttle() const { return throttle_; }       // decided this step, the engine's in the next [5] (0 while power is cut)
    float Brake() const { return brake_; }             // brake applied (0..1, a brake key ramps in)
    bool Launching() const { return launch_; }         // wheelspin launch from standstill [6.2]
    float WheelspinSpeed() const;                      // launch: tread speed over the road speed (m/s)
    int Gear() const { return gear_; }                 // 0 = neutral
    int AutopilotShift(const DriveInput& input) const; // opt-in manual test driver
    float Rpm() const { return rpm_; }
    const ClassicCarSpec& Car() const { return car_; }

private:
    float Engine(float throttle, bool accelerate, float sinPitch, float dt);
    void Move(float dt);
    float WallImpact(float pushX, float pushZ, float obliqueness); // returns the clamped obliqueness

    ClassicCarSpec car_;
    ClassicGeometry geo_;
    float rpmPerSpeed_ = 0.0f; // rpm per m/s per unit of gear ratio

    float x_ = 0.0f, z_ = 0.0f, yaw_ = 0.0f;
    float speed_ = 0.0f, rpm_ = 0.0f, throttle_ = 0.0f, brake_ = 0.0f;
    float moveSpeed_ = 0.0f;       // the distance run per second in the next step: the speed before the last step's walls [5]
    bool launch_ = false;          // wheelspin launch [6.2]
    float launchYaw_ = 0.0f;       // its heading swing (rad/s)
    int gear_ = 0;
    float steer_ = 0.0f, turnRate_ = 0.0f;
    float turnSide_ = 0.0f;        // side of the latest turn (+1 right, -1 left, 0 none since the reset)
    float slide_ = 0.0f;           // slide speed (m/s), signed like the turn: the car moves outward
    float slideVel_ = 0.0f;        // the slide's lateral velocity this step (m/s, + = right)
    float lateralScale_ = 1.41421356f;
    float body_ = 0.0f, bodyTarget_ = 0.0f;
    float load_ = 0.0f, grassLoad_ = 0.0f;
    bool sliding_ = false, spinning_ = false, brakeSpin_ = false;
    float lock_ = 0.0f;            // brake-lock factor
    float lockYaw_ = 0.0f;         // its yaw rate (rad/s)
    float wallYaw_ = 0.0f;         // yaw rate kicked by a wall or another car (rad/s)
    float knockX_ = 0.0f, knockZ_ = 0.0f; // knockback velocity (m/s)
    // Crash tumble: the drawn body's jump (height, vertical speed), its turns and their rates, the
    // landings so far.
    bool tumble_ = false, takeoff_ = false;
    float jumpY_ = 0.0f, jumpV_ = 0.0f, jumpPitch_ = 0.0f, jumpRoll_ = 0.0f, pitchRate_ = 0.0f, rollRate_ = 0.0f;
    int landings_ = 0;
    // The level orientation the drawn angles ease to in this flight (a whole number of turns, fixed
    // when the easing starts).
    bool levelFixed_ = false;
    float levelPitch_ = 0.0f, levelRoll_ = 0.0f;
    float DrawnTumbleAngle(float angle, float level) const;
    void Tumble(float dt);
    void AutoGear();
};

// Optional remaster controls applied to a human driver's input before
// ClassicCore processes it. Guidance comes from the player's racing line.
struct S1DrivingAssists
{
    bool steering = false;
    bool braking = false;
    bool Enabled() const { return steering || braking; }
    DriveInput Apply(DriveInput player, const ClassicCore& car, const DriveInput& guide) const;
};

// The classic model on the track: the planar core plus the road (height and tilt under the
// wheels from the road model, the slide-factor zones of the markers) and the contact world (the
// drivable area: walls, rough ground). Without an area (tests) there are no walls and no grass.
class ClassicDrivingModel : public IDrivingModel
{
public:
    static constexpr float kStep = 1.0f / 50.0f; // fixed simulation step (s)

    ClassicDrivingModel(const RoadModel& road, const ClassicCarSpec& car, const ClassicGeometry& geometry,
                        std::vector<ClassicZone> zones, const ClassicTrackArea* area = nullptr);

    void Reset(const DirectX::XMFLOAT3& pos, const DirectX::XMFLOAT3& fwd, float speed) override;
    // Advances by dt: the core steps at exactly kStep (an accumulator; each step uses the latest
    // input), and the published state is interpolated between the last two steps.
    void Step(const DriveInput& in, float dt) override;
    // The renderer may poll several times between two 50 Hz steps, or once for several steps.
    void QueueShift(int direction)
    {
        if (!core_.Car().automatic && direction != 0) shifts_.push_back(direction > 0 ? 1 : -1);
    }
    const DriveState& State() const override { return st_; }
    void ApplyContact(const DirectX::XMFLOAT3& push, const DirectX::XMFLOAT3& dv, float dYawRate) override;
    float MaxSteer(float speed) const override { return core_.SteerLock(speed); }
    // The original has no wet road; grip changes per stretch through the zones only.
    void SetGripScale(float) override {}

    const ClassicCore& Core() const { return core_; }
    int Zone() const { return zone_; } // current marker (-1: none, before the first race start)
    float SlideFactor() const { return ground_.slideFactor; }
    bool InTunnel() const { return tunnel_; }
    // Race start [feel 6.4]: the current marker is marker 0 and its slide factor applies.
    void StartRace();

    // Fixed step: steps so far, the share of the next one already elapsed (0..1, the
    // interpolation weight), the car as the chase camera sees it after the last two steps, and
    // the number of resets (the camera snaps after one).
    uint64_t Steps() const { return steps_; }
    float StepFraction() const { return float(acc_ / double(kStep)); }
    const ClassicCarView& View() const { return cur_.view; }
    const ClassicCarView& PreviousView() const { return prev_.view; }
    uint32_t Resets() const { return resets_; }
    // Called after every fixed step with the car's view (the chase camera's update).
    std::function<void(const ClassicCarView&)> onStep;
    // Tests (--test-driver): called before every fixed step with the input given to Step; what it
    // returns drives that step. The model's state is still the previous step's.
    std::function<DriveInput(const DriveInput&)> inputHook;
    // Called in every fixed step after the walls with the step (s): the race's car contacts
    // [6.11], which answer through CarContact.
    std::function<void(float)> contactHook;
    // The car's two contact circles now [feel 6.3].
    ClassicCircles Circles() const;
    // Another car touched it (ClassicCore::CarContact, within the fixed step).
    void CarContact(float pushX, float pushZ, bool response, float dirX, float dirZ, int side);
    // It knocked over a prop (ClassicCore::PropHit).
    void PropHit(float keep) { core_.PropHit(keep); }
    const ClassicTrackArea* Area() const { return area_; }

    // The car as drawn (c7): its box (the race sets it every frame from the engine's footprint of
    // the car), the box standing at a position (m) with the core's heading and body offset on the
    // last step's road plane (in a tumble: the plan extents of the turned box on the level), the
    // remaster's drawn walls (true and the deepest contact for a box) and its road surface (the
    // tumble's lowest corner; without it the drivable area's faces, then the road plane).
    void SetDrawnBox(const ClassicDrawnBox& box) { drawn_ = box; }
    const ClassicDrawnBox& DrawnBox() const { return drawn_; }
    ClassicWallBox DrawnBoxAt(float x, float z) const;
    std::function<bool(const ClassicWallBox&, ClassicWallHit&)> drawnWalls;
    std::function<bool(float x, float z, float yNear, float& y)> drawnSurface;
    // What is above the drawn road (a roof, a bridge, an overhang): the lowest face over (x, z)
    // between yLo and yHi. A tumble turns the drawn body less where it would not fit under it.
    std::function<bool(float x, float z, float yLo, float yHi, float& y)> drawnCeiling;
    static constexpr float kDrawnSkin = 0.01f;      // the walls keep the drawn box this far off (m)
    static constexpr float kDeflect = 0.5f;         // a drawn wall met at the box's side deflects it up to this far (m)
    static constexpr float kWallClearance = 0.22f;  // faces lower than this over the road are not walls (kerbs)
    // Wheels on rough ground after the last step: 1 front left, 2 front right, 4 rear left, 8 rear right.
    uint8_t RoughWheels() const { return rough_; }
    // The current marker if the car is inside its circle after the last step, else -1 (the
    // checkpoint clock).
    int MarkerInside() const;

    // The road-edge contact of the last fixed step (test logs and visual effects).
    struct WallContact
    {
        bool hit = false;       // a corner probe was in a wall this step
        bool counted = false;   // it started a counted wall hit (DriveState::wallHits)
        uint8_t corners = 0;    // probes in the wall: 1 front left, 2 front right, 4 rear left, 8 rear right
        int side = 0;           // the edge pushed against: -1 left, +1 right (engine sides)
        float push = 0.0f;      // m
        float obliqueness = 0.0f;
        float speedBefore = 0.0f, speedAfter = 0.0f; // m/s
        DirectX::XMFLOAT3 point = {}, normal = {}; // first swept contact or the corner at a course line
        float closing = 0.0f, impulse = 0.0f;     // incoming speed and outward speed change along the normal (m/s)
        float slideSpeed = 0.0f;                  // speed along the wall before its response (m/s)
        // The crash condition [6.10]: speed x misalignment with the track direction (0..1 for
        // 0..90 deg) over 0.3 vmax outside tunnels: the car tumbles (no wall response).
        bool crash = false;
        float misalignment = 0.0f;
        bool tumbling = false;  // the car was tumbling: pushed back only
    };
    const WallContact& LastWall() const { return wall_; }

private:
    // The state after a fixed step.
    struct Snapshot
    {
        DriveState st;
        ClassicCarView view;
    };
    void Tick(const DriveInput& in);
    void Publish();
    void EnterZones();
    void Walls();
    // The drawn walls (drawnWalls) for the drawn box at the core's position moved by (dx, dz): the
    // horizontal push out of them (up to six rounds), the first contact's wall direction (unit)
    // and which of the box's corners it is at (1 front left, 2 front right, 4 rear left, 8 rear
    // right). Positional only; false without a contact.
    bool DrawnWallPush(float dx, float dz, float& pushX, float& pushZ, float& lineX, float& lineZ, uint8_t& corners,
                       ClassicWallHit* first = nullptr) const;
    // The same along the step's path (from the last step's place to the core's moved by (dx, dz)) in
    // parts of at most kSweepStep, each part out of the drawn walls before the next: a post or a leg
    // thinner than a step's travel (1.5 m at top speed) is met at its edge, not found inside the box.
    // A part that cannot be pushed clear (a gap narrower than the box) stops the car at the last
    // clear part, a head-on contact. The first contact names the wall's direction and the corners.
    // turnBack: set when even that place is in a wall with this step's heading (the turn reaches
    // into it): the caller keeps the last step's heading.
    bool DrawnWallSweep(float dx, float dz, float& pushX, float& pushZ, float& lineX, float& lineZ, uint8_t& corners,
                        ClassicWallHit& first, bool* turnBack = nullptr) const;
    static constexpr float kSweepStep = 0.25f; // m
    // The drawn box seen from above: in a tumble the plan extents of its turned corners (height:
    // the highest corner over the road plane, the jump included).
    ClassicDrawnBox PlanBox() const;
    // The tumble's drawn turn (pitch about the right axis, then roll about the forward axis), its
    // angles scaled by `scale` (under a roof the turn is less).
    DirectX::XMVECTOR TumbleTurn(float scale = 1.0f) const;
    // How far a corner of the drawn box strays from the straight line between two steps while the
    // drawn turn changes from the last step's to `turn` (the pose shown between the steps turns
    // on an arc: r (1 - cos(angle / 2))).
    float TurnSagitta(DirectX::FXMVECTOR turn) const;
    // The tumble's drawn pose (c7): the body turned about the drawn box's centre, lifted so that
    // the lowest turned corner stays on or above the drawn road, under what is above it; the turn
    // as large as fits (scale 1 in the open). road: the step's rotation without the tumble.
    void TumblePose(DirectX::FXMVECTOR road, float yc, DirectX::XMFLOAT3& pos, DirectX::XMFLOAT4& rot);
    // The drawn road under (x, z): drawnSurface, else the drivable area's faces, else the road
    // plane of the last step.
    float GroundUnder(float x, float z, float yNear) const;
    void Settle(float dt, bool snap);

    const RoadModel& road_;
    const ClassicTrackArea* area_ = nullptr;
    ClassicDrawnBox drawn_;
    uint8_t rough_ = 0;    // wheels on rough ground (RoughWheels)
    float wheelY_[4] = {}; // each wheel's last ground height on the road faces (FL FR RL RR)
    bool wheelYValid_ = false;
    float groundY_ = 0.0f; // the car's ground height after the last step (no tumble jump)
    float groundX_ = 0.0f, groundZ_ = 0.0f; // where (the chassis origin)
    DirectX::XMFLOAT4 lastTurn_ = {0, 0, 0, 1}; // the drawn tumble turn of the last step (identity: none)
    ClassicGeometry geo_;
    ClassicCore core_;
    std::vector<ClassicZone> zones_;
    std::vector<uint8_t> inside_;
    int zone_ = -1;
    bool tunnel_ = false;
    ClassicGround ground_;
    bool inWall_ = false;
    float sHint_ = -1.0f;
    DirectX::XMFLOAT3 up_ = {0, 1, 0};
    Snapshot prev_, cur_;  // the last two fixed steps
    std::deque<int> shifts_;
    double acc_ = 0.0;     // time not yet stepped (s, < kStep)
    uint64_t steps_ = 0;
    uint32_t resets_ = 0;
    WallContact wall_;
    DriveState st_;        // published: interpolated between prev_ and cur_
};
