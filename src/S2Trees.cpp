#include "S2Trees.h"

#include "S2TreeClearance.h"
#include "S2TreeModel.h"

#include <algorithm>
#include <cmath>
#include <unordered_map>
#include <unordered_set>

namespace s2trees
{
namespace
{
using Vec = DirectX::XMFLOAT3;
struct Texture
{
    bool candidate = false, snow = false, pine = false, green = false, trunk = false, stem = false;
    bool forest = false;
    float top = 0, bottom = 0;
};

// Alpha shape survives palette changes. A trunk below a ragged crown is
// useful even under night lighting, when the leaves can be nearly grey.
// Never treat the shading flag as a plant tag. Signs use it too.
Texture Classify(const Vertex& v, const std::vector<uint8_t>& atlas)
{
    const unsigned w = (v.texSize & 65535) + 1, h = (v.texSize >> 16) + 1;
    if (w < 24 || w > 256 || h < 24 || h > 256 ||
        size_t(v.texBase) + (h-1)*256 + w > atlas.size()/4) return {};
    unsigned opaque = 0, snow = 0, green = 0, changes = 0, vertical = 0, top = 0, bottom = 0;
    const unsigned band = std::max(1u,h/10);
    for (unsigned y = 0; y < h; ++y)
    {
        bool last = false;
        for (unsigned x = 0; x < w; ++x)
        {
            const auto* p = &atlas[4*(size_t(v.texBase)+y*256+x)];
            const bool solid = p[3] >= 128;
            if (y) vertical += solid != ((p-256*4)[3] >= 128);
            changes += x && last != solid;
            last = solid;
            if (!solid) continue;
            ++opaque;
            top += y < band;
            bottom += y >= h-band;
            green += p[1] > p[2]+3 && p[1]+10 >= p[0] && p[1] > 10;
            snow += p[0] > 110 && p[2] >= p[0];
        }
    }
    Texture t;
    t.top = float(top)/(w*band);
    t.bottom = float(bottom)/(w*band);
    if (opaque < .23f*w*h || changes < h) return {};
    // Dense forest strips only show sky between the tips. Exclude smooth
    // walls and roofs even when their colours resemble shaded foliage.
    t.forest = opaque > .95f*w*h && green > .56f*opaque && t.top < .72f && t.bottom > .95f &&
               changes < 3*h;
    if (opaque > .95f*w*h && !t.forest) return {};
    t.trunk = t.bottom < .38f && t.top < .76f;
    t.snow = snow > .70f*opaque && t.top < .38f;
    t.pine = t.snow && (opaque > .42f*w*h || w < .56f*h);
    t.green = green > .63f*opaque || (green > .50f*opaque && (vertical > w*4 || changes > h*7)) ||
              (green > .44f*opaque && t.top < .15f && t.bottom > .60f && changes > h*4);
    t.stem = !t.green && !t.snow && t.top > .38f && t.bottom > .38f && opaque < .8f*w*h;
    t.candidate = t.snow || t.green || t.trunk || t.forest;
    return t;
}

struct Bounds
{
    Vec low{1e9f,1e9f,1e9f}, high{-1e9f,-1e9f,-1e9f};
    void Add(Vec p)
    {
        low = {std::min(low.x,p.x),std::min(low.y,p.y),std::min(low.z,p.z)};
        high = {std::max(high.x,p.x),std::max(high.y,p.y),std::max(high.z,p.z)};
    }
    Vec Base() const { return {.5f*(low.x+high.x),low.y,.5f*(low.z+high.z)}; }
    float Height() const { return high.y-low.y; }
};

// A cutout may be tiled, double-sided, or split at a T junction.
// Group by the two intersecting planes instead of counting faces.
struct Plane
{
    float x = 0, z = 0, d = 0, lo = 1e9f, hi = -1e9f;
    bool Accept(Vec p) const { return std::abs(x*p.x+z*p.z-d) < .055f; }
    bool Touches(Vec a, Vec b, Vec c) const
    {
        const float u = a.x*z-a.z*x, v = b.x*z-b.z*x, w = c.x*z-c.z*x;
        return std::min({u,v,w}) < hi+.10f && std::max({u,v,w}) > lo-.10f;
    }
    void Add(Vec p)
    {
        const float u = p.x*z-p.z*x;
        lo = std::min(lo,u);
        hi = std::max(hi,u);
    }
    bool Inside(Vec p) const
    {
        const float s = p.x*z-p.z*x, margin = (hi-lo)*.20f;
        return s >= lo+margin && s <= hi-margin;
    }
};

struct Group
{
    uint32_t start = 0, end = 0;
    Vec base{}, along{};
    float height = 0, span = 0;
    bool crossed = false, solid = false, snow = false, stand = false;
    unsigned kind = 0;
};

struct Scan
{
    const std::vector<Vertex>& vertices;
    const std::vector<uint32_t>& indices;
    const std::vector<uint8_t>& atlas;
    std::unordered_map<uint64_t,Texture> materials;

    const Vertex& At(uint32_t i) const { return vertices[indices[i]]; }
    static uint64_t Key(const Vertex& v) { return (uint64_t(v.texSize)<<32) | v.texBase; }
    Texture Material(const Vertex& v)
    {
        const uint64_t key = Key(v);
        auto found = materials.find(key);
        if (found != materials.end()) return found->second;
        return materials.emplace(key,Classify(v,atlas)).first->second;
    }
    static bool Same(const Vertex& a, const Vertex& b)
    {
        return a.texBase == b.texBase && a.texSize == b.texSize;
    }
    static bool Edge(const Vertex& v) { return (v.pattern&0x40ffu) == (0x4000u|kPatternAtlas); }
    static bool Alpha(const Vertex& v) { return (v.pattern&0xffu) == kPatternAtlasAlpha; }

    // A forest wall can curl outward at the crown. Its tiles still face
    // the same horizontal direction. Anchor the row to its vertical foot.
    Group Folded(uint32_t start, uint32_t limit, const Texture& tex)
    {
        if (!(tex.green || tex.forest) || tex.bottom < .95f || tex.top > .72f) return {};
        Bounds box, base;
        Plane axis;
        uint32_t i = start;
        bool upright = false;
        while (i < limit && Alpha(At(i)) && Same(At(i),At(start)))
        {
            const auto& p = At(i).pos;
            const auto& q = At(i+1).pos;
            const auto& r = At(i+2).pos;
            const float dx = q.x-p.x, dy = q.y-p.y, dz = q.z-p.z;
            const float nx = dy*(r.z-p.z)-dz*(r.y-p.y), nz = dx*(r.y-p.y)-dy*(r.x-p.x);
            const float length = std::hypot(nx,nz);
            if (length < 1e-6f) return {};
            const float lean = std::abs(dz*(r.x-p.x)-dx*(r.z-p.z))/length;
            if (lean > .8f || (i == start && lean < .2f)) return {};
            if (i == start) axis = Plane{nx/length,nz/length};
            if (std::abs(axis.x*nx+axis.z*nz) < .999f*length) break;
            for (auto v : {p,q,r})
            {
                if (lean < .05f)
                {
                    if (!upright) axis.d = axis.x*v.x+axis.z*v.z;
                    if (!axis.Accept(v)) return {};
                    upright = true;
                    base.Add(v);
                    axis.Add(v);
                }
                box.Add(v);
            }
            i += 3;
        }
        const float h = box.Height();
        if (!upright || h < 10 || base.Height() < h*.45f || base.low.y > box.low.y+.1f ||
            axis.hi-axis.lo < h*.4f) return {};
        Group g{start,i};
        g.base = base.Base();
        g.height = h;
        g.along = {axis.z,0,-axis.x};
        g.span = axis.hi-axis.lo;
        g.stand = true;
        return g;
    }

    // Two-part cutouts can bend out of plane. Look for an angled stem
    // meeting a crown, or a full-height snow silhouette with a leaning
    // second face. Never retire one material without its partner.
    Group Joined(uint32_t start, uint32_t limit, const Texture& tex)
    {
        const bool snow = tex.snow && tex.trunk && !tex.pine;
        if (!snow && !tex.stem) return {};
        uint32_t i = start;
        auto part = [&](Bounds& box) {
            const auto& v = At(i);
            while (i < limit && Alpha(At(i)) && Same(v,At(i)))
            {
                for (unsigned j = 0; j < 3; ++j) box.Add(At(i+j).pos);
                i += 3;
            }
        };
        Bounds a, b;
        part(a);
        const float h = a.Height();
        if (h < 7 || i >= limit || !Alpha(At(i))) return {};
        const Texture other = Material(At(i));
        if (snow ? !(other.snow && other.trunk) : !(other.green && other.trunk)) return {};
        const uint32_t split = i;
        part(b);
        if (a.low.x > b.high.x || a.high.x < b.low.x || a.low.z > b.high.z || a.high.z < b.low.z)
            return {};
        const float w = b.high.x-b.low.x, d = b.high.z-b.low.z;
        if (std::min(w,d) < .20f*h || std::max(w,d) > 1.25f*h) return {};
        if (snow)
        {
            if (std::abs(a.low.y-b.low.y) > .1f || std::abs(a.high.y-b.high.y) > .1f) return {};
            // Upright crossed tiles are handled by Cards, including the
            // case where each plane uses a different material.
            const auto& p = At(split).pos;
            const auto& q = At(split+1).pos;
            const auto& r = At(split+2).pos;
            const float dx = q.x-p.x, dy = q.y-p.y, dz = q.z-p.z;
            const float nx = dy*(r.z-p.z)-dz*(r.y-p.y), nz = dx*(r.y-p.y)-dy*(r.x-p.x);
            const float ny = dz*(r.x-p.x)-dx*(r.z-p.z);
            if (std::abs(ny) < .15f*std::hypot(nx,nz)) return {};
        }
        else if (std::max(a.high.x-a.low.x,a.high.z-a.low.z) > .60f*h ||
                 std::abs(a.high.y-b.low.y) > .12f*h || b.Height() < .25f*h || b.Height() > h)
            return {};
        Bounds foot;
        const uint32_t first = snow ? split : start, last = snow ? i : split;
        for (uint32_t j = first; j < last; ++j)
            if (At(j).pos.y <= a.low.y+.12f) foot.Add(At(j).pos);
        if (foot.low.x > foot.high.x) return {};
        Group g{start,i};
        g.base = foot.Base();
        g.height = b.high.y-a.low.y;
        g.solid = true;
        g.kind = snow ? 0 : 2;
        g.snow = snow;
        return g;
    }

    // Some slender conifers were revolved around their axis by the prop
    // generator. Each mesh proceeds from the foot to the tip in rings.
    Group Revolved(uint32_t start, uint32_t limit, const Texture& tex) const
    {
        Group g{start,start};
        if (!tex.pine || !tex.trunk) return g;
        const auto& first = At(start);
        Bounds box;
        while (g.end < limit && Edge(At(g.end)) && Same(first,At(g.end)))
        {
            if (std::max({At(g.end).pos.y,At(g.end+1).pos.y,At(g.end+2).pos.y}) + .2f < box.high.y) break;
            for (unsigned j = 0; j < 3; ++j) box.Add(At(g.end+j).pos);
            g.end += 3;
        }
        const float w = box.high.x-box.low.x, depth = box.high.z-box.low.z;
        if (g.end-start >= 240 && box.Height() >= 7 && w > 1 && std::abs(w-depth) < .1f*w &&
            box.Height() > 1.6f*w)
        {
            g.base = box.Base();
            g.height = box.Height();
            g.snow = g.solid = true;
            g.kind = 1;
        }
        return g;
    }

    Group Cards(uint32_t start, uint32_t limit, const Texture& tex)
    {
        Group g{start,start};
        const auto& first = At(start);
        Bounds box;
        Plane axes[2]{};
        unsigned planes = 0;
        while (g.end < limit)
        {
            const auto& a = At(g.end);
            if (!Alpha(a)) break;
            if (!Same(first,a) && !(tex.snow && Material(a).snow)) break;
            const Vec p = a.pos, q = At(g.end+1).pos, r = At(g.end+2).pos;
            const float dx = q.x-p.x, dy = q.y-p.y, dz = q.z-p.z;
            float x = dy*(r.z-p.z)-dz*(r.y-p.y), z = dx*(r.y-p.y)-dy*(r.x-p.x);
            const float length = std::sqrt(x*x+z*z);
            if (length < 1e-6f || std::abs(dz*(r.x-p.x)-dx*(r.z-p.z)) > .10f*length) break;
            x /= length;
            z /= length;
            unsigned axis = 0;
            while (axis < planes && !(axes[axis].Accept(p) && axes[axis].Accept(q) && axes[axis].Accept(r)))
                ++axis;
            if (axis < planes && !axes[axis].Touches(p,q,r)) break;
            if (axis == planes)
            {
                if (planes == 2 || (planes && std::abs(axes[0].x*x+axes[0].z*z) > .08f)) break;
                axes[planes++] = Plane{x,z,x*p.x+z*p.z};
            }
            for (Vec point : {p,q,r})
            {
                axes[axis].Add(point);
                box.Add(point);
            }
            g.end += 3;
        }
        const float h = box.Height();
        if (h < 4 || h > 110 || planes == 0 || g.end-start < 6) return g;
        const auto& a = axes[0];
        float width = a.hi-a.lo;
        g.base = box.Base();
        if (planes == 2)
        {
            const auto& b = axes[1];
            if (h < 9 && !tex.green) return g;
            const float det = a.x*b.z-a.z*b.x;
            g.base.x = (a.d*b.z-a.z*b.d)/det;
            g.base.z = (a.x*b.d-a.d*b.x)/det;
            if (!a.Inside(g.base) || !b.Inside(g.base) || width < .24f*h || b.hi-b.lo < .24f*h ||
                !(tex.trunk || tex.snow || tex.green)) return g;
            g.crossed = true;
        }
        else
        {
            // Freestanding cutouts can have a second face a few
            // centimetres behind the first and opaque extruded edges.
            const bool tree = tex.trunk && tex.green && tex.top < .56f && tex.bottom > .01f;
            const bool grove = tex.green && tex.top < .55f && tex.bottom > .60f && width < h*4;
            if (!(tree || grove || tex.snow || tex.forest) || h < 7.5f || width < .25f*h || width > 15*h)
                return g;
            g.along = {a.z,0,-a.x};
            g.span = width;
            g.stand = tex.forest || grove;
        }
        g.height = h;
        g.snow = tex.snow;
        g.kind = tex.pine || (tex.top < .15f && width < .5f*h) ? 1 : 0;
        if (!g.crossed && tex.green && tex.bottom > .80f && width < h) g.kind = 2;
        return g;
    }
};

std::vector<Group> Find(Scan& scan, uint32_t first, uint32_t limit)
{
    std::vector<Group> groups;
    for (uint32_t i = first; i < limit; )
    {
        const Vertex& v = scan.At(i);
        const bool alpha = Scan::Alpha(v);
        if (!alpha && !Scan::Edge(v)) { i += 3; continue; }
        const auto tex = scan.Material(v);
        if (alpha && (i == first || !Scan::Same(v,scan.At(i-3)) || !Scan::Alpha(scan.At(i-3))))
        {
            Group pair = scan.Joined(i,limit,tex);
            if (pair.height == 0) pair = scan.Folded(i,limit,tex);
            if (pair.height > 0)
            {
                groups.push_back(pair);
                i = pair.end;
                continue;
            }
        }
        if (!tex.candidate) { i += 3; continue; }
        Group g = alpha ? scan.Cards(i,limit,tex) : scan.Revolved(i,limit,tex);
        i = std::max(i+3,g.end);
        if (g.height == 0) continue;
        if (alpha && !g.crossed)
        {
            // The prop builder can extrude the entire silhouette, leaving
            // a second parallel face and a long run of opaque side faces.
            if (i < limit && Scan::Alpha(scan.At(i)) && Scan::Same(v,scan.At(i)))
            {
                const auto back = scan.Cards(i,limit,tex);
                if (std::abs(back.height-g.height) < .1f && std::abs(back.span-g.span) < .1f &&
                    std::hypot(back.base.x-g.base.x,back.base.z-g.base.z) < .6f)
                    i = back.end;
            }
            while (i < limit && Scan::Edge(scan.At(i)) && Scan::Same(v,scan.At(i))) i += 3;
            g.end = i;
        }
        groups.push_back(g);
    }
    // Keep multi-surface objects intact. For example, a canopy grafted
    // onto an angled mesh or the top of a hedge shares its atlas region
    // with faces that are not freestanding trees.
    std::unordered_set<uint64_t> mixed;
    size_t cursor = 0;
    for (uint32_t i = first; i < limit; i += 3)
    {
        while (cursor < groups.size() && i >= groups[cursor].end) ++cursor;
        if (cursor < groups.size() && i >= groups[cursor].start) continue;
        const auto& v = scan.At(i);
        if (Scan::Alpha(v)) mixed.insert(Scan::Key(v));
    }
    groups.erase(std::remove_if(groups.begin(),groups.end(),[&](const Group& group) {
        return !group.solid && !group.crossed && mixed.count(Scan::Key(scan.At(group.start)));
    }),groups.end());
    return groups;
}

struct Model
{
    uint32_t id;
    Vec foot;
    float height, width;
};

// Some prototypes were grown around a trunk offset from the placement
// pivot. Rotate around the actual foot when replacing a sprite.
std::vector<Model> Models(const VegetationData& veg, const std::vector<Vertex>& vertices,
                          const std::vector<uint32_t>& indices)
{
    std::vector<Model> out;
    for (uint32_t j = 0; j < veg.prototypes.size(); ++j)
    {
        const auto& p = veg.prototypes[j];
        if (p.kind > 2 || !p.lod0Count || size_t(p.lod0Start)+p.lod0Count > indices.size()) continue;
        Bounds box, root;
        for (uint32_t i = 0; i < p.lod0Count; ++i) box.Add(vertices[indices[p.lod0Start+i]].pos);
        if (!(box.Height() >= 1 && box.Height() <= 150)) continue;
        for (uint32_t i = 0; i < p.lod0Count; ++i)
        {
            Vec v = vertices[indices[p.lod0Start+i]].pos;
            if (v.y <= box.low.y+.1f) root.Add(v);
        }
        out.push_back({j,root.Base(),box.Height(),std::max(box.high.x-box.low.x,box.high.z-box.low.z)});
    }
    return out;
}

void Plant(const Group& group, const std::vector<Model>& models, VegetationData& veg)
{
    // Distribute a forest panel along its actual axis. Individual trees
    // retain the bottom and height of their source silhouette.
    const float spacing = group.stand ? .46f : .70f;
    const int count = std::clamp(int(std::round(group.span/(group.height*spacing))),1,24);
    for (int j = 0; j < count; ++j)
    {
        const uint32_t h = (group.start/3 + j)*2654435761u;
        const float angle = (h&65535)*(DirectX::XM_2PI/65536);
        const float c = std::cos(angle), s = std::sin(angle);
        const float height = group.height*(count > 1 ? .84f+.18f*((h>>16)&255)/255 : 1);
        const Model* best = nullptr;
        float score = 1e9f;
        for (const auto& model : models)
        {
            float cost = std::abs(model.height-height)/height;
            if (veg.prototypes[model.id].kind != group.kind) cost += 2;
            if (model.width > 1.15f*model.height) cost += .6f;
            cost += .22f*float(((model.id*40503u)^(h>>16))&65535)/65535;
            if (cost < score) { score = cost; best = &model; }
        }
        const float scale = height/best->height;
        const float at = group.span*((j+.5f)/count-.5f);
        const auto& p = best->foot;
        Vec pos{group.base.x+at*group.along.x-scale*(c*p.x-s*p.z),group.base.y-scale*p.y,
                group.base.z+at*group.along.z-scale*(s*p.x+c*p.z)};
        const unsigned tone = 185 + ((h>>18)&31);
        veg.instances.push_back({pos,c,s,scale,best->id,(h&0xff000000u) | tone*0x010101u});
    }
}
}

// A draped, double-sided cutout uses a different diagonal on each side.
// Each corner appears three times. The lower edge runs from a rooted foot
// to the part over the racing line. Raise only the latter, after contacts
// have been built. The trunk, crown and texture coordinates stay in place.
size_t LiftOverhangs(std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, MeshRange track,
                     const std::vector<uint8_t>& atlas, const std::vector<Vec>& line)
{
    constexpr float clearance = 3.25f; // keep the visible foot planted at the edge of the road
    const size_t end = size_t(track.indexStart) + track.indexCount;
    if (line.empty() || end > indices.size() || track.indexCount % 3) return 0;
    std::vector<uint8_t> uses(vertices.size());
    for (uint32_t i : indices)
    {
        if (i >= vertices.size()) return 0;
        if (uses[i] < 2) ++uses[i];
    }

    size_t lifted = 0;
    for (size_t t = track.indexStart; t + 12 <= end; t += 3)
    {
        const Vertex& first = vertices[indices[t]];
        if (!Scan::Alpha(first)) continue;
        const Vertex* corners[4] = {};
        auto corner = [](const Vertex& v) {
            return (v.uv.x > 0 ? 1u : 0u) | (v.uv.y > 0 ? 2u : 0u);
        };
        unsigned directed = 0;
        for (size_t i = 0; i < 12; ++i)
        {
            const uint32_t index = indices[t + i];
            const Vertex& v = vertices[index];
            if (uses[index] != 1 || !Scan::Same(first, v) || (v.color >> 24) != 255 ||
                (v.pattern & ~(kHdMaterialMask << 16)) != kPatternAtlasAlpha) break;
            const unsigned k = corner(v);
            const Vertex* p = corners[k];
            if (p && (p->pos.x != v.pos.x || p->pos.y != v.pos.y || p->pos.z != v.pos.z ||
                      p->uv.x != v.uv.x || p->uv.y != v.uv.y)) break;
            corners[k] = &v;
            const Vertex& next = vertices[indices[t + (i / 3) * 3 + (i + 1) % 3]];
            directed |= 1u << (4 * k + corner(next));
        }
        // Every directed edge exactly once, including both diagonals.
        if (directed != 0x7bdeu) continue;
        const auto& a = *corners[0];
        const auto& b = *corners[1];
        const auto& c = *corners[2];
        const auto& d = *corners[3];
        if (a.uv.x != 0 || a.uv.y != 0 || b.uv.y != 0 || c.uv.x != 0 ||
            b.uv.x != d.uv.x || c.uv.y != d.uv.y) continue;
        const auto& foot = c.pos.y < d.pos.y ? c : d;
        const auto& tip = c.pos.y < d.pos.y ? d : c;
        const float target = foot.pos.y + clearance;
        if (tip.pos.y < foot.pos.y + .25f || tip.pos.y >= target ||
            std::min(a.pos.y, b.pos.y) < target + clearance || std::abs(a.pos.y - b.pos.y) > .5f) continue;
        const Texture tex = Classify(first, atlas);
        if (!tex.green || tex.forest || tex.snow) continue;
        if (!OverRoadEdge(line, foot.pos, tip.pos)) continue;

        // A wide crown can put the raised corner across one diagonal.
        // Test the whole panel before moving any of its vertices.
        using namespace DirectX;
        auto normal = [&](size_t i, bool lift) {
            auto point = [&](size_t j) {
                const Vertex& v = vertices[indices[j]];
                Vec p = v.pos;
                if (lift && v.uv.x == tip.uv.x && v.uv.y == tip.uv.y) p.y = target;
                return XMLoadFloat3(&p);
            };
            const XMVECTOR p = point(i);
            return XMVector3Cross(point(i+1) - p, point(i+2) - p);
        };
        bool valid = true;
        for (size_t i = t; i < t+12; i += 3)
            if (!(XMVectorGetX(XMVector3Dot(normal(i, false), normal(i, true))) > 0)) valid = false;
        if (!valid) continue;
        for (size_t i = 0; i < 12; ++i)
        {
            auto& v = vertices[indices[t + i]];
            if (v.uv.x == tip.uv.x && v.uv.y == tip.uv.y) v.pos.y = target;
        }
        ++lifted;
        t += 9;
    }
    return lifted;
}

Report Convert(VegetationData& veg, std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
               MeshRange track, std::vector<uint8_t>& atlas, uint32_t rowsWide, uint32_t& rows)
{
    Report result;
    if (rowsWide != 256 || !track.indexCount || track.indexCount%3 || track.indexStart > UINT32_MAX-track.indexCount ||
        size_t(track.indexStart)+track.indexCount > indices.size()) return result;
    const uint32_t end = track.indexStart+track.indexCount;
    uint32_t limit = end;
    if (veg.classicCount)
    {
        if (veg.Empty() || veg.layerTexBase.empty() || veg.classicCount%3 ||
            veg.classicCount > track.indexCount || veg.classicStart != end-veg.classicCount)
            return result;
        limit = veg.classicStart;
    }

    Scan scan{vertices,indices,atlas,{}};
    const auto groups = Find(scan,track.indexStart,limit);
    if (veg.Empty())
    {
        if (groups.empty()) return result;
        const auto snowy = std::count_if(groups.begin(),groups.end(),[](const Group& g){return g.snow;});
        if (!AddModels(veg,vertices,indices,atlas,rows,size_t(snowy)*2 > groups.size())) return result;
        veg.classicStart = end;
    }
    // Preserve the full surface table until collision construction. Zero
    // area triangles pass neither the contact nor the visibility tests.
    const auto retire = [&](uint32_t a, uint32_t b) {
        if (a == b) return;
        std::fill(indices.begin()+a,indices.begin()+b,indices[a]);
        result.retired += (b-a)/3;
    };
    retire(limit,end);
    if (groups.empty() || veg.layerTexBase.empty()) return result;
    const auto models = Models(veg,vertices,indices);
    if (models.empty()) return result;
    const size_t previous = veg.instances.size();
    for (const auto& group : groups)
    {
        Plant(group,models,veg);
        retire(group.start,group.end);
        if (group.crossed) ++result.crossed;
        else if (group.solid) ++result.solids;
        else ++result.panels;
    }
    result.planted = veg.instances.size()-previous;
    return result;
}
}
