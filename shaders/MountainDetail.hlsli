// Break the rock into opposing faces. Sunlight reveals the narrow ridges
// that divide the drainage lines on each slope.
float3 RockRelief(float2 p, float lean, float sunSide, float alpine)
{
    const float sweep = DaylightTurbulence(p * 0.051 + 13.6) - 0.5;
    const float spur = DaylightTurbulence(p * float2(0.119, 0.075) + 2.7) - 0.5;
    const float broken = DaylightTurbulence(p * float2(0.76, 0.81) + 0.7) - 0.5;
    const float2 shift = float2(0.34 * sunSide, -0.212);
    const float2 q = p + float2(5.1 * sweep + 2.4 * spur + 0.29 * lean, 1.6 * sweep + 0.92 * spur);
    float2 a = float2(q.x + q.y * 0.355, q.y - q.x * 0.355) * float2(0.206, 0.107);
    float diffuse = 0.0;
    float ridge = 0.0;
    float fissure = 0.0;
    float amplitude = 0.34;
    [loop] for (int j = 0; j < 5; ++j)
    {
        const float h = DaylightTurbulence(a) - 0.50;
        const float sun = DaylightTurbulence(a + shift) - 0.50;
        const float v = abs(h);
        const float n = abs(sun);
        const float grad = clamp((n - v) / (0.087 + v + n), -0.61, 0.61);
        diffuse += amplitude * grad;
        fissure += amplitude * (smoothstep(0.19, 0.39, v) - 0.23);
        ridge += amplitude * (0.18 - v);
        a = float2(1.94 * a.x + 0.75 * a.y, -0.72 * a.x + 1.94 * a.y)
          + float2(14.1, 21.2) + float2(0.59, -0.35) * h;
        amplitude *= 0.84;
    }
    const float clay = DaylightTurbulence(float2(q.x * 0.21, 1.03 * q.y + 0.05 * p.x) + 0.32 * broken);
    const float grit = DaylightTurbulence(float2(p.x * 2.1, 4.7 * p.y) - 0.64 * broken);
    const float bed = smoothstep(0.30, 0.52, clay) - 0.63;
    const float band = 0.22 * (clay - 0.5) + 0.085 * bed + 0.13 * (grit - 0.5);
    const float planes = diffuse - 0.22 * fissure + 0.61 * ridge;
    return float3(planes + lerp(0.71, 0.18, alpine) * band + 0.105 * (grit - 0.5),
                  0.047 * bed + 0.063 * (grit - 0.5) - 0.78 * ridge + 0.30 * spur + 0.11 * broken,
                  0.80 * sweep + 0.67 * spur + 0.21 * broken);
}

float MountainSample(float2 uv, float2 offset, float centre)
{
    const float4 tap = g_skyHd.SampleLevel(g_wrap, uv + offset, 0);
    // Keep blue sky and foliage out of the relief along the crest and foot.
    return lerp(centre, Lum3(tap.rgb), tap.a);
}

float3 MountainDetail(float3 sky, float4 source, float3 dir, float2 uv, float row)
{
    const float coverage = source.a * smoothstep(0.12, 0.25, Lum3(g_fogBase))
                         * smoothstep(0.02, 0.28, g_sunTrue.y) * saturate(1.0 - g_skyFog);
    [branch] if (coverage <= 0.0) return sky;
    const float l = Lum3(source.rgb);
    const float2 delta = float2(0.0022, 0.0058);
    const float a = MountainSample(uv, float2(-delta.x, 0.0), l);
    const float b = MountainSample(uv, float2( delta.x, 0.0), l);
    const float c = MountainSample(uv, float2(0.0, -delta.y), l);
    const float d = MountainSample(uv, float2(0.0,  delta.y), l);
    const float2 slope = float2(b - a, d - c);
    const float lean = -2.0 * slope.x * slope.y / (0.012 + dot(slope, slope));
    const float side = dot(g_sunTrue.xz, float2(dir.z, -dir.x));
    // Match the angular scale of the panorama in both directions. Blend
    // two overlapping copies over the last part of the wrap.
    const float2 p = float2(512.0 * uv.x, 0.42 * row);
    const float alpine = smoothstep(0.012, 0.16, source.b - source.r);
    float3 rock = RockRelief(p, lean, side, alpine);
    [branch] if (uv.x > 0.90)
        rock = lerp(rock, RockRelief(p - float2(512.0, 0.0), lean, side, alpine), smoothstep(0.90, 1.0, uv.x));
    const float shape = clamp(l - 0.25 * (a + b + c + d), -0.12, 0.12);
    const float contrast = 1.0 - 0.55 * saturate(g_miscLook.y);
    const float light = clamp(rock.x * contrast + 0.49 * shape, -0.57, 0.65);
    const float3 sand = lerp(source.rgb, float3(0.38, 0.24, 0.18), 0.22);
    const float3 granite = float3(0.059, 0.118, 0.194) + float3(0.62, 0.59, 0.46) * l;
    const float3 hue = lerp(sand, granite, alpine);
    // A soft atmospheric floor in the shadows and warmer rock in direct sun.
    const float direct = smoothstep(0.02, 0.46, light);
    const float3 stone = hue * (1.0 + 1.02 * light + 0.48 * rock.z)
                       + float3(0.142, 0.114, 0.097) * direct + 0.30 * shape;
    const float deposit = l + 0.42 * shape + rock.y - 0.131 * rock.z - 0.065 * light;
    const float snow = alpine * smoothstep(0.342, 0.456, deposit);
    const float3 ice = lerp(float3(0.48, 0.65, 0.79), float3(1.0, 0.996, 0.981),
                            saturate(0.31 + 0.72 * l + 1.29 * light + 0.42 * rock.y));
    const float3 detail = lerp(stone, ice, snow);
    const float3 aerial = lerp(float3(0.58, 0.54, 0.55), float3(0.41, 0.57, 0.76), alpine);
    const float lowSlope = 1.0 - smoothstep(0.003, 0.115, dir.y);
    return lerp(sky, saturate(lerp(detail, aerial, 0.071 + 0.33 * lowSlope)), coverage);
}
