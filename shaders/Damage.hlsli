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
    float4 amount; // x scuff, y crack, z darkening, w 1 + jet scorch dose on a deformed draw (0 = static)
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
float DamageCrackDistance(float3 p)
{
    const float3 cell = floor(p);
    float d1 = 1e9, d2 = 1e9;
    [unroll] for (int z = -1; z <= 1; ++z)
    [unroll] for (int y = -1; y <= 1; ++y)
    [unroll] for (int x = -1; x <= 1; ++x)
    {
        const float3 c = cell + float3(x, y, z);
        const float3 site = c + float3(DamageHash(c), DamageHash(c + 17.1), DamageHash(c + 31.7));
        const float d = dot(p - site, p - site);
        if (d < d1) { d2 = d1; d1 = d; }
        else if (d < d2) d2 = d;
    }
    return sqrt(d2) - sqrt(d1);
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
