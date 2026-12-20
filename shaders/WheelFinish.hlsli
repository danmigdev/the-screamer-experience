// Rebuilt wheel draws only. The axle is local X. The tyre steers but only the
// hub spins, so tyre relief must be invariant under rotation about that axle.
// g_extra carries the draw role, rolling radius, tread centre and tread width.
float3 WheelFinish(VSOut i, float3 n, float3 base, float3 lit, float sunVis)
{
    const bool hub = g_extra.x == kFinishHub;
    const float radius = g_extra.y;
    if (radius <= 0.0 || (!hub && g_extra.w <= 0.0)) return lit;

    const float3 dx = ddx_fine(i.worldPos), dy = ddy_fine(i.worldPos);
    const float footprint = max(length(dx), length(dy));
    const float detail = 1.0 - smoothstep(0.025, 0.10, footprint / radius);
    const float3 axle = g_world[0].xyz;
    const float3 radial = mul(float3(0.0, i.objPos.yz), (float3x3)g_world);
    const float r = length(i.objPos.yz);
    const float3 outward = radial / max(r, 1e-5);
    float polished = 0.0;
    float groove = 0.0;
    if (!hub)
    {
        // Four drainage channels, antialiased in tread space. Round the
        // sidewall shoulder without drawing any tread across its face.
        const float u = (i.objPos.x - g_extra.z) / g_extra.w;
        const float width = max(fwidth(u), 1e-5);
        const float offset = abs(abs(u) - 0.22) - 0.11;
        const float tread = smoothstep(0.72, 0.94, dot(outward, n));
        groove = tread * (1.0 - smoothstep(0.012, 0.065, width)) *
                 (1.0 - smoothstep(0.005, 0.019 + 0.35 * width, abs(offset)));
        const float bevel = 4.0 * groove * (1.0 - groove);
        const float shoulder = smoothstep(0.84, 0.98, r / radius);
        const float side = abs(dot(axle, n));
        n = normalize(n + outward * (0.32 * side * shoulder) -
                      axle * (0.18 * bevel * sign(offset * u * (abs(u) - 0.22))));
        lit *= (0.88 + 0.12 * shoulder) * (1.0 - 0.58 * groove);
    }
    else
    {
        // The hub artwork spans a dished disc with axial vertex normals.
        // Recover its bevels from the actual surface. The original dark
        // recesses stay matte and fine lathe marks disappear at distance.
        const float3 face = cross(dx, dy);
        const float3 bevel = face * sign(dot(face, n)) * rsqrt(max(dot(face, face), 1e-20));
        n = normalize(n + bevel * (1.7 * detail));
        polished = smoothstep(0.20, 0.66, Lum3(base)) * abs(dot(n, axle));
        const float marks = (1.0 - smoothstep(0.0007, 0.002, fwidth(r))) * sin(r * 1570.7963);
        lit *= 0.87 + polished * (0.13 + 0.035 * marks);
    }

    // Broad rubber sheen and a tighter satin highlight on the metal.
    // Retain the local lights and shadowing already present in lit.
    const float3 eye = g_cameraPos - i.worldPos;
    const float3 v = eye * rsqrt(max(dot(eye, eye), 1e-8));
    const float3 reflection = reflect(-v, n);
    const float grazing = pow(1.0 - saturate(dot(n, v)), 5.0);
    const float sharpness = lerp(6.0, 38.0, polished * detail);
    const float glint = pow(saturate(dot(reflection, g_sunDir)), sharpness) *
                        saturate(dot(n, g_sunDir)) * sunVis;
    const float3 skylight = lerp(0.64, g_ambient, g_lightBlend) * smoothstep(-0.45, 0.75, reflection.y);
    const float3 sheen = skylight * (0.032 + 0.18 * polished + 0.085 * grazing) +
                         GlintLight() * glint * (0.08 + 0.54 * polished);
    const float intact = DamageGloss(i.damage, i.damageFlags) * (1.0 - saturate(i.damage.x));
    return lit + sheen * intact * (1.0 - groove) * (0.55 + 0.45 * detail);
}
