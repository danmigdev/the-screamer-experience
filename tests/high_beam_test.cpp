#include "Environment.h"
#include "FrontLampPanel.h"

#include <cstdio>

int main()
{
    int failures = 0;
    auto check = [&](bool ok, const char* text) {
        std::printf("%s %s\n", ok ? "PASS" : "FAIL", text);
        if (!ok) ++failures;
    };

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
    return failures ? 1 : 0;
}
