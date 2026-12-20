#pragma once

#include "DestructionStadium.h"

namespace destruction
{
constexpr float kBowlRadius = 74.0f;
constexpr float kBowlGridRadius = kBowlRadius;

// Continuous profile in metres. Use the actual triangle query for exact contacts.
float BowlHeight(float distance);

Stadium BuildBowl(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                  std::vector<uint8_t>* atlas = nullptr);
}
