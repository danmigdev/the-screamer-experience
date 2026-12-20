#include "DestructionMatch.h"
#include "Overlay.h"

#include <cmath>

using namespace DirectX;

void DestructionMatch::BuildHud(Hud& hud, OverlayFrame& out, const FontAtlas& font, UINT width, UINT height, bool paused) const
{
    if (!font.width || !font.lineHeight) return;
    if (ShowingBracket() && !paused)
    {
        destruction::BuildBracket(out, font, width, height, *bracket_, round_.Over());
        return;
    }
    const bool standard = hud.OriginalArt();
    if (standard && !round_.Over())
    {
        uint32_t finished = 0;
        for (size_t k = 0; k < scene_->cars_.size() && k < 32; ++k)
            if (scene_->cars_[k].finished) finished |= 1u << k;
        const Hud::Arena overlay{walls_, finished, circuit_.GateCount() ? 0.60f : 35.f / radius_};
        hud.BuildOriginal(out, scene_->Telemetry(), *scene_, width, height, &overlay);
    }
    const float unit = std::min(width / 1280.f, height / 720.f);
    const float mid = 0.5f * width / unit;
    const float bottom = height / unit;
    const XMFLOAT4 ink{0.018f, 0.029f, 0.047f, 0.89f}, white{1,1,1,1}, orange{1,0.54f,0.08f,1};
    const XMFLOAT4 danger{1,0.18f,0.09f,1}, green{0.43f,0.94f,0.23f,1};
    auto box = [&](float x, float y, float w, float h, XMFLOAT4 color) {
        hud.Box(out, font, x * unit, y * unit, (x + w) * unit, (y + h) * unit, color);
    };
    auto label = [&](const std::string& str, float x, float y, float size, XMFLOAT4 color, bool centre = false) {
        const float scale = size * unit / font.lineHeight;
        const float left = x * unit - (centre ? hud.TextWidth(font, str.c_str(), scale) * 0.5f : 0);
        hud.Text(out, font, str.c_str(), left, y * unit, scale, color);
    };
    auto number = [](size_t n) { return std::to_string(n); };
    const auto& car = damage_.Get(0);
    const auto meter = [&](size_t slot, float x, int driver) {
        const float damage = damage_.Get(slot).damage;
        const float health = 1.f - damage;
        const std::string name = driver == 0 ? "YOU" : "DRIVER " + number(driver + 1);
        const auto tone = health < 0.35f ? danger : health < 0.65f ? orange : green;
        label("DAMAGE", x + 5, 20, 19, white);
        label(number(destruction::DamagePercent(damage)) + "%", x + 3, 37, 39, orange);
        label(bracket_ ? name : "KNOCKOUTS", x + 150, 20, 19, white);
        if (!bracket_)
            label(number(circuit_.GateCount() ? score_.Get(0).knockouts : car.knockouts),
                  x + 149, 37, 39, orange);
        for (int i = 0; i < 20; ++i)
        {
            const float edge = x + 4.f + i * 12.8f;
            box(edge, 82, 13, 14, ink);
            if (i >= health * 20) continue;
            box(edge + 1, 84, 10.8f, 9, tone);
            box(edge + 1, 84, 10.8f, 2, {1,1,1,0.6f});
        }
    };
    meter(0, 28, bracket_ ? duel_.first : 0);
    if (bracket_)
    {
        meter(1, 2 * mid - 316, duel_.second);
        const unsigned left = destruction::kDuelTicks - std::min(round_.ElapsedTicks(), destruction::kDuelTicks);
        const unsigned seconds = (left + 119) / 120;
        // The countdown and both damage values stay readable over the sky.
        label(number(seconds / 60) + (seconds % 60 < 10 ? ":0" : ":") + number(seconds % 60),
              mid, 25, 39, seconds <= 10 ? danger : white, true);
        label("LOWEST DAMAGE WINS AT ZERO", mid, 70, 18, orange, true);
    }
    else
    {
        size_t active = damage_.Running();
        if (circuit_.GateCount())
        {
            active = 0;
            for (size_t k = 0; k < grid_.size(); ++k) if (score_.Get(k).Active()) ++active;
        }
        label("RUNNING", 2 * mid - 106, 20, 19, white, true);
        label(number(active) + " / " + number(grid_.size()), 2 * mid - 106, 37, 39, orange, true);
    }
    if (!paused && circuit_.GateCount()) { CircuitHud(hud, out, font, width, height); return; }
    if (paused || round_.Over())
    {
        const int result = round_.Result();
        std::string title = result == 0 ? "YOU WIN" : result < 0 ? "DOUBLE KO" : "DRIVER " + number(result + 1) + " WINS";
        if (paused) title = "PAUSED";
        box(mid - 288, bottom * 0.32f, 576, 152, ink);
        box(mid - 288, bottom * 0.32f, 576, 4, orange);
        label(title, mid, bottom * 0.32f + 22, 56, white, true);
        label(paused ? "ESC / START   RESUME    R / A   RESTART    Q / B   EXIT" : "ENTER / A   PLAY AGAIN       Q / B   MENU",
              mid, bottom * 0.32f + 101, paused ? 19.f : 24.f, orange, true);
    }
    else if (hud.lights && round_.Clock() < 0.8)
    {
        label(round_.Held() ? number(size_t(std::ceil(-round_.Clock()))) : "GO",
              mid, 122, 85, round_.Held() ? white : green, true);
        label(bracket_ ? "KNOCKOUT DUEL" : "LAST CAR STANDING", mid, 212, 25, orange, true);
    }
    else if (bracket_ && !duel_.HasPlayer())
    {
        box(mid - 245, bottom - 80, 490, 52, ink);
        label("WATCHING     " + number(duel_.first + 1) + "   V   " + number(duel_.second + 1) +
              "     /     Q / B   EXIT", mid, bottom - 66, 23, white, true);
    }
    else if (car.disabled)
    {
        box(mid - 248, bottom - 80, 496, 52, ink);
        label("OUT    /    WATCHING " + number(round_.Focus() + 1) + "    /    TAB / RB   NEXT CAR",
              mid, bottom - 66, 23, white, true);
    }
    else if (!standard)
    {
        box(2 * mid - 177, bottom - 80, 149, 52, ink);
        label(number(size_t(scene_->Telemetry().speedKmh + 0.5f)) + " KM/H", 2 * mid - 102, bottom - 70, 30, white, true);
    }
}

void DestructionMatch::CircuitHud(const Hud& hud, OverlayFrame& out, const FontAtlas& font, UINT width, UINT height) const
{
    const auto rank = score_.Classify(rule_, kPenaltyTicks, progress_);
    const float u = std::min(width / 1280.f, height / 720.f);
    const float cx = width * 0.5f, cy = height * 0.5f;
    const XMFLOAT4 ink{0.018f, 0.029f, 0.047f, 0.92f}, white{1,1,1,1}, orange{1,0.54f,0.08f,1};
    const auto label = [&](const std::string& str, float x, float y, float size, XMFLOAT4 colour) {
        const float scale = size * u / font.lineHeight;
        hud.Text(out, font, str.c_str(), cx + x * u - 0.5f * hud.TextWidth(font, str.c_str(), scale), cy + y * u, scale, colour);
    };
    const bool qualify = rule_ == destruction::CircuitRule::RequireKnockout;
    const char* rule = qualify ? "1 KNOCKOUT REQUIRED TO WIN" : "NO KNOCKOUT   +10 SECONDS";
    if (!round_.Over())
    {
        const auto& player = score_.Get(0);
        const auto pos = std::find_if(rank.rows.begin(), rank.rows.end(), [](const auto& r) { return r.slot == 0; });
        const std::string status = player.finished ? "FINISHED" : player.disabled ? "OUT" :
            "LAP " + std::to_string(score_.CompletedLaps(0) + 1) + " / " + std::to_string(laps_);
        label("POS " + std::to_string(pos->rank) + "    " + status, 0, -315, 30, white);
        label(rule, 0, -278, 20, orange);
        if (round_.Held())
        {
            if (hud.lights) label(std::to_string(int(std::ceil(-round_.Clock()))), 0, -186, 72, white);
        }
        else if (player.Active())
        {
            const auto& c = scene_->cars_[0];
            const auto aim = gates_[0].centre;
            const float dx = aim.x - c.pos.x, dz = aim.y - c.pos.z;
            const float angle = std::atan2(c.right.x * dx + c.right.z * dz, c.fwd.x * dx + c.fwd.z * dz);
            const float direction = std::abs(angle);
            const char* hint = direction > 2.4f ? "TURN AROUND" : direction < 0.25f ? "STRAIGHT" : angle < 0 ? "<  LEFT" : "RIGHT  >";
            label(hint, 0, -242, 22, white);
            if (!hud.OriginalArt()) label(std::to_string(int(c.v * 3.6f)) + " KM/H", 506, 277, 28, white);
        }
        else label("WATCHING DRIVER " + std::to_string(round_.Focus() + 1) + "   /   TAB / RB   NEXT CAR", 0, 262, 25, white);
        return;
    }
    hud.Box(out, font, cx - u * 368, cy - u * 264, cx + u * 368, cy + u * 264, ink);
    using Result = destruction::CircuitResult;
    const std::string title = rank.result == Result::Tie ? "TIED FINISH" : rank.result == Result::NoFinish ?
        "NO FINISHERS" : rank.result == Result::NoQualifier ? "NO QUALIFYING WINNER" :
        rank.winner == 0 ? "YOU WIN" : "DRIVER " + std::to_string(rank.winner + 1) + " WINS";
    label(title, 0, -250, 38, white);
    label(rule, 0, -204, 22, orange);
    label("POS", -305, -159, 18, orange);
    label("DRIVER", -197, -159, 18, orange);
    label("KO", -77, -159, 18, orange);
    label("FINISH", 34, -159, 18, orange);
    label("PENALTY", 158, -159, 18, orange);
    label("TOTAL", 288, -159, 18, orange);
    float y = -127;
    const auto time = [](uint64_t t) {
        char text[32];
        std::snprintf(text, sizeof(text), "%.2f", double(t) / 120);
        return std::string(text);
    };
    for (const auto& r : rank.rows)
    {
        const auto col = r.slot == 0 ? orange : white;
        label(std::to_string(r.rank), -305, y, 22, col);
        label(r.slot == 0 ? "YOU" : std::to_string(r.slot + 1), -197, y, 22, col);
        label(std::to_string(r.knockouts), -77, y, 22, col);
        label(r.finished ? time(r.finishTick) : r.disabled ? "OUT" : "DNF", 34, y, 22, col);
        label(r.penaltyTicks ? "+" + time(r.penaltyTicks) : qualify && r.finished && !r.eligible ? "NO KO" : "-", 158, y, 22, col);
        label(r.finished ? time(r.classifiedTick) : "-", 288, y, 22, col);
        y += 31;
    }
    label("ENTER / A   PLAY AGAIN       Q / B   MENU", 0, 214, 24, orange);
}
