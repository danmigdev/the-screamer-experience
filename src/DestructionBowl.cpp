#include "DestructionBowl.h"
#include "Flipbook.h"

#include <cmath>
#include <cstring>

namespace destruction
{
namespace
{
using P = DirectX::XMFLOAT3;
constexpr float turn = 6.28318530718f;
constexpr int panels = 192;
constexpr float flat = 30, rise = 5.5f;
constexpr P up{0, 1, 0};
P operator+(P a, P b) { return {a.x+b.x, a.y+b.y, a.z+b.z}; }
P operator*(P a, float t) { return {a.x*t, a.y*t, a.z*t}; }
P Rim(float angle, float radius, float height)
{
    return {radius*std::sin(angle), height, radius*std::cos(angle)};
}
float Angle(int i) { return float(i%panels)*(turn/panels); }
uint32_t Rgb(int r, int g, int b) { return 0xff000000u | uint32_t(r | (g<<8) | (b<<16)); }
const ArenaSurface iron{Rgb(58, 60, 59)}, yellow{Rgb(224, 142, 38)}, dark{Rgb(38, 42, 48)};
const ArenaSurface zinc{Rgb(153, 154, 142)}, white{Rgb(231, 220, 189)};
const ArenaSurface oxide{Rgb(161, 55, 27)}, blue{Rgb(34, 79, 104)}, glass{Rgb(32, 54, 65)};
const ArenaSurface lens{Rgb(255, 211, 140), kPatternPack, UINT32_MAX, 6};

float Progress(float distance)
{
    return std::clamp((distance-flat)/(kBowlRadius-flat), 0.0f, 1.0f);
}

P Normal(float angle, float r)
{
    const float t = Progress(r);
    const float slope = 6 * rise * t*(1-t)/(kBowlRadius-flat);
    return Rim(angle, -slope, 1) * (1/std::sqrt(1+slope*slope));
}

struct Stone
{
    ArenaSurface road{Rgb(130, 110, 89)}, cliff{Rgb(162, 134, 108)}, conveyor = dark;
};

// Tileable value noise, shared by the rock grain and the longer cuts in
// the cliff. Power-of-two periods also wrap negative coordinates.
float Grain(int x, int y, int mask)
{
    uint32_t n = uint32_t(x & mask)*0xc2b2ae35u + uint32_t(y & mask)*0x9e3779b9u + 139;
    n = (n ^ (n >> 16))*0x7feb352du;
    n = (n ^ (n >> 15))*0x846ca68bu;
    return float(n >> 16)/32768.f - 1;
}

float Field(float x, float y, int period = 1024)
{
    const int i = int(std::floor(x)), j = int(std::floor(y));
    const float u = x-i, v = y-j;
    const auto row = [&](int k) {
        return Grain(i, k, period-1)*(1-u) + Grain(i+1, k, period-1)*u;
    };
    return row(j)*(1-v) + row(j+1)*v;
}

// Original graded gravel, fractured sandstone and a moving cleated belt.
// The animated material has the same addressing as the native flipbooks.
Stone Materials(std::vector<uint8_t>* atlas)
{
    constexpr uint32_t stride = 256*4, frames = 16, lines = 16;
    constexpr uint32_t rows = 2*256 + frames*lines + 1;
    Stone stone;
    if (!atlas || atlas->size()%stride || atlas->size()/stride + rows > 16384) return stone;
    const uint32_t base = uint32_t(atlas->size()/4);
    stone.road = {0xffffffffu, kPatternAtlas | 0x4000u, base, 255u | (255u<<16)};
    stone.cliff = {0xffffffffu, kPatternAtlas | 0x4000u, base+256*256, stone.road.texSize};
    atlas->reserve(atlas->size()+stride*rows);
    uint32_t random = 7;
    for (int layer = 0; layer < 2; ++layer)
        for (int y = 0; y < 256; ++y)
            for (int x = 0; x < 256; ++x)
            {
                random = random * 1664525u + 1013904223u;
                const int grain = int(random >> 27) - 16;
                const float u = x / 256.f, v = y / 256.f;
                const float grit = Field(u*64, v*64, 64);
                const float patch = Field(u*8, v*8, 8);
                if (!layer)
                {
                    // Coarser embedded aggregate with a bright shoulder
                    // and a dark contact line underneath each stone.
                    const float stoneTop = Field(u*128, v*128, 128);
                    const int pebble = stoneTop > 0.44f ? 31 :
                        (Field(u*128, v*128-0.5f, 128) > 0.44f ? -35 : 0);
                    const int c = std::clamp(169 + grain + pebble + int(18*patch + 24*grit), 60, 252);
                    atlas->insert(atlas->end(), {uint8_t(c), uint8_t(c-18), uint8_t(c-39), 255});
                }
                else
                {
                    const float bed = v + 0.017f*patch + 0.005f*grit;
                    const float seam = Field(u*4 + 0.21f*patch, bed*12, 4);
                    const float split = std::max(0.f, 1-std::abs(seam)*14);
                    const float strata = Field(u*4, bed*32, 4);
                    const float mineral = Field(u*8, bed*8, 8);
                    const int c = std::clamp(199 + grain + int(17*grit + 25*patch + 22*seam +
                        40*strata - 66*split), 51, 238);
                    const int tint = int(16*mineral);
                    atlas->insert(atlas->end(), {uint8_t(c+tint), uint8_t(c), uint8_t(c-tint), 255});
                }
            }
    const uint32_t beltBase = uint32_t(atlas->size()/4);
    for (uint32_t i = 0; i < frames; ++i)
        for (uint32_t y = 0; y < lines; ++y)
            for (uint32_t x = 0; x < 256; ++x)
            {
                const uint32_t s = (x + 2*i)%32;
                const uint8_t c = s < 6 ? 204 : (s < 9 || y < 2 || y > 13 ? 31 : 82);
                atlas->insert(atlas->end(), {c, c, uint8_t(c-10), 255});
            }
    const FlipbookTable table{beltBase, 255u | ((lines-1)<<16), uint32_t(atlas->size()/stride), frames};
    uint32_t data[256] = {kFlipbookMagic, table.base, table.size, frames};
    for (uint32_t i = 0; i < frames; ++i) data[4+i] = i*lines*256;
    atlas->resize(atlas->size() + stride);
    std::memcpy(atlas->data() + table.row*stride, data, stride);
    stone.conveyor = {FlipbookColour(table), kPatternAtlas, table.base, table.size};
    return stone;
}

MeshRange Floor(ArenaMesh m, ArenaSurface gravel)
{
    const auto start = uint32_t(m.indices.size());
    const auto first = m.vertices.size();
    // At the polygon edge use the inradius, so the common clamp and
    // camera limit never lie outside the visible wall. Sample the bank
    // in one-metre steps and reserve wide strips for the level floor.
    const float scale = 1/std::cos(turn/(2*panels));
    for (int j = 0; j < panels; ++j)
    {
        const float a = Angle(j), b = Angle(j+1);
        const auto point = [=](float angle, float r) { return Rim(angle, scale*r, BowlHeight(r)); };
        const auto i = uint32_t(m.vertices.size());
        for (const P pos : {P{}, point(a, 5), point(b, 5)})
            m.vertices.push_back({pos, up, {128 + pos.x*25, 128 + pos.z*25},
                                  gravel.color, gravel.pattern, gravel.texBase, gravel.texSize});
        m.indices.insert(m.indices.end(), {i, i+1, i+2});
        for (float r = 5; r < kBowlRadius;)
        {
            const float t = r + (r < flat ? 5 : 1);
            const int span = r < 15 ? 24 : (r < 40 ? 12 : 6);
            const float du = 256.0f/float(span), x = du*float(j%span);
            ArenaSurface paint = gravel;
            if (r == 30 && j%4 == 0) paint = white;
            if (r == 71) paint = (j/3)%2 ? yellow : dark;
            m.Quad(point(a,r), point(a,t), point(b,t), point(b,r), paint, x, x+du);
            auto* quad = m.vertices.data()+m.vertices.size()-4;
            // Keep the grit at roughly the same scale on the five times
            // denser bank, instead of restarting it on every strip.
            const float edge = 256.f - 25.6f*float(int(r)%10);
            quad[0].uv.y = quad[3].uv.y = edge;
            quad[1].uv.y = quad[2].uv.y = edge - 25.6f*(t-r);
            quad[0].normal = Normal(a,r);
            quad[1].normal = Normal(a,t);
            quad[2].normal = Normal(b,t);
            quad[3].normal = Normal(b,r);
            r = t;
        }
        const P left = point(a, kBowlRadius), right = point(b, kBowlRadius);
        m.Quad(left, left+up*1.55f, right+up*1.55f, right, j%6 == 0 ? yellow : iron);
    }
    // Broad patches of pale dust over dark compacted earth. Old worn
    // lines drift across the bank and disappear under the loose gravel.
    // Fresh skids are still drawn by the game during the match.
    for (size_t i = first; i < m.vertices.size(); ++i)
    {
        auto& v = m.vertices[i];
        if (!(v.pattern & 0x4000u)) continue;
        const float x = v.pos.x, z = v.pos.z, r = std::hypot(x, z);
        const float soil = Field(x/13, z/13), dust = Field(x/4, z/4);
        const float route = Field(z/22, x/22);
        const float mark = std::min(std::abs(r-42 + 5*route), std::abs(r-63 + 4*soil));
        const float wear = std::max(0.f, 1-std::abs(mark-1)*0.7f) * (1-dust);
        const int c = std::clamp(197 + int(31*soil + 21*dust - 29*wear), 135, 243);
        v.color = Rgb(c+6, c-1, c-5);
    }
    return {start, uint32_t(m.indices.size())-start};
}

// The quarry has three uncut buttresses. Define the crest once so a
// fracture in one bench cannot grow into a spire over successive lifts.
float Buttress(int panel, int centre, int crown, int foot)
{
    const int d = std::abs(panel-centre);
    const float t = std::clamp(float(foot-std::min(d, panels-d))/(foot-crown), 0.f, 1.f);
    return t*t*(3-2*t);
}

constexpr int benches = 6;
void Profile(P* edge, int j)
{
    const float a = Angle(j), x = std::sin(a), z = std::cos(a);
    const float north = Buttress(j, 27, 8, 24), east = Buttress(j, 91, 4, 17);
    const float west = Buttress(j, 149, 10, 32);
    const float crown = std::max({north, east, west});
    const float spur = Field(6*x, 6*z);
    const float weather = Field(15*x, 15*z);
    const float crest = 16 + 17*north + 11*east + 14*west + (1-crown)*4*spur + 0.8f*weather;
    const float recess = 1-crown + 0.35f*Field(4*x, 4*z);
    const int bay = j%(panels/3);
    const float apron = std::clamp(float(14-std::min(bay, panels/3-bay))/5, 0.f, 1.f);
    float r = 79 + 6*apron + 6*recess - 1.4f*weather, y = rise + 0.4f;
    edge[0] = Rim(a, r, y);
    for (int k = 0; k < benches; ++k)
    {
        const float ledge = Field(10*x + 2*k, 10*z - k);
        // A cut is drilled at a fixed rake along its entire length. An
        // independent offset per endpoint twisted the two triangles of
        // each cut into opposite lighting, especially at grazing angles.
        const float height = rise + crest*(k+1)/benches + 0.54f*ledge;
        const float lift = std::max(1.f, height-y);
        r += lift*(0.12f + 0.025f*(k%3));
        y += lift;
        edge[2*k+1] = Rim(a, r, y);
        const float width = std::max(1.2f, 2.6f + 2.8f*recess + 0.82f*ledge);
        r += width;
        y += 0.065f*width;
        edge[2*k+2] = Rim(a, r, y);
    }
}

// Keep true face normals. Dust settles on upward faces.
void Facet(ArenaMesh m, ArenaSurface stone, P a, P b, P c, float vein, bool lower)
{
    using namespace DirectX;
    const auto origin = XMLoadFloat3(&a);
    P n;
    XMStoreFloat3(&n, XMVector3Normalize(XMVector3Cross(XMLoadFloat3(&b)-origin, XMLoadFloat3(&c)-origin)));
    const int light = std::clamp(int(179 + 30*n.y + 30*vein), 112, 227);
    const int rust = int(17*vein);
    const auto color = Rgb(light + 10 + rust, light - 13, light - 33 - rust);
    const auto start = uint32_t(m.vertices.size());
    const auto put = [&](P pos, float u, float v) {
        m.vertices.push_back({pos, n, {u, v}, color, stone.pattern, stone.texBase, stone.texSize});
    };
    put(a, 0, 256);
    if (lower) { put(b, 256, 0); put(c, 256, 256); }
    else { put(b, 0, 0); put(c, 256, 0); }
    m.indices.insert(m.indices.end(), {start, start+1, start+2});
}

void Pine(ArenaMesh m, P base, float height, float angle)
{
    const auto at = [&](float t) { return base + up*(t*height); };
    m.Beam(at(-0.2f), at(0.7f), 0.3f, 0.3f, {Rgb(70, 50, 37)});
    for (int k = 0; k < 4; ++k)
    {
        const auto tip = at(0.58f + 0.14f*k);
        const auto twig = [&](int j, float t) {
            const float a = angle + k - (j%7)*(turn/7);
            return tip + Rim(a, height*t*(0.24f-0.04f*k), -height*t*(0.33f+0.07f*std::cos(a*3)));
        };
        for (int j = 0; j < 7; ++j)
        {
            const int c = 8*k+int(12*std::cos(angle+j));
            m.Quad(twig(j,1), twig(j,0.04f), twig(j+1,0.04f), twig(j+1,1),
                   {Rgb(40+c, 67+c, 46+c)});
        }
    }
}

void Cut(ArenaMesh m, ArenaSurface stone)
{
    P profile[panels][2*benches+1];
    for (int j = 0; j < panels; ++j) Profile(profile[j], j);
    for (int j = 0; j < panels; ++j)
    {
        const float a = Angle(j), b = Angle(j+1);
        const auto* left = profile[j];
        const auto* right = profile[(j+1)%panels];
        m.Quad(Rim(a, kBowlRadius, rise+1.55f), left[0], right[0], Rim(b, kBowlRadius, rise+1.55f), zinc);
        for (int k = 0; k < 2*benches; ++k)
        {
            const float vein = 0.63f*Field(6*std::sin(a) + 0.33f*k, 6*std::cos(a) + 0.48f*k)
                             + 0.37f*Grain(17, k, 255);
            Facet(m, stone, left[k], left[k+1], right[k+1], vein, false);
            Facet(m, stone, left[k], right[k+1], right[k], vein, true);
        }
        // Small stands on the upper shelves, leaving the steep cut faces bare.
        if (Field(9*std::sin(a), 9*std::cos(a)) > 0.21f)
        {
            Pine(m, left[2*benches], 8+3*Grain(j,1,255), a);
            if (j%3) Pine(m, left[2*benches-4], 5+2*Grain(j,2,255), 3*a);
        }
    }
}

void Crusher(ArenaMesh m, float a, ArenaSurface belt)
{
    const P out = Rim(a, 1, 0), side{out.z, 0, -out.x};
    const auto at = [&](float x, float y, float z) { return side*x + up*(rise+y) + out*z; };
    // Transfer tower and a belt inclined between steel trestles.
    for (float z : {76.0f, 79.0f})
        for (float x : {12.0f, 17.0f}) m.Beam(at(x, 0, z), at(x, 22, z), 0.34f, 0.42f, iron);
    m.Beam(at(11, 19, 77.5f), at(18, 19, 77.5f), 5, 6.2f, yellow);
    m.Beam(at(10, 22.5f, 77.5f), at(19, 22.5f, 77.5f), 6, 0.65f, iron);
    m.Beam(at(12, 20, 74.92f), at(17, 20, 74.92f), 0.12f, 1.2f, dark);
    m.Beam(at(11, 17, 74.88f), at(18, 17, 74.88f), 0.2f, 0.2f, lens);
    for (int j = 0; j < 5; ++j)
    {
        const float h = 2 + j*3.f;
        m.Beam(at(12,h,76), at(17,h+3,76), 0.21f, 0.21f, iron);
        m.Beam(at(17,h,76), at(12,h+3,76), 0.21f, 0.21f, iron);
        m.Beam(at(12.f+j,19.35f,74.8f), at(12.f+j,20.65f,74.8f), 0.13f, 0.15f, yellow);
    }
    m.Beam(at(15,22.7f,77), at(15,27,77), 0.22f, 0.22f, zinc);
    m.Beam(at(15,27,77), at(15,27.5f,77), 0.5f, 0.5f, lens);
    for (int i = 0; i < 4; ++i)
    {
        const float x = float(-20 + i*8), y = float(6 + i*3);
        m.Beam(at(x, 0, 77), at(x, y, 77), 0.36f, 0.50f, iron);
        m.Beam(at(x, 1, 77), at(x+8, y+3, 77), 0.24f, 0.30f, zinc);
        m.Beam(at(x+8, 1, 77), at(x, y, 77), 0.25f, 0.3f, iron);
        m.Beam(at(x, y+3, 75.8f), at(x+8, y+6, 75.8f), 0.12f, 0.12f, yellow);
        for (float dx : {0.f, 2.f, 4.f, 6.f})
        {
            const float h = y + dx*0.375f;
            m.Beam(at(x+dx,h,75.7f), at(x+dx,h+3,75.7f), 0.12f, 0.13f, yellow);
            m.Beam(at(x+dx,h,75.7f), at(x+dx+2,h+2.55f,75.7f), 0.15f, 0.18f, iron);
        }
        m.Beam(at(x, y, 77), at(x+8, y+3, 77), 2.4f, 0.58f, yellow);
        m.Beam(at(x, y+1.81f, 77), at(x+8, y+4.81f, 77), 2.4f, 0.22f, iron);
        m.Quad(at(x, y+0.25f, 75.9f), at(x, y+1.71f, 75.9f),
               at(x+8, y+4.71f, 75.9f), at(x+8, y+3.25f, 75.9f), belt);
    }
}

// Machinery is parked on the apron behind the safety wall. A hydraulic
// shovel with twin crawlers, glazed cab, ram and toothed bucket.
void Shovel(ArenaMesh m, float a)
{
    const P out = Rim(a,1,0), right{out.z,0,-out.x};
    const auto at = [&](float x, float y, float z) { return right*x + up*(rise+y) + out*(77+z); };
    for (float z : {-1.25f,1.25f})
    {
        m.Beam(at(-3,1,z), at(3,1,z), 1.2f, 1.7f, dark);
        for (int i = -3; i <= 3; ++i)
            m.Beam(at(float(i),1,z-0.64f), at(float(i),1,z+0.64f), 0.75f, 0.72f, iron);
    }
    m.Beam(at(-3.7f,2.7f,0), at(2.4f,2.7f,0), 3.8f, 1.8f, yellow);
    m.Beam(at(-3.5f,4,0), at(-0.5f,4,0), 3.3f, 1.1f, oxide);
    m.Beam(at(-2,4,0), at(-2,6,0), 0.35f, 0.35f, dark);
    m.Beam(at(0,4.7f,-1), at(2,4.7f,-1), 1.8f, 2.45f, glass);
    m.Beam(at(-0.2f,6,-1), at(2.2f,6,-1), 2, 0.22f, yellow);
    for (float x : {0.f,1.f,2.f})
        m.Beam(at(x,3.5f,-1.94f), at(x,6,-1.94f), 0.14f, 0.14f, yellow);
    m.Beam(at(1,3,0.6f), at(4,10,0.6f), 1.1f, 1.3f, yellow);
    m.Beam(at(4,10,0.6f), at(8,11,0.6f), 1, 1.3f, yellow);
    m.Beam(at(8,12,0.6f), at(10,4,0.6f), 0.9f, 0.8f, yellow);
    m.Beam(at(2,3,0), at(5,9.5f,0), 0.35f, 0.35f, iron);
    m.Beam(at(3,10.6f,0), at(8,11.8f,0), 0.24f, 0.24f, zinc);
    m.Beam(at(10,4,0.6f), at(10,2,0.6f), 2.6f, 1.1f, iron);
    m.Beam(at(10,2,0.6f), at(8,1.7f,0.6f), 2.6f, 0.5f, iron);
    for (int i = 0; i < 5; ++i)
        m.Beam(at(8,1.7f,0.5f*i-0.4f), at(7.5f,1.6f,0.5f*i-0.4f), 0.21f, 0.32f, yellow);
}

// Twin aggregate bins. Each has a conical outlet over a gantry and
// a dust cap joined to the overhead transfer pipe.
void Silos(ArenaMesh m, float a)
{
    const P side{std::cos(a),0,-std::sin(a)}, base = Rim(a,78,rise);
    for (float x : {-3.f,3.f})
    {
        const P centre = base + side*x;
        const float h = x < 0 ? 18.f : 22.f;
        for (int j = 0; j < 16; ++j)
        {
            const auto band = [&](float lower, float r, float upper, float s, ArenaSurface paint) {
                const float p = turn*(j%16)/16, q = turn*((j+1)%16)/16;
                m.Quad(centre+Rim(q,r,lower), centre+Rim(q,s,upper),
                       centre+Rim(p,s,upper), centre+Rim(p,r,lower), paint);
            };
            band(3,0.45f,6,2.4f,iron);
            band(6,2.4f,h-4,2.4f,zinc);
            band(h-4,2.4f,h-1,2.4f,x < 0 ? blue : oxide);
            band(h-1,2.4f,h,2.4f,white);
            band(h,2.4f,h+1,0.32f,iron);
            if (!(j%4))
            {
                const P foot = centre + Rim(turn*j/16,2,0);
                m.Beam(foot,foot+up*6,0.38f,0.38f,iron);
            }
        }
        m.Beam(centre+up*h,centre+up*25,0.65f,0.65f,zinc);
    }
    m.Beam(base+up*25+side*(-3),base+up*25+side*3,0.65f,0.65f,zinc);
}

void Rail(ArenaMesh m)
{
    for (int j = 0; j < panels; ++j)
    {
        const auto at = [&](int offset, float y) { return Rim(Angle(j+offset),74.45f,rise+y); };
        m.Beam(at(0,1.6f),at(1,1.6f),0.38f,0.18f,j%8 < 4 ? white : oxide);
        m.Beam(at(0,3.4f),at(1,3.4f),0.09f,0.09f,iron);
        m.Beam(at(0,2.45f),at(1,2.45f),0.065f,0.065f,zinc);
        if (!(j%2)) m.Beam(at(0,1.6f),at(0,3.5f),0.13f,0.13f,dark);
        if (j%16 < 4)
        {
            const auto team = (j/16)%2 ? blue : oxide;
            m.Quad(at(0,1.8f),at(0,3.3f),at(1,3.3f),at(1,1.8f),team);
            const auto stripe = [&](float t, float y) {
                return at(0,y)*(1-t)+at(1,y)*t + Rim(Angle(j),-0.08f,0);
            };
            m.Quad(stripe(0.17f,1.88f),stripe(0.57f,2.55f),stripe(0.87f,2.55f),stripe(0.47f,1.88f),white);
            m.Quad(stripe(0.57f,2.55f),stripe(0.17f,3.22f),stripe(0.47f,3.22f),stripe(0.87f,2.55f),white);
        }
        if (j%16 == 4)
        {
            m.Beam(at(0,1.6f),at(0,8),0.14f,0.14f,zinc);
            m.Quad(at(0,6),at(0,8),at(1,7.8f),at(1,6.1f), j%32==4 ? yellow : blue);
        }
    }
}
}

float BowlHeight(float distance)
{
    const float t = Progress(distance);
    return rise*t*t*(3-2*t);
}

Stadium BuildBowl(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, std::vector<uint8_t>* atlas)
{
    ArenaMesh mesh{vertices, indices};
    Stadium arena;
    const auto materials = Materials(atlas);
    arena.collision = Floor(mesh, materials.road);
    Cut(mesh, materials.cliff);
    Rail(mesh);
    for (int j = 0; j < 3; ++j) Crusher(mesh, turn*float(j)/3, materials.conveyor);
    for (int j : {23, 100, 146}) Shovel(mesh, Angle(j));
    for (int j : {44, 113}) Silos(mesh, Angle(j));
    for (int j = 0; j < 18; ++j)
    {
        const float a = turn*(float(j)+0.4f)/18;
        const P base = Rim(a, 75.25f, rise), side{std::cos(a), 0, -std::sin(a)};
        mesh.Beam(base, base+up*13, 0.26f, 0.26f, dark);
        mesh.Beam(base+up*13+side, base+up*13+side*(-1), 0.6f, 0.52f, lens);
        CarLamp lamp{};
        lamp.kind = LampKind::Fixture;
        lamp.car = 1000u + uint32_t(j);
        lamp.pos = Rim(a, 74.85f, rise+12.8f);
        const float target = j%2 ? 51.0f : 19.0f;
        const float dy = lamp.pos.y - BowlHeight(target), reach = 74.85f-target;
        lamp.reach = std::hypot(dy, reach);
        lamp.dir = Rim(a, -reach/lamp.reach, -dy/lamp.reach);
        lamp.range = lamp.reach*1.9f;
        lamp.tint = j%2 ? P{1, 0.80f, 0.58f} : P{0.87f, 0.96f, 1.0f};
        lamp.cone = j%2 ? 55.0f : 34.0f;
        lamp.on = 2.2f;
        lamp.size = 0.47f;
        arena.lamps.push_back(lamp);
    }
    arena.mesh = {arena.collision.indexStart, uint32_t(indices.size())-arena.collision.indexStart};
    return arena;
}
}
