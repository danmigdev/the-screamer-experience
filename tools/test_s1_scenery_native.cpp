// Invented SMOT and SPOS data. Optionally check locally generated sidecars against their SCRM.
#include "S1Scenery.h"
#include "S1Props.h"
#include "S1Challenge.h"
#include "S1Paint.h"

#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <stdexcept>

namespace
{
namespace fs = std::filesystem;
int checks = 0, failures = 0;

void Check(bool ok, const char* message)
{
    ++checks;
    if (!ok) { ++failures; std::printf("FAIL: %s\n", message); }
}

template<typename T>
void Put(std::string& data, size_t offset, T value)
{
    static_assert(sizeof(T) == 4);
    std::memcpy(&data.at(offset), &value, sizeof(value));
}

void Write(const fs::path& path, const std::string& bytes)
{
    std::ofstream output(path, std::ios::binary);
    output.write(bytes.data(), std::streamsize(bytes.size()));
    output.close();
    if (!output) throw std::runtime_error("Cannot write the test fixture");
}

// Two independently indexed triangles. The first uses four frames including a negative
// texel offset. The second uses a flat colour and centres at different heights.
constexpr size_t kVertices = 40, kIndices = kVertices + 6 * 48, kTable = kIndices + 6 * 4;
constexpr size_t kFirst = kTable + 1024, kSecond = kFirst + 16 + 2 * 28;
constexpr uint32_t kColour = 0xFD030007u; // atlas row 1 + 7, frame count 4
constexpr uint32_t kSize = 0x00010003u;   // four by two texels

std::string Fixture()
{
    std::string data(kSecond + 16 + 2 * 28, '\0');
    data.replace(0, 4, "SMOT");
    Put(data, 4, 1u);
    data.replace(8, 4, "MAP2");
    Put(data, 16, 256u); Put(data, 20, 8u); Put(data, 24, 1u);
    Put(data, 28, 6u); Put(data, 32, 6u); Put(data, 36, 2u);
    for (uint32_t i = 0; i < 6; ++i)
    {
        const size_t v = kVertices + i * 48;
        Put(data, v, i % 3 == 1 ? 1.0f : 0.0f);
        Put(data, v + 4, i % 3 == 2 ? 1.0f : 0.0f);
        Put(data, v + 20, 1.0f);
        Put(data, v + 32, i < 3 ? kColour : 0xFF112233u);
        Put(data, v + 36, i < 3 ? 0x8106u : 0u);
        Put(data, v + 40, i < 3 ? 256u : 0u);
        Put(data, v + 44, i < 3 ? kSize : 0u);
        Put(data, kIndices + i * 4, i);
    }
    data.replace(kTable, 4, "ANM1");
    Put(data, kTable + 4, 256u); Put(data, kTable + 8, kSize); Put(data, kTable + 12, 4u);
    Put(data, kTable + 20, 256); Put(data, kTable + 24, -256); Put(data, kTable + 28, 512);
    for (size_t o : {kFirst, kSecond})
    {
        Put(data, o, o == kFirst ? 0u : 3u);
        Put(data, o + 4, 3u); Put(data, o + 8, 2u); Put(data, o + 12, o == kFirst ? 7.5f : 1000.0f);
        Put(data, o + 16 + 12, -3.0f);
        Put(data, o + 16 + 24, 4.0f);
        Put(data, o + 16 + 28 + 4, 5.0f);
        if (o == kFirst) Put(data, o + 16 + 28, 10.0f);
    }
    return data;
}

std::string Paths()
{
    auto data = Fixture();
    // Four controls at the corners of a square, with different node heights.
    // Stored centres can differ slightly from the horizontal handle midpoints.
    const float curve[] = {3.75f, 1, 0, 0, 0, 8, 0, 4, 9, 8, 8, 8, 0, 8};
    // A straight climb with stationary handles at both ends.
    const float line[] = {0, 0, 0, 0, 0, 0, 0, 8, 8, 0, 8, 0, 8, 0};
    std::memcpy(&data.at(kFirst + 16), curve, sizeof(curve));
    std::memcpy(&data.at(kSecond + 16), line, sizeof(line));
    Put(data, kFirst + 12, 2.0f);
    Put(data, kSecond + 12, 4.0f);
    return data;
}

bool Near(DirectX::XMFLOAT3 v, double x, double y, double z)
{
    return std::abs(v.x - x) < 1e-5 && std::abs(v.y - y) < 1e-5 && std::abs(v.z - z) < 1e-5;
}

void Motion(const S1SceneryObject& curve, const S1SceneryObject& line)
{
    using DirectX::XMFLOAT3;
    XMFLOAT3 p, d;
    const double diagonal = std::sqrt(0.5);
    const double length = 16.0 * (1.0 + diagonal * std::asinh(1.0));
    Check(curve.arcLength.size() == 5 && std::abs(curve.arcLength.back() - length) < 1e-9,
          "four quadratic pieces measured in the horizontal plane");
    const double period = length / 2.0;
    Check(SampleS1Scenery(curve, 0.0, p, d) && Near(p, 4, 1, 0) && Near(d, 1, 0, 0), "grid starts at the linked midpoint");
    Check(SampleS1Scenery(curve, period / 8, p, d) && Near(p, 7, 2, 1) && Near(d, diagonal, 0, diagonal),
          "quadratic height interpolation and horizontal unit tangent");
    Check(SampleS1Scenery(curve, period / 4, p, d) && Near(p, 8, 5, 4) && Near(d, 0, 0, 1), "piece junction");
    Check(SampleS1Scenery(curve, period / 2, p, d) && Near(p, 4, 9, 8) && Near(d, -1, 0, 0), "next node");
    Check(SampleS1Scenery(curve, period, p, d) && Near(p, 4, 1, 0) && Near(d, 1, 0, 0), "loop closure");
    Check(SampleS1Scenery(curve, period * 1000.75, p, d) && Near(p, 0, 5, 4) && Near(d, 0, 0, -1), "seek across loops");
    Check(SampleS1Scenery(curve, period / 8, p, d) && Near(p, 7, 2, 1) && Near(d, diagonal, 0, diagonal), "seek backwards");
    Check(SampleS1Scenery(line, 0.0, p, d) && Near(p, 0, 0, 0) && Near(d, 1, 0, 0), "stationary first handle");
    Check(SampleS1Scenery(line, 0.25, p, d) && Near(p, 1, 1, 0) && Near(d, 1, 0, 0), "constant speed on a climb");
    Check(SampleS1Scenery(line, 2.0, p, d) && Near(p, 8, 8, 0) && Near(d, -1, 0, 0), "turn takes outgoing tangent");
    Check(SampleS1Scenery(line, 3.25, p, d) && Near(p, 3, 3, 0) && Near(d, -1, 0, 0), "descending return");
    Check(!SampleS1Scenery({}, 0.0, p, d), "empty object");
    Check(!SampleS1Scenery(line, -1.0, p, d), "negative scene time");
    Check(!SampleS1Scenery(line, std::numeric_limits<double>::quiet_NaN(), p, d), "NaN scene time");
    Check(!SampleS1Scenery(line, std::numeric_limits<double>::infinity(), p, d), "infinite scene time");
}

bool SamePose(const DirectX::XMFLOAT4X4& world, const DirectX::XMFLOAT4X3& frame)
{
    DirectX::XMFLOAT4X4 key;
    DirectX::XMStoreFloat4x4(&key, DirectX::XMLoadFloat4x3(&frame));
    return std::memcmp(&world, &key, sizeof(world)) == 0;
}

void SmoothPoses()
{
    using namespace DirectX;
    S1PoseBlock block;
    for (float degrees : {170.0f, -170.0f})
    {
        XMFLOAT4X3 key;
        XMStoreFloat4x3(&key, XMMatrixRotationY(XMConvertToRadians(degrees)));
        block.frames.push_back(key);
    }
    XMFLOAT4X4 world;
    Check(SampleS1Pose(block, 0.5 / 24, world) &&
          Near({world._11, world._12, world._13}, -1, 0, 0) && Near({world._31, world._32, world._33}, 0, 0, -1),
          "short arc through the half turn preserves size");
    Check(SampleS1Pose(block, 1.5 / 24, world) && Near({world._11, world._12, world._13}, -1, 0, 0),
          "interpolate the last rotation back to the first");
    XMStoreFloat4x3(&block.frames[0], XMMatrixIdentity());
    XMStoreFloat4x3(&block.frames[1], XMMatrixRotationZ(XM_PI));
    Check(SampleS1Pose(block, 0.5 / 24, world) && std::abs(world._11) < 1e-5f &&
          std::abs(std::abs(world._12) - 1.0f) < 1e-5f &&
          std::abs(XMVectorGetX(XMMatrixDeterminant(XMLoadFloat4x4(&world))) - 1.0f) < 1e-5f,
          "opposite orientations do not collapse or reflect");

    block.frames.resize(25);
    for (size_t i = 0; i < block.frames.size(); ++i)
    {
        XMStoreFloat4x3(&block.frames[i], XMMatrixIdentity());
        block.frames[i]._11 = 0.9998f; // fixed-point rounding in an unchanging axis
        block.frames[i]._41 = float(i);
    }
    for (int fps : {30, 60, 144})
    {
        bool smooth = true;
        for (int k = 0; k <= fps; ++k)
        {
            const double seconds = double(k) / fps;
            smooth = smooth && SampleS1Pose(block, seconds, world) && world._11 == block.frames[0]._11 &&
                     std::abs(world._41 - 24 * seconds) < 1e-5;
        }
        Check(smooth, "each render samples the moving pose at its own time and preserves fixed axes");
    }
}

void Poses(const fs::path& path)
{
    // Two separated spans of the track. The second keeps its one fixed pose.
    constexpr size_t first = 24, inverse = first + 12, pose = inverse + 48;
    constexpr size_t second = pose + 3 * 48;
    std::string valid(second + 12 + 2 * 48, '\0');
    valid.replace(0, 4, "SPOS");
    Put(valid, 4, 1u);
    valid.replace(8, 4, "MAP2");
    Put(valid, 16, 18u);
    Put(valid, 20, 2u);
    const float toLocal[] = {1, 0, 0, 0, 0, 1, 0, 1, 0, -10, 20, -5};
    const float frame[] = {0, 0, -1, 0, 1, 0, 1, 0, 0, 2, 6, 9};
    for (size_t block : {first, second})
    {
        const uint32_t count = block == first ? 3u : 1u;
        Put(valid, block, block == first ? 3u : 12u);
        Put(valid, block + 4, block == first ? 6u : 3u);
        Put(valid, block + 8, count);
        std::memcpy(&valid.at(block + 12), toLocal, sizeof(toLocal));
        for (uint32_t i = 0; i < count; ++i)
        {
            const size_t offset = block + 12 + (i + 1) * 48;
            std::memcpy(&valid.at(offset), frame, sizeof(frame));
            Put(valid, offset + 36, 2.0f + float(i));
        }
    }

    std::vector<S1PoseBlock> blocks;
    std::string error;
    auto load = [&](const std::string& bytes, const std::string& track = "MAP2", uint32_t indices = 18) {
        Write(path, bytes);
        return LoadS1Poses(path.wstring(), track, indices, blocks, error);
    };
    Check(!LoadS1Poses(path.wstring(), "MAP2", 18, blocks, error) && !error.empty(), "missing poses");
    Check(load(valid) && error.empty() && blocks.size() == 2 && blocks[0].indexStart == 3 && blocks[0].indexCount == 6 &&
          blocks[0].frames.size() == 3 && blocks[1].indexStart == 12 && blocks[1].indexCount == 3 &&
          blocks[1].frames.size() == 1, "pose ranges and frame counts");
    if (blocks.size() == 2 && blocks[0].frames.size() == 3 && blocks[1].frames.size() == 1)
    {
        using namespace DirectX;
        const auto& b = blocks[0];
        const auto local = XMVector3TransformCoord(XMVectorSet(11, 7, -17, 1), XMLoadFloat4x3(&b.toLocal));
        XMFLOAT3 world;
        XMStoreFloat3(&world, XMVector3TransformCoord(local, XMLoadFloat4x3(&b.frames[0])));
        Check(Near(world, 4, 9, 8), "row-vector translation, axis swap and first pose");
        XMFLOAT4X4 draw;
        Check(SampleS1Pose(b, 0.0, draw) && SamePose(draw, b.frames[0]), "start on the first pose");
        Check(SampleS1Pose(b, 0.04, draw, true) && SamePose(draw, b.frames[0]), "original mode holds the initial pose");
        Check(SampleS1Pose(b, 1.0 / 24, draw) && SamePose(draw, b.frames[1]), "advance at 24 Hz");
        Check(SampleS1Pose(b, 2.0 / 24, draw) && SamePose(draw, b.frames[2]) && draw._41 == 4.0f, "last pose");
        Check(SampleS1Pose(b, 3.0 / 24, draw) && SamePose(draw, b.frames[0]), "pose loop closure");
        Check(SampleS1Pose(b, 100.1, draw) && Near({draw._41, draw._42, draw._43}, 3.2, 6, 9) &&
              SampleS1Pose(b, 0.05, draw) && Near({draw._41, draw._42, draw._43}, 3.2, 6, 9),
              "interpolation wraps and seeks without state");
        Check(SampleS1Pose(blocks[1], 0.1, draw) && SamePose(draw, blocks[1].frames[0]), "single fixed pose remains active");
        Check(!SampleS1Pose({}, 0.0, draw) && !SampleS1Pose(b, -0.5, draw) &&
              !SampleS1Pose(b, std::numeric_limits<double>::quiet_NaN(), draw) &&
              !SampleS1Pose(b, std::numeric_limits<double>::infinity(), draw), "invalid pose samples");
    }
    Check(!load(valid, "MAP2I") && blocks.empty() && !error.empty(), "pose identity mismatch clears the old blocks");
    Check(!load(valid, "MAP2", 21), "different track extent");
    auto reverse = valid;
    reverse[12] = 'I';
    Check(load(reverse, "MAP2I"), "reversed pose layout");
    reverse[12] = 'X';
    Check(!load(reverse, "MAP2X"), "invalid pose layout suffix");
    auto rounded = valid;
    Put(rounded, pose + 8, -0.9998f);
    Check(load(rounded), "tolerate fixed-point rounding in poses");
    auto reject = [&](const std::string& bytes, const char* message) {
        Check(!load(bytes) && !error.empty() && blocks.empty(), message);
    };
    auto corrupt = [&](size_t offset, auto value, const char* message) {
        auto bytes = valid;
        Put(bytes, offset, value);
        reject(bytes, message);
    };
    reject(valid.substr(0, 23), "short SPOS header");
    reject(valid.substr(0, valid.size() - 48), "missing final pose");
    reject(valid + 'x', "extra pose byte");
    reject(valid + std::string(48, 'x'), "unused whole pose");
    corrupt(0, 0u, "pose magic");
    corrupt(4, 2u, "pose version");
    corrupt(12, 0x00010000u, "nonzero pose track padding");
    corrupt(20, 0u, "empty pose list");
    corrupt(20, 4097u, "excess pose blocks");
    corrupt(first, 1u, "unaligned pose start");
    corrupt(first + 4, 0u, "empty pose extent");
    corrupt(first + 4, 5u, "partial pose triangle");
    corrupt(second, 6u, "overlapping pose spans");
    corrupt(second, UINT32_MAX, "overflowing pose start");
    corrupt(second + 4, UINT32_MAX, "overflowing pose count");
    corrupt(second + 4, 9u, "pose outside track geometry");
    corrupt(first + 8, 0u, "empty pose sequence");
    corrupt(first + 8, 4097u, "excess poses in one block");
    corrupt(inverse, -1.0f, "inverse has no reflection");
    corrupt(inverse + 40, -100001.0f, "out-of-range inverse translation");
    corrupt(pose + 8, 1.0f, "pose unexpectedly reflected");
    corrupt(pose + 8, -1.1f, "scaled pose");
    corrupt(pose + 4, 0.01f, "sheared pose");
    corrupt(pose + 48, std::numeric_limits<float>::quiet_NaN(), "nonfinite pose rotation");
    corrupt(valid.size() - 4, std::numeric_limits<float>::infinity(), "nonfinite last pose translation");
}

void CourseObjects(const S1Props& data)
{
    using namespace DirectX;
    using State = KnockProps::Prop::State;
    std::vector<Vertex> vertices(1);
    std::vector<uint32_t> indices(3, 0);
    KnockProps props;
    Check(props.Append(vertices, indices, data, data.normal) && props.Count() == 0, "no floating props");
    vertices.resize(1);
    indices.resize(3);
    auto posts = data.slalom;
    posts.insert(posts.begin(), data.normal.front());
    posts[1].yaw = XM_PIDIV2;
    Check(props.Append(vertices, indices, data, posts) && props.Count() == 2 &&
          vertices.size() == 4 && indices.size() == 6 && indices[3] == 1 && indices[5] == 3 &&
          props.Get(0).mesh.indexStart == 3 && props.Get(1).mesh.indexStart == 3 &&
          props.Get(0).placement == 1 && props.Get(1).placement == 2, "shared mesh and stable layout numbers");
    auto point = [&](size_t i, size_t v) {
        XMFLOAT3 p;
        XMStoreFloat3(&p, XMVector3TransformCoord(XMLoadFloat3(&props.Get(i).vertices[v]), props.World(i)));
        return p;
    };
    Check(std::fabs(point(0, 1).z + 1.0f) < 1e-5f && std::fabs(point(1, 1).x - 2.0f) < 1e-5f,
          "each instance uses its own heading and translation");
    auto touches = [&](float x, float z, bool opponent = false) {
        return props.Reaches(0, x, 0, z, 1, 0, 0, 1, 0.1f, 0.2f, opponent);
    };
    Check(touches(-1, -0.8f) && !touches(-0.2f, 0), "contact follows the thin face");
    Check(!touches(-1, -0.8f, true), "opponents pass through the layout");
    props.Knock(0, 1, 0, 40, 4, 2.0);
    props.Step(0.02f, {}, {});
    const auto& p = props.Get(0);
    Check(!touches(-1, 0) && p.state == State::Falling && p.angle > 0 && p.offset.x > 0 && p.offset.y > 0 &&
          props.Get(1).state == State::Standing, "only struck instance travels and spins");
    for (int step = 0; step < 300; ++step) props.Step(0.02f, {}, {});
    Check(p.state == State::Down && !touches(-1, 0) && p.angle > XM_2PI && p.offset.x > 1, "tumbles then rests");
    for (size_t v = 0; v < p.vertices.size(); ++v) Check(point(0, v).y > -1e-4f, "above ground");
    props.SetPose(0, State::Falling, {1, 0, 0}, 0, {1, 2, 3});
    Check(std::fabs(point(0, 0).y - 2.0f) < 1e-6f, "translated pose at zero angle");
    props.Reset();
    Check(touches(-1, 0) && p.offset.x == 0 && p.angle == 0 && p.velocity.x == 0, "restart restores placement");
    props.Knock(0, 1, 0, 12, 4, 2.0);
    auto wall = [](const XMFLOAT3& a, const XMFLOAT3& b) { return a.x < 0 && b.x >= 0; };
    for (int step = 0; step < 300; ++step) props.Step(0.02f, {}, wall);
    Check(p.state == State::Down && point(0, 0).x < 0, "course prop settles on near side of wall");
}

void Challenges(const S1Props& data)
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    KnockProps props;
    Check(props.Append(vertices, indices, data, data.slalom), "build invented challenge objects");
    S1ChallengeRun run;
    std::vector<std::string> labels(23, "other");
    labels[14] = "arrival";
    labels[15] = "clean";
    labels[22] = "expired";
    Check(run.Start(S1Challenge::Carnage, props, {}) && run.Targets() == 2, "cone targets");
    Check(run.Hit(0) == 1 && run.Hit(0) == 0 && run.Hit(9) == 0 && !run.Perfect(), "one award per cone");
    Check(run.EndLines(labels, true).front().text == "arrival", "ordinary finish");
    Check(run.Hit(1) == 1 && run.Perfect() && run.EndLines(labels, true).front().text == "clean",
          "every cone struck");
    Check(run.EndLines(labels, false).front().text == "expired" && run.EndLines({}, true).empty(),
          "expiry takes precedence and missing text stays absent");
    Check(run.Start(S1Challenge::Slalom, props, data.gates) && run.Targets() == 1 && !run.Hits(), "fresh gate run");
    unsigned bonus = 0;
    auto award = [&](size_t i, unsigned seconds) { Check(i == 0, "source gate number"); bonus += seconds; };
    run.Move({3, 0, -2}, 0, award);
    run.Move({3, 0, 2}, 0, award);
    run.Move({0, 0, -2}, 1, award);
    run.Move({0, 7, -2}, 1, award);
    run.Move({0, 7, 2}, 1, award);
    Check(!bonus && !run.Perfect(), "miss, respawn and overpass");
    run.Move({0, 0, 2}, 1, award);
    run.Move({0, 0, -2}, 1, award);
    run.Move({0, 0, 2}, 1, award);
    Check(bonus == 7 && run.Score() == 1 && run.Perfect(), "a clean swept crossing scores just once");
    run.Start(S1Challenge::Slalom, props, data.gates);
    Check(run.Hit(1) == 0, "striking a post alone earns no time");
    run.Move({0.96f, 0, -2}, 0, award);
    run.Move({0.96f, 0, 0}, 0, award);
    Check(bonus == 14 && run.Score() == 1 && !run.Perfect(), "crossing with a strike still scores");
    Check(!run.Start(S1Challenge::Slalom, props, {}), "no playable gates");
}

void Props(const fs::path& path)
{
    constexpr size_t vertex = 64, indices = vertex + 3 * 48, model = indices + 12, normal = model + 8;
    constexpr size_t gates = normal + 4 * 24, rect = gates + 24, pixels = rect + 16;
    std::string valid(pixels + 64, '\0');
    valid.replace(0, 4, "SPRP");
    valid.replace(8, 4, "MAP2");
    Put(valid, 4, 1u);
    const uint32_t header[] = {256, 8, 4, 4, 1, 3, 3, 1, 1, 1, 2, 1};
    std::memcpy(&valid[16], header, sizeof(header));
    for (uint32_t i = 0; i < 3; ++i)
    {
        const size_t v = vertex + 48 * i;
        Put(valid, v, i == 1 ? 1.0f : 0.0f);
        Put(valid, v + 4, i == 2 ? 1.0f : 0.0f);
        Put(valid, v + 20, 1.0f);
        Put(valid, v + 32, UINT32_MAX);
        Put(valid, v + 36, 0x10005u);
        Put(valid, indices + 4 * i, i);
    }
    Put(valid, model + 4, 3u);
    Put(valid, normal + 48, -1.0f);
    Put(valid, normal + 72, 1.0f);
    for (size_t i = 1; i < 4; ++i) Put(valid, normal + 24 * i + 20, 1u);
    Put(valid, gates + 8, 3.0f);
    Put(valid, gates + 12, 7u);
    Put(valid, gates + 20, 1u);
    Put(valid, rect + 8, 4u);
    Put(valid, rect + 12, 4u);
    Put(valid, pixels, 123u);

    S1Props data;
    std::string error;
    auto read = [&]() { return LoadS1Props(path.wstring(), "MAP2", 256, 8, data, error); };
    Check(!read() && data.models.empty(), "missing props file");
    Write(path, valid);
    Check(!LoadS1Props(path.wstring(), "MAP2I", 256, 8, data, error), "props track mismatch");
    Check(!LoadS1Props(path.wstring(), "MAP2", 256, 9, data, error), "props atlas mismatch");
    Check(read() && data.models.size() == 1 && data.normal.size() == 1 && !data.normal.front().supported &&
          data.carnage.size() == 1 && data.slalom.size() == 2 && data.gates.size() == 1 &&
          data.gates.front().bonus == 7, "decoded all prop layouts and gate");
    Check(!HasSpecialProps(path.wstring()) && data.seconds.front() == 0, "legacy layout has no timer");
    auto timed = valid;
    Check(SelectS1PropSet(data, 0) && !SelectS1PropSet(data, 1) && data.normal[0].model == 0,
          "legacy ordinary placement has no replacement");
    Put(timed, 4, 2u);
    timed.insert(64, 20, '\0');
    for (size_t i = 0; i < 5; ++i) Put(timed, 64 + 4 * i, 28.5f + float(i));
    Write(path, timed);
    Check(HasSpecialProps(path.wstring()) && read() && data.seconds.back() == 32.5f, "special checkpoint awards");
    Check(SelectS1PropSet(data, 0) && !SelectS1PropSet(data, 2), "timed legacy layout keeps its regular set");
    // Two rows per column, with intentionally identical triangles for all six models.
    std::string sets = timed.substr(0, indices + 20);
    Put(sets, 4, 3u);
    Put(sets, 40, 18u);
    Put(sets, 44, 6u);
    Put(sets, 48, 2u);
    for (int i = 0; i < 6; ++i) sets += valid.substr(indices, 12);
    for (uint32_t i = 0; i < 6; ++i)
    {
        const auto start = sets.size();
        sets += valid.substr(model, 8);
        Put(sets, start, 3 * i);
    }
    const auto placed = sets.size();
    sets += valid.substr(normal, 24) + valid.substr(normal);
    Put(sets, placed + 16, 1u);
    Put(sets, placed + 24, 17.0f);
    Put(sets, placed + 24 + 20, 1u);
    Put(sets, placed + 48 + 16, 1u);
    Write(path, sets);
    HdTexturePack plain;
    Check(HasSpecialProps(path.wstring()) && read() && data.modelSetSize == 2 && data.models.size() == 6 &&
              data.normal.size() == 2 && AttachS1PropHd(data, plain, error),
          "three complete sets with two rows load and attach");
    for (unsigned choice : {1u, 2u, 2u, 1u, 0u})
    {
        Check(SelectS1PropSet(data, choice) && data.selectedSet == choice && data.normal.size() == 2 &&
                  data.normal[0].model == 2 * choice + 1 && data.normal[1].model == 2 * choice &&
                  !data.normal[0].supported && data.normal[1].supported && data.normal[1].base.x == 17.0f &&
                  data.carnage[0].model == 1 && data.slalom[1].model == 0 && data.gates[0].second == 1,
              "only the ordinary model column changes");
    }
    Check(SelectS1PropSet(data, 1) && !SelectS1PropSet(data, 3) && data.selectedSet == 1 &&
              data.normal[0].model == 3, "invalid set leaves selection intact");
    if (data.normal.size() == 2)
    {
        data.normal[1].model = 6;
        Check(!SelectS1PropSet(data, 2) && data.normal[0].model == 3, "bad row prevents a partial switch");
    }
    auto incomplete = timed;
    Put(incomplete, 4, 3u);
    Write(path, incomplete);
    Check(!HasSpecialProps(path.wstring()) && !read(), "three equal model columns required");
    for (size_t i : {0u, 2u, 3u})
    {
        auto bad = sets;
        Put(bad, placed + 24 * i + 16, 2u);
        Write(path, bad);
        Check(!read(), "input placements may address only the regular column");
    }
    for (float invalid : {0.0f, -1.0f, std::numeric_limits<float>::quiet_NaN(), 3601.0f})
    {
        auto bad = timed;
        Put(bad, 68, invalid);
        Write(path, bad);
        Check(!HasSpecialProps(path.wstring()) && !read(), "invalid special award");
    }
    Write(path, timed);
    Check(read(), "reload the timed layout");
    CourseObjects(data);
    Challenges(data);
    HdTexturePack pack;
    pack.width = 3; pack.height = 1; pack.materials = 1;
    pack.rgba.resize(12, 8);
    pack.rects = {0, 0, 1, 1};
    Check(!AttachS1PropHd(data, pack, error) && pack.height == 1 && data.hd.materials == 1, "HD bounds");
    pack.width = 8; pack.rgba.resize(32, 8);
    Check(AttachS1PropHd(data, pack, error) && pack.materials == 2 && pack.height == 5 && pack.rects[5] == 1 &&
          pack.rgba[31] == 8 && pack.rgba[32] == 123 && data.vertices[0].pattern == 0x20005u,
          "prop HD tiles appended and rebased");
    pack = {};
    Check(read() && AttachS1PropHd(data, pack, error) && data.vertices[0].pattern == 5, "original prop texels");
    auto reject = [&](const std::string& bytes, const char* reason) {
        Write(path, bytes);
        Check(!read() && !error.empty() && data.vertices.empty(), reason);
    };
    auto corrupt = [&](size_t offset, auto value, const char* reason) {
        auto bad = valid;
        Put(bad, offset, value);
        reject(bad, reason);
    };
    reject(valid.substr(0, valid.size() - 1), "truncated props");
    reject(valid + "x", "trailing props data");
    corrupt(4, 4u, "unsupported props version");
    corrupt(32, UINT32_MAX, "too many prop tiles");
    corrupt(60, 0x80000001u, "overflowing gate count");
    corrupt(vertex + 36, 0x20005u, "bad tile");
    corrupt(vertex + 40, UINT32_MAX, "bad source address");
    corrupt(indices, 3u, "bad prop index");
    corrupt(model, 1u, "bad model span");
    corrupt(normal + 12, std::numeric_limits<float>::quiet_NaN(), "invalid prop heading");
    corrupt(normal + 16, 1u, "bad model row");
    corrupt(normal + 20, 2u, "bad support flag");
    corrupt(gates + 20, 0u, "same post twice");
    corrupt(gates, 6.0f, "gate outside posts");
    corrupt(rect + 4, 1u, "bad prop tile origin");
}

int Generated(const fs::path& motion, const fs::path& scrm, const fs::path& poses = {})
{
    uint32_t header[15] = {};
    std::ifstream input(scrm, std::ios::binary);
    if (!input.read(reinterpret_cast<char*>(header), sizeof(header)) ||
        std::memcmp(header, "SCRM", 4) != 0 || header[1] != 5)
    {
        std::puts("Expected an SCRM v5 header");
        return 1;
    }
    S1Scenery data;
    std::string error;
    if (!LoadS1Scenery(motion.wstring(), scrm.stem().u8string(), header[5], header[6], data, error))
    {
        std::puts(error.c_str());
        return 1;
    }
    const auto propFile = scrm.parent_path() / (scrm.stem().wstring() + L"_props.bin");
    if (fs::exists(propFile))
    {
        S1Props props;
        if (!LoadS1Props(propFile.wstring(), data.track, header[5], header[6], props, error))
        {
            std::puts(error.c_str());
            return 1;
        }
        std::printf("  %zu models, %zu gates, %u HD tiles\n", props.models.size(), props.gates.size(), props.hd.materials);
    }
    std::printf("%s: %zu objects, %zu vertices, %zu triangles, %zu extra rows\n", data.track.c_str(),
                data.objects.size(), data.vertices.size(), data.indices.size() / 3, data.extraRows.size() / 1024);
    for (const auto& object : data.objects)
    {
        const double period = object.arcLength.back() / object.speed;
        std::printf("  %zu nodes, %.5f s per cycle\n", object.nodes.size(), period);
        for (int step = 0; step <= 256; ++step)
        {
            DirectX::XMFLOAT3 p, d;
            if (!SampleS1Scenery(object, period * step / 256, p, d) ||
                !std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(p.z) ||
                d.y != 0.0f || !(std::abs(std::hypot(d.x, d.z) - 1.0f) < 1e-5f)) return 1;
        }
    }
    if (!poses.empty())
    {
        uint32_t indices = 0;
        for (uint32_t i = 0; i < header[4]; ++i)
        {
            uint32_t part[16] = {};
            if (!input.read(reinterpret_cast<char*>(part), sizeof(part))) return 1;
            if (part[10] == 0) indices = part[9];
        }
        std::vector<S1PoseBlock> blocks;
        if (!LoadS1Poses(poses.wstring(), data.track, indices, blocks, error))
        {
            std::puts(error.c_str());
            return 1;
        }
        size_t frames = 0, interpolated = 0;
        for (const auto& block : blocks)
        {
            for (size_t i = 0; i < block.frames.size(); ++i)
            {
                DirectX::XMFLOAT4X4 world;
                const double midpoint = (double(i) + 0.5) / 24.0;
                const auto& a = block.frames[i];
                const auto& b = block.frames[(i + 1) % block.frames.size()];
                if (!SampleS1Pose(block, double(i) / 24.0, world) || !SamePose(world, a) ||
                    !SampleS1Pose(block, midpoint, world, true) || !SamePose(world, a) ||
                    !SampleS1Pose(block, midpoint, world)) return 1;
                const float det = DirectX::XMVectorGetX(DirectX::XMMatrixDeterminant(DirectX::XMLoadFloat4x4(&world)));
                if (!(std::abs(det - 1.0f) <= 0.002f)) return 1;
                if (std::memcmp(&a, &b, sizeof(a)) == 0)
                {
                    if (!SamePose(world, a)) return 1;
                }
                else if (!SamePose(world, a) && !SamePose(world, b)) ++interpolated;
            }
            frames += block.frames.size();
        }
        std::printf("  %zu posed blocks, %zu frames, %zu distinct midpoints\n", blocks.size(), frames, interpolated);
    }
    return 0;
}
} // namespace

void TestPaint()
{
    std::string file(64, '\0');
    file.replace(0, 4, "SPNT");
    Put(file, 4, 1u);
    file.replace(8, 4, "DEMO");
    Put(file, 16, 3u);
    Put(file, 20, 256u);
    Put(file, 24, 5u);
    Put(file, 28, 1u);
    Put(file, 32, 3u);
    Put(file, 36, 1u);
    Put(file, 40, 254u);
    Put(file, 44, kSize);
    Put(file, 48, 510u);
    Put(file, 52, 1u);
    Put(file, 56, 23u);
    Put(file, 60, 67u);
    S1Paint paint;
    auto read = [&]() { return paint.Decode({file.begin(), file.end()}, "DEMO"); };
    Check(read() && paint.HasCockpit(3) && !paint.HasCockpit(0) && paint.Matches(256, 5),
          "v1 single cockpit table including a linear row crossing");
    Put(file, 16, 16u);
    Check(!read(), "out of range v1 owner");
    Put(file, 4, 2u);
    Put(file, 16, 0u);
    Check(!read(), "empty cockpit mask");
    Put(file, 16, 65536u);
    Check(!read(), "cockpit mask outside the scene slots");
    Put(file, 16, 9u);
    Check(read() && paint.HasCockpit(3) && paint.HasCockpit(0) && !paint.HasCockpit(2) &&
          !paint.HasCockpit(SIZE_MAX), "v2 sparse model mask, independent of car order");
    std::vector<Vertex> v(3);
    std::vector<uint32_t> idx = {0, 1, 2};
    v[0].pattern = kPatternAtlas | (3u << 16);
    v[0].texBase = 254;
    v[0].texSize = kSize;
    v[1].color = 23;
    Check(paint.HasExterior({0, 3}, v, idx), "paired exterior with a separate cockpit owner");
    Check(!paint.HasExterior({0, 3}, v, {1, 2, 1}), "unpaired body keeps its one paint");
    Check(!paint.HasExterior({0, 3}, v, {0, 1, 7}), "later invalid vertex after a material match");
    Check(!paint.HasExterior({1, 3}, v, idx), "invalid index range");
    Check(!paint.HasExterior({0, 1}, v, idx), "incomplete triangle");
    Check(!paint.HasExterior({}, v, idx), "empty body has no alternate paint");
    const auto pattern = v[0].pattern;
    v[0].pattern = 0;
    Check(!paint.HasExterior({0, 3}, v, idx), "untextured vertex with matching address");
    v[0].pattern = pattern;
    ++v[0].texSize;
    Check(!paint.HasExterior({0, 3}, v, idx), "material dimensions must also match");
    --v[0].texSize;
    S1Paint::MaterialIndex hd{{(uint64_t(510) << 32) | kSize, 5}};
    auto body = paint.Copy({0, 3}, v, idx, &hd);
    auto cabin = paint.Copy({0, 3}, v, idx, nullptr, 0);
    const auto alt = v[idx[body.indexStart]];
    Check(alt.texBase == 510 && (alt.pattern >> 16) == 5 && v[0].texBase == 254, "alternate paint retags the HD tile");
    Check(v[idx[cabin.indexStart + 1]].color == 67 && v[1].color == 23 && v.size() == 5,
          "cockpit change only touches the requested vertex in its copy");
    Check(!paint.Decode({file.begin(), file.end()}, "OTHER"), "wrong source track");
    Put(file, 52, 3u);
    Check(!read(), "colour change beyond the cockpit vertices");
    Put(file, 52, 1u);
    Put(file, 48, 1234u);
    Check(!read(), "new tile extends outside the atlas");
    Put(file, 48, 510u);
    file.pop_back();
    Check(!read(), "truncated paint table");
}

int wmain(int argc, wchar_t** argv)
{
    TestPaint();
    if (argc == 3) return Generated(argv[1], argv[2]);
    if (argc == 4) return Generated(argv[1], argv[2], argv[3]);
    if (argc != 1) { std::puts("Usage: test_s1_scenery_native [MOTION.bin TRACK.scrm [POSES.bin]]"); return 2; }
    const auto root = fs::temp_directory_path() / ("tse scenery " + std::to_string(GetCurrentProcessId()));
    if (!fs::create_directory(root)) return 1;
    struct Cleanup
    {
        fs::path root;
        ~Cleanup() { std::error_code ec; fs::remove_all(root, ec); }
    } cleanup{root};
    Check(S1TrackArtStem(L"dir.with.dot/map2i.scrm") == L"map2", "shared art for reverse track");
    Check(S1TrackArtStem(L"MAP6I") == S1TrackArtStem(L"MAP6.scrm"), "same sky for paired layouts");
    for (const auto* name : {L"MAP0I", L"MAP7I", L"MAP1II", L"MAP4X", L"MAP2", L"custom"})
        Check(S1TrackArtStem(name) == name, "other names unchanged");
    SmoothPoses();
    Poses(root / "MAP2_poses.bin");
    Props(root / "MAP2_props.bin");
    const auto path = root / "MAP2_motion.bin";
    S1Scenery scene;
    std::string error;
    auto load = [&](const std::string& bytes, const std::string& track = "MAP2", uint32_t width = 256, uint32_t height = 8) {
        Write(path, bytes);
        return LoadS1Scenery(path.wstring(), track, width, height, scene, error);
    };
    const auto valid = Fixture();
    Check(!LoadS1Scenery(path.wstring(), "MAP2", 256, 8, scene, error) && !error.empty(), "missing sidecar");
    Check(load(valid) && error.empty() && scene.track == "MAP2" && scene.vertices.size() == 6 &&
          scene.indices.size() == 6 && scene.indices[5] == 5 && scene.extraRows.size() == 1024 &&
          scene.vertices[0].color == kColour && scene.objects.size() == 2, "read the complete file");
    Check(scene.objects.size() == 2 && scene.objects[0].nodes.size() == 2 && scene.objects[0].speed == 7.5f &&
          scene.objects[0].nodes[0].in.x == -3.0f && scene.objects[0].nodes[0].out.y == 4.0f &&
          scene.objects[0].nodes[1].pos.y == 5.0f && scene.objects[1].indexStart == 3 &&
          scene.objects[1].indexCount == 3 && scene.objects[1].speed == 1000.0f, "node layout and object partition");
    Check(!load(valid, "MAP1") && scene.track.empty() && scene.vertices.empty() && scene.indices.empty() &&
          scene.extraRows.empty() && scene.objects.empty(), "track mismatch clears an earlier result");
    Check(!load(valid, "MAP2", 256, 9), "different SCRM height");
    Check(!load(valid, "MAP2", 512, 8), "different SCRM width");
    auto reverse = valid;
    reverse[12] = 'I';
    Check(load(reverse, "MAP2I") && scene.track == "MAP2I", "reversed motion layout");
    Check(!load(reverse, "MAP2"), "reversed motion on a forward course");
    Check(load(Paths()) && scene.objects.size() == 2, "read the invented motion paths");
    if (scene.objects.size() == 2) Motion(scene.objects[0], scene.objects[1]);
    auto plain = valid;
    plain.erase(kTable, 1024);
    Put(plain, 24, 0u);
    for (size_t n = 0; n < 3; ++n) Put(plain, kVertices + n * 48 + 32, 0xFFFFFFFFu);
    Check(load(plain) && scene.extraRows.empty(), "static materials without extra rows");
    Put(plain, 20, 16384u);
    Check(load(plain, "MAP2", 256, 16384), "full atlas without extra rows");

    auto reject = [&](const std::string& bytes, const char* reason) {
        Check(!load(bytes) && !error.empty() && scene.objects.empty() && scene.vertices.empty(), reason);
    };
    auto corrupt = [&](size_t offset, auto value, const char* reason) {
        auto bytes = valid;
        Put(bytes, offset, value);
        reject(bytes, reason);
    };
    reject(valid.substr(0, 39), "short header");
    reject(valid.substr(0, valid.size() - 1), "short path");
    reject(valid + 'x', "extra byte");
    reject(valid + std::string(28, 'x'), "unused whole node");
    corrupt(0, 0u, "magic");
    corrupt(4, 2u, "version");
    corrupt(12, 0x00010000u, "nonzero track padding");
    corrupt(24, 16377u, "combined atlas too tall");
    corrupt(24, UINT32_MAX, "overflowing row count");
    corrupt(28, 1000001u, "too many vertices");
    corrupt(32, 3000003u, "too many indices");
    corrupt(32, 5u, "partial triangle");
    corrupt(36, 0u, "no moving objects");
    corrupt(36, 257u, "too many objects");
    corrupt(kIndices + 20, 6u, "bad global vertex index");
    const float infinity = std::numeric_limits<float>::infinity(), nan = std::numeric_limits<float>::quiet_NaN();
    corrupt(kVertices, 100001.0f, "model coordinate outside range");
    corrupt(kVertices + 12, infinity, "nonfinite normal");
    corrupt(kVertices + 28, nan, "nonfinite UV");
    corrupt(kVertices + 36, 7u, "unsupported material");
    corrupt(kVertices + 36, 0x4005u, "unexpected baked shading");
    corrupt(kVertices + 36, 0x10005u, "unexpected HD tag");
    corrupt(kVertices + 40, UINT32_MAX, "texture address overflow");
    corrupt(kVertices + 44, 256u, "texture wider than atlas");
    corrupt(kVertices + 32, kColour - 1, "frame row inside source atlas");
    corrupt(kVertices + 32, kColour + 1, "frame row outside extra rows");
    corrupt(kVertices + 32, kColour + 0x10000u, "vertex frame count mismatch");
    corrupt(kTable, 0u, "frame magic");
    corrupt(kTable + 4, 257u, "frame base mismatch");
    corrupt(kTable + 8, kSize + 1, "frame size mismatch");
    corrupt(kTable + 12, 253u, "frame count exceeds row");
    corrupt(kTable + 16, 1, "first frame delta");
    corrupt(kTable + 24, -257, "negative frame address");
    corrupt(kTable + 28, 1536, "frame overlaps table");
    corrupt(kSecond, 0u, "overlapping object ranges");
    corrupt(kSecond + 4, UINT32_MAX, "overflowing range");
    corrupt(kSecond + 8, 1u, "short path");
    corrupt(kSecond + 8, 4097u, "oversize path");
    corrupt(kSecond + 12, 0.0f, "stationary source");
    corrupt(kSecond + 12, 1001.0f, "excessive speed");
    corrupt(kSecond + 12, nan, "nonfinite speed");
    corrupt(kSecond + 16, -100001.0f, "path centre outside range");
    corrupt(kSecond + 16 + 12, infinity, "nonfinite handle");
    corrupt(kSecond + 16 + 28 + 4, 0.0f, "coincident path centres");
    auto vertical = Paths();
    for (size_t field : {0, 12, 20}) Put(vertical, kSecond + 16 + 28 + field, 0.0f);
    reject(vertical, "no horizontal path length");
    std::printf("S1 scenery: %d checks, %d failed\n", checks, failures);
    return failures ? 1 : 0;
}
