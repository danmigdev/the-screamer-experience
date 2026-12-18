#include "Damage.h"
#include "Effects.h"

#include <cassert>
#include <cmath>
#include <cstdio>

namespace
{
using namespace DirectX;

// Invented shell with a flat deck, a rear window and two axles. Vary only the back
// of the glass, then hit both ends to check that the source belongs to the model.
void CheckOutlet(float glassBack, float expectedZ)
{
    std::vector<Vertex> vertices(7);
    vertices[0].pos = {-1, 1, -2.5f};
    vertices[1].pos = {1, 1, -2.5f};
    vertices[2].pos = {-1, 1, 2.5f};
    vertices[3].pos = {1, 1, 2.5f};
    vertices[4].pos = {-0.8f, 1.6f, 0};
    vertices[5].pos = {0.8f, 1.6f, 0};
    vertices[6].pos = {0, 1, glassBack};
    for (size_t i = 0; i < vertices.size(); ++i)
    {
        vertices[i].normal = {0, 1, 0};
        vertices[i].pattern = i < 4 ? 0u : 0x8000u;
    }
    std::vector<uint32_t> indices = {0, 2, 1, 1, 2, 3, 4, 6, 5};
    std::vector<DamageModelDesc> models(1);
    models[0].body = {0, 6};
    models[0].glass = {6, 3};
    for (float z : {1.2f, -1.2f})
        models[0].wheels.push_back({{}, {0.8f, 0.35f, z}, false});

    CarDamage damage;
    damage.Prepare(vertices, indices, models, {}, 0, 0);
    damage.SetCars(1);
    std::vector<DamageCarPose> poses(1);
    XMStoreFloat4x4(&poses[0].body, XMMatrixIdentity());
    std::vector<SmokeEmitter> smoke;
    damage.EmitSmoke(poses, smoke);
    assert(smoke.empty());
    for (float direction : {1.0f, -1.0f})
    {
        ContactEvent hit = {};
        hit.carA = 0;
        hit.carB = UINT32_MAX;
        hit.type = 1;
        hit.position = {0, 1, -2.5f * direction};
        hit.normal = {0, 0, direction};
        hit.relSpeed = direction > 0 ? 28.0f : 35.0f;
        damage.Apply({hit}, poses, 1.0);
        smoke.clear();
        damage.EmitSmoke(poses, smoke);
        assert(smoke.size() == 1 && std::fabs(smoke[0].pos.z - expectedZ) < 0.001f);
        assert(smoke[0].pos.y >= 1.0f && smoke[0].pos.y < 1.6f);
        if (expectedZ < 0 || expectedZ > glassBack)
            assert(std::fabs(smoke[0].pos.y - 1.0f) < 0.001f);
    }
    XMStoreFloat4x4(&poses[0].body, XMMatrixRotationY(XM_PIDIV2) * XMMatrixTranslation(5, 0, 3));
    smoke.clear();
    damage.EmitSmoke(poses, smoke);
    assert(smoke.size() == 1 && std::fabs(smoke[0].pos.x - (5.0f + expectedZ)) < 0.001f);
    damage.RepairAll();
    smoke.clear();
    damage.EmitSmoke(poses, smoke);
    assert(smoke.empty());
}

void CheckTrail(float speed)
{
    Effects fx;
    fx.InitParticles();
    fx.settings.quality = EffectsQuality::High;
    TyreContact tyre;
    tyre.normal = {0, 1, 0};
    tyre.heading = {0, 0, 1};
    tyre.velocity = {0, 0, speed};
    const SmokeEmitter smoke{{0, 1, 0}, {}, 0.9f};
    CameraState camera = {};
    camera.eye = {0, 1, -100};
    constexpr float dt = 1.0f / 60.0f;
    for (int i = 0; i < 120; ++i)
        fx.Update(dt, i * dt, {tyre}, {smoke}, {}, {}, camera, 0);
    assert(fx.Stats().enginePuffs > 0 && fx.Stats().enginePuffs <= (speed > 0 ? 55u : 22u));
    assert(!fx.Smoke().empty() && fx.Stats().tyrePuffs == 0);
    for (const SmokeGpu& puff : fx.Smoke())
        assert(puff.alpha < 0.4f && puff.size < (speed > 0 ? 2.1f : 1.4f));
    for (int i = 120; i < 222; ++i)
        fx.Update(dt, i * dt, {tyre}, {}, {}, {}, camera, 0);
    assert(fx.Smoke().empty());
}
}

int main()
{
    CheckOutlet(1.8f, -1.2f); // separate boot
    CheckOutlet(1.3f, 1.3875f); // rear deck just behind the glass
    CheckOutlet(0.9f, 1.2f);  // mid engine
    CheckOutlet(2.4f, 1.2f);  // glass engine cover
    CheckTrail(0.0f);
    CheckTrail(60.0f);
    std::puts("Damage smoke checks passed");
    return 0;
}
