// Overlay drawn after upscaling, at display resolution: smoke particles (soft against the
// scene depth, which is at render resolution) and the HUD.

cbuffer OverlayCB : register(b0)
{
    row_major float4x4 g_viewProj; // current frame, no jitter
    float2 g_displaySize;
    float  g_near;
    float  g_far;
    float3 g_fogColor;
    float  g_fogDensity;
    float3 g_cameraPos;
    float  g_pad;
};

Texture2D<float>  g_depth : register(t0); // reversed-Z scene depth
Texture2D<float4> g_unused : register(t1); // atlas (same descriptor table)
Texture2D<float4> g_font : register(t2);
SamplerState g_linear : register(s0);

struct VSIn
{
    float3 pos   : POSITION;
    float2 uv    : TEXCOORD0;
    float4 color : COLOR0;
};

struct VSOut
{
    float4 svPos : SV_Position;
    float2 uv    : TEXCOORD0;
    float4 color : COLOR0;
    float  viewZ : TEXCOORD1;
    float3 world : TEXCOORD2;
};

VSOut VSParticle(VSIn i)
{
    VSOut o;
    o.svPos = mul(float4(i.pos, 1.0), g_viewProj);
    o.viewZ = o.svPos.w;
    o.uv = i.uv;
    o.color = i.color;
    o.world = i.pos;
    return o;
}

float4 PSParticle(VSOut i) : SV_Target0
{
    float r2 = dot(i.uv, i.uv);
    if (r2 > 1.0) discard;
    // Soft puff with a little structure.
    float puff = (1.0 - r2);
    puff *= puff;
    float2 cell = floor(i.uv * 3.0 + 3.0);
    float n = frac(sin(dot(cell, float2(12.9898, 78.233))) * 43758.5453);
    puff *= 0.8 + 0.2 * n;

    // Fade where the puff meets geometry (soft particles).
    float d = g_depth.SampleLevel(g_linear, i.svPos.xy / g_displaySize, 0);
    float sceneZ = d > 0.0 ? g_near * g_far / (g_near + d * (g_far - g_near)) : g_far;
    float soft = saturate((sceneZ - i.viewZ) / 0.8);

    float dist = length(i.world - g_cameraPos);
    float3 c = lerp(i.color.rgb, g_fogColor, saturate(1.0 - exp(-dist * g_fogDensity)));
    return float4(c, i.color.a * puff * soft);
}

VSOut VSHud(VSIn i)
{
    VSOut o;
    o.svPos = float4(i.pos.x / g_displaySize.x * 2.0 - 1.0, 1.0 - i.pos.y / g_displaySize.y * 2.0, 0.0, 1.0);
    o.uv = i.uv;
    o.color = i.color;
    o.viewZ = i.pos.z; // HUD effect, see PSHud
    o.world = 0.0;
    return o;
}

// HUD texture: GDI glyphs (white, alpha = coverage) and the original HUD art (RGBA), so the
// texel colour is tinted by the vertex colour. Effect (vertex z, radius in texels):
//   0    plain
//   > 0  bevel: the coverage gradient lights the rims from the top left (slight relief)
//   < 0  soft drop shadow: blurred coverage in the vertex colour
//   >= 1000  palette ramp (the original S1 fonts, src/FrontEndPack.h): the texel's grey is a shade
//        0..1 of a 16-entry palette ramp stored in the same texture; the vertex colour holds the u of
//        the ramp's first entry, the v of the palette's row, the u per entry and the alpha.
//   >= 2000  modern menu text, plus the filter radius in source texels (src/MenuView.cpp).
float4 PSHud(VSOut i) : SV_Target0
{
    float4 t = g_font.SampleLevel(g_linear, i.uv, 0);
    float fx = i.viewZ;
    if (fx == 0.0) return t * i.color;
    if (fx >= 2000.0)
    {
        // A, R, G and B store coverage over widths of 1, 3, 5 and 7 texels.
        // Interpolate the two nearest widths for the current text size.
        float4 weights = saturate(1.0 - abs((fx - 2000.0) - float4(0, 1, 2, 3)));
        return float4(i.color.rgb, dot(t.argb, weights) * i.color.a);
    }
    if (fx >= 1000.0)
    {
        const float shade = saturate(t.r) * 15.0;
        const float3 rgb = g_font.SampleLevel(g_linear, float2(i.color.r + shade * i.color.b, i.color.g), 0).rgb;
        return float4(rgb, t.a * i.color.a);
    }

    float2 dims;
    g_font.GetDimensions(dims.x, dims.y);
    float2 r = abs(fx) / dims;
    if (fx < 0.0)
    {
        float a = 0.2 * t.a;
        [unroll] for (int k = 0; k < 8; ++k)
        {
            float s, c;
            sincos(k * 0.785398, s, c);
            a += 0.1 * g_font.SampleLevel(g_linear, i.uv + float2(c, s) * r, 0).a;
        }
        return float4(i.color.rgb, a * i.color.a);
    }

    float aL = g_font.SampleLevel(g_linear, i.uv - float2(r.x, 0.0), 0).a;
    float aR = g_font.SampleLevel(g_linear, i.uv + float2(r.x, 0.0), 0).a;
    float aU = g_font.SampleLevel(g_linear, i.uv - float2(0.0, r.y), 0).a;
    float aD = g_font.SampleLevel(g_linear, i.uv + float2(0.0, r.y), 0).a;
    // Gradient towards the inside; the outward normal is its opposite. Light from the top left.
    float lit = dot(float2(aR - aL, aD - aU), float2(0.7071, 0.7071));
    float3 c = t.rgb * i.color.rgb;
    c = lit > 0.0 ? lerp(c, 1.0, saturate(lit * 0.65)) : c * (1.0 + 0.65 * max(lit, -1.0));
    return float4(c, t.a * i.color.a);
}

// ---- Lighting / weather (src/WeatherFx.cpp) -------------------------------------------------

float SceneViewZ(float2 uv)
{
    float d = g_depth.SampleLevel(g_linear, uv, 0);
    return d > 0.0 ? g_near * g_far / (g_near + d * (g_far - g_near)) : g_far;
}

// Rain streak: uv.x across (-1..1), uv.y along the streak (-1..1). Soft against the scene.
float4 PSRain(VSOut i) : SV_Target0
{
    float across = 1.0 - i.uv.x * i.uv.x;
    float along = 1.0 - smoothstep(0.35, 1.0, abs(i.uv.y));
    float soft = saturate((SceneViewZ(i.svPos.xy / g_displaySize) - i.viewZ) / 0.3);
    float dist = length(i.world - g_cameraPos);
    float3 c = lerp(i.color.rgb, g_fogColor, saturate(1.0 - exp(-dist * g_fogDensity)));
    return float4(c, i.color.a * across * along * soft);
}

// Lamp glow: a camera-facing sprite around the lamp centre (all four vertices carry it);
// color.rgb = intensity, color.a = world radius. Occluded by the scene depth at the centre.
struct GlowOut
{
    float4 svPos : SV_Position;
    float2 corner : TEXCOORD0;
    float3 color : COLOR0;
    nointerpolation float3 centre : TEXCOORD1; // screen uv of the lamp, its view depth
};

GlowOut VSGlow(VSIn i)
{
    GlowOut o;
    float4 c = mul(float4(i.pos, 1.0), g_viewProj);
    // Projection scale: the first two columns of viewProj are camera right / up times it.
    float2 proj = float2(length(float3(g_viewProj._11, g_viewProj._21, g_viewProj._31)),
                         length(float3(g_viewProj._12, g_viewProj._22, g_viewProj._32)));
    // Distant lamps keep a few pixels of glow, with less energy per pixel.
    float r = max(i.color.a, c.w * 0.004);
    float energy = lerp(1.0, (i.color.a * i.color.a) / (r * r), 0.6);
    float dist = length(i.pos - g_cameraPos);
    o.svPos = c;
    o.svPos.xy += i.uv * r * proj;
    o.corner = i.uv;
    o.color = i.color.rgb * energy * exp(-dist * g_fogDensity);
    o.centre = float3((c.xy / c.w) * float2(0.5, -0.5) + 0.5, c.w);
    if (c.w < 0.3) o.svPos = float4(2.0, 2.0, 0.5, 1.0); // behind the camera: off screen
    return o;
}

float4 PSGlow(GlowOut i) : SV_Target0
{
    float r2 = dot(i.corner, i.corner);
    if (r2 > 1.0 || any(i.centre.xy < 0.0) || any(i.centre.xy > 1.0)) discard;
    // Visible fraction of the lamp: depth taps around its centre (0.3 m of tolerance: the
    // lamp sits on the body surface).
    float2 px = 1.5 / g_displaySize;
    float vis = 0.0;
    vis += SceneViewZ(i.centre.xy) > i.centre.z - 0.3 ? 0.2 : 0.0;
    vis += SceneViewZ(i.centre.xy + float2(px.x, 0.0)) > i.centre.z - 0.3 ? 0.2 : 0.0;
    vis += SceneViewZ(i.centre.xy - float2(px.x, 0.0)) > i.centre.z - 0.3 ? 0.2 : 0.0;
    vis += SceneViewZ(i.centre.xy + float2(0.0, px.y)) > i.centre.z - 0.3 ? 0.2 : 0.0;
    vis += SceneViewZ(i.centre.xy - float2(0.0, px.y)) > i.centre.z - 0.3 ? 0.2 : 0.0;
    if (vis <= 0.0) discard;
    // Hot core plus a soft halo.
    float edge = 1.0 - r2;
    float glow = exp(-r2 * 28.0) * 1.3 + exp(-r2 * 5.0) * 0.35 + edge * edge * 0.06;
    return float4(i.color * glow * vis, 0.0);
}
