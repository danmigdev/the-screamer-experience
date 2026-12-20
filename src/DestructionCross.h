#pragma once

#include "DestructionCircuit.h"

namespace destruction
{
Circuit BuildCross(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                   std::vector<uint8_t>* atlas = nullptr);
}
