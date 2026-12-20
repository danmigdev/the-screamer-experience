#include "DestructionGrid.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <limits>

namespace
{
using namespace destruction;
using DirectX::XMFLOAT3;
int failures = 0;

void Check(bool ok, const char* message)
{
    if (ok) return;
    if (failures++ < 10) std::fprintf(stderr, "Grid: %s\n", message);
}

float Distance(XMFLOAT3 a, XMFLOAT3 b = {0, 0, 0})
{
    return std::hypot(a.x - b.x, a.z - b.z);
}

void CheckStarts(std::vector<GridFootprint> cars)
{
    constexpr float radius = 52.0f, camera = 11.0f;
    std::vector<GridPose> poses, retry;
    std::vector<bool> visited(cars.size(), false);
    const double angle = 2.0 * 3.14159265358979323846 / double(cars.size());
    for (unsigned match = 0; match < cars.size(); ++match)
    {
        const bool ok = BuildGrid(cars, radius, UINT32_MAX, match, poses, camera);
        Check(ok && poses.size() == cars.size(), "field size");
        if (!ok || poses.size() != cars.size()) return;
        Check(BuildGrid(cars, radius, UINT32_MAX, match, retry, camera), "retry");
        if (retry.size() != poses.size()) return;
        const float ring = Distance(poses.front().position);
        Check(ring + camera < radius, "chase eye clearance");
        Check(!visited.at(poses.front().slot), "rotating start slot");
        visited[poses.front().slot] = true;
        for (size_t i = 0; i < cars.size(); ++i)
        {
            const auto& pose = poses[i];
            const auto p = pose.position, f = pose.forward;
            const auto next = poses[(i + 1) % poses.size()].position;
            Check(pose.slot == retry[i].slot && Distance(p, retry[i].position) == 0 &&
                  Distance(f, retry[i].forward) == 0, "same seed and match must reproduce the start");
            Check(p.y == 0 && f.y == 0 && std::abs(Distance(f) - 1) < 1e-6f, "level, unit forward");
            Check(std::abs(Distance(p) - ring) < 1e-5f, "same charge distance");
            Check(std::abs(Distance(p, next) - 2 * ring * std::sin(angle / 2)) < 1e-5, "even angular interval");
            Check(Distance({p.x + ring * f.x, 0, p.z + ring * f.z}) < 1e-5f, "faces centre");
            for (size_t j = 0; j < i; ++j)
                Check(Distance(p, poses[j].position) > std::hypot(cars[i].halfWidth, cars[i].halfLength) +
                      std::hypot(cars[j].halfWidth, cars[j].halfLength), "no overlapping footprints");
            for (int step = 0; step <= 16; ++step)
                for (float right : {-cars[i].halfWidth, cars[i].halfWidth})
                    for (float end : {-cars[i].halfLength, cars[i].halfLength})
                    {
                        const float t = ring * float(step) / 16 + end;
                        const XMFLOAT3 corner = {p.x + f.x * t + f.z * right, 0, p.z + f.z * t - f.x * right};
                        Check(Distance(corner) < radius, "swept corner stays on the floor");
                    }
        }
        std::rotate(cars.begin(), cars.begin() + 1, cars.end());
    }
}
}

int main()
{
    CheckStarts({{1, 2}, {1, 2}});
    CheckStarts(std::vector<GridFootprint>(10, {1, 2}));
    CheckStarts({{1, 2}, {0.8f, 1.8f}, {1.5f, 3}, {1.1f, 2.2f}, {1.2f, 2.1f}});
    std::vector<GridPose> poses;
    const std::vector<GridFootprint> cars(2, {1, 2});
    Check(BuildGrid(cars, 30, 0, 0, poses) && poses.front().slot == 0, "first seed");
    Check(BuildGrid(cars, 30, 1, 0, poses) && poses.front().slot == 1, "other seed");
    Check(!BuildGrid(cars, 10, 0, 0, poses) && poses.empty(), "no partial start on insufficient camera room");
    Check(!BuildGrid(std::vector<GridFootprint>(20, {1, 2}), 17, 0, 0, poses), "overcrowded ring");
    Check(!BuildGrid({{1, 2}}, 30, 0, 0, poses), "no solo start");
    Check(!BuildGrid({}, 30, 0, 0, poses), "no empty start");
    for (float bad : {-1.0f, std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::infinity()})
    {
        Check(!BuildGrid({{1, bad}, {1, 2}}, 30, 0, 0, poses), "invalid footprint");
        Check(!BuildGrid(cars, bad, 0, 0, poses), "invalid arena");
        Check(!BuildGrid(cars, 30, 0, 0, poses, bad), "invalid trailing eye");
    }
    const auto eye = ClampToArena({6, 3, 8}, 6, 1);
    Check(eye.x == 3 && eye.y == 3 && eye.z == 4, "radial camera projection");
    Check(Distance(ClampToArena({1, 2, 0}, 6, 7)) == 0, "no space beyond centre");
    Check(Distance(ClampToArena({0, 2, 1}, 6)) == 1, "unobstructed eye");
    std::printf("Destruction grid: %d failures\n", failures);
    return failures ? 1 : 0;
}
