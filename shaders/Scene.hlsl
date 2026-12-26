// Scene pass: writes color (SV_Target0), motion vectors (SV_Target1) and reversed-Z depth.
// Matrices use the row-vector convention (mul(v, M)), same as DirectXMath and Streamline.

#include "FinishRoles.hlsli"
#include "RoadBounce.hlsli"

cbuffer FrameCB : register(b0)
{
    row_major float4x4 g_viewProj;      // current frame, no jitter
    row_major float4x4 g_prevViewProj;  // previous frame, no jitter
    row_major float4x4 g_invViewProj;   // inverse of g_viewProj
    float3 g_cameraPos;
    float  g_time;
    float3 g_sunDir;                    // direction towards the sun
    float  g_fogDensity;
    float3 g_fogColor;
    float  g_textureFilter;             // 1 = bilinear inside atlas materials, 0 = nearest
    float3 g_skyTop;
    float  g_skyRow;                    // first atlas row of the sky panorama, 0 = gradient
    float2 g_jitterClip;                // sub-pixel jitter in clip units
    float2 g_renderSize;
    float  g_unlit;                     // 1 = textures as they are (original look)
    float  g_rtShadows;                 // 1 = ray-traced sun shadows
    float  g_shadowStrength;
    float  g_hdTextures;                // 1 = HD texture pack where the material has one
    float  g_reflections;               // 1 = ray-traced reflections (RT variant only)
    float  g_wetness;                   // 0..1 rain: water film on ground faces (0 = dry, no road reflections)
    float  g_glass;                     // 1 = glass look: car windows and building panes as tinted glass
    float  g_skyDetail;                 // 0 = the painted sky as it is, 1 = HD day sky (SkyCloudDetail); was a pad
    // The row above is shared with feat/rt-reflections (same names, same place): g_wetness comes
    // from the Environment (only rain raises it); g_reflections and g_glass stay 0 here.
    // Lighting / weather (src/Environment.cpp; identity values at noon in clear weather).
    float3 g_sunColor;                  // lit model: main directional light (sun, or the moon)
    float  g_lightBlend;                // 0 = original unlit textures (day), 1 = lit model
    float3 g_ambient;                   // lit model: sky light
    float  g_rain;                      // 0..1 rain intensity
    float3 g_skyTint;                   // multiplies the sky panorama
    float  g_stars;
    float3 g_skyGlow;                   // horizon glow, strongest towards the sun
    float  g_skyFog;                    // 0..1 panorama hidden in the fog colour (clouds, fog, rain)
    float3 g_moonDir;
    float  g_moon;                      // moon disc brightness
    float3 g_rainDir;                   // unit, towards where the rain comes from (sky-visibility ray)
    float  g_emissiveGain;              // lit lamp faces: extra emission
    float4 g_wetLook;                   // x darkening, y sheen placeholder, z puddle frequency (1/m), w puddle contrast
    float4 g_lampLook;                  // x falloff k, y n.l exponent, z highlight power, w wet gloss
    float4 g_streakLook;                // wet-road lamp reflections: x gain, y lobe along, z lobe across (rad), w distance (m)
    float4 g_envLook;                   // x sky-visibility ray on, y its length (m), z beam scatter gain, w shadow-ray threshold
    float4 g_miscLook;                  // x lit-face saturation, y sky desaturation (clouds), zw spare
    float4 g_wheelRows[kArchSlots * 2];
    float3 g_sunTrue;                   // towards the sun, also below the horizon (sky, moon phase)
    float  g_skyModel;                  // weight of the analytic sky over the painted one (0 = original day)
    float3 g_sunDisc;                   // sun disc colour * brightness (0 = not drawn)
    float  g_moonLit;                   // lit fraction of the moon
    float3 g_fogBase;                   // the track's fog colour (directional fog)
    float  g_fogDirectional;            // 0..1 fog colour taken from the sky towards each pixel
    float4 g_celestialX;                // xyz: world -> celestial sphere, row 0; w: faint stars washed out
    float4 g_celestialY;                // row 1; w: moon disc radius (rad)
    float4 g_celestialZ;                // row 2; w: moon by day (0 night .. 1 day)
    float4 g_skyLook;                   // x star density, y Milky Way, z twinkle, w moon halo
    float4 g_skyLook2;                  // x sun disc radius (rad), y moon brightness at night, z by day, w spare
    uint4  g_skyline[32];               // panorama skyline row per column, 8 bits each (Environment::SetSkyline)
    // Rain on the car glass (feat/cockpit; the intensity is g_rain above, from the Environment):
    // wiper timing shared by all cars (half sweep and pause, s), and per car model (g_extra.x) the
    // wipers: [0] pivot A xyz, outer radius; [1] pivot B xyz, inner radius; [2] windscreen normal
    // xyz, signed sweep (rad); [3] parked blade direction xyz, wiper count (model space).
    float  g_wiperHalf;
    float  g_wiperPause;
    float  g_windowLights;              // lit windows at night (look windowLights; was a pad)
    float  g_poolIntensity;             // fixture pools beyond the light list (look poolIntensity; was a pad)
    float4 g_wipers[32];
    // Animated crowd (pattern 9 spectators, tools/crowd3d.py; Renderer::Render), after the cockpit's.
    float4 g_crowd;                     // x time (s), y previous frame's time, z cars, w 1 = animate
    float4 g_crowdCars[8];              // xyz the cars nearest to the camera (world), this frame
    float4 g_crowdPrevCars[8];          // the same cars, previous frame (motion vectors)
    float4 g_materialLook;             // x: tagged paving relief, y: other ground relief
    // Waterfalls (pattern 10 / 11, Water.hlsli; Renderer WaterfallSettings): x 1 = procedural water
    // (0 = the original's frame 0, no pool), y flow speed, z foam, w ripples / streak relief.
    float4 g_water;
    // Flipbooks (tools/flipbook.py, src/Flipbook.h): x 1 = animated textures run their frames as the
    // original (0 = frame 0, --no-anim). y 1 = the sky pass draws the scene's screen backdrop (IScene::Backdrop),
    // z, w the u range of its 4:3 core.
    float4 g_anim;
    // x: how far the scene is drawn (m along the view axis; 0 = everything). Screamer 1's DETAIL (S1-072 increment 3b).
    float4 g_view; // y is the scenery clock, z the normalized S1 phase (negative for stepped playback)
    float4 g_mirrorCentre, g_mirrorSides;
};

#include "WheelArch.hlsli"

cbuffer ObjectCB : register(b1)
{
    row_major float4x4 g_world;
    row_major float4x4 g_prevWorld;
    float4 g_tint;
    float4 g_surface;                   // x = clear-coat reflection strength of the draw (car paint),
                                        // yzw = cabin behind its glass: beltline y, roof y,
                                        // seat-back z + 10 * half width in cm (see CarCabin)
    float4 g_extra;                     // x = -2 for static track draws with ground relief
                                        // car glass: x = car model, y = wiper cycle time (s, < 0 parked),
                                        // z = rain flow offset (m), w = speed 0..1
    float4 g_roadBounce;                // xyzw = night road light RGB, ground height
};

// Local lights: car lamps of the cars nearest to the camera (src/Environment.cpp,
// LocalLightConstants), root CBV b2 (pixel shader).
#define MAX_LOCAL_LIGHTS 16
#define MAX_FOG_BANKS 8
#define MAX_POOL_LIGHTS 24
cbuffer LightCB : register(b2)
{
    uint   g_lightCount;
    float  g_lightShadows;                      // 1 = ray-traced shadows
    uint   g_bankCount;                         // fog banks below (src/Environment.cpp, FillFogBanks)
    float  g_bankInvHeight;                     // 1 / their half height (m)
    float4 g_lightPosRange[MAX_LOCAL_LIGHTS];   // origin (world), range (m)
    float4 g_lightDirCos[MAX_LOCAL_LIGHTS];     // axis, cos of the outer cone angle
    float4 g_lightColorCos[MAX_LOCAL_LIGHTS];   // colour * intensity, cos of the inner cone angle
    float4 g_lightParams[MAX_LOCAL_LIGHTS];     // x lens glow radius, y lens glow gain, z kind (0 head,
                                                // 1 brake / tail, 2 exhaust), w shadow and lens flags
    float4 g_lightMedium[MAX_LOCAL_LIGHTS / 4]; // fog density between the camera and each light
    float4 g_bankCenter[MAX_FOG_BANKS];         // xyz centre, w density there (1/m)
    float4 g_bankAxis[MAX_FOG_BANKS];           // xy long axis (x, z), z 1 / along, w 1 / across (m)
    uint   g_poolCount;                         // fixture pools (street lamps, floodlights): no shadows
    float  g_paintedLight;                       // lighting already present in the night texture
    float2 g_poolPad;
    float4 g_poolPosRange[MAX_POOL_LIGHTS];     // origin, range (m)
    float4 g_poolDirCos[MAX_POOL_LIGHTS];       // axis, cos of the outer cone angle
    float4 g_poolColorCos[MAX_POOL_LIGHTS];     // colour * intensity, cos of the inner cone angle
    float4 g_lightScatter;                      // beams' look for Effects.hlsl (FrameCB here)
    float4 g_highBeam;                          // gain, range, cos outer, cos inner
};
Texture2D<float> g_beamDepth : register(t9);    // raster shadow tiles, indexed by lamp

// Fixture pools: street lamps and floodlights beyond the light list, as plain spots (the same
// cone, window and falloff as LocalLights, no shadow ray, highlight, beam or wet streak).
float3 PoolLights(float3 p, float3 n)
{
    float3 sum = 0.0;
    [loop] for (uint k = 0; k < g_poolCount; ++k)
    {
        const float4 pr = g_poolPosRange[k];
        const float3 d = pr.xyz - p;
        const float dist = length(d);
        if (dist > pr.w) continue;
        const float3 l = d / max(dist, 1e-4);
        const float ndl = dot(n, l);
        if (ndl <= 0.0) continue;
        const float cone = smoothstep(g_poolDirCos[k].w, g_poolColorCos[k].w, dot(-l, g_poolDirCos[k].xyz));
        const float x = dist / pr.w;
        float window = saturate(1.0 - x * x * x * x);
        window *= window;
        sum += g_poolColorCos[k].rgb * (cone * window / (1.0 + g_lampLook.x * x * x) * pow(ndl, g_lampLook.y));
    }
    return sum;
}

float LightMedium(uint k)
{
    return g_lightMedium[k >> 2][k & 3u];
}

// Fog banks (src/FogBanks.h): optical depth along o + d t, t in [0, T], d unit length. Each bank
// is the density sigma (1 - q)^3 inside an ellipsoid (q the squared normalised distance): in its
// normalised frame |q(t)|^2 = A t^2 + 2 B t + C, and along the chord (s = -1..1) 1 - |q|^2 =
// k (1 - s^2), so the integral is sigma k^3 w [s - s^3 + 3/5 s^5 - 1/7 s^7]. Same as
// FogBankDepth on the CPU (checked against a numerical integral by --env-dump).
float FogBankDepth(float3 o, float3 d, float T)
{
    float tau = 0.0;
    [loop] for (uint b = 0; b < g_bankCount; ++b)
    {
        const float4 c = g_bankCenter[b];
        const float4 ax = g_bankAxis[b];
        const float3 q = o - c.xyz;
        const float3 qn = float3((q.x * ax.x + q.z * ax.y) * ax.z, q.y * g_bankInvHeight, (q.z * ax.x - q.x * ax.y) * ax.w);
        const float3 dn = float3((d.x * ax.x + d.z * ax.y) * ax.z, d.y * g_bankInvHeight, (d.z * ax.x - d.x * ax.y) * ax.w);
        const float A = max(dot(dn, dn), 1e-12);
        const float B = dot(qn, dn);
        const float k = 1.0 - (dot(qn, qn) - B * B / A);
        if (k <= 0.0) continue;
        const float w = sqrt(k / A);
        const float tMid = -B / A;
        const float s1 = clamp(-tMid / w, -1.0, 1.0), s2 = clamp((T - tMid) / w, -1.0, 1.0);
        if (s2 <= s1) continue;
        const float a1 = s1 * s1, a2 = s2 * s2;
        const float g1 = s1 * (1.0 + a1 * (-1.0 + a1 * (0.6 - a1 / 7.0)));
        const float g2 = s2 * (1.0 + a2 * (-1.0 + a2 * (0.6 - a2 / 7.0)));
        tau += c.w * k * k * k * w * (g2 - g1);
    }
    return tau;
}

// Texture atlas in the Screamer .MLB layout: material texels are addressed linearly,
// texel(u, v) = base + v * 256 + u, over an image 256 texels wide.
Texture2D<float4> g_atlas : register(t0);
Texture2D<float4> g_hdAtlas : register(t4);        // upscaled textures (tools/hd_textures.py), 5 mips
StructuredBuffer<uint4> g_hdRects : register(t5);  // x, y, w, (h | material class << 16)
SamplerState g_aniso : register(s0);
// Contributed content packs (src/ContentPack.*, pattern 7): one layer per texture, full mips.
Texture2DArray<float4> g_packTex : register(t6);
Texture2D<float4> g_skyHd : register(t8); // HD sky (tools/s1_sky.py), menu backdrop or null descriptor
SamplerState g_wrap : register(s1); // anisotropic, wrapping (tiling UVs)

struct VSIn
{
    float3 pos     : POSITION;
    float3 normal  : NORMAL;
    float2 uv      : TEXCOORD0;
    float4 color   : COLOR0;
    uint   pattern : PATTERN;
    uint   texBase : TEXBASE;
    uint   texSize : TEXSIZE;
};

struct VSOut
{
    float4 svPos    : SV_Position;
    float4 curClip  : TEXCOORD0;
    float4 prevClip : TEXCOORD1;
    float3 worldPos : TEXCOORD2;
    float2 uv       : TEXCOORD3;
    nointerpolation float emissive : EMISSIVE; // lit lamp faces: extra emission (emissive draw)
    nointerpolation float fade : FADE;         // coverage of an emissive draw (dithered)
    nointerpolation float cabin : CABINLIGHT;  // > 0 = cockpit part (g_extra.w < 0): its share of the instrument fill
    float3 normal   : NORMAL;
    float4 color    : COLOR0;
    float4 damage   : DAMAGE;     // car damage (Damage.hlsli): scuff, crack, darkening, 1 = deformed draw
    float3 objPos   : OBJPOS;     // rest position in model space (damage patterns)
    float3 restNormal : RESTNORMAL; // undeformed normal, world space (dent relief)
    nointerpolation uint damageFlags : DAMAGEFLAGS;
    nointerpolation uint pattern : PATTERN;
    nointerpolation uint material : MATERIAL; // HD material index + 1, 0 = none
    nointerpolation uint shade : SHADE;       // 1 = texture times vertex colour (baked shading)
    nointerpolation uint texBase : TEXBASE;
    nointerpolation uint texSize : TEXSIZE;
    nointerpolation float2 refl : REFLECT; // x = clear coat of the draw, y = 1 on glass (pattern bit 15)
    // Terrain blend (tools/terrain_blend.py): layer of a blended ground triangle (colour G, the
    // same on its corners; 0 = none) and the share of the neighbouring material (colour R).
    nointerpolation uint blendLayer : BLENDLAYER;
    float blendShare : BLENDSHARE;
    nointerpolation uint flipbook : FLIPBOOK; // animated texture: its table pointer + 1 (0 = none)
};

struct PSOut
{
    float4 color  : SV_Target0;
    float2 motion : SV_Target1;
};

#include "Damage.hlsli"
#include "FrontLamp.hlsli"
#include "RearLamp.hlsli"

// ---- Animated crowd (pattern 9, tools/crowd3d.py) -----------------------------------------------
// The spectators are part of the static track mesh. Their pose comes from per-vertex data in the
// fields flat faces do not use: texBase = the figure's anchor (its lowest point; or the centre
// of two people holding a banner) relative to the vertex, texSize = the limb's pivot (shoulder,
// neck), both in steps of 1/512 m (x, z) and 1/256 m (y); uv.x and uv.y = integers (exact in a
// float): limb, behaviour, standing, yaw (128 steps), seed; the arm's rest direction (octahedral)
// and cloth weights. Idle sway, occasional arm raises, clapping, waving, flags and scarves in the
// wind; the cheer level rises with the nearest car (g_crowdCars): arms up, jumps, heads follow
// the car. crowd3d.pose() is the same maths on the CPU (previews, checks): keep them in step.
// Only the rasterised position moves: worldPos and the normal stay the rest pose, which is what
// the BLAS holds (sun shadows and reflections of a spectator are its rest pose).
static const uint kPatternCrowd = 9u;
static const uint kPatternMirror = 8u; // Shared by VS material flags and the reflection pixel shader.
static const uint kPatternWaterfall = 10u; // falling water (tools/waterfalls.py, Water.hlsli)
static const uint kPatternPool = 11u;      // plunge pool at its foot

uint CrowdHash(uint x)
{
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    x ^= x >> 16;
    return x;
}

float CrowdRand(uint seed, uint k)
{
    return float(CrowdHash(seed * 16u + k) >> 8) * (1.0 / 16777216.0);
}

float CrowdSmooth(float e0, float e1, float x) // smoothstep, also with e0 > e1
{
    const float t = saturate((x - e0) / (e1 - e0));
    return t * t * (3.0 - 2.0 * t);
}

float3 CrowdRotate(float3 v, float3 axis, float angle) // Rodrigues, axis unit
{
    float s, c;
    sincos(angle, s, c);
    return v * c + cross(axis, v) * s + axis * dot(axis, v) * (1.0 - c);
}

float3 CrowdOffset(uint u, bool signedY)
{
    return float3((float(u & 2047u) - 1024.0) / 512.0, (float((u >> 11) & 1023u) - (signedY ? 512.0 : 0.0)) / 256.0,
                  (float(u >> 21) - 1024.0) / 512.0);
}

float3 CrowdOctDecode(uint bits)
{
    const float x = float(bits & 63u) / 63.0 * 2.0 - 1.0;
    const float z = float((bits >> 6) & 63u) / 63.0 * 2.0 - 1.0;
    const float y = 1.0 - abs(x) - abs(z);
    float3 v = float3(x, y, z);
    if (y < 0.0) v.xz = float2((1.0 - abs(z)) * (x >= 0.0 ? 1.0 : -1.0), (1.0 - abs(x)) * (z >= 0.0 ? 1.0 : -1.0));
    return normalize(v);
}

// Cheer level 0..1 of an anchor (world) and the direction it looks at, from the cars.
float CrowdCheer(float3 anchor, uint seed, bool prev, out float3 look)
{
    const float reach = 55.0 + 45.0 * CrowdRand(seed, 1u);
    float c = 0.0;
    look = float3(0.0, 0.0, 0.0);
    const uint n = min(uint(g_crowd.z), 8u);
    for (uint k = 0u; k < n; ++k)
    {
        const float3 v = (prev ? g_crowdPrevCars[k].xyz : g_crowdCars[k].xyz) - anchor;
        const float d = length(v);
        const float ck = CrowdSmooth(reach, 8.0, d);
        c = max(c, ck);
        look += v / max(d, 1.0) * (ck * ck);
    }
    return c * (0.7 + 0.3 * CrowdRand(seed, 2u));
}

// Pose of a spectator vertex (model space) at this frame's time or the previous frame's.
float3 CrowdPose(float3 p, float3 n, float2 uv, uint texBase, uint texSize, bool prev)
{
    const float t = prev ? g_crowd.y : g_crowd.x;
    const float twoPi = 6.2831853;
    const uint a = uint(uv.x + 0.5), b = uint(uv.y + 0.5);
    const float3 B = p + CrowdOffset(texBase, false) * float3(1.0, -1.0, 1.0);
    const float3 S = p + CrowdOffset(texSize, true);
    const uint limb = a & 7u, beh = (a >> 3) & 7u, seed = a >> 14;
    const bool standing = ((a >> 6) & 1u) != 0u;
    const float yaw = float((a >> 7) & 127u) * (twoPi / 128.0);
    const float3 F = float3(sin(yaw), 0.0, cos(yaw)), R = float3(cos(yaw), 0.0, -sin(yaw));
    const float3 up = float3(0.0, 1.0, 0.0);
    float r[16];
    [unroll] for (uint k = 0u; k < 16u; ++k) r[k] = CrowdRand(seed, k);
    float4x4 world = g_world;
    if (prev) world = g_prevWorld;
    float3 lookW;
    const float c = CrowdCheer(mul(float4(B, 1.0), world).xyz, seed, prev, lookW);
    const float3 look = mul((float3x3)world, lookW); // world -> model (the draw's rotation)
    float3 q = p;
    // Cloth (flags, scarves, banners): along its own normal, both sides together.
    const float cw = float((b >> 12) & 31u) / 31.0, cp = float((b >> 17) & 31u) / 31.0;
    const float cs = ((b >> 22) & 1u) != 0u ? -1.0 : 1.0;
    q += n * (cs * cw * (0.05 + 0.06 * c) * sin(twoPi * (1.1 + 0.6 * r[3] + 1.2 * c) * t + cp * twoPi * 1.5 + twoPi * r[4]));
    if (limb == 1u || limb == 2u) // arms: clap (about up), raise (towards a V above the head), wave (about F)
    {
        const float side = limb == 1u ? -1.0 : 1.0;
        const float3 A = CrowdOctDecode(b & 4095u);
        const bool raised = A.y > 0.55;
        const float cyc = t / (13.0 + 15.0 * r[5]) + r[6];
        const float f = frac(cyc);
        float idle = 0.0;
        if (f < 0.14)
        {
            const float sn = sin(min(f / 0.14, 1.0) * 3.14159265);
            idle = sn * sn;
        }
        if (((uint(floor(cyc)) + seed) & 1u) != (limb == 1u ? 1u : 0u)) idle = 0.0;
        const float upW = saturate(c * 1.5 - 0.25 * r[7]) * (r[8] < 0.8 ? 1.0 : 0.4);
        const float pump = 1.0 - 0.16 * c * (0.5 + 0.5 * sin(twoPi * (1.8 + 0.6 * r[9]) * t + twoPi * r[10]));
        float w = 0.0, clap = 0.0, wave = 0.0;
        if (beh == 0u) // calm
        {
            w = max(idle, upW) * pump;
            if (raised) wave = 0.18 * c * sin(twoPi * 1.6 * t + twoPi * r[10]);
        }
        else if (beh == 5u) // still (seated, hands on the lap)
        {
            w = upW * 0.75 * pump;
        }
        else if (beh == 1u) // clapper: bursts, continuous while cheering
        {
            const float burst = frac(t / (7.0 + 5.0 * r[5]) + r[6]);
            const float gate = CrowdSmooth(0.0, 0.04, burst) * CrowdSmooth(0.38, 0.32, burst);
            clap = 0.24 * max(gate, saturate(2.0 * c)) * (0.5 + 0.5 * sin(twoPi * (2.2 + 0.6 * r[9]) * t + twoPi * r[10]));
            w = upW * 0.85;
        }
        else if (beh == 2u) // waver: the raised arm waves
        {
            if (raised) wave = (0.32 + 0.25 * c) * sin(twoPi * (1.1 + 0.4 * r[9] + 0.9 * c) * t + twoPi * r[10]);
            else w = upW;
        }
        else if (beh == 3u) // flag
        {
            if (raised) wave = (0.45 + 0.2 * c) * sin(twoPi * (0.55 + 0.25 * r[9] + 0.5 * c) * t + twoPi * r[10]);
            else w = upW * 0.6;
        }
        float3 v = q - S;
        v = CrowdRotate(v, up, side * clap);
        const float3 tgt = normalize(up + R * (side * (0.25 + 0.35 * r[11])) + F * 0.15);
        const float3 ax = cross(A, tgt);
        const float s = length(ax);
        if (s > 1e-4) v = CrowdRotate(v, ax / s, w * atan2(s, dot(A, tgt)));
        v = CrowdRotate(v, F, wave);
        q = S + v;
    }
    else if (limb == 4u) // head: looks around, follows the cars while cheering, nods
    {
        const float lf = dot(look, F), lr = dot(look, R);
        const float target = (abs(lf) + abs(lr) > 1e-6) ? clamp(atan2(lr, lf), -1.1, 1.1) : 0.0;
        const float idle = 0.3 * sin(twoPi * t / (9.0 + 6.0 * r[12]) + twoPi * r[13]);
        const float psi = idle + (target - idle) * saturate(1.6 * c);
        float3 v = q - S;
        v = CrowdRotate(v, R, 0.10 * c * sin(twoPi * 2.0 * t + twoPi * r[14]));
        v = CrowdRotate(v, up, psi);
        q = S + v;
    }
    // Whole body (or banner group): sway about the feet / the seat, lean in, bounce.
    const float3 piv = B + up * (standing ? 0.05 : 0.45);
    const float al = (0.022 + 0.035 * c) * sin(twoPi * t / (3.2 + 2.5 * r[15]) + twoPi * r[0]);
    const float be = (0.014 + 0.03 * c) * sin(twoPi * t / (4.1 + 2.5 * r[3]) + twoPi * r[7]) + 0.04 * c;
    float3 v = q - piv;
    v = CrowdRotate(v, R, be);
    v = CrowdRotate(v, F, al);
    q = piv + v;
    q.y += c * (standing ? 0.05 + 0.07 * r[11] : 0.025) *
           pow(abs(sin(3.14159265 * (1.6 + 0.5 * r[12]) * t + twoPi * r[13])), 1.5);
    return q;
}

VSOut VSMain(VSIn i, uint vertexId : SV_VertexID)
{
    VSOut o;
    // Car damage (Damage.hlsli): the draw's own deformed copy of its vertices, if it has one.
    const float3 restPos = i.pos, restNormal = i.normal;
    float3 prevPos;
    const DamageVertex dv = DeformVertexInput(vertexId, i.pos, prevPos, i.normal);
    float4 wp = mul(float4(i.pos, 1.0), g_world);
    float4 pwp = mul(float4(prevPos, 1.0), g_prevWorld);
    float4 cwp = wp; // rasterised position: the rest pose, or a spectator's pose (pattern 9)
    if ((i.pattern & 0xFFu) == kPatternCrowd && g_crowd.w > 0.5)
    {
        cwp = mul(float4(CrowdPose(i.pos, i.normal, i.uv, i.texBase, i.texSize, false), 1.0), g_world);
        pwp = mul(float4(CrowdPose(prevPos, i.normal, i.uv, i.texBase, i.texSize, true), 1.0), g_prevWorld);
    }
    o.curClip = mul(cwp, g_viewProj);
    o.prevClip = mul(pwp, g_prevViewProj);
    o.svPos = o.curClip;
    o.svPos.xy += g_jitterClip * o.curClip.w;
    if ((dv.flags & kDamageHidden) != 0u) o.svPos = DamageCulledPosition(); // broken lamp: not drawn
    o.worldPos = wp.xyz;
    o.uv = i.uv;
    // Emissive draws (lit lamps, src/ScreamerScene.cpp): tint.w > 1 = extra emission tint.w - 1,
    // coverage tint.x (tail lights fade in with the headlights, dithered). Their faces are
    // textured, so the colour multiply below leaves them as they are.
    // The time trial's ghost car (src/Ghost.cpp, kDrawGhost): tint.w < 0 = coverage -tint.w,
    // dithered the same way (a translucent car once the upscaler resolves it).
    o.emissive = max(g_tint.a - 1.0, 0.0);
    o.fade = g_tint.a > 1.0 ? g_tint.r : (g_tint.a < 0.0 ? -g_tint.a : 1.0);
    o.cabin = saturate(-g_extra.w); // cockpit parts: 1 (version-1 cockpits), 0.4 (version 2, lit by their instruments)
    o.normal = mul(float4(i.normal, 0.0), g_world).xyz;
    o.color = i.color * (g_tint.a < 0.0 ? float4(g_tint.rgb, 1.0) : g_tint);
    o.damage = dv.amount;
    o.objPos = restPos;
    o.restNormal = mul(float4(restNormal, 0.0), g_world).xyz;
    o.damageFlags = dv.flags;
    o.pattern = i.pattern & 0xFFu;
    // Only the optional pause inset has a mirror mask. Use the same
    // undeformed side and cockpit classification as the reflection ray.
    if (g_mirrorCentre.z > 0.0)
    {
        const float mirror = o.cabin > 0 ? 1.0 : (restPos.x > 0 ? 2.0 : 4.0);
        if (o.pattern != kPatternMirror || mirror != g_mirrorCentre.z)
            o.svPos = DamageCulledPosition();
    }
    o.material = (i.pattern >> 16) & 0x1FFFu;
    // Exact surface tag 4: car tags 6/7 also set bit 31 but are not terrain.
    const bool blend = (i.pattern >> 29) == 4u && o.pattern == 5u;
    o.blendLayer = blend ? uint(i.color.g * 255.0 + 0.5) : 0u;
    o.blendShare = blend ? i.color.r : 0.0;
    o.shade = (i.pattern >> 14) & 1u;
    o.texBase = i.texBase;
    o.texSize = i.texSize;
    // Reconstructed car liners and the underbody are not clear-coated paint.
    const bool carMatte = (i.pattern >> 29) == 7u || o.pattern == kPatternMirror;
    // Shaded cockpit trim carries tunnel cover in the clear-coat slot.
    o.refl = float2(carMatte || FinishInterior(g_extra.x) ? 0.0 : g_surface.x, float((i.pattern >> 15) & 1u));
    // Flipbook mark (tools/flipbook.py): colour alpha 253 on an atlas face without baked shading.
    const uint4 c8 = uint4(round(i.color * 255.0));
    o.flipbook = ((o.pattern == 5u || o.pattern == 6u) && o.shade == 0u && c8.a == 253u)
                     ? (c8.r | (c8.g << 8) | (c8.b << 16)) + 1u : 0u;
    // Depth layer (pattern bits 8..13): surfaces lying on the same plane, which the original
    // resolved by drawing order, are pulled towards the camera by a tiny relative amount
    // (reversed Z: larger is nearer). The geometry does not move, so no cracks open.
    const uint layer = (i.pattern >> 8) & 0x3Fu;
    o.svPos.z *= 1.0 + float(layer) * 2e-5;
    return o;
}

float4 AtlasTexel(uint base, int2 t)
{
    uint addr = base + uint(t.y) * 256u + uint(t.x);
    // Rows past 16383 continue in the next 256-wide page (streamed course stages, Staged.h);
    // a single track's atlas is page 0 and reads as before.
    uint row = addr >> 8;
    return g_atlas.Load(int3((addr & 255u) + (row >> 14) * 256u, row & 16383u, 0));
}

// ---- Flipbooks: the original's animated scenery textures (tools/flipbook.py) -------------------
// The original picks the frame of a multi-frame material as frame_count x phase >> 14, phase =
// the game's global animation clock & 0x3FFF, the clock 65535 x a sawtooth advancing 0.3 per second
// (every animated texture runs through its frames 1.2 times a second). The exporter's table row
// holds each frame's texBase - frame 0's; ptr = vertex colour RGB: row - texBase / 256 (16 bits),
// frame count - 1 (8 bits). The HD pack stores the same sequence after frame zero.
struct FlipbookPair
{
    uint first, second;
    float weight;
};

FlipbookPair FlipbookFrames(uint ptr)
{
    FlipbookPair frames = (FlipbookPair)0;
    if (g_anim.x < 0.5) return frames;
    const uint count = ((ptr >> 16) & 0xFFu) + 1u;
    if (g_view.z < 0.0)
    {
        const uint phase = uint(frac(0.3 * g_view.y) * 65535.0) & 0x3FFFu;
        frames.first = (count * phase) >> 14;
        return frames;
    }
    // Sample absolute time once per rendered frame, including seeks and the last-to-first interval.
    const float position = float(count) * g_view.z;
    frames.first = uint(position);
    frames.second = frames.first + 1u == count ? 0u : frames.first + 1u;
    frames.weight = frac(position);
    return frames;
}

uint FlipbookBase(uint base, uint ptr, uint k)
{
    const float4 t = AtlasTexel(((base >> 8) + (ptr & 0xFFFFu)) * 256u + 4u + k, int2(0, 0));
    const uint4 b = uint4(round(t * 255.0));
    return base + (b.x | (b.y << 8) | (b.z << 16) | (b.w << 24));
}

// On cutouts a transparent texel must never tint the visible frame. On opaque HD
// surfaces the alpha channel carries inverse reflectivity and blends like RGB.
float4 BlendFlipbook(float4 a, float4 b, float weight, bool cutout)
{
    if (!cutout) return lerp(a, b, weight);
    float coverage = lerp(a.a, b.a, weight);
    return float4(lerp(a.rgb * a.a, b.rgb * b.a, weight) / max(coverage, 1e-5), coverage);
}

// Returns rgb and coverage (alpha 0 = palette index 0, the transparent colour of material
// type 64). Opaque materials ignore coverage: index 0 is then an ordinary colour.
float4 SampleAtlas(float2 uvNorm, uint base, uint size, bool alphaTest)
{
    int2 maxT = int2(size & 0xFFFFu, size >> 16);
    // Screamer UVs are normalised to 0..255 for every material; the material gives the
    // texel extent (max u, max v).
    float2 uv = uvNorm * (float2(maxT) + 1.0) / 256.0;
    if (g_textureFilter < 0.5)
    {
        float4 t = AtlasTexel(base, clamp(int2(floor(uv)), 0, maxT));
        return float4(t.rgb, alphaTest ? t.a : 1.0);
    }
    // Bilinear, clamped to the material rectangle so neighbours in the atlas never bleed in.
    float2 p = uv - 0.5;
    int2 i0 = int2(floor(p));
    float2 f = p - float2(i0);
    int2 a = clamp(i0, 0, maxT);
    int2 b = clamp(i0 + 1, 0, maxT);
    float4 c00 = AtlasTexel(base, int2(a.x, a.y));
    float4 c10 = AtlasTexel(base, int2(b.x, a.y));
    float4 c01 = AtlasTexel(base, int2(a.x, b.y));
    float4 c11 = AtlasTexel(base, int2(b.x, b.y));
    float4 w = float4((1 - f.x) * (1 - f.y), f.x * (1 - f.y), (1 - f.x) * f.y, f.x * f.y);
    if (!alphaTest)
        return float4(c00.rgb * w.x + c10.rgb * w.y + c01.rgb * w.z + c11.rgb * w.w, 1.0);
    // Weight colours by coverage so transparent texels do not darken edges.
    float4 cov = w * float4(c00.a, c10.a, c01.a, c11.a);
    float total = cov.x + cov.y + cov.z + cov.w;
    float3 rgb = (c00.rgb * cov.x + c10.rgb * cov.y + c01.rgb * cov.z + c11.rgb * cov.w) / max(total, 1e-4);
    return float4(rgb, total);
}

// HD texture pack: the same material rectangle, upscaled, with hardware anisotropic
// trilinear filtering clamped inside the rectangle (each has a gutter of upscaled context).
float4 SampleHd(float2 uvNorm, uint material, bool alphaTest, out uint materialClass)
{
    uint4 r = g_hdRects[material - 1];
    materialClass = r.w >> 16;
    r.w &= 0xFFFFu;
    float2 size;
    g_hdAtlas.GetDimensions(size.x, size.y);
    // UVs are normalised to 0..255 over the whole material: same mapping as the original.
    const float2 p = uvNorm / 256.0 * float2(r.zw);
    float4 t;
    if (g_textureFilter < 0.5)
    {
        t = g_hdAtlas.Load(int3(int2(r.xy) + clamp(int2(floor(p)), 0, int2(r.zw) - 1), 0));
    }
    else
    {
        const float2 q = (float2(r.xy) + clamp(p, 0.5, float2(r.zw) - 0.5)) / size;
        t = g_hdAtlas.SampleGrad(g_aniso, q, ddx(p) / size, ddy(p) / size);
    }
    if (!alphaTest)
        return t; // opaque materials: alpha = 1 - reflectivity (ray-traced reflections)
    // Mips average the coverage; sharpen it back to a crisp edge at any distance.
    t.a = (t.a - 0.5) / max(fwidth(t.a), 1e-4) + 0.5;
    return t;
}

// ---- Terrain blend: the layer descriptors (tools/terrain_blend.py, src/TerrainBlend.cpp) -------
// A blended ground face's layer names its neighbouring material and the look of the pair. The
// descriptors sit in g_hdRects at the top of the face's HD material range (1024 entries per course
// slot, the whole table of a single track, padded to 1024): header at range + 1023 (x = layer
// count, y = "BLND"), three entries per layer below it. No header (no table, an engine or file
// without it): the face draws as before.
static const uint kBlendMagic = 0x444E4C42u; // "BLND"

struct BlendDesc
{
    uint nbrHd;              // neighbour's HD material + 1 (global index; 0 = none)
    uint nbrBase, nbrSize;   // neighbour's atlas material (the HD-off path)
    uint style, flags, ownClass, nbrClass;
    uint reverseLayer;        // 1-based paired planar mapping, zero for conventional face UVs
    float3 nbrMean, ownMean; // mean texel colours
    float edge;              // cover share at the boundary
    float2 tile, phase;      // neighbour's planar mapping: metres per uv range, world origin (object xz)
    float4 uvRange;          // ua, ub, va, vb (0..256 units)
};

bool FetchBlend(uint material, uint layer, out BlendDesc d)
{
    d = (BlendDesc)0;
    const uint rb = material == 0u ? 0u : ((material - 1u) / 1024u) * 1024u;
    const uint4 h = g_hdRects[rb + 1023u];
    if (h.y != kBlendMagic || layer == 0u || layer > h.x) return false;
    const uint e = rb + 1023u - 3u * h.x + 3u * (layer - 1u);
    const uint4 a = g_hdRects[e];
    const uint4 b = g_hdRects[e + 1u];
    const uint4 c = g_hdRects[e + 2u];
    d.nbrHd = a.x;
    d.nbrBase = a.y;
    d.nbrSize = a.z;
    d.style = a.w & 255u;
    d.flags = (a.w >> 8) & 255u;
    d.ownClass = (a.w >> 16) & 255u;
    d.nbrClass = a.w >> 24;
    d.nbrMean = float3(b.x & 255u, (b.x >> 8) & 255u, (b.x >> 16) & 255u) / 255.0;
    d.edge = float(b.x >> 24) / 255.0;
    d.ownMean = float3(b.y & 255u, (b.y >> 8) & 255u, (b.y >> 16) & 255u) / 255.0;
    d.tile = max(float2(f16tof32(b.z & 0xFFFFu), f16tof32(b.z >> 16)), 0.05);
    d.uvRange = float4(b.w & 255u, (b.w >> 8) & 255u, (b.w >> 16) & 255u, b.w >> 24);
    if (d.uvRange.y >= 255.0) d.uvRange.y = 256.0;
    if (d.uvRange.w >= 255.0) d.uvRange.w = 256.0;
    d.phase = asfloat(c.xy);
    d.reverseLayer = c.z;
    return true;
}

// The neighbour's uv (0..256 units) at p (object-space xz) and its rate (uv units per metre):
// the ground fill's own straight repeat (flag 2: meets fill faces without a seam) or a mirrored
// repeat of the trimmed texture (seamless for any texture).
float2 BlendPlanarUv(BlendDesc d, float2 p, out float2 perMetre)
{
    const float2 t = (p - d.phase) / d.tile;
    const float2 w = (d.flags & 2u) != 0u ? frac(t) : 1.0 - abs(1.0 - 2.0 * frac(t * 0.5));
    perMetre = (d.uvRange.yw - d.uvRange.xz) / d.tile;
    return d.uvRange.xz + (d.uvRange.yw - d.uvRange.xz) * w;
}

// The neighbour's texel: HD with explicit gradients (anisotropic, no seam at the repeat), or the
// original atlas.
float3 SampleBlendNbr(BlendDesc d, float2 uv, float2 duvdx, float2 duvdy)
{
    if (g_hdTextures > 0.5 && d.nbrHd != 0u)
    {
        uint4 r = g_hdRects[d.nbrHd - 1u];
        r.w &= 0xFFFFu; // SCHD v2 stores the material class above the height.
        float2 size;
        g_hdAtlas.GetDimensions(size.x, size.y);
        const float2 s = float2(r.zw) / 256.0;
        const float2 q = (float2(r.xy) + clamp(uv * s, 0.5, float2(r.zw) - 0.5)) / size;
        return g_hdAtlas.SampleGrad(g_aniso, q, duvdx * s / size, duvdy * s / size).rgb;
    }
    return SampleAtlas(uv, d.nbrBase, d.nbrSize, false).rgb;
}

// Leaf-card outline threshold: dark texels (gaps between leaves) are cut nearer the centre.
float LeafCut(float3 rgb)
{
    float lum = dot(rgb, float3(0.3, 0.5, 0.2));
    return 0.06 + 0.3 * saturate(1.0 - lum * 3.0);
}

float2 ClipToUv(float4 clip)
{
    return (clip.xy / clip.w) * float2(0.5, -0.5) + 0.5;
}

// Motion vector convention: UV offset from the current pixel to its position in the
// previous frame (prevUV - curUV), without jitter.
float2 MotionVector(float4 curClip, float4 prevClip)
{
    return ClipToUv(prevClip) - ClipToUv(curClip);
}

// ---- Lighting / weather helpers (src/Environment.cpp) ----------------------------------------

float Lum3(float3 c)
{
    return dot(c, float3(0.3, 0.59, 0.11));
}

float Hash21(float2 p)
{
    p = frac(p * float2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return frac(p.x * p.y);
}

float ValueNoise(float2 p)
{
    float2 i = floor(p);
    float2 f = frac(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = Hash21(i), b = Hash21(i + float2(1, 0)), c = Hash21(i + float2(0, 1)), d = Hash21(i + float2(1, 1));
    return lerp(lerp(a, b, f.x), lerp(c, d, f.x), f.y);
}

// Per-pixel dither in [0, 1) (interleaved gradient noise), varied from frame to frame so the
// temporal upscaler resolves it.
float PixelNoise(float2 pixel)
{
    const float2 p = pixel + float2(5.588, 3.177) * floor(frac(g_time * 0.731) * 64.0);
    return frac(52.9829189 * frac(dot(p, float2(0.06711056, 0.00583715))));
}

// Light on a surface without shadow rays: 1 by day (the original look), the lit model at dusk,
// at night and under clouds. feat/rt-reflections: multiply reflection hits by it.
float3 EnvironmentLight(float3 n)
{
    if (g_lightBlend <= 0.0) return 1.0;
    const float3 litModel = g_ambient * (0.8 + 0.2 * n.y) + g_sunColor * smoothstep(0.0, 0.25, dot(n, g_sunDir));
    return lerp(1.0, litModel, g_lightBlend);
}

// The same for a surface whose normal is unknown (feat/rt-reflections' reflection hits): the lit
// model averaged over orientations.
float3 EnvironmentLightAny()
{
    if (g_lightBlend <= 0.0) return 1.0;
    return lerp(1.0, g_ambient * 0.9 + g_sunColor * 0.4, g_lightBlend);
}

// Colour of the sun's mirror glint: white by day, the low sun's colour at dusk, the faint moon at
// night, dimmed by clouds (feat/rt-reflections: multiplies its glint).
float3 GlintLight()
{
    if (g_lightBlend <= 0.0) return 1.0;
    return lerp(1.0, g_sunColor * 1.8, g_lightBlend);
}

// ---- Sky: sun, moon, stars, analytic twilight over the painted panorama ---------------------
// Everything below leaves the sky as painted at noon in clear weather (all weights 0).

// Panorama position of a direction, as SkyColor maps it: x column 0..512, y row (236 = the
// painted horizon, 0 = ~35 degrees up, negative above the panorama).
// The third coordinate is one complete revolution for the polar cap.
float3 PanoramaPos(float3 dir)
{
    const float kPi = 3.14159265;
    const float yaw = any(dir.xz != 0.0) ? atan2(dir.x, dir.z) : 0.0;
    const float elev = asin(clamp(dir.y, -1.0, 1.0));
    const float longitude = frac(yaw / (2.0 * kPi));
    return float3(frac(longitude * 2.0) * 512.0, 236.0 - elev / (35.0 * kPi / 180.0) * 236.0, longitude);
}

// 1 where the panorama shows open sky or clouds in this direction, 0 on its painted skyline
// (buildings, hills, trees; the per-column skyline is found on the CPU, Environment::SetSkyline)
// and below the horizon. Without a panorama: above the horizon.
float SkyMask(float3 dir)
{
    if (g_skyRow < 0.5) return smoothstep(-0.01, 0.02, dir.y);
    const float2 p = PanoramaPos(dir).xy;
    if (p.y < 0.0) return 1.0;
    const uint col = min(uint(p.x), 511u);
    const uint word = g_skyline[col >> 4][(col >> 2) & 3u];
    const float row = float((word >> ((col & 3u) * 8u)) & 255u);
    return saturate((row - p.y) * 0.5);
}

// Cheap analytic clear sky (in the spirit of Preetham / Hosek-Wilkie, fitted by eye): zenith and
// horizon colours by sun elevation, a warm horizon towards a low sun, the purple belt (Belt of
// Venus) opposite the sun after sunset with the Earth's shadow below it, Mie glow around the sun.
float3 AnalyticSky(float3 dir, float3 s)
{
    const float h = max(dir.y, 0.0);
    const float se = s.y;
    const float3 zenith = lerp(float3(0.004, 0.006, 0.016), float3(0.20, 0.38, 0.80), smoothstep(-0.25, 0.30, se));
    float3 horizon = lerp(float3(0.006, 0.008, 0.020), float3(0.66, 0.76, 0.90), smoothstep(-0.20, 0.25, se));
    const float2 sh = normalize(s.xz + 1e-5);
    const float2 dh = normalize(dir.xz + 1e-5);
    const float toward = dot(sh, dh) * 0.5 + 0.5;
    const float twilight = 1.0 - smoothstep(0.0, 0.35, abs(se + 0.04));
    const float day = smoothstep(-0.30, 0.20, se);
    horizon = lerp(horizon, horizon * 0.6 + float3(1.0, 0.45, 0.15) * 0.55 * day, twilight * toward * toward);
    float3 c = lerp(horizon, zenith, pow(h, 0.45));
    const float after = smoothstep(0.02, -0.05, se) * smoothstep(-0.22, -0.07, se); // sun just set
    const float belt = smoothstep(0.02, 0.10, h) * (1.0 - smoothstep(0.12, 0.35, h)) * (1.0 - toward) * after;
    c += float3(0.28, 0.16, 0.26) * belt;
    const float earthShadow = (1.0 - smoothstep(0.0, 0.06, h)) * (1.0 - toward) * after;
    c = lerp(c, c * float3(0.55, 0.60, 0.85), earthShadow * 0.6);
    const float g = saturate(dot(dir, s));
    const float3 sunTint = lerp(float3(1.0, 0.35, 0.08), float3(1.0, 0.95, 0.85), smoothstep(0.0, 0.4, se));
    c += sunTint * (pow(g, 8.0) * 0.35 + pow(g, 64.0) * 0.6) * smoothstep(-0.20, 0.05, se) * (0.3 + 0.7 * (1.0 - h));
    return c;
}

// How the sky along dir differs from the same sky with the sun at its noon elevation (33.5
// degrees, same azimuth): multiplies the painted panorama, so its clouds and gradient stay and
// get the twilight colours. Greyed under clouds.
float3 SkyRatio(float3 dir)
{
    const float2 a = normalize(g_sunTrue.xz + 1e-5);
    const float3 noonSun = float3(a.x * 0.8339, 0.5519, a.y * 0.8339);
    float3 r = AnalyticSky(dir, g_sunTrue) / max(AnalyticSky(dir, noonSun), 0.02);
    if (g_miscLook.y > 0.0) r = lerp(r, Lum3(r).xxx, g_miscLook.y);
    return r;
}

// Fog colour seen along dir: the environment's fog colour; towards a low sun and at night the
// colour of the analytic sky at the horizon in that direction (over the track's fog colour), so
// fog and sky meet without a seam.
float3 FogColorAlong(float3 dir)
{
    if (g_fogDirectional <= 0.0) return g_fogColor;
    const float3 hd = normalize(float3(dir.x, 0.03 * length(dir.xz) + 1e-4, dir.z));
    return lerp(g_fogColor, g_fogBase * SkyRatio(hd), g_fogDirectional);
}

// Stars on the celestial sphere (g_celestial rows: world -> celestial): many faint, few bright
// (a power law like stellar magnitudes), blue-white to orange, denser along a faint Milky Way;
// twinkle near the horizon only; the faintest washed out by moonlight.
float3 Stars(float3 dir)
{
    const float3 cel = float3(dot(g_celestialX.xyz, dir), dot(g_celestialY.xyz, dir), dot(g_celestialZ.xyz, dir));
    const float3 galacticPole = float3(-0.8676, -0.1981, 0.4560); // RA 192.9, Dec 27.1 degrees
    const float gb = dot(cel, galacticPole);
    const float band = exp(-gb * gb / 0.018);
    // The Milky Way fades in moonlight like the faint stars (clearest on a night without a moon).
    float3 c = float3(0.50, 0.55, 0.70) * band * (0.35 + 0.65 * ValueNoise(cel.xy * 9.0 + cel.z * 4.0)) * 0.035 *
               g_skyLook.y * (1.0 - g_celestialX.w);
    const float3 sp = cel * 170.0;
    const float3 cell = floor(sp);
    const float h = frac(sin(dot(cell, float3(12.9898, 78.233, 37.719))) * 43758.5453);
    const float density = 0.022 * g_skyLook.x * (1.0 + 2.0 * band);
    if (h < density)
    {
        // Keep existing stars in place as sky visibility changes.
        const float u = frac(sin(dot(cell, float3(53.431, 17.216, 83.557))) * 43758.5453);
        const float b = 0.06 + 1.6 * pow(frac(u * 7.31), 6.0);
        if (b > 0.3 * g_celestialX.w)
        {
            const float3 star = cell + 0.5 + (frac(u * float3(13.1, 17.7, 23.3)) - 0.5) * 0.5;
            const float dd = length(sp - star);
            const float t = frac(u * 3.71);
            const float3 col = lerp(float3(0.70, 0.80, 1.0), float3(1.0, 0.82, 0.60), t);
            const float nearHorizon = 1.0 - smoothstep(0.0, 0.35, dir.y);
            const float twinkle = 1.0 + nearHorizon * g_skyLook.z * 0.6 * sin(g_time * (7.0 + 9.0 * t) + u * 917.0);
            c += col * exp(-dd * dd * 14.0) * b * twinkle;
        }
    }
    return c * smoothstep(-0.01, 0.10, dir.y);
}

// Moon disc with its phase (lit by the true sun), maria and craters, limb darkening, a soft
// halo stronger in haze; earthshine at night; pale over the blue by day.
float3 MoonDisc(float3 c, float3 dir, float mask, float3 behind)
{
    // behind: the sky without the stars. The moon hides the stars but not the sky's own glow,
    // which lies in front of it (the unlit part shows the twilight / night sky, not black).
    const float3 m = g_moonDir;
    const float r = g_celestialY.w;
    if (dot(dir, m) < cos(r * 14.0)) return c;
    const float3 right = normalize(cross(float3(0.0, 1.0, 0.0), m) + float3(1e-5, 0.0, 0.0));
    const float3 up = cross(m, right);
    const float2 uv = float2(dot(dir, right), dot(dir, up)) / sin(r);
    const float r2 = dot(uv, uv);
    const float day = g_celestialZ.w;
    const float haze = 1.0 + 3.0 * saturate(g_skyFog + g_fogDensity * 200.0);
    c += float3(0.55, 0.60, 0.75) * (exp(-r2 * 0.08) * 0.05 + exp(-r2 * 0.6) * 0.08) * g_skyLook.w * haze * g_moonLit *
         g_moon * lerp(1.0, 0.15, day) * mask;
    if (r2 >= 1.0) return c;
    const float3 n = uv.x * right + uv.y * up - sqrt(1.0 - r2) * m;
    // Lit from the sun's side at the elongation of its lit fraction (cos = 1 - 2 lit): the true
    // sun on the moon's true path; a picked moon on its night path keeps its phase this way.
    const float ce = 1.0 - 2.0 * g_moonLit;
    float3 toward = g_sunTrue - dot(g_sunTrue, m) * m;
    toward = dot(toward, toward) > 1e-8 ? normalize(toward) : float3(0.0, -1.0, 0.0);
    const float3 moonSun = ce * m + sqrt(saturate(1.0 - ce * ce)) * toward;
    const float lit = smoothstep(-0.04, 0.08, dot(n, moonSun));
    const float maria = smoothstep(0.45, 0.65, ValueNoise(uv * 2.2 + 3.7));
    const float craters = ValueNoise(uv * 9.0 + 11.3) * 0.5 + ValueNoise(uv * 23.0 + 5.1) * 0.5;
    const float albedo = (1.0 - 0.38 * maria) * (0.86 + 0.14 * craters) * (1.0 - 0.25 * r2);
    const float gain = lerp(g_skyLook2.y, g_skyLook2.z, day);
    const float3 moonCol = float3(0.95, 0.93, 0.87) * albedo * (lit + 0.025 * (1.0 - day)) * gain;
    const float3 disc = lerp(behind + moonCol, c + moonCol, day);
    return lerp(c, disc, smoothstep(1.0, 0.92, r2) * g_moon * mask);
}

// Sun disc and corona in the key colour, near the horizon (the panorama's skyline hides it).
float3 SunDisc(float3 c, float3 dir, float mask)
{
    const float d = acos(clamp(dot(dir, g_sunTrue), -1.0, 1.0)) / g_skyLook2.x;
    return c + g_sunDisc * (smoothstep(1.0, 0.85, d) + exp(-d * 0.9) * 0.25 + exp(-d * 0.15) * 0.05) * mask;
}

// Time of day / weather on the sky (identity at noon in clear weather): the painted panorama
// times the analytic sky's twilight change (open sky and clouds) or the scene's sky tint (its
// painted skyline), the horizon glow, sun disc, stars and moon, the fog colour over it in
// cloud, fog and rain. Reflection rays that escape the scene use it too
// (SkyEnvironment(SkyColor(dir), dir)).
float3 SkyEnvironment(float3 c, float3 dir)
{
    const bool extras = g_skyModel > 0.0 || g_stars > 0.0 || g_moon > 0.0;
    const float mask = extras ? SkyMask(dir) : 0.0;
    float3 tint = g_skyTint;
    if (g_skyModel > 0.0) tint = lerp(g_skyTint, SkyRatio(dir), mask * g_skyModel);
    c *= tint;
    if (g_miscLook.y > 0.0) c = lerp(c, Lum3(c).xxx, g_miscLook.y); // clouds: a grey sky
    if (any(g_skyGlow > 0.0))
    {
        const float2 sunH = normalize(g_sunDir.xz + 1e-5);
        const float2 dirH = normalize(dir.xz + 1e-5);
        const float toward = saturate(dot(sunH, dirH) * 0.5 + 0.5);
        c += g_skyGlow * exp(-max(dir.y, 0.0) * 5.0) * (0.5 + 0.8 * toward * toward * toward) * (1.0 - 0.7 * g_skyModel);
    }
    if (any(g_sunDisc > 0.0)) c = SunDisc(c, dir, mask);
    const float3 behind = c;
    if (g_stars > 0.0) c += Stars(dir) * g_stars * mask;
    if (g_moon > 0.0) c = MoonDisc(c, dir, mask, behind);
    if (g_skyLook2.w > 0.0)
    {
        // The city's lights in the air over it at night: a warm glow low over the horizon,
        // brighter under clouds (they reflect it) and in haze.
        const float h = max(dir.y, 0.0);
        const float carry = 1.0 + 1.5 * saturate(g_skyFog + g_miscLook.y);
        c += float3(0.15, 0.09, 0.045) * g_skyLook2.w * carry * (0.75 * exp(-h * 7.0) + 0.25 * exp(-h * 2.0));
    }
    if (g_skyFog > 0.0) c = lerp(c, FogColorAlong(dir), g_skyFog * (1.0 - 0.3 * saturate(dir.y * 2.0)));
    return c;
}

#ifdef RT
float RayVisibility(float3 origin, float3 dir, float tMax); // with the RT sun shadows below
#endif

// ---- Lighting / weather: rain on surfaces, car lamps, lit model -----------------------------

// Rain on a surface, 0..1: ground faces (n.y >= ~0.7, the exporter's drivable rule, so banked
// and climbing road too) in puddle patches; never plants. Only ground that sees the sky gets
// wet: an upward ray towards where the rain comes from (RT variant; covered road in tunnels,
// under bridges and trees stays dry). feat/rt-reflections' water film uses this value:
// film = rainWet * (1 - TerrainLike(texel)).
float RainWetness(float3 p, float3 n, uint shade)
{
    if (g_wetness <= 0.0 || shade != 0) return 0.0;
    const float ground = smoothstep(0.55, 0.7, n.y);
    if (ground <= 0.0) return 0.0;
    const float puddle = smoothstep(0.3, 0.7, ValueNoise(p.xz * g_wetLook.z));
    float wet = g_wetness * ground * (1.0 - g_wetLook.w + g_wetLook.w * puddle);
#ifdef RT
    if (g_envLook.x > 0.5) wet *= RayVisibility(p + n * 0.05, g_rainDir, g_envLook.y);
#endif
    return wet;
}

struct LampLight
{
    float3 diffuse;  // multiplies the texture
    float3 specular; // added: highlights, reflections of the lamps on wet ground
    float3 emissive; // added: headlight lenses
};

// Extra forward throw at night, sharing one lamp and one visibility test
// with the dipped beam. Fade in beyond the bumper to keep near exposure.
float HighBeam(float3 axis, float3 ray, float dist)
{
    const float cone = smoothstep(g_highBeam.z, g_highBeam.w, dot(axis, ray));
    if (cone <= 0.0 || dist >= g_highBeam.y) return 0.0;
    const float x = dist / g_highBeam.y;
    const float window = 1.0 - x * x * x * x;
    // Let the beam follow the car on a hill without flooding overhead signs.
    const float cutoff = 1.0 - smoothstep(0.06, 0.17, ray.y - axis.y);
    return g_highBeam.x * cone * cutoff * smoothstep(8.0, 30.0, dist) * window * window / (1.0 + 4.0 * x * x);
}

// Depth-only view from a lamp. Use identical coordinates in the caster
// and receiver passes, with a reversed infinite projection for precision.
float4 BeamClip(float3 axis, float3 delta)
{
    const float3 right = normalize(cross(abs(axis.y) < 0.99 ? float3(0, 1, 0) : float3(0, 0, 1), axis));
    const float3 up = cross(axis, right);
    // Cover the complete wider spill, with a little room around the cone.
    return float4(dot(delta, right) * 1.65, dot(delta, up) * 1.65, 0.1, dot(delta, axis));
}

struct BeamVertex
{
    float4 pos : SV_Position;
    float2 uv : TEXCOORD0;
    nointerpolation uint3 material : TEXCOORD1;
    float3 objPos : TEXCOORD2;
};

BeamVertex VSBeam(VSIn i, uint vertexId : SV_VertexID)
{
    BeamVertex o;
    o.objPos = i.pos;
    float3 prev;
    const DamageVertex dv = DeformVertexInput(vertexId, i.pos, prev, i.normal);
    o.pos = BeamClip(g_tint.xyz, mul(float4(i.pos, 1), g_world).xyz - g_extra.xyz);
    if ((dv.flags & kDamageHidden) != 0u) o.pos = DamageCulledPosition();
    o.uv = i.uv;
    o.material = uint3(i.pattern & 255u, i.texBase, i.texSize);
    return o;
}

void PSBeam(BeamVertex i)
{
    const float4 arch = g_prevWorld[0];
    if (ArchWheel(arch.x)) clip(WheelClearance(i.objPos, g_surface.xyz, arch));
    if (i.material.x == 6u) clip(SampleAtlas(i.uv, i.material.y, i.material.z, true).a - 0.5);
}

float BeamShadow(uint k, float3 axis, float3 delta, float3 normal, float dist)
{
    // Offset by roughly half a texel along the surface normal. This also
    // handles the shallow angles between the lamp and the road surface.
    const float4 q = BeamClip(axis, delta + normal * (0.01 + 0.00115 * dist));
    const float2 uv = q.xy / max(q.w, 0.1) * float2(0.5, -0.5) + 0.5;
    if (any(uv < 0.0) || any(uv >= 1.0)) return 1.0;
    uint width, height;
    g_beamDepth.GetDimensions(width, height);
    const uint2 tile = uint2(width, height) / 4u;
    const uint2 texel = uint2(k % 4u, k / 4u) * tile + uint2(uv * tile);
    const float depth = g_beamDepth.Load(int3(texel, 0));
    return depth * (q.w - 0.015) <= q.z ? 1.0 : 0.0;
}

// Car lamps (LightCB): spot lights with a smooth cone and range window, ray-traced shadows
// (accept the first hit); lenses glow; on wet ground the lamps are mirrored as streaks
// stretched along the view (rough water film), dimming with distance.
LampLight LocalLights(float3 p, float3 n, float3 planeNormal, float3 v, float3 base, float wet)
{
    LampLight r;
    r.diffuse = 0.0;
    r.specular = 0.0;
    r.emissive = 0.0;
    const float gloss = 0.05 + g_lampLook.w * wet;
    const float3 rv = reflect(-v, planeNormal);
    float3 across = cross(planeNormal, rv);
    across = dot(across, across) > 1e-8 ? normalize(across) : float3(1.0, 0.0, 0.0);
    [loop] for (uint k = 0; k < g_lightCount; ++k)
    {
        const float4 posRange = g_lightPosRange[k];
        const float4 dirCos = g_lightDirCos[k];
        const float4 colorCos = g_lightColorCos[k];
        const float4 prm = g_lightParams[k];
        const float3 d = posRange.xyz - p;
        const float dist = length(d);
        const bool high = prm.z == 0.0 && g_highBeam.x > 0.0;
        const float reach = high ? max(posRange.w, g_highBeam.y) : posRange.w;
        // Far beyond its range, its wet streak (4 x the streak distance) and its lens: nothing.
        if (dist > max(reach, 4.0 * g_streakLook.w) && dist > prm.x) continue;
        const float3 l = d / max(dist, 1e-4);
        float cone = smoothstep(dirCos.w, colorCos.w, dot(-l, dirCos.xyz));
        if (wet > 0.0 && cone > 0.0)
        {
            const float3 dl = l - rv;
            const float a = dot(dl, across);
            const float2 lobe = float2(a / g_streakLook.z, length(dl - across * a) / g_streakLook.y);
            const float fall = smoothstep(4.0 * g_streakLook.w, 3.0 * g_streakLook.w, dist) /
                               (1.0 + dist * dist / (g_streakLook.w * g_streakLook.w));
            r.specular += colorCos.rgb * (cone * wet * g_streakLook.x * fall * exp(-dot(lobe, lobe)));
        }
        const uint flags = uint(prm.w);
        if ((flags & kLightLensFlag) != 0u)
        {
            if (dist < prm.x + kBeamLead)
            {
                const bool glass = (flags & kLightGlassFlag) != 0u;
                const float3 q = d - dirCos.xyz * kBeamLead;
                // The low bumper lens is a horizontal slot in car space.
                const float3 local = mul((float3x3)g_world, q);
                const float radial = glass ? length(local * float3(1.0, 2.5, 2.5)) : length(q);
                const float mask = FrontLampMask(prm.x, radial, min(base.r, min(base.g, base.b)),
                                                 max(base.r, max(base.g, base.b)), glass);
                r.emissive += base * (mask * prm.y);
            }
        }
        else if (prm.x > 0.0 && dist < prm.x)
        {
            // Headlight lens: the bright texels right at the lamp glow.
            const float e = 1.0 - smoothstep(0.55 * prm.x, prm.x, dist);
            r.emissive += base * (e * smoothstep(0.4, 0.75, Lum3(base)) * prm.y);
        }
        if (dist > reach) continue;
        const float ndl = dot(n, l);
        if (ndl <= 0.0) continue;
        if (prm.z < 0.5)
        {
            // Low beam: no hot spot right under the bumper, little light above the horizon.
            cone *= smoothstep(-0.3, -0.08, -l.y) * (1.0 - 0.7 * smoothstep(0.0, 0.08, -l.y));
        }
        if (cone <= 0.0) continue;
        // Falloff 1 / (1 + k (d / range)^2), faded out at the range.
        const float x = dist / posRange.w;
        float window = saturate(1.0 - x * x * x * x);
        window *= window;
        float beam = cone * window / (1.0 + g_lampLook.x * x * x);
        if (high)
        {
            beam += HighBeam(dirCos.xyz, -l, dist);
            if (beam > 0.0 && g_lightShadows < 0.5)
                beam *= BeamShadow(k, dirCos.xyz, -d, planeNormal, dist);
        }
        float3 c = colorCos.rgb * beam;
        const float strength = Lum3(c);
        if (strength < 0.002) continue;
#ifdef RT
        if (g_lightShadows > 0.5 && (flags & 1u) != 0u && (high || strength > g_envLook.w))
            c *= RayVisibility(p + planeNormal * 0.03, l, max(dist - 0.05, 0.03));
#endif
        // n.l^0.3 by default: lamps sit low and the road receives them at grazing angles; the
        // painted textures read better than with plain Lambert.
        r.diffuse += c * pow(ndl, g_lampLook.y);
        const float3 h = normalize(l + v);
        r.specular += c * (pow(saturate(dot(n, h)), g_lampLook.z) * gloss);
    }
    return r;
}

// Lamp light scattered by the air between o and o + dir * tMax (beams in fog and rain, faint
// on a clear night): single scattering with the same falloff as on surfaces, integrated in
// closed form per light with 3 equi-angular samples of cone * window * extinction (dithered).
float3 LampScatter(float3 o, float3 dir, float tMax, float2 pixel)
{
    if (g_lightCount == 0 || g_envLook.z <= 0.0) return 0.0;
    const float jitter = PixelNoise(pixel);
    float3 sum = 0.0;
    [loop] for (uint k = 0; k < g_lightCount; ++k)
    {
        // The air between the camera and this light: the weather's fog, denser through a fog
        // bank (a lamp inside one lights a bright, short haze around it).
        const float medium = LightMedium(k);
        const float sigma = (medium + 0.004 * g_rain) * g_envLook.z;
        // Clear air (a dry, clear night): the beams would add under 1 % - skipped (1.4 ms at 4K).
        if (sigma < g_miscLook.z) continue;
        const float4 posRange = g_lightPosRange[k];
        const float3 lo = posRange.xyz - o;
        const float t0 = dot(lo, dir);
        const float h2 = max(dot(lo, lo) - t0 * t0, 0.0);
        const float range2 = posRange.w * posRange.w;
        if (h2 >= range2) continue;
        const float halfChord = sqrt(range2 - h2);
        const float ta = max(t0 - halfChord, 0.0);
        // In a dense medium (a fog bank) nothing comes back from beyond ~6 optical depths: the
        // samples stay where the light is (fewer, finer noise patterns in the haze).
        const float tb = min(min(t0 + halfChord, tMax), 6.0 / max(medium, 1e-4));
        if (tb <= ta) continue;
        // The beam axis projection is linear along the ray. If even its
        // larger endpoint is below the cone cutoff at the closest point,
        // every scatter sample is dark. Keep a margin for roundoff.
        const float4 dirCos = g_lightDirCos[k];
        const float cosInner = g_lightColorCos[k].w;
        const float along = dot(dir, dirCos.xyz);
        const float axialMax = max(ta * along, tb * along) - dot(lo, dirCos.xyz);
        const float3 closest = dir * clamp(t0, ta, tb) - lo;
        if (dirCos.w >= 0.0 && cosInner > dirCos.w && axialMax + 0.02 < dirCos.w * length(closest)) continue;
        // 1 / (1 + k (d / R)^2) = d0^2 / (d0^2 + d^2): equi-angular in H = sqrt(d0^2 + h^2).
        const float d02 = range2 / max(g_lampLook.x, 1e-3);
        const float H = sqrt(d02 + h2);
        const float thA = atan((ta - t0) / H), thB = atan((tb - t0) / H);
        // Headlights are low beams in the air too (as on surfaces, LocalLights): little light
        // above the cut-off, so fog in front of the car is lit below the horizon, not as a wall.
        const float lowBeam = g_lightParams[k].z < 0.5 ? 0.7 : 0.0;
        // More samples in a dense medium (fog banks): the haze would show the dither's pattern.
        const uint samples = medium > 0.03 ? 8u : 3u;
        float acc = 0.0;
        [loop] for (uint s = 0; s < samples; ++s)
        {
            const float t = t0 + H * tan(lerp(thA, thB, (float(s) + jitter) / float(samples)));
            const float3 lp = o + dir * t - posRange.xyz;
            const float dl = length(lp);
            const float3 ld = lp / max(dl, 1e-4);
            const float x = dl / posRange.w;
            const float window = saturate(1.0 - x * x * x * x);
            acc += smoothstep(dirCos.w, cosInner, dot(ld, dirCos.xyz)) * (1.0 - lowBeam * smoothstep(0.0, 0.08, ld.y)) *
                   window * window * exp(-t * medium);
        }
        sum += g_lightColorCos[k].rgb * (acc / float(samples) * (thB - thA) * d02 / H * sigma);
    }
    return sum / (4.0 * 3.14159265);
}

float3 LampBeams(float3 worldPos, float2 pixel)
{
    if (g_lightCount == 0) return 0.0;
    const float3 d = worldPos - g_cameraPos;
    const float dist = length(d);
    return LampScatter(g_cameraPos, d / max(dist, 1e-4), dist, pixel);
}

// Values above 1 (lamps, headlights close up) roll off towards white instead of clipping
// to a flat saturated colour; up to 1 nothing changes.
float3 Highlight(float3 c)
{
    const float m = max(c.r, max(c.g, c.b));
    if (m <= 1.0) return c;
    return lerp(c / m, 1.0, (1.0 - 1.0 / m) * 0.6);
}

// Wet sheen placeholder: the horizon colour at grazing angles on wet ground. Skipped when
// feat/rt-reflections' ray-traced water film is on (g_reflections), which replaces it.
float3 WetSheen(float3 lit, float3 n, float3 v, float wet)
{
    if (wet <= 0.0 || g_reflections > 0.5) return lit;
    const float fresnel = 0.04 + 0.96 * pow(1.0 - saturate(dot(n, v)), 5.0);
    return lerp(lit, g_fogColor, fresnel * wet * g_wetLook.y);
}

// Time of day, weather and car lamps over the original unlit look. lit: the original colour
// (with the RT sun shadows), base: the texel, sunVis: RT visibility of the sun / moon (1
// without RT), wet: RainWetness, emissive: lit lamp faces. Noon in clear weather (lighting
// blend 0, no local lights, dry, no lamp emission) returns lit unchanged.
float3 ShadeEnvironment(float3 lit, float3 base, float3 p, float3 n, float3 planeNormal, float sunVis, float wet,
                        float emissive)
{
    if (g_lightBlend <= 0.0 && g_lightCount == 0 && g_poolCount == 0 && wet <= 0.0 && emissive <= 0.0) return lit;
    const float3 v = normalize(g_cameraPos - p);
    // Dusk, night, clouds: towards texture * (ambient + sun * visibility).
    if (g_lightBlend > 0.0)
    {
        const float sunTerm = sunVis * smoothstep(0.0, 0.25, dot(n, g_sunDir));
        const float3 litModel = g_ambient * (0.8 + 0.2 * n.y) + g_sunColor * sunTerm;
        lit = lerp(lit, base * litModel, g_lightBlend);
    }
    // Wet ground is darker (water fills the pores); applied to the lit colour, so the texel
    // (base) stays as painted for colour tests such as feat/rt-reflections' TerrainLike.
    const float darken = 1.0 - g_wetLook.x * wet;
    lit *= darken;
    const float3 painted = lit;
    float3 specular = 0.0;
    if (g_lightCount > 0)
    {
        const LampLight ll = LocalLights(p, n, planeNormal, v, base, wet);
        lit += base * darken * ll.diffuse + ll.emissive;
        specular = ll.specular;
    }
    if (g_poolCount > 0) lit += base * darken * PoolLights(p, n); // street lamps, floodlights
    if (g_paintedLight > 0.0)
    {
        // The surface already contains light. Roll the sum of overlapping
        // beams and fixtures into the remaining range, preserving its hue.
        // Keep the original texel and separate emission and wet reflections.
        const float3 added = lit - painted;
        const float peak = max(added.r, max(added.g, added.b));
        const float room = max(1.0 - max(painted.r, max(painted.g, painted.b)), 1e-4);
        lit = lerp(lit, painted + added * (room / (room + peak)), g_paintedLight);
    }
    if (emissive > 0.0)
    {
        // Lit lamp faces (brake lights): brighter than the texture allows, a little more saturated.
        const float3 e = base * (emissive * g_emissiveGain);
        lit += max(lerp(Lum3(e).xxx, e, g_miscLook.x), 0.0);
    }
    lit = WetSheen(lit, planeNormal, v, wet);
    return Highlight(lit + specular);
}

// Partial coverage of an emissive draw (tail lights fading in at dusk): dithered, varied per
// frame so the temporal upscaler resolves it into a blend.
void LampCoverage(float fade, float2 pixel)
{
    if (fade < 1.0) clip(fade - PixelNoise(pixel));
}

float Checker(float2 uv)
{
    return frac((floor(uv.x) + floor(uv.y)) * 0.5) * 2.0;
}

float3 ApplyPattern(uint pattern, float3 base, float2 uv)
{
    if (pattern == 1) // checker: alternate base and white
    {
        return lerp(base, float3(0.92, 0.92, 0.92), Checker(uv));
    }
    if (pattern == 2) // asphalt with edge lines and dashed centre line; uv.x across, uv.y metres
    {
        float3 c = base;
        float edge = step(uv.x, 0.03) + step(0.97, uv.x);
        float dash = step(abs(uv.x - 0.5), 0.008) * step(frac(uv.y / 12.0), 0.5);
        c = lerp(c, float3(0.9, 0.9, 0.88), saturate(edge));
        c = lerp(c, float3(0.95, 0.8, 0.2), dash);
        return c;
    }
    if (pattern == 3) // mowed grass stripes
    {
        float stripe = step(0.5, frac(uv.y * 0.25));
        return base * lerp(0.85, 1.1, stripe);
    }
    if (pattern == 4) // building facade with windows; uv in metres
    {
        float2 cell = frac(uv / float2(3.0, 3.5));
        float win = step(0.2, cell.x) * step(cell.x, 0.8) * step(0.3, cell.y) * step(cell.y, 0.8);
        return lerp(base, float3(0.12, 0.16, 0.22), win);
    }
    return base;
}

// ---- HD day sky (user request: the painted 512 x 256 panorama looked coarse next to the HD
// world). g_skyDetail 0 = the original texels (point sampled); 1 = the same panorama sampled
// bicubically (no texel blocks, no banding in the gradient) with procedural cloud detail where
// the painting has clouds: fine billows and wisps on a cloud layer seen in perspective, lit from
// the sun's side. The colours, the horizon and the painted skyline stay the track's.
float3 PanoramaTexel(int x, int y)
{
    x = ((x % 512) + 512) % 512;
    y = clamp(y, 0, 255);
    const uint row = uint(g_skyRow) + uint(y) + (x >= 256 ? 256u : 0u);
    return g_atlas.Load(int3(x & 255, row, 0)).rgb;
}

float4 CatmullRom(float t)
{
    const float t2 = t * t, t3 = t2 * t;
    return float4(-0.5 * t3 + t2 - 0.5 * t, 1.5 * t3 - 2.5 * t2 + 1.0, -1.5 * t3 + 2.0 * t2 + 0.5 * t, 0.5 * t3 - 0.5 * t2);
}

float3 PanoramaBicubic(float x, float y)
{
    const float2 p = float2(x, y) - 0.5;
    const int2 i = int2(floor(p));
    const float2 f = p - float2(i);
    const float4 wx = CatmullRom(f.x), wy = CatmullRom(f.y);
    float3 c = 0.0;
    [unroll] for (int v = 0; v < 4; ++v)
    {
        float3 r = 0.0;
        [unroll] for (int u = 0; u < 4; ++u) r += PanoramaTexel(i.x - 1 + u, i.y - 1 + v) * wx[u];
        c += r * wy[v];
    }
    return max(c, 0.0);
}

float SkyFbm(float2 p)
{
    float s = 0.0, a = 0.5;
    [unroll] for (int o = 0; o < 6; ++o)
    {
        s += a * ValueNoise(p);
        p = p * 2.03 + float2(17.1, 9.7);
        a *= 0.5;
    }
    return s; // ~0..1
}

float3 SkyCloudDetail(float3 c, float3 dir)
{
    // Cloud share of the painted colour: white-grey clouds have a high minimum channel, the
    // blue sky a low one.
    const float mn = min(c.r, min(c.g, c.b)), mx = max(c.r, max(c.g, c.b));
    const float cloud = smoothstep(0.30, 0.62, mn) * (1.0 - smoothstep(0.25, 0.5, mx - mn));
    if (dir.y <= 0.0) return c;
    // A cloud layer ~2 km up: its coordinates in perspective (finer towards the horizon), drifting.
    const float2 uv = dir.xz / (dir.y + 0.08) * 5.0 + g_time * float2(0.004, 0.0015);
    const float billow = SkyFbm(uv);
    const float wisp = SkyFbm(uv * float2(3.0, 9.0) + 31.0);
    const float d = billow * 0.75 + wisp * 0.25;
    // Clouds: their texture (lighter tops, darker hollows), ragged edges where the painting fades.
    float3 r = lerp(c, c * (0.72 + 0.56 * d), cloud);
    const float edge = cloud * (1.0 - cloud) * 4.0;
    r = lerp(r, r * lerp(0.9, 1.12, d), edge * 0.6);
    // Lit from the sun's side: silver lining towards it while the sun is up.
    const float sunUp = smoothstep(-0.02, 0.1, g_sunTrue.y);
    r += cloud * sunUp * pow(saturate(dot(dir, g_sunTrue)), 6.0) * d * float3(0.30, 0.27, 0.22);
    // Faint high cirrus over the open blue, fading towards the horizon.
    const float cirrus = smoothstep(0.55, 0.85, SkyFbm(uv * float2(0.6, 2.5) + 7.0)) * (1.0 - cloud) *
                         smoothstep(0.05, 0.3, dir.y);
    r = lerp(r, max(r, float3(0.80, 0.84, 0.90) * mx), cirrus * 0.18);
    return r;
}

// The first third of an extended sky covers elevations from 90 to 35 degrees.
// The curve keeps nearly the same texel density either side of the join
// and reserves samples right up to the pole. Only longitude may wrap.
float SkyTextureV(float row, bool extended, uint height)
{
    float v = row / 256.0;
    if (extended)
    {
        const float u = saturate(1.0 + row / (236.0 * 55.0 / 35.0));
        const float cap = u * (0.35 + 0.65 * u * u * u);
        v = (row < 0.0 ? cap : 1.0 + 2.0 * v) / 3.0;
    }
    const float edge = 0.5 / float(height);
    return clamp(v, edge, 1.0 - edge);
}

#include "DaylightSky.hlsli"
#include "MountainDetail.hlsli"

// Sky seen along a direction: the original panorama when the track has one, else a gradient
// with a sun. Shared by the sky pass and reflection rays that escape the scene.
float3 SkyPanorama(float3 dir)
{
    float3 c;
    if (g_skyRow > 0.5)
    {
        const float3 p = PanoramaPos(dir);
        const float x = p.x, y = p.y;
        uint hdW = 0, hdH = 0;
        if (g_skyDetail > 0.0) g_skyHd.GetDimensions(hdW, hdH);
        // Legacy skies have no cap. Merge their upper edge into the track's zenith
        // colour before the first row can stretch along the direction of view.
        const float legacy = smoothstep(0.0, 16.0, y);
        if (hdW > 0)
        {
            const bool extended = 3u * hdW == 4u * hdH;
            const float2 uv = float2(x / 512.0, SkyTextureV(y, extended, hdH));
            const float4 panorama = g_skyHd.SampleLevel(g_wrap, uv, 0);
            c = panorama.rgb;
            // The original repeats twice around the horizon. At the pole the
            // reconstructed disk needs one revolution to avoid radial streaks.
            if (extended && y < 0.0)
            {
                const float3 cap = g_skyHd.SampleLevel(g_wrap, float2(p.z, uv.y), 0).rgb;
                c = lerp(c, cap, smoothstep(0.0, 110.0, -y));
            }
            if (extended && g_anim.y < 0.5)
            {
                c = DaylightSky(c, dir, uv, y);
                c = MountainDetail(c, panorama, dir, uv, y);
            }
            if (!extended) c = lerp(g_skyTop, c, legacy);
            if (g_skyDetail < 1.0)
            {
                const float3 base = lerp(g_skyTop, PanoramaBicubic(x, clamp(y, 0.5, 255.5)), legacy);
                c = lerp(base, c, g_skyDetail);
            }
        }
        else if (g_skyDetail > 0.0)
        {
            c = PanoramaBicubic(x, clamp(y, 0.5, 255.5));
        }
        else
        {
            int2 t = int2(clamp(x, 0.0, 511.0), clamp(y, 0.0, 255.0));
            uint row = uint(g_skyRow) + uint(t.y) + (t.x >= 256 ? 256u : 0u);
            c = g_atlas.Load(int3(t.x & 255, row, 0)).rgb;
        }
        if (hdW == 0) c = lerp(g_skyTop, c, legacy);
        // The painted skyline (buildings, hills) keeps its edge; clouds and sky get detail.
        // (Procedural detail where there is no HD panorama: the course's blended legs, packs.)
        if (g_skyDetail > 0.0 && hdW == 0) c = lerp(c, SkyCloudDetail(c, dir), g_skyDetail * SkyMask(dir));
    }
    else
    {
        float h = saturate(dir.y);
        c = lerp(g_fogColor, g_skyTop, sqrt(h));
        float s = saturate(dot(dir, g_sunDir));
        c += float3(1.0, 0.9, 0.7) * (pow(s, 800.0) * 4.0 + pow(s, 12.0) * 0.25);
    }
    return c;
}

float3 SkyColor(float3 dir)
{
    return SkyEnvironment(SkyPanorama(dir), dir);
}

#ifdef RT
// ---- Ray-traced sun shadows (DXR 1.1 inline ray queries, compiled with -DRT, SM 6.5) -------
RaytracingAccelerationStructure g_tlas : register(t1);
ByteAddressBuffer g_indices : register(t2);  // u32 per index
ByteAddressBuffer g_vertices : register(t3); // Vertex, 48 bytes: pos 0, normal 12, uv 24,
                                             // color 32, pattern 36, texBase 40, texSize 44

// Content pack material (pattern 7) with the alpha-mask flag: vertex alpha x texture alpha
// against the material's cutoff (flags bits 8..15). 1 = blocks the light.
float PackCoverage(uint i0, uint i1, uint i2, float2 bary)
{
    const uint flags = g_vertices.Load(i0 * 48 + 44);
    if ((flags & 1u) == 0) return 1.0;
    const float3 w = float3(1.0 - bary.x - bary.y, bary.x, bary.y);
    float a = dot(w, float3(g_vertices.Load(i0 * 48 + 32) >> 24, g_vertices.Load(i1 * 48 + 32) >> 24,
                            g_vertices.Load(i2 * 48 + 32) >> 24)) / 255.0;
    const uint layer = g_vertices.Load(i0 * 48 + 40);
    if (layer != 0xFFFFFFFFu)
    {
        float2 uv = asfloat(g_vertices.Load2(i0 * 48 + 24)) * w.x + asfloat(g_vertices.Load2(i1 * 48 + 24)) * w.y +
                    asfloat(g_vertices.Load2(i2 * 48 + 24)) * w.z;
        a *= g_packTex.SampleLevel(g_wrap, float3(uv, float(layer)), 0.0).a;
    }
    return a >= float((flags >> 8) & 255u) / 255.0 ? 1.0 : 0.0;
}

// Coverage of a candidate triangle at its hit point: only material type 64 (pattern 6) and
// masked pack materials (pattern 7) have holes; everything else blocks the light. Waterfalls
// (patterns 10, 11): light rays (light = true: sun, lamps, rain) pass through the water, which
// casts no hard shadow; reflection rays see it (its rock blocks both).
float CandidateCoverage(uint tri, float2 bary, bool light)
{
    uint i0 = g_indices.Load(tri * 12 + 0);
    uint i1 = g_indices.Load(tri * 12 + 4);
    uint i2 = g_indices.Load(tri * 12 + 8);
    const uint pattern = g_vertices.Load(i0 * 48 + 36);
    if ((pattern & 0xFFu) == 7) return PackCoverage(i0, i1, i2, bary);
    if ((pattern & 0xFFu) == kPatternPool) return (light || g_water.x < 0.5) ? 0.0 : 1.0;
    const bool fall = (pattern & 0xFFu) == kPatternWaterfall;
    if ((pattern & 0xFFu) != 6 && !fall) return 1.0;
    float2 uv0 = asfloat(g_vertices.Load2(i0 * 48 + 24));
    float2 uv1 = asfloat(g_vertices.Load2(i1 * 48 + 24));
    float2 uv2 = asfloat(g_vertices.Load2(i2 * 48 + 24));
    float2 uv = uv0 * (1.0 - bary.x - bary.y) + uv1 * bary.x + uv2 * bary.y;
    uint base = g_vertices.Load(i0 * 48 + 40);
    uint size = g_vertices.Load(i0 * 48 + 44);
    const uint col0 = g_vertices.Load(i0 * 48 + 32);
    int2 maxT = int2(size & 0xFFFFu, size >> 16);
    float2 t = uv * (float2(maxT) + 1.0) / 256.0;
    const int2 coord = clamp(int2(floor(t)), 0, maxT);
    if ((pattern & 0x4000u) == 0 && (col0 >> 24) == 253u && !fall)
    {
        const uint ptr = col0 & 0xFFFFFFu;
        const FlipbookPair frames = FlipbookFrames(ptr);
        const float a = AtlasTexel(FlipbookBase(base, ptr, frames.first), coord).a;
        if (frames.weight == 0.0) return a;
        return lerp(a, AtlasTexel(FlipbookBase(base, ptr, frames.second), coord).a, frames.weight);
    }
    float4 texel = AtlasTexel(base, coord);
    if ((pattern & 0x4000u) != 0)
    {
        // Leaf card of a rebuilt 3D plant: same organic outline as in the pixel shader.
        float a0 = float(g_vertices.Load(i0 * 48 + 32) >> 24) / 255.0;
        float a1 = float(g_vertices.Load(i1 * 48 + 32) >> 24) / 255.0;
        float a2 = float(g_vertices.Load(i2 * 48 + 32) >> 24) / 255.0;
        float cov = a0 * (1.0 - bary.x - bary.y) + a1 * bary.x + a2 * bary.y;
        if (cov < LeafCut(texel.rgb)) return 0.0;
    }
    // Water texels of a fall: alpha 128..254 (the water share), rock 255, holes 0.
    if (fall && light && g_water.x > 0.5) return texel.a > 254.5 / 255.0 ? 1.0 : 0.0;
    return texel.a;
}

// 1 = nothing (opaque, or covered where alpha-tested) along origin + dir * t, 0.02 < t < tMax.
// Car lamp shadows and the rain's sky visibility.
float RayVisibility(float3 origin, float3 dir, float tMax)
{
    RayDesc ray;
    ray.Origin = origin;
    ray.Direction = dir;
    ray.TMin = 0.02;
    ray.TMax = tMax;
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | RAY_FLAG_SKIP_PROCEDURAL_PRIMITIVES> q;
    q.TraceRayInline(g_tlas, 0, 0xFF, ray);
    while (q.Proceed())
    {
        if (q.CandidateType() == CANDIDATE_NON_OPAQUE_TRIANGLE)
        {
            const uint role = q.CandidateInstanceContributionToHitGroupIndex();
            [branch] if (role >= 2u)
            {
                if (!WheelHit(role, q.CandidateObjectRayOrigin(), q.CandidateObjectRayDirection(),
                              q.CandidateTriangleRayT())) continue;
            }
            uint tri = q.CandidateInstanceID() + q.CandidatePrimitiveIndex();
            if (CandidateCoverage(tri, q.CandidateTriangleBarycentrics(), true) > 0.5) q.CommitNonOpaqueTriangleHit();
        }
    }
    return q.CommittedStatus() == COMMITTED_TRIANGLE_HIT ? 0.0 : 1.0;
}

// 1 = sunlit, 0 = something between the point and the sun.
float SunVisibility(float3 worldPos, float3 n)
{
    RayDesc ray;
    ray.Origin = worldPos + n * 0.03;
    ray.Direction = g_sunDir;
    ray.TMin = 0.02;
    ray.TMax = 2000.0;
    RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | RAY_FLAG_SKIP_PROCEDURAL_PRIMITIVES> q;
    // Instance masks (Renderer::BuildTlas): 1 scene, 2 car glass in front of the shader cabin,
    // 4 car glass over a drawn cockpit: the sun shines through it onto the dashboard and driver.
    q.TraceRayInline(g_tlas, 0, 0x03, ray);
    while (q.Proceed())
    {
        if (q.CandidateType() == CANDIDATE_NON_OPAQUE_TRIANGLE)
        {
            const uint role = q.CandidateInstanceContributionToHitGroupIndex();
            [branch] if (role >= 2u)
            {
                if (!WheelHit(role, q.CandidateObjectRayOrigin(), q.CandidateObjectRayDirection(),
                              q.CandidateTriangleRayT())) continue;
            }
            uint tri = q.CandidateInstanceID() + q.CandidatePrimitiveIndex();
            if (CandidateCoverage(tri, q.CandidateTriangleBarycentrics(), true) > 0.5) q.CommitNonOpaqueTriangleHit();
        }
    }
    return q.CommittedStatus() == COMMITTED_TRIANGLE_HIT ? 0.0 : 1.0;
}

// ---- Ray-traced reflections ------------------------------------------------------------------
// One closest-hit ray per reflective pixel: car paint (clear coat of the draw), glass (pattern
// bit 15, material type 160) and opaque HD texels whose alpha is below 1 (reflectivity =
// 1 - alpha). The hit is shaded the way the original draws it (unlit texel or flat colour),
// fogged along the reflected path; rays that escape see the sky and the sun.

float4 UnpackRgba8(uint c)
{
    return float4(c & 0xFFu, (c >> 8) & 0xFFu, (c >> 16) & 0xFFu, c >> 24) / 255.0;
}

// coneWidth: footprint of the pixel's ray cone at the hit (metres), picks the HD mip.
float3 ReflectionHitColor(uint tri, float2 bary, float3 objDir, float coneWidth)
{
    const uint i0 = g_indices.Load(tri * 12 + 0);
    const uint i1 = g_indices.Load(tri * 12 + 4);
    const uint i2 = g_indices.Load(tri * 12 + 8);
    const float3 w = float3(1.0 - bary.x - bary.y, bary.x, bary.y);
    const uint pattern = g_vertices.Load(i0 * 48 + 36);
    const float4 color = UnpackRgba8(g_vertices.Load(i0 * 48 + 32)) * w.x +
                         UnpackRgba8(g_vertices.Load(i1 * 48 + 32)) * w.y +
                         UnpackRgba8(g_vertices.Load(i2 * 48 + 32)) * w.z;
    const uint p = pattern & 0xFFu;
    // Car windows seen in a reflection: dark tinted glass, not their painted sky texture.
    if (g_glass > 0.5 && (pattern & 0x8000u) != 0) return float3(0.045, 0.052, 0.056) + 0.12 * g_fogColor;
    if (p == 8) return float3(0.25, 0.27, 0.30); // cockpit mirror seen in a reflection
    // Waterfalls (Water.hlsli) seen in a reflection: the pool dark water, the falls white water
    // over their rock (below).
    if (p == kPatternPool) return float3(0.045, 0.075, 0.08) + 0.15 * g_fogColor;
    const bool fall = p == kPatternWaterfall;
    if (p != 5 && p != 6 && p != 7 && !fall) return color.rgb; // flat colour
    const float2 uv0 = asfloat(g_vertices.Load2(i0 * 48 + 24));
    const float2 uv1 = asfloat(g_vertices.Load2(i1 * 48 + 24));
    const float2 uv2 = asfloat(g_vertices.Load2(i2 * 48 + 24));
    const float2 uv = uv0 * w.x + uv1 * w.y + uv2 * w.z;
    if (p == 7)
    {
        // Content pack material (src/ContentPack.*): texture layer (texBase) x base colour,
        // tiling uv; ray-cone mip from the layer's texel density, as for the HD textures.
        const uint layer = g_vertices.Load(i0 * 48 + 40);
        if (layer == 0xFFFFFFFFu)
        {
            // Night lamp lenses (flags 2 | 4) switch with the city lamps, as in PackShade.
            if ((g_vertices.Load(i0 * 48 + 44) & 6u) == 6u) return color.rgb * lerp(0.18, 1.6, g_miscLook.w);
            return color.rgb;
        }
        float3 size;
        g_packTex.GetDimensions(size.x, size.y, size.z);
        const float3 p0 = asfloat(g_vertices.Load3(i0 * 48));
        const float3 e = cross(asfloat(g_vertices.Load3(i1 * 48)) - p0, asfloat(g_vertices.Load3(i2 * 48)) - p0);
        const float worldArea = max(length(e), 1e-10);
        const float2 a = (uv1 - uv0) * size.xy, b = (uv2 - uv0) * size.xy;
        const float texArea = abs(a.x * b.y - a.y * b.x);
        const float cosHit = max(abs(dot(normalize(objDir), e / worldArea)), 0.1);
        const float lod = 0.5 * log2(max(texArea, 1e-10) / worldArea) + log2(coneWidth / cosHit);
        return color.rgb * g_packTex.SampleLevel(g_wrap, float3(uv, float(layer)), max(lod, 0.0)).rgb;
    }
    uint material = (pattern >> 16) & 0x1FFFu;
    const uint flipBase = g_vertices.Load(i0 * 48 + 40);
    const uint col0 = g_vertices.Load(i0 * 48 + 32);
    const uint ptr = col0 & 0xFFFFFFu;
    const bool animated = (pattern & 0x4000u) == 0 && (col0 >> 24) == 253u && (p == 5 || p == 6);
    FlipbookPair frames = (FlipbookPair)0;
    if (animated) frames = FlipbookFrames(ptr);
    float3 rgb;
    if (g_hdTextures > 0.5 && material != 0)
    {
        // Ray-cone mip: texel density of the triangle times the cone footprint.
        uint4 r = g_hdRects[material - 1 + frames.first];
        r.w &= 0xFFFFu;
        const float2 scale = float2(r.zw) / 256.0;
        const float3 p0 = asfloat(g_vertices.Load3(i0 * 48));
        const float3 e = cross(asfloat(g_vertices.Load3(i1 * 48)) - p0, asfloat(g_vertices.Load3(i2 * 48)) - p0);
        const float worldArea = max(length(e), 1e-10);
        const float2 a = (uv1 - uv0) * scale, b = (uv2 - uv0) * scale;
        const float texArea = abs(a.x * b.y - a.y * b.x);
        const float cosHit = max(abs(dot(normalize(objDir), e / worldArea)), 0.1);
        const float lod = 0.5 * log2(max(texArea, 1e-10) / worldArea) + log2(coneWidth / cosHit);
        float2 size;
        g_hdAtlas.GetDimensions(size.x, size.y);
        const float2 px = uv * scale;
        const float2 offset = clamp(px, 0.5, float2(r.zw) - 0.5);
        float4 texel = g_hdAtlas.SampleLevel(g_aniso, (float2(r.xy) + offset) / size, clamp(lod, 0.0, 4.0));
        if (frames.weight > 0.0)
        {
            const uint2 next = g_hdRects[material - 1 + frames.second].xy;
            const float4 b = g_hdAtlas.SampleLevel(g_aniso, (float2(next) + offset) / size, clamp(lod, 0.0, 4.0));
            texel = BlendFlipbook(texel, b, frames.weight, p == 6);
        }
        rgb = texel.rgb;
    }
    else
    {
        const uint size = g_vertices.Load(i0 * 48 + 44);
        const int2 maxT = int2(size & 0xFFFFu, size >> 16);
        const float2 t = uv * (float2(maxT) + 1.0) / 256.0;
        const int2 coord = clamp(int2(floor(t)), 0, maxT);
        float4 texel = AtlasTexel(animated ? FlipbookBase(flipBase, ptr, frames.first) : flipBase, coord);
        if (frames.weight > 0.0)
            texel = BlendFlipbook(texel, AtlasTexel(FlipbookBase(flipBase, ptr, frames.second), coord),
                                  frames.weight, p == 6);
        rgb = texel.rgb;
    }
    if (fall && g_water.x > 0.5)
    {
        const uint base = g_vertices.Load(i0 * 48 + 40);
        const uint size = g_vertices.Load(i0 * 48 + 44);
        const int2 maxT = int2(size & 0xFFFFu, size >> 16);
        const float a = AtlasTexel(base, clamp(int2(floor(uv * (float2(maxT) + 1.0) / 256.0)), 0, maxT)).a * 255.0;
        if (a < 254.5) rgb = lerp(rgb, float3(0.8, 0.83, 0.86), saturate((255.0 - a) / 127.0));
    }
    if ((pattern & 0x4000u) != 0) rgb *= color.rgb; // rebuilt 3D plants: baked shading
    // Terrain blend (bit 31): towards the neighbouring material's mean colour by its share (the
    // reflection needs no noise or texture of it).
    if ((pattern >> 29) == 4u && p == 5u)
    {
        BlendDesc bd = (BlendDesc)0;
        if (FetchBlend(material, (g_vertices.Load(i0 * 48 + 32) >> 8) & 255u, bd))
            rgb = lerp(rgb, bd.nbrMean, saturate(color.r) * 0.8);
    }
    return rgb;
}

// rgb = what the ray sees (fogged hit or sky), a = 1 when it reaches the sky (sun glint).
// coneStart / coneSpread: pixel footprint at the origin (m) and its growth per metre.
float4 TraceReflection(float3 origin, float3 dir, float coneStart, float coneSpread)
{
    RayDesc ray;
    ray.Origin = origin;
    ray.Direction = dir;
    ray.TMin = 0.01;
    ray.TMax = 2500.0;
    // All geometry is non-opaque (alpha-tested materials anywhere in a mesh): a closest-hit
    // search through the candidate loop would return to the shader for every triangle on the
    // way. Instead the hardware finds the closest triangle as if opaque; a transparent texel
    // there (fence, foliage gap) restarts the search just beyond it, a few times at most; rays
    // still on a transparent texel after that (dense foliage) finish with the exact candidate
    // loop. Measured: the reflection part costs 30-70% less than with the candidate loop alone.
    float t = 0.0;
    uint tri = 0;
    float2 bary = 0.0;
    float3 objDir = dir;
    bool found = false;
    // Car glass over a drawn cockpit (hit-group contribution 1, Renderer::BuildTlas) is seen
    // through, tinted: reflections show the drivers inside the cars, the mirror the road behind.
    float3 through = 1.0;
    for (uint pass = 0; pass < 6 && !found; ++pass)
    {
        RayQuery<RAY_FLAG_FORCE_OPAQUE | RAY_FLAG_SKIP_PROCEDURAL_PRIMITIVES> q;
        q.TraceRayInline(g_tlas, 0, 0xFF, ray);
        q.Proceed();
        if (q.CommittedStatus() != COMMITTED_TRIANGLE_HIT) return float4(SkyColor(dir) * through, 1.0);
        t = q.CommittedRayT();
        tri = q.CommittedInstanceID() + q.CommittedPrimitiveIndex();
        bary = q.CommittedTriangleBarycentrics();
        objDir = q.CommittedObjectRayDirection();
        const uint role = q.CommittedInstanceContributionToHitGroupIndex();
        [branch] if (role >= 2u)
        {
            // The body surface may be immediately behind the tread. Resume
            // with the exact query at the same minimum distance in that case.
            if (!WheelHit(role, q.CommittedObjectRayOrigin(), objDir, t)) break;
        }
        ray.TMin = t + 0.002;
        if (role == 1u)
        {
            through *= float3(0.62, 0.68, 0.66);
            continue;
        }
        found = CandidateCoverage(tri, bary, false) > 0.5;
    }
    if (!found)
    {
        RayQuery<RAY_FLAG_SKIP_PROCEDURAL_PRIMITIVES> q;
        q.TraceRayInline(g_tlas, 0, 0xFF, ray);
        while (q.Proceed())
        {
            if (q.CandidateType() == CANDIDATE_NON_OPAQUE_TRIANGLE)
            {
                const uint role = q.CandidateInstanceContributionToHitGroupIndex();
                if (role == 1u) continue; // see-through car glass
                [branch] if (role >= 2u)
                {
                    if (!WheelHit(role, q.CandidateObjectRayOrigin(), q.CandidateObjectRayDirection(),
                                  q.CandidateTriangleRayT())) continue;
                }
                const uint ct = q.CandidateInstanceID() + q.CandidatePrimitiveIndex();
                if (CandidateCoverage(ct, q.CandidateTriangleBarycentrics(), false) > 0.5) q.CommitNonOpaqueTriangleHit();
            }
        }
        if (q.CommittedStatus() != COMMITTED_TRIANGLE_HIT) return float4(SkyColor(dir) * through, 1.0);
        t = q.CommittedRayT();
        tri = q.CommittedInstanceID() + q.CommittedPrimitiveIndex();
        bary = q.CommittedTriangleBarycentrics();
        objDir = q.CommittedObjectRayDirection();
    }
    float3 c = ReflectionHitColor(tri, bary, objDir, coneStart + coneSpread * t) * EnvironmentLightAny();
    // Fog along the reflected path; the reflecting surface adds its own fog afterwards.
    c = lerp(c, g_fogColor, saturate(1.0 - exp(-t * g_fogDensity)));
    return float4(c * through, 0.0);
}

// Vegetation and soil do not hold a reflective water film: 1 for green (grass, foliage) and
// orange to tan (dirt, sand) texels, 0 for greys (asphalt, concrete, white markings), red
// (kerbs), bright yellow paint and blues.
float TerrainLike(float3 c)
{
    const float mx = max(c.r, max(c.g, c.b));
    const float chroma = mx - min(c.r, min(c.g, c.b));
    if (chroma < 0.04) return 0.0;
    float hue; // degrees
    if (mx == c.r) hue = 60.0 * (c.g - c.b) / chroma;
    else if (mx == c.g) hue = 60.0 * (2.0 + (c.b - c.r) / chroma);
    else hue = 60.0 * (4.0 + (c.r - c.g) / chroma);
    const float green = smoothstep(62.0, 75.0, hue) * (1.0 - smoothstep(165.0, 180.0, hue));
    const float soil = smoothstep(12.0, 22.0, hue) * (1.0 - smoothstep(50.0, 58.0, hue)) *
                       (1.0 - smoothstep(0.7, 0.85, mx));
    return smoothstep(0.04, 0.12, chroma) * max(green, soil);
}

// Blends the ray-traced reflection over the shaded surface. n: shading normal (smoothed on car
// bodies), coat: clear coat of the draw, glass: 1 on glass faces, env: reflectivity of the
// texel (HD alpha), wet: water film of the surface (0 when dry). Call in uniform control flow
// (screen-space derivatives).
float3 ApplyReflection(float3 lit, float3 worldPos, float3 n, float coat, float glass, float env, float wet, float2 lacquer)
{
    const float3 toEye = g_cameraPos - worldPos;
    const float dist = length(toEye);
    const float3 v = toEye / max(dist, 1e-4);
    // Geometric normal of the visible side: keeps rays from smoothed normals above the face.
    float3 ng = cross(ddx(worldPos), ddy(worldPos));
    ng = dot(ng, ng) > 1e-20 ? normalize(ng) : n;
    if (dot(ng, v) < 0.0) ng = -ng;
    if (dot(n, ng) < 0.0) n = -n;
    const float fresnel = pow(1.0 - saturate(dot(n, v)), 5.0); // Schlick, without F0
    // Weight toward the reflection: F0 at normal incidence, rising at grazing angles.
    const float kGlass = max(glass, env) * lerp(0.25, 0.9, fresnel); // glass, glazed facades, metal
    const float kCoat = coat * lerp(0.04, 0.6, fresnel);              // clear-coated paint: F0 = 0.04
    // Wet ground (rain): a water film, F0 ~ 0.03, strong at grazing angles.
    const float kWet = wet * lerp(0.03, 0.7, fresnel);
    const float k = max(kGlass, max(kCoat, kWet));
    if (k <= 0.002) return lit;
    // Paint and wet ground are glossy (wider cone: blurrier with distance, broader sun glint),
    // glass sharp.
    const bool glossy = max(kCoat, kWet) > kGlass;
    const float spread = glossy ? lerp(0.02, lacquer.y, lacquer.x) : 0.0;
    const float sharp = glossy ? 600.0 : 3000.0;
    float3 r = reflect(-v, n);
    const float below = dot(r, ng);
    if (below < 0.02) r = normalize(r + ng * (0.02 - below));
    // Pixel footprint: ~1.2 rad over the render height (62 degree field of view).
    const float pixelAngle = 1.2 / g_renderSize.y;
    const float4 hit = TraceReflection(worldPos + ng * 0.02, r, dist * pixelAngle, pixelAngle + spread);
    float3 c = lerp(lit, hit.rgb, k);
    if (lacquer.x > 0.0)
    {
        // The scene stores display-space colour. Mix the clear coat in approximate linear
        // light so a bright reflection remains visible over a dark pigment.
        const float strength = max(k, coat * lerp(0.052, 0.76, fresnel));
        c = lerp(c, sqrt(max(lerp(lit * lit, hit.rgb * hit.rgb, strength), 0.0)), lacquer.x * 0.34);
    }
    // The sun mirrored where the ray escapes (the ray is its own shadow test).
    const float glint = hit.a * pow(saturate(dot(r, g_sunDir)), sharp);
    c += float3(1.0, 0.95, 0.85) * GlintLight() * glint * saturate(k * 12.0);
    return saturate(c);
}
#endif

// ---- Glass look (car windows, building panes; G, --no-glass) -------------------------------
// Glass seen from outside: a Fresnel-weighted mirror (Schlick, F0 0.045 on cars, 0.05-0.11 on
// buildings, total reflection at grazing angles) over what lies behind it, seen through the
// tint: the car cabin, or the rooms of a building. The painted sky of the original window art
// is not used; building panes keep only what sits at the glass (dirt, blinds, curtains; see
// tools/glass_textures.py). Ray traced when RT reflections are on, the sky alone otherwise.

uint HashU(uint x)
{
    x ^= x >> 16;
    x *= 0x7FEB352Du;
    x ^= x >> 15;
    x *= 0x846CA68Bu;
    x ^= x >> 16;
    return x;
}

float Hash01(uint x)
{
    return float(HashU(x) >> 8) * (1.0 / 16777216.0);
}

// ---- Terrain blend: the mask and the looks (tools/terrain_blend.py; the CPU preview
// tools/terrain_blend_preview.py mirrors these functions) ----------------------------------------

float BlendLattice(int2 c, uint seed)
{
    return Hash01(HashU(uint(c.x) * 0x8DA6B343u ^ HashU(uint(c.y) * 0xD8163841u + seed)));
}

float BlendValue(float2 p, uint seed)
{
    const float2 i = floor(p);
    const float2 f = p - i;
    const float2 u = f * f * (3.0 - 2.0 * f);
    const int2 c = int2(i);
    return lerp(lerp(BlendLattice(c, seed), BlendLattice(c + int2(1, 0), seed), u.x),
                lerp(BlendLattice(c + int2(0, 1), seed), BlendLattice(c + int2(1, 1), seed), u.x), u.y);
}

// Fractal noise 0..1 (mean 0.5) over periods of 7, 2.6, 0.95 and 0.35 m; an octave fades to its
// mean once its period spans under ~5 pixels (fp: pixel footprint in metres), so the mask never
// aliases and stays smooth at every distance.
float BlendFbm(float2 p, float fp, uint seed)
{
    const float size[4] = {7.0, 2.6, 0.95, 0.35};
    const float wt[4] = {0.42, 0.30, 0.18, 0.10};
    float n = 0.0;
    [unroll] for (int k = 0; k < 4; ++k)
    {
        const float v = BlendValue(p / size[k] + float(k) * 17.13, seed + uint(k) * 0x9E3779B9u);
        n += wt[k] * lerp(0.5, v, saturate((size[k] / fp - 2.0) / 3.0));
    }
    return n;
}

// Cover visibility: 0 below the threshold t, 1 above, over `soft` share units. t stays in
// 0.15..0.85 and soft at most 0.3, so a share of exactly 0 or 1 is never touched by the noise.
float BlendMask(float c, float t, float soft)
{
    return saturate((c - clamp(t, 0.15, 0.85)) / soft + 0.5);
}

// The blended texel of a ground face. own: its own texel; p, dp: object-space xz and its screen
// derivatives (ddx, ddy); fwS: fwidth of the share (all taken in uniform control flow). Both faces
// of a boundary compute the same cover share, the same noise (seeded by the pair of classes, in the
// track's own space) and the same means, so the two sides meet without a line.
// dust: share of dust / sand / bare earth over a road or verge (rain turns it to mud, it holds
// less water film).
float3 TerrainBlend(VSOut i, float3 own, float2 p, float4 dp, float fwS, out float dust)
{
    dust = 0.0;
    BlendDesc d = (BlendDesc)0;
    if (!FetchBlend(i.material, i.blendLayer, d)) return own;
    float2 perMetre;
    const float2 uvN = BlendPlanarUv(d, p, perMetre);
    const float3 nbr = SampleBlendNbr(d, uvN, perMetre * dp.xy, perMetre * dp.zw);
    const bool nbrCover = (d.flags & 1u) != 0u;
    const float s = saturate(i.blendShare);
    const float c = nbrCover ? s : 1.0 - s;          // share of the covering material
    // At a patch boundary, use the same planar sample of each material
    // on either side. Away from the join keep the original mapping.
    const float edgeDistance = abs(c - d.edge);
    if (d.reverseLayer != 0u && edgeDistance < 0.20)
    {
        BlendDesc other = (BlendDesc)0;
        if (FetchBlend(i.material, d.reverseLayer, other))
        {
            float2 rate;
            const float2 uv = BlendPlanarUv(other, p, rate);
            const float3 sharedTexel = SampleBlendNbr(other, uv, rate * dp.xy, rate * dp.zw);
            own = lerp(sharedTexel, own, smoothstep(0.03, 0.20, edgeDistance));
        }
    }
    const float3 B = nbrCover ? own : nbr;            // covered (road, rock, grass under sand...)
    const float3 C = nbrCover ? nbr : own;            // cover
    const float3 Bm = nbrCover ? d.ownMean : d.nbrMean;
    const float3 Cm = nbrCover ? d.nbrMean : d.ownMean;
    // Height from the texels: bright grains stand up, dark gaps lie low; the cover settles in the
    // low spots of the covered material first.
    const float hB = Lum3(B) - Lum3(Bm), hC = Lum3(C) - Lum3(Cm);
    const float fp = max(max(length(dp.xy), length(dp.zw)), 1e-4);
    const float soft = clamp(2.5 * fwS, 0.08, 0.3);
    const uint seed = 0x51ED27u + min(d.ownClass, d.nbrClass) * 977u + max(d.ownClass, d.nbrClass) * 131u;
    const float n = BlendFbm(p, fp, seed);
    const float n2 = BlendFbm(p * 1.7 + 31.7, fp, seed ^ 0xA511E9B3u);
    float3 r;
    if (d.style == 1u)
    {
        // Road into desert: a film of fine dust thickens towards the sand, the road takes the
        // sand's tone and its dark and its grain show through less (thinner on the cars' paths:
        // baked in the share); drifts creep onto the edge, filling the road's low spots first.
        const float wind = lerp(0.7, 1.2, BlendValue(p / 11.0, seed ^ 0x1234567u));
        const float k = saturate(smoothstep(0.0, 0.55, c) * wind) * 0.88;
        const float3 dustCol = lerp(Cm, C, 0.3) * 0.97;
        const float3 dusty = lerp(B, dustCol + (B - Bm) * 0.2, k);
        // Drifts: the sand's tone with a fine grain near the road; the sand texture's own large
        // shapes only deeper in, where the face is the sand itself.
        const float grainW = saturate((0.12 / fp - 2.0) / 3.0);
        const float grain = lerp(1.0, 0.9 + 0.2 * BlendValue(p / 0.12, seed ^ 0x2468ACEu), grainW);
        const float3 drift = lerp(lerp(Cm, C, 0.35) * grain, C, smoothstep(0.75, 1.0, c));
        const float m = BlendMask(c, 0.5 + 1.5 * (n - 0.5) + 1.5 * hB - 0.4 * hC, max(soft, 0.12));
        r = lerp(dusty, drift, m);
        dust = max(k, m);
    }
    else if (d.style == 2u)
    {
        // Road edge into grass: the asphalt edge crumbles darker, a band of bare earth (the
        // grass's own shading, browned) with tufts reaching into it, then the grass.
        const float lc = clamp(Lum3(C) / max(Lum3(Cm), 0.05), 0.6, 1.4);
        const float3 soil = float3(0.33, 0.27, 0.20) * lc * lerp(0.85, 1.15, n2);
        const float md = BlendMask(c, 0.3 + 1.2 * (n2 - 0.5), soft);
        const float mg = BlendMask(c, 0.66 + 1.2 * (n - 0.5) - 1.5 * hC, soft);
        const float3 edge = B * (1.0 - 0.3 * smoothstep(0.05, 0.3, c) * smoothstep(0.45, 0.65, n));
        r = lerp(lerp(edge, soil, md), C, mg);
        dust = 0.5 * md * (1.0 - mg);
    }
    else if (d.style == 4u)
    {
        // Snow: patches with a band of grey slush, the ground beside it darkened by melt water.
        const float m = BlendMask(c, 0.5 + 1.5 * (n - 0.5) - 1.2 * (hC - hB), soft);
        const float band = saturate(1.0 - abs(c - 0.5) * 1.6); // wide and faint: a band, never a line
        const float3 wetB = B * (1.0 - 0.35 * smoothstep(0.0, 0.5, c));
        const float3 slush = lerp(C * float3(0.78, 0.80, 0.84), Bm * 0.55 + 0.1, 0.3);
        r = lerp(wetB, lerp(C, slush, band * 0.55), m);
    }
    else
    {
        // Patchy (grass / dirt / sand / gravel / rock): patches along the noise and the texels'
        // relief, a faint moist rim around them.
        const float m = BlendMask(c, 0.5 + 1.6 * (n - 0.5) - 1.5 * (hC - hB), soft);
        r = lerp(B, C, m) * (1.0 - 0.4 * m * (1.0 - m));
    }
    return r;
}

float FresnelSchlick(float f0, float cosTheta)
{
    const float m = 1.0 - saturate(cosTheta);
    const float m2 = m * m;
    return f0 + (1.0 - f0) * m2 * m2 * m;
}

float Luma(float3 c)
{
    return dot(c, float3(0.299, 0.587, 0.114));
}

// Keeps a direction off zero on every axis (slab tests divide by it).
float3 SafeDir(float3 d)
{
    return float3(d.x >= 0.0 ? max(d.x, 1e-4) : min(d.x, -1e-4), d.y >= 0.0 ? max(d.y, 1e-4) : min(d.y, -1e-4),
                  d.z >= 0.0 ? max(d.z, 1e-4) : min(d.z, -1e-4));
}

// Light arriving at pos along dir (rgb; a = 1 where the ray reaches the sky: sun glint). Ray traced
// with RT reflections on; otherwise the sky, with no glint (no shadow test).
float4 LightAlong(float3 pos, float3 dir, float dist)
{
#ifdef RT
    if (g_reflections > 0.5)
    {
        const float pixelAngle = 1.2 / g_renderSize.y;
        return TraceReflection(pos, dir, dist * pixelAngle, pixelAngle);
    }
#endif
    return float4(SkyColor(dir), 0.0);
}

// Entry distance of a ray into an axis-aligned box (1e9 when it misses). invD = 1 / direction.
float BoxHit(float3 o, float3 invD, float3 lo, float3 hi)
{
    const float3 t0 = (lo - o) * invD;
    const float3 t1 = (hi - o) * invD;
    const float3 tn = min(t0, t1);
    const float3 tf = max(t0, t1);
    const float a = max(tn.x, max(tn.y, tn.z));
    const float b = min(tf.x, min(tf.y, tf.z));
    return b >= max(a, 0.0) ? max(a, 0.0) : 1e9;
}

// Car cabin behind a window, in the model space of the draw (cabin from g_surface.yzw: beltline,
// roof, seat backs): two seats with headrests, dark trim below the beltline, the headliner, and
// the far windows, through which the rest of the world shows. P, d: point on the glass and view
// direction (world), dist: eye distance. Returns the light leaving the cabin towards the eye.
float3 CarCabin(float3 P, float3 d, float dist)
{
    const float3x3 R = (float3x3)g_world; // rows: model axes in world space (rigid, maybe scaled)
    const float s2 = max(dot(R[0], R[0]), 1e-6);
    const float3 o = mul(R, P - g_world[3].xyz) / s2;
    const float3 dir = SafeDir(normalize(mul(R, d)));
    const float3 inv = 1.0 / dir;
    const bool known = g_surface.z > g_surface.y;
    const float halfCm = floor((g_surface.w + 5.0) / 10.0);
    const float belt = known ? g_surface.y : 0.95;
    const float roof = known ? g_surface.z : 1.40;
    const float seatZ = known ? g_surface.w - 10.0 * halfCm : 0.40;
    const float halfW = known ? halfCm * 0.01 : 1.1;
    // Cabin box: the ray leaves it through the far windows (above the beltline), the trim and
    // dashboard (below) or the headliner (top).
    const float3 tA = (float3(-halfW, belt - 0.55, seatZ - 1.6) - o) * inv;
    const float3 tB = (float3(halfW, roof - 0.03, seatZ + 0.9) - o) * inv;
    const float3 tF = max(tA, tB);
    const float tExit = max(min(tF.x, min(tF.y, tF.z)), 0.0);
    float tSeat = 1e9;
    const float sw = saturate(halfW / 1.15); // seat spacing and width follow the cabin
    [unroll] for (int s = -1; s <= 1; s += 2)
    {
        const float x = 0.45 * sw * float(s);
        const float w = 0.25 * sw, wh = 0.13 * sw;
        tSeat = min(tSeat, BoxHit(o, inv, float3(x - w, belt - 0.36, seatZ - 0.02), float3(x + w, belt + 0.20, seatZ + 0.12)));
        tSeat = min(tSeat, BoxHit(o, inv, float3(x - wh, belt + 0.26, seatZ + 0.02), float3(x + wh, belt + 0.46, seatZ + 0.13)));
        tSeat = min(tSeat, BoxHit(o, inv, float3(x - w, belt - 0.48, seatZ - 0.62), float3(x + w, belt - 0.32, seatZ - 0.02)));
    }
    const float3 daylight = g_fogColor; // what comes in through the glass
    if (tSeat < tExit)
    {
        // Dark upholstery, lit from above through the canopy.
        const float y = o.y + dir.y * tSeat;
        return float3(0.075, 0.070, 0.068) * daylight * (0.45 + 0.75 * saturate((y - belt + 0.5) / 0.95));
    }
    if (tExit == tF.y && dir.y > 0.0) return float3(0.14, 0.14, 0.13) * daylight; // headliner
    const float yExit = o.y + dir.y * tExit;
    if (yExit > belt + 0.03)
    {
        // The far windows: the world beyond, through a second pane.
        const float3 beyond = P + d * (tExit * sqrt(s2) + 0.45);
        return LightAlong(beyond, d, dist + tExit).rgb * float3(0.62, 0.68, 0.66);
    }
    return float3(0.032, 0.032, 0.034) * daylight; // door trim, dashboard, floor
}

float3 ShadeCarGlass(float3 P, float3 n, float3 ng, float3 v, float dist)
{
    const float F = FresnelSchlick(0.045, dot(n, v));
    float3 r = reflect(-v, n);
    const float below = dot(r, ng);
    if (below < 0.02) r = normalize(r + ng * (0.02 - below));
    const float4 hit = LightAlong(P + ng * 0.02, r, dist);
    // Laminated, slightly green-grey tinted glass: the reflection off the inner surface and the
    // cabin are seen through the tint.
    const float3 tint = float3(0.60, 0.67, 0.65);
    float3 c = F * hit.rgb * float3(0.94, 0.98, 0.97) + (1.0 - F) * CarCabin(P, -v, dist) * tint;
    c += float3(1.0, 0.95, 0.85) * hit.a * pow(saturate(dot(r, g_sunDir)), 3000.0) * saturate(F * 12.0);
    return c;
}

// Rooms behind building glass (interior mapping): a regular grid of rooms in facade space (bay
// 4.2 m, storey 3.5 m, 7 m deep) with ceiling, floor, back and side walls. Each room varies (dark,
// daylit or lit by ceiling lamps; wall tint; desks) from a hash of its cell and facade, with no
// per-pane data. P: point on the glass, d: view direction into the building, nOut: facade normal
// (out of the building), fp: pixel footprint at the glass (m).
float3 RoomInterior(float3 P, float3 d, float3 nOut, float fp)
{
    float3 T = cross(float3(0.0, 1.0, 0.0), nOut);
    T = dot(T, T) > 1e-6 ? normalize(T) : float3(1.0, 0.0, 0.0);
    const float3 B = cross(nOut, T);
    const float3 room = float3(4.2, 3.5, 7.0);
    const float3 o = float3(dot(P, T), dot(P, B), 0.0);
    const float3 dir = SafeDir(float3(dot(d, T), dot(d, B), max(-dot(d, nOut), 0.05)));
    const float2 cell = floor(o.xy / room.xy);
    const float3 lo = float3(cell * room.xy, 0.0);
    const float3 hi = lo + room;
    const float tx = ((dir.x > 0.0 ? hi.x : lo.x) - o.x) / dir.x;
    const float ty = ((dir.y > 0.0 ? hi.y : lo.y) - o.y) / dir.y;
    const float tz = (hi.z - o.z) / dir.z;
    const float t = min(tx, min(ty, tz));
    const float3 q = o + dir * t - lo; // hit in the room: x along the facade, y up, z depth
    const int2 ic = int2(cell);
    const uint face = uint(int(round(nOut.x * 3.0)) + 4 + (int(round(nOut.z * 3.0)) + 4) * 9);
    const uint rs = HashU(uint(ic.x) * 0x9E3779B1u ^ HashU(uint(ic.y) + face * 0x85EBCA77u));
    const float h0 = Hash01(rs), h1 = Hash01(rs ^ 0x68E31DA4u), h2 = Hash01(rs ^ 0xB5297A4Du);
    // Daylight follows the track's sky (the fog colour): night tracks get dark rooms, and more
    // of them with the ceiling lights on.
    // At night (the city lamps' switch, g_miscLook.w) most rooms of a city light up, in warm and
    // cool tints, a few dark ones between them.
    const float night = g_miscLook.w;
    const float day = saturate(Luma(g_fogColor) / 0.55) * (1.0 - night);
    const float daylight = (h0 < 0.22 ? 0.18 : 0.7 + 0.6 * h1) * day; // some rooms dark (blinds, empty)
    const bool lamps = h0 > lerp(0.45, 0.7, day) - 0.15 * night;      // ceiling lights on
    const float3 lampCol = h2 < 0.5 ? float3(1.0, 0.88, 0.70) : float3(0.88, 0.94, 1.0);
    const float3 wall = lerp(float3(0.80, 0.76, 0.68), float3(0.70, 0.75, 0.80), h2) * (0.75 + 0.35 * h1);
    const float3 floorCol = h1 < 0.55 ? float3(0.28, 0.28, 0.30) : float3(0.42, 0.31, 0.22);
    const float depthLight = exp(-q.z * 0.3); // daylight falls off away from the windows
    // Footprint at the hit (m): soft pattern edges, no aliasing at a distance.
    const float soft = fp * (1.0 + t * 0.5) + 0.02;
    float3 albedo;
    float light;
    float glow = 0.0;
    float corner;
    if (t == tz)
    {
        // Back wall, with desks and cabinets along it.
        const float desk = step(q.y, 0.95) * step(0.25, frac(q.x / 2.1 + h1));
        albedo = wall * lerp(1.0, 0.32, desk);
        light = 0.35 + 0.35 * depthLight;
        corner = min(min(q.x, room.x - q.x), min(q.y, room.y - q.y));
    }
    else if (t == ty)
    {
        if (dir.y > 0.0)
        {
            albedo = float3(0.86, 0.86, 0.84);
            light = 0.30 + 0.45 * depthLight;
            if (lamps)
            {
                // Ceiling light panels, 0.5 x 1.1 m on a 1.8 x 2.4 m grid.
                const float2 g = abs(frac(float2(q.x / 1.8, q.z / 2.4)) - 0.5);
                const float2 e = 1.0 - smoothstep(float2(0.14, 0.23) - soft / float2(1.8, 2.4), float2(0.14, 0.23), g);
                glow = e.x * e.y;
            }
        }
        else
        {
            albedo = floorCol;
            light = 0.45 + 0.8 * depthLight;
        }
        corner = min(min(q.x, room.x - q.x), room.z - q.z);
    }
    else
    {
        albedo = wall * 0.92;
        light = 0.3 + 0.5 * depthLight;
        corner = min(min(q.y, room.y - q.y), room.z - q.z);
    }
    light *= 0.55 + 0.45 * saturate(corner / 0.8); // darker where surfaces meet
    float3 c = albedo * light * daylight * 0.24;
    // Lit rooms: brighter at night (the room is the only light), varied per room.
    const float roomLight = 1.0 + 3.0 * g_windowLights * night * (0.6 + 0.8 * h2);
    if (lamps) c += (albedo * 0.12 * lampCol + lampCol * glow * 0.42) * roomLight;
    // Slab edge behind the top of each storey: a darker band at the glass.
    c *= lerp(1.0, 0.45, smoothstep(room.y - 0.26, room.y - 0.20, o.y - lo.y));
    return c;
}

// Building pane (HD reflectivity paneR >= 0.6). texel: the pane art (dirt, blinds, curtains),
// texelLit: the same after the sun / shadow term.
float3 ShadeBuildingGlass(float3 P, float3 n, float3 ng, float3 v, float dist, float paneR, float3 texel,
                          float3 texelLit)
{
    float3 T = cross(float3(0.0, 1.0, 0.0), n);
    T = dot(T, T) > 1e-6 ? normalize(T) : float3(1.0, 0.0, 0.0);
    const float3 B = cross(n, T);
    const float fp = dist * 1.2 / g_renderSize.y;
    // Every pane has its own reflectivity level (tools/glass_textures.py): it seeds a slight tilt
    // (real panes are not coplanar, reflections break from pane to pane) and the waviness of
    // float glass. Faded out where mip filtering blends panes and frames.
    const uint ps = HashU(uint(paneR * 255.0 + 0.5) + 0x51ED27u);
    const float detail = 1.0 - smoothstep(0.06, 0.2, fp);
    const float2 tilt = (float2(ps & 0xFFFFu, ps >> 16) / 65535.0 - 0.5) * 0.03 * detail;
    const float wave = sin(dot(P, B) * 4.1 + float(ps & 0xFFu) * 0.1) * 0.0035 * detail;
    const float3 np = normalize(n + T * tilt.x + B * (tilt.y + wave));
    // Architectural glass: double glazing, often with a solar-control coating: F0 0.12..0.24 from
    // the pane's reflectivity (0.6..0.9).
    const float F = FresnelSchlick(lerp(0.12, 0.24, saturate((paneR - 0.6) / 0.3)), dot(np, v));
    float3 r = reflect(-v, np);
    const float below = dot(r, ng);
    if (below < 0.02) r = normalize(r + ng * (0.02 - below));
    const float4 hit = LightAlong(P + ng * 0.02, r, dist);
    // Behind the glass: the rooms, or blinds and curtains right behind it (the bright texels of
    // the pane art), plus a faint film of dust on the glass.
    const float occl = smoothstep(0.28, 0.34, Luma(texel));
    const float3 rooms = RoomInterior(P, -v, n, fp) * float3(0.62, 0.68, 0.68);
    // Blinds and curtains glow warm at night, lit from the room behind (per pane, some dark).
    const float backlit = g_miscLook.w * g_windowLights * (Hash01(ps ^ 0x2545F491u) < 0.6 ? 1.0 : 0.1);
    const float3 curtain = texelLit * 0.75 + texel * float3(1.0, 0.82, 0.6) * 0.55 * backlit;
    const float3 behind = lerp(rooms, curtain, occl) + texelLit * 0.10 * (1.0 - occl);
    float3 c = F * hit.rgb * float3(0.92, 0.96, 0.97) + (1.0 - F) * behind;
    c += float3(1.0, 0.95, 0.85) * hit.a * pow(saturate(dot(r, g_sunDir)), 3000.0) * saturate(F * 12.0);
    return c;
}


float3 ApplyFog(float3 color, float3 worldPos)
{
    float dist = length(worldPos - g_cameraPos);
    float tau = dist * g_fogDensity;
    if (g_bankCount > 0) tau += FogBankDepth(g_cameraPos, (worldPos - g_cameraPos) / max(dist, 1e-4), dist);
    float f = 1.0 - exp(-tau);
    return lerp(color, FogColorAlong(worldPos - g_cameraPos), saturate(f));
}

// Surface depth in metres, cavity contrast, and maximum world-space pixel footprint.
float3 GroundReliefProfile(float3 color, uint materialClass, out float2 levels)
{
    levels = float2(0.04, 0.72);
    // The class IDs are the SCHD v2 classes emitted by tools/hd_materials.py.
    if (materialClass == 1)
    {
        // A shallow height span for the aggregate embedded in asphalt.
        levels.y = 0.45;
        return float3(0.009, 0.04, 0.14);
    }
    if (materialClass == 3) return float3(0.016, 0.07, 0.19); // grass
    if (materialClass == 4) return float3(0.026, 0.09, 0.24); // dirt, sand and gravel
    if (materialClass == 5) return float3(0.012, 0.05, 0.15); // concrete
    if (materialClass == 6) return float3(0.031, 0.11, 0.26); // stone
    if (materialClass != 0) return 0.0; // known non-ground classes

    // Older texture packs have no labels. Blend profiles from the texture's hue and lightness.
    const float luma = Lum3(color);
    const float chroma = max(color.r, max(color.g, color.b)) - min(color.r, min(color.g, color.b));
    const float snow = smoothstep(0.53, 0.82, luma) * (1.0 - smoothstep(0.06, 0.22, chroma));
    const float soil = smoothstep(0.03, 0.15, color.r - color.b) *
                       smoothstep(0.55, 0.77, color.g / max(color.r, 0.01));
    const float grass = smoothstep(0.015, 0.10, color.g - max(color.r, color.b));
    const float stone = smoothstep(0.25, 0.55, luma) * (1.0 - snow);
    const float water = smoothstep(0.03, 0.15, color.b - color.r) *
                        smoothstep(-0.04, 0.02, color.b - color.g);
    float3 profile = lerp(float3(0.009, 0.04, 0.14), float3(0.026, 0.08, 0.22), stone);
    profile = lerp(profile, float3(0.026, 0.09, 0.24), soil);
    profile = lerp(profile, float3(0.016, 0.07, 0.19), grass);
    levels = lerp(float2(0.04, 0.65), float2(0.38, 0.96), snow);
    return lerp(profile, float3(0.014, 0.05, 0.18), snow) * (1.0 - water);
}

// Ground relief from the already filtered surface texture, with no extra texture samples.
float ApplyGroundRelief(VSOut i, uint materialClass, float3 planeNormal, inout float3 base, out float3 normal)
{
    normal = planeNormal;
    const bool textured = i.pattern == 5 ||
                          (i.pattern == 7 && i.texBase != 0xFFFFFFFFu && (i.texSize & 1u) == 0u);
    if (g_extra.x != -2.0 || !textured || i.shade != 0 || g_textureFilter <= 0.5 ||
        planeNormal.y <= 0.48 || i.refl.y > 0.0)
        return 0.0;

    const bool paving = i.pattern == 5 && abs(i.color.a * 255.0 - 253.0) < 0.5;
    const float gain = paving ? g_materialLook.x : g_materialLook.y;
    const float3 viewOffset = g_cameraPos - i.worldPos;
    const float distance2 = dot(viewOffset, viewOffset);
    if (gain <= 0.0 || distance2 >= 115.0 * 115.0) return 0.0;

    float2 levels = float2(0.04, 0.55);
    float3 profile = float3(0.045, 0.12, 0.28); // tagged Rally paving
    if (!paving) profile = GroundReliefProfile(base, materialClass, levels);
    if (profile.x <= 0.0) return 0.0;

    const float3 dx = ddx_fine(i.worldPos), dy = ddy_fine(i.worldPos);
    const float footprint = sqrt(max(dot(dx, dx), dot(dy, dy)));
    const float height = smoothstep(levels.x, levels.y, Lum3(base));
    const float2 heightDelta = float2(ddx_fine(height), ddy_fine(height));
    // Fade subpixel texture and near-grazing pixels before they produce shimmer.
    const float strength = gain * smoothstep(0.48, 0.70, planeNormal.y) *
                           (1.0 - smoothstep(45.0 * 45.0, 115.0 * 115.0, distance2)) *
                           (1.0 - smoothstep(profile.z * 0.30, profile.z, footprint));
    if (strength <= 0.0) return 0.0;

    const float3 x = cross(dy, planeNormal), y = cross(planeNormal, dx);
    const float det = dot(dx, x);
    const float3 bump = (heightDelta.x * x + heightDelta.y * y) *
                        (profile.x * strength * sign(det) / max(abs(det), 1e-7));
    normal = normalize(planeNormal - bump * min(1.0, 0.65 / max(length(bump), 1e-6)));
    base *= 1.0 - profile.y * saturate(strength) * (1.0 - height);
    return strength;
}

// Content pack material (pattern 7, src/ContentPack.*): texBase = layer of g_packTex
// (0xFFFFFFFF = none), texSize = flags (bit 0 alpha mask, bit 1 unlit, bits 8..15 cutoff,
// 16..23 roughness, 24..31 metallic), colour = base colour factor x vertex colour (sRGB values,
// like the textures). Lit in every mode: sun (ray-traced shadow when on) and sky ambient,
// normalised Blinn-Phong highlight, Schlick Fresnel reflection of the sky gradient. A sunlit
// surface facing up comes out near its texture colour, like the unlit original content.
float3 PackShade(VSOut i)
{
    const uint flags = i.texSize;
    float4 c = i.color;
    if (i.texBase != 0xFFFFFFFFu) c *= g_packTex.Sample(g_wrap, float3(i.uv, float(i.texBase)));
    if (flags & 1u) clip(c.a - float((flags >> 8) & 255u) / 255.0);
    if (flags & 2u)
    {
        // Unlit / emissive (lamps). Bit 2 (0x4): a night lamp's lens (street lamps, floodlights,
        // feat/street-lamps): bright while the city lamps are on (g_miscLook.w), dim glass by day.
        if (flags & 4u) return c.rgb * lerp(0.18, 1.6, g_miscLook.w);
        return c.rgb;
    }
    // Winding is consistent in packs (no two-sided flip); double-sided faces come duplicated.
    const float3 planeNormal = normalize(i.normal);
    float3 n;
    float3 base = c.rgb;
    ApplyGroundRelief(i, 0u, planeNormal, base, n);
    c.rgb = base;
    const float3 v = normalize(g_cameraPos - i.worldPos);
    const float rough = max(float((flags >> 16) & 255u) / 255.0, 0.03);
    const float metal = float(flags >> 24) / 255.0;
    const float ndl = dot(n, g_sunDir);
    float sun = saturate(ndl);
#ifdef RT
    if (g_rtShadows > 0.5 && dot(planeNormal, g_sunDir) > 0.0) sun *= SunVisibility(i.worldPos, planeNormal);
#endif
    // Time of day / weather: the Environment's key light (sun or moon) and sky light take over
    // with the lit model's weight (0 by clear day: the fixed day light as before).
    const float3 sunColor = lerp(float3(1.0, 0.97, 0.90), g_sunColor, g_lightBlend);
    const float3 ambient = lerp(lerp(float3(0.22, 0.21, 0.20), float3(0.40, 0.45, 0.55), 0.5 + 0.5 * n.y),
                                g_ambient * (0.8 + 0.2 * n.y), g_lightBlend);
    const float power = min(2.0 / max(pow(rough, 4.0), 1e-6) - 2.0, 2048.0);
    const float spec = pow(saturate(dot(n, normalize(v + g_sunDir))), power) * (power + 8.0) / 25.13;
    const float3 f0 = lerp(float3(0.04, 0.04, 0.04), c.rgb, metal);
    const float3 fresnel = f0 + (1.0 - f0) * pow(1.0 - saturate(dot(n, v)), 5.0) * (1.0 - rough);
    const float3 r = reflect(-v, n);
    const float3 sky = lerp(g_fogColor, g_skyTop, sqrt(saturate(r.y))) * EnvironmentLightAny();
    float3 diffuse = c.rgb * (1.0 - metal) * (sunColor * sun + ambient);
    float3 specular = fresnel * (sunColor * spec * sun + sky * (1.0 - rough) * (1.0 - rough));
    if (g_lightCount > 0)
    {
        // Car lamps and lit fixtures (headlight pools, red light behind braking cars).
        const LampLight ll = LocalLights(i.worldPos, n, planeNormal, v, c.rgb, 0.0);
        diffuse += c.rgb * (1.0 - metal) * ll.diffuse;
        specular += ll.specular + ll.emissive;
    }
    return diffuse + specular;
}

#include "Water.hlsli"

// Screamer 1's DETAIL (S1-072 increment 3b): nothing is drawn beyond g_view.x along the view axis (0 = everything), as
// the original drops a face wholly beyond its far depth and clips one across it. Clip w = the view depth.
void ViewCut(float3 worldPos)
{
    if (g_view.x > 0.0 && mul(float4(worldPos, 1.0), g_viewProj).w > g_view.x) discard;
}

#include "BodyFinish.hlsli"
#include "CabinFinish.hlsli"
#include "WheelFinish.hlsli"

PSOut PSMain(VSOut i)
{
    // Terrain blend inputs, taken in uniform control flow: object-space ground position (the
    // track's own frame, also on a course leg), its screen derivatives, the share's.
    const float2 blendP = i.objPos.xz;
    const float4 blendDp = float4(ddx(blendP), ddy(blendP));
    const float blendFw = fwidth(i.blendShare);
    const float fractureFp = length(fwidth(i.objPos));
    ViewCut(i.worldPos);
    if (ArchWheel(g_extra.x)) clip(WheelClearance(i.objPos, g_surface.yzw, g_extra));
    // The bonnet points along model -Z. Clip only this camera's opaque
    // body, leaving the full shell in the shadow and reflection passes.
    if (g_extra.x == kS2Bonnet) clip(g_extra.y - i.objPos.z);
    // Waterfalls: the procedural water (Water.hlsli); with it off the falls are the original's
    // frame 0 (alpha tested, below) and the pool is not drawn.
    if (i.pattern == kPatternWaterfall || i.pattern == kPatternPool)
    {
        if (g_water.x > 0.5) return WaterPS(i);
        if (i.pattern == kPatternPool) discard;
    }
    if (i.pattern == 7)
    {
        PSOut po;
        po.color = float4(ApplyFog(PackShade(i), i.worldPos), 1.0);
        po.color.rgb += LampBeams(i.worldPos, i.svPos.xy); // lamp light in fog / rain
        po.motion = MotionVector(i.curClip, i.prevClip);
        return po;
    }
    float3 n = normalize(i.normal);
    // Two-sided lighting: original faces are not guaranteed to be wound consistently.
    if (dot(n, g_cameraPos - i.worldPos) < 0.0) n = -n;
    LampCoverage(i.fade, i.svPos.xy); // emissive draws fading in
    float emission = i.emissive;
    float3 base;
    float envReflect = 0.0; // reflectivity of the texel (opaque HD materials: 1 - alpha)
    uint materialClass = 0u;
    if (i.pattern == 5 || i.pattern == 6 || i.pattern == kPatternWaterfall)
    {
        const bool alphaTest = i.pattern != 5;
        const uint ptr = i.flipbook - 1u;
        FlipbookPair frames = (FlipbookPair)0;
        if (i.flipbook != 0u) frames = FlipbookFrames(ptr);
        float4 t;
        const bool hd = g_hdTextures > 0.5 && i.material != 0;
        // Blend raw coverage before the cutout test. SampleHd normally sharpens
        // coverage for a single frame, which would bias intermediate frames.
        if (hd) t = SampleHd(i.uv, i.material + frames.first, alphaTest && frames.weight == 0.0, materialClass);
        else
        {
            uint texBase = i.texBase;
            if (i.flipbook != 0u) texBase = FlipbookBase(texBase, ptr, frames.first);
            t = SampleAtlas(i.uv, texBase, i.texSize, alphaTest);
        }
        if (frames.weight > 0.0)
        {
            float4 b;
            uint unusedClass;
            if (hd) b = SampleHd(i.uv, i.material + frames.second, false, unusedClass);
            else b = SampleAtlas(i.uv, FlipbookBase(i.texBase, ptr, frames.second), i.texSize, alphaTest);
            // Only dissolve pixels whose silhouettes differ. Unchanged edges
            // retain the same cutout threshold as the original.
            if (alphaTest && (t.a >= 0.5) != (b.a >= 0.5))
            {
                const float coverage = t.a >= 0.5 ? 1.0 - frames.weight : frames.weight;
                clip(coverage - PixelNoise(i.svPos.xy));
                t = t.a >= 0.5 ? t : b;
            }
            else t = BlendFlipbook(t, b, frames.weight, alphaTest);
        }
        if (alphaTest) clip(t.a - 0.5);
        base = t.rgb;
        if (g_extra.x == -3.0)
        {
            // Paired rear panel (RearLampPanel.h). Compare the original frames even
            // with HD paint so sharpening and upscaling cannot turn trim into a lens.
            const float3 off = SampleAtlas(i.uv, uint(g_extra.y), i.texSize, false).rgb;
            const float3 on = hd ? SampleAtlas(i.uv, i.texBase, i.texSize, false).rgb : t.rgb;
            emission = RearLampMask(on.r, max(on.g, on.b), off.r, max(off.g, off.b), g_extra.z, g_extra.w);
            clip(emission - 0.001);
            base = lerp(off, base, emission);
        }
        // Rebuilt 3D plants also draw leaf materials opaque: there the HD alpha is coverage.
        if (!alphaTest && i.shade == 0 && g_hdTextures > 0.5 && i.material != 0) envReflect = 1.0 - t.a;
        if (i.shade != 0)
        {
            // Rebuilt 3D plants: baked shading; leaf cards fade from centre to rim (vertex
            // alpha) and are cut along the foliage, dark gaps between leaves first.
            if (alphaTest) clip(i.color.a - LeafCut(t.rgb));
            base *= i.color.rgb;
        }
    }
    else
    {
        base = ApplyPattern(i.pattern, i.color.rgb, i.uv);
    }
    // Visibility and wetness use the original surface orientation. Bump affects shading only.
    const float3 planeNormal = n;
    const float relief = ApplyGroundRelief(i, materialClass, planeNormal, base, n);
    float blendDust = 0.0;
    if (i.blendLayer != 0u) base = TerrainBlend(i, base, blendP, blendDp, blendFw, blendDust);
    base = DamageSurface(base, i.damage, i.damageFlags, i.objPos); // car damage (Damage.hlsli)
    float3 lit;
    float sunVis = 1.0;
    const float rainWet = RainWetness(i.worldPos, planeNormal, i.shade);
    // Wet dust and bare earth turn to mud; preserve the relief-normal visibility contract.
    if (blendDust > 0.0) base = lerp(base, base * float3(0.52, 0.45, 0.38), saturate(rainWet * 1.5) * blendDust);
    if (g_unlit > 0.5)
    {
        // The original writes texels unshaded: their painted lighting is the look.
        lit = base;
#ifdef RT
        if (g_rtShadows > 0.5)
        {
            // Ray-traced sun: shadowed or sun-facing-away surfaces get skylight only.
            float ndl = dot(n, g_sunDir);
            float vis = dot(planeNormal, g_sunDir) > 0.0 ? SunVisibility(i.worldPos, planeNormal) : 0.0;
            sunVis = vis;
            float sun = vis * smoothstep(0.0, 0.2, ndl);
            float3 shade = (1.0 - g_shadowStrength) * float3(0.88, 0.93, 1.06);
            lit = base * lerp(shade, float3(1.0, 1.0, 1.0), sun);
        }
#endif
        // Time of day, weather, car lamps (lit unchanged at noon in clear weather).
        lit = ShadeEnvironment(lit, base, i.worldPos, n, planeNormal, sunVis, rainWet, emission);
        // Painted noon still shows the small change in sun-facing angle.
        if (relief > 0.0)
            lit *= 1.0 + 0.55 * (1.0 - g_lightBlend) * sunVis *
                   (saturate(dot(n, g_sunDir)) - saturate(dot(planeNormal, g_sunDir)));
        // Cockpits at dusk and night: the instrument lights keep the dashboard readable.
        // (As the sky light fades: none under a grey midday sky.)
        if (i.cabin > 0.0 && g_lightBlend > 0.0)
            lit += base * float3(0.34, 0.30, 0.24) * (i.cabin * g_lightBlend * saturate(1.0 - 2.0 * Lum3(g_ambient)));
    }
    else
    {
        float ndl = saturate(dot(n, g_sunDir));
        float sky = 0.5 + 0.5 * n.y;
        lit = base * (ndl * float3(1.0, 0.96, 0.88) * 0.85 + lerp(float3(0.18, 0.17, 0.16), float3(0.30, 0.36, 0.45), sky));
    }
    // Apply the fixture return before the paint and tyre finish so seams,
    // tread, damage, direct lighting and reflections retain their contrast.
    if (any(g_roadBounce.rgb > 0.0) && i.pattern != kPatternMirror && i.refl.y == 0.0 &&
        (!FinishShell(g_extra.x) || i.refl.x > 0.0))
    {
        const float h = i.worldPos.y - g_roadBounce.w;
        lit += base * g_roadBounce.rgb * RoadBounceWeight(h, planeNormal.y, Lum3(base), Lum3(lit));
    }
    float3 reflectionNormal = planeNormal;
    float2 lacquer = 0.0;
    if (g_extra.x < kFinishShell && i.pattern != kPatternMirror && i.refl.y == 0.0)
    {
        const bool hdFinish = g_hdTextures > 0.5;
        if (hdFinish && FinishShell(g_extra.x) && i.refl.x > 0.0)
            BodyFinish(i, planeNormal, base, sunVis, lit, reflectionNormal, lacquer);
        else if (hdFinish && (g_extra.x == kFinishTyre || g_extra.x == kFinishHub))
            lit = WheelFinish(i, n, base, lit, sunVis);
        else if (FinishInterior(g_extra.x) && (hdFinish || (i.pattern == 0u && i.texBase == kS2InteriorTag)))
            lit = CabinFinish(i, lit, n, sunVis, base);
    }
    if (i.pattern == kPatternMirror)
    {
        // Cockpit rear-view mirror: ray traced (the road behind through the rear window); without
        // ray tracing a dim sky.
        const float3 toEyeM = g_cameraPos - i.worldPos;
        const float distM = length(toEyeM);
        float3 rm = reflect(-toEyeM / max(distM, 1e-4), n);
        // Turn the outgoing ray in the camera car's frame. Its +X points
        // left, +Y up, +Z aft. Leave the damaged surface and origin intact.
        const float2 aim = i.cabin > 0 ? g_mirrorCentre.xy :
                           (i.objPos.x > 0 ? g_mirrorSides.xy : g_mirrorSides.zw);
        if (any(aim != 0))
        {
            const float3x3 axes = (float3x3)g_world;
            float3 r = mul(axes, rm);
            float2 s, c;
            sincos(aim, s, c);
            r.xz = r.xz * c.x + float2(-r.z, r.x) * s.x;
            r.yz = r.yz * c.y + float2(r.z, -r.y) * s.y;
            rm = normalize(mul(r, axes));
        }
        lit = SkyColor(rm) * 0.35;
#ifdef RT
        if (g_reflections > 0.5)
        {
            const float pixelAngle = 1.2 / g_renderSize.y;
            lit = TraceReflection(i.worldPos + n * 0.01, rm, distM * pixelAngle, pixelAngle).rgb * 0.9;
        }
#endif
    }
    // Ground faces (n.y >= 0.7: what the exporter counts as drivable, so banked and climbing road
    // too) reflect only through rain: never in dry weather, whatever the HD reflectivity says.
    const float ground = smoothstep(0.55, 0.7, planeNormal.y);
    // Glass look: car windows (bit 15) and building panes (HD reflectivity >= 0.6, written by
    // tools/glass_textures.py; ground faces and plants never) are shaded as glass below, the rest
    // of the reflectivity goes through the plain reflection blend.
    float carGlass = 0.0;
    float paneGlass = 0.0;
    float3 ng = n;
    if (g_glass > 0.5)
    {
        carGlass = i.refl.y;
        // Building glass on the track only: car materials never (their glass is bit 15).
        paneGlass = (1.0 - ground) * (1.0 - saturate(i.refl.x)) * smoothstep(0.45, 0.6, envReflect);
        ng = cross(ddx(i.worldPos), ddy(i.worldPos));
        ng = dot(ng, ng) > 1e-20 ? normalize(ng) : n;
        if (dot(ng, g_cameraPos - i.worldPos) < 0.0) ng = -ng;
    }
#ifdef RT
    if (g_reflections > 0.5)
    {
        // The water film forms on asphalt, concrete, markings and kerbs, not on grass, soil or
        // plants.
        // Dusty or muddy road holds less of a film (terrain blend).
        const float wet = rainWet * (1.0 - TerrainLike(base)) * (1.0 - 0.85 * blendDust);
        // Scorched paint loses its clear coat (jet scorch, Damage.hlsli).
        lit = ApplyReflection(lit, i.worldPos, reflectionNormal, i.refl.x * (1.0 - carGlass) * DamageGloss(i.damage, i.damageFlags),
                              i.refl.y * (1.0 - carGlass), envReflect * (1.0 - ground) * (1.0 - paneGlass), wet, lacquer);
    }
#endif
    if (carGlass + paneGlass > 0.0)
    {
        const float3 toEye = g_cameraPos - i.worldPos;
        const float dist = length(toEye);
        const float3 v = toEye / max(dist, 1e-4);
        const float3 nv = dot(n, ng) < 0.0 ? -n : n;
        float3 g;
        if (carGlass > 0.0) g = ShadeCarGlass(i.worldPos, nv, ng, v, dist);
        else g = ShadeBuildingGlass(i.worldPos, nv, ng, v, dist, envReflect, base, lit);
        lit = lerp(lit, g, max(carGlass, paneGlass));
        // Jet scorch: a soot film over scorched car glass (Damage.hlsli).
        if (carGlass > 0.0) lit = lerp(lit, SootRadiance(v, nv, false), DamageSoot(i.damage, i.damageFlags, i.objPos));
    }

    PSOut o;
    lit = DamageRelief(lit, n, i.restNormal, i.damage.w, g_sunDir); // dents (Damage.hlsli)
    if (i.damage.z < 0.0 && (i.damageFlags & kDamageTorn) == 0u)
    {
        const bool window = (i.damageFlags & kDamageGlass) != 0u;
        const float3 view = normalize(g_cameraPos - i.worldPos);
        const Fracture cuts = DamageFracture(i.objPos, i.restNormal, view, i.damage.y, fractureFp, i.damageFlags, window);
        const float4 layer = FractureLayer(cuts, lit, false);
        lit = lerp(lit, layer.rgb, layer.a);
    }
    o.color = float4(ApplyFog(lit, i.worldPos), 1.0);
    o.color.rgb += LampBeams(i.worldPos, i.svPos.xy); // lamp light in fog / rain
    o.motion = MotionVector(i.curClip, i.prevClip);
    return o;
}

// ---- Car glass over the cockpits (cockpit round) --------------------------------------------
// Drawn after the opaque pass with premultiplied blending: the cockpit and driver, or the world
// seen from inside, are rasterised behind the glass. The glass adds a Fresnel reflection (from
// inside: the dashboard on the windscreen), its tint, and in rain drops that gather on the glass,
// refract what lies behind them, run back with speed and are cleared by the wipers.

struct GlassOut
{
    float4 color  : SV_Target0; // premultiplied: rgb added, a = 1 - transmittance
    float4 motion : SV_Target1; // a = 1 under rain drops (they move with the glass)
};

bool RaysTraced()
{
#ifdef RT
    return g_reflections > 0.5;
#else
    return false;
#endif
}

// Seconds since a wiper blade last passed over pm (model space), 1e4 where no blade passes.
// The blade moves sinusoidally (WiperTiming::Angle01): up in g_wiperHalf seconds, down in as many,
// then rests g_wiperPause; g_extra.y is this car's time in that cycle.
float WipedAge(float3 pm, uint m)
{
    if (g_extra.y < 0.0) return 1e4;
    const float4 wa = g_wipers[m * 4 + 0];
    const float4 wb = g_wipers[m * 4 + 1];
    const float4 wn = g_wipers[m * 4 + 2];
    const float4 wp = g_wipers[m * 4 + 3];
    const float3 side = cross(wn.xyz, wp.xyz); // the blade at angle a points along park cos a + side sin a
    const float half = max(g_wiperHalf, 0.05);
    const float cycle = 2.0 * half + g_wiperPause;
    float age = 1e4;
    [unroll] for (int k = 0; k < 2; ++k)
    {
        if (float(k) >= wp.w) break;
        const float3 d = pm - (k == 0 ? wa.xyz : wb.xyz);
        const float h = dot(d, wn.xyz);
        const float3 dp = d - wn.xyz * h;
        const float r = length(dp);
        if (abs(h) > 0.06 || r < wb.w * 0.92 || r > wa.w * 1.02) continue;
        const float u = atan2(dot(dp, side), dot(dp, wp.xyz)) / wn.w;
        if (u < 0.0 || u > 1.0) continue;
        const float tUp = half * acos(clamp(1.0 - 2.0 * u, -1.0, 1.0)) / 3.14159265;
        const float tDown = 2.0 * half - tUp;
        const float t = g_extra.y;
        age = min(age, t >= tDown ? t - tDown : (t >= tUp ? t - tUp : t + cycle - tDown));
    }
    return age;
}

// One layer of drops on a grid (cell, metres) in flow space (y along the flow, stretched for
// streaks). level: share of the cells holding a drop now (grows with the time since the wipe),
// density: the most it can be. Returns coverage, lens offset (xy, in the p frame) and rim.
float4 DropLayer(float2 p, float cell, float level, float density, float stretch, float2 flow, uint seed, float fp)
{
    const float2 side = float2(-flow.y, flow.x);
    const float2 q = float2(dot(p, side), dot(p, flow) / stretch) / cell;
    const float2 id = floor(q);
    const float2 f = q - id;
    const uint h = HashU(uint(int(id.x)) * 0x8DA6B343u ^ HashU(uint(int(id.y)) * 0xD8163841u + seed));
    const float h0 = Hash01(h) * density;
    if (h0 > level) return 0.0;
    const float grow = 0.45 + 0.55 * saturate((level - h0) / max(0.15 * density, 1e-3));
    const float radius = (0.16 + 0.17 * Hash01(h ^ 0x9E3779B9u)) * grow;
    const float2 centre = 0.5 + (float2(Hash01(h ^ 0x632BE5ABu), Hash01(h ^ 0x85157AF5u)) - 0.5) * (1.0 - 2.0 * radius);
    const float2 dl = (f - centre) / radius;
    const float d = length(dl);
    const float aa = clamp(fp / (cell * radius), 0.02, 1.0);
    // Radius on screen (pixels). Drops under ~1.5 pixels fade into the film (PSGlass): single
    // pixels whose motion differs from the scene behind them are smeared by DLSS into streaks.
    const float rpx = cell * radius / max(fp, 1e-5);
    const float cov = (1.0 - smoothstep(1.0 - aa, 1.0 + aa, d)) * smoothstep(0.8, 1.6, rpx);
    const float2 off = side * dl.x + flow * dl.y;
    return float4(cov, off * cov, smoothstep(0.55, 1.0, d) * cov);
}

GlassOut PSGlass(VSOut i)
{
    ViewCut(i.worldPos);
    // Cockpit round 2: dial glass (g_extra.x = -1, src/Cockpit.cpp): clear, a faint reflection, no rain.
    const bool dialGlass = g_extra.x < -0.5;
    const float3 toEye = g_cameraPos - i.worldPos;
    const float dist = length(toEye);
    const float3 v = toEye / max(dist, 1e-4);
    const float3 nOut = normalize(i.normal);
    float3 ng = cross(ddx(i.worldPos), ddy(i.worldPos));
    ng = dot(ng, ng) > 1e-20 ? normalize(ng) : nOut;
    if (dot(ng, nOut) < 0.0) ng = -ng; // outward
    const bool inside = dot(ng, v) < 0.0; // seen from inside the car
    float3 nv = inside ? -nOut : nOut;
    const bool broken = !dialGlass && i.damage.z < 0.0 && (i.damageFlags & kDamageGlass) != 0u;
    const float fractureFp = length(fwidth(i.objPos));
    Fracture cuts = (Fracture)0;
    if (broken)
    {
        cuts = DamageFracture(i.objPos, i.restNormal, v, i.damage.y, fractureFp, i.damageFlags, true);
        nv = normalize(nv + (inside ? -cuts.tilt : cuts.tilt));
    }
    const float3 gv = inside ? -ng : ng;
    // Model space (the rain frame and the wipers live there).
    const float3x3 R = (float3x3)g_world;
    const float s2 = max(dot(R[0], R[0]), 1e-6);
    const float3 pm = mul(R, i.worldPos - g_world[3].xyz) / s2;
    const float3 nm = normalize(mul(R, ng));
    // Glass coordinates: the model position without the axis closest to the normal.
    const float3 an = abs(nm);
    float2 p;
    float3 tu, tv;
    if (an.y >= an.x && an.y >= an.z) { p = pm.xz; tu = float3(1, 0, 0); tv = float3(0, 0, 1); }
    else if (an.x >= an.z) { p = pm.zy; tu = float3(0, 0, 1); tv = float3(0, 1, 0); }
    else { p = pm.xy; tu = float3(1, 0, 0); tv = float3(0, 1, 0); }
    const float fp = length(fwidth(p)); // pixel footprint on the glass (m)

    // Reflection (Fresnel) over the transmitted scene. From inside without ray tracing the cabin is
    // not available to reflect: a dim interior colour.
    const float F = FresnelSchlick(0.045, dot(nv, v));
    float3 r = reflect(-v, nv);
    const float below = dot(r, gv);
    if (below < 0.02) r = normalize(r + gv * (0.02 - below));
    float4 hit = LightAlong(i.worldPos + gv * 0.02, r, dist);
    const bool driverPane = !dialGlass && g_surface.x == kS2InnerGlass;
    if ((inside || driverPane) && !RaysTraced()) hit = float4(0.05 * g_fogColor, 0.0);
    // Windscreens are clear, side and rear windows tinted (the glass look's tint).
    const bool screen = nm.z < -0.2 && an.x < 0.6;
    // From the seat a hard boundary between pane classifications can
    // draw a dark triangle across the mirror. Blend by the smooth pane
    // normal. Keep the geometric test for the wiper and rain coverage.
    const bool coated = inside && !dialGlass && g_surface.x == kFinishInnerGlass &&
                        g_hdTextures > 0.5 && g_glass > 0.5;
    const float3 pane = mul(R, nOut);
    const float front = smoothstep(0.08, 0.35, -pane.z) * (1.0 - smoothstep(0.46, 0.76, abs(pane.x)));
    const float transmission = coated ? lerp(0.75, 0.88, front) : (screen ? 0.84 : 0.60);
    // The local S2 glazing has only a few triangles across the curved
    // corners. Keep the windshield clear across their normal changes.
    const float T = driverPane ? 0.91 : (dialGlass ? 0.95 : (g_glass > 0.5 ? transmission : 0.88));
    const float k = driverPane ? min(0.10, F * 0.43)
                               : (coated ? F * (0.54 + 0.22 * front) : (g_glass > 0.5 ? F : 0.5 * F));
    float3 c = k * hit.rgb * float3(0.94, 0.98, 0.97);
    c += float3(1.0, 0.95, 0.85) * hit.a * pow(saturate(dot(r, g_sunDir)), 3000.0) * saturate(k * 12.0);
    float a = 1.0 - (1.0 - k) * T;

    float dropMask = 0.0;
    if (g_rain > 0.0 && !dialGlass)
    {
        const uint m = min(uint(g_extra.x + 0.5), 7u); // g_wipers holds 8 models
        const float age = WipedAge(pm, m);
        // Gathers again after a wipe; side and rear windows face the rain less than the screen.
        const float cover = (1.0 - exp(-age * (0.12 + 1.5 * g_rain))) * (screen ? 1.0 : 0.5);
        const float speed = g_extra.w;
        float3 flow3 = float3(0.0, 0.0, 1.0) - nm * nm.z; // drops run back along the glass
        float2 flow = float2(dot(flow3, tu), dot(flow3, tv));
        flow = dot(flow, flow) > 1e-6 ? normalize(flow) : float2(0.0, 1.0);
        const uint seed = uint(g_extra.x) * 0x51ED27u + 17u;
        float4 d0 = DropLayer(p, 0.011, cover * (0.22 + 0.45 * g_rain), 0.67, 1.0, flow, seed, fp);
        float4 d1 = DropLayer(p, 0.026, cover * (0.10 + 0.28 * g_rain), 0.38, 1.0, flow, seed ^ 0xA5A5u, fp);
        // Running drops: carried back by the airflow, stretched into streaks at speed.
        float4 d2 = DropLayer(p - flow * g_extra.z, 0.018, cover * speed * (0.3 + 0.4 * g_rain), 0.7,
                              1.0 + 5.0 * speed, flow, seed ^ 0x3C3Cu, fp);
        float4 dsum = d0;
        float lensCell = 0.011;
        if (d1.x > dsum.x) { dsum = d1; lensCell = 0.026; }
        if (d2.x > dsum.x) { dsum = d2; lensCell = 0.018 * 0.4; } // a thin rivulet bends the view less
        // Drops too small for the pixels (DropLayer fades them): a faint film instead. The small
        // drops' typical radius is 2.8 mm.
        const float detail = smoothstep(0.8, 1.6, 0.0028 / max(fp, 1e-5));
        const float cov = dsum.x;
        if (cov > 0.001)
        {
            // A drop is a small lens: it shows an inverted, bent view of what lies behind it. The
            // bend is limited by the drop's size on screen: the lens maps tens of degrees of the
            // world onto the drop, and a drop a few pixels wide shows that as coloured speckle
            // (with or without DLSS); small drops are beads that darken and catch the sky.
            const float lens = saturate((lensCell * 0.25 / max(fp, 1e-5) - 2.0) / 25.0);
            const float3 offW = mul(tu * dsum.y + tv * dsum.z, R) / sqrt(s2);
            // Weak lenses need no ray: the drop darkens what is already behind it (premultiplied:
            // through the transmittance); only the bent share of the view is traced.
            const float lensMix = saturate(lens * 3.0);
            float3 refr = 0.0;
            if (lensMix > 0.01)
            {
                const float3 dirR = normalize(-v - offW * 0.8 * lens);
                refr = RaysTraced() ? LightAlong(i.worldPos - gv * 0.03, dirR, dist).rgb : SkyColor(dirR) * 0.6;
            }
            const float k = 0.8 * (1.0 - 0.7 * dsum.w); // dark rim
            // Sky highlight on the upper side of the drop (its curved surface, not the lens).
            const float3 hl = 0.25 * Luma(g_fogColor) * pow(saturate(dot(normalize(offW + nv * 0.6), float3(0.0, 1.0, 0.0))), 6.0);
            const float ad = cov * (inside ? 0.92 : 0.6);
            c = ad * (k * lensMix * refr + k * (1.0 - lensMix) * c + hl) + (1.0 - ad) * c;
            a = 1.0 - (1.0 - a) * (1.0 - ad * (1.0 - k * (1.0 - lensMix)));
            // Drop pixels move with the glass (the motion target's alpha selects the glass's
            // motion); edges included, so DLSS does not drag their colour along the scene.
            dropMask = step(0.3, cov);
        }
        const float film = (1.0 - detail) * cover * 0.12 * g_rain;
        c = c * (1.0 - film) + g_fogColor * 0.35 * film;
        a = 1.0 - (1.0 - film) * (1.0 - a);
    }
    // Jet scorch: soot on the glass (Damage.hlsli), seen from outside and from the cockpit: it takes
    // a little of the view through the glass (90% of its coverage) and adds its own haze.
    const float soot = DamageSoot(i.damage, i.damageFlags, i.objPos);
    if (soot > 0.0)
    {
        c = c * (1.0 - soot) + SootRadiance(v, nOut, inside) * soot;
        a = 1.0 - (1.0 - 0.9 * soot) * (1.0 - a);
    }
    if (broken)
    {
        const float4 layer = FractureLayer(cuts, hit.rgb, inside);
        c = lerp(c, layer.rgb, layer.a);
        a = lerp(a, 1.0, layer.a);
        dropMask = max(dropMask, step(0.20, layer.a));
    }
    // Fog over the glass's own contribution (what lies behind it is fogged already).
    const float fog = saturate(1.0 - exp(-dist * g_fogDensity));
    GlassOut o;
    o.color = float4(lerp(c, g_fogColor * a, fog), a);
    o.motion = float4(MotionVector(i.curClip, i.prevClip), 0.0, dropMask);
    return o;
}

// ---------------------------------------------------------------------------------------
// Sky: full-screen triangle on the far plane (z = 0 with reversed-Z), drawn with
// depth test EQUAL so it only covers pixels where no geometry was written.

struct SkyOut
{
    float4 svPos : SV_Position;
    float2 ndc   : TEXCOORD0;
};

SkyOut VSSky(uint id : SV_VertexID)
{
    float2 t = float2((id << 1) & 2, id & 2);
    SkyOut o;
    o.ndc = t * float2(2.0, -2.0) + float2(-1.0, 1.0);
    o.svPos = float4(o.ndc, 0.0, 1.0);
    return o;
}

PSOut PSSky(SkyOut i)
{
    // Remove the jitter so the direction matches the un-jittered camera.
    float2 ndc = i.ndc - g_jitterClip;
    if (g_anim.y > 0.5)
    {
        // The scene's screen backdrop (the original S1 menu's still picture, src/S1MenuScene.*): fixed to the screen,
        // its 4:3 core (u g_anim.z .. g_anim.w) the full height, centred; the side extensions and then their outer
        // columns beyond (clamped). Sampled at the un-jittered position like geometry, so DLSS gathers its detail; no
        // motion.
        const float fx = 0.5 + 0.5 * ndc.x * (g_renderSize.x / g_renderSize.y) * 0.75;
        PSOut b;
        b.color = float4(g_skyHd.SampleLevel(g_aniso, float2(lerp(g_anim.z, g_anim.w, fx), 0.5 - 0.5 * ndc.y), 0).rgb, 1.0);
        b.motion = float2(0.0, 0.0);
        return b;
    }
    float4 farPoint = mul(float4(ndc, 0.0, 1.0), g_invViewProj);
    float3 dir = normalize(farPoint.xyz / farPoint.w - g_cameraPos);
    float3 c = SkyColor(dir);

    // Points at infinity: w = 0 removes camera translation, leaving rotation only.
    float4 curClip = mul(float4(dir, 0.0), g_viewProj);
    float4 prevClip = mul(float4(dir, 0.0), g_prevViewProj);

    // Fog banks hide the sky behind them (the sky is not fogged by ApplyFog).
    if (g_bankCount > 0) c = lerp(c, FogColorAlong(dir), 1.0 - exp(-FogBankDepth(g_cameraPos, dir, 2000.0)));

    PSOut o;
    o.color = float4(c, 1.0);
    o.color.rgb += LampScatter(g_cameraPos, dir, 2000.0, i.svPos.xy);
    o.motion = MotionVector(curClip, prevClip);
    return o;
}
