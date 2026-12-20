#include "DestructionDocks.h"

#include <cfloat>
#include <cmath>

namespace destruction
{
namespace
{
using P = DirectX::XMFLOAT3;
constexpr float turn = 6.28318530718f;
constexpr float lip = 0.96f;
constexpr float tier = 2.6f;
constexpr int Levels(size_t stack) { return 2 + int(stack % 2); }
constexpr P up{0, 1, 0};
P operator+(P a, P b) { return {a.x+b.x, a.y+b.y, a.z+b.z}; }
P operator-(P a, P b) { return {a.x-b.x, a.y-b.y, a.z-b.z}; }
P operator*(P a, float t) { return {a.x*t, a.y*t, a.z*t}; }
P Radial(float a) { return {std::sin(a), 0, std::cos(a)}; }
uint32_t Rgb(int r, int g, int b) { return 0xff000000u | uint32_t(r | (g<<8) | (b<<16)); }
const ArenaSurface iron{Rgb(42, 54, 65)}, zinc{Rgb(129, 153, 159)}, yellow{Rgb(250, 167, 47)};
const ArenaSurface white{Rgb(227, 222, 198)}, rust{Rgb(183, 68, 34)}, blue{Rgb(27, 119, 142)};
const ArenaSurface lens{Rgb(255, 213, 149), kPatternPack, UINT32_MAX, 6};

struct DockPaint
{
    ArenaSurface road{Rgb(114, 118, 115)}, curb = yellow, rib{0xffffffffu};
};

DockPaint Materials(std::vector<uint8_t>* atlas)
{
    DockPaint p;
    constexpr size_t stride = 256*4;
    if (!atlas || atlas->size()%stride || atlas->size()/stride + 768 > 16384) return p;
    const auto base = uint32_t(atlas->size()/4);
    constexpr uint32_t tile = 256*256, size = 255u | (255u<<16);
    p.road = {0xffffffffu, kPatternAtlas, base, size};
    p.curb = {0xffffffffu, kPatternAtlas, base + tile, size};
    // The paint tint multiplies the same ribbed steel on each container.
    p.rib = {0xffffffffu, kPatternAtlas | 0x4000u, base + 2*tile, size};
    atlas->reserve(atlas->size()+768*stride);
    uint32_t random = 17;
    for (int layer = 0; layer < 3; ++layer)
        for (int y = 0; y < 256; ++y)
            for (int x = 0; x < 256; ++x)
            {
                random = random * 1664525u + 1013904223u;
                const int grain = int(random >> 28) - 8;
                const int edge = std::min({x, y, 255-x, 255-y});
                int r, g, b;
                if (layer == 0)
                {
                    // Expansion joints, swept streaks and a chipped edge.
                    const int c = edge < 1 ? 76 : (edge < 3 && grain > 2 ? 136 : 116);
                    const int aggregate = int((random>>16)%13)-6;
                    const int patch = int(((x/9)*37+(y/13)*23)%11)-5;
                    const int stain = std::max(0, 17-std::abs(y-93-int(7*std::sin(x*0.04f))));
                    r = c + grain + aggregate + patch - stain;
                    g = r+3; b = r+2;
                }
                else if (layer == 1)
                {
                    const bool warn = y < 91 && ((x + y/2) % 96 < 48);
                    int c = (edge < 4 || y < 105 ? 40 : 112 - y/8);
                    r = (warn ? 243 : c) + grain; g = (warn ? 175 : c) + grain; b = (warn ? 44 : c) + grain;
                }
                else
                {
                    const int fold[] = {192, 230, 243, 240, 228, 177, 152, 163};
                    const int c = edge < 3 ? 92 : edge < 9 ? 234 : fold[x % 8] - y/10;
                    r = g = b = c + grain;
                }
                atlas->insert(atlas->end(), {uint8_t(r), uint8_t(g), uint8_t(b), 255});
            }
    return p;
}

void Container(ArenaMesh m, DockCover box, float y, ArenaSurface rib, ArenaSurface color)
{
    const P c{box.x, y, box.z}, x{box.halfX, 0, 0}, z{0, 0, box.halfZ}, rise{0, tier, 0};
    const P corners[] = {c-x-z, c-x+z, c+x+z, c+x-z};
    rib.color = color.color;
    for (int i = 0; i < 4; ++i)
    {
        const auto a = corners[i], b = corners[(i+1)%4];
        m.Quad(b, b+rise, a+rise, a, rib);
    }
    m.Quad(corners[0]+rise, corners[1]+rise, corners[2]+rise, corners[3]+rise, color);
}

// Each island contains two adjacent containers. Omit their shared wall
// from the physical outline. Bright binding rods identify the paired
// doors at either end of the long axis.
void Doors(ArenaMesh m, DockCover b, float y)
{
    const bool across = b.halfX > b.halfZ;
    const P along = across ? P{1, 0, 0} : P{0, 0, 1};
    const P side{along.z, 0, along.x};
    for (float end : {-1.0f, 1.0f})
    {
        const P c = P{b.x, y, b.z} + along*(end*(std::max(b.halfX, b.halfZ)+0.02f));
        for (float dx : {-1.86f, -0.74f, 0.74f, 1.86f})
            m.Beam(c+side*dx+up*0.17f, c+side*dx+up*2.43f, 0.05f, 0.05f, zinc);
        m.Beam(c+up*0.08f, c+up*2.52f, 0.07f, 0.07f, iron);
    }
}

// Lit hazard pennants share the shader's cloth motion with the stadium.
void Flag(ArenaMesh m, P foot, P side, int seed)
{
    constexpr int pieces = 6;
    for (int j = 0; j < pieces; ++j)
    {
        const auto a = foot + side*(float(j)*0.24f), b = a + side*0.24f;
        const P rise{0, 0.73f, 0};
        const ArenaSurface cloth{(j%3 ? yellow : iron).color, kPatternCrowd};
        m.Quad(a, b, b+rise, a+rise, cloth);
        m.Quad(b, a, a+rise, b+rise, cloth);
        for (int k = 0; k < 8; ++k)
        {
            auto& v = m.vertices[m.vertices.size()-8+k];
            const auto delta = foot-v.pos;
            const auto x = uint32_t(std::round(delta.x*512 + 1024));
            const auto z = uint32_t(std::round(delta.z*512 + 1024));
            const auto y = uint32_t(std::round(-delta.y*256));
            v.texBase = x | (y<<11) | (z<<21);
            const int s = j + int((k%4 == 1 || k%4 == 2) != (k >= 4));
            const int w = 31*s/pieces;
            v.uv = {float((seed<<14) | 64), float((w<<12) | (w<<17) | (k >= 4 ? 1<<22 : 0))};
        }
    }
}

void Crane(ArenaMesh m, float angle, int id)
{
    const P back = Radial(angle), side{back.z, 0, -back.x};
    const auto at = [&](float x, float y, float z) { return side*x + up*y + back*z; };
    const auto paint = id%2 ? rust : yellow;
    const float r = kDocksRadius + 14;
    // Barge, portal legs, machinery deck, boom and tension stays.
    m.Beam(at(-17, -0.3f, r), at(17, -0.3f, r), 15, 2.6f, iron);
    for (float z : {r-4, r+4})
        for (float sign : {-1.0f, 1.0f})
        {
            m.Beam(at(sign*9, 1, z), at(sign*5, 16, z), 1.15f, 1.15f, paint);
            m.Beam(at(sign*8, 3, z), at(0, 15, z), 0.36f, 0.36f, iron);
        }
    m.Beam(at(-7, 16, r), at(7, 16, r), 11, 2.2f, paint);
    m.Beam(at(-6, 19, r), at(-1, 19, r), 7, 4, iron);
    m.Beam(at(2, 18.5f, r-4), at(5, 18.5f, r-4), 2.5f, 3, white);
    m.Beam(at(2, 19, r-5.3f), at(5, 19, r-5.3f), 0.2f, 1, blue);
    for (float z : {r-2, r+2})
    {
        m.Beam(at(-8, 20, z), at(28, 23, z), 0.7f, 0.7f, paint);
        m.Beam(at(-8, 22, z), at(28, 25, z), 0.5f, 0.5f, paint);
        for (int i = 0; i < 12; ++i)
        {
            const float x = float(i*3-8), h = 20 + float(i)*0.25f;
            m.Beam(at(x, h + (i%2 ? 2 : 0), z), at(x+3, h+0.25f + (i%2 ? 0 : 2), z), 0.22f, 0.22f, iron);
        }
        m.Beam(at(-2, 21, z), at(1, 31, z), 0.64f, 0.64f, paint);
        m.Beam(at(1, 31, z), at(25, 24.7f, z), 0.11f, 0.11f, iron);
        m.Beam(at(1, 31, z), at(-8, 22, z), 0.11f, 0.11f, iron);
        m.Beam(at(21, 22.4f, z), at(21, 11, z), 0.08f, 0.08f, iron);
    }
    m.Beam(at(18, 9.7f, r), at(24, 9.7f, r), 4.1f, 2.65f, blue);
    m.Beam(at(1, 31, r-2), at(1, 31, r+2), 0.22f, 0.35f, lens);
    for (float x : {-6.f, -1.f, 4.f, 9.f, 14.f, 19.f, 24.f})
    {
        const float y = 22+(x+8)/12;
        m.Beam(at(x-0.8f,y,r-2.2f), at(x+0.8f,y+0.13f,r-2.2f), 0.25f, 0.26f, lens);
    }
}

// A loaded freighter and a smaller feeder are moored beyond the cranes.
// The painted waterline sits just above the animated surface.
void Ship(ArenaMesh m, float sign, ArenaSurface rib)
{
    const float z = sign > 0 ? 136.f : 154.f;
    const auto at = [&](float x, float y, float offset = 0.f) { return P{sign*x,y,sign*(z+offset)}; };
    const int stacks = sign > 0 ? 7 : 4;
    const float aft = -57.f, bow = -34.f + 13*stacks;
    const auto hull = sign > 0 ? iron : blue;
    m.Beam(at(aft,2), at(bow,2), 22, 8, hull);
    m.Beam(at(aft,-0.5f,-11.1f), at(bow,-0.5f,-11.1f), 0.25f, 1.15f, rust);
    m.Beam(at(aft,5.8f), at(bow,5.8f), 22.4f, 0.45f, zinc);
    for (float side : {-1.f,1.f})
    {
        m.Quad(at(bow,-2,side*11), at(bow,6,side*11), at(bow+16,7.5f), at(bow+9,-2), hull);
        m.Beam(at(bow,6,side*11), at(bow+16,7.5f), 0.38f, 0.47f, white);
    }
    m.Beam(at(aft+2,11), at(aft+20,11), 18, 10, white);
    m.Beam(at(aft+7,17.4f), at(aft+20,17.4f), 22, 3.2f, white);
    m.Beam(at(aft+6,19.1f), at(aft+21,19.1f), 23, 0.42f, iron);
    for (int j = 0; j < 6; ++j)
    {
        const float x = aft+8.5f + 2.08f*j;
        m.Beam(at(x-0.84f,17.5f,-11.1f), at(x+0.84f,17.5f,-11.1f), 0.25f, 1.38f, j%4 ? lens : blue);
        m.Beam(at(x-0.63f,12,-9.1f), at(x+0.63f,12,-9.1f), 0.25f, 0.96f, j%3 ? iron : lens);
    }
    m.Beam(at(aft+4,16), at(aft+4,23), 5, 5, rust);
    m.Beam(at(aft+4,23), at(aft+4,24), 5.2f, 5.2f, iron);
    m.Beam(at(aft+13,19), at(aft+13,27), 0.35f, 0.35f, zinc);
    m.Beam(at(aft+10,25), at(aft+16,25), 0.23f, 0.33f, lens);
    const ArenaSurface colors[] = {rust, blue, white, iron, yellow};
    for (int i = 0; i < stacks; ++i)
        for (int k = 0; k < 2+(i*5+stacks)%4; ++k)
        {
            const auto c = at(-29.f + 13*i, 6, -6);
            Container(m, {c.x, c.z, 6.1f, 3.8f}, 6 + k*tier, rib, colors[(3*i+k)%5]);
        }
}

void Lamps(ArenaMesh m, P base, P side, P out, P centre)
{
    m.Beam(base, base+up*16.5f, 0.41f, 0.48f, iron);
    for (float sign : {-1.f,1.f})
        m.Beam(base+up*12, centre+side*(sign*2.7f), 0.25f, 0.25f, zinc);
    m.Beam(centre-side*3, centre+side*3, 0.67f, 2.77f, iron);
    for (int x = -3; x <= 3; ++x)
        for (int y = -1; y <= 1; ++y)
        {
            const P c = centre + side*(0.8f*x) + up*(0.86f*y) - out*0.4f;
            const P h = side*0.34f, v = up*0.34f;
            m.Quad(c-h-v, c-h+v, c+h+v, c+h-v, lens);
        }
    m.Beam(centre-side*3.1f+up*1.42f, centre+side*3.1f+up*1.42f, 1.11f, 0.2f, yellow);
}

void Quay(ArenaMesh m, std::vector<CarLamp>& lamps)
{
    // Water is backed by a painted surface when the animated pass is disabled.
    for (int j = 0; j < 96; ++j)
    {
        const P a = Radial(turn*float(j)/96), b = Radial(turn*float((j+1)%96)/96);
        const auto ring = [&](float inner, float outer, float y, ArenaSurface s) {
            const P h = up*y;
            m.Quad(a*inner+h, a*outer+h, b*outer+h, b*inner+h, s);
        };
        ring(83, 260, -1.4f, {Rgb(36, 90, 110)});
        ring(83, 260, -1.2f, {0x8c00ffffu, kPatternPool});
        for (size_t i = m.vertices.size()-4; i < m.vertices.size(); ++i) m.vertices[i].uv = {0.8f, 0.6f};
        ring(84.04f, 85.6f, lip, iron);
        auto stripe = j%2 ? white : yellow;
        stripe.pattern = 1u<<8;
        ring(80.6f, 81.1f, 0, stripe);
        if (j%3 == 0) ring(57, 57.24f, 0, stripe);
        if (j%2 == 0) ring(9.2f, 9.4f, 0, stripe);
        if (j%6) continue;
        const P base = a*85;
        const P side{a.z, 0, -a.x};
        const P light = base+up*16.5f-a*0.6f;
        Lamps(m, base, side, a, light);
        Flag(m, base+up*8.15f, side, j);
        CarLamp l{};
        l.kind = LampKind::Fixture;
        l.car = 1000u + uint32_t(j/6);
        // Throw alternate lamps past the apron onto the central lanes.
        l.pos = light-a*0.5f;
        const float distance = j%12 ? 66.0f : 30.0f;
        l.reach = std::hypot(distance,l.pos.y);
        l.dir = (a*(-distance)-up*l.pos.y)*(1/l.reach);
        l.tint = j%12 ? P{0.78f, 0.92f, 1} : P{1, 0.76f, 0.46f};
        l.cone = j%12 ? 45.f : 64.f;
        l.range = 1.9f*l.reach;
        l.size = 0.68f;
        l.on = j%12 ? 2.8f : 2.1f;
        lamps.push_back(l);
    }
}

float Entry(size_t i, P p, P q, float pad, bool sight)
{
    const auto& b = kDocksCover[i];
    float lo = 0, hi = 1;
    const auto slab = [&](float origin, float delta, float start, float end) {
        start -= pad;
        end += pad;
        if (std::abs(delta) < 1e-6f) return origin >= start && origin <= end;
        const float u = (start-origin)/delta, v = (end-origin)/delta;
        lo = std::max(lo, std::min(u,v));
        hi = std::min(hi, std::max(u,v));
        return lo <= hi;
    };
    if (!slab(p.x, q.x-p.x, b.x-b.halfX, b.x+b.halfX) ||
        !slab(p.z, q.z-p.z, b.z-b.halfZ, b.z+b.halfZ) ||
        (sight && !slab(p.y, q.y-p.y, 0, tier*float(Levels(i))))) return 1;
    return lo;
}

float Separation(const DockCover& b, P p)
{
    return std::max(std::abs(p.x-b.x)-b.halfX, std::abs(p.z-b.z)-b.halfZ);
}
}

float DockSight(P here, P eye, float margin)
{
    float t = 1;
    for (size_t i = 0; i < kDocksCover.size(); ++i)
        t = std::min(t, Entry(i, here, eye, std::max(0.0f, margin), true));
    return t;
}

bool DockDetour(P here, P target, float margin, P& waypoint)
{
    margin = std::max(0.0f, margin);
    float first = 1;
    size_t obstacle = 0;
    for (size_t i = 0; i < kDocksCover.size(); ++i)
    {
        // A driver pushed inside the safety margin can still drive away.
        const float gap = Separation(kDocksCover[i], here);
        const float t = Entry(i, here, target, std::clamp(gap-0.01f, 0.0f, margin), false);
        if (t < first) { first = t; obstacle = i; }
    }
    if (first == 1) return false;
    const auto& b = kDocksCover[obstacle];
    const float pad = margin + 0.85f;
    const float x = b.halfX+pad, z = b.halfZ+pad;
    const P corners[] = {{b.x-x, here.y, b.z-z}, {b.x-x, here.y, b.z+z},
                         {b.x+x, here.y, b.z+z}, {b.x+x, here.y, b.z-z}};
    const auto distance = [](P p, P q) { return std::hypot(p.x-q.x, p.z-q.z); };
    const float approach = std::clamp(Separation(b,here)-0.01f, 0.0f, margin);
    const float exit = std::clamp(Separation(b,target)-0.01f, 0.0f, margin);
    const bool inside = Separation(b,target) <= 0;
    float best = FLT_MAX;
    // Both ends are open. Price both legs so the driver does not head for
    // the nearest corner when the target is already at the opposite end.
    for (const auto& entry : corners)
    {
        const float travel = distance(here, entry);
        if (travel < 0.05f || Entry(obstacle, here, entry, approach, false) < 1) continue;
        for (const auto& leave : corners)
        {
            if (Entry(obstacle, entry, leave, margin, false) < 1 ||
                (!inside && Entry(obstacle, leave, target, exit, false) < 1)) continue;
            const float length = travel + distance(entry, leave) + distance(leave, target);
            if (length < best) { best = length; waypoint = entry; }
        }
    }
    return best < FLT_MAX;
}

Stadium BuildDocks(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices, std::vector<uint8_t>* atlas)
{
    ArenaMesh mesh{vertices, indices};
    Stadium arena;
    const auto paint = Materials(atlas);
    arena.collision = mesh.Bowl(kDocksRadius, lip, paint.road, paint.curb);
    const ArenaSurface colors[] = {blue, rust, white, yellow};
    for (int i = 0; i < 4; ++i)
        for (int level = 0; level < Levels(i); ++level)
            Container(mesh, kDocksCover[i], float(level)*tier, paint.rib, colors[(i+level)%4]);
    arena.collision.indexCount = uint32_t(indices.size()) - arena.collision.indexStart;
    for (int i = 0; i < 4; ++i)
    {
        for (int level = 0; level < Levels(i); ++level) Doors(mesh, kDocksCover[i], float(level)*tier);
        Crane(mesh, (float(i)+0.5f)*turn/4, i);
    }
    Quay(mesh, arena.lamps);
    mesh.Trackside(kDocksRadius, lip, kDocksGridRadius, atlas);
    for (float side : {-1.f,1.f}) Ship(mesh, side, paint.rib);
    arena.mesh = {arena.collision.indexStart, uint32_t(indices.size())-arena.collision.indexStart};
    return arena;
}
}
