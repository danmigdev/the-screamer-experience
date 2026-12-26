#pragma once

#include "Cockpit.h"

namespace s2view
{
// Original interior for installed S2 scenes without fitted cockpit parts.
CockpitModel Build(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices);
DirectX::XMFLOAT4X4 Frame(const DrawItem& body, CabinSeat seat);
}
