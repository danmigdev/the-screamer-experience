#include "DestructionCircuit.h"

#include <algorithm>
#include <cfloat>
#include <cmath>

namespace destruction
{
using namespace circuit;
namespace
{
V Horizontal(P p) { return {p.x, p.z}; }
float Dot(V a, V b) { return a.x * b.x + a.y * b.y; }
float Length(V a) { return std::sqrt(Dot(a, a)); }

struct Location
{
    float along = 0, length = 0, distance = FLT_MAX;
};

Location Project(const std::vector<Section>& path, V point)
{
    Location result;
    for (size_t j = 1; j < path.size(); ++j)
    {
        const V a = path[j-1].centre, delta = path[j].centre - a;
        const float span = Length(delta);
        const float t = std::clamp(Dot(point - a, delta) / Dot(delta, delta), 0.0f, 1.0f);
        const float distance = Length(point - (a + delta * t));
        if (distance < result.distance)
        {
            result.distance = distance;
            result.along = result.length + span * t;
        }
        result.length += span;
    }
    return result;
}

bool Pass(const Section& s, V a, V b)
{
    const V direction = Forward(s);
    const float from = Dot(a - s.centre, direction), to = Dot(b - s.centre, direction);
    if (from >= 0 || to < 0) return false;
    const V crossing = a + (b - a) * (-from / (to - from));
    return std::abs(Dot(crossing - s.centre, s.right)) <= s.halfWidth;
}
} // namespace

bool Circuit::Grid(const std::vector<GridFootprint>& cars, uint32_t seed, uint32_t match,
                   std::vector<GridPose>& out) const
{
    out.clear();
    if (cars.size() < 2 || cars.size() > 10 || legs.empty()) return false;
    const auto& start = legs.back().line.back();
    float halfW = 0, halfL = 0;
    for (const auto& car : cars)
    {
        if (!(car.halfWidth > 0) || !(car.halfLength > 0)) return false;
        halfW = std::max(halfW, car.halfWidth);
        halfL = std::max(halfL, car.halfLength);
    }
    const float offset = start.halfWidth * 0.32f;
    const float straight = Length(start.centre - legs.back().line.front().centre);
    const float rows = float((cars.size() + 1) / 2);
    // Keep an equal buffer behind and ahead of the field even with the
    // longest installed car on a full grid.
    const float stride = std::min(straight / rows, std::max(7.5f, 2 * halfL + 1.5f));
    if (halfW + 0.5f > offset || stride < 2 * halfL + 0.4f) return false;
    for (size_t i = 0; i < cars.size(); ++i)
    {
        const unsigned slot = unsigned((uint64_t(seed) + match + i) % cars.size());
        const float back = (0.5f + float(slot / 2)) * stride;
        out.push_back({At(start, slot % 2 ? offset : -offset, 0, -back), Point(Forward(start)), slot});
    }
    return true;
}

bool Circuit::Crossed(unsigned gate, P from, P to) const
{
    if (gate >= legs.size()) return false;
    const auto& leg = legs[gate];
    return Pass(leg.line.back(), Horizontal(from), Horizontal(to)) ||
           (!leg.alternate.empty() && Pass(leg.alternate.back(), Horizontal(from), Horizontal(to)));
}

float Circuit::Progress(unsigned gate, P position) const
{
    if (gate >= legs.size()) return 0;
    const auto& leg = legs[gate];
    auto place = Project(leg.line, Horizontal(position));
    if (!leg.alternate.empty())
    {
        const auto other = Project(leg.alternate, Horizontal(position));
        if (other.distance < place.distance) place = other;
    }
    return place.along / place.length;
}

Gate Circuit::Guide(unsigned gate, P position, float speed, unsigned route) const
{
    if (gate >= legs.size()) return {Horizontal(position), 0};
    const auto& leg = legs[gate];
    auto place = Project(leg.line, Horizontal(position));
    if (!leg.alternate.empty())
    {
        const auto other = Project(leg.alternate, Horizontal(position));
        // The seed chooses the approach. Once on a separated road, keep
        // following the actual branch even after a collision at the split.
        if (std::abs(place.distance - other.distance) > 1.0f) route = unsigned(other.distance < place.distance);
        if (route) place = other;
    }
    // The caller advances only on a legal crossing. If a collision put
    // the car beyond this still-pending gate, aim back along its own
    // centreline. Keep returning until a forward pass is possible.
    const auto& end = (route && !leg.alternate.empty() ? leg.alternate : leg.line).back();
    const V offset = Horizontal(position) - end.centre;
    const float ahead = Dot(offset, Forward(end));
    const float approach = std::min(7.0f, place.length * 0.5f);
    const bool missed = ahead >= 0 || (ahead > -approach && std::abs(Dot(offset, end.right)) > end.halfWidth);
    float remaining = missed ? place.length - approach
                             : place.along + std::clamp(7.0f + 0.48f * std::abs(speed), 7.0f, 22.0f);
    for (size_t k = 0; k < legs.size(); ++k)
    {
        const auto& part = legs[(gate + k) % legs.size()];
        const auto& path = route && !part.alternate.empty() ? part.alternate : part.line;
        for (size_t j = 1; j < path.size(); ++j)
        {
            const V a = path[j-1].centre, delta = path[j].centre - a;
            const float length = Length(delta);
            if (remaining <= length) return {a + delta * (remaining / length), path[j].halfWidth * 0.65f};
            remaining -= length;
        }
    }
    return {leg.line.back().centre, leg.line.back().halfWidth};
}

namespace circuit
{
void Straight(Circuit& course, Section end)
{
    const Section start = course.legs.back().line.back();
    const int steps = std::max(1, int(std::ceil(Length(end.centre - start.centre) / 5.0f)));
    auto& line = course.legs.emplace_back().line;
    line.push_back(start);
    for (int j = 1; j < steps; ++j)
    {
        const float t = float(j) / steps;
        line.push_back({start.centre + (end.centre - start.centre) * t, end.right,
                        start.halfWidth + (end.halfWidth - start.halfWidth) * t});
    }
    line.push_back(end);
}

namespace
{
// Two original pit-wall signs share the last rows of the road tile.
// The letter shapes are drawn directly in the same RGBA atlas.
uint32_t Panel(int x, int y)
{
    constexpr int apex[4][7] = {
        {14,17,17,31,17,17,17}, {30,17,17,30,16,16,16},
        {31,16,16,30,16,16,31}, {17,17,10,4,10,17,17}};
    constexpr int shift[5][7] = {
        {15,16,16,14,1,1,30}, {17,17,17,31,17,17,17}, {31,4,4,4,4,4,31},
        {31,16,16,30,16,16,16}, {31,4,4,4,4,4,4}};
    const bool warm = x < 128;
    const uint32_t accent = warm ? Paint(250,102,39) : Paint(50,201,216);
    x %= 128;
    if (y < 2 || y > 29) return accent;
    x -= (24-y)/4;
    if (x >= 4 && x < 27) return (x+32-std::abs(y-16)/2)%8 < 4 ? accent : dark.color;
    const int column = x-32, row = (y-5)/3;
    const int scale = warm ? 4 : 3;
    if (y >= 5 && row < 7 && column >= 0 && column < (warm ? 96 : 90))
    {
        const int i = column / scale, letter = i / 6;
        const int mask = warm ? apex[letter][row] : shift[letter][row];
        if (mask & (16 >> (i%6))) return Paint(242,240,217);
    }
    return dark.color;
}

ArenaSurface Asphalt(std::vector<uint8_t>* atlas, ArenaSurface (&panels)[2])
{
    constexpr unsigned pitch = 256 * 4;
    if (!atlas || atlas->size() % pitch || atlas->size() / pitch + 256 > 16384) return {Paint(82, 86, 89)};
    const auto base = uint32_t(atlas->size() / 4);
    uint32_t seed = 12973;
    for (int y = 0; y < 256; ++y)
        for (int x = 0; x < 256; ++x)
        {
            seed = 1664525u * seed + 1013904223u;
            if (y >= 224)
            {
                const auto c = Panel(x, y-224);
                atlas->insert(atlas->end(), {uint8_t(c), uint8_t(c>>8), uint8_t(c>>16), 255});
                continue;
            }
            const float wave = std::sin(float(y) * (DirectX::XM_2PI / 224));
            const float stain = std::sin(float(x) * 0.02454369f + wave) * (1 - 2*wave*wave);
            const float lane = std::abs(std::abs(x - 128 + wave*2) - 46);
            const int rubber = int(11*std::max(0.f, 1-lane/29) + 10*std::max(0.f, 1-lane/6));
            const int chip = seed % 97 == 0 ? 23 : 0;
            const uint8_t c = uint8_t(72 + int(seed >> 27) + int(stain * 6) + chip - rubber);
            atlas->insert(atlas->end(), {c, uint8_t(c+3), uint8_t(c+6), 255});
        }
    for (unsigned i = 0; i < 2; ++i)
        panels[i] = {0xffffffffu, kPatternAtlas, base + 224*256 + i*128, 127u | (31u << 16)};
    return {0xffffffffu, kPatternAtlas, base, 255u | (223u << 16)};
}

void Rail(ArenaMesh mesh, const Strip& strip, size_t index, float side, ArenaSurface panel)
{
    // Build the rail from left to right as seen from the road. Keep the
    // paint flush with the road, using the native coplanar depth layers.
    const auto& a = side > 0 ? strip.b : strip.a;
    const auto& b = side > 0 ? strip.a : strip.b;
    const auto at = [&](float t, float inset, float h = 0.f) {
        const V p = a.centre + a.right*(side*(a.halfWidth-inset));
        const V q = b.centre + b.right*(side*(b.halfWidth-inset));
        return Point(p+(q-p)*t, h);
    };
    constexpr uint32_t paint = 1u << 8;
    mesh.Quad(at(0,0.93f), at(1,0.93f), at(1,1.10f), at(0,1.10f), {cream.color,paint});
    for (int j = 0; j < 3; ++j)
    {
        const float u = j/3.f, v = (j+1)/3.f;
        const auto color = (index+j)%2 ? strip.accent.color : cream.color;
        mesh.Quad(at(u,0.08f), at(v,0.08f), at(v,0.77f), at(u,0.77f), {color,paint});
    }
    mesh.Beam(at(0,0,1.21f), at(1,0,1.21f), 0.38f, 0.18f, index%3 ? strip.accent : cream);
    mesh.Beam(at(0,0,0.19f), at(1,0,0.19f), 0.10f, 0.16f, dark);
    mesh.Beam(at(0,0,1.02f), at(1,0,1.02f), 0.08f, 0.13f, strip.accent);
    if ((index/3)%3 != 1)
        mesh.Quad(at(.03f,.06f,.29f), at(.03f,.06f,.94f), at(.97f,.06f,.94f), at(.97f,.06f,.29f), panel);
    else
    {
        // Reflective arrows indicate direction even on an unlit corner.
        const float dir = -side;
        for (float t : {0.22f, 0.5f, 0.78f})
            for (float h : {0.33f, 0.91f})
                mesh.Quad(at(t-.11f*dir,.06f,h), at(t-.02f*dir,.06f,.62f),
                          at(t+.07f*dir,.06f,.62f), at(t-.02f*dir,.06f,h), dark);
    }
    // Stay clear of the shared opening. Tension wires use two-sided
    // ribbons rather than long chains of boxes.
    if (Length(a.centre) < 20 || Length(b.centre) < 20) return;
    mesh.Beam(at(0,-.17f,1.1f), at(0,-.17f,3.54f), .11f, .11f, steel);
    for (float h : {1.59f, 1.94f, 2.29f, 2.64f, 2.99f, 3.38f})
    {
        const float w = h > 3 ? .085f : .024f;
        mesh.Quad(at(0,-.15f,h), at(0,-.15f,h+w), at(1,-.15f,h+w), at(1,-.15f,h), steel);
    }
    if (index%3 == 0)
    {
        mesh.Beam(at(0,-.17f,1.3f), at(1,-.17f,3.42f), .065f, .065f, steel);
        mesh.Beam(at(0,-.16f,3.47f), at(.15f,-.16f,3.47f), .12f, .10f, amber);
    }
}

void GridPaint(ArenaMesh mesh, const Section& start)
{
    const ArenaSurface line{cream.color, 2u << 8};
    for (int row = 0; row < 5; ++row)
        for (float side : {-1.f,1.f})
        {
            const float x = side*start.halfWidth*.32f, z = -1.6f - row*7.5f;
            const auto bar = [&](float a, float b, float rear) {
                mesh.Quad(At(start,x+a,0,z-rear), At(start,x+a,0,z), At(start,x+b,0,z), At(start,x+b,0,z-rear), line);
            };
            bar(-1.5f, -1.35f, 1.7f);
            bar(1.35f, 1.5f, 1.7f);
            bar(-1.35f, 1.35f, .18f);
        }
}

void Light(ArenaMesh m, std::vector<CarLamp>& lamps, const Section& s, float side)
{
    const float edge = side * (s.halfWidth + 0.85f);
    m.Beam(At(s, edge), At(s, edge, 10), 0.26f, 0.26f, steel);
    m.Beam(At(s, edge, 8), At(s, edge - side * 2, 10), 0.12f, 0.12f, steel);
    m.Beam(At(s, edge, 10), At(s, edge - side * 3, 10), 0.24f, 0.19f, dark);
    const float arm = edge - side * 2.8f;
    m.Beam(At(s, arm, 9.8f, -1.6f), At(s, arm, 9.8f, 1.6f), 0.95f, 0.24f, steel);
    for (float z : {-1.0f, 0.0f, 1.0f})
        m.Beam(At(s, arm, 9.64f, z-0.42f), At(s, arm, 9.64f, z+0.42f), 0.74f, 0.1f, lamp);
    CarLamp l{};
    l.kind = LampKind::Fixture;
    l.car = 1000u + uint32_t(lamps.size());
    l.pos = At(s, arm, 9.52f);
    const P target = At(s, 0, 0, 4);
    const auto aim = DirectX::XMVectorSubtract(DirectX::XMLoadFloat3(&target), DirectX::XMLoadFloat3(&l.pos));
    DirectX::XMStoreFloat3(&l.dir, DirectX::XMVector3Normalize(aim));
    l.size = 0.48f;
    l.on = 1.8f;
    l.reach = DirectX::XMVectorGetX(DirectX::XMVector3Length(aim));
    l.range = l.reach * 2.1f;
    l.cone = 55.0f;
    l.tint = {0.91f, 0.94f, 1.0f};
    lamps.push_back(l);
}
} // namespace

void Pave(Circuit& course, ArenaMesh mesh, const std::vector<Strip>& strips, std::vector<uint8_t>* atlas)
{
    ArenaSurface panels[2] = {dark,steel};
    const auto surface = Asphalt(atlas, panels);
    auto& physical = course.venue.collision;
    physical.indexStart = uint32_t(mesh.indices.size());
    for (const auto& strip : strips)
    {
        const auto& a = strip.a;
        const auto& b = strip.b;
        for (int j = -2; j < 2; ++j)
        {
            const float x = 0.5f * j, y = x + 0.5f;
            mesh.Quad(At(a, x*a.halfWidth), At(b, x*b.halfWidth), At(b, y*b.halfWidth), At(a, y*a.halfWidth), surface);
        }
        if (!strip.walls) continue;
        for (float side : {-1.0f, 1.0f})
        {
            const auto& p = side > 0 ? a : b;
            const auto& q = side > 0 ? b : a;
            const float x = side * p.halfWidth, y = side * q.halfWidth;
            mesh.Quad(At(p, x), At(q, y), At(q, y, 1.18f), At(p, x, 1.18f), {Paint(145, 145, 139)});
        }
    }
    physical.indexCount = uint32_t(mesh.indices.size()) - physical.indexStart;
    for (size_t i = 0; i < strips.size(); ++i)
    {
        const auto& strip = strips[i];
        if (!strip.walls) continue;
        for (float side : {-1.0f, 1.0f})
            Rail(mesh, strip, i, side, panels[(i/6)%2]);
        if (i % 5 == 0) Light(mesh, course.venue.lamps, strip.a, i%2 ? 1.0f : -1.0f);
    }
    GridPaint(mesh, course.legs.back().line.back());
    Portal(mesh, course.legs.back().line.back(), cream, true);
}

void Portal(ArenaMesh mesh, const Section& s, ArenaSurface accent, bool finish)
{
    const float span = s.halfWidth + 0.5f;
    for (float side : {-1.0f, 1.0f})
    {
        const float x = side * span;
        mesh.Beam(At(s, x), At(s, x, 7.4f), 0.45f, 0.45f, steel);
        mesh.Beam(At(s, x, 4), At(s, x*0.8f, 6), 0.24f, 0.24f, dark);
        mesh.Beam(At(s, x*0.95f, 2), At(s, x*0.95f, 5), 0.13f, 0.13f, amber);
    }
    for (float h : {6.1f, 7.2f})
        mesh.Beam(At(s, -span, h), At(s, span, h), 0.55f, 0.18f, steel);
    for (int i = 0; i < 20; ++i)
    {
        const float x = span * (i * 0.1f - 1), y = x + span * 0.1f;
        mesh.Beam(At(s, x, i%2 ? 6.1f : 7.2f), At(s, y, i%2 ? 7.2f : 6.1f), 0.18f, 0.13f, steel);
        mesh.Beam(At(s, x, 6.68f, -0.3f), At(s, y, 6.68f, -0.3f), 0.12f, 0.75f,
                  finish ? (i%2 ? dark : lamp) : (i%4 ? accent : amber));
        if (finish)
        {
            const float a = s.halfWidth * (i * 0.1f - 1), b = a + s.halfWidth * 0.1f;
            for (int row = -1; row < 1; ++row)
            {
                const float f = float(row);
                mesh.Quad(At(s, a, 0, f), At(s, a, 0, f+1), At(s, b, 0, f+1), At(s, b, 0, f),
                          {(i+row)%2 ? dark.color : cream.color, 3u << 8});
            }
        }
    }
}

void Arrow(ArenaMesh mesh, const Section& s, ArenaSurface accent)
{
    const ArenaSurface paint{accent.color, 1u << 8};
    mesh.Quad(At(s, -2, 0, -2), At(s, -2, 0, -0.5f), At(s, 0, 0, 2.25f), At(s, 0, 0, 0.75f), paint);
    mesh.Quad(At(s, 0, 0, 0.75f), At(s, 0, 0, 2.25f), At(s, 2, 0, -0.5f), At(s, 2, 0, -2), paint);
}
} // namespace circuit
} // namespace destruction
