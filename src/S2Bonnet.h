#pragma once

#include "CarFinish.h"
#include "Scene.h"

#include <cmath>

namespace s2view
{
// Called on the unfitted S2 body only. A missing windscreen seam keeps the
// unlined shell out of the primary view. Never repurpose another draw's role.
inline void ShowBonnet(DrawItem& body, bool show, float seamZ)
{
    if (body.extra.x == carFinish::kS2Bonnet) body.extra = {};
    body.flags &= ~uint32_t(kDrawNoRaster);
    if (!show) return;
    if (body.extra.x != 0.0f || !std::isfinite(seamZ) || seamZ >= 0.0f)
    {
        body.flags |= kDrawNoRaster;
        return;
    }
    body.extra = {carFinish::kS2Bonnet, seamZ, 0.0f, 0.0f};
}
}
