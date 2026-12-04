// Waterfalls (tools/waterfalls.py, included by Scene.hlsl): the falling sheet (pattern 10) and
// the plunge pool at its foot (pattern 11). The original animated these faces with a 22-frame
// flipbook (Screamer 1 MAP2, 23 frames on Screamer 2 Columbia); here the water is procedural,
// lit like the rest of the scene (sun or moon with RT shadows, sky light, car lamps, fog) and
// reflects the sky (the pool: ray traced). tools/waterfall_preview.py runs the same maths on
// the CPU: keep the two in step.
//
// Sheet vertex data: colour R depth below the lip (0..80 m), G drop to the pool (0..80 m),
// B metres per u unit across the sheet (0..0.5), A 0x80 | seed; texBase / texSize = the original
// material (rock texels, and the water share of each texel in its alpha: 0 transparent,
// 255 rock, 255 - 127 x share for water).
// Pool vertex data: uv = unit outward flow (track frame), colour R distance to where the water
// lands (0..32 m), G distance to an open edge (0..8 m), B drop of the fall (0..80 m), A 0x80 |
// seed; texBase = texSize = 0.
//
// The water moves, the faces do not: motion vectors stay the geometry's (camera motion only);
// the flow is kept low in contrast at the pixel scale (prefiltered octaves) so the temporal
// upscaler does not smear it (the DLSS bias-current-colour mask is a GPU-turn item).

// ---- Noise (integer hash value noise; the preview has the same hash) ---------------------------

uint WaterHashU(int3 c, uint seed)
{
    uint h = uint(c.x) * 0x8da6b343u + uint(c.y) * 0xd8163841u + uint(c.z) * 0xcb1ab31fu + seed * 0x9e3779b9u;
    h ^= h >> 13;
    h *= 0x5bd1e995u;
    h ^= h >> 15;
    return h;
}

float WaterHash(int3 c, uint seed)
{
    return float(WaterHashU(c, seed) & 0xFFFFFFu) * (1.0 / 16777216.0);
}

float WaterNoise2(float2 p, uint seed)
{
    const float2 fl = floor(p);
    const int3 i = int3(int2(fl), 0);
    const float2 f = p - fl;
    const float2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    const float a = WaterHash(i, seed), b = WaterHash(i + int3(1, 0, 0), seed);
    const float c = WaterHash(i + int3(0, 1, 0), seed), d = WaterHash(i + int3(1, 1, 0), seed);
    return lerp(lerp(a, b, u.x), lerp(c, d, u.x), u.y);
}

float WaterNoise3(float3 p, uint seed)
{
    const float3 fl = floor(p);
    const int3 i = int3(fl);
    const float3 f = p - fl;
    const float3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    const float n000 = WaterHash(i, seed), n100 = WaterHash(i + int3(1, 0, 0), seed);
    const float n010 = WaterHash(i + int3(0, 1, 0), seed), n110 = WaterHash(i + int3(1, 1, 0), seed);
    const float n001 = WaterHash(i + int3(0, 0, 1), seed), n101 = WaterHash(i + int3(1, 0, 1), seed);
    const float n011 = WaterHash(i + int3(0, 1, 1), seed), n111 = WaterHash(i + int3(1, 1, 1), seed);
    const float a = lerp(lerp(n000, n100, u.x), lerp(n010, n110, u.x), u.y);
    const float b = lerp(lerp(n001, n101, u.x), lerp(n011, n111, u.x), u.y);
    return lerp(a, b, u.z);
}

// Three octaves; `fade` (0..1 per octave, from the pixel footprint) blends fine octaves out to
// their mean so they never alias (no flicker for the temporal upscaler to smear).
float WaterFbm2(float2 p, uint seed, float3 fade)
{
    float s = 0.5 + (WaterNoise2(p, seed) - 0.5) * fade.x;
    s += 0.5 * (0.5 + (WaterNoise2(p * 2.03 + 17.1, seed + 1u) - 0.5) * fade.y);
    s += 0.25 * (0.5 + (WaterNoise2(p * 4.11 + 41.7, seed + 2u) - 0.5) * fade.z);
    return s / 1.75;
}

float WaterFbm3(float3 p, uint seed)
{
    float s = WaterNoise3(p, seed);
    s += 0.5 * WaterNoise3(p * 2.03 + 17.1, seed + 1u);
    return s / 1.5;
}

// Octave weights for a feature `size` (m) at a pixel footprint `px` (m): 1 while a cell spans
// several pixels, 0 below ~2 pixels.
float3 WaterOctaves(float size, float px)
{
    const float3 cells = size / float3(1.0, 2.03, 4.11) / max(px, 1e-4);
    return saturate((cells - 2.0) / 3.0);
}

// ---- Falling sheet ------------------------------------------------------------------------------

struct WaterLook
{
    float3 albedo;  // lit by the scene's lights
    float3 n;       // shading normal (ripples, streaks)
    float  gloss;   // 0..1 share of glassy water (Fresnel reflection, sun glints)
    float  foam;    // 0..1 aerated white water
    float  thin;    // 0..1 thin film (translucent against a low sun behind it)
    float  water;   // 0..1 water over the texel (0 = rock / ground)
    float  veil;    // 0..1 spray mist at the foot
};

// Original texel decoded around a point: rgb (rock), coverage, water share (bilinear in the
// original 256-wide atlas; the alpha holds the water share, see tools/waterfalls.py).
void WaterTexel(float2 uvNorm, uint base, uint size, out float3 rgb, out float cover, out float water)
{
    const int2 maxT = int2(size & 0xFFFFu, size >> 16);
    const float2 p = uvNorm * (float2(maxT) + 1.0) / 256.0 - 0.5;
    const int2 i0 = int2(floor(p));
    const float2 f = p - floor(p);
    rgb = 0.0;
    cover = 0.0;
    water = 0.0;
    float wsum = 0.0;
    [unroll] for (int k = 0; k < 4; ++k)
    {
        const int2 o = int2(k & 1, k >> 1);
        const float4 t = AtlasTexel(base, clamp(i0 + o, 0, maxT));
        const float w = (o.x ? f.x : 1.0 - f.x) * (o.y ? f.y : 1.0 - f.y);
        const float a = t.a * 255.0;
        const float c = a > 0.5 ? 1.0 : 0.0;
        cover += w * c;
        water += w * (a > 0.5 && a < 254.5 ? (255.0 - a) / 127.0 : 0.0);
        rgb += t.rgb * w * c;
        wsum += w * c;
    }
    rgb /= max(wsum, 1e-4);
    water /= max(cover, 1e-4);
}

// Height of the flowing surface and its foam at (across, depth below the lip) and time t.
// Water parcels leave the lip at v0 and fall freely: the one at depth d left tau(d) =
// (v(d) - v0) / g ago, so a pattern fixed to the water reads its noise at tau(d) - t: streaks
// stretch as the water speeds up, without the pulsing of a cycled flow map.
// full = false: the height alone (the normal's neighbours).
void SheetFlow(float across, float d, float t, float drop, float rain, uint seed, float3 fadeA, float3 fadeB,
               float3 fadeD, bool full, out float h, out float foam)
{
    const float v0 = 1.2 * (1.0 + 0.6 * rain);
    const float tau = (sqrt(v0 * v0 + 19.62 * d) - v0) / 9.81;
    // Layer A: tongues of the main sheet (free fall); layer B: streaks, slowed by the air;
    // layer D: flecks of foam and gaps between them (fine, faded out with distance).
    const float a = WaterFbm2(float2(across * 1.1, (tau - t) * 2.2), seed, fadeA);
    const float b = WaterFbm2(float2(across * 4.0, (tau * 1.6 - t) * 6.0), seed + 7u, fadeB);
    const float k = WaterFbm2(float2(across * 11.0, (tau * 1.3 - t) * 16.0), seed + 9u, fadeD);
    h = 0.6 * a + 0.25 * b + 0.15 * k;
    foam = 0.0;
    if (!full) return;
    // Layer C: spray billowing up from the pool, slow.
    const float toFoot = max(drop - d, 0.0);
    const float bottom = exp(-toFoot / max(4.0, 0.12 * drop));
    const float c = bottom > 0.02 ? WaterFbm3(float3(across * 0.6, (d + t * 3.0) * 0.45, t * 0.35), seed + 13u) : 0.5;
    // Broad columns of more and less water across the falls (slow, large).
    const float col = WaterNoise2(float2(across * 0.3, (tau - t) * 0.4), seed + 5u);
    const float aer = 1.0 - exp(-d / (3.0 + 0.05 * drop));
    const float density = saturate(0.5 + 1.2 * (a - 0.5) + 0.25 * (b - 0.5) + 0.35 * (col - 0.5) + 0.45 * (k - 0.5));
    // Mostly white once aerated, with gaps of glassy water between the streams.
    foam = saturate(aer * (0.2 + 1.15 * smoothstep(0.1, 0.8, density)) + bottom * (0.45 + 0.6 * (c - 0.5)) +
                    0.2 * rain * aer);
}

WaterLook FallingSheet(VSOut i, float3 n, float3 v, float3 rock, float water)
{
    WaterLook w;
    const float d = i.color.r * 80.0;
    const float drop = max(i.color.g * 80.0, 1.0);
    const float across = i.uv.x * i.color.b * 0.5;
    const uint seed = uint(i.color.a * 255.0 + 0.5) & 63u;
    const float t = g_time * g_water.y;
    const float rain = g_rain;
    // Sheet axes: across (horizontal) and down the face.
    float3 A = cross(float3(0.0, 1.0, 0.0), n);
    A = dot(A, A) > 1e-6 ? normalize(A) : float3(1.0, 0.0, 0.0);
    float3 F = cross(A, n);
    if (F.y > 0.0) F = -F;
    // Pixel footprint (m) for the octave fades.
    const float px = length(fwidth(i.worldPos)) * 0.7;
    const float3 fadeA = WaterOctaves(0.9, px), fadeB = WaterOctaves(0.25, px), fadeD = WaterOctaves(0.09, px);
    float h, foam;
    SheetFlow(across, d, t, drop, rain, seed, fadeA, fadeB, fadeD, true, h, foam);
    // Normal from the height field (central differences, 6 cm amplitude).
    const float e = max(0.04, px);
    float hx0, hx1, hd0, hd1, f0;
    SheetFlow(across - e, d, t, drop, rain, seed, fadeA, fadeB, fadeD, false, hx0, f0);
    SheetFlow(across + e, d, t, drop, rain, seed, fadeA, fadeB, fadeD, false, hx1, f0);
    SheetFlow(across, max(d - e, 0.0), t, drop, rain, seed, fadeA, fadeB, fadeD, false, hd0, f0);
    SheetFlow(across, d + e, t, drop, rain, seed, fadeA, fadeB, fadeD, false, hd1, f0);
    const float k = 0.06 * g_water.w / (2.0 * e);
    w.n = normalize(n - A * ((hx1 - hx0) * k) + F * ((hd1 - hd0) * k));
    // Thin where the band spreads over the rock (its edges) and right at the lip.
    const float thin = saturate(1.0 - smoothstep(0.15, 0.7, water)) * 0.7 + 0.3 * exp(-d / 1.5);
    foam *= lerp(1.0, 0.35, saturate(thin)) * g_water.z;
    foam = saturate(foam);
    const float toFoot = max(drop - d, 0.0);
    w.veil = exp(-toFoot / 3.0) * 0.55;
    // Glassy water: dark wet stone seen through a green-blue film; aerated water: white.
    const float3 glassy = float3(0.16, 0.21, 0.22);
    const float3 white = float3(0.9, 0.93, 0.95) * (0.8 + 0.2 * h);
    w.albedo = lerp(glassy, white, foam);
    w.foam = foam;
    w.gloss = (1.0 - foam) * 0.9 + 0.1;
    w.thin = saturate(thin);
    // Ragged edge of the band, moving with the water.
    w.water = smoothstep(0.35, 0.65, water + 0.3 * (h - 0.5));
    return w;
}

// ---- Plunge pool --------------------------------------------------------------------------------

// Surface height (ripples, rings) and foam of the pool at local position p (m), flow f.
void PoolFlow(float2 p, float2 f, float land, float drop, float t, uint seed, float3 fade, out float h,
              out float foam)
{
    const float speed = 0.35 + (1.0 + 0.12 * sqrt(drop)) * exp(-land / 5.0);
    // Flow map in two phases half a period apart (each restarts while its weight is zero).
    const float T = 2.0;
    const float ph0 = frac(t / T), ph1 = frac(t / T + 0.5);
    const float w0 = 1.0 - abs(2.0 * ph0 - 1.0), w1 = 1.0 - w0;
    const float2 c0 = p - f * (speed * ph0 * T), c1 = p - f * (speed * ph1 * T) + float2(5.3, 2.9);
    const float streak = w0 * WaterFbm2(c0 * 0.9, seed + 21u, fade) + w1 * WaterFbm2(c1 * 0.9, seed + 21u, fade);
    const float ripple = w0 * WaterFbm2(c0 * 2.5, seed + 29u, fade) + w1 * WaterFbm2(c1 * 2.5, seed + 29u, fade);
    // Rings running out from where the water lands, broken up by the streaks.
    const float phase = (land - 0.9 * t) / 1.4 + 1.5 * streak;
    const float wave = sin(6.2831853 * phase);
    const float decay = exp(-land / 6.0);
    const float ring = pow(saturate(0.5 + 0.5 * wave), 6.0) * decay;
    // White water boiling where the fall lands.
    const float boil = exp(-land / (1.0 + 0.05 * drop));
    const float churn = boil > 0.02 ? WaterFbm3(float3(p * 0.8, t * 1.2), seed + 33u) : 0.5;
    foam = saturate(boil * (0.55 + 0.9 * (churn - 0.5)) * 1.6 + ring * (0.45 + 0.8 * (streak - 0.5)) +
                    0.3 * saturate(streak - 0.45) * exp(-land / 10.0));
    h = 0.5 * ripple + 0.35 * wave * decay + 0.4 * boil * churn;
}

// Rain on the pool: rings from drops on a 0.5 m grid, one drop per cell every ~0.7 s.
float2 RainRings(float2 p, float t)
{
    const float2 cell = floor(p / 0.5);
    float2 g = 0.0;
    [unroll] for (int k = 0; k < 4; ++k)
    {
        const int2 o = int2(k & 1, k >> 1);
        const int3 c = int3(int2(cell) + o, 0);
        const float2 centre = (float2(c.xy) + float2(WaterHash(c, 91u), WaterHash(c, 92u))) * 0.5;
        const float age = frac(t / 0.7 + WaterHash(c, 93u)) * 0.7;
        const float2 dv = p - centre;
        const float r = length(dv);
        const float x = r - age * 0.6;
        const float amp = exp(-age * 5.0) * exp(-x * x * 900.0);
        g += (r > 1e-4 ? dv / r : 0.0) * amp * cos(x * 120.0);
    }
    return g;
}

WaterLook PlungePool(VSOut i, float3 n, float3 v)
{
    WaterLook w;
    const float land = i.color.r * 32.0;
    const float shore = i.color.g * 8.0;
    const float drop = i.color.b * 80.0;
    const uint seed = uint(i.color.a * 255.0 + 0.5) & 63u;
    const float2 fl = i.uv;
    const float2 f = dot(fl, fl) > 1e-4 ? normalize(fl) : float2(0.0, 1.0);
    const float2 p = i.objPos.xz;
    const float t = g_time * g_water.y;
    const float px = length(fwidth(i.worldPos)) * 0.7;
    const float3 fade = WaterOctaves(0.6, px);
    float h, foam;
    PoolFlow(p, f, land, drop, t, seed, fade, h, foam);
    const float e = max(0.05, px);
    float hx, hz, f0;
    PoolFlow(p + float2(e, 0.0), f, land + e * f.x, drop, t, seed, fade, hx, f0);
    PoolFlow(p + float2(0.0, e), f, land + e * f.y, drop, t, seed, fade, hz, f0);
    float2 grad = float2(hx - h, hz - h) / e * 0.05 * g_water.w;
    if (g_rain > 0.0) grad += RainRings(p, g_time) * (0.6 * g_rain);
    // Local xz -> world: the pool's normal is up; the leg's yaw turns its gradient.
    const float3 gx = mul(float4(1.0, 0.0, 0.0, 0.0), g_world).xyz;
    const float3 gz = mul(float4(0.0, 0.0, 1.0, 0.0), g_world).xyz;
    w.n = normalize(n - gx * grad.x - gz * grad.y);
    foam *= g_water.z;
    w.foam = saturate(foam);
    // Deep green-blue away from the fall, lighter and clearer towards an open edge.
    const float3 deep = float3(0.018, 0.05, 0.055), shallow = float3(0.07, 0.11, 0.1);
    w.albedo = lerp(lerp(deep, shallow, saturate(1.0 - shore / 3.0)), float3(0.86, 0.9, 0.93) * (0.85 + 0.15 * h),
                    w.foam);
    w.gloss = 1.0 - w.foam * 0.85;
    w.thin = 0.0;
    w.veil = exp(-land / 2.5) * 0.4;
    // Open edges fade out (dithered, ragged): the floor shows through the shallow water.
    w.water = saturate(shore / 1.2 + 0.4 * (WaterNoise2(p * 1.7, seed + 51u) - 0.5));
    return w;
}

// ---- Shading ------------------------------------------------------------------------------------

// Sky (or ray-traced scene, pool only) in direction r, with the sun glint.
float3 WaterReflection(float3 worldPos, float3 ng, float3 r, float gloss, bool traced)
{
    float3 c = SkyColor(r);
    float escape = 1.0;
#ifdef RT
    if (traced && g_reflections > 0.5)
    {
        const float dist = length(g_cameraPos - worldPos);
        const float pixelAngle = 1.2 / g_renderSize.y;
        const float4 hit = TraceReflection(worldPos + ng * 0.03, r, dist * pixelAngle, pixelAngle + 0.01);
        c = hit.rgb;
        escape = hit.a;
    }
#endif
    c += float3(1.0, 0.95, 0.85) * GlintLight() * escape * pow(saturate(dot(r, g_sunDir)), 900.0) * 40.0 * gloss;
    return c;
}

PSOut WaterPS(VSOut i)
{
    const float3 toEye = g_cameraPos - i.worldPos;
    const float dist = length(toEye);
    const float3 v = toEye / max(dist, 1e-4);
    float3 n = normalize(i.normal);
    if (dot(n, v) < 0.0) n = -n;
    const bool sheet = i.pattern == kPatternWaterfall;
    float3 rock = 0.0;
    float cover = 1.0, water = 1.0;
    if (sheet)
    {
        WaterTexel(i.uv, i.texBase, i.texSize, rock, cover, water);
        clip(cover - 0.5); // transparent palette index (material type 64)
        uint materialClass = 0u;
        if (g_hdTextures > 0.5 && i.material != 0) rock = SampleHd(i.uv, i.material, true, materialClass).rgb;
    }
    WaterLook w;
    if (sheet) w = FallingSheet(i, n, v, rock, water);
    else w = PlungePool(i, n, v);
    if (!sheet && w.water < 1.0) clip(w.water - PixelNoise(i.svPos.xy));
    // Rock beside the water, darker and glossy where the spray wets it.
    const float wetRock = sheet ? smoothstep(0.0, 0.5, water) * 0.45 + w.veil * 0.4 : 0.0;
    const float share = sheet ? w.water : 1.0;
    const float3 ns = normalize(lerp(n, w.n, share));
    // Relief of the streaks and ripples in the light (also in the unlit original look, where
    // nothing else shades the surface): only the change the ripples make to n.l.
    const float3 keyDir = g_lightBlend > 0.5 && g_sunDir.y < 0.0 ? float3(0.0, 1.0, 0.0) : g_sunDir;
    const float relief = clamp(1.0 + 0.6 * (dot(ns, keyDir) - dot(n, keyDir)), 0.6, 1.3);
    const float3 base = lerp(rock * (1.0 - 0.45 * saturate(wetRock)), w.albedo * relief, share);

    // Light as every other surface: the original unlit look by day, the lit model at dusk and
    // night, RT sun / moon shadows, car lamps and street lamps.
    float3 lit;
    float sunVis = 1.0;
    if (g_unlit > 0.5)
    {
        lit = base;
#ifdef RT
        if (g_rtShadows > 0.5)
        {
            const float ndl = dot(n, g_sunDir);
            const float vis = ndl > 0.0 ? SunVisibility(i.worldPos, n) : 0.0;
            sunVis = vis;
            const float3 shade = (1.0 - g_shadowStrength) * float3(0.88, 0.93, 1.06);
            lit = base * lerp(shade, float3(1.0, 1.0, 1.0), vis * smoothstep(0.0, 0.2, ndl));
        }
#endif
        lit = ShadeEnvironment(lit, base, i.worldPos, ns, n, sunVis, 0.0, 0.0);
    }
    else
    {
        const float ndl = saturate(dot(ns, g_sunDir));
        lit = base * (ndl * float3(1.0, 0.96, 0.88) * 0.85 + lerp(float3(0.18, 0.17, 0.16), float3(0.30, 0.36, 0.45), 0.5 + 0.5 * ns.y));
    }
    // Light through thin water and spray against a sun behind the sheet.
    const float3 sunLight = lerp(float3(1.0, 0.97, 0.9), g_sunColor, g_lightBlend);
    const float back = saturate(-dot(n, g_sunDir));
    lit += sunLight * (0.35 * w.thin + 0.25 * w.foam) * back * back * share * (1.0 - 0.5 * g_lightBlend);

    // Fresnel reflection of the sky (the pool: the scene, ray traced) on the glassy water.
    const float fres = 0.02 + 0.98 * pow(1.0 - saturate(dot(ns, v)), 5.0);
    const float3 r = reflect(-v, ns);
    float3 ng = n;
    const float3 refl = WaterReflection(i.worldPos, ng, r, w.gloss * sunVis, !sheet);
    lit = lerp(lit, refl, saturate(fres * w.gloss * share));

    // Spray mist at the foot over the water and the wet rock: lit by the sky and the sun.
    const float3 mistLight = g_unlit > 0.5 ? EnvironmentLight(float3(0.0, 1.0, 0.0)) * float3(0.86, 0.89, 0.92)
                                           : float3(0.7, 0.72, 0.75);
    lit = lerp(lit, mistLight, w.veil * (sheet ? 1.0 : 0.6));

    PSOut o;
    o.color = float4(ApplyFog(lit, i.worldPos), 1.0);
    o.color.rgb += LampBeams(i.worldPos, i.svPos.xy);
    o.motion = MotionVector(i.curClip, i.prevClip);
    return o;
}
