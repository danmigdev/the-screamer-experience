#pragma once

#include <DirectXMath.h>

#include <algorithm>
#include <cmath>
#include <vector>

// The collision world contains roofs as well as bridge decks and signs.
// Keep samples of long covered stretches, then test the actual body at
// each portal. This works for reversed laps, replay seeks and backing up.
class TunnelLighting
{
    using Point = DirectX::XMFLOAT3;
    std::vector<Point> road_;

public:
    template<class Position, class Covered>
    void Build(float length, Position position, Covered covered)
    {
        road_.clear();
        constexpr float kSampleSpacing = 2.0f, kMinSpan = 50.0f;
        if (length < kMinSpan || !std::isfinite(length) || length > 1.0e6f) return;
        const size_t count = size_t(std::ceil(length / kSampleSpacing));
        const float step = length / float(count);
        // Start after an open point so a roof across the lap seam
        // belongs to a single run. An entirely covered lap works too.
        size_t start = 0;
        while (start < count && covered(position(float(start) * step))) ++start;
        size_t begin = 0;
        for (size_t i = 1; i <= count; ++i)
        {
            const Point p = position(float((start + i) % count) * step);
            if (covered(p)) road_.push_back(p);
            else
            {
                if (float(road_.size() - begin) * step < kMinSpan) road_.resize(begin);
                begin = road_.size();
            }
        }
    }

    template<class Covered>
    bool Inside(const Point& pos, const Point& fwd, float halfLength, Covered covered) const
    {
        if (road_.empty()) return false;
        // The entire car has to clear the portal before its lights go out.
        for (float offset : {0.0f, halfLength, -halfLength})
        {
            const Point p(pos.x + offset * fwd.x, pos.y + offset * fwd.y, pos.z + offset * fwd.z);
            if (!covered(p)) continue;
            for (const Point& r : road_)
            {
                const float dx = p.x - r.x, dz = p.z - r.z;
                if (dx * dx + dz * dz <= 24.0f * 24.0f && std::fabs(p.y - r.y) < 3.0f) return true;
            }
        }
        return false;
    }
};
