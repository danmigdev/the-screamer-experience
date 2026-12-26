#include "Road.h"

#include "CollisionWorld.h"

#include <cmath>

using namespace DirectX;

// ---- LineFrame ---------------------------------------------------------------------------

void LineFrame::Build(const std::vector<XMFLOAT3>& points, const std::vector<float>& bank, bool open)
{
    open_ = open;
    length_ = 0.0f;
    samples_.clear();
    const size_t n = points.size();
    if (n < 4) return;
    const size_t edges = open ? n - 1 : n;
    std::vector<float> dist(edges + 1, 0.0f);
    for (size_t k = 1; k <= edges; ++k)
    {
        const XMFLOAT3& a = points[k - 1];
        const XMFLOAT3& b = points[k % n];
        dist[k] = dist[k - 1] + std::sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y) +
                                          (b.z - a.z) * (b.z - a.z));
    }
    length_ = dist.back();
    if (length_ < 1e-4f) return;
    const size_t intervals = std::max<size_t>(8, static_cast<size_t>(std::lround(length_)));
    const size_t count = intervals + (open ? 1 : 0);
    step_ = length_ / float(intervals);
    samples_.resize(count);
    size_t seg = 0;
    for (size_t i = 0; i < count; ++i)
    {
        const float d = std::min(length_, float(i) * step_);
        while (seg + 1 < edges && dist[seg + 1] <= d) ++seg;
        const float len = dist[seg + 1] - dist[seg];
        const float a = len > 0.0f ? (d - dist[seg]) / len : 0.0f;
        const XMFLOAT3& p0 = points[seg];
        const XMFLOAT3& p1 = points[(seg + 1) % n];
        Sample& s = samples_[i];
        s.pos = XMFLOAT3(p0.x + (p1.x - p0.x) * a, p0.y + (p1.y - p0.y) * a, p0.z + (p1.z - p0.z) * a);
        if (bank.size() == n) s.bank = bank[seg] + (bank[(seg + 1) % n] - bank[seg]) * a;
    }
    const size_t span = std::clamp<size_t>(static_cast<size_t>(3.0f / step_), 1, count - 1);
    for (size_t i = 0; i < count; ++i)
    {
        const size_t aIndex = open ? (i > span ? i - span : 0) : (i + count - span) % count;
        const size_t bIndex = open ? std::min(i + span, count - 1) : (i + span) % count;
        const XMFLOAT3& a = samples_[aIndex].pos;
        const XMFLOAT3& b = samples_[bIndex].pos;
        float fx = b.x - a.x, fz = b.z - a.z;
        const float l = std::sqrt(fx * fx + fz * fz);
        if (l > 1e-6f)
        {
            fx /= l;
            fz /= l;
        }
        else
        {
            fx = 0.0f;
            fz = 1.0f;
        }
        samples_[i].fwd = XMFLOAT3(fx, 0.0f, fz);
        samples_[i].right = XMFLOAT3(fz, 0.0f, -fx); // cross(up, fwd), left-handed
    }
}

float LineFrame::Wrap(float s) const
{
    if (open_) return std::clamp(s, 0.0f, length_);
    float w = std::fmod(s, length_);
    if (w < 0.0f) w += length_;
    return w;
}

LineFrame::Sample LineFrame::At(float s) const
{
    const float w = Wrap(s) / step_;
    const size_t i = open_ ? std::min(static_cast<size_t>(w), samples_.size() - 1)
                           : static_cast<size_t>(w) % samples_.size();
    const float a = w - std::floor(w);
    const Sample& p = samples_[i];
    const Sample& q = (*this)[i + 1];
    Sample r;
    r.pos = XMFLOAT3(p.pos.x + (q.pos.x - p.pos.x) * a, p.pos.y + (q.pos.y - p.pos.y) * a,
                     p.pos.z + (q.pos.z - p.pos.z) * a);
    float fx = p.fwd.x + (q.fwd.x - p.fwd.x) * a, fz = p.fwd.z + (q.fwd.z - p.fwd.z) * a;
    const float l = std::max(1e-6f, std::sqrt(fx * fx + fz * fz));
    fx /= l;
    fz /= l;
    r.fwd = XMFLOAT3(fx, 0.0f, fz);
    r.right = XMFLOAT3(fz, 0.0f, -fx);
    r.bank = p.bank + (q.bank - p.bank) * a;
    return r;
}

float LineFrame::Curvature(float s) const
{
    constexpr float kHalf = 5.0f;
    const Sample a = At(s - kHalf), b = At(s + kHalf);
    const float cross = a.fwd.z * b.fwd.x - a.fwd.x * b.fwd.z; // y of cross(a, b): > 0 turning right
    const float dot = a.fwd.x * b.fwd.x + a.fwd.z * b.fwd.z;
    return std::atan2(cross, dot) / (2.0f * kHalf);
}

LineFrame::Projection LineFrame::Project(const XMFLOAT3& p, float sHint, float window) const
{
    const size_t n = samples_.size();
    long long first = 0, last = static_cast<long long>(n) - 1;
    if (sHint >= 0.0f)
    {
        const long long c = static_cast<long long>(Wrap(sHint) / step_);
        const long long w = static_cast<long long>(window / step_) + 1;
        first = c - w;
        last = c + w;
        if (open_)
        {
            first = std::max(0LL, first);
            last = std::min(static_cast<long long>(n) - 1, last);
        }
    }
    // Height counts more than horizontal distance: separates a road from one crossing over it.
    auto metric = [&](const XMFLOAT3& q) {
        const float dx = p.x - q.x, dy = p.y - q.y, dz = p.z - q.z;
        return dx * dx + dz * dz + 4.0f * dy * dy;
    };
    long long best = first;
    float bestD = 1e30f;
    for (long long i = first; i <= last; ++i)
    {
        const size_t k = static_cast<size_t>(((i % (long long)n) + (long long)n) % (long long)n);
        const float d = metric(samples_[k].pos);
        if (d < bestD)
        {
            bestD = d;
            best = i;
        }
    }
    // Refine on the two segments around the closest sample.
    const size_t b = static_cast<size_t>(((best % (long long)n) + (long long)n) % (long long)n);
    float s = float(b) * step_;
    float bestSeg = 1e30f;
    for (int side = -1; side <= 0; ++side)
    {
        if (open_ && ((side < 0 && b == 0) || (side == 0 && b + 1 == n))) continue;
        const size_t i0 = (b + n + side) % n, i1 = (i0 + 1) % n;
        const XMFLOAT3& a = samples_[i0].pos;
        const XMFLOAT3& c = samples_[i1].pos;
        const float ex = c.x - a.x, ez = c.z - a.z;
        const float len2 = ex * ex + ez * ez;
        float t = len2 > 1e-9f ? ((p.x - a.x) * ex + (p.z - a.z) * ez) / len2 : 0.0f;
        t = std::min(1.0f, std::max(0.0f, t));
        const XMFLOAT3 q(a.x + ex * t, a.y + (c.y - a.y) * t, a.z + ez * t);
        const float d = metric(q);
        if (d < bestSeg)
        {
            bestSeg = d;
            s = (float(i0) + t) * step_;
        }
    }
    Projection r;
    r.s = Wrap(s);
    const Sample f = At(r.s);
    r.d = (p.x - f.pos.x) * f.right.x + (p.z - f.pos.z) * f.right.z;
    r.y = f.pos.y;
    return r;
}

// ---- RoadModel ---------------------------------------------------------------------------

bool RoadModel::CellOf(float x, float z, int& cx, int& cz) const
{
    cx = static_cast<int>(std::floor((x - x0_) / cell_));
    cz = static_cast<int>(std::floor((z - z0_) / cell_));
    return cx >= 0 && cz >= 0 && cx < nx_ && cz < nz_;
}

bool RoadModel::Build(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                      const MeshRange& track, const std::vector<std::vector<XMFLOAT3>>& lines,
                      const std::vector<std::vector<float>>& banks, const std::vector<uint32_t>& fordSheets)
{
    if (lines.empty() || lines[0].size() < 4) return false;
    line_.Build(lines[0], banks.empty() ? std::vector<float>() : banks[0]);
    if (line_.Empty()) return false;

    // Grid over the racing lines.
    constexpr float kMargin = 40.0f, kNear = 30.0f;
    float minX = 1e30f, maxX = -1e30f, minZ = 1e30f, maxZ = -1e30f;
    for (const auto& l : lines)
        for (const XMFLOAT3& p : l)
        {
            minX = std::min(minX, p.x);
            maxX = std::max(maxX, p.x);
            minZ = std::min(minZ, p.z);
            maxZ = std::max(maxZ, p.z);
        }
    x0_ = minX - kMargin;
    z0_ = minZ - kMargin;
    nx_ = static_cast<int>((maxX - minX + 2 * kMargin) / cell_) + 1;
    nz_ = static_cast<int>((maxZ - minZ + 2 * kMargin) / cell_) + 1;
    std::vector<uint8_t> nearRoad(size_t(nx_) * nz_, 0);
    const int r = static_cast<int>(std::ceil(kNear / cell_));
    auto mark = [&](const XMFLOAT3& p) {
        int cx, cz;
        CellOf(p.x, p.z, cx, cz);
        for (int z = std::max(0, cz - r); z <= std::min(nz_ - 1, cz + r); ++z)
            for (int x = std::max(0, cx - r); x <= std::min(nx_ - 1, cx + r); ++x) nearRoad[size_t(z) * nx_ + x] = 1;
    };
    for (size_t i = 0; i < line_.Count(); ++i) mark(line_[i].pos);
    for (size_t k = 1; k < lines.size(); ++k)
        for (size_t i = 0; i < lines[k].size(); i += 2) mark(lines[k][i]);

    // Track triangles near the road: floors (|ny| >= 0.45) for heights, the rest are walls.
    std::vector<uint32_t> floorCount(size_t(nx_) * nz_ + 1, 0), wallCount(size_t(nx_) * nz_ + 1, 0);
    struct Cover
    {
        int x0, z0, x1, z1;
    };
    std::vector<Cover> floorCover, wallCover;
    auto sheet = fordSheets.begin();
    for (uint32_t t = 0; t + 2 < track.indexCount; t += 3)
    {
        // Use the tyre model's classification in this separate player grid.
        while (sheet != fordSheets.end() && *sheet < track.indexStart + t) ++sheet;
        if (sheet != fordSheets.end() && *sheet == track.indexStart + t) continue;
        const XMFLOAT3& a = vertices[indices[track.indexStart + t]].pos;
        const XMFLOAT3& b = vertices[indices[track.indexStart + t + 1]].pos;
        const XMFLOAT3& c = vertices[indices[track.indexStart + t + 2]].pos;
        const XMVECTOR va = XMLoadFloat3(&a), vb = XMLoadFloat3(&b), vc = XMLoadFloat3(&c);
        const XMVECTOR cr = XMVector3Cross(vb - va, vc - va);
        const float area2 = XMVectorGetX(XMVector3Length(cr));
        if (area2 < 1e-6f) continue;
        XMFLOAT3 nrm;
        XMStoreFloat3(&nrm, XMVectorScale(cr, 1.0f / area2));
        int cx0, cz0, cx1, cz1;
        CellOf(std::min({a.x, b.x, c.x}), std::min({a.z, b.z, c.z}), cx0, cz0);
        CellOf(std::max({a.x, b.x, c.x}), std::max({a.z, b.z, c.z}), cx1, cz1);
        cx0 = std::max(cx0, 0);
        cz0 = std::max(cz0, 0);
        cx1 = std::min(cx1, nx_ - 1);
        cz1 = std::min(cz1, nz_ - 1);
        if (cx0 > cx1 || cz0 > cz1) continue;
        bool any = false;
        for (int z = cz0; z <= cz1 && !any; ++z)
            for (int x = cx0; x <= cx1 && !any; ++x) any = nearRoad[size_t(z) * nx_ + x] != 0;
        if (!any) continue;
        const bool floor = std::fabs(nrm.y) >= 0.45f;
        (floor ? floors_ : walls_).push_back(Tri{a, b, c, nrm});
        (floor ? floorCover : wallCover).push_back(Cover{cx0, cz0, cx1, cz1});
        auto& count = floor ? floorCount : wallCount;
        for (int z = cz0; z <= cz1; ++z)
            for (int x = cx0; x <= cx1; ++x)
                if (nearRoad[size_t(z) * nx_ + x]) ++count[size_t(z) * nx_ + x];
    }
    auto fill = [&](const std::vector<Cover>& cover, std::vector<uint32_t>& count, std::vector<uint32_t>& start,
                    std::vector<uint32_t>& list) {
        start.assign(count.size(), 0);
        for (size_t i = 1; i < count.size(); ++i) start[i] = start[i - 1] + count[i - 1];
        list.resize(start.back());
        std::vector<uint32_t> cursor(start.begin(), start.end() - 1);
        for (uint32_t t = 0; t < cover.size(); ++t)
        {
            const Cover& c = cover[t];
            for (int z = c.z0; z <= c.z1; ++z)
                for (int x = c.x0; x <= c.x1; ++x)
                {
                    const size_t cell = size_t(z) * nx_ + x;
                    if (nearRoad[cell]) list[cursor[cell]++] = t;
                }
        }
    };
    fill(floorCover, floorCount, floorStart_, floorList_);
    fill(wallCover, wallCount, wallStart_, wallList_);

    // Road extent left and right of the reference line.
    constexpr float kStep = 0.5f, kMax = 16.0f, kUp = 0.35f, kDown = 0.5f, kWallH = 0.5f;
    const size_t n = line_.Count();
    std::vector<float> raw[2] = {std::vector<float>(n, 0.0f), std::vector<float>(n, 0.0f)};
    size_t surfaceFound = 0;
    for (size_t i = 0; i < n; ++i)
    {
        const LineFrame::Sample& s = line_[i];
        float y0 = s.pos.y;
        if (Height(s.pos.x, s.pos.z, s.pos.y + 1.5f, s.pos.y - 1.5f, y0)) ++surfaceFound;
        for (int side = 0; side < 2; ++side)
        {
            const float sign = side == 0 ? -1.0f : 1.0f; // 0 = left, 1 = right
            float prevY = y0, ext = 0.0f;
            XMFLOAT3 prev(s.pos.x, y0, s.pos.z);
            for (float d = kStep; d <= kMax + 1e-3f; d += kStep)
            {
                const XMFLOAT3 q(s.pos.x + s.right.x * sign * d, 0.0f, s.pos.z + s.right.z * sign * d);
                float y;
                if (!Height(q.x, q.z, prevY + kUp, prevY - kDown, y)) break;
                const XMFLOAT3 a(prev.x, prevY + kWallH, prev.z), b(q.x, y + kWallH, q.z);
                if (SegmentHitsWall(a, b)) break;
                prev = XMFLOAT3(q.x, y, q.z);
                prevY = y;
                ext = d;
            }
            raw[side][i] = ext;
        }
    }
    // Erode (a gap in a wall must not let the car through), then never narrower than what the
    // other racing lines need.
    std::vector<float> need[2] = {std::vector<float>(n, 0.0f), std::vector<float>(n, 0.0f)};
    for (size_t k = 1; k < lines.size(); ++k)
    {
        float hint = -1.0f;
        for (const XMFLOAT3& p : lines[k])
        {
            const LineFrame::Projection pr = line_.Project(p, hint);
            hint = pr.s;
            const size_t i = static_cast<size_t>(pr.s / line_.Spacing()) % n;
            float& v = need[pr.d < 0.0f ? 0 : 1][i];
            v = std::max(v, std::fabs(pr.d) + 1.3f);
        }
    }
    left_.assign(n, 0.0f);
    right_.assign(n, 0.0f);
    size_t raised = 0;
    double sum[2] = {0, 0};
    float lo[2] = {1e9f, 1e9f}, hi[2] = {0, 0};
    for (size_t i = 0; i < n; ++i)
    {
        for (int side = 0; side < 2; ++side)
        {
            float e = kMax, req = 0.0f;
            for (int o = -2; o <= 2; ++o) e = std::min(e, raw[side][(i + n + o) % n]);
            for (int o = -4; o <= 4; ++o) req = std::max(req, need[side][(i + n + o) % n]);
            req = std::max(req, 2.0f);
            if (e < req)
            {
                e = req;
                ++raised;
            }
            (side == 0 ? left_ : right_)[i] = e;
            sum[side] += e;
            lo[side] = std::min(lo[side], e);
            hi[side] = std::max(hi[side], e);
        }
    }
    LogInfo("Road model: %zu floor + %zu wall triangles near the road, grid %dx%d; surface under %.1f%% of the line",
            floors_.size(), walls_.size(), nx_, nz_, 100.0 * double(surfaceFound) / double(n));
    LogInfo("Road extent: left avg %.1f m (%.1f..%.1f), right avg %.1f m (%.1f..%.1f), %.1f%% widened for the racing lines",
            sum[0] / n, lo[0], hi[0], sum[1] / n, lo[1], hi[1], 50.0 * double(raised) / double(n));
    return true;
}

void RoadModel::BuildOpen(const std::vector<XMFLOAT3>& points, const std::vector<float>& bank,
                          const CollisionWorld& world)
{
    line_.Build(points, bank, true);
    courseWorld_ = &world;
}

void RoadModel::Extent(float s, float& left, float& right) const
{
    if (courseWorld_)
    {
        // Generous corridor around the chosen line. CollisionWorld handles real barriers, and
        // the wide fork must leave room to cross to the other arm before the divider.
        left = right = 24.0f;
        return;
    }
    const float w = line_.Wrap(s) / line_.Spacing();
    const size_t n = left_.size();
    const size_t i = static_cast<size_t>(w) % n, j = (i + 1) % n;
    const float a = w - std::floor(w);
    left = left_[i] + (left_[j] - left_[i]) * a;
    right = right_[i] + (right_[j] - right_[i]) * a;
}

bool RoadModel::Height(float x, float z, float yTop, float yBottom, float& y, XMFLOAT3* normal) const
{
    int cx, cz;
    if (!CellOf(x, z, cx, cz)) return false;
    const size_t cell = size_t(cz) * nx_ + cx;
    float best = -1e30f;
    const Tri* hit = nullptr;
    for (uint32_t k = floorStart_[cell]; k < floorStart_[cell + 1]; ++k)
    {
        const Tri& t = floors_[floorList_[k]];
        const float v0x = t.b.x - t.a.x, v0z = t.b.z - t.a.z;
        const float v1x = t.c.x - t.a.x, v1z = t.c.z - t.a.z;
        const float v2x = x - t.a.x, v2z = z - t.a.z;
        const float den = v0x * v1z - v1x * v0z;
        if (std::fabs(den) < 1e-9f) continue;
        const float u = (v2x * v1z - v1x * v2z) / den;
        const float v = (v0x * v2z - v2x * v0z) / den;
        constexpr float e = -1e-4f;
        if (u < e || v < e || u + v > 1.0f - e) continue;
        const float h = t.a.y + u * (t.b.y - t.a.y) + v * (t.c.y - t.a.y);
        if (h <= yTop && h >= yBottom && h > best)
        {
            best = h;
            hit = &t;
        }
    }
    if (!hit) return false;
    y = best;
    if (normal) *normal = hit->n.y >= 0.0f ? hit->n : XMFLOAT3(-hit->n.x, -hit->n.y, -hit->n.z);
    return true;
}

float RoadModel::SurfaceHeight(float x, float z, float yTop, float yBottom, const LineFrame::Projection& pr) const
{
    const float bankHeight = pr.y - pr.d * std::tan(line_.At(pr.s).bank);
    float y;
    if (courseWorld_)
    {
        if (courseWorld_->SurfaceHeight(x, z, bankHeight, y) && y >= yBottom && y <= yTop) return y;
        return bankHeight;
    }
    return Height(x, z, yTop, yBottom, y) ? y : bankHeight;
}

bool RoadModel::SegmentHitsWall(const XMFLOAT3& p0, const XMFLOAT3& p1) const
{
    int ax, az, bx, bz;
    const bool okA = CellOf(p0.x, p0.z, ax, az), okB = CellOf(p1.x, p1.z, bx, bz);
    if (!okA && !okB) return false;
    const XMVECTOR o = XMLoadFloat3(&p0);
    const XMVECTOR dir = XMLoadFloat3(&p1) - o;
    for (int z = std::max(0, std::min(az, bz)); z <= std::min(nz_ - 1, std::max(az, bz)); ++z)
        for (int x = std::max(0, std::min(ax, bx)); x <= std::min(nx_ - 1, std::max(ax, bx)); ++x)
        {
            const size_t cell = size_t(z) * nx_ + x;
            for (uint32_t k = wallStart_[cell]; k < wallStart_[cell + 1]; ++k)
            {
                // Moller-Trumbore, two-sided, segment parameter in [0, 1].
                const Tri& t = walls_[wallList_[k]];
                const XMVECTOR a = XMLoadFloat3(&t.a);
                const XMVECTOR e1 = XMLoadFloat3(&t.b) - a, e2 = XMLoadFloat3(&t.c) - a;
                const XMVECTOR pv = XMVector3Cross(dir, e2);
                const float det = XMVectorGetX(XMVector3Dot(e1, pv));
                if (std::fabs(det) < 1e-9f) continue;
                const float inv = 1.0f / det;
                const XMVECTOR tv = o - a;
                const float u = XMVectorGetX(XMVector3Dot(tv, pv)) * inv;
                if (u < 0.0f || u > 1.0f) continue;
                const XMVECTOR qv = XMVector3Cross(tv, e1);
                const float v = XMVectorGetX(XMVector3Dot(dir, qv)) * inv;
                if (v < 0.0f || u + v > 1.0f) continue;
                const float s = XMVectorGetX(XMVector3Dot(e2, qv)) * inv;
                if (s >= 0.0f && s <= 1.0f) return true;
            }
        }
    return false;
}
