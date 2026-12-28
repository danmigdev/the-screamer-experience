#pragma once

#include <DirectXMath.h>

#include <algorithm>
#include <cmath>
#include <optional>
#include <vector>

// The generic HUD fits the full racing line and uses the same scale for car positions.
struct HudTrackMap
{
    float minX, maxZ, left, top, scale;

    static std::optional<HudTrackMap> Fit(const std::vector<DirectX::XMFLOAT3>& line,
                                          float x, float y, float size)
    {
        if (line.empty() || !(size > 0.0f)) return std::nullopt;
        float x0 = line.front().x, x1 = x0, z0 = line.front().z, z1 = z0;
        for (const auto& p : line)
        {
            if (!std::isfinite(p.x) || !std::isfinite(p.z)) return std::nullopt;
            x0 = std::min(x0, p.x);
            x1 = std::max(x1, p.x);
            z0 = std::min(z0, p.z);
            z1 = std::max(z1, p.z);
        }
        const float extent = std::max(x1 - x0, z1 - z0);
        if (!(extent > 0.0f) || !std::isfinite(extent)) return std::nullopt;
        const float k = size / extent;
        if (!std::isfinite(k) || k <= 0.0f) return std::nullopt;
        return HudTrackMap{x0, z1, x + (size - (x1 - x0) * k) * 0.5f, y + (size - (z1 - z0) * k) * 0.5f, k};
    }

    DirectX::XMFLOAT2 Project(const DirectX::XMFLOAT3& p) const
    {
        return {left + (p.x - minX) * scale, top + (maxZ - p.z) * scale};
    }

    template<class Draw>
    void ForEachMarker(const std::vector<DirectX::XMFLOAT3>& cars, size_t follow, Draw draw) const
    {
        if (cars.empty()) return;
        // Match telemetry when the grid shrinks. Keep the followed marker visible at crossings.
        follow = std::min(follow, cars.size() - 1);
        auto marker = [&](size_t i) {
            const auto p = Project(cars[i]);
            if (std::isfinite(p.x) && std::isfinite(p.y)) draw(p, i == follow);
        };
        for (size_t i = cars.size(); i-- > 0;)
            if (i != follow) marker(i);
        marker(follow);
    }

    template<class Draw>
    void ForEachMarkerBox(const std::vector<DirectX::XMFLOAT3>& cars, size_t follow, float unit, Draw draw) const
    {
        if (!(unit > 0) || !std::isfinite(unit)) return;
        const float rival = 5 * unit;
        ForEachMarker(cars, follow, [&](DirectX::XMFLOAT2 p, bool followed) {
            const float r = followed ? 7 * unit : rival;
            draw(p.x - r, p.y - r, p.x + r, p.y + r, followed);
            // A subpixel border can disappear entirely between pixel centres.
            if (!followed || cars.size() == 1 || r - rival < 1.0f) return;

            // Reveal overlaps inside the followed marker without moving either car.
            // Leave a border and a centre dot in the followed colour.
            bool overlap = false;
            ForEachMarker(cars, follow, [&](DirectX::XMFLOAT2 q, bool selected) {
                if (selected) return;
                const float x0 = std::max(p.x, q.x) - rival, y0 = std::max(p.y, q.y) - rival;
                const float x1 = std::min(p.x, q.x) + rival, y1 = std::min(p.y, q.y) + rival;
                if (x0 >= x1 || y0 >= y1) return;
                draw(x0, y0, x1, y1, false);
                overlap = true;
            });
            if (overlap)
            {
                const float dot = 2 * unit;
                draw(p.x - dot, p.y - dot, p.x + dot, p.y + dot, true);
            }
        });
    }

    template<class Draw>
    void ForEachSegment(const std::vector<DirectX::XMFLOAT3>& line, Draw draw) const
    {
        const size_t step = std::max<size_t>(1, line.size() / 220);
        for (size_t i = 0; i < line.size(); i += step)
        {
            // A short final stride must still meet the first sampled point.
            const size_t next = i + step < line.size() ? i + step : 0;
            draw(Project(line[i]), Project(line[next]));
        }
    }
};
