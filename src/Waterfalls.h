#pragma once

#include "Common.h"
#include "Scene.h"

#include <string>
#include <vector>

// Waterfalls (tools/waterfalls.py exports them; shaders/Water.hlsli draws them): the original's
// animated water (Screamer 1 MAP2, Screamer 2 Columbia) as falling sheets (kPatternWaterfall)
// with a plunge pool at the foot (kPatternPool). The engine finds each fall in the mesh for
// the effects (mist, spray and droplets where the water lands, spray along the lower sheet).

struct WaterfallSettings
{
    bool enabled = true; // procedural water, pool and mist (false: the original's frame 0, no pool)
    float flow = 1.0f;   // flow speed (time scale of the water)
    float foam = 1.0f;   // aerated water and foam
    float ripple = 1.0f; // ripples and streak relief (normals)
    float mist = 1.0f;   // mist, spray and droplets at the foot (effects)
    bool rainbow = true; // a faint rainbow in the mist with the sun behind the camera
};

// One fall (one or more sheets landing in the same pool), in the frame of its mesh.
struct WaterfallSite
{
    DirectX::XMFLOAT3 centre = {};             // middle of where the water lands, at the pool level
    DirectX::XMFLOAT3 outward = {0, 0, -1};    // horizontal unit: away from the cliff (the visible side)
    DirectX::XMFLOAT3 along = {1, 0, 0};       // horizontal unit along the landing line
    float halfWidth = 0.0f;                    // m
    float drop = 0.0f;                         // lip to pool (m)
    float poolY = 0.0f;                        // water level at the foot
    bool pool = false;                         // a pool surface was found (else poolY = lowest water)
    std::vector<DirectX::XMFLOAT3> landing;    // where the water lands (pool level), ~1 m apart
    std::vector<DirectX::XMFLOAT4> sheet;      // water on the falls: xyz, depth below the lip (m)
};

// Finds the falls of a mesh: water texels of kPatternWaterfall triangles (alpha 128..254 in the
// 256-wide atlas) grouped by proximity, their landing line at the pool (kPatternPool faces)
// below them. indexBias is subtracted from the indices (staged legs).
std::vector<WaterfallSite> FindWaterfalls(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                                          const MeshRange& range, const std::vector<uint8_t>* atlas, UINT atlasW,
                                          UINT atlasH, uint32_t indexBias = 0);

std::string DescribeWaterfalls(const std::vector<WaterfallSite>& sites);
