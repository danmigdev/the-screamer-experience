// Opaque cabin surfaces. New flat trim stores its finish in the otherwise
// unused texture-size field. Keep the low byte and all atlas paths intact.
// The generator uses the same tags in fitted_cabin.py.
static const uint kCabinHide = 0x43420001u;
static const uint kCabinRubber = 0x43420002u;
static const uint kCabinAlloy = 0x43420003u;
static const uint kCabinCloth = 0x43420004u;
static const uint kCabinPlastic = 0x43420005u;

// Value and analytic gradient together, so embossed highlights stay fixed
// to the part even when the car rotates or the steering wheel turns.
float4 CabinGrain(float3 p)
{
    const float3 cell = floor(p);
    const float3 q = frac(p);
    const float3 t = q * q * (3.0 - 2.0 * q);
    const float4 bottom = float4(DamageHash(cell), DamageHash(cell + float3(1, 0, 0)),
                                 DamageHash(cell + float3(0, 1, 0)), DamageHash(cell + float3(1, 1, 0)));
    const float4 top = float4(DamageHash(cell + float3(0, 0, 1)), DamageHash(cell + float3(1, 0, 1)),
                              DamageHash(cell + float3(0, 1, 1)), DamageHash(cell + 1.0));
    const float4 face = lerp(bottom, top, t.z);
    const float2 edge = lerp(face.xz, face.yw, t.x);
    const float4 dz = top - bottom;
    const float2 z = lerp(dz.xz, dz.yw, t.x);
    const float3 gradient = float3(lerp(face.y - face.x, face.w - face.z, t.y),
                                   edge.y - edge.x, lerp(z.x, z.y, t.y));
    return float4(gradient * (6.0 * q * (1.0 - q)), lerp(edge.x, edge.y, t.y) - 0.5);
}

// Broad, soft sources through the windscreen and side glass. The reflected
// band narrows on polished hardware and broadens on grained surfaces.
float CabinWindow(float3 r, float roughness, bool wheel, bool sleeve)
{
    const float width = 0.055 + roughness * roughness * 0.67;
    const float3 local = mul((float3x3)g_world, r);
    float side = abs(local.x);
    if (wheel)
    {
        // The column keeps a fixed aim as the wheel turns. Project the
        // reflected ray onto its horizontal perpendicular, independent
        // of the driver's steering angle.
        const float3 axis = mul(float3(0, g_extra.yz), (float3x3)g_world);
        side = abs(dot(r.xz, float2(axis.z, -axis.x))) / max(0.01, length(axis.xz));
    }
    else if (sleeve) side = 0.5;
    const float height = wheel || sleeve ? r.y : local.y;
    const float belt = lerp(0.11, -0.02, side);
    const float top = lerp(0.59, 0.46, side);
    const float opening = smoothstep(belt - width, belt + width, height)
                        * (1.0 - smoothstep(top - width, top + width, height));
    const float pillar = sleeve ? 1.0 : 1.0 - 0.62 * exp2(-70.0 * (side - 0.68) * (side - 0.68));
    return opening * pillar;
}

// Inside the cabin, an intervening rim, verge or moulding interrupts the
// reflection of the windows. Use the smooth normal for a stable trace and
// grade the contact by distance. Mask 4 is glass over a drawn interior.
float CabinContact(float3 pos, float3 n, float3 v)
{
#ifdef RT
    if (g_rtShadows > 0.5)
    {
        RayDesc ray;
        ray.Origin = pos + n * 0.002;
        ray.Direction = normalize(reflect(-v, n) + 0.48 * n);
        ray.TMin = 0.003;
        ray.TMax = 0.22;
        RayQuery<RAY_FLAG_SKIP_PROCEDURAL_PRIMITIVES> query;
        query.TraceRayInline(g_tlas, 0, 0x01, ray);
        while (query.Proceed())
        {
            // Keep the unlit parts of transparent lamp cards out of
            // the contact shadow. Match the main visibility rays.
            if (query.CandidateType() != CANDIDATE_NON_OPAQUE_TRIANGLE) continue;
            const uint role = query.CandidateInstanceContributionToHitGroupIndex();
            [branch] if (role >= 2u)
            {
                if (!WheelHit(role, query.CandidateObjectRayOrigin(), query.CandidateObjectRayDirection(),
                              query.CandidateTriangleRayT())) continue;
            }
            const uint tri = query.CandidateInstanceID() + query.CandidatePrimitiveIndex();
            if (CandidateCoverage(tri, query.CandidateTriangleBarycentrics(), true) > 0.5)
                query.CommitNonOpaqueTriangleHit();
        }
        if (query.CommittedStatus() == COMMITTED_TRIANGLE_HIT)
            return 1.0 - smoothstep(0.0, ray.TMax, query.CommittedRayT());
    }
#endif
    return 0.0;
}

float3 CabinFinish(VSOut i, float3 lit, float3 n, float sunVis, float3 baseColour)
{
    const bool wheel = g_extra.x == kFinishWheel;
    const bool sleeve = g_extra.x == kFinishSleeve;
    // Plastic grain and veneer are the shaded opaque atlas materials.
    // The instrument art is unshaded. Its lit overlay uses alpha.
    const bool panel = g_extra.x == kFinishCabin && i.pattern == 5u && i.shade != 0;
    if (i.cabin <= 0.0 || (i.pattern != 0u && !panel) ||
        i.refl.y > 0.0 || i.emissive > 0.0)
        return lit;

    const float3 p = i.objPos;
    const float footprint = max(length(ddx(p)), length(ddy(p)));
    const float coarse = 1.0 - smoothstep(0.002, 0.005, footprint);
    const float fine = 1.0 - smoothstep(0.00055, 0.0016, footprint);
    const float3 pigment = panel ? baseColour : i.color.rgb;
    const float hi = max(pigment.r, max(pigment.g, pigment.b));
    const float lo = min(pigment.r, min(pigment.g, pigment.b));
    const float chroma = (hi - lo) / max(hi, 0.015);
    const bool tagged = !panel && i.texSize >= kCabinHide && i.texSize <= kCabinPlastic;
    // Leave saturated pointers, auxiliary readouts and coloured switch caps alone.
    const float vivid = smoothstep(0.48, 0.62, chroma) * smoothstep(0.042, 0.14, hi);
    float coverage = tagged || sleeve ? 1.0 : 1.0 - vivid;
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
        const float glove = rim * smoothstep(0.82, 0.90, grip);

        // Short stitches along the inside curve of the leather wrap. Follow
        // the surface normal so neither the spokes nor the hub get a stripe.
        const float3 localNormal = mul((float3x3)g_world, n);
        const float inward = -dot(localNormal, float3(radial.x, radial.y * up.yz));
        const float axial = dot(localNormal.yz, g_extra.yz);
        const float angle = atan2(xy.y, radius > 1e-5 ? xy.x : 1.0);
        const float along = 0.5 + 0.5 * cos(144.0 * angle);
        const float stitch = 1.0 - smoothstep(0.025, 0.115, abs(inward - 0.69));
        const float resolve = 1.0 - smoothstep(0.7, 2.4, footprint * 144.0 / max(radius, 1e-5));
        thread = (1.0 - glove) * rim * stitch * resolve * smoothstep(0.2, 0.5, axial) * smoothstep(0.18, 0.60, along);
    }

    const float3 eye = g_cameraPos - i.worldPos;
    coverage *= 1.0 - smoothstep(2.0, 5.0, length(eye));
    if (coverage <= 0.0) return lit;
    const float3 v = normalize(eye);
    const float3 localN = mul((float3x3)g_world, n);
    // Older cabins have no trim tags. Estimate only the broad material
    // family there, keeping the authored tint and baked occlusion.
    const float leather = sleeve ? 0.0 : tagged ? float(i.texSize == kCabinHide)
                        : wheel ? 1.0 : smoothstep(0.015, 0.095, pigment.r - pigment.b);
    const float metal = sleeve || panel ? 0.0 : tagged ? float(i.texSize == kCabinAlloy)
                               : smoothstep(0.30, 0.55, lo) * (1.0 - smoothstep(0.12, 0.30, chroma));
    const float rubber = float(i.texSize == kCabinRubber);
    const float cloth = sleeve ? 1.0 : tagged ? float(i.texSize == kCabinCloth)
                               : (wheel ? 0.0 : smoothstep(0.78, 0.96, -localN.y));

    // Most of the visible grain in a pressed hide comes from the
    // valleys between raised cells. Keep pigment variation subtle.
    float4 bump = 0.0;
    if (coarse > 0.0) bump = coarse * CabinGrain(p * 293.0);
    const float groove = 1.0 - smoothstep(0.0, 0.094, abs(bump.w));
    const float valleys = leather * groove * coarse * fine;
    bump.xyz *= 0.31 + 0.70 * valleys * sign(bump.w);
    bump.w *= 0.22;
    if (fine > 0.0) bump += fine * 0.72 * CabinGrain(p * 820.0 + 13.0);
    // Each sleeve is a separate moving segment along its own Y axis.
    // The light follows the world, but the threads stay on the folds.
    const float2 warp = sleeve ? float2(p.x + 0.7 * p.z, p.y) : float2(p.x + p.z, p.y - p.z * 0.55);
    const float2 weave = sin(warp * 3900.0);
    const float fibres = weave.x * weave.y * (1.0 - smoothstep(0.00038, 0.00084, footprint)) * cloth;
    const float grain = panel ? 0.0 : (1.0 - metal) * (bump.w * (0.24 + 0.08 * leather) + 0.092 * fibres - 0.080 * valleys);
    float3 slope = bump.xyz * (0.062 + 0.056 * leather - 0.043 * metal);
    slope += float3(weave.x, weave.y, -weave.x) * (fine * cloth * 0.05);
    const float3 m = normalize(n + mul(slope - localN * dot(localN, slope), (float3x3)g_world));
    const float rough = clamp(0.56 + 0.19 * rubber + 0.24 * cloth - 0.10 * leather
                            - 0.29 * metal + 0.12 * bump.w, 0.22, 0.88);
    const float contact = CabinContact(i.worldPos, n, v) * (panel ? 0.34 : 1.0);
    const float grazing = 1.0 - saturate(dot(m, v));
    const float rimLight = grazing * grazing * grazing;
    const float3 reflected = reflect(-v, m);
    const float window = CabinWindow(reflected, rough, wheel, sleeve);
    // The scene already lights gauges, lamps and local pools. Dim just
    // the light that would have come through the windows in the open.
    const float windowLight = 1.0 - 0.87 * saturate(g_surface.x);
    const float3 daylight = EnvironmentLightAny() * windowLight;
    const float exposure = saturate(Lum3(lit) / max(Lum3(pigment), 0.045));
    const float3 ambient = daylight * (0.49 + 0.51 * exposure);
    const float sky = saturate(0.50 + 0.50 * m.y);
    const float3 tint = lerp(float3(0.78, 0.64, 0.52), float3(0.78, 0.90, 1.0), sky);
    // Interreflection lifts dark trim under the roof, with no change to
    // emissive instruments or view-independent mirror materials.
    const float reveal = sleeve || wheel ? sky : saturate(0.50 + 0.50 * dot(localN, float3(0.0, 0.80, -0.60)));
    const float shade = 0.71 + 0.35 * reveal;
    // A broad source next to the seat separates the side bolster from
    // the lower card. Attenuate below the belt line and towards the tunnel.
    float sideLight = 0.0;
    float aperture = 1.0;
    float spill = saturate(m.y + 0.15);
    if (g_extra.x == kFinishCabin)
    {
        // Work in the model's rest frame. The band between the belt and
        // the roof contributes progressively less light into the footwell.
        const float span = max(0.20, g_surface.z - g_surface.y);
        const float opening = smoothstep(-0.82, 0.27, (p.y - g_surface.y) / span);
        const float nearSide = smoothstep(0.29, 1.00, abs(p.x) / max(g_surface.w, 0.35));
        const float nearScreen = smoothstep(0.03, 1.04, g_extra.y - p.z);
        const float portal = max(nearScreen, nearSide);
        sideLight = abs(localN.x) * opening * nearSide;
        aperture = 0.52 + 0.74 * opening * portal;

        // A broad source above the scuttle. For a recessed brow the
        // light grazes the upper surface, while a downward-facing
        // lining receives more light near the outer edge of the roof.
        const float3 localM = mul((float3x3)g_world, m);
        const float crown = nearScreen * saturate(0.82 * localM.y - 0.57 * localM.z);
        const float lining = saturate(-localM.y) * max(nearScreen, nearSide);
        spill = opening * (crown + lining * 0.49 + 0.55 * sideLight);
    }
    const float3 diffuse = (pigment * (0.10 + 0.25 * sky + 0.22 * sideLight)
                          + 0.029 * reveal + 0.014 * sideLight) * ambient * tint;
    // A black moulded surface still returns soft light from the windows.
    // Keep contact seams and deeply recessed surfaces dark.
    const float black = g_extra.x == kFinishCabin ? 1.0 - smoothstep(0.025, 0.12, hi) : 0.0;
    const float dark = 1.0 - smoothstep(0.002, 0.025, hi);
    const float3 bounce = ambient * tint * black * (0.034 + 0.070 * reveal + 0.039 * dark)
                        * (1.0 - 0.66 * contact);
    // Keep fine grain visible even on matte panels that have a small
    // response to direct sun. Attenuate it together with the normal.
    const float emboss = panel ? 0.17 * bump.w : 0.0;
    const float3 skylight = ambient * float3(0.75, 0.87, 1.0) * spill
                          * (wheel ? 0.105 : 0.065) * (1.0 - 0.75 * contact);
    const float3 base = (lit * shade + aperture * (diffuse + bounce) + skylight)
                      * (1.0 + grain + emboss) * (1.0 - 0.23 * contact);

    // Satin highlights from a wide source, and a narrow sun lobe only
    // when the surface actually receives direct light.
    const float f0 = lerp(0.040 + 0.024 * leather, 0.39, metal);
    const float matte = wheel || sleeve ? 0.0 : (1.0 - metal) * smoothstep(0.25, 0.85, abs(localN.y));
    const float fresnel = f0 + (1.0 - f0) * rimLight * (1.0 - rough) * (0.46 - 0.32 * matte);
    // The soft strip reflected across a curved rim is brighter than
    // the same area on the matte dashboard or the textile of a sleeve.
    const float source = wheel ? 2.85 : lerp(1.95, 1.25, matte);
    const float3 env = ambient * tint * (0.09 + source * window) * aperture;
    const float alpha = rough * rough;
    const float a2 = alpha * alpha;
    const float3 h = normalize(g_sunDir + v + float3(0, 0.00001, 0));
    const float nh = saturate(dot(m, h));
    const float d = 1.0 + nh * nh * (a2 - 1.0);
    const float lobe = a2 / max(0.002, d * d);
    const float3 key = GlintLight() * windowLight * sunVis * saturate(dot(m, g_sunDir)) * min(lobe, 12.0) * 0.15;
    const float sheen = cloth * (0.012 + (sleeve ? 0.21 : 0.085) * rimLight);
    // A brushed release has a narrow band of light between darker
    // reflections of the belt and footwell. The band follows the handle.
    const float satin = float(i.texSize == kCabinAlloy);
    const float strip = 1.0 - smoothstep(0.02, 0.24, abs(reflected.y - 0.35));
    const float3 gloss = (env + key + ambient * (satin * strip)) * fresnel * (1.0 - 0.80 * contact);
    const float3 specular = gloss / (1.0 + gloss * lerp(4.0 + matte * 10.0, 1.0, metal));
    const float3 finish = base * (1.0 - 0.37 * satin) + specular * (1.0 - 0.62 * cloth - 0.47 * rubber)
                        + ambient * (sheen + thread * (0.10 + 0.08 * exposure) * (1.0 - 0.52 * contact));
    // The local S2 trim has no baked light map. Limit sky on the vertical
    // fascia under the scuttle, and let grazing highlights define the rim.
    if (i.texBase == kS2InteriorTag)
    {
        const float windowFill = 0.30 + 0.57 * sky * sky;
        const float3 diffuseTrim = base * lerp(float3(0.56, 0.60, 0.64), 1.0, windowFill);
        const float glint = lerp(0.23 + 0.45 * rimLight, 0.65, metal);
        return lerp(lit, diffuseTrim + (finish - base * (1.0 - 0.37 * satin)) * glint, coverage);
    }
    return lerp(lit, finish, coverage);
}
