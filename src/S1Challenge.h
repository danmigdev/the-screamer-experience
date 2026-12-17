#pragma once

#include "KnockProps.h"
#include "S1RaceEnd.h"

#include <algorithm>
#include <cmath>

// The two one-lap object challenges. A pose is per instance, a score is per original
// placement or gate. In particular a fallen post still marks its end of a scoring gate.
enum class S1Challenge { None, Carnage, Slalom };

class S1ChallengeRun
{
public:
    bool Start(S1Challenge mode, const KnockProps& props, const std::vector<S1PropGate>& gates)
    {
        *this = {};
        mode_ = mode;
        if (mode == S1Challenge::None) return true;
        std::vector<const KnockProps::Prop*> placed;
        for (size_t i = 0; i < props.Count(); ++i)
        {
            const auto& p = props.Get(i);
            if (!p.Loose()) continue;
            if (placed.size() <= p.placement) placed.resize(p.placement + 1);
            placed[p.placement] = &p;
            ++targets_;
        }
        hit_.resize(placed.size());
        for (size_t i = 0; i < placed.size(); ++i) hit_[i] = !placed[i];
        if (mode == S1Challenge::Carnage) return targets_ > 0;
        for (size_t i = 0; i < gates.size(); ++i)
        {
            const auto& g = gates[i];
            if (g.first >= placed.size() || g.second >= placed.size() || !placed[g.first] || !placed[g.second]) continue;
            gates_.push_back({i, g, placed[g.first]->base, placed[g.second]->base});
        }
        targets_ = gates_.size();
        return targets_ > 0;
    }

    unsigned Hit(uint32_t placement)
    {
        if (placement >= hit_.size() || hit_[placement]) return 0;
        hit_[placement] = true;
        ++hits_;
        return mode_ == S1Challenge::Carnage ? 1u : 0u;
    }

    // Test the swept car centre against the original segment. A frame either side of the
    // opening is sufficient even at speed. Ignore resets and an overpass at the same XZ.
    template<class Award>
    void Move(const DirectX::XMFLOAT3& p, unsigned resets, Award award)
    {
        const auto a = last_;
        last_ = p;
        if (!placed_ || resets != resets_)
        {
            placed_ = true;
            resets_ = resets;
            return;
        }
        for (auto& gate : gates_)
        {
            if (gate.passed) continue;
            const auto& left = gate.left;
            const auto& right = gate.right;
            const float dx = right.x - left.x, dz = right.z - left.z;
            const float before = (a.x - left.x) * dz - (a.z - left.z) * dx;
            const float after = (p.x - left.x) * dz - (p.z - left.z) * dx;
            if (before == 0 || before * after > 0) continue;
            const float t = before / (before - after);
            const float x = a.x + t * (p.x - a.x), z = a.z + t * (p.z - a.z);
            const float u = ((x - left.x) * dx + (z - left.z) * dz) / (dx * dx + dz * dz);
            if (u < 0 || u > 1 || std::fabs(a.y + t * (p.y - a.y) - left.y - u * (right.y - left.y)) > 3.0f) continue;
            const auto& marker = gate.marker;
            if (std::hypot(x - marker.centre.x, z - marker.centre.y) > marker.radius) continue;
            gate.passed = true;
            ++passed_;
            award(gate.number, marker.bonus);
        }
    }

    size_t Targets() const { return targets_; }
    size_t Hits() const { return hits_; }
    size_t Score() const { return mode_ == S1Challenge::Carnage ? hits_ : passed_; }
    bool Perfect() const
    {
        return targets_ && Score() == targets_ && (mode_ == S1Challenge::Carnage || hits_ == 0);
    }
    std::vector<S1EndLine> EndLines(const std::vector<std::string>& text, bool finished) const
    {
        constexpr size_t kComplete = 14, kPerfect = 15; // GAME.TXT indices
        const size_t key = !finished ? s1race::kTimeOver : Perfect() ? kPerfect : kComplete;
        if (key >= text.size() || text[key].empty()) return {};
        return {{text[key], s1race::kEndLineY}};
    }

private:
    struct Gate
    {
        size_t number;
        S1PropGate marker;
        DirectX::XMFLOAT3 left, right;
        bool passed = false;
    };
    S1Challenge mode_ = S1Challenge::None;
    std::vector<bool> hit_;
    std::vector<Gate> gates_;
    size_t targets_ = 0, hits_ = 0, passed_ = 0;
    DirectX::XMFLOAT3 last_ = {};
    unsigned resets_ = 0;
    bool placed_ = false;
};
