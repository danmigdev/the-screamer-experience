// Synthetic parts and fixed-step bodies. No game files or renderer.
#include "Damage.h"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace
{
using namespace DirectX;
constexpr float tick = 1.0f / 120.0f;
constexpr XMFLOAT3 centre{1, 0.85f, 0};
using DebrisDraws = std::array<DrawItem, CarDamage::kDebrisSlots + CarDamage::kChipSlots>;

bool Near(float a, float b) { return std::fabs(a - b) < 0.0001f; }

XMFLOAT3 World(XMFLOAT3 p, const DrawItem& draw)
{
    XMFLOAT3 result;
    XMStoreFloat3(&result, XMVector3TransformCoord(XMLoadFloat3(&p), XMLoadFloat4x4(&draw.world)));
    return result;
}

ContactEvent Hit(uint32_t car = 0, float x = 1, float z = 0, float speed = 30)
{
    ContactEvent e;
    e.carA = car;
    e.position = {x, centre.y, z};
    e.normal = {x > 0 ? -1.0f : 1.0f, 0, 0};
    e.type = 1;
    e.relSpeed = speed;
    return e;
}

struct Fixture
{
    CarDamage damage;
    std::vector<DamageCarPose> poses;
    std::vector<XMFLOAT3> reaction;
    DebrisDraws draws{};
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    double time = 0;

    explicit Fixture(size_t count = 1, bool hubs = false, float panel = 0.45f, float rimHalf = 0) : poses(count)
    {
        std::vector<DamageModelDesc> desc(1);
        auto face = [&](float x, float y, float z, float h, float w, uint32_t pattern) {
            uint32_t base = uint32_t(vertices.size());
            for (float dy : {-h, h})
                for (float dz : {-w, w})
                {
                    Vertex v{};
                    v.pattern = pattern;
                    v.pos = {x, y + dy, z + dz};
                    v.normal = {1, 0, 0};
                    vertices.push_back(v);
                }
            for (uint32_t i : {0, 2, 1, 1, 2, 3}) indices.push_back(base + i);
        };
        // A broad skin, a mirror on each side and a protected underlying liner.
        for (float side : {1.0f, -1.0f})
        {
            face(side, centre.y, 0, panel, panel, 0);
            face(side * 1.1f, 1, -1.4f, 0.10f, 0.14f, (6u << kSurfaceTagShift) | kPatternMirror);
            face(side * 0.95f, centre.y, 0, 0.45f, 0.45f, kCarMatteSurfaceTag << kSurfaceTagShift);
        }
        desc[0].body = {0, uint32_t(indices.size())};
        if (hubs)
        {
            const uint32_t first = uint32_t(indices.size());
            if (rimHalf == 0) face(0, 0, 0, 0.2f, 0.2f, 0);
            else
                for (float x : {-rimHalf, rimHalf})
                {
                    // Opposite faces with four points on the same circle.
                    const size_t j = vertices.size();
                    face(x, 0, 0, 0.2f, 0.2f, 0);
                    vertices[j].pos = {x, -0.2f, 0};
                    vertices[j + 1].pos = {x, 0, 0.2f};
                    vertices[j + 2].pos = {x, 0, -0.2f};
                    vertices[j + 3].pos = {x, 0.2f, 0};
                }
            desc[0].wheels.push_back({{first, uint32_t(indices.size()) - first}, centre, true});
        }
        damage.SetDestruction(true);
        damage.Prepare(vertices, indices, desc, {}, 0, 0);
        damage.SetCars(count);
        for (size_t i = 0; i < count; ++i)
        {
            auto& p = poses[i];
            XMStoreFloat4x4(&p.body, XMMatrixTranslation(0, 0, float(i) * 5));
            p.halfWidth = 1;
            p.halfLength = 1.5f;
        }
    }

    void Step(const std::vector<ContactEvent>& hits = {}, float radius = 0, float dt = tick)
    {
        time += dt;
        damage.StepDestruction(hits, poses, time, dt, radius, 0, reaction);
        damage.FillDebris(draws.data());
    }

    // Measure the actual indexed piece as drawn, including its spin.
    float RightEdge(size_t slot) const
    {
        const auto& d = draws.at(slot);
        assert(d.mesh.indexCount);
        float right = -1e6f;
        for (size_t j = 0; j < d.mesh.indexCount; ++j)
        {
            const auto& v = vertices.at(indices.at(d.mesh.indexStart + j));
            right = std::max(right, World(v.pos, d).x);
        }
        return right;
    }

    void LaunchHub()
    {
        auto& hub = poses[0].hubs[0];
        hub.valid = true;
        hub.rate = 35;
        XMStoreFloat4x4(&hub.world, XMMatrixTranslation(1.25f, centre.y, 0));
        poses[0].velocity.x = 120;
        Step({Hit()});
        assert(damage.HubDetached(0, 0) && damage.DebrisCount() == 1);
        assert(Near(RightEdge(0), 1.25f));
        poses[0].velocity = {};
    }
};

void CheckRelease()
{
    Fixture f;
    f.poses[0].velocity = {10, 0, 0};
    f.poses[0].angularVelocity = {0, 2, 0};
    f.Step({Hit(), Hit()});
    assert(f.damage.DebrisCount() == 1 && f.damage.Stats().panelsTorn == 1);
    const auto& first = f.draws[0];
    assert(first.mesh.indexCount > 6);
    const auto start = World(centre, first);
    assert(Near(start.x, centre.x) && Near(start.y, centre.y) && Near(start.z, centre.z));
    assert(std::memcmp(&first.prevWorld, &first.world, sizeof(first.world)) == 0);
    size_t torn = 0, kept = 0;
    for (const auto& v : f.damage.Deformations().vertices)
        if ((v.damage >> 24) & CarDamage::kFlagTorn) ++torn;
        else ++kept;
    assert(torn > 0 && kept > torn);
    const auto before = first.world;
    f.Step({Hit(0, -1)}, 0, 0);
    assert(f.damage.DebrisCount() == 1 && std::memcmp(&before, &first.world, sizeof(before)) == 0);
    f.Step();
    const auto p = World(centre, first);
    assert(Near(p.x, centre.x + (10 + 5.5f) * tick));
    assert(Near(p.z, centre.z - 2 * tick)); // angular motion at x=1
    assert(Near(p.y, centre.y + (3.5f - 9.81f * tick) * tick));
    assert(std::fabs(first.world._13) > 0.01f);
    f.Step({Hit()});
    assert(f.damage.DebrisCount() == 1);
    f.damage.RepairAll();
    assert(f.damage.DebrisCount() == 0 && f.damage.DeformIndex(0) == CarDamage::kNone);
    f.damage.SetDestruction(false);
    f.Step({Hit()});
    assert(f.damage.DebrisCount() == 0);
    f.damage.Apply({Hit()}, f.poses, f.time);
    f.damage.Update(f.time, f.poses);
    // The original visual effect selects both nearby polygons, including
    // the liner. Only the new rules keep the physical backing in place.
    assert(f.damage.DebrisCount() == 2);
}

void CheckSweep()
{
    Fixture trapped(2);
    XMStoreFloat4x4(&trapped.poses[1].body, XMMatrixTranslation(1.9f, 0, 0));
    trapped.Step({Hit()});
    assert(trapped.damage.DebrisCount() == 0 && trapped.damage.Stats().panelsTorn == 0);

    Fixture f(2);
    f.poses[0].velocity = {108, 0, 0};
    auto& other = f.poses[1];
    other.halfWidth = 0.15f;
    other.velocity = {-8, 0, 0};
    XMStoreFloat4x4(&other.body, XMMatrixTranslation(1.5f, 0, 0));
    f.Step({Hit()});
    f.Step();
    assert(f.reaction[1].x > 0 && f.reaction[0].x == 0);
    assert(World(centre, f.draws[0]).x < 1.35f);
    f.Step();
    assert(f.reaction[1].x == 0);
    assert(f.damage.DeformIndex(1) == CarDamage::kNone);
}

void CheckLightParts()
{
    Fixture f(2);
    XMStoreFloat4x4(&f.poses[1].body, XMMatrixTranslation(2.4f, 0, 0));
    f.Step({Hit(0, 1, -1.4f, 10)});
    assert(f.damage.DebrisCount() == 1);
    f.Step({Hit(0, -1, -1.4f, 10)});
    assert(f.damage.DebrisCount() == 2);
    for (int i = 0; i < 1800; ++i)
    {
        f.Step();
        assert(f.reaction[1].x == 0);
    }
    assert(f.damage.DebrisCount() == 0);

    Fixture hubs(1, true);
    auto& hub = hubs.poses[0].hubs[0];
    hub.valid = true;
    hub.rate = 7;
    XMStoreFloat4x4(&hub.world, XMMatrixRotationX(0.7f) * XMMatrixTranslation(1.3f, 0.53f, -0.3f));
    hubs.Step({Hit()});
    assert(hubs.damage.HubDetached(0, 0) && hubs.damage.DebrisCount() == 2);
    const auto& part = hubs.draws[0].world;
    for (int r = 0; r < 4; ++r)
        for (int c = 0; c < 4; ++c) assert(Near(part.m[r][c], hub.world.m[r][c]));
    hubs.Step();
    assert(!Near(part._22, hub.world._22));
}

void ThinTarget(Fixture& f)
{
    auto& target = f.poses[1];
    target.halfWidth = 0.06f;
    XMStoreFloat4x4(&target.body, XMMatrixTranslation(2, 0, 0));
}

void CheckFastHub()
{
    // A small backing below tear size isolates the spinning wheel disc.
    Fixture freeFlight(1, true, 0.1f);
    freeFlight.LaunchHub();
    const float start = freeFlight.draws[0].world._41;
    freeFlight.Step();
    const float incoming = (freeFlight.draws[0].world._41 - start) / tick;
    assert(freeFlight.draws[0].world._41 > 2.06f);
    Fixture f(2, true, 0.1f);
    ThinTarget(f);
    f.LaunchHub();
    f.Step();
    // Free travel is over a metre. Even the far face would be cleared
    // in this tick. The entire draw must remain on the entry side.
    assert(f.RightEdge(0) <= 1.941f);
    assert(f.reaction[1].x > 0 && f.reaction[0].x == 0);
    const float transfer = f.reaction[1].x * f.poses[1].mass;
    const float impact = f.draws[0].world._41;
    f.Step();
    assert(f.draws[0].world._41 < impact && f.reaction[1].x == 0);
    const float outgoing = (f.draws[0].world._41 - impact) / tick;
    assert(std::fabs(transfer - 4.0f*(incoming - outgoing)) < 0.01f);
    assert(f.damage.Stats().carContacts == 1 && f.damage.Stats().hubContacts == 1);
}

void CheckRim(float speed, float bank, bool airborne)
{
    constexpr float radius = 0.2f, half = 0.01f;
    Fixture f(1, true, 0.1f, half);
    auto& hub = f.poses[0].hubs[0];
    hub.valid = true;
    hub.rate = speed / radius;
    XMStoreFloat4x4(&hub.world, XMMatrixTranslation(centre.x, centre.y, centre.z));
    // A centred blow gives no angular impulse. Cancel the kick so the
    // disc starts on edge, rolling without slip or perfectly balanced.
    f.poses[0].velocity = {-5.5f, -3, speed};
    DebrisSurface plane;
    plane.point = {centre.x, centre.y - radius, 0};
    plane.normal = {std::sin(bank), std::cos(bank), 0};
    DebrisWorld road;
    road.context = &plane;
    road.road = [](const void* ctx, XMFLOAT3, float, DebrisSurface& result) {
        result = *static_cast<const DebrisSurface*>(ctx);
        return true;
    };
    if (!airborne) f.damage.SetDebrisWorld(road);
    f.Step({Hit()});
    assert(f.damage.HubDetached(0, 0) && f.damage.DebrisCount() == 1);
    f.poses[0].finished = true;
    const auto& m = f.draws[0].world;
    if (airborne)
    {
        for (int i = 0; i < 36; ++i) f.Step();
        assert(m._42 > radius && m._42 < centre.y && Near(m._11, 1));
        return;
    }
    if (speed > 4)
    {
        for (int i = 0; i < 18; ++i)
        {
            f.Step();
            assert(std::fabs(m._12) < 0.2f && std::fabs(m._42 - centre.y) < 0.02f);
        }
        const auto& prev = f.draws[0].prevWorld;
        const float turn = m._21 * prev._21 + m._22 * prev._22 + m._23 * prev._23;
        assert(m._43 > 0.6f && turn < 0.998f);
        return;
    }
    for (int i = 0; i < 600; ++i) f.Step();
    assert(f.draws[0].mesh.indexCount);
    const auto& n = plane.normal;
    assert(std::fabs(m._11 * n.x + m._12 * n.y) > 0.999f);
    const float height = (m._41 - plane.point.x) * n.x + (m._42 - plane.point.y) * n.y;
    assert(std::fabs(height - half) < 0.005f);
}

// Decode the shader inputs independently of the CPU packer. The impact
// point is inset from the pane's edges and quantized in its rest plane.
void CheckAnchor(uint32_t damage, size_t pane, XMFLOAT3 centrePoint, float strikeU)
{
    const int dark = (damage >> 16) & 255, scuff = damage & 255;
    assert(dark >= 1 && dark <= 124 && size_t((dark - 1) / 31) == pane);
    const float u = ((scuff & 127) - 64) / 20.0f;
    const float v = (2 * ((dark - 1) % 31) + (scuff >> 7) - 24) / 16.0f;
    const float midU = pane < 2 ? centrePoint.z : centrePoint.x;
    const float midV = pane < 2 ? centrePoint.y :
        (centrePoint.y + (pane == 2 ? centrePoint.z : -centrePoint.z)) * 0.70710678f;
    const float halfHeight = pane < 2 ? 0.25f : 0.25f * 0.70710678f;
    assert((u - midU) * strikeU > 0 && std::fabs(u - midU) <= 0.38f + 0.025f);
    assert(std::fabs(v - midV) <= halfHeight + 0.03125f);
}

void CheckGlass(bool destruction, bool painted = false)
{
    // Two opaque lenses under separate lit overlays, plus four reflective
    // panes. Keep the impact zone of each face clear of all the others.
    struct Face { XMFLOAT3 point, normal; };
    constexpr Face faces[] = {
        {{0, 0.6f, -3.4f}, {0, 0, -1}}, {{0, 0.6f, 3.4f}, {0, 0, 1}},
        {{-1.2f, 1, 0}, {-1, 0, 0}}, {{1.2f, 1, 0}, {1, 0, 0}},
        {{0, 1, -1.6f}, {0, 0, -1}}, {{0, 1, 1.6f}, {0, 0, 1}},
    };
    constexpr size_t lenses = 2;
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    auto add = [&](size_t first, size_t end, float w, float h, uint32_t pattern) {
        const auto start = uint32_t(indices.size());
        for (size_t i = first; i < end; ++i)
        {
            const auto base = uint32_t(vertices.size());
            const auto& p = faces[i].point;
            const auto& n = faces[i].normal;
            for (float dy : {-h, h})
                for (float du : {-w, w})
                {
                    Vertex v{};
                    v.pos = {p.x + n.z * du, p.y + dy, p.z - n.x * du};
                    v.normal = n;
                    v.pattern = pattern;
                    vertices.push_back(v);
                }
            for (uint32_t j : {0, 1, 2, 1, 3, 2}) indices.push_back(base + j);
        }
        return MeshRange{start, uint32_t(indices.size()) - start};
    };
    std::vector<DamageModelDesc> desc(1);
    auto lensPair = [&]() { return add(0, lenses, 0.12f, 0.10f, kPatternFlat); };
    desc[0].body = lensPair();
    desc[0].glass = add(lenses, std::size(faces), 0.38f, 0.25f, kPatternFlat | 0x8000u);
    if (painted)
    {
        desc[0].lenses = {{faces[0].point, 0.13f, false}, {faces[1].point, 0.13f, true}};
        desc[0].lamps = add(1, 2, 0.12f, 0.10f, kPatternFlat);
    }
    else desc[0].lamps = lensPair();
    CarDamage damage;
    damage.SetDestruction(destruction);
    damage.Prepare(vertices, indices, desc, {}, 0, 0);
    damage.SetCars(1);
    assert(damage.ModelStats(0).lampUnits == lenses && damage.ModelStats(0).glassVertices > 0);
    std::vector<DamageCarPose> poses(1);
    XMStoreFloat4x4(&poses[0].body, XMMatrixIdentity());
    std::vector<XMFLOAT3> reaction;
    DebrisDraws draws{};
    assert(damage.DebrisSlots() == (destruction ? draws.size() : CarDamage::kDebrisSlots));
    const auto& set = damage.Deformations();
    const auto pristine = set.vertices;
    double time = 0;
    auto strike = [&](const Face& face, float speed) {
        auto e = Hit();
        e.position = face.point;
        e.normal = {-face.normal.x, 0, -face.normal.z};
        e.relSpeed = speed;
        time += tick;
        if (destruction) damage.StepDestruction({e}, poses, time, tick, 0, 0, reaction);
        else
        {
            damage.Apply({e}, poses, time);
            damage.Update(time, poses);
        }
        damage.FillDebris(draws.data());
    };
    // Repeat the same hit after repair for identical chip trajectories.
    // Then break the opposite side of each repaired pane first.
    std::array<XMFLOAT4X4, std::size(faces)> first{};
    for (size_t trial = 0; trial < 3 * std::size(faces); ++trial)
    {
        const size_t i = trial % std::size(faces);
        const auto& face = faces[i];
        const bool lens = i < lenses;
        const bool reversed = trial >= 2 * std::size(faces);
        if (reversed && (lens || !destruction)) continue;
        const float strikeU = reversed ? -0.19f : 0.19f;
        auto offset = [&](float du) {
            Face target = face;
            if (destruction && !lens)
            {
                if (face.normal.x != 0) target.point.z += du;
                else target.point.x += du;
            }
            return target;
        };
        const auto before = damage.Stats().chipsOff;
        strike(face, 1);
        assert(damage.Stats().chipsOff == before);
        for (const auto& v : set.vertices) assert((v.damage & 0x00ffff00u) == 0);
        strike(offset(strikeU), 30);
        const auto chips = damage.Stats().chipsOff - before;
        assert(destruction ? chips > 0 : chips == 0);
        size_t visible = 0;
        for (size_t j = 0; j < draws.size(); ++j)
        {
            if (!draws[j].mesh.indexCount) continue;
            assert(j >= CarDamage::kDebrisSlots);
            const auto p = World({}, draws[j]);
            assert(std::fabs(p.x - face.point.x) < 0.5f && std::fabs(p.z - face.point.z) < 0.5f);
            ++visible;
        }
        assert(visible == chips);
        // Inspect the struck pane or opaque lens separately from its
        // emissive overlay, which should disappear when the lamp breaks.
        bool surface = false, hidden = false;
        uint32_t anchor = 0;
        size_t anchorVertex = 0;
        for (size_t j = 0; j < set.vertices.size(); ++j)
        {
            const auto& p = pristine[j].pos;
            if (std::fabs(p.x - face.point.x) > 0.4f || std::fabs(p.z - face.point.z) > 0.4f) continue;
            const uint32_t d = set.vertices[j].damage, flags = d >> 24;
            if (flags & CarDamage::kFlagHidden)
            {
                hidden = true;
                continue;
            }
            assert(bool(flags & CarDamage::kFlagGlass) == !lens);
            assert(((d >> 8) & 255) > 0);
            if (destruction && !lens)
            {
                CheckAnchor(d, i - lenses, face.point, strikeU);
                const auto packed = d & 0x00ff00ffu; // crack strength can still change
                assert(!anchor || packed == anchor);
                anchor = packed;
                anchorVertex = j;
            }
            else assert(((d >> 16) & 255) == (lens ? (destruction ? 191u : 255u) : 0u));
            surface = true;
        }
        assert(surface && hidden == (lens && (!painted || i == 1)));
        for (size_t u = 0; u < lenses; ++u) assert(damage.LensBroken(0, u) == (destruction && i == u));
        strike(offset(-strikeU), 30);
        assert(damage.Stats().chipsOff == before + chips); // the same glass cannot break twice
        if (anchor) assert((set.vertices[anchorVertex].damage & 0x00ff00ffu) == anchor);
        if (destruction && !reversed)
        {
            const auto& m = draws[CarDamage::kDebrisSlots].world;
            if (trial < std::size(faces)) first[i] = m;
            else assert(std::memcmp(&first[i], &m, sizeof(m)) == 0);
        }
        damage.RepairAll();
        for (size_t u = 0; u < lenses; ++u) assert(!damage.LensBroken(0, u));
        damage.FillDebris(draws.data());
        for (const auto& draw : draws) assert(draw.mesh.indexCount == 0);
        for (size_t j = 0; j < set.vertices.size(); ++j)
            assert(set.vertices[j].damage == pristine[j].damage);
    }
}

void CheckCosmetic(bool mirror)
{
    // The small panel has enough area to tear, but no chassis reaction.
    Fixture f(2, false, 0.20f);
    ThinTarget(f);
    f.poses[0].velocity.x = 140;
    f.Step({mirror ? Hit(0, 1, -1.4f, 10) : Hit()});
    assert(f.damage.DebrisCount() == 1);
    const XMFLOAT3 pivot = mirror ? XMFLOAT3{1.1f, 1, -1.4f} : centre;
    assert(Near(f.RightEdge(0), pivot.x));
    f.poses[0].velocity = {};
    f.Step();
    assert(f.RightEdge(0) <= 1.941f);
    for (const auto& dv : f.reaction) assert(dv.x == 0 && dv.y == 0 && dv.z == 0);
    const float impact = World(pivot, f.draws[0]).x;
    f.Step();
    assert(World(pivot, f.draws[0]).x < impact);
    assert(f.damage.Stats().carContacts == 1 && f.damage.Stats().hubContacts == 0);
}

void CheckOpposingPanels()
{
    Fixture f(2);
    XMStoreFloat4x4(&f.poses[1].body, XMMatrixRotationY(XM_PI)*XMMatrixTranslation(3.5f, 0, 0));
    f.poses[0].velocity.x = 110;
    f.poses[1].velocity.x = -110;
    auto other = Hit(1, 2.5f);
    other.normal.x = 1;
    f.Step({Hit(), other});
    assert(f.damage.DebrisCount() == 2);
    assert(Near(World(centre, f.draws[0]).x, 1) && Near(World(centre, f.draws[1]).x, 2.5f));
    // Remove both cars from the contest. Only the two flying skins can
    // reverse each other's motion before their centres trade places.
    for (auto& car : f.poses) car.finished = true;
    f.Step();
    const float left = World(centre, f.draws[0]).x, right = World(centre, f.draws[1]).x;
    assert(left <= right && Near(left+right, 3.5f));
    f.Step();
    const float a = World(centre, f.draws[0]).x, b = World(centre, f.draws[1]).x;
    assert(a < left && b > right && Near(a+b, 3.5f));
    assert(f.damage.Stats().partContacts == 1);
    assert(f.reaction[0].x == 0 && f.reaction[1].x == 0);
}

void CheckReturn()
{
    Fixture f(1, true, 0.1f);
    f.LaunchHub();
    bool clear = false, returned = false;
    for (int i = 0; i < 40; ++i)
    {
        f.Step({}, 3);
        if (f.reaction[0].x < 0)
        {
            assert(clear && f.draws[0].world._41 >= 1);
            returned = true;
            break;
        }
        if (f.draws[0].world._41 > 2) clear = true;
    }
    assert(returned && "hub returned from the barrier without hitting the owner");
    assert(f.damage.Stats().hubContacts == 1);
}

void CheckPile()
{
    Fixture f(2);
    XMStoreFloat4x4(&f.poses[1].body, XMMatrixTranslation(0, 1.1f, 0));
    // Cancel the outward kick so both upright panels have the same
    // horizontal footprint when they settle.
    f.poses[0].velocity.x = f.poses[1].velocity.x = -5.5f;
    auto upper = Hit(1);
    upper.position.y += 1.1f;
    f.Step({Hit(), upper});
    assert(f.damage.DebrisCount() == 2);
    for (auto& car : f.poses) car.finished = true;
    for (int i = 0; i < 960; ++i) f.Step();
    assert(f.damage.DebrisCount() == 2);
    const auto a = World(centre, f.draws[0]), b = World(centre, f.draws[1]);
    assert(Near(a.y, 0.45f) && b.y - a.y >= 0.899f && b.y - a.y < 0.92f);
    assert(Near(a.x, b.x) && Near(a.z, b.z));
    assert(f.damage.Stats().partContacts > 0);
    for (int i = 0; i < 120; ++i) f.Step();
    for (size_t j = 0; j < 2; ++j)
    {
        const auto p = World(centre, f.draws[j]);
        const auto previous = j == 0 ? a : b;
        assert(p.y >= 0 && XMVectorGetX(XMVector3Length(XMLoadFloat3(&p)-XMLoadFloat3(&previous))) < 0.02f);
    }
    for (int i = 0; i < 1200; ++i) f.Step();
    assert(f.damage.DebrisCount() == 0);
    for (const auto& d : f.draws) assert(d.mesh.indexCount == 0);
}

void CheckPool()
{
    Fixture f(CarDamage::kDebrisSlots + 1);
    std::vector<ContactEvent> hits;
    for (size_t i = 0; i < f.poses.size(); ++i) hits.push_back(Hit(uint32_t(i), 1, float(i) * 5));
    f.Step(hits);
    assert(f.damage.DebrisCount() == CarDamage::kDebrisSlots);
    assert(f.damage.Stats().panelsTorn == CarDamage::kDebrisSlots);
    assert(Near(World(centre, f.draws.front()).z, 0));
    for (size_t i = 0; i < CarDamage::kDebrisSlots; ++i) assert(Near(World(centre, f.draws[i]).z, float(i) * 5));
    f.damage.RepairAll();
    f.Step({hits.back()});
    assert(f.damage.DebrisCount() == 1);
}

void CheckRoad()
{
    Fixture f;
    f.Step({Hit()});
    bool reversed = false, bounced = false;
    float lastX = centre.x, lastY = centre.y;
    for (int i = 0; i < 1800; ++i)
    {
        f.Step({}, 3);
        if (!f.damage.DebrisCount()) break;
        const auto p = World(centre, f.draws[0]);
        if (p.x < lastX - 0.001f) reversed = true;
        if (lastY < 0.7f && p.y > lastY) bounced = true;
        assert(p.x <= 3.0001f && p.y >= 0);
        lastX = p.x;
        lastY = p.y;
    }
    assert(reversed && bounced && f.damage.DebrisCount() == 0);

    Fixture moving;
    DebrisWorld belt;
    belt.road = [](const void*, XMFLOAT3, float, DebrisSurface& result) {
        result.velocity.z = 2;
        return true;
    };
    moving.damage.SetDebrisWorld(belt);
    moving.Step({Hit()});
    for (int i = 0; i < 600; ++i) moving.Step();
    auto p = World(centre, moving.draws[0]);
    assert(p.z > 3.0f);
    moving.Step();
    assert(Near(World(centre, moving.draws[0]).z, p.z + 2 * tick));

    Fixture bank;
    DebrisWorld slope;
    slope.wall = [](const void*, XMFLOAT3, XMFLOAT3, float, DebrisSurface& wall) {
        wall.point.x = 2;
        wall.normal = {-1, 0, 0};
        return true;
    };
    slope.road = [](const void*, XMFLOAT3, float, DebrisSurface& road) {
        road.normal = {0, 1, -0.3f};
        return true;
    };
    bank.damage.SetDebrisWorld(slope);
    bank.Step({Hit()});
    for (int i = 0; i < 240; ++i)
    {
        bank.Step();
        for (float dy : {-0.45f, 0.45f})
            for (float dz : {-0.45f, 0.45f})
            {
                const auto edge = World({1, centre.y + dy, dz}, bank.draws[0]);
                assert(edge.x <= 2.0001f && edge.y >= edge.z * 0.3f - 0.0001f);
            }
    }
}

void CheckCadence()
{
    Fixture a, b;
    for (int t = 0; t < 480; ++t)
    {
        const auto hits = t == 0 ? std::vector<ContactEvent>{Hit()} : std::vector<ContactEvent>{};
        a.Step(hits);
        b.time += tick;
        b.damage.StepDestruction(hits, b.poses, b.time, tick, 0, 0, b.reaction);
        if (t % 4 == 3)
        {
            b.damage.FillDebris(b.draws.data());
            assert(std::memcmp(&a.draws[0].world, &b.draws[0].world, sizeof(XMFLOAT4X4)) == 0);
        }
    }
}
}

int main()
{
    CheckRelease();
    CheckSweep();
    CheckLightParts();
    CheckFastHub();
    CheckRim(0, 0, true);
    CheckRim(0, 0, false);
    CheckRim(0.3f, 0.2f, false);
    CheckRim(6, 0, false);
    CheckGlass(false);
    CheckGlass(true);
    CheckGlass(true, true);
    CheckCosmetic(true);
    CheckCosmetic(false);
    CheckOpposingPanels();
    CheckReturn();
    CheckPile();
    CheckPool();
    CheckRoad();
    CheckCadence();
    std::puts("Destruction debris passed");
}
