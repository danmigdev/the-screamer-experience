#pragma once

#include <DirectXMath.h>
#include <cstddef>
#include <cstdint>
#include <vector>

class DestructionDamage;
struct CarBody;

namespace destruction
{
struct Control
{
    float throttle = 0, brake = 0, steer = 0;
    bool handbrake = false;
};

enum class Action { Hold, Charge, Attack, Evade, Recover, Reposition, Checkpoint, Disabled };

struct Decision
{
    int target = -1;
    Action action = Action::Hold;
    float blocked = 0; // continuous obstruction in seconds
};

// Circuit rules supply the next legal gate for each driver in the x,z plane.
struct Gate
{
    DirectX::XMFLOAT2 centre;
    float halfWidth;
};

class OpponentAI
{
public:
    void Reset(size_t count, uint32_t seed);
    using Detour = bool (*)(DirectX::XMFLOAT3, DirectX::XMFLOAT3, float, DirectX::XMFLOAT3&);
    Detour cover = nullptr;
    // An arena is centred at the origin. A circuit can supply ordered gates
    // instead. Decisions apply to every slot, including an automated player.
    void Decide(float dt, float secondsAfterGreen, const std::vector<CarBody>& bodies,
                const DestructionDamage& damage, float radius, std::vector<Control>& outputs,
                const std::vector<Gate>* gates = nullptr);
    const Decision& Get(size_t slot) const { return drivers_[slot].decision; }

private:
    struct Driver
    {
        Decision decision;
        uint32_t style = 0;
        float lastDamage = 0, withoutHit = 0, cooldown = 0, manoeuvre = 0, turn = 0;
        unsigned attempts = 0;
        bool feint = false;
    };
    std::vector<Driver> drivers_;
};
} // namespace destruction
