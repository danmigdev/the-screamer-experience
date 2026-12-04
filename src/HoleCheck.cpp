#include "HoleCheck.h"

#include "ScreamerScene.h"

#include <cmath>
#include <cstdio>

using namespace DirectX;

namespace
{
// Racing line sampler: position at a distance along the closed polyline (as ScreamerScene and
// tools/hole_finder.py).
struct Line
{
    const std::vector<XMFLOAT3>& p;
    std::vector<float> dist;
    float length = 0.0f;

    explicit Line(const std::vector<XMFLOAT3>& points) : p(points)
    {
        dist.assign(p.size() + 1, 0.0f);
        for (size_t k = 1; k <= p.size(); ++k)
            dist[k] = dist[k - 1] + XMVectorGetX(XMVector3Length(XMLoadFloat3(&p[k % p.size()]) - XMLoadFloat3(&p[k - 1])));
        length = dist.back();
    }
    XMVECTOR At(float d) const
    {
        d = std::fmod(d, length);
        if (d < 0.0f) d += length;
        size_t lo = 0, hi = dist.size() - 1;
        while (hi - lo > 1)
        {
            const size_t mid = (lo + hi) / 2;
            (dist[mid] <= d ? lo : hi) = mid;
        }
        const float seg = dist[lo + 1] - dist[lo];
        const float a = seg > 0.0f ? (d - dist[lo]) / seg : 0.0f;
        return XMVectorLerp(XMLoadFloat3(&p[lo % p.size()]), XMLoadFloat3(&p[(lo + 1) % p.size()]), a);
    }
    XMVECTOR FlatForward(float d) const
    {
        return XMVector3Normalize(XMVectorSetY(At(d + 6.0f) - At(d - 6.0f), 0.0f));
    }
};

XMFLOAT3 Store(XMVECTOR v)
{
    XMFLOAT3 f;
    XMStoreFloat3(&f, v);
    return f;
}

bool Magenta(const uint8_t* px) { return px[0] >= 230 && px[1] <= 40 && px[2] >= 230; }
} // namespace

HoleCheckScene::HoleCheckScene(const ScreamerScene& scene, Mode mode, float step, bool look, int selectedCar, bool bodyOnly)
    : scene_(scene), mode_(mode), look_(look), bodyOnly_(bodyOnly)
{
    const XMVECTOR up = XMVectorSet(0, 1, 0, 0);
    char name[64];
    if (mode == Mode::Track)
    {
        const Line line(scene.MapLine());
        int k = 0;
        for (float s = 0.0f; s < line.length; s += step, ++k)
        {
            const XMVECTOR fwd = line.FlatForward(s);
            const XMVECTOR right = XMVector3Cross(up, fwd);
            const XMVECTOR car = line.At(s);
            View v;
            snprintf(name, sizeof(name), "chase s=%.0f", s);
            v.name = name;
            v.eye = Store(line.At(s - 9.0f) + up * 2.6f);
            v.target = Store(car + fwd * 6.0f + up * 1.0f);
            views_.push_back(v);
            if (step < 5.0f) continue; // short steps: a chase-camera drive-through
            if (k % 2 == 0)
            {
                const XMVECTOR eye = car + up * 0.9f;
                snprintf(name, sizeof(name), "low s=%.0f", s);
                v.name = name;
                v.eye = Store(eye);
                v.target = Store(eye + fwd * 10.0f - up * (10.0f * std::tan(XMConvertToRadians(3.0f))));
                views_.push_back(v);
            }
            else
            {
                const XMVECTOR eye = car + up * 1.4f;
                for (float sg : {-1.0f, 1.0f})
                {
                    const XMVECTOR d = XMVector3Normalize(right * sg + fwd * 0.25f);
                    snprintf(name, sizeof(name), "side-%s s=%.0f", sg < 0 ? "left" : "right", s);
                    v.name = name;
                    v.eye = Store(eye);
                    v.target = Store(eye + d * 10.0f - up * (10.0f * std::tan(XMConvertToRadians(12.0f))));
                    views_.push_back(v);
                }
            }
        }
        // The engine's trackside camera: 9 m right of the line, 4 m up, every 160 m, looking at
        // the approaching car.
        for (float s = 160.0f; s < line.length && step >= 5.0f; s += 160.0f)
        {
            const XMVECTOR right = XMVector3Cross(up, line.FlatForward(s));
            const XMVECTOR eye = line.At(s) + right * 9.0f + up * 4.0f;
            for (float back : {35.0f, 12.0f})
            {
                View v;
                snprintf(name, sizeof(name), "static s=%.0f", s - back);
                v.name = name;
                v.eye = Store(eye);
                v.target = Store(line.At(s - back) + up * 0.8f);
                views_.push_back(v);
            }
        }
    }
    else if (selectedCar >= 0)
    {
        if (static_cast<size_t>(selectedCar) >= scene.CarPositions().size()) return;
        for (float distance : {5.8f, 9.0f})
            for (float elevation : {-89.0f, -72.0f, -48.0f, -24.0f, -8.0f, 0.0f, 8.0f, 24.0f, 48.0f, 72.0f, 89.0f})
                for (int az = 0; az < 360; az += 10)
                {
                    const float a = XMConvertToRadians(float(az)), e = XMConvertToRadians(elevation);
                    View v;
                    snprintf(name, sizeof(name), "car %d el%.0f d%.1f az%d", selectedCar, elevation, distance, az);
                    v.name = name;
                    v.eye = XMFLOAT3(std::sin(a) * std::cos(e) * distance,
                                     0.6f + std::sin(e) * distance, std::cos(a) * std::cos(e) * distance);
                    v.car = static_cast<size_t>(selectedCar);
                    views_.push_back(v);
                }
    }
    else
    {
        // One car per model (car k drives model k % models), in-game camera heights and distances.
        const size_t cars = scene.CarPositions().size();
        for (size_t car = 0; car < cars && car < 7; ++car)
            for (float height : {1.7f, 2.6f, 4.0f})
                for (float distance : {5.8f, 9.0f, 16.0f})
                    for (int az = 0; az < 360; az += 15)
                    {
                        const float a = XMConvertToRadians(float(az));
                        View v;
                        snprintf(name, sizeof(name), "car %zu h%.1f d%.1f az%d", car, height, distance, az);
                        v.name = name;
                        v.eye = XMFLOAT3(std::sin(a) * distance, height, std::cos(a) * distance); // relative
                        v.car = car;
                        views_.push_back(v);
                    }
    }
    camera_.fovY = XMConvertToRadians(62.0f); // the engine's camera
}

void HoleCheckScene::Select(size_t k)
{
    current_ = k % views_.size();
    const View& v = views_[current_];
    const std::vector<DrawItem>& all = scene_.Draws();
    draws_.clear();
    if (mode_ == Mode::Track)
    {
        if (!all.empty()) draws_.push_back(all[0]); // draw 0 is the track (cars hidden)
        camera_.eye = v.eye;
        camera_.target = v.target;
        return;
    }
    // Cars: the draws of the orbited car only. The draw list is grouped per car (body, wheels,
    // lamps); a group starts with the body, whose origin is the car position (up to the lean about
    // the pivot, a few cm). Wheels sit metres away and lamps share the body transform, so they keep
    // the owner of the body before them. (A radius test also drew cars parked within 4 m: their
    // wing gaps and the gap between two cars counted as holes of the orbited model.)
    const std::vector<XMFLOAT3>& cars = scene_.CarPositions();
    const XMFLOAT3 c = cars[v.car];
    size_t owner = SIZE_MAX;
    for (size_t i = 1; i < all.size(); ++i)
    {
        const XMFLOAT4X4& w = all[i].world;
        float best = 0.5f * 0.5f;
        for (size_t j = 0; j < cars.size(); ++j)
        {
            const float dx = w._41 - cars[j].x, dy = w._42 - cars[j].y, dz = w._43 - cars[j].z;
            const float d2 = dx * dx + dy * dy + dz * dz;
            if (d2 < best)
            {
                best = d2;
                owner = j;
            }
        }
        if (owner == v.car) draws_.push_back(all[i]);
    }
    if (bodyOnly_)
    {
        std::vector<size_t> pose;
        scene_.CarPoseDraws(v.car, pose);
        draws_.clear();
        if (!pose.empty())
        {
            draws_.push_back(all[pose.front()]);
            if (pose.back() != pose.front()) draws_.push_back(all[pose.back()]); // cockpit glass overlay
        }
    }
    camera_.eye = XMFLOAT3(c.x + v.eye.x, c.y + v.eye.y, c.z + v.eye.z);
    camera_.target = XMFLOAT3(c.x, c.y + 0.6f, c.z);
}

HoleCheckScene::Counts HoleCheckScene::Measure(const std::vector<uint8_t>& rgba, UINT w, UINT h) const
{
    Counts n;
    if (w == 0 || h == 0 || rgba.size() < size_t(w) * h * 4) return n;
    std::vector<uint8_t> mag(size_t(w) * h);
    for (size_t i = 0; i < mag.size(); ++i)
    {
        mag[i] = Magenta(&rgba[i * 4]) ? 1 : 0;
        n.magenta += mag[i];
    }
    if (mode_ == Mode::Track)
    {
        // Ray of each pixel centre (LookAtLH basis, 62 degree vertical field of view); holes =
        // magenta more than ~0.25 degrees below the horizon.
        const XMVECTOR eye = XMLoadFloat3(&camera_.eye);
        const XMVECTOR z = XMVector3Normalize(XMLoadFloat3(&camera_.target) - eye);
        const XMVECTOR x = XMVector3Normalize(XMVector3Cross(XMVectorSet(0, 1, 0, 0), z));
        const XMVECTOR y = XMVector3Cross(z, x);
        const float ch = 1.0f / std::tan(camera_.fovY * 0.5f), cw = ch / (float(w) / float(h));
        for (UINT py = 0; py < h; ++py)
            for (UINT px = 0; px < w; ++px)
            {
                if (!mag[size_t(py) * w + px]) continue;
                const float nx = (px + 0.5f) / w * 2.0f - 1.0f, ny = 1.0f - (py + 0.5f) / h * 2.0f;
                const XMVECTOR d = x * (nx / cw) + y * (ny / ch) + z;
                if (XMVectorGetY(d) < -0.004f * XMVectorGetX(XMVector3Length(d))) ++n.holes;
            }
        return n;
    }
    // Cars: magenta not reachable from the image border through magenta is enclosed by the car.
    std::vector<uint32_t> stack;
    std::vector<uint8_t> seen(mag.size(), 0);
    auto push = [&](UINT px, UINT py) {
        const size_t i = size_t(py) * w + px;
        if (mag[i] && !seen[i])
        {
            seen[i] = 1;
            stack.push_back(static_cast<uint32_t>(i));
        }
    };
    for (UINT px = 0; px < w; ++px)
    {
        push(px, 0);
        push(px, h - 1);
    }
    for (UINT py = 0; py < h; ++py)
    {
        push(0, py);
        push(w - 1, py);
    }
    while (!stack.empty())
    {
        const uint32_t i = stack.back();
        stack.pop_back();
        const UINT px = i % w, py = i / w;
        if (px > 0) push(px - 1, py);
        if (px + 1 < w) push(px + 1, py);
        if (py > 0) push(px, py - 1);
        if (py + 1 < h) push(px, py + 1);
        // A diagonally connected exterior pixel at the silhouette is not an enclosed hole.
        if (px > 0 && py > 0) push(px - 1, py - 1);
        if (px + 1 < w && py > 0) push(px + 1, py - 1);
        if (px > 0 && py + 1 < h) push(px - 1, py + 1);
        if (px + 1 < w && py + 1 < h) push(px + 1, py + 1);
    }
    for (size_t i = 0; i < mag.size(); ++i)
        if (mag[i] && !seen[i]) ++n.holes;
    return n;
}

XMFLOAT3 HoleCheckScene::FogColor() const { return look_ ? scene_.FogColor() : XMFLOAT3(1.0f, 0.0f, 1.0f); }
XMFLOAT3 HoleCheckScene::SkyTop() const { return look_ ? scene_.SkyTop() : XMFLOAT3(1.0f, 0.0f, 1.0f); }
float HoleCheckScene::FogDensity() const { return look_ ? scene_.FogDensity() : 0.0f; }
uint32_t HoleCheckScene::SkyRow() const { return look_ ? scene_.SkyRow() : 0u; }
const std::vector<Vertex>& HoleCheckScene::Vertices() const { return scene_.Vertices(); }
const std::vector<uint32_t>& HoleCheckScene::Indices() const { return scene_.Indices(); }
const std::vector<uint8_t>* HoleCheckScene::Atlas(UINT& width, UINT& height) const { return scene_.Atlas(width, height); }
bool HoleCheckScene::BackfaceCulling() const { return scene_.BackfaceCulling(); }
bool HoleCheckScene::Unlit() const { return scene_.Unlit(); }
const HdTexturePack* HoleCheckScene::HdTextures() const { return scene_.HdTextures(); }
