#pragma once

#include "CollisionWorld.h"
#include "Road.h"

// Inputs of a car for one simulation step.
struct DriveInput
{
    float throttle = 0.0f; // 0..1
    float brake = 0.0f;    // 0..1; held while stopped = reverse
    float steer = 0.0f;    // -1..1, + = right
    bool handbrake = false;
    // Where steer and brake came from. Only the classic model (src/ClassicDriving.*) reads these;
    // the arcade model ignores them.
    bool steerAxis = false; // steer is an analog axis position (stick), not a target (keys, scripts, autopilot)
    bool brakeKey = false;  // brake is a held key or button (ramped in by the classic model), not an axis
    bool startHold = false; // before the start: the classic model only revs the engine (the car stays)
    bool finishBrake = false; // automatic stop past the line, without starting a new wheel lock
};

// Pose and visual state of a driven car (world space, metres, seconds). This is what the race
// (camera, HUD, network, rendering through ScreamerScene::CarState) consumes, whatever model
// produced it.
struct DriveState
{
    DirectX::XMFLOAT3 pos = {};             // road contact point under the car's centre (model origin)
    DirectX::XMFLOAT4 rot = {0, 0, 0, 1};   // chassis orientation: +Z forward, +Y up, +X right
    DirectX::XMFLOAT3 vel = {};             // m/s
    float speed = 0.0f;                     // signed, along the heading
    float aLong = 0.0f, aLat = 0.0f;        // m/s^2 (smoothed)
    float steer = 0.0f;                     // front wheel angle (rad, + = right)
    float slip = 0.0f;                      // body slip angle (rad), + = nose right of the travel direction
    float roll = 0.0f, pitch = 0.0f;        // visual body lean (rad)
    float wheelspin = 0.0f;                 // extra rear wheel rate (rad/s)
    bool braking = false, thrust = false;   // lamps
    bool airborne = false;
    // The driver throws the whole car (the classic S1 model's crash tumble): the drawn body goes
    // with the chassis pose at once instead of following it on its springs.
    bool thrown = false;
    float s = 0.0f, d = 0.0f;               // position on the road model's reference line
    uint32_t wallHits = 0;                  // statistics
};

// A driving model turns inputs into a DriveState. The arcade model below is deliberately simple;
// another model (e.g. feat/physics' vehicle) can replace it behind this interface with the same
// inputs. Collisions are not part of the model: a contact solver hands its response over through
// ApplyContact (the player's car is an "external" car whose pose its driver owns).
class IDrivingModel
{
public:
    virtual ~IDrivingModel() = default;
    // Places the car on the road at pos, heading along fwd (horizontal), moving at speed (m/s).
    virtual void Reset(const DirectX::XMFLOAT3& pos, const DirectX::XMFLOAT3& fwd, float speed) = 0;
    virtual void Step(const DriveInput& in, float dt) = 0;
    virtual const DriveState& State() const = 0;
    // Contact response, world space: move by push (m), change the velocity by dv (m/s) and the
    // yaw rate by dYawRate (rad/s, + = nose to the right).
    virtual void ApplyContact(const DirectX::XMFLOAT3& push, const DirectX::XMFLOAT3& dv, float dYawRate) = 0;
    // Largest front wheel angle at this speed (rad): maps the autopilot's wheel angle to input.
    virtual float MaxSteer(float speed) const = 0;
    // Road grip relative to dry (ScreamerScene::GripScale: 1 dry, 0.75 soaked): tyre grip,
    // braking and traction scale with it.
    virtual void SetGripScale(float scale) = 0;
};

// Arcade model fitting Screamer: fast and forgiving. Speed-dependent steering, yaw rate limited
// by the grip (a little drift at the limit, more with the handbrake), lateral velocity removed
// by the tyres up to the grip, slopes, road edges from the road model as soft walls, height and
// tilt from the track triangles under the car, short jumps over sharp crests.
class ArcadeDrivingModel : public IDrivingModel
{
public:
    ArcadeDrivingModel(const RoadModel& road, float wheelbase, const CollisionWorld* ground = nullptr)
        : road_(road), ground_(ground), wheelbase_(wheelbase) {}

    void Reset(const DirectX::XMFLOAT3& pos, const DirectX::XMFLOAT3& fwd, float speed) override;
    void Step(const DriveInput& in, float dt) override;
    const DriveState& State() const override { return st_; }
    void ApplyContact(const DirectX::XMFLOAT3& push, const DirectX::XMFLOAT3& dv, float dYawRate) override;
    float MaxSteer(float speed) const override;
    void SetGripScale(float scale) override { gripScale_ = scale; }

    // Install the new line's local distance without changing the world pose or tyre state.
    void SetRoadReference(float s);
    void UseWheelContactPlane(float front, float rear, float halfTrack);

    // Tuning (m/s, m/s^2).
    float topSpeed = 64.0f;
    float accel = 13.0f;
    float brakeDecel = 26.0f;
    float grip = 27.0f;
    float reverseSpeed = 12.0f;

private:
    void Settle(float dt, bool snap, DirectX::XMFLOAT3 start);

    const RoadModel& road_;
    // Local S2 uses the scene's contact pass for walls and follows connected ground on verges.
    const CollisionWorld* ground_;
    DirectX::XMFLOAT3 support_ = {}; // floor under the previous step, including during flight
    bool followingSupport_ = false;
    bool wheelContactPlane_ = false;
    float frontContact_ = 1.4f, rearContact_ = -1.4f, halfTrack_ = 0.9f;
    float wheelbase_;
    DriveState st_;
    float yaw_ = 0.0f, yawRate_ = 0.0f, vy_ = 0.0f, steerAngle_ = 0.0f;
    DirectX::XMFLOAT3 up_ = {0, 1, 0};
    float sHint_ = -1.0f;
    float gripScale_ = 1.0f; // wet road
    float drift_ = 0.0f;    // rear grip lost under the handbrake, then recovered progressively
};

// A manual reset of a local S2 car can place the stationary chassis inside a wall or another car.
// After an isolated pair separates, its springs may move both cars again while at rest.
class S2ResetProgress
{
public:
    void Place(bool enabled) { phase_ = enabled ? Phase::Placed : Phase::Inactive; }
    bool Active() const { return phase_ != Phase::Inactive; }
    bool Placed() const { return phase_ == Phase::Placed; }
    bool FollowingPair() const { return phase_ == Phase::Pair || phase_ == Phase::PairSeparated; }
    void BeforeStep(const LineFrame& line, const DriveState& state, float& previous, bool placementOnly,
                    bool stationaryPair = false);
    void Contact(const DriveState& state, const DirectX::XMFLOAT3& dv, float dYawRate);

private:
    enum class Phase : uint8_t { Inactive, Placed, Checking, Separated, Pair, PairSeparated };
    Phase phase_ = Phase::Inactive;
};

// Drives a car along a racing line (pure pursuit + target speed from the curvature ahead),
// through the same inputs as a player: scripted tests, and the car after the finish.
class Autopilot
{
public:
    void SetLine(const LineFrame* line) { line_ = line; hint_ = -1.0f; CancelHold(); }
    // The projected clearance only applies while the driver stays on the same approach.
    void CancelHold() { hold_ = Hold::None; }
    DriveInput Drive(const DriveState& st, const IDrivingModel& model, float wheelbase);
    DriveInput DriveS2(const DriveState& st, const IDrivingModel& model, float wheelbase,
                       const CollisionWorld& world, const CollisionWorld::Box& car, float impactSpeed);
    float grip = 22.0f;   // lateral acceleration it plans with (m/s^2)
    float decel = 15.0f;  // braking it plans with (m/s^2)
    float maxSpeed = 70.0f;
    float gripScale = 1.0f; // wet road: plans with the grip and braking scaled (IDrivingModel::SetGripScale)

private:
    const LineFrame* line_ = nullptr;
    float hint_ = -1.0f;
    enum class Hold : uint8_t { None, Wheel, NearTarget };
    Hold hold_ = Hold::None;
};
