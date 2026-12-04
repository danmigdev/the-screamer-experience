#pragma once

#include "Scene.h"

// Placeholder content used to validate the renderer and DLSS before the original
// Screamer data can be loaded. Everything here is generated procedurally.

class TestScene : public IScene
{
public:
    void Build();
    void Update(double t, CameraMode cameraMode) override;

    const std::vector<Vertex>& Vertices() const override { return vertices_; }
    const std::vector<uint32_t>& Indices() const override { return indices_; }
    const std::vector<DrawItem>& Draws() const override { return draws_; }
    const CameraState& Camera() const override { return camera_; }

private:
    struct TrackFrame
    {
        DirectX::XMFLOAT3 pos, fwd, right, up;
    };

    TrackFrame SampleTrack(float distance) const;
    void AddBox(DirectX::FXMMATRIX unitToWorld, uint32_t color, uint32_t pattern, bool uvInMeters);
    void BuildTrack();
    void BuildScenery();

    std::vector<Vertex> vertices_;
    std::vector<uint32_t> indices_;
    std::vector<DrawItem> draws_;

    std::vector<DirectX::XMFLOAT3> trackPos_;
    std::vector<float> trackDist_; // cumulative distance at each sample
    float trackLength_ = 0.0f;
    float groundY_ = -7.0f;

    MeshRange staticMesh_;
    MeshRange cubeMesh_;
    CameraState camera_ = {};
    bool firstUpdate_ = true;
};
