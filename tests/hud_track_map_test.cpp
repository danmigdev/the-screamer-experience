#include "HudTrackMap.h"

#include <cassert>
#include <cstdio>
#include <limits>

using DirectX::XMFLOAT2;
using DirectX::XMFLOAT3;

static bool Same(XMFLOAT2 a, XMFLOAT2 b)
{
    return std::abs(a.x - b.x) < 0.001f && std::abs(a.y - b.y) < 0.001f;
}

static void CheckWrap(size_t count, size_t stride)
{
    std::vector<XMFLOAT3> line;
    for (size_t i = 0; i < count; ++i)
    {
        const float angle = 2.0f * DirectX::XM_PI * float(i) / float(count);
        line.emplace_back(std::cos(angle), 0.0f, std::sin(angle));
    }
    const auto map = HudTrackMap::Fit(line, 0, 0, 100);
    assert(map);
    size_t i = 0;
    XMFLOAT2 end = map->Project(line.front());
    map->ForEachSegment(line, [&](XMFLOAT2 a, XMFLOAT2 b) {
        assert(i < count && Same(a, end) && Same(a, map->Project(line[i])));
        end = b;
        i += stride;
    });
    assert(i >= count && Same(end, map->Project(line.front())));
}

static void CheckCrossing(float width, float height)
{
    // Both branches cross the same screen point at different heights.
    std::vector<XMFLOAT3> line{{-10, 0, -5}, {-5, 0, -2.5f}, {0, 0, 0}, {5, 0, 2.5f}, {10, 0, 5},
                               {10, 8, -5}, {5, 8, -2.5f}, {0, 8, 0}, {-5, 8, 2.5f}, {-10, 8, 5}};
    const float s = height / 900.0f, x = 24 * s, size = 230 * s, y = height - x - size;
    const auto map = HudTrackMap::Fit(line, x, y, size);
    assert(map);
    assert(Same(map->Project(line[0]), {x, y + 0.75f * size}));
    assert(Same(map->Project(line[4]), {x + size, y + 0.25f * size}));
    assert(Same(map->Project(line[2]), {x + size / 2, y + size / 2}));
    assert(Same(map->Project(line[7]), map->Project(line[2])));
    const auto player = map->Project({5, 0, 2.5f}), rival = map->Project({5, 8, -2.5f});
    assert(player.x == rival.x && player.y < rival.y);
    std::vector<XMFLOAT3> cars{line[2], line[3], line[7]};
    auto checkMarkers = [&](size_t follow, const std::vector<size_t>& order, bool highlight = true) {
        size_t n = 0;
        map->ForEachMarker(cars, follow, [&](XMFLOAT2 pos, bool followed) {
            assert(n < order.size() && Same(pos, map->Project(cars[order[n]])));
            assert(followed == (highlight && n + 1 == order.size()));
            ++n;
        });
        assert(n == order.size());
    };
    checkMarkers(0, {2, 1, 0});
    checkMarkers(1, {2, 0, 1});
    checkMarkers(2, {1, 0, 2}); // Slot zero overlaps the followed car.
    cars.pop_back();
    checkMarkers(2, {0, 1}); // Telemetry clamps the previous focus to the shorter grid.
    cars[1].x = std::numeric_limits<float>::quiet_NaN();
    checkMarkers(1, {0}, false);
    cars.pop_back();
    checkMarkers(0, {0});
    cars.clear();
    checkMarkers(0, {});
    for (const auto& p : line)
    {
        const auto q = map->Project(p);
        assert(q.x >= 0 && q.x <= width && q.y >= 0 && q.y <= height);
    }
    const auto forward = line;
    std::reverse(line.begin() + 1, line.end());
    const auto reverse = HudTrackMap::Fit(line, x, y, size);
    assert(reverse);
    size_t i = 0;
    reverse->ForEachSegment(line, [&](XMFLOAT2 a, XMFLOAT2 b) {
        assert(Same(a, map->Project(forward[(line.size() - i) % line.size()])));
        assert(Same(b, map->Project(forward[line.size() - 1 - i])));
        ++i;
    });
    assert(i == line.size());
}

int main()
{
    CheckWrap(440, 2);
    CheckWrap(441, 2); // Last sample 440 must connect to 0.
    CheckWrap(661, 3);
    CheckWrap(662, 3);
    CheckCrossing(640, 480);
    CheckCrossing(1920, 1080);
    std::vector<XMFLOAT3> line(12, {2, 0, 4});
    line.back().y = 7;
    assert(!HudTrackMap::Fit(line, 0, 0, 100));
    line.back().z = 14;
    const auto straight = HudTrackMap::Fit(line, 0, 0, 100);
    assert(straight && Same(straight->Project(line.front()), {50, 100}));
    assert(!HudTrackMap::Fit(line, 0, 0, 0));
    line[1].x = std::numeric_limits<float>::quiet_NaN();
    assert(!HudTrackMap::Fit(line, 0, 0, 100));
    std::puts("HUD track map crossings, markers, heading, wrap and projection passed");
    return 0;
}
