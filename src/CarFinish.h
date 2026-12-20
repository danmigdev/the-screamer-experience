#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace carFinish
{
#include "../shaders/FinishRoles.hlsli"

enum class Request : uint8_t { Automatic, Preview, Disabled };

// These markers come from our reconstruction and mirror stages. Keep the eligibility
// with the loaded model when its slot is swapped, including the second paint.
inline bool SupportedShell(uint32_t owner, float revision)
{
    // The other body adapters retain each original rim and pivot.
    // These tags are accepted only alongside the matching contact part.
    if (owner > 0 && owner < 16) return revision == -9.0f || revision == -10.0f;
    return owner == 0 && (revision == -5.0f || revision == -6.0f ||
                          revision == -7.0f || revision == -8.0f ||
                          revision == -11.0f || revision == -12.0f ||
                          revision == -13.0f || revision == -14.0f ||
                          revision == -15.0f || revision == -16.0f);
}

// A valid two-lens nose and a full set of physical tyres provide the dimensions
// used by the shaders. Reject missing inputs rather than guessing a size.
template<class Model>
bool Ready(const Model& m)
{
    if (!m.finishCandidate || !m.body.indexCount || !m.glass.indexCount ||
        !(m.cabin.y > m.cabin.x) || !std::isfinite(m.cabin.y - m.cabin.x) || m.heads.size() != 2)
        return false;
    for (const auto& head : m.heads)
        if (!FinishShell(kFinishShell - head.size) || !(head.pos.y > 0.0f) ||
            !std::isfinite(head.pos.x + head.pos.y + head.pos.z))
            return false;
    return m.heads.front().pos.x * m.heads.back().pos.x < 0.0f &&
           std::count_if(m.wheels.begin(), m.wheels.end(), [](const auto& w) {
               return !w.spins && !w.smoke && w.radius > 0.0f && w.treadWidth > 0.0f &&
                      std::isfinite(w.radius + w.treadWidth);
           }) == 4;
}

// The staged body-only exports also carry a separate contact draw. Keep
// automatic detail for the fitted generation and preview earlier HD shells
// only on request.
template<class Model>
const char* SkipReason(Request request, const Model& m, bool hasHdBody, bool fitted)
{
    if (request == Request::Disabled) return "disabled";
    if (!m.finishCandidate) return "unsupported-shell";
    if (request == Request::Automatic && !m.contactShell.indexCount) return "legacy-shell";
    if (request == Request::Automatic && !fitted) return "missing-fitted-cabin";
    if (!hasHdBody) return "missing-HD-body";
    if (!Ready(m)) return "incomplete-geometry";
    return nullptr;
}

template<class Model>
bool FinishWheels(bool active, const Model& m)
{
    // The other adapters keep the original rim artwork in every paint.
    return active && m.reconstructed;
}
}
