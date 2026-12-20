#include "DestructionStadium.h"

#include <cmath>

namespace destruction
{
namespace
{
using P = DirectX::XMFLOAT3;
constexpr float kTurn = 6.28318530718f;
constexpr int kBays = 24, kPanels = 8, kSides = kBays * kPanels;
constexpr float kWallHeight = 1.65f;
constexpr P up{0, 1, 0};

P operator+(P a, P b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
P operator-(P a, P b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
P operator*(P a, float b) { return {a.x * b, a.y * b, a.z * b}; }
P Cross(P a, P b) { return {a.y*b.z - a.z*b.y, a.z*b.x - a.x*b.z, a.x*b.y - a.y*b.x}; }
float Length(P p) { return std::sqrt(p.x*p.x + p.y*p.y + p.z*p.z); }
P Unit(P p) { return p * (1.0f / Length(p)); }

float Angle(int panel) { return float(panel % kSides) * (kTurn / kSides); }
P At(float a, float r, float y) { return {r * std::sin(a), y, r * std::cos(a)}; }
float Rim(float radius) { return radius / std::cos(kTurn / (2 * kSides)); }

uint32_t Rgb(int r, int g, int b)
{
    return 0xff000000u | uint32_t(r) | (uint32_t(g) << 8) | (uint32_t(b) << 16);
}

uint32_t Mix(uint32_t n)
{
    n ^= n >> 16;
    n *= 0x7feb352du;
    n ^= n >> 15;
    n *= 0x846ca68bu;
    return n ^ (n >> 16);
}

const ArenaSurface steel{Rgb(59, 71, 84)}, dark{Rgb(26, 34, 43)}, trim{Rgb(169, 180, 183)};
const ArenaSurface cream{Rgb(221, 217, 196)}, orange{Rgb(226, 85, 32)}, teal{Rgb(22, 126, 145)};
// The native material shader treats an untextured night lens as dim glass
// in daylight and an emitter when the scene lamps come on.
const ArenaSurface lens{Rgb(237, 248, 255), kPatternPack, UINT32_MAX, 6};
const ArenaSurface amber{Rgb(255, 174, 64), kPatternPack, UINT32_MAX, 6};

Vertex Corner(P p, P n, float u, float v, ArenaSurface s)
{
    return {p, n, {u, v}, s.color, s.pattern, s.texBase, s.texSize};
}

void Band(ArenaMesh m, int panel, float r, float y, float outer, float top, ArenaSurface surface)
{
    const float a = Angle(panel), b = Angle(panel + 1);
    m.Quad(At(a, r, y), At(a, outer, top), At(b, outer, top), At(b, r, y), surface);
}
}

void ArenaMesh::Quad(Point a, Point b, Point c, Point d, ArenaSurface s, float u0, float u1)
{
    const auto i = uint32_t(vertices.size());
    const auto n = Unit(Cross(b - a, c - a));
    vertices.push_back(Corner(a, n, u0, 256, s));
    vertices.push_back(Corner(b, n, u0, 0, s));
    vertices.push_back(Corner(c, n, u1, 0, s));
    vertices.push_back(Corner(d, n, u1, 256, s));
    indices.insert(indices.end(), {i, i+1, i+2, i, i+2, i+3});
}

void ArenaMesh::Beam(Point a, Point b, float width, float depth, ArenaSurface s)
{
    const P axis = Unit(b - a);
    const P right = Unit(Cross(std::abs(axis.y) < 0.99f ? up : P{1, 0, 0}, axis));
    const P x = right * (0.5f * width), y = Cross(axis, right) * (0.5f * depth);
    const P corners[] = {x + y, y - x, (x + y) * -1, x - y};
    for (int j = 0; j < 4; ++j)
    {
        const auto p = corners[j], q = corners[(j + 1) % 4];
        Quad(a+p, a+q, b+q, b+p, s);
    }
    Quad(a+x+y, a+x-y, a-x-y, a-x+y, s);
    Quad(b+x+y, b-x+y, b-x-y, b+x-y, s);
}

MeshRange ArenaMesh::Bowl(float radius, float height, ArenaSurface floor, ArenaSurface wall)
{
    const auto start = uint32_t(indices.size());
    const float outer = Rim(radius);
    // Short bands keep the tyre queries local. Increase the repeat count
    // with radius so the aggregate has almost the same scale everywhere.
    constexpr int bands = 16;
    constexpr int repeats[bands] = {4, 8, 12, 16, 24, 32, 32, 32, 48, 48, 48, 64, 64, 64, 64, 64};
    for (int j = 0; j < kSides; ++j)
    {
        const float a = Angle(j), b = Angle(j + 1);
        for (int k = 0; k < bands; ++k)
        {
            const float r = outer * float(k) / bands, t = outer * float(k + 1) / bands;
            const int span = kSides / repeats[k];
            const float u0 = 256.0f * float(j % span) / float(span), u1 = u0 + 256.0f / float(span);
            if (k == 0)
            {
                const auto i = uint32_t(vertices.size());
                vertices.push_back(Corner({0, 0, 0}, up, 128, 256, floor));
                vertices.push_back(Corner(At(a, t, 0), up, u0, 0, floor));
                vertices.push_back(Corner(At(b, t, 0), up, u1, 0, floor));
                indices.insert(indices.end(), {i, i+1, i+2});
            }
            else Quad(At(a, r, 0), At(a, t, 0), At(b, t, 0), At(b, r, 0), floor, u0, u1);
        }
        Band(*this, j, outer, 0, outer, height, wall);
    }
    return {start, uint32_t(indices.size()) - start};
}

namespace
{
// One tile of aggregate and one of scuffed, bolted concrete. A private
// append keeps every previously registered car and cockpit texel stable.
void Surfaces(std::vector<uint8_t>* atlas, ArenaSurface& floor, ArenaSurface& wall)
{
    constexpr unsigned size = 256, stride = size * 4;
    if (!atlas || atlas->size() % stride || atlas->size() / stride + 2 * size > 16384) return;
    const auto first = uint32_t(atlas->size() / 4);
    floor = {0xffffffffu, kPatternAtlas, first, 255u | (255u << 16)};
    wall = {0xffffffffu, kPatternAtlas, first + size*size, floor.texSize};
    atlas->reserve(atlas->size() + size * stride * 2);
    for (int layer = 0; layer < 2; ++layer)
        for (int y = 0; y < 256; ++y)
            for (int x = 0; x < 256; ++x)
            {
                const auto hash = Mix(uint32_t(y * 256 + x));
                const int grain = int(hash % 13) - 6 + int((hash >> 8) % 11) - 5;
                const int variation = int(Mix(uint32_t((y / 5) * 64 + x / 5)) % 7) - 3;
                const int edge = std::min(x, 255 - x);
                int r, g, b;
                if (!layer)
                {
                    // Coarse patched aggregate. Lay rubber in world space below.
                    const int dust = int(Mix(uint32_t((y/17)*16+x/17))%9) - 4;
                    r = 96 + grain + variation + dust + (hash % 87 == 0 ? 20 : 0);
                    g = r + 4; b = r + 8;
                }
                else
                {
                    int c = 177 - y / 6 + grain + variation;
                    if (y < 20 || y >= 210 || edge < 3) c = 45 + grain;
                    const int dy = std::abs(y - 128) - 74, dx = edge - 18;
                    if (dy*dy + dx*dx < 24) c = 54 + grain;
                    if (y > 140 && y < 194 && (Mix(uint32_t(y)) % 7 == 0 || (hash & 7) == 1)) c -= c / 3;
                    r = c; g = c + 2; b = c + 5;
                    if (y >= 20 && y < 43 && edge >= 3 && (hash & 15))
                    {
                        const bool stripe = ((x + y) % 64) < 32;
                        r = stripe ? 230 : 43; g = stripe ? 140 : 48; b = stripe ? 33 : 53;
                    }
                }
                atlas->insert(atlas->end(), {uint8_t(r), uint8_t(g), uint8_t(b), 255});
            }
}

// Hand-lettered pit boards. The masks are the seven rows of each five-column
// capital. All names, colours and marks belong to these original arenas.
bool Letter(char ch, int x, int y)
{
    struct Glyph { char ch; uint8_t rows[7]; };
    constexpr Glyph letters[] = {
        {'A',{14,17,17,31,17,17,17}}, {'I',{31,4,4,4,4,4,31}}, {'L',{16,16,16,16,16,16,31}},
        {'N',{17,25,25,21,19,19,17}}, {'O',{14,17,17,17,17,17,14}}, {'P',{30,17,17,30,16,16,16}},
        {'R',{30,17,17,30,20,18,17}}, {'T',{31,4,4,4,4,4,4}}, {'V',{17,17,17,17,17,10,4}},
        {'X',{17,17,10,4,10,17,17}}, {'7',{31,1,2,4,8,8,8}}, {'-',{0,0,0,31,0,0,0}}};
    for (const auto& glyph : letters)
        if (glyph.ch == ch) return (glyph.rows[y] & (16 >> x)) != 0;
    return false;
}

struct RacePrint
{
    ArenaSurface board[4]{};
    ArenaSurface crest{Rgb(117, 95, 78), 2u<<8};
    ArenaSurface stripe{0xffffffffu, 2u<<8};
};

RacePrint Print(std::vector<uint8_t>* atlas, bool quay)
{
    struct Sign { const char* text; uint32_t base, ink, flash; };
    const uint32_t red = Rgb(213,44,28), navy = Rgb(22,35,62), yellow = Rgb(255,195,34);
    const Sign designs[] = {{"VOLT-X", red, cream.color, yellow}, {"PIT-77", navy, yellow, red},
                            {"NITROX", cream.color, navy, teal.color}, {"RAVION", teal.color, cream.color, navy}};
    RacePrint print;
    for (int k = 0; k < 4; ++k) print.board[k].color = designs[k].base;
    constexpr unsigned height = 48, rows = 4*height + 256 + 64;
    if (!atlas || atlas->size()%1024 || atlas->size()/1024 + rows > 16384) return print;
    atlas->reserve(atlas->size() + rows*1024);
    const auto tile = [&](uint32_t pattern, uint32_t h) {
        return ArenaSurface{0xffffffffu, pattern, uint32_t(atlas->size()/4), 255u | ((h-1)<<16)};
    };
    const auto put = [&](uint32_t color, int wear = 0) {
        for (int shift : {0, 8, 16})
            atlas->push_back(uint8_t(std::clamp(int((color>>shift)&255) - wear, 0, 255)));
        atlas->push_back(uint8_t(color >> 24));
    };
    for (int k = 0; k < 4; ++k)
    {
        const auto& d = designs[k];
        print.board[k] = tile(kPatternAtlas, height);
        for (int y = 0; y < int(height); ++y)
            for (int x = 0; x < 256; ++x)
            {
                const int u = x + (y-24)/4, edge = std::min(x,255-x);
                uint32_t color = d.base;
                if (y < 3 || y >= 45 || u > 241) color = d.flash;
                if (u > 5 && u < 48 && y > 6 && y < 41)
                {
                    if (k%2) color = ((u/9+y/9)%2) ? d.ink : d.flash;
                    else if ((u-std::abs(y-24)/2+12)%17 < 9) color = d.ink;
                }
                const int col = u-55;
                if (col >= 0 && col < 180 && col%30 < 25 && y >= 6 && y < 41 &&
                    Letter(d.text[col/30], (col%30)/5, (y-6)/5)) color = d.ink;
                if (edge < 2) color = dark.color;
                if (edge >= 4 && edge <= 6 && (std::abs(y-6) <= 1 || std::abs(y-41) <= 1)) color = trim.color;
                put(color, y/5 + int(Mix(uint32_t(y*256+x))%7));
            }
    }
    // Opposed chevrons, a checked border and a broken ring stencilled on
    // the centre. The gaps expose real aggregate, rather than a solid disc.
    print.crest = tile(kPatternAtlasAlpha | (2u<<8), 256);
    for (int y = -128; y < 128; ++y)
        for (int x = -128; x < 128; ++x)
        {
            const float r = std::hypot(float(x),float(y));
            const auto grain = Mix(uint32_t((y+128)*256+x+128));
            uint32_t c = 0;
            if (r > 119 && r < 124) c = cream.color;
            if (r > 93 && r < 115)
            {
                const int slice = int((std::atan2(float(y),float(x)) + kTurn)*48/kTurn);
                c = (slice + (r > 104))%2 ? cream.color : dark.color;
            }
            if (r > 84 && r < 89 && std::abs(x) > 11) c = quay ? yellow : red;
            const int chevron = std::abs(x) - std::abs(y)/2;
            if (std::abs(y) < 56 && chevron > 6 && chevron < 50 && r < 81)
                c = chevron < 26 ? (quay ? yellow : orange.color) : (chevron > 32 ? cream.color : 0);
            if (grain%17 == 0 || (std::abs(y-x/3) < 6 && grain%3 == 0)) c = 0;
            put(c, 12 + int(grain%35));
        }
    print.stripe = tile(kPatternAtlasAlpha | (2u<<8) | 0x4000u, 64);
    for (int y = 0; y < 64; ++y)
        for (int x = 0; x < 256; ++x)
        {
            const auto seed = Mix(uint32_t(256*y+x));
            const bool worn = seed%21 == 0 || y < int(seed%6) || 63-y < int(seed%7);
            put(worn ? 0u : 0xffffffffu, int(seed%41));
        }
    return print;
}

void Paint(ArenaMesh m)
{
    // Depth layers keep the paint flush with the road. None of these
    // markings needs a second collision surface.
    const ArenaSurface chalk{Rgb(197, 194, 177), 1u << 8};
    const ArenaSurface gold{Rgb(217, 144, 48), 1u << 8};
    for (int j = 0; j < kSides; ++j)
    {
        Band(m, j, 2.45f, 0, 2.76f, 0, gold);
        Band(m, j, 11.6f, 0, 11.85f, 0, chalk);
        if (j % 4 != 0) Band(m, j, 12.35f, 0, 12.52f, 0, gold);
        if (j % 4 < 2) Band(m, j, 48, 0, 48.16f, 0, chalk);
        Band(m, j, 58.5f, 0, 58.8f, 0, chalk);
        const auto& kerb = (j / 2) % 2 ? orange : cream;
        Band(m, j, 60.25f, 0, 61.55f, 0, {kerb.color, 1u << 8});
        if (j % 8 == 0)
        {
            const float a = Angle(j);
            m.Quad(At(a, 50.8f, 0), At(a - 0.018f, 53.0f, 0), At(a, 52.3f, 0), At(a + 0.018f, 53.0f, 0), gold);
        }
    }
}

// Scene.hlsl CrowdPose reads the displacement to each spectator's feet
// and to the relevant joint. Keep these coordinates local to the vertex.
uint32_t Offset(P d, bool joint)
{
    const auto bits = [](float x, int n) { return uint32_t(std::clamp(int(std::round(x)), 0, n)); };
    const auto y = joint ? d.y * 256 + 512 : -d.y * 256;
    return bits(d.x * 512 + 1024, 2047) | (bits(y, 1023) << 11) | (bits(d.z * 512 + 1024, 2047) << 21);
}

uint32_t Oct(P v)
{
    v = v * (1.0f / (std::abs(v.x) + std::abs(v.y) + std::abs(v.z)));
    if (v.y < 0)
    {
        const float x = v.x;
        v.x = std::copysign(1 - std::abs(v.z), v.x);
        v.z = std::copysign(1 - std::abs(x), v.z);
    }
    return uint32_t(std::round((v.x+1)*31.5f)) | (uint32_t(std::round((v.z+1)*31.5f)) << 6);
}

void CrowdMember(ArenaMesh m, P base, float angle, uint32_t seed, uint32_t shirt)
{
    const P f = At(angle, -1, 0), right = Cross(up, f);
    const float h = 1.53f + float((seed >> 10) % 35) * 0.01f;
    const auto yaw = uint32_t(std::round((angle + kTurn * 0.5f) * (128 / kTurn))) & 127;
    const uint32_t pose = ((seed & 1023) << 14) | (yaw << 7) | 64u | ((seed % 3) << 3);
    const uint32_t skin = (seed & 4) ? Rgb(198, 139, 102) : Rgb(139, 87, 67);
    auto panel = [&](P a, P b, P c, P d, uint32_t color, uint32_t limb, P joint, uint32_t oct = 0) {
        m.Quad(a, b, c, d, {color, kPatternCrowd});
        for (size_t i = m.vertices.size() - 4; i < m.vertices.size(); ++i)
        {
            auto& v = m.vertices[i];
            v.uv = {float(pose | limb), float(oct)};
            v.texBase = Offset(base - v.pos, false);
            v.texSize = Offset(joint - v.pos, true);
        }
    };
    const P hip = base + up * (0.46f*h), shoulder = base + up * (h - 0.32f);
    const P waist = hip + f*0.12f, chest = shoulder + f*0.14f;
    const P neck = base + up * (h - 0.25f), face = neck + f*0.115f;
    const P toe = base + f*0.14f;
    const auto hair = (seed & 16) ? Rgb(62, 42, 34) : Rgb(34, 29, 27);
    panel(toe-right*0.19f, toe+right*0.19f, waist+right*0.16f, waist-right*0.16f, steel.color, 0, hip);
    panel(waist-right*0.19f, waist+right*0.19f, chest+right*0.23f, chest-right*0.23f, shirt, 0, hip);
    panel(face-right*0.1f, face+right*0.1f, face+right*0.1f+up*0.2f, face-right*0.1f+up*0.2f, skin, 4, neck);
    const P crown = face + up*0.2f;
    panel(crown-right*0.11f, crown+right*0.11f, crown+right*0.10f+up*0.06f, crown-right*0.10f+up*0.06f, hair, 4, neck);
    for (int side : {-1, 1})
    {
        const P out = right * float(side);
        const P a = waist + out*0.19f, b = chest + out*0.23f, c = face + out*0.1f;
        // The camera is always inside the ring. Close the sides visible
        // when looking across a neighbouring bay from the outer lane.
        if (side > 0)
        {
            panel(a, a-f*0.25f, b-f*0.26f, b, shirt, 0, hip);
            panel(c, c-f*0.18f, c-f*0.18f+up*0.22f, c+up*0.21f, skin, 4, neck);
        }
        else
        {
            panel(a-f*0.25f, a, b, b-f*0.26f, shirt, 0, hip);
            panel(c-f*0.18f, c, c+up*0.21f, c-f*0.18f+up*0.22f, skin, 4, neck);
        }
        const bool raised = seed % 3 == 2 && side == 1;
        const P pivot = shoulder + out*0.215f + f*0.06f;
        const P dir = Unit(out*0.25f + f*0.36f + up*(raised ? 0.85f : -0.75f));
        const P x = Unit(Cross(dir, f)) * 0.062f;
        const P elbow = pivot + dir*0.31f, hand = pivot + dir*0.63f;
        const uint32_t limb = side < 0 ? 1 : 2;
        panel(pivot-x, pivot+x, elbow+x, elbow-x, shirt, limb, pivot, Oct(dir));
        panel(elbow-x, elbow+x, hand+x*0.75f, hand-x*0.75f, skin, limb, pivot, Oct(dir));
    }
}

void Stands(ArenaMesh m, int bay)
{
    const int first = bay * kPanels;
    const ArenaSurface accent = (bay / 3) % 2 ? orange : teal;
    for (int j = first; j < first+kPanels; ++j)
    {
        Band(m, j, Rim(kStadiumRadius), kWallHeight, 65.2f, kWallHeight, trim);
        Band(m, j, 65.2f, kWallHeight, 67, 1.4f, dark);
        Band(m, j, 67, 1.4f, 67, 2.45f, steel);
        Band(m, j, 67, 2.45f, 67, 2.64f, accent);
        Band(m, j, 67, 2.64f, 67, 2.72f, trim);
        Band(m, j, 67, 2.72f, 67.5f, 2.72f, dark);
        for (float y : {2.03f, 2.50f})
            m.Beam(At(Angle(j), 65.3f, y), At(Angle(j+1), 65.3f, y), 0.055f, 0.055f, steel);
        m.Beam(At(Angle(j), 65.3f, 1.55f), At(Angle(j), 65.3f, 2.56f), 0.07f, 0.07f, dark);
        for (int row = 0; row < 9; ++row)
        {
            const float r = 67.5f + float(row)*1.25f, y = 2.72f + float(row)*0.82f;
            if (j == first)
            {
                for (float off : {0.0f, 0.5f})
                {
                    const float x = r + off*1.25f, t = y + off*0.82f;
                    Band(m, j, x, t, x, t + 0.41f, steel);
                    Band(m, j, x, t + 0.41f, x + 0.625f, t + 0.41f, trim);
                }
            }
            else
            {
                Band(m, j, r, y, r, y + 0.82f, row % 3 ? steel : accent);
                Band(m, j, r, y + 0.82f, r + 1.25f, y + 0.82f, dark);
                Band(m, j, r + 0.88f, y + 0.82f, r + 0.98f, y + 1.60f, accent);
            }
        }
        Band(m, j, 78.75f, 10.1f, 78.75f, 14.6f, j == first ? dark : steel);
    }
    const uint32_t palette[] = {cream.color, accent.color, Rgb(176, 54, 43), Rgb(20, 42, 78),
                                Rgb(214, 162, 51), Rgb(54, 110, 150), Rgb(40, 41, 46), Rgb(185, 183, 166)};
    for (int row = 0; row < 9; ++row)
        for (int seat = 0; seat < 18; ++seat)
        {
            const auto seed = Mix(uint32_t((bay*9 + row)*18 + seat));
            if (seed % 8 == 0) continue;
            const float t = (float(seat) + (row % 2 ? 0.38f : 0.62f)) / 18;
            const float a = (float(first+1) + t * (kPanels-1)) * (kTurn / kSides);
            m.Spectator(At(a, 68.0f + float(row)*1.25f, 3.54f + float(row)*0.82f), a, seed, palette[(seed >> 11) % 8]);
        }
}

// A raised central rib on each canopy keeps the roofline distinct from
// the horizontal decks. Exposed trusses carry the leading light gantry.
void Roof(ArenaMesh m, int bay, std::vector<CarLamp>& lamps)
{
    const int first = bay * kPanels;
    const auto crest = [](int j) { return 16.9f - 0.49f * std::abs(float(j % kPanels) - kPanels * 0.5f); };
    for (int j = first; j < first+kPanels; ++j)
    {
        const float a = Angle(j), b = Angle(j+1);
        const P left = At(a, 67.2f, crest(j)), right = At(b, 67.2f, crest(j+1));
        const P rear = At(a, 79.3f, 14.55f), corner = At(b, 79.3f, 14.55f);
        m.Quad(left, right, corner, rear, j % kPanels < kPanels/2 ? trim : cream);
        m.Quad(left, rear, corner, right, cream);
        m.Quad(left-up*0.48f, left, right, right-up*0.48f, steel);
        m.Quad(left-up*0.58f, left-up*0.48f, right-up*0.48f, right-up*0.58f, j%4 ? amber : dark);
        m.Beam(left-up*0.55f, rear-up*0.12f, 0.12f, 0.18f, dark);
        m.Beam(left-up*0.95f, right-up*0.95f, 0.10f, 0.13f, steel);
        m.Beam(left-up*(j%2 ? 0.95f : 0.48f), right-up*(j%2 ? 0.48f : 0.95f), 0.08f, 0.09f, trim);
    }
    const float edge = Angle(first);
    m.Beam(At(edge, 78, 9.5f), At(edge, 78, 14.6f), 0.42f, 0.42f, dark);
    m.Beam(At(edge, 78, 11.6f), At(edge, 69, 14.3f), 0.23f, 0.25f, steel);

    // Alternate long throws to the central clash with short apron lights.
    const float a = Angle(first + kPanels/2);
    const P centre = At(a, 67, crest(first + kPanels/2) - 1.56f);
    const P aim = At(a, bay%2 ? 45.0f : 12.0f, 0) - centre;
    const P forward = Unit(aim), right = Unit(Cross(up, forward)), vertical = Cross(forward, right);
    const auto panel = [&](P p, float w, float h, ArenaSurface s) {
        const P x = right * (w * 0.5f), y = vertical * (h * 0.5f);
        m.Quad(p-x-y, p+x-y, p+x+y, p-x+y, s);
    };
    panel(centre, 5.36f, 1.78f, dark);
    for (int x = -4; x <= 4; ++x)
        for (float y : {-0.39f, 0.39f})
        {
            const auto cell = centre + forward*0.035f + right*(float(x)*0.57f) + vertical*y;
            panel(cell, 0.53f, 0.69f, cream);
            panel(cell+forward*0.035f, 0.39f, 0.53f, lens);
        }
    CarLamp lamp{};
    lamp.kind = LampKind::Fixture;
    lamp.car = 1000u + uint32_t(bay);
    lamp.pos = centre + forward*0.10f;
    lamp.dir = forward;
    lamp.size = 0.55f;
    lamp.on = bay%2 ? 1.55f : 2.3f;
    lamp.reach = Length(aim) - 0.10f;
    lamp.range = lamp.reach * 1.8f;
    lamp.cone = bay%2 ? 49.0f : 32.0f;
    lamp.tint = bay%2 ? P{1.0f, 0.87f, 0.68f} : P{0.83f, 0.92f, 1.0f};
    lamps.push_back(lamp);
}

// Raised floodlights on open trusses between the sector displays.
void Tower(ArenaMesh mesh, int quarter)
{
    const float a = quarter*kTurn/4;
    const P radial = At(a,1,0), right{radial.z,0,-radial.x};
    const auto at = [&](float x, float y, float setback = 0.f) { return radial*(78.5f+setback) + right*x + up*y; };
    for (float side : {-1.f,1.f})
    {
        mesh.Beam(at(side*1.7f,14), at(side*0.9f,24), 0.28f, 0.4f, trim);
        for (int k = 0; k < 5; ++k)
        {
            const float x = 1.7f-0.16f*k;
            mesh.Beam(at(side*x,14+2.f*k), at(-side*(x-0.16f),16+2.f*k), 0.12f, 0.14f, steel);
        }
    }
    mesh.Beam(at(-5.4f,26), at(5.4f,26), 0.84f, 4.7f, steel);
    for (int row = 0; row < 4; ++row)
        for (int k = -4; k <= 4; ++k)
        {
            const float y = 24.43f + row*1.05f, x = k*1.14f;
            const auto bulb = [&](float w, float depth, ArenaSurface s) {
                mesh.Quad(at(x-w,y-w,depth), at(x-w,y+w,depth), at(x+w,y+w,depth), at(x+w,y-w,depth), s);
            };
            bulb(0.47f,-0.46f, cream);
            bulb(0.35f,-0.51f, lens);
        }
    mesh.Beam(at(-5.6f,28.46f), at(5.6f,28.46f), 1.28f, 0.2f, dark);
}

// Four scoreboards identify the quarters after a spin. Put them above
// the leading edge of the roof, clear of the last row of spectators.
void Sector(ArenaMesh m, int quarter)
{
    const uint32_t colors[] = {Rgb(239, 146, 44), Rgb(35, 173, 202), Rgb(229, 76, 46), Rgb(71, 173, 120)};
    const ArenaSurface accent{colors[quarter], kPatternPack, UINT32_MAX, 2};
    const ArenaSurface bulb{Rgb(255, 228, 160), kPatternPack, UINT32_MAX, 2};
    constexpr int width = kSides/4;
    const int first = quarter*width;
    for (int j = first; j < first+width; ++j)
        if (j % kPanels) Band(m, j, 78.67f, 12.60f, 78.67f, 13.14f, accent);

    const float a = Angle(first + width/2);
    const P side{std::cos(a), 0, -std::sin(a)};
    const auto at = [&](float x, float y, float front = 0) { return At(a, 67.5f-front, 19.5f+y) + side*x; };
    for (float x : {-4.3f, 4.3f})
        m.Beam(at(x,-4.3f), at(x,-2.0f), 0.32f, 0.34f, steel);
    m.Beam(at(-6.2f,0), at(6.2f,0), 0.42f, 4.7f, dark);
    for (float sign : {-1.0f, 1.0f})
    {
        const float y = sign*2.15f;
        m.Beam(at(-6.25f,y,0.22f), at(6.25f,y,0.22f), 0.14f, 0.22f, accent);
        for (float x : {3.8f, 4.95f})
            m.Quad(at(sign*x,-1.7f*sign,0.23f), at(sign*(x+0.74f),1.7f*sign,0.23f),
                   at(sign*(x+1.40f),1.7f*sign,0.23f), at(sign*(x+0.66f),-1.7f*sign,0.23f), accent);
    }

    // Seven-segment amber digits, ordered clockwise from the top with
    // the centre bar last. A narrow dark gap separates the lamps.
    constexpr unsigned masks[] = {0x3f, 0x06, 0x5b, 0x4f, 0x66};
    constexpr float bars[][4] = {{0, 1.55f, 1.67f, 0.34f}, {0.98f, 0.78f, 0.36f, 1.26f},
                                 {0.98f, -0.78f, 0.36f, 1.26f}, {0, -1.55f, 1.67f, 0.34f},
                                 {-0.98f, -0.78f, 0.36f, 1.26f}, {-0.98f, 0.78f, 0.36f, 1.26f},
                                 {0, 0, 1.67f, 0.34f}};
    for (int digit = 0; digit < 2; ++digit)
        for (int j = 0; j < 7; ++j)
        {
            if (!(masks[digit ? quarter+1 : 0] & (1u<<j))) continue;
            const auto& bar = bars[j];
            const auto p = at((digit ? 1.48f : -1.48f) + bar[0], bar[1], 0.25f);
            const auto x = side*(bar[2]*0.5f), y = up*(bar[3]*0.5f);
            m.Quad(p-x-y, p-x+y, p+x+y, p+x-y, bulb);
        }
}
}

void ArenaMesh::Spectator(Point base, float angle, uint32_t seed, uint32_t shirt)
{
    CrowdMember(*this, base, angle, seed, shirt);
}

void ArenaMesh::Trackside(float radius, float lip, float gridRadius, std::vector<uint8_t>* atlas)
{
    const bool quay = gridRadius < radius;
    const auto art = Print(atlas, quay);
    const float rail = radius+0.38f, top = lip + (quay ? 1.98f : 1.54f);
    // Each print spans four chords. Leave open railings between runs
    // along the quay so the water and moored vessels remain visible.
    for (int j = 0; j < kSides; ++j)
    {
        const float a = Angle(j), b = Angle(j+1);
        const bool sign = !quay || (j/4)%3 != 1;
        const auto wire = [&](float angle, float y) { return At(angle, rail+0.15f, y); };
        if (sign)
        {
            const auto ink = art.board[(j/4 + j/24 + (quay ? 2 : 0))%4];
            const float u = float(j%4)*64;
            Quad(At(a,rail,lip), At(a,rail,top), At(b,rail,top), At(b,rail,lip), ink, u, u+64);
            Band(*this, j, rail, top, rail, top+0.09f, trim);
        }
        const float height = top + (sign ? 1.45f : 0.1f);
        Beam(wire(a,lip), wire(a,height+0.07f), 0.085f, 0.085f, steel);
        Beam(wire(a,height), wire(b,height), 0.075f, 0.075f, trim);
        const float bottom = sign ? top : lip;
        for (int k = 0; k < 2; ++k)
        {
            const float y = k ? height : bottom, z = k ? bottom : height;
            const P left = wire(a,y), right = wire(b,z);
            Quad(left, left+up*0.04f, right+up*0.04f, right, steel);
        }
    }

    const float span = quay ? 9.0f : 11.6f;
    Quad({-span,0,-span}, {-span,0,span}, {span,0,span}, {span,0,-span}, art.crest);
    // Painted launch boxes and starts of twin tyre streaks on the apron.
    for (int slot = 0; slot < 10; ++slot)
    {
        const float a = slot*kTurn/10;
        const P out = At(a,1,0), right{out.z, 0, -out.x};
        const auto pt = [&](float x, float y) { return out*(gridRadius-9.75f+y) + right*x; };
        auto stripe = art.stripe;
        stripe.color = (slot%2 && quay) ? orange.color : cream.color;
        Quad(pt(-1.85f,-3.3f), pt(-1.85f,-3.0f), pt(1.85f,-3.0f), pt(1.85f,-3.3f), stripe);
        for (float sign : {-1.f,1.f})
        {
            const float x = 1.74f*sign;
            Quad(pt(x-0.11f,-3), pt(x-0.11f,1.3f), pt(x+0.11f,1.3f), pt(x+0.11f,-3), stripe);
        }
    }
    // Interrupted arcs in opposite directions, opened up as the tyres
    // slide. Distinct depth layers keep intersecting rubber stable.
    for (int arc = 0; arc < 13; ++arc)
    {
        const auto seed = Mix(813u*arc);
        auto mark = art.stripe;
        mark.pattern += uint32_t(arc+1)<<8;
        const float a = (seed%360)*kTurn/360, r0 = 5 + float((seed>>13)%9);
        const P centre = At(a, 21+float((seed>>5)%14), 0);
        const int steps = 20 + int((seed>>17)%26);
        for (int j = 0; j < steps; ++j)
        {
            const float fade = std::min({1.f, j/8.f, (steps-j)/8.f});
            const int c = (quay ? 128 : 105) - int(fade*(quay ? 53 : 47));
            mark.color = Rgb(c,c+4,c+7);
            const auto tread = [&](int k, float r) {
                const float t = float(k)/steps;
                return centre + At(a-1.6f + 0.075f*k, r0+r+(arc%2 ? 3 : -3)*t*t, 0);
            };
            for (float r : {-0.82f,0.82f})
                Quad(tread(j,r), tread(j,r+0.24f), tread(j+1,r+0.24f), tread(j+1,r), mark);
        }
    }
}

Stadium BuildStadium(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, std::vector<uint8_t>* atlas)
{
    ArenaMesh mesh{vertices, indices};
    Stadium result;
    ArenaSurface floor{Rgb(83, 87, 91)}, wall{Rgb(165, 165, 157)};
    Surfaces(atlas, floor, wall);
    result.collision = mesh.Bowl(kStadiumRadius, kWallHeight, floor, wall);
    Paint(mesh);
    mesh.Trackside(kStadiumRadius, kWallHeight, kStadiumRadius, atlas);
    for (int bay = 0; bay < kBays; ++bay)
    {
        Stands(mesh, bay);
        Roof(mesh, bay, result.lamps);
    }
    for (int quarter = 0; quarter < 4; ++quarter)
    {
        Sector(mesh, quarter);
        Tower(mesh, quarter);
    }
    result.mesh = {result.collision.indexStart, uint32_t(indices.size()) - result.collision.indexStart};
    return result;
}
}
