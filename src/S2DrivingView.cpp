#include "S2DrivingView.h"

#include <algorithm>
#include <cmath>

using namespace DirectX;

namespace
{
// Build in metres relative to the driver's eye. Positive X is right,
// Y down and Z forward. The model frame has all three axes reversed.
struct Point
{
    float x, y, z;
};
struct Mesh
{
    std::vector<Vertex>& vertices;
    std::vector<uint32_t>& indices;
    CockpitModel model;

    void Part(uint32_t kind)
    {
        CockpitPart p;
        p.kind = kind;
        p.mesh.indexStart = static_cast<uint32_t>(indices.size());
        model.parts.push_back(p);
    }

    void Quad(Point a, Point b, Point c, Point d, uint32_t rgb, uint32_t lower = 0)
    {
        const auto first = static_cast<uint32_t>(vertices.size());
        const auto vector = [](Point p) { return XMVectorSet(-p.x, -p.y, -p.z, 1); };
        XMVECTOR n = XMVector3Cross(vector(b) - vector(a), vector(d) - vector(a));
        if (XMVectorGetZ(n) < 0) n = -n;
        Vertex v{};
        XMStoreFloat3(&v.normal, XMVector3Normalize(n));
        unsigned i = 0;
        for (auto p : {a, b, c, d})
        {
            const uint32_t col = i++ >= 2 && lower ? lower : rgb;
            v.color = 0xff000000u | ((col >> 16) & 255) | (col & 0xff00) | ((col & 255) << 16);
            XMStoreFloat3(&v.pos, vector(p));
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

    void Gauge(float x, bool speed)
    {
        const int steps = speed ? 8 : 9;
        constexpr float y = .273f, sweep = 4.54f;
        Part(kCockpitStatic);
        Ring({x,y,.724f},.093f,.076f,0x15181e,0x414953);
        Ring({x,y,.723f},.084f,.080f,0xb7bdc2,0x525964);
        Ring({x,y,.722f},.080f,0,0x090d14,0x20262c);
        Part(kCockpitLamp);
        auto& dial = model.parts.back();
        dial.p[6] = kLampAlways;
        dial.p[8] = .25f;
        const Point c{x,y,.721f};
        for (int k = 0; k <= 5*steps; ++k)
        {
            const float a = sweep*(float(k)/(5*steps)-.5f);
            const bool major = k % 5 == 0;
            const uint32_t color = !speed && k >= 39 ? 0xf8442e : 0xe9e5d5;
            Stroke(Polar(c,.075f,a), Polar(c,major?.064f:.070f,a), major?.0029f:.00145f, color);
            if (!major) continue;
            Point label = Polar(c,.051f,a);
            int n = speed ? 40*(k/5) : k/5;
            const float size = speed ? .0115f : .0135f;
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
            const float l = x + (col-1)*.0085f - .0026f;
            Stroke({l+.0026f*a,y+.022f+.0036f*b,.720f},{l+.0026f*d,y+.022f+.0036f*e,.720f},.0012f,0xb9c6d2);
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
        needle.p[0] = -x;
        needle.p[1] = -y;
        needle.p[2] = -.714f;
        needle.p[5] = 1;
        needle.p[6] = sweep;
        needle.p[7] = speed ? model.speedFull : model.rpmFull;
        needle.p[8] = .5f;
        const Point pivot{x,y,.714f};
        Stroke(Polar(pivot,-.014f,-sweep*.5f),Polar(pivot,.068f,-sweep*.5f),.0042f,0xff4021);
        Ring({x,y,.711f},.010f,0,0x53575a,0x141619,24);
    }

    void Wheel()
    {
        Part(kCockpitWheel);
        constexpr Point hub{0,.290f,.466f};
        model.wheelCentre = {0,-hub.y,-hub.z};
        model.wheelAxis = {0,.29f,.957f};
        const auto rim = [&](float angle, float section) {
            const float r = .201f + .0185f*std::cos(section);
            const float y = -r*std::cos(angle), z = .0185f*std::sin(section);
            return Point{r*std::sin(angle),hub.y+.957f*y+.29f*z,hub.z-.29f*y+.957f*z};
        };
        for (int i = 0; i < 96; ++i)
        {
            const float a = XM_2PI*i/96, b = XM_2PI*(i+1)/96;
            constexpr uint32_t shades[] = {0x1e2025,0x141619,0x101217,0x111215,0x101114,0x15191e,
                                            0x2a2d32,0x292d32,0x1d2126,0x16181d,0x16191e,0x20242b};
            for (int j = 0; j < 12; ++j)
            {
                const float f = XM_2PI*j/12, g = XM_2PI*(j+1)/12;
                Quad(rim(a,f),rim(b,f),rim(b,g),rim(a,g), i==0 || i==95 ? 0xf69f26 : shades[j]);
            }
            if (i%2 == 0)
                Stroke(rim(a,4.0f),rim(b,4.0f),.0014f,0xaf4833);
        }
        for (float sign : {-1.f,1.f})
        {
            Quad({sign*.032f,.253f,.466f},{sign*.192f,.258f,.476f},
                 {sign*.192f,.301f,.463f},{sign*.025f,.314f,.450f},0x565960,0x161a21);
            Stroke({sign*.081f,.278f,.455f},{sign*.151f,.276f,.463f},.009f,0x0c1015);
        }
        Ring({0,.290f,.442f},.068f,0,0x212327,0x44484c);
        Ring({0,.290f,.440f},.045f,.041f,0x9ca3aa,0x333942);
        Ring({0,.290f,.439f},.041f,0,0x161719,0x25272a);
        for (int i = 0; i < 6; ++i)
            Ring(Polar({0,.290f,.438f},.054f,i*XM_PI/3),.004f,0,0xb8c3ca,0x282e36,12);
    }

    void Dash()
    {
        Part(kCockpitStatic);
        // Sloped scuttle, padded lip, inset instrument hood and brushed trim.
        Quad({-2,.312f,1.14f},{2,.312f,1.14f},{2,.233f,.746f},{-2,.233f,.746f},0x181e24,0x444955);
        Rect(0,.39f,2,.157f,.745f,0x15181e,0x0d1014);
        Rect(0,.317f,2,.004f,.743f,0x838991,0x303540);
        Rect(0,.324f,2,.0018f,.743f,0xa44b30);
        for (float side : {-1.f,1.f})
        {
            Quad({side*.133f,.167f,.79f},{side*.19f,.17f,.79f},
                 {side*.29f,.253f,.75f},{side*.1f,.253f,.75f},0x454954,0x20232b);
            Quad({side*.177f,.181f,.739f},{side*.265f,.247f,.739f},
                 {side*.265f,.351f,.739f},{side*.177f,.351f,.739f},0x16191e);
            // Slanted windscreen pillars with a separate rubber weather strip.
            Quad({side*.584f,-.5f,.77f},{side*.697f,-.5f,.77f},
                 {side*.87f,.3f,.844f},{side*.746f,.3f,.844f},0x090d11,0x252931);
            Quad({side*.596f,-.5f,.77f},{side*.608f,-.5f,.77f},
                 {side*.773f,.3f,.84f},{side*.761f,.3f,.84f},0x141819,0x31343a);
            Quad({side*.571f,-.5f,.77f},{side*.584f,-.5f,.77f},
                 {side*.746f,.3f,.844f},{side*.733f,.3f,.844f},0x111417);
            for (float pos : {.391f,.554f})
            {
                if (pos > .5f && side < 0) continue;
                Rect(side*pos,.275f,.08f,.037f,.741f,0x646b74,0x20232a);
                Rect(side*pos,.275f,.076f,.033f,.739f,0x090c13);
                for (int k = -2; k <= 2; ++k)
                    Rect(side*pos,.275f+k*.012f,.07f,.0037f,.737f,0x4a5159,0x15181e);
                Rect(side*pos,.275f,.003f,.029f,.736f,0x2b313c);
            }
            // Pad seam and the recessed demister slot behind the binnacle.
            for (int k = 0; k < 44; ++k)
                Rect(side*(.284f+.009f*k),.308f,.0026f,.0008f,.740f,0x79716c);
            Quad({side*.39f,.277f,.952f},{side*.76f,.277f,.952f},
                 {side*.725f,.268f,.918f},{side*.372f,.268f,.918f},0x10141a);
        }
        Rect(0,.264f,.179f,.084f,.738f,0x10151a,0x05080a);
        Quad({-.19f,.17f,.79f},{.19f,.17f,.79f},{.182f,.181f,.736f},{-.182f,.181f,.736f},0x484e59,0x22262e);
        Rect(0,.19f,.18f,.0095f,.735f,0x171b22);
        Rect(.29f,.273f,.016f,.020f,.734f,0x851f18,0x461512);
        Rect(.461f,.377f,.169f,.043f,.739f,0x353942,0x1f2228);
        Rect(.461f,.377f,.164f,.039f,.737f,0x0d1016);
        Ring({.337f,.377f,.732f},.029f,.024f,0x707680,0x242830,32);
        Ring({.337f,.377f,.731f},.024f,0,0x24262a,0x0d1117,32);
        Rect(.337f,.362f,.0015f,.006f,.73f,0xea9a45);
        for (int i = 0; i < 6; ++i)
        {
            const float x = .394f+.039f*i;
            Rect(x,.392f,.017f,.012f,.735f,0x434850,0x13181d);
            Rect(x,.39f,.005f,.0015f,.734f,0xbf9663);
        }
        Rect(.493f,.356f,.117f,.011f,.735f,0x040608);
        Rect(.493f,.356f,.106f,.001f,.733f,0x695346);
        Stroke({.29f,.26f,.732f},{.281f,.281f,.732f},.002f,0xe68c70);
        Stroke({.29f,.26f,.732f},{.299f,.281f,.732f},.002f,0xe68c70);
        Stroke({.281f,.281f,.732f},{.299f,.281f,.732f},.002f,0xe68c70);
        Rect(0,.273f,.019f,.029f,.718f,0x05070a);
        for (int gear = 0; gear <= 6; ++gear)
        {
            Part(kCockpitLamp);
            auto& lamp = model.parts.back();
            lamp.p[6] = kLampGear;
            lamp.p[7] = float(gear);
            lamp.p[8] = .45f;
            Digit(gear,{0,.273f,.715f},.035f,0xff9632);
        }
        Gauge(-.105f, false);
        Gauge(.105f, true);
        Wheel();
    }
};
}

CockpitModel s2view::Build(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices)
{
    Mesh mesh{vertices, indices, {}};
    mesh.model.pitch = .058f;
    mesh.model.speedFull = 320;
    mesh.model.rpmFull = 9000;
    mesh.model.valid = true;
    mesh.Dash();
    return std::move(mesh.model);
}

XMFLOAT4X4 s2view::Frame(const DrawItem& body, CabinSeat seat)
{
    const auto& c = body.cabin;
    const bool known = c.y > c.x && c.w > 0;
    const float x = seat == CabinSeat::Centre ? 0.f : .34f*(known ? c.w : 1.f);
    const float y = known ? c.x + .68f*(c.y-c.x) : 1.20f;
    const float z = known ? c.z - .35f : .05f;
    XMFLOAT4X4 out;
    XMStoreFloat4x4(&out, XMMatrixTranslation(x,y,z) * XMLoadFloat4x4(&body.world));
    return out;
}
