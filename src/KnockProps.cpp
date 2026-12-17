#include "KnockProps.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <unordered_map>
#include <unordered_set>

using namespace DirectX;

namespace
{
constexpr float kCell = 4.0f; // grid of the sources' bases (m)

int64_t CellKey(int gx, int gz) { return (int64_t(gx) << 32) ^ int64_t(uint32_t(gz)); }

float Plan(const XMFLOAT3& p, const XMFLOAT3& b) { return std::sqrt((p.x - b.x) * (p.x - b.x) + (p.z - b.z) * (p.z - b.z)); }

uint64_t Bits(const XMFLOAT3& p)
{
    uint32_t x, y, z;
    std::memcpy(&x, &p.x, 4);
    std::memcpy(&y, &p.y, 4);
    std::memcpy(&z, &p.z, 4);
    return (uint64_t(x) * 0x9E3779B97F4A7C15ull) ^ (uint64_t(y) * 0xC2B2AE3D27D4EB4Full) ^ (uint64_t(z) << 1);
}
} // namespace

void KnockProps::Build(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, const MeshRange& track,
                       const std::vector<KnockPropSource>& sources, std::vector<std::string>* skipped)
{
    props_.clear();
    if (sources.empty()) return;
    const uint32_t first = track.indexStart / 3;
    const uint32_t last = std::min<uint32_t>((track.indexStart + track.indexCount) / 3, uint32_t(indices.size() / 3));
    auto corner = [&](uint32_t t, int k) { return vertices[indices[size_t(t) * 3 + size_t(k)]].pos; };

    // One pass over the track: each source's foot (triangles close round its base axis at its foot).
    std::unordered_map<int64_t, std::vector<uint32_t>> grid;
    for (uint32_t s = 0; s < sources.size(); ++s)
        grid[CellKey(int(std::floor(sources[s].base.x / kCell)), int(std::floor(sources[s].base.z / kCell)))].push_back(s);
    std::vector<uint32_t> seedLo(sources.size(), ~0u), seedHi(sources.size(), 0);
    for (uint32_t t = first; t < last; ++t)
    {
        const XMFLOAT3 a = corner(t, 0), b = corner(t, 1), c = corner(t, 2);
        const int gx = int(std::floor((a.x + b.x + c.x) / 3.0f / kCell)), gz = int(std::floor((a.z + b.z + c.z) / 3.0f / kCell));
        for (int dx = -1; dx <= 1; ++dx)
            for (int dz = -1; dz <= 1; ++dz)
            {
                const auto it = grid.find(CellKey(gx + dx, gz + dz));
                if (it == grid.end()) continue;
                for (uint32_t s : it->second)
                {
                    // Close round its axis, reaching above the ground and starting below 3 m.
                    const XMFLOAT3& base = sources[s].base;
                    if (Plan(a, base) > kFoot || Plan(b, base) > kFoot || Plan(c, base) > kFoot) continue;
                    if (std::max({a.y, b.y, c.y}) < base.y + 0.05f || std::min({a.y, b.y, c.y}) > base.y + 3.0f) continue;
                    seedLo[s] = std::min(seedLo[s], t);
                    seedHi[s] = std::max(seedHi[s], t);
                }
            }
    }

    for (uint32_t s = 0; s < sources.size(); ++s)
    {
        const KnockPropSource& src = sources[s];
        auto skip = [&](const char* why) {
            if (skipped) skipped->push_back(src.name + ": " + why);
        };
        if (seedLo[s] == ~0u)
        {
            skip("no foot in the track mesh");
            continue;
        }
        // The run of triangles round the foot that stays within reach of the base; of it, the
        // source's own count that holds the foot.
        auto within = [&](uint32_t t) {
            for (int k = 0; k < 3; ++k)
            {
                const XMFLOAT3 p = corner(t, k);
                if (Plan(p, src.base) > kReach || p.y < src.base.y - 1.0f || p.y > src.base.y + 30.0f) return false;
            }
            return true;
        };
        uint32_t lo = seedLo[s], hi = seedHi[s];
        while (lo > first && within(lo - 1)) --lo;
        while (hi + 1 < last && within(hi + 1)) ++hi;
        const uint32_t count = src.triangles;
        if (count == 0 || hi - lo + 1 < count || seedHi[s] - seedLo[s] + 1 > count)
        {
            skip("its run of triangles does not match its count");
            continue;
        }
        const uint32_t start = lo + count - 1 >= seedHi[s] ? lo : seedHi[s] + 1 - count;
        Prop p;
        p.name = src.name;
        p.base = src.base;
        p.firstTriangle = start;
        p.triangleCount = count;
        // Its copy: every corner its own vertex, in the order of the original run.
        p.mesh.indexStart = uint32_t(indices.size());
        p.mesh.indexCount = count * 3;
        std::unordered_set<uint64_t> seen;
        float radius = 0.0f, top = src.base.y;
        for (uint32_t t = start; t < start + count; ++t)
            for (int k = 0; k < 3; ++k)
            {
                const Vertex v = vertices[indices[size_t(t) * 3 + size_t(k)]];
                indices.push_back(uint32_t(vertices.size()));
                vertices.push_back(v);
                if (!seen.insert(Bits(v.pos)).second) continue;
                p.vertices.push_back(v.pos);
                top = std::max(top, v.pos.y);
                if (v.pos.y >= src.base.y + kBandLo && v.pos.y <= src.base.y + kBandHi) radius = std::max(radius, Plan(v.pos, src.base));
            }
        if (radius <= 0.0f)
        {
            // Nothing at car height: no car can reach it. Undo the copy.
            vertices.resize(vertices.size() - size_t(count) * 3);
            indices.resize(p.mesh.indexStart);
            skip("nothing at car height");
            continue;
        }
        p.radius = radius;
        p.height = std::max(0.5f, top - src.base.y);
        // What meets the ground while it falls: its points away from the foot (at most 48 of them,
        // and always the highest and the farthest from the base).
        std::vector<XMFLOAT3> outer;
        for (const XMFLOAT3& v : p.vertices)
        {
            const XMFLOAT3 r(v.x - src.base.x, v.y - src.base.y, v.z - src.base.z);
            if (std::sqrt(r.x * r.x + r.y * r.y + r.z * r.z) > kFoot) outer.push_back(r);
        }
        const size_t stride = std::max<size_t>(1, (outer.size() + 47) / 48);
        for (size_t i = 0; i < outer.size(); i += stride) p.points.push_back(outer[i]);
        p.outer = outer;
        if (!outer.empty())
        {
            p.points.push_back(*std::max_element(outer.begin(), outer.end(),
                                                 [](const XMFLOAT3& a, const XMFLOAT3& b) { return a.y < b.y; }));
            p.points.push_back(*std::max_element(outer.begin(), outer.end(), [](const XMFLOAT3& a, const XMFLOAT3& b) {
                return a.x * a.x + a.y * a.y + a.z * a.z < b.x * b.x + b.y * b.y + b.z * b.z;
            }));
        }
        // The originals: hidden (degenerate triangles: not drawn, not ray traced).
        for (uint32_t t = start; t < start + count; ++t) indices[size_t(t) * 3 + 1] = indices[size_t(t) * 3 + 2] = indices[size_t(t) * 3];
        props_.push_back(std::move(p));
    }
}

bool KnockProps::Append(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, const S1Props& data,
                        const std::vector<S1PropPlacement>& layout)
{
    // The validated file bounds each model. Bound the total collision work for instances too.
    uint64_t points = 0;
    for (const auto& place : layout)
        if (place.supported) points += data.models[place.model].indexCount;
    if (points > 3000000) return false;
    const auto vertexStart = uint32_t(vertices.size()), indexStart = uint32_t(indices.size());
    vertices.insert(vertices.end(), data.vertices.begin(), data.vertices.end());
    indices.reserve(indices.size() + data.indices.size());
    for (uint32_t index : data.indices) indices.push_back(vertexStart + index);
    for (size_t n = 0; n < layout.size(); ++n)
    {
        const auto& place = layout[n];
        if (!place.supported) continue;
        Prop p;
        p.placement = uint32_t(n);
        p.name = "course object " + std::to_string(n);
        p.base = place.base;
        p.yaw = place.yaw;
        p.mesh = data.models[place.model];
        p.triangleCount = p.mesh.indexCount / 3;
        p.height = 0.01f;
        p.vertices.reserve(p.mesh.indexCount);
        for (uint32_t j = 0; j < p.mesh.indexCount; ++j)
        {
            const XMFLOAT3& v = data.vertices[data.indices[p.mesh.indexStart + j]].pos;
            p.vertices.push_back(v);
            p.height = std::max(p.height, v.y);
            p.halfW = std::max(p.halfW, std::fabs(v.x));
            p.halfL = std::max(p.halfL, std::fabs(v.z));
        }
        p.mesh.indexStart += indexStart;
        p.radius = std::hypot(p.halfW, p.halfL);
        props_.push_back(std::move(p));
    }
    return true;
}

bool KnockProps::Reaches(size_t i, float cx, float cy, float cz, float rx, float rz, float fx, float fz, float halfW,
                         float halfL, bool opponent) const
{
    const Prop& p = props_[i];
    if (opponent && p.Loose()) return false;
    if (p.state != Prop::State::Standing || std::fabs(cy - p.base.y) > 3.0f) return false;
    const float rl = std::max(1e-6f, std::sqrt(rx * rx + rz * rz)), fl = std::max(1e-6f, std::sqrt(fx * fx + fz * fz));
    const float dx = p.base.x - cx, dz = p.base.z - cz;
    if (p.Loose())
    {
        // A wide, thin sign beside the road must not reach into the lane like a disc.
        const float reach = halfL + halfW + p.radius;
        if (std::fabs(dx) > reach || std::fabs(dz) > reach) return false;
        rx /= rl;
        rz /= rl;
        fx /= fl;
        fz /= fl;
        const float c = std::cos(p.yaw), s = std::sin(p.yaw);
        auto separate = [&](float x, float z) {
            const float car = halfW * std::fabs(x * rx + z * rz) + halfL * std::fabs(x * fx + z * fz);
            const float prop = p.halfW * std::fabs(x * c - z * s) + p.halfL * std::fabs(x * s + z * c);
            return std::fabs(x * dx + z * dz) > car + prop;
        };
        return !separate(rx, rz) && !separate(fx, fz) && !separate(c, -s) && !separate(s, c);
    }
    const float lx = (dx * rx + dz * rz) / rl, lz = (dx * fx + dz * fz) / fl;
    const float qx = std::max(-halfW, std::min(halfW, lx)), qz = std::max(-halfL, std::min(halfL, lz));
    return (lx - qx) * (lx - qx) + (lz - qz) * (lz - qz) <= p.radius * p.radius;
}

void KnockProps::Knock(size_t i, float dirX, float dirZ, float speed, uint32_t car, double time)
{
    Prop& p = props_[i];
    if (p.state != Prop::State::Standing) return;
    float len = std::sqrt(dirX * dirX + dirZ * dirZ);
    if (len < 1e-4f) dirX = 1.0f, dirZ = 0.0f, len = 1.0f;
    dirX /= len;
    dirZ /= len;
    // The axis that tips the top towards the direction (whatever the handedness of the rotation).
    XMVECTOR axis = XMVectorSet(dirZ, 0.0f, -dirX, 0.0f);
    const XMVECTOR tipped = XMVector3Rotate(XMVectorSet(0, 1, 0, 0), XMQuaternionRotationAxis(axis, 0.1f));
    if (XMVectorGetX(tipped) * dirX + XMVectorGetZ(tipped) * dirZ < 0.0f) axis = XMVectorNegate(axis);
    XMStoreFloat3(&p.axis, axis);
    p.state = Prop::State::Falling;
    p.angle = 0.0f;
    p.rate = std::max(kMinKick, std::min(kMaxKick, kKick * std::max(0.0f, speed) / p.height));
    p.contactAngle = 0.0f;
    p.bounces = 0;
    p.knockedBy = car;
    p.knockedAt = time;
    if (p.Loose())
    {
        // Design fit to the short hop at low speed and tumbling flight at racing speed (#132).
        const float travel = std::clamp(speed * 0.35f, 1.0f, 24.0f);
        p.velocity = {dirX * travel, std::clamp(speed * 0.12f, 1.5f, 6.0f), dirZ * travel};
        p.rate = std::clamp(2.0f * travel / p.height, 5.0f, 19.0f);
    }
}

int KnockProps::Meets(const Prop& p, const std::vector<XMFLOAT3>& pts, float angle, const GroundFn& ground,
                      const WallFn& wall) const
{
    const XMVECTOR q = XMQuaternionRotationAxis(XMLoadFloat3(&p.axis), angle);
    const XMVECTOR base = XMLoadFloat3(&p.base);
    const XMFLOAT3 from(p.base.x, p.base.y + kFoot, p.base.z);
    for (size_t k = 0; k < pts.size(); ++k)
    {
        XMFLOAT3 w;
        XMStoreFloat3(&w, base + XMVector3Rotate(XMLoadFloat3(&pts[k]), q));
        // On the ground under it; where none is known, the level of the base.
        float g = p.base.y;
        if (ground && !ground(w.x, w.z, w.y, g)) g = p.base.y;
        if (w.y < g + kGap) return 1;
        // A wall between the foot and the point.
        if (wall && wall(from, w)) return 2;
    }
    return 0;
}

static XMMATRIX LoosePose(const KnockProps::Prop& p, float angle, const XMFLOAT3& offset)
{
    const float h = 0.5f * p.height;
    return XMMatrixRotationY(p.yaw) * XMMatrixTranslation(0, -h, 0) *
           XMMatrixRotationAxis(XMLoadFloat3(&p.axis), angle) *
           XMMatrixTranslation(p.base.x + offset.x, p.base.y + h + offset.y, p.base.z + offset.z);
}

void KnockProps::StepLoose(Prop& p, float dt, const GroundFn& ground, const WallFn& wall)
{
    const XMFLOAT3 previous = p.offset;
    const float oldAngle = p.angle;
    p.angle += p.rate * dt;
    p.velocity.y -= kGravity * dt;
    XMStoreFloat3(&p.offset, XMLoadFloat3(&p.offset) + dt * XMLoadFloat3(&p.velocity));

    // Sweep each point from its last location. Use the lowest clearance on slopes and at kerbs.
    const XMMATRIX from = LoosePose(p, oldAngle, previous);
    auto clearance = [&](bool sweep) {
        const XMMATRIX to = LoosePose(p, p.angle, p.offset);
        float lift = -1e9f;
        for (const XMFLOAT3& v : p.vertices)
        {
            XMFLOAT3 q;
            XMStoreFloat3(&q, XMVector3TransformCoord(XMLoadFloat3(&v), to));
            if (sweep && wall)
            {
                XMFLOAT3 a;
                XMStoreFloat3(&a, XMVector3TransformCoord(XMLoadFloat3(&v), from));
                if (wall(a, q))
                {
                    p.offset = previous;
                    p.angle = oldAngle;
                    p.velocity.x *= -kBounce;
                    p.velocity.z *= -kBounce;
                    p.rate *= -kBounce;
                    p.contactKind = 2;
                    return 0.0f;
                }
            }
            float y = p.base.y;
            if (ground && !ground(q.x, q.z, q.y, y)) y = p.base.y;
            lift = std::max(lift, y + kGap - q.y);
        }
        return lift;
    };
    p.contactKind = 0;
    const float lift = clearance(true);
    if (!p.contactKind)
    {
        if (lift <= 0.0f) return;
        p.offset.y += lift;
        if (p.velocity.y > 0) return;
        p.contactKind = 1;
        p.velocity.x *= 0.5f;
        p.velocity.z *= 0.5f;
        p.velocity.y *= -kBounce;
        p.rate *= 0.5f;
    }
    p.contactAngle = p.angle;
    if (++p.bounces >= kMaxBounces || (p.contactKind == 1 && p.velocity.y < kRestRate))
    {
        p.state = Prop::State::Down;
        p.rate = 0;
        p.velocity = {};
        p.offset.y += clearance(false);
    }
}

void KnockProps::Step(float dt, const GroundFn& ground, const WallFn& wall)
{
    if (!(dt > 0.0f)) return;
    for (Prop& p : props_)
    {
        if (p.state != Prop::State::Falling) continue;
        if (p.Loose())
        {
            StepLoose(p, dt, ground, wall);
            continue;
        }
        if (!p.sorted)
        {
            // Points that meet the ground or a wall while it stands (under an overhang, beside a
            // wall) say nothing about its fall: left out.
            for (std::vector<XMFLOAT3>* set : {&p.points, &p.outer})
                set->erase(std::remove_if(set->begin(), set->end(),
                                          [&](const XMFLOAT3& q) { return Meets(p, {q}, 0.0f, ground, wall) != 0; }),
                           set->end());
            p.sorted = true;
        }
        // A rod turning about its foot: angular acceleration 3 g / (2 h) x sin(angle).
        p.rate += 1.5f * kGravity / p.height * std::sin(p.angle) * dt;
        float next = std::max(0.0f, std::min(kMaxAngle, p.angle + p.rate * dt));
        if (next > p.angle && Meets(p, p.points, next, ground, wall))
        {
            // Down onto the ground or against a wall: the angle where it meets them, a bounce.
            float lo = p.angle, hi = next;
            for (int i = 0; i < 12; ++i)
            {
                const float mid = 0.5f * (lo + hi);
                (Meets(p, p.points, mid, ground, wall) != 0 ? hi : lo) = mid;
            }
            p.angle = lo;
            p.rate = -kBounce * p.rate;
            p.contactAngle = lo;
            p.contactKind = uint8_t(Meets(p, p.points, hi, ground, wall));
            ++p.bounces;
            if (std::fabs(p.rate) < kRestRate || p.bounces >= kMaxBounces)
            {
                p.rate = 0.0f;
                p.state = Prop::State::Down;
                p.angle = Clear(p, p.outer, p.angle, ground, wall); // every point clear where it lies
            }
            continue;
        }
        p.angle = next;
        if (p.angle >= kMaxAngle)
        {
            p.rate = 0.0f;
            p.state = Prop::State::Down;
            p.angle = Clear(p, p.outer, p.angle, ground, wall);
        }
        else if (p.angle <= 0.0f && p.rate < 0.0f)
        {
            // Back upright after a bounce: its foot does not let it tip the other way; it swings
            // back towards what it met and comes to rest leaning on it.
            p.rate = std::max(kMinKick, -kBounce * p.rate);
            p.contactKind = 0;
            ++p.bounces;
            if (p.bounces >= kMaxBounces)
            {
                p.rate = 0.0f;
                p.state = Prop::State::Down;
                p.angle = Clear(p, p.outer, p.contactAngle, ground, wall);
            }
        }
    }
}

float KnockProps::Clear(const Prop& p, const std::vector<XMFLOAT3>& pts, float angle, const GroundFn& ground,
                       const WallFn& wall) const
{
    if (!Meets(p, pts, angle, ground, wall)) return angle;
    float lo = 0.0f, hi = angle;
    for (int i = 0; i < 14; ++i)
    {
        const float mid = 0.5f * (lo + hi);
        (Meets(p, pts, mid, ground, wall) != 0 ? hi : lo) = mid;
    }
    return lo;
}

XMMATRIX KnockProps::World(size_t i) const
{
    const Prop& p = props_[i];
    if (p.Loose()) return LoosePose(p, p.angle, p.offset);
    if (p.angle == 0.0f) return XMMatrixIdentity();
    const XMMATRIX turn = XMMatrixRotationQuaternion(XMQuaternionRotationAxis(XMLoadFloat3(&p.axis), p.angle));
    return XMMatrixTranslation(-p.base.x, -p.base.y, -p.base.z) * turn * XMMatrixTranslation(p.base.x, p.base.y, p.base.z);
}

void KnockProps::SetPose(size_t i, Prop::State state, const XMFLOAT3& axis, float angle, const XMFLOAT3& offset)
{
    if (i >= props_.size()) return;
    Prop& p = props_[i];
    p.state = state;
    p.axis = axis;
    p.angle = angle;
    p.offset = offset;
    p.rate = 0.0f;
}

void KnockProps::Reset()
{
    for (Prop& p : props_)
    {
        p.state = Prop::State::Standing;
        p.velocity = p.offset = {};
        p.contactKind = 0;
        p.angle = p.rate = p.contactAngle = 0.0f;
        p.bounces = 0;
        p.knockedBy = ~0u;
        p.knockedAt = 0.0;
    }
}
