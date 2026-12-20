#include "S1RaceCars.h"

#include "Common.h"
#include "S1Paint.h"
#include "S1Scenery.h"
#include "WheelArch.h"
#include <filesystem>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <map>
#include <unordered_map>

using namespace DirectX;

namespace
{
constexpr uint32_t kGlassBit = 0x8000u; // glass faces (material type 160, tools/export_track.py)
constexpr UINT kGutter = 16;            // HD texels kept around each rectangle (tools/hd_textures.py GUTTER)
constexpr UINT kHdWidth = 4096;         // the compact HD atlas's width

struct Part
{
    uint32_t start = 0, count = 0, kind = 0, owner = 0;
    XMFLOAT3 offset = {};
};

bool ReadAll(const std::wstring& path, std::vector<uint8_t>& data)
{
    std::ifstream f(path, std::ios::binary);
    if (!f) return false;
    f.seekg(0, std::ios::end);
    const std::streamoff n = f.tellg();
    if (n <= 0) return false;
    data.resize(size_t(n));
    f.seekg(0, std::ios::beg);
    return bool(f.read(reinterpret_cast<char*>(data.data()), n));
}

template <typename T> bool Get(const std::vector<uint8_t>& d, size_t& p, T& v)
{
    if (p + sizeof(T) > d.size()) return false;
    std::memcpy(&v, d.data() + p, sizeof(T));
    p += sizeof(T);
    return true;
}
} // namespace

size_t S1RaceCars::Parts() const
{
    size_t n = 0;
    for (const S1RaceCarModel& m : models)
        if (m.present) n += 2 + m.wheels.size();
    return n;
}

// Car bodies are low-poly and flat-faced: vertex normals are smoothed across gentle edges so
// ray-traced clear-coat reflections flow over the body instead of mirroring every facet; creases
// (> ~35 degrees) stay sharp. The original look draws textures unlit, so only reflections and the
// sun-facing term of the RT shadows see the change. Both ranges share one neighbourhood (the lit
// lamps are copies of body faces).
void SmoothCarNormals(std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, const MeshRange& a,
                      const MeshRange& b)
{
    constexpr float kCosCrease = 0.82f;
    auto key = [](const XMFLOAT3& p) { // 1 mm grid
        const uint64_t x = static_cast<uint64_t>(std::llround(p.x * 1000.0f)) & 0x1FFFFF;
        const uint64_t y = static_cast<uint64_t>(std::llround(p.y * 1000.0f)) & 0x1FFFFF;
        const uint64_t z = static_cast<uint64_t>(std::llround(p.z * 1000.0f)) & 0x1FFFFF;
        return (x << 42) | (y << 21) | z;
    };
    // Area-weighted triangle normals around each position.
    std::unordered_map<uint64_t, std::vector<XMFLOAT3>> around;
    std::vector<uint32_t> verts;
    for (const MeshRange* r : {&a, &b})
    {
        for (uint32_t k = r->indexStart; k + 3 <= r->indexStart + r->indexCount; k += 3)
        {
            const Vertex& v0 = vertices[indices[k]];
            const XMVECTOR p0 = XMLoadFloat3(&v0.pos);
            XMVECTOR n = XMVector3Cross(XMLoadFloat3(&vertices[indices[k + 1]].pos) - p0,
                                        XMLoadFloat3(&vertices[indices[k + 2]].pos) - p0);
            if (XMVectorGetX(XMVector3Dot(n, XMLoadFloat3(&v0.normal))) < 0.0f) n = -n;
            XMFLOAT3 nf;
            XMStoreFloat3(&nf, n);
            for (int j = 0; j < 3; ++j)
            {
                around[key(vertices[indices[k + j]].pos)].push_back(nf);
                verts.push_back(indices[k + j]);
            }
        }
    }
    std::sort(verts.begin(), verts.end());
    verts.erase(std::unique(verts.begin(), verts.end()), verts.end());
    std::vector<XMFLOAT3> smooth(verts.size());
    for (size_t i = 0; i < verts.size(); ++i)
    {
        const Vertex& v = vertices[verts[i]];
        const XMVECTOR own = XMVector3Normalize(XMLoadFloat3(&v.normal));
        XMVECTOR sum = XMVectorZero();
        for (const XMFLOAT3& f : around[key(v.pos)])
        {
            const XMVECTOR n = XMLoadFloat3(&f);
            if (XMVectorGetX(XMVector3Dot(XMVector3Normalize(n), own)) >= kCosCrease) sum += n;
        }
        XMStoreFloat3(&smooth[i], XMVectorGetX(XMVector3LengthSq(sum)) > 1e-12f ? XMVector3Normalize(sum) : own);
    }
    // A mirror shares its edge with the bevel. Blending the bevel into the plate
    // curves the reflection and can flip the horizon. Keep smoothing the housing.
    for (size_t i = 0; i < verts.size(); ++i)
    {
        Vertex& v = vertices[verts[i]];
        if ((v.pattern & 255u) != kPatternMirror) v.normal = smooth[i];
    }
}

bool LoadS1RaceCars(const std::wstring& scrmPath, S1RaceCars& out, std::string* error)
{
    auto fail = [&](const std::string& why) {
        if (error) *error = why;
        return false;
    };
    out = S1RaceCars();
    out.track = scrmPath;
    std::vector<uint8_t> d;
    if (!ReadAll(scrmPath, d)) return fail("cannot read " + WideToUtf8(scrmPath));
    size_t p = 0;
    char magic[4] = {};
    uint32_t version = 0, vertexCount = 0, indexCount = 0, partCount = 0, atlasW = 0, atlasH = 0, pathCount = 0, skyRow = 0;
    float fog[6] = {};
    if (d.size() < 4) return fail("not a .scrm file");
    std::memcpy(magic, d.data(), 4);
    p = 4;
    if (std::memcmp(magic, "SCRM", 4) != 0 || !Get(d, p, version) || (version != 4 && version != 5) || !Get(d, p, vertexCount) ||
        !Get(d, p, indexCount) || !Get(d, p, partCount) || !Get(d, p, atlasW) || !Get(d, p, atlasH) || !Get(d, p, pathCount) ||
        !Get(d, p, skyRow))
        return fail("not a .scrm v4/v5 file");
    for (float& f : fog)
        if (!Get(d, p, f)) return fail("truncated header");
    if (atlasW != 256 || partCount > 100000) return fail("unexpected atlas width or part count");
    // Parts: the cars' (kind 1 body, 2 tyre, 3 hub disc, 4 / 5 lit lamps), by their model (owner).
    bool frontLip = false, frontContacts = false;
    float frontRadius[2] = {};
    std::vector<Part> parts;
    for (uint32_t i = 0; i < partCount; ++i)
    {
        Part q;
        uint32_t kind = 0, owner = 0;
        float radius = 0.0f;
        p += 32; // name
        if (!Get(d, p, q.start) || !Get(d, p, q.count) || !Get(d, p, kind) || !Get(d, p, owner) || !Get(d, p, q.offset.x) ||
            !Get(d, p, q.offset.y) || !Get(d, p, q.offset.z) || !Get(d, p, radius))
            return fail("truncated part table");
        if (kind == 1 && owner == 0) frontLip = wheelArch::FlushFront(owner, radius);
        if (kind == 6 && owner == 0) frontContacts = radius == -15.0f && q.count > 0;
        if (kind == 2 && owner == 0 && q.offset.z < 0 && radius > 0) frontRadius[q.offset.x > 0 ? 1 : 0] = radius;
        q.kind = kind;
        q.owner = owner;
        if (kind >= 1 && kind <= 5 && owner < 16) parts.push_back(q);
    }
    const size_t vertexAt = p, indexAt = vertexAt + size_t(vertexCount) * sizeof(Vertex);
    const size_t atlasAt = indexAt + size_t(indexCount) * 4;
    if (atlasAt + size_t(atlasW) * atlasH * 4 > d.size()) return fail("truncated vertices, indices or atlas");
    const Vertex* srcV = reinterpret_cast<const Vertex*>(d.data() + vertexAt);
    const uint32_t* srcI = reinterpret_cast<const uint32_t*>(d.data() + indexAt);
    for (const Part& q : parts)
        if (q.count % 3 != 0 || size_t(q.start) + q.count > indexCount) return fail("a car part's range is outside the indices");

    // The parts' vertices, once each, in a compact buffer.
    std::unordered_map<uint32_t, uint32_t> remap;
    auto copyRange = [&](const Part& q) {
        MeshRange r;
        r.indexStart = uint32_t(out.indices.size());
        for (uint32_t k = q.start; k < q.start + q.count; ++k)
        {
            const uint32_t v = srcI[k];
            if (v >= vertexCount) return MeshRange{0, 0};
            auto it = remap.find(v);
            if (it == remap.end())
            {
                it = remap.emplace(v, uint32_t(out.vertices.size())).first;
                out.vertices.push_back(srcV[v]);
            }
            out.indices.push_back(it->second);
        }
        r.indexCount = q.count;
        return r;
    };
    uint32_t models = 0;
    for (const Part& q : parts) models = std::max(models, q.owner + 1);
    out.models.assign(models, S1RaceCarModel());
    std::vector<MeshRange> lamps(models);
    for (const Part& q : parts)
    {
        S1RaceCarModel& m = out.models[q.owner];
        if (q.kind == 1)
        {
            m.body = copyRange(q);
            m.present = m.body.indexCount > 0;
        }
        else if (q.kind == 4 || q.kind == 5) lamps[q.owner] = copyRange(q); // only for the normals' neighbourhood
        else
        {
            S1RaceCarModel::Wheel w;
            w.mesh = copyRange(q);
            w.offset = q.offset;
            // CAR SELECTION shows the same assembly at rest. Keep the
            // original pivot for the dimensions used to frame the model.
            if (frontLip && frontContacts && q.owner == 0 && w.offset.z < 0)
                w.displayX = std::copysign(wheelArch::kFrontShift * frontRadius[w.offset.x > 0 ? 1 : 0], w.offset.x);
            if (w.mesh.indexCount > 0) m.wheels.push_back(w);
        }
    }
    bool any = false;
    for (uint32_t k = 0; k < models; ++k)
    {
        S1RaceCarModel& m = out.models[k];
        if (!m.present) continue;
        any = true;
        // As the race: the body's normals smoothed (with its lamps), the cabin from the glass faces, the glass faces
        // after the opaque ones (their own draw).
        SmoothCarNormals(out.vertices, out.indices, m.body, lamps[k]);
        float belt = 1e9f, roof = -1e9f, roofZ = 0.0f, halfWidth = 0.0f;
        for (uint32_t i = m.body.indexStart; i < m.body.indexStart + m.body.indexCount; ++i)
        {
            const Vertex& v = out.vertices[out.indices[i]];
            if ((v.pattern & kGlassBit) == 0) continue;
            belt = std::min(belt, v.pos.y);
            if (v.pos.y > roof)
            {
                roof = v.pos.y;
                roofZ = v.pos.z;
            }
        }
        for (uint32_t i = m.body.indexStart; i < m.body.indexStart + m.body.indexCount; ++i)
        {
            const Vertex& v = out.vertices[out.indices[i]];
            if ((v.pattern & kGlassBit) != 0 && v.pos.y < belt + 0.15f) halfWidth = std::max(halfWidth, std::fabs(v.pos.x));
        }
        if (roof > belt) m.cabin = XMFLOAT4(belt, roof, roofZ + 0.25f, std::max(halfWidth, 0.5f));
        std::vector<uint32_t> opaque, glass;
        for (uint32_t i = m.body.indexStart; i + 3 <= m.body.indexStart + m.body.indexCount; i += 3)
        {
            std::vector<uint32_t>& dst = (out.vertices[out.indices[i]].pattern & kGlassBit) ? glass : opaque;
            dst.insert(dst.end(), out.indices.begin() + i, out.indices.begin() + i + 3);
        }
        std::copy(opaque.begin(), opaque.end(), out.indices.begin() + m.body.indexStart);
        std::copy(glass.begin(), glass.end(), out.indices.begin() + m.body.indexStart + opaque.size());
        m.glass = {m.body.indexStart + uint32_t(opaque.size()), uint32_t(glass.size())};
        m.body.indexCount = uint32_t(opaque.size());
        // Its extent (body and wheels).
        auto extent = [&](const MeshRange& r, const XMFLOAT3& o) {
            for (uint32_t i = r.indexStart; i < r.indexStart + r.indexCount; ++i)
            {
                const XMFLOAT3& q = out.vertices[out.indices[i]].pos;
                m.halfLength = std::max(m.halfLength, std::fabs(q.z + o.z));
                m.halfWidth = std::max(m.halfWidth, std::fabs(q.x + o.x));
                m.roof = std::max(m.roof, q.y + o.y);
            }
        };
        extent(m.body, XMFLOAT3(0, 0, 0));
        extent(m.glass, XMFLOAT3(0, 0, 0));
        for (const S1RaceCarModel::Wheel& w : m.wheels) extent(w.mesh, w.offset);
    }
    if (!any) return fail("the track has no car model");

    // Include both sets of texels before compacting either atlas.
    S1Paint paint;
    if (paint.Load(scrmPath) && paint.Matches(atlasW, atlasH))
    {
        for (auto& m : out.models)
            if (m.present && paint.HasExterior(m.body, out.vertices, out.indices))
                m.alternate = paint.Copy(m.body, out.vertices, out.indices, nullptr);
    }

    // The cars' original texels: the atlas rows their materials address (base + v * 256 + u, a material's rows in
    // one run), copied in order into a compact atlas; the vertices' addresses moved with them.
    std::vector<uint8_t> used(atlasH, 0);
    for (const Vertex& v : out.vertices)
    {
        if (!IsAtlasPattern(v.pattern & 0xFFu)) continue;
        const uint32_t maxU = v.texSize & 0xFFFFu, maxV = v.texSize >> 16;
        const uint64_t r0 = v.texBase / 256u, r1 = (uint64_t(v.texBase) + uint64_t(maxV) * 256u + maxU) / 256u;
        for (uint64_t r = r0; r <= r1 && r < atlasH; ++r) used[size_t(r)] = 1;
    }
    std::vector<uint32_t> rowOf(atlasH, 0);
    for (uint32_t r = 0; r < atlasH; ++r)
        if (used[r])
        {
            rowOf[r] = out.atlasRows++;
            out.atlas.insert(out.atlas.end(), d.begin() + atlasAt + size_t(r) * 256 * 4, d.begin() + atlasAt + size_t(r + 1) * 256 * 4);
        }
    std::vector<std::pair<uint32_t, uint32_t>> originals(out.vertices.size()); // (texBase, texSize) as in the .scrm
    for (size_t i = 0; i < out.vertices.size(); ++i)
    {
        Vertex& v = out.vertices[i];
        originals[i] = {v.texBase, v.texSize};
        v.pattern &= ~(kHdMaterialMask << 16); // the menu scene tags its own HD numbering
        if (!IsAtlasPattern(v.pattern & 0xFFu)) continue;
        const uint32_t r = v.texBase / 256u;
        if (r < atlasH) v.texBase = rowOf[r] * 256u + v.texBase % 256u;
    }
    d.clear();
    d.shrink_to_fit();

    // The HD pack (tools/hd_textures.py): the cars' materials, each rectangle with its gutter, shelf-packed.
    const auto stem = (std::filesystem::path(scrmPath).parent_path() / (S1TrackArtStem(scrmPath) + L"_hd")).wstring();
    std::vector<uint8_t> bin;
    if (!ReadAll(stem + L".bin", bin)) return true; // no HD pack: the original texels
    size_t q = 4;
    uint32_t hdVersion = 0, scale = 0, hw = 0, hh = 0, count = 0;
    if (bin.size() < 24 || std::memcmp(bin.data(), "SCHD", 4) != 0 || !Get(bin, q, hdVersion) || (hdVersion != 1 && hdVersion != 2) ||
        !Get(bin, q, scale) || !Get(bin, q, hw) || !Get(bin, q, hh) || !Get(bin, q, count) || count == 0 || count > kHdMaterialMask)
        return fail("unsupported HD pack " + WideToUtf8(stem) + ".bin");
    struct Entry
    {
        uint32_t rect[4] = {};
        uint32_t info = 0;
    };
    std::vector<Entry> entries(count);
    std::unordered_map<uint64_t, uint32_t> index;
    for (uint32_t i = 0; i < count; ++i)
    {
        uint32_t base = 0, size = 0;
        if (!Get(bin, q, base) || !Get(bin, q, size)) return fail("truncated HD pack table");
        for (uint32_t& r : entries[i].rect)
            if (!Get(bin, q, r)) return fail("truncated HD pack table");
        if (hdVersion >= 2 && !Get(bin, q, entries[i].info)) return fail("truncated HD pack table");
        index.emplace((uint64_t(base) << 32) | size, i); // the first entry (frame sequences repeat keys)
    }
    std::map<uint32_t, uint32_t> wanted; // pack entry -> compact material (0-based)
    std::vector<uint32_t> material(out.vertices.size(), 0xFFFFFFFFu);
    for (size_t i = 0; i < out.vertices.size(); ++i)
    {
        if (!IsAtlasPattern(out.vertices[i].pattern & 0xFFu)) continue;
        auto it = index.find((uint64_t(originals[i].first) << 32) | originals[i].second);
        if (it == index.end()) continue;
        auto w = wanted.emplace(it->second, uint32_t(wanted.size())).first;
        material[i] = w->second;
    }
    if (wanted.empty()) return true;
    std::vector<uint8_t> src;
    UINT sw = 0, sh = 0;
    if (!ReadImageRgba(stem + L".png", src, sw, sh) || sw != hw || sh != hh)
        return fail("the HD pack's image " + WideToUtf8(stem) + ".png is missing or of another size");
    // Shelf packing in the entries' order, rows of kHdWidth.
    std::vector<std::pair<uint32_t, uint32_t>> order(wanted.begin(), wanted.end());
    std::vector<XMUINT2> at(order.size());
    UINT x = 0, y = 0, shelf = 0;
    for (size_t k = 0; k < order.size(); ++k)
    {
        const Entry& e = entries[order[k].first];
        const UINT w = e.rect[2] + 2 * kGutter, h = (e.rect[3] & 0xFFFFu) + 2 * kGutter;
        if (w > kHdWidth) return fail("an HD rectangle is wider than the compact atlas");
        if (x + w > kHdWidth)
        {
            x = 0;
            y += shelf;
            shelf = 0;
        }
        at[k] = XMUINT2(x, y);
        x += w;
        shelf = std::max(shelf, h);
    }
    const UINT height = y + shelf;
    out.hd.width = kHdWidth;
    out.hd.height = height;
    out.hd.rgba.assign(size_t(kHdWidth) * height * 4, 0);
    out.hd.rects.assign(order.size() * 4, 0);
    for (size_t k = 0; k < order.size(); ++k)
    {
        const Entry& e = entries[order[k].first];
        const uint32_t compact = order[k].second;
        const UINT rw = e.rect[2], rh = e.rect[3] & 0xFFFFu;
        for (UINT yy = 0; yy < rh + 2 * kGutter; ++yy)
        {
            const int sy = std::clamp(int(e.rect[1]) - int(kGutter) + int(yy), 0, int(sh) - 1);
            for (UINT xx = 0; xx < rw + 2 * kGutter; ++xx)
            {
                const int sx = std::clamp(int(e.rect[0]) - int(kGutter) + int(xx), 0, int(sw) - 1);
                std::memcpy(&out.hd.rgba[(size_t(at[k].y + yy) * kHdWidth + at[k].x + xx) * 4], &src[(size_t(sy) * sw + size_t(sx)) * 4], 4);
            }
        }
        out.hd.rects[compact * 4 + 0] = at[k].x + kGutter;
        out.hd.rects[compact * 4 + 1] = at[k].y + kGutter;
        out.hd.rects[compact * 4 + 2] = rw;
        out.hd.rects[compact * 4 + 3] = rh | ((e.info & 0xFFu) << HdTexturePack::kClassShift);
    }
    out.hd.materials = uint32_t(order.size());
    for (size_t i = 0; i < out.vertices.size(); ++i)
        if (material[i] != 0xFFFFFFFFu)
        {
            out.vertices[i].pattern = (out.vertices[i].pattern & ~(kHdMaterialMask << 16)) | ((material[i] + 1) << 16);
            ++out.hdTagged;
        }
    return true;
}
