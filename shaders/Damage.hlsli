// Car damage (src/Damage.*, src/RendererDamage.cpp), included by Scene.hlsl.
//
// A damaged car's body and lamp draws carry their own deformed copy of the model's vertices:
// per-instance records that replace position, previous position (motion vectors) and normal,
// and add the damage look - scuffed paint, cracked glass, broken lamps, torn-off panels, and a
// relief term so dents read in the original unlit look too. Draws of undamaged cars, and every
// other draw, have g_deformBase = 0xFFFFFFFF and use the static vertices as before.

struct DeformRecord // DeformVertex in src/Scene.h, 40 bytes
{
    float3 pos;     // model space, this frame
    float3 prevPos; // model space, previous frame
    float3 normal;
    uint damage;    // 8 bits each: scuff, crack, darkening, flags (bit 0 glass, 1 torn, 2 hidden,
                    // 3..7 jet scorch dose 0..31: char on paint, soot on glass; src/DamageHeat.cpp)
};

cbuffer DeformCB : register(b3)
{
    uint g_deformBase;  // first record of the draw's instance, 0xFFFFFFFF = static vertices
    uint g_deformFirst; // static vertex index the records start at
};
StructuredBuffer<DeformRecord> g_deformRecords : register(t7);

static const uint kDamageGlass = 1u;
static const uint kDamageTorn = 2u;
static const uint kDamageHidden = 4u;

struct DamageVertex
{
    float4 amount; // x scuff, y crack, z darkening (negative for fractured panes), w 1 + jet scorch dose
    uint flags;
};

// Replaces pos / normal with the instance's record and returns its previous position and damage.
DamageVertex DeformVertexInput(uint vertexId, inout float3 pos, out float3 prevPos, inout float3 normal)
{
    DamageVertex d;
    d.amount = 0.0;
    d.flags = 0u;
    prevPos = pos;
    if (g_deformBase == 0xFFFFFFFFu) return d;
    const DeformRecord r = g_deformRecords[g_deformBase + (vertexId - g_deformFirst)];
    pos = r.pos;
    prevPos = r.prevPos;
    normal = r.normal;
    d.amount = float4(float(r.damage & 255u), float((r.damage >> 8) & 255u), float((r.damage >> 16) & 255u), 255.0) / 255.0;
    d.amount.w = 1.0 + float((r.damage >> 27) & 31u) / 31.0; // jet scorch dose, interpolated over the face
    d.flags = r.damage >> 24;
    // Decode Destruction markers before interpolation. A classic broken
    // lamp interpolates through these values between intact and dark vertices.
    const uint dark = (r.damage >> 16) & 255u;
    if (dark >= 1u && dark <= 124u && (d.flags & kDamageGlass) != 0u)
    {
        // The entire connected pane has one impact site. Pass its bytes
        // through the flat flag varying without borrowing another vertex slot.
        d.flags |= (dark << 8) | ((r.damage & 255u) << 16);
        d.amount.x = 0.0;
        d.amount.z = -1.0;
    }
    if (dark == 128u && (d.flags & kDamageGlass) != 0u) d.amount.z = -1.0;
    if (dark == 191u)
    {
        // A blue lamp face can match the fallback window colour test. Its
        // opaque housing must still survive when the lens breaks.
        d.flags &= ~kDamageGlass;
        d.amount.z = -1.0;
    }
    return d;
}

// Clip position of a vertex whose triangles must not be drawn (broken lit lamps): behind the
// near plane, so every triangle made only of such vertices is clipped away.
float4 DamageCulledPosition()
{
    return float4(0.0, 0.0, -1.0, 1.0);
}

// ---- Damage look ---------------------------------------------------------------------------

float DamageHash(float3 p)
{
    p = frac(p * 0.3183099 + 0.1);
    p *= 17.0;
    return frac(p.x * p.y * p.z * (p.x + p.y + p.z));
}

float DamageNoise(float3 p)
{
    const float3 i = floor(p);
    float3 f = frac(p);
    f = f * f * (3.0 - 2.0 * f);
    return lerp(lerp(lerp(DamageHash(i), DamageHash(i + float3(1, 0, 0)), f.x),
                     lerp(DamageHash(i + float3(0, 1, 0)), DamageHash(i + float3(1, 1, 0)), f.x), f.y),
                lerp(lerp(DamageHash(i + float3(0, 0, 1)), DamageHash(i + float3(1, 0, 1)), f.x),
                     lerp(DamageHash(i + float3(0, 1, 1)), DamageHash(i + float3(1, 1, 1)), f.x), f.y), f.z);
}

// Distance from p to the border between its two nearest Voronoi cells (crack lines).
float DamageCrackDistance(float3 p, out float3 nearest)
{
    const float3 cell = floor(p);
    nearest = cell;
    float d1 = 1e9, d2 = 1e9;
    [unroll] for (int z = -1; z <= 1; ++z)
    [unroll] for (int y = -1; y <= 1; ++y)
    [unroll] for (int x = -1; x <= 1; ++x)
    {
        const float3 c = cell + float3(x, y, z);
        const float3 site = c + float3(DamageHash(c), DamageHash(c + 17.1), DamageHash(c + 31.7));
        const float d = dot(p - site, p - site);
        if (d < d1) { d2 = d1; d1 = d; nearest = c; }
        else if (d < d2) d2 = d;
    }
    return sqrt(d2) - sqrt(d1);
}

float DamageCrackDistance(float3 p)
{
    float3 cell;
    return DamageCrackDistance(p, cell);
}

// Destruction windows and broken lenses. Work in metres on the undeformed
// panel so that the cut faces stay attached as the body folds underneath.
struct Fracture
{
    float3 tilt;       // distortion of this fragment's reflection, world space
    float edge;        // split face catching the environment
    float shadow;      // underside of the cut, or exposed lamp backing
    float powder;      // crushed glass retained by the windscreen interlayer
    float flash;       // specular return from this facet
};

// Distance to a split in toughened glass. Adjacent grains share a break
// but reflect in different directions. Keep their IDs stable for breakaway.
float GlassGrain(float2 p, out float2 grain, out float2 slope)
{
    float a = 1e6, b = 1e6;
    grain = slope = 0.0;
    [unroll] for (int y = -1; y <= 1; ++y)
    [unroll] for (int x = -1; x <= 1; ++x)
    {
        const float2 cell = floor(p) + float2(x, y);
        const float2 jitter = float2(DamageHash(float3(cell, 2.8)), DamageHash(float3(cell, 8.3)));
        const float2 delta = cell + jitter - p;
        const float dist = dot(delta, delta);
        if (dist < a) { b = a; a = dist; grain = cell; slope = jitter - 0.5; }
        else b = min(b, dist);
    }
    return 0.5 * (sqrt(b) - sqrt(a));
}

// Pre-filter subpixel cracks instead of making them wider at distance.
float GlassLine(float distance, float width, float footprint)
{
    const float h = max(footprint * 0.32, 0.00015);
    return (1.0 - smoothstep(max(0.0, width - h), width + h, abs(distance))) * min(1.0, width / h);
}

Fracture DamageFracture(float3 p, float3 restNormal, float3 view, float crack, float fp,
                        uint flags, bool window)
{
    Fracture f = (Fracture)0;
    const uint tag = (flags >> 8) & 255u;
    const bool anchored = tag != 0u;
    const uint face = (max(1u, tag) - 1u) / 31u;
    const uint coord = flags >> 16;
    // Inverse of CarDamage::Model::Pane::Fracture. Retain the same centre
    // even when a later hit spreads the damage to the far edge of the pane.
    const float2 centre = float2((float(coord & 127u) - 64.0) * 0.05,
        (float(2u * ((max(1u, tag) - 1u) % 31u) + (coord >> 7)) - 24.0) / 16.0);
    const float2 projected = face < 2u ? p.zy : float2(p.x, (p.y + (face == 2u ? p.z : -p.z)) * 0.70710678);
    const float2 q = anchored ? projected - centre : float2(p.x + 0.48 * p.z, p.y - 0.35 * p.z);
    const float r = length(q);
    const float strength = smoothstep(0.035, 0.70, crack);
    const float detail = 1.0 - smoothstep(0.006, 0.026, fp);
    const float warp = DamageNoise(p * 18.0 + 1.3) - 0.5;
    const float grit = (DamageNoise(p * 94.0) - 0.5) * detail;
    const bool screen = window && anchored && face == 2u;
    // Long splinters in moulded lenses, small grains in toughened glass.
    const float scale = screen ? 80.0 : (window ? 43.0 : 54.0);
    const float2 uv = window ? q : float2(0.52 * q.x - 0.21 * q.y, 0.40 * q.x + 1.17 * q.y);
    float2 grain, slope;
    const float seam = GlassGrain((uv + float2(warp, -warp) * 0.018) * scale, grain, slope) / scale;
    const float chip = DamageHash(float3(grain, 3.2));
    float exposure = strength;
    if (screen)
    {
        // Laminated glass stays in place. Long primary splits fork past the
        // bruised core. Stagger the angles, lengths and secondary arcs.
        const float theta = atan2(q.y, q.x + 1e-6) * (17.0 / 6.2831853) + 8.5;
        const float sector = floor(theta);
        const float seed = DamageHash(float3(sector, centre + 1.4));
        const float reach = (0.17 + 0.41 * seed) * (0.79 + 0.60 * strength);
        const float fade = 1.0 - smoothstep(reach * 0.54, reach, r);
        const float bend = (warp * 0.014 + grit * 0.003) * saturate(32.0 * r);
        const float ray = (frac(theta) - 0.18 - 0.64 * seed) * r * 0.3696 + bend;
        const float fork = ray + (r - 0.036 - 0.08 * seed) * (seed < 0.5 ? -0.19 : 0.19);
        const float arc = (frac(r * 26.0 + warp * 1.2 + grit * 0.28 + 0.5 * seed) - 0.5) / 26.0;
        const float core = 1.0 - smoothstep(0.010, 0.092, r + warp * 0.035 + grit * 0.012);
        const float spine = GlassLine(ray, 0.0026, fp);
        const float branches = GlassLine(fork, 0.0015, fp) * smoothstep(0.055, 0.11, r);
        const float arcs = GlassLine(arc, 0.0016, fp) * saturate(1.3 - r * 6.0 + warp);
        const float shards = GlassLine(seam, 0.0012, fp) * core;
        exposure = max(strength, 0.76);
        f.edge = max(shards, max(spine, max(arcs, branches)) * fade) * exposure;
        f.shadow = GlassLine(ray - 0.002, 0.0022, fp) * fade * exposure * 0.68;
        f.powder = core * (0.54 + grit * 0.62 + 0.24 * chip) * exposure;
        exposure *= core * 0.65 + f.edge * 0.35;
    }
    else if (window)
    {
        // Tempered fragments fall away in contiguous patches.
        const float cluster = DamageNoise(float3(grain * 0.145, 3.8));
        const float broken = smoothstep(0.52, 0.98, crack);
        const float gap = 0.69 * cluster + 0.31 * chip - 0.64 * broken;
        if (gap < 0.0) discard;
        const float rim = (1.0 - smoothstep(0.0, 0.14, gap)) * broken;
        f.shadow = exposure * (0.07 + 0.44 * GlassLine(seam - 0.0018, 0.0012, fp));
        f.edge = GlassLine(seam, 0.0015, fp) * exposure * (0.38 + 0.62 * chip + rim * 0.65);
        f.powder = exposure * (0.035 + 0.15 * chip + 0.23 * rim);
    }
    else
    {
        // Broken lenses expose the unlit reflector. Only the raised lips
        // and a few splinters catch light. Leave the housing opaque.
        const float torn = warp + 0.32 * (chip - 0.5) + 0.22 * grit;
        const float hole = smoothstep(-0.09, 0.025, torn) * strength;
        const float lip = GlassLine(torn * 0.06, 0.0015, fp);
        const float sliver = smoothstep(0.38, 0.94, chip) * saturate(0.65 + grit);
        exposure *= 1.0 - hole;
        f.shadow = 0.91 * hole + exposure * (0.54 - 0.44 * chip);
        f.edge = strength * lip * (0.22 + 0.45 * chip)
               + exposure * sliver * GlassLine(seam, 0.0013, fp);
        f.powder = exposure * (0.023 + 0.37 * sliver * sliver);
    }
    // A tilted facet shifts the existing reflection. Its cut face gives a
    // narrow glint that follows the eye, even on an opaque lamp housing.
    const float3 n = normalize(restNormal);
    const float3 axis = normalize(mul(float4(slope.x, slope.y, chip - 0.5, 0.0), g_world).xyz + 1e-6);
    const float3 tangent = axis - n * dot(axis, n);
    f.tilt = tangent * (0.17 * detail * exposure);
    const float3 facet = normalize(n + tangent * 0.75);
    f.flash = pow(saturate(dot(reflect(-view, facet), g_sunDir)), 48.0) * exposure * detail;
    return f;
}

float4 FractureLayer(Fracture f, float3 reflection, bool inside)
{
    const float3 sky = lerp(float3(0.62, 0.74, 0.82), g_ambient + 0.32 * g_sunColor + 0.20 * g_fogColor, g_lightBlend);
    const float3 sun = lerp(float3(1.0, 0.96, 0.84), g_sunColor, g_lightBlend);
    const float3 scatter = 0.055 + 0.86 * sky + 0.43 * min(reflection, 1.6);
    const float silver = f.edge + f.powder;
    const float coverage = saturate(silver + f.shadow + f.flash);
    const float3 colour = (silver * scatter + f.flash * sun + 0.015 * f.shadow * sky) / max(coverage, 0.001);
    return float4(colour, coverage * (inside ? 0.40 : 1.0));
}

// ---- Jet scorch (src/DamageHeat.cpp; CPU copy of the look: tools/scorch_preview.py) -----------
// A car close behind the Bullet's thruster: its paint browns, takes temper colours, chars matte
// black-brown and at the highest dose crazes and blisters; its glass gets a light soot film.

// Jet scorch dose of a deformed draw's vertex, 0..1 (char on paint, soot on glass).
float DamageScorch(float4 dmg)
{
    return dmg.w > 0.0 ? saturate(dmg.w - 1.0) : 0.0;
}

// Blisters of burnt paint: 2 mm bumps from a height noise in model space, shaded from the sun's
// side (the light direction taken into the draw's model space: g_world rows are its axes).
float ScorchBlisters(float3 p, float amount)
{
    const float3 q = p * 34.0;
    const float e = 0.3; // finite-difference step (noise units)
    const float h = smoothstep(0.55, 0.85, DamageNoise(q));
    const float3 g = float3(smoothstep(0.55, 0.85, DamageNoise(q + float3(e, 0.0, 0.0))),
                            smoothstep(0.55, 0.85, DamageNoise(q + float3(0.0, e, 0.0))),
                            smoothstep(0.55, 0.85, DamageNoise(q + float3(0.0, 0.0, e)))) - h;
    const float3 slope = g * (0.002 * 34.0 / e);
    const float3 sunM = normalize(mul((float3x3)g_world, g_sunDir));
    const float lit = clamp(1.0 - 2.5 * dot(slope, sunM), 0.6, 1.35) * (0.92 + 0.16 * h);
    return lerp(1.0, lit, amount);
}

// Scorched paint: heat tint (the clear coat yellows, the colour goes dull brown), temper colours
// where the paint thins over the hot metal (straw-brown, purple, blue: a ring around the char),
// matte black-brown char, and when burnt through pale ash crazing and blisters.
float3 ScorchPaint(float3 base, float dose, float3 p)
{
    const float n1 = DamageNoise(p * 6.0);
    const float n2 = DamageNoise(p * 21.0 + 7.3);
    const float e = saturate(dose * (0.78 + 0.32 * n1 + 0.14 * n2)); // uneven over a panel
    const float lum = dot(base, float3(0.30, 0.55, 0.15));
    const float brown = smoothstep(0.03, 0.32, e);
    float3 c = lerp(base, lerp(base, lum.xxx, 0.45) * float3(0.95, 0.74, 0.50) + float3(0.035, 0.018, 0.0), brown * 0.8);
    const float band = smoothstep(0.24, 0.36, e) * (1.0 - smoothstep(0.42, 0.56, e));
    const float3 temper = lerp(float3(0.36, 0.24, 0.34), float3(0.17, 0.22, 0.42), saturate((e - 0.30) * 7.0 + 0.4 * (n2 - 0.5)));
    c = lerp(c, temper * (0.55 + 0.6 * lum), band * (0.35 + 0.25 * n1));
    const float charred = smoothstep(0.40, 0.82, e);
    c = lerp(c, lerp(float3(0.050, 0.038, 0.030), float3(0.105, 0.080, 0.058), n2), charred);
    const float burnt = smoothstep(0.80, 0.98, e);
    if (burnt > 0.0)
    {
        const float lines = 1.0 - smoothstep(0.0, 0.035, DamageCrackDistance(p * 19.0));
        c = lerp(c, float3(0.30, 0.29, 0.27), lines * burnt * 0.5);
        c *= ScorchBlisters(p, burnt);
    }
    return c;
}

// Clear coat left on scorched paint (multiplies the draw's reflection weight): it dulls as the
// paint browns and is gone where it is charred.
float DamageGloss(float4 dmg, uint flags)
{
    const float d = DamageScorch(dmg);
    if (d <= 0.0 || (flags & kDamageGlass) != 0u) return 1.0;
    return 1.0 - 0.35 * smoothstep(0.05, 0.35, d) - 0.62 * smoothstep(0.35, 0.80, d);
}

// Soot film on car glass: coverage up to 0.3 (it stays see-through), blotchy, in streaks along the
// airflow over the glass. 0 on everything but deformed glass.
float DamageSoot(float4 dmg, uint flags, float3 p)
{
    if ((flags & kDamageGlass) == 0u) return 0.0;
    const float d = DamageScorch(dmg);
    if (d <= 0.0) return 0.0;
    const float streak = DamageNoise(p * float3(7.0, 2.5, 1.6)) * 0.6 + DamageNoise(p * 23.0) * 0.4;
    return 0.30 * saturate(d * (0.7 + 0.6 * streak));
}

// Light the soot film sends to the eye: matte grey-brown under the sky and the sun from outside;
// from inside the car, the daylight scattered through it (a soft haze, brightest towards the sun).
// v: towards the eye, nOut: the glass's outward normal (world).
float3 SootRadiance(float3 v, float3 nOut, bool inside)
{
    const float3 albedo = float3(0.24, 0.20, 0.16);
    const float3 sun = lerp(float3(1.0, 0.97, 0.90), g_sunColor, g_lightBlend);
    if (!inside) return albedo * (0.75 * g_fogColor + 0.6 * saturate(dot(nOut, g_sunDir)) * sun);
    const float forward = pow(saturate(dot(-v, g_sunDir)), 8.0);
    return albedo * (0.9 * g_fogColor + 1.4 * forward * sun) + 0.06 * g_fogColor;
}

// Surface colour of a damaged draw (before lighting). objPos: rest position in model space, so
// the patterns stick to the panel while it deforms.
float3 DamageSurface(float3 base, float4 dmg, uint flags, float3 objPos)
{
    if (dmg.w <= 0.0) return base;
    const float scuff = dmg.x, crack = dmg.y, dark = dmg.z;
    if ((flags & kDamageTorn) != 0u)
    {
        // Panel skin torn off: dark bare inner structure, a little primer showing.
        const float n = DamageNoise(objPos * 9.0);
        return lerp(float3(0.13, 0.13, 0.14), float3(0.33, 0.33, 0.31), n * n);
    }
    // Destruction's fracture layer is applied after reflections. Leave a dark
    // unlit reflector under the fragments of an opaque lens.
    if (dark < 0.0) return (flags & kDamageGlass) != 0u ? base : base * 0.39 + 0.009;
    if ((flags & kDamageGlass) != 0u)
    {
        if (crack > 0.02)
        {
            // Crack network (cells of ~15 cm, finer ones once badly cracked), frosted when shattered.
            const float coarse = 1.0 - smoothstep(0.0, 0.02 + 0.05 * crack, DamageCrackDistance(objPos * 6.5));
            const float fine = (1.0 - smoothstep(0.0, 0.035, DamageCrackDistance(objPos * 17.0))) * saturate(crack * 2.0 - 0.8);
            const float lines = saturate(coarse * saturate(crack * 2.5) + fine);
            base = lerp(base, float3(0.86, 0.88, 0.90), lines * 0.8);
            const float frost = saturate(crack * 2.0 - 1.3);
            base = lerp(base, dot(base, float3(0.3, 0.5, 0.2)) * 0.5 + float3(0.38, 0.40, 0.43), frost * 0.55);
        }
        // Jet scorch soot (without the glass look; with it, PSMain / PSGlass lay the film over the glass).
        base = lerp(base, float3(0.21, 0.18, 0.15), DamageSoot(dmg, flags, objPos));
    }
    else
    {
        if (scuff > 0.01)
        {
            // Scraped paint: streaks running along the body, primer first, bare metal where deeper.
            const float streak = DamageNoise(objPos * float3(2.5, 46.0, 2.5)) * 0.65 + DamageNoise(objPos * float3(7.0, 120.0, 7.0)) * 0.35;
            const float primer = smoothstep(0.2, 0.55, scuff * (0.55 + streak));
            const float metal = smoothstep(0.5, 0.85, scuff * (0.45 + streak));
            base = lerp(base, float3(0.50, 0.51, 0.49), primer * 0.75);
            base = lerp(base, float3(0.66, 0.67, 0.69) * (0.8 + 0.4 * streak), metal);
        }
        const float scorch = DamageScorch(dmg); // jet scorch: heat tint, char
        if (scorch > 0.0) base = ScorchPaint(base, scorch, objPos);
    }
    if (dark > 0.0)
    {
        // Broken lamp: the lens is gone dark, with cracks.
        const float lines = 1.0 - smoothstep(0.0, 0.04, DamageCrackDistance(objPos * 11.0));
        base = lerp(base, base * 0.2 + 0.02, dark);
        base = lerp(base, float3(0.45, 0.45, 0.45), lines * dark * 0.5);
    }
    return base;
}

// Lighting change the dent itself makes (deformed normal n against the rest normal), so dents
// show in the original unlit look as well; creases and dent walls darken.
float3 DamageRelief(float3 lit, float3 n, float3 restNormal, float deformed, float3 sunDir)
{
    if (deformed <= 0.0) return lit;
    float3 r = normalize(restNormal);
    if (dot(r, n) < 0.0) r = -r; // the same side as the two-sided shading normal
    const float change = dot(n, sunDir) - dot(r, sunDir);
    const float crease = saturate(1.0 - dot(n, r));
    return lit * clamp(1.0 + 0.9 * change - 0.7 * crease, 0.45, 1.4);
}
