// A uniform synthetic dome lets DXC evaluate the production function at
// compile time. Non-zero output identifies the failing contract.
static const int g_wrap = 0;
static const float3 g_skyTop = float3(0.17, 0.28, 0.74);
static const float2 g_miscLook = float2(0, 0);
static const float g_skyModel = 0;
static float3 g_sunTrue = float3(0, 0.6, 0.8);
static float3 g_fogBase = float3(0.72, 0.74, 0.85);
static float g_skyFog = 0;
static const float3 base = float3(0.14, 0.24, 0.75);

struct UniformDome
{
    float4 SampleLevel(int samplerIndex, float2 uv, int level) { return float4(base, 1); }
};
static const UniformDome g_skyHd = (UniformDome)0;
float Lum3(float3 c) { return dot(c, float3(0.3, 0.59, 0.11)); }
float SkyMask(float3 d) { return d.x < 0 ? 0 : 1; }
float Hash21(float2 p) { return 0.5; }

#include "../shaders/DaylightSky.hlsli"

float main() : SV_Target
{
    const float3 up = float3(0, 1, 0);
    const float2 uv = float2(0.5, 0.25);
    const float3 lit = DaylightSky(base, up, uv, -100);
    if (!all(lit >= 0) || !all(lit <= 1) || all(lit == base) || lit.b <= lit.r) return 1;
    if (any(DaylightSky(base, float3(-0.8, 0.6, 0), uv, 12) != base)) return 2;
    const float3 ridge = float3(0.09, 0.24, 0.32);
    if (any(DaylightSky(ridge, normalize(float3(0, 0.1, 1)), uv, 195) != ridge)) return 3;
    g_skyFog = 1;
    if (any(DaylightSky(base, up, uv, -100) != base)) return 4;
    g_skyFog = 0;
    g_fogBase = float3(0.03, 0.04, 0.08);
    if (any(DaylightSky(base, up, uv, -100) != base)) return 5;
    g_fogBase = float3(0.7, 0.8, 0.9);
    g_sunTrue = float3(0, -0.6, 0.8);
    if (any(DaylightSky(base, up, uv, -100) != base)) return 6;
    return 0;
}
