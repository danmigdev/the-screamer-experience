#include "Environment.h"
#include "TunnelLighting.h"
#include "S2Lighting.h"
#include "S2StreetLamps.h"

#include <cstdio>

int main()
{
    using DirectX::XMFLOAT3;
    int failures = 0;
    auto check = [&](bool ok, const char* description) {
        if (!ok) ++failures;
        std::printf("%s %s\n", ok ? "PASS" : "FAIL", description);
    };

    using s2lighting::FixtureScene;
    check(FixtureScene(L"hill.v2_CARS2.scrm", true) == L"hill.v2.scrm", "second roster shares track fixtures");
    check(FixtureScene(L"hill_cars2.scrm", false) == L"hill_cars2.scrm" &&
          FixtureScene(L"hill_cars2_alt.scrm", true) == L"hill_cars2_alt.scrm" &&
          FixtureScene(L"hill.scrm", true) == L"hill.scrm", "other games, suffixes and first roster unaffected");

    using s2lighting::ExcludeStreetLamps;
    using s2lighting::MatchFixtures;
    const std::vector<s2lighting::Placement> lampsToRemove = {{6, {1, 21}}};
    check(MatchFixtures({{0, 9}, {1, 21}, {2, 8}, {3, 11}, {3, 11}}, 1,
                        {{6, {1, 21}}, {4, {2, 8}}, {8, {3, 11}}}),
          "keep the tunnel prefix and match street, wall and multi-head flood lamps in order");
    check(!MatchFixtures({{1, 21}, {0, 9}}, 1, lampsToRemove) &&
          !MatchFixtures({{1, 22}}, 0, lampsToRemove) && !MatchFixtures({{4, 21}}, 0, {{6, {4, 21}}}) &&
          !MatchFixtures({{0, 9}}, 1, lampsToRemove) && !MatchFixtures({{1, 21}}, 0, {}),
          "unknown, missing, reordered or mismatched fixture lists stay intact");

    // Two generic triangles bracket a six-sided base and a switched lens.
    // All four polygons have consecutive vertex numbers and zero UVs.
    std::vector<Vertex> vertices(16, Vertex{});
    for (auto& v : vertices) v.color = 0xffaa9988u;
    for (size_t i = 9; i <= 12; ++i)
    {
        vertices[i].pattern = kPatternPack;
        vertices[i].texBase = ~0u;
        vertices[i].texSize = 6;
    }
    const std::vector<uint32_t> original = {0, 1, 2, 3, 4, 5, 3, 5, 6, 3, 6, 7, 3, 7, 8,
                                             9, 10, 11, 9, 11, 12, 13, 14, 15};
    const MeshRange track = {0, uint32_t(original.size())};
    auto indices = original;
    check(ExcludeStreetLamps(vertices, indices, track, lampsToRemove) &&
          indices == std::vector<uint32_t>({0, 1, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3,
                                            9, 9, 9, 9, 9, 9, 13, 14, 15}),
          "only lamp triangles collapse in place, preserving adjacent generic scenery and offsets");
    indices = original;
    check(!ExcludeStreetLamps(vertices, indices, track, {{4, {1, 21}}}) &&
          !ExcludeStreetLamps(vertices, indices, {0, 12}, lampsToRemove) && indices == original,
          "wrong placement count or truncated track leaves geometry intact");
    vertices[10].texSize = 2;
    check(!ExcludeStreetLamps(vertices, indices, track, lampsToRemove) && indices == original,
          "an ordinary unlit panel cannot identify supplemental lamps");
    vertices[10].texSize = 6;
    indices.insert(indices.end(), original.begin(), original.end());
    const auto duplicate = indices;
    check(!ExcludeStreetLamps(vertices, indices, {0, uint32_t(indices.size())}, lampsToRemove) && indices == duplicate,
          "ambiguous matches leave both blocks untouched");

    // The span at the lap seam counts as one tunnel. The short isolated
    // span is a footbridge. There is a second tunnel after an open gap.
    TunnelLighting road;
    auto position = [](float s) { return XMFLOAT3(0, 0, s); };
    auto covered = [](const XMFLOAT3& p) {
        return p.z < 32 || p.z >= 260 || (p.z >= 85 && p.z < 105) || (p.z >= 160 && p.z < 230);
    };
    road.Build(300, position, covered);
    for (float direction : {1.0f, -1.0f})
    {
        auto inside = [&](float z) { return road.Inside(position(z), {0, 0, direction}, 2, covered); };
        check(inside(8) && inside(275), "the covered road wraps around the lap");
        check(!inside(95) && !inside(130), "bridge and open road stay unlit");
        check(!inside(157) && inside(158) && inside(162), "entry at the front of the car");
        check(inside(231) && !inside(232) && inside(231), "clear, stop and back through a portal");
        check(!inside(240) && inside(259), "open gap between tunnels");
        check(inside(201) && !inside(136) && inside(201), "two cars, one stopped under cover");
    }
    check(!road.Inside({0, 8, 201}, {0, 0, 1}, 2, covered), "a different elevation is excluded");
    road.Build(300, position, [](const XMFLOAT3&) { return false; });
    check(!road.Inside(position(201), {0, 0, 1}, 2, covered), "changing track clears tunnel samples");

    // Look from the outdoor car towards the one inside. A broken lamp
    // remains off. The brake light still takes precedence over the tail.
    Environment env;
    auto lighting = [&](float hour, Weather weather, float sky) {
        env.hour = env.startHour = hour;
        env.weather = weather;
        env.SnapWeather();
        return env.Compute({sky, sky, sky}, 0.001f);
    };
    const EnvironmentParams day = lighting(12, Weather::Clear, 0.7f);
    std::vector<CarLamp> lamps;
    for (uint32_t car : {0u, 1u})
    {
        CarLamp head;
        head.pos = {0, 1, 5 + float(car) * 10};
        head.dir = {0, 0, 1};
        head.car = car;
        head.inTunnel = car == 1;
        head.on = head.inTunnel ? 1.0f : day.headlights;
        lamps.push_back(head);
        head.on = 0;
        lamps.push_back(head);
        head.kind = LampKind::Brake;
        head.dir.z = -1;
        head.on = 1;
        lamps.push_back(head);
    }
    LocalLightConstants lights;
    const auto selected = BuildLocalLights(lamps, {}, day, lights);
    check(day.lampLight == 0 && selected.size() == 1 && selected.front() == 1 && lights.count == 2 &&
          lights.car[0] == 1 && lights.car[1] == 1 && lights.colorCos[0].x > 0 && lights.params[1].z == 1,
          "only the covered car casts its working beam and brake light at noon");
    const float brake = lights.colorCos[1].x;
    lamps[5].on = 0.3f;
    BuildLocalLights(lamps, {0, 0, 15}, day, lights);
    check(lights.count == 2 && lights.colorCos[1].x > 0 && lights.colorCos[1].x < brake,
          "tail light stays dimmer than the brake after the camera moves");
    lamps[3].inTunnel = lamps[4].inTunnel = lamps[5].inTunnel = false;
    lamps[3].on = day.headlights;
    BuildLocalLights(lamps, {}, day, lights);
    check(lights.count == 0, "daylight after exit produces no local beams");
    for (const auto& conditions : {lighting(23, Weather::Clear, 0.7f), lighting(12, Weather::Clear, 0.05f),
                                  lighting(12, Weather::Rain, 0.7f), lighting(12, Weather::Fog, 0.7f),
                                  lighting(env.SunsetHour() + 0.5f, Weather::Clear, 0.7f)})
    {
        lamps[0].on = lamps[3].on = conditions.headlights;
        BuildLocalLights(lamps, {}, conditions, lights);
        check(conditions.headlights > 0 && lights.count == 4, "outdoor conditions keep lights on at exit");
    }
    return failures ? 1 : 0;
}
