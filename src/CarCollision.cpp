#include "CarCollision.h"

#include <cmath>

using namespace DirectX;

namespace
{
struct V2
{
    float x, z;
};
inline V2 operator+(V2 a, V2 b) { return {a.x + b.x, a.z + b.z}; }
inline V2 operator-(V2 a, V2 b) { return {a.x - b.x, a.z - b.z}; }
inline V2 operator*(V2 a, float s) { return {a.x * s, a.z * s}; }
inline float Dot(V2 a, V2 b) { return a.x * b.x + a.z * b.z; }
inline float Len(V2 a) { return std::sqrt(Dot(a, a)); }
// Planar "cross" matching yaw + = turning right (x right, z forward, seen from above):
// a point at r moves with w * (r.z, -r.x); an impulse J at r changes the yaw rate by Cr(r, J) / I.
inline float Cr(V2 r, V2 j) { return r.z * j.x - r.x * j.z; }
inline V2 Spin(float w, V2 r) { return {w * r.z, -w * r.x}; }

struct Quad
{
    V2 p[4];
    V2 c;
};

// Footprint of a car box projected on the horizontal plane.
Quad Footprint(const CollisionWorld::Box& b)
{
    const V2 c = {b.base.x, b.base.z};
    const V2 r = V2{b.right.x, b.right.z} * b.halfW;
    const V2 f = V2{b.fwd.x, b.fwd.z} * b.halfL;
    Quad q;
    q.c = c;
    q.p[0] = c + r + f;
    q.p[1] = c + r - f;
    q.p[2] = c - r - f;
    q.p[3] = c - r + f;
    return q;
}

void ProjectQuad(const Quad& q, V2 axis, float& lo, float& hi)
{
    lo = hi = Dot(q.p[0], axis);
    for (int i = 1; i < 4; ++i)
    {
        const float v = Dot(q.p[i], axis);
        lo = std::min(lo, v);
        hi = std::max(hi, v);
    }
}

// SAT of two convex quads: minimum translation for A (normal from B towards A, depth).
bool QuadOverlap(const Quad& a, const Quad& b, V2& normal, float& depth)
{
    depth = 1e30f;
    for (const Quad* q : {&a, &b})
    {
        for (int e = 0; e < 2; ++e)
        {
            const V2 edge = q->p[e + 1] - q->p[e];
            const float l = Len(edge);
            if (l < 1e-5f) continue;
            const V2 axis = {edge.z / l, -edge.x / l};
            float alo, ahi, blo, bhi;
            ProjectQuad(a, axis, alo, ahi);
            ProjectQuad(b, axis, blo, bhi);
            const float o = std::min(ahi - blo, bhi - alo);
            if (o <= 0.0f) return false;
            if (o < depth)
            {
                depth = o;
                normal = (alo + ahi >= blo + bhi) ? axis : axis * -1.0f;
            }
        }
    }
    return true;
}

// Centre of the overlap of two convex quads (A clipped by B's edges).
V2 OverlapCentre(const Quad& a, const Quad& b)
{
    V2 poly[12];
    int n = 4;
    for (int i = 0; i < 4; ++i) poly[i] = a.p[i];
    for (int e = 0; e < 4 && n > 0; ++e)
    {
        const V2 p0 = b.p[e], p1 = b.p[(e + 1) % 4];
        V2 nrm = {p1.z - p0.z, -(p1.x - p0.x)};
        if (Dot(nrm, b.c - p0) > 0.0f) nrm = nrm * -1.0f; // outward
        const float d = Dot(nrm, p0);
        V2 out[12];
        int m = 0;
        for (int i = 0; i < n; ++i)
        {
            const V2 p = poly[i], q = poly[(i + 1) % n];
            const float sp = Dot(nrm, p) - d, sq = Dot(nrm, q) - d;
            if (sp <= 0.0f && m < 12) out[m++] = p;
            if ((sp <= 0.0f) != (sq <= 0.0f) && m < 12) out[m++] = p + (q - p) * (sp / (sp - sq));
        }
        n = m;
        for (int i = 0; i < n; ++i) poly[i] = out[i];
    }
    if (n == 0) return (a.c + b.c) * 0.5f;
    V2 c = {0, 0};
    for (int i = 0; i < n; ++i) c = c + poly[i];
    return c * (1.0f / float(n));
}

V2 Base2(const CarBody& b) { return {b.box.base.x, b.box.base.z}; }

void Move(CarBody& b, V2 d, CarBody::Source source = CarBody::CarPush)
{
    if (d.x != 0 || d.z != 0) b.sources |= source;
    b.box.base.x += d.x;
    b.box.base.z += d.z;
    b.push.x += d.x;
    b.push.y += d.z;
}

void Kick(CarBody& b, V2 impulse, V2 r)
{
    if (impulse.x != 0 || impulse.z != 0) b.sources |= CarBody::Impulse;
    const V2 dv = impulse * (1.0f / b.mass);
    const float dw = Cr(r, impulse) / b.inertia;
    b.vel.x += dv.x;
    b.vel.y += dv.z;
    b.dVel.x += dv.x;
    b.dVel.y += dv.z;
    b.yawRate += dw;
    b.dYawRate += dw;
}

V2 PointVelocity(const CarBody& b, V2 r) { return V2{b.vel.x, b.vel.y} + Spin(b.yawRate, r); }
} // namespace

XMFLOAT3 FootprintContact(const CollisionWorld::Box& a, const CollisionWorld::Box& b)
{
    const V2 point = OverlapCentre(Footprint(a), Footprint(b));
    return {point.x, (a.base.y + b.base.y) * 0.5f, point.z};
}

float FootprintGap(const CollisionWorld::Box& a, const CollisionWorld::Box& b)
{
    const Quad qa = Footprint(a), qb = Footprint(b);
    float gap = -1e30f;
    for (const Quad* q : {&qa, &qb})
        for (int e = 0; e < 2; ++e)
        {
            const V2 edge = q->p[e + 1] - q->p[e];
            const float l = Len(edge);
            if (l < 1e-5f) continue;
            const V2 axis = {edge.z / l, -edge.x / l};
            float alo, ahi, blo, bhi;
            ProjectQuad(qa, axis, alo, ahi);
            ProjectQuad(qb, axis, blo, bhi);
            gap = std::max(gap, std::max(blo - ahi, alo - bhi));
        }
    return gap;
}

float FootprintGap(const CollisionWorld::Box& a, const CollisionWorld::Box& b, XMFLOAT2& axisOut)
{
    const Quad qa = Footprint(a), qb = Footprint(b);
    float gap = -1e30f;
    axisOut = XMFLOAT2(1.0f, 0.0f);
    for (const Quad* q : {&qa, &qb})
        for (int e = 0; e < 2; ++e)
        {
            const V2 edge = q->p[e + 1] - q->p[e];
            const float l = Len(edge);
            if (l < 1e-5f) continue;
            const V2 axis = {edge.z / l, -edge.x / l};
            float alo, ahi, blo, bhi;
            ProjectQuad(qa, axis, alo, ahi);
            ProjectQuad(qb, axis, blo, bhi);
            // a beyond b along the axis (alo - bhi) or before it (blo - ahi): the axis turned to
            // point from b towards a.
            const bool after = alo + ahi >= blo + bhi;
            const float g = after ? alo - bhi : blo - ahi;
            if (g > gap)
            {
                gap = g;
                axisOut = after ? XMFLOAT2(axis.x, axis.z) : XMFLOAT2(-axis.x, -axis.z);
            }
        }
    return gap;
}

void ResolveContacts(const CollisionWorld& world, std::vector<CarBody>& cars, const ContactParams& params,
                     std::vector<ContactEvent>& events)
{
    const size_t n = cars.size();
    for (CarBody& b : cars)
    {
        b.sources = 0;
        b.push = {0, 0};
        b.dVel = {0, 0};
        b.dYawRate = 0.0f;
    }
    std::vector<uint8_t> pairDone(n * n, 0);
    std::vector<std::vector<uint32_t>> candidates(n);
    std::vector<std::vector<V2>> wallNormals(n); // walls already answered with an impulse this step
    for (size_t i = 0; i < n; ++i)
        if (cars[i].active && cars[i].walls && !world.Empty()) world.GatherWalls(cars[i].box, 0.8f, candidates[i]);

    for (int it = 0; it < std::max(1, params.iterations); ++it)
    {
        bool moved = false;

        // Car against car.
        for (size_t i = 0; i < n; ++i)
        {
            CarBody& a = cars[i];
            if (!a.active) continue;
            for (size_t j = i + 1; j < n; ++j)
            {
                CarBody& b = cars[j];
                if (!b.active) continue;
                const V2 d = Base2(a) - Base2(b);
                const float ra = std::sqrt(a.box.halfW * a.box.halfW + a.box.halfL * a.box.halfL);
                const float rb = std::sqrt(b.box.halfW * b.box.halfW + b.box.halfL * b.box.halfL);
                if (Dot(d, d) > (ra + rb) * (ra + rb)) continue;
                // Different levels (a bridge over the road): no contact.
                XMFLOAT3 up = {a.box.up.x + b.box.up.x, a.box.up.y + b.box.up.y, a.box.up.z + b.box.up.z};
                const float ul = std::sqrt(up.x * up.x + up.y * up.y + up.z * up.z);
                const float dh = ((a.box.base.x - b.box.base.x) * up.x + (a.box.base.y - b.box.base.y) * up.y +
                                  (a.box.base.z - b.box.base.z) * up.z) /
                                 std::max(ul, 1e-6f);
                if (std::fabs(dh) > params.maxStepHeight) continue;

                const Quad qa = Footprint(a.box), qb = Footprint(b.box);
                V2 nrm;
                float depth;
                if (!QuadOverlap(qa, qb, nrm, depth)) continue;
                if (a.obstacle || b.obstacle)
                {
                    // The other car gives way entirely, position only (its driver answers the
                    // contact itself, ScreamerScene: RaceSession::ClassicCarContacts).
                    if (a.obstacle && b.obstacle) continue;
                    const float sep = depth + 0.002f;
                    if (b.obstacle) Move(a, nrm * sep);
                    else Move(b, nrm * -sep);
                    moved = true;
                    continue;
                }
                const V2 cp = OverlapCentre(qa, qb);
                const V2 rA = cp - Base2(a), rB = cp - Base2(b);

                if (!pairDone[i * n + j])
                {
                    pairDone[i * n + j] = 1;
                    const V2 vrel = PointVelocity(a, rA) - PointVelocity(b, rB);
                    const float vn = Dot(vrel, nrm);
                    float jn = 0.0f;
                    if (vn < 0.0f)
                    {
                        const float ca = Cr(rA, nrm), cb = Cr(rB, nrm);
                        const float kn = 1.0f / a.mass + 1.0f / b.mass + ca * ca / a.inertia + cb * cb / b.inertia;
                        jn = -(1.0f + params.restitutionCar) * vn / kn;
                        Kick(a, nrm * jn, rA);
                        Kick(b, nrm * -jn, rB);
                        // Friction against the sliding direction, bounded by the normal impulse.
                        V2 t = vrel - nrm * vn;
                        const float vt = Len(t);
                        if (vt > 1e-3f)
                        {
                            t = t * (1.0f / vt);
                            const float ta = Cr(rA, t), tb = Cr(rB, t);
                            const float kt = 1.0f / a.mass + 1.0f / b.mass + ta * ta / a.inertia + tb * tb / b.inertia;
                            const float jt = std::min(vt / kt, params.frictionCar * jn);
                            Kick(a, t * -jt, rA);
                            Kick(b, t * jt, rB);
                        }
                    }
                    const float closing = std::max(0.0f, -vn);
                    const uint32_t type = closing > params.impactSpeed ? 0u : 2u;
                    const float y = 0.5f * (a.box.base.y + b.box.base.y) + 0.45f;
                    ContactEvent ea;
                    ea.carA = uint32_t(i);
                    ea.carB = uint32_t(j);
                    ea.position = {cp.x, y, cp.z};
                    ea.normal = {nrm.x, 0.0f, nrm.z};
                    ea.relSpeed = closing;
                    ea.impulse = jn / a.mass;
                    ea.type = type;
                    ContactEvent eb = ea;
                    eb.carA = uint32_t(j);
                    eb.carB = uint32_t(i);
                    eb.normal = {-nrm.x, 0.0f, -nrm.z};
                    eb.impulse = jn / b.mass;
                    events.push_back(ea);
                    events.push_back(eb);
                }
                // Separate along the normal, by inverse mass.
                const float wa = (1.0f / a.mass) / (1.0f / a.mass + 1.0f / b.mass);
                const float sep = depth + 0.002f;
                Move(a, nrm * (sep * wa));
                Move(b, nrm * (-sep * (1.0f - wa)));
                moved = true;
            }
        }

        // Car against walls (deepest face first, repeated over the iterations).
        for (size_t i = 0; i < n; ++i)
        {
            CarBody& a = cars[i];
            if (!a.active || candidates[i].empty()) continue;
            CollisionWorld::WallContact wc;
            if (!world.DeepestWallContact(a.box, candidates[i], wc)) continue;
            V2 nrm = {wc.dir.x, wc.dir.z};
            const float nl = Len(nrm);
            if (a.obstacle && nl < 0.3f) continue; // a face over or under it: no push across the road
            // Push in the road plane (dir may tilt with a banked road).
            const float sep = wc.depth + 0.002f;
            a.box.base.y += wc.dir.y * sep;
            Move(a, V2{wc.dir.x, wc.dir.z} * sep, CarBody::WallPush);
            moved = true;
            if (a.obstacle) continue; // position only
            if (nl < 0.3f) continue;
            nrm = nrm * (1.0f / nl);
            bool answered = false;
            for (const V2& w : wallNormals[i]) answered = answered || Dot(w, nrm) > 0.8f;
            if (answered) continue;
            wallNormals[i].push_back(nrm);

            const V2 r = V2{wc.point.x, wc.point.z} - Base2(a);
            const V2 v = PointVelocity(a, r);
            const float vn = Dot(v, nrm);
            float jn = 0.0f;
            if (vn < 0.0f)
            {
                const float cn = Cr(r, nrm);
                jn = -(1.0f + params.restitutionWall) * vn / (1.0f / a.mass + cn * cn / a.inertia);
                Kick(a, nrm * jn, r);
                // Scraping: friction along the wall, bounded by the normal impulse.
                V2 t = v - nrm * vn;
                const float vt = Len(t);
                if (vt > 1e-3f)
                {
                    t = t * (1.0f / vt);
                    const float ct = Cr(r, t);
                    const float jt = std::min(vt / (1.0f / a.mass + ct * ct / a.inertia), params.frictionWall * jn);
                    Kick(a, t * -jt, r);
                }
            }
            const float closing = std::max(0.0f, -vn);
            ContactEvent e;
            e.carA = uint32_t(i);
            e.position = wc.point;
            e.normal = {nrm.x, 0.0f, nrm.z};
            e.relSpeed = closing;
            e.impulse = jn / a.mass;
            e.type = closing > params.impactSpeed ? 1u : 2u;
            events.push_back(e);
        }
        if (!moved) break;
    }

    // An obstacle yields what another car could not give (held by a wall): the overlap left after
    // the passes moves the obstacle off that car.
    for (size_t i = 0; i < n; ++i)
    {
        CarBody& a = cars[i];
        if (!a.active || !a.obstacle) continue;
        for (size_t j = 0; j < n; ++j)
        {
            const CarBody& b = cars[j];
            if (j == i || !b.active || b.obstacle) continue;
            XMFLOAT3 up = {a.box.up.x + b.box.up.x, a.box.up.y + b.box.up.y, a.box.up.z + b.box.up.z};
            const float ul = std::sqrt(up.x * up.x + up.y * up.y + up.z * up.z);
            const float dh = ((a.box.base.x - b.box.base.x) * up.x + (a.box.base.y - b.box.base.y) * up.y +
                              (a.box.base.z - b.box.base.z) * up.z) /
                             std::max(ul, 1e-6f);
            if (std::fabs(dh) > params.maxStepHeight) continue;
            V2 nrm;
            float depth;
            if (!QuadOverlap(Footprint(a.box), Footprint(b.box), nrm, depth)) continue;
            Move(a, nrm * (depth + 0.002f));
        }
    }
}
