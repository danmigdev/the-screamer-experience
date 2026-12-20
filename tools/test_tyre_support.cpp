#include "CollisionWorld.h"
#include "ScreamerScene.h"
#include "TyreSupport.h"
#include "WheelArch.h"

#include <cmath>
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

    void Build()
    {
        CollisionWorld::BuildInput input;
        input.vertices = &vertices;
        input.indices = &indices;
        input.range = {0, static_cast<uint32_t>(indices.size())};
        input.keepNear.push_back({0, 0, 0});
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
}

int main()
{
    CheckWheelArch();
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
    CheckLedge();
    CheckTreadFit();
    CheckBankedTurn();
    CheckKnockOnBank();
    CheckSlidingVerge();
    std::puts("PASS: tyre support, banked turns and sliding verges (no game assets or GPU)");
    return 0;
}
