// --physics-trace FILE: a per-frame record of every car as drawn (body and tyre transforms) and
// of its measured contact with the world, for the headless glitch analysis
// (work/agent_physics/r2/py/trace.py):
//  - tyres vs road: the tread ring of each tyre (both edges and the middle, +-45 deg around the
//    bottom) against the road surface under each point (positive = below the asphalt);
//  - car vs car: the convex outline of the rendered body (body + wheels, model x / z) of both
//    cars, overlap depth (SAT) after the contact pass; the footprint boxes too;
//  - car vs walls: the same outline against the wall faces in the body's height band; the box too.
// Binary: "PTRC", u32 version, u32 cars, u32 fields, u32 nameBytes, names ('\0'-separated),
// then per frame: f32 time, cars x fields f32.
#include "ScreamerScene.h"
#include "FrameStalls.h"
#include "TraceBuffer.h"

#include <cmath>
#include <new>

using namespace DirectX;

namespace
{
const char* const kFields[] = {
    "path", "s", "lateral", "v", "latVel", "yawOfs", "yawRate", "slip", "roll", "pitch", "steer", "bank",
    // chassis frame (road plane under the wheels)
    "px", "py", "pz", "fx", "fy", "fz", "rx", "ry", "rz", "ux", "uy", "uz",
    // body world matrix as drawn (rows 0..3, xyz)
    "b00", "b01", "b02", "b10", "b11", "b12", "b20", "b21", "b22", "b30", "b31", "b32",
    // tyres FL, FR, RL, RR: centre (world), deepest tread point below the road (m, + = in the
    // asphalt), road height under the centre, height step under the tread (m), face normal y,
    // suspension travel (m, + = compressed), on the ground (1) or in the air (0)
    "t0x", "t0y", "t0z", "t0pen", "t0ground", "t0step", "t0ny", "t0travel", "t0on",
    "t1x", "t1y", "t1z", "t1pen", "t1ground", "t1step", "t1ny", "t1travel", "t1on",
    "t2x", "t2y", "t2z", "t2pen", "t2ground", "t2step", "t2ny", "t2travel", "t2on",
    "t3x", "t3y", "t3z", "t3pen", "t3ground", "t3step", "t3ny", "t3travel", "t3on",
    // bodies: deepest outline overlap with another car (m) and which, footprint box overlap,
    // outline / box into the walls (m)
    "carPen", "carPenWith", "boxPen", "wallPen", "wallBox",
    // contacts of this car during the frame (events), strongest closing speed, substeps
    "contacts", "maxClosing", "substeps",
    // the racing line's road height under the chassis origin (line height, banked by the lateral
    // offset), and whether the car drives where the collision world is (course mode: CarInWorld)
    "lineY", "inWorld",
};
constexpr uint32_t kFieldCount = sizeof(kFields) / sizeof(kFields[0]);

using Outline = std::vector<XMFLOAT3>;

// Convex hull in x / z (Andrew's monotone chain), counter-clockwise; y rides along.
void Hull(Outline& p, Outline& h)
{
    std::sort(p.begin(), p.end(), [](const XMFLOAT3& a, const XMFLOAT3& b) { return a.x < b.x || (a.x == b.x && a.z < b.z); });
    p.erase(std::unique(p.begin(), p.end(), [](const XMFLOAT3& a, const XMFLOAT3& b) { return a.x == b.x && a.z == b.z; }),
            p.end());
    if (p.size() < 3)
    {
        h.assign(p.begin(), p.end());
        return;
    }
    h.resize(2 * p.size());
    auto cross = [](const XMFLOAT3& o, const XMFLOAT3& a, const XMFLOAT3& b) {
        return (a.x - o.x) * (b.z - o.z) - (a.z - o.z) * (b.x - o.x);
    };
    size_t k = 0;
    for (size_t i = 0; i < p.size(); ++i)
    {
        while (k >= 2 && cross(h[k - 2], h[k - 1], p[i]) <= 0.0f) --k;
        h[k++] = p[i];
    }
    for (size_t i = p.size() - 1, t = k + 1; i > 0; --i)
    {
        while (k >= t && cross(h[k - 2], h[k - 1], p[i - 1]) <= 0.0f) --k;
        h[k++] = p[i - 1];
    }
    h.resize(k - 1);
}

// Overlap depth of two convex polygons (SAT, smallest overlap over all edge normals); <= 0: apart.
float PolyOverlap(const Outline& a, const Outline& b)
{
    float depth = 1e30f;
    for (const Outline* q : {&a, &b})
    {
        const size_t n = q->size();
        for (size_t e = 0; e < n; ++e)
        {
            const XMFLOAT3 p0 = (*q)[e], p1 = (*q)[(e + 1) % n];
            float ax = p1.z - p0.z, az = -(p1.x - p0.x);
            const float l = std::sqrt(ax * ax + az * az);
            if (l < 1e-6f) continue;
            ax /= l, az /= l;
            float alo = 1e30f, ahi = -1e30f, blo = 1e30f, bhi = -1e30f;
            for (const XMFLOAT3& v : a) alo = std::min(alo, v.x * ax + v.z * az), ahi = std::max(ahi, v.x * ax + v.z * az);
            for (const XMFLOAT3& v : b) blo = std::min(blo, v.x * ax + v.z * az), bhi = std::max(bhi, v.x * ax + v.z * az);
            const float o = std::min(ahi - blo, bhi - alo);
            if (o <= 0.0f) return o;
            depth = std::min(depth, o);
        }
    }
    return depth;
}
} // namespace

bool ScreamerScene::OpenWheelSurfaceTrace(const std::wstring& path)
{
    if (!world_.HasSurfaceEntries() || models_.empty() || cars_.empty())
    {
        LogError("Wheel surface tracing requires an S2 track with aligned per-face tags");
        return false;
    }
    for (size_t k = 0; k < cars_.size(); ++k)
    {
        int count = 0, mask = 0;
        for (const Wheel& w : models_[k % models_.size()].wheels)
        {
            if (w.spins) continue;
            ++count;
            mask |= 1 << ((w.front ? 0 : 2) + (w.offset.x > 0 ? 0 : 1));
        }
        if (count != 4 || mask != 15)
        {
            LogError("Wheel surface tracing requires a tyre at every corner of car %zu", k);
            return false;
        }
    }
    // Both files must be new. Check the binary path before creating a
    // sidecar, then use exclusive creation even if the path changes.
    std::FILE* out = nullptr;
    if (GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES ||
        _wfopen_s(&out, (path + L".surfaces.csv").c_str(), L"wbx") != 0 || !out)
    {
        LogError("Wheel observations require new, writable physics and surface trace paths.");
        return false;
    }
    std::unique_ptr<std::FILE, decltype(&std::fclose)> file(out, &std::fclose);
    if (std::fprintf(out, "frame,time_s,car,corner,on,centre_entry,tread_entry\n") < 0 || std::fflush(out) != 0)
    {
        LogError("Cannot write the wheel surface trace header");
        return false;
    }
    OpenTrace(path, false, 0, true);
    if (!trace_) return false;
    traceScratch_->surfaces = std::move(file);
    return true;
}

bool ScreamerScene::FinishWheelSurfaceTrace()
{
    if (!traceScratch_ || !traceScratch_->surfaces) return false;
    auto& scratch = *traceScratch_;
    const size_t expected = scratch.surfaceFrame * cars_.size() * 4;
    const bool ok = expected && scratch.surfaceRows == expected &&
                    std::fflush(trace_) == 0 && !std::ferror(trace_) && !std::ferror(scratch.surfaces.get());
    if (std::fclose(scratch.surfaces.release()) == 0 && ok) return true;
    LogError("Incomplete physics or wheel surface trace (%zu of %zu wheel samples written)", scratch.surfaceRows, expected);
    return false;
}

void ScreamerScene::OpenTrace(const std::wstring& path, bool displayWheels, int renderFrames, bool exclusive)
{
    traceDisplayWheels_ = displayWheels;
    if (trace_ && std::fclose(trace_) != 0) LogError("Failed to finish the physics trace");
    trace_ = nullptr;
    traceScratch_.reset();
    if (_wfopen_s(&trace_, path.c_str(), exclusive ? L"wbx" : L"wb") != 0 || !trace_)
    {
        LogError("Cannot write the physics trace %s", WideToUtf8(path).c_str());
        return;
    }
    std::string names;
    for (const char* n : kFields) names += std::string(n) + '\0';
    const uint32_t head[5] = {0x43525450u /* "PTRC" */, 1u, uint32_t(cars_.size()), kFieldCount, uint32_t(names.size())};
    traceScratch_ = std::make_unique<TraceScratch>();
    auto& scratch = *traceScratch_;
    // Never block a timed frame on a disk flush when the entire capture fits.
    // Allocate and touch the pages before the first write, during loading.
    const size_t recordBytes = sizeof(float) * (1 + cars_.size() * kFieldCount);
    if (const size_t bytes = TraceBufferBytes(renderFrames, sizeof(head) + names.size(), recordBytes))
    {
        scratch.fileBuffer.reset(new (std::nothrow) char[bytes]());
        if (!scratch.fileBuffer || std::setvbuf(trace_, scratch.fileBuffer.get(), _IOFBF, bytes) != 0)
        {
            scratch.fileBuffer.reset();
            LogWarn("Physics trace will stream during rendering");
        }
    }
    std::fwrite(head, sizeof(head), 1, trace_);
    std::fwrite(names.data(), 1, names.size(), trace_);

    // Keep wheels separate: steering, spin and suspension do not use the body's matrix.
    // The full 3D shell positions are already retained by BuildCollision (no light beams).
    scratch.models.resize(models_.size());
    scratch.drawn.resize(cars_.size());
    scratch.boxes.resize(cars_.size());
    scratch.record.resize(1 + cars_.size() * kFieldCount);
    size_t maxPoints = 0;
    for (size_t k = 0; k < models_.size(); ++k)
    {
        size_t points = models_[k].collisionPoints.size();
        for (const Wheel& w : models_[k].wheels)
        {
            std::vector<XMFLOAT3> pts;
            for (uint32_t i = w.mesh.indexStart; i + 2 < w.mesh.indexStart + w.mesh.indexCount && i + 2 < indices_.size(); i += 3)
            {
                const Vertex& a = vertices_[indices_[i]];
                const Vertex& b = vertices_[indices_[i + 1]];
                const Vertex& c = vertices_[indices_[i + 2]];
                if ((a.pattern & 255u) != kPatternAtlasAlpha || atlasW_ != 256)
                {
                    pts.insert(pts.end(), {a.pos, b.pos, c.pos});
                    continue;
                }
                // Legacy rims are masked rectangles. Their invisible, spinning corners
                // must not become false collision points in the diagnostic outline.
                const int width = int(a.texSize & 65535u) + 1, height = int(a.texSize >> 16) + 1;
                auto covered = [&](int x, int y) {
                    if (x < 0 || y < 0 || x >= width || y >= height) return false;
                    const size_t address = size_t(a.texBase) + size_t(y) * 256 + size_t(x);
                    return address * 4 + 3 < atlas_.size() && atlas_[address * 4 + 3] >= 128;
                };
                for (const Vertex* v : {&a, &b, &c})
                    if (covered(std::clamp(int(v->uv.x * float(width) / 256.0f), 0, width - 1),
                                std::clamp(int(v->uv.y * float(height) / 256.0f), 0, height - 1))) pts.push_back(v->pos);
                const float ux = b.uv.x - a.uv.x, uy = b.uv.y - a.uv.y;
                const float vx = c.uv.x - a.uv.x, vy = c.uv.y - a.uv.y;
                const float det = ux * vy - uy * vx;
                if (std::fabs(det) < 1e-8f) continue;
                for (int y = 0; y < height; ++y)
                    for (int x = 0; x < width; ++x)
                    {
                        if (!covered(x, y) || (covered(x - 1, y) && covered(x + 1, y) && covered(x, y - 1) && covered(x, y + 1))) continue;
                        for (const XMFLOAT2& corner : {XMFLOAT2(0, 0), XMFLOAT2(1, 0), XMFLOAT2(0, 1), XMFLOAT2(1, 1), XMFLOAT2(.5f, .5f)})
                        {
                            const float pu = (float(x) + corner.x) * 256.0f / float(width) - a.uv.x;
                            const float pv = (float(y) + corner.y) * 256.0f / float(height) - a.uv.y;
                            const float u = (pu * vy - pv * vx) / det, v = (ux * pv - uy * pu) / det;
                            if (u < -1e-5f || v < -1e-5f || u + v > 1.00001f) continue;
                            pts.push_back({a.pos.x + u * (b.pos.x - a.pos.x) + v * (c.pos.x - a.pos.x),
                                           a.pos.y + u * (b.pos.y - a.pos.y) + v * (c.pos.y - a.pos.y),
                                           a.pos.z + u * (b.pos.z - a.pos.z) + v * (c.pos.z - a.pos.z)});
                        }
                    }
            }
            std::sort(pts.begin(), pts.end(), [](const XMFLOAT3& a, const XMFLOAT3& b) {
                if (a.x != b.x) return a.x < b.x;
                if (a.y != b.y) return a.y < b.y;
                return a.z < b.z;
            });
            pts.erase(std::unique(pts.begin(), pts.end(), [](const XMFLOAT3& a, const XMFLOAT3& b) {
                return a.x == b.x && a.y == b.y && a.z == b.z;
            }), pts.end());
            points += pts.size();
            scratch.models[k].wheels.push_back(std::move(pts));
        }
        for (size_t i = k; i < cars_.size(); i += models_.size()) scratch.drawn[i].reserve(points);
        maxPoints = std::max(maxPoints, points);
    }
    scratch.projected.reserve(maxPoints);
    scratch.hullA.reserve(2 * maxPoints);
    scratch.hullB.reserve(2 * maxPoints);
    // A convex outline has at most one corner per input point. The wall grid
    // returns each face at most once, even when it spans several cells.
    scratch.local.reserve(maxPoints);
    scratch.candidates.reserve(world_.GetStats().wallFaces);
    LogInfo("Physics trace: %s, %u fields per car", WideToUtf8(path).c_str(), kFieldCount);
}

SceneCounters ScreamerScene::TimingCounters() const
{
    return {physicsTicks_, traceScratch_ ? traceScratch_->measureTicks : 0, traceScratch_ ? traceScratch_->writeTicks : 0};
}

void ScreamerScene::TraceFrame()
{
    if (!trace_) return;
    LARGE_INTEGER start, measured, written;
    QueryPerformanceCounter(&start);
    const size_t n = cars_.size();
    auto& scratch = *traceScratch_;
    auto& rec = scratch.record;
    rec.assign(1 + n * kFieldCount, 0.0f);
    rec[0] = float(simTime_);

    // --wheel-view-trace uses the same PTRC format to audit the final
    // rendered tyres. The ordinary trace retains physical wheel centres.
    auto wheelPose = [&](size_t i) {
        const auto& d = draws_[i];
        const XMFLOAT4X4 pose = traceDisplayWheels_ ? d.DisplayWorld() : d.world;
        return XMLoadFloat4x4(&pose);
    };

    // Outlines as drawn (world) and the footprint boxes. Two cars are compared in the plane
    // across their mean road normal (on a banked road their bodies lean over the road).
    auto& drawn = scratch.drawn;
    auto& boxes = scratch.boxes;
    drawn.resize(n);
    boxes.resize(n);
    for (size_t k = 0; k < n; ++k)
    {
        drawn[k].clear();
        const XMMATRIX B = XMLoadFloat4x4(&draws_[carDrawStart_[k]].world);
        for (const XMFLOAT3& p : models_[k % models_.size()].collisionPoints)
        {
            XMFLOAT3 w;
            XMStoreFloat3(&w, XMVector3TransformCoord(XMLoadFloat3(&p), B));
            drawn[k].push_back(w);
        }
        const TraceModel& tm = scratch.models[k % scratch.models.size()];
        for (size_t wheel = 0; wheel < tm.wheels.size(); ++wheel)
        {
            const XMMATRIX W = wheelPose(carDrawStart_[k] + 1 + wheel);
            for (const XMFLOAT3& p : tm.wheels[wheel])
            {
                XMFLOAT3 w;
                XMStoreFloat3(&w, XMVector3TransformCoord(XMLoadFloat3(&p), W));
                drawn[k].push_back(w);
            }
        }
        boxes[k] = CarBox(k);
    }
    auto& projected = scratch.projected;
    auto planar = [&](size_t k, XMVECTOR u, XMVECTOR v, Outline& out) {
        projected.clear();
        for (const XMFLOAT3& p : drawn[k])
            projected.push_back({XMVectorGetX(XMVector3Dot(XMLoadFloat3(&p), u)), 0.0f,
                                 XMVectorGetX(XMVector3Dot(XMLoadFloat3(&p), v))});
        Hull(projected, out);
    };

    auto& candidates = scratch.candidates;
    for (size_t k = 0; k < n; ++k)
    {
        const CarState& c = cars_[k];
        const CarModel& m = models_[k % models_.size()];
        float* r = &rec[1 + k * kFieldCount];
        const Path& path = paths_[c.path];
        const float vals[] = {float(c.path), c.s, c.lateral, c.v, c.latVel, c.yawOfs, c.yawRate, c.slip, c.roll,
                              c.pitch, c.steer, SamplePath(path, c.s).bank, c.pos.x, c.pos.y, c.pos.z, c.fwd.x,
                              c.fwd.y, c.fwd.z, c.right.x, c.right.y, c.right.z, c.up.x, c.up.y, c.up.z};
        size_t f = 0;
        for (float v : vals) r[f++] = v;
        const XMFLOAT4X4& B = draws_[carDrawStart_[k]].world;
        for (int i = 0; i < 4; ++i)
            for (int j = 0; j < 3; ++j) r[f++] = B.m[i][j];

        // Tyres (kind 2; corners FL, FR, RL, RR by their model offsets: front = -Z, left = +X).
        for (size_t wi = 0; wi < m.wheels.size(); ++wi)
        {
            const Wheel& w = m.wheels[wi];
            if (w.spins) continue;
            const int corner = (w.front ? 0 : 2) + (w.offset.x > 0.0f ? 0 : 1);
            float* t = r + f + corner * 9;
            const XMMATRIX W = wheelPose(carDrawStart_[k] + 1 + wi);
            // Tyre shape from its mesh: radius in y / z, tread across x.
            float rad = 0.0f, x0 = 1e9f, x1 = -1e9f;
            for (uint32_t i = w.mesh.indexStart; i < w.mesh.indexStart + w.mesh.indexCount; ++i)
            {
                const XMFLOAT3& q = vertices_[indices_[i]].pos;
                rad = std::max(rad, std::sqrt(q.y * q.y + q.z * q.z));
                x0 = std::min(x0, q.x), x1 = std::max(x1, q.x);
            }
            const XMVECTOR centre = XMVector3TransformCoord(XMVectorZero(), W);
            t[0] = XMVectorGetX(centre), t[1] = XMVectorGetY(centre), t[2] = XMVectorGetZ(centre);
            float pen = -1e9f, hLo = 1e9f, hHi = -1e9f;
            int centreEntry = -1, treadEntry = -1;
            for (int a = -6; a <= 6; ++a)
            {
                const float ang = float(a) * (XM_PI / 24.0f); // +-45 deg around the bottom
                for (float x : {x0, 0.5f * (x0 + x1), x1})
                {
                    const XMVECTOR q =
                        XMVector3TransformCoord(XMVectorSet(x, -rad * std::cos(ang), rad * std::sin(ang), 1.0f), W);
                    // The road the tyre stands on: the face nearest to the tyre's bottom (a point of
                    // the tread up its arc must not pick a plane lying above the road there).
                    float h;
                    int entry;
                    if (!world_.SurfaceHeight(XMVectorGetX(q), XMVectorGetZ(q), t[1] - rad, h, nullptr,
                                              scratch.surfaces ? &entry : nullptr)) continue;
                    if (scratch.surfaces && h - XMVectorGetY(q) > pen) treadEntry = entry;
                    pen = std::max(pen, h - XMVectorGetY(q));
                    if (std::abs(a) <= 3) hLo = std::min(hLo, h), hHi = std::max(hHi, h);
                }
            }
            float ground = t[1] - rad;
            XMFLOAT3 nrm = {0, 1, 0};
            world_.SurfaceHeight(t[0], t[2], t[1] - rad, ground, &nrm, scratch.surfaces ? &centreEntry : nullptr);
            t[3] = pen > -1e8f ? pen : 0.0f;
            t[4] = ground;
            t[5] = hHi > hLo ? hHi - hLo : 0.0f;
            t[6] = nrm.y;
            t[7] = TraceTravel(k, size_t(corner));
            t[8] = TraceOnGround(k, size_t(corner)) ? 1.0f : 0.0f;
            // Nine significant digits round-trip the exact float32 PTRC clock.
            if (scratch.surfaces && std::fprintf(scratch.surfaces.get(), "%zu,%.9g,%zu,%d,%d,%d,%d\n",
                scratch.surfaceFrame, rec[0], k, corner, int(t[8]), centreEntry, treadEntry) > 0)
                ++scratch.surfaceRows;
        }
        f += 4 * 9;

        // Other cars.
        float carPen = 0.0f, boxPen = 0.0f;
        int with = -1;
        for (size_t j = 0; j < n; ++j)
        {
            if (j == k || std::fabs(cars_[j].pos.y - c.pos.y) > 1.5f) continue;
            const float dx = cars_[j].pos.x - c.pos.x, dz = cars_[j].pos.z - c.pos.z;
            if (dx * dx + dz * dz > 100.0f) continue;
            const XMVECTOR up = XMVector3Normalize(XMLoadFloat3(&c.up) + XMLoadFloat3(&cars_[j].up));
            const XMVECTOR u = XMVector3Normalize(XMVector3Cross(up, XMLoadFloat3(&c.fwd)));
            const XMVECTOR v = XMVector3Cross(u, up);
            planar(k, u, v, scratch.hullA);
            planar(j, u, v, scratch.hullB);
            const float d = PolyOverlap(scratch.hullA, scratch.hullB);
            if (d > carPen) carPen = d, with = int(j);
            boxPen = std::max(boxPen, -FootprintGap(boxes[k], boxes[j]));
        }
        r[f++] = carPen;
        r[f++] = float(with);
        r[f++] = boxPen;

        // Walls: project the actual drawn body/wheel poses into the chassis frame.
        CollisionWorld::Box chassis = boxes[k];
        chassis.base = c.pos;
        projected.clear();
        for (const XMFLOAT3& p : drawn[k])
        {
            const XMVECTOR d = XMLoadFloat3(&p) - XMLoadFloat3(&c.pos);
            projected.push_back({XMVectorGetX(XMVector3Dot(d, XMLoadFloat3(&c.right))), 0.0f,
                                 XMVectorGetX(XMVector3Dot(d, XMLoadFloat3(&c.fwd)))});
        }
        Hull(projected, scratch.hullA);
        auto& local = scratch.local;
        local.clear();
        for (const XMFLOAT3& q : scratch.hullA) local.push_back({q.x, q.z});
        world_.GatherWalls(boxes[k], 0.5f, candidates);
        r[f++] = world_.OutlineWallDepth(chassis, local, candidates);
        CollisionWorld::WallContact wc;
        r[f++] = world_.DeepestWallContact(boxes[k], candidates, wc) ? wc.depth : 0.0f;

        uint32_t events = 0;
        float closing = 0.0f;
        for (const ContactEvent& e : contacts_)
            if (e.carA == k) ++events, closing = std::max(closing, e.relSpeed);
        r[f++] = float(events);
        r[f++] = closing;
        r[f++] = float(traceSubsteps_);
        const PathFrame lf = SamplePath(path, c.s);
        r[f++] = lf.pos.y - c.lateral * std::sin(lf.bank);
        r[f++] = CarInWorld(k) ? 1.0f : 0.0f;
    }
    traceSubsteps_ = 0;
    QueryPerformanceCounter(&measured);
    std::fwrite(rec.data(), sizeof(float), rec.size(), trace_);
    if (scratch.surfaces) ++scratch.surfaceFrame;
    QueryPerformanceCounter(&written);
    scratch.measureTicks += measured.QuadPart - start.QuadPart;
    scratch.writeTicks += written.QuadPart - measured.QuadPart;
}

