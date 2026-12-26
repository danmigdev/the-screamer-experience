#pragma once

#include "Scene.h"
#include "Vegetation.h"

namespace s2trees
{
// Append two broadleaf and two fir prototypes to a scene without a VEG1 library.
bool AddModels(VegetationData& veg, std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
               std::vector<uint8_t>& atlas, uint32_t& rows, bool snow);
}
