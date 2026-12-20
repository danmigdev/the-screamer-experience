#pragma once

#include "Scene.h"

#include <algorithm>
#include <cmath>
#include <vector>

namespace frontLamp
{
// When both estimates hit the radius limit, a white number or pale paint
// can have more weight than the lenses themselves.
constexpr float kMaxRadius = 0.3f;
template<class Spot>
bool Overwide(const std::vector<Spot>& lamps)
{
    return lamps.size() == 2 && lamps[0].size == kMaxRadius && lamps[1].size == kMaxRadius;
}

// Look for the brightest neutral cores either side of the centre artwork.
// In the absence of lit cores, dim glass is credible only on upright outer
// faces, away from highlights on the painted bonnet and coloured indicators.
inline bool Matches(LampLens panel, float lateral, float forward, float darkest, float brightest)
{
    if (panel == LampLens::Core) return lateral > 0.4f && darkest >= 0.95f;
    return panel == LampLens::Glass && lateral > 0.6f && forward > 0.8f &&
           darkest >= 0.4f && brightest - darkest < 0.1f;
}

template<class Spot>
bool CompactPair(const std::vector<Spot>& lamps)
{
    if (lamps.size() != 2) return false;
    const auto& a = lamps[0];
    const auto& b = lamps[1];
    const float tolerance = std::min(a.size, b.size);
    return std::max(a.size, b.size) < kMaxRadius && std::fabs(a.size - b.size) < tolerance &&
           std::fabs(a.pos.x + b.pos.x) < tolerance && std::fabs(a.pos.y - b.pos.y) < tolerance &&
           std::fabs(a.pos.z - b.pos.z) < tolerance;
}

template<class Spot, class Measure>
void Refine(std::vector<Spot>& lamps, Measure&& measure)
{
    if (!Overwide(lamps)) return;
    for (auto panel : {LampLens::Core, LampLens::Glass})
    {
        auto pair = measure(panel);
        if (pair.empty()) continue;
        // A single core or a mismatched pair makes the result ambiguous.
        // Look for dim glass only when both sides lack bright cores.
        if (!CompactPair(pair)) return;
        for (Spot& spot : pair) spot.lens = panel;
        lamps.swap(pair);
        return;
    }
}
}
