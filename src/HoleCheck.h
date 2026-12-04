#pragma once

#include "Scene.h"

#include <string>
#include <vector>

class ScreamerScene;

// GPU hole check (--hole-check track|cars): the on-screen counterpart of tools/hole_finder.py.
// Wraps the original-content scene with its normal materials and culling. The coverage debug
// pass marks cleared depth magenta, independently of paint or glass reflecting the background.
// Only the track (track mode) or the orbited car (cars mode) is drawn, and the camera
// follows an automatic sweep:
//   track  chase / low / side-left / side-right / trackside views every `step` metres along
//          racing line 0, with the same formulas as the CPU finder (chase = the engine's camera);
//   cars   the first car of each model orbited at the in-game camera heights (1.7 / 2.6 / 4 m)
//          and distances (5.8 / 9 / 16 m), 24 directions.
// After each frame, Measure() counts the magenta pixels of the captured image and the holes:
// magenta below the horizon (track), magenta enclosed by the car (cars).
// look = true (--hole-check-look): the normal sky and fog (cars still hidden), for before / after
// screenshots at the same cameras as the CPU finder's views (same order and indices). A step under
// 5 m gives chase views only: a drive-through along racing line 0 (60 fps x step metres / frame).
class HoleCheckScene : public IScene
{
public:
    enum class Mode
    {
        Track,
        Cars,
    };

    // A selected car gets a full-sphere sweep, including the underside and roof.
    HoleCheckScene(const ScreamerScene& scene, Mode mode, float stepMetres = 20.0f, bool look = false,
                   int selectedCar = -1, bool bodyOnly = false);

    size_t ViewCount() const { return views_.size(); }
    // Selects view k: camera and filtered draw list from the wrapped scene's current state (call
    // after the wrapped scene's Update, every frame).
    void Select(size_t k);
    const std::string& ViewName() const { return views_[current_].name; }

    struct Counts
    {
        size_t magenta = 0; // all background pixels
        size_t holes = 0;   // below the horizon (track) / enclosed by the car (cars)
    };
    Counts Measure(const std::vector<uint8_t>& rgba, UINT width, UINT height) const;

    void Update(double, CameraMode) override {}
    const std::vector<Vertex>& Vertices() const override;
    const std::vector<uint32_t>& Indices() const override;
    const std::vector<DrawItem>& Draws() const override { return draws_; }
    const CameraState& Camera() const override { return camera_; }
    const std::vector<uint8_t>* Atlas(UINT& width, UINT& height) const override;
    DirectX::XMFLOAT3 FogColor() const override;
    DirectX::XMFLOAT3 SkyTop() const override;
    float FogDensity() const override;
    uint32_t SkyRow() const override;
    bool BackfaceCulling() const override;
    bool Unlit() const override;
    const HdTexturePack* HdTextures() const override;

private:
    struct View
    {
        std::string name;
        DirectX::XMFLOAT3 eye = {};
        DirectX::XMFLOAT3 target = {}; // track: world target; cars: unused (car centre)
        size_t car = 0;                // cars: orbited car
    };

    const ScreamerScene& scene_;
    Mode mode_;
    bool look_ = false;
    bool bodyOnly_ = false;
    std::vector<View> views_;
    size_t current_ = 0;
    std::vector<DrawItem> draws_;
    CameraState camera_ = {};
};
