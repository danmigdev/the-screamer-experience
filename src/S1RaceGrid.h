#pragma once

#include <cstddef>
#include <vector>

namespace s1car
{
// CARDAT pairs automatic and manual entries for each regular body. The final
// body has one automatic entry, available after the car award.
constexpr int kModels = 7;
constexpr int kSpecialModel = kModels - 1;
constexpr int kFreshCars = 2 * kSpecialModel;

// The extra difficulty replaces every rival, regardless of the player's
// separate car award. A solo run keeps the entire model list for its ghost.
inline std::vector<size_t> RivalGrid(size_t cars, size_t playerSlot, size_t playerModel, char difficulty)
{
    if (difficulty != 'E' || cars < 2 || playerSlot >= cars) return {};
    std::vector<size_t> order(cars, kSpecialModel);
    order[playerSlot] = playerModel;
    return order;
}
} // namespace s1car
