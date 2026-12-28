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

static void CheckMarkerOverlap(float height)
{
    const float unit = height / 900;
    const HudTrackMap map{0, 0, 0, 0, unit};
    std::vector<XMFLOAT3> cars{{40, 0, -40}, {40, 8, -40}, {100, 0, -70}};
    // Sample the topmost colour with the same draw order as the fallback HUD.
    auto colour = [&](size_t follow, float x, float y) {
        int result = 0;
        map.ForEachMarkerBox(cars, follow, unit, [&](float x0, float y0, float x1, float y1, bool focused) {
            assert(x0 < x1 && y0 < y1);
            if (x * unit >= x0 && x * unit < x1 && y * unit >= y0 && y * unit < y1)
                result = focused ? 2 : 1;
        });
        return result;
    };
    for (size_t focus : {0, 1})
    {
        assert(colour(focus, 40, 40) == 2);
        assert(colour(focus, 43, 40) == 1);
        assert(colour(focus, 46, 40) == 2);
        assert(colour(focus, 48, 40) == 0);
        assert(colour(focus, 100, 70) == 1);
    }
    // Only the side occupied by the rival may show through.
    cars[1].x = 47;
    assert(colour(0, 37, 40) == 2 && colour(0, 43, 40) == 1);
    assert(colour(0, 46, 40) == 2 && colour(0, 48, 40) == 1);
    assert(colour(1, 44, 40) == 1 && colour(1, 50, 40) == 2);
    cars.pop_back();
    assert(colour(2, 44, 40) == 1 && colour(2, 47, 40) == 2);
    cars[1].x = std::numeric_limits<float>::quiet_NaN();
    assert(colour(0, 43, 40) == 2 && colour(1, 40, 40) == 1);
    cars.pop_back();
    assert(colour(0, 43, 40) == 2);
    cars.clear();
    assert(colour(0, 40, 40) == 0);
}

static void CheckSmallViewport(float height, XMFLOAT3 at, XMFLOAT2 centre)
{
    const float unit = height / 900, margin = 24 * unit, size = 230 * unit;
    const auto map = HudTrackMap::Fit({{0, 0, 0}, {230, 0, 230}}, margin, height - margin - size, size);
    assert(map && Same(map->Project(at), centre));
    // At an integer screen coordinate the four nearest samples are half a pixel away.
    for (float dx : {-0.5f, 0.5f})
        for (float dy : {-0.5f, 0.5f})
        {
            bool red = false;
            map->ForEachMarkerBox({at, at}, 0, unit, [&](float x0, float y0, float x1, float y1, bool focused) {
                if (centre.x + dx >= x0 && centre.x + dx < x1 && centre.y + dy >= y0 && centre.y + dy < y1)
                    red = focused;
            });
            assert(red);
        }
}

int main()
{
    CheckWrap(440, 2);
    CheckWrap(441, 2); // Last sample 440 must connect to 0.
    CheckWrap(661, 3);
    CheckWrap(662, 3);
    CheckCrossing(640, 480);
    CheckCrossing(1920, 1080);
    CheckMarkerOverlap(480);
    CheckMarkerOverlap(1080);
    CheckSmallViewport(180, {76, 0, 176}, {20, 140});
    CheckSmallViewport(240, {51, 0, 171}, {20, 188});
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
