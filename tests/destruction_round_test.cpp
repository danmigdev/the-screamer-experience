// Synthetic fixed-step rounds, independent of the renderer and installed cars.
#include "CarCollision.h"
#include "DestructionRound.h"

#include <cassert>
#include <cmath>
#include <cstdio>

namespace
{
struct Match
{
    DestructionRound round;
    DestructionDamage damage;
    std::vector<CarBody> bodies;
    explicit Match(size_t count) : bodies(count)
    {
        damage.Reset(count);
        for (size_t i = 0; i < count; ++i)
        {
            auto& box = bodies[i].box;
            box.base = {float(i) * 5, 0, 0};
            box.right = {1, 0, 0};
            box.up = {0, 1, 0};
            box.fwd = {0, 0, 1};
        }
    }

    void Tick(const std::vector<unsigned>& crashes = {})
    {
        std::vector<ContactEvent> hits;
        for (auto i : crashes)
            hits.push_back({i, UINT32_MAX, {bodies[i].box.base.x, 0, 2}, {0, 0, -1}, 130, 78, 1});
        damage.Step(1.0f / 120, bodies, hits);
        round.Tick(damage, bodies.size());
    }

    void Start()
    {
        assert(round.Held() && round.Clock() == -3 && round.Result() == DestructionRound::kLive);
        for (unsigned i = 1; i < DestructionRound::kStartTicks; ++i) Tick();
        assert(round.Held() && std::fabs(round.Clock() + 1.0 / 120) < 1e-8);
        Tick();
        assert(!round.Held() && round.Clock() == 0 && !round.Over());
    }
};

void GridThrottle()
{
    Match m(2);
    const auto rev = [&](float throttle) {
        for (int step = 0; step < 90; ++step)
        {
            assert(m.round.Held());
            m.round.RevOnGrid(throttle, 1.f / 120);
            m.Tick();
        }
    };
    rev(0);
    assert(m.round.Rpm(0) == 0);
    rev(1);
    assert(m.round.Rpm(0) > 0.99f && m.round.Rpm(0) <= 1);
    rev(0);
    assert(m.round.Rpm(0) < 0.01f);
    rev(0.5f);
    assert(!m.round.Held() && std::abs(m.round.Rpm(0) - 0.5f) < 0.01f);
    for (int step = 0; step < 60; ++step)
    {
        m.round.RevOnGrid(1, 1.f / 120);
        const float rpm = m.round.Rpm(0.15f);
        m.Tick();
        assert(m.round.Rpm(0.15f) <= rpm && m.round.Rpm(0.15f) >= 0.15f);
    }
    assert(m.round.Rpm(0.15f) == 0.15f);
    m.round = {};
    assert(m.round.Held() && m.round.Rpm(0) == 0);
}

void Spectate()
{
    Match m(5);
    m.Start();
    m.round.Next(m.damage, m.bodies.size());
    assert(m.round.Focus() == 0);
    m.Tick({0, 1});
    assert(!m.round.Over() && m.round.Focus() == 2);
    m.round.Next(m.damage, m.bodies.size());
    assert(m.round.Focus() == 3);
    m.Tick({3});
    assert(m.round.Focus() == 4 && m.damage.Running() == 2);
    m.round.Next(m.damage, m.bodies.size());
    assert(m.round.Focus() == 2);
    m.Tick({2});
    assert(m.round.Over() && m.round.Result() == 4 && m.round.Focus() == 4);
    const double settled = m.round.Clock();
    m.Tick();
    assert(m.round.Clock() == settled && m.round.Result() == 4);
}

void SimultaneousAndRestart()
{
    Match m(2);
    m.Start();
    m.Tick({1, 0});
    assert(m.damage.Running() == 0 && m.round.Result() == DestructionRound::kDraw);
    m.round.Next(m.damage, m.bodies.size());
    assert(m.round.Over() && m.round.Focus() == 0);
    m.damage.Reset(2);
    m.round = {};
    m.Start();
    assert(m.damage.Running() == 2 && m.damage.Knockouts().empty());
    m.Tick({1});
    assert(m.round.Over() && m.round.Result() == 0 && m.round.Focus() == 0);

    Match grid(10);
    grid.Start();
    grid.Tick({9, 0, 7, 4, 5, 1, 8, 2, 3});
    assert(grid.round.Over() && grid.round.Result() == 6 && grid.round.Focus() == 6);
}
}

int main()
{
    GridThrottle();
    Spectate();
    SimultaneousAndRestart();
    std::puts("Destruction round checks passed");
}
