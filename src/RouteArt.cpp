#include "RouteArt.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <cwctype>
#include <fstream>
#include <sstream>

using namespace DirectX;

namespace
{
std::wstring DirOf(const std::wstring& path)
{
    const size_t k = path.find_last_of(L"\\/");
    return k == std::wstring::npos ? std::wstring() : path.substr(0, k + 1);
}

std::wstring NameOf(const std::wstring& dir) // last component of a folder path (no trailing slash)
{
    std::wstring d = dir;
    while (!d.empty() && (d.back() == L'\\' || d.back() == L'/')) d.pop_back();
    const size_t k = d.find_last_of(L"\\/");
    return k == std::wstring::npos ? d : d.substr(k + 1);
}

std::wstring Lower(std::wstring s)
{
    for (wchar_t& c : s) c = static_cast<wchar_t>(towlower(c));
    return s;
}

bool FileExists(const std::wstring& p)
{
    const DWORD a = GetFileAttributesW(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

bool DirExists(const std::wstring& p)
{
    const DWORD a = GetFileAttributesW(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}
} // namespace

const RouteArt::Edge* RouteArt::View::Find(const std::string& from, const std::string& to) const
{
    for (const Edge& e : edges)
        if (e.from == from && e.to == to) return &e;
    return nullptr;
}

std::wstring RouteArt::Find(const std::wstring& coursePath, const std::wstring& override)
{
    if (!override.empty())
    {
        if (DirExists(override)) return override + L"\\route_art.txt";
        return override;
    }
    std::wstring dir = DirOf(coursePath); // ...\legs\ or the course folder
    if (dir.empty()) dir = L".\\";
    const std::wstring local = dir + L"route_art\\route_art.txt";
    if (FileExists(local)) return local;
    std::wstring folder = dir.substr(0, dir.size() - 1);
    std::wstring key = NameOf(folder);
    if (Lower(key) == L"legs") key = NameOf(DirOf(folder));
    // the nearest ancestor named "work"
    std::wstring up = folder;
    for (int depth = 0; depth < 8 && !up.empty(); ++depth)
    {
        const std::wstring parent = DirOf(up);
        if (Lower(NameOf(up)) == L"work")
        {
            const std::wstring arcade = up + L"\\agent_experience\\route_art\\" + key + L"\\route_art.txt";
            if (FileExists(arcade)) return arcade;
            return up + L"\\agent_routemaps\\" + key + L"\\route_art.txt";
        }
        if (parent.empty() || parent.size() >= up.size()) break;
        up = parent.substr(0, parent.size() - 1);
    }
    return L"work\\agent_routemaps\\" + key + L"\\route_art.txt";
}

bool RouteArt::Load(const std::wstring& path, bool previewOnly)
{
    views_.clear();
    medals_.clear();
    icons_.clear();
    std::ifstream f(path);
    if (!f) return false;
    const std::wstring dir = DirOf(path);
    std::wstring page;
    UINT pw = 0, ph = 0;
    std::string ln;
    auto readRects = [](std::istringstream& in) {
        std::vector<Rect> out;
        Rect r;
        while (in >> r.x >> r.y >> r.w >> r.h) out.push_back(r);
        return out;
    };
    while (std::getline(f, ln))
    {
        std::istringstream in(ln);
        std::string key;
        if (!(in >> key) || key[0] == '#') continue;
        if (key == "page")
        {
            std::string name;
            in >> name >> pw >> ph;
            page = dir + Utf8ToWide(name);
        }
        else if (key == "view")
        {
            std::string name;
            in >> name;
            View& v = views_[name];
            v.levels = readRects(in);
            if (!v.levels.empty()) v.aspect = v.levels[0].h / std::max(1.0f, v.levels[0].w);
        }
        else if (key == "medal")
        {
            std::string id;
            in >> id >> medalDisc_;
            medals_[id] = readRects(in);
        }
        else if (key == "node")
        {
            std::string view, id;
            Node n = {};
            in >> view >> id >> n.p.x >> n.p.y >> n.r;
            views_[view].nodes[id] = n;
        }
        else if (key == "edge")
        {
            std::string view;
            Edge e;
            in >> view >> e.from >> e.to;
            XMFLOAT2 p;
            while (in >> p.x >> p.y) e.pts.push_back(p);
            views_[view].edges.push_back(std::move(e));
        }
        else if (key == "icon")
        {
            std::string id, rest;
            in >> id;
            std::getline(in, rest);
            if (!rest.empty() && rest[0] == ' ') rest.erase(0, 1);
            icons_[id] = rest;
        }
    }
    if (page.empty() || !ReadImageRgba(page, rgba_, width_, height_) || (pw && (width_ != pw || height_ != ph)))
    {
        LogWarn("Route art %s: page missing or wrong size", WideToUtf8(path).c_str());
        views_.clear();
        rgba_.clear();
        return false;
    }
    if (previewOnly)
    {
        // Keep the full map's levels 1.. only, stacked in a page of their own.
        auto it = views_.find("full");
        if (it == views_.end() || it->second.levels.size() < 2)
        {
            views_.clear();
            rgba_.clear();
            return false;
        }
        View v = it->second;
        std::vector<Rect> keep(v.levels.begin() + 1, v.levels.end());
        UINT w = 0, h = 0;
        for (const Rect& r : keep)
        {
            w = std::max(w, UINT(r.w));
            h += UINT(r.h) + 2;
        }
        std::vector<uint8_t> compact(size_t(w) * h * 4, 0);
        UINT y = 0;
        for (Rect& r : keep)
        {
            for (UINT row = 0; row < UINT(r.h); ++row)
                std::memcpy(&compact[(size_t(y) + row) * w * 4], &rgba_[(size_t(r.y) + row) * width_ * 4 + size_t(r.x) * 4],
                            size_t(r.w) * 4);
            r.x = 0;
            r.y = float(y);
            y += UINT(r.h) + 2;
        }
        v.levels = keep;
        v.aspect = keep[0].h / std::max(1.0f, keep[0].w);
        views_.clear();
        views_["full"] = v;
        medals_.clear();
        rgba_.swap(compact);
        width_ = w;
        height_ = h;
    }
    const View* full = GetView("full");
    LogInfo("Route art: %s, page %ux%u, %zu medallions, full map %s", WideToUtf8(path).c_str(), width_, height_,
            medals_.size(), full && !full->levels.empty() ? "yes" : "no");
    return true;
}

bool RouteArt::MergeInto(FontAtlas& font)
{
    if (rgba_.empty() || font.rgba.empty()) return false;
    const UINT W = std::max(font.width, width_), H = font.height + height_;
    if (W > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION || H > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION)
    {
        LogWarn("Route art page too large to merge (%ux%u)", W, H);
        return false;
    }
    std::vector<uint8_t> merged(size_t(W) * H * 4, 0);
    for (UINT y = 0; y < font.height; ++y)
        std::memcpy(&merged[size_t(y) * W * 4], &font.rgba[size_t(y) * font.width * 4], size_t(font.width) * 4);
    for (UINT y = 0; y < height_; ++y)
        std::memcpy(&merged[(size_t(font.height) + y) * W * 4], &rgba_[size_t(y) * width_ * 4], size_t(width_) * 4);
    const float ku = float(font.width) / float(W), kv = float(font.height) / float(H);
    for (FontAtlas::Glyph& g : font.glyphs)
    {
        g.u0 *= ku;
        g.u1 *= ku;
        g.v0 *= kv;
        g.v1 *= kv;
    }
    row0_ = font.height;
    font.rgba.swap(merged);
    font.width = W;
    font.height = H;
    rgba_.clear();
    rgba_.shrink_to_fit();
    merged_ = true;
    LogInfo("Route art merged into the HUD texture: %ux%u", W, H);
    return true;
}

const RouteArt::View* RouteArt::GetView(const std::string& name) const
{
    auto it = views_.find(name);
    return it == views_.end() ? nullptr : &it->second;
}

std::string RouteArt::IconText(const std::string& id) const
{
    auto it = icons_.find(id);
    return it == icons_.end() ? std::string() : it->second;
}

void RouteArt::Image(OverlayFrame& out, const FontAtlas& font, const std::vector<Rect>& levels, float x0, float y0,
                     float x1, float y1, XMFLOAT4 color) const
{
    if (!merged_ || levels.empty() || font.width == 0) return;
    // The smallest level still as wide as the drawn size (a stand-in for mips).
    const float w = std::fabs(x1 - x0);
    const Rect* r = &levels[0];
    for (const Rect& l : levels)
        if (l.w >= w * 0.92f) r = &l;
    const float W = float(font.width), H = float(font.height);
    const float u0 = (r->x + 0.5f) / W, u1 = (r->x + r->w - 0.5f) / W;
    const float v0 = (float(row0_) + r->y + 0.5f) / H, v1 = (float(row0_) + r->y + r->h - 0.5f) / H;
    out.hud.push_back({{x0, y0, 0}, {u0, v0}, color});
    out.hud.push_back({{x1, y0, 0}, {u1, v0}, color});
    out.hud.push_back({{x0, y1, 0}, {u0, v1}, color});
    out.hud.push_back({{x1, y0, 0}, {u1, v0}, color});
    out.hud.push_back({{x1, y1, 0}, {u1, v1}, color});
    out.hud.push_back({{x0, y1, 0}, {u0, v1}, color});
}

void RouteArt::DrawView(OverlayFrame& out, const FontAtlas& font, const std::string& view, float x0, float y0, float w,
                        float alpha) const
{
    const View* v = GetView(view);
    if (!v) return;
    Image(out, font, v->levels, x0, y0, x0 + w, y0 + w * v->aspect, XMFLOAT4(1, 1, 1, alpha));
}

void RouteArt::Medal(OverlayFrame& out, const FontAtlas& font, const std::string& id, XMFLOAT2 c, float r,
                     float alpha) const
{
    auto it = medals_.find(id);
    if (it == medals_.end()) return;
    const float half = r / std::max(0.05f, medalDisc_) * 0.5f;
    Image(out, font, it->second, c.x - half, c.y - half, c.x + half, c.y + half, XMFLOAT4(1, 1, 1, alpha));
}
