#pragma once

#include <DirectXMath.h>
#include <cmath>

// All temporal consumers must see the same last frame. Sampling for GPU
// preparation must neither consume a cut nor supply a pose to a later frame.
class CameraHistory
{
public:
    struct Frame
    {
        bool cut;
        DirectX::XMMATRIX prevViewProj;
        float prevTime;
        float cameraSpeed;
    };

    void Reset() { valid_ = false; }

    Frame Sample(float time, const DirectX::XMFLOAT3& eye, const DirectX::XMMATRIX& viewProj) const
    {
        if (!valid_ || time < time_) return {true, viewProj, time, 0.0f};
        const float dt = time - time_;
        const float x = eye.x - eye_.x, y = eye.y - eye_.y, z = eye.z - eye_.z;
        const float speed = dt > 0.0f ? std::sqrt(x * x + y * y + z * z) / dt : 0.0f;
        return {false, DirectX::XMLoadFloat4x4(&viewProj_), time_, speed};
    }

    void Commit(float time, const DirectX::XMFLOAT3& eye, const DirectX::XMMATRIX& viewProj)
    {
        time_ = time;
        eye_ = eye;
        DirectX::XMStoreFloat4x4(&viewProj_, viewProj);
        valid_ = true;
    }

private:
    bool valid_ = false;
    float time_ = 0.0f;
    DirectX::XMFLOAT3 eye_ = {};
    DirectX::XMFLOAT4X4 viewProj_ = {};
};
