// Knock-over props in the scene (c7, owner decision 2026-12-03; src/KnockProps.h): built from the
// track mesh by a classic race (src/Race.cpp) before the first Update, drawn as draws of their own,
// knocked over by the AI cars here and by the classic car in the race's contact pass.
#include "ScreamerScene.h"

#include <algorithm>
#include <cmath>

using namespace DirectX;

size_t ScreamerScene::BuildKnockProps(const std::vector<KnockPropSource>& sources, std::vector<std::string>* skipped)
{
    if (!draws_.empty())
    {
        LogWarn("Knock-over props: asked for after the first update; none made");
        return 0;
    }
    knock_.Build(vertices_, indices_, track_, sources, skipped);
    if (knock_.Count() == 0) return 0;

    // The collision world again without them (their faces in the track mesh are degenerate now):
    // walls, surfaces and the room along the racing lines (the lines are already cleaned).
    float maxHalfW = 0.0f;
    for (const CarModel& m : models_) maxHalfW = std::max(maxHalfW, m.halfW);
    std::vector<float> lineHeights(paths_.size(), 1.4f);
    if (!physicsLegacy_)
        for (size_t i = 0; i < paths_.size(); ++i) lineHeights[i] = std::max(1.4f, models_[i % models_.size()].roof + 0.05f);
    BuildTrackCollision(vertices_, indices_, track_, atlas_, atlasW_, atlasH_, maxHalfW, lineHeights, false,
                        paths_, world_, surfaces_);

    // The fixture lights inside a prop's bounds are its own (a street lamp's head).
    fixtureAll_ = fixtureLights_;
    fixtureProp_.assign(fixtureAll_.size(), -1);
    size_t owned = 0;
    for (size_t i = 0; i < knock_.Count(); ++i)
    {
        const KnockProps::Prop& p = knock_.Get(i);
        XMFLOAT3 lo(1e9f, 1e9f, 1e9f), hi(-1e9f, -1e9f, -1e9f);
        for (const XMFLOAT3& v : p.vertices)
        {
            lo = XMFLOAT3(std::min(lo.x, v.x), std::min(lo.y, v.y), std::min(lo.z, v.z));
            hi = XMFLOAT3(std::max(hi.x, v.x), std::max(hi.y, v.y), std::max(hi.z, v.z));
        }
        constexpr float kSlack = 0.3f;
        for (size_t j = 0; j < fixtureAll_.size(); ++j)
        {
            const XMFLOAT3& q = fixtureAll_[j].pos;
            if (fixtureProp_[j] >= 0 || q.x < lo.x - kSlack || q.x > hi.x + kSlack || q.y < lo.y - kSlack ||
                q.y > hi.y + kSlack || q.z < lo.z - kSlack || q.z > hi.z + kSlack)
                continue;
            fixtureProp_[j] = int32_t(i);
            ++owned;
        }
    }
    LogInfo("Knock-over props: %zu made (%zu triangles copied, their originals hidden), %zu fixture lights on them; "
            "collision world built again without them",
            knock_.Count(), [&] {
                size_t t = 0;
                for (size_t i = 0; i < knock_.Count(); ++i) t += knock_.Get(i).triangleCount;
                return t;
            }(), owned);
    return knock_.Count();
}

bool ScreamerScene::BuildCourseProps(uint32_t layout)
{
    if (!layout) return true;
    if (!s1replay::ValidPropLayout(layout) || courseProps_.selectedSet != s1replay::PropSet(layout)) return false;
    if (courseProps_.models.empty()) return true; // legacy content
    if (propLayout_ || !draws_.empty()) return false;
    const auto* places = layout == s1replay::kCarnageProps ? &courseProps_.carnage
                       : layout == s1replay::kSlalomProps ? &courseProps_.slalom : &courseProps_.normal;
    const size_t lamps = knock_.Count();
    if (!knock_.Append(vertices_, indices_, courseProps_, *places))
    {
        LogError("[race] invalid course object layout");
        return false;
    }
    propLayout_ = layout;
    LogInfo("[race] course objects: layout %u, %zu of %zu placed after %zu lamps", layout,
            knock_.Count() - lamps, places->size(), lamps);
    // Geometry now lives in the static buffers. Gate indices refer to the original placement numbers.
    const auto seconds = courseProps_.seconds;
    auto gates = std::move(courseProps_.gates);
    courseProps_ = {};
    courseProps_.seconds = seconds;
    if (layout == s1replay::kSlalomProps) courseProps_.gates = std::move(gates);
    return true;
}

void ScreamerScene::KnockProp(size_t i, float dirX, float dirZ, float speed, size_t car)
{
    if (i >= knock_.Count() || knock_.Get(i).state != KnockProps::Prop::State::Standing) return;
    knock_.Knock(i, dirX, dirZ, speed, uint32_t(car), simTime_);
    const KnockProps::Prop& p = knock_.Get(i);
    LogInfo("Knock-over prop %zu (%s) tipped over by car %zu at %.3f s, %.1f m/s, first rate %.2f rad/s", i,
            p.name.c_str(), car, simTime_, speed, p.rate);
    if (p.Loose()) ++propCues_;
    else UpdateKnockLights();
}

void ScreamerScene::UpdateKnockLights()
{
    if (fixtureProp_.size() != fixtureAll_.size() || fixtureAll_.empty()) return;
    fixtureLights_.clear();
    for (size_t j = 0; j < fixtureAll_.size(); ++j)
        if (fixtureProp_[j] < 0 || knock_.Get(size_t(fixtureProp_[j])).state == KnockProps::Prop::State::Standing)
            fixtureLights_.push_back(fixtureAll_[j]);
}

void ScreamerScene::StepKnockProps(float dt)
{
    if (knock_.Count() == 0) return;
    // The AI cars (the classic car: RaceSession::ClassicCarContacts, with its drawn box).
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        CarState& c = cars_[k];
        if (c.external || c.ownContacts || !CarInWorld(k)) continue;
        const CollisionWorld::Box box = CarBox(k);
        for (size_t i = 0; i < knock_.Count(); ++i)
        {
            if (!knock_.Reaches(i, box.base.x, box.base.y, box.base.z, box.right.x, box.right.z, box.fwd.x, box.fwd.z,
                                box.halfW, box.halfL, true))
                continue;
            const KnockProps::Prop& p = knock_.Get(i);
            const float vx = c.fwd.x * c.v + c.right.x * c.latVel, vz = c.fwd.z * c.v + c.right.z * c.latVel;
            const float sp = std::sqrt(vx * vx + vz * vz);
            const float ax = p.base.x - box.base.x, az = p.base.z - box.base.z;
            const float al = std::max(1e-4f, std::sqrt(ax * ax + az * az));
            // Along the car's travel, a little away from it.
            const float dirX = (sp > 0.1f ? vx / sp : 0.0f) + 0.5f * ax / al;
            const float dirZ = (sp > 0.1f ? vz / sp : 0.0f) + 0.5f * az / al;
            KnockProp(i, dirX, dirZ, sp, k);
            c.v *= KnockProps::kKeep;
        }
    }
    const auto ground = [this](float x, float z, float yNear, float& y) { return world_.SurfaceHeight(x, z, yNear, y); };
    const auto wall = [this](const XMFLOAT3& a, const XMFLOAT3& b) {
        const float dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z;
        const float len = std::sqrt(dx * dx + dy * dy + dz * dz);
        if (len < 1e-3f) return false;
        return world_.RayWall(a, XMFLOAT3(dx / len, dy / len, dz / len), len) < len - 1e-3f;
    };
    std::vector<KnockProps::Prop::State> before(knock_.Count());
    std::vector<int> bounces(knock_.Count());
    for (size_t i = 0; i < knock_.Count(); ++i) before[i] = knock_.Get(i).state, bounces[i] = knock_.Get(i).bounces;
    knock_.Step(dt, ground, wall);
    for (size_t i = 0; i < knock_.Count(); ++i)
    {
        const KnockProps::Prop& p = knock_.Get(i);
        if (p.bounces != bounces[i])
            LogInfo("Knock-over prop %zu: bounce %d at %.3f s, %s at %.3f rad", i, p.bounces, simTime_,
                    p.contactKind == 1 ? "met the ground" : (p.contactKind == 2 ? "met a wall" : "back upright"),
                    p.contactKind ? p.contactAngle : 0.0f);
        if (before[i] != KnockProps::Prop::State::Falling || p.state != KnockProps::Prop::State::Down) continue;
        if (p.Loose())
        {
            LogInfo("[race] course object %u at rest after %.2f s, displacement (%.2f, %.2f, %.2f) m",
                    p.placement, simTime_ - p.knockedAt, p.offset.x, p.offset.y, p.offset.z);
            continue;
        }
        // At rest: how it lies (every vertex as drawn, away from its foot): the lowest over the
        // drawn ground under it and whether any is beyond a wall seen from its foot.
        const XMMATRIX w = knock_.World(i);
        const XMFLOAT3 foot(p.base.x, p.base.y + KnockProps::kFoot, p.base.z);
        float lowest = 1e9f;
        size_t beyond = 0, measured = 0;
        for (const XMFLOAT3& v : p.vertices)
        {
            XMFLOAT3 q;
            XMStoreFloat3(&q, XMVector3TransformCoord(XMLoadFloat3(&v), w));
            const float dx = q.x - p.base.x, dy = q.y - p.base.y, dz = q.z - p.base.z;
            if (dx * dx + dy * dy + dz * dz <= KnockProps::kFoot * KnockProps::kFoot) continue;
            float g = 0.0f;
            if (ground(q.x, q.z, q.y, g))
            {
                lowest = std::min(lowest, q.y - g);
                ++measured;
            }
            beyond += wall(foot, q) ? 1 : 0;
        }
        LogInfo("Knock-over prop %zu at rest %.2f s after the knock: tipped %.2f rad, %d bounces; of its %zu points "
                "away from the foot the lowest is %.3f m over the drawn ground (%zu over a face), %zu beyond a wall",
                i, simTime_ - p.knockedAt, p.angle, p.bounces, p.vertices.size(), measured ? lowest : 0.0f, measured, beyond);
    }
}
