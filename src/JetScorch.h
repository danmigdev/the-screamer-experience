#pragma once

// Jet scorch (feat/jet-scorch): the Bullet's thruster heats the cars close behind it - paint
// charred where the exhaust hits, glass smoked. The heat model lives in CarDamage
// (src/DamageHeat.cpp), the scene hooks in src/ScreamerScorch.cpp, the look in
// shaders/Damage.hlsli.

#include "Scene.h"

#include <vector>

// Nozzle of a thruster in model space: the bright disc of its lit exhaust frame. The same fit as
// the effects' flame (Effects::FindNozzle), so heat and flame leave from the same place.
struct JetNozzle
{
    bool valid = false;
    DirectX::XMFLOAT3 centre = {};          // disc centre (model space, m)
    DirectX::XMFLOAT3 normal = {0, 0, 1};   // the way the jet leaves (unit, pitch halved)
    float radius = 0.0f;                    // disc radius (m)
};

// Luminance-weighted centre of the bright texels (luma > 0.85) over the lit lamp faces, sampled
// through their UVs in the 256-wide atlas; two passes dropping texels beyond twice the median
// distance; radius sqrt(2) x median; axis = the faces' outward normal with its pitch halved.
JetNozzle FindJetNozzle(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, const MeshRange& lamps,
                        const std::vector<uint8_t>& atlas, uint32_t atlasW, uint32_t atlasH);
