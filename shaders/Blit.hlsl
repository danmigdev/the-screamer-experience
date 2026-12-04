// Final pass to the swap chain: shows the upscaled (or native) color, or a debug view. With
// post-processing on (PostFx.hlsl) the colour view goes through PSFinal there instead.

#include "Display.hlsli"

Texture2D<float4> g_textures[4] : register(t0); // 0 scene color, 1 DLSS output, 2 motion, 3 depth
SamplerState g_linear : register(s0);

cbuffer BlitCB : register(b0)
{
    uint  g_colorSource; // 0 = scene color, 1 = DLSS output
    uint  g_view;        // 0 = color, 1 = motion vectors, 2 = depth
    float g_motionScale; // visual gain for motion vectors
    float g_nearZ;
    float g_farZ;
    float3 g_pad;
};

struct VSOut
{
    float4 svPos : SV_Position;
    float2 uv    : TEXCOORD0;
};

VSOut VSMain(uint id : SV_VertexID)
{
    float2 t = float2((id << 1) & 2, id & 2);
    VSOut o;
    o.uv = t;
    o.svPos = float4(t * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
    return o;
}

float4 PSMain(VSOut i) : SV_Target0
{
    if (g_view == 1)
    {
        float2 mv = g_textures[2].SampleLevel(g_linear, i.uv, 0).rg;
        return float4(saturate(0.5 + mv * g_motionScale), 0.5, 1.0);
    }
    if (g_view == 2)
    {
        float d = g_textures[3].SampleLevel(g_linear, i.uv, 0).r;
        // Reversed-Z perspective: view depth ~ near / d. Show it on a log scale.
        float z = d > 0.0 ? g_nearZ / d : g_farZ;
        float v = saturate(log2(max(z, g_nearZ) / g_nearZ) / log2(g_farZ / g_nearZ));
        return float4(v.xxx, 1.0);
    }
    if (g_view == 3)
    {
        // Test actual raster coverage, not paint or glass reflecting the diagnostic sky.
        uint width, height;
        g_textures[3].GetDimensions(width, height);
        uint2 p = min(uint2(i.uv * float2(width, height)), uint2(width - 1, height - 1));
        float d = g_textures[3].Load(int3(p, 0)).r;
        return d > 0.0 ? float4(0.2, 0.2, 0.2, 1.0) : float4(1.0, 0.0, 1.0, 1.0);
    }
    float3 c = g_textures[g_colorSource].SampleLevel(g_linear, i.uv, 0).rgb;
    // Dusk, night, clouds, fog (g_pad.x, 0 by clear day): +-half a level of noise, so the dark
    // fog and sky gradients do not band in the 8-bit image; varied per frame (g_pad.y).
    if (g_pad.x > 0.0)
    {
        const float2 p = i.svPos.xy + float2(5.588, 3.177) * g_pad.y;
        const float n = frac(52.9829189 * frac(dot(p, float2(0.06711056, 0.00583715))));
        c += (n - 0.5) * (g_pad.x / 255.0);
    }
    return float4(DisplayTransform(c), 1.0);
}
