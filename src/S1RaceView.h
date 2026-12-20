#pragma once

enum class ClassicView
{
    Near,
    Far,
    Crash, // temporary tumble camera, never a saved selection
    Bumper,
    Cockpit,
};

// Preserve the original view numbers in profiles regardless of the cycling order.
struct S1RaceView
{
    static constexpr ClassicView kViews[] = {
        ClassicView::Bumper, ClassicView::Cockpit, ClassicView::Near, ClassicView::Far};
    int key = 3;
    int radar = 1;
    ClassicView Camera() const { return key >= 1 && key <= 4 ? kViews[key - 1] : ClassicView::Near; }
    // The two spectator views are temporary and never replace the saved driving view.
    bool NextDrivingView()
    {
        switch (Camera())
        {
        case ClassicView::Near: key = 2; break;
        case ClassicView::Cockpit: key = 1; break;
        case ClassicView::Bumper: key = 4; break;
        default: return false;
        }
        return true;
    }
    void NextRadar() { radar = (radar + 1) % 4; }
};
