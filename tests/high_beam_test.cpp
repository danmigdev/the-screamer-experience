#include "Environment.h"
#include "FrontLampPanel.h"
#include "RendererBeam.h"

#include <cstdio>

int main()
{
    int failures = 0;
    auto check = [&](bool ok, const char* text) {
        std::printf("%s %s\n", ok ? "PASS" : "FAIL", text);
        if (!ok) ++failures;
    };

    LookParams custom;
    std::string error;
    check(custom.Parse("lampDay=0.3", error) && !custom.lightCarsGiven,
          "unrelated light options preserve the automatic budget");
    check(custom.Parse("lightCars=5", error) && custom.lightCarsGiven && custom.lightCars == 5,
          "explicit full lighting takes precedence even at the default count");

    struct Spot
    {
        DirectX::XMFLOAT3 pos;
        float size;
        LampLens lens = LampLens::Standard;
    };
    using Panel = LampLens;
    const auto limit = frontLamp::kMaxRadius;
    const std::vector<Spot> flooded = {{{0.2f, 0.6f, -1.3f}, limit}, {{-0.18f, 0.6f, -1.3f}, limit}};
    const std::vector<Spot> lenses = {{{0.8f, 0.5f, -1.5f}, 0.09f}, {{-0.82f, 0.51f, -1.52f}, 0.1f}};
    check(frontLamp::Overwide(flooded) && !frontLamp::Overwide(lenses) &&
              !frontLamp::CompactPair(flooded) && frontLamp::CompactPair(lenses),
          "compact lenses can replace two saturated estimates");
    check(frontLamp::Matches(Panel::Core, 0.72f, 0.45f, 0.98f, 1.0f) &&
              !frontLamp::Matches(Panel::Core, 0.12f, 0.45f, 0.98f, 1.0f) &&
              !frontLamp::Matches(Panel::Core, 0.72f, 0.45f, 0.7f, 0.8f),
          "lens cores exclude white centre artwork and pale body paint");
    check(frontLamp::Matches(Panel::Glass, 0.86f, 0.94f, 0.49f, 0.52f) &&
              !frontLamp::Matches(Panel::Glass, 0.86f, 0.52f, 0.49f, 0.52f) &&
              !frontLamp::Matches(Panel::Glass, 0.12f, 0.94f, 0.49f, 0.52f) &&
              !frontLamp::Matches(Panel::Glass, 0.86f, 0.94f, 0.49f, 1.0f),
          "dim glass needs an upright outer face and cannot be a coloured indicator");
    auto suspect = lenses;
    suspect[1].size = limit;
    check(!frontLamp::Overwide(suspect) && !frontLamp::CompactPair(suspect),
          "a single broad highlight leaves original placement intact");
    suspect = lenses;
    suspect[1].pos.y += 0.4f;
    check(!frontLamp::CompactPair(suspect), "staggered reflections cannot replace the pair");
    suspect.pop_back();
    auto result = flooded;
    int passes = 0;
    auto measure = [&](Panel panel) {
        ++passes;
        return panel == Panel::Core ? suspect : lenses;
    };
    frontLamp::Refine(result, measure);
    check(passes == 1 && frontLamp::Overwide(result), "a single core blocks the dim glass fallback");
    suspect.clear();
    frontLamp::Refine(result, measure);
    check(passes == 3 && result[0].lens == Panel::Glass && result[1].lens == Panel::Glass,
          "only a complete absence of bright cores permits a pair of dim lenses");
    frontLamp::Refine(result, measure);
    check(passes == 3, "a compact pair needs no second search");

    Environment env;
    env.weather = Weather::Clear;
    env.SnapWeather();
    auto at = [&](float hour) {
        env.hour = env.startHour = hour;
        return env.Compute({0.7f, 0.7f, 0.7f}, 0.001f);
    };
    CarLamp lamp;
    lamp.on = 1.0f;
    lamp.pos = {0, 1, 0};
    lamp.dir = {0, -0.05f, 0.9987492f};
    std::vector<CarLamp> lamps{lamp};
    LocalLightConstants lights;
    BuildLocalLights(lamps, {}, at(12), lights);
    check(lights.count == 0 && lights.highBeam.x == 0.0f, "daylight has no high beam");
    lamps[0].inTunnel = true;
    BuildLocalLights(lamps, {}, at(12), lights);
    check(lights.count == 1 && lights.highBeam.x == 0.0f, "daytime tunnels keep dipped headlights");
    lamps[0].inTunnel = false;
    BuildLocalLights(lamps, {}, at(env.SunsetHour() + 0.6f), lights);
    check(lights.count == 1 && lights.highBeam.x == 0.0f, "dusk preset keeps dipped headlights");
    const auto night = at(23);
    BuildLocalLights(lamps, {}, night, lights);
    check(lights.count == 1 && lights.highBeam.x > 0 && lights.highBeam.y > lights.posRange[0].w * 2 &&
              lights.highBeam.z > lights.dirCos[0].w && lights.highBeam.w > lights.colorCos[0].w &&
              lights.params[0].w == kLightShadowFlag,
          "a narrower shadowed night beam shares the low beam's slot");

    const auto beam = lights.posRange[0];
    const float full = lights.highBeam.x;
    lamps[0].lens = LampLens::Core;
    BuildLocalLights(lamps, {}, night, lights);
    check(lights.params[0].w == (kLightShadowFlag | kLightLensFlag) &&
              lights.posRange[0].x == beam.x && lights.posRange[0].y == beam.y &&
              lights.posRange[0].z == beam.z && lights.highBeam.x == full,
          "a fitted lens keeps the shadow origin and high beam");
    lamps[0].lens = LampLens::Glass;
    BuildLocalLights(lamps, {}, night, lights);
    const float radius = lights.params[0].x;
    check(lights.params[0].w == (kLightShadowFlag | kLightLensFlag | kLightGlassFlag) &&
              FrontLampMask(radius, 0.0f, 0.34f, 0.38f, true) > 0.0f &&
              FrontLampMask(radius, 0.0f, 0.34f, 0.38f, false) == 0.0f &&
              FrontLampMask(radius, 0.0f, 0.34f, 0.92f, true) == 0.0f &&
              FrontLampMask(radius, radius, 0.99f, 1.0f, false) == 0.0f,
          "only fitted glass admits dim neutral texels and emission stops at the patch boundary");
    lamps[0].lens = LampLens::Standard;
    auto twilight = night;
    twilight.sunElevation = -13;
    BuildLocalLights(lamps, {}, twilight, lights);
    check(lights.highBeam.x > 0 && lights.highBeam.x < full, "extra reach fades in after dusk");
    twilight.look.headGain = 0;
    BuildLocalLights(lamps, {}, twilight, lights);
    check(lights.highBeam.x == 0 && lights.count == 1 && lights.posRange[0].w == night.look.headRange,
          "switching off the high beam leaves the original spot intact");

    lamp.car = 1;
    lamp.pos.z = 8;
    lamps.push_back(lamp);
    BuildLocalLights(lamps, {}, night, lights);
    check(lights.count == 2 && lights.colorCos[0].x == lights.colorCos[1].x && lights.params[1].w == kLightShadowFlag,
          "opponent and player share intensity and shadows");
    lamps[0].on = 0;
    BuildLocalLights(lamps, {}, night, lights);
    check(lights.count == 1 && lights.car[0] == 1, "a broken headlight leaves no beam");
    auto crowded = night;
    crowded.look.lightCars = 16;
    for (uint32_t car = 2; car < 14; ++car)
    {
        lamp.car = car;
        lamp.pos.z = float(car) * 10;
        lamps.push_back(lamp);
        lamps.push_back(lamp);
    }
    BuildLocalLights(lamps, {}, crowded, lights);
    check(lights.count == kMaxLocalLights - 1, "whole pairs stay within the local light budget");
    using namespace DirectX;
    const beamShadow::Frustum forward({0, 0, 0, 10}, {0, 0, 1, 0});
    const beamShadow::Box origin{XMVectorZero(), XMVectorSet(1, 1, 1, 0)};
    auto outside = [&](float x, float y, float z) {
        XMFLOAT4X4 pose;
        XMStoreFloat4x4(&pose, XMMatrixTranslation(x, y, z));
        return origin.Transform(pose).Outside(forward);
    };
    check(outside(0, 0, -2) && !outside(0, 0, 0) && !outside(0, 0, 1000),
          "behind the lamp is outside, the near plane and distant casters stay");
    check(outside(10, 0, 10) && outside(-10, 0, 10) && outside(0, 10, 10) && outside(0, -10, 10),
          "all four tile boundaries reject separated casters");
    check(!outside(7, 0, 10) && !outside(-7, 0, 10) && !outside(0, 7, 10) && !outside(0, -7, 10),
          "casters overlapping each edge of a square shadow tile stay");
    const beamShadow::Frustum vertical({0, -5, 0, 10}, {0, 1, 0, 0});
    check(!origin.Outside(vertical), "vertical lamps use the shader's alternate up axis");

    std::vector<Vertex> vertices(3);
    vertices[0].pos = {-1, -1, 0};
    vertices[1].pos = {1, -1, 0};
    vertices[2].pos = {0, 1, 0};
    const std::vector<uint32_t> indices = {0, 1, 2};
    DrawItem draw{};
    draw.mesh = {0, 3};
    XMStoreFloat4x4(&draw.world, XMMatrixRotationY(XM_PIDIV2) * XMMatrixTranslation(0, 0, -2));
    beamShadow::Caster caster;
    caster.Update(draw, indices, vertices, nullptr);
    check(caster.valid && caster.world.Outside(forward), "a rotated mesh behind the lamp is culled");
    draw.wheelShift.z = 2;
    caster.Update(draw, indices, vertices, nullptr);
    check(caster.valid && !caster.world.Outside(forward), "wheel presentation moves the cached box into the tile");
    draw.wheelShift = {};
    draw.deform = 0;
    DeformSet damage;
    damage.instances.resize(1);
    damage.instances[0].vertexCount = 3;
    damage.vertices.resize(3);
    caster.Update(draw, indices, vertices, &damage);
    check(caster.valid && caster.world.Outside(forward), "initial deform positions are outside");
    damage.vertices[1].pos.x = -4;
    ++damage.instances[0].version;
    caster.Update(draw, indices, vertices, &damage);
    check(caster.valid && !caster.world.Outside(forward), "changed records can move a caster into the beam");
    damage.vertices[1].damage = 4u << 24;
    ++damage.instances[0].version;
    caster.Update(draw, indices, vertices, &damage);
    check(!caster.valid, "a hidden clip-space vertex keeps the original draw");

    // A nonzero start, two visible groups, a gap behind the lamp and a short tail.
    constexpr uint32_t chunk = beamShadow::Track::kIndices;
    draw.mesh = {3, 3 * chunk + 3};
    draw.deform = ~0u;
    XMStoreFloat4x4(&draw.world, XMMatrixIdentity());
    vertices[0].pos = {0, 0, 5};
    vertices[1].pos = {0, 0, -5};
    std::vector<uint32_t> road(3 + draw.mesh.indexCount, 0);
    std::fill_n(road.begin() + 3 + 2 * chunk, chunk, 1u);
    beamShadow::Track track;
    std::vector<MeshRange> runs;
    auto submit = [&] {
        track.Update(draw, road, vertices);
        runs.clear();
        return track.Submit(forward, [&](MeshRange mesh, bool) { runs.push_back(mesh); });
    };
    check(submit() == 2 * chunk + 3 && runs.size() == 2 && runs[0].indexStart == 3 &&
              runs[0].indexCount == 2 * chunk && runs[1].indexStart == 3 + 3 * chunk && runs[1].indexCount == 3,
          "shadow ranges merge adjacent groups in index order and keep a partial tail");
    const uint32_t changed = 3 + 2 * chunk;
    road[changed] = 0;
    for (auto& group : track.groups) group.Invalidate(true, changed, 1);
    check(track.groups[1].valid && !track.groups[2].valid && track.groups[3].valid &&
              submit() == draw.mesh.indexCount && runs.size() == 1,
          "an edited first index refreshes only its own group and can restore the full draw");
    vertices[0].pos.z = -5;
    for (auto& group : track.groups) group.Invalidate(false, 0, 1);
    check(submit() == 0 && runs.empty(), "editing a shared vertex refreshes all affected groups");
    draw.world._43 = 10;
    check(submit() == draw.mesh.indexCount && runs.size() == 1, "moving the track refreshes the world boxes");

    // Camera projection has a wider horizontal field of view than the lamp.
    const XMFLOAT3 eye(2, 1, -3);
    const auto camera = XMMatrixLookToLH(XMLoadFloat3(&eye), g_XMIdentityR0, g_XMIdentityR1) *
                        XMMatrixPerspectiveFovLH(XM_PIDIV2, 2, 100, 0.1f);
    const beamShadow::Frustum view(eye, camera);
    auto cameraOutside = [&](float x, float y, float z) {
        XMFLOAT4X4 pose;
        XMStoreFloat4x4(&pose, XMMatrixTranslation(eye.x + x, eye.y + y, eye.z + z));
        return origin.Transform(pose).Outside(view);
    };
    check(!cameraOutside(10, 0, 20) && cameraOutside(10, 0, 25) && cameraOutside(10, 14, 0) &&
              !cameraOutside(10, 10, 0) && cameraOutside(-5, 0, 0),
          "camera culling uses actual projection, aspect and eye, preserving edge cases");
    vertices[1].pattern = kPatternAtlasAlpha | (1u << 16);
    for (auto& group : track.groups) group.Invalidate(false, 1, 1);
    track.Update(draw, road, vertices);
    std::vector<bool> opaque;
    const auto count = track.Submit(forward, [&](MeshRange, bool solid) { opaque.push_back(solid); }, true);
    check(count == draw.mesh.indexCount && opaque == std::vector<bool>{true, false, true},
          "one cutout keeps the complete mixed group on the alpha-tested depth path");
    vertices[0].pattern = kPatternCrowd;
    draw.world._41 = -100;
    for (auto& group : track.groups) group.Invalidate(false, 0, 1);
    track.Update(draw, road, vertices);
    check(track.groups[0].world.Outside(view) && !track.groups[0].Outside(view),
          "animated spectators cannot be rejected from their rest pose");
    check(!beamShadow::Caster{}.Opaque(), "unknown geometry keeps the regular beam shader");
    return failures ? 1 : 0;
}
