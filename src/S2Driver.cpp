#include "S2DrivingView.h"

#include "CarFinish.h"
#include "S2Canopy.h"

#include <algorithm>
#include <cmath>
#include <initializer_list>

using namespace DirectX;

namespace
{
// Body coordinates in metres, +X left, +Y up, -Z forward. Sleeves use
// the cockpit solver's segment frame (+Y from the joint to its child).
using Vec = XMFLOAT3;
constexpr Vec left{1,0,0}, up{0,1,0}, back{0,0,1};
constexpr uint32_t ink = 0x10151c, suit = 0x202c3b, panel = 0x364557, bone = 0xe4e3d8;
constexpr uint32_t orange = 0xe94e24, leather = 0x191c23, seam = 0x080c10;
// Shared flat material tags in CabinFinish.hlsli.
constexpr uint32_t hide = 0x43420001, rubber = 0x43420002, alloy = 0x43420003;
constexpr uint32_t cloth = 0x43420004, plastic = 0x43420005;

Vec operator+(Vec a, Vec b) { return {a.x+b.x,a.y+b.y,a.z+b.z}; }
Vec operator-(Vec a, Vec b) { return {a.x-b.x,a.y-b.y,a.z-b.z}; }
Vec operator*(Vec a, float t) { return {a.x*t,a.y*t,a.z*t}; }
float Dot(Vec a, Vec b) { return a.x*b.x+a.y*b.y+a.z*b.z; }
Vec Cross(Vec a, Vec b) { return {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x}; }
Vec Unit(Vec a) { return a*(1.f/std::sqrt(std::max(1e-16f,Dot(a,a)))); }

struct Section
{
    Vec centre;
    float width, depth;
    uint32_t colour;
};

struct Driver
{
    CockpitModel& model;
    std::vector<Vertex>& vertices;
    std::vector<uint32_t>& indices;

    void Part(uint32_t kind)
    {
        CockpitPart part;
        part.kind = kind;
        part.mesh.indexStart = static_cast<uint32_t>(indices.size());
        model.parts.push_back(part);
    }

    void VertexAt(Vec p, Vec n, uint32_t rgb, uint32_t material)
    {
        Vertex v{};
        v.pos = p;
        v.normal = n;
        v.color = 0xff000000u | ((rgb >> 16) & 255) | (rgb & 0xff00) | ((rgb & 255) << 16);
        v.texBase = carFinish::kS2InteriorTag;
        v.texSize = material;
        vertices.push_back(v);
    }

    void Triangle(uint32_t a, uint32_t b, uint32_t c)
    {
        const auto& v = vertices[a];
        if (Dot(Cross(vertices[b].pos-v.pos,vertices[c].pos-v.pos),v.normal) < 0.f) std::swap(b,c);
        indices.insert(indices.end(),{a,b,c});
        model.parts.back().mesh.indexCount += 3;
    }

    // Sweep elliptical sections along a seam, limb or bent finger. Rings
    // have independent colours but share the normal across a fabric seam.
    void Sweep(Vec across, uint32_t material, std::initializer_list<Section> sections, int sides = 12)
    {
        const auto* rows = sections.begin();
        const int count = static_cast<int>(sections.size());
        const auto pos = [&](int i, float t) {
            const Vec dir = Unit(rows[std::min(i+1,count-1)].centre-rows[std::max(i-1,0)].centre);
            const Vec v = Unit(Cross(dir,across)), u = Cross(v,dir);
            return rows[i].centre + u*(std::cos(t)*rows[i].width) + v*(std::sin(t)*rows[i].depth);
        };
        for (int i = 0; i+1 < count; ++i)
        {
            const auto first = static_cast<uint32_t>(vertices.size());
            for (int j = 0; j < sides; ++j)
            {
                const float t = j*XM_2PI/sides;
                for (int h : {i,i+1})
                {
                    const Vec p = pos(h,t);
                    const Vec along = pos(std::min(h+1,count-1),t)-pos(std::max(h-1,0),t);
                    const Vec around = pos(h,t+.05f)-pos(h,t-.05f);
                    Vec normal = Unit(Cross(around,along));
                    const Vec radial = p-rows[h].centre;
                    if (Dot(normal,normal) < .99f) normal = Unit(radial);
                    if (Dot(normal,radial) < 0) normal = normal*(-1.f);
                    VertexAt(p,normal,rows[i].colour,material);
                }
            }
            for (int j = 0; j < sides; ++j)
            {
                const auto a = first+2*j, b = first+2*((j+1)%sides);
                Triangle(a,b,a+1);
                Triangle(a+1,b,b+1);
            }
        }
        // Close both ends so the same mesh works through the side windows.
        for (int end : {0,1})
        {
            const int i = end ? count-1 : 0;
            const Vec normal = Unit(rows[i].centre-rows[end ? i-1 : 1].centre);
            const auto first = static_cast<uint32_t>(vertices.size());
            for (int j = 0; j < sides; ++j)
                VertexAt(pos(i,j*XM_2PI/sides),normal,rows[i].colour,material);
            for (int j = 2; j < sides; ++j) Triangle(first,first+j-1,first+j);
        }
    }

    void Patch(Vec a, Vec b, Vec c, Vec d, Vec facing, uint32_t col, uint32_t material)
    {
        const auto first = static_cast<uint32_t>(vertices.size());
        Vec n = Unit(Cross(b-a,d-a));
        if (Dot(n,facing) < 0) n = n*(-1.f);
        for (auto v : {a,b,c,d}) VertexAt(v,n,col,material);
        Triangle(first,first+1,first+2);
        Triangle(first,first+2,first+3);
    }

    // Each glove shares the wheel draw. In this frame u points out of the
    // rim, v follows the rim towards twelve o'clock and z faces the driver.
    void Glove(float sign, float radius)
    {
        const Vec axis = model.wheelAxis, crown{0,axis.z,-axis.y};
        constexpr float angle = .43f;
        const Vec out = left*(sign*std::cos(angle))+crown*std::sin(angle);
        const Vec along = crown*std::cos(angle)-left*(sign*std::sin(angle));
        const auto p = [&](float u,float v,float z) {
            return model.wheelCentre + out*(radius+u) + along*v + axis*z;
        };
        const Vec wrist = p(.024f,-.048f,.088f);
        (sign > 0 ? model.wristL : model.wristR) = wrist-model.wheelCentre;
        Sweep(along,hide,{
            {wrist,.035f,.028f,ink},
            {p(.022f,-.035f,.067f),.041f,.029f,leather},
            {p(.016f,-.014f,.043f),.049f,.030f,leather},
            {p(.024f,-.001f,.024f),.048f,.025f,leather},
            {p(.034f,.003f,.006f),.044f,.017f,ink},
            {p(.033f,.003f,-.006f),.040f,.012f,ink}},16);

        // The fingers curl over the outside and return under the rim.
        // Taper the ulnar side to fit the shorter ring and little fingers.
        for (int i = 0; i < 4; ++i)
        {
            const float size = i==3 ? .85f : i==2 ? .95f : 1.f;
            const float v = .034f-i*.021f;
            const float t = .0118f*size;
            const float arc = -.5f*v*v/radius;
            const auto digit = [&](float u,float z) { return p(arc+u,v,z); };
            Sweep(along,hide,{
                {digit(.031f,.019f),t,t,ink},
                {digit(.038f,.009f),t,t*1.14f,panel},
                {digit(.035f,-.010f),t,t,leather},
                {digit(.021f,-.025f),t,t,ink},
                {digit(.005f,-.030f),t*.96f,t,leather},
                {digit(-.015f*size,-.025f),t*.94f,t*.92f,ink},
                {digit(-.024f*size,-.012f),t*.86f,t*.83f,leather},
                {digit(-.025f*size,-.007f),t*.51f,t*.48f,leather}},10);
            // Reinforced knuckles and raised edge piping.
            Sweep(along,rubber,{
                {digit(.043f,.027f),t*.61f,.003f,orange},
                {digit(.048f,.019f),t*.87f,.005f,orange},
                {digit(.050f,.015f),t*.84f,.005f,panel},
                {digit(.049f,.006f),t*.79f,.003f,ink}},8);
        }
        // The opposing thumb rests inboard of the index finger, on the
        // near face of the rim. Keep the webbing clear of the wheel spoke.
        Sweep(out,hide,{
            {p(.011f,-.029f,.060f),.024f,.018f,ink},
            {p(-.001f,-.013f,.049f),.024f,.021f,leather},
            {p(-.012f,.002f,.038f),.018f,.018f,suit},
            {p(-.013f,.020f,.029f),.015f,.015f,ink},
            {p(-.014f,.024f,.028f),.015f,.015f,leather},
            {p(-.014f,.042f,.025f),.014f,.014f,leather},
            {p(-.013f,.051f,.022f),.010f,.010f,ink},
            {p(-.012f,.054f,.019f),.005f,.005f,ink}});
        Sweep(along,cloth,{
            {p(.024f,-.054f,.101f),.041f,.035f,ink},
            {p(.024f,-.045f,.085f),.043f,.033f,orange},
            {p(.024f,-.042f,.080f),.043f,.033f,bone},
            {p(.024f,-.040f,.077f),.043f,.032f,ink},
            {p(.024f,-.035f,.069f),.041f,.029f,ink}},16);
        // Padded index knuckle, with a binding around the thumb web.
        Sweep(out,hide,{
            {p(.016f,-.016f,.063f),.023f,.009f,suit},
            {p(.016f,.003f,.062f),.028f,.012f,orange},
            {p(.016f,.008f,.060f),.028f,.012f,bone},
            {p(.016f,.011f,.059f),.027f,.012f,suit},
            {p(.019f,.029f,.048f),.025f,.010f,ink},
            {p(.023f,.041f,.032f),.020f,.008f,suit},
            {p(.029f,.042f,.013f),.014f,.005f,ink}});
    }

    void Sleeves(bool l)
    {
        const float u = model.upperLen, f = model.foreLen;
        Part(l ? kCockpitUpperL : kCockpitUpperR);
        Sweep(left,cloth,{
            {{0,-.045f,0},.038f,.038f,suit},
            {{0,-.011f,0},.065f,.067f,panel},
            {{0,.033f,0},.071f,.072f,orange},
            {{0,.043f,0},.070f,.071f,bone},
            {{0,.048f,0},.070f,.070f,suit},
            {{0,.104f,0},.066f,.064f,suit},
            {{0,u*.68f,0},.054f,.055f,suit},
            {{0,u-.054f,0},.051f,.048f,ink},
            {{0,u-.041f,0},.055f,.054f,suit},
            {{0,u-.008f,0},.052f,.050f,suit},
            {{0,u+.023f,0},.044f,.042f,ink},
            {{0,u+.041f,0},.020f,.021f,ink}},14);

        Part(l ? kCockpitForeL : kCockpitForeR);
        Sweep(left,cloth,{
            {{0,-.035f,0},.031f,.031f,ink},
            {{0,-.010f,0},.053f,.052f,suit},
            {{0,.020f,0},.058f,.056f,suit},
            {{0,.042f,0},.056f,.053f,ink},
            {{0,.057f,0},.061f,.060f,panel},
            {{0,.069f,0},.058f,.056f,suit},
            {{0,f*.48f,0},.054f,.052f,suit},
            {{0,f-.110f,0},.049f,.047f,panel},
            {{0,f-.100f,0},.051f,.050f,ink},
            {{0,f-.091f,0},.049f,.048f,suit},
            {{0,f-.074f,0},.046f,.045f,ink},
            {{0,f-.066f,0},.050f,.050f,orange},
            {{0,f-.056f,0},.050f,.050f,bone},
            {{0,f-.050f,0},.050f,.049f,ink},
            {{0,f-.014f,0},.043f,.041f,leather},
            {{0,f+.019f,0},.036f,.034f,leather}},16);
        // Longitudinal sewn panels turn with the forearm, independent
        // of the wheel's rotation about its own column.
        for (float side : {-1.f,1.f})
        {
            const Vec n{side,0,0};
            Patch({side*.058f,.063f,-.020f},{side*.058f,.063f,.015f},
                  {side*.049f,f-.072f,.011f},{side*.049f,f-.072f,-.012f},n,panel,cloth);
            Patch({side*.058f,.063f,-.020f},{side*.059f,.063f,-.016f},
                  {side*.050f,f-.072f,-.009f},{side*.049f,f-.072f,-.012f},n,orange,cloth);
        }
    }

    void Seat()
    {
        Part(kCockpitStatic);
        const Vec eye = model.eye;
        const auto p = [&](float x,float y,float z) { return eye+Vec{x,y,z}; };
        Sweep(left,cloth,{
            {p(0,-.682f,.138f),.201f,.075f,ink},
            {p(0,-.562f,.173f),.211f,.073f,ink},
            {p(0,-.296f,.190f),.234f,.054f,suit},
            {p(0,-.190f,.216f),.247f,.055f,ink},
            {p(0,-.144f,.242f),.200f,.052f,ink},
            {p(0,-.100f,.269f),.134f,.050f,ink},
            {p(0,.026f,.286f),.129f,.053f,panel},
            {p(0,.062f,.293f),.098f,.045f,ink}},16);
        for (float sign : {-1.f,1.f})
            Sweep(left,cloth,{
                {p(sign*.19f,-.630f,.120f),.045f,.124f,ink},
                {p(sign*.21f,-.405f,.170f),.042f,.102f,suit},
                {p(sign*.232f,-.288f,.192f),.047f,.086f,ink},
                {p(sign*.233f,-.190f,.223f),.034f,.062f,ink}});
    }

    void Helmet(float headroom)
    {
        // The visor crosses eye level. Its dark rim, chin bar and the
        // pale crown stay on the same tilting shell.
        const Vec eye = model.eye;
        auto p = [&](float y,float z) { return eye+Vec{0,y,z}; };
        const float top = std::clamp(headroom-.035f,.09f,.133f);
        Sweep(left,plastic,{
            {p(-.139f,.037f),.095f,.121f,ink},
            {p(-.130f,.036f),.109f,.137f,bone},
            {p(-.103f,.032f),.119f,.155f,bone},
            {p(-.085f,.042f),.126f,.148f,orange},
            {p(-.070f,.053f),.130f,.144f,bone},
            {p(-.033f,.060f),.134f,.145f,bone},
            {p(.022f,.062f),.134f,.151f,ink},
            {p(.037f,.062f),.132f,.150f,orange},
            {p(.052f,.062f),.128f,.147f,bone},
            {p(.072f,.062f),.119f,.134f,bone},
            {p(top*.94f,.065f),.072f,.084f,bone},
            {p(top,.065f),.030f,.033f,bone}},28);
        constexpr int slices = 22;
        const auto visor = [&](float a, int j) {
            constexpr float heights[] = {-.065f,-.058f,-.012f,.018f,.027f,.035f};
            return eye + Vec{.139f*std::sin(a),heights[j]+.010f*std::abs(std::sin(a)),
                             .057f-.158f*std::cos(a)};
        };
        constexpr uint32_t colour[] = {seam,0x0d1523,0x20384f,0x496882,ink};
        for (int i = 0; i < slices; ++i)
        {
            const float a = -1.60f+3.20f*i/slices, b = a+3.20f/slices;
            for (int j = 0; j < 5; ++j)
                Patch(visor(a,j),visor(b,j),visor(b,j+1),visor(a,j+1),
                      {std::sin(a),0,-std::cos(a)},colour[j],plastic);
        }
        for (float side : {-1.f,1.f})
        {
            const Vec hinge = eye + Vec{side*.132f,-.006f,.057f};
            Sweep(up,alloy,{
                {hinge,.020f,.020f,ink},
                {hinge+left*(side*.011f),.018f,.018f,0x848b92},
                {hinge+left*(side*.013f),.008f,.008f,ink}});
            for (int i = 0; i < 3; ++i)
            {
                const Vec q = eye + Vec{side*(.011f+.012f*i),-.103f,-.124f+.002f*i};
                Sweep(left,rubber,{{q,.003f,.002f,seam},{q+Vec{side*.006f,-.015f,.005f},.003f,.002f,seam}},6);
            }
        }
    }

    void Occupant(const s2view::Canopy& g)
    {
        Part(kCockpitDriver);
        const Vec hip = model.hip, shoulder = (model.shoulderL+model.shoulderR)*.5f;
        const float width = .5f*(model.shoulderL.x-model.shoulderR.x);
        Sweep(left,cloth,{
            {hip-up*.061f,.163f,.110f,suit},
            {hip+up*.067f,.171f,.128f,ink},
            {hip+up*.126f,.152f,.111f,suit},
            {shoulder-up*.140f,.172f,.126f,suit},
            {shoulder-up*.035f,.198f,.124f,suit},
            {shoulder+up*.026f,width+.038f,.110f,panel},
            {shoulder+up*.059f,.142f,.088f,orange},
            {shoulder+up*.074f,.092f,.079f,ink},
            {model.eye+Vec{0,-.075f,.058f},.078f,.070f,ink}},18);
        for (float sign : {-1.f,1.f})
        {
            const Vec thigh = hip+left*(sign*.094f);
            const Vec knee = thigh + Vec{sign*.026f,.083f,-.393f};
            Sweep(left,cloth,{
                {thigh+back*.105f,.084f,.080f,suit},
                {thigh,.098f,.092f,suit},
                {knee+back*.08f,.077f,.074f,panel},
                {knee,.071f,.066f,ink},
                {knee+Vec{0,-.052f,-.063f},.064f,.059f,suit},
                {knee+Vec{0,-.280f,-.19f},.044f,.044f,ink}});
            // Broad shoulder belts over the suit and down to the lap.
            Sweep(left,cloth,{
                {shoulder+Vec{sign*.125f,.033f,.112f},.032f,.012f,orange},
                {shoulder+Vec{sign*.127f,.078f,.008f},.032f,.012f,orange},
                {shoulder+Vec{sign*.116f,.020f,-.096f},.032f,.012f,orange},
                {shoulder+Vec{sign*.100f,-.063f,-.118f},.032f,.012f,ink},
                {shoulder+Vec{sign*.092f,-.109f,-.125f},.034f,.013f,orange},
                {hip+Vec{sign*.031f,.064f,-.130f},.032f,.014f,ink}},8);
        }
        Helmet(g.roofY-model.eye.y);
    }

    void Fit(const s2view::Canopy& g, float radius)
    {
        // Append both hands to the existing wheel range. No per-finger
        // draw or per-frame mesh update is needed.
        Glove(1,radius);
        Glove(-1,radius);
        const float depth = model.eye.z-model.wheelCentre.z;
        const float width = std::clamp(.24f*(g.leftX-g.rightX)*.5f,.172f,.199f);
        const Vec shoulder = model.eye+Vec{0,-.195f,std::clamp(.50f-depth,-.016f,.038f)};
        model.shoulderL = shoulder+left*width;
        model.shoulderR = shoulder-left*width;
        model.hip = model.eye+Vec{0,-.652f,.036f};
        model.poleL = {.26f,-1,.12f};

        // Reach to the farthest point on the wrist circle in the column
        // plane. Add the maximum displacement of a leaning shoulder.
        const Vec axis = model.wheelAxis;
        const auto radial = [&](Vec v) {
            const Vec r = v-axis*Dot(v,axis);
            return std::sqrt(Dot(r,r));
        };
        const Vec s = model.shoulderL-model.wheelCentre;
        const Vec w = model.wristL;
        const float reach = std::hypot(radial(s)+radial(w),Dot(s-w,axis));
        const Vec lever = model.shoulderL-model.hip;
        const float length = std::max(.611f,reach+.08f*std::hypot(lever.x,lever.y)+.006f);
        model.upperLen = length*.525f;
        model.foreLen = length-model.upperLen;
        Seat();
        Occupant(g);
        Sleeves(true);
        Sleeves(false);
    }
};
}

void s2view::AddDriver(CockpitModel& model, std::vector<Vertex>& vertices,
                       std::vector<uint32_t>& indices, const Canopy& glass, float radius)
{
    Driver{model,vertices,indices}.Fit(glass,radius);
}
