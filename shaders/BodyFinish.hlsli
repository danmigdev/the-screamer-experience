// The source includes painted shadows in panel joins and intake mouths. Use a
// symmetric difference in the HD tile, away from compressed screen-space texel
// edges. Keep bright artwork on the same surface as the surrounding paint.
float FinishDepth(float2 p, float2 size, float2 offset, float2 invAtlas, float2 du, float2 dv)
{
    const float2 uv = (offset + clamp(p, 0.5, size - 0.5)) * invAtlas;
    const float3 c = g_hdAtlas.SampleGrad(g_aniso, uv, du, dv).rgb;
    const float peak = max(c.r, max(c.g, c.b));
    return smoothstep(0.08, 0.53, peak);
}

float3 FinishNormal(VSOut i, float3 n, float3 dx, float3 dy, float detail)
{
    if (i.material == 0 || i.pattern != 5u) return n;
    const uint4 rect = g_hdRects[i.material - 1];
    const float2 size = float2(rect.z, rect.w & 65535u);
    const float2 p = i.uv * size / 256.0;
    const float2 du = ddx_fine(p), dv = ddy_fine(p);
    if (detail <= 0.0) return n;
    float2 atlas;
    g_hdAtlas.GetDimensions(atlas.x, atlas.y);
    const float2 tx = float2(1.5, 0.0), ty = tx.yx;
    const float2 u = du / atlas, v = dv / atlas;
    float2 depth;
    depth.x = FinishDepth(p + tx, size, rect.xy, 1.0 / atlas, u, v)
            - FinishDepth(p - tx, size, rect.xy, 1.0 / atlas, u, v);
    depth.y = FinishDepth(p + ty, size, rect.xy, 1.0 / atlas, u, v)
            - FinishDepth(p - ty, size, rect.xy, 1.0 / atlas, u, v);
    // Convert tile slopes to a tangent gradient without changing the model or silhouettes.
    const float3 a = cross(dy, n), b = cross(n, dx);
    const float det = dot(dx, a);
    float3 slope = (dot(du, depth) * a + dot(dv, depth) * b) * sign(det) / max(abs(det), 1e-10);
    slope *= (0.004 / 3.0) * detail;
    return normalize(n - slope * min(1.0, 0.095 * rsqrt(max(dot(slope, slope), 1e-8))));
}

// Rest-space finish, unchanged by camera motion and attached to the sprung body. The
// lighting remains in world space. Keep the underlying paint, including alternate artwork.
void BodyFinish(VSOut i, float3 n, float3 base, float sunVis, inout float3 lit,
                out float3 coatNormal, out float2 lacquer)
{
    const float3 eye = g_cameraPos - i.worldPos;
    const float3 v = eye * rsqrt(max(dot(eye, eye), 1e-8));
    const float3 dx = ddx_fine(i.worldPos), dy = ddy_fine(i.worldPos);
    const float footprint = max(length(dx), length(dy));
    const float detail = 1.0 - smoothstep(0.005, 0.025, footprint);
    const float fine = 1.0 - smoothstep(0.0007, 0.0026, footprint);
    const float value = max(base.r, max(base.g, base.b));
    const float low = min(base.r, min(base.g, base.b));
    const float chroma = (value - low) / max(0.04, value);
    const float intact = DamageGloss(i.damage, i.damageFlags) *
                         (1.0 - saturate(i.damage.x + i.damage.z));
    const float paint = smoothstep(0.075, 0.32, value);
    const float gap = 1.0 - smoothstep(0.18, 0.63, value);
    float peel = 0.0;
    if (fine > 0.0) peel = (DamageNoise(i.objPos * 410.0) - 0.5) * fine;
    // A slight crown across the pressed panels softens low-poly reflection transitions.
    // Scale from the glazing already measured by the loader, and fade on vertical edges.
    const float3 local = mul((float3x3)g_world, n);
    const float halfWidth = max(0.01, floor((g_surface.w + 5.0) / 10.0) * 0.01);
    const float3 across = float3(i.objPos.x, i.objPos.y - 0.58 * g_surface.y, i.objPos.z) / halfWidth;
    const float3 bow = clamp(across * float3(0.095, 0.34, 0.035), -0.18, 0.18);
    const float3 tangent = (bow - local * dot(local, bow)) * smoothstep(0.0, 0.38, i.objPos.y);
    const float3 bumped = FinishNormal(i, n, dx, dy, detail);
    coatNormal = normalize(lerp(n, bumped + mul(tangent, (float3x3)g_world), intact));

    // The light detector supplies a centre and radius for the two mirrored nose clusters.
    // The mask also follows the original lens texels so it cannot wash over the bumper.
    float3 q = float3(abs(i.objPos.x), i.objPos.yz) - g_extra.ywz;
    const float radius = max(0.001, kFinishShell - g_extra.x);
    const float3 lensCoord = q / (radius * float3(2.6, 1.4, 2.0));
    const float forward = saturate(-dot(n, g_world[2].xyz));
    const float lens = (1.0 - smoothstep(0.55, 1.25, dot(lensCoord, lensCoord))) *
                       smoothstep(0.45, 0.82, forward) * smoothstep(0.36, 0.70, low) *
                       (1.0 - smoothstep(0.14, 0.47, chroma)) * intact;
    const float flute = cos(q.x * 540.0) * (1.0 - smoothstep(0.002, 0.006, fwidth(q.x)));
    const float3 lensTilt = float3(0.14 * flute + lensCoord.x * 0.18, lensCoord.y * 0.32, 0.0);
    coatNormal = normalize(coatNormal + mul(lensTilt * lens, (float3x3)g_world));

    const float3 r = reflect(-v, coatNormal);
    const float nv = saturate(dot(coatNormal, v));
    const float nl = saturate(dot(coatNormal, g_sunDir));
    const float fresnel = pow(1.0 - nv, 5.0);
    const float sky = smoothstep(-0.15, 0.68, r.y);
    const float horizon = exp2(-24.0 * (r.y - 0.10) * (r.y - 0.10));
    const float3 light = EnvironmentLightAny();
    const float3 skyTint = light * float3(0.78, 0.87, 1.0);
    const float exposure = saturate(Lum3(lit) / max(Lum3(base), 0.08));
    const float open = lerp(0.32, 1.0, exposure);
    const float gloss = paint * intact;
    const float coat = saturate(gloss + lens);
    // Diffuse falloff and a broad basecoat lobe under the sharper dielectric reflection.
    const float diffuse = 0.68 + 0.15 * saturate(0.5 + n.y * 0.5) + 0.20 * nl * sunVis;
    const float3 h = v + g_sunDir;
    const float nh = saturate(dot(coatNormal, h) * rsqrt(max(dot(h, h), 1e-6)));
    const float spec = pow(nh, 42.0) * nl * sunVis;
    const float edge = 0.062 * horizon + 0.018 * sky + 0.10 * fresnel;
    float3 colour = lit * lerp(1.0, diffuse, 1.0 - 0.62 * g_lightBlend);
    colour *= 1.0 - 0.16 * gap * detail;
    colour += coat * (skyTint * edge * open * (0.42 + 0.92 * base) + GlintLight() * spec * (0.055 + 0.11 * base));
    colour += gloss * (0.018 * peel) * light;
    // Fluted glass over the original lamp artwork, with the game's own illumination.
    colour = lerp(colour, lit * (0.88 + 0.16 * flute + 0.10 * sky) +
                  skyTint * open * (0.09 + 0.21 * horizon), lens);

    // Per-pixel spread for the existing reflection ray. When RT is unavailable the
    // horizon and ambient lobe above still respond to view angle and time of day.
    lacquer = float2(coat, lerp(0.060, 0.027, coat) * (1.0 - lens * 0.70));
    lit = saturate(colour);
}
