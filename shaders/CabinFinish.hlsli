// Opaque cabin trim. The model already contains baked occlusion, so use the
// light reaching each surface for the sheen, including the instrument fill.
float3 CabinFinish(VSOut i, float3 lit, float3 n)
{
    const bool wheel = g_extra.x == kFinishWheel;
    if (i.cabin <= 0.0 || (!wheel && g_extra.x != kFinishCabin) || i.pattern != 0u ||
        i.refl.y > 0.0 || i.emissive > 0.0)
        return lit;

    // Measure the pixel footprint before masking individual trim colours.
    // Both octaves are fixed to the rest mesh, including during steering.
    const float3 p = i.objPos;
    const float footprint = max(length(ddx(p)), length(ddy(p)));
    const float coarse = 1.0 - smoothstep(0.0016, 0.0040, footprint);
    const float fine = 1.0 - smoothstep(0.00055, 0.0015, footprint);
    const float3 pigment = i.color.rgb;
    const float hi = max(pigment.r, max(pigment.g, pigment.b));
    const float lo = min(pigment.r, min(pigment.g, pigment.b));
    const float chroma = (hi - lo) / max(hi, 0.015);
    // Dial faces and legends use the atlas. Leave coloured pointers, warning
    // buttons and other saturated accents in the flat draw untouched too.
    float coverage = 1.0 - smoothstep(0.48, 0.62, chroma);
    float thread = 0.0;
    if (wheel)
    {
        // The rim and both gloves share a draw. Mask the two grip sectors in
        // the wheel's own plane. The pivot and column come from the sidecar.
        const float3 q = p - g_surface.yzw;
        const float3 up = float3(0.0, g_extra.z, -g_extra.y);
        const float2 xy = float2(q.x, dot(q, up));
        const float radius = length(xy);
        const float2 radial = xy / max(radius, 1e-5);
        const float grip = dot(float2(abs(radial.x), radial.y), float2(0.8660254, 0.5));
        const float rim = smoothstep(0.055, 0.10, radius);
        coverage *= 1.0 - rim * smoothstep(0.82, 0.90, grip);

        // Short stitches along the inside curve of the leather wrap. Follow
        // the surface normal so neither the spokes nor the hub get a stripe.
        const float3 localNormal = mul((float3x3)g_world, n);
        const float inward = -dot(localNormal, float3(radial.x, radial.y * up.yz));
        const float axial = dot(localNormal.yz, g_extra.yz);
        const float angle = atan2(xy.y, radius > 1e-5 ? xy.x : 1.0);
        const float along = 0.5 + 0.5 * cos(144.0 * angle);
        const float stitch = 1.0 - smoothstep(0.025, 0.115, abs(inward - 0.69));
        const float resolve = 1.0 - smoothstep(0.7, 2.4, footprint * 144.0 / max(radius, 1e-5));
        thread = rim * stitch * resolve * smoothstep(0.2, 0.5, axial) * smoothstep(0.18, 0.60, along);
    }

    const float distanceFade = 1.0 - smoothstep(2.0, 5.0, length(g_cameraPos - i.worldPos));
    coverage *= distanceFade;
    if (coverage <= 0.0) return lit;

    // Warm upholstery and the steering rim take a softer grain. Bright,
    // neutral bezels catch a narrower band of light than the moulded dash.
    const float leather = wheel ? 1.0 : smoothstep(0.015, 0.095, pigment.r - pigment.b);
    const float metal = smoothstep(0.23, 0.38, lo) * (1.0 - smoothstep(0.12, 0.30, chroma));
    float grain = 0.0;
    if (coarse > 0.0)
        grain = coarse * (DamageNoise(p * 225.0) - 0.5);
    if (fine > 0.0)
        grain += fine * (DamageNoise(p * 655.0 + 13.0) - 0.5);
    grain *= (1.0 - metal) * lerp(0.33, 0.46, leather);

    // A broad sky reflection, softened on grained surfaces. Attenuate under
    // the roof, at night and in shadow using the existing local illumination.
    const float3 v = normalize(g_cameraPos - i.worldPos);
    const float3 r = reflect(-v, n);
    const float window = smoothstep(-0.15, 0.7, r.y + grain);
    const float falloff = 1.0 - saturate(dot(n, v));
    const float fresnel = falloff * falloff * falloff;
    const float satin = (0.032 + 0.092 * fresnel) * (0.24 + 0.76 * window);
    const float polished = 0.14 * window * window + 0.08 * fresnel;
    const float3 light = max(0.38 * EnvironmentLightAny(), saturate(lit / max(Lum3(pigment), 0.055)));
    const float3 sheen = float3(0.86, 0.93, 1.0) * lerp(satin, polished, metal);
    const float3 finish = lit * (1.0 + grain) + light * (sheen + 0.18 * thread + grain * 0.042);
    return lerp(lit, finish, coverage);
}
