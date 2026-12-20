#include "DestructionGrid.h"

#include <algorithm>
#include <cmath>

namespace destruction
{
DirectX::XMFLOAT3 ClampToArena(DirectX::XMFLOAT3 point, float radius, float inset)
{
    const double limit = std::max(0.0, double(radius) - std::max(0.0, double(inset)));
    const double distance = std::hypot(double(point.x), double(point.z));
    if (distance > limit)
    {
        const double scale = limit / distance;
        point.x = float(point.x * scale);
        point.z = float(point.z * scale);
    }
    return point;
}

bool BuildGrid(const std::vector<GridFootprint>& cars, float radius, uint32_t seed, uint32_t match,
               std::vector<GridPose>& out, float cameraBack)
{
    out.clear();
    if (cars.size() < 2 || cars.size() > UINT32_MAX || !std::isfinite(radius) || radius <= 0 ||
        !std::isfinite(cameraBack) || cameraBack < 0) return false;

    // Reserve the largest swept circle in every slot. The whole approach
    // stays in the clear disc even if a driver turns away on the start tick.
    double reach = 0;
    for (const auto& car : cars)
    {
        if (!std::isfinite(car.halfWidth) || !std::isfinite(car.halfLength) ||
            car.halfWidth <= 0 || car.halfLength <= 0) return false;
        reach = std::max(reach, std::hypot(double(car.halfWidth), double(car.halfLength)));
    }
    constexpr double clearance = 0.75; // metres beyond the body or trailing eye
    const double ring = radius - clearance - std::max(reach, double(cameraBack));
    const auto count = unsigned(cars.size());
    const double step = 2.0 * 3.14159265358979323846 / count;
    // Half the shortest centre chord is the free radius of a starting
    // slot. The lanes intentionally converge inside the central clash.
    if (ring * std::sin(step * 0.5) <= reach + clearance) return false;

    const uint64_t first = (uint64_t(seed) + match) % count;
    out.reserve(count);
    for (unsigned i = 0; i < count; ++i)
    {
        const auto slot = unsigned((first + i) % count);
        const double x = std::sin(step * slot), z = std::cos(step * slot);
        out.push_back({{float(x * ring), 0.0f, float(z * ring)}, {float(-x), 0.0f, float(-z)}, slot});
    }
    return true;
}
}
