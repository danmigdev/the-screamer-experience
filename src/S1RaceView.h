#pragma once

enum class ClassicView
{
    Near,
    Far,
    Crash, // temporary tumble camera, never a saved selection
    Bumper,
    Cockpit,
};

// The profile stores a function-key number and a radar magnification (zero hides the window).
struct S1RaceView
{
    static constexpr ClassicView kViews[] = {
        ClassicView::Bumper, ClassicView::Cockpit, ClassicView::Near, ClassicView::Far};
    int key = 3;
    int radar = 1;
    ClassicView Camera() const { return key >= 1 && key <= 4 ? kViews[key - 1] : ClassicView::Near; }
    void NextRadar() { radar = (radar + 1) % 4; }
};
