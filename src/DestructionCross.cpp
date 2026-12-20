#include "DestructionCross.h"

#include <algorithm>
#include <cmath>

namespace destruction
{
namespace
{
using namespace circuit;
constexpr float bend = 56, width = 10;
constexpr ArenaSurface red{Paint(224, 71, 37)}, blue{Paint(21, 143, 189)};
Section East(float x) { return {{x, 0}, {0, -1}, width}; }
Section North(float z) { return {{0, z}, {1, 0}, width}; }

// Two opposite three-quarter turns are joined by perpendicular straights.
// The two passes over the square share a single physical road surface.
void Loop(Circuit& course, bool east)
{
    Straight(course, east ? East(bend) : North(bend));
    for (int gate = 0; gate < 9; ++gate)
    {
        const auto start = course.legs.back().line.back();
        auto& line = course.legs.emplace_back().line;
        line.push_back(start);
        for (int j = 1; j <= 6; ++j)
        {
            const float a = float(gate * 6 + j) * (DirectX::XM_PI / 36);
            const float x = std::sin(a), z = std::cos(a);
            if (east) line.push_back({{bend*(1+x), bend*(z-1)}, {-x, -z}, width});
            else line.push_back({{bend*(z-1), bend*(1+x)}, {z, x}, width});
        }
    }
    course.legs.back().line.back() = east ? North(-bend) : East(-bend);
    Straight(course, east ? North(-18) : East(-16));
}

void Intersection(Circuit& course, bool east)
{
    auto& line = course.legs.emplace_back().line;
    for (float distance : {east ? -16.0f : -18.0f, -width, -5.0f, 0.0f, 5.0f, width, 14.0f, 18.0f})
        line.push_back(east ? East(distance) : North(distance));
}

// Decoration has its own stable sequence, separate from the event seed.
uint32_t Mix(uint32_t n)
{
    n ^= n >> 16;
    n *= 0x7feb352du;
    n ^= n >> 15;
    n *= 0x846ca68bu;
    return n ^ (n >> 16);
}

ArenaSurface Grass(std::vector<uint8_t>* atlas)
{
    if (!atlas || atlas->size()%1024 || atlas->size()/1024 + 256 > 16384) return {Paint(85,109,66)};
    const uint32_t base = uint32_t(atlas->size()/4);
    for (int j = 0; j < 256; ++j)
        for (int i = 0; i < 256; ++i)
        {
            const auto grain = Mix(j*256+i);
            const auto tuft = Mix((j/5)*64+(i+j%5)/4);
            const float edge = std::sin(i*(DirectX::XM_2PI/256)) * std::cos(j*(DirectX::XM_2PI/128));
            const auto c = uint8_t(152 + grain%53 + tuft%29 + int(13*edge));
            atlas->insert(atlas->end(), {c,c,c,255});
        }
    return {0xffffffffu, kPatternAtlas | 0x4000u, base, 255u | (255u<<16)};
}

void Park(ArenaMesh mesh, ArenaSurface grass)
{
    // The entire track and trackside structures sit in the level centre.
    // A long shallow embankment carries the trees up to the industrial belt.
    const auto sample = [](int i, int j) {
        const float x = 12.f*i, z = 12.f*j;
        const float bank = std::clamp((std::hypot(x,z)-143)/42, 0.f, 1.f);
        const float soil = std::sin(x*.088f) * std::cos(z*.051f);
        const float ridge = 6 + 4*std::sin(x*.028f+z*.04f) + 1.5f*soil;
        return P{x,bank*ridge-.045f,z};
    };
    for (int i = -22; i < 22; ++i)
        for (int j = -22; j < 22; ++j)
        {
            mesh.Quad(sample(i,j), sample(i,j+1), sample(i+1,j+1), sample(i+1,j), grass);
            if (grass.pattern == kPatternFlat) continue;
            for (size_t v = mesh.vertices.size()-4; v < mesh.vertices.size(); ++v)
            {
                auto& p = mesh.vertices[v];
                const int tint = int(20*std::sin(.083f*p.pos.x)*std::cos(.12f*p.pos.z) + 11*std::sin(.175f*p.pos.z));
                p.color = Paint(123+tint,151+tint,88+tint/2);
            }
        }
}

// Two sprays of leaves drawn into separate halves of one atlas strip.
// Layer the highlights last, retaining holes between the outer twigs.
ArenaSurface Leaves(std::vector<uint8_t>* atlas)
{
    if (!atlas || atlas->size()%1024 || atlas->size()/1024 + 128 > 16384) return dark;
    const uint32_t base = uint32_t(atlas->size()/4);
    atlas->resize(atlas->size()+128*1024);
    for (int variant = 0; variant < 2; ++variant)
        for (int j = 0; j < 42; ++j)
        {
            const auto key = Mix(variant*131+j);
            const float a = j*2.39f, reach = 9+float(key%350)*.1f;
            const float x = 64 + reach*std::cos(a), y = 64 + reach*std::sin(a);
            for (int leaf = 0; leaf < 54; ++leaf)
            {
                const auto n = Mix(key+leaf);
                const float f = float(n%630)*.01f, size = 1+float((n>>10)%15);
                const float u = std::sin(f), v = std::cos(f);
                const int cx = int(x+u*size), cy = int(y+v*size);
                for (int dx = -4; dx <= 4; ++dx)
                    for (int dy = -4; dy <= 4; ++dy)
                    {
                        const float l = u*dx+v*dy, w = v*dx-u*dy;
                        if (l*l+4*w*w > 13 || cx+dx < 0 || cx+dx >= 128 || cy+dy < 0 || cy+dy >= 128) continue;
                        const auto i = size_t(base+(cy+dy)*256+variant*128+cx+dx)*4;
                        const auto c = uint8_t(107+(n>>26)+(127-cy)/3+int(13*l/4)+j/2);
                        (*atlas)[i] = c;
                        (*atlas)[i+1] = uint8_t(c+9);
                        (*atlas)[i+2] = uint8_t(c-12);
                        (*atlas)[i+3] = 255;
                    }
            }
        }
    return {0xffffffffu,kPatternAtlasAlpha | 0x4000u,base,127u | (127u<<16)};
}

void Tree(ArenaMesh mesh, P base, float height, uint32_t seed, ArenaSurface leaves)
{
    constexpr ArenaSurface bark{Paint(74,54,39)};
    const float phase = (seed%628)*.01f;
    const V drift{.05f*height*std::sin(phase),.05f*height*std::cos(phase)};
    const auto trunk = [&](float t) { return P{base.x+t*drift.x,base.y+height*t,base.z+t*drift.y}; };
    mesh.Beam(trunk(-.2f),trunk(.37f),.44f,.38f,bark);
    mesh.Beam(trunk(.36f),trunk(.78f),.25f,.22f,bark);
    const float spread = seed%3 ? .24f : .155f;
    const int warm = seed%5 ? 0 : 35;
    for (int k = 0; k < 8; ++k)
    {
        const auto n = Mix(seed+k);
        const float a = phase+k*2.41f, start = .26f+k*.055f;
        const float reach = height*spread*(1.04f-.105f*k);
        const P root = trunk(start);
        const P tip{root.x+reach*std::sin(a),root.y+height*(.18f+.001f*(n%72)),root.z+reach*std::cos(a)};
        mesh.Beam(root,tip,.126f,.113f,bark);
        for (int j = 0; j < 4; ++j)
        {
            const float angle = a+j*2.16f;
            const V axis{std::sin(angle),std::cos(angle)}, along{axis.y,-axis.x};
            const float radius = height*(.176f+.001f*((n>>8)%38));
            const float tilt = (j-1.5f)*.49f;
            const auto corner = [&](float x,float y) {
                const V d = along*(x*radius) + axis*(radius*(y*tilt+.31f));
                return P{tip.x+d.x,tip.y+radius*(.29f+y*(1-tilt*tilt*.5f)),tip.z+d.y};
            };
            const int light = 4*k+int(Mix(n+j)%23);
            auto spray = leaves;
            spray.color = Paint(56+warm+light,102+light,56+light/2);
            if (spray.pattern != kPatternFlat && (n+j)%2) spray.texBase += 128;
            mesh.Quad(corner(-1,-1),corner(-.85f,1),corner(.85f,1),corner(1,-1),spray);
        }
    }
}

void Grove(ArenaMesh mesh, const Circuit& course, ArenaSurface leaves)
{
    for (int i = -12; i <= 12; ++i)
        for (int j = -12; j <= 12; ++j)
        {
            const auto h = Mix((i+12)*25+j+13);
            const float x = i*12.f + (h%87)*.1f, z = j*12.f + ((h>>8)%87)*.1f;
            if (h%3 == 0 || std::hypot(x,z) > 154 || std::hypot(x,z) < 33) continue;
            if (std::hypot(x-bend,z+bend) < 35 || std::hypot(x+bend,z-bend) < 24) continue;
            if ((std::abs(std::abs(x)-41)<25 && std::abs(std::abs(z)-20)<13) ||
                (std::abs(std::abs(x)-132)<12 && std::abs(std::abs(z)-56)<24)) continue;
            bool trackside = false;
            for (const auto& leg : course.legs)
                for (const auto& s : leg.line)
                    if (std::hypot(x-s.centre.x,z-s.centre.y) < s.halfWidth+8) trackside = true;
            if (!trackside) Tree(mesh,{x,0,z},8.f+((h>>16)%86)*.1f,h,leaves);
        }
}

void Skyline(ArenaMesh mesh)
{
    constexpr ArenaSurface slate[] = {{Paint(152,74,47)}, {Paint(203,176,129)}, {Paint(105,75,68)},
                                      {Paint(136,147,141)}, {Paint(47,93,110)}, {Paint(53,67,81)}};
    constexpr ArenaSurface warm{Paint(231,175,97),kPatternPack,UINT32_MAX,6};
    constexpr ArenaSurface cool{Paint(114,171,192),kPatternPack,UINT32_MAX,6};
    // Broad brick workshops and loading bays in the foreground, with
    // glazed towers and stepped office roofs in two clusters behind.
    for (int i = 0; i < 76; ++i)
    {
        const uint32_t seed = Mix(350+i);
        const bool frontRow = i < 31;
        const float angle = frontRow ? i*(DirectX::XM_2PI/31) : (i-31.45f)*(DirectX::XM_2PI/45);
        const float radius = frontRow ? 164+float(seed%16) : 203+float(seed%38);
        const V out{std::sin(angle),std::cos(angle)};
        const float turn = angle+.035f*(int((seed>>5)%9)-4);
        const float span = (frontRow ? 9.f : 5.2f)+float((seed>>8)%50)*.1f;
        const Section front{out*radius,{std::cos(turn),-std::sin(turn)},span};
        const int cluster = int(10*std::pow(std::cos(angle+.2f),4.f));
        const int floors = frontRow ? 3+int((seed>>16)%4) : 6+int((seed>>16)%9)+cluster;
        const float roof = 3.25f*floors;
        const bool glass = !frontRow && (i%3 != 1);
        const auto face = slate[glass ? 4+seed%2 : seed%4];
        mesh.Beam(At(front,-span,roof*.5f,6), At(front,span,roof*.5f,6), 12, roof, face);
        mesh.Beam(At(front,-span,roof,6), At(front,span,roof,6), 12.6f, .52f, dark);
        if (frontRow)
        {
            const auto trim = i%2 ? red : cream;
            mesh.Beam(At(front,-span,roof-1,-.54f),At(front,span,roof-1,-.54f),1.2f,.66f,trim);
            for (float x : {-.96f,-.5f,0.f,.5f,.96f})
                mesh.Beam(At(front,x*span,0,-.28f),At(front,x*span,roof-.7f,-.28f),.51f,.74f,steel);
            if (i%4 == 0)
                for (float x : {-.74f,-.37f})
                {
                    mesh.Beam(At(front,x*span,roof,6),At(front,x*span,roof+11,6),1.7f,1.7f,red);
                    mesh.Beam(At(front,x*span,roof+8,6),At(front,x*span,roof+10,6),1.76f,1.76f,cream);
                }
        }
        else
        {
            const float top = float((seed>>9)%8)+1;
            mesh.Beam(At(front,-span*.71f,roof+top*.5f,6), At(front,span*.82f,roof+top*.5f,6), 9, top, face);
            mesh.Beam(At(front,-span*.35f,roof+top+1,6),At(front,span*.43f,roof+top+1,6),6,2,steel);
            if (glass)
                for (float x : {-1.f,-.87f,.87f,1.f})
                    mesh.Beam(At(front,x*span,0,0),At(front,x*span,roof,0),.38f,.63f,cream);
            else
                mesh.Beam(At(front,span*.67f,0,-1),At(front,span*.67f,roof+1,-1),2.65f,3,steel);
        }
        if (!frontRow && i%3 == 0)
        {
            mesh.Beam(At(front,0,roof,6), At(front,0,roof+15,6), .4f, .4f, steel);
            mesh.Beam(At(front,0,roof+15,6), At(front,0,roof+16,6), .7f, .7f, amber);
        }
        const int bays = frontRow ? 4 : glass ? 6 : 3;
        for (int row = 1; row < floors; ++row)
        {
            if (!frontRow && !glass && row%3 == 0)
                mesh.Beam(At(front,-span,row*3.25f,-.32f),At(front,span,row*3.25f,-.32f),1.8f,.42f,cream);
            for (int col = 0; col < bays; ++col)
            {
                const auto n = Mix(seed+row*7+col);
                const float gap = glass ? .075f : .45f;
                const float left = span*(2.f*col/bays-1)+gap, right = span*(2.f*(col+1)/bays-1)-gap;
                const float y = row*3.25f+.22f, high = y+(glass ? 2.71f : 1.65f);
                const auto pane = n%4 ? (glass ? (n%3 ? slate[4] : steel) : dark) : (seed%2 ? warm : cool);
                mesh.Quad(At(front,left,y,-.09f),At(front,left,high,-.09f),
                          At(front,right,high,-.09f),At(front,right,y,-.09f),pane);
            }
        }
    }
}

void Stand(ArenaMesh mesh, Section s, ArenaSurface accent, uint32_t seed)
{
    constexpr uint32_t shirts[] = {Paint(202,48,35),Paint(46,114,169),Paint(246,205,76),Paint(51,64,70),
                                    Paint(71,146,116),Paint(176,187,190),Paint(217,133,74),Paint(233,231,216)};
    const V out = Forward(s);
    float angle = std::atan2(out.x,out.y);
    if (angle < 0) angle += DirectX::XM_2PI;
    const auto span = [&](float y, float d, float w, float h, ArenaSurface material) {
        mesh.Beam(At(s,-18,y,d),At(s,18,y,d),w,h,material);
    };
    for (int row = 0; row < 5; ++row)
    {
        const float y = 1.4f+row*.88f, depth = row*1.65f;
        span(y*.5f,depth,1.66f,y, row%2 ? dark : steel);
        for (int seat = -14; seat <= 14; ++seat)
        {
            const auto h = Mix(seed+row*31+seat+14);
            if (seat%10 == 0 || h%11 == 0) continue;
            mesh.Spectator(At(s,seat*1.2f,y,depth+.01f*(int(h%19)-9)),angle,h,shirts[h%8]);
        }
    }
    for (int x = -18; x <= 18; x += 6)
    {
        mesh.Beam(At(s,float(x),0,7.8f),At(s,float(x),9,7.8f),.37f,.37f,steel);
        mesh.Beam(At(s,float(x),7.3f,7.8f),At(s,float(x),8.9f,-1.7f),.22f,.24f,steel);
        mesh.Beam(At(s,float(x),8.9f,8.5f),At(s,float(x),8.9f,-2.1f),.24f,.27f,dark);
        if (x != 18)
            mesh.Beam(At(s,x+.55f,8.66f,-1.9f),At(s,x+5.45f,8.66f,-1.9f),.36f,.18f,lamp);
    }
    span(9.18f,3.2f,11.3f,.30f,steel);
    span(9.15f,-2.50f,.32f,.92f,accent);
    span(9.60f,-2.50f,.4f,.13f,cream);
    span(1.05f,-.86f,.21f,.54f,accent);
}

// The orange loop surrounds a pair of flared cooling towers. The blue loop
// has a suspended tank on a splayed steel trestle. Both sit well inside
// their infields, keeping the crossing and the opposite approaches open.
void Towers(ArenaMesh mesh)
{
    constexpr float heights[] = {0, 5, 15, 23, 29, 32, 33};
    constexpr float radii[] = {13, 11.5f, 8, 7.6f, 8.6f, 9.5f, 9.8f};
    for (float offset : {-14.0f, 14.0f})
    {
        const auto at = [offset](int j, float r, float y) {
            const float a = float(j%32) * DirectX::XM_2PI / 32;
            return P{bend+offset+r*std::sin(a), y, -bend+offset*0.55f+r*std::cos(a)};
        };
        for (int j = 0; j < 32; ++j)
        {
            for (int k = 0; k < 6; ++k)
            {
                const auto p = [&](int side, int row) { return at(j+side, radii[k+row], heights[k+row]); };
                const ArenaSurface concrete{Paint(174, 170, 155)};
                mesh.Quad(p(0,0), p(1,0), p(1,1), p(0,1), k == 4 ? red : (j%2 ? concrete : cream));
            }
            mesh.Beam(at(j, 9.8f, 33), at(j+1, 9.8f, 33), 0.48f, 0.5f, j%4 ? dark : amber);
            mesh.Beam(at(j, 13.4f, 0), at(j+1, 11.8f, 5), 0.46f, 0.49f, steel);
        }
    }
    const auto tank = [](int j, float r, float y) {
        const float a = float(j%24) * DirectX::XM_2PI / 24;
        return P{-bend+r*std::sin(a), y, bend+r*std::cos(a)};
    };
    for (int j = 0; j < 24; ++j)
    {
        if (j % 3 == 0)
        {
            mesh.Beam(tank(j, 16, 0), tank(j, 9, 22), 0.9f, 0.9f, steel);
            mesh.Beam(tank(j, 16, 0), tank(j+3, 10, 20), 0.42f, 0.42f, blue);
            mesh.Beam(tank(j, 10, 20), tank(j+3, 16, 0), 0.42f, 0.42f, dark);
        }
        mesh.Quad(tank(j, 6, 18), tank(j+1, 6, 18), tank(j+1, 12, 23), tank(j, 12, 23), dark);
        mesh.Quad(tank(j, 12, 23), tank(j+1, 12, 23), tank(j+1, 12, 32), tank(j, 12, 32), blue);
        mesh.Quad(tank(j, 12, 32), tank(j+1, 12, 32), tank(j+1, 1, 36), tank(j, 1, 36), steel);
        mesh.Beam(tank(j, 12, 30), tank(j+1, 12, 30), 0.5f, 1.1f, cream);
        mesh.Beam(tank(j, 12, 24), tank(j+1, 12, 24), 0.4f, 0.36f, j%3 ? steel : lamp);
    }
    mesh.Beam(tank(0, 0, 35), tank(0, 0, 41), 0.34f, 0.34f, steel);
    mesh.Beam(tank(0, 0, 41), tank(0, 0, 42), 0.7f, 0.7f, amber);
}
} // namespace

Circuit BuildCross(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, std::vector<uint8_t>* atlas)
{
    using namespace circuit;
    Circuit course;
    course.radius = 150;
    std::vector<Strip> strips;
    for (bool east : {true, false})
    {
        const auto first = course.legs.size();
        Intersection(course, east);
        Loop(course, east);
        for (size_t i = first; i < course.legs.size(); ++i)
        {
            const auto& line = course.legs[i].line;
            for (size_t j = 1; j < line.size(); ++j)
            {
                const bool open = i == first && j >= 2 && j <= 5;
                if (!open || east) strips.push_back({line[j-1], line[j], east ? red : blue, !open});
            }
        }
    }
    ArenaMesh mesh{vertices, indices};
    Pave(course, mesh, strips, atlas);
    Portal(mesh, East(22), red, false);
    Portal(mesh, North(22), blue, false);
    for (float d : {-33.0f, -24.0f, 15.0f, 24.0f})
    {
        Arrow(mesh, East(d), red);
        Arrow(mesh, North(d), blue);
    }
    Towers(mesh);
    Park(mesh, Grass(atlas));
    Skyline(mesh);
    Grove(mesh, course, Leaves(atlas));
    Stand(mesh,{{-41,-16},{-1,0},18},blue,742);
    Stand(mesh,{{41,16},{1,0},18},red,1698);
    Stand(mesh,{{127,-56},{0,-1},18},red,2912);
    Stand(mesh,{{-127,56},{0,1},18},blue,3348);
    const auto start = course.venue.collision.indexStart;
    course.venue.mesh = {start, uint32_t(indices.size()) - start};
    return course;
}
} // namespace destruction
