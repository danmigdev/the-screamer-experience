#pragma once

#include "Common.h"
#include "Overlay.h"

#include <map>
#include <string>
#include <vector>

// Illustrated route maps (tools/route_art.py writes route_art.txt and route_art.png into
// work\agent_routemaps\<key>\): one texture page with the full map of the route (start and
// finish screens: 2560 x 1440 and two reduced levels), the progress map (the land only, two
// levels) and a medallion per node with its monument icon (320 / 160 / 80 pixels), plus where
// the nodes and legs are in both views.
//
// MergeInto appends the page to the HUD texture (after FontAtlas::Build, before
// HudArt::MergeInto, which appends below it and keeps its rows), so the overlay keeps one texture
// and one draw; the page is kept as pixel rectangles and the uvs come from the final texture size
// at draw time. The HUD shader samples level 0 only: the reduced levels stand in for mips (the
// level is picked by the drawn size).
//
// Users: RouteMap (course: start, fork and finish screens, the progress map), RouteSelect (the
// route picker shows the chosen route's map); the menus of feat/frontend can draw the same
// views and medallions (DrawView, Medal, Image).
class RouteArt
{
public:
    struct Rect
    {
        float x, y, w, h; // pixels of the page
    };
    struct Node
    {
        DirectX::XMFLOAT2 p; // 0..1 of the view (x right, y down)
        float r;             // medallion radius in units of the view's width (full view)
    };
    struct Edge
    {
        std::string from, to;
        std::vector<DirectX::XMFLOAT2> pts; // 0..1 of the view; full view: between the medallions
    };
    struct View
    {
        std::vector<Rect> levels; // level 0 = full size
        float aspect = 0.5625f;   // height / width
        std::map<std::string, Node> nodes;
        std::vector<Edge> edges;
        const Edge* Find(const std::string& from, const std::string& to) const;
    };

    // route_art.txt of a course: `override` (a file or a folder) if given, else
    // <course folder>\route_art\route_art.txt, else <work>\agent_routemaps\<key>\route_art.txt
    // where <work> is the nearest ancestor folder named "work" and <key> the folder holding
    // legs\course.txt (work\agent_routes\usa\legs -> usa), or the course folder itself.
    static std::wstring Find(const std::wstring& coursePath, const std::wstring& override = L"");
    // Data and page (CPU). previewOnly: only the full map's reduced levels are kept (1280 and 640
    // wide; a route picker showing several routes' maps), the rest of the page is dropped.
    bool Load(const std::wstring& path, bool previewOnly = false);
    bool Loaded() const { return !views_.empty() && !rgba_.empty(); }
    bool MergeInto(FontAtlas& font);     // after FontAtlas::Build, before HudArt::MergeInto
    bool Ready() const { return merged_; }

    const View* GetView(const std::string& name) const;
    bool HasMedal(const std::string& id) const { return medals_.count(id) != 0; }
    std::string IconText(const std::string& id) const;

    // HUD triangles. A view's map at (x0, y0), w pixels wide (w * aspect high).
    void DrawView(OverlayFrame& out, const FontAtlas& font, const std::string& view, float x0, float y0, float w,
                  float alpha) const;
    // A node's medallion: its disc of radius r centred at c (the icon may rise above the disc).
    void Medal(OverlayFrame& out, const FontAtlas& font, const std::string& id, DirectX::XMFLOAT2 c, float r,
               float alpha) const;
    // Any rectangle of the page (levels of one picture) stretched over (x0, y0) - (x1, y1).
    void Image(OverlayFrame& out, const FontAtlas& font, const std::vector<Rect>& levels, float x0, float y0, float x1,
               float y1, DirectX::XMFLOAT4 color) const;

private:
    std::map<std::string, View> views_;
    std::map<std::string, std::vector<Rect>> medals_;
    std::map<std::string, std::string> icons_;
    float medalDisc_ = 0.41f; // disc radius / sprite size
    std::vector<uint8_t> rgba_;
    UINT width_ = 0, height_ = 0;
    UINT row0_ = 0; // first row of the page in the merged texture
    bool merged_ = false;
};
