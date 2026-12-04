// Environment damage decals (src/EnvDamage.*, src/RendererEnvDamage.cpp, feat/env-damage): marks on
// walls and barriers (car paint, tyre rubber, gouges, crumples, cracks and chips) and mud tracks,
// projected onto whatever the scene drew inside each decal's box - a bent rail or a chipped wall
// included, on any orientation. Drawn in the scene pass after the opaque geometry, vegetation, sky
// and skid marks, with the scene depth read as a texture (no depth target bound): the box's back
// faces cover its screen area once, the pixel shader rebuilds the world position from the depth
// and keeps the pixels inside the box whose surface faces like the decal's.
//
// Only colour target 0 is bound, with dual-source blending: out = src0 + dst * src1. src1 is the
// mark's factor on the surface colour (paint over the wall's albedo, rubber, grooves, mud), src0
// keeps the fog the scene already added: dst * m + fog * f * (1 - m). Lighting and RT shadows of
// the surface stay as the scene shaded them. Motion vectors are the surface's (target 1 untouched).
//
// Registers: b0 DecalCB, t0 decals (this frame's visible ones), t1 scene depth (reversed Z), b2 the
// scene's LightCB (fog banks, lamp beams; feat/lighting-tuning).

cbuffer DecalCB : register(b0)
{
    row_major float4x4 g_viewProj;    // no jitter
    row_major float4x4 g_invViewProj; // no jitter
    float3 g_cameraPos;
    float  g_time;
    float3 g_fogColor;
    float  g_fogDensity;
    float2 g_jitterClip;
    float2 g_renderSize;
    float  g_markFade; // marks fade out towards this distance (m)
    float  g_mudFade;
    float2 g_pad;
};

struct Decal // EnvDecalGpu, 80 bytes
{
    float3 centre;
    float  halfU;
    float3 axisU;
    float  halfV;
    float3 normal;
    float  front;
    float  back;
    uint   kind;     // 0 scrape, 3 crumple, 4 crack, 5 mud
    uint   color;    // RGB8 paint / mud, A8 amount
    float  strength;
    uint   albedo;   // RGB8 surface colour, A8 rubber (scrapes)
    float  seed;
    float  birth;
    float  gouge;
};

StructuredBuffer<Decal> g_decals : register(t0);
Texture2D<float> g_depth : register(t1);

// ---- Fog and lamp beams in front of a mark (feat/lighting-tuning; copies of Effects.hlsl, keep in step
// with Scene.hlsl / Effects.hlsl / Vegetation.hlsl). g_cameraPos, g_fogDensity and g_time are DecalCB's.
// The scene's LightCB (b2, src/Environment.h LocalLightConstants): the fog banks and the lamp beams.
cbuffer LightCB : register(b2)
{
    uint   g_lightCount;
    float  g_lightShadows;
    uint   g_bankCount;
    float  g_bankInvHeight;
    float4 g_lightPosRange[16];
    float4 g_lightDirCos[16];
    float4 g_lightColorCos[16];
    float4 g_lightParams[16];
    float4 g_lightMedium[4];
    float4 g_bankCenter[8];
    float4 g_bankAxis[8];
    uint   g_poolCount;
    float3 g_poolPad;
    float4 g_poolPosRange[24];
    float4 g_poolDirCos[24];
    float4 g_poolColorCos[24];
    float4 g_lightScatter; // x beam gain, y falloff k, z rain, w threshold
};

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

// Share of the fog between the camera and a point: the weather's fog and the fog banks, as the
// scene's ApplyFog (marks and particles vanish into the fog like the road under them).
float FogFactor(float3 world)
{
    const float3 d = world - g_cameraPos;
    const float dist = length(d);
    float tau = dist * g_fogDensity;
    if (g_bankCount > 0) tau += FogBankDepth(g_cameraPos, d / max(dist, 1e-4), dist);
    return saturate(1.0 - exp(-tau));
}

// The lamp beams in the air between the camera and a point (Scene.hlsl's LampScatter, keep in
// step): marks drawn over the road get the same light in front of them as the road under them.
float3 LampBeamsTo(float3 p, float2 pixel)
{
    if (g_lightCount == 0 || g_lightScatter.x <= 0.0) return 0.0;
    const float3 o = g_cameraPos;
    const float tMax = length(p - o);
    const float3 dir = (p - o) / max(tMax, 1e-4);
    const float2 q = pixel + float2(5.588, 3.177) * floor(frac(g_time * 0.731) * 64.0);
    const float jitter = frac(52.9829189 * frac(dot(q, float2(0.06711056, 0.00583715))));
    float3 sum = 0.0;
    [loop] for (uint k = 0; k < g_lightCount; ++k)
    {
        const float medium = g_lightMedium[k >> 2][k & 3u];
        const float sigma = (medium + 0.004 * g_lightScatter.z) * g_lightScatter.x;
        if (sigma < g_lightScatter.w) continue;
        const float4 posRange = g_lightPosRange[k];
        const float3 lo = posRange.xyz - o;
        const float t0 = dot(lo, dir);
        const float h2 = max(dot(lo, lo) - t0 * t0, 0.0);
        const float range2 = posRange.w * posRange.w;
        if (h2 >= range2) continue;
        const float halfChord = sqrt(range2 - h2);
        const float ta = max(t0 - halfChord, 0.0);
        const float tb = min(min(t0 + halfChord, tMax), 6.0 / max(medium, 1e-4));
        if (tb <= ta) continue;
        const float d02 = range2 / max(g_lightScatter.y, 1e-3);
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


struct DecalVSOut
{
    float4 svPos : SV_Position;
    nointerpolation uint index : DECAL;
};

// Box corners: bit 0 = +U, bit 1 = +V, bit 2 = front (else back). Faces wound so that
// cross(b - a, c - a) points out of the box (the engine's front side); the pipeline culls front
// faces, so every pixel of the box's screen area is covered once, also with the camera inside.
static const uint kBoxIndex[36] = {1, 3, 7, 1, 7, 5, 0, 4, 6, 0, 6, 2, 2, 6, 7, 2, 7, 3,
                                   0, 1, 5, 0, 5, 4, 4, 5, 7, 4, 7, 6, 0, 2, 3, 0, 3, 1};

DecalVSOut VSDecal(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    const Decal d = g_decals[iid];
    const uint c = kBoxIndex[vid];
    const float3 v = cross(d.normal, d.axisU);
    const float x = (c & 1u) ? 1.0 : -1.0, y = (c & 2u) ? 1.0 : -1.0;
    const float z = (c & 4u) ? d.front : -d.back;
    const float3 p = d.centre + d.axisU * (d.halfU * x) + v * (d.halfV * y) + d.normal * z;
    DecalVSOut o;
    o.svPos = mul(float4(p, 1.0), g_viewProj);
    o.svPos.xy += g_jitterClip * o.svPos.w; // the scene pass's jitter: the same pixels
    o.index = iid;
    return o;
}

float3 Unpack(uint c) { return float3(c & 255u, (c >> 8) & 255u, (c >> 16) & 255u) / 255.0; }
float UnpackA(uint c) { return float(c >> 24) / 255.0; }

float Hash21(float2 p)
{
    p = frac(p * float2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return frac(p.x * p.y);
}

float Noise2(float2 p)
{
    const float2 i = floor(p);
    float2 f = frac(p);
    f = f * f * (3.0 - 2.0 * f);
    const float a = Hash21(i), b = Hash21(i + float2(1, 0)), c = Hash21(i + float2(0, 1)), e = Hash21(i + float2(1, 1));
    return lerp(lerp(a, b, f.x), lerp(c, e, f.x), f.y);
}

float Fbm2(float2 p)
{
    return 0.55 * Noise2(p) + 0.3 * Noise2(p * 2.13 + 7.3) + 0.15 * Noise2(p * 4.37 + 1.7);
}

// Factor on the surface colour: c (the mark's colour) over the surface's albedo, kept in range.
float3 Over(float3 c, float3 albedo)
{
    return clamp(c / max(albedo, 0.06), 0.05, 4.0);
}

// Distance of q to the segment from the origin along dir (length len).
float RayDistance(float2 q, float2 dir, float len, out float along)
{
    along = clamp(dot(q, dir), 0.0, len);
    return length(q - dir * along);
}

struct DecalOut
{
    float4 add : SV_Target0; // fog the mark keeps: fog * f * (1 - m)
    float4 mul : SV_Target1; // m
};

DecalOut PSDecal(DecalVSOut i)
{
    const Decal d = g_decals[i.index];
    // World position of the pixel from the scene depth (the scene was drawn jittered).
    const float depth = g_depth.Load(int3(int2(i.svPos.xy), 0));
    float2 ndc = i.svPos.xy / g_renderSize * float2(2.0, -2.0) + float2(-1.0, 1.0);
    ndc -= g_jitterClip;
    const float4 wh = mul(float4(ndc, depth, 1.0), g_invViewProj);
    const float3 p = wh.xyz / wh.w;
    // Surface normal from the depth (derivatives before any early exit), towards the camera.
    float3 ns = cross(ddx(p), ddy(p));
    const float nsl = length(ns);
    ns = nsl > 1e-9 ? ns / nsl : d.normal;
    if (dot(ns, g_cameraPos - p) < 0.0) ns = -ns;

    if (depth <= 0.0) discard; // sky
    const float3 rel = p - d.centre;
    const float3 v3 = cross(d.normal, d.axisU);
    const float u = dot(rel, d.axisU) / d.halfU, v = dot(rel, v3) / d.halfV, h = dot(rel, d.normal);
    if (abs(u) > 1.0 || abs(v) > 1.0 || h > d.front || h < -d.back) discard;
    const bool mud = d.kind == 5u;
    const float facing = mud ? smoothstep(0.15, 0.45, dot(ns, d.normal)) : smoothstep(0.25, 0.55, dot(ns, d.normal));
    const float dist = length(p - g_cameraPos);
    const float distFade = 1.0 - smoothstep(0.7, 1.0, dist / (mud ? g_mudFade : g_markFade));
    const float boxFade = (1.0 - smoothstep(0.7, 1.0, h / max(d.front, 1e-3))) * (1.0 - smoothstep(0.85, 1.0, -h / max(d.back, 1e-3)));
    const float weight = facing * distFade * boxFade * d.strength;
    if (weight <= 0.002) discard;

    const float s = u * d.halfU, t = v * d.halfV; // metres along / across the mark
    const float3 albedo = Unpack(d.albedo);
    const float3 paint = Unpack(d.color);
    const float paintAmount = UnpackA(d.color);
    float3 m = 1.0;
    if (d.kind == 0u)
    {
        // Scrape: paint streaks along the mark, black rubber smudges, a few gouged grooves.
        const float endU = 1.0 - smoothstep(0.75, 1.0, abs(u));
        const float band = 1.0 - smoothstep(0.45, 1.0, abs(v));
        const float streak = Fbm2(float2(s * 0.7 + d.seed, t * 42.0 + d.seed * 0.3));
        const float paintCover = paintAmount * smoothstep(0.4, 0.56, streak) * band * endU;
        m *= lerp(1.0, Over(paint, albedo), paintCover * 0.9);
        const float rub = Fbm2(float2(s * 0.5 - d.seed, t * 16.0 + 3.1));
        const float rubberCover = UnpackA(d.albedo) * smoothstep(0.45, 0.72, rub) * band * endU;
        m *= lerp(1.0, 0.2, rubberCover);
        const float groove = abs(frac(t * 7.0 + Noise2(float2(s * 0.7, d.seed)) * 0.8 + d.seed) - 0.5) * 2.0;
        const float grooveLine = (1.0 - smoothstep(0.0, 0.12, groove)) * smoothstep(0.35, 0.6, Noise2(float2(s * 2.0 + d.seed, t * 3.0)));
        const float rim = (1.0 - smoothstep(0.12, 0.3, groove)) - (1.0 - smoothstep(0.0, 0.12, groove));
        m *= lerp(1.0, 0.42, d.gouge * grooveLine * band * endU);
        m *= lerp(1.0, 1.35, d.gouge * saturate(rim) * 0.5 * band * endU);
    }
    else if (d.kind == 3u)
    {
        // Metal / board impact: crumpled, scratched centre, paint smeared along the car's way.
        const float2 q = float2(u, v);
        const float r = length(q);
        const float core = 1.0 - smoothstep(0.35, 1.0, r);
        const float crumple = Fbm2(q * 5.0 + d.seed);
        m *= lerp(1.0, 0.55 + 0.8 * crumple, core * 0.7);
        const float scratch = abs(frac(t * 9.0 + s * 0.6 + Noise2(float2(s * 1.3, t * 2.0 + d.seed)) * 0.7) - 0.5) * 2.0;
        m *= lerp(1.0, 1.45, (1.0 - smoothstep(0.0, 0.1, scratch)) * core * d.gouge);
        const float smear = smoothstep(0.4, 0.7, Fbm2(float2(s * 2.0 + d.seed, t * 18.0))) * (1.0 - smoothstep(0.5, 1.0, r));
        m *= lerp(1.0, Over(paint, albedo), smear * paintAmount * 0.85);
    }
    else if (d.kind == 4u)
    {
        // Concrete impact: crushed, lighter centre with specks, a dark chipped ring, radial cracks.
        const float2 q = float2(s, t) / max(d.halfU, 1e-3); // 0..1 out to the box edge
        const float r = length(q);
        const float crushR = 0.32 + 0.06 * Noise2(q * 6.0 + d.seed);
        const float crushed = 1.0 - smoothstep(crushR - 0.05, crushR, r);
        const float specks = smoothstep(0.62, 0.8, Noise2(q * 40.0 + d.seed));
        m *= lerp(1.0, lerp(1.32, 0.55, specks), crushed);
        const float ring = (1.0 - smoothstep(0.0, 0.05, abs(r - crushR - 0.02))) * (0.6 + 0.4 * Noise2(q * 20.0));
        m *= lerp(1.0, 0.45, ring);
        float crack = 0.0;
        [unroll] for (int k = 0; k < 7; ++k)
        {
            const float a = 6.2832 * (float(k) + Hash21(float2(d.seed, k)) * 0.8) / 7.0;
            const float2 dir = float2(cos(a), sin(a));
            const float len = 0.55 + 0.4 * Hash21(float2(k, d.seed + 3.0));
            // Wobbly crack: offset across by noise along it.
            const float2 side = float2(-dir.y, dir.x);
            const float along = dot(q, dir);
            const float2 qq = q - side * (Noise2(float2(along * 9.0, k + d.seed)) - 0.5) * 0.08;
            float alongOut;
            const float dd = RayDistance(qq, dir, len, alongOut);
            const float width = 0.008 * (1.0 - alongOut / len) + 0.0025;
            crack = max(crack, (1.0 - smoothstep(width, width * 2.2, dd)) * step(crushR * 0.8, alongOut));
        }
        m *= lerp(1.0, 0.38, crack);
        const float smear = smoothstep(0.45, 0.7, Fbm2(float2(s * 3.0 + d.seed, t * 14.0))) * (1.0 - smoothstep(0.2, 0.7, r));
        m *= lerp(1.0, Over(paint, albedo), smear * paintAmount * 0.6);
    }
    else
    {
        // Mud track: dark soil pressed in, tread blocks across, broken up at its edges.
        const float edge = 1.0 - smoothstep(0.55, 1.0, abs(v));
        const float endU = 1.0 - smoothstep(0.8, 1.0, abs(u));
        const float tread = smoothstep(0.3, 0.55, frac(s * 14.0 + abs(t) * 6.0 + d.seed));
        const float breakup = smoothstep(0.2, 0.65, Fbm2(float2(s * 2.5 + d.seed, t * 11.0)));
        const float cover = paintAmount * edge * endU * (0.45 + 0.55 * breakup) * (0.85 + 0.15 * tread);
        m *= lerp(1.0, Over(paint, albedo), cover);
        m *= lerp(1.0, 0.6, d.gouge * edge * endU * breakup * 0.5); // deeper ruts when sliding
    }
    m = lerp(1.0, m, saturate(weight));
    // The weather's fog with the fog banks, and the lamp beams in front of the surface: the scene
    // pass added both to dst, the mark keeps them whole (it changes only the surface's own light).
    const float fog = FogFactor(p);
    DecalOut o;
    o.mul = float4(m, 1.0);
    o.add = float4((g_fogColor * fog + LampBeamsTo(p, i.svPos.xy)) * (1.0 - m), 0.0);
    return o;
}
