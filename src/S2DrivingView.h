#pragma once

#include "Cockpit.h"

namespace s2view
{
struct Canopy;
struct Instruments;

// Build in the body's own coordinate system so head motion, bonnets and trim
// all use the same transform as the selected car.
CockpitModel Build(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                   const Canopy& glass, const Instruments& instruments);

// Called immediately after the rim so both gloves can share its transform.
void AddDriver(CockpitModel& model, std::vector<Vertex>& vertices,
               std::vector<uint32_t>& indices, const Canopy& glass, float radius);
}
