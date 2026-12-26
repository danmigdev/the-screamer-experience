#include "S2DrivingView.h"

#include "CarFinish.h"
#include "S2Canopy.h"
#include "S2Instruments.h"

#include <algorithm>
#include <cmath>

using namespace DirectX;

namespace
{
// Local measurements from the driver's eye, in metres right, down and
// forwards. Vertices and animation pivots are stored in the body frame.
struct Point
{
    float x, y, z;
};

Point Lerp(Point a, Point b, float t)
{
    return {a.x+(b.x-a.x)*t, a.y+(b.y-a.y)*t, a.z+(b.z-a.z)*t};
}

// Flat trim tags shared with CabinFinish.hlsli.
constexpr uint32_t hide = 0x43420001, rubber = 0x43420002, alloy = 0x43420003;
constexpr uint32_t cloth = 0x43420004, plastic = 0x43420005;

struct Mesh
{
    std::vector<Vertex>& vertices;
    std::vector<uint32_t>& indices;
    CockpitModel model;
    uint32_t material = plastic;
    // The column, face of the dash and vents are separate working planes.
    float face, dialY, wheelZ, wheelY, radius;
    bool upright, sport;

    XMFLOAT3 Body(Point p) const
    {
        return {model.eye.x-p.x, model.eye.y-p.y, model.eye.z-p.z};
    }

    Point Local(XMFLOAT3 p) const
    {
        return {model.eye.x-p.x, model.eye.y-p.y, model.eye.z-p.z};
    }

    void Part(uint32_t kind)
    {
        CockpitPart p;
        p.kind = kind;
        p.mesh.indexStart = static_cast<uint32_t>(indices.size());
        model.parts.push_back(p);
        material = plastic;
    }

    void Quad(Point a, Point b, Point c, Point d, uint32_t rgb, uint32_t lower = 0)
    {
        const auto first = static_cast<uint32_t>(vertices.size());
        const auto vector = [](Point p) { return XMVectorSet(p.x,p.y,p.z,0); };
        const XMVECTOR ab = vector(b) - vector(a);
        XMVECTOR n = XMVector3Cross(ab, vector(d) - vector(a));
        if (XMVectorGetX(XMVector3LengthSq(n)) < 1e-20f)
            n = XMVector3Cross(ab, vector(c) - vector(a));
        if (XMVectorGetX(XMVector3Dot(n, vector(a))) < 0) n = -n;
        Vertex v{};
        XMStoreFloat3(&v.normal, XMVector3Normalize(n));
        v.texBase = carFinish::kS2InteriorTag;
        v.texSize = material;
        unsigned i = 0;
        for (auto p : {a, b, c, d})
        {
            const uint32_t col = i++ >= 2 && lower ? lower : rgb;
            v.color = 0xff000000u | ((col >> 16) & 255) | (col & 0xff00) | ((col & 255) << 16);
            v.pos = Body(p);
            vertices.push_back(v);
        }
        // Thin trim can be seen from either side as the driver's head moves.
        for (auto k : {0, 1, 2, 0, 2, 3, 0, 2, 1, 0, 3, 2}) indices.push_back(first + k);
        model.parts.back().mesh.indexCount += 12;
    }

    void Rect(float x, float y, float w, float h, float z, uint32_t rgb, uint32_t lower = 0)
    {
        Quad({x-w,y-h,z}, {x+w,y-h,z}, {x+w,y+h,z}, {x-w,y+h,z}, rgb, lower);
    }

    void Stroke(Point a, Point b, float width, uint32_t col)
    {
        const float dx = b.x-a.x, dy = b.y-a.y;
        const float s = width * .5f / std::sqrt(dx*dx+dy*dy);
        const float x = s*dy, y = -s*dx;
        Quad({a.x+x,a.y+y,a.z}, {b.x+x,b.y+y,b.z}, {b.x-x,b.y-y,b.z}, {a.x-x,a.y-y,a.z}, col);
    }

    static Point Polar(Point centre, float r, float theta)
    {
        return {centre.x + r*std::sin(theta), centre.y - r*std::cos(theta), centre.z};
    }

    void Ring(Point at, float ro, float ri, uint32_t col, uint32_t dark, int steps = 80)
    {
        for (int i = 0; i < steps; ++i)
        {
            float a = XM_2PI*i/steps, b = XM_2PI*(i+1)/steps;
            Quad(Polar(at,ro,a), Polar(at,ro,b), Polar(at,ri,b), Polar(at,ri,a), col, dark);
        }
    }

    // Seven-segment markings built at the face of each instrument.
    void Digit(int digit, Point p, float h, uint32_t rgb)
    {
        constexpr unsigned mask[] = {63,6,91,79,102,109,125,7,127,111};
        const unsigned m = mask[digit];
        float w = h * .28f, t = h * .057f;
        for (int j = 0; j < 3; ++j)
            if (m & (j == 0 ? 1 : j == 1 ? 64 : 8)) Rect(p.x,p.y+(j-1)*h*.5f,w,t,p.z,rgb);
        for (int j = 0; j < 4; ++j)
            if (m & (2u << (j < 2 ? j : j+1)))
                Rect(p.x+(j<2?w:-w),p.y+((j==0 || j==3)?-.25f:.25f)*h,t,h*.25f,p.z,rgb);
    }

    // A flared wall between two circular sections, including the inside
    // of each instrument well. The face sits behind the rolled metal lip.
    void Bevel(Point c, float outer, float inner, float depth, uint32_t edge, uint32_t colour)
    {
        Point end{c.x,c.y,c.z+depth};
        for (int i = 0; i < 64; ++i)
        {
            const float a = XM_2PI*i/64, b = XM_2PI*(i+1)/64;
            Quad(Polar(c,outer,a),Polar(c,outer,b),Polar(end,inner,b),Polar(end,inner,a),edge,colour);
        }
    }

    void Gauge(float x, float y, float r, bool speed)
    {
        const int steps = speed ? 8 : 9;
        constexpr float sweep = 4.54f;
        const float z = face-.012f;
        Part(kCockpitStatic);
        const Point lip{x,y,z-.017f};
        Bevel({x,y,z+.004f},1.15f*r,1.08f*r,-.021f,0x101217,0x4c5256);
        material = alloy;
        Ring(lip,1.08f*r,1.025f*r,sport ? 0xc3b89e : 0x92989c,0x36393b);
        material = rubber;
        Bevel(lip,1.025f*r,r,.017f,0x34383b,0x06080a);
        Ring({x,y,z},r,0,0x080a0e,0x161b20);
        Part(kCockpitLamp);
        auto& dial = model.parts.back();
        dial.p[6] = kLampAlways;
        dial.p[8] = .21f;
        const Point c{x,y,z-.001f};
        for (int k = 0; k <= 5*steps; ++k)
        {
            const float a = sweep*(float(k)/(5*steps)-.5f);
            const bool major = k % 5 == 0;
            const uint32_t color = !speed && k >= 39 ? 0xf8442e : (sport ? 0xf6ede1 : 0xe7f4ed);
            Stroke(Polar(c,.91f*r,a), Polar(c,(major?.76f:.845f)*r,a), (major?.038f:.019f)*r, color);
            if (!major) continue;
            Point label = Polar(c,.60f*r,a);
            int n = speed ? 40*(k/5) : k/5;
            const float size = (speed ? .138f : .165f)*r;
            const int count = n >= 100 ? 3 : n >= 10 ? 2 : 1;
            label.x += (count-1)*size*.38f;
            for (int j = 0; j < count; ++j)
            {
                Digit(n%10,label,size,color);
                n /= 10;
                label.x -= size*.76f;
            }
        }
        // Scale legends are small engraved strokes in the dial.
        const auto letter = [&](int col, int a, int b, int d, int e) {
            const float l = x + ((col-1)*.103f-.031f)*r;
            Stroke({l+.031f*r*a,y+.24f*r+.046f*r*b,c.z},{l+.031f*r*d,y+.24f*r+.046f*r*e,c.z},.016f*r,0xc0c6c7);
        };
        letter(0,0,0,0,2);
        if (speed)
        {
            letter(0,2,0,0,1); letter(0,0,1,2,2);
            letter(2,0,0,0,2); letter(2,2,0,2,2); letter(2,0,1,2,1);
        }
        else
        {
            letter(0,0,0,2,0); letter(0,2,0,2,1); letter(0,0,1,2,1); letter(0,1,1,2,2);
            letter(1,0,0,0,2); letter(1,0,0,2,0); letter(1,2,0,2,1); letter(1,0,1,2,1);
        }
        const int m = speed ? 1 : 2;
        letter(m,0,0,0,2); letter(m,0,0,1,1); letter(m,1,1,2,0); letter(m,2,0,2,2);
        Part(speed ? kCockpitNeedleSpeed : kCockpitNeedleRpm);
        auto& needle = model.parts.back();
        const Point pivot{x,y,z-.006f};
        const auto axis = Body(pivot);
        needle.p[0] = axis.x;
        needle.p[1] = axis.y;
        needle.p[2] = axis.z;
        needle.p[5] = 1;
        needle.p[6] = sweep;
        needle.p[7] = speed ? model.speedFull : model.rpmFull;
        needle.p[8] = .58f;
        Stroke(Polar(pivot,-.19f*r,-sweep*.5f),Polar(pivot,.84f*r,-sweep*.5f),.048f*r,0xfe4321);
        Ring({x,y,pivot.z-.001f},.12f*r,0,0x65686c,0x141619,24);
    }

    void Wheel()
    {
        Part(kCockpitWheel);
        const Point hub{0,wheelY,wheelZ};
        model.wheelCentre = Body(hub);
        const float s = upright ? .39f : sport ? .24f : .31f;
        const float k = std::sqrt(1-s*s);
        model.wheelAxis = {0,s,k};
        auto plane = [&](float x, float y, float z) {
            return Point{x,hub.y+k*y+s*z,hub.z-s*y+k*z};
        };
        // Smooth round leather rim with thumb rests, raised seams and
        // finger depressions on the back of the grips.
        const auto rim = [&](float a, float b, bool normal) {
            const float u = std::sin(a), v = -std::cos(a);
            const float grip = std::max(0.f,1.f-std::abs(v+.26f)*3.2f);
            const float depth = .017f + grip*.004f + .001f*std::cos(24*a)*std::max(0.f,std::sin(b));
            const float t = std::cos(b), l = std::sin(b);
            if (normal) return Point{-u*t,-k*v*t-s*l,s*v*t-k*l};
            const float r = radius+depth*t;
            return plane(u*r,v*r,depth*l);
        };
        constexpr int slices = 112, sides = 16;
        material = hide;
        for (int i = 0; i < slices; ++i)
        {
            const float a = XM_2PI*i/slices, b = XM_2PI*(i+1)/slices;
            const bool stripe = sport && (i==0 || i==slices-1);
            for (int j = 0; j < sides; ++j)
            {
                const float f = XM_2PI*j/sides, g = XM_2PI*(j+1)/sides;
                const uint32_t col = stripe ? 0xe6a638 : j<8 ? 0x121417 : j==8 ? 0x0b0c0e : 0x27282a;
                const size_t start = vertices.size();
                Quad(rim(a,f,false),rim(b,f,false),rim(b,g,false),rim(a,g,false),col);
                size_t n = start;
                for (auto v : {rim(a,f,true),rim(b,f,true),rim(b,g,true),rim(a,g,true)})
                    vertices[n++].normal = {v.x,v.y,v.z};
            }
            if (i%2 == 0) Stroke(rim(a,3.98f,false),rim(b,3.98f,false),.0014f,sport ? 0xc25638 : 0x89796e);
        }
        // Dished spokes with a polished chamfer, recessed grip and horn pad.
        for (float sign : {-1.f,1.f})
        {
            auto p = [&](float x,float y,float z) { return plane(sign*x*radius,y*radius,z); };
            material = upright ? plastic : alloy;
            Quad(p(.15f,-.21f,-.018f),p(.97f,-.17f,-.007f),p(.93f,.10f,-.007f),
                 p(.16f,.19f,-.018f),upright ? 0x313337 : 0x898887,0x25282b);
            Quad(p(.15f,-.20f,-.021f),p(.94f,-.165f,-.010f),p(.94f,-.14f,-.014f),
                 p(.15f,-.17f,-.024f),0xaba9a4,0x595b60);
            material = rubber;
            Quad(p(.44f,-.096f,-.021f),p(.83f,-.085f,-.014f),p(.80f,.012f,-.014f),
                 p(.46f,.036f,-.021f),0x090b0d,0x1b1f21);
            Quad(p(.07f,.23f,-.02f),p(.31f,.16f,-.02f),p(.52f,.82f,0),
                 p(.22f,.95f,0),0x313236,0x101318);
        }
        if (upright)
        {
            // A broad padded boss on the more vertical driving position.
            for (float side : {-1.f,1.f})
            {
                auto p = [&](float x,float y,float z) { return plane(side*x,y,z); };
                material = hide;
                Quad(p(0,-.061f,-.041f),p(.079f,-.057f,-.039f),p(.121f,-.041f,-.028f),
                     p(0,-.044f,-.047f),0x383a3c,0x282a2d);
                Quad(p(0,-.044f,-.047f),p(.121f,-.041f,-.028f),p(.101f,.064f,-.028f),
                     p(0,.071f,-.047f),0x282a2d,0x17181a);
                Quad(p(.079f,-.057f,-.039f),p(.115f,-.048f,-.022f),p(.121f,-.041f,-.028f),
                     p(.115f,-.044f,-.030f),0x1f2021);
                Quad(p(.121f,-.041f,-.028f),p(.14f,-.035f,-.009f),p(.135f,.065f,-.006f),
                     p(.101f,.064f,-.028f),0x141517);
                material = rubber;
                Quad(p(.045f,-.027f,-.044f),p(.097f,-.024f,-.034f),p(.088f,.004f,-.036f),
                     p(.043f,.007f,-.044f),0x0e0e0f,0x252528);
            }
            return;
        }
        for (int i = 0; i < 64; ++i)
        {
            auto ringPoint = [&](int j, float r, float d) {
                const float a = XM_2PI*j/64;
                return plane(r*std::sin(a),-r*std::cos(a),d);
            };
            auto band = [&](float r,float z,float r1,float z1,uint32_t col,uint32_t dark) {
                Quad(ringPoint(i,r,z),ringPoint(i+1,r,z),ringPoint(i+1,r1,z1),ringPoint(i,r1,z1),col,dark);
            };
            material = hide;
            band(.070f,-.018f,.062f,-.037f,0x141516,0x333439);
            band(.062f,-.037f,.043f,-.041f,0x333439,0x17191b);
            material = alloy;
            band(.043f,-.041f,.040f,-.042f,0x818584,0x434443);
            material = plastic;
            band(.040f,-.042f,0,-.045f,0x17181b,0x303235);
            if (sport)
            {
                material = alloy;
                band(.058f,-.039f,.046f,-.042f,0x45484a,0x272829);
            }
        }
        if (sport)
        {
            for (int i = 0; i < 6; ++i)
            {
                const float t = (i+.5f)*XM_PI/3;
                auto bolt = plane(.052f*std::cos(t),.052f*std::sin(t),-.044f);
                Ring(bolt,.0045f,0,0xada99e,0x2d3031,12);
                bolt.z -= .001f;
                Ring(bolt,.0025f,0,0x060607,0x151619,6);
            }
        }
    }

    // Top and base of the screen follow the actual outer corners. Sweeping
    // the trim towards the seat gives the A-pillars a visible inner return.
    void Surround(const s2view::Canopy& g)
    {
        const Point c = Local(g.cowl), h = Local(g.header);
        for (float side : {-1.f,1.f})
        {
            const Point bottom = Local(side < 0 ? g.bottomLeft : g.bottomRight);
            const Point top = Local(side < 0 ? g.topLeft : g.topRight);
            const float door = model.eye.x - (side < 0 ? g.leftX : g.rightX);
            const auto trim = [&](Point p, float inset, float depth) {
                return Point{p.x-side*inset,p.y,p.z-depth};
            };
            const auto post = [&](float a, float b, float u, float v, uint32_t col, uint32_t lower) {
                Quad(trim(top,a,u),trim(top,b,v),trim(bottom,b,v),trim(bottom,a,u),col,lower);
            };
            material = rubber;
            post(.030f,.017f,0,.009f,0x0e0e10,0x121418);
            post(.017f,.008f,.009f,.019f,0x34363b,0x181a1d);
            material = cloth;
            post(.008f,-.005f,.019f,.044f,0x383a3d,0x25272a);
            post(-.005f,-.049f,.044f,.069f,0x494b4e,0x282b30);
            post(-.049f,-.064f,.069f,.069f,0x28292b,0x111315);
            material = rubber;
            post(-.064f,-.076f,.069f,.085f,0x121518,0x242428);
            // Roof lining and sun visor, stopping short of the rubber seal.
            const auto roof = [](Point p, float down, float back) {
                return Point{p.x,p.y+down,p.z-back};
            };
            // The headliner turns at the inner weather strip. A single
            // diagonal to the door leaves a slit above a steeply raked post.
            const Point joint = trim(top,.030f,0), outer = trim(top,-.10f,.067f);
            const Point inner{door,h.y,.055f}, centre{h.x,h.y,.055f};
            const auto innerEdge = roof(joint,.023f,.021f);
            Quad(h,joint,innerEdge,roof(h,.023f,.021f),0x0a0c0d,0x1e2022);
            Quad(joint,outer,roof(outer,.023f,.021f),innerEdge,0x17181a,0x161719);
            material = cloth;
            Quad(roof(h,.023f,.021f),innerEdge,inner,centre,0x27292d,0x111216);
            Quad(innerEdge,roof(outer,.023f,.021f),trim(top,-.073f,.072f),inner,0x141517,0x1e1f22);
            // Door cap and inner card extend behind the driver's view cone.
            Point back{door,bottom.y+.016f,.055f};
            Quad(trim(bottom,-.095f,.07f),trim(bottom,.01f,.025f),trim(back,.008f,0),
                 trim(back,-.09f,0),0x121517,0x292c30);
            material = hide;
            Quad(trim(bottom,.01f,.025f),trim(bottom,.059f,.040f),trim(back,.063f,0),
                 trim(back,.008f,0),0x36393d,0x1b1d21);
            Quad(trim(bottom,.059f,.040f),trim(back,.063f,0),{back.x-side*.065f,.68f,.055f},
                 {bottom.x-side*.058f,.68f,bottom.z},0x181a1b,0x0a0c0f);
            Quad(trim(bottom,.059f,.040f),trim(back,.063f,0),{door-side*.068f,back.y+.012f,.055f},
                 {bottom.x-side*.064f,bottom.y+.012f,bottom.z-.042f},0x45474b,0x191b1d);
            material = rubber;
            // The centre cut is forward of the lower corners on curved
            // glass. Bridge those shoulders to the lip of the bonnet.
            const Point sill{bottom.x,bottom.y+.043f,c.z+.015f};
            Quad({c.x,c.y+.038f,c.z+.015f},sill,bottom,c,0x0b0d0e,0x181b1e);
            Quad(c,bottom,trim(bottom,.007f,.048f),{c.x,c.y,c.z-.048f},0x080a0b,0x222428);
            const Point seal{bottom.x,bottom.y-.011f,bottom.z-.014f};
            Quad({c.x,c.y-.010f,c.z-.014f},seal,trim(bottom,.007f,.055f),
                 {c.x,c.y,c.z-.057f},0x090b0e,0x1e2022);
        }
    }

    void Pad(const s2view::Canopy& g)
    {
        const Point c = Local(g.cowl);
        // Continue both cards below the glass. From outside, this closes
        // the sightline through the far door below the driver's shoulders.
        // Stop the lower bulkhead just aft of the seat. The rear window
        // can start well beyond the wheel arches on long cabins.
        const float rear = std::max(model.eye.z-g.rearZ,-.40f);
        const float floor = .91f, shelf = c.y+.064f;
        const float centre = model.eye.x-.5f*(g.leftX+g.rightX);
        for (float side : {-1.f,1.f})
        {
            const auto corner = Local(side < 0 ? g.bottomLeft : g.bottomRight);
            const float x = model.eye.x - (side < 0 ? g.leftX : g.rightX) - side*.032f;
            const float sill = std::max(c.y,corner.y)+.025f;
            const float front = face;
            material = hide;
            Quad({x,sill,front},{x,shelf,rear},{x,shelf+.04f,rear},{x,sill+.04f,front},0x383c41,0x14191c);
            Quad({x,sill+.04f,front},{x,shelf+.04f,rear},{x,floor,rear},{x,floor,front},0x191c20,0x07090c);
            material = cloth;
            Quad({x,shelf,rear},{centre,shelf,rear},{centre,floor,rear},{x,floor,rear},0x23252a,0x090b0e);
            Quad({x,floor,front},{x,floor,rear},{centre,floor,rear},{centre,floor,front},0x0b0c0e);
            Quad({x,.49f,front},{centre,.49f,front},{centre,floor,front},{x,floor,front},0x171a1d,0x080a0b);
        }
        // The pad fans out to the curved screen base. Roll its edge over
        // a deep fascia and curve both ends back into the door cards.
        auto section = [&](float u, int row) {
            const Point corner = Local(u < 0 ? g.bottomLeft : g.bottomRight);
            const float side = u < 0 ? -1.f : 1.f;
            const float w = std::abs(u);
            const float x = model.eye.x - w*(u < 0 ? g.leftX : g.rightX);
            const Point edge = Lerp(c,corner,w);
            const float nearZ = std::min(face+.042f-.142f*w*w*w,edge.z-.06f);
            const float height = dialY-(upright?.072f:.045f)+.018f*std::sin(XM_PI*w);
            const Point lip{x,height,nearZ};
            switch (row)
            {
            case 0: return Point{edge.x,edge.y-.002f,edge.z-.027f};
            case 1: return Lerp(edge,lip,.45f);
            case 2: return Point{x,height,nearZ+.032f};
            case 3: return Point{x,height+.004f,nearZ+.009f};
            case 4: return Point{x,height+.017f,nearZ-.005f};
            case 5: return Point{x,height+.030f,nearZ-.009f};
            case 6: return Point{x,height+.036f,nearZ-.002f};
            case 7: return Point{x,height+.044f,nearZ-.002f};
            case 8: return Point{x,dialY+.096f,nearZ+.010f};
            case 9: return Point{x,dialY+.101f,nearZ+.006f};
            default: return Point{x+side*.025f,.69f,nearZ+.048f};
            }
        };
        constexpr uint32_t tones[] = {0x161819,0x303236,0x46484a,0x3f4244,0x303235,0x1b1d20,
                                      0x080a0b,0x27282a,0x191a1c,0x353639,0x0b0c0e};
        for (int i = -32; i < 32; ++i)
        {
            const float a = float(i)/32, b = float(i+1)/32;
            for (int j = 0; j < 10; ++j)
            {
                material = j<5 ? hide : j==8 ? alloy : plastic;
                Quad(section(a,j),section(b,j),section(b,j+1),section(a,j+1),tones[j],tones[j+1]);
            }
            if (i == -1 || i == 0 || std::abs(i)>26) continue;
            const auto slot = [&](float t,float f) { auto p = Lerp(section(t,0),section(t,1),f); p.y-=.002f; return p; };
            material = rubber;
            Quad(slot(a,.39f),slot(b,.39f),slot(b,.89f),slot(a,.89f),0x030405,0x0a0b0c);
            Quad(slot(a,.39f),slot(a+.003f,.39f),slot(a+.003f,.89f),slot(a,.89f),0x2d3034);
        }
    }

    void Vent(float x, float y, float z, bool round)
    {
        material = plastic;
        if (round)
        {
            Bevel({x,y,z+.016f},.062f,.054f,-.016f,0x17181a,0x5d6062);
            material = alloy;
            Ring({x,y,z},.054f,.051f,0xa1a3a4,0x48494a,40);
            material = rubber;
            Bevel({x,y,z},.051f,.048f,.012f,0x141619,0x07080b);
            Ring({x,y,z+.013f},.048f,0,0x070809,0,40);
        }
        else
        {
            Rect(x,y,.069f,.041f,z+.011f,0x484a4c,0x141619);
            Rect(x,y,.065f,.037f,z+.009f,0x050709);
        }
        for (int i = -2; i <= 2; ++i)
        {
            const float w = round ? std::sqrt(.047f*.047f-.0002f*i*i) : .062f;
            const float h = y+.0135f*i;
            Quad({x-w,h-.006f,z+.008f},{x+w,h-.006f,z+.008f},{x+w,h,z},{x-w,h,z},0x151619,0x494c50);
            Rect(x,h+.002f,w,.002f,z,0x25272a,0x0a0c0d);
        }
        Rect(x+.011f,y,.014f,.005f,z-.003f,0x737475,0x303335);
    }

    void TurnPanel(size_t start, Point at, float angle)
    {
        const XMMATRIX yaw = XMMatrixRotationY(angle);
        const XMFLOAT3 pivot = Body(at);
        const auto centre = XMLoadFloat3(&pivot);
        for (size_t j = start; j < vertices.size(); ++j)
        {
            auto& v = vertices[j];
            const auto delta = XMLoadFloat3(&v.pos)-centre;
            XMStoreFloat3(&v.pos,centre+XMVector3TransformNormal(delta,yaw));
            XMStoreFloat3(&v.normal,XMVector3TransformNormal(XMLoadFloat3(&v.normal),yaw));
        }
    }

    void DoorVent(const s2view::Canopy& g)
    {
        // Fit the outlet between the side window and the instrument hood.
        const float gap = g.leftX-model.eye.x;
        const float x = -std::clamp(.72f*gap,.31f,.39f);
        const float y = dialY+.057f, z = face-.079f;
        const size_t start = vertices.size();
        material = plastic;
        for (float s : {-1.f,1.f})
        {
            const float edge = x+s*.082f;
            Quad({edge,y-.061f,z},{edge+s*.012f,y-.070f,z+.113f},
                 {edge+s*.014f,y+.080f,z+.113f},{edge,y+.067f,z},0x383a3c,0x151619);
        }
        Quad({x-.082f,y-.061f,z},{x+.082f,y-.061f,z},{x+.094f,y-.070f,z+.113f},
             {x-.094f,y-.070f,z+.113f},0x222426,0x404346);
        Rect(x,y+.003f,.082f,.064f,z,0x232629,0x111215);
        Vent(x,y,z-.017f,sport);
        TurnPanel(start,{x,y,z},-.42f);
    }

    void Console()
    {
        // The centre stack stays on the transmission tunnel, tilted up
        // towards the driver. Its controls are independent of wheel travel.
        const float r = std::clamp(.445f*model.eye.x,.121f,.164f);
        const float x = std::max(.235f+r,model.eye.x);
        const size_t start = vertices.size();
        const float y = dialY+(upright ? -.016f : .012f);
        const float z = face-.072f;
        const float width = r-.017f;
        material = plastic;
        for (float s : {-1.f,1.f})
        {
            Quad({x+s*r,y-.062f,z+.015f},{x+s*(r+.026f),y-.043f,face+.055f},
                 {x+s*(r+.009f),.58f,face+.052f},{x+s*(r-.024f),.58f,z-.045f},0x35383b,0x16171a);
            Quad({x,y-.062f,z+.015f},{x+s*r,y-.062f,z+.015f},
                 {x+s*(r+.026f),y-.043f,face+.055f},{x,y-.070f,face+.073f},0x303235,0x434549);
        }
        Quad({x-r,y-.062f,z+.015f},{x+r,y-.062f,z+.015f},
             {x+r-.024f,.58f,z-.045f},{x-r+.024f,.58f,z-.045f},0x232528,0x121316);
        for (float s : {-1.f,1.f}) Vent(x+s*r*.47f,y,z-.008f,sport);
        Rect(x,y+.086f,width,.032f,z-.014f,0x383a3e,0x191a1d);
        Rect(x,y+.086f,width-.003f,.029f,z-.016f,0x090a0d);
        for (int i = -3; i <= 3; ++i)
        {
            float u = x+i*width*.255f;
            Rect(u,y+.085f,width*.117f,.018f,z-.019f,i ? 0x44464a : 0x9a2c20,i ? 0x18191b : 0x471613);
            if (i) Rect(u,y+.081f,.006f,.001f,z-.020f,0xc0ad8e);
            else for (float t : {-1.f,1.f})
                Stroke({u,y+.076f,z-.020f},{u+t*.009f,y+.092f,z-.020f},.002f,0xf6c7ae);
        }
        Rect(x,y+.092f,.009f,.001f,z-.020f,0xf6c7ae);
        for (int i = -1; i <= 1; ++i)
        {
            const float u = x+.60f*width*i;
            Bevel({u,y+.16f,z-.014f},.036f,.031f,-.022f,0x111215,0x545657);
            Ring({u,y+.16f,z-.037f},.031f,0,0x232529,0x0b0d0e,32);
            Rect(u,y+.141f,.0016f,.006f,z-.038f,0xfed48c);
        }
        // Face the controls towards the seat. Rotate the panel together
        // with its switches, their recesses and the local shading normals.
        TurnPanel(start,{x,y,z},upright ? .13f : sport ? .34f : .24f);
    }

    void Cluster(const s2view::Instruments& layout)
    {
        // Preserve the dial order, stagger and radius ratio. Reserve room
        // for the two bezels and the gear window between the gauges.
        const bool reversed = layout.measured ? layout.reversed : sport;
        const float spacing = layout.measured ? std::clamp(layout.separation,1.27f,1.73f) : upright ? 1.53f : 1.36f;
        const float ratio = layout.measured ? std::clamp(layout.ratio,.65f,1.15f) : sport ? .79f : .91f;
        const float r = std::min(.081f,(upright?.190f:.178f)/((1+ratio)*(.5f*spacing+.57f)));
        const float d = std::max(r*(1+ratio)*spacing,1.15f*r*(1+ratio)+.041f);
        const float primary = (reversed?1.f:-1.f)*(.5f*d-.56f*r*(1-ratio));
        const float secondary = primary+(reversed?-d:d);
        const float drop = layout.measured ? std::clamp(layout.drop,-.38f,.49f)*r : 0;
        const float centre = dialY-.53f*drop;
        const float half = .5f*(d+1.15f*r*(1+ratio))+.019f;
        const float outer = half+.038f;
        const float back = face+.073f;
        auto arch = [&](float u, int layer) {
            const float edge = std::pow(std::abs(u),upright?8.f:sport?3.f:4.f);
            const float cut = sport ? .017f*std::exp(-u*u*14.f) : 0;
            const float top = centre-1.15f*r-.020f+cut+.070f*edge;
            switch (layer)
            {
            case 0: return Point{u*outer,dialY-.031f,back+.107f};
            case 1: return Point{u*(outer-.01f),top+.015f,back};
            case 2: return Point{u*(outer-.02f),top,face-.017f+.038f*edge};
            case 3: return Point{u*(outer-.024f),top+.004f,face-.043f+.040f*edge};
            case 4: return Point{u*(outer-.027f),top+.012f,face-.044f+.040f*edge};
            case 5: return Point{u*half,top+.018f,face};
            default: return Point{u*half,dialY+.129f,face};
            }
        };
        constexpr uint32_t col[] = {0x212327,0x44464a,0x373a3d,0x202224,0x111215,0x08090a,0x111215};
        for (int i = -36; i < 36; ++i)
        {
            const float a = i/36.f, b = (i+1)/36.f;
            for (int j = 0; j < 6; ++j)
            {
                material = j<3 ? hide : rubber;
                Quad(arch(a,j),arch(b,j),arch(b,j+1),arch(a,j+1),col[j],col[j+1]);
            }
        }
        for (float s : {-1.f,1.f})
        {
            material = hide;
            for (int j = 0; j < 5; ++j)
            {
                Point a = arch(s,j), b = arch(s,j+1);
                Quad(a,b,{b.x,dialY+.129f,b.z},{a.x,dialY+.129f,a.z},col[j],0x121417);
            }
            // Stalks behind the steering wheel.
            material = plastic;
            const float z = wheelZ+.112f;
            Stroke({0,wheelY+.062f,z},{s*.216f,wheelY+.005f,z},.014f,0x181a1d);
            Rect(s*.197f,wheelY+.009f,.034f,.014f,z-.008f,0x404347,0x101214);
            for (int j = 0; j < 3; ++j)
                Rect(s*(.19f+j*.008f),wheelY+.009f,.001f,.005f,z-.009f,0xa9aba8);
        }
        const float gearX = primary+(reversed?-1.f:1.f)*(.5f*d+.575f*r*(1-ratio));
        const float gearY = centre+.15f*drop-.004f;
        Rect(gearX,gearY,.019f,.027f,face-.006f,0x353639,0x191a1c);
        Rect(gearX,gearY,.017f,.025f,face-.007f,0x030605);
        for (int gear = 0; gear <= 6; ++gear)
        {
            Part(kCockpitLamp);
            auto& lamp = model.parts.back();
            lamp.p[6] = kLampGear;
            lamp.p[7] = float(gear);
            lamp.p[8] = .34f;
            Digit(gear,{gearX,gearY,face-.009f},.033f,sport ? 0xffb03a : 0x9fe5ba);
        }
        Gauge(primary,centre,r,true);
        Gauge(secondary,centre+drop,r*ratio,false);
    }

    void Fit(const s2view::Canopy& g, const s2view::Instruments& layout)
    {
        const float width = .5f*(g.leftX-g.rightX);
        const float rise = g.header.y-g.cowl.y, run = g.header.z-g.cowl.z;
        const float span = g.rearZ-g.header.z;
        const float rake = std::clamp(run/rise,1.f,3.f);
        upright = rake < 1.56f || g.cowl.y > 1.65f*width;
        sport = !upright && (rake > 2.15f || g.topLeft.x-g.topRight.x < 1.46f*width);
        // Keep the eye between the front and rear headers, offset toward
        // the driver's door. Leave headroom for bumps and braking.
        const float reach = std::min(.28f*span,std::clamp(.64f*rise,.21f,.36f));
        model.eye = { .5f*(g.leftX+g.rightX)+.415f*width,
                      std::min(g.roofY-.115f,g.cowl.y+rise*(upright?.61f:.59f)), g.header.z+reach };
        model.pitch = upright ? .128f : sport ? .105f : .116f;
        model.speedFull = 320;
        model.rpmFull = 9000;
        model.shadedTrim = true;
        model.cabinFill = .40f;
        face = std::clamp(.49f+.185f*(run+reach),.666f,.765f);
        dialY = face*(upright?.421f:sport?.395f:.406f);
        wheelZ = face*(upright?.71f:.664f);
        wheelY = dialY*(upright?1.113f:1.027f);
        radius = std::clamp(.19f+.040f*(width-.85f)+(upright?.010f:.003f),.171f,.207f);
        model.dashLight = Body({0,dialY,face-.069f});
        model.dashLightDir = {0,.13f,1};
        model.dashLightColor = sport ? XMFLOAT3{.32f,.107f,.037f} : XMFLOAT3{.078f,.20f,.146f};
        model.dashLightRange = .43f;
        Part(kCockpitStatic);
        model.parts.back().interiorOnly = true;
        Surround(g);
        Part(kCockpitStatic);
        Pad(g);
        Console();
        DoorVent(g);
        Cluster(layout);
        Wheel();
        s2view::AddDriver(model,vertices,indices,g,radius);
        model.valid = true;
    }
};
}

CockpitModel s2view::Build(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                           const Canopy& glass, const Instruments& instruments)
{
    if (!glass.valid) return {};
    Mesh mesh{vertices, indices, {}};
    mesh.Fit(glass,instruments);
    return std::move(mesh.model);
}
