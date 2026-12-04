// Car effects (src/Effects.cpp, src/EffectsRenderer.cpp):
//  - skid marks: rubber strips drawn in the scene pass (before DLSS), depth tested against
//    the road, colour only (the road underneath already wrote the right motion vectors);
//    on a wet road, short-lived tyre tracks in the water film the same way;
//  - tyre smoke: camera-facing puffs from a procedural "6-way" lit flipbook, drawn after
//    upscaling at display resolution, soft against the scene depth, premultiplied alpha,
//    sorted back to front on the CPU; water spray and mist go through the same path (own
//    flipbook variants, stretched along the motion, forward-scattering water droplets);
//  - water droplets: alpha-blended streaks along the motion;
//  - sparks: additive streaks (screen-space quads along the motion) and impact glows;
//  - jet flames: volumetric emission ray-marched around the jet axis, with heat haze and a warm
//    light on the surroundings (positions and normals rebuilt from the scene depth).
// Matrices use the row-vector convention (mul(v, M)), same as DirectXMath.

cbuffer EffectsCB : register(b0)
{
    row_major float4x4 g_viewProj; // current frame, no jitter
    float3 g_cameraPos;
    float  g_time;          // effects clock (s)
    float3 g_camRight;
    float  g_near;
    float3 g_camUp;
    float  g_far;
    float3 g_camFwd;
    float  g_fogDensity;
    float3 g_sunDir;        // towards the sun
    float  g_focalPx;       // display pixels per unit at depth 1 (vertical)
    float3 g_sunColor;
    float  g_skidFadeStart; // s
    float3 g_fogColor;
    float  g_skidFadeLength;
    float3 g_skyAmbient;
    float  g_skidHead;      // next ring slot to be written
    float3 g_groundAmbient;
    float  g_skidCapacity;
    float2 g_jitterClip;    // scene pass jitter (clip units)
    float2 g_renderSize;
    float2 g_displaySize;
    float  g_flipFrames;
    float  g_flipVariants;
    float2 g_flipInvTiles;
    float  g_flipTilesX;
    float  g_hasColor;      // 1 when g_color holds the image behind the overlay
};

Texture2D<float4> g_smokeA : register(t1); // light from +x, -x, +y, -y
Texture2D<float4> g_smokeB : register(t2); // light from front, back; opacity; mean depth
Texture2D<float>  g_depth  : register(t3); // reversed-Z scene depth (render resolution)
Texture2D<float4> g_color  : register(t4); // colour the back buffer shows (heat haze)
SamplerState g_linear : register(s0);
SamplerState g_point  : register(s1);

float LinearDepth(float d)
{
    return d > 0.0 ? g_near * g_far / (g_near + d * (g_far - g_near)) : g_far;
}

float LinearSceneDepth(float2 svPosXY)
{
    int2 p = int2(svPosXY * g_renderSize / g_displaySize);
    p = clamp(p, int2(0, 0), int2(g_renderSize) - 1);
    return LinearDepth(g_depth.Load(int3(p, 0)));
}

// View ray through a display pixel, scaled to view depth 1 (P = eye + ray * viewZ).
float3 PixelRay(float2 svPosXY)
{
    float2 c = float2(svPosXY.x - 0.5 * g_displaySize.x, 0.5 * g_displaySize.y - svPosXY.y) / g_focalPx;
    return g_camFwd + g_camRight * c.x + g_camUp * c.y;
}

// The scene's LightCB (b2, src/Environment.h LocalLightConstants): only the fog banks are read.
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

float3 ApplyFog(float3 c, float3 world)
{
    return lerp(c, g_fogColor, FogFactor(world));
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

float Hash21(float2 p)
{
    p = frac(p * float2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return frac(p.x * p.y);
}

float Noise2(float2 p)
{
    float2 i = floor(p), f = frac(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = Hash21(i), b = Hash21(i + float2(1, 0)), c = Hash21(i + float2(0, 1)), d = Hash21(i + float2(1, 1));
    return lerp(lerp(a, b, f.x), lerp(c, d, f.x), f.y);
}

// Quad corner of a 4-vertex triangle strip: (-1, 1), (1, 1), (-1, -1), (1, -1).
float2 Corner(uint vid)
{
    return float2((vid & 1) ? 1.0 : -1.0, (vid & 2) ? -1.0 : 1.0);
}

// ---- Skid marks (scene pass) ----------------------------------------------------------------

struct Skid
{
    float3 a;
    float  alphaA;
    float3 b;
    float  alphaB;
    float3 sideA;
    float  uA;
    float3 sideB;
    float  uB;
    float  birth;
    float  seed;
    float  life; // tyre tracks in the water film: seconds until the film has closed again
    float  pad;
};
StructuredBuffer<Skid> g_skids : register(t0);

struct SkidOut
{
    float4 svPos : SV_Position;
    float2 uv    : TEXCOORD0; // metres along the strip, -1..1 across
    float  alpha : TEXCOORD1;
    float3 world : TEXCOORD2;
};

SkidOut VSSkid(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    Skid s = g_skids[iid];
    bool atB = vid >= 2;
    float side = (vid & 1) ? 1.0 : -1.0;
    float3 p = (atB ? s.b : s.a) + (atB ? s.sideB : s.sideA) * side;
    // Rubber wears off with time; the oldest ring entries fade before being overwritten.
    float age = g_time - s.birth;
    float fade = 1.0 - smoothstep(g_skidFadeStart, g_skidFadeStart + g_skidFadeLength, age);
    float rank = fmod(g_skidHead + g_skidCapacity - 1.0 - float(iid), g_skidCapacity);
    fade *= 1.0 - smoothstep(0.8, 1.0, rank / g_skidCapacity);

    SkidOut o;
    o.svPos = mul(float4(p, 1.0), g_viewProj);
    o.svPos.xy += g_jitterClip * o.svPos.w;
    o.svPos.z *= 1.0003; // in front of coplanar road decals (reversed-Z: larger is nearer)
    o.uv = float2(atB ? s.uB : s.uA, side);
    o.alpha = (atB ? s.alphaB : s.alphaA) * fade;
    o.world = p;
    return o;
}

struct SceneOut
{
    float4 color  : SV_Target0;
    float2 motion : SV_Target1; // write mask 0 in the pipeline
};

SceneOut PSSkid(SkidOut i)
{
    float across = i.uv.y;
    // A solid band as wide as the sliding tread, soft only at its very edge: the rim (the
    // outer 12%, the band is 6% wider than the tread) is half dark at the sidewalls.
    float edge = 1.0 - smoothstep(0.88, 1.0, abs(across));
    // Tread: four longitudinal grooves leave slightly lighter lines.
    float g = abs(frac((across * 0.5 + 0.5) * 4.0) - 0.5);
    float tread = 1.0 - 0.15 * smoothstep(0.08, 0.02, g);
    // Uneven rubber deposit along and across the strip.
    float n = Noise2(float2(i.uv.x * 1.6, across * 0.8)) * 0.6 + Noise2(float2(i.uv.x * 6.0, across * 2.5 + 5.0)) * 0.4;
    float streak = 0.82 + 0.18 * Noise2(float2(i.uv.x * 0.25, across * 5.0 + 11.0));
    float a = saturate(i.alpha * edge * tread * streak * (0.62 + 0.38 * n));

    SceneOut o;
    // The mark changes only the light from the road surface: blended as rubber seen through the fog
    // with the lamp beams in front of it (what the scene pass gave the road under it).
    o.color = float4(ApplyFog(float3(0.022, 0.021, 0.02), i.world) + LampBeamsTo(i.world, i.svPos.xy), a);
    o.motion = float2(0.0, 0.0);
    return o;
}

// ---- Tyre tracks in the water film (scene pass) ------------------------------------------------
// The tread squeezes the film away: a band where the road is only damp (darker: less of the sheen
// of the film), lighter lines where the tread grooves carried water through, the displaced water
// as faintly lighter edges. The film flows back from the edges: the band narrows and fades over
// its life (1.2-3 s, shorter the wetter the road).

SkidOut VSWetTrack(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    Skid s = g_skids[iid];
    bool atB = vid >= 2;
    float side = (vid & 1) ? 1.0 : -1.0;
    float age = g_time - s.birth;
    float t = saturate(age / max(s.life, 0.1));
    float closing = 1.0 - 0.45 * smoothstep(0.0, 1.0, t);
    float3 p = (atB ? s.b : s.a) + (atB ? s.sideB : s.sideA) * (side * closing);
    float fade = 1.0 - smoothstep(0.25, 1.0, t); // only live segments are drawn (no ring fade)

    SkidOut o;
    o.svPos = mul(float4(p, 1.0), g_viewProj);
    o.svPos.xy += g_jitterClip * o.svPos.w;
    o.svPos.z *= 1.0003; // in front of coplanar road decals (reversed-Z: larger is nearer)
    o.uv = float2(atB ? s.uB : s.uA, side);
    o.alpha = (atB ? s.alphaB : s.alphaA) * fade;
    o.world = p;
    return o;
}

SceneOut PSWetTrack(SkidOut i)
{
    float across = abs(i.uv.y);
    float body = 1.0 - smoothstep(0.7, 1.0, across);
    float g = abs(frac((i.uv.y * 0.5 + 0.5) * 4.0) - 0.5);
    float groove = smoothstep(0.1, 0.03, g);
    float n = Noise2(float2(i.uv.x * 1.3, i.uv.y * 0.7 + 3.0));
    float dark = i.alpha * body * (1.0 - 0.65 * groove) * (0.7 + 0.3 * n) * 0.2;
    // Water pushed aside: a faint lighter rim along both edges.
    float rim = smoothstep(0.72, 0.9, across) * (1.0 - smoothstep(0.9, 1.0, across));
    float light = i.alpha * rim * 0.08;
    float a = saturate(dark + light);
    if (a < 0.002) discard;
    // Alpha blending of both: darkening (black) and lightening (sheen of the sky).
    float3 sheen = lerp(g_fogColor, g_skyAmbient * 1.6, 0.5);
    SceneOut o;
    o.color = float4(ApplyFog(sheen * (light / a), i.world) + LampBeamsTo(i.world, i.svPos.xy), a);
    o.motion = float2(0.0, 0.0);
    return o;
}

// ---- Tyre smoke (after upscaling) ---------------------------------------------------------------

struct Smoke
{
    float3 pos;
    float  size;
    float3 color;
    float  alpha;
    float  rotation;
    float  phase;
    float  variant;
    float  sun;     // sun visibility (0 under a roof)
    float  kind;    // 0 smoke / dust, 1 water spray, 2 water mist, 3 waterfall mist
    float  stretch; // spray: length / width along the sprite's x axis (its motion on the screen)
    float  rainbow; // waterfall mist: rainbow strength (0 = none)
    float  pad;
};
StructuredBuffer<Smoke> g_smoke : register(t0);

struct SmokeOut
{
    float4 svPos : SV_Position;
    float2 uv0   : TEXCOORD0; // flipbook frame and the next one
    float2 uv1   : TEXCOORD1;
    float3 world : TEXCOORD2;
    float  viewZ : TEXCOORD3;
    nointerpolation float3 light  : TEXCOORD4; // sun direction in sprite space (x right, y up, z to camera)
    nointerpolation float4 color  : COLOR0;    // albedo, opacity
    nointerpolation float4 params : TEXCOORD5; // frame blend, radius, forward-scattering gain, sun visibility
    nointerpolation float3 env    : TEXCOORD6; // light of the surroundings (scene colour around the puff)
    nointerpolation float  bow    : TEXCOORD7; // waterfall mist: rainbow strength x sun visibility
};

SmokeOut VSSmoke(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    Smoke s = g_smoke[iid];
    float2 c = Corner(vid);
    float cr = cos(s.rotation), sr = sin(s.rotation);
    float3 right = g_camRight * cr + g_camUp * sr;
    float3 up = g_camUp * cr - g_camRight * sr;
    float3 p = s.pos + (right * c.x + up * c.y) * s.size;

    SmokeOut o;
    o.svPos = mul(float4(p, 1.0), g_viewProj);
    o.viewZ = o.svPos.w;
    o.world = p;
    float2 uv = c * float2(0.5, -0.5) + 0.5;
    float f = s.phase * (g_flipFrames - 1.0);
    float f0 = floor(f);
    float f1 = min(f0 + 1.0, g_flipFrames - 1.0);
    float t0 = s.variant * g_flipFrames + f0;
    float t1 = s.variant * g_flipFrames + f1;
    o.uv0 = (float2(fmod(t0, g_flipTilesX), floor(t0 / g_flipTilesX)) + uv) * g_flipInvTiles;
    o.uv1 = (float2(fmod(t1, g_flipTilesX), floor(t1 / g_flipTilesX)) + uv) * g_flipInvTiles;
    o.light = float3(dot(g_sunDir, right), dot(g_sunDir, up), -dot(g_sunDir, g_camFwd));
    // Henyey-Greenstein forward scattering (g = 0.45) relative to isotropic: smoke glows when
    // the camera looks towards the sun through it.
    float3 view = normalize(s.pos - g_cameraPos);
    float cosTheta = dot(view, g_sunDir);
    const float gHG = 0.45;
    float hg = (1.0 - gHG * gHG) / pow(1.0 + gHG * gHG - 2.0 * gHG * cosTheta, 1.5);
    o.params = float4(f - f0, s.size, lerp(1.0, hg, 0.5), s.sun);
    o.color = float4(s.color, s.alpha);
    o.bow = s.rainbow * s.sun;
    // Light of the surroundings: the scene colour on a ring around the puff (the walls and road
    // of a tunnel light its smoke; outdoors the sky and the sun dominate).
    o.env = g_skyAmbient * 1.4;
    float4 cc = mul(float4(s.pos, 1.0), g_viewProj);
    if (g_hasColor > 0.5 && cc.w > g_near)
    {
        float2 uv = (cc.xy / cc.w) * float2(0.5, -0.5) + 0.5;
        float r = 1.6 * s.size * g_focalPx / cc.w / g_displaySize.y;
        float2 aspect = float2(g_displaySize.y / g_displaySize.x, 1.0);
        float3 acc = 0.0;
        [unroll] for (uint k = 0; k < 8; ++k)
        {
            float a = 0.785398 * k + 0.4;
            acc += g_color.SampleLevel(g_linear, saturate(uv + float2(cos(a), sin(a)) * r * aspect), 0).rgb;
        }
        o.env = saturate(acc / 8.0);
    }
    return o;
}

// Water spray and mist (kind 1, 2): the smoke vertex with two changes. Spray is drawn out along
// its motion on the screen (the sprite's x axis), and water droplets scatter much more strongly
// forwards than smoke (Mie): the spray glows white against a low sun and stays a flat grey-white
// seen from the sun's side. (A separate entry keeps VSSmoke itself unchanged.)
SmokeOut VSWater(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    SmokeOut o = VSSmoke(vid, iid);
    Smoke s = g_smoke[iid];
    float2 c = Corner(vid);
    float cr = cos(s.rotation), sr = sin(s.rotation);
    float3 right = g_camRight * cr + g_camUp * sr;
    float3 up = g_camUp * cr - g_camRight * sr;
    float3 p = s.pos + (right * (c.x * s.stretch) + up * c.y) * s.size;
    o.svPos = mul(float4(p, 1.0), g_viewProj);
    o.viewZ = o.svPos.w;
    o.world = p;
    float cosTheta = dot(normalize(s.pos - g_cameraPos), g_sunDir);
    const float gW = 0.7;
    float hw = (1.0 - gW * gW) / pow(1.0 + gW * gW - 2.0 * gW * cosTheta, 1.5);
    o.params.z = min(lerp(0.75, hw, 0.35), 5.0);
    return o;
}

// Rainbow in the waterfall mist (kind 3): sunlight refracted and reflected once inside the
// droplets comes back 40.6 (violet) .. 42.4 (red) degrees from the antisolar point, twice
// (fainter, colours reversed) at 50.5 .. 53.5 degrees; only with the sun behind the camera, which
// the angle itself ensures. s: 0 violet .. 1 red.
float3 RainbowSpectrum(float s)
{
    const float r = smoothstep(0.45, 0.85, s) + 0.3 * (1.0 - smoothstep(0.0, 0.15, s));
    const float g = saturate(1.0 - abs(s - 0.55) / 0.3);
    const float b = 1.0 - smoothstep(0.15, 0.5, s);
    const float window = smoothstep(-0.15, 0.05, s) * (1.0 - smoothstep(0.95, 1.15, s));
    return float3(r, g, b) * window;
}

float3 Rainbow(float3 viewDir)
{
    const float ang = degrees(acos(clamp(dot(viewDir, -g_sunDir), -1.0, 1.0)));
    if (ang < 39.0 || ang > 55.0) return 0.0;
    return RainbowSpectrum((ang - 40.6) / 1.8) + 0.42 * RainbowSpectrum((53.5 - ang) / 3.0);
}

float4 PSSmoke(SmokeOut i) : SV_Target0
{
    float blend = i.params.x;
    float4 A = lerp(g_smokeA.Sample(g_linear, i.uv0), g_smokeA.Sample(g_linear, i.uv1), blend);
    float4 B = lerp(g_smokeB.Sample(g_linear, i.uv0), g_smokeB.Sample(g_linear, i.uv1), blend);
    float opacity = B.z * i.color.a;
    if (opacity < 0.002) discard;

    // 6-way lighting: the six precomputed transmittances weighted by the squared components of
    // the sun direction in sprite space (they sum to one).
    float3 L = i.light;
    float3 L2 = L * L;
    float sun = (L.x > 0.0 ? A.x : A.y) * L2.x + (L.y > 0.0 ? A.z : A.w) * L2.y + (L.z > 0.0 ? B.x : B.y) * L2.z;
    float sides = 0.25 * (A.x + A.y + B.x + B.y);
    // Outdoors: sky from above, ground bounce from below. Under a roof (tunnel, bridge): no sun,
    // the light of the surroundings instead of the sky.
    float sunVis = i.params.w;
    float3 outdoor = g_skyAmbient * (0.55 * A.z + 0.45 * sides) + lerp(g_groundAmbient, i.env * 0.5, 0.5) * A.w;
    float3 covered = i.env * (0.45 * A.z + 0.35 * sides + 0.3 * A.w) * 1.15;
    float3 ambient = lerp(covered, outdoor, sunVis);
    float3 c = i.color.rgb * (g_sunColor * sun * i.params.z * sunVis + ambient);
    // Waterfall mist with the sun behind the camera: a faint rainbow (the sun above the horizon).
    if (i.bow > 0.0)
        c += Rainbow(normalize(i.world - g_cameraPos)) * g_sunColor * (0.3 * i.bow * smoothstep(0.0, 0.08, g_sunDir.y));

    // Soft particles: the matter of this texel sits around its stored mean depth.
    float size = i.params.y;
    float sceneZ = LinearSceneDepth(i.svPos.xy);
    float matterZ = i.viewZ + (B.w * 2.0 - 1.0) * size * 0.8;
    float soft = saturate((sceneZ - matterZ) / (0.25 * size + 0.05));
    float nearFade = saturate((i.viewZ - 0.35) / (0.8 + 0.5 * size));
    float a = saturate(opacity * soft * nearFade);
    // Seen through the fog (the image behind already holds the fog and the lamp beams): the puff's
    // own light and cover fade with the transmittance; slightly fog-tinted.
    const float fogF = FogFactor(i.world);
    c = lerp(c, g_fogColor, fogF * 0.35);
    a *= 1.0 - fogF;
    return float4(c * a, a);
}

// ---- Sparks (after upscaling, additive) -------------------------------------------------------

struct Spark
{
    float3 head;
    float  width;
    float3 tail;
    float  intensity;
    float3 color;
    float  kind; // 0 = streak, 1 = glow
};
StructuredBuffer<Spark> g_sparks : register(t0);

struct SparkOut
{
    float4 svPos : SV_Position;
    float2 uv    : TEXCOORD0; // streak: 0 tail .. 1 head, -1..1 across; glow: -1..1
    float  viewZ : TEXCOORD1;
    nointerpolation float4 color : COLOR0; // rgb * intensity, kind
};

SparkOut VSSpark(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    Spark s = g_sparks[iid];
    float2 c = Corner(vid);
    SparkOut o;
    if (s.kind > 0.5)
    {
        float3 p = s.head + (g_camRight * c.x + g_camUp * c.y) * s.width;
        o.svPos = mul(float4(p, 1.0), g_viewProj);
        o.uv = c;
        o.viewZ = o.svPos.w;
        o.color = float4(s.color * s.intensity * (1.0 - FogFactor(s.head)), 1.0); // fogged like the scene
        return o;
    }
    // Streak: screen-space quad from the tail to the head, at least 1.5 px wide (thinner sparks
    // keep their width and lose brightness instead, which avoids aliasing).
    float4 h = mul(float4(s.head, 1.0), g_viewProj);
    float4 t = mul(float4(s.tail, 1.0), g_viewProj);
    if (t.w < g_near) t = h;
    float2 halfSize = g_displaySize * 0.5;
    float2 hs = h.xy / max(h.w, 1e-3) * halfSize;
    float2 ts = t.xy / max(t.w, 1e-3) * halfSize;
    float2 d = hs - ts;
    float len = length(d);
    float2 dir = len > 1e-3 ? d / len : float2(1.0, 0.0);
    float2 nrm = float2(-dir.y, dir.x);
    float wPx = s.width * g_focalPx / max(h.w, 1e-3);
    float halfW = max(wPx, 1.5) * 0.5;
    float energy = saturate(wPx / 1.5);
    bool atHead = c.y < 0.0;
    float4 base = atHead ? h : t;
    float2 ps = (atHead ? hs : ts) + nrm * c.x * halfW + dir * (atHead ? halfW : -halfW);
    o.svPos = float4(ps / halfSize * base.w, base.z, base.w);
    o.uv = float2(atHead ? 1.0 : 0.0, c.x);
    o.viewZ = base.w;
    o.color = float4(s.color * s.intensity * lerp(0.35, 1.0, energy) * (1.0 - FogFactor(s.head)), 0.0);
    if (h.w < g_near) o.svPos = float4(0.0, 0.0, -1.0, 1.0); // behind the camera: culled
    return o;
}

float4 PSSpark(SparkOut i) : SV_Target0
{
    float sceneZ = LinearSceneDepth(i.svPos.xy);
    float a;
    if (i.color.a > 0.5)
    {
        float r2 = dot(i.uv, i.uv);
        if (r2 > 1.0) discard;
        a = exp(-r2 * 4.0) * (1.0 - r2);
        a *= saturate((sceneZ - i.viewZ + 0.6) / 0.6); // glows hide gently behind geometry
    }
    else
    {
        if (i.viewZ > sceneZ + 0.03) discard;
        float across = exp(-i.uv.y * i.uv.y * 2.5);
        float along = lerp(0.15, 1.0, saturate(i.uv.x));
        a = across * along;
    }
    return float4(i.color.rgb * a, 0.0);
}

// ---- Water droplets (after upscaling, premultiplied alpha) --------------------------------------
// Small clumps of drops thrown off the tyres: streaks along their motion, lit by the sky and the
// ground and, strongly forwards, by the sun (droplets glint white against a low sun).

struct Drop
{
    float3 head;
    float  width;
    float3 tail;
    float  alpha;
    float3 color; // albedo
    float  sun;   // sun visibility
};
StructuredBuffer<Drop> g_drops : register(t0);

struct DropOut
{
    float4 svPos : SV_Position;
    float2 uv    : TEXCOORD0; // 0 tail .. 1 head, -1..1 across
    float  viewZ : TEXCOORD1;
    float3 world : TEXCOORD2;
    nointerpolation float4 color : COLOR0; // lit rgb, opacity
};

DropOut VSDrop(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    Drop d = g_drops[iid];
    float2 c = Corner(vid);
    // Streak quad from the tail to the head, at least 1.5 px wide, like the sparks (VSSpark).
    float4 h = mul(float4(d.head, 1.0), g_viewProj);
    float4 t = mul(float4(d.tail, 1.0), g_viewProj);
    if (t.w < g_near) t = h;
    float2 halfSize = g_displaySize * 0.5;
    float2 hs = h.xy / max(h.w, 1e-3) * halfSize;
    float2 ts = t.xy / max(t.w, 1e-3) * halfSize;
    float2 dd = hs - ts;
    float len = length(dd);
    float2 dir = len > 1e-3 ? dd / len : float2(1.0, 0.0);
    float2 nrm = float2(-dir.y, dir.x);
    float wPx = d.width * g_focalPx / max(h.w, 1e-3);
    float halfW = max(wPx, 1.5) * 0.5;
    float energy = saturate(wPx / 1.5);
    bool atHead = c.y < 0.0;
    float4 base = atHead ? h : t;
    float2 ps = (atHead ? hs : ts) + nrm * c.x * halfW + dir * (atHead ? halfW : -halfW);

    float3 view = normalize(d.head - g_cameraPos);
    const float gW = 0.75;
    float hw = (1.0 - gW * gW) / pow(1.0 + gW * gW - 2.0 * gW * dot(view, g_sunDir), 1.5);
    float3 light = g_skyAmbient * 1.3 + g_groundAmbient * 0.4 + g_sunColor * min(0.35 + 0.3 * hw, 4.0) * d.sun;
    DropOut o;
    o.svPos = float4(ps / halfSize * base.w, base.z, base.w);
    o.uv = float2(atHead ? 1.0 : 0.0, c.x);
    o.viewZ = base.w;
    o.world = d.head;
    o.color = float4(d.color * light, d.alpha * lerp(0.3, 1.0, energy));
    if (h.w < g_near) o.svPos = float4(0.0, 0.0, -1.0, 1.0); // behind the camera: culled
    return o;
}

float4 PSDrop(DropOut i) : SV_Target0
{
    if (i.viewZ > LinearSceneDepth(i.svPos.xy) + 0.03) discard;
    float across = exp(-i.uv.y * i.uv.y * 2.5);
    float along = lerp(0.3, 1.0, saturate(i.uv.x));
    float a = saturate(i.color.a * across * along);
    const float fogF = FogFactor(i.world);
    float3 c = lerp(i.color.rgb, g_fogColor, fogF * 0.35);
    a *= 1.0 - fogF; // faded by the transmittance, as the smoke
    return float4(c * a, a);
}

// ---- Jet flames (after upscaling) -------------------------------------------------------------
// Each pass draws one screen rectangle per flame (the projection of a box around it; the whole
// screen when the camera is close) and works per pixel along the view ray.

struct Flame
{
    float3 origin;     // nozzle centre
    float  radius;     // nozzle radius (m)
    float3 axis;       // jet direction
    float  length;     // visible flame length (m)
    float3 side;
    float  intensity;
    float3 lightColor;
    float  lightRadius;
    float  throttle;
    float  seed;
    float  haze;
    float  pad;
};
StructuredBuffer<Flame> g_flames : register(t0);

struct RectOut
{
    float4 svPos : SV_Position;
    nointerpolation uint id : TEXCOORD0;
};

// Screen rectangle covering a box given in the frame (X, Y, Z) around o.
RectOut ScreenRect(uint vid, uint iid, float3 o, float3 X, float3 Y, float3 Z, float3 bmin, float3 bmax)
{
    float2 lo = float2(1e9, 1e9), hi = float2(-1e9, -1e9);
    bool close = false;
    [unroll] for (uint k = 0; k < 8; ++k)
    {
        float3 c = float3((k & 1) ? bmax.x : bmin.x, (k & 2) ? bmax.y : bmin.y, (k & 4) ? bmax.z : bmin.z);
        float4 p = mul(float4(o + X * c.x + Y * c.y + Z * c.z, 1.0), g_viewProj);
        close = close || p.w < 2.0 * g_near;
        float2 n = p.xy / max(p.w, 1e-4);
        lo = min(lo, n);
        hi = max(hi, n);
    }
    if (close)
    {
        lo = float2(-1.0, -1.0);
        hi = float2(1.0, 1.0);
    }
    lo = clamp(lo, -1.0, 1.0);
    hi = clamp(hi, -1.0, 1.0);
    float2 c = Corner(vid);
    RectOut r;
    r.svPos = float4(c.x < 0.0 ? lo.x : hi.x, c.y < 0.0 ? lo.y : hi.y, 0.5, 1.0);
    r.id = iid;
    return r;
}

float Hash31(float3 p)
{
    p = frac(p * 0.1031);
    p += dot(p, p.zyx + 31.32);
    return frac((p.x + p.y) * p.z);
}

float Noise3(float3 p)
{
    float3 i = floor(p), f = frac(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = lerp(Hash31(i), Hash31(i + float3(1, 0, 0)), f.x);
    float b = lerp(Hash31(i + float3(0, 1, 0)), Hash31(i + float3(1, 1, 0)), f.x);
    float c = lerp(Hash31(i + float3(0, 0, 1)), Hash31(i + float3(1, 0, 1)), f.x);
    float d = lerp(Hash31(i + float3(0, 1, 1)), Hash31(i + float3(1, 1, 1)), f.x);
    return lerp(lerp(a, b, f.y), lerp(c, d, f.y), f.z);
}

float Fbm3(float3 p)
{
    return 0.62 * Noise3(p) + 0.38 * Noise3(p * 2.37 + 17.1);
}

// Colour of the glowing gas by temperature 0..1: red, orange, yellow, white.
float3 FlameRamp(float T)
{
    float3 c = lerp(float3(0.45, 0.02, 0.0), float3(1.0, 0.16, 0.02), saturate(T / 0.25));
    c = lerp(c, float3(1.0, 0.42, 0.07), saturate((T - 0.25) / 0.25));
    c = lerp(c, float3(1.0, 0.72, 0.3), saturate((T - 0.5) / 0.25));
    return lerp(c, float3(1.0, 0.95, 0.86), saturate((T - 0.75) / 0.25));
}

// Emission per metre at p, in the flame frame (x side, y up, z along the jet; metres).
float3 FlameEmission(float3 p, Flame f)
{
    float L = f.length, R0 = f.radius;
    float s = p.z / L;
    if (s < 0.0 || s > 1.2) return 0.0;
    float amp = 0.12 + 0.88 * saturate(s);
    // Cheap reject before any noise: beyond the envelope plus the largest swirl and edge
    // displacement nothing glows.
    float envelope = R0 * (1.0 + 1.0 * s) * sqrt(saturate(1.0 - s * s));
    if (length(p.xy) > max(envelope * (1.0 + 0.55 * amp), R0) + 0.78 * R0 * amp) return 0.0;
    // Eddies carried downstream, stretched along the jet, stronger towards the tip.
    float flow = g_time * (7.0 + 16.0 * f.throttle);
    float3 q = float3(p.xy / R0, (p.z - flow) / (2.2 * R0)) + f.seed;
    float2 swirl = float2(Noise3(q * 0.9), Noise3(q * 0.9 + 31.7)) - 0.5;
    float2 xy = p.xy + swirl * R0 * 1.1 * amp;
    float r = length(xy);
    // Envelope: widens a little behind the nozzle, then closes to the tip.
    float Rs = envelope;
    float detail = Fbm3(float3(xy / R0 * 1.6, (p.z - 1.3 * flow) / R0 * 0.8) + 2.0 * f.seed);
    float rn = r / max(Rs, 1e-4) + (detail - 0.5) * 1.1 * amp;
    float body = saturate(1.0 - rn);
    body = body * body * (3.0 - 2.0 * body);
    // Temperature: hot on the axis and at the nozzle, cooling downstream and outwards.
    float T = body * pow(saturate(1.0 - 0.85 * s), 0.8);
    float3 hot = FlameRamp(T) * (T * sqrt(T)) * 6.0;
    // Potential core: a short white-blue cone at the nozzle (longer with more thrust).
    float coreLen = 0.16 + 0.16 * f.throttle;
    float coreR = R0 * 0.85 * saturate(1.0 - s / coreLen);
    float core = sqrt(saturate(1.0 - r / max(coreR, 1e-4))) * (coreR > 0.0 ? 1.0 : 0.0);
    // Shock diamonds: bright knots along the core every ~1.2 nozzle diameters, at full thrust.
    float knot = pow(0.5 + 0.5 * cos(6.2832 * p.z / (2.4 * R0)), 6.0);
    float knots = knot * saturate(1.0 - r / (0.6 * R0)) * exp(-2.5 * s) * smoothstep(0.5, 0.95, f.throttle);
    // Exit plane: the exhaust leaves the whole nozzle white-hot (what one sees looking into it).
    float exitGlow = sqrt(saturate(1.0 - r / R0)) * exp(-max(p.z, 0.0) / (0.5 * R0)) * (0.35 + 0.65 * f.throttle);
    float3 blue = float3(0.5, 0.68, 1.0) * core * 5.0 + float3(0.8, 0.88, 1.0) * knots * 14.0 +
                  float3(0.85, 0.9, 1.0) * exitGlow * 24.0;
    return (hot + blue) * (f.intensity * 0.32 / R0); // same look for any nozzle size
}

void FlameFrame(Flame f, out float3 X, out float3 Y, out float3 Z)
{
    Z = f.axis;
    X = f.side;
    Y = cross(Z, X);
}

RectOut VSFlame(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    Flame f = g_flames[iid];
    float3 X, Y, Z;
    FlameFrame(f, X, Y, Z);
    float R = 2.35 * f.radius; // largest envelope + swirl (see FlameEmission)
    return ScreenRect(vid, iid, f.origin, X, Y, Z, float3(-R, -R, -0.1 * f.radius), float3(R, R, 1.2 * f.length));
}

float4 PSFlame(RectOut i) : SV_Target0
{
    Flame f = g_flames[i.id];
    float3 X, Y, Z;
    FlameFrame(f, X, Y, Z);
    float3 ray = PixelRay(i.svPos.xy);
    float3 rd = normalize(ray);
    float3 o = g_cameraPos - f.origin;
    float3 lo = float3(dot(o, X), dot(o, Y), dot(o, Z));
    float3 ld = float3(dot(rd, X), dot(rd, Y), dot(rd, Z));
    float R = 2.35 * f.radius;
    float3 bmin = float3(-R, -R, -0.1 * f.radius), bmax = float3(R, R, 1.2 * f.length);
    float3 inv = 1.0 / float3(abs(ld.x) > 1e-6 ? ld.x : 1e-6, abs(ld.y) > 1e-6 ? ld.y : 1e-6,
                              abs(ld.z) > 1e-6 ? ld.z : 1e-6);
    float3 t0 = (bmin - lo) * inv, t1 = (bmax - lo) * inv;
    float3 tn = min(t0, t1), tf = max(t0, t1);
    float tmin = max(max(tn.x, tn.y), max(tn.z, 0.0));
    float tmax = min(min(tf.x, tf.y), tf.z);
    // Soft against the scene: the ray ends at the visible surface.
    float tScene = LinearSceneDepth(i.svPos.xy) * length(ray);
    tmax = min(tmax, tScene);
    if (tmax <= tmin) discard;
    // Steps of about a fifth of the nozzle radius (short chords across, more along the jet).
    int steps = clamp(int(ceil((tmax - tmin) / (0.27 * f.radius))), 10, 36);
    float dt = (tmax - tmin) / steps;
    // Per-pixel dither of the start (interleaved gradient noise) hides the step pattern.
    float jitter = frac(52.9829189 * frac(dot(i.svPos.xy, float2(0.06711056, 0.00583715))));
    float3 acc = 0.0;
    [loop] for (int k = 0; k < steps; ++k)
    {
        float3 p = lo + ld * (tmin + (k + jitter) * dt);
        acc += FlameEmission(p, f);
    }
    acc *= dt;
    float3 c = 1.0 - exp(-acc); // soft tonemap: the hottest gas saturates to white
    if (max(c.r, max(c.g, c.b)) < 1.0 / 512.0) discard;
    return float4(c, 0.0);
}

// Warm light of the flame on the road and the cars around it: dst * (1 + light).
RectOut VSFlameLight(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    Flame f = g_flames[iid];
    float3 c = f.origin + f.axis * (0.3 * f.length);
    float R = f.lightRadius;
    return ScreenRect(vid, iid, c, float3(1, 0, 0), float3(0, 1, 0), float3(0, 0, 1), -R, R);
}

float3 SurfacePos(int2 t)
{
    t = clamp(t, int2(0, 0), int2(g_renderSize) - 1);
    float z = LinearDepth(g_depth.Load(int3(t, 0)));
    float2 px = (float2(t) + 0.5) * g_displaySize / g_renderSize;
    return g_cameraPos + PixelRay(px) * z;
}

float4 PSFlameLight(RectOut i) : SV_Target0
{
    Flame f = g_flames[i.id];
    int2 t = int2(i.svPos.xy * g_renderSize / g_displaySize);
    if (g_depth.Load(int3(t, 0)) <= 0.0) discard; // sky
    float3 P = SurfacePos(t);
    float3 lp = f.origin + f.axis * (0.3 * f.length);
    float3 L = lp - P;
    float dist = length(L);
    if (dist > f.lightRadius) discard;
    L /= max(dist, 1e-4);
    // Surface normal from the neighbouring depth texels (the smaller step on each axis).
    float3 dx1 = SurfacePos(t + int2(1, 0)) - P, dx0 = P - SurfacePos(t - int2(1, 0));
    float3 dy1 = SurfacePos(t + int2(0, 1)) - P, dy0 = P - SurfacePos(t - int2(0, 1));
    float3 dx = dot(dx1, dx1) < dot(dx0, dx0) ? dx1 : dx0;
    float3 dy = dot(dy1, dy1) < dot(dy0, dy0) ? dy1 : dy0;
    float3 N = normalize(cross(dy, dx));
    if (dot(N, g_cameraPos - P) < 0.0) N = -N;
    float ndl = dot(N, L);
    float wrap = saturate(ndl) * 0.85 + 0.15 * saturate(ndl + 0.5);
    float fall = saturate(1.0 - (dist * dist) / (f.lightRadius * f.lightRadius));
    float atten = fall * fall / (1.0 + dist * dist / 0.8);
    // Under and in front of the car its body shades the light.
    float open = smoothstep(-1.4, 0.2, dot(P - f.origin, f.axis));
    float3 E = f.lightColor * (1.6 * atten * wrap * open);
    if (max(E.r, max(E.g, E.b)) < 1.0 / 256.0) discard;
    return float4(min(E, 2.0), 1.0);
}

// Heat haze: the colour behind the hot exhaust, shifted by flowing noise.
RectOut VSHaze(uint vid : SV_VertexID, uint iid : SV_InstanceID)
{
    Flame f = g_flames[iid];
    float3 X, Y, Z;
    FlameFrame(f, X, Y, Z);
    float R = f.radius * 6.0;
    return ScreenRect(vid, iid, f.origin, X, Y, Z, float3(-R, -R, 0.0), float3(R, R, 1.9 * f.length));
}

float4 PSHaze(RectOut i) : SV_Target0
{
    Flame f = g_flames[i.id];
    float3 ray = PixelRay(i.svPos.xy);
    float3 rd = normalize(ray);
    // Closest approach of the view ray to the jet axis.
    float3 w0 = g_cameraPos - f.origin;
    float b = dot(rd, f.axis), d = dot(rd, w0), e = dot(f.axis, w0);
    float den = max(1.0 - b * b, 1e-4);
    float sAx = clamp((e - b * d) / den, 0.0, 1.9 * f.length);
    float3 onAxis = f.origin + f.axis * sAx;
    float tRay = dot(onAxis - g_cameraPos, rd);
    if (tRay <= 0.0) discard;
    float3 closest = g_cameraPos + rd * tRay;
    float dist = length(closest - onAxis);
    float sN = sAx / f.length;
    float width = f.radius * (1.3 + 2.4 * sN);
    float h = exp(-dist * dist / (width * width)) * smoothstep(0.05, 0.35, sN) * (1.0 - smoothstep(1.1, 1.9, sN)) * f.haze;
    float tScene = LinearSceneDepth(i.svPos.xy) * length(ray);
    h *= saturate((tScene - tRay) / 0.5); // only what lies behind the hot gas is bent
    if (h < 0.02) discard;
    float flow = g_time * (5.0 + 8.0 * f.throttle);
    float3 q = (closest - f.axis * flow) * (0.55 / f.radius) + f.seed;
    float2 n = float2(Noise3(q), Noise3(q + 13.1)) - 0.5;
    float px = 7.0 * h * (g_displaySize.y / 1080.0) * clamp(6.0 / tRay, 0.3, 1.5);
    float2 uv = (i.svPos.xy + n * 2.0 * px) / g_displaySize;
    float3 c = g_color.SampleLevel(g_linear, uv, 0).rgb;
    return float4(saturate(c), saturate(h * 4.0));
}
