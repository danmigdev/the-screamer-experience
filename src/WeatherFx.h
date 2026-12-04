#pragma once

#include "Environment.h"
#include "Overlay.h"

// Overlay effects of the weather and the car lamps, drawn after DLSS like the tyre smoke
// (shaders/Overlay.hlsl: PSRain soft against the depth, VSGlow / PSGlow additive and occluded
// by the depth at the lamp centre).

class RainStreaks
{
public:
    // dt in seconds (0 when paused). Keeps a field of drops in a box around the camera; the
    // drops fall with env.rainFall (wind drift) and their number follows env.rain.
    void Update(float dt, const DirectX::XMFLOAT3& eye, const EnvironmentParams& env);
    // Streak quads: falling drops stretched by their motion relative to the camera, lit by the
    // ambient light and the local lights (bright in the headlight beams).
    void Build(std::vector<OverlayVertex>& out, const DirectX::XMFLOAT3& eye, const DirectX::XMFLOAT3& target,
               const EnvironmentParams& env, const LocalLightConstants& lights) const;
    size_t Count() const { return drops_.size(); }

private:
    struct Drop
    {
        DirectX::XMFLOAT3 pos;
        float speed; // fall speed scale
    };
    std::vector<Drop> drops_;
    DirectX::XMFLOAT3 lastEye_ = {}, camVel_ = {};
    DirectX::XMFLOAT3 fall_ = {0.0f, -8.5f, 0.0f};
    bool hasEye_ = false;
    uint32_t rng_ = 987654321u;
    float Random();
};

// Glow sprites of the lit lamps (pos = lamp centre, uv = corner, color = rgb intensity and
// world radius in alpha). Facing the camera = strongest; subtle by day, strong at night, a wider
// halo in fog and rain. Separate from feat/effects' particles (own list, own additive PSO).
// exhaust = false: no glow for LampKind::Exhaust (feat/effects draws the jet flame).
void BuildLampGlows(std::vector<OverlayVertex>& out, const std::vector<CarLamp>& lamps, const DirectX::XMFLOAT3& eye,
                    const EnvironmentParams& env, bool exhaust = true);

// Spray thrown up behind the cars on a wet road (emitters for a SmokeParticles system).
void BuildSprayEmitters(std::vector<SmokeEmitter>& out, const std::vector<CarLamp>& lamps, const EnvironmentParams& env);

// Grey level of smoke / spray particles under the current light (1 = daylight).
DirectX::XMFLOAT4 ParticleLight(const EnvironmentParams& env);
