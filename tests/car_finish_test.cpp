#include "CarFinish.h"
#include "RoadBounce.h"

#include <cstdio>
#include <limits>
#include <vector>

namespace
{
struct Model
{
    bool finishCandidate = true;
    bool reconstructed = true;
    struct Range { unsigned indexCount = 3; } body, glass, contactShell;
    struct Point { float x, y, z; } cabin{0.6f, 1.5f, 0.0f};
    struct Lamp { Point pos; float size; };
    std::vector<Lamp> heads{{{-0.4f, 0.5f, -1.0f}, 0.15f}, {{0.4f, 0.5f, -1.0f}, 0.12f}};
    struct Wheel { bool spins = false, smoke = false; float radius = 0.3f, treadWidth = 0.18f; };
    std::vector<Wheel> wheels = std::vector<Wheel>(4);
};
}

int main()
{
    using namespace carFinish;
    unsigned errors = 0;
    auto check = [&](bool pass, const char* text) {
        if (!pass) ++errors;
        std::printf("%s %s\n", pass ? "PASS" : "FAIL", text);
    };
    check(SupportedShell(0, -5.0f) && SupportedShell(0, -6.0f), "supported repairs");
    check(SupportedShell(0, -7.0f) && SupportedShell(0, -8.0f), "repaired arches with or without mirrors");
    check(SupportedShell(0, -11.0f) && SupportedShell(0, -12.0f) && !SupportedShell(1, -12.0f), "raised front wings only on the matching body");
    check(SupportedShell(0, -13.0f) && SupportedShell(0, -14.0f) && !SupportedShell(1, -14.0f),
          "rounded tyres require the matching shell");
    check(SupportedShell(0, -15.0f) && SupportedShell(0, -16.0f) && !SupportedShell(1, -16.0f),
          "blended arch with and without exterior mirrors");
    check(!SupportedShell(1, -8.0f) && !SupportedShell(0, -9.0f), "unrelated owner or untested repair");
    check(!SupportedShell(1, -6.0f) && !SupportedShell(0, -2.0f), "unrelated slot or older shell");
    check(SupportedShell(1, -9.0f) && SupportedShell(5, -10.0f), "body-only repair and fitted mirrors");
    check(!SupportedShell(16, -9.0f) && !SupportedShell(3, -1.0f), "bad slot or unstaged shell");
    Model m;
    check(Ready(m), "measured shell");
    check(!SkipReason(Request::Automatic, m, true, true), "fitted HD body is enabled by default");
    check(SkipReason(Request::Disabled, m, true, true), "explicit control");
    check(SkipReason(Request::Automatic, m, false, true) && SkipReason(Request::Preview, m, false, true),
          "no body HD tiles");
    check(SkipReason(Request::Automatic, m, true, false), "body-only generation");
    check(FinishWheels(true, m) && !FinishWheels(false, m), "rebuilt wheels follow the control");
    m.reconstructed = false;
    check(!SkipReason(Request::Automatic, m, true, true) && !FinishWheels(true, m), "original wheel surfaces");
    m.contactShell.indexCount = 0;
    check(SkipReason(Request::Automatic, m, true, true) && !SkipReason(Request::Preview, m, true, false),
          "legacy requires preview");
    m.finishCandidate = false;
    check(SkipReason(Request::Preview, m, true, true), "unsupported shell cannot opt in");
    m = Model{};
    m.heads[0].size = std::numeric_limits<float>::min();
    check(!Ready(m), "lens role cannot round into a non-body role");
    m = Model{};
    m.wheels[1].radius = std::numeric_limits<float>::infinity();
    check(SkipReason(Request::Automatic, m, true, true), "non-finite wheel");
    m = Model{};
    m.cabin.y = std::numeric_limits<float>::infinity();
    check(SkipReason(Request::Automatic, m, true, true), "non-finite glazing");
    m = Model{};
    m.wheels.push_back({true, false});
    check(Ready(m), "hub is separate from the four tyres");
    m.wheels.front().smoke = true;
    check(!Ready(m), "content-pack wheel");
    m = Model{};
    m.wheels.front().treadWidth = 0.0f;
    check(!Ready(m), "missing tread");
    m = Model{};
    m.glass.indexCount = 0;
    check(!Ready(m), "missing glazing");
    m = Model{};
    m.heads[0].pos.x = m.heads[1].pos.x;
    check(!Ready(m), "both lamps on one side");
    m = Model{};
    m.heads.pop_back();
    check(!Ready(m), "incomplete lamp pair");
    check(FinishShell(kFinishShell - 0.1f), "folded lamp radius");
    for (float role : {kFinishCabin, kFinishWheel, kFinishSleeve})
        check(FinishInterior(role) && !FinishShell(role), "opaque cabin or driver");
    for (float role : {0.0f, -1.0f, -2.0f, -3.0f, kFinishTyre, kFinishHub, kArchWheel, kFinishShell - 0.1f})
        check(!FinishInterior(role), "keep glass, exterior paint and running gear separate");
    for (float role : {0.0f, -1.0f, -2.0f, -3.0f, kFinishTyre, kFinishHub, kArchWheel})
        check(!FinishShell(role), "non-body role");
    DrawItem draw{};
    draw.extra.x = kFinishShell - 0.1f;
    draw.world._22 = 1.0f;
    EnvironmentParams env{};
    LocalLightConstants lights{};
    auto sample = [&]() { return roadBounce::Sample(draw, lights, env); };
    env.darkness = 1.0f;
    check(sample().x == 0.0f, "unlit stretch stays dark");
    lights.count = 1;
    lights.posRange[0] = {0, 5, 0, 16};
    lights.dirCos[0] = {0, -1, 0, 0.6f};
    lights.colorCos[0] = {3, 2, 1, 0.9f};
    check(sample().x == 0.0f, "headlight cannot light its own car through the road");
    lights.params[0].z = float(LampKind::Fixture);
    const auto lit = sample();
    check(lit.x > lit.y && lit.y > lit.z && lit.z > 0.0f && lit.x < 0.42f,
          "a fixture returns its colour within the shadow fade");
    lights.colorCos[0] = {0.003f, 0.002f, 0.001f, 0.9f};
    check(sample().x > 0.0f && sample().x < 0.007f, "a faint light cannot lift the door out of shadow");
    lights.colorCos[0] = {3, 2, 1, 0.9f};
    env.wetness = 1.0f;
    check(sample().x > 0.0f && sample().x < lit.x, "wet roads return less diffuse light");
    env.wetness = 0.0f;
    lights.dirCos[0].y = 1.0f;
    check(sample().x == 0.0f, "a fixture facing away has no bounce");
    lights.dirCos[0].y = -1.0f;
    lights.posRange[0].w = 4;
    check(sample().x == 0.0f, "no contribution outside fixture reach");
    lights.posRange[0].w = 16;
    lights.count = 0;
    lights.poolCount = 1;
    lights.poolPosRange[0] = lights.posRange[0];
    lights.poolDirCos[0] = lights.dirCos[0];
    lights.poolColorCos[0] = lights.colorCos[0];
    check(sample().x == lit.x, "fixture pools follow the same cone and attenuation");
    env.darkness = 0.0f;
    check(sample().x == 0.0f, "daylight remains unchanged");
    env.darkness = 1.0f;
    draw.flags = kDrawCarGlass;
    check(sample().x == 0.0f, "glass has no extra lighting");
    draw.flags = 0;
    draw.extra.x = kFinishCabin;
    check(sample().x == 0.0f, "the instrument panel has no road fill");
    for (float role : {kFinishTyre, kFinishHub, kArchWheel})
    {
        draw.extra = {role, 0.3f, 0, 0.3f};
        draw.world._42 = 0.3f;
        draw.world._22 = 1.0f;
        const auto tyre = sample();
        check(tyre.x > 0.0f && tyre.x < 0.28f && tyre.x < lit.x, "subdued wheel response");
        draw.world._22 = -1.0f; // spinning wheel
        check(sample().x == tyre.x, "the wheel samples its road height regardless of spin");
    }
    using roadBounce::RoadBounceWeight;
    const float lower = RoadBounceWeight(0.5f, 0, 0.7f, 0.05f);
    check(lower > RoadBounceWeight(1.0f, 0, 0.7f, 0.05f) &&
              RoadBounceWeight(0, 0, 0.7f, 0.05f) == 0 &&
              RoadBounceWeight(0.5f, 1, 0.7f, 0.05f) == 0 &&
              RoadBounceWeight(0.5f, 0, 0.7f, 0.5f) == 0,
          "fill favours lower shaded sides while preserving contacts, roofs and direct light");
    return errors ? 1 : 0;
}
