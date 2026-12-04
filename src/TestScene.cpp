#include "TestScene.h"

#include <cmath>

using namespace DirectX;

namespace
{
constexpr int kTrackSamples = 1024;
constexpr float kHalfWidth = 7.0f;
constexpr float kKerbWidth = 1.2f;
constexpr float kPi = 3.14159265358979f;

uint32_t RGBA(int r, int g, int b, int a = 255)
{
    return uint32_t(r) | (uint32_t(g) << 8) | (uint32_t(b) << 16) | (uint32_t(a) << 24);
}

XMFLOAT3 TrackCurve(float t)
{
    return XMFLOAT3(180.0f * std::cos(t) + 40.0f * std::cos(3.0f * t),
                    4.0f * std::sin(2.0f * t) + 2.0f * std::sin(5.0f * t),
                    120.0f * std::sin(t) + 30.0f * std::sin(2.0f * t));
}

struct Lcg
{
    uint32_t s;
    float Next()
    {
        s = s * 1664525u + 1013904223u;
        return float(s >> 8) / float(1u << 24);
    }
    float Range(float a, float b) { return a + (b - a) * Next(); }
};

XMMATRIX FrameMatrix(XMVECTOR right, XMVECTOR up, XMVECTOR fwd, XMVECTOR pos)
{
    XMMATRIX m;
    m.r[0] = XMVectorSetW(right, 0.0f);
    m.r[1] = XMVectorSetW(up, 0.0f);
    m.r[2] = XMVectorSetW(fwd, 0.0f);
    m.r[3] = XMVectorSetW(pos, 1.0f);
    return m;
}

// Horizontal frame (vertical up axis) aligned with a direction, used for upright scenery.
void FlatBasis(const XMFLOAT3& fwdIn, XMVECTOR& right, XMVECTOR& up, XMVECTOR& fwd)
{
    up = XMVectorSet(0, 1, 0, 0);
    fwd = XMVector3Normalize(XMVectorSet(fwdIn.x, 0.0f, fwdIn.z, 0.0f));
    right = XMVector3Normalize(XMVector3Cross(up, fwd));
}
} // namespace

void TestScene::AddBox(FXMMATRIX unitToWorld, uint32_t color, uint32_t pattern, bool uvInMeters)
{
    // Face = normal axis + two tangent axes of the unit cube [-0.5, 0.5]^3.
    static const XMFLOAT3 faces[6][3] = {
        {{1, 0, 0}, {0, 0, 1}, {0, 1, 0}},  {{-1, 0, 0}, {0, 0, 1}, {0, 1, 0}},
        {{0, 1, 0}, {1, 0, 0}, {0, 0, 1}},  {{0, -1, 0}, {1, 0, 0}, {0, 0, 1}},
        {{0, 0, 1}, {1, 0, 0}, {0, 1, 0}},  {{0, 0, -1}, {1, 0, 0}, {0, 1, 0}},
    };
    const XMVECTOR centerW = XMVector3TransformCoord(XMVectorZero(), unitToWorld);
    for (const auto& f : faces)
    {
        const XMVECTOR n = XMLoadFloat3(&f[0]);
        const XMVECTOR u = XMLoadFloat3(&f[1]);
        const XMVECTOR v = XMLoadFloat3(&f[2]);
        const XMVECTOR c = XMVectorScale(n, 0.5f);
        XMVECTOR corners[4];
        const float st[4][2] = {{0, 0}, {1, 0}, {0, 1}, {1, 1}};
        for (int k = 0; k < 4; ++k)
        {
            XMVECTOR p = c + XMVectorScale(u, st[k][0] - 0.5f) + XMVectorScale(v, st[k][1] - 0.5f);
            corners[k] = XMVector3TransformCoord(p, unitToWorld);
        }
        const XMVECTOR eu = corners[1] - corners[0];
        const XMVECTOR ev = corners[2] - corners[0];
        XMVECTOR nw = XMVector3Normalize(XMVector3Cross(eu, ev));
        const XMVECTOR faceCenter = (corners[0] + corners[3]) * 0.5f;
        if (XMVectorGetX(XMVector3Dot(nw, faceCenter - centerW)) < 0.0f) nw = -nw;
        const float lu = uvInMeters ? XMVectorGetX(XMVector3Length(eu)) : 1.0f;
        const float lv = uvInMeters ? XMVectorGetX(XMVector3Length(ev)) : 1.0f;

        const uint32_t base = static_cast<uint32_t>(vertices_.size());
        for (int k = 0; k < 4; ++k)
        {
            Vertex vtx;
            XMStoreFloat3(&vtx.pos, corners[k]);
            XMStoreFloat3(&vtx.normal, nw);
            vtx.uv = XMFLOAT2(st[k][0] * lu, st[k][1] * lv);
            vtx.color = color;
            vtx.pattern = pattern;
            vertices_.push_back(vtx);
        }
        const uint32_t idx[6] = {base, base + 2, base + 1, base + 1, base + 2, base + 3};
        indices_.insert(indices_.end(), idx, idx + 6);
    }
}

TestScene::TrackFrame TestScene::SampleTrack(float distance) const
{
    float d = std::fmod(distance, trackLength_);
    if (d < 0.0f) d += trackLength_;
    // trackDist_ has kTrackSamples + 1 entries (the last one closes the loop).
    size_t lo = 0, hi = trackDist_.size() - 1;
    while (hi - lo > 1)
    {
        size_t mid = (lo + hi) / 2;
        if (trackDist_[mid] <= d) lo = mid;
        else hi = mid;
    }
    const float segLen = trackDist_[hi] - trackDist_[lo];
    const float a = segLen > 0.0f ? (d - trackDist_[lo]) / segLen : 0.0f;
    const size_t n = trackPos_.size();
    auto P = [&](size_t i) { return XMLoadFloat3(&trackPos_[i % n]); };
    auto T = [&](size_t i) { return XMVector3Normalize(P(i + 1) - P(i + n - 1)); };

    const XMVECTOR pos = XMVectorLerp(P(lo), P(hi), a);
    const XMVECTOR fwd = XMVector3Normalize(XMVectorLerp(T(lo), T(hi), a));
    const XMVECTOR right = XMVector3Normalize(XMVector3Cross(XMVectorSet(0, 1, 0, 0), fwd));
    const XMVECTOR up = XMVector3Normalize(XMVector3Cross(fwd, right));

    TrackFrame f;
    XMStoreFloat3(&f.pos, pos);
    XMStoreFloat3(&f.fwd, fwd);
    XMStoreFloat3(&f.right, right);
    XMStoreFloat3(&f.up, up);
    return f;
}

void TestScene::BuildTrack()
{
    trackPos_.resize(kTrackSamples);
    for (int i = 0; i < kTrackSamples; ++i)
        trackPos_[i] = TrackCurve(2.0f * kPi * float(i) / float(kTrackSamples));

    trackDist_.assign(kTrackSamples + 1, 0.0f);
    for (int i = 1; i <= kTrackSamples; ++i)
    {
        XMVECTOR a = XMLoadFloat3(&trackPos_[i - 1]);
        XMVECTOR b = XMLoadFloat3(&trackPos_[i % kTrackSamples]);
        trackDist_[i] = trackDist_[i - 1] + XMVectorGetX(XMVector3Length(b - a));
    }
    trackLength_ = trackDist_.back();

    // Helper that emits a strip along the track between two lateral offsets.
    auto addStrip = [&](float off0, float off1, float lift, float vScale, uint32_t color, uint32_t pattern) {
        const uint32_t base = static_cast<uint32_t>(vertices_.size());
        for (int i = 0; i <= kTrackSamples; ++i)
        {
            TrackFrame f = SampleTrack(trackDist_[i]);
            const XMVECTOR p = XMLoadFloat3(&f.pos) + XMVectorScale(XMLoadFloat3(&f.up), lift);
            const XMVECTOR r = XMLoadFloat3(&f.right);
            const float offs[2] = {off0, off1};
            for (int s = 0; s < 2; ++s)
            {
                Vertex v;
                XMStoreFloat3(&v.pos, p + XMVectorScale(r, offs[s]));
                v.normal = f.up;
                v.uv = XMFLOAT2(float(s), trackDist_[i] * vScale);
                v.color = color;
                v.pattern = pattern;
                vertices_.push_back(v);
            }
        }
        for (int i = 0; i < kTrackSamples; ++i)
        {
            const uint32_t a = base + i * 2;
            const uint32_t idx[6] = {a, a + 2, a + 1, a + 1, a + 2, a + 3};
            indices_.insert(indices_.end(), idx, idx + 6);
        }
    };

    // Road surface and red/white kerbs.
    addStrip(-kHalfWidth, kHalfWidth, 0.0f, 1.0f, RGBA(58, 58, 62), kPatternAsphalt);
    addStrip(-kHalfWidth - kKerbWidth, -kHalfWidth, 0.02f, 0.5f, RGBA(200, 30, 30), kPatternChecker);
    addStrip(kHalfWidth, kHalfWidth + kKerbWidth, 0.02f, 0.5f, RGBA(200, 30, 30), kPatternChecker);

    // Embankment walls from the outer kerb edge down to the ground.
    for (int side = -1; side <= 1; side += 2)
    {
        const uint32_t base = static_cast<uint32_t>(vertices_.size());
        const float off = float(side) * (kHalfWidth + kKerbWidth);
        for (int i = 0; i <= kTrackSamples; ++i)
        {
            TrackFrame f = SampleTrack(trackDist_[i]);
            const XMVECTOR r = XMLoadFloat3(&f.right);
            XMVECTOR top = XMLoadFloat3(&f.pos) + XMVectorScale(r, off);
            XMVECTOR bottom = XMVectorSetY(top, groundY_);
            XMFLOAT3 n;
            XMStoreFloat3(&n, XMVectorScale(r, float(side)));
            Vertex v;
            v.normal = n;
            v.color = RGBA(120, 116, 108);
            v.pattern = kPatternFlat;
            XMStoreFloat3(&v.pos, top);
            v.uv = XMFLOAT2(0.0f, trackDist_[i]);
            vertices_.push_back(v);
            XMStoreFloat3(&v.pos, bottom);
            v.uv = XMFLOAT2(1.0f, trackDist_[i]);
            vertices_.push_back(v);
        }
        for (int i = 0; i < kTrackSamples; ++i)
        {
            const uint32_t a = base + i * 2;
            const uint32_t idx[6] = {a, a + 2, a + 1, a + 1, a + 2, a + 3};
            indices_.insert(indices_.end(), idx, idx + 6);
        }
    }

    // Ground plane.
    {
        const float e = 700.0f;
        const uint32_t base = static_cast<uint32_t>(vertices_.size());
        const float corners[4][2] = {{-e, -e}, {e, -e}, {-e, e}, {e, e}};
        for (auto& c : corners)
        {
            Vertex v;
            v.pos = XMFLOAT3(c[0], groundY_, c[1]);
            v.normal = XMFLOAT3(0, 1, 0);
            v.uv = XMFLOAT2(c[0] / 10.0f, c[1] / 10.0f);
            v.color = RGBA(70, 120, 50);
            v.pattern = kPatternGrass;
            vertices_.push_back(v);
        }
        const uint32_t idx[6] = {base, base + 2, base + 1, base + 1, base + 2, base + 3};
        indices_.insert(indices_.end(), idx, idx + 6);
    }
}

void TestScene::BuildScenery()
{
    // Thin light poles on both sides: the main stress test for anti-aliasing.
    for (int i = 0; i < kTrackSamples; i += 16)
    {
        TrackFrame f = SampleTrack(trackDist_[i]);
        XMVECTOR right, up, fwd;
        FlatBasis(f.fwd, right, up, fwd);
        for (int side = -1; side <= 1; side += 2)
        {
            XMVECTOR base = XMLoadFloat3(&f.pos) + XMVectorScale(right, float(side) * (kHalfWidth + 3.0f));
            const float top = f.pos.y + 6.5f;
            const float h = top - groundY_;
            XMVECTOR c = XMVectorSetY(base, groundY_ + h * 0.5f);
            AddBox(XMMatrixScaling(0.14f, h, 0.14f) * FrameMatrix(right, up, fwd, c), RGBA(210, 210, 215),
                   kPatternFlat, false);
            // Arm reaching over the kerb, with a lamp at the end.
            XMVECTOR arm = XMVectorSetY(base - XMVectorScale(right, float(side) * 1.4f), top);
            AddBox(XMMatrixScaling(2.8f, 0.1f, 0.1f) * FrameMatrix(right, up, fwd, arm), RGBA(210, 210, 215),
                   kPatternFlat, false);
            XMVECTOR lamp = XMVectorSetY(base - XMVectorScale(right, float(side) * 2.7f), top - 0.12f);
            AddBox(XMMatrixScaling(0.6f, 0.14f, 0.32f) * FrameMatrix(right, up, fwd, lamp), RGBA(255, 236, 170),
                   kPatternFlat, false);
        }
    }

    // Start/finish gantry with a checkered banner.
    {
        TrackFrame f = SampleTrack(0.0f);
        XMVECTOR right, up, fwd;
        FlatBasis(f.fwd, right, up, fwd);
        const float top = f.pos.y + 8.0f;
        const float h = top - groundY_;
        for (int side = -1; side <= 1; side += 2)
        {
            XMVECTOR base = XMLoadFloat3(&f.pos) + XMVectorScale(right, float(side) * (kHalfWidth + 2.5f));
            XMVECTOR c = XMVectorSetY(base, groundY_ + h * 0.5f);
            AddBox(XMMatrixScaling(0.6f, h, 0.6f) * FrameMatrix(right, up, fwd, c), RGBA(60, 60, 70), kPatternFlat,
                   false);
        }
        XMVECTOR banner = XMVectorSetY(XMLoadFloat3(&f.pos), top - 0.7f);
        AddBox(XMMatrixScaling(2.0f * kHalfWidth + 5.6f, 1.4f, 0.3f) * FrameMatrix(right, up, fwd, banner),
               RGBA(15, 15, 15), kPatternChecker, true);
    }

    // Buildings placed away from the track.
    Lcg rng{12345u};
    int placed = 0;
    for (int attempt = 0; attempt < 400 && placed < 70; ++attempt)
    {
        const int i = int(rng.Next() * kTrackSamples) % kTrackSamples;
        const float side = rng.Next() < 0.5f ? -1.0f : 1.0f;
        const float offset = rng.Range(30.0f, 110.0f);
        const float w = rng.Range(8.0f, 24.0f), d = rng.Range(8.0f, 24.0f), h = rng.Range(6.0f, 45.0f);
        TrackFrame f = SampleTrack(trackDist_[i]);
        XMVECTOR right, up, fwd;
        FlatBasis(f.fwd, right, up, fwd);
        XMVECTOR c = XMLoadFloat3(&f.pos) + XMVectorScale(right, side * offset);

        const float clearance = kHalfWidth + kKerbWidth + 0.75f * std::max(w, d) + 6.0f;
        bool ok = true;
        for (int k = 0; k < kTrackSamples && ok; k += 4)
        {
            XMVECTOR diff = XMVectorSetY(c - XMLoadFloat3(&trackPos_[k]), 0.0f);
            if (XMVectorGetX(XMVector3Length(diff)) < clearance) ok = false;
        }
        if (!ok) continue;

        c = XMVectorSetY(c, groundY_ + h * 0.5f);
        const int tone = int(rng.Range(120.0f, 200.0f));
        AddBox(XMMatrixScaling(w, h, d) * FrameMatrix(right, up, fwd, c),
               RGBA(tone, tone - 10, tone - 25), kPatternWindows, true);
        ++placed;
    }
}

void TestScene::Build()
{
    vertices_.clear();
    indices_.clear();

    staticMesh_.indexStart = 0;
    BuildTrack();
    BuildScenery();
    staticMesh_.indexCount = static_cast<uint32_t>(indices_.size());

    cubeMesh_.indexStart = static_cast<uint32_t>(indices_.size());
    AddBox(XMMatrixIdentity(), RGBA(255, 255, 255), kPatternFlat, false);
    cubeMesh_.indexCount = static_cast<uint32_t>(indices_.size()) - cubeMesh_.indexStart;

    LogInfo("Test scene: %zu vertices, %zu triangles, track length %.0f m", vertices_.size(),
            indices_.size() / 3, trackLength_);
}

void TestScene::Update(double t, CameraMode cameraMode)
{
    struct Car
    {
        float start, speed, lane;
        XMFLOAT4 color;
    };
    static const Car cars[] = {
        {0.0f, 52.0f, -3.0f, {0.85f, 0.10f, 0.10f, 1}},
        {-25.0f, 49.0f, 2.8f, {0.10f, 0.25f, 0.85f, 1}},
        {-48.0f, 47.0f, -0.5f, {0.95f, 0.80f, 0.10f, 1}},
        {18.0f, 45.0f, 3.5f, {0.10f, 0.70f, 0.25f, 1}},
        {40.0f, 50.5f, -3.6f, {0.90f, 0.90f, 0.92f, 1}},
    };
    constexpr size_t kCarCount = sizeof(cars) / sizeof(cars[0]);

    if (draws_.empty())
    {
        DrawItem s;
        s.mesh = staticMesh_;
        XMStoreFloat4x4(&s.world, XMMatrixIdentity());
        s.prevWorld = s.world;
        s.tint = XMFLOAT4(1, 1, 1, 1);
        draws_.push_back(s);
        for (size_t k = 0; k < kCarCount; ++k)
        {
            DrawItem body = s;
            body.mesh = cubeMesh_;
            body.tint = cars[k].color;
            draws_.push_back(body);
            DrawItem cabin = body;
            cabin.tint = XMFLOAT4(0.12f, 0.13f, 0.16f, 1);
            draws_.push_back(cabin);
        }
    }

    for (auto& d : draws_) d.prevWorld = d.world;

    const float time = static_cast<float>(t);
    XMFLOAT3 car0Pos = {}, car0Fwd = {};
    for (size_t k = 0; k < kCarCount; ++k)
    {
        const Car& car = cars[k];
        const float s = car.start + car.speed * time;
        TrackFrame f = SampleTrack(s);
        const float lane = car.lane + 0.8f * std::sin(time * 0.7f + float(k) * 1.7f);
        const XMVECTOR right = XMLoadFloat3(&f.right);
        const XMVECTOR up = XMLoadFloat3(&f.up);
        const XMVECTOR fwd = XMLoadFloat3(&f.fwd);
        const XMVECTOR pos = XMLoadFloat3(&f.pos) + XMVectorScale(right, lane);

        const XMMATRIX bodyM =
            XMMatrixScaling(1.9f, 0.6f, 4.4f) * FrameMatrix(right, up, fwd, pos + XMVectorScale(up, 0.55f));
        const XMMATRIX cabinM =
            XMMatrixScaling(1.5f, 0.5f, 2.0f) *
            FrameMatrix(right, up, fwd, pos + XMVectorScale(up, 1.1f) - XMVectorScale(fwd, 0.3f));
        XMStoreFloat4x4(&draws_[1 + k * 2].world, bodyM);
        XMStoreFloat4x4(&draws_[2 + k * 2].world, cabinM);
        if (k == 0)
        {
            XMStoreFloat3(&car0Pos, pos);
            car0Fwd = f.fwd;
        }
    }

    if (firstUpdate_)
    {
        for (auto& d : draws_) d.prevWorld = d.world;
        firstUpdate_ = false;
    }

    camera_.fovY = 60.0f * kPi / 180.0f;
    if (cameraMode == CameraMode::Chase)
    {
        const XMVECTOR p = XMLoadFloat3(&car0Pos);
        const XMVECTOR f = XMLoadFloat3(&car0Fwd);
        const XMVECTOR up = XMVectorSet(0, 1, 0, 0);
        XMStoreFloat3(&camera_.eye, p - XMVectorScale(f, 10.0f) + XMVectorScale(up, 3.5f));
        XMStoreFloat3(&camera_.target, p + XMVectorScale(f, 8.0f) + XMVectorScale(up, 1.2f));
    }
    else
    {
        TrackFrame f = SampleTrack(-30.0f);
        const XMVECTOR eye = XMLoadFloat3(&f.pos) + XMVectorScale(XMLoadFloat3(&f.right), kHalfWidth + 6.0f) +
                             XMVectorSet(0, 5.0f, 0, 0);
        XMStoreFloat3(&camera_.eye, eye);
        camera_.target = SampleTrack(45.0f).pos;
    }
}
