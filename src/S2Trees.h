#pragma once

#include "Scene.h"
#include "Vegetation.h"

namespace s2trees
{
struct Report
{
    size_t crossed = 0, panels = 0, solids = 0, planted = 0, retired = 0;
};

// Replace legacy tree geometry in a validated S2 track before building contacts.
// Index offsets, face tags, terrain and all other mesh ranges stay in place.
Report Convert(VegetationData& veg, std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
               MeshRange track, std::vector<uint8_t>& atlas, uint32_t rowsWide, uint32_t& rows);
}
