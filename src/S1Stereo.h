#pragma once

#include <algorithm>
#include <array>
#include <vector>

// The user can change these gains even if there is no disc or playback device.
// CD and FM are separate. A third, shared bus controls speech and effects.
using S1Levels = std::array<int, 3>;
struct S1Stereo
{
    enum Button { Play, Eject, Previous, Next, Quieter, Louder, Mode, Count };
    S1Levels levels = {75, 75, 75};
    std::vector<int> numbers;
    int selected = 0, focus = Play, channel = 0;
    bool open = false, ejected = false;
    double elapsed = 0;

    void Move(int delta) { focus = (focus + delta + Count) % Count; }
    void Step(int delta)
    {
        if (numbers.empty()) return;
        const int n = int(numbers.size());
        selected = (selected + n + delta) % n;
        ejected = false;
    }
    void Adjust(int delta)
    {
        levels[channel] = std::clamp(levels[channel] + 5 * delta, 0, 100);
    }
    void Activate(bool repeat = false)
    {
        // Holding Enter adjusts levels but cannot cycle modes, eject or skip twice.
        if (repeat && focus != Quieter && focus != Louder) return;
        switch (focus)
        {
        case Play: ejected = false; open = false; break;
        case Eject: ejected = !ejected; break;
        case Previous: Step(-1); break;
        case Next: Step(1); break;
        case Quieter: Adjust(-1); break;
        case Louder: Adjust(1); break;
        case Mode: channel = (channel + 1) % 3; break;
        }
    }

    // Button centres in the same 640 x 400 reference frame as the race overlay.
    static constexpr int x[Count] = {140, 188, 248, 296, 351, 411, 463};
    static int Hit(float px, float py)
    {
        if (py < 194 || py >= 225) return -1;
        for (int n = 0; n < Count; ++n)
            if (px >= x[n] - 23 && px < x[n] + 23) return n;
        return -1;
    }
};
