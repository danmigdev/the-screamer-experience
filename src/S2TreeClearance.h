#pragma once

#include "Common.h"

class CollisionWorld;
struct VegetationData;
struct Vertex;

namespace s2trees
{
// Once at load, after the track's collision grids are ready. Only the instance translations change.
size_t ClearRoad(VegetationData& veg, const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                 const std::vector<DirectX::XMFLOAT3>& line, const CollisionWorld& world);
}
