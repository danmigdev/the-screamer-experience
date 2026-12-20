// Daylight for the extended panorama. Keep all samples in direction space so
// the atmosphere, cloud relief and grain agree in the sky and in reflections.
float3 DaylightAir(float height, float sunCosine, float haze)
{
    // One optical path through a thin atmosphere. The curvature term limits
    // the grazing path and the RGB extinction approximates inverse wavelength
    // to the fourth power. Integrate in linear light before the display curve.
    const float mass = rsqrt(height * height + 0.0016);
    const float3 scattered = 1.0 - exp(-mass * float3(0.053, 0.133, 0.295));
    const float molecular = 0.75 * (1.0 + sunCosine * sunCosine);
    const float3 diffuse = scattered * float3(0.78, 1.16, 1.70) * (0.56 + 0.36 * molecular);

    // Henyey-Greenstein forward scattering, with a broader shoulder in haze.
    const float g = lerp(0.76, 0.52, haze);
    const float inv = rsqrt(1.0 + g * g - 2.0 * g * sunCosine);
    const float phase = (1.0 - g * g) * inv * inv * inv;
    const float aerosol = 1.0 - exp(-mass * (0.052 + 0.12 * haze));
    const float3 light = diffuse + aerosol * (0.085 * phase + 0.08 + 0.36 * haze);
    return sqrt(light / (1.0 + 0.46 * light));
}

float DaylightCloud(float3 rgb, float floorValue)
{
    // Warm channels carry cloud brightness even on intensely blue panoramas.
    // The local generation step already reconstructed the fine cloud texture.
    const float signal = dot(rgb.rg, float2(0.68, 0.32));
    return saturate((signal - floorValue + 0.04) / (0.90 - floorValue));
}

// Four corners of one smooth density field. Integer coordinates keep
// neighbouring cells consistent at negative positions and through yaw wrap.
float DaylightTurbulence(float2 p)
{
    const uint2 cell = asuint(int2(floor(p)));
    const uint2 step = uint2(0x9E3779B1u, 0x85EBCA77u);
    const uint start = cell.x * step.x + cell.y * step.y;
    uint4 h = start + uint4(0u, step.x, step.y, step.x + step.y);
    h ^= h >> 16;
    h *= 0x7FEB352Du;
    h ^= h >> 15;
    const float4 v = float4(h >> 8) * (1.0 / 16777216.0);
    const float2 f = frac(p);
    const float2 t = f * f * (3.0 - 2.0 * f);
    return lerp(lerp(v.x, v.y, t.x), lerp(v.z, v.w, t.x), t.y);
}

// A low-frequency fold drives the lobes of the cloud. The finer layers
// distort one another, so a lit edge breaks up into smaller, related
// lobes instead of a uniform fringe of high-frequency noise.
float DaylightBillow(float2 p)
{
    const float2x2 turn = float2x2(1.67, -1.32, 1.32, 1.67);
    const float2 shift = float2(17.1, 12.7);
    const float a = DaylightTurbulence(p);
    p = mul(turn, p) + shift + float2(0.16, -0.27) * a;
    const float b = DaylightTurbulence(p);
    p = mul(turn, p) + shift + float2(-0.21, 0.26) * b;
    const float c = DaylightTurbulence(p);
    p = mul(turn, p) + shift + 0.23 * c;
    const float d = DaylightTurbulence(p);
    const float e = DaylightTurbulence(mul(turn, p) + shift + 0.18 * d);
    return 0.43 * a + 0.26 * b + 0.16 * c + 0.095 * d + 0.055 * e - 0.5;
}

// The original bright patches are a coverage map. Project a layer
// onto the dome, then estimate how much of a slanting path towards
// the sun remains inside the cloud. Use the same coordinates on both
// sides of the panorama seam and on the polar cap.
float3 DaylightClouds(float3 air, float3 dir, float2 uv, float row, float cloud,
                      float floorValue, float mu, float haze)
{
    const float relief = smoothstep(-50.0, 0.0, row);
    const float contrast = smoothstep(0.26, 0.79, g_skyTop.b - g_skyTop.r);
    const float detail = (0.32 + 0.68 * contrast) * smoothstep(0.045, 0.21, dir.y);
    const float2 p = dir.xz * (20.0 / (0.72 + dir.y));
    const float2 drift = float2(DaylightTurbulence(p * 0.69),
                                DaylightTurbulence(p * 0.69 + 7.3)) - 0.5;
    const float2 warped = uv + drift * float2(0.007, 0.023) * relief * detail;
    const float guide = DaylightCloud(g_skyHd.SampleLevel(g_wrap, warped, 0).rgb, floorValue);
    // Resolve narrow gaps in the painted bands as part of the same
    // bank. The field widens only above the terrain and away from the cap.
    const float2 extent = float2(0.0048, 0.015) * detail * relief;
    const float2 rise = float2(extent.x * 0.26, extent.y);
    const float2 run = float2(extent.x, -extent.y * 0.26);
    const float surround =
        DaylightCloud(g_skyHd.SampleLevel(g_wrap, warped + rise, 0).rgb, floorValue)
      + DaylightCloud(g_skyHd.SampleLevel(g_wrap, warped - rise, 0).rgb, floorValue)
      + DaylightCloud(g_skyHd.SampleLevel(g_wrap, warped + run, 0).rgb, floorValue)
      + DaylightCloud(g_skyHd.SampleLevel(g_wrap, warped - run, 0).rgb, floorValue);
    const float mass = lerp(cloud, 0.32 * guide + 0.17 * surround, relief * detail * 0.89);
    const float support = smoothstep(0.025, 0.28, mass);
    const float edge = DaylightBillow(p + 0.18 * drift);
    const float density = saturate(mass + detail * support * (1.84 * edge + 0.024));
    // Thicker parts are opaque but receive less direct light below
    // the sunlit crest. Thin edges transmit a brighter, warmer rim.
    const float opacity = (1.0 - exp2(-7.5 * density * density)) * smoothstep(0.03, 0.19, dir.y);
    const float2 tangent = float2(dot(g_sunTrue.xz, float2(dir.z, -dir.x)),
                                  -max(g_sunTrue.y - dir.y * mu, 0.0));
    const float2 stepUV = tangent * float2(0.012, 0.040) * relief;
    const float nearCloud = DaylightCloud(g_skyHd.SampleLevel(g_wrap, warped + 0.19 * stepUV, 0).rgb, floorValue);
    const float farCloud = DaylightCloud(g_skyHd.SampleLevel(g_wrap, warped + stepUV, 0).rgb, floorValue);
    const float2 slope = g_sunTrue.xz - dir.xz * ((g_sunTrue.y + 0.72 * mu) / (0.72 + dir.y));
    const float sunEdge = DaylightBillow(p + 0.18 * drift + slope * 0.32);
    const float nearDepth = saturate(lerp(mass, nearCloud, relief) + detail * (1.84 * sunEdge + 0.024));
    const float shadow = lerp(density, 0.56 * nearDepth + 0.44 * farCloud, relief);
    const float light = saturate(0.85 + 0.24 * density - 0.53 * shadow
                                 + 0.88 * detail * (edge - sunEdge) + 0.045 * mu);
    const float direct = smoothstep(0.015, 0.24, dir.y) * (1.0 - 0.76 * haze)
                       * (1.0 - saturate(g_miscLook.y));
    const float exposure = lerp(0.56, light, direct);
    const float3 cloudLight = lerp(float3(0.43, 0.51, 0.64), float3(1.005, 0.999, 0.985), exposure);
    const float rim = direct * pow(saturate(mu), 6.0) * (1.0 - shadow) * 0.21;
    return lerp(air, cloudLight + rim, opacity);
}

float3 DaylightSky(float3 source, float3 dir, float2 uv, float row)
{
    // Mirror the environment's painted-night test even at the noon setting.
    // Twilight, stars, weather and the disc are composited by SkyEnvironment.
    const float day = smoothstep(0.12, 0.25, Lum3(g_fogBase)) * smoothstep(0.02, 0.28, g_sunTrue.y);
    // A blue mountain can pass the CPU's sky-colour test. Near the horizon
    // retain low-blue and cyan-dominant surfaces, including snow in shade.
    const float blue = smoothstep(-0.19, -0.08, source.b - g_skyTop.b);
    const float slope = smoothstep(-0.022, 0.025, source.b - 2.0 * source.g + source.r);
    const float sky = lerp(blue * slope, 1.0, smoothstep(0.14, 0.26, dir.y));
    // A low valley can reveal blue sky below the original sky mask.
    // Probe opposite sides of the panorama at the projected horizon
    // so the edge of a single peak cannot interrupt the blend.
    float gap = 0.0;
    float mask = SkyMask(dir);
    [branch] if (dir.y < 0.30)
    {
        const float horizon = (1.0 + 2.0 * 236.0 / 256.0) / 3.0;
        const float land = g_skyHd.SampleLevel(g_wrap, float2(uv.x, horizon), 0).a
                         + g_skyHd.SampleLevel(g_wrap, float2(uv.x + 0.5, horizon), 0).a;
        const float supported = smoothstep(0.0, 0.4, land);
        mask = lerp(mask, 1.0, supported);
        gap = supported * (1.0 - smoothstep(0.045, 0.115, dir.y));
    }
    const float weight = day * saturate(1.0 - g_skyFog) * mask * sky;
    if (weight <= 0.0) return source;

    const float haze = 1.0 - smoothstep(0.10, 0.48, g_skyTop.b - g_skyTop.r);
    const float mu = clamp(dot(g_sunTrue, dir), -1.0, 1.0);
    float3 air = DaylightAir(dir.y, mu, haze);
    air = lerp(air, Lum3(air).xxx, haze * 0.43) * (1.0 - 0.17 * haze);
    const float separation = 1.0 - mu;
    const float halo = 0.80 / (1.0 + 1200.0 * separation) + 0.27 / (1.0 + 40.0 * separation);
    const float direct = (1.0 - 0.90 * haze) * saturate(1.0 - g_miscLook.y) * (1.0 - g_skyModel);
    air = lerp(air, float3(1.0, 0.993, 0.96), saturate(halo * direct));

    const float floorValue = dot(g_skyTop.rg, float2(0.47, 0.23));
    const float cloud = DaylightCloud(source, floorValue);
    float3 lit = air;
    [branch] if (dir.y > 0.03)
        lit = DaylightClouds(air, dir, uv, row, cloud, floorValue, mu, haze);

    // Retain a little of the original hue and the full painted horizon.
    // The grain is fixed on the sphere and bounded to half an 8-bit step.
    const float grain = (Hash21(floor((dir.xz + dir.y * 0.4) * 4096.0)) - 0.5) / 255.0;
    const float blend = lerp(smoothstep(0.0, 0.065, dir.y), 1.0, gap);
    return lerp(source, saturate(lit + grain), lerp(0.91, 0.995, gap) * weight * blend);
}
