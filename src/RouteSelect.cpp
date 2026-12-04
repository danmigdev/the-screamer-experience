#include "RouteSelect.h"

#include <cmath>
#include <fstream>
#include <sstream>

#include <shellapi.h>
#pragma comment(lib, "shell32.lib") // CommandLineToArgvW (Launch)

using namespace DirectX;

namespace
{
std::string Trim(const std::string& s)
{
    const size_t a = s.find_first_not_of(" \t\r\n");
    const size_t b = s.find_last_not_of(" \t\r\n");
    return a == std::string::npos ? std::string() : s.substr(a, b - a + 1);
}

std::wstring DirOf(const std::wstring& path)
{
    const size_t k = path.find_last_of(L"\\/");
    return k == std::wstring::npos ? std::wstring() : path.substr(0, k + 1);
}

std::wstring Quote(const std::wstring& a)
{
    if (!a.empty() && a.find_first_of(L" \t\"") == std::wstring::npos) return a;
    std::wstring q = L"\"";
    for (wchar_t c : a) q += (c == L'"') ? std::wstring(L"\\\"") : std::wstring(1, c);
    return q + L"\"";
}
} // namespace

bool RouteSelect::Load(const std::wstring& path)
{
    std::ifstream f(path);
    if (!f)
    {
        LogError("Route selection: cannot open %s (tools/route_select.py writes it)", WideToUtf8(path).c_str());
        return false;
    }
    dir_ = DirOf(path);
    routes_.clear();
    std::string ln;
    auto find = [&](const std::string& name) -> Route* {
        for (Route& r : routes_)
            if (r.name == name) return &r;
        return nullptr;
    };
    while (std::getline(f, ln))
    {
        std::istringstream in(ln);
        std::string key;
        if (!(in >> key) || key[0] == '#') continue;
        if (key == "aspect") in >> aspect_;
        else if (key == "route")
        {
            // route <name> <label x> <label y> <r> <g> <b> <course> | <title> | <line>
            Route r;
            int cr = 0, cg = 0, cb = 0;
            in >> r.name >> r.label.x >> r.label.y >> cr >> cg >> cb >> r.course;
            std::string rest;
            std::getline(in, rest);
            const size_t a = rest.find('|'), b = rest.find('|', a == std::string::npos ? 0 : a + 1);
            if (a != std::string::npos)
            {
                r.title = Trim(rest.substr(a + 1, b == std::string::npos ? std::string::npos : b - a - 1));
                if (b != std::string::npos) r.line = Trim(rest.substr(b + 1));
            }
            r.colour = XMFLOAT4(cr / 255.0f, cg / 255.0f, cb / 255.0f, 1.0f);
            routes_.push_back(std::move(r));
        }
        else if (key == "land" || key == "coast" || key == "node")
        {
            std::string name;
            in >> name;
            Route* r = find(name);
            if (!r) continue;
            XMFLOAT2 p;
            if (key == "land")
                for (int k = 0; k < 3 && (in >> p.x >> p.y); ++k) r->land.push_back(p);
            else if (key == "coast")
            {
                r->coasts.emplace_back();
                while (in >> p.x >> p.y) r->coasts.back().push_back(p);
            }
            else if (in >> p.x >> p.y)
                r->nodes.push_back(p);
        }
    }
    if (routes_.empty()) LogError("Route selection %s: no routes", WideToUtf8(path).c_str());
    return !routes_.empty();
}

int RouteSelect::Find(const std::string& name) const
{
    for (size_t i = 0; i < routes_.size(); ++i)
        if (routes_[i].name == name) return static_cast<int>(i);
    return -1;
}

std::wstring RouteSelect::CoursePath(const std::string& name, const std::wstring& routesTxt)
{
    RouteSelect rs;
    std::wstring path;
    if (rs.Load(routesTxt))
    {
        const int k = rs.Find(name);
        if (k >= 0) path = DirOf(routesTxt) + Utf8ToWide(rs.routes_[k].course);
    }
    if (path.empty()) path = DirOf(routesTxt) + Utf8ToWide(name) + L"\\legs\\course.txt";
    for (wchar_t& c : path)
        if (c == L'/') c = L'\\';
    return path;
}

void RouteSelect::Build(OverlayFrame& out, const FontAtlas& font, double time, UINT width, UINT height) const
{
    if (routes_.empty() || font.width == 0) return;
    const float W = float(width), H = float(height);
    const float s = H / 1080.0f;
    const XMFLOAT4 panel(0.055f, 0.086f, 0.17f, 0.96f), white(1.0f, 0.96f, 0.88f, 1.0f), dim(0.75f, 0.8f, 0.9f, 1.0f);
    draw_.Rect(out, font, 0, 0, W, H, panel);
    // The map: as wide as fits under the title and above the info box; with the illustrated map
    // of the route chosen (src/RouteArt.*), the world map on the left and that map on the right.
    const float top = 120.0f * s, bottom = H - 200.0f * s;
    const size_t sel = static_cast<size_t>(std::max(0, std::min(selected, int(routes_.size()) - 1)));
    const RouteArt* art = sel < arts_.size() && arts_[sel] && arts_[sel]->Ready() ? arts_[sel].get() : nullptr;
    float mw = art ? W * 0.36f : W - 120.0f * s;
    if (mw * aspect_ > bottom - top) mw = (bottom - top) / aspect_;
    const float x0 = art ? 50.0f * s : (W - mw) * 0.5f;
    const float y0 = art ? top + (bottom - top - mw * aspect_) * 0.5f : top;
    if (art)
    {
        const RouteArt::View* v = art->GetView("full");
        const float ax0 = x0 + mw + 40.0f * s;
        float aw = W - ax0 - 40.0f * s;
        if (aw * v->aspect > bottom - top) aw = (bottom - top) / v->aspect;
        const float ay0 = top + (bottom - top - aw * v->aspect) * 0.5f;
        const float b = 5.0f * s;
        draw_.Rect(out, font, ax0 - b * 2, ay0 - b * 2, ax0 + aw + b * 2, ay0 + aw * v->aspect + b * 2,
                   XMFLOAT4(0.2f, 0.15f, 0.11f, 1.0f));
        draw_.Rect(out, font, ax0 - b, ay0 - b, ax0 + aw + b, ay0 + aw * v->aspect + b, XMFLOAT4(0.84f, 0.68f, 0.32f, 1.0f));
        art->DrawView(out, font, "full", ax0, ay0, aw, 1.0f);
    }
    auto P = [&](XMFLOAT2 q) { return XMFLOAT2(x0 + q.x * mw, y0 + q.y * mw); };
    const float pulse = 0.85f + 0.15f * float(std::sin(time * 4.0));
    for (size_t k = 0; k < routes_.size(); ++k)
    {
        const Route& r = routes_[k];
        const bool on = int(k) == selected;
        const float f = on ? pulse : 0.42f;
        const XMFLOAT4 c(r.colour.x * f + (on ? 0.0f : 0.12f), r.colour.y * f + (on ? 0.0f : 0.12f),
                         r.colour.z * f + (on ? 0.0f : 0.14f), 1.0f);
        for (size_t i = 0; i + 2 < r.land.size(); i += 3) draw_.Shape(out, font, P(r.land[i]), P(r.land[i + 1]), P(r.land[i + 2]), c);
        const float lw = std::max(1.5f, (on ? 3.0f : 1.5f) * s);
        for (const auto& coast : r.coasts)
            for (size_t i = 0; i < coast.size(); ++i)
                draw_.Line(out, font, P(coast[i]), P(coast[(i + 1) % coast.size()]), lw, on ? white : XMFLOAT4(0.6f, 0.62f, 0.7f, 1.0f));
        if (on)
            for (const XMFLOAT2& n : r.nodes) draw_.Disc(out, font, P(n), 4.0f * s, XMFLOAT4(0.12f, 0.08f, 0.05f, 1.0f));
    }
    // Route names on the map.
    for (size_t k = 0; k < routes_.size(); ++k)
    {
        const Route& r = routes_[k];
        const bool on = int(k) == selected;
        const float size = (on ? 34.0f : 24.0f) * s;
        const XMFLOAT2 q = P(r.label);
        const float tw = draw_.TextWidth(font, r.title, size);
        draw_.Rect(out, font, q.x - tw * 0.5f - 10 * s, q.y - size * 0.75f, q.x + tw * 0.5f + 10 * s, q.y + size * 0.55f,
                   XMFLOAT4(0.055f, 0.086f, 0.17f, on ? 0.95f : 0.7f));
        draw_.Text(out, font, r.title, q.x, q.y - size * 0.6f, size, on ? white : dim, 0.5f);
    }
    // Title and the box with the route chosen.
    draw_.Text(out, font, "WORLD ROUTES", W * 0.5f, 30.0f * s, 64.0f * s, white, 0.5f);
    const Route& r = routes_[static_cast<size_t>(std::max(0, std::min(selected, int(routes_.size()) - 1)))];
    const float bx0 = W * 0.18f, bx1 = W * 0.82f, by0 = H - 175.0f * s, by1 = H - 40.0f * s;
    draw_.Rect(out, font, bx0, by0, bx1, by1, XMFLOAT4(0.03f, 0.05f, 0.1f, 0.95f));
    draw_.Rect(out, font, bx0, by0, bx1, by0 + 6.0f * s, r.colour);
    draw_.Text(out, font, r.title, W * 0.5f, by0 + 18.0f * s, 46.0f * s, white, 0.5f);
    draw_.Text(out, font, r.line, W * 0.5f, by0 + 72.0f * s, 26.0f * s, dim, 0.5f);
    draw_.Text(out, font, "<  LEFT / RIGHT: choose     ENTER: start     ESC: quit  >", W * 0.5f, by0 + 104.0f * s, 22.0f * s,
               XMFLOAT4(1.0f, 0.82f, 0.24f, 1.0f), 0.5f);
}

bool RouteSelect::PreviewPng(const std::wstring& routesTxt, const std::string& selectedName, UINT width, UINT height,
                             const std::wstring& png)
{
    RouteSelect rs;
    if (!rs.Load(routesTxt)) return false;
    if (!selectedName.empty())
    {
        const int k = rs.Find(selectedName);
        if (k >= 0) rs.selected = k;
    }
    FontAtlas font;
    if (!font.Build(64)) return false;
    OverlayFrame f;
    rs.LoadArt();
    rs.MergeArt(font);
    rs.Build(f, font, 0.0, width, height);
    const bool ok = RouteMap::WriteHudPng(f, font, width, height, png);
    if (ok)
        LogInfo("Route selection preview (CPU): %s, route %s, %zu triangles", WideToUtf8(png).c_str(),
                rs.routes_[size_t(rs.selected)].name.c_str(), f.hud.size() / 3);
    return ok;
}

int RouteSelect::LoadArt()
{
    arts_.assign(routes_.size(), nullptr);
    int n = 0;
    for (size_t k = 0; k < routes_.size(); ++k)
    {
        std::wstring course = dir_ + Utf8ToWide(routes_[k].course);
        for (wchar_t& c : course)
            if (c == L'/') c = L'\\';
        auto a = std::make_shared<RouteArt>();
        if (a->Load(RouteArt::Find(course), true))
        {
            arts_[k] = a;
            ++n;
        }
    }
    LogInfo("Route selection: illustrated maps of %d of %zu routes", n, routes_.size());
    return n;
}

void RouteSelect::MergeArt(FontAtlas& font)
{
    for (auto& a : arts_)
        if (a) a->MergeInto(font);
}

bool RouteSelect::Launch() const
{
    if (routes_.empty()) return false;
    const std::string& name = routes_[static_cast<size_t>(selected)].name;
    int argc = 0;
    wchar_t** argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv) return false;
    wchar_t exe[MAX_PATH] = {};
    GetModuleFileNameW(nullptr, exe, MAX_PATH);
    std::wstring cmd = Quote(exe);
    for (int i = 1; i < argc; ++i)
    {
        std::wstring a = argv[i];
        if (i > 1 && std::wstring(argv[i - 1]) == L"--route-set") a = Utf8ToWide(name);
        cmd += L" " + Quote(a);
    }
    LocalFree(argv);
    STARTUPINFOW si = {};
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi = {};
    std::vector<wchar_t> buf(cmd.begin(), cmd.end());
    buf.push_back(0);
    if (!CreateProcessW(nullptr, buf.data(), nullptr, nullptr, FALSE, 0, nullptr, nullptr, &si, &pi))
    {
        LogError("Route selection: cannot start %s", WideToUtf8(cmd).c_str());
        return false;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    LogInfo("Route selection: %s chosen, started %s", name.c_str(), WideToUtf8(cmd).c_str());
    return true;
}
