#include "Cockpit.h"
#include "CarFinish.h"

#include "Environment.h" // LocalLightConstants (AppendCockpitLight)

#include <cmath>
#include <cstring>
#include <fstream>

using namespace DirectX;

namespace
{
constexpr uint32_t kMaxAtlasRows = 16384; // D3D12 texture height limit: one atlas page (256 wide)
constexpr uint32_t kMaxAtlasPages = 4;     // pages side by side (Renderer::CreateAtlas, Scene.hlsl AtlasTexel)

float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
float Smooth(float current, float target, float dt, float tau) { return current + (target - current) * (1.0f - std::exp(-dt / tau)); }

XMVECTOR Load3(const XMFLOAT3& v) { return XMLoadFloat3(&v); }
XMVECTOR Load3(const float* p) { return XMVectorSet(p[0], p[1], p[2], 0.0f); }

// Rotation about an axis through a pivot (model space), row vectors.
XMMATRIX AboutPivot(XMVECTOR pivot, XMVECTOR axis, float angle)
{
    return XMMatrixTranslationFromVector(-pivot) * XMMatrixRotationNormal(XMVector3Normalize(axis), angle) *
           XMMatrixTranslationFromVector(pivot);
}

// Segment frame: canonical +Y (0..length) from A towards B, X across (from the pole), as rows.
XMMATRIX SegmentMatrix(XMVECTOR a, XMVECTOR b, XMVECTOR pole)
{
    const XMVECTOR y = XMVector3Normalize(b - a);
    XMVECTOR x = XMVector3Cross(y, pole);
    if (XMVectorGetX(XMVector3LengthSq(x)) < 1e-12f) x = XMVector3Cross(y, XMVectorSet(0, 0, 1, 0));
    x = XMVector3Normalize(x);
    const XMVECTOR z = XMVector3Cross(x, y);
    XMMATRIX m;
    m.r[0] = XMVectorSetW(x, 0.0f);
    m.r[1] = XMVectorSetW(y, 0.0f);
    m.r[2] = XMVectorSetW(z, 0.0f);
    m.r[3] = XMVectorSetW(a, 1.0f);
    return m;
}

// Two-bone IK: elbow from shoulder S, wrist W, lengths, pole direction. Returns the elbow and the
// wrist actually reached (= W unless out of reach).
void TwoBone(XMVECTOR s, XMVECTOR w, float l1, float l2, XMVECTOR pole, XMVECTOR& elbow, XMVECTOR& reached)
{
    const XMVECTOR d = w - s;
    const float dist = XMVectorGetX(XMVector3Length(d));
    const float dc = Clamp(dist, std::fabs(l1 - l2) + 1e-3f, l1 + l2 - 1e-3f);
    const XMVECTOR dir = dist > 1e-6f ? d / dist : XMVectorSet(0, 0, -1, 0);
    const float a = (l1 * l1 - l2 * l2 + dc * dc) / (2.0f * dc);
    const float h = std::sqrt(std::max(l1 * l1 - a * a, 0.0f));
    XMVECTOR perp = pole - dir * XMVectorGetX(XMVector3Dot(pole, dir));
    perp = XMVectorGetX(XMVector3LengthSq(perp)) < 1e-12f ? XMVectorSet(0, -1, 0, 0) : XMVector3Normalize(perp);
    elbow = s + dir * a + perp * h;
    reached = s + dir * dc;
}

// Gearbox as the HUD's (ScreamerScene telemetry): six gears by speed, revs within the gear.
void GearAndRpm(float kmh, int& gear, float& rpm)
{
    static const float kGearTop[] = {75.0f, 120.0f, 165.0f, 210.0f, 255.0f, 1000.0f};
    int g = 0;
    while (g < 5 && kmh > kGearTop[g]) ++g;
    const float lo = g == 0 ? 0.0f : kGearTop[g - 1] * 0.75f;
    const float hi = g == 5 ? 320.0f : kGearTop[g];
    const float r01 = Clamp((kmh - lo) / std::max(1.0f, hi - lo), 0.0f, 1.0f);
    gear = g + 1;
    rpm = 1000.0f + 7000.0f * r01; // idle 1000, the red line (8000) at the top of each gear
}
} // namespace

WiperTiming WiperTiming::ForRain(float rain)
{
    WiperTiming w;
    if (rain < 0.02f) w.mode = 0;
    else if (rain < 0.3f) { w.mode = 1; w.half = 0.6f; w.pause = 3.2f - 6.0f * rain; }
    else if (rain < 0.65f) { w.mode = 2; w.half = 0.55f; w.pause = 0.0f; }
    else { w.mode = 3; w.half = 0.36f; w.pause = 0.0f; }
    return w;
}

float WiperTiming::Angle01(float time) const
{
    // The linkage moves the blade sinusoidally: up in `half` seconds, down in `half`, then rests.
    if (time < 0.0f) return 0.0f;
    constexpr float kPi = 3.14159265f;
    if (time < half) return 0.5f - 0.5f * std::cos(kPi * time / half);
    if (time < 2.0f * half) return 0.5f + 0.5f * std::cos(kPi * (time - half) / half);
    return 0.0f;
}

bool Cockpits::Load(const std::wstring& path, std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                    std::vector<uint8_t>& atlas, UINT atlasW, UINT& atlasH)
{
    std::ifstream f(path, std::ios::binary);
    if (!f) return false;
    std::vector<uint8_t> d((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    size_t o = 0;
    auto take = [&](void* dst, size_t n) {
        if (o + n > d.size()) return false;
        std::memcpy(dst, d.data() + o, n);
        o += n;
        return true;
    };
    char magic[4];
    uint32_t head[6];
    if (!take(magic, 4) || std::memcmp(magic, "SCKP", 4) != 0 || !take(head, sizeof(head)) || head[0] < 1 ||
        head[0] > 2)
    {
        LogWarn("Cockpit file %s: unsupported (re-run tools/cockpit3d.py)", WideToUtf8(path).c_str());
        return false;
    }
    const uint32_t modelCount = head[1], partCount = head[2], vertexCount = head[3], indexCount = head[4], rows = head[5];
    if (modelCount > 64 || partCount > 4096 || atlasW != 256)
    {
        LogWarn("Cockpit file %s: bad header", WideToUtf8(path).c_str());
        return false;
    }
    std::vector<CockpitModel> models(modelCount);
    for (CockpitModel& m : models)
    {
        float v[64];
        if (!take(v, sizeof(v))) return false;
        m.eye = XMFLOAT3(v[0], v[1], v[2]);
        m.pitch = v[3];
        m.fov = v[4];
        m.wiperNormal = XMFLOAT3(v[5], v[6], v[7]);
        m.wiperCount = v[8];
        m.wiperSweep = v[9];
        m.wiperR0 = v[10];
        m.wiperR1 = v[11];
        m.wiperPivotA = XMFLOAT3(v[12], v[13], v[14]);
        m.wiperPivotB = XMFLOAT3(v[15], v[16], v[17]);
        m.wiperPark = XMFLOAT3(v[18], v[19], v[20]);
        m.hip = XMFLOAT3(v[21], v[22], v[23]);
        m.shoulderL = XMFLOAT3(v[24], v[25], v[26]);
        m.shoulderR = XMFLOAT3(v[27], v[28], v[29]);
        m.upperLen = v[30];
        m.foreLen = v[31];
        m.poleL = XMFLOAT3(v[32], v[33], v[34]);
        m.wheelCentre = XMFLOAT3(v[35], v[36], v[37]);
        m.wheelAxis = XMFLOAT3(v[38], v[39], v[40]);
        m.steerRatio = v[41];
        m.wheelMax = v[42];
        m.wristL = XMFLOAT3(v[43], v[44], v[45]);
        m.wristR = XMFLOAT3(v[46], v[47], v[48]);
        m.speedFull = v[49];
        m.rpmFull = v[50];
        m.redline = v[51];
        if (head[0] >= 2)
        {
            m.dashLight = XMFLOAT3(v[54], v[55], v[56]);
            m.dashLightDir = XMFLOAT3(v[57], v[58], v[59]);
            m.dashLightColor = XMFLOAT3(v[60], v[61], v[62]);
            m.dashLightRange = v[63];
        }
        // Lighting's flat warm cockpit fill (feat/lighting-tuning): full for version 1 (the picture on
        // a relief, nothing else lights it), 0.4 for version 2 (dial glow, lamps, instrument light).
        m.cabinFill = head[0] >= 2 ? 0.4f : 1.0f;
    }
    const uint32_t vertexBase = static_cast<uint32_t>(vertices.size());
    const uint32_t indexBase = static_cast<uint32_t>(indices.size());
    for (uint32_t i = 0; i < partCount; ++i)
    {
        char name[32];
        uint32_t u[4];
        CockpitPart p;
        if (!take(name, 32) || !take(u, sizeof(u)) || !take(p.p, sizeof(p.p))) return false;
        if (u[0] >= modelCount || u[2] + u[3] > indexCount) return false;
        p.kind = u[1];
        p.mesh.indexStart = indexBase + u[2];
        p.mesh.indexCount = u[3];
        models[u[0]].parts.push_back(p);
        models[u[0]].valid = true;
    }
    std::vector<Vertex> v(vertexCount);
    std::vector<uint32_t> idx(indexCount);
    std::vector<uint8_t> texels(size_t(rows) * 256 * 4);
    if (!take(v.data(), v.size() * sizeof(Vertex)) || !take(idx.data(), idx.size() * 4) ||
        !take(texels.data(), texels.size()))
    {
        LogWarn("Cockpit file %s is truncated", WideToUtf8(path).c_str());
        return false;
    }
    for (uint32_t k : idx)
        if (k >= vertexCount) return false;
    // Texels below the scene's atlas, if there is room in its page; else from the next 16384-row
    // page (the renderer uploads a taller atlas as pages side by side, which Scene.hlsl's
    // AtlasTexel reads: integration's tracks fill 13-14k rows of page 0); else the dashboard
    // keeps its vertex colours.
    uint32_t start = atlasH;
    if (start % kMaxAtlasRows + rows > kMaxAtlasRows) start = (start / kMaxAtlasRows + 1) * kMaxAtlasRows;
    const bool room = rows <= kMaxAtlasRows && start + rows <= kMaxAtlasRows * kMaxAtlasPages;
    const uint32_t texelBase = start * 256;
    for (Vertex& x : v)
    {
        const uint32_t pattern = x.pattern & 0xFFu;
        if (pattern != kPatternAtlas && pattern != kPatternAtlasAlpha) continue;
        if (room) x.texBase += texelBase;
        else x.pattern = (x.pattern & ~0xFFu) | kPatternFlat;
    }
    if (room)
    {
        atlas.resize(size_t(start) * 256 * 4, 0); // the rest of the scene's last page left empty
        atlas.insert(atlas.end(), texels.begin(), texels.end());
        if (start > atlasH) LogInfo("Cockpit: texture rows from atlas page %u (row %u)", start / kMaxAtlasRows, start);
        atlasH = start + rows;
    }
    else
    {
        LogWarn("Cockpit: no room for %u texture rows in the atlas (%u rows): flat dashboards", rows, atlasH);
    }
    vertices.insert(vertices.end(), v.begin(), v.end());
    for (uint32_t k : idx) indices.push_back(k + vertexBase);
    models_ = std::move(models);
    LogInfo("Cockpits: %u car models, %u parts, %u vertices, %u triangles, %u atlas rows, version %u (%s)", modelCount,
            partCount, vertexCount, indexCount / 3, rows, head[0], WideToUtf8(path).c_str());
    return true;
}

void AppendCockpitDraws(const CockpitModel& cm, const DrawItem& body, std::vector<DrawItem>& draws)
{
    for (const CockpitPart& p : cm.parts)
    {
        DrawItem d = body;
        d.mesh = p.mesh;
        d.reflect = 0.0f;
        d.cabin = XMFLOAT4(0, 0, 0, 0);
        d.flags = kDrawHidden;
        // w < 0: cabin part; -w = share of the flat instrument fill at dusk / night (Scene.hlsl).
        d.extra = XMFLOAT4(0, 0, 0, -cm.cabinFill);
        if (cm.shadedTrim || carFinish::FinishShell(body.extra.x))
        {
            if (p.kind == kCockpitStatic || (cm.shadedTrim && p.kind == kCockpitDriver))
            {
                // Reference seat depth and window opening in the rest frame.
                d.extra.x = carFinish::kFinishCabin;
                d.extra.y = cm.eye.z;
                d.cabin = XMFLOAT4(body.cabin.x, body.cabin.y, body.cabin.w, 0.0f);
            }
            if (p.kind == kCockpitUpperL || p.kind == kCockpitUpperR ||
                p.kind == kCockpitForeL || p.kind == kCockpitForeR)
                d.extra.x = carFinish::kFinishSleeve;
            if (p.kind == kCockpitWheel)
            {
                d.extra = XMFLOAT4(carFinish::kFinishWheel, cm.wheelAxis.y, cm.wheelAxis.z, -cm.cabinFill);
                d.cabin = XMFLOAT4(cm.wheelCentre.x, cm.wheelCentre.y, cm.wheelCentre.z, 0.0f);
            }
        }
        d.tint = XMFLOAT4(1, 1, 1, 1);
        draws.push_back(d);
    }
}

void AnimateCockpit(const CockpitModel& cm, CockpitAnim& a, const CockpitInput& in, const WiperTiming& wipers)
{
    const float dt = in.dt;
    const XMMATRIX body = XMLoadFloat4x4(&in.body);
    const float y = XMVectorGetY(body.r[3]);
    // The local lights switch immediately. Indirect light through the
    // windows fades as the cabin passes the tunnel mouth.
    const float cover = in.inTunnel ? 1.0f : 0.0f;
    if (!a.started)
    {
        a = CockpitAnim{};
        a.started = true;
        a.cover = cover;
        a.prevY = y;
        a.speedKmh = in.kmh;
        if (in.rpm01 < 0.0f) GearAndRpm(in.kmh, a.gear, a.rpm);
        a.aux = Clamp(0.3f + in.aLong / 14.0f, 0.05f, 1.0f);
        a.wiperTime = wipers.mode > 0 ? std::fmod(in.phase, 2.0f * wipers.half + wipers.pause) : -1.0f;
    }
    else
    {
        a.cover = Smooth(a.cover, cover, dt, 0.12f);
    }
    // Needles: speed, revs from the gearbox, the single seater's boost pressure from the throttle.
    if (in.rpm01 >= 0.0f)
    {
        // The live engine already eases towards its target while the car and scene clock stand still.
        a.gear = in.gear;
        a.rpm = cm.redline * in.rpm01;
    }
    else
    {
        float rpm = 1000.0f;
        GearAndRpm(in.kmh, a.gear, rpm);
        if (dt > 0.0f) a.rpm = Smooth(a.rpm, rpm, dt, 0.07f);
    }
    if (dt > 0.0f)
    {
        a.speedKmh = Smooth(a.speedKmh, in.kmh, dt, 0.12f);
        a.aux = Smooth(a.aux, Clamp(0.3f + in.aLong / 14.0f, 0.05f, 1.0f), dt, 0.35f);
    }
    // Wipers: run while it rains; when it stops, the blades finish their sweep and park.
    const float cycle = 2.0f * wipers.half + wipers.pause;
    if (dt > 0.0f)
    {
        if (a.wiperTime >= 0.0f)
        {
            a.wiperTime += dt;
            if (a.wiperTime >= cycle)
                a.wiperTime = wipers.mode > 0 ? std::fmod(a.wiperTime, cycle) : -1.0f;
            else if (wipers.mode == 0 && a.wiperTime >= 2.0f * wipers.half)
                a.wiperTime = -1.0f;
        }
        else if (wipers.mode > 0)
        {
            a.wiperTime = 0.0f;
        }
        a.wiperAngle = wipers.Angle01(a.wiperTime);
        // Drops creep up the windscreen and back along the side windows above ~30 km/h.
        a.flow += std::max(0.0f, in.speed - 8.0f) * 0.02f * dt;
        if (a.flow > 1000.0f) a.flow -= 1000.0f;
    }
    // Head: a damped spring towards the offset the g-forces push it to (model space: +X = left,
    // +Z = back): outwards in corners, forwards under braking, down over crests.
    if (dt > 0.0f)
    {
        const float vy = (y - a.prevY) / dt;
        const float ay = Clamp((vy - a.prevVy) / dt, -40.0f, 40.0f);
        a.prevY = y;
        a.prevVy = vy;
        const XMVECTOR target = XMVectorSet(Clamp(0.0022f * in.aLat, -0.04f, 0.04f), Clamp(-0.0012f * ay, -0.02f, 0.02f),
                                            Clamp(0.0025f * in.aLong, -0.035f, 0.035f), 0.0f);
        constexpr float kOmega = 9.0f;
        const float step = std::min(dt, 1.0f / 30.0f);
        XMVECTOR h = XMLoadFloat3(&a.head), v = XMLoadFloat3(&a.headVel);
        for (float left = dt; left > 1e-6f; left -= step)
        {
            const float s = std::min(step, left);
            v += (kOmega * kOmega * (target - h) - 2.0f * kOmega * v) * s;
            h += v * s;
        }
        XMStoreFloat3(&a.head, h);
        XMStoreFloat3(&a.headVel, v);
        a.lean = Smooth(a.lean, Clamp(-0.004f * in.aLat, -0.08f, 0.08f), dt, 0.2f);
    }
}

void PlaceCockpitDraws(const CockpitModel& cm, CockpitAnim& a, const CockpitInput& in, DrawItem* first, bool visible,
                       bool wipersVisible, bool interior)
{
    const XMMATRIX body = XMLoadFloat4x4(&in.body);
    const XMVECTOR centre = Load3(cm.wheelCentre);
    const XMVECTOR axis = XMVector3Normalize(Load3(cm.wheelAxis));
    // Steering wheel: road-wheel angle times the ratio (+ = clockwise as the driver sees it).
    a.wheelAngle = Clamp(in.steer * cm.steerRatio, -cm.wheelMax, cm.wheelMax);
    const XMMATRIX wheelRot = XMMatrixRotationNormal(axis, a.wheelAngle);
    // Driver leans about the hip (roll about the car's length).
    const XMVECTOR hip = Load3(cm.hip);
    const XMMATRIX lean = AboutPivot(hip, XMVectorSet(0, 0, 1, 0), a.lean);
    // Arms: shoulders lean with the driver, wrists turn with the wheel; elbows from the IK.
    XMVECTOR elbow[2], reached[2], shoulder[2];
    const XMFLOAT3* wrists[2] = {&cm.wristL, &cm.wristR};
    const XMFLOAT3* shoulders[2] = {&cm.shoulderL, &cm.shoulderR};
    a.ikError = 0.0f;
    for (int s = 0; s < 2; ++s)
    {
        shoulder[s] = XMVector3TransformCoord(Load3(*shoulders[s]), lean);
        const XMVECTOR wrist = centre + XMVector3TransformNormal(Load3(*wrists[s]), wheelRot);
        const XMVECTOR pole = XMVector3Normalize(Load3(cm.poleL) * XMVectorSet(s == 0 ? 1.0f : -1.0f, 1, 1, 0));
        TwoBone(shoulder[s], wrist, cm.upperLen, cm.foreLen, pole, elbow[s], reached[s]);
        a.ikError = std::max(a.ikError, XMVectorGetX(XMVector3Length(reached[s] - wrist)));
    }
    // Instrument lights (the lamp switch): the glow overlay and the needles' emission follow the
    // level; lamps switch by function.
    const float level = Clamp(in.instruments, 0.0f, 1.0f);
    int gearLamp = a.gear;
    if (in.rpm01 < 0.0f)
    {
        // The speed estimate assumes six ratios. A display can have fewer
        // positions, including a single running state above neutral.
        int last = 0;
        for (const CockpitPart& p : cm.parts)
            if (p.kind == kCockpitLamp && static_cast<int>(p.p[6] + 0.5f) == kLampGear)
                last = std::max(last, static_cast<int>(p.p[7] + 0.5f));
        gearLamp = in.kmh < 2.0f ? 0 : std::min(last, a.gear);
    }
    a.lampsLit = 0;
    for (const CockpitPart& p : cm.parts)
    {
        DrawItem& d = *first++;
        // These opaque parts have no clear coat. The shader uses that
        // channel for daylight attenuation only, never on instrument art.
        if (carFinish::FinishInterior(d.extra.x)) d.reflect = a.cover;
        XMMATRIX local = XMMatrixIdentity();
        bool show = visible;
        float emission = 0.0f; // DrawItem::tint.w - 1: emissive draw (Scene.hlsl)
        bool cover = false;
        switch (p.kind)
        {
        case kCockpitWheel: local = XMMatrixTranslationFromVector(-centre) * wheelRot * XMMatrixTranslationFromVector(centre); break;
        case kCockpitDriver: local = lean; break;
        case kCockpitUpperL: case kCockpitUpperR: case kCockpitForeL: case kCockpitForeR:
        {
            const int s = (p.kind == kCockpitUpperL || p.kind == kCockpitForeL) ? 0 : 1;
            const XMVECTOR pole = XMVector3Normalize(Load3(cm.poleL) * XMVectorSet(s == 0 ? 1.0f : -1.0f, 1, 1, 0));
            local = (p.kind == kCockpitUpperL || p.kind == kCockpitUpperR) ? SegmentMatrix(shoulder[s], elbow[s], pole)
                                                                             : SegmentMatrix(elbow[s], reached[s], pole);
            break;
        }
        case kCockpitNeedleSpeed: case kCockpitNeedleRpm: case kCockpitNeedleAux:
        {
            const float value = p.kind == kCockpitNeedleSpeed ? a.speedKmh : (p.kind == kCockpitNeedleRpm ? a.rpm : a.aux);
            const float angle = p.p[6] * Clamp(value / std::max(p.p[7], 1e-6f), 0.0f, 1.0f);
            if (p.kind == kCockpitNeedleSpeed) a.speedAngle = angle;
            if (p.kind == kCockpitNeedleRpm) a.rpmAngle = angle;
            local = AboutPivot(Load3(p.p), Load3(p.p + 3), angle);
            emission = p.p[8] * level; // glowing needles at night (version 2; 0 in version 1)
            break;
        }
        case kCockpitGlow:
            show = visible && level > 0.01f;
            emission = p.p[6] * level;
            break;
        case kCockpitLamp:
        {
            const uint32_t fn = static_cast<uint32_t>(p.p[6] + 0.5f);
            float on = 0.0f;
            switch (fn)
            {
            case kLampInstrument: on = level; break;
            case kLampHeadlights: on = level > 0.5f ? 1.0f : 0.0f; break;
            case kLampGear: on = static_cast<int>(p.p[7] + 0.5f) == gearLamp ? 1.0f : 0.0f; break;
            case kLampManual: on = in.alternate ? 1.0f : 0.0f; break;
            case kLampAlways: on = 1.0f; break;
            case kLampShift: on = a.rpm >= cm.redline * 0.97f ? 1.0f : 0.0f; break;
            default: break;
            }
            show = visible && on > 0.01f;
            emission = p.p[8] * on;
            if (show && fn != kLampManual) ++a.lampsLit;
            break;
        }
        case kCockpitCover: cover = true; break;
        case kCockpitWiper:
        {
            const float angle = p.p[6] * a.wiperAngle;
            local = AboutPivot(Load3(p.p), Load3(p.p + 3), angle);
            show = wipersVisible;
            break;
        }
        default: break;
        }
        XMStoreFloat4x4(&d.world, local * body);
        if (p.interiorOnly && !interior) show = false;
        d.flags = show ? (interior ? kDrawFirst : 0u) : kDrawHidden;
        if (show && interior && p.kind == kCockpitDriver) d.flags = kDrawNoRaster; // the camera is in the helmet
        // Emissive draw: tint.w = 1 + emission, full coverage (tint.x = 1: flat-coloured needles keep
        // their colour; Scene.hlsl multiplies vertex colours by the tint).
        d.tint = XMFLOAT4(1.0f, 1.0f, 1.0f, emission > 1e-3f ? 1.0f + emission : 1.0f);
        if (cover)
        {
            // Dial glass: blended in the glass pass like the car glass over a drawn cockpit (sun and
            // rays pass it); g_extra.x = -1 tells PSGlass it is instrument glass (clear, no rain).
            d.flags = show ? (kDrawCarGlass | kDrawGlassOverlay) : kDrawHidden;
            d.extra = XMFLOAT4(-1.0f, -1.0f, 0.0f, 0.0f);
        }
    }
}

CockpitLight CockpitDashLight(const CockpitModel& cm, const XMFLOAT4X4& bodyF, float level)
{
    CockpitLight l;
    if (cm.dashLightRange <= 0.0f || level <= 0.01f) return l;
    const XMMATRIX body = XMLoadFloat4x4(&bodyF);
    XMStoreFloat3(&l.pos, XMVector3TransformCoord(Load3(cm.dashLight), body));
    XMStoreFloat3(&l.dir, XMVector3Normalize(XMVector3TransformNormal(Load3(cm.dashLightDir), body)));
    l.color = XMFLOAT3(cm.dashLightColor.x * level, cm.dashLightColor.y * level, cm.dashLightColor.z * level);
    l.range = cm.dashLightRange;
    l.valid = true;
    return l;
}

void AppendCockpitLight(const CockpitLight& light, uint32_t car, float lampLight, LocalLightConstants& out)
{
    // A wide soft cone from between the dials towards the driver: no lens glow, no low-beam shaping
    // (kind 4), no shadow ray (Scene.hlsl LocalLights; tools/cockpit_preview.py does the same maths).
    constexpr float kOuterDeg = 80.0f, kInnerDeg = 35.0f, kDeg = 3.14159265f / 180.0f;
    const float k = Clamp(lampLight, 0.0f, 1.0f);
    if (!light.valid || k <= 0.01f) return;
    uint32_t i = out.count;
    if (i >= kMaxLocalLights) i = kMaxLocalLights - 1; // the list is full: the farthest light makes room
    else ++out.count;
    out.posRange[i] = XMFLOAT4(light.pos.x, light.pos.y, light.pos.z, light.range);
    out.dirCos[i] = XMFLOAT4(light.dir.x, light.dir.y, light.dir.z, std::cos(kOuterDeg * kDeg));
    out.colorCos[i] = XMFLOAT4(light.color.x * k, light.color.y * k, light.color.z * k, std::cos(kInnerDeg * kDeg));
    out.params[i] = XMFLOAT4(0.0f, 0.0f, 4.0f, 0.0f);
    out.medium[i] = 0.0f; // no beam in the cabin air (FillFogBanks ran before: a replaced slot kept its medium)
    out.car[i] = car;
}

const MirrorTarget* MirrorTargets::Find(CockpitAdjustment::Axis axis) const
{
    using C = CockpitAdjustment;
    if (axis < C::CentreX || axis >= C::Count) return nullptr;
    const auto& target = glass[(axis - C::CentreX) / 2];
    return target.mask ? &target : nullptr;
}

int FittedMirrors(const CockpitModel& cm, MeshRange body, const std::vector<Vertex>& vertices,
                  const std::vector<uint32_t>& indices, MirrorTargets* targets)
{
    std::array<XMFLOAT3, 3> lo = {}, hi = {};
    int mask = 0;
    auto inspect = [&](MeshRange mesh, bool interior) {
        if (mesh.indexStart > indices.size() || mesh.indexCount > indices.size() - mesh.indexStart) return;
        for (uint32_t j = 0; j < mesh.indexCount; ++j)
        {
            const auto index = indices[mesh.indexStart + j];
            if (index >= vertices.size()) continue;
            const Vertex& v = vertices[index];
            if ((v.pattern & 255u) != kPatternMirror) continue;
            const int slot = interior ? 0 : v.pos.x > 0 ? 1 : 2;
            if (!(mask & (1 << slot))) lo[slot] = hi[slot] = v.pos;
            XMStoreFloat3(&lo[slot], XMVectorMin(Load3(lo[slot]), Load3(v.pos)));
            XMStoreFloat3(&hi[slot], XMVectorMax(Load3(hi[slot]), Load3(v.pos)));
            mask |= 1 << slot;
        }
    };
    inspect(body, false);
    for (const CockpitPart& p : cm.parts)
        if (p.kind == kCockpitStatic) inspect(p.mesh, true);
    if (targets)
    {
        for (size_t i = 0; i < targets->glass.size(); ++i)
        {
            auto& target = targets->glass[i];
            XMStoreFloat3(&target.centre, (Load3(lo[i]) + Load3(hi[i])) * 0.5f);
            XMStoreFloat3(&target.extent, (Load3(hi[i]) - Load3(lo[i])) * 0.5f);
            target.mask = mask & (1 << i);
        }
    }
    return mask;
}

MirrorInset MakeMirrorInset(const CameraState& camera, const XMFLOAT4X4& body,
                            const MirrorTarget& mirror, float aspect)
{
    // Visible mirrors adjust in place. Check the glass against the normal
    // windscreen view and leave room for the control strip at the bottom.
    if (!mirror.mask || !(aspect > 0.0f)) return {};
    const XMMATRIX pose = XMLoadFloat4x4(&body);
    const XMVECTOR eye = Load3(camera.eye);
    const XMMATRIX toEye = pose * XMMatrixLookAtLH(eye, Load3(camera.target), Load3(camera.up));
    const float slope = std::tan(camera.fovY * 0.5f);
    const XMVECTOR centre = Load3(mirror.centre), extent = Load3(mirror.extent);
    bool visible = true;
    for (int i = 0; i < 8; ++i)
    {
        const XMVECTOR side = XMVectorSet(i & 1 ? 1.f : -1.f, i & 2 ? 1.f : -1.f, i & 4 ? 1.f : -1.f, 0);
        const XMVECTOR point = XMVector3TransformCoord(centre + side * extent, toEye);
        const float h = XMVectorGetZ(point) * slope;
        if (std::fabs(XMVectorGetX(point)) > h * aspect || XMVectorGetY(point) > h || XMVectorGetY(point) < -0.5f * h)
            visible = false;
    }
    if (visible) return {};

    // The glass can be beyond the passenger pillar. Keep the same world
    // eye and outgoing rays. Only the extra glass draw uses this matrix.
    const XMVECTOR glass = XMVector3TransformCoord(centre, pose);
    const XMVECTOR ray = glass - eye;
    const float distance = XMVectorGetX(XMVector3Length(ray));
    const float radius = XMVectorGetX(XMVector3Length(extent));
    if (!(radius > 0.0f && distance > radius && std::isfinite(distance)) ||
        std::fabs(XMVectorGetX(XMVector3Dot(pose.r[1], ray))) >= 0.95f * distance)
        return {};
    const float fov = 2.0f * std::atan2(radius, distance - radius);
    const float h = 0.21f * std::min(1.0f, aspect), w = h / aspect;
    const float x = (mirror.mask == CockpitAdjustment::Left ? -1.f : 1.f) * (0.96f - w);
    const XMMATRIX glassView = XMMatrixLookAtLH(eye, glass, pose.r[1]);
    const XMMATRIX projection = XMMatrixPerspectiveFovLH(fov, 1.0f, distance + radius, distance - radius);
    // Reversed Z puts this small overlay in front of the dashboard.
    MirrorInset inset;
    inset.mask = mirror.mask;
    XMStoreFloat4x4(&inset.viewProj, glassView * projection * XMMatrixScaling(w, h, 0.01f) *
                    XMMatrixTranslation(x, -0.25f, 0.98f));
    return inset;
}

CameraState InteriorCamera(const CockpitModel& cm, const CockpitAnim& a, const XMFLOAT4X4& bodyF, float fovY,
                           const CockpitAdjustment& view, const XMFLOAT4& cabin)
{
    const XMMATRIX body = XMLoadFloat4x4(&bodyF);
    XMVECTOR eye = Load3(cm.eye) + XMLoadFloat3(&a.head);
    using C = CockpitAdjustment;
    if (view.steps[C::Height] || view.steps[C::Reach])
    {
        // Keep some of the original clearance for head movement under braking
        // and over bumps. The wheel is ahead (-Z), the seat back behind (+Z).
        const float down = std::min(0.055f, (cm.eye.y - std::max(cm.wheelCentre.y, cabin.x)) * 0.22f);
        const float up = std::min(0.055f, (cabin.y - cm.eye.y) * 0.32f);
        const float forward = std::min(0.085f, (cm.eye.z - cm.wheelCentre.z) * 0.20f);
        // A sloping canopy can peak ahead of the driver. The nearer fitted
        // shoulder gives a second rearward reference even in a centre seat.
        const float shoulders = std::min(cm.shoulderL.z, cm.shoulderR.z) - cm.eye.z;
        const float back = std::min(0.065f, std::max((cabin.z - cm.eye.z) * 0.32f, shoulders * 0.5f));
        eye += XMVectorSet(0, view.Travel(C::Height, down, up), -view.Travel(C::Reach, back, forward), 0);
    }
    const float sp = std::sin(cm.pitch), cp = std::cos(cm.pitch);
    const XMVECTOR fwd = XMVectorSet(0.0f, -sp, -cp, 0.0f); // the nose is -Z
    const XMVECTOR up = XMVectorSet(0.0f, cp, -sp, 0.0f);
    CameraState c;
    const XMVECTOR e = XMVector3TransformCoord(eye, body);
    XMStoreFloat3(&c.eye, e);
    XMStoreFloat3(&c.target, e + XMVector3Normalize(XMVector3TransformNormal(fwd, body)));
    XMStoreFloat3(&c.up, XMVector3Normalize(XMVector3TransformNormal(up, body)));
    c.fovY = fovY;
    return c;
}

CameraState InteriorCameraFromCabin(const XMFLOAT4& cabin, const XMFLOAT4X4& bodyF, float fovY, CabinSeat seat)
{
    // Cabin data (glass round): beltline, roof, seat-back z, half width; generic when missing.
    const bool known = cabin.y > cabin.x;
    const float roof = known ? cabin.y : 1.4f;
    const float back = known ? cabin.z : 0.4f;
    const float half = known ? cabin.w : 1.0f;
    const XMMATRIX body = XMLoadFloat4x4(&bodyF);
    const float x = seat == CabinSeat::Centre ? 0.0f : 0.45f * half;
    const XMVECTOR eye = XMVectorSet(x, roof - 0.2f, back - 0.35f, 1.0f);
    CameraState c;
    const XMVECTOR e = XMVector3TransformCoord(eye, body);
    XMStoreFloat3(&c.eye, e);
    XMStoreFloat3(&c.target, e + XMVector3Normalize(XMVector3TransformNormal(XMVectorSet(0, -0.05f, -1, 0), body)));
    XMStoreFloat3(&c.up, XMVector3Normalize(XMVector3TransformNormal(XMVectorSet(0, 1, 0, 0), body)));
    c.fovY = fovY;
    return c;
}
