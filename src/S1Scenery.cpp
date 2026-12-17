#include "S1Scenery.h"

#include "Flipbook.h"

#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <utility>

std::wstring S1TrackArtStem(const std::wstring& trackPath)
{
    auto name = std::filesystem::path(trackPath).stem().wstring();
    if (name.size() == 5 && _wcsnicmp(name.c_str(), L"MAP", 3) == 0 &&
        name[3] >= L'1' && name[3] <= L'6' && (name[4] == L'I' || name[4] == L'i'))
        name.pop_back();
    return name;
}

namespace
{
constexpr uint32_t kWidth = 256, kMaxRows = 16384, kRowBytes = kWidth * 4;
constexpr uint32_t kMaxVertices = 1000000, kMaxIndices = 3000000, kMaxObjects = 256, kMaxNodes = 4096;
constexpr uint32_t kMaxPoseBlocks = 4096, kMaxFramesPerBlock = 4096, kMaxTotalFrames = 1000000;

// Little-endian, like SCRM. There are no variable lengths before the first object.
struct Header
{
    char magic[4];
    uint32_t version;
    char track[8];
    uint32_t width, height, rows, vertices, indices, objects;
};

struct ObjectHeader
{
    uint32_t start, count, nodes;
    float speed;
};

static_assert(sizeof(Header) == 40 && sizeof(ObjectHeader) == 16 && sizeof(S1SceneryNode) == 28);

struct PoseHeader
{
    char magic[4];
    uint32_t version;
    char track[8];
    uint32_t indices, blocks;
};

struct BlockHeader
{
    uint32_t start, count, frames;
};

static_assert(sizeof(PoseHeader) == 24 && sizeof(BlockHeader) == 12 && sizeof(DirectX::XMFLOAT4X3) == 48);

template<typename T>
bool Read(std::ifstream& input, T* dest, size_t count = 1)
{
    return !count || bool(input.read(reinterpret_cast<char*>(dest), std::streamsize(sizeof(T) * count)));
}

bool Matches(const char (&stored)[8], const std::string& track)
{
    if (track.size() != 4 && !(track.size() == 5 && track[4] == 'I')) return false;
    if (track.compare(0, 3, "MAP") != 0 || track[3] < '1' || track[3] > '6') return false;
    char padded[8] = {};
    std::memcpy(padded, track.data(), track.size());
    return std::memcmp(stored, padded, sizeof(padded)) == 0;
}

bool Bounded(float x) { return std::isfinite(x) && std::abs(x) <= 100000.0f; }

bool ValidTransform(const DirectX::XMFLOAT4X3& transform, double expectedDet)
{
    // The source uses 1.14 fixed point. Allow its rounding in otherwise rigid
    // transforms, with a reflection only in the world-to-local axis swap.
    constexpr double tolerance = 0.002;
    const auto& m = transform.m;
    for (const auto& row : m)
        for (float v : row)
            if (!Bounded(v)) return false;
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j <= i; ++j)
        {
            double dot = 0.0;
            for (int k = 0; k < 3; ++k) dot += double(m[i][k]) * m[j][k];
            if (std::abs(dot - (i == j ? 1.0 : 0.0)) > tolerance) return false;
        }
    double det = 0.0;
    for (int i = 0; i < 3; ++i)
    {
        const int j = (i + 1) % 3, k = (i + 2) % 3;
        det += m[0][i] * (double(m[1][j]) * m[2][k] - double(m[1][k]) * m[2][j]);
    }
    return std::abs(det - expectedDet) <= tolerance;
}

bool ValidPath(const std::vector<S1SceneryNode>& nodes)
{
    const auto& first = nodes.front().pos;
    bool moves = false;
    for (const auto& n : nodes)
    {
        if (!Bounded(n.pos.x) || !Bounded(n.pos.y) || !Bounded(n.pos.z) ||
            !Bounded(n.in.x) || !Bounded(n.in.y) || !Bounded(n.out.x) || !Bounded(n.out.y)) return false;
        if (n.pos.x != first.x || n.pos.y != first.y || n.pos.z != first.z) moves = true;
    }
    return moves;
}

// As in scrspl.sample, the controls alternate in/out in linked order. Each
// quadratic piece starts and ends halfway between two neighbouring controls.
DirectX::XMFLOAT3 Control(const std::vector<S1SceneryNode>& nodes, size_t i)
{
    const auto& node = nodes[(i / 2) % nodes.size()];
    const auto& handle = i % 2 ? node.out : node.in;
    return {handle.x, node.pos.y, handle.y};
}

struct Piece
{
    DirectX::XMFLOAT3 a, b, c;
    double dx, dz, ax, az; // horizontal derivative (dx, dz) + t * (ax, az)

    Piece(const std::vector<S1SceneryNode>& nodes, size_t i)
        : a(Control(nodes, i)), b(Control(nodes, i + 1)), c(Control(nodes, i + 2)),
          dx(double(b.x) - a.x), dz(double(b.z) - a.z),
          ax(double(c.x) - b.x - dx), az(double(c.z) - b.z - dz) {}

    // Integrate the speed in XZ. Along the acceleration axis the derivative
    // varies linearly, perpendicular to it the component h stays constant.
    // This needs just one stored distance per piece, even on tight turns.
    double Length(double t) const
    {
        const double change = std::hypot(ax, az);
        // Avoid subtracting almost equal primitives on a nearly straight span.
        if (change * t <= 1e-6 * std::hypot(dx, dz))
            return t * std::hypot(dx + 0.5 * t * ax, dz + 0.5 * t * az);
        const double start = (dx * ax + dz * az) / change;
        const double h = std::abs(dx * az - dz * ax) / change;
        auto primitive = [h](double x) {
            return 0.5 * (x * std::hypot(x, h) + (h > 0.0 ? h * h * std::asinh(x / h) : 0.0));
        };
        return (primitive(start + t * change) - primitive(start)) / change;
    }

    double Parameter(double distance) const
    {
        if (distance <= 0.0) return 0.0;
        // Bisection remains well-defined at a stationary handle or a U-turn.
        double lo = 0.0, hi = 1.0;
        for (int step = 0; step < 32; ++step)
        {
            const double mid = (lo + hi) * 0.5, length = Length(mid);
            if (length == distance) return mid;
            if (length < distance) lo = mid;
            else hi = mid;
        }
        return (lo + hi) * 0.5;
    }
};

// Texture sizes are inclusive maxima and frame deltas are signed. Even the last frame
// must address the original texture data, never the appended tables.
bool Fits(int64_t base, uint32_t size, uint32_t height)
{
    const uint32_t u = size & 0xFFFFu, v = size >> 16;
    return u < kWidth && base >= 0 && base + v * kWidth + u < height * kWidth;
}

uint32_t Word(const uint8_t* row, size_t i)
{
    uint32_t value;
    std::memcpy(&value, row + i * 4, sizeof(value));
    return value;
}

bool ValidTable(const uint8_t* row, uint32_t height)
{
    const uint32_t base = Word(row, 1), size = Word(row, 2), frames = Word(row, 3);
    if (Word(row, 0) != kFlipbookMagic || frames < 2 || frames > kWidth - 4 || Word(row, 4) != 0) return false;
    for (uint32_t i = 0; i < frames; ++i)
        if (!Fits(int64_t(base) + int32_t(Word(row, 4 + i)), size, height)) return false;
    return true;
}

bool ValidVertex(const Vertex& v, const Header& h, const std::vector<uint8_t>& rows)
{
    if (!Bounded(v.pos.x) || !Bounded(v.pos.y) || !Bounded(v.pos.z) ||
        !std::isfinite(v.normal.x) || !std::isfinite(v.normal.y) || !std::isfinite(v.normal.z) ||
        !std::isfinite(v.uv.x) || !std::isfinite(v.uv.y)) return false;
    // The exporter may set a depth layer (bits 8..13) or the reflective flag (bit 15).
    if (v.pattern & 0xFFFF4000u) return false;
    const uint32_t pattern = v.pattern & 255;
    if (pattern == kPatternFlat) return !v.texBase && !v.texSize;
    if (pattern != kPatternAtlas && pattern != kPatternAtlasAlpha) return false;
    if (!Fits(v.texBase, v.texSize, h.height)) return false;
    if (!IsFlipbookVertex(v)) return true;
    const uint32_t row = (v.texBase >> 8) + (v.color & 0xFFFFu);
    if (row < h.height || row >= h.height + h.rows) return false;
    const auto* table = rows.data() + (row - h.height) * kRowBytes;
    return Word(table, 1) == v.texBase && Word(table, 2) == v.texSize && Word(table, 3) == ((v.color >> 16) & 255) + 1;
}
} // namespace

bool LoadS1Scenery(const std::wstring& path, const std::string& expectedTrack, uint32_t atlasWidth,
                    uint32_t atlasHeight, S1Scenery& out, std::string& error)
{
    error.clear();
    auto fail = [&](const char* reason) {
        out = {};
        error = std::string("S1 scenery: ") + reason;
        return false;
    };
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    if (!input) return fail("cannot open the motion file");
    const std::streamoff bytes = input.tellg();
    input.seekg(0);
    Header h = {};
    if (bytes < 0 || !Read(input, &h) || std::memcmp(h.magic, "SMOT", 4) || h.version != 1)
        return fail("expected an SMOT v1 header");
    if (!Matches(h.track, expectedTrack)) return fail("the track name differs from the SCRM");
    if (h.width != atlasWidth || h.height != atlasHeight || h.width != kWidth || !h.height ||
        h.height > kMaxRows || h.rows > kMaxRows - h.height) return fail("invalid source atlas or extra rows");
    if (h.vertices < 3 || h.vertices > kMaxVertices || !h.indices || h.indices > kMaxIndices || h.indices % 3 ||
        !h.objects || h.objects > kMaxObjects || h.indices < h.objects * 3) return fail("invalid mesh counts");

    // Bound the file by its declared tables before allocating anything from the header.
    const uint64_t fixed = sizeof(h) + uint64_t(h.vertices) * sizeof(Vertex) + uint64_t(h.indices) * sizeof(uint32_t)
                           + uint64_t(h.rows) * kRowBytes + uint64_t(h.objects) * sizeof(ObjectHeader);
    if (uint64_t(bytes) < fixed + 2ull * h.objects * sizeof(S1SceneryNode) ||
        uint64_t(bytes) > fixed + uint64_t(kMaxNodes) * h.objects * sizeof(S1SceneryNode) ||
        (uint64_t(bytes) - fixed) % sizeof(S1SceneryNode)) return fail("file size differs from the declared tables");
    uint64_t remaining = (uint64_t(bytes) - fixed) / sizeof(S1SceneryNode);
    S1Scenery data;
    data.track = expectedTrack;
    data.vertices.resize(h.vertices);
    data.indices.resize(h.indices);
    data.extraRows.resize(h.rows * kRowBytes);
    if (!Read(input, data.vertices.data(), h.vertices) || !Read(input, data.indices.data(), h.indices) ||
        !Read(input, data.extraRows.data(), data.extraRows.size())) return fail("truncated geometry or frame tables");
    for (uint32_t i : data.indices)
        if (i >= h.vertices) return fail("index outside the vertex buffer");
    for (uint32_t row = 0; row < h.rows; ++row)
        if (!ValidTable(data.extraRows.data() + row * kRowBytes, h.height)) return fail("invalid material frame table");
    for (const auto& v : data.vertices)
        if (!ValidVertex(v, h, data.extraRows)) return fail("invalid vertex or texture reference");

    uint32_t next = 0;
    data.objects.resize(h.objects);
    for (auto& object : data.objects)
    {
        ObjectHeader o = {};
        if (!Read(input, &o) || o.start != next || !o.count || o.count % 3 || o.count > h.indices - next)
            return fail("invalid object triangle range");
        if (!std::isfinite(o.speed) || o.speed <= 0.0f || o.speed > 1000.0f) return fail("invalid object speed");
        if (o.nodes < 2 || o.nodes > kMaxNodes || o.nodes > remaining) return fail("invalid path length");
        object.indexStart = o.start;
        object.indexCount = o.count;
        object.speed = o.speed;
        object.nodes.resize(o.nodes);
        if (!Read(input, object.nodes.data(), o.nodes) || !ValidPath(object.nodes)) return fail("invalid path nodes");
        object.arcLength.resize(2 * o.nodes + 1);
        for (size_t i = 0; i + 1 < object.arcLength.size(); ++i)
            object.arcLength[i + 1] = object.arcLength[i] + Piece(object.nodes, i).Length(1.0);
        if (!(object.arcLength.back() > 0.0)) return fail("path has no horizontal travel");
        next += o.count;
        remaining -= o.nodes;
    }
    if (next != h.indices || remaining) return fail("unused indices or trailing data");
    out = std::move(data);
    return true;
}

bool SampleS1Scenery(const S1SceneryObject& object, double elapsedSeconds,
                     DirectX::XMFLOAT3& position, DirectX::XMFLOAT3& tangent)
{
    const auto& arc = object.arcLength;
    if (!std::isfinite(elapsedSeconds) || elapsedSeconds < 0.0 || object.nodes.size() < 2 ||
        !std::isfinite(object.speed) || object.speed <= 0.0f || arc.size() != 2 * object.nodes.size() + 1 ||
        !std::isfinite(arc.back()) || arc.back() <= 0.0) return false;
    const double period = arc.back() / object.speed;
    double distance = std::fmod(elapsedSeconds, period) * object.speed;
    if (distance >= arc.back()) distance = 0.0; // roundoff at the seam

    // Equal distances skip any consecutive pieces with no horizontal motion.
    const auto next = std::upper_bound(arc.begin(), arc.end(), distance);
    if (next == arc.begin() || next == arc.end()) return false;
    const size_t i = size_t(next - arc.begin() - 1);
    const Piece p(object.nodes, i);
    const double t = p.Parameter(distance - arc[i]);
    double dx = p.dx + t * p.ax, dz = p.dz + t * p.az;
    if (dx == 0.0 && dz == 0.0) { dx = p.ax; dz = p.az; } // outgoing tangent at a turn
    const double length = std::hypot(dx, dz);
    if (!(length > 0.0)) return false;
    tangent = {float(dx / length), 0.0f, float(dz / length)};
    const double w0 = 0.5 * (1.0 - t) * (1.0 - t), w1 = 0.5 + t * (1.0 - t), w2 = 0.5 * t * t;
    position = {float(w0 * p.a.x + w1 * p.b.x + w2 * p.c.x),
                float(w0 * p.a.y + w1 * p.b.y + w2 * p.c.y),
                float(w0 * p.a.z + w1 * p.b.z + w2 * p.c.z)};
    return true;
}

bool LoadS1Poses(const std::wstring& path, const std::string& expectedTrack, uint32_t trackIndexCount,
                 std::vector<S1PoseBlock>& out, std::string& error)
{
    error.clear();
    auto fail = [&](const char* reason) {
        out.clear();
        error = std::string("S1 poses: ") + reason;
        return false;
    };
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    if (!input) return fail("cannot open the pose file");
    const std::streamoff bytes = input.tellg();
    input.seekg(0);
    PoseHeader h = {};
    if (bytes < 0 || !Read(input, &h) || std::memcmp(h.magic, "SPOS", 4) || h.version != 1)
        return fail("expected an SPOS v1 header");
    if (!Matches(h.track, expectedTrack)) return fail("the track name differs from the SCRM");
    if (!h.indices || h.indices % 3 || h.indices != trackIndexCount) return fail("invalid track index count");
    if (!h.blocks || h.blocks > kMaxPoseBlocks || h.blocks > h.indices / 3) return fail("invalid pose block count");

    // Each block has exactly one inverse and a nonempty sequence of poses.
    constexpr uint64_t matrixBytes = sizeof(DirectX::XMFLOAT4X3);
    const uint64_t fixed = sizeof(h) + h.blocks * (sizeof(BlockHeader) + matrixBytes);
    if (uint64_t(bytes) < fixed + h.blocks * matrixBytes || (uint64_t(bytes) - fixed) % matrixBytes)
        return fail("invalid pose file size");
    uint64_t remaining = (uint64_t(bytes) - fixed) / matrixBytes;
    if (remaining > kMaxTotalFrames || remaining > h.blocks * kMaxFramesPerBlock) return fail("too many pose frames");
    std::vector<S1PoseBlock> blocks(h.blocks);
    uint32_t end = 0;
    for (auto& block : blocks)
    {
        BlockHeader b = {};
        if (!Read(input, &b) || b.start < end || b.start % 3 || !b.count || b.count % 3 ||
            b.start > h.indices || b.count > h.indices - b.start) return fail("invalid block triangle range");
        if (!b.frames || b.frames > kMaxFramesPerBlock || b.frames > remaining) return fail("invalid pose frame count");
        block.indexStart = b.start;
        block.indexCount = b.count;
        if (!Read(input, &block.toLocal) || !ValidTransform(block.toLocal, -1.0)) return fail("invalid inverse placement");
        block.frames.resize(b.frames);
        if (!Read(input, block.frames.data(), b.frames)) return fail("truncated pose sequence");
        for (const auto& frame : block.frames)
            if (!ValidTransform(frame, 1.0)) return fail("invalid pose transform");
        end = b.start + b.count;
        remaining -= b.frames;
    }
    if (remaining) return fail("unused pose frames");
    out = std::move(blocks);
    return true;
}

double S1PoseFrameAt(size_t count, double elapsedSeconds)
{
    // Grid footage gives 24 keys per second. Keep the fractional part of the
    // same scene clock for all render rates, including after a replay seek.
    const double tick = elapsedSeconds * 24.0;
    if (!count || !std::isfinite(tick) || tick < 0.0) return -1.0;
    return std::fmod(tick, double(count));
}

bool SampleS1Pose(const S1PoseBlock& block, double elapsedSeconds, DirectX::XMFLOAT4X4& world, bool originalAnim)
{
    using namespace DirectX;
    const size_t count = block.frames.size();
    const double frame = S1PoseFrameAt(count, elapsedSeconds);
    if (frame < 0.0) return false;
    const size_t i = size_t(frame);
    const float t = float(frame - double(i));
    XMMATRIX pose = XMLoadFloat4x3(&block.frames[i]);
    if (!originalAnim && t > 0.0f && count > 1)
    {
        const XMMATRIX next = XMLoadFloat4x3(&block.frames[(i + 1) % count]);
        const XMVECTOR position = XMVectorLerp(pose.r[3], next.r[3], t);
        // A fixed base may repeat in every key. Keep its rounded axes exactly.
        // Blend moving axes as a single rotation along the shortest arc.
        if (!XMVector3Equal(pose.r[0], next.r[0]) || !XMVector3Equal(pose.r[1], next.r[1]) ||
            !XMVector3Equal(pose.r[2], next.r[2]))
        {
            const XMVECTOR a = XMQuaternionNormalize(XMQuaternionRotationMatrix(pose));
            const XMVECTOR b = XMQuaternionNormalize(XMQuaternionRotationMatrix(next));
            pose = XMMatrixRotationQuaternion(XMQuaternionNormalize(XMQuaternionSlerp(a, b, t)));
        }
        pose.r[3] = position;
    }
    XMStoreFloat4x4(&world, pose);
    return true;
}
