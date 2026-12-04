#pragma once

#include "Common.h"

// Procedural smoke puff flipbook with "6-way" lighting, generated at startup.
//
// Every frame is a ray-marched density volume (lumpy metaball shape eroded by tileable 3D
// Perlin-Worley noise, evolving with the puff's age). For each texel the generator stores how
// much light reaches the visible matter when the light comes from each of the six axis
// directions of the sprite (precomputed self-shadowing), plus the opacity and the mean depth
// of the matter. At run time the shader blends the six values with the sun direction in sprite
// space, which gives billowing smoke with a lit side, a dark underside and a bright rim when
// the sun is behind it.
//
// Variants 0-3 are smoke (billowing puffs); variants 4-7 are water mist for the spray on a wet
// road: wide, low lobe clusters, fine noise drawn out along the sprite's x axis (streaks),
// thinner (more translucent) and more multiple scattering (water droplets barely absorb).
struct SmokeFlipbook
{
    UINT sprite = 128; // texels per frame
    UINT tilesX = 8, tilesY = 16;
    UINT frames = 16, variants = 8; // tile = variant * frames + frame
    UINT smokeVariants = 4;         // the rest are water mist
    UINT width = 0, height = 0;
    // Mip chains (level 0 first), RGBA8.
    //  a: light from +x, -x, +y, -y (sprite right, left, up, down)
    //  b: light from the camera side, light from behind, opacity, mean depth of the matter (0 = front)
    std::vector<std::vector<uint8_t>> a, b;

    void Generate(UINT spriteSize);
    // RGBA preview of level 0 lit from one sprite-space direction over a grey background.
    std::vector<uint8_t> Preview(float lx, float ly, float lz) const;
};
