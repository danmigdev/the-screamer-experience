#pragma once

// Classic S1 chase camera (--driving classic, board card S1-066): the remaster's own
// implementation of the chase views of the S1 feel specification (camera section 2, view blend 4,
// projection 5). The camera looks at a point raised above the car and sits on the view axis a
// fixed distance behind it; the axis follows the car's travel heading (not the drawn body: slides
// and spins turn the body in front of a camera that keeps looking along the path) and the road's
// pitch and bank, each eased; the height eases almost at once; the horizontal position has no lag
// of its own, so the camera swings round the car on a sphere. No collision with walls or roofs.
//
// Units are SI on the engine's axes (+X right, +Y up, +Z forward at yaw 0, yaw + = to the right).
// Every easing base is given per 1/50 s and applied as base^(50 dt); the classic model updates the
// camera after each of its fixed 50 Hz steps, so the bases apply exactly once per update.

#include "Scene.h"
#include "S1RaceView.h"

// The car as the chase camera reads it after a simulation step.
struct ClassicCarView
{
    float x = 0.0f, z = 0.0f; // car position (m)
    float height = 0.0f;      // reference height: mean ground height under the four wheels (m)
    float heading = 0.0f;     // travel heading (rad, engine yaw); the drawn body offset is not part of it
    float pitch = 0.0f;       // road slope along the heading (rad, + = uphill)
    float roll = 0.0f;        // road bank across the heading (rad, + = right side higher)
};

struct ClassicViewGeometry
{
    float distance; // camera point behind the look point along the view axis (m)
    float up;       // look point above the car's reference point (m)
    float tilt;     // view axis below the road's slope (rad)
};
ClassicViewGeometry ClassicViewParams(ClassicView view);
const char* ClassicViewName(ClassicView view);

class ClassicChaseCamera
{
public:
    // Eased state: view-axis yaw, pitch (+ = up) and roll (+ = right side up), camera point
    // height, and the offsets of a view switch still being blended out.
    struct State
    {
        float yaw = 0.0f, pitch = 0.0f, roll = 0.0f, height = 0.0f;
        float offYaw = 0.0f, offPitch = 0.0f, offRoll = 0.0f;
        DirectX::XMFLOAT3 offset = {}; // position offset (m)
        bool blending = false;
    };
    // Where the camera is and where it looks.
    struct Pose
    {
        DirectX::XMFLOAT3 point = {}; // camera point (the eye is kEyeBack further back)
        float yaw = 0.0f, pitch = 0.0f, roll = 0.0f;
    };

    explicit ClassicChaseCamera(ClassicView view = ClassicView::Near) : view_(view) {}

    // Placed directly on its settled pose (race start, reset, entering the view).
    void Snap(const ClassicCarView& car);
    // One update after a simulation step of dt seconds.
    void Step(const ClassicCarView& car, float dt);
    // Changes the view: the old pose's difference from the new one is blended out (angles fast,
    // position slowly). The same view does nothing; view == current returns false.
    bool Switch(ClassicView view, const ClassicCarView& car);
    // User requests in an S1 race are locked out during a glide. The crash camera can interrupt it.
    bool SelectS1(ClassicView view, const ClassicCarView& car);
    bool FirstPerson() const { return view_ == ClassicView::Bumper || view_ == ClassicView::Cockpit; }
    bool Interior() const { return view_ == ClassicView::Cockpit && !s_.blending; }
    // Changes the view without a blend (the next Snap places it).
    void SetView(ClassicView view) { view_ = view; }

    ClassicView View() const { return view_; }
    const State& Current() const { return s_; }
    // The pose for a state, the car at (carX, carZ).
    static Pose PoseOf(const State& s, ClassicView view, float carX, float carZ);
    Pose Current(const ClassicCarView& car) const { return PoseOf(s_, view_, car.x, car.z); }
    // Between two updates (t = 0..1): angles the shortest way round, the rest linearly.
    static State Lerp(const State& a, const State& b, float t);
    // The engine camera of a pose (src/Scene.h): eye, view direction, up (with the roll), the
    // classic field of view; the optical axis appears at 65 % of the screen height.
    static CameraState ToEngine(const Pose& pose);

    // Projection [5]: focal length 256 px per 640 x 400 frame, the eye 128 units behind the
    // camera point, the optical axis 0.65 of the height down.
    static constexpr float kEyeBack = 128.0f / 256.0f; // m
    static float FovY();         // vertical field of view of the 16:10 frame (rad)
    static float AxisRaise();    // the engine's (centred) view direction above the optical axis (rad)

private:
    ClassicView view_;
    State s_;
    float glideLeft_ = 0.0f;
};
