// Realistic vegetation (feat/vegetation, feat/grass-far): instanced procedural trees with far
// impostors, GPU grass in two bands (blades near, grass cards far) and grass-ground shading.
// Drawn after the scene's draws and before the sky, with their own root signatures
// (src/RendererVegetation.cpp), into the same colour / motion / depth targets. Registers:
//   b0 FrameCB (the scene's per-frame buffer; only its first rows are declared here)
//   b4 VegetationCB (wind now and in the previous frame, times, grass and fade parameters)
//   b5 DrawCB (per draw: record base, LOD, prototype height and bounds / grass tile range)
//   t0 atlas, t1 TLAS, t2 indices, t3 vertices (ray-traced sun shadows, as in Scene.hlsl; t2 / t3
//      also feed the grass-ground pass)
//   t8 vegetation texture array (layers of tools/veg_textures.py, mipmapped)
//   t9 instances, t10 per-vertex wind attributes, t11 draw records (trees), t14 grass tiles
//   t12 grass triangles, t13 grass clusters and far cards (draw), t18 grass-ground triangles
//   (t15 is feat/env-damage's trample map)
//   t16 / t17 tree impostors: colour / normal (prototypes x kImpostorViews layers, mipmapped)
//   u0 grass clusters and far cards, u1 grass draw arguments (two DrawInstanced records)
//   s2 anisotropic sampler, wrapping; s3 anisotropic sampler, clamped (impostors)
// Matrices: row-vector convention, as Scene.hlsl.

#include "FinishRoles.hlsli"

cbuffer FrameCB : register(b0)
{
    row_major float4x4 g_viewProj;
    row_major float4x4 g_prevViewProj;
    row_major float4x4 g_invViewProj;
    float3 g_cameraPos;
    float  g_time;
    float3 g_sunDir;
    float  g_fogDensity;
    float3 g_fogColor;
    float  g_textureFilter;
    float3 g_skyTop;
    float  g_skyRow;
    float2 g_jitterClip;
    float2 g_renderSize;
    float  g_unlit;
    float  g_rtShadows;
    float  g_shadowStrength;
    float  g_hdTextures;
    // Scene.hlsl's FrameCB continues with the same layout: feat/rt-reflections' row, then
    // feat/lighting-weather's block (only its first rows are read here).
    float  g_reflections;
    float  g_wetness;
    float  g_glass;
    float  g_reflectPad;
    float3 g_sunColor;                  // lit model: main directional light (sun, or the moon)
    float  g_lightBlend;                // 0 = the original day look, 1 = lit model
    float3 g_ambient;                   // lit model: sky light
    float  g_rain;                      // 0..1 rain intensity
    float3 g_skyTint;
    float  g_stars;
    float3 g_skyGlow;
    float  g_skyFog;
    float3 g_moonDir;
    float  g_moon;
    float3 g_rainDir;
    float  g_emissiveGain;
    float4 g_wetLook;
    float4 g_lampLook;                  // x falloff k, y n.l exponent, z highlight power, w wet gloss
    float4 g_streakLook;
    float4 g_envLook;                   // z beam scatter gain
    float  g_miscX;
    float  g_miscSkyGrey;
    float  g_scatterMin;                // beams skipped below this scattering coefficient
    float  g_miscW;
    float4 g_wheelRows[kArchSlots * 2];
};

#include "WheelArch.hlsli"

// Car lamps and lit fixtures (Scene.hlsl's LightCB, root CBV b2, pixel shader): headlight pools on
// the grass and trees and the beams in the air in front of them, as Scene.hlsl's LocalLights and
// LampScatter (keep in step) without shadow rays and wet streaks.
#define MAX_LOCAL_LIGHTS 16
#define MAX_FOG_BANKS 8
cbuffer LightCB : register(b2)
{
    uint   g_lightCount;
    float  g_lightShadows;
    uint   g_bankCount;                         // fog banks (Scene.hlsl's FogBankDepth)
    float  g_bankInvHeight;
    float4 g_lightPosRange[MAX_LOCAL_LIGHTS];   // origin (world), range (m)
    float4 g_lightDirCos[MAX_LOCAL_LIGHTS];     // axis, cos of the outer cone angle
    float4 g_lightColorCos[MAX_LOCAL_LIGHTS];   // colour * intensity, cos of the inner cone angle
    float4 g_lightParams[MAX_LOCAL_LIGHTS];     // z kind (0 head, 1 brake / tail, 2 exhaust)
    float4 g_lightMedium[MAX_LOCAL_LIGHTS / 4]; // fog density between the camera and each light
    float4 g_bankCenter[MAX_FOG_BANKS];
    float4 g_bankAxis[MAX_FOG_BANKS];
    uint   g_poolCount;                         // fixture pools (Scene.hlsl's PoolLights)
    float3 g_poolPad;
    float4 g_poolPosRange[24];
    float4 g_poolDirCos[24];
    float4 g_poolColorCos[24];
    float4 g_lightScatter;
};

float3 VegPools(float3 p, float3 n, float wrap)
{
    float3 sum = 0.0;
    [loop] for (uint k = 0; k < g_poolCount; ++k)
    {
        const float4 pr = g_poolPosRange[k];
        const float3 d = pr.xyz - p;
        const float dist = length(d);
        if (dist > pr.w) continue;
        const float3 l = d / max(dist, 1e-4);
        const float ndl = lerp(saturate(dot(n, l)), saturate((dot(n, l) + 0.5) / 1.5), wrap);
        if (ndl <= 0.0) continue;
        const float cone = smoothstep(g_poolDirCos[k].w, g_poolColorCos[k].w, dot(-l, g_poolDirCos[k].xyz));
        const float x = dist / pr.w;
        float window = saturate(1.0 - x * x * x * x);
        window *= window;
        sum += g_poolColorCos[k].rgb * (cone * window / (1.0 + g_lampLook.x * x * x) * pow(ndl, g_lampLook.y));
    }
    return sum;
}

// Fog banks: Scene.hlsl's FogBankDepth (keep in step).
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

// Lamp light on a plant (multiplies its texture). wrap: 0 = n.l (bark, grass), 1 = wrapped (leaf
// cards lit through).
float3 VegLamps(float3 p, float3 n, float wrap)
{
    float3 sum = 0.0;
    [loop] for (uint k = 0; k < g_lightCount; ++k)
    {
        const float4 posRange = g_lightPosRange[k];
        const float3 d = posRange.xyz - p;
        const float dist = length(d);
        if (dist > posRange.w) continue;
        const float3 l = d / max(dist, 1e-4);
        float cone = smoothstep(g_lightDirCos[k].w, g_lightColorCos[k].w, dot(-l, g_lightDirCos[k].xyz));
        if (g_lightParams[k].z < 0.5) cone *= smoothstep(-0.3, -0.08, -l.y) * (1.0 - 0.7 * smoothstep(0.0, 0.08, -l.y));
        const float ndl = lerp(saturate(dot(n, l)), saturate((dot(n, l) + 0.5) / 1.5), wrap);
        if (cone <= 0.0 || ndl <= 0.0) continue;
        const float x = dist / posRange.w;
        float window = saturate(1.0 - x * x * x * x);
        window *= window;
        sum += g_lightColorCos[k].rgb * (cone * window / (1.0 + g_lampLook.x * x * x) * pow(ndl, g_lampLook.y));
    }
    return sum;
}

float VegPixelNoise(float2 pixel)
{
    const float2 p = pixel + float2(5.588, 3.177) * floor(frac(g_time * 0.731) * 64.0);
    return frac(52.9829189 * frac(dot(p, float2(0.06711056, 0.00583715))));
}

// Lamp light scattered by the air between the camera and p (Scene.hlsl's LampBeams).
float3 VegLampBeams(float3 p, float2 pixel)
{
    if (g_lightCount == 0 || g_envLook.z <= 0.0) return 0.0;
    const float3 o = g_cameraPos;
    const float tMax = length(p - o);
    const float3 dir = (p - o) / max(tMax, 1e-4);
    const float jitter = VegPixelNoise(pixel);
    float3 sum = 0.0;
    [loop] for (uint k = 0; k < g_lightCount; ++k)
    {
        const float medium = g_lightMedium[k >> 2][k & 3u];
        const float sigma = (medium + 0.004 * g_rain) * g_envLook.z;
        if (sigma < g_scatterMin) continue; // clear air: skipped as in Scene.hlsl
        const float4 posRange = g_lightPosRange[k];
        const float3 lo = posRange.xyz - o;
        const float t0 = dot(lo, dir);
        const float h2 = max(dot(lo, lo) - t0 * t0, 0.0);
        const float range2 = posRange.w * posRange.w;
        if (h2 >= range2) continue;
        const float halfChord = sqrt(range2 - h2);
        const float ta = max(t0 - halfChord, 0.0);
        const float tb = min(min(t0 + halfChord, tMax), 6.0 / max(medium, 1e-4)); // as Scene.hlsl
        if (tb <= ta) continue;
        const float d02 = range2 / max(g_lampLook.x, 1e-3);
        const float H = sqrt(d02 + h2);
        const float thA = atan((ta - t0) / H), thB = atan((tb - t0) / H);
        const float4 dirCos = g_lightDirCos[k];
        const float cosInner = g_lightColorCos[k].w;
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

// Time of day / weather (Scene.hlsl's ShadeEnvironment, without lamps): towards
// texture x (sky light + key light x visibility) as the lit model takes over; 0 by clear day.
float3 EnvironmentLit(float3 lit, float3 base, float3 n, float keyLight)
{
    if (g_lightBlend <= 0.0) return lit;
    return lerp(lit, base * (g_ambient * (0.8 + 0.2 * n.y) + g_sunColor * keyLight), g_lightBlend);
}

cbuffer VegetationCB : register(b4)
{
    float2 g_windDir;          // horizontal direction the wind blows towards (x, z), unit
    float  g_windStrength;     // 0 calm .. 1 storm
    float  g_windGust;         // 0 steady .. 1 gusty
    float2 g_prevWindDir;      // the same, previous frame (motion vectors)
    float  g_prevWindStrength;
    float  g_prevWindGust;
    float  g_vegTime;          // seconds
    float  g_vegPrevTime;
    float  g_grassCell;        // metres between cluster centres at full density
    float  g_grassFull;        // full density up to this distance
    float  g_grassMax;         // no blades beyond
    float  g_grassMaxClusters;
    float  g_grassBlades;      // blades per cluster near the camera
    float  g_grassFalloff;     // density (full / d)^falloff beyond g_grassFull
    // feat/grass-far. Grass distances are "effective": metres x g_grassDistScale, the ratio of the
    // reference projection (3840 x 1600 render, 62 deg) to this frame's, so the bands follow the
    // grass's size on screen (a lower render resolution or a wider field of view pulls them in).
    float  g_grassDistScale;
    float  g_ditherFrame;      // temporal dither phase (frame counter), 0 = fixed pattern (no TAA)
    float  g_farCell;          // metres between far-card centres (3 near cells)
    float  g_farMaxCards;
    float  g_farStart;         // far cards fade in from here (effective m) ...
    float  g_farFull;          // ... fully in here
    float  g_farEnd;           // ... and out to nothing at this distance (50 m ramp)
    float  g_farArea;          // vertical card area per m2 of ground at g_farStart
    float  g_groundStrength;   // grass-ground shading: 0 off .. 1
    float  g_viewDistance;     // how far the scene is drawn (m along the view axis; 0 = everything): Screamer 1's DETAIL
    float  g_groundPad1;
    float  g_groundPad2;
};

cbuffer DrawCB : register(b5)
{
    uint   g_recordBase;  // trees: first draw record of this draw; far grass compute: first far tile
    uint   g_drawLod;     // trees: LOD (0, 1, 2 = impostor) | prototype << 4
    float  g_protoHeight; // trees: prototype height (wind bend scale)
    uint   g_tileCount;   // grass compute: work tiles this dispatch
    float3 g_protoCentre; // impostors: the prototype's bounding sphere (prototype space, m)
    float  g_protoRadius;
};

static const uint kImpostorViews = 8u; // src/Vegetation.h

struct VegInstance
{
    float3 pos;
    float  cosYaw;
    float  sinYaw;
    float  scale;
    uint   proto;
    uint   tint; // RGB8 multiplier / 1.25, A8 wind phase
};

Texture2D<float4> g_atlas : register(t0);
Texture2DArray<float4> g_vegTex : register(t8);
Texture2DArray<float4> g_impColor : register(t16);  // rgb = texel x vertex colour, a = coverage
Texture2DArray<float4> g_impNormal : register(t17); // xyz = crown / bark normal (prototype space), a = 0 bark, 0.5 leaf, 1 snow
StructuredBuffer<VegInstance> g_instances : register(t9);
StructuredBuffer<uint2> g_wind : register(t10);    // x: main, branch, phase, flutter (u8 each); y: flags | layer << 8
StructuredBuffer<uint2> g_records : register(t11); // x: instance, y: dither range lo | hi << 16 (unorm16)
SamplerState g_wrap : register(s2);
SamplerState g_clampAniso : register(s3);
ByteAddressBuffer g_indices : register(t2);
ByteAddressBuffer g_vertices : register(t3);

struct PSOut
{
    float4 color  : SV_Target0;
    float2 motion : SV_Target1;
};

float2 ClipToUv(float4 clip)
{
    return (clip.xy / clip.w) * float2(0.5, -0.5) + 0.5;
}

float2 MotionVector(float4 curClip, float4 prevClip)
{
    return ClipToUv(prevClip) - ClipToUv(curClip);
}

float FogAmount(float3 worldPos) // pixel shaders only (fog banks: LightCB)
{
    const float dist = length(worldPos - g_cameraPos);
    float tau = dist * g_fogDensity;
    if (g_bankCount > 0) tau += FogBankDepth(g_cameraPos, (worldPos - g_cameraPos) / max(dist, 1e-4), dist);
    return saturate(1.0 - exp(-tau));
}

float3 ApplyFog(float3 color, float3 worldPos) // pixel shaders only
{
    return lerp(color, g_fogColor, FogAmount(worldPos));
}

float4 AtlasTexel(uint base, int2 t)
{
    uint addr = base + uint(t.y) * 256u + uint(t.x);
    return g_atlas.Load(int3(addr & 255u, addr >> 8, 0));
}

uint Hash(uint x)
{
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    x ^= x >> 16;
    return x;
}

float InterleavedGradientNoise(float2 p)
{
    return frac(52.9829189 * frac(dot(p, float2(0.06711056, 0.00583715))));
}

// ---------------------------------------------------------------------------------------------
// Stochastic coverage (feat/grass-far). Fades are dithered: a pixel keeps a fading surface when
// its threshold lies inside the surface's coverage range. The threshold is interleaved gradient
// noise in screen space plus a golden-ratio step per frame (g_ditherFrame): under DLAA / DLSS
// every pixel runs through evenly spread thresholds within a few frames, so the temporal
// accumulation resolves a real fade instead of a fixed screen-door pattern; the motion vectors
// are the geometry's own (the noise moves nothing), so nothing smears. Without temporal
// anti-aliasing g_ditherFrame stays 0 (a stable pattern rather than flicker). seed decorrelates
// overlapping objects (two tufts at 50 % cover 75 %, not the same 50 %); the two LODs of one tree
// share it, so their complementary ranges never overlap or leave holes.
float DitherNoise(float2 pix, uint seed)
{
    return frac(InterleavedGradientNoise(pix) + 0.61803399 * g_ditherFrame + float(seed & 4095u) * 0.7548777);
}

// packed: lo | hi << 16, unorm16 thresholds; [0, 1) = always drawn.
bool DitherKeep(uint packed, float2 pix, uint seed)
{
    if (packed == 0xFFFF0000u) return true;
    const float lo = float(packed & 0xFFFFu) / 65535.0, hi = float(packed >> 16) / 65535.0;
    const float n = DitherNoise(pix, seed);
    return n >= lo && n < hi;
}

float2 HashGrad01(int2 c, uint seed)
{
    const uint h = Hash(uint(c.x) * 73856093u ^ uint(c.y) * 19349663u ^ seed);
    return float2(h & 0xFFFFu, h >> 16) / 65535.0;
}

// Value noise 0..1 with its derivatives (x: value, yz: d/dx, d/dy).
float3 ValueNoiseD(float2 p, uint seed)
{
    const float2 i = floor(p), f = p - i;
    const float2 u = f * f * (3.0 - 2.0 * f), du = 6.0 * f * (1.0 - f);
    const int2 c = int2(i);
    const float a = HashGrad01(c, seed).x, b = HashGrad01(c + int2(1, 0), seed).x;
    const float cc = HashGrad01(c + int2(0, 1), seed).x, d = HashGrad01(c + int2(1, 1), seed).x;
    const float k1 = b - a, k2 = cc - a, k3 = a - b - cc + d;
    return float3(a + k1 * u.x + k2 * u.y + k3 * u.x * u.y, du.x * (k1 + k3 * u.y), du.y * (k2 + k3 * u.x));
}

// The gust waves that bend the grass (GrassBend), without the per-blade phase: 0..1 across the
// field, travelling with the wind.
float GustWave(float2 xz)
{
    return 0.5 + 0.5 * sin(dot(xz, g_windDir) * 0.35 - g_vegTime * 2.3) *
                     (0.7 + 0.3 * sin(g_vegTime * 0.7 + dot(xz, float2(0.13, 0.11))));
}

// Grass seen from afar: lighter and silkier at grazing angles (the glossy sides and tips of the
// blades face the viewer, the soil between them is hidden), most when looking towards the sun
// (light scattered forward through the blades). Where a gust bends the grass more blades show
// their sides, so the sheen comes in patches (9 m) that travel across the field with the gust
// waves bending the blades and cards. Relative brightening, shared by the far blades, the far
// cards and the grass-ground shading so the bands meet without a step.
float3 GrassSheen(float3 v, float3 n, float vis, float2 xz)
{
    const float vn = saturate(dot(v, n));
    const float graze = (1.0 - vn) * (1.0 - vn) * (1.0 - vn);
    const float sunward = saturate(dot(-v, g_sunDir));
    const float fwd = sunward * sunward;
    const float windy = saturate(g_windStrength * 2.0);
    const float combed = 0.4 * ValueNoiseD(xz / 9.0, 0x2545F491u).x + 0.6 * lerp(0.5, GustWave(xz), windy);
    return float3(0.92, 0.97, 1.04) * graze * (0.08 + 0.20 * fwd * (0.35 + 0.65 * vis)) * lerp(0.55, 1.45, combed);
}

// The canopy's shade on the ground between the blades (grass-ground pass): as dark as the
// blades' mean (darker roots, the shade between them) where blades and cards stand, lighter
// towards the horizon where only the tips show; e = effective distance.
float CanopyShade(float e)
{
    return lerp(0.88, 0.97, smoothstep(g_farFull, g_farEnd, e));
}

#ifdef RT
// ---- Ray-traced sun visibility: same test as Scene.hlsl (keep in sync) ----------------------
RaytracingAccelerationStructure g_tlas : register(t1);

float LeafCut(float3 rgb)
{
    float lum = dot(rgb, float3(0.3, 0.5, 0.2));
    return 0.06 + 0.3 * saturate(1.0 - lum * 3.0);
}

// Alpha-tested materials (pattern 6) have holes; plant cards (bit 14) also cut along the vertex
// coverage. Content-pack materials (pattern 7, feat/content-pipeline) count as opaque here.
// Waterfalls (Scene.hlsl, Water.hlsli): the water of a fall (pattern 10, alpha 128..254) and its
// pool (11) cast no shadow; the rock of a fall (alpha 255) does.
float CandidateCoverage(uint tri, float2 bary)
{
    uint i0 = g_indices.Load(tri * 12 + 0);
    uint i1 = g_indices.Load(tri * 12 + 4);
    uint i2 = g_indices.Load(tri * 12 + 8);
    const uint pattern = g_vertices.Load(i0 * 48 + 36);
    if ((pattern & 0xFFu) == 11) return 0.0;
    const bool fall = (pattern & 0xFFu) == 10;
    if ((pattern & 0xFFu) != 6 && !fall) return 1.0;
    float2 uv0 = asfloat(g_vertices.Load2(i0 * 48 + 24));
    float2 uv1 = asfloat(g_vertices.Load2(i1 * 48 + 24));
    float2 uv2 = asfloat(g_vertices.Load2(i2 * 48 + 24));
    float2 uv = uv0 * (1.0 - bary.x - bary.y) + uv1 * bary.x + uv2 * bary.y;
    uint base = g_vertices.Load(i0 * 48 + 40);
    uint size = g_vertices.Load(i0 * 48 + 44);
    int2 maxT = int2(size & 0xFFFFu, size >> 16);
    float2 t = uv * (float2(maxT) + 1.0) / 256.0;
    float4 texel = AtlasTexel(base, clamp(int2(floor(t)), 0, maxT));
    if ((pattern & 0x4000u) != 0)
    {
        float a0 = float(g_vertices.Load(i0 * 48 + 32) >> 24) / 255.0;
        float a1 = float(g_vertices.Load(i1 * 48 + 32) >> 24) / 255.0;
        float a2 = float(g_vertices.Load(i2 * 48 + 32) >> 24) / 255.0;
        float cov = a0 * (1.0 - bary.x - bary.y) + a1 * bary.x + a2 * bary.y;
        if (cov < LeafCut(texel.rgb)) return 0.0;
    }
    if (fall) return texel.a > 254.5 / 255.0 ? 1.0 : 0.0;
    return texel.a;
}

// 1 = sunlit. tmin skips the immediate neighbourhood (leaves: the LOD1 shadow proxy differs
// from the LOD0 cards near the shaded point).
float SunVisibilityFrom(float3 origin, float tmin)
{
    RayDesc ray;
    ray.Origin = origin;
    ray.Direction = g_sunDir;
    ray.TMin = tmin;
    ray.TMax = 2000.0;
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
            if (CandidateCoverage(tri, q.CandidateTriangleBarycentrics()) > 0.5) q.CommitNonOpaqueTriangleHit();
        }
    }
    return q.CommittedStatus() == COMMITTED_TRIANGLE_HIT ? 0.0 : 1.0;
}
#endif

// ---------------------------------------------------------------------------------------------
// Wind (GPU Gems 3 ch. 16 style): main bend of the whole plant along the wind (weight = height
// fraction squared), branch sway with a phase per limb, fast leaf flutter along the normal.
// Gusts travel across the track with the wind.

float3 WindOffset(float3 rest, float3 plantPos, float3 nrm, uint4 w, float phase, float height, float t, float2 dir,
                  float strength, float gust)
{
    if (strength <= 0.0) return 0.0;
    const float3 d3 = float3(dir.x, 0.0, dir.y);
    const float mainW = w.x / 255.0, branchW = w.y / 255.0, bPhase = w.z / 255.0, flutterW = w.w / 255.0;
    const float ph = phase * 6.2832;
    const float travel = dot(plantPos.xz, dir) * 0.045;
    const float g = 0.5 + 0.5 * sin(t * 0.55 - travel + ph * 0.3) * sin(t * 0.21 + travel * 0.7 + 1.3);
    const float gustAmt = lerp(1.0, 0.35 + 1.3 * g, gust);
    // Taller plants sway slower.
    const float freq = 2.6 / sqrt(max(height, 1.0));
    const float sway = strength * gustAmt * (0.75 + 0.25 * sin(t * freq + ph));
    const float bend = sway * 0.045 * height * mainW * mainW;
    float3 off = d3 * bend;
    off.y -= bend * bend / max(height, 1.0) * 0.6 * mainW; // arc: the trunk keeps its length
    const float bph = bPhase * 6.2832 + ph;
    const float bsw = strength * branchW * (0.4 + 0.6 * gustAmt) *
                      (sin(t * 2.1 + bph) * 0.6 + sin(t * 3.7 + bph * 1.7) * 0.4);
    off += (d3 * 0.55 + float3(0.0, 0.45, 0.0) + float3(-dir.y, 0.0, dir.x) * 0.3) * bsw * min(0.12 * height, 0.9) * 0.35;
    const float fl = strength * flutterW * (0.3 + 0.7 * gustAmt) * sin(t * 11.0 + dot(rest, float3(3.1, 2.3, 2.7)) + bph);
    off += nrm * fl * 0.05;
    return off;
}

// ---------------------------------------------------------------------------------------------
// Trees. LOD0 / LOD1 / impostor, cross-faded over time with complementary dither ranges per
// instance (src/Vegetation.cpp SelectVegetation: hysteresis, fade seconds, fog-tied far fade).

struct VegIn
{
    float3 pos     : POSITION;
    float3 normal  : NORMAL;
    float2 uv      : TEXCOORD0;
    float4 color   : COLOR0;
    uint   pattern : PATTERN;
    uint   texBase : TEXBASE;
    uint   texSize : TEXSIZE;
};

struct VegOut
{
    float4 svPos    : SV_Position;
    float4 curClip  : TEXCOORD0;
    float4 prevClip : TEXCOORD1;
    float3 worldPos : TEXCOORD2;
    float3 restPos  : TEXCOORD3; // rest pose (the BLAS): shadow rays start here
    float2 uv       : TEXCOORD4;
    float3 normal   : NORMAL;
    float4 color    : COLOR0;
    nointerpolation uint flags : FLAGS; // wind flags | layer << 8
    nointerpolation uint dither : DITHER;
    nointerpolation uint seed : SEED;
};

VegOut VSVeg(VegIn i, uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    VegOut o;
    const uint2 rec = g_records[g_recordBase + iid];
    const VegInstance inst = g_instances[rec.x];
    const uint2 wv = g_wind[vid];
    const uint4 w = uint4(wv.x & 255u, (wv.x >> 8) & 255u, (wv.x >> 16) & 255u, wv.x >> 24);
    const float3 p = i.pos * inst.scale;
    const float c = inst.cosYaw, s = inst.sinYaw;
    const float3 rest = inst.pos + float3(p.x * c - p.z * s, p.y, p.x * s + p.z * c);
    const float3 n = float3(i.normal.x * c - i.normal.z * s, i.normal.y, i.normal.x * s + i.normal.z * c);
    const float phase = float(inst.tint >> 24) / 255.0;
    const float h = g_protoHeight * inst.scale;
    const float3 cur = rest + WindOffset(rest, inst.pos, n, w, phase, h, g_vegTime, g_windDir, g_windStrength, g_windGust);
    const float3 prev = rest + WindOffset(rest, inst.pos, n, w, phase, h, g_vegPrevTime, g_prevWindDir,
                                          g_prevWindStrength, g_prevWindGust);
    o.curClip = mul(float4(cur, 1.0), g_viewProj);
    o.prevClip = mul(float4(prev, 1.0), g_prevViewProj);
    o.svPos = o.curClip;
    o.svPos.xy += g_jitterClip * o.curClip.w;
    o.worldPos = cur;
    o.restPos = rest;
    o.uv = i.uv;
    o.normal = n;
    const float3 tint = float3(inst.tint & 255u, (inst.tint >> 8) & 255u, (inst.tint >> 16) & 255u) / 255.0 * 1.25;
    o.color = float4(i.color.rgb * tint, 1.0);
    o.flags = wv.y & 0xFFFFu;
    o.dither = rec.y;
    o.seed = rec.x;
    return o;
}

// Shading of a leaf (crown normal) or bark surface, shared by the meshes and the impostors.
// vis: sun visibility (ray-traced, 1 without), base: texture x colours.
float3 ShadeFoliage(float3 base, float3 nn, float3 v, float vis, bool leaf, bool snow)
{
    const float ndl = dot(nn, g_sunDir);
    // Same shadow colour as Scene.hlsl's ray-traced path; the textures carry the full colour.
    const float3 shade = (1.0 - g_shadowStrength) * float3(0.88, 0.93, 1.06);
    float3 lit;
    if (leaf)
    {
        // Crown normals (baked): wrapped lighting gives the crown its volume.
        const float wrap = saturate((ndl + 0.45) / 1.45);
        lit = base * lerp(shade, 1.0, vis * wrap);
        if (!snow) // not snow: sunlight through the leaves when the sun is behind
        {
            // Mostly on the crown's side away from the sun (the sunlit front already has the
            // direct light): glowing rims and backlit leaves, not lime highlights on top.
            const float back = saturate(dot(-v, g_sunDir));
            const float tr = (back * back * back * 0.5 + 0.12 * saturate(-ndl)) * vis * (1.0 - 0.75 * wrap);
            lit += base * float3(1.0, 1.08, 0.62) * tr;
        }
    }
    else
    {
        lit = base * lerp(shade, 1.0, vis * smoothstep(0.0, 0.2, ndl));
    }
    return EnvironmentLit(lit, base, nn, vis * (leaf ? saturate((ndl + 0.45) / 1.45) : smoothstep(0.0, 0.25, ndl)));
}

// Foliage reads olive rather than pure green: the sprite colours are lifted (LEAF_GAIN) and the
// brightest leaf texels came out lime; a little desaturation and warmth (not on snow).
float3 OliveLeaf(float3 base)
{
    return lerp(dot(base, float3(0.3, 0.59, 0.11)).xxx, base, 0.82) * float3(1.04, 0.98, 0.9);
}

// Screamer 1's DETAIL (S1-072 increment 3b, Scene.hlsl ViewCut): nothing beyond g_viewDistance along the view axis.
void ViewCut(float3 worldPos)
{
    if (g_viewDistance > 0.0 && mul(float4(worldPos, 1.0), g_viewProj).w > g_viewDistance) discard;
}

PSOut PSVeg(VegOut i)
{
    ViewCut(i.worldPos);
    // Cross-fades (LOD0 / LOD1 / impostor, far fade-in): complementary dither ranges.
    if (!DitherKeep(i.dither, i.svPos.xy, i.seed)) discard;
    const uint flags = i.flags & 255u, layer = i.flags >> 8;
    const bool leaf = (flags & 1u) != 0;
    const bool snow = (flags & 8u) != 0;
    float4 t = g_vegTex.Sample(g_wrap, float3(i.uv / 256.0, float(layer)));
    if (leaf) clip(t.a - 0.5);
    float3 base = t.rgb * i.color.rgb;
    if (leaf && !snow) base = OliveLeaf(base);
    float3 nn = normalize(i.normal);
    const float3 v = normalize(g_cameraPos - i.worldPos);
    if (!leaf && dot(nn, v) < 0.0) nn = -nn;
    float vis = 1.0;
#ifdef RT
    if (g_rtShadows > 0.5)
    {
        // Leaves: one ray from the sun side of the card (serves the lit side and the light
        // passing through); bark: the usual offset along the normal.
        const float ndl = dot(nn, g_sunDir);
        if (leaf) vis = SunVisibilityFrom(i.restPos + g_sunDir * 0.05, 0.35);
        else vis = ndl > 0.0 ? SunVisibilityFrom(i.restPos + nn * 0.03, 0.02) : 0.0;
    }
#endif
    float3 lit = ShadeFoliage(base, nn, v, vis, leaf, snow);
    if (g_lightCount > 0) lit += base * VegLamps(i.worldPos, nn, leaf ? 1.0 : 0.0);
    if (g_poolCount > 0) lit += base * VegPools(i.worldPos, nn, leaf ? 1.0 : 0.0);
    PSOut o;
    o.color = float4(ApplyFog(lit, i.worldPos) + VegLampBeams(i.worldPos, i.svPos.xy), 1.0);
    o.motion = MotionVector(i.curClip, i.prevClip);
    return o;
}

// ---- Impostors: far trees and forest strips as camera-facing quads ---------------------------
// Baked on the CPU at load (src/Vegetation.cpp BakeImpostors) from the LOD1 mesh: kImpostorViews
// views around the vertical axis (orthographic, the prototype's bounding square), colour with
// coverage and the crown / bark normals. The two views nearest to the camera's azimuth are
// blended. No ray-traced shadow of their own: the TLAS keeps every plant's LOD1 instance, so
// shadows stay the same through every fade.

struct ImpOut
{
    float4 svPos    : SV_Position;
    float4 curClip  : TEXCOORD0;
    float4 prevClip : TEXCOORD1;
    float3 worldPos : TEXCOORD2;
    float2 uv       : TEXCOORD3;
    nointerpolation uint2 layers : LAYERS;  // the two views
    nointerpolation float blend : BLEND;    // weight of the second view
    nointerpolation float2 yaw : YAW;       // instance cos, sin
    nointerpolation float4 tint : TINT;     // rgb tint, a = radius (m)
    nointerpolation uint dither : DITHER;
    nointerpolation uint seed : SEED;
};

static const float2 kQuad[6] = {float2(0, 0), float2(1, 0), float2(0, 1), float2(0, 1), float2(1, 0), float2(1, 1)};

ImpOut VSImpostor(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    ImpOut o;
    const uint2 rec = g_records[g_recordBase + iid];
    const VegInstance inst = g_instances[rec.x];
    const float c = inst.cosYaw, s = inst.sinYaw;
    const float3 pc = g_protoCentre * inst.scale;
    const float3 centre = inst.pos + float3(pc.x * c - pc.z * s, pc.y, pc.x * s + pc.z * c);
    const float R = g_protoRadius * inst.scale;
    float2 flat = g_cameraPos.xz - centre.xz;
    const float fl = length(flat);
    flat = fl > 1e-4 ? flat / fl : float2(1.0, 0.0);
    // Camera azimuth in prototype space (the bake's view k looks from angle k * 2 pi / views).
    const float2 local = float2(flat.x * c + flat.y * s, -flat.x * s + flat.y * c);
    float f = atan2(local.y, local.x) / 6.2831853 * float(kImpostorViews);
    if (f < 0.0) f += float(kImpostorViews);
    const uint k0 = uint(floor(f)) % kImpostorViews, k1 = (k0 + 1u) % kImpostorViews;
    const uint base = (g_drawLod >> 4) * kImpostorViews;
    const float2 q = kQuad[vid % 6u]; // u across, v down (0 = top)
    const float3 right = float3(-flat.y, 0.0, flat.x);
    const float3 p = centre + right * ((q.x - 0.5) * 2.0 * R) + float3(0.0, (0.5 - q.y) * 2.0 * R, 0.0);
    o.curClip = mul(float4(p, 1.0), g_viewProj);
    o.prevClip = mul(float4(p, 1.0), g_prevViewProj);
    o.svPos = o.curClip;
    o.svPos.xy += g_jitterClip * o.curClip.w;
    o.worldPos = p;
    o.uv = q;
    o.layers = uint2(base + k0, base + k1);
    o.blend = frac(f);
    o.yaw = float2(c, s);
    o.tint = float4(float3(inst.tint & 255u, (inst.tint >> 8) & 255u, (inst.tint >> 16) & 255u) / 255.0 * 1.25, R);
    o.dither = rec.y;
    o.seed = rec.x;
    return o;
}

PSOut PSImpostor(ImpOut i)
{
    ViewCut(i.worldPos);
    if (!DitherKeep(i.dither, i.svPos.xy, i.seed)) discard;
    const float4 c0 = g_impColor.Sample(g_clampAniso, float3(i.uv, float(i.layers.x)));
    const float4 c1 = g_impColor.Sample(g_clampAniso, float3(i.uv, float(i.layers.y)));
    const float4 c = lerp(c0, c1, i.blend);
    clip(c.a - 0.5);
    const float4 nr = lerp(g_impNormal.Sample(g_clampAniso, float3(i.uv, float(i.layers.x))),
                           g_impNormal.Sample(g_clampAniso, float3(i.uv, float(i.layers.y))), i.blend);
    const float3 nl = nr.xyz * 2.0 - 1.0;
    const float cy = i.yaw.x, sy = i.yaw.y;
    float3 nn = float3(nl.x * cy - nl.z * sy, nl.y, nl.x * sy + nl.z * cy);
    nn = dot(nn, nn) > 1e-6 ? normalize(nn) : float3(0.0, 1.0, 0.0);
    const bool leaf = nr.a > 0.25, snow = nr.a > 0.75;
    float3 base = c.rgb * i.tint.rgb;
    if (leaf && !snow) base = OliveLeaf(base);
    const float3 v = normalize(g_cameraPos - i.worldPos);
    float vis = 1.0;
#ifdef RT
    // Shadows of other things (hills, buildings, other plants) from outside the plant's own
    // bounding sphere: the quad lies in the plant's centre plane.
    if (g_rtShadows > 0.5) vis = SunVisibilityFrom(i.worldPos + g_sunDir * (2.05 * i.tint.a), 0.0);
#endif
    // The crown's own shade, which the meshes get from their shadow rays: the side away from
    // the sun is mostly in it (knob, tuned against the LOD1 look).
    const float self = lerp(0.12, 0.88, smoothstep(-0.3, 0.5, dot(nn, g_sunDir)));
    float3 lit = ShadeFoliage(base, nn, v, vis * (leaf ? self : 1.0), leaf, snow);
    if (g_lightCount > 0) lit += base * VegLamps(i.worldPos, nn, leaf ? 1.0 : 0.0);
    if (g_poolCount > 0) lit += base * VegPools(i.worldPos, nn, leaf ? 1.0 : 0.0);
    PSOut o;
    o.color = float4(ApplyFog(lit, i.worldPos) + VegLampBeams(i.worldPos, i.svPos.xy), 1.0);
    o.motion = MotionVector(i.curClip, i.prevClip);
    return o;
}

// ---------------------------------------------------------------------------------------------
// Grass. Compute: one 8 x 8 group per grass tile; a cluster of blades per cell on a world-space
// jittered grid (stable from frame to frame), thinned with the distance (the same clusters stay
// as the camera approaches, new ones grow in), coloured with the terrain texel under it, with the
// sun visibility of its base. Draw: blades built in the vertex shader from the cluster.
// feat/grass-far: every change with the distance is continuous (cluster size and dithered
// coverage, blade count, the band edges), and a second dispatch places grass cards in the far
// band; the grass-ground pass shades the grass terrain itself.

struct GrassTri
{
    float3 p0;
    uint   texBase;
    float3 p1;
    uint   texSize;
    float3 p2;
    uint   pad0;
    float2 uv0;
    float2 uv1;
    float2 uv2;
    float2 pad1;
};

struct GrassCluster // 32 bytes; far cards use the same record
{
    float3 pos;
    uint   colour; // RGB8 terrain colour, A8 sun visibility
    uint   normal; // terrain normal, 3 x 10 bits
    float  scale;  // blades: size factor (~0.45 .. 1.25); cards: width (m)
    uint   seed;
    // Dithered coverage (the fade) as unorm16 in bits 0..15; bits 16..31 trampled grass
    // (feat/env-damage: flattening 0..255 in 16..23, the direction the blades were pushed in 24..31).
    uint   alphaTrample;
};

float ClusterAlpha(GrassCluster cl)
{
    return float(cl.alphaTrample & 0xFFFFu) / 65535.0;
}

float ClusterFlatten(GrassCluster cl)
{
    return float((cl.alphaTrample >> 16) & 255u) / 255.0;
}

uint PackAlpha(float a)
{
    return uint(saturate(a) * 65535.0 + 0.5);
}

// Near tiles (src/Vegetation.h GrassTile): mask = cells under another ground surface, pad = the
// tile's block of feat/env-damage's trample map (0xFFFFFFFF none) once merged. Far tiles
// (the same 32 bytes): maskLo, maskHi, asuint(yMin), asuint(yMax) hold 2 bits per far cell, the
// clearance from the road (0 none: no card; 1 >= 0.15 m; 2 >= 0.4 m; 3 >= 0.85 m), and pad the
// trample summary (feat/env-damage: 4 x 8 bits, flattening per tile quadrant; 0 = untouched).
struct GrassTileGpu
{
    uint tri;
    int  cellX, cellZ;
    uint maskLo, maskHi;
    float yMin, yMax;
    uint pad;
};
StructuredBuffer<GrassTileGpu> g_tiles : register(t14);
// Trample map (feat/env-damage, src/EnvDamage.*): per near cell flatten | direction << 8 | mud << 16; a
// near tile's block in GrassTileGpu.pad (0xFFFFFFFF none; Renderer::EnvTrampleTiles every frame).
StructuredBuffer<uint> g_trample : register(t15);
StructuredBuffer<GrassTri> g_grassTris : register(t12);
StructuredBuffer<GrassCluster> g_clusters : register(t13);
StructuredBuffer<uint> g_groundTris : register(t18); // grass-ground pass: triangle numbers (main index buffer / 3)
RWStructuredBuffer<GrassCluster> g_clustersOut : register(u0);
RWByteAddressBuffer g_grassArgs : register(u1); // 2 x DrawInstanced arguments: [1] blades counter, [5] cards counter

uint PackNormal(float3 n)
{
    uint3 q = uint3(saturate(n * 0.5 + 0.5) * 1023.0 + 0.5);
    return q.x | (q.y << 10) | (q.z << 20);
}

float3 UnpackNormal(uint v)
{
    return float3(v & 1023u, (v >> 10) & 1023u, (v >> 20) & 1023u) / 1023.0 * 2.0 - 1.0;
}

uint PackColourVis(float3 col, float vis)
{
    const uint3 c8 = uint3(saturate(col) * 255.0 + 0.5);
    return c8.x | (c8.y << 8) | (c8.z << 16) | (uint(saturate(vis) * 255.0) << 24);
}

// Barycentric position of p (xz) in the grass triangle; false outside.
bool GrassPoint(GrassTri t, float2 p, out float3 pos, out float3 nrm, out float3 col)
{
    pos = 0.0;
    nrm = float3(0.0, 1.0, 0.0);
    col = 0.0;
    const float2 a = t.p0.xz, b = t.p1.xz, c = t.p2.xz;
    const float det = (b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y);
    if (abs(det) < 1e-8) return false;
    const float l1 = ((p.x - a.x) * (c.y - a.y) - (c.x - a.x) * (p.y - a.y)) / det;
    const float l2 = ((b.x - a.x) * (p.y - a.y) - (p.x - a.x) * (b.y - a.y)) / det;
    const float l0 = 1.0 - l1 - l2;
    if (l0 < 0.0 || l1 < 0.0 || l2 < 0.0) return false;
    pos = t.p0 * l0 + t.p1 * l1 + t.p2 * l2;
    nrm = normalize(cross(t.p1 - t.p0, t.p2 - t.p0));
    if (nrm.y < 0.0) nrm = -nrm;
    // Terrain colour under the point (original texel, nearest).
    const float2 uv = t.uv0 * l0 + t.uv1 * l1 + t.uv2 * l2;
    const int2 maxT = int2(t.texSize & 0xFFFFu, t.texSize >> 16);
    const float2 tc = frac(uv / 256.0) * (float2(maxT) + 1.0);
    col = AtlasTexel(t.texBase, clamp(int2(floor(tc)), 0, maxT)).rgb;
    // Grass materials can include strips of grey paving. Keep the
    // pavement visible and grow only on coloured texels, using the
    // same saturation test as the exporter at this individual root.
    const float hi = max(col.r, max(col.g, col.b));
    const float lo = min(col.r, min(col.g, col.b));
    return hi - lo > hi * 0.18;
}

// Terrain blend (tools/terrain_blend.py): share of the neighbouring ground (earth, sand, road) at p
// from the grass triangle's corners (GrassTri.pad0, 8 bits per corner, src/Vegetation.cpp); the
// grass thins out with it towards a road edge or a dirt patch. 0 for tracks without blend data.
float GrassWear(GrassTri t, float2 p)
{
    if (t.pad0 == 0u) return 0.0;
    const float2 a = t.p0.xz, b = t.p1.xz, c = t.p2.xz;
    const float det = (b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y);
    if (abs(det) < 1e-8) return 0.0;
    const float l1 = ((p.x - a.x) * (c.y - a.y) - (c.x - a.x) * (p.y - a.y)) / det;
    const float l2 = ((b.x - a.x) * (p.y - a.y) - (p.x - a.x) * (b.y - a.y)) / det;
    const float3 w = float3(t.pad0 & 255u, (t.pad0 >> 8) & 255u, (t.pad0 >> 16) & 255u) / 255.0;
    return saturate(dot(float3(1.0 - l1 - l2, l1, l2), w));
}

bool InFrustum(float3 p, float lift)
{
    const float4 clip = mul(float4(p + float3(0.0, lift, 0.0), 1.0), g_viewProj);
    if (clip.w <= 0.05) return false;
    const float margin = 1.0 + 1.0 / clip.w;
    return abs(clip.x / clip.w) <= margin && abs(clip.y / clip.w) <= margin;
}

// Near-band density at the effective distance e: full near the camera, thinning with the
// distance, fading out over the last quarter of g_grassMax (the far cards fade in there).
float NearDensity(float e)
{
    return (e < g_grassFull ? 1.0 : pow(g_grassFull / e, g_grassFalloff)) * saturate((g_grassMax - e) / (0.25 * g_grassMax));
}

[numthreads(8, 8, 1)]
void CSGrass(uint3 gid : SV_GroupID, uint3 tid : SV_GroupThreadID)
{
    if (gid.x >= g_tileCount) return;
    const GrassTileGpu tile = g_tiles[gid.x];
    const uint cell = tid.x + 8u * tid.y;
    if (((cell < 32u ? tile.maskLo >> cell : tile.maskHi >> (cell - 32u)) & 1u) != 0) return;
    const int cx = tile.cellX + int(tid.x), cz = tile.cellZ + int(tid.y);
    const uint h = Hash(uint(cx) * 73856093u ^ uint(cz) * 19349663u ^ 0x5bd1e995u);
    const float2 jit = float2(h & 0xFFFFu, h >> 16) / 65536.0;
    const float2 p = (float2(cx, cz) + 0.1 + 0.8 * jit) * g_grassCell;
    float3 pos, nrm, col;
    if (!GrassPoint(g_grassTris[tile.tri], p, pos, nrm, col)) return;
    // Worn grass near another ground (terrain blend): fewer, drier clusters.
    const float wear = GrassWear(g_grassTris[tile.tri], p);
    col = lerp(col, col * float3(0.92, 0.84, 0.62), 0.5 * wear);
    // Trampled grass (environment damage): crushed blades turn duller and straw-coloured, mud from
    // sliding tyres darkens them; the blades lie down in the vertex shader.
    uint trampled = 0u;
    if (tile.pad != 0xFFFFFFFFu) trampled = g_trample[tile.pad * 64u + cell];
    const float flat = float(trampled & 255u) / 255.0;
    const float mud = float((trampled >> 16) & 255u) / 255.0;
    col = lerp(col, col * float3(0.82, 0.78, 0.5) + float3(0.035, 0.03, 0.0), flat * 0.7);
    col = lerp(col, float3(0.2, 0.15, 0.1), mud * 0.7);
    const float e = distance(pos, g_cameraPos) * g_grassDistScale;
    // Density: the same clusters stay as the camera approaches, new ones grow in. A cluster
    // whose rank is just below the density is small and mostly dithered away; it grows and
    // fills in as the density rises past its rank, so nothing switches on or off between two
    // frames (no hysteresis needed: a cluster near its threshold has ~zero size and coverage).
    const uint h2 = Hash(h ^ 0x9E3779B9u);
    const float rank = float(h2 & 0xFFFFu) / 65536.0;
    const float density = NearDensity(e) * (1.0 - wear);
    if (rank >= density) return;
    // kGrassFadeWidth 0.2 of rank (feat/vegetation: 0.12): at 190 km/h a cluster fills in over
    // ~8 frames instead of 5 (tools/grass_far.py flythrough).
    const float fade = saturate((density - rank) / 0.2);
    if (!InFrustum(pos, 0.3)) return;
    float vis = 1.0;
#ifdef RT
    if (g_rtShadows > 0.5) vis = SunVisibilityFrom(pos + nrm * 0.3, 0.05);
#endif
    uint idx;
    g_grassArgs.InterlockedAdd(4, 1u, idx);
    if (idx >= uint(g_grassMaxClusters)) return;
    GrassCluster cl;
    cl.pos = pos;
    cl.colour = PackColourVis(col, vis);
    cl.normal = PackNormal(nrm);
    cl.scale = (0.6 + 0.4 * fade) * (0.75 + 0.5 * float((h2 >> 16) & 255u) / 255.0);
    cl.seed = h2;
    cl.alphaTrample = PackAlpha(fade) | (uint(flat * 255.0 + 0.5) << 16) | (((trampled >> 8) & 255u) << 24);
    g_clustersOut[idx] = cl;
}

struct GrassOut
{
    float4 svPos    : SV_Position;
    float4 curClip  : TEXCOORD0;
    float4 prevClip : TEXCOORD1;
    float3 worldPos : TEXCOORD2;
    float3 normal   : NORMAL;
    float4 color    : COLOR0;    // a = sun visibility
    float  along    : TEXCOORD3; // 0 root .. 1 tip
    nointerpolation float2 fadeSheen : FADESHEEN; // x dithered coverage, y weight of the far sheen
    nointerpolation uint seed : SEED;
};

// Blade: 3 segments, 5 triangles. (level, side): side 0 left, 1 right, 2 tip.
static const uint2 kBlade[15] = {
    uint2(0, 0), uint2(0, 1), uint2(1, 0), uint2(0, 1), uint2(1, 1), uint2(1, 0),
    uint2(1, 0), uint2(1, 1), uint2(2, 0), uint2(1, 1), uint2(2, 1), uint2(2, 0),
    uint2(2, 0), uint2(2, 1), uint2(3, 2)};

// Bend of grass along the wind at the root position base: travelling gust waves across the
// field. Returns the bend weight (0 calm).
float GrassBend(float3 base, float2 dir, float strength, float gust, float time, float seedPhase)
{
    const float wave = 0.5 + 0.5 * sin(dot(base.xz, dir) * 0.35 - time * 2.3 + seedPhase) *
                                 (0.7 + 0.3 * sin(time * 0.7 + dot(base.xz, float2(0.13, 0.11))));
    return strength * (0.35 + 0.65 * lerp(1.0, wave * 1.5, gust)) * 0.6;
}

float3 BladePoint(float3 base, float2 out2, float2 side2, float H, float W, float lean, float curl, float t, float sideSign,
                  float2 dir, float strength, float gust, float time, float seedPhase)
{
    const float bendW = GrassBend(base, dir, strength, gust, time, seedPhase);
    const float2 horiz = out2 * H * (lean * t + curl * t * t) + dir * H * bendW * t * t;
    const float drop = H * (0.5 * (lean + curl) * (lean + curl) + bendW * bendW * 0.5) * t * t;
    const float width = W * 0.5 * (1.0 - pow(t, 1.3)) * sideSign;
    return base + float3(horiz.x + side2.x * width, H * t - drop, horiz.y + side2.y * width);
}

// A blade pushed down by a tyre (trampled grass, feat/env-damage): lying along the direction it was
// pushed (spread a little per blade), slightly raised in the middle, about as long as it stood tall.
float3 FlatBladePoint(float3 base, float H, float W, float t, float sideSign, float angle, float r0, float r2)
{
    const float a = angle + (r0 - 0.5) * 0.9;
    const float2 d = float2(cos(a), sin(a));
    const float2 s = float2(-d.y, d.x);
    const float len = H * (0.85 + 0.25 * r2);
    const float lift = (0.05 + 0.06 * r2) * H * sin(3.14159 * t) + 0.012 * t;
    const float width = W * 0.5 * (1.0 - pow(t, 1.3)) * sideSign;
    return base + float3(d.x * len * t + s.x * width, lift, d.y * len * t + s.y * width);
}

GrassOut VSGrass(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    GrassOut o = (GrassOut)0;
    const uint blade = vid / 15u, k = vid % 15u;
    const GrassCluster cl = g_clusters[min(iid, uint(g_grassMaxClusters) - 1u)];
    const float flat = ClusterFlatten(cl); // trampled (feat/env-damage)
    const float flatAngle = float(cl.alphaTrample >> 24) / 256.0 * 6.2832;
    // Fewer, wider blades far away: the count is continuous (the last blade shrinks to nothing
    // over its share of the distance instead of vanishing), the azimuths follow the golden angle
    // so any number of blades is evenly spread and none moves when the count changes.
    const float e = distance(cl.pos, g_cameraPos) * g_grassDistScale;
    const float far = saturate((e - 12.0) / 34.0);
    const float bladesF = lerp(g_grassBlades, 4.0, far);
    const float keep = saturate(bladesF - float(blade));
    if (iid >= uint(g_grassMaxClusters) || keep <= 0.0 || cl.scale <= 0.01 || ClusterAlpha(cl) <= 0.0)
    {
        o.svPos = float4(2.0, 2.0, 2.0, 1.0); // outside the clip volume: culled
        return o;
    }
    const uint hb = Hash(cl.seed + blade * 7919u);
    const float r0 = float(hb & 255u) / 255.0, r1 = float((hb >> 8) & 255u) / 255.0;
    const float r2 = float((hb >> 16) & 255u) / 255.0, r3 = float(hb >> 24) / 255.0;
    const float az = 2.3999632 * float(blade) + 6.2832 * float(cl.seed >> 24) / 255.0 + r0 * 0.6;
    const float2 out2 = float2(cos(az), sin(az));
    const float2 side2 = float2(-out2.y, out2.x);
    const float H = (0.28 + 0.42 * r1) * cl.scale * (0.35 + 0.65 * keep);
    const float W = (0.022 + 0.016 * r2) * (1.0 + 0.8 * far) * keep;
    const float lean = 0.08 + 0.3 * r3, curl = 0.1 + 0.25 * r2;
    const float3 base = cl.pos + float3(out2.x, 0.0, out2.y) * (0.02 + 0.06 * r1);
    const uint2 lv = kBlade[k];
    const float t = float(lv.x) / 3.0;
    const float sideSign = lv.y == 0 ? -1.0 : (lv.y == 1 ? 1.0 : 0.0);
    const float seedPhase = r0 * 1.3;
    // Trampled blades barely move in the wind and lie down along the tyre's way.
    const float windKeep = 1.0 - 0.85 * flat;
    float3 cur = BladePoint(base, out2, side2, H, W, lean, curl, t, sideSign, g_windDir, g_windStrength * windKeep,
                            g_windGust, g_vegTime, seedPhase);
    float3 prev = BladePoint(base, out2, side2, H, W, lean, curl, t, sideSign, g_prevWindDir, g_prevWindStrength * windKeep,
                             g_prevWindGust, g_vegPrevTime, seedPhase);
    if (flat > 0.004)
    {
        const float3 lying = FlatBladePoint(base, H, W, t, sideSign, flatAngle, r0, r2);
        cur = lerp(cur, lying, flat);
        prev = lerp(prev, lying, flat);
    }
    o.curClip = mul(float4(cur, 1.0), g_viewProj);
    o.prevClip = mul(float4(prev, 1.0), g_prevViewProj);
    o.svPos = o.curClip;
    o.svPos.xy += g_jitterClip * o.curClip.w;
    o.worldPos = cur;
    // Mostly the terrain normal (grass lit as a lawn), tilted towards the blade's facing.
    const float3 tn = UnpackNormal(cl.normal);
    o.normal = normalize(lerp(tn * 0.7 + float3(out2.x, 0.4, out2.y) * 0.3, tn, flat * 0.8));
    const float3 terrain = float3(cl.colour & 255u, (cl.colour >> 8) & 255u, (cl.colour >> 16) & 255u) / 255.0;
    // Per-blade variation: brightness, a few yellower blades; darker roots (contact shadow).
    const float3 yellow = float3(1.12, 1.04, 0.62);
    const float3 tintB = lerp(float3(1.0, 1.0, 1.0), yellow, r3 > 0.85 ? 0.6 : 0.0) * (0.85 + 0.3 * r2);
    o.color = float4(terrain * tintB * lerp(0.7, 1.3, t), float(cl.colour >> 24) / 255.0);
    o.along = t;
    o.fadeSheen = float2(ClusterAlpha(cl), saturate((e - 10.0) / 25.0));
    o.seed = cl.seed;
    return o;
}

// Grass blade / card lighting: wrapped light x visibility, backlit tips, the far sheen.
float3 ShadeGrass(float3 base, float3 n, float3 worldPos, float vis, float along, float sheenW)
{
    const float3 v = normalize(g_cameraPos - worldPos);
    const float ndl = dot(n, g_sunDir);
    const float3 shade = (1.0 - g_shadowStrength) * float3(0.88, 0.93, 1.06);
    float3 lit = base * lerp(shade, 1.0, vis * saturate((ndl + 0.6) / 1.1));
    const float back = saturate(dot(-v, g_sunDir));
    lit += base * float3(1.0, 1.1, 0.5) * back * back * back * 0.45 * vis * along;
    lit *= 1.0 + GrassSheen(v, n, vis, worldPos.xz) * sheenW;
    return EnvironmentLit(lit, base, n, vis * saturate((ndl + 0.6) / 1.1));
}

PSOut PSGrass(GrassOut i)
{
    ViewCut(i.worldPos);
    if (i.fadeSheen.x < 1.0 && DitherNoise(i.svPos.xy, i.seed) >= i.fadeSheen.x) discard;
    float3 n = normalize(i.normal);
    float3 lit = ShadeGrass(i.color.rgb, n, i.worldPos, i.color.a, i.along, i.fadeSheen.y * (0.5 + 0.5 * i.along));
    if (g_lightCount > 0) lit += i.color.rgb * VegLamps(i.worldPos, n, 0.5);
    if (g_poolCount > 0) lit += i.color.rgb * VegPools(i.worldPos, n, 0.5);
    PSOut o;
    o.color = float4(ApplyFog(lit, i.worldPos) + VegLampBeams(i.worldPos, i.svPos.xy), 1.0);
    o.motion = MotionVector(i.curClip, i.prevClip);
    return o;
}

// ---- Far band: grass cards ---------------------------------------------------------------------
// One camera-facing card per far cell (3 x 3 near cells), each a clump of procedural blades
// (PSGrassFar). Density and size follow the distance so the cards' vertical area per m2 of
// ground falls slowly (they still cover the ground at grazing angles) while each card grows to
// keep a few pixels on screen; cards near the road are narrowed to its clearance.

// Card width (uncapped) and height (m) at the effective distance e.
float2 FarCardSize(float e)
{
    const float r = max(e, g_farStart) / g_farStart;
    return float2(0.42 * pow(r, 0.75), 0.42 * pow(r, 0.12));
}

// Probability that a far cell holds a card.
float FarCardProbability(float e)
{
    const float r = max(e, g_farStart) / g_farStart;
    const float area = g_farArea * rsqrt(r);
    const float2 s = FarCardSize(e);
    return area / (min(s.x, 1.5) * s.y * 0.45) * g_farCell * g_farCell;
}

// feat/env-damage trample summary of a far tile (pad, 4 x 8 bits per quadrant): 0 standing ..
// 1 flat. Read by the far cards; 0 until the trample map fills it (src/Vegetation.h).
float FarTrample(GrassTileGpu tile, uint2 cell)
{
    const uint q = (cell.x >= 4u ? 1u : 0u) + (cell.y >= 4u ? 2u : 0u);
    return float((tile.pad >> (q * 8u)) & 255u) / 255.0;
}

[numthreads(8, 8, 1)]
void CSGrassFar(uint3 gid : SV_GroupID, uint3 tid : SV_GroupThreadID)
{
    if (gid.x >= g_tileCount) return;
    const GrassTileGpu tile = g_tiles[g_recordBase + gid.x];
    const uint cell = tid.x + 8u * tid.y;
    const uint word = cell < 16u ? tile.maskLo : (cell < 32u ? tile.maskHi : (cell < 48u ? asuint(tile.yMin) : asuint(tile.yMax)));
    const uint clearance = (word >> ((cell & 15u) * 2u)) & 3u;
    if (clearance == 0u) return;
    const int cx = tile.cellX + int(tid.x), cz = tile.cellZ + int(tid.y);
    const uint h = Hash(uint(cx) * 83492791u ^ uint(cz) * 297121507u ^ 0x27d4eb2du);
    const float2 jit = float2(h & 0xFFFFu, h >> 16) / 65536.0;
    const float2 p = (float2(cx, cz) + 0.1 + 0.8 * jit) * g_farCell;
    float3 pos, nrm, col;
    if (!GrassPoint(g_grassTris[tile.tri], p, pos, nrm, col)) return;
    const float wear = GrassWear(g_grassTris[tile.tri], p); // terrain blend: thinner near other ground
    const float e = distance(pos, g_cameraPos) * g_grassDistScale;
    const float band = smoothstep(g_farStart, g_farFull, e) * (1.0 - smoothstep(g_farEnd - 50.0, g_farEnd, e));
    if (band <= 0.0) return;
    const uint h2 = Hash(h ^ 0x85EBCA6Bu);
    const float rank = float(h2 & 0xFFFFu) / 65536.0;
    const float prob = FarCardProbability(e) * (1.0 - wear);
    if (rank >= prob) return;
    // The top quarter of the ranks below the probability fades (continuous as it changes).
    const float alpha = band * saturate((prob - rank) / (0.25 * prob));
    if (alpha < 0.02) return;
    float w = min(FarCardSize(e).x, 1.5) * (0.8 + 0.4 * float((h2 >> 16) & 255u) / 255.0);
    w = min(w, 2.0 * (clearance == 1u ? 0.12 : (clearance == 2u ? 0.36 : 0.8))); // kFarClearanceHalfWidth
    if (!InFrustum(pos, 0.4)) return;
    float vis = 1.0;
#ifdef RT
    if (g_rtShadows > 0.5) vis = SunVisibilityFrom(pos + nrm * 0.3, 0.05);
#endif
    uint idx;
    g_grassArgs.InterlockedAdd(20, 1u, idx);
    if (idx >= uint(g_farMaxCards)) return;
    GrassCluster cl;
    cl.pos = pos;
    cl.colour = PackColourVis(col, vis);
    cl.normal = PackNormal(nrm);
    cl.scale = w;
    cl.seed = h2;
    // Trampled (feat/env-damage): the tile quadrant's flattening lowers the card.
    cl.alphaTrample = PackAlpha(alpha) | (uint(FarTrample(tile, tid.xy) * 255.0 + 0.5) << 16);
    g_clustersOut[uint(g_grassMaxClusters) + idx] = cl;
}

struct GrassFarOut
{
    float4 svPos    : SV_Position;
    float4 curClip  : TEXCOORD0;
    float4 prevClip : TEXCOORD1;
    float3 worldPos : TEXCOORD2;
    float2 uv       : TEXCOORD3; // x across 0..1, y up 0 root .. 1 top
    float3 normal   : NORMAL;
    nointerpolation float4 color : COLOR0; // a = sun visibility
    nointerpolation float alpha : ALPHA;
    nointerpolation uint seed : SEED;
};

GrassFarOut VSGrassFar(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    GrassFarOut o = (GrassFarOut)0;
    const GrassCluster cl = g_clusters[uint(g_grassMaxClusters) + min(iid, uint(g_farMaxCards) - 1u)];
    if (iid >= uint(g_farMaxCards) || cl.scale <= 0.0 || ClusterAlpha(cl) <= 0.0)
    {
        o.svPos = float4(2.0, 2.0, 2.0, 1.0);
        return o;
    }
    const float2 q = kQuad[vid % 6u]; // u across, v: 0 root, 1 top here
    const float3 tn = UnpackNormal(cl.normal);
    float2 flat = g_cameraPos.xz - cl.pos.xz;
    const float fl = length(flat);
    flat = fl > 1e-4 ? flat / fl : float2(1.0, 0.0);
    const float2 right = float2(-flat.y, flat.x);
    const float e = distance(cl.pos, g_cameraPos) * g_grassDistScale;
    const uint hb = Hash(cl.seed * 0x9E3779B1u + 17u);
    const float r1 = float(hb & 255u) / 255.0, r2 = float((hb >> 8) & 255u) / 255.0, r3 = float((hb >> 16) & 255u) / 255.0;
    const float trample = ClusterFlatten(cl);
    const float H = FarCardSize(e).y * (0.8 + 0.4 * r1) * (1.0 - 0.6 * trample);
    const float W = cl.scale;
    const float x = (q.x - 0.5) * W;
    // The root follows the terrain's slope across the card and sinks a little (no gap at the base).
    float3 base = cl.pos + float3(right.x * x, 0.0, right.y * x);
    base.y += -(tn.x * right.x + tn.z * right.y) / max(tn.y, 0.3) * x - 0.04;
    // Wind: the card's top bends like a blade tip, at half the amplitude (a clump of blades
    // swaying out of step moves its outline less than one blade).
    const float seedPhase = r2 * 1.3;
    const float bendC = GrassBend(base, g_windDir, g_windStrength, g_windGust, g_vegTime, seedPhase) * 0.5;
    const float bendP = GrassBend(base, g_prevWindDir, g_prevWindStrength, g_prevWindGust, g_vegPrevTime, seedPhase) * 0.5;
    const float lean = (r3 - 0.5) * 0.2 * H;
    const float3 up = float3(right.x * lean, H, right.y * lean);
    const float3 cur = base + q.y * (up + float3(g_windDir.x * H * bendC, -H * bendC * bendC * 0.5, g_windDir.y * H * bendC));
    const float3 prev = base + q.y * (up + float3(g_prevWindDir.x * H * bendP, -H * bendP * bendP * 0.5, g_prevWindDir.y * H * bendP));
    o.curClip = mul(float4(cur, 1.0), g_viewProj);
    o.prevClip = mul(float4(prev, 1.0), g_prevViewProj);
    o.svPos = o.curClip;
    o.svPos.xy += g_jitterClip * o.curClip.w;
    o.worldPos = cur;
    o.uv = q;
    o.normal = tn;
    const float3 terrain = float3(cl.colour & 255u, (cl.colour >> 8) & 255u, (cl.colour >> 16) & 255u) / 255.0;
    // The blades' per-blade variation, as a clump mean (brightness, a share of yellower blades).
    const float3 tintC = lerp(float3(1.0, 1.0, 1.0), float3(1.12, 1.04, 0.62), 0.09 + 0.12 * r2) * (0.92 + 0.16 * r1);
    o.color = float4(terrain * tintC, float(cl.colour >> 24) / 255.0);
    o.alpha = ClusterAlpha(cl);
    o.seed = cl.seed;
    return o;
}

// Blades of a card: 7 tapered, leaning blades of random height; antialiased coverage (in
// pixels) of the nearest blade, then dithered with the card's fade.
static const uint kCardBlades = 7u;

PSOut PSGrassFar(GrassFarOut i)
{
    ViewCut(i.worldPos);
    const float2 q = i.uv;
    const float px = max(fwidth(q.x), 1e-4);
    // Coverage of the pixel: the union of the blades' (far away several share a pixel); the
    // colour ramp follows the most covering one.
    float cov = 0.0, along = 0.0, open = 1.0;
    [unroll] for (uint k = 0u; k < kCardBlades; ++k)
    {
        const uint hk = Hash((i.seed >> 8) * 31u + k * 7919u);
        const float r0 = float(hk & 255u) / 255.0, r1 = float((hk >> 8) & 255u) / 255.0;
        const float r2 = float((hk >> 16) & 255u) / 255.0, r3 = float(hk >> 24) / 255.0;
        const float top = 0.5 + 0.5 * r1;
        const float t = q.y / top;
        if (t >= 1.0) continue;
        const float centre = (float(k) + 0.5 + 0.7 * (r0 - 0.5)) / float(kCardBlades) + (r2 - 0.5) * 0.35 * t * t;
        const float halfW = (0.55 + 0.35 * r3) / float(kCardBlades) * 0.5 * (1.0 - pow(t, 1.3));
        const float c = saturate((halfW - abs(q.x - centre)) / px + 0.5);
        open *= 1.0 - c;
        if (c > cov)
        {
            cov = c;
            along = t;
        }
    }
    const float a = (1.0 - open) * i.alpha;
    if (a <= 0.0 || DitherNoise(i.svPos.xy, i.seed) >= a) discard;
    const float3 base = i.color.rgb * lerp(0.7, 1.3, along);
    const float3 nf = normalize(i.normal);
    float3 lit = ShadeGrass(base, nf, i.worldPos, i.color.a, along, 1.0);
    if (g_lightCount > 0) lit += base * VegLamps(i.worldPos, nf, 0.5);
    if (g_poolCount > 0) lit += base * VegPools(i.worldPos, nf, 0.5);
    PSOut o;
    o.color = float4(ApplyFog(lit, i.worldPos) + VegLampBeams(i.worldPos, i.svPos.xy), 1.0);
    o.motion = MotionVector(i.curClip, i.prevClip);
    return o;
}

// ---- Grass-ground shading -------------------------------------------------------------------
// The grass terrain triangles drawn again over the scene's shading (depth >= with a few units of
// bias, no depth write, colour multiplied, motion untouched): the ground is the base of the
// grass at every distance and the only grass beyond the far band. Procedural, world-space:
//   - clumps (3.2 m): brighter / darker patches, lighter ones a little yellower;
//   - tufts (0.85 m) and blade groups (0.23 m): darker crevices between them, deeper when
//     looking down into the grass (at grazing angles the tops hide the gaps);
//   - normal perturbation of the tufts and clumps: the ratio of wrapped sun light on the bumpy
//     and on the flat ground (shadowed ground is already dark: the ratio is kept small);
//   - the canopy's shade between the blades (CanopyShade: the blades' mean near, lighter far);
//   - the sheen of GrassSheen (lighter, silkier at grazing angles and towards the sun, in
//     patches that travel with the gusts).
// Each octave fades to its mean once a pixel covers a fifth of it (no aliasing, no ring); the
// whole effect fades in from 2 to 14 m (near grass and the HD textures carry the detail there)
// and out with the fog.

struct GroundOut
{
    float4 svPos    : SV_Position;
    float3 worldPos : TEXCOORD0;
    float3 normal   : NORMAL;
    float  wear     : WEAR; // terrain blend: share of the neighbouring ground (colour R, pattern bit 31)
};

GroundOut VSGrassGround(uint vid : SV_VertexID)
{
    GroundOut o;
    const uint tri = g_groundTris[vid / 3u];
    const uint idx = g_indices.Load((tri * 3u + vid % 3u) * 4u);
    const float3 pos = asfloat(g_vertices.Load3(idx * 48u));
    const uint pattern = g_vertices.Load(idx * 48u + 36u);
    // Exactly Scene.hlsl VSMain's position (identity world): same jitter, same depth layer.
    const float4 clip = mul(float4(pos, 1.0), g_viewProj);
    o.svPos = clip;
    o.svPos.xy += g_jitterClip * clip.w;
    const uint layer = (pattern >> 8) & 0x3Fu;
    o.svPos.z *= 1.0 + float(layer) * 2e-5;
    // Towards the camera by a constant relative 2e-6 (reversed Z), against rounding differences
    // between the two compilations; the road 0.25 m over the ground fill stays in front even at
    // 3 km (8e-5), decals' depth layers too (2e-5). A rasterizer depth bias would scale with the
    // largest depth of the primitive: kilometre-wide fill triangles would get far too much.
    o.svPos.z *= 1.0 + 2e-6;
    o.worldPos = pos;
    o.normal = asfloat(g_vertices.Load3(idx * 48u + 12u));
    o.wear = (pattern >> 31) != 0u ? float(g_vertices.Load(idx * 48u + 32u) & 255u) / 255.0 : 0.0;
    return o;
}

// Weight of an octave of the given size (m) for a pixel footprint fp (m): 1 down to 5 px per
// period, 0 at 2 px.
float OctaveWeight(float size, float fp)
{
    return saturate((size / fp - 2.0) / 3.0);
}

// Means of the crevice terms over the noise (tools/grass_far.py measures them): an octave that
// fades out leaves its mean, so the average brightness does not change with the distance.
static const float kCreviceMean1 = 0.3499;
static const float kCreviceMean2 = 0.4619;

float3 GroundGrassModulation(float3 p, float3 n, float3 v, float fp, float d)
{
    const float strength = g_groundStrength * smoothstep(2.0, 14.0, d);
    if (strength <= 0.0) return 1.0;
    const float2 xz = p.xz;
    const float3 n0 = ValueNoiseD(xz / 3.2, 0x1B873593u);
    const float3 n1 = ValueNoiseD(xz / 0.85, 0xCC9E2D51u);
    const float3 n2 = ValueNoiseD(xz / 0.23, 0xE6546B64u);
    const float w0 = OctaveWeight(3.2, fp), w1 = OctaveWeight(0.85, fp), w2 = OctaveWeight(0.23, fp);
    // Clumps: brightness +-10 %, lighter clumps yellower (dry tips).
    const float clump = (n0.x - 0.5) * 2.0 * w0;
    float3 m = 1.0 + clump * float3(0.10, 0.085, 0.035);
    // Crevices between tufts and blade groups.
    const float vn = saturate(dot(v, n));
    const float look = lerp(0.45, 1.0, vn);
    const float crev1 = lerp(kCreviceMean1, 1.0 - smoothstep(0.18, 0.62, n1.x), w1);
    const float crev2 = lerp(kCreviceMean2, 1.0 - smoothstep(0.25, 0.70, n2.x), w2);
    m *= (1.0 - 0.20 * look * crev1) * (1.0 - 0.12 * look * crev2);
    // Bumps: tufts 9 cm, clumps 30 cm high.
    const float2 slope = n1.yz * (0.09 / 0.85) * w1 + n0.yz * (0.30 / 3.2) * w0;
    const float3 nb = normalize(n - float3(slope.x, 0.0, slope.y));
    const float l0 = saturate(dot(n, g_sunDir) * 0.7 + 0.3), l1 = saturate(dot(nb, g_sunDir) * 0.7 + 0.3);
    m *= clamp(l1 / max(l0, 0.05), 0.85, 1.15);
    // The canopy's shade between the blades (the blades' mean near, the tips' far) and the sheen.
    m *= CanopyShade(d * g_grassDistScale);
    m *= 1.0 + GrassSheen(v, n, 0.8, xz);
    return lerp(1.0, m, strength);
}

float4 PSGrassGround(GroundOut i) : SV_Target0
{
    ViewCut(i.worldPos);
    const float3 toEye = g_cameraPos - i.worldPos;
    const float d = length(toEye);
    const float3 v = toEye / max(d, 1e-4);
    float3 n = normalize(i.normal);
    if (dot(n, v) < 0.0) n = -n;
    const float2 dx = ddx(i.worldPos.xz), dy = ddy(i.worldPos.xz);
    const float fp = max(max(length(dx), length(dy)), 1e-4);
    // Where the grass gives way to earth, sand or a road edge (terrain blend) the grass shading fades.
    const float3 m = lerp(GroundGrassModulation(i.worldPos, n, v, fp, d), 1.0, saturate(i.wear * 1.4));
    // The scene's colour already holds the fog: only the unfogged share is modulated.
    return float4(lerp(m, 1.0, FogAmount(i.worldPos)), 1.0);
}
