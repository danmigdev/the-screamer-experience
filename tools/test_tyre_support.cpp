#include "CollisionWorld.h"
#include "S2BodyLean.h"
#include "Flipbook.h"
#include "PlayerCar.h"
#include "Road.h"
#include "ScreamerScene.h"
#include "TunnelLighting.h"
#include "TyreSupport.h"
#include "WheelArch.h"

#include <cmath>
#include <cstring>
#include <cstdio>
#include <cstdlib>

using namespace DirectX;

namespace
{
struct Fixture
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    CollisionWorld world;

    void Quad(float x0, float x1, float z0, float z1, float height, float slope = 0.0f)
    {
        const uint32_t first = static_cast<uint32_t>(vertices.size());
        for (XMFLOAT3 p : {XMFLOAT3(x0, height + slope * z0, z0), XMFLOAT3(x1, height + slope * z0, z0),
                          XMFLOAT3(x1, height + slope * z1, z1), XMFLOAT3(x0, height + slope * z1, z1)})
        {
            Vertex v = {};
            v.pos = p;
            v.normal = {0, 1, 0};
            v.color = 0xFFFFFFFFu;
            vertices.push_back(v);
        }
        for (uint32_t i : {0u, 2u, 1u, 0u, 3u, 2u}) indices.push_back(first + i);
    }

    void Build(const SurfaceData* tags = nullptr, const std::vector<XMFLOAT3>* line = nullptr)
    {
        CollisionWorld::BuildInput input;
        input.vertices = &vertices;
        input.indices = &indices;
        input.range = {0, static_cast<uint32_t>(indices.size())};
        input.surfaceData = tags;
        input.keepNear.push_back({0, 0, 0});
        if (line) input.lines.push_back(line);
        input.openLines = line != nullptr;
        world.Build(input);
    }
};

void Expect(bool condition, const char* message)
{
    if (!condition)
    {
        std::fprintf(stderr, "FAIL: %s\n", message);
        std::exit(1);
    }
}

void CheckPlayerVerge()
{
    Fixture ground;
    ground.Quad(-37, 37, -12, 12, 0);
    // A lower road and an overhead deck must not displace the connected layer.
    ground.Quad(-37, 37, -12, 12, -1.0f);
    ground.Quad(-37, 37, -12, 12, 1.0f);
    for (float side : {-1.0f, 1.0f})
    {
        const size_t first = ground.vertices.size();
        const float x = 33.0f * side;
        ground.Quad(x, x + 1, -8, 8, 0);
        for (size_t i = first; i < ground.vertices.size(); ++i)
        {
            auto& p = ground.vertices[i].pos;
            p.y = 2.0f * (p.x - x);
            p.x = x;
        }
    }
    ground.Build();
    const std::vector<std::vector<XMFLOAT3>> lines = {{{0, 0, -80}, {0, 0, 80}, {120, 0, 80}, {120, 0, -80}}};
    RoadModel road;
    Expect(road.Build(ground.vertices, ground.indices, {0, uint32_t(ground.indices.size())}, lines, {}),
           "test road with broad verges");
    constexpr XMFLOAT3 forward{0, 0, 1};
    for (float side : {-1.0f, 1.0f})
    {
        ArcadeDrivingModel legacy(road, 2.6f);
        legacy.Reset({20 * side, 0, 0}, forward, 0);
        Expect(std::fabs(legacy.State().d) < 16, "ordinary arcade driving keeps its guidance edges");

        ArcadeDrivingModel local(road, 2.6f, &ground.world);
        local.Reset({12 * side, 0, 0}, {side, 0, 0}, 13);
        for (int i = 0; i < 90; ++i) local.Step({1}, 1.0f / 120.0f);
        Expect(side * local.State().d > 20 && local.State().wallHits == 0 && std::fabs(local.State().pos.y) < .01f,
               "the player crosses the guidance edge on the same road layer");

        local.Reset({32.5f * side, 0, 0}, forward, 0);
        CollisionWorld::Box box{local.State().pos, {1, 0, 0}, {0, 1, 0}, forward};
        std::vector<uint32_t> faces;
        ground.world.GatherWalls(box, 0, faces);
        CollisionWorld::WallContact hit;
        Expect(local.State().wallHits == 0 && ground.world.DeepestWallContact(box, faces, hit) &&
               hit.depth > .3f && side * hit.dir.x < -.9f,
               "the actual verge barrier receives the car before any artificial wall");
        local.ApplyContact({hit.dir.x * hit.depth, 0, 0}, {}, 0);
        Expect(side * local.State().pos.x < 32.2f, "the physical contact moves the car off the barrier");

        for (float layer : {-1.0f, 0.0f, 1.0f})
        {
            Fixture edge;
            edge.Quad(-21, 21, -12, 12, 0);
            edge.Quad(-37, 37, -12, 12, layer);
            if (layer == 0)
            {
                // A visual ground fill covers the gap up to another piece of playable road.
                for (size_t i = 4; i < 8; ++i) edge.vertices[i].color = 0xFEFFFFFFu;
                edge.Quad(23, 37, -12, 12, 0);
                edge.Quad(-37, -23, -12, 12, 0);
            }
            edge.Build();
            ArcadeDrivingModel limited(road, 2.6f, &edge.world);
            limited.Reset({26 * side, 0, 0}, forward, 0);
            Expect(side * limited.State().d >= 20.5f && side * limited.State().d <= 21.01f &&
                   std::fabs(limited.State().pos.y) < .01f, "a gap or another layer cannot extend the verge");
            limited.Reset({20 * side, 0, 0}, {side, 0, 0}, 12);
            for (int i = 0; i < 30; ++i) limited.Step({}, 1.0f / 120.0f);
            Expect(side * limited.State().d <= 21.01f && limited.State().wallHits > 0,
                   "the moving car stays on supported terrain");
        }
    }
}

// An inner ridge gets steeper while the driving strip beyond it stays flat.
// The car must not move through a wall between the two lines to follow a change
// in the transverse scan. Nor may it follow its own path onto a different deck.
void CheckChangingVerge()
{
    enum Edge { Open, Gap, Lower, Barrier };
    for (Edge edge : {Open, Gap, Lower, Barrier})
    {
        Fixture ground;
        ground.Quad(-4, 2, -8, 8, 0);
        ground.Quad(2, 2.5f, -8, 8, 0);
        ground.Quad(2.5f, 3, -8, 8, 0);
        const bool broken = edge == Gap || edge == Lower;
        ground.Quad(3, 16, -8, broken ? .1f : 8, 0);
        if (broken) ground.Quad(3, 16, edge == Gap ? .11f : .1f, 8, edge == Gap ? 0 : -.2f);
        for (auto& v : ground.vertices) if (v.pos.x == 2.5f) v.pos.y = .35f + .01f * v.pos.z;
        const size_t first = ground.vertices.size();
        ground.Quad(5, 6, -2, 2, 0);
        for (size_t i = first; i < ground.vertices.size(); ++i)
        {
            auto& p = ground.vertices[i].pos;
            p.y = 3 * (p.x - 5);
            p.x = 5;
        }
        if (edge == Barrier)
        {
            const size_t start = ground.vertices.size();
            ground.Quad(8, 10, 0, 2, 0);
            for (size_t i = start; i < ground.vertices.size(); ++i)
            {
                auto& p = ground.vertices[i].pos;
                p.y = p.z;
                p.z = .1f;
            }
        }
        ground.Build();
        const std::vector<std::vector<XMFLOAT3>> lines = {
            {{0, 0, -80}, {0, 0, 80}, {120, 0, 80}, {120, 0, -80}}, {{9, 0, -6}, {9, 0, 0}, {9, 0, 6}}};
        RoadModel road;
        Expect(road.Build(ground.vertices, ground.indices, {0, uint32_t(ground.indices.size())}, lines, {}),
               "test road with two separated lanes");
        ArcadeDrivingModel car(road, 2.5f, &ground.world);
        car.Reset({9, 0, -.05f}, {0, 0, 1}, 12);
        Expect(std::fabs(car.State().pos.x - 9) < .001f && ground.world.RayWall({9, .5f, 0}, {-1, 0, 0}, 7) < 5,
               "the car starts outside a solid barrier");
        car.Step({}, 1.0f / 120.0f);
        const auto& s = car.State();
        Expect(std::fabs(s.pos.x - 9) < .001f && s.pos.z > 0 && !s.airborne && !s.wallHits,
               "a change to a distant ridge cannot carry the car through a solid wall");
        car.ApplyContact({.05f, 0, 0}, {}, 0);
        car.Step({}, 1.0f / 120.0f);
        Expect(std::fabs(s.pos.x - 9.05f) < .001f && std::fabs(s.pos.y) < .001f &&
               (edge == Open ? s.pos.z > .1f : s.pos.z <= .1f),
               "retain contact separation without crossing a gap, a drop or a wall");
        const float before = s.pos.z;
        car.ApplyContact({0, 0, .1f}, {}, 0);
        car.Step({}, 1.0f / 120.0f);
        Expect(std::fabs(s.pos.x - 9.05f) < .001f && std::fabs(s.pos.y) < .001f &&
               (edge == Open ? s.pos.z > before + .1f : s.pos.z <= .1f),
               "a push across a break cannot pull the car through the distant barrier");
        car.Reset({9, 0, 1}, {0, 0, 1}, 0);
        Expect(car.State().pos.x < 3, "a new placement cannot reuse the previous lane's support");
    }

    // At the far end of this slope a flat lower deck is nearer to the
    // initial height. Keep following the incline across its triangle seam.
    Fixture decks;
    decks.Quad(-1, 1, -1, 1, -.06f);
    decks.Quad(-1, 1, -1, 1, 0, .4f);
    decks.Build();
    XMFLOAT2 edge{};
    float y = 0;
    Expect(decks.world.ContinueSurface({0, -.04f, -.1f}, 0, .1f, y, edge) && std::fabs(y - .04f) < .001f,
           "an overlapping deck cannot replace a continuing surface");
}

void CheckFrontPresentation()
{
    Expect(wheelArch::FlushFront(0, -15) && wheelArch::FlushFront(0, -16) &&
           !wheelArch::FlushFront(0, -14) && !wheelArch::FlushFront(1, -16),
           "only the newly fitted original shell can change wheel presentation");
    struct Wheel
    {
        XMFLOAT3 offset;
        float radius;
        bool front, spins, smoke = false;
        float treadCentre = 0, treadWidth = .4f;
    };
    struct Model
    {
        bool flushFront = true;
        float boxX = 0, halfW = 1.5f;
        MeshRange contactShell = {1, 3};
        std::vector<Wheel> wheels;
    } model;
    for (float x : {-.9f, .9f})
    {
        model.wheels.push_back({{x, .4f, -1.5f}, .4f, true, true});
        model.wheels.push_back({{x, .4f, -1.5f}, .4f, true, false});
        model.wheels.push_back({{x, .4f, 1.5f}, .4f, false, false});
    }

    DrawItem draw[7]{};
    const CollisionWorld empty{};
    const XMMATRIX road = XMMatrixRotationZ(.3f) * XMMatrixRotationY(-.8f) * XMMatrixTranslation(17, 3, 5);
    XMStoreFloat4x4(&draw[0].world, road);
    for (size_t i = 0; i < model.wheels.size(); ++i)
    {
        const auto& w = model.wheels[i];
        const XMMATRIX pose = XMMatrixRotationX(w.spins ? 2.3f : 0) * XMMatrixRotationY(w.front ? -.55f : 0) *
                              XMMatrixTranslationFromVector(XMLoadFloat3(&w.offset)) * road;
        XMStoreFloat4x4(&draw[i + 1].world, pose);
        draw[i + 1].prevWorld = draw[i + 1].world;
    }
    const auto physical = draw[2].world;
    wheelArch::Present(draw, model, true, empty);
    for (size_t i = 0; i < model.wheels.size(); ++i)
    {
        const auto& w = model.wheels[i];
        const auto& d = draw[i + 1];
        const auto visible = d.DisplayWorld();
        const auto previous = d.DisplayWorld(true);
        const XMVECTOR delta = XMLoadFloat4x4(&visible).r[3] - XMLoadFloat4x4(&d.world).r[3];
        const XMVECTOR expected = XMVectorScale(road.r[0], w.front ? std::copysign(.09f, w.offset.x) : 0);
        Expect(XMVectorGetX(XMVector3Length(delta - expected)) < 3e-6f,
               "the steered wheel and spinning hub translate together along the chassis axle");
        Expect(std::memcmp(&previous, &visible, sizeof(visible)) == 0, "a cut preserves zero motion");
        Expect(std::memcmp(&visible, &d.world, 12 * sizeof(float)) == 0, "wheel angles unchanged");
    }
    Expect(std::memcmp(&physical, &draw[2].world, sizeof(physical)) == 0, "trace retains the physical matrix");
    const auto first = draw[5].DisplayWorld();
    XMStoreFloat4x4(&draw[0].world, XMMatrixRotationZ(-.12f) * road);
    wheelArch::Present(draw, model, false, empty);
    const auto previous = draw[5].DisplayWorld(true);
    Expect(std::memcmp(&previous, &first, sizeof(first)) == 0, "preserve motion vector history on roll");
    Expect(XMVectorGetX(XMVector3Length(XMLoadFloat3(&draw[5].wheelShift))) < .05f &&
           XMVectorGetX(XMVector3Length(XMLoadFloat3(&draw[2].wheelShift))) > .089f,
           "the loaded side retracts without disturbing its unloaded partner");

    auto place = [&](float height, float bank) {
        const XMMATRIX base = XMMatrixRotationZ(bank) * XMMatrixTranslation(0, height, 0);
        XMStoreFloat4x4(&draw[0].world, base);
        for (size_t i = 0; i < model.wheels.size(); ++i)
        {
            const auto& w = model.wheels[i];
            const XMMATRIX pose = XMMatrixRotationX(w.spins ? 1.1f : 0) *
                                  XMMatrixTranslationFromVector(XMLoadFloat3(&w.offset)) * base;
            XMStoreFloat4x4(&draw[i + 1].world, pose);
            draw[i + 1].prevWorld = draw[i + 1].world;
        }
    };
    // A bank changes world X. The tyre limit is measured along the axle.
    model.halfW = 1.22f;
    model.boxX = .01f;
    place(0, .3f);
    wheelArch::Present(draw, model, true, empty);
    auto amount = [&](int part) {
        return XMVectorGetX(XMVector3Length(XMLoadFloat3(&draw[part].wheelShift)));
    };
    Expect(std::fabs(amount(2) - .09f) < 1e-6f && std::fabs(amount(5) - .09f) < 1e-6f,
           "both faces retain their flush position at rest");
    for (float turn : {-.20f, .20f, -.55f, .55f})
    {
        place(0, .3f);
        for (int i : {1, 2, 4, 5})
        {
            const XMMATRIX posed = XMMatrixRotationY(turn) * XMLoadFloat4x4(&draw[i].world);
            XMStoreFloat4x4(&draw[i].world, posed);
        }
        wheelArch::Present(draw, model, false, empty);
        const float reach = .21f * std::cos(turn) + .4f * std::fabs(std::sin(turn));
        Expect(std::fabs(amount(2) - std::max(0.0f, .31f - reach)) < 1e-6f &&
               std::fabs(amount(5) - std::max(0.0f, .33f - reach)) < 1e-6f &&
               amount(1) == amount(2) && amount(4) == amount(5),
               "each front pair uses only its own remaining room when steering");
    }
    model.halfW = 1.5f;
    model.boxX = 0;
    Fixture slope;
    slope.Quad(-3, 3, -3, 3, 0);
    for (auto& v : slope.vertices) v.pos.y = .3f * v.pos.x;
    slope.Build();
    place(0, std::atan(.3f));
    wheelArch::Present(draw, model, true, slope.world);
    Expect(std::fabs(draw[5].wheelShift.y - .09f * std::sin(std::atan(.3f))) < 1e-6f,
           "a continuous bank needs no lift beyond the lateral displacement");

    Fixture seam;
    seam.Quad(-3, -1.15f, -3, 3, .012f);
    seam.Quad(-1.15f, 1.15f, -3, 3, 0);
    seam.Quad(1.15f, 3, -3, 3, .004f);
    seam.Build();
    place(0, 0);
    const auto unshifted = draw[5].world;
    wheelArch::Present(draw, model, true, seam.world);
    Expect(std::fabs(draw[5].wheelShift.y - .0022f) < 1e-6f && draw[4].wheelShift.y == draw[5].wheelShift.y &&
           std::fabs(draw[2].wheelShift.y - .0035f) < 1e-6f && draw[1].wheelShift.y == draw[2].wheelShift.y,
           "both outer edges clear a small local step, with a bounded lift shared by each hub");
    const auto lifted = draw[5].DisplayWorld();
    const auto cut = draw[4].DisplayWorld(true);
    Expect(lifted._42 == cut._42 && !std::memcmp(&unshifted, &draw[5].world, sizeof(unshifted)),
           "the cut includes the visible height and the physical transform stays untouched");
    place(.1f, 0);
    wheelArch::Present(draw, model, false, seam.world);
    Expect(draw[5].wheelShift.y == 0 && draw[2].wheelShift.y == 0, "airborne tyres receive no extra lift");

    Fixture lip;
    lip.Quad(-3, 3, -3, -1.565f, .012f);
    lip.Quad(-3, 3, -1.565f, 3, 0);
    lip.Build();
    place(0, 0);
    wheelArch::Present(draw, model, false, lip.world);
    Expect(draw[5].wheelShift.y > .002f && draw[5].wheelShift.y < .003f,
           "the lower arc detects a lip just ahead of a level tyre");

    draw[2].wheelShift = {};
    model.flushFront = false;
    wheelArch::Present(draw, model, true, seam.world);
    Expect(draw[2].wheelShift.x == 0, "legacy models keep their displayed centres");
    model.flushFront = true;
    model.contactShell = {};
    wheelArch::Present(draw, model, true, seam.world);
    Expect(draw[2].wheelShift.x == 0, "a shell without contacts cannot opt in");
    model.contactShell = {1, 3};
    model.wheels[0].offset.x += .01f;
    wheelArch::Present(draw, model, true, seam.world);
    Expect(draw[2].wheelShift.x == 0, "a mismatched hub cannot separate from its tyre");
}

void CheckRoadPresentation()
{
    // A flat strip with a chamfer at the outer shoulder. The narrow raised
    // road below crosses the strip but misses all six vertices.
    struct Wheel
    {
        XMFLOAT3 offset = {0, .4f, 0};
        float radius = .4f;
        bool spins = false, smoke = false;
    };
    struct Model
    {
        bool finishCandidate = true, reconstructed = false;
        MeshRange contactShell = {1, 3};
        Wheel wheels[2];
    } model;
    model.wheels[0].spins = true;
    struct Corner
    {
        int tyre = 1, hub = 0;
        float radius = .42f, x0 = -.2f, x1 = .2f;
        float hubLimit = 0;
        XMFLOAT3 bottom{};
        std::vector<XMFLOAT3> tread;
    } corner;
    auto strip = [&](float x0, float y0, float x1, float y1) {
        const XMFLOAT3 a(x0, y0, -.1f), b(x1, y1, -.1f), c(x1, y1, .1f), d(x0, y0, .1f);
        corner.tread.insert(corner.tread.end(), {a, b, c, a, c, d});
    };
    strip(-.2f, -.4f, .1f, -.4f);
    strip(.1f, -.4f, .2f, -.36f);
    Fixture seam;
    seam.Quad(-2, 2, -2, 2, 0);
    seam.Quad(-.04f, .04f, -.2f, .2f, .014f);
    seam.Quad(-2, 2, -2, 2, 2);
    const XMMATRIX bank = XMMatrixRotationZ(.3f) * XMMatrixRotationY(.5f);
    for (auto& v : seam.vertices) XMStoreFloat3(&v.pos, XMVector3TransformCoord(XMLoadFloat3(&v.pos), bank));
    seam.Build();
    DrawItem draw[3]{};
    XMStoreFloat4x4(&draw[0].world, bank);
    for (int i = 1; i <= 2; ++i)
    {
        draw[i].mesh = {0, 3};
        XMStoreFloat4x4(&draw[i].world, XMMatrixRotationX(i == 1 ? 1.1f : 0) * XMMatrixTranslation(0, .4f, 0) * bank);
        draw[i].prevWorld = draw[i].world;
    }
    const auto raw = draw[2].world;
    auto lift = [&](float travel, bool cut = false) {
        const float request = wheelArch::RoadLift(draw, model, corner, travel, seam.world);
        wheelArch::FitRoad(draw, model, corner, travel, request, cut);
        return XMVectorGetY(XMVector3TransformNormal(XMLoadFloat3(&draw[2].wheelShift), XMMatrixTranspose(bank)));
    };
    const float h = lift(0, true);
    Expect(h > .012f && h <= .01401f, "a finite seam between tread vertices lifts the displayed wheel");
    for (int i = 1; i <= 2; ++i)
    {
        const auto now = draw[i].DisplayWorld(), prev = draw[i].DisplayWorld(true);
        Expect(!std::memcmp(&now, &prev, sizeof(now)) && std::fabs(draw[i].extra.y - h) < 1e-6f &&
               std::fabs(now._41 - raw._41 + h * std::sin(.3f) * std::cos(.5f)) < 1e-6f &&
               std::fabs(now._42 - raw._42 - h * std::cos(.3f)) < 1e-6f,
               "the tyre, spinning hub, cut and arch use the same banked correction");
    }
    Expect(!std::memcmp(&raw, &draw[2].world, sizeof(raw)), "the steering pivot and raw trace stay fixed");
    const CollisionWorld empty;
    wheelArch::FitRoad(draw, model, corner, 0, wheelArch::RoadLift(draw, model, corner, 0, empty), false);
    Expect(draw[2].wheelShift.y == 0 && draw[1].wheelShift.y == 0 && draw[2].prevWheelShift.y > 0 &&
           std::fabs(draw[2].extra.y) < 1e-6f, "a missing support clears both shifts and restores the arch");
    Expect(std::fabs(lift(.077f) - .003f) < 1e-6f, "take only the compression left before bump");
    Expect(lift(.08f) == 0 && lift(-.12f) == 0, "respect both stops");
    Expect(draw[2].prevWheelShift.y > 0, "dropping the shift preserves the previous displayed pose");
    const float request = wheelArch::RoadLift(draw, model, corner, .077f, seam.world);
    const float rise = wheelArch::AxleRise(.077f, -.07f, request, 0);
    Expect(std::fabs(rise - .010f) < .00001f, "the body takes only the part above the bump stop");
    Expect(wheelArch::AxleRise(.08f, -.12f, request, 0) == 0, "full droop on the same axle prevents a gap");
    Expect(std::fabs(wheelArch::AxleRise(-.117f, .08f, 0, request) - .003f) < 1e-6f,
           "the opposite spring limits body lift");
    Expect(wheelArch::AxleRise(.02f, .01f, request, request) == 0, "ordinary compression keeps the shell fixed");
    const float z[4] = {1.502f, 1.498f, -.998f, -1.002f};
    const float loads[4] = {request, 0, 0, 0};
    float strokes[4] = {.077f, -.07f, .01f, .01f};
    float front, rear, riseF, riseR;
    Expect(wheelArch::FitAxles(z, strokes, loads, front, rear, riseF, riseR) &&
           std::fabs(strokes[0] - .066992f) < .000001f && std::fabs(strokes[3] - .010008f) < .000001f,
           "the pitched plane accounts for staggered pivots at both ends");
    const float sameZ[4] = {request, 0, request, 0};
    Expect(!wheelArch::FitAxles(sameZ, strokes, loads, front, rear, riseF, riseR),
           "coincident axles leave the chassis alone");
    XMFLOAT3 right, up;
    XMStoreFloat3(&right, bank.r[0]);
    XMStoreFloat3(&up, bank.r[1]);
    const auto original = draw[0].world;
    wheelArch::RaiseShell(draw[0].world, {}, right, up, 1.5f, -1.f, rise, 0);
    const auto relative = XMLoadFloat4x4(&draw[0].world) * XMMatrixTranspose(bank);
    auto height = [&](float z) { return XMVectorGetY(XMVector3TransformCoord(XMVectorSet(0, 0, z, 1), relative)); };
    Expect(std::fabs(height(-1)) < .000001f && std::fabs(height(1.5f) - rise) < .000001f,
           "a banked shell pitches about the unloaded axle");
    wheelArch::FitRoad(draw, model, corner, .077f - rise, request, true);
    const auto shown = draw[2].DisplayWorld();
    Expect(std::fabs(draw[2].wheelShift.y - request * up.y) < .000001f &&
           std::fabs(draw[1].extra.y - draw[2].extra.y) < .000001f &&
           std::fabs(seam.world.TreadOverlap(shown, corner.tread, corner.x0, corner.x1, corner.radius) - .001f) < .00001f,
           "the assembly reaches the seam without exceeding the stop");
    draw[0].world = original;
    draw[1].mesh.indexCount = 0;
    Expect(lift(0) == 0, "a detached hub keeps its damage pose");
    draw[1].mesh.indexCount = 3;
    model.reconstructed = true;
    Expect(lift(0) == 0, "the reconstructed control retains its own wheel presentation");

    Fixture shoulder;
    shoulder.Quad(-2, 2, -2, 2, -.02f);
    for (auto& v : shoulder.vertices) v.pos.y += .2f * v.pos.x;
    shoulder.Build();
    XMFLOAT4X4 pose;
    XMStoreFloat4x4(&pose, XMMatrixTranslation(0, .4f, 0));
    auto depth = [&](const Fixture& f) {
        return f.world.TreadOverlap(pose, corner.tread, corner.x0, corner.x1, corner.radius);
    };
    Expect(depth(shoulder) < 1e-6f,
           "a bank tangent to the rounded shoulder leaves no gap under the tread");

    Fixture patch;
    patch.Quad(-.15f, -.13f, .03f, .06f, .009f, .1f);
    std::reverse(patch.indices.begin(), patch.indices.end());
    patch.Quad(-1, 1, -1, 1, .2f);
    patch.Build();
    Expect(std::fabs(depth(patch) - .015f) < 1e-6f,
           "a reversed road triangle inside the tread supports it at the high corner below an unrelated layer");
    Fixture outside;
    outside.Quad(-1, 1, .11f, .3f, .012f);
    outside.Build();
    Expect(depth(outside) == 0, "a nearby ledge beyond the finite tread does not move the wheel");

    // The full-width cylinder touches the high side, but the road under
    // the rounded shoulder is eight millimetres below the tread.
    Fixture slope;
    slope.Quad(-2, 2, -2, 2, -.028f);
    for (auto& v : slope.vertices) v.pos.y += .2f * v.pos.x;
    slope.Build();
    model.reconstructed = false;
    corner.radius = .4f;
    draw[1].world = draw[2].world = pose;
    XMStoreFloat4x4(&draw[0].world, XMMatrixIdentity());
    auto place = [&](const Fixture& f, float travel) {
        const float shift = wheelArch::RoadLift(draw, model, corner, travel, f.world);
        wheelArch::FitRoad(draw, model, corner, travel, shift, true);
        return draw[2].wheelShift.y;
    };
    Expect(depth(slope) == 0, "the default overlap query still only raises a wheel");
    Expect(place(slope, 0) == 0, "an unqualified spinning mesh does not lower into the road");
    std::vector<Vertex> plane(3);
    for (auto& v : plane)
    {
        v.pattern = kPatternAtlasAlpha;
        v.pos.x = corner.x1;
    }
    auto limit = [&] {
        return wheelArch::HubLimit(corner.tread, corner.x1, corner.radius, {0, 3}, plane, {0, 1, 2});
    };
    corner.hubLimit = limit();
    corner.bottom = corner.tread.front();
    Expect(std::fabs(corner.hubLimit - .5f * (1 + std::hypot(.36f, .1f) / .4f)) < .00001f,
           "the mask ends halfway across the measured shoulder");
    plane[1].pattern = kPatternAtlas;
    Expect(limit() == 0, "opaque wheels keep their full geometry");
    plane[1].pattern = kPatternAtlasAlpha;
    plane[1].pos.x -= .01f;
    Expect(limit() == 0, "a three-dimensional rim keeps its full geometry");
    plane[1].pos.x = corner.x1;
    Expect(wheelArch::HubLimit({{corner.x1, -999.9998f, 0}}, corner.x1, 1000, {0, 3}, plane, {0, 1, 2}) == 0,
           "a fraction rounding to the sleeve role cannot be encoded");
    Expect(std::fabs(place(slope, 0) + .008f) < .00001f, "a loaded rounded shoulder settles onto a bank");
    const float role = draw[1].extra.x;
    wheelArch::Table poses{};
    unsigned used = 0;
    Expect(carFinish::ArchWheel(role) && !carFinish::ArchWheel(carFinish::kFinishSleeve) &&
           carFinish::InsideHub(role, .4f, .38f * .38f) && !carFinish::InsideHub(role, .4f, .39f * .39f) &&
           carFinish::InsideHub(draw[2].extra.x, .4f, .4f * .4f) &&
           poses.Capture(draw[1], used) == 2 && poses.wheel[0].arch.x == role,
           "a ray retains the spinning rim and trims only its outer border");
    Expect(draw[2].wheelShift.y == draw[1].wheelShift.y && draw[1].prevWheelShift.y == draw[1].wheelShift.y,
           "the rim and tread settle together on a cut");
    Expect(std::fabs(place(slope, -.117f) + .003f) < .00001f && place(slope, -.12f) == 0,
           "settling stops at full droop");
    Expect(place(outside, 0) == 0, "no extension over an unsupported edge");
    Fixture clear;
    clear.Quad(-2, 2, -2, 2, -.009f);
    clear.Quad(-2, 2, -2, 2, 1.5f);
    clear.Build();
    Expect(place(clear, 0) == 0, "neither an overpass nor a road below the cylinder attracts the wheel");
    Fixture banked;
    banked.Quad(-2, 2, -2, 2, -.046f);
    for (auto& v : banked.vertices) v.pos.y += .3f * v.pos.x;
    banked.Build();
    Expect(std::fabs(place(banked, 0) + .016f) < .00001f,
           "the shoulder reaches the high side of a steeper bank within its support range");
    Fixture flat;
    flat.Quad(-2, 2, -2, 2, 0);
    flat.Quad(-.02f, .02f, -.02f, .02f, .009f);
    flat.Build();
    Expect(std::fabs(place(flat, 0) - .008f) < .00001f,
           "a bottom vertex in contact does not hide a second seam between vertices");
    Expect(std::fabs(wheelArch::AxleRise(-.117f, .08f, -.016f, request) - .003f) < 1e-6f,
           "settling cannot consume extension needed for an opposite bump");
    slope.Quad(-.02f, .02f, -.02f, .02f, -.003f);
    slope.Build();
    Expect(std::fabs(place(slope, 0) + .003f) < .00001f, "a nearer finite seam limits the extension");
}

void CheckWheelArch()
{
    struct Model
    {
        bool finishCandidate = true, reconstructed = false;
        MeshRange contactShell = {1, 3};
    } model;
    struct Wheel
    {
        XMFLOAT3 offset = {0.6f, 0.3f, -1.2f};
        float radius = 0.3f;
        bool smoke = false;
    } wheel;
    DrawItem draw{};
    const XMMATRIX road = XMMatrixRotationY(1.9f) * XMMatrixTranslation(17, 2, -11);
    XMFLOAT4X4 shell;
    XMStoreFloat4x4(&shell, XMMatrixRotationZ(0.09f) * road);
    const XMMATRIX inv = XMMatrixInverse(nullptr, XMLoadFloat4x4(&shell));
    for (float spin : {0.0f, 0.7f, XM_PI, 4.8f})
    {
        const XMMATRIX world = XMMatrixRotationX(spin) * XMMatrixRotationY(.35f) *
                               XMMatrixTranslation(.6f, .38f, -1.2f) * road;
        XMStoreFloat4x4(&draw.world, world);
        wheelArch::Apply(draw, shell, model, wheel);
        Expect(draw.extra.x == carFinish::kArchWheel && draw.extra.w == wheel.radius && draw.cabin.w == 0,
               "only wheel data and the unmodified radius reach the arch shader");
        const XMVECTOR p = XMLoadFloat4(&draw.cabin);
        const float d = XMVectorGetX(XMVector3Dot(p, p));
        const XMVECTOR q = XMVectorSetW(p * (2 / (1 + d)), (1 - d) / (1 + d));
        const XMVECTOR sample = XMVectorSet(.1f, .27f, -.11f, 0);
        const XMVECTOR local = XMVector3Rotate(sample, q) + XMVectorSet(0, draw.extra.y, draw.extra.z, 0);
        const XMVECTOR expected = XMVector3TransformCoord(sample, world * inv) - XMLoadFloat3(&wheel.offset);
        Expect(std::fabs(XMVectorGetY(local - expected)) < 1e-5f &&
               std::fabs(XMVectorGetZ(local - expected)) < 1e-5f, "an independently sprung, steered and spinning wheel");
    }
    Expect(carFinish::ArchClearance(.38f, 0, .3f) > 0 && carFinish::ArchClearance(.43f, 0, .3f) < 0 &&
           carFinish::ArchClearance(.38f, .24f, .3f) < 0 && carFinish::ArchClearance(.2f, .6f, .3f) > 0,
           "preserve bump travel and the lower tyre while protecting the curved crown");
    wheelArch::Table poses{};
    unsigned used = 0;
    Expect(poses.Capture(DrawItem{}, used) == 0 && used == 0, "ordinary rays retain their instance role");
    for (unsigned i = 0; i < carFinish::kArchSlots; ++i)
    {
        draw.extra.y = float(i) * .001f;
        const unsigned role = poses.Capture(draw, used);
        Expect(role == i + 2 && poses.wheel[role - 2].arch.y == draw.extra.y &&
               poses.wheel[i].rotation.z == draw.cabin.z, "repeated cars get distinct wheel poses after glass");
    }
    Expect(poses.Capture(draw, used) == 0 && used == carFinish::kArchSlots && poses.wheel[0].arch.y == 0,
           "an oversize grid cannot overwrite an existing wheel pose");
    draw.extra = {};
    for (int i = 0; i < 4; ++i)
    {
        model.finishCandidate = i != 0;
        model.reconstructed = i == 1;
        model.contactShell.indexCount = i == 2 ? 0u : 3u;
        wheel.smoke = i == 3;
        wheelArch::Apply(draw, shell, model, wheel);
        Expect(draw.extra.x == 0, "other generations and whole-wheel packs keep their draw constants");
    }
}

float Support(Fixture& f, XMFLOAT3 up = {0, 1, 0}, XMFLOAT3 axle = {1, 0, 0})
{
    f.Build();
    float height = 0;
    Expect(f.world.TyreSupport({0, 0, 0}, axle, up, {0, 0, 1}, -.2f, .2f, .4f, height), "support exists");
    return height;
}

void CheckFordSupport()
{
    Fixture ford;
    ford.Quad(-2, 2, -2, 2, 0);
    ford.Quad(-2, 2, -2, 2, .18f);
    for (size_t i = 4; i < ford.vertices.size(); ++i)
    {
        ford.vertices[i].pattern = kPatternAtlasAlpha;
        ford.vertices[i].color = (kFlipbookAlpha << 24) | 0x10001u;
    }
    SurfaceData tags;
    tags.game = 2;
    tags.trackTriangles = 4;
    tags.perFace = true;
    tags.faceIds = {0, 0, 1, 1};
    tags.entries.resize(2);
    tags.entries[0].cls = SurfaceClass::Water;
    tags.entries[0].kind = 0;
    tags.entries[0].flags = kSurfaceVerge;
    tags.entries[1].flags = kSurfaceOffroad | kSurfaceDerived;
    auto ground = [&]() {
        ford.Build(&tags);
        float height = 0;
        Expect(ford.world.SurfaceHeight(.1f, 0, .18f, height), "chassis finds a surface at the ford");
        return height;
    };
    Expect(ground() == 0, "the ford bed supports the chassis");
    auto playerGround = [&] {
        RoadModel road;
        const std::vector<std::vector<XMFLOAT3>> lines = {{{-1, 0, -1}, {-1, 0, 1}, {1, 0, 1}, {1, 0, -1}}};
        const MeshRange track = {0, uint32_t(ford.indices.size())};
        Expect(road.Build(ford.vertices, ford.indices, track, lines, {}, ford.world.FordSheets()), "player road");
        float height = 0;
        Expect(road.Height(.1f, 0, 1, -1, height), "player finds a floor on the crossing");
        return height;
    };
    Expect(playerGround() == 0, "the local player follows the same ford bed as its wheels");
    float h = 0;
    Expect(ford.world.TyreSupport({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}, -.2f, .2f, .4f, h)
           && std::fabs(h - .4f) < 1e-5f, "a tyre follows the bed below animated water");
    std::vector<uint32_t> faces;
    ford.world.GatherSurface(-.2f, -.2f, .2f, .2f, faces);
    Expect(ford.world.SurfaceTopIn(faces, .1f, 0, -.5f, .32f, 100, h) && h == 0,
           "sampled tread and cylinder agree on the bed");
    tags.game = 1;
    Expect(ground() > .17f, "other games keep their support");
    Expect(playerGround() > .17f, "rebuilding the world clears the previous ford classification");
    tags.game = 2;
    tags.perFace = false;
    Expect(ground() > .17f, "unmatched face tags cannot remove a surface");
    tags.perFace = true;
    tags.entries[0].cls = SurfaceClass::Dirt;
    Expect(ground() > .17f, "a solid base does not identify a ford");
    tags.entries[0].cls = SurfaceClass::Water;
    for (size_t i = 0; i < 4; ++i) ford.vertices[i].pos.x += 8;
    Expect(ground() > .17f, "a neighbouring ford does not identify an overlay");
    for (size_t i = 0; i < 4; ++i) ford.vertices[i].pos.x -= 8;
    for (size_t i = 4; i < ford.vertices.size(); ++i) ford.vertices[i].color = 0xffffffffu;
    Expect(ground() > .17f, "static cutout bridge planks remain solid");
    Expect(playerGround() > .17f, "a player still drives on static bridge planks");
}

void CheckWheelSurfaceEntries()
{
    Fixture road;
    road.Quad(-2, 0, -2, 2, 0);
    road.Quad(-2, 0, -2, 2, .15f);
    for (size_t i = 4; i < 8; ++i)
    {
        road.vertices[i].pattern = kPatternAtlasAlpha;
        road.vertices[i].color = (kFlipbookAlpha << 24) | 0x10001u;
    }
    road.Quad(0, 2, -2, 2, 0);
    road.Quad(0, 2, -2, 2, 1);
    SurfaceData tags;
    tags.game = 2;
    tags.perFace = true;
    tags.trackTriangles = 8;
    tags.faceIds = {1, 1, 2, 2, 0, 0, 3, 3};
    tags.entries.resize(4);
    tags.entries[1].cls = SurfaceClass::Water;
    tags.entries[1].kind = 0;
    tags.entries[1].flags = kSurfaceVerge;
    tags.entries[2].flags = kSurfaceOffroad | kSurfaceDerived;
    road.Build(&tags);
    Expect(!road.world.HasSurfaceEntries(), "ordinary collision worlds do not retain diagnostic IDs");
    road.world.TraceSurfaceEntries();
    road.Build(&tags);
    float height = 0;
    int entry = 8;
    auto sample = [&](float x, float y) {
        return road.world.SurfaceHeight(x, .2f, y, height, nullptr, &entry);
    };
    Expect(sample(-1, .15f) && entry == 1 && height == 0, "the decorative sheet has no wheel sample");
    Expect(sample(1, .9f) && entry == 3 && height == 1, "the upper road keeps its ID after pruning");
    Expect(sample(1, .1f) && entry == 0 && height == 0, "entry zero differs from missing ground");
    Expect(!sample(9, 0) && entry == -1, "a missed wheel probe clears its previous ID");
    tags.perFace = false;
    road.Build(&tags);
    Expect(sample(1, .9f) && entry == -1, "a rebuild without aligned tags clears prior IDs");
}

void CheckCoveredRoad()
{
    Fixture tunnel;
    tunnel.Quad(-4, 4, -40, 40, 0);
    tunnel.Quad(-2, 2, -29, 29, 7);
    auto reverseRoof = [&] {
        for (size_t t : {6u, 9u}) std::swap(tunnel.indices[t + 1], tunnel.indices[t + 2]);
    };
    reverseRoof();
    for (size_t i = 4; i < 8; ++i)
    {
        auto& v = tunnel.vertices[i];
        v.pattern = kPatternAtlas;
        v.pos.y += 1.5f * v.pos.x; // Steep across the road, level along it.
    }
    SurfaceData tags;
    tags.game = 2;
    tags.perFace = true;
    tags.trackTriangles = 4;
    tags.faceIds = {1, 1, 0, 0};
    tags.entries.resize(2);
    tags.entries[1].cls = SurfaceClass::Asphalt;
    tags.entries[1].flags = kSurfaceRoad | kSurfaceCovered;
    auto covered = [&](XMFLOAT3 p) { return tunnel.world.CoveredRoad(p); };
    auto rebuild = [&](const SurfaceData& data) {
        tunnel.Build(&data);
        return covered({0, 0, 0});
    };
    float y = 0;
    Expect(rebuild(tags) && !covered({3, 0, 0}), "a steep solid roof covers only the road under its footprint");
    Expect(!tunnel.world.SurfaceAbove(0, 0, 2, 12, y) && tunnel.world.SurfaceHeight(0, 0, 0, y) && y == 0 &&
           tunnel.world.GetStats().wallFaces == 2 && !tunnel.world.HasSurfaceEntries(),
           "lighting preserves walls, wheel support and the ordinary overhead query without tracing");
    TunnelLighting lights;
    auto position = [](float s) { return XMFLOAT3{0, 0, s - 40}; };
    lights.Build(80, position, covered);
    for (float direction : {-1.f, 1.f})
        Expect(lights.Inside({0, 0, 30}, {0, 0, direction}, 2, covered) &&
               !lights.Inside({0, 0, 32}, {0, 0, direction}, 2, covered),
               "the last end of a car clears the steep portal in either direction");

    // Both triangles reach the ground at one edge but stand 3 m over the line.
    const std::vector<XMFLOAT3> line = {{0, 0, -36}, {0, 0, 36}};
    for (size_t i = 4; i < 8; ++i) tunnel.vertices[i].pos.y -= 4;
    tunnel.Build(&tags, &line);
    Expect(tunnel.world.GetStats().passableFaces == 2 && tunnel.world.GetStats().wallFaces == 0 &&
           !tunnel.world.SurfaceAbove(0, 0, 2, 12, y) && covered({0, 0, 0}),
           "removing passable walls preserves the solid roof above the road");
    for (size_t i = 4; i < 8; ++i) tunnel.vertices[i].pos.y += 4;

    SurfaceData other = tags;
    other.game = 1;
    Expect(!rebuild(other), "rebuilding as S1 drops supplemental cover");
    other = tags;
    other.trackStart = 3;
    Expect(!rebuild(other), "face tags from another mesh range cannot light the road");
    other = tags;
    ++other.trackTriangles;
    Expect(!rebuild(other), "a mismatched face count disqualifies the cover flags");
    other = tags;
    other.faceIds.back() = 2;
    Expect(!rebuild(other), "an invalid face ID disqualifies the table");
    other = tags;
    other.faceIds = {0, 0, 0, 0};
    other.entries[0].flags = kSurfaceRoad | kSurfaceCovered;
    Expect(!rebuild(other), "cover flags on unclassified faces cannot light a road");
    other = tags;
    other.entries[1].cls = SurfaceClass::None;
    Expect(!rebuild(other), "a missing surface class cannot identify a covered road");
    other = tags;
    other.faceIds = {0, 0, 1, 1};
    other.entries[0] = other.entries[1];
    Expect(!rebuild(other), "reserved entry zero cannot identify a covered road");
    for (uint8_t flags : {kSurfaceRoad, kSurfaceCovered})
    {
        other = tags;
        other.entries[1].flags = flags;
        Expect(!rebuild(other), "the supporting face needs both road and cover flags");
    }
    reverseRoof();
    Expect(!rebuild(tags), "upward-facing steep scenery is not a roof");
    reverseRoof();
    tunnel.vertices[6].pattern |= 0x4000u;
    Expect(!rebuild(tags), "rebuilt vegetation cannot supply opaque cover");
    tunnel.vertices[6].pattern = kPatternAtlas;
    for (size_t i = 4; i < 8; ++i) tunnel.vertices[i].pattern = kPatternAtlasAlpha;
    Expect(!rebuild(tags), "cutout panels cannot extend a tunnel");
    for (size_t i = 4; i < 8; ++i)
    {
        tunnel.vertices[i].pattern = kPatternAtlas;
        tunnel.vertices[i].color = (kFlipbookAlpha << 24) | 0x10001u;
    }
    Expect(!rebuild(tags), "animated atlas faces cannot extend a tunnel");
    for (size_t i = 4; i < 8; ++i)
    {
        tunnel.vertices[i].color = 0xFFFFFFFFu;
        tunnel.vertices[i].pos.z *= .25f;
        tunnel.vertices[i].pos.y = 13;
    }
    Expect(rebuild(tags) && !tunnel.world.SurfaceAbove(0, 0, 2, 12, y), "a high opaque ceiling supplies local cover");
    lights.Build(80, position, covered);
    Expect(!lights.Inside({0, 0, 0}, {0, 0, 1}, 2, covered), "a short canopy alone cannot qualify as a tunnel");
    tunnel.Quad(-4, 4, -40, 40, 1);
    tags.trackTriangles += 2;
    tags.faceIds.insert(tags.faceIds.end(), {0, 0});
    Expect(rebuild(tags) && !covered({0, .9f, 0}), "the closer untagged deck masks the lower covered road");

    Fixture deck;
    deck.Quad(-4, 4, -4, 4, 12);
    deck.Build();
    XMFLOAT4X4 identity;
    XMStoreFloat4x4(&identity, XMMatrixIdentity());
    tunnel.world.Merge({{&deck.world, identity}});
    Expect(covered({0, 0, 0}) && !covered({0, 10, 0}) && !covered({0, -1, 0}),
           "merged geometry keeps the ordinary overhead interval (2, 12] and forgets prior cover");
    deck.world.Build({});
    Expect(!deck.world.CoveredRoad({0, 0, 0}), "an empty rebuild clears the old overhead deck");
}

void CheckLedge()
{
    Fixture shoulder;
    shoulder.Quad(-.5f, .5f, -2, 2, 0);
    for (Vertex& v : shoulder.vertices) std::swap(v.pos.x, v.pos.y); // vertical wall
    shoulder.Quad(-3, 3, -2, 2, 0);
    shoulder.Quad(-1.25f, -1.14f, -2, 2, .46f);
    shoulder.Quad(1.14f, 1.25f, -2, 2, .46f);
    shoulder.Quad(-3, 3, -2, 2, 3);
    shoulder.Build();
    const float rest[4] = {.4f, .4f, .4f, .4f};
    const float x[4] = {-1, 1, -1, 1}, z[4] = {2, 2, -2, -2};
    const XMFLOAT3 axle(1, 0, 0), up(0, 1, 0), rolling(0, 0, 1);
    auto contact = [&](XMFLOAT3 origin, float& need) {
        return VergeSupport(shoulder.world, origin, axle, up, rolling, -.2f, .2f, .4f, .6f, .4f, need);
    };
    float ordinary = .4f;
    Expect(!contact({0, 0, 0}, ordinary) && ordinary == .4f, "a vertical wall cannot carry a tyre");
    for (float side : {-1.0f, 1.0f})
    {
        float need = .5f;
        Expect(contact({side, 0, 0}, need) && std::fabs(need - .86f) < 1e-5f,
               "a loaded wheel clears a high ledge crossing its outer tread");
        float ledge[4];
        for (int i = 0; i < 4; ++i) ledge[i] = x[i] == side ? need : rest[i];
        float heave = .06f, pitch = 0.0f, roll = 0.0f;
        FitLedgeBody(ledge, rest, x, z, .2f, .08f, heave, pitch, roll);
        Expect(std::fabs(heave - .2f) < 1e-6f && std::fabs(roll - side * .18f) < 1e-6f && pitch == 0.0f,
               "share a high shoulder between body tilt and spring compression");
        for (int i = 0; i < 4; ++i)
            Expect(ledge[i] <= rest[i] + heave + x[i] * roll + .080001f, "the wheel clears the lip within its stop");
        need = .4f;
        Expect(!contact({side * .9f, 0, 0}, need) && need == .4f,
               "a lip outside the tread and a bridge overhead leave ordinary support unchanged");
    }
    const float twist[4] = {.7f, .4f, .4f, .7f};
    float heave = 0.0f, pitch = 0.0f, roll = 0.0f;
    FitLedgeBody(twist, rest, x, z, .2f, .08f, heave, pitch, roll);
    Expect(std::fabs(heave - .22f) < 1e-6f && pitch == 0.0f && roll == 0.0f,
           "opposite high corners stay within the bump stop on a twisted surface");

    const bool rearOnly[4] = {false, false, true, true};
    float plane[3];
    Expect(SuspensionPlane(twist, rest, x, z, rearOnly, plane) == 2 &&
               std::fabs(plane[0] - .15f) < 1e-6f && plane[1] == 0.0f && plane[2] == 0.0f,
           "missing corners preserve the mean height without inventing a tilt");
}

void CheckTreadFit()
{
    // A low seam under one edge falls between the samples at 0 and a
    // quarter radius. The sampled spring target stays put.
    constexpr float rest = .4f, droop = .11f;
    for (float side : {-1.0f, 1.0f})
    {
        Fixture seam;
        seam.Quad(-2, 2, -2, 2, 0);
        seam.Quad(side * .15f - .02f, side * .15f + .02f, .04f, .05f, .02f);
        const float support = Support(seam);
        const float expected = .02f + std::sqrt(rest * rest - .04f * .04f);
        float lift = 0.0f;
        const float free = FitTreadSupport(rest, support, rest + .03f, droop, .1f, lift);
        Expect(std::fabs(free - expected) < 1e-6f && lift == 0.0f,
               "an extended spring takes up the seam on either side");
        const float loaded = FitTreadSupport(rest, support, rest - .06f, droop, .1f, lift);
        Expect(std::fabs(loaded - expected) < 1e-6f && std::fabs(lift - (expected - rest)) < 1e-6f,
               "a loaded wheel lifts its arch by the same amount");
        const float high = FitTreadSupport(rest, rest + .2f, rest, droop, .1f, lift);
        Expect(std::fabs(high - (rest + .1f)) < 1e-6f && lift == .1f, "a high ledge still respects the lift limit");
        FitTreadSupport(rest, support, rest, droop, .1f, lift);
        Expect(lift == .1f, "the next lower corner does not cancel the lift");
    }
    float lift = 0.0f;
    Expect(FitTreadSupport(.3f, .32f, .5f, droop, .1f, lift) == .3f, "a hanging tyre retains full droop");
    Expect(FitTreadSupport(.43f, .41f, rest, droop, .1f, lift) == .43f, "never lower the sampled support");
    Expect(FitTreadSupport(rest, rest + .00005f, rest, droop, .1f, lift) == rest && lift == 0.0f,
           "ignore probe rounding");
}

void CheckBankedTurn()
{
    // At right angles to the old heading, the road rises along the wheelbase
    // instead of across the axles. The old tilt would load one diagonal.
    constexpr float stroke = .2f, reach = .22f;
    const float bank[4] = {.42f, .06f, -.06f, -.42f};
    const float level[4] = {};
    const float blend = SuspensionTravelBlend(bank, level, stroke, reach);
    Expect(std::fabs((bank[0] - bank[3]) * (1 - blend) - stroke) < 1e-6f, "a fast turn takes up excess diagonal travel");
    const float kerb[4] = {.19f, .03f, -.03f, -.19f};
    Expect(SuspensionTravelBlend(kerb, level, stroke, reach) == 0.0f, "allow normal droop within kerb reach");
    const float climb[4] = {.32f, .32f, .21f, .21f};
    Expect(SuspensionTravelBlend(climb, level, stroke, reach) == 0.0f, "a uniform rise needs only heave");
}

void CheckKnockOnBank()
{
    // A quarter turn without lateral motion puts the bank along the wheelbase.
    // The sprung body still has its previous roll when the first stop loads.
    constexpr float bank = .19f, radius = .35f, bump = .07f, droop = .11f;
    for (float slope : {-bank, bank})
    {
        Fixture road;
        road.Quad(-3, 3, -3, 3, 0, slope);
        road.Build();
        const float c = 1.0f / std::sqrt(1.0f + slope * slope), s = slope * c;
        float current[4], fitted[4];
        for (int i = 0; i < 4; ++i)
        {
            const float x = i % 2 ? .8f : -.8f, z = i < 2 ? 1.6f : -1.6f;
            float height = 0;
            Expect(road.world.TyreSupport({x, z * s, z * c}, {1, 0, 0}, {0, c, -s}, {0, s, c},
                                          -.15f, .15f, radius, height), "wheel supported after the knock");
            fitted[i] = height - radius;
            current[i] = fitted[i] + slope * z - bank * x;
        }
        const auto lift = [&] { return *std::max_element(current, current + 4) - bump; };
        Expect(lift() > ScreamerScene::kBodyCheckLimit, "the old tilt would lift the shell clear of the chassis");
        const float blend = SuspensionTravelBlend(current, fitted, bump + droop, bump + .12f);
        for (int i = 0; i < 4; ++i) current[i] += blend * (fitted[i] - current[i]);
        const float heave = lift();
        Expect(std::fabs(heave) <= ScreamerScene::kBodyCheckLimit, "body stays on the chassis after a yaw impulse");
        for (float offset : current)
            Expect(offset - heave >= -droop - 1e-6f, "no wheel hangs above the bank at full droop");
    }
}

void CheckBodyLean()
{
    Fixture mesh;
    mesh.Quad(-2, 2, -2, 2, 0);
    mesh.Quad(-1, 1, -1, 1, .2f);
    SurfaceData tags;
    tags.game = 2;
    tags.perFace = true;
    tags.trackTriangles = 2;
    const auto applies = [&](MeshRange road, MeshRange shell) {
        return s2lean::Applies(tags, road, shell, mesh.indices, mesh.vertices);
    };
    const MeshRange road{0, 6}, body{6, 6};
    Vertex& first = mesh.vertices[mesh.indices[body.indexStart]];
    first.pattern = kPatternAtlas;
    Expect(applies(road, body) && applies({0, 3}, body), "generated road, including a shortened draw");
    Expect(!applies({}, body) && !applies({12, 6}, body), "empty and replacement roads retain their pose");
    Expect(!applies(road, {}) && !applies(road, {8, 6}), "empty and incomplete shells cannot qualify");
    tags.game = 1;
    Expect(!applies(road, body), "other games keep the usual body lean");
    tags.game = 2;
    tags.perFace = false;
    Expect(!applies(road, body), "unmatched road tags do not establish eligibility");
    tags.perFace = true;
    first.pattern = kPatternPack | (1u << 25);
    Expect(!applies(road, body), "contributed bodies on the same road retain their pose");
    mesh.indices[body.indexStart] = uint32_t(mesh.vertices.size());
    Expect(!applies(road, body), "a missing shell vertex cannot qualify");

    Fixture floor;
    floor.Quad(-5, 5, -5, 5, 0);
    floor.Quad(-5, 5, -5, 5, 1);
    floor.Build();
    const XMMATRIX frame = XMMatrixIdentity();
    const auto pose = [](float angle) { return XMMatrixRotationX(angle); };
    const auto pitch = [&](float angle, XMFLOAT3 point) {
        return s2lean::Limit(angle, {point}, floor.world, frame, pose);
    };
    const auto height = [](XMFLOAT3 point, FXMMATRIX matrix) {
        return XMVectorGetY(XMVector3TransformCoord(XMLoadFloat3(&point), matrix));
    };
    for (float sign : {-1.0f, 1.0f})
    {
        const XMFLOAT3 low(0, .04f, sign * 2);
        const float request = sign * .05f;
        const XMMATRIX limited = pitch(request, low);
        const float lifted = height(low, limited);
        Expect(height(low, pose(request)) < 0 && lifted >= .005f && lifted < .006f,
               "only as much pitch as the lower shell permits");
        Expect(height(low, pitch(-request, low)) == height(low, pose(-request)),
               "pitch lifting the low end stays unchanged");
        Expect(height(low, pitch(request, {0, .3f, sign * 2})) == height(low, pose(request)),
               "safe shell below a bridge keeps its pitch");
        Expect(height(low, pitch(request, low)) == lifted, "repeated pose is deterministic");
        Expect(height(low, pitch(request, {0, -.2f, -sign * 2})) == height(low, pose(request)),
               "never deepen an existing overlap to reach neutral");
    }

    Fixture hill;
    hill.Quad(-5, 5, -5, 5, .03f, .15f);
    hill.Build();
    const XMMATRIX tilted = XMMatrixRotationX(-std::atan(.15f));
    const XMFLOAT3 nose(.4f, .12f, 2.0f);
    const XMMATRIX springs = XMMatrixTranslation(0, -.015f, 0);
    const auto rolled = [&](float angle) {
        return XMMatrixRotationZ(.015f) * XMMatrixRotationX(angle) * springs;
    };
    const auto gap = [&](FXMMATRIX local) {
        XMFLOAT3 q;
        XMStoreFloat3(&q, XMVector3TransformCoord(XMLoadFloat3(&nose), local * tilted));
        return q.y - .15f * q.z - .03f;
    };
    const XMMATRIX result = s2lean::Limit(.05f, {nose}, hill.world, tilted, rolled);
    Expect(gap(rolled(.05f)) < 0 && gap(result) >= .005f && gap(result) < .006f,
           "road offset measured about the inclined chassis with spring travel and roll");
    Expect(height(nose, s2lean::Limit(.05f, {}, hill.world, tilted, rolled)) == height(nose, rolled(.05f)),
           "no eligible points retain the original pose");
    Fixture distant;
    distant.Quad(-5, 5, -5, 5, .6f);
    distant.Build();
    Expect(height(nose, s2lean::Limit(.05f, {nose}, distant.world, frame, rolled)) == height(nose, rolled(.05f)),
           "a different road deck cannot limit acceleration pitch");
    const XMFLOAT3 front(0, .08f, 2), rear(0, -.01f, -2);
    const XMMATRIX mid = s2lean::Limit(.05f, {front, rear}, floor.world, frame, pose);
    Expect(height(rear, pose(0)) < 0 && height(front, pose(.05f)) < 0 &&
           height(front, mid) >= .005f && height(rear, mid) >= .005f,
           "both endpoints intersect but an intermediate pitch clears both ends");
    const auto combined = [](float t) {
        return XMMatrixRotationZ(.08f * t) * XMMatrixRotationX(.04f * t);
    };
    const XMFLOAT3 corner(-1, .06f, 1);
    const XMMATRIX fit = s2lean::Limit(1, {corner}, floor.world, frame, combined);
    const float roll = std::atan2(XMVectorGetX(fit.r[1]) * -1, XMVectorGetX(fit.r[0]));
    const float angle = std::atan2(-XMVectorGetY(fit.r[2]), XMVectorGetZ(fit.r[2]));
    Expect(height(corner, combined(1)) < 0 && height(corner, fit) >= .005f &&
           roll > 0 && roll < .08f && std::fabs(roll - 2 * angle) < 1e-5f,
           "adjust both acceleration angles in the same proportion");
    const XMMATRIX reverse = XMMatrixRotationY(XM_PI);
    const auto flipped = [&](float angle) { return reverse * pose(angle); };
    const XMMATRIX back = s2lean::Limit(-.05f, {front}, floor.world, frame, flipped);
    Expect(height(front, flipped(-.05f)) < 0 && height(front, back) >= .005f,
           "opposite facing is included when measuring the complete draw");
}

void CheckKerbPresentation()
{
    Fixture lip;
    lip.Quad(-2, 2, -2, 2, 0);
    lip.Quad(.23f, .24f, .01f, .03f, .07f);
    lip.Quad(-2, 2, -2, 2, 3);
    lip.Build();
    struct Corner
    {
        int tyre = 0, hub = 1;
        float radius = .42f, x0 = -.2f, x1 = .2f;
        std::vector<XMFLOAT3> tread = {{-.2f, -.4f, -.1f}, {.2f, -.4f, -.1f}, {.2f, -.4f, .1f},
                                       {-.2f, -.4f, -.1f}, {.2f, -.4f, .1f}, {-.2f, -.4f, .1f}};
    } corner;
    DrawItem draw[3]{};
    for (int i : {1, 2})
    {
        XMStoreFloat4x4(&draw[i].world, XMMatrixRotationX(i == 2 ? .4f : 0) * XMMatrixTranslation(0, .4f, 0));
        draw[i].wheelShift = {.08f, 0, 0};
    }
    const auto physical = draw[1].world;
    auto depth = [&](float range) {
        return lip.world.TreadOverlap(draw[1].DisplayWorld(), corner.tread, corner.x0, corner.x1, corner.radius,
                                      .001f, range);
    };
    Expect(depth(0) == 0 && std::fabs(depth(suspension::kKerbRise) - .069f) < 1e-5f,
           "only the kerb probe reaches the raised face between tread samples");
    wheelArch::Retract(draw, corner, true, lip.world);
    const float shift = draw[1].wheelShift.x;
    Expect(shift >= .029f && shift < .03f && depth(suspension::kKerbRise) == 0,
           "a narrow lip leaves the available flush displacement intact");
    Expect(shift == draw[2].wheelShift.x && shift == draw[1].prevWheelShift.x && shift == draw[2].prevWheelShift.x,
           "the hub follows the tread on a camera cut");
    Expect(std::memcmp(&physical, &draw[1].world, sizeof(physical)) == 0, "retraction keeps the steering pivot");
    draw[1].wheelShift = draw[2].wheelShift = {.02f, 0, 0};
    wheelArch::Retract(draw, corner, false, lip.world);
    Expect(draw[1].wheelShift.x == .02f && draw[2].prevWheelShift.x == shift, "a clear tread keeps its history");

    const float x[4] = {-1, 1, -1, 1}, z[4] = {2, 2, -2, -2};
    float h = 0, p = 0, r = 0;
    const float raised[4] = {0, 0, .12f, 0};
    Expect(suspension::KerbPlane(raised, x, z, h, p, r) && std::fabs(h - .02f) < 1e-6f &&
           std::fabs(p + .01f) < 1e-6f && r == 0, "pitch the shell about the unaffected axle");
    const float loaded[4] = {-.12f, -.12f, .12f, -.12f};
    Expect(suspension::KerbPlane(loaded, x, z, h, p, r) && std::fabs(r + .02f) < 1e-6f,
           "roll only enough to keep the opposite wheel at full droop");
    for (int i = 0; i < 4; ++i)
    {
        const float travel = loaded[i] - (h + p * z[i] + r * x[i]);
        Expect(travel >= -suspension::kDroop - 1e-6f && travel <= suspension::kBump + 1e-6f,
               "all four supported tyre heights fit the stroke");
    }
    const float twisted[4] = {-.12f, .12f, .12f, -.12f};
    Expect(!suspension::KerbPlane(twisted, x, z, h, p, r), "opposite high corners cannot force a wheel off the road");
    const float stagger[4] = {2, 1.5f, -2, -2};
    Expect(!suspension::KerbPlane(raised, x, stagger, h, p, r), "skip staggered wheel mounts");
}

void CheckSlidingVerge()
{
    Fixture shoulder;
    shoulder.Quad(-2, 2, -2, 2, 0);
    shoulder.Quad(.11f, .22f, -1, 1, .48f);
    shoulder.Build();
    float need = .4f;
    Expect(VergeSupport(shoulder.world, {0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1},
                        -.2f, .2f, .4f, .6f, .4f, need) && std::fabs(need - .88f) < 1e-5f,
           "outer tread rests on the raised edge beyond the ordinary probe");
    need = .412f;
    Expect(!VergeSupport(shoulder.world, {-1, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1},
                         -.2f, .2f, .4f, .6f, .4f, need) && need == .412f,
           "the extended probe preserves ordinary sampled heights");

    const float rest[4] = {.4f, .4f, .4f, .4f};
    const float x[4] = {-1, 1, -1, 1}, z[4] = {1, 1, -1, -1};
    float mounted[4] = {.4f, .86f, .4f, 1.06f}, target[3] = {.15f, .03f, .2f};
    LimitVergeTravel(mounted, rest, x, z, target, .2f, .1f);
    Expect(mounted[1] == .86f && std::fabs(mounted[3] - .87f) < 1e-6f, "a tilted mount retains the high tyre contact");
    Expect(std::fabs(target[0] - .1025f) < 1e-6f && target[1] == .03f && target[2] == .2f,
           "only the unsupported excess changes the mean height");
    float raised[4] = {.65f, .65f, .65f, .65f}, plane[3] = {.25f, 0, 0};
    LimitVergeTravel(raised, rest, x, z, plane, .2f, .1f);
    Expect(plane[0] == .2f && raised[0] == .65f, "a kerb loads the springs without raising the target past full travel");
    const float lag[4] = {.34f, .26f, .26f, .18f};
    const float aligned[4] = {.26f, .26f, .26f, .26f};
    Expect(std::fabs(VergeTiltBlend(lag, aligned, .30f) - .5f) < 1e-5f,
           "take up a single loaded corner even when all offsets span less than a stroke");
    Expect(VergeTiltBlend(aligned, lag, .30f) == 0.0f, "do not tilt a supported chassis");

    Expect(std::fabs(VergeHeaveMove(.31f, .22f, 0.0f, -.11f) + .09f) < 1e-6f,
           "take up unused compression as the chassis drops below the sprung body");
    Expect(VergeHeaveMove(.31f, .22f, 0.0f, -.04f) == -.04f,
           "a loaded corner stops further compression before the tyre sinks");
    Expect(VergeHeaveMove(.16f, .22f, -.02f, -.08f) == -.02f,
           "ordinary extension within the stroke stays unchanged");
    Expect(VergeHeaveMove(.19f, .22f, .07f, .07f) == .07f,
           "a bump stop still lifts the body when the tyre needs support");

    // The loaded side is high enough to lift the unloaded wheels off the bank.
    // Following part of the bank lets the compressed tyres stay supported.
    const float banked[4] = {.4f, .84f, .4f, .84f};
    float heave = .34f, pitch = 0.0f, roll = 0.0f;
    FitBankedBody(banked, rest, x, z, 0.0f, .22f, .22f, .10f, heave, pitch, roll);
    Expect(std::fabs(heave - .22f) < 1e-6f && std::fabs(roll - .12f) < 1e-6f && pitch == 0.0f,
           "take up only the necessary bank angle before lifting the whole car");
    const float diagonal[4] = {.89f, .4f, .4f, .89f};
    heave = .39f;
    roll = 0.0f;
    FitBankedBody(diagonal, rest, x, z, 0.0f, 0.0f, .22f, .10f, heave, pitch, roll);
    Expect(std::fabs(heave - .39f) < 1e-6f, "a twisted road still supports the two high corners");
    float sampled[4] = {.89f, .4f, .4f, .89f};
    FitRivalTravel(sampled, rest, x, z, .22f, .10f, heave, pitch, roll);
    Expect(std::fabs(heave - .22f) < 1e-6f && sampled[1] == .4f && sampled[2] == .4f,
           "rival: bound opposing unreachable probes and keep unloaded corners");
    for (int i = 0; i < 4; ++i)
        Expect(sampled[i] - rest[i] - heave - pitch * z[i] - roll * x[i] <= .100001f,
               "rival: the final plane respects the stop at each corner");
    float slope[4] = {.4f, .84f, .4f, .84f};
    heave = .34f;
    FitRivalTravel(slope, rest, x, z, .22f, .10f, heave, pitch, roll);
    Expect(slope[1] == .84f && slope[3] == .84f && std::fabs(roll - .12f) < 1e-6f,
           "rival: a bank is followed without cutting reachable tyre heights");
    roll = 0.0f;
    heave = .14f;
    FitBankedBody(rest, rest, x, z, .03f, .06f, .22f, .10f, heave, pitch, roll);
    Expect(heave == .14f && roll == 0.0f && pitch == 0.0f, "ordinary body motion follows its springs");

    // After crossing a bank sideways two mounts require compression and the other
    // two extension. Heave can redistribute the travel only once its span fits.
    constexpr float stroke = .2f, reach = .22f;
    const float current[4] = {.32f, -.18f, .32f, -.18f};
    const float flat[4] = {.07f, .07f, .07f, .07f};
    const float blend = SuspensionTravelBlend(current, flat, stroke, reach);
    const float left = current[0] + blend * (flat[0] - current[0]);
    const float right = current[1] + blend * (flat[1] - current[1]);
    Expect(std::fabs(left - right - stroke) < 1e-6f, "use the available stroke before tilting further");
    const float mild[4] = {.12f, -.03f, .10f, -.01f};
    Expect(SuspensionTravelBlend(mild, flat, stroke, reach) == 0.0f, "ordinary spring movement is unchanged");

    // A twisted road can exceed the stroke even with the best available tilt.
    const float twisted[4] = {.25f, -.05f, -.05f, .25f};
    Expect(SuspensionTravelBlend(current, twisted, stroke, reach) == 1.0f, "stop at the fitted plane on a twisted road");
    Expect(SuspensionTravelBlend(twisted, twisted, stroke, reach) == 0.0f, "no tilt if travel would not improve");
}

void CheckDrivenTravel()
{
    constexpr float rest = .38f, high = rest + suspension::kBump + suspension::kKerbRise;
    Expect(suspension::DrivenWheelSupport(2.0f, rest, false) == high, "a wall top is out of reach");
    Expect(suspension::DrivenWheelSupport(-1.0f, rest, false) == rest - suspension::kDroop,
           "droop stops the wheel from pulling an airborne body down to the road");
    Expect(suspension::DrivenWheelSupport(.41f, rest, false) == .41f, "normal road support is unchanged");
    Expect(suspension::DrivenWheelSupport(.41f, rest, true) == rest, "a thrown car carries its wheels");
}

void CheckCrest()
{
    constexpr float stroke = suspension::kBump + suspension::kDroop;
    const float x[4] = {-1, 1, -1, 1}, z[4] = {1, 1, -1, -1};
    const float rest[4] = {.32f, .32f, .32f, .32f};
    float flat[4] = {.32f, .32f, .32f, .32f};
    for (float direction : {-1.0f, 1.0f})
    {
        float pitch = direction * .43f, roll = 0, heave = .43f - suspension::kBump;
        FitCrestTravel(flat, rest, x, z, stroke, heave, pitch, roll);
        Expect(heave < stroke && pitch * direction > 0 && roll == 0, "retain spring lag at a crest");
        for (int i = 0; i < 4; ++i)
        {
            const float travel = flat[i] - rest[i] - heave - pitch * z[i] - roll * x[i];
            Expect(flat[i] == rest[i] && travel >= -suspension::kDroop - 1e-5f &&
                   travel <= suspension::kBump + 1e-5f, "all tyres stay on a reachable grade");
        }
    }
    const float staggered[4] = {1, .97f, -.94f, -.95f};
    float heave = .38f, pitch = .45f, roll = .015f;
    FitCrestTravel(flat, rest, x, staggered, stroke, heave, pitch, roll);
    for (int i = 0; i < 4; ++i)
    {
        const float mount = rest[i] + heave + pitch * staggered[i] + roll * x[i];
        Expect(flat[i] >= mount - suspension::kDroop && flat[i] <= mount + suspension::kBump,
               "staggered wheel centres stay supported on the same road");
    }
    heave = .14f;
    pitch = .03f;
    roll = -.02f;
    FitCrestTravel(flat, rest, x, z, stroke, heave, pitch, roll);
    Expect(heave == .14f && pitch == .03f && roll == -.02f, "ordinary body movement stays free");

    float diagonal[4] = {.72f, .19f, .19f, .72f};
    heave = .32f;
    pitch = roll = 0;
    FitCrestTravel(diagonal, rest, x, z, stroke, heave, pitch, roll);
    Expect(heave <= stroke + 1e-5f && diagonal[1] == .19f && diagonal[2] == .19f,
           "a twisted bank limits only the unreachable diagonal");
}
}

int main()
{
    CheckWheelSurfaceEntries();
    CheckCoveredRoad();
    CheckPlayerVerge();
    CheckChangingVerge();
    CheckWheelArch();
    CheckFrontPresentation();
    CheckRoadPresentation();
    Fixture flat;
    flat.Quad(-2, 2, -2, 2, 0);
    Expect(std::fabs(Support(flat) - .4f) < 1e-5f, "flat road: tyre radius");

    Fixture slope;
    slope.Quad(-2, 2, -2, 2, 0, .3f);
    Expect(std::fabs(Support(slope) - .4f * std::sqrt(1.09f)) < 1e-5f, "incline: analytic circular contact");

    Fixture kerb;
    kerb.Quad(-2, 2, -2, 2, 0);
    kerb.Quad(-.3f, .3f, .11f, .12f, .2f);
    Expect(std::fabs(Support(kerb) - (.2f + std::sqrt(.16f - .11f * .11f))) < 1e-5f,
           "narrow kerb between the old seven longitudinal samples");

    Fixture bank;
    bank.Quad(-2, 2, -2, 2, 0);
    const float s = std::sin(.35f), c = std::cos(.35f);
    for (Vertex& v : bank.vertices)
    {
        const float x = v.pos.x;
        v.pos.x = c * x;
        v.pos.y = s * x;
    }
    Expect(std::fabs(Support(bank, {-s, c, 0}, {c, s, 0}) - .4f) < 1e-5f,
           "banked road: support uses the chassis frame, not world vertical");

    Fixture bridge;
    bridge.Quad(-2, 2, -2, 2, 5);
    bridge.Build();
    float height = 0;
    Expect(!bridge.world.TyreSupport({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}, -.2f, .2f, .4f, height),
           "overhead bridge is not a contact under the wheel");
    Expect(!flat.world.TyreSupport({0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, 1}, -.2f, .2f, 0, height),
           "invalid radius rejected");
    CheckFordSupport();
    CheckLedge();
    CheckTreadFit();
    CheckBankedTurn();
    CheckKnockOnBank();
    CheckBodyLean();
    CheckKerbPresentation();
    CheckSlidingVerge();
    CheckDrivenTravel();
    CheckCrest();
    std::puts("PASS: tyre support, banked turns and sliding verges (no game assets or GPU)");
    return 0;
}
