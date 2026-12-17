#pragma once

#include "S1Profile.h"

// The menu table supplies the words. Only the matching row reaches the effect code.
// This state belongs to the front end, so restarting a race retains the same effects.
struct S1RaceEffects
{
    unsigned props = 0;
    bool stopClock = false;
    bool horizontal = false;
    bool vertical = false;

    bool Apply(size_t row, S1Profile& profile)
    {
        switch (row)
        {
        case 0: profile.UnlockSpecialCar(); return true;
        case 1: profile.SelectForwardTracks(); return true;
        case 2: props = 1; break;
        case 3: props = 2; break;
        case 4: stopClock = !stopClock; break;
        case 5: profile.SelectExtraDifficulty(); return true;
        case 6: profile.UnlockReverseTracks(); return true;
        case 7: horizontal = !horizontal; break;
        case 8: vertical = !vertical; break;
        }
        return false;
    }

    float Steering(float input) const { return horizontal ? -input : input; }
    float ClockStep(float step) const { return stopClock ? 0.0f : step; }
};
