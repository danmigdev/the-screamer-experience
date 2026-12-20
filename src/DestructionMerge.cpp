#include "DestructionMerge.h"

#include <algorithm>
#include <cmath>

namespace destruction
{
namespace
{
using namespace circuit;
constexpr float radius = 46, width = 10, fork = 77, west = -183, east = 151;
constexpr ArenaSurface yellow{Paint(231, 173, 42)}, aqua{Paint(21, 166, 159)}, concrete{Paint(149, 151, 145)};
Section Out(float x, float z = radius) { return {{x, z}, {0, -1}, width}; }
Section Back(float x) { return {{x, -radius}, {0, 1}, width}; }

// Fan the two guide lines out across one uninterrupted apron. There is
// no collision wall between the lines until they are a road width apart.
void Apron(Circuit& course, bool entering)
{
    auto& leg = course.legs.emplace_back();
    for (int j = 0; j <= 8; ++j)
    {
        const float u = float(entering ? j : 8-j) / 8;
        const float x = (entering ? -1 : 1) * (115 - (115 - fork) * u);
        const float offset = width * u * u * (3 - 2*u);
        leg.line.push_back(Out(x, radius + offset));
        leg.alternate.push_back(Out(x, radius - offset));
    }
}

void Fork(Circuit& course)
{
    Apron(course, true);
    for (int g = 0; g < 4; ++g)
    {
        auto& leg = course.legs.emplace_back();
        for (int j = 0; j <= 8; ++j)
        {
            const float t = float(8*g+j) / 32;
            const float x = fork * (2*t - 1);
            // The outside road takes one sweeping arc. Two smaller lobes
            // on the inside trade a shorter line for tighter steering.
            const float sweep = std::sin(DirectX::XM_PI*t), tight = std::sin(DirectX::XM_2PI*t);
            leg.line.push_back(Out(x, radius + width + 23*sweep*sweep));
            leg.alternate.push_back(Out(x, radius - width - 10*tight*tight));
        }
    }
    Apron(course, false);
}

void Turn(Circuit& course, bool rightEnd)
{
    const float x = rightEnd ? east : west;
    for (int g = 0; g < 6; ++g)
    {
        const auto start = course.legs.back().line.back();
        auto& line = course.legs.emplace_back().line;
        line.push_back(start);
        for (int j = 1; j <= 6; ++j)
        {
            const float t = float(6*g+j) * (DirectX::XM_PI/36) + (rightEnd ? 0 : DirectX::XM_PI);
            const V radial{std::sin(t), std::cos(t)};
            line.push_back({V{x,0} + radial*radius, radial * -1, width});
        }
    }
    course.legs.back().line.back() = rightEnd ? Back(x) : Out(x);
}

void Strips(const Circuit& course, std::vector<Strip>& strips)
{
    for (const auto& leg : course.legs)
    {
        const auto& a = leg.line;
        const auto& b = leg.alternate;
        const bool shared = !b.empty() && (a.front().centre.y == b.front().centre.y ||
                                            a.back().centre.y == b.back().centre.y);
        const auto apron = [](Section section) {
            section.halfWidth += section.centre.y - radius;
            section.centre.y = radius;
            return section;
        };
        for (size_t j = 1; j < a.size(); ++j)
        {
            if (shared) strips.push_back({apron(a[j-1]), apron(a[j]), cream});
            else strips.push_back({a[j-1], a[j], yellow});
        }
        if (!shared)
            for (size_t j = 1; j < b.size(); ++j) strips.push_back({b[j-1], b[j], aqua});
    }
}

// A row of overspill gates above the outside bend. The native water
// material reads the drop, depth and scale from each vertex. The sheet
// has a small private atlas strip and a coloured fallback without it.
void Spillway(ArenaMesh mesh, std::vector<uint8_t>* atlas)
{
    ArenaSurface water{Paint(120, 171, 183)};
    if (atlas && atlas->size() % 1024 == 0 && atlas->size()/1024 < 16384)
    {
        water = {0, kPatternWaterfall, uint32_t(atlas->size()/4), 255};
        for (uint32_t j = 0; j < 256; ++j)
        {
            const uint8_t c = uint8_t(154 + ((j * 73) % 40));
            atlas->insert(atlas->end(), {uint8_t(c-35), c, uint8_t(c+15), 128});
        }
    }
    const P left{-76, 0, 109}, right{76, 0, 109};
    mesh.Beam({left.x, 11, left.z}, {right.x, 11, right.z}, 9, 22, concrete);
    mesh.Beam({-79, 24, 107}, {79, 24, 107}, 6, 3.5f, dark);
    mesh.Beam({-79, 24, 104}, {79, 24, 104}, 0.3f, 0.68f, yellow);
    for (int i = 0; i < 10; ++i)
    {
        const float mid = -67.5f + 15*i;
        for (float side : {-1.0f, 1.0f})
        {
            const float x = mid + side * 6.5f;
            mesh.Beam({x, 0, 98}, {x, 23, 105}, 1.6f, 4, concrete);
            mesh.Beam({x, 20, 103}, {x, 29, 103}, 1.7f, 1.7f, steel);
            mesh.Beam({x, 25, 102}, {x, 28, 102}, 0.42f, 0.42f, amber);
        }
        mesh.Beam({mid-7, 29, 103}, {mid+7, 29, 103}, 1.8f, 1.45f, steel);
        mesh.Beam({mid-5, 23, 103}, {mid+5, 23, 103}, 0.45f, 0.5f, lamp);
        if (i%3 != 1)
        {
            mesh.Quad({mid-5.8f,0,96}, {mid-5.8f,20,103}, {mid+5.8f,20,103}, {mid+5.8f,0,96}, water);
            if (water.pattern == kPatternWaterfall)
                for (size_t k = mesh.vertices.size()-4; k < mesh.vertices.size(); ++k)
                {
                    auto& v = mesh.vertices[k];
                    const uint32_t depth = v.pos.y == 0 ? 64 : 0;
                    v.color = depth | (64u<<8) | (23u<<16) | ((0x80u + unsigned(i))<<24);
                }
        }
        else
        {
            for (int k = 0; k < 10; ++k)
                mesh.Beam({mid-6, 1.0f+2*k, 103}, {mid+6, 1.0f+2*k, 103}, 1, 1.8f, aqua);
        }
    }
    mesh.Quad({-76,0,91}, {-76,0,105}, {76,0,105}, {76,0,91}, {Paint(40, 84, 98)});
}

void PowerLines(ArenaMesh mesh)
{
    // Narrow lattice towers alongside the return straight, clear of the merge.
    for (int j = 0; j <= 6; ++j)
    {
        const float x = -144 + float(j)*48;
        for (float side : {-1.0f, 1.0f})
        {
            mesh.Beam({x+side*5, 0, -8}, {x+side, 33, -8}, 0.6f, 0.65f, steel);
            for (int k = 0; k < 6; ++k)
                mesh.Beam({x+side*(5-0.64f*k), 5.3f*k, -8}, {x-side*(4.36f-0.64f*k), 5.3f*(k+1), -8},
                          0.25f, 0.27f, dark);
        }
        for (int arm = 0; arm < 3; ++arm)
        {
            const float y = 23.0f + 5*arm, spread = 8.0f - arm;
            mesh.Beam({x,y,-8-spread}, {x,y,-8+spread}, 0.72f, 0.62f, steel);
            if (j == 6) continue;
            for (float side : {-1.0f, 1.0f})
            {
                const auto p = [&](float t) { return P{x+48*t, y-10*t*(1-t), -8+side*spread}; };
                for (int k = 0; k < 6; ++k) mesh.Beam(p(float(k)/6), p(float(k+1)/6), 0.09f, 0.09f, dark);
            }
        }
        mesh.Beam({x-1.6f, 34, -8}, {x+1.6f, 34, -8}, 0.38f, 0.66f, amber);
    }
}

float Grain(int i, int j)
{
    uint32_t n = uint32_t(i)*0xc2b2ae35u + uint32_t(j)*0x9e3779b9u + 139;
    n = (n ^ (n >> 16))*0x7feb352du;
    n = (n ^ (n >> 15))*0x846ca68bu;
    return float(n >> 16)/32768.f - 1;
}

float Field(float x, float z)
{
    const int i = int(std::floor(x)), j = int(std::floor(z));
    const auto fade = [](float t) { return t*t*(3-2*t); };
    const float u = fade(x-i), v = fade(z-j);
    const auto row = [&](int k) { return Grain(i,k)*(1-u) + Grain(i+1,k)*u; };
    return row(j)*(1-v) + row(j+1)*v;
}

// A single strip of coarse mineral grain. Vary soil and vegetation over
// much larger distances with vertex colour, including the atlas-free case.
ArenaSurface Rock(std::vector<uint8_t>* atlas)
{
    if (!atlas || atlas->size()%1024 || atlas->size()/1024 + 256 > 16384) return concrete;
    const auto base = uint32_t(atlas->size()/4);
    atlas->reserve(atlas->size()+256*1024);
    for (int j = 0; j < 256; ++j)
        for (int i = 0; i < 256; ++i)
        {
            const float fine = Field(i/4.f,j/4.f), soil = Field(i/16.f,j/13.f);
            const float warp = Field(i/57.f,j/38.f);
            const float seam = Field(i/42.f+.25f*soil,j/11.f+.12f*fine+warp*.9f);
            const float split = std::max(0.f, 1-std::abs(seam)*8);
            const int v = 197 + int(19*Grain(i,j) + 15*fine + 15*soil + 8*warp - 31*split);
            atlas->insert(atlas->end(), {uint8_t(v+5*soil),uint8_t(v),uint8_t(v-7*soil),255});
        }
    return {0xffffffffu, kPatternAtlas | 0x4000u, base, 255u | (255u<<16)};
}

float Contour(float x, float z)
{
    // Round the corners of the level apron and warp the contour lines.
    // Small-scale grain colours the rock instead of breaking its skyline.
    const float dx = std::max({0.f,-256-x,x-232}), dz = std::max({0.f,-96-z,z-120});
    const float d = std::hypot(dx,dz);
    if (d == 0) return 0;
    const float u = x+17*Field(x/84,z/67), v = z+15*Field(x/93+8,z/76);
    const float massif = Field(u/91,v/74), spur = Field(u/46+9,v/45);
    const float fold = Field(u/23, v/21+7);
    float h = d*d/(d+13)*(0.47f+0.14f*massif) + std::min(1.f,d/60)*(12*spur+3.1f*fold);
    // Seat the intake and the inclined conduits in a shallow cut.
    if (z < -96)
    {
        const float side = std::clamp((61-std::abs(x+40))/25,0.f,1.f);
        const float end = std::clamp((z+218)/28,0.f,1.f);
        h -= side*end*std::max(0.f,h-(3.f+dz*.26f));
    }
    return std::max(0.f,h);
}

uint32_t Ground(P p, P normal)
{
    // Exposed strata follow elevation. Moss and turf gather on ledges
    // and in the depressions between ribs of bare rock.
    const float soil = Field(p.x/14,p.z/16), ridge = Field(p.x/47,p.z/39);
    const float ballast = std::max(0.f,1-std::abs(p.z+8)/12);
    const float layer = std::sin(.46f*p.y+.055f*p.x+.042f*p.z+1.6f*ridge);
    const float bare = std::clamp((.97f-normal.y)*3.1f + p.y/74 + .44f*soil + .12f*layer + .64f*ballast,0.f,1.f);
    const int light = int(23*ridge+18*soil+12*layer*bare);
    return Paint(84+light+int(97*bare),118+light+int(54*bare),66+light+int(91*bare));
}

void Tree(ArenaMesh mesh, P base, float height, float turn, bool broad)
{
    const auto trunk = [&](float t) { return P{base.x,base.y+t*height,base.z}; };
    mesh.Beam(trunk(-.2f),trunk(.64f),.28f,.28f,{Paint(67,50,37)});
    // Asymmetric whorls on the higher slopes. Rounder mixed crowns at
    // lower elevations break the silhouette of the evergreen stands.
    for (int k = 0; k < (broad ? 2 : 3); ++k)
    {
        const float phase = turn+1.85f*k;
        const float lean = height*(broad ? .12f : .03f);
        const float spread = broad ? .264f : .217f-.045f*k;
        const float y = broad ? .58f+.14f*k : .33f+.19f*k;
        const auto ring = [&](int j, float h, float scale) {
            const float a = phase+(j%7)*(DirectX::XM_2PI/7);
            const float r = spread*height*scale*(1+.21f*std::cos(3*a+turn));
            const float edge = .061f*std::sin(2*a+phase)*scale;
            return P{base.x+lean*std::sin(phase)+r*std::sin(a),base.y+height*(y+h+edge),
                     base.z+lean*std::cos(phase)+r*std::cos(a)};
        };
        for (int j = 0; j < 7; ++j)
        {
            const int c = 8*k+int(13*std::cos(phase+j));
            const float top = broad ? .26f : .37f;
            const P left = ring(j,0,1), right = ring(j+1,0,1);
            mesh.Quad(ring(j,-.16f,.19f),ring(j+1,-.16f,.19f),right,left,{Paint(32+c,56+c,42+c)});
            mesh.Quad(left,right,ring(j+1,top,.09f),ring(j,top,.09f),
                      {broad ? Paint(83+c,104+c,44+c) : Paint(40+c,79+c,54+c)});
        }
    }
}

void Valley(ArenaMesh mesh, ArenaSurface rock)
{
    using namespace DirectX;
    // Share vertices along both edges of every cell. Central differences
    // give both triangles the same slope normal even along the diagonals.
    constexpr int westEdge = -102, eastEdge = 96, south = -60, north = 66;
    constexpr int stride = north-south+1;
    const uint32_t start = uint32_t(mesh.vertices.size());
    const auto uv = [](int i) { return float(std::abs((i&7)-4))*64; };
    for (int i = westEdge; i <= eastEdge; ++i)
        for (int j = south; j <= north; ++j)
        {
            const float x = 4.f*i, z = 4.f*j;
            const P p{x,Contour(x,z)-.045f,z};
            P normal;
            XMStoreFloat3(&normal,XMVector3Normalize(XMVectorSet(
                Contour(x-4,z)-Contour(x+4,z),8,Contour(x,z-4)-Contour(x,z+4),0)));
            mesh.vertices.push_back({p,normal,{uv(i),uv(j)},Ground(p,normal),rock.pattern,rock.texBase,rock.texSize});
        }
    for (int i = westEdge; i < eastEdge; ++i)
        for (int j = south; j < north; ++j)
        {
            const uint32_t a = start + (i-westEdge)*stride + (j-south), b = a+1, c = b+stride, d = c-1;
            mesh.indices.insert(mesh.indices.end(),{a,b,c,a,c,d});
            const P p = mesh.vertices[a].pos;
            if (p.y <= 0 || p.y > 38 || (p.x > -81 && p.x < 4 && p.z < 0)) continue;
            const float group = Field(p.x/29+3,p.z/31);
            if (group < -.15f || Grain(j,i+24) < .88f-.29f*group) continue;
            // Jitter along the actual diagonal so the roots follow the mesh.
            const P q = mesh.vertices[c].pos;
            const float t = .5f+.45f*Grain(i+19,j);
            const P root{p.x+t*(q.x-p.x),p.y+t*(q.y-p.y),p.z+t*(q.z-p.z)};
            const bool broad = root.y < 18 && Grain(j+81,i) > 0;
            Tree(mesh,root,9+4*Grain(j+13,i),3*Grain(i,j),broad);
        }
}

// Steel tubes in a vertical plane. The ends enter the hillside and
// machinery, or meet the end plates on the surge tower.
void Tube(ArenaMesh mesh, P a, P b, float r, ArenaSurface paint)
{
    const float dy = b.y-a.y, dz = b.z-a.z, length = std::hypot(dy,dz);
    const auto edge = [&](P point, int j) {
        const float t = (j%16)*DirectX::XM_2PI/16, h = r*std::sin(t)/length;
        return P{point.x+r*std::cos(t), point.y-dz*h, point.z+dy*h};
    };
    for (int j = 0; j < 16; ++j)
        mesh.Quad(edge(a,j), edge(b,j), edge(b,j+1), edge(a,j+1), paint);
}

void Powerhouse(ArenaMesh m)
{
    constexpr ArenaSurface oxide{Paint(159,72,43)}, glass{Paint(57,95,108)}, zinc{Paint(172,181,183)};
    // Clerestory and service doors facing the return straight.
    m.Beam({-78,7,-78}, {6,7,-78}, 22, 14.4f, concrete);
    m.Beam({-79,14.4f,-78}, {7,14.4f,-78}, 24, 0.85f, oxide);
    m.Beam({-77,11,-66.8f}, {5,11,-66.8f}, 0.5f, 3.8f, glass);
    for (int j = 0; j < 12; ++j)
    {
        const float x = 7.f*j - 74.5f;
        m.Beam({x-3,0,-66.7f}, {x-3,14,-66.7f}, 0.8f, 0.82f, steel);
        m.Beam({x,9,-66.4f}, {x,13,-66.4f}, 0.2f, 0.24f, zinc);
        if (j%3 != 1) continue;
        m.Beam({x,0,-66.7f}, {x,7,-66.7f}, 1, 4.6f, dark);
        m.Beam({x-2.5f,7.3f,-66}, {x+2.5f,7.3f,-66}, 0.6f, 0.35f, lamp);
        m.Beam({x,15,-82}, {x,15,-74}, 4.3f, 1.8f, zinc);
    }
    // Pressure pipes enter the hall behind the roof line and terminate
    // in the hillside intake gallery just above the local ridgeline.
    m.Beam({-72,19,-184}, {-8,19,-184}, 12, 38, concrete);
    m.Beam({-73,38,-184}, {-7,38,-184}, 14, 1, oxide);
    for (int i : {-8,-6,-4,-2})
    {
        const auto at = [i](float t) { return P{8.f*i, 6 + 28*t, -83 - 101*t}; };
        Tube(m, at(0), at(1), 2.45f, zinc);
        for (int j = 1; j < 8; ++j)
        {
            const float t = j/8.f;
            Tube(m, at(t-0.004f), at(t+0.004f), 2.7f, steel);
            const P seat = at(t);
            m.Beam({seat.x,-0.5f,seat.z}, {seat.x,seat.y-1.6f,seat.z}, 2, 5.6f, concrete);
        }
    }
    // A tall surge tank identifies the far braking zone in either light.
    const auto tank = [](float y) { return P{219,y,19}; };
    m.Beam(tank(-0.2f), tank(3), 15, 15, concrete);
    Tube(m, tank(2), tank(25), 5.6f, zinc);
    Tube(m, tank(19), tank(23), 5.7f, oxide);
    for (float y : {5.f,12.f,18.f,24.f}) Tube(m, tank(y), tank(y+0.45f), 5.9f, steel);
    m.Beam(tank(24.9f), tank(25.6f), 13, 13, dark);
    m.Beam(tank(25.5f), tank(29), 4, 5, oxide);
    m.Beam(tank(29), tank(30), 0.8f, 0.8f, amber);
}
} // namespace

Circuit BuildMerge(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, std::vector<uint8_t>* atlas)
{
    using namespace circuit;
    Circuit course;
    course.radius = 245;
    auto& start = course.legs.emplace_back().line;
    for (int i = 0; i <= 5; ++i) start.push_back(Out(-137.0f + 4.4f*i));
    Fork(course);
    Straight(course, Out(east));
    Turn(course, true);
    for (int i = 1; i <= 8; ++i) Straight(course, Back(east + (west-east) * (float(i)/8)));
    Turn(course, false);
    Straight(course, Out(-137));

    ArenaMesh mesh{vertices, indices};
    std::vector<Strip> strips;
    Strips(course, strips);
    Pave(course, mesh, strips, atlas);
    Portal(mesh, Out(-115), dark, false);
    Portal(mesh, Out(116), aqua, false);
    for (float x : {-88.f, -77.f, 77.f, 88.f})
    {
        Arrow(mesh, Out(x, radius+10), yellow);
        Arrow(mesh, Out(x, radius-10), aqua);
    }
    Spillway(mesh, atlas);
    PowerLines(mesh);
    Valley(mesh, Rock(atlas));
    Powerhouse(mesh);
    const auto first = course.venue.collision.indexStart;
    course.venue.mesh = {first, uint32_t(indices.size()) - first};
    return course;
}
} // namespace destruction
