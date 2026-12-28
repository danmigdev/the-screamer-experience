#pragma once

#include "ScreamerScene.h"
#include "DestructionAI.h"
#include "DestructionCircuit.h"
#include "DestructionScore.h"
#include "DestructionPlayoffs.h"
#include "DestructionGrid.h"
#include "DestructionRound.h"
#include "Input.h"

class Hud;
struct FontAtlas;
struct OverlayFrame;

namespace destruction
{
void BuildBracket(OverlayFrame& out, const FontAtlas& font, UINT width, UINT height, const Playoffs& bracket, bool after);
}

class DestructionMatch
{
public:
    ~DestructionMatch();
    bool SetDuel(ScreamerScene& scene, destruction::Playoffs& bracket);
    bool ShowingBracket() const { return bracket_ && (intro_ > 0 || round_.Over()); }
    bool Init(ScreamerScene& scene, const std::wstring& venue, bool autopilot, unsigned seed, const std::wstring& script);
    void SetWindow(HWND window, const FrontendSettings& settings) { input_.SetWindow(window, settings); }
    void SetCircuitRules(unsigned laps, bool qualify)
    {
        laps_ = laps;
        rule_ = qualify ? destruction::CircuitRule::RequireKnockout : destruction::CircuitRule::Penalty;
    }
    bool CanExit() const { return ShowingBracket() || round_.Over() || (bracket_ && !duel_.HasPlayer()); }
    void TraceImpacts(bool enabled) { traceImpacts_ = enabled; }
    void Restart();
    void Spectate();
    void BuildHud(Hud& hud, OverlayFrame& out, const FontAtlas& font, UINT width, UINT height, bool paused) const;
    const DestructionRound& Round() const { return round_; }
    const DestructionDamage& Damage() const { return damage_; }

private:
    static bool CheckRoster(const ScreamerScene& scene, size_t drivers);
    bool PlaceGrid();
    void CheckGates(size_t previous);
    void CircuitHud(const Hud& hud, OverlayFrame& out, const FontAtlas& font, UINT width, UINT height) const;
    void Reset();
    void Drive(float dt);
    void Align(size_t k);
    void Capture();
    void Impact(float dt, size_t first);
    void Camera(CameraMode mode);

    ScreamerScene* scene_ = nullptr;
    InputDevice input_;
    bool autopilot_ = false, traceImpacts_ = false;
    struct Fade { size_t draw; float opacity; uint32_t flags; };
    std::vector<Fade> fading_;
    std::vector<DirectX::XMFLOAT4> walls_;
    void RestoreDraws();
    unsigned seed_ = 0, match_ = 0;
    destruction::Playoffs* bracket_ = nullptr;
    destruction::Duel duel_;
    uint64_t ticket_ = 0;
    unsigned intro_ = 0;
    std::wstring venue_;
    float radius_ = 0, gridRadius_ = 0;
    std::vector<destruction::GridFootprint> footprints_;
    std::vector<destruction::GridPose> grid_;
    std::vector<float> yaw_;
    std::vector<DirectX::XMFLOAT2> wheelRates_;
    std::vector<CarBody> before_;
    std::vector<DamageCarPose> poses_;
    std::vector<DirectX::XMFLOAT3> delta_;
    std::vector<destruction::Control> control_;
    destruction::OpponentAI opponents_;
    destruction::Circuit circuit_;
    destruction::CircuitScore score_;
    destruction::CircuitRule rule_ = destruction::CircuitRule::Penalty;
    static constexpr uint64_t kPenaltyTicks = 10 * 120;
    unsigned laps_ = 2;
    uint64_t deadline_ = 0;
    std::vector<destruction::Gate> gates_;
    std::vector<DirectX::XMFLOAT3> previous_;
    std::vector<float> progress_;
    DestructionDamage damage_;
    DestructionRound round_;
};
