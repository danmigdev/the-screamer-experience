// Jet scorch: heat from a jet's exhaust on the cars behind it (CarDamage, declared in Damage.h;
// scene hooks in src/ScreamerScorch.cpp, the look in shaders/Damage.hlsli).
//
// Plume, per jet and tick: from the nozzle (the effects' disc fit) along its axis. The flame level
// follows the throttle like the effects' flame (0.05 s up, 0.15 s down); visible flame
// R x (2.2 + 8 level) (Bullet: 0.8 m idle .. 3.7 m full), hot gas reaching 1.6 x flame + 0.6 m
// (1.9 .. 6.5 m), intensity 0.3 + 0.7 level. Across the jet a Gaussian of half-width (1/e)
// R + 0.15 x, the axis rising 0.02 x^2 m (at most 0.5 m: the hot gas is buoyant); along it full
// over the first 35% of the flame, then 1 / (1 + ((x - x0) / (0.5 flame + 0.3))^2), faded out over
// the last quarter of the reach. On a surface: x (0.3 + 0.7 cos) facing the flow, 0.3 (1 + cos)
// turned away from it; x exp(-d / 0.9 m) d metres behind the car's first surface along the jet (a
// shadow map of its original body triangles in the jet's frame: the gas wraps over the body and
// cools on the way).
//
// Surface heat follows a rising flux in 0.6 s and cools with 6 s (the slow decay: passes through
// the jet a few seconds apart add up). Paint chars where the hot gas meets a panel that is already
// hot: char dose += 0.6 / s x (min(heat, flux) - 0.12) (a warm panel or a brief pass takes no harm;
// nothing more once out of the jet). Glass: soot += 0.35 / s x flux x (1 - soot). The doses stay
// until a repair. Fixed 30 Hz ticks of the absolute time: the same poses and times give the same
// doses (no random numbers, no wall clock).

#include "Damage.h"

#include <algorithm>
#include <cfloat>
#include <cmath>
#include <cstdio>

using namespace DirectX;

namespace
{
constexpr double kTick = 1.0 / 30.0;   // heat clock (s)
constexpr int64_t kMaxTicks = 8;       // per Heat() call: after a hitch the older ticks are dropped
constexpr float kRange = 15.0f;        // cars farther than this from a nozzle (or ahead of it) are not tested
constexpr float kLevelUp = 0.05f, kLevelDown = 0.15f; // flame level time constants (s), as the effects'
constexpr float kFlameBase = 2.2f, kFlameGain = 8.0f; // flame length in nozzle radii: idle, gain
constexpr float kReachScale = 1.6f, kReachAdd = 0.6f; // hot gas beyond the visible flame
constexpr float kSpread = 0.15f;       // plume half-width growth per metre
constexpr float kRise = 0.02f, kRiseMax = 0.5f; // buoyancy: axis rise (m) per m^2, at most
constexpr float kCore = 0.35f;         // full heat over this share of the flame
constexpr float kHeatUp = 0.6f, kCoolDown = 6.0f; // surface heat time constants (s)
constexpr float kCharStart = 0.12f, kCharRate = 0.6f; // paint: harmless below, dose per s per unit above
constexpr float kSootRate = 0.35f;     // glass: soot per s at flux 1
constexpr float kExposedFlux = 0.02f;  // a car counts as exposed above this peak flux
constexpr float kShadowCell = 0.08f;   // shadow map along the jet: cell (m)
constexpr int kShadowN = 112;          // cells per side (8.96 m)
constexpr float kShadowSkin = 0.12f, kShadowFade = 0.9f; // m: tolerance, heat / e per metre behind
constexpr double kRepackEvery = 0.1;   // s: dose bits repacked at most this often per car

XMFLOAT3 Add(XMFLOAT3 a, XMFLOAT3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
XMFLOAT3 Sub(XMFLOAT3 a, XMFLOAT3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
XMFLOAT3 Mul(XMFLOAT3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
float Dot(XMFLOAT3 a, XMFLOAT3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
XMFLOAT3 Cross(XMFLOAT3 a, XMFLOAT3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
float Length(XMFLOAT3 a) { return std::sqrt(Dot(a, a)); }
XMFLOAT3 Normalize(XMFLOAT3 a, XMFLOAT3 fallback)
{
    const float l = Length(a);
    return l > 1e-12f ? Mul(a, 1.0f / l) : fallback;
}
float Clamp01(float v) { return v < 0.0f ? 0.0f : (v > 1.0f ? 1.0f : v); }
float Smoothstep01(float x)
{
    x = Clamp01(x);
    return x * x * (3.0f - 2.0f * x);
}
uint32_t Quantize(float dose) { return static_cast<uint32_t>(Clamp01(dose) * float(CarDamage::kScorchLevels) + 0.5f); }
} // namespace

uint32_t CarDamage::ScorchBits(const Car& c, uint32_t v)
{
    return v < c.dose.size() ? Quantize(c.dose[v]) << kScorchShift : 0u;
}

void CarDamage::RepackScorch(size_t car)
{
    const Car& c = cars_[car];
    DeformInstance& inst = set_.instances[car];
    DeformVertex* rec = &set_.vertices[inst.offset];
    constexpr uint32_t mask = kScorchLevels << (24u + kScorchShift);
    for (uint32_t v = 0; v < inst.vertexCount; ++v) rec[v].damage = (rec[v].damage & ~mask) | (ScorchBits(c, v) << 24u);
    ++inst.version;
}

void CarDamage::Heat(const std::vector<DamagePlume>& plumes, const std::vector<DamageCarPose>& poses, double time)
{
    if (!Ready() || !heatOn_) return;
    LARGE_INTEGER q0, q1, f;
    QueryPerformanceCounter(&q0);
    if (heatStats_.size() != cars_.size()) heatStats_.resize(cars_.size());
    if (jetLevel_.size() != cars_.size()) jetLevel_.assign(cars_.size(), 0.0f);
    if (heatFlux_.size() != set_.vertices.size()) heatFlux_.assign(set_.vertices.size(), 0.0f);

    // Tick k covers ((k - 1) / 30, k / 30]: every tick up to `time`, once.
    const int64_t target = static_cast<int64_t>(std::floor(time / kTick + 1e-6));
    if (heatTick_ == INT64_MIN || target < heatTick_) heatTick_ = target; // first call, or time went back
    if (target - heatTick_ > kMaxTicks)
    {
        heatCounters_.skippedTicks += static_cast<uint64_t>(target - heatTick_ - kMaxTicks);
        heatTick_ = target - kMaxTicks;
    }
    while (heatTick_ < target)
    {
        HeatTick(plumes, poses, static_cast<float>(kTick));
        ++heatTick_;
        ++heatCounters_.ticks;
    }

    // Records: the dose bits, at most 10 times a second per car (each repack is a new version of
    // the car's records: uploaded again, its BLAS rebuilt).
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        Car& c = cars_[k];
        if (!c.shade || time - c.shadeAt < kRepackEvery) continue;
        RepackScorch(k);
        c.shade = false;
        c.shadeAt = time;
        ++heatCounters_.repacks;
    }
    QueryPerformanceCounter(&q1);
    QueryPerformanceFrequency(&f);
    const double ms = double(q1.QuadPart - q0.QuadPart) * 1000.0 / double(f.QuadPart);
    heatCounters_.ms += ms;
    heatCounters_.maxMs = std::max(heatCounters_.maxMs, ms);
}

void CarDamage::HeatTick(const std::vector<DamagePlume>& plumes, const std::vector<DamageCarPose>& poses, float dt)
{
    // Flame level of each jet (the effects' smoothing of the throttle).
    for (const DamagePlume& p : plumes)
    {
        if (p.car >= jetLevel_.size()) continue;
        float& level = jetLevel_[p.car];
        const float throttle = Clamp01(p.throttle);
        const float tau = throttle > level ? kLevelUp : kLevelDown;
        level += (throttle - level) * (1.0f - std::exp(-dt / tau));
        heatCounters_.maxLevel = std::max(heatCounters_.maxLevel, level);
        if (level >= 0.9f) heatCounters_.fullThrust += dt;
    }

    // Flux on the cars near a jet.
    heatTested_.assign(cars_.size(), 0);
    for (const DamagePlume& p : plumes)
        for (size_t k = 0; k < cars_.size() && k < poses.size(); ++k)
            if (k != p.car && p.car < jetLevel_.size()) PlumeFlux(k, p, jetLevel_[p.car], poses[k]);

    // Surface heat, char and soot on the cars that are hot or were reached.
    const float eUp = std::exp(-dt / kHeatUp), eDown = std::exp(-dt / kCoolDown);
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        Car& c = cars_[k];
        const bool tested = heatTested_[k] != 0;
        if (!tested && !c.hot) continue;
        const Model& m = ModelOf(k);
        const uint32_t n = m.vertexCount;
        if (c.heat.size() != n)
        {
            c.heat.assign(n, 0.0f);
            c.dose.assign(n, 0.0f);
        }
        const float* flux = &heatFlux_[set_.instances[k].offset];
        float maxHeat = 0.0f, maxFlux = 0.0f, maxChar = 0.0f, maxSoot = 0.0f;
        bool changed = false;
        for (uint32_t v = 0; v < n; ++v)
        {
            const float F = tested ? flux[v] : 0.0f;
            float H = c.heat[v];
            H = F + (H - F) * (F > H ? eUp : eDown);
            if (H < 1e-4f) H = 0.0f;
            c.heat[v] = H;
            const float before = c.dose[v];
            float d = before;
            if (m.glass[v])
            {
                if (F > 0.0f) d = std::min(1.0f, d + kSootRate * F * dt * (1.0f - d));
                maxSoot = std::max(maxSoot, d);
            }
            else
            {
                const float hot = std::min(H, F); // the gas on a panel already hot
                if (hot > kCharStart) d = std::min(1.0f, d + kCharRate * (hot - kCharStart) * dt);
                maxChar = std::max(maxChar, d);
            }
            if (d != before)
            {
                c.dose[v] = d;
                changed |= Quantize(d) != Quantize(before);
            }
            maxHeat = std::max(maxHeat, H);
            maxFlux = std::max(maxFlux, F);
        }
        c.hot = maxHeat > 0.0f;
        HeatCarStats& s = heatStats_[k];
        if (maxFlux > kExposedFlux) s.exposed += dt;
        s.fluence += double(maxFlux) * dt;
        s.maxFlux = std::max(s.maxFlux, maxFlux);
        s.maxHeat = std::max(s.maxHeat, maxHeat);
        s.maxChar = std::max(s.maxChar, maxChar);
        s.maxSoot = std::max(s.maxSoot, maxSoot);
        if (changed)
        {
            MarkDamaged(k); // the car's draws take its records from now on (no dents: rest shape)
            c.shade = true;
        }
    }
}

bool CarDamage::PlumeFlux(size_t k, const DamagePlume& pl, float level, const DamageCarPose& pose)
{
    const Model& m = ModelOf(k);
    const uint32_t n = m.vertexCount;
    if (n == 0 || m.rayTris.empty()) return false;
    const float flame = pl.radius * (kFlameBase + kFlameGain * level);
    const float reach = kReachScale * flame + kReachAdd;
    const float intensity = 0.3f + 0.7f * level;

    // Cheap tests in world space on the car's bounding sphere: within 15 m of the nozzle and not
    // ahead of it (tested), then within the plume's reach.
    const XMMATRIX body = XMLoadFloat4x4(&pose.body);
    const XMFLOAT3 cm = Mul(Add(m.lo, m.hi), 0.5f);
    const float br = 0.5f * Length(Sub(m.hi, m.lo));
    XMFLOAT3 cw;
    XMStoreFloat3(&cw, XMVector3TransformCoord(XMLoadFloat3(&cm), body));
    const XMFLOAT3 d = Sub(cw, pl.origin);
    const float along = Dot(d, pl.axis);
    if (Length(d) - br > kRange || along + br < 0.0f) return false;
    ++heatStats_[k].ticks;
    ++heatCounters_.carTests;
    const float lateral = Length(Sub(d, Mul(pl.axis, along)));
    if (along - br > reach || lateral - br > 2.5f * (pl.radius + kSpread * reach) + kRiseMax) return false;

    // The jet in the car's model space (rigid body matrix), and a frame across it.
    XMVECTOR det;
    const XMMATRIX inv = XMMatrixInverse(&det, body);
    if (XMVectorGetX(det) == 0.0f) return false;
    XMFLOAT3 o, a, up;
    XMStoreFloat3(&o, XMVector3TransformCoord(XMLoadFloat3(&pl.origin), inv));
    XMStoreFloat3(&a, XMVector3Normalize(XMVector3TransformNormal(XMLoadFloat3(&pl.axis), inv)));
    XMStoreFloat3(&up, XMVector3Normalize(XMVector3TransformNormal(XMVectorSet(0.0f, 1.0f, 0.0f, 0.0f), inv)));
    XMFLOAT3 e1 = Cross(up, a);
    if (Length(e1) < 1e-3f) e1 = Cross(XMFLOAT3(1.0f, 0.0f, 0.0f), a);
    e1 = Normalize(e1, XMFLOAT3(1.0f, 0.0f, 0.0f));
    const XMFLOAT3 e2 = Cross(a, e1);

    // Shadow map along the jet: the depth (along the axis) of the first surface of the original
    // body triangles over a grid across it, centred on the car.
    constexpr float half = 0.5f * kShadowN * kShadowCell;
    const XMFLOAT3 oc = Sub(cm, o);
    const float u0 = Dot(oc, e1) - half, w0 = Dot(oc, e2) - half;
    shadowDepth_.assign(size_t(kShadowN) * kShadowN, FLT_MAX);
    for (size_t t = 0; t + 2 < m.rayTris.size(); t += 3)
    {
        float pu[3], pw[3], px[3];
        for (int j = 0; j < 3; ++j)
        {
            const XMFLOAT3 q = Sub(m.rayTris[t + j], o);
            pu[j] = (Dot(q, e1) - u0) / kShadowCell;
            pw[j] = (Dot(q, e2) - w0) / kShadowCell;
            px[j] = Dot(q, a);
        }
        const float area = (pu[1] - pu[0]) * (pw[2] - pw[0]) - (pu[2] - pu[0]) * (pw[1] - pw[0]);
        if (std::fabs(area) < 1e-6f) continue; // edge-on to the jet
        const int iu0 = std::max(0, int(std::floor(std::min({pu[0], pu[1], pu[2]}))));
        const int iu1 = std::min(kShadowN - 1, int(std::floor(std::max({pu[0], pu[1], pu[2]}))));
        const int iw0 = std::max(0, int(std::floor(std::min({pw[0], pw[1], pw[2]}))));
        const int iw1 = std::min(kShadowN - 1, int(std::floor(std::max({pw[0], pw[1], pw[2]}))));
        const float inv2 = 1.0f / area;
        for (int iw = iw0; iw <= iw1; ++iw)
            for (int iu = iu0; iu <= iu1; ++iu)
            {
                const float cu = iu + 0.5f, cv = iw + 0.5f;
                const float b0 = ((pu[1] - cu) * (pw[2] - cv) - (pu[2] - cu) * (pw[1] - cv)) * inv2;
                const float b1 = ((pu[2] - cu) * (pw[0] - cv) - (pu[0] - cu) * (pw[2] - cv)) * inv2;
                const float b2 = 1.0f - b0 - b1;
                if (b0 < -1e-4f || b1 < -1e-4f || b2 < -1e-4f) continue;
                float& cell = shadowDepth_[size_t(iw) * kShadowN + iu];
                cell = std::min(cell, b0 * px[0] + b1 * px[1] + b2 * px[2]);
            }
    }

    // Flux per vertex (deformed position and normal of the records).
    const DeformInstance& inst = set_.instances[k];
    const DeformVertex* rec = &set_.vertices[inst.offset];
    float* flux = &heatFlux_[inst.offset];
    if (!heatTested_[k])
    {
        std::fill(flux, flux + n, 0.0f);
        heatTested_[k] = 1;
    }
    heatCounters_.vertexEvals += n;
    const float x0 = kCore * flame, xs = 0.5f * flame + 0.3f, fade0 = 0.75f * reach;
    float nearest = FLT_MAX;
    for (uint32_t v = 0; v < n; ++v)
    {
        const XMFLOAT3 q = Sub(rec[v].pos, o);
        const float x = Dot(q, a);
        if (x <= 0.0f || x >= reach) continue;
        const XMFLOAT3 qr = Sub(q, Mul(up, std::min(kRiseMax, kRise * x * x)));
        const XMFLOAT3 radial = Sub(qr, Mul(a, Dot(qr, a)));
        const float r2 = Dot(radial, radial);
        const float sigma = pl.radius + kSpread * x;
        const float s2 = sigma * sigma;
        if (r2 > 6.25f * s2) continue;
        const float across = std::exp(-r2 / s2);
        const float tx = (x - x0) / xs;
        float alongF = x <= x0 ? 1.0f : 1.0f / (1.0f + tx * tx);
        if (x > fade0) alongF *= 1.0f - Smoothstep01((x - fade0) / (reach - fade0));
        // Facing the flow: along the axis, spreading a little outwards.
        const float rl = std::sqrt(r2);
        const XMFLOAT3 flow = rl > 1e-4f ? Normalize(Add(a, Mul(radial, kSpread / rl)), a) : a;
        const float cosI = -Dot(rec[v].normal, flow);
        const float facing = cosI >= 0.0f ? 0.3f + 0.7f * std::min(cosI, 1.0f) : 0.3f * (1.0f + std::max(cosI, -1.0f));
        // Behind the first surface along the jet: the gas wraps over the body and cools.
        float shade = 1.0f;
        const int iu = int(std::floor((Dot(q, e1) - u0) / kShadowCell));
        const int iw = int(std::floor((Dot(q, e2) - w0) / kShadowCell));
        if (iu >= 0 && iw >= 0 && iu < kShadowN && iw < kShadowN)
        {
            const float front = shadowDepth_[size_t(iw) * kShadowN + iu];
            const float behind = front < FLT_MAX ? x - front - kShadowSkin : 0.0f;
            if (behind > 0.0f) shade = std::exp(-behind / kShadowFade);
        }
        const float F = intensity * alongF * across * facing * shade;
        if (F <= 1e-5f) continue;
        flux[v] += F;
        nearest = std::min(nearest, Length(q));
    }
    if (nearest < FLT_MAX) heatStats_[k].nearest = std::min(heatStats_[k].nearest, nearest);
    return true;
}

std::string CarDamage::DescribeHeat(size_t car) const
{
    if (car >= cars_.size() || models_.empty()) return "no such car\n";
    const Car& c = cars_[car];
    const Model& m = ModelOf(car);
    const HeatCarStats s = car < heatStats_.size() ? heatStats_[car] : HeatCarStats{};
    // Area per vertex: a third of each body face around it (lamp overlays left out; the inner skin
    // behind the body faces faces away from any jet and takes no dose).
    double tinted = 0.0, charred = 0.0, sooted = 0.0;
    float heat = 0.0f, charMax = 0.0f, sootMax = 0.0f;
    for (uint32_t t = 0; t < m.bodyTris; ++t)
    {
        const uint32_t* tv = &m.tris[size_t(t) * 3];
        const float area = 0.5f * Length(Cross(Sub(m.rest[tv[1]], m.rest[tv[0]]), Sub(m.rest[tv[2]], m.rest[tv[0]])));
        for (int j = 0; j < 3; ++j)
        {
            const uint32_t v = tv[j];
            const float d = v < c.dose.size() ? c.dose[v] : 0.0f;
            if (m.glass[v])
            {
                if (d >= 0.1f) sooted += area / 3.0f;
            }
            else
            {
                if (d >= 0.1f) tinted += area / 3.0f;
                if (d >= 0.6f) charred += area / 3.0f;
            }
        }
    }
    for (uint32_t v = 0; v < c.dose.size() && v < m.vertexCount; ++v)
    {
        heat = std::max(heat, c.heat[v]);
        if (m.glass[v]) sootMax = std::max(sootMax, c.dose[v]);
        else charMax = std::max(charMax, c.dose[v]);
    }
    char line[512];
    snprintf(line, sizeof(line),
             "car %zu (model %zu): jet scorch - tested %.1f s, exposed %.2f s, fluence %.2f s, peak flux %.2f, peak heat "
             "%.2f, nearest %.2f m; now heat %.2f, char max %.2f (tinted %.2f m2, charred %.2f m2), soot max %.2f (%.2f "
             "m2 of glass)\n",
             car, car % models_.size(), double(s.ticks) * kTick, s.exposed, s.fluence, s.maxFlux, s.maxHeat,
             s.nearest < 1e8f ? s.nearest : -1.0f, heat, charMax, tinted, charred, sootMax, sooted);
    return line;
}
