// Post-processing after DLSS, at display resolution (feat/postfx; plan:
// docs/plans/20261129_173946_postfx.md). DLSS always gets the sharp scene; this runs on its output.
//   Light motion blur: the reconstruction filter of McGuire et al. 2012 (tile max velocity,
//     neighbour max, depth-aware gather with per-pixel jitter), with Jimenez 2014's mirrored taps,
//     half of them along the pixel's own velocity (wheels, cars crossing the screen). The camera's
//     own car (chase and interior views) is masked: it keeps a small share of its blur and always
//     counts as foreground, so the road and the scenery blur behind a crisp car.
//   Bloom: dual-filter (Bjorge 2015) downsample / upsample pyramid from the HDR colour, the levels
//     blended with normalised weights; composited energy-conserving (the bright part of a pixel is
//     replaced by its spread-out version: c + s * (bloom - bright(c))).
//   Optional, own toggles: vignette, chromatic aberration at the screen edges at speed, film grain.
// Drawn after this pass, sharp: the effects overlay (smoke, spray, sparks, flames), lighting's
// particles, rain streaks and lamp glows, and the HUD. tools/postfx_preview.py is the numpy port of
// this file (CPU verification): keep the two in step.
//
// Own root signature (src/PostFx.cpp): b0 = 28 root constants, t0..t3 table, u0..u1 table,
// s0 linear clamp, s1 point clamp. The camera-car mask PS runs in the scene pass with the scene's
// root signature and vertex shader.

#include "Display.hlsli"

cbuffer PostCB : register(b0)
{
    float2 g_displaySize; // display pixels
    float2 g_renderSize;  // render pixels (motion, depth, mask, packed)
    float2 g_srcSize;     // bloom passes: source level size; final: first bloom level size
    float2 g_dstSize;     // bloom passes: output level size; neighbour max: tile grid
    float  g_velScale;    // UV motion -> half blur length in display pixels (times g_displaySize)
    float  g_maxRadius;   // clamp of the half blur length, display pixels
    float  g_carScale;    // share of its blur the camera's own car keeps (mask), 0..1
    float  g_hasMask;     // 1 = camera-car mask drawn this frame
    uint   g_tileSize;    // display pixels per tile side (>= g_maxRadius)
    uint   g_samples;     // gather taps (even: mirrored pairs)
    float  g_nearZ;
    float  g_farZ;
    float  g_blur;        // final: 1 = motion blur this frame
    float  g_bloom;       // final: composite strength (0 = no bloom)
    float  g_threshold;   // bloom threshold (scene-linear, brightest channel)
    float  g_knee;        // soft knee half width
    float  g_scatter;     // up pass: share of the wider levels (0..1)
    float  g_vignette;    // darkening at the corners (0..1)
    float  g_chroma;      // chromatic aberration: shift at the corners, display pixels
    float  g_grain;       // film grain amplitude
    uint   g_frame;       // frame counter (grain, dither)
    uint   g_debug;       // 1 = camera-car mask, 2 = neighbour max tiles
    uint   g_prefilter;   // bloom down: 1 = first level (threshold)
    float  g_sourceGain;  // bloom down, first level: gain of the bright part (night: lamps compressed below 1)
    int2   g_pictureOrigin;
    int2   g_pictureStep;
};

Texture2D<float4> g_t0 : register(t0);
Texture2D<float4> g_t1 : register(t1);
Texture2D<float4> g_t2 : register(t2);
Texture2D<float4> g_t3 : register(t3);
RWTexture2D<float4> g_u0 : register(u0);
RWTexture2D<float4> g_u1 : register(u1);
SamplerState g_linear : register(s0);
SamplerState g_point : register(s1);

// Reversed-Z depth -> view distance (Overlay.hlsl's SceneViewZ).
float LinearDepth(float d)
{
    return d > 0.0 ? g_nearZ * g_farZ / (g_nearZ + d * (g_farZ - g_nearZ)) : g_farZ;
}

// Half blur vector in display pixels from a motion vector (UV, prev - cur; Scene.hlsl), the
// camera car's share applied, clamped to the maximum radius.
float2 BlurVector(float2 motionUv, float mask)
{
    float2 v = motionUv * g_displaySize * (g_velScale * lerp(1.0, g_carScale, mask));
    const float len = length(v);
    return len > g_maxRadius ? v * (g_maxRadius / len) : v;
}

// ---- Motion blur 1: per render pixel (blur vector, view distance, mask) and the tile maxima ----
// One group per tile of g_tileSize display pixels; a render pixel belongs to the tile its
// display-space centre falls in. t0 = motion, t1 = depth, t2 = camera-car mask (render size);
// u0 = packed (render size), u1 = tile max.

uint2 TileOrigin(uint2 tile)
{
    const float2 r = float2(tile * g_tileSize) * (g_renderSize / g_displaySize) - 0.5;
    return (uint2)clamp(ceil(r), 0.0, g_renderSize);
}

groupshared float3 gs_tile[64]; // xy = blur vector, z = squared length

[numthreads(8, 8, 1)]
void CSPrepare(uint3 group : SV_GroupID, uint3 thread : SV_GroupThreadID, uint index : SV_GroupIndex)
{
    const uint2 lo = TileOrigin(group.xy);
    const uint2 hi = TileOrigin(group.xy + 1);
    float3 best = 0.0;
    for (uint y = lo.y + thread.y; y < hi.y; y += 8)
    {
        for (uint x = lo.x + thread.x; x < hi.x; x += 8)
        {
            const uint2 p = uint2(x, y);
            const float mask = g_hasMask > 0.5 ? g_t2[p].x : 0.0;
            const float2 v = BlurVector(clamp(g_t0[p].xy, -1.0, 1.0), mask);
            g_u0[p] = float4(v, LinearDepth(g_t1[p].x), mask);
            const float l2 = dot(v, v);
            if (l2 > best.z) best = float3(v, l2);
        }
    }
    gs_tile[index] = best;
    GroupMemoryBarrierWithGroupSync();
    [unroll] for (uint s = 32; s > 0; s >>= 1)
    {
        if (index < s && gs_tile[index + s].z > gs_tile[index].z) gs_tile[index] = gs_tile[index + s];
        GroupMemoryBarrierWithGroupSync();
    }
    if (index == 0) g_u1[group.xy] = float4(gs_tile[0].xy, 0.0, 0.0);
}

// ---- Motion blur 2: neighbour max (largest blur vector of the 3x3 tiles around) ---------------
// t0 = tile max, u0 = neighbour max; g_dstSize = tile grid.

[numthreads(8, 8, 1)]
void CSNeighborMax(uint3 id : SV_DispatchThreadID)
{
    const int2 tiles = int2(g_dstSize);
    if (any(int2(id.xy) >= tiles)) return;
    float3 best = 0.0;
    [unroll] for (int dy = -1; dy <= 1; ++dy)
    {
        [unroll] for (int dx = -1; dx <= 1; ++dx)
        {
            const float2 v = g_t0[clamp(int2(id.xy) + int2(dx, dy), 0, tiles - 1)].xy;
            const float l2 = dot(v, v);
            if (l2 > best.z) best = float3(v, l2);
        }
    }
    g_u0[id.xy] = float4(best.xy, 0.0, 0.0);
}

// ---- Bloom ----------------------------------------------------------------------------------

// Share of a colour above the threshold, with a soft knee. Brightness: the luminance, at least half
// the brightest channel (a saturated light bloom once it is really bright; saturated paint near 1.0
// does not: the scene compresses its lamps below 1, Scene.hlsl Highlight).
float3 BrightPart(float3 c)
{
    const float b = max(dot(c, float3(0.2126, 0.7152, 0.0722)), 0.5 * max(c.r, max(c.g, c.b)));
    float soft = clamp(b - g_threshold + g_knee, 0.0, 2.0 * g_knee);
    soft = soft * soft / (4.0 * g_knee + 1e-5);
    return c * (max(soft, b - g_threshold) / max(b, 1e-5));
}

float3 BloomTap(float2 uv)
{
    return clamp(g_t0.SampleLevel(g_linear, uv, 0).rgb, 0.0, 64.0); // a stray value stays finite
}

// Down: t0 = source (the display colour for the first level, prefiltered), u0 = level. Centre
// (x4) and the four diagonal 2x2 blocks one source texel away: weights sum to 1.
[numthreads(8, 8, 1)]
void CSBloomDown(uint3 id : SV_DispatchThreadID)
{
    if (any(id.xy >= uint2(g_dstSize))) return;
    const float2 uv = (float2(id.xy) + 0.5) / g_dstSize;
    const float2 o = 1.0 / g_srcSize;
    float3 c0 = BloomTap(uv);
    float3 c1 = BloomTap(uv + float2(-o.x, -o.y));
    float3 c2 = BloomTap(uv + float2(o.x, -o.y));
    float3 c3 = BloomTap(uv + float2(-o.x, o.y));
    float3 c4 = BloomTap(uv + o);
    if (g_prefilter != 0u)
    {
        c0 = BrightPart(c0) * g_sourceGain;
        c1 = BrightPart(c1) * g_sourceGain;
        c2 = BrightPart(c2) * g_sourceGain;
        c3 = BrightPart(c3) * g_sourceGain;
        c4 = BrightPart(c4) * g_sourceGain;
    }
    g_u0[id.xy] = float4((4.0 * c0 + c1 + c2 + c3 + c4) / 8.0, 1.0);
}

// Up: t0 = the next wider level (already blended), t1 = this level, u0 = blended level:
// lerp(level, tent of the wider one, scatter): the levels end up with weights summing to 1.
[numthreads(8, 8, 1)]
void CSBloomUp(uint3 id : SV_DispatchThreadID)
{
    if (any(id.xy >= uint2(g_dstSize))) return;
    const float2 uv = (float2(id.xy) + 0.5) / g_dstSize;
    const float2 h = 0.5 / g_srcSize;
    float3 up = BloomTap(uv + float2(-2.0 * h.x, 0.0)) + BloomTap(uv + float2(2.0 * h.x, 0.0)) +
                BloomTap(uv + float2(0.0, -2.0 * h.y)) + BloomTap(uv + float2(0.0, 2.0 * h.y));
    up += 2.0 * (BloomTap(uv + float2(-h.x, -h.y)) + BloomTap(uv + float2(h.x, -h.y)) +
                 BloomTap(uv + float2(-h.x, h.y)) + BloomTap(uv + h));
    up /= 12.0;
    g_u0[id.xy] = float4(lerp(g_t1[id.xy].rgb, up, g_scatter), 1.0);
}

// ---- Final composite into the back buffer ---------------------------------------------------
// t0 = HDR colour (display), t1 = packed (render), t2 = neighbour max, t3 = first bloom level.

struct PostVSOut
{
    float4 svPos : SV_Position;
    float2 uv    : TEXCOORD0;
};

PostVSOut VSFinal(uint id : SV_VertexID)
{
    const float2 t = float2((id << 1) & 2, id & 2);
    PostVSOut o;
    o.uv = t;
    o.svPos = float4(t * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
    return o;
}

// Interleaved gradient noise (Jimenez 2014): the taps' jitter, fixed per pixel (no shimmer).
float Ign(float2 p)
{
    return frac(52.9829189 * frac(dot(floor(p), float2(0.06711056, 0.00583715))));
}

// pcg3d (Jarzynski and Olano 2020) -> [0, 1): grain and dither, per pixel and frame.
float Hash(float2 p, uint frame)
{
    uint3 v = uint3(uint2(int2(floor(p)) + 65536), frame);
    v = v * 1664525u + 1013904223u;
    v.x += v.y * v.z;
    v.y += v.z * v.x;
    v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z;
    v.y += v.z * v.x;
    v.z += v.x * v.y;
    return float(v.x & 0xFFFFFFu) / 16777216.0;
}

float3 Color(float2 px, float2 ca)
{
    const float2 uv = px / g_displaySize;
    if (g_chroma <= 0.0) return g_t0.SampleLevel(g_linear, uv, 0).rgb;
    const float2 d = ca / g_displaySize;
    return float3(g_t0.SampleLevel(g_linear, uv + d, 0).r, g_t0.SampleLevel(g_linear, uv, 0).g,
                  g_t0.SampleLevel(g_linear, uv - d, 0).b);
}

float4 Packed(float2 px)
{
    return g_t1.SampleLevel(g_point, px / g_displaySize, 0);
}

// x = Y in front of X, y = Y behind X (both 1 at equal depth). Soft over 4 % of the distance
// (at least 0.1 m); the camera car is always in front of what is not the car.
float2 DepthCompare(float zX, float zY, float mX, float mY)
{
    const float ext = max(0.1, 0.04 * min(zX, zY));
    const float2 fb = saturate(1.0 + float2(zX - zY, zY - zX) / ext);
    const float m = mY - mX;
    return saturate(fb + float2(m, -m));
}

float Cone(float dist, float len)
{
    return saturate(1.0 - dist / len);
}

float Cylinder(float dist, float len)
{
    return 1.0 - smoothstep(0.95 * len, 1.05 * len, dist);
}

float3 MotionBlur(float2 px, float2 ca, float3 cX)
{
    const float2 vN = g_t2[uint2(px) / g_tileSize].xy;
    const float lenN = length(vN);
    if (lenN < 0.5) return cX; // nothing around moves by half a pixel
    const float4 pX = Packed(px);
    const float ownLen = length(pX.xy);
    const float lenX = max(ownLen, 0.5);
    float weight = 1.0 / lenX;
    float3 sum = cX * weight;
    const float j = Ign(px) - 0.5;
    // One pair of taps per 3 px of the neighbourhood's blur, up to the setting: short blurs (most of
    // the screen) take fewer taps at the same spacing. Uniform per tile: no divergence inside one.
    const uint pairs = clamp((uint)ceil(lenN / 3.0), 1u, max(g_samples / 2u, 1u));
    for (uint k = 0; k < pairs; ++k)
    {
        // Odd pairs along the pixel's own blur when it has one (Jimenez), the others along the
        // neighbourhood's largest.
        const float2 dir = ((k & 1u) != 0u && ownLen > 0.5) ? pX.xy : vN;
        const float t = (float(k) + j + 1.0) / (float(pairs) + 1.0);
        [unroll] for (int s = -1; s <= 1; s += 2)
        {
            // At a pixel centre (as McGuire rounds): a tap closer than half a pixel is the pixel
            // itself, not a bilinear mix of its neighbours (no softening of a still pixel's detail).
            const float2 py = floor(px + float(s) * t * dir) + 0.5;
            const float dist = length(py - px);
            const float4 pY = Packed(py);
            const float lenY = max(length(pY.xy), 0.5);
            const float2 fb = DepthCompare(pX.z, pY.z, pX.w, pY.w);
            const float a = fb.x * Cone(dist, lenY) + fb.y * Cone(dist, lenX) +
                            Cylinder(dist, lenY) * Cylinder(dist, lenX) * 2.0;
            weight += a;
            sum += a * Color(py, ca);
        }
    }
    return sum / weight;
}

float3 Bloom(float2 uv)
{
    // Tent over the first (half size) level: four bilinear taps half a texel apart.
    const float2 h = 0.5 / g_srcSize;
    return 0.25 * (g_t3.SampleLevel(g_linear, uv + float2(-h.x, -h.y), 0).rgb +
                   g_t3.SampleLevel(g_linear, uv + float2(h.x, -h.y), 0).rgb +
                   g_t3.SampleLevel(g_linear, uv + float2(-h.x, h.y), 0).rgb +
                   g_t3.SampleLevel(g_linear, uv + h, 0).rgb);
}

float4 PSFinal(PostVSOut i) : SV_Target0
{
    const float2 px = i.svPos.xy;
    const float aspect = g_displaySize.x / g_displaySize.y;
    const float2 q = (i.uv - 0.5) * float2(2.0 * aspect, 2.0); // 1 at the top and bottom edges
    const float r2 = dot(q, q) / (aspect * aspect + 1.0);      // 1 at the corners
    // Chromatic aberration: red outwards, blue inwards, growing with r^3 (0 when off).
    const float2 ca = q * (g_chroma * r2 * rsqrt(aspect * aspect + 1.0));

    float3 c = Color(px, ca);
    if (g_blur > 0.5) c = MotionBlur(px, ca, c);
    if (g_bloom > 0.0) c += g_bloom * (Bloom(i.uv) - BrightPart(c));
    c *= 1.0 - g_vignette * r2 * r2;
    if (g_grain > 0.0) c *= 1.0 + g_grain * (2.0 * Hash(px, g_frame) - 1.0);

    if (g_debug == 1u) c = lerp(c, float3(1.0, 0.0, 1.0), 0.6 * Packed(px).w);
    else if (g_debug == 2u)
        c = lerp(c, float3(abs(g_t2[uint2(px) / g_tileSize].xy) / g_maxRadius, 0.0), 0.7);

    // +-1 LSB triangular dither: no 8-bit banding in the bloom's and the vignette's soft gradients.
    const float3 o = DisplayTransform(c) + (Hash(px, g_frame + 7u) + Hash(px + 4099.0, g_frame) - 1.0) / 255.0;
    return float4(o, 1.0);
}

// The race picture is already in display space. Keep each original pixel exact, even at odd sizes.
float4 PSPicture(float4 position : SV_Position) : SV_Target0
{
    const int2 source = g_pictureOrigin + g_pictureStep * int2(position.xy);
    return g_t0.Load(int3(source, 0));
}

// ---- Camera-car mask (scene pass, render resolution) ------------------------------------------
// The draws of the camera's own car (DrawItem kDrawCameraCar) again with the scene's vertex shader,
// depth test EQUAL: 1 where the car is the visible surface.

float4 PSCameraCarMask(float4 svPos : SV_Position) : SV_Target0
{
    return 1.0;
}
