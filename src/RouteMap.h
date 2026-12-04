#pragma once

#include "Common.h"
#include "CourseScene.h"
#include "Overlay.h"
#include "RouteArt.h"

#include <map>
#include <string>
#include <vector>

// Coast-to-coast route map and course HUD: our own vector map of the route (tools/
// route_map.py writes route_map.txt next to course.txt: outline triangles, coast line, stage
// nodes, every leg as a curve) and the clock, drawn as HUD triangles into OverlayFrame::hud
// (glyphs of the HUD font for text, its solid block glyph for shapes). Kept apart from Hud,
// which feat/original-hud replaces: main.cpp calls Build after the HUD.
//
// With the illustrated maps (SetArt, src/RouteArt.*: tools/route_art.py) the screens show the
// painted map and the node medallions (each leg's monument) instead of the vector map; the
// route driven, the car and the fork options are drawn over it, animated.
//
// Screens: the full map at the start (first seconds) and at the finish / time out, with the
// route driven (and, with the art, the medallions of the legs driven in a strip); near a fork,
// a panel with the two options and where they lead (the arm chosen highlighted; with the art,
// their medallions large); always: the clock, a checkpoint message and a stage progress strip,
// and with the art a small progress map.
class RouteMap
{
public:
    bool Load(const std::wstring& path);
    bool Loaded() const { return !land_.empty() || art_ != nullptr; }
    void SetArt(const RouteArt* art) { art_ = art && art->Ready() ? art : nullptr; }
    const RouteArt* Art() const { return art_; }
    void Build(OverlayFrame& out, const FontAtlas& font, const CourseScene& scene, double time, UINT width,
               UINT height) const;

    float startScreen = 6.0f; // seconds the map is shown at the start
    // The full map is up (start, finish, time out): main.cpp leaves the lap HUD out meanwhile.
    bool FullMap(const CourseScene& scene, double time) const;
    // Progress map (illustrated maps only): bottom left (the lap HUD's track map is off in course
    // mode) or top right (the original HUD's radar is bottom left).
    bool progressMap = true;
    bool progressTopRight = false;

    // Headless preview (--sim-only S --screenshot FILE with --course): the course HUD at time t
    // rasterised on the CPU over a plain background, written as PNG. No device needed. artPath:
    // --route-art (RouteArt::Find's override).
    static bool PreviewPng(const CourseScene& scene, const std::wstring& coursePath, double t, UINT width, UINT height,
                           const std::wstring& png, const std::wstring& artPath = L"");

    // HUD triangles rasterised on the CPU over a plain background, written as PNG (the
    // headless previews of this map and of the route selection screen, src/RouteSelect.*):
    // texel x vertex colour, bilinear, as the HUD shader's plain effect.
    static bool WriteHudPng(const OverlayFrame& f, const FontAtlas& font, UINT width, UINT height,
                            const std::wstring& png);

    // Drawing helpers (HUD triangles; also used by RouteSelect).
    void Shape(OverlayFrame& out, const FontAtlas& font, DirectX::XMFLOAT2 a, DirectX::XMFLOAT2 b, DirectX::XMFLOAT2 c,
               DirectX::XMFLOAT4 color) const;
    void Rect(OverlayFrame& out, const FontAtlas& font, float x0, float y0, float x1, float y1, DirectX::XMFLOAT4 color) const;
    void Line(OverlayFrame& out, const FontAtlas& font, DirectX::XMFLOAT2 a, DirectX::XMFLOAT2 b, float width,
              DirectX::XMFLOAT4 color) const;
    void Disc(OverlayFrame& out, const FontAtlas& font, DirectX::XMFLOAT2 c, float r, DirectX::XMFLOAT4 color) const;
    void Text(OverlayFrame& out, const FontAtlas& font, const std::string& s, float x, float y, float size,
              DirectX::XMFLOAT4 color, float align = 0.0f) const; // align 0 left, 0.5 centre, 1 right
    float TextWidth(const FontAtlas& font, const std::string& s, float size) const;
    void Ring(OverlayFrame& out, const FontAtlas& font, DirectX::XMFLOAT2 c, float r0, float r1,
              DirectX::XMFLOAT4 color) const;
    // Polyline (segments overlap at the joints); dashes: `on` / `off` pixels, shifted by `phase`.
    void Polyline(OverlayFrame& out, const FontAtlas& font, const std::vector<DirectX::XMFLOAT2>& pts, float width,
                  DirectX::XMFLOAT4 color) const;
    void Dashes(OverlayFrame& out, const FontAtlas& font, const std::vector<DirectX::XMFLOAT2>& pts, float on, float off,
                float phase, float width, DirectX::XMFLOAT4 color) const;

private:
    struct Edge
    {
        std::string from, to;
        std::vector<DirectX::XMFLOAT2> pts;
    };
    void DrawMap(OverlayFrame& out, const FontAtlas& font, const CourseScene& scene, float x0, float y0, float w,
                 float alpha, bool labels) const;
    // Illustrated map of a view ("full" or "mini") at (x0, y0), w wide, with the route driven,
    // the car, the next legs (fork near) and the node rings / medallions over it.
    void DrawArtMap(OverlayFrame& out, const FontAtlas& font, const CourseScene& scene, const std::string& view,
                    float x0, float y0, float w, float alpha, double time) const;
    void BuildArtScreens(OverlayFrame& out, const FontAtlas& font, const CourseScene& scene, double time, float W,
                         float H, bool forkPanel) const;
    const RouteArt* art_ = nullptr;

    float aspect_ = 0.5f;
    std::vector<DirectX::XMFLOAT2> land_, lake_; // triangles
    std::vector<std::vector<DirectX::XMFLOAT2>> coasts_; // one closed loop per land mass
    std::map<std::string, DirectX::XMFLOAT2> nodes_;
    std::string startName_;
    std::string goal_ = "the Atlantic"; // start screen: "from <start> to <goal>" (route_map.txt "goal")
    std::vector<Edge> edges_;
};
