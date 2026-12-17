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

struct GridEntry
{
    size_t model;
    bool alternate;
};

// Deal the ordinary row in order, omitting only the player's exact entry.
// The other paint of the same model can race alongside it. The extra
// difficulty replaces every rival, regardless of the player's car award.
inline std::vector<GridEntry> RivalGrid(size_t cars, size_t playerSlot, size_t playerModel,
                                       char difficulty, bool manual = false)
{
    if (difficulty < 'A' || difficulty > 'E' || cars < 2 || cars > kFreshCars || playerSlot >= cars ||
        playerModel > kSpecialModel || (manual && playerModel == kSpecialModel)) return {};
    std::vector<GridEntry> order;
    const size_t selected = 2 * playerModel + size_t(manual);
    size_t next = 0;
    for (size_t slot = 0; slot < cars; ++slot)
    {
        if (slot == playerSlot) order.push_back({playerModel, manual});
        else if (difficulty == 'E') order.push_back({kSpecialModel, false});
        else
        {
            if (next == selected) ++next;
            order.push_back({next / 2, next % 2 != 0});
            ++next;
        }
    }
    return order;
}
} // namespace s1car
