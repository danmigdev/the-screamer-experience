#include "Environment.h"

#include <cstdio>

int main()
{
    int failures = 0;
    auto check = [&](bool ok, const char* text) {
        std::printf("%s %s\n", ok ? "PASS" : "FAIL", text);
        if (!ok) ++failures;
    };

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

    const float full = lights.highBeam.x;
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
