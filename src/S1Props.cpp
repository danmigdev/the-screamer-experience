#include "S1Props.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>

namespace
{
// Little endian. The texture rows are tightly cropped to the prop tiles and their gutters.
struct Header
{
    char magic[4];
    uint32_t version;
    char track[8];
    uint32_t width, height, hdWidth, hdHeight, tiles;
    uint32_t vertices, indices, models, normal, carnage, slalom, gates;
};

struct Placement
{
    DirectX::XMFLOAT3 base;
    float yaw;
    uint32_t model, supported;
};

static_assert(sizeof(Header) == 64 && sizeof(Placement) == 24 && sizeof(S1PropGate) == 24 && sizeof(MeshRange) == 8);

template<class T>
bool Read(std::ifstream& in, T* data, size_t count = 1)
{
    return bool(in.read(reinterpret_cast<char*>(data), std::streamsize(sizeof(T) * count)));
}

constexpr uint32_t kModelSets = 3;

uint32_t ModelRows(const Header& h)
{
    const uint32_t columns = h.version == 3 ? kModelSets : 1;
    return h.models <= 256 * columns && h.models % columns == 0 ? h.models / columns : 0;
}

bool ReadAwards(std::ifstream& in, std::array<float, 5>& seconds)
{
    return Read(in, seconds.data(), seconds.size()) &&
           std::all_of(seconds.begin(), seconds.end(), [](float t) { return t > 0 && t <= 3600; });
}

bool Bounded(float x) { return std::isfinite(x) && std::abs(x) <= 100000.0f; }

bool Position(const DirectX::XMFLOAT3& p) { return Bounded(p.x) && Bounded(p.y) && Bounded(p.z); }

bool Layout(std::ifstream& in, uint32_t count, uint32_t models, std::vector<S1PropPlacement>& out)
{
    out.reserve(count);
    for (uint32_t i = 0; i < count; ++i)
    {
        Placement p;
        if (!Read(in, &p) || !Position(p.base) || !std::isfinite(p.yaw) || std::abs(p.yaw) > 3.141594f ||
            p.model >= models || p.supported > 1) return false;
        out.push_back({p.base, p.yaw, p.model, p.supported != 0});
    }
    return true;
}

bool ValidGate(const S1PropGate& g, const std::vector<S1PropPlacement>& posts, std::vector<bool>& used)
{
    if (!Bounded(g.centre.x) || !Bounded(g.centre.y) || !Bounded(g.radius) || g.radius <= 0 ||
        !g.bonus || g.bonus > 3600 || g.first >= posts.size() || g.second >= posts.size() ||
        g.first == g.second || used[g.first] || used[g.second]) return false;
    used[g.first] = used[g.second] = true;
    const auto& a = posts[g.first].base;
    const auto& b = posts[g.second].base;
    const float x = g.centre.x, z = g.centre.y;
    return (a.x - x) * (b.x - x) + (a.z - z) * (b.z - z) < 0 &&
           std::hypot((a.x + b.x) * 0.5f - x, (a.z + b.z) * 0.5f - z) <= g.radius;
}

bool ValidVertex(const Vertex& v, const Header& h, const HdTexturePack& hd)
{
    if (!Position(v.pos) || !Position(v.normal) || !Bounded(v.uv.x) || !Bounded(v.uv.y) ||
        (v.color >> 24) != 255) return false;
    if (v.pattern == kPatternFlat) return !v.texBase && !v.texSize;
    const uint32_t pattern = v.pattern & 0xFFFFu, tile = v.pattern >> 16;
    if ((pattern != kPatternAtlas && pattern != kPatternAtlasAlpha) || !tile || tile > h.tiles) return false;
    const uint32_t u = v.texSize & 0xFFFFu, w = v.texSize >> 16;
    if (u >= h.width || uint64_t(v.texBase) + w * h.width + u >= h.width * h.height) return false;
    const auto* r = hd.rects.data() + 4 * (tile - 1);
    return r[2] == 4 * (u + 1) && (r[3] & 0xFFFFu) == 4 * (w + 1);
}
} // namespace

bool HasSpecialProps(const std::wstring& path)
{
    if (path.empty()) return false;
    std::ifstream in(path, std::ios::binary);
    Header h = {};
    std::array<float, 5> seconds;
    return Read(in, &h) && !std::memcmp(h.magic, "SPRP", 4) && (h.version == 2 || h.version == 3) &&
           ModelRows(h) && h.carnage && h.slalom && h.slalom == 2ull * h.gates && ReadAwards(in, seconds);
}

bool LoadS1Props(const std::wstring& path, const std::string& expectedTrack, uint32_t atlasWidth,
                 uint32_t atlasHeight, S1Props& out, std::string& error)
{
    out = {};
    error.clear();
    auto fail = [&](const char* reason) {
        error = std::string("Invalid S1 race props. ") + reason;
        return false;
    };
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    if (!in) return fail("Cannot open sidecar");
    const auto bytes = std::streamoff(in.tellg());
    in.seekg(0);
    Header h = {};
    if (!Read(in, &h) || std::memcmp(h.magic, "SPRP", 4) || h.version < 1 || h.version > 3)
        return fail("Expected SPRP v1, v2 or v3");
    if ((expectedTrack.size() != 4 && !(expectedTrack.size() == 5 && expectedTrack[4] == 'I')) ||
        expectedTrack.compare(0, 3, "MAP") != 0 || expectedTrack[3] < '1' || expectedTrack[3] > '6' ||
        std::string(h.track, 8) != expectedTrack + std::string(8 - expectedTrack.size(), '\0'))
        return fail("Wrong track");
    if (h.width != atlasWidth || h.height != atlasHeight || h.width != 256 || !h.height || h.height > 16384 ||
        !h.hdWidth || h.hdWidth > 8192 || !h.hdHeight || h.hdHeight > 4096 ||
        h.hdWidth * h.hdHeight > 8388608 || !h.tiles || h.tiles > kHdMaterialMask)
        return fail("Invalid atlas");
    const uint32_t rows = ModelRows(h);
    if (h.vertices < 3 || h.vertices > 1000000 || !rows || h.indices < 3 * h.models ||
        h.indices > 3000000 || h.indices % 3 || !h.normal || h.normal > 4096 || !h.carnage || h.carnage > 4096 ||
        !h.slalom || h.slalom > 4096 || h.slalom != 2ull * h.gates) return fail("Invalid counts");

    S1Props data;
    if (h.version >= 2 && !ReadAwards(in, data.seconds)) return fail("Invalid special mode refill");
    if (h.version == 3) data.modelSetSize = rows;
    const uint64_t required = uint64_t(in.tellg()) + h.vertices * sizeof(Vertex) + h.indices * sizeof(uint32_t)
                              + h.models * sizeof(MeshRange) + (h.normal + h.carnage + h.slalom) * sizeof(Placement)
                              + h.gates * sizeof(S1PropGate) + 16 * h.tiles + 4 * h.hdWidth * h.hdHeight;
    if (bytes < 0 || uint64_t(bytes) != required) return fail("Truncated or trailing data");

    data.vertices.resize(h.vertices);
    data.indices.resize(h.indices);
    data.models.resize(h.models);
    if (!Read(in, data.vertices.data(), h.vertices) || !Read(in, data.indices.data(), h.indices) ||
        !Read(in, data.models.data(), h.models)) return fail("Missing mesh");
    uint32_t next = 0;
    for (const auto& model : data.models)
    {
        if (model.indexStart != next || !model.indexCount || model.indexCount % 3 || model.indexCount > h.indices - next)
            return fail("Invalid model span");
        next += model.indexCount;
    }
    if (next != h.indices || *std::max_element(data.indices.begin(), data.indices.end()) >= h.vertices)
        return fail("Invalid triangle index");

    if (!Layout(in, h.normal, rows, data.normal) || !Layout(in, h.carnage, rows, data.carnage) ||
        !Layout(in, h.slalom, rows, data.slalom)) return fail("Invalid placement");
    data.gates.resize(h.gates);
    std::vector<bool> used(h.slalom);
    for (auto& gate : data.gates)
        if (!Read(in, &gate) || !ValidGate(gate, data.slalom, used)) return fail("Invalid slalom pair");

    HdTexturePack& hd = data.hd;
    hd.width = h.hdWidth;
    hd.height = h.hdHeight;
    hd.materials = h.tiles;
    hd.rects.resize(h.tiles * 4);
    if (!Read(in, hd.rects.data(), hd.rects.size())) return fail("Missing HD rectangles");
    for (uint32_t i = 0; i < h.tiles; ++i)
    {
        const auto* r = hd.rects.data() + i * 4;
        const uint32_t height = r[3] & 0xFFFFu;
        if (r[0] >= hd.width || r[1] >= hd.height || !r[2] || !height || r[2] > hd.width - r[0] ||
            height > hd.height - r[1] || r[3] >> 24) return fail("Invalid HD rectangle");
    }
    for (const auto& v : data.vertices)
        if (!ValidVertex(v, h, hd)) return fail("Invalid vertex or material");
    hd.rgba.resize(hd.width * hd.height * 4);
    if (!Read(in, hd.rgba.data(), hd.rgba.size())) return fail("Missing HD pixels");
    out = std::move(data);
    return true;
}

bool SelectS1PropSet(S1Props& props, unsigned choice)
{
    const uint32_t rows = props.modelSetSize;
    if (!rows) return choice == 0;
    if (choice >= kModelSets || props.models.size() != size_t(rows) * kModelSets) return false;
    for (const auto& p : props.normal)
        if (p.model >= props.models.size()) return false;
    // Every column repeats the source row order, so switching sets is reversible.
    for (auto& p : props.normal) p.model = choice * rows + p.model % rows;
    props.selectedSet = choice;
    return true;
}

bool AttachS1PropHd(S1Props& props, HdTexturePack& track, std::string& error)
{
    error.clear();
    auto& hd = props.hd;
    if (!hd.materials || hd.materials > kHdMaterialMask || hd.rects.size() != 4 * hd.materials ||
        !hd.width || !hd.height || hd.width > 8192 || hd.height > 4096 || hd.rgba.size() != hd.width * hd.height * 4)
    {
        error = "Missing prop HD tiles";
        return false;
    }
    if (track.rgba.empty())
    {
        for (auto& v : props.vertices) v.pattern &= 0xFFFFu;
        hd = {};
        return true;
    }
    if (track.width < hd.width || track.width > 16384 || track.height > 16384 - hd.height ||
        track.rgba.size() != track.width * track.height * 4 || track.materials > kHdMaterialMask - hd.materials ||
        track.rects.size() != 4 * track.materials)
    {
        error = "Prop tiles do not fit the matching HD atlas";
        return false;
    }
    const size_t stride = size_t(track.width) * 4;
    track.rgba.resize(stride * (track.height + hd.height));
    for (uint32_t y = 0; y < hd.height; ++y)
        std::memcpy(track.rgba.data() + stride * (track.height + y), hd.rgba.data() + y * hd.width * 4, hd.width * 4);
    for (uint32_t i = 0; i < hd.materials; ++i) hd.rects[i * 4 + 1] += track.height;
    track.rects.insert(track.rects.end(), hd.rects.begin(), hd.rects.end());
    for (auto& v : props.vertices)
        if (v.pattern >> 16) v.pattern += track.materials << 16;
    track.height += hd.height;
    track.materials += hd.materials;
    hd = {};
    return true;
}
