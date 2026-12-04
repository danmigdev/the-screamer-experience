#pragma once

#include "Common.h"
#include "Overlay.h"
#include "RouteArt.h"
#include "RouteMap.h"

#include <memory>
#include <string>
#include <vector>

// World routes (tools/route_select.py writes work\agent_routes\routes.txt): the five OutRun-style
// routes (USA, South America, Europe, Africa, Asia) on one world map of our own outlines.
//
// --route-set NAME     plays the route NAME: its course.txt (CoursePath), as --course
// --route-set select   the selection screen: the world map, the routes in their colours, the one
//                      chosen highlighted with its title and line (Left / Right), Enter starts it
//                      (the engine starts again with --route-set NAME and this one exits: the
//                      selection runs on the test scene, the course is loaded from the start as
//                      with --course). With --sim-only and --screenshot: a CPU preview of the
//                      screen (select:NAME picks the route highlighted), no device.
class RouteSelect
{
public:
    struct Route
    {
        std::string name, title, line, course; // course: relative to routes.txt's folder
        DirectX::XMFLOAT2 label = {};
        DirectX::XMFLOAT4 colour = {};
        std::vector<DirectX::XMFLOAT2> land;                // triangles
        std::vector<std::vector<DirectX::XMFLOAT2>> coasts; // closed loops
        std::vector<DirectX::XMFLOAT2> nodes;
    };

    static std::wstring DefaultFile() { return L"work\\agent_routes\\routes.txt"; }

    bool Load(const std::wstring& path);
    const std::vector<Route>& Routes() const { return routes_; }
    int Find(const std::string& name) const;
    // The course file of a route: from routes.txt, else work\agent_routes\<name>\legs\course.txt.
    static std::wstring CoursePath(const std::string& name, const std::wstring& routesTxt = DefaultFile());

    int selected = 0;
    void Step(int d) { if (!routes_.empty()) selected = (selected + d + int(routes_.size())) % int(routes_.size()); }

    void Build(OverlayFrame& out, const FontAtlas& font, double time, UINT width, UINT height) const;
    static bool PreviewPng(const std::wstring& routesTxt, const std::string& selectedName, UINT width, UINT height,
                           const std::wstring& png);
    // Starts the engine again with "--route-set <selected>" in place of "--route-set select".
    bool Launch() const;

    // Illustrated maps (src/RouteArt.*, tools/route_art.py): every route's full map, reduced
    // levels only; merged into the HUD texture (after FontAtlas::Build, before InitOverlay). The
    // screen then shows the chosen route's map beside the world map.
    int LoadArt();
    void MergeArt(FontAtlas& font);

private:
    float aspect_ = 0.5f;
    std::wstring dir_;
    std::vector<Route> routes_;
    std::vector<std::shared_ptr<RouteArt>> arts_; // per route, may be null
    RouteMap draw_; // drawing helpers only
};
