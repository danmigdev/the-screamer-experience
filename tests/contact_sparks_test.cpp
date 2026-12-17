#include "Effects.h"

#include <cassert>
#include <cmath>
#include <cstdio>

namespace
{
constexpr float dt = 1.0f / 60.0f;

struct Run
{
    Effects fx;
    TyreContact tyre;
    ContactEvent wall;
    double time = 0.0;

    Run(EffectsQuality quality, float wet, float side)
    {
        fx.InitParticles();
        fx.settings.quality = quality;
        fx.SetWetness(wet);
        tyre.normal = {0, 1, 0};
        tyre.heading = {0, 0, 1};
        tyre.velocity = {0, 0, 25};
        wall.type = 1;
        wall.position = {side, 0.5f, 4};
        wall.normal = {-side, 0, 0};
        wall.relSpeed = 6;
        wall.impulse = 5;
    }

    void Step(const std::vector<ContactEvent>& contacts, float step = dt)
    {
        time += step;
        fx.Update(step, time, {tyre}, {}, contacts, {}, CameraState{}, 0);
    }

    void Separate()
    {
        const auto count = fx.Stats().sparks;
        for (int i = 0; i < 75; ++i) Step({});
        assert(fx.Stats().sparks == count && fx.Sparks().empty());
    }
};

uint64_t Hit(EffectsQuality quality, float wet, float side)
{
    Run run(quality, wet, side);
    run.tyre.velocity.x = side * 18;
    run.Step({run.wall});
    const auto& stats = run.fx.Stats();
    assert(stats.sparksByKind[1] > 0 && stats.glowsByKind[1] == 1);
    assert(run.fx.Sparks().size() == stats.sparksByKind[1] + 1);
    for (const auto& spark : run.fx.Sparks())
    {
        const float gap = side * (side - spark.head.x);
        assert(gap >= 0.0f && gap < 0.12f && spark.intensity > 0);
        assert(side * (spark.head.x - spark.tail.x) <= 0.00001f);
    }
    const auto count = stats.sparks;
    run.Step({run.wall}, 0.0f);
    assert(stats.sparks == count && stats.glows == 1);
    run.Separate();
    return count;
}

uint64_t Scrape(EffectsQuality quality, float wet)
{
    Run run(quality, wet, 1);
    run.wall.type = 2;
    run.tyre.velocity.x = 18;
    run.wall.relSpeed = run.wall.impulse = 0;
    for (int i = 0; i < 60; ++i)
    {
        run.Step({run.wall});
        if (i == 29) assert(run.fx.Stats().sparksByKind[3] > 0);
        for (const auto& spark : run.fx.Sparks()) assert(spark.head.x <= run.wall.position.x);
    }
    const auto& stats = run.fx.Stats();
    assert(stats.glowsByKind[1] == 0 && stats.sparksByKind[3] == stats.sparks);
    assert(!run.fx.Sparks().empty());
    run.Separate();
    return stats.sparks;
}
} // namespace

int main()
{
    for (const auto q : {EffectsQuality::Low, EffectsQuality::High})
    {
        const auto dry = Hit(q, 0, -1);
        assert(Hit(q, 0, 1) == dry && Hit(q, 1, 1) < dry);
        assert(Scrape(q, 1) < Scrape(q, 0));
    }

    Run run(EffectsQuality::High, 0, 1);
    run.wall.relSpeed = 0.5f;
    run.wall.impulse = 0.2f;
    run.Step({run.wall});
    run.wall.type = 2;
    run.tyre.velocity = {};
    for (int i = 0; i < 10; ++i) run.Step({run.wall});
    run.tyre.velocity.z = 24;
    run.wall.carA = 1; // Another car's speed cannot turn a resting contact into a scrape.
    run.Step({run.wall});
    assert(run.fx.Sparks().empty());

    run.wall.carA = 0;
    run.wall.carB = 1;
    run.wall.type = 0;
    run.wall.relSpeed = 6;
    run.Step({run.wall});
    assert(run.fx.Sparks().empty());
    run.wall.relSpeed = 20;
    run.Step({run.wall});
    assert(run.fx.Stats().sparksByKind[0] > 0 && run.fx.Stats().sparksByKind[1] == 0);
    std::puts("Contact sparks passed");
}
