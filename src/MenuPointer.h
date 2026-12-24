#pragma once

#include "Frontend.h"

// Targets belong to the last displayed frame. A screen change or resize invalidates
// the whole set, even when two pages have the same number of rows.
class MenuPointer
{
public:
    struct Region
    {
        float left, top, right, bottom;
        MenuEvent event;
    };

    void Begin(ScreenId screen, unsigned width, unsigned height)
    {
        screen_ = screen;
        width_ = width;
        height_ = height;
        regions_.clear();
        page_ = nullptr;
        enabled_ = false;
    }

    void Enable(const S1MenuModel* page = nullptr)
    {
        enabled_ = true;
        page_ = page;
    }

    bool Matches(ScreenId screen, unsigned width, unsigned height) const
    {
        return enabled_ && screen_ == screen && width_ == width && height_ == height;
    }

    void Add(float left, float top, float right, float bottom, MenuAction action, int row = -1)
    {
        regions_.push_back({left, top, right, bottom, {action, 0, row}});
    }

    const Region* At(float x, float y) const
    {
        if (!enabled_ || x < 0 || y < 0 || x >= float(width_) || y >= float(height_)) return nullptr;
        // Controls drawn on top take precedence over the underlying scene.
        for (auto i = regions_.rbegin(); i != regions_.rend(); ++i)
            if (x >= i->left && x < i->right && y >= i->top && y < i->bottom) return &*i;
        return nullptr;
    }

    MenuEvent Hit(float x, float y) const
    {
        if (const auto* region = At(x, y)) return region->event;
        if (page_)
        {
            const int row = page_->HitTest(x, y, float(width_), float(height_));
            if (row >= 0) return {MenuAction::Click, 0, row};
        }
        return {};
    }

    // Click wins over motion in the same frame. Never send Point + Click, nor apply
    // a second queued press to another page which has not yet been displayed.
    static MenuEvent Action(MenuEvent hit, bool moved, bool pressed, bool back)
    {
        if (back) return {MenuAction::Back};
        if (pressed) return hit;
        if (moved && hit.action == MenuAction::Click) return {MenuAction::Point, 0, hit.row};
        return {};
    }

private:
    ScreenId screen_ = ScreenId::Title;
    unsigned width_ = 0, height_ = 0;
    bool enabled_ = false;
    const S1MenuModel* page_ = nullptr;
    std::vector<Region> regions_;
};
