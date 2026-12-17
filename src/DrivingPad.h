#pragma once

#include "Common.h"
#include "DrivingSticks.h"
#include "Settings.h"

#include <Xinput.h>

// One sample shared by the controls page and driving. Stick directions are
// independent, so a player can use either stick or assign just one direction.
struct DrivingPad
{
    using B = DrivingBindings;
    std::array<DrivingSticks::Axis, B::PadCount> value = {};
    explicit DrivingPad(const XINPUT_GAMEPAD& g, float deadzone)
    {
        constexpr WORD buttons[] = {XINPUT_GAMEPAD_A, XINPUT_GAMEPAD_X, XINPUT_GAMEPAD_DPAD_UP,
            XINPUT_GAMEPAD_DPAD_DOWN, XINPUT_GAMEPAD_DPAD_LEFT, XINPUT_GAMEPAD_DPAD_RIGHT,
            XINPUT_GAMEPAD_LEFT_SHOULDER, XINPUT_GAMEPAD_RIGHT_SHOULDER,
            XINPUT_GAMEPAD_LEFT_THUMB, XINPUT_GAMEPAD_RIGHT_THUMB};
        static_assert(std::size(buttons) == B::LT);
        for (int i = 0; i < B::LT; ++i)
            if (g.wButtons & buttons[i]) value[i] = {1, 1};
        auto trigger = [](BYTE v) -> DrivingSticks::Axis {
            return {v / 255.0f, v > XINPUT_GAMEPAD_TRIGGER_THRESHOLD ? v / 255.0f : 0.0f};
        };
        value[B::LT] = trigger(g.bLeftTrigger);
        value[B::RT] = trigger(g.bRightTrigger);
        const auto sticks = DrivingSticks::Read(g.sThumbLX, g.sThumbLY, g.sThumbRX, g.sThumbRY, deadzone);
        auto split = [&](int negative, DrivingSticks::Axis a) {
            if (a.linear < 0) value[negative] = {-a.linear, -a.curved};
            else value[negative + 1] = a;
        };
        split(B::LeftNeg, sticks.leftX);
        split(B::LeftDown, sticks.leftY);
        split(B::RightNeg, sticks.rightX);
        split(B::RightDown, sticks.rightY);
    }

    uint32_t Pressed() const
    {
        uint32_t bits = 0;
        for (int i = 0; i < B::PadCount; ++i)
            if (value[i].linear > 0.5f) bits |= 1u << i;
        return bits;
    }
};
