#include "RearLampPanel.h"

#include <cstdio>

int main()
{
    using namespace rearLamp;
    int failures = 0;
    auto check = [&](bool ok, const char* description) {
        if (!ok) ++failures;
        std::printf("%s %s\n", ok ? "PASS" : "FAIL", description);
    };

    // Invented panel with two red lenses, a matching stripe of paint, a
    // neutral trim piece and a nozzle sharing the same pair of materials.
    auto lens = [](float lamp, float thrust) {
        return RearLampMask(0.95f, 0.3f, 0.4f, 0.1f, lamp, thrust);
    };
    auto nozzle = [](float lamp, float thrust) {
        return RearLampMask(1.0f, 0.99f, 0.5f, 0.1f, lamp, thrust);
    };
    check(lens(1.0f, 0.0f) == 1.0f && lens(0.3f, 0.0f) == 0.3f, "brake and running levels reach the lens");
    check(RearLampMask(0.9f, 0.2f, 0.9f, 0.2f, 1, 0) == 0, "red body paint stays unlit");
    check(RearLampMask(0.9f, 0.2f, 0.4f, 0.4f, 1, 0) == 0, "red spill on neutral trim stays unlit");
    check(RearLampMask(0.5f, 0.1f, 0.2f, 0.0f, 1, 0) == 0, "dark surround stays unlit");
    const float edge = RearLampMask(0.76f, 0.1f, 0.3f, 0.05f, 1, 0);
    check(edge > 0 && edge < 1, "filtered edges get partial emission");
    check(nozzle(1.0f, 0.0f) == 0 && nozzle(0.0f, 1.0f) == 1 && lens(0.0f, 1.0f) == 0,
          "brake and thrust cannot illuminate each other");

    std::vector<Vertex> vertices(6);
    for (uint32_t i = 0; i < 6; ++i)
    {
        Vertex& v = vertices[i];
        v.pattern = kPatternAtlas | (9u << 16);
        v.texBase = i < 3 ? 42u : 800u;
        v.texSize = 31u | (15u << 16);
        v.pos = {float(i % 3), 0.0f, i == 2 ? 1.0f : 0.0f};
        v.uv = {2.0f * float(i % 3), 0.0f};
    }
    vertices[5].pos.z = 1.00001f;
    std::vector<uint32_t> indices{0, 1, 2, 3, 4, 5, 0, 1, 2};
    auto pair = [&](uint32_t size) { return PairedBase({3, size}, {0, 3}, vertices, indices); };
    check(pair(3) == 42, "a matching HD-tagged body supplies the unlit address");
    check(pair(0) == UINT32_MAX && pair(6) == UINT32_MAX, "absent or mixed overlays use the fallback");
    vertices[1].uv.x += 1.0f;
    check(pair(3) == UINT32_MAX, "another UV layout cannot supply the frame");
    vertices[1].uv.x -= 1.0f;
    vertices[2].pos.z += 0.2f;
    check(pair(3) == UINT32_MAX, "unrelated geometry cannot supply the frame");

    DrawItem draw{};
    draw.extra.x = kPanel;
    SetLevels(draw, 3, false, false, false, 0, 0.25f);
    check(!draw.mesh.indexCount, "brakes off in daylight suppress the overlay");
    SetLevels(draw, 3, false, false, false, 1, 0.25f);
    check(draw.mesh.indexCount == 3 && draw.extra.z == 0.25f, "running lights are dim at night");
    SetLevels(draw, 3, false, false, true, 1, 0.25f);
    check(draw.extra.z == 1 && draw.extra.w == 0, "braking overrides dim running lights");
    SetLevels(draw, 3, true, true, false, 1, 0.25f);
    check(draw.extra.z == 0.25f && draw.extra.w == 1, "thrust leaves running lights dim");
    SetLevels(draw, 3, true, false, true, 0, 0.25f);
    check(draw.mesh.indexCount == 3 && draw.extra.z == 1 && draw.extra.w == 0, "braking with the nozzle off");
    draw.extra = {};
    SetLevels(draw, 3, true, false, true, 1, 0.25f);
    check(!draw.mesh.indexCount, "legacy exhaust-only geometry still requires thrust");
    return failures ? 1 : 0;
}
