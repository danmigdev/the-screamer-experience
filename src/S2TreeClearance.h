#pragma once

#include "Scene.h"

class CollisionWorld;
struct VegetationData;

namespace s2trees
{
// Only the raised end of a draped panel is over the driving corridor.
bool OverRoadEdge(const std::vector<DirectX::XMFLOAT3>& line, DirectX::XMFLOAT3 foot, DirectX::XMFLOAT3 tip);

// Once at load, after the track's collision grids are ready. Only the instance translations change.
size_t ClearRoad(VegetationData& veg, const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices,
                 const std::vector<DirectX::XMFLOAT3>& line, const CollisionWorld& world, MeshRange track = {},
                 size_t planted = 0);
}
