#include "CarCollision.h"
#include "Damage.h"
#include "S1RaceCars.h"

#include <cassert>
#include <cmath>
#include <cstdio>

namespace
{
using namespace DirectX;
constexpr uint32_t kExterior = 6u << kSurfaceTagShift;

bool Same(XMFLOAT3 a, XMFLOAT3 b)
{
    return a.x == b.x && a.y == b.y && a.z == b.z;
}

void CheckReflectorNormals()
{
    // A flat plate meets a shallow bevel. The same edge positions have separate
    // vertices so the plate can retain its optical normal while the bevel blends.
    const std::vector<uint32_t> indices{0, 1, 2, 3, 4, 5};
    const MeshRange body{0, 6};
    std::vector<Vertex> vertices(6);
    vertices[0].pos = vertices[4].pos = {1, 0, 0};
    vertices[1].pos = vertices[3].pos = {-1, 0, 0};
    vertices[2].pos = {0, -1, 0};
    vertices[5].pos = {0, 1, 0.25f};
    for (Vertex& v : vertices) v.normal = {0, 0, 1};
    auto control = vertices;
    SmoothCarNormals(control, indices, body, {});
    assert(control[0].normal.y < -0.1f && Same(control[0].normal, control[4].normal));

    for (uint32_t tag : {0u, kExterior})
    {
        auto actual = vertices;
        for (size_t i = 0; i < 3; ++i) actual[i].pattern = kPatternMirror | tag;
        SmoothCarNormals(actual, indices, body, {});
        for (size_t i = 0; i < actual.size(); ++i)
            assert(Same(actual[i].normal, i < 3 ? vertices[i].normal : control[i].normal));
    }
}

struct Fixture
{
    CarDamage damage;
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<DamageModelDesc> models{1};
    std::vector<DamageCarPose> poses{2};

    explicit Fixture(bool plates = true, bool shared = false)
    {
        auto triangle = [&](uint32_t pattern, XMFLOAT3 a, XMFLOAT3 b, XMFLOAT3 c) {
            for (XMFLOAT3 p : {a, b, c})
            {
                Vertex v{};
                v.pos = p;
                v.normal = {0, 0, 1};
                v.pattern = pattern;
                indices.push_back(uint32_t(vertices.size()));
                vertices.push_back(v);
            }
        };
        triangle(0, {-1, 0, -2}, {1, 0, -2}, {0, 1.6f, 2});
        // Interleave the sides. Make the plate longer than the tessellation limit.
        for (float side : {1.0f, -1.0f})
            triangle(kExterior, {side, 0.9f, -0.75f}, {1.2f * side, 1, -0.75f}, {1.1f * side, 1, -0.9f});
        triangle(kPatternMirror, {-0.1f, 1.3f, -0.6f}, {0.1f, 1.3f, -0.6f}, {0, 1.4f, -0.6f});
        for (float side : {1.0f, -1.0f})
            triangle(kExterior | (plates ? kPatternMirror : 0u), {side, 1, -0.75f}, {1.36f * side, 1, -0.75f},
                     {1.2f * side, 1.17f, -0.75f});
        if (shared) indices.insert(indices.end(), {0, 1, 3}); // a body face sharing a tagged corner
        models[0].body = {0, uint32_t(indices.size())};
        triangle(0x8000u, {-0.3f, 1, 0}, {0.3f, 1, 0}, {0, 1.5f, 0});
        models[0].glass = {models[0].body.indexCount, 3};
        damage.Prepare(vertices, indices, models, {}, 0, 0);
        damage.SetCars(poses.size());
        for (auto& pose : poses) XMStoreFloat4x4(&pose.body, XMMatrixIdentity());
    }

    // Verify every corner of the actual ray-traced ranges, including tessellated midpoints.
    void Check(size_t car, bool left, bool right) const
    {
        const auto& set = damage.Deformations();
        const auto& instance = set.instances.at(car);
        size_t hidden = 0, plates = 0, other = 0;
        XMFLOAT3 pivot[2]{};
        bool havePivot[2]{};
        for (bool glass : {false, true})
        {
            const auto range = instance.RayMesh(glass);
            for (uint32_t i = 0; i < range.indexCount; ++i)
            {
                const auto id = indices.at(range.indexStart + i);
                const auto& v = vertices.at(id);
                const auto& record = set.vertices.at(instance.offset + id - instance.firstVertex);
                const bool tagged = (v.pattern >> kSurfaceTagShift) == 6u;
                const bool side = v.pos.x > 0;
                const bool gone = tagged && (side ? left : right);
                assert(bool((record.damage >> 24) & CarDamage::kFlagHidden) == gone);
                if (gone)
                {
                    if (!havePivot[side]) pivot[side] = record.pos;
                    havePivot[side] = true;
                    assert(Same(pivot[side], record.pos) && Same(record.prevPos, record.pos));
                    ++hidden;
                    if ((v.pattern & 255) == kPatternMirror) ++plates;
                }
                else if (v.pattern == kPatternMirror || damage.DeformIndex(car) == CarDamage::kNone)
                {
                    assert(Same(v.pos, record.pos));
                    ++other;
                }
            }
        }
        assert(other > 0);
        if (left || right) assert(plates > 3 && hidden > plates);
        if (left && right) assert(!Same(pivot[0], pivot[1]));
    }
};

ContactEvent Hit()
{
    ContactEvent hit;
    hit.position = {1, 0.4f, -0.75f};
    hit.normal = {-1, 0, 0};
    hit.relSpeed = 9;
    hit.type = 1;
    return hit;
}

void CheckDetachment()
{
    Fixture f;
    const auto hit = Hit();
    f.damage.Apply({hit, hit}, f.poses, 0);
    f.damage.Update(0, f.poses);
    f.Check(0, true, false);
    f.Check(1, false, false);
    assert(f.damage.DebrisCount() == 1);
    std::array<DrawItem, CarDamage::kDebrisSlots> draws{};
    f.damage.FillDebris(draws.data());
    const auto range = draws[0].mesh;
    assert(range.indexCount > 6 && draws[0].deform == CarDamage::kNone);
    uint32_t plates = 0;
    for (uint32_t i = 0; i < range.indexCount; ++i)
    {
        const Vertex& v = f.vertices.at(f.indices.at(range.indexStart + i));
        assert((v.pattern >> kSurfaceTagShift) == 6u && v.pos.x > 0);
        if ((v.pattern & 255) == kPatternMirror) ++plates;
    }
    assert(plates > 3 && plates < range.indexCount);
    f.damage.Update(0.1, f.poses);
    f.damage.FillDebris(draws.data());
    assert(std::fabs(draws[0].world._42) > 0.001f);
    f.Check(0, true, false);
    for (int i = 2; i < 90; ++i) f.damage.Update(i * 0.1, f.poses);
    assert(f.damage.DebrisCount() == 0);
    f.damage.Apply({hit}, f.poses, 9.0);
    assert(f.damage.DebrisCount() == 0);
    auto opposite = hit;
    opposite.position.x *= -1;
    opposite.normal.x *= -1;
    f.damage.Apply({opposite}, f.poses, 9.0);
    f.damage.Update(9.0, f.poses);
    f.Check(0, true, true);
    assert(f.damage.DebrisCount() == 1);
    f.damage.RepairAll();
    f.damage.FillDebris(draws.data());
    for (const auto& draw : draws) assert(draw.mesh.indexCount == 0);
    assert(f.damage.DeformIndex(0) == CarDamage::kNone);
    f.Check(0, false, false);
}

void CheckClassic()
{
    Fixture f;
    // The overlap centre is the same one used by the normal impulse solver.
    CollisionWorld::Box mine{};
    mine.up = {0, 1, 0};
    mine.right = {1, 0, 0};
    mine.fwd = {0, 0, 1};
    mine.halfW = 1;
    auto them = mine;
    them.base = {1.95f, 0, -1.5f};
    XMFLOAT2 axis;
    assert(FootprintGap(mine, them, axis) < 0);
    auto hit = Hit();
    hit.position = FootprintContact(mine, them);
    hit.normal = {axis.x, 0, axis.y};
    hit.type = 0;
    hit.carB = 1;
    XMStoreFloat4x4(&f.poses[1].body, XMMatrixRotationY(XM_PI) * XMMatrixTranslation(1.95f, 0, -1.5f));
    f.damage.Apply({hit}, f.poses, 0, CarDamage::ContactScope::MirrorsOnly);
    f.damage.Update(0, f.poses);
    f.Check(0, true, false);
    f.Check(1, true, false);
    assert(f.damage.DebrisCount() == 2);
    assert(f.damage.Level(0) == 0 && f.damage.Level(1) == 0 && f.damage.Stats().impacts == 0);
    f.damage.SetCars(2);
    assert(f.damage.DebrisCount() == 0);
    f.Check(0, false, false);
    f.Check(1, false, false);

    // The ordinary solver reports two events for the same collision.
    std::vector<CarBody> cars(2);
    cars[0].box = mine;
    cars[1].box = them;
    cars[1].vel = {-10, 0};
    std::vector<ContactEvent> events;
    ResolveContacts(CollisionWorld{}, cars, ContactParams{}, events);
    assert(events.size() == 2);
    f.damage.Apply(events, f.poses, 0);
    f.damage.Update(0, f.poses);
    f.Check(0, true, false);
    f.Check(1, true, false);
    assert(f.damage.DebrisCount() == 2);
    assert(f.damage.Stats().impacts == 2);
}

void CheckRejected()
{
    Fixture f;
    auto hit = Hit();
    hit.type = 2;
    f.damage.Apply({hit}, f.poses, 0);
    hit = Hit();
    hit.relSpeed = 3;
    hit.impulse = 10;
    f.damage.Apply({hit}, f.poses, 0);
    hit = Hit();
    hit.normal = {0, 0, 1};
    f.damage.Apply({hit}, f.poses, 0);
    hit.normal = {1, 0, 0};
    f.damage.Apply({hit}, f.poses, 0);
    hit = Hit();
    hit.position.z = 0.8f;
    f.damage.Apply({hit}, f.poses, 0);
    hit = Hit();
    hit.position.x = 0.1f;
    f.damage.Apply({hit}, f.poses, 0);
    f.damage.Update(0, f.poses);
    assert(f.damage.DebrisCount() == 0);
    f.Check(0, false, false);
    Fixture noPlate(false);
    noPlate.damage.Apply({Hit()}, noPlate.poses, 0);
    noPlate.damage.Update(0, noPlate.poses);
    assert(noPlate.damage.DebrisCount() == 0);
    noPlate.Check(0, false, false);
    Fixture shared(true, true);
    shared.damage.Apply({Hit()}, shared.poses, 0);
    shared.damage.Update(0, shared.poses);
    assert(shared.damage.DebrisCount() == 0);
    shared.Check(0, false, false);
}
}

int main()
{
    CheckReflectorNormals();
    CheckDetachment();
    CheckClassic();
    CheckRejected();
    std::puts("Breakaway exterior mirrors passed");
    return 0;
}
