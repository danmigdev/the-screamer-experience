#include "DestructionAI.h"
#include <CarCollision.h>
#include "DestructionDamage.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace
{
using namespace destruction;
using V = DirectX::XMFLOAT2;
constexpr float dt = 1.0f / 60.0f;

void Check(bool ok, const char* message)
{
    if (!ok)
    {
        std::fprintf(stderr, "Destruction opponent failure: %s\n", message);
        std::exit(1);
    }
}

CarBody Car(float x, float z, V velocity = {}, V forward = {0, 1})
{
    CarBody body;
    body.box.base = {x, 0, z};
    body.box.right = {forward.y, 0, -forward.x};
    body.box.fwd = {forward.x, 0, forward.y};
    body.box.up = {0, 1, 0};
    body.box.halfW = 1;
    body.box.halfL = 2;
    body.vel = velocity;
    return body;
}

struct Test
{
    OpponentAI ai;
    DestructionDamage damage;
    std::vector<CarBody> bodies;
    std::vector<Control> outputs;

    explicit Test(std::vector<CarBody> input) : bodies(std::move(input)) { Reset(1); }
    void Reset(uint32_t seed)
    {
        ai.Reset(bodies.size(), seed);
        damage.Reset(bodies.size());
    }
    void Hit(uint32_t slot, float speed)
    {
        ContactEvent hit;
        hit.carA = slot;
        hit.type = 1;
        hit.normal = {-1, 0, 0};
        hit.position = bodies[slot].box.base;
        hit.position.x += 1;
        hit.relSpeed = speed;
        damage.Step(dt, bodies, {hit});
    }
    void Tick(float seconds = 2.0f, const std::vector<Gate>* gates = nullptr)
    {
        ai.Decide(dt, seconds, bodies, damage, 40, outputs, gates);
        Check(outputs.size() == bodies.size(), "one control per slot");
        for (const auto& c : outputs)
            Check(std::abs(c.throttle) <= 1 && c.brake >= 0 && c.brake <= 1 && std::abs(c.steer) <= 1,
                  "controls in ordinary player range");
    }
};

void GridAndParity()
{
    std::vector<CarBody> grid;
    for (int i = 0; i < 8; ++i)
    {
        const float angle = float(i) * 0.78539816f;
        const float x = std::sin(angle), z = std::cos(angle);
        grid.push_back(Car(32 * x, 32 * z, {}, {-x, -z}));
    }
    Test t(grid);
    for (uint32_t seed : {3u, 13u, 84u})
    {
        t.Reset(seed);
        t.Tick(-0.2f);
        for (const auto& control : t.outputs) Check(control.throttle == 0, "no early launch");
        t.Tick(0);
        std::vector<int> targets;
        for (size_t i = 0; i < grid.size(); ++i)
        {
            const auto& c = t.outputs[i];
            Check(c.throttle == 1 && !c.brake && std::abs(c.steer) < 0.001f, "equal charge toward centre");
            const auto& plan = t.ai.Get(i);
            Check(plan.action == Action::Charge && plan.target != int(i) && plan.target >= 0, "live target");
            targets.push_back(plan.target);
        }
        Check(std::count(targets.begin(), targets.end(), 0) < 4, "opponents attack one another");
        t.Reset(seed);
        t.Tick(0);
        for (size_t i = 0; i < grid.size(); ++i)
            Check(t.ai.Get(i).target == targets[i], "seeded restart");
    }

    for (size_t slot = 0; slot < 3; ++slot)
    {
        std::vector<CarBody> body(3);
        body[slot] = Car(0, 0);
        body[(slot + 1) % 3] = Car(0, 10);
        body[(slot + 2) % 3] = Car(0, -19);
        Test swap(body);
        swap.Tick();
        Check(swap.ai.Get(slot).target == int((slot + 1) % 3), "reachable stationary opponent after slot rotation");
    }
}

void PursuitAndRisk()
{
    Test t({Car(0, 0), Car(0, 22, {8, 0}, {1, 0})});
    t.Tick();
    Check(t.ai.Get(0).action == Action::Attack && t.outputs[0].steer > 0.3f, "lead crossing vehicle to right");
    t.bodies[1].vel.x = -8;
    t.Tick();
    Check(t.outputs[0].steer < -0.3f, "reassess changing trajectory");
    t.bodies = {Car(0, 0, {0, 12}), Car(0, 15, {0, -10}, {0, -1})};
    t.Tick();
    Check(t.ai.Get(0).action == Action::Attack, "healthy commitment");
    t.Hit(0, 70);
    t.Tick();
    Check(t.ai.Get(0).action == Action::Evade && std::abs(t.outputs[0].steer) > 0.5f, "damaged driver dodges");
    Test approach({Car(0, 0), Car(0, 13, {0, -18}, {0, -1})});
    approach.Tick();
    Check(approach.ai.Get(0).action == Action::Evade, "stationary driver can avoid charge");
}

void Disengage()
{
    Test t({Car(0, 0), Car(0, 9), Car(0, 19), Car(12, 19)});
    t.Tick();
    Check(t.ai.Get(0).target == 1, "initial clear route");
    t.Hit(1, 130);
    t.Tick();
    Check(t.ai.Get(1).action == Action::Disabled && t.outputs[1].throttle == 0, "disabled driver remains disabled");
    Check(t.ai.Get(0).target == 3, "switch to reachable target beyond wreck");
    t.Hit(3, 130);
    t.Tick();
    Check(t.ai.Get(0).target == 2 && std::abs(t.outputs[0].steer) > 0.1f, "detour around a wreck");
    int start = -1, end = -1;
    for (int i = 0; i < 240; ++i)
    {
        t.Tick();
        if (start < 0 && t.ai.Get(0).action == Action::Recover)
        {
            Check(t.outputs[0].throttle < 0, "back away from blockage");
            start = i;
        }
        if (start >= 0 && t.ai.Get(0).action == Action::Attack)
        {
            end = i;
            break;
        }
    }
    Check(start >= 0 && start < 60 && end > start && end - start < 120, "bounded blocked-route recovery");
    Check(t.damage.Running() == 2, "stuck drivers stay in contention");
    std::printf("Obstruction: reverse after %.2f s, attack again after %.2f s\n", dt * start, dt * end);
}

void BoundaryAndDuel()
{
    Test opening({Car(0, -32), Car(0, 32, {}, {0, -1})});
    unsigned slots = 0, sides = 0;
    for (uint32_t seed = 0; seed < 16; ++seed)
    {
        opening.Reset(seed);
        opening.Tick(0);
        Check(opening.outputs[0].throttle == 1 && opening.outputs[1].throttle == 1, "simultaneous duel launch");
        opening.Tick(1);
        const bool first = opening.ai.Get(0).action == Action::Evade;
        Check(first != (opening.ai.Get(1).action == Action::Evade), "only one driver feints");
        const auto turn = opening.outputs[first ? 0 : 1].steer;
        Check(std::abs(turn) > 0.5f, "leave the line of the duel charge");
        slots |= first ? 1u : 2u;
        sides |= turn < 0 ? 1u : 2u;
    }
    Check(slots == 3 && sides == 3, "seed changes both the role and turn direction");
    Test t({Car(0, 30, {0, 20}), Car(4, 0)});
    t.Tick();
    Check(t.ai.Get(0).action == Action::Reposition && t.outputs[0].brake == 1, "brake before arena wall");
    t.bodies[0] = Car(0, 38);
    t.Tick();
    Check(t.ai.Get(0).action == Action::Recover && t.outputs[0].throttle < 0, "reverse at wall");
    t.Reset(21);
    t.bodies = {Car(0, 0, {0, 16}), Car(0, -12, {0, 16})};
    int circle = 0;
    while (circle < 540)
    {
        t.Tick();
        if (t.ai.Get(0).action == Action::Reposition) break;
        ++circle;
    }
    Check(circle < 540 && t.outputs[0].brake > 0, "break prolonged circle");
    t.bodies[0].vel.y = 8;
    t.Tick();
    Check(t.ai.Get(0).action == Action::Recover, "build distance for next attack");
}

void Route()
{
    Test t({Car(0, 0), Car(1, -3), Car(10, 8), Car(0, 16)});
    std::vector<Gate> gates(4, Gate{{0, 12}, 3});
    t.Tick(2, &gates);
    Check(t.ai.Get(0).target == -1 && t.ai.Get(0).action == Action::Checkpoint && t.outputs[0].steer == 0,
          "skip threats behind, wide and past next gate");
    t.bodies[2] = Car(1, 9);
    t.Tick(2, &gates);
    Check(t.ai.Get(0).target == 2 && t.ai.Get(0).action == Action::Attack, "in-lane attack on approach");
    gates[0].centre = {-8, 1};
    t.Tick(2, &gates);
    Check(t.ai.Get(0).action == Action::Checkpoint && t.outputs[0].steer < 0, "follow the new gate in order");

    gates[0] = {{0, 12}, 6};
    t.bodies[2] = Car(0, 7);
    t.Hit(2, 130);
    t.Tick(2, &gates);
    Check(t.ai.Get(0).target == -1 && std::abs(t.outputs[0].steer) > 0.1f, "detour on a blocked gate approach");
    t.bodies[0].vel = {0, 30};
    gates[0].halfWidth = 2;
    t.Tick(2, &gates);
    Check(std::abs(t.outputs[0].steer) < 0.4f, "a close wreck cannot force a full-lock turn into the wall at speed");
    t.bodies[2] = Car(7, 7);
    t.Tick(2, &gates);
    Check(t.outputs[0].steer == 0, "aim for the same gate as soon as the path clears");
}
} // namespace

int main()
{
    GridAndParity();
    PursuitAndRisk();
    Disengage();
    BoundaryAndDuel();
    Route();
    std::puts("Destruction opponent tests passed.");
    return 0;
}
