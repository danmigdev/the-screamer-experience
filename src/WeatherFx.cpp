#include "WeatherFx.h"

#include <cmath>

using namespace DirectX;

namespace
{
constexpr float kBoxHalf = 24.0f;  // rain field half extent around the camera (m)
constexpr float kBoxLow = -4.0f;   // below the camera
constexpr float kBoxHigh = 16.0f;  // above the camera
constexpr size_t kMaxDrops = 20000; // hard cap of look.rainDrops

float Saturate(float x) { return x < 0.0f ? 0.0f : (x > 1.0f ? 1.0f : x); }
float SmoothStep(float e0, float e1, float x)
{
    const float t = Saturate((x - e0) / (e1 - e0));
    return t * t * (3.0f - 2.0f * t);
}
float Luma(const XMFLOAT3& c) { return 0.3f * c.x + 0.59f * c.y + 0.11f * c.z; }
float Wrap(float v, float lo, float hi)
{
    const float w = hi - lo;
    while (v < lo) v += w;
    while (v >= hi) v -= w;
    return v;
}
} // namespace

// ---- Rain --------------------------------------------------------------------------------

float RainStreaks::Random()
{
    rng_ = rng_ * 1664525u + 1013904223u;
    return float(rng_ >> 8) / float(1u << 24);
}

void RainStreaks::Update(float dt, const XMFLOAT3& eye, const EnvironmentParams& env)
{
    fall_ = env.rainFall;
    // Camera velocity (streak stretch); a jump of more than 30 m is a camera cut.
    if (hasEye_ && dt > 0.0f)
    {
        const XMFLOAT3 v((eye.x - lastEye_.x) / dt, (eye.y - lastEye_.y) / dt, (eye.z - lastEye_.z) / dt);
        const bool cut = std::fabs(v.x * dt) + std::fabs(v.y * dt) + std::fabs(v.z * dt) > 30.0f;
        const float k = 1.0f - std::exp(-dt / 0.1f);
        camVel_ = cut ? XMFLOAT3(0, 0, 0)
                      : XMFLOAT3(camVel_.x + (v.x - camVel_.x) * k, camVel_.y + (v.y - camVel_.y) * k,
                                 camVel_.z + (v.z - camVel_.z) * k);
    }
    lastEye_ = eye;
    hasEye_ = true;

    const size_t target =
        std::min(kMaxDrops, static_cast<size_t>(Saturate(env.rain) * std::max(env.look.rainDrops, 0.0f)));
    if (drops_.size() > target) drops_.resize(target);
    while (drops_.size() < target)
    {
        Drop d;
        d.pos = XMFLOAT3(eye.x + (Random() * 2.0f - 1.0f) * kBoxHalf, eye.y + kBoxLow + Random() * (kBoxHigh - kBoxLow),
                         eye.z + (Random() * 2.0f - 1.0f) * kBoxHalf);
        d.speed = 0.8f + 0.4f * Random();
        drops_.push_back(d);
    }
    for (Drop& d : drops_)
    {
        d.pos.x += fall_.x * d.speed * dt;
        d.pos.y += fall_.y * d.speed * dt;
        d.pos.z += fall_.z * d.speed * dt;
        // Keep the field around the camera: wrap sideways, respawn at the top when below.
        float rx = Wrap(d.pos.x - eye.x, -kBoxHalf, kBoxHalf);
        float rz = Wrap(d.pos.z - eye.z, -kBoxHalf, kBoxHalf);
        float ry = d.pos.y - eye.y;
        if (ry < kBoxLow || ry > kBoxHigh)
        {
            ry = ry < kBoxLow ? kBoxHigh - Random() * 2.0f : kBoxLow + Random() * 2.0f;
            rx = (Random() * 2.0f - 1.0f) * kBoxHalf;
            rz = (Random() * 2.0f - 1.0f) * kBoxHalf;
        }
        d.pos = XMFLOAT3(eye.x + rx, eye.y + ry, eye.z + rz);
    }
}

void RainStreaks::Build(std::vector<OverlayVertex>& out, const XMFLOAT3& eye, const XMFLOAT3& target,
                        const EnvironmentParams& env, const LocalLightConstants& lights) const
{
    if (drops_.empty() || env.rain <= 0.01f) return;
    const XMVECTOR e = XMLoadFloat3(&eye);
    const XMVECTOR fwd = XMVector3Normalize(XMLoadFloat3(&target) - e);
    // Base brightness: the light of the sky (daylight grey, dark blue at night).
    const float day = 1.0f - env.lightBlend;
    const XMFLOAT3 sky(env.ambient.x + env.sunColor.x * 0.5f, env.ambient.y + env.sunColor.y * 0.5f,
                       env.ambient.z + env.sunColor.z * 0.5f);
    const XMFLOAT3 base(0.55f * day + (1.0f - day) * sky.x * 0.9f, 0.57f * day + (1.0f - day) * sky.y * 0.9f,
                        0.60f * day + (1.0f - day) * sky.z * 0.9f);
    // Streak: the drop's motion relative to the (partly tracked) camera during ~1/45 s.
    const XMVECTOR camVel = XMLoadFloat3(&camVel_);
    // Inside a fog bank the streaks fade with the bank's density at the camera (the overlay's
    // own fog is the weather's).
    const float bankHere = env.bankCount > 0 ? FogBankDensity(env.banks, env.bankCount, eye) : 0.0f;
    out.reserve(out.size() + drops_.size() * 6);
    for (const Drop& d : drops_)
    {
        const XMVECTOR p = XMLoadFloat3(&d.pos);
        const XMVECTOR rel = p - e;
        const float along = XMVectorGetX(XMVector3Dot(rel, fwd));
        if (along < 0.4f) continue;
        const float dist = XMVectorGetX(XMVector3Length(rel));
        const float fade = SmoothStep(0.5f, 2.0f, dist) * (1.0f - SmoothStep(14.0f, kBoxHalf, dist));
        if (fade <= 0.0f) continue;

        XMVECTOR s = XMVectorScale(XMVectorScale(XMLoadFloat3(&fall_), d.speed) - XMVectorScale(camVel, 0.6f),
                                   1.0f / 45.0f);
        float len = XMVectorGetX(XMVector3Length(s));
        if (len < 1e-4f) continue;
        const float clamped = std::min(std::max(len, 0.15f), 1.6f);
        s = XMVectorScale(s, clamped / len);
        // Thin quad facing the camera; distant streaks keep a minimum width and fade instead.
        const float width = std::max(0.005f, dist * 0.0011f);
        XMVECTOR side = XMVector3Cross(s, rel);
        const float sideLen = XMVectorGetX(XMVector3Length(side));
        if (sideLen < 1e-5f) continue;
        side = XMVectorScale(side, width / sideLen);

        // Local lights: drops in a headlight beam light up.
        XMFLOAT3 c = base;
        for (uint32_t k = 0; k < lights.count; ++k)
        {
            const XMFLOAT4& pr = lights.posRange[k];
            const XMVECTOR lv = XMVectorSet(pr.x, pr.y, pr.z, 0.0f) - p;
            const float ld = XMVectorGetX(XMVector3Length(lv));
            if (ld > pr.w || ld < 1e-3f) continue;
            const XMFLOAT4& dc = lights.dirCos[k];
            const float cosA = -XMVectorGetX(XMVector3Dot(lv, XMVectorSet(dc.x, dc.y, dc.z, 0.0f))) / ld;
            const float cone = SmoothStep(dc.w, lights.colorCos[k].w, cosA);
            if (cone <= 0.0f) continue;
            const float x = ld / pr.w;
            const float window = Saturate(1.0f - x * x * x * x);
            const float a = cone * window * window / (ld * ld + 1.0f) * 0.45f;
            c.x += lights.colorCos[k].x * a;
            c.y += lights.colorCos[k].y * a;
            c.z += lights.colorCos[k].z * a;
        }
        const float alpha = (0.10f + 0.10f * env.rain) * fade * (0.005f / width + 0.35f) / 1.35f * env.look.rainAlpha *
                            std::exp(-bankHere * dist);
        const XMFLOAT4 col(std::min(c.x, 1.5f), std::min(c.y, 1.5f), std::min(c.z, 1.5f), Saturate(alpha));

        const XMVECTOR h = XMVectorScale(s, 0.5f);
        OverlayVertex v[4];
        XMStoreFloat3(&v[0].pos, p - h - side);
        XMStoreFloat3(&v[1].pos, p - h + side);
        XMStoreFloat3(&v[2].pos, p + h - side);
        XMStoreFloat3(&v[3].pos, p + h + side);
        v[0].uv = XMFLOAT2(-1.0f, -1.0f);
        v[1].uv = XMFLOAT2(1.0f, -1.0f);
        v[2].uv = XMFLOAT2(-1.0f, 1.0f);
        v[3].uv = XMFLOAT2(1.0f, 1.0f);
        for (OverlayVertex& q : v) q.color = col;
        out.insert(out.end(), {v[0], v[1], v[2], v[1], v[3], v[2]});
    }
}

// ---- Lamp glows ----------------------------------------------------------------------------

void BuildLampGlows(std::vector<OverlayVertex>& out, const std::vector<CarLamp>& lamps, const XMFLOAT3& eye,
                    const EnvironmentParams& env, bool exhaust)
{
    const XMVECTOR e = XMLoadFloat3(&eye);
    // Fog and rain scatter the light into a wider halo (same energy, spread out).
    const float halo = 1.0f + env.look.glowFog * Saturate(std::max(env.fog, 0.6f * env.rain));
    const float size = env.look.glowSize * halo;
    const float spread = 1.0f / (0.4f + 0.6f * halo);
    for (const CarLamp& l : lamps)
    {
        float on = l.on;
        XMFLOAT3 rgb;
        float radius, gain;
        switch (l.kind)
        {
        case LampKind::Head:
            rgb = XMFLOAT3(1.0f, 0.93f, 0.80f);
            radius = 0.45f + 2.0f * l.size;
            gain = 0.85f;
            break;
        case LampKind::Brake:
            rgb = XMFLOAT3(1.0f, 0.10f, 0.04f);
            radius = 0.35f + 2.0f * l.size;
            gain = 0.9f;
            break;
        case LampKind::Fixture:
            // Street lamps, floodlights, tunnel lights (feat/street-lamps' and props3d's SCFX
            // fixtures): a halo around the lens while the city lamps are on. Gantry boards (the
            // course, car id 1000..1999) light their signs only.
            if (env.cityLamps <= 0.0f || (l.car >= 1000 && l.car < 2000)) continue;
            rgb = XMFLOAT3(1.0f, 0.86f, 0.66f);
            radius = 0.35f + 2.0f * l.size;
            gain = 0.55f * env.cityLamps;
            on = std::min(on, 1.0f);
            break;
        case LampKind::Exhaust:
            if (!exhaust) continue; // the effects' jet flame glows instead
            rgb = XMFLOAT3(1.0f, 0.45f, 0.10f);
            radius = 0.4f + 2.0f * l.size;
            gain = 0.8f;
            break;
        default:
            rgb = XMFLOAT3(1.0f, 0.45f, 0.10f);
            radius = 0.4f + 2.0f * l.size;
            gain = 0.8f;
            break;
        }
        if (on < 0.02f) continue;
        const XMVECTOR p = XMLoadFloat3(&l.pos);
        const XMVECTOR dir = XMLoadFloat3(&l.dir);
        const XMVECTOR toCam = e - p;
        const float dist = XMVectorGetX(XMVector3Length(toCam));
        if (dist < 0.5f) continue;
        // Lamps facing the camera are the brightest; seen from the side only a little glow.
        const float facing = Saturate(XMVectorGetX(XMVector3Dot(dir, toCam)) / dist);
        // Fixtures hang over the road and are seen from below and from the side.
        const float view = l.kind == LampKind::Fixture ? 0.45f + 0.55f * facing : 0.12f + 0.88f * facing * facing;
        float intensity = on * env.glowGain * gain * view * spread;
        radius *= size;
        if (env.bankCount > 0)
        {
            // Fog banks: a lamp inside one glows in a wide halo (the dense fog around it scatters
            // its light, same energy spread out); the bank between it and the camera dims it.
            const float local = FogBankDensity(env.banks, env.bankCount, l.pos);
            const float bankHalo = 1.0f + 2.0f * env.look.glowFog * Saturate(local / 0.12f);
            XMFLOAT3 toLamp;
            XMStoreFloat3(&toLamp, XMVectorScale(toCam, -1.0f / dist));
            const float tau = FogBankDepth(env.banks, env.bankCount, eye, toLamp, dist);
            radius *= bankHalo;
            intensity *= std::exp(-tau) * (1.0f + 0.5f * (bankHalo - 1.0f)) / (0.4f + 0.6f * bankHalo);
        }
        if (intensity < 0.01f) continue;
        OverlayVertex v[4];
        const float cx[4] = {-1, 1, -1, 1}, cy[4] = {1, 1, -1, -1};
        for (int k = 0; k < 4; ++k)
        {
            XMStoreFloat3(&v[k].pos, p + XMVectorScale(dir, 0.08f));
            v[k].uv = XMFLOAT2(cx[k], cy[k]);
            v[k].color = XMFLOAT4(rgb.x * intensity, rgb.y * intensity, rgb.z * intensity, radius);
        }
        out.insert(out.end(), {v[0], v[1], v[2], v[1], v[3], v[2]});
    }
}

// ---- Spray ---------------------------------------------------------------------------------

void BuildSprayEmitters(std::vector<SmokeEmitter>& out, const std::vector<CarLamp>& lamps, const EnvironmentParams& env)
{
    if (env.wetness < 0.05f) return;
    for (const CarLamp& l : lamps)
    {
        if (l.kind != LampKind::Brake && l.kind != LampKind::Exhaust) continue; // rear lamps: behind the rear wheels
        const float strength = env.wetness * SmoothStep(8.0f, 45.0f, l.speed) * 0.7f;
        if (strength < 0.02f) continue;
        SmokeEmitter s;
        s.pos = XMFLOAT3(l.pos.x + l.dir.x * 0.3f, l.pos.y - 0.55f, l.pos.z + l.dir.z * 0.3f);
        // The rear lamps face backwards: the car moves along -dir.
        s.vel = XMFLOAT3(-l.dir.x * l.speed * 0.6f, 1.2f, -l.dir.z * l.speed * 0.6f);
        s.strength = strength;
        out.push_back(s);
    }
}

XMFLOAT4 ParticleLight(const EnvironmentParams& env)
{
    const XMFLOAT3 lit(env.ambient.x + env.sunColor.x * 0.6f, env.ambient.y + env.sunColor.y * 0.6f,
                       env.ambient.z + env.sunColor.z * 0.6f);
    const float t = env.lightBlend;
    return XMFLOAT4(1.0f + (std::min(lit.x * 1.15f, 1.0f) - 1.0f) * t, 1.0f + (std::min(lit.y * 1.15f, 1.0f) - 1.0f) * t,
                    1.0f + (std::min(lit.z * 1.15f, 1.0f) - 1.0f) * t, 1.0f);
}
