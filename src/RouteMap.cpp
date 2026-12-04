#include "RouteMap.h"

#include "CourseScene.h"
#include "Renderer.h"

#include <cmath>
#include <fstream>
#include <iterator>
#include <sstream>

using namespace DirectX;

namespace
{
XMFLOAT4 Col(float r, float g, float b, float a) { return XMFLOAT4(r, g, b, a); }
XMFLOAT4 Fade(XMFLOAT4 c, float a) { return XMFLOAT4(c.x, c.y, c.z, c.w * a); }

const XMFLOAT4 kPanel = Col(0.055f, 0.086f, 0.17f, 0.88f);
const XMFLOAT4 kLand = Col(0.886f, 0.808f, 0.627f, 1.0f);
const XMFLOAT4 kLake = Col(0.204f, 0.361f, 0.588f, 1.0f);
const XMFLOAT4 kCoast = Col(0.97f, 0.925f, 0.81f, 1.0f);
const XMFLOAT4 kRoad = Col(0.38f, 0.33f, 0.27f, 1.0f);
const XMFLOAT4 kRoute = Col(0.87f, 0.235f, 0.157f, 1.0f);
const XMFLOAT4 kNext = Col(1.0f, 0.82f, 0.24f, 1.0f);
const XMFLOAT4 kWhite = Col(1.0f, 0.96f, 0.88f, 1.0f);
const XMFLOAT4 kDim = Col(0.75f, 0.8f, 0.9f, 1.0f);

std::string LegId(const Course& c, int leg) { return leg >= 0 ? c.Leg(leg).id : std::string("start"); }

std::string Clock(double s)
{
    char buf[32];
    const int m = static_cast<int>(s / 60.0);
    snprintf(buf, sizeof(buf), "%d:%05.2f", m, s - 60.0 * m);
    return buf;
}

// True when the screen point p is inside one of the triangles (map coordinates, mapped to the
// screen by P).
template <class Map>
bool InTriangles(const std::vector<XMFLOAT2>& tris, const Map& P, XMFLOAT2 p)
{
    for (size_t i = 0; i + 2 < tris.size(); i += 3)
    {
        const XMFLOAT2 a = P(tris[i]), b = P(tris[i + 1]), c = P(tris[i + 2]);
        const float d1 = (p.x - b.x) * (a.y - b.y) - (a.x - b.x) * (p.y - b.y);
        const float d2 = (p.x - c.x) * (b.y - c.y) - (b.x - c.x) * (p.y - c.y);
        const float d3 = (p.x - a.x) * (c.y - a.y) - (c.x - a.x) * (p.y - a.y);
        if (!((d1 < 0 || d2 < 0 || d3 < 0) && (d1 > 0 || d2 > 0 || d3 > 0))) return true;
    }
    return false;
}
// Illustrated maps: ink, paper and gold of tools/routeart/paint.py.
const XMFLOAT4 kInk = Col(0.204f, 0.149f, 0.110f, 1.0f);
const XMFLOAT4 kPaper = Col(0.941f, 0.894f, 0.784f, 1.0f);
const XMFLOAT4 kGold = Col(0.839f, 0.675f, 0.322f, 1.0f);
const XMFLOAT4 kNavy = Col(0.086f, 0.133f, 0.227f, 0.94f);

// Point at fraction t of a polyline's length, and the polyline up to there.
XMFLOAT2 AlongPolyline(const std::vector<XMFLOAT2>& pts, float t, std::vector<XMFLOAT2>* head = nullptr)
{
    if (pts.empty()) return {};
    float total = 0.0f;
    for (size_t i = 0; i + 1 < pts.size(); ++i)
        total += std::hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y);
    float want = std::clamp(t, 0.0f, 1.0f) * total, acc = 0.0f;
    if (head) head->assign(1, pts[0]);
    for (size_t i = 0; i + 1 < pts.size(); ++i)
    {
        const float seg = std::hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y);
        if (acc + seg >= want)
        {
            const float f = seg > 1e-6f ? (want - acc) / seg : 0.0f;
            const XMFLOAT2 q(pts[i].x + (pts[i + 1].x - pts[i].x) * f, pts[i].y + (pts[i + 1].y - pts[i].y) * f);
            if (head) head->push_back(q);
            return q;
        }
        acc += seg;
        if (head) head->push_back(pts[i + 1]);
    }
    return pts.back();
}
} // namespace

bool RouteMap::Load(const std::wstring& path)
{
    std::ifstream f(path);
    if (!f) return false;
    std::string ln;
    while (std::getline(f, ln))
    {
        std::istringstream in(ln);
        std::string key;
        if (!(in >> key) || key[0] == '#') continue;
        if (key == "aspect") in >> aspect_;
        else if (key == "land" || key == "lake")
        {
            std::vector<XMFLOAT2>& dst = key == "land" ? land_ : lake_;
            for (int k = 0; k < 3; ++k)
            {
                XMFLOAT2 p;
                in >> p.x >> p.y;
                dst.push_back(p);
            }
        }
        else if (key == "coast")
        {
            XMFLOAT2 p;
            coasts_.emplace_back(); // every "coast" line is a land mass of its own
            while (in >> p.x >> p.y) coasts_.back().push_back(p);
        }
        else if (key == "start")
        {
            XMFLOAT2 p;
            in >> p.x >> p.y;
            nodes_["start"] = p;
            std::getline(in, startName_);
            if (!startName_.empty() && startName_[0] == ' ') startName_.erase(0, 1);
        }
        else if (key == "goal")
        {
            std::getline(in, goal_);
            if (!goal_.empty() && goal_[0] == ' ') goal_.erase(0, 1);
        }
        else if (key == "node")
        {
            std::string id;
            XMFLOAT2 p;
            in >> id >> p.x >> p.y;
            nodes_[id] = p;
        }
        else if (key == "edge")
        {
            Edge e;
            in >> e.from >> e.to;
            XMFLOAT2 p;
            while (in >> p.x >> p.y) e.pts.push_back(p);
            edges_.push_back(std::move(e));
        }
    }
    if (land_.empty()) LogWarn("Route map %s: no outline", WideToUtf8(path).c_str());
    else LogInfo("Route map: %zu land triangles, %zu nodes, %zu legs drawn", land_.size() / 3, nodes_.size(), edges_.size());
    return !land_.empty();
}

void RouteMap::Shape(OverlayFrame& out, const FontAtlas& font, XMFLOAT2 a, XMFLOAT2 b, XMFLOAT2 c, XMFLOAT4 color) const
{
    const FontAtlas::Glyph& g = font.Get(char(127));
    const XMFLOAT2 uv((g.u0 + g.u1) * 0.5f, (g.v0 + g.v1) * 0.5f);
    out.hud.push_back({{a.x, a.y, 0}, uv, color});
    out.hud.push_back({{b.x, b.y, 0}, uv, color});
    out.hud.push_back({{c.x, c.y, 0}, uv, color});
}

void RouteMap::Rect(OverlayFrame& out, const FontAtlas& font, float x0, float y0, float x1, float y1, XMFLOAT4 color) const
{
    Shape(out, font, {x0, y0}, {x1, y0}, {x0, y1}, color);
    Shape(out, font, {x1, y0}, {x1, y1}, {x0, y1}, color);
}

void RouteMap::Line(OverlayFrame& out, const FontAtlas& font, XMFLOAT2 a, XMFLOAT2 b, float width, XMFLOAT4 color) const
{
    const float dx = b.x - a.x, dy = b.y - a.y;
    const float n = std::sqrt(dx * dx + dy * dy);
    if (n < 1e-3f) return;
    const float ox = -dy / n * width * 0.5f, oy = dx / n * width * 0.5f;
    // Slightly longer, so consecutive segments of a polyline overlap at the joints.
    const float ex = dx / n * width * 0.35f, ey = dy / n * width * 0.35f;
    const XMFLOAT2 p0(a.x - ex + ox, a.y - ey + oy), p1(b.x + ex + ox, b.y + ey + oy);
    const XMFLOAT2 p2(b.x + ex - ox, b.y + ey - oy), p3(a.x - ex - ox, a.y - ey - oy);
    Shape(out, font, p0, p1, p2, color);
    Shape(out, font, p0, p2, p3, color);
}

void RouteMap::Disc(OverlayFrame& out, const FontAtlas& font, XMFLOAT2 c, float r, XMFLOAT4 color) const
{
    constexpr int kSeg = 20;
    for (int k = 0; k < kSeg; ++k)
    {
        const float a0 = 6.2831853f * k / kSeg, a1 = 6.2831853f * (k + 1) / kSeg;
        Shape(out, font, c, {c.x + r * std::cos(a0), c.y + r * std::sin(a0)}, {c.x + r * std::cos(a1), c.y + r * std::sin(a1)},
              color);
    }
}

void RouteMap::Ring(OverlayFrame& out, const FontAtlas& font, XMFLOAT2 c, float r0, float r1, XMFLOAT4 color) const
{
    constexpr int kSeg = 40;
    for (int k = 0; k < kSeg; ++k)
    {
        const float a0 = 6.2831853f * k / kSeg, a1 = 6.2831853f * (k + 1) / kSeg;
        const XMFLOAT2 i0(c.x + r0 * std::cos(a0), c.y + r0 * std::sin(a0)), i1(c.x + r0 * std::cos(a1), c.y + r0 * std::sin(a1));
        const XMFLOAT2 o0(c.x + r1 * std::cos(a0), c.y + r1 * std::sin(a0)), o1(c.x + r1 * std::cos(a1), c.y + r1 * std::sin(a1));
        Shape(out, font, i0, o0, o1, color);
        Shape(out, font, i0, o1, i1, color);
    }
}

void RouteMap::Polyline(OverlayFrame& out, const FontAtlas& font, const std::vector<XMFLOAT2>& pts, float width,
                        XMFLOAT4 color) const
{
    for (size_t i = 0; i + 1 < pts.size(); ++i) Line(out, font, pts[i], pts[i + 1], width, color);
}

void RouteMap::Dashes(OverlayFrame& out, const FontAtlas& font, const std::vector<XMFLOAT2>& pts, float on, float off,
                      float phase, float width, XMFLOAT4 color) const
{
    const float period = on + off;
    if (period <= 0.0f) return;
    float s = 0.0f;
    for (size_t i = 0; i + 1 < pts.size(); ++i)
    {
        const XMFLOAT2 a = pts[i], b = pts[i + 1];
        const float seg = std::hypot(b.x - a.x, b.y - a.y);
        if (seg < 1e-4f) continue;
        // dash intervals [k * period - phase, k * period - phase + on) intersecting [s, s + seg)
        float k0 = std::floor((s + phase) / period);
        for (float k = k0; k * period - phase < s + seg; k += 1.0f)
        {
            const float d0 = std::max(s, k * period - phase), d1 = std::min(s + seg, k * period - phase + on);
            if (d1 <= d0) continue;
            const float f0 = (d0 - s) / seg, f1 = (d1 - s) / seg;
            const XMFLOAT2 p0(a.x + (b.x - a.x) * f0, a.y + (b.y - a.y) * f0), p1(a.x + (b.x - a.x) * f1, a.y + (b.y - a.y) * f1);
            const float dx = p1.x - p0.x, dy = p1.y - p0.y, n = std::hypot(dx, dy);
            if (n < 1e-3f) continue;
            const float ox = -dy / n * width * 0.5f, oy = dx / n * width * 0.5f;
            Shape(out, font, {p0.x + ox, p0.y + oy}, {p1.x + ox, p1.y + oy}, {p1.x - ox, p1.y - oy}, color);
            Shape(out, font, {p0.x + ox, p0.y + oy}, {p1.x - ox, p1.y - oy}, {p0.x - ox, p0.y - oy}, color);
        }
        s += seg;
    }
}

float RouteMap::TextWidth(const FontAtlas& font, const std::string& s, float size) const
{
    const float scale = size / std::max(1.0f, font.lineHeight);
    float w = 0.0f;
    for (char c : s) w += font.Get(c).advance * scale;
    return w;
}

void RouteMap::Text(OverlayFrame& out, const FontAtlas& font, const std::string& s, float x, float y, float size,
                    XMFLOAT4 color, float align) const
{
    const float scale = size / std::max(1.0f, font.lineHeight);
    const float pad = font.Pad() * scale;
    x -= TextWidth(font, s, size) * align;
    for (int pass = 0; pass < 2; ++pass)
    {
        const float off = pass == 0 ? std::max(1.0f, size * 0.06f) : 0.0f;
        const XMFLOAT4 c = pass == 0 ? Col(0, 0, 0, 0.6f * color.w) : color;
        float cx = x;
        for (char ch : s)
        {
            const FontAtlas::Glyph& g = font.Get(ch);
            if (ch != ' ')
            {
                const float x0 = cx - pad + off, y0 = y - pad + off;
                const float x1 = x0 + g.w * scale, y1 = y0 + g.h * scale;
                out.hud.push_back({{x0, y0, 0}, {g.u0, g.v0}, c});
                out.hud.push_back({{x1, y0, 0}, {g.u1, g.v0}, c});
                out.hud.push_back({{x0, y1, 0}, {g.u0, g.v1}, c});
                out.hud.push_back({{x1, y0, 0}, {g.u1, g.v0}, c});
                out.hud.push_back({{x1, y1, 0}, {g.u1, g.v1}, c});
                out.hud.push_back({{x0, y1, 0}, {g.u0, g.v1}, c});
            }
            cx += g.advance * scale;
        }
    }
}

// The map in a panel at (x0, y0), w pixels wide: land, lakes, coast, every leg, the route
// driven (red), the next legs of the player's fork (yellow), nodes, the player's position.
void RouteMap::DrawMap(OverlayFrame& out, const FontAtlas& font, const CourseScene& scene, float x0, float y0, float w,
                       float alpha, bool labels) const
{
    const Course& c = scene.GetCourse();
    const Course::Car& p = c.CarState(c.Player());
    const float h = w * aspect_;
    const float pad = w * 0.04f;
    Rect(out, font, x0 - pad, y0 - pad, x0 + w + pad, y0 + h + pad, Fade(kPanel, alpha));
    auto P = [&](XMFLOAT2 q) { return XMFLOAT2(x0 + q.x * w, y0 + q.y * w); };
    for (size_t i = 0; i + 2 < land_.size(); i += 3) Shape(out, font, P(land_[i]), P(land_[i + 1]), P(land_[i + 2]), Fade(kLand, alpha));
    for (size_t i = 0; i + 2 < lake_.size(); i += 3) Shape(out, font, P(lake_[i]), P(lake_[i + 1]), P(lake_[i + 2]), Fade(kLake, alpha));
    const float lw = std::max(1.5f, w * 0.0025f);
    for (const auto& coast : coasts_)
        for (size_t i = 0; i < coast.size(); ++i)
            Line(out, font, P(coast[i]), P(coast[(i + 1) % coast.size()]), lw, Fade(kCoast, alpha));

    // Edges: (from, to) driven / next / other.
    const std::string cur = c.Leg(p.leg).id;
    const std::string prev = p.route.size() >= 2 ? c.Leg(p.route[p.route.size() - 2]).id : std::string("start");
    std::vector<std::pair<std::string, std::string>> driven;
    for (size_t i = 0; i < p.route.size(); ++i)
        driven.push_back({i == 0 ? std::string("start") : LegId(c, p.route[i - 1]), LegId(c, p.route[i])});
    const CourseLeg& L = c.Leg(p.leg);
    for (int pass = 0; pass < 3; ++pass)
    {
        for (const Edge& e : edges_)
        {
            const bool isDriven = std::find(driven.begin(), driven.end(), std::make_pair(e.from, e.to)) != driven.end();
            bool isNext = false;
            if (e.from == cur)
                for (const CourseArm& a : L.arms) isNext |= a.child >= 0 && c.Leg(a.child).id == e.to;
            const bool current = e.from == prev && e.to == cur;
            // Pass 0: every leg not driven (and the current one in full, under its progress).
            if (pass == 0 && isDriven && !current) continue;
            if (pass == 0 && isNext) continue;
            if (pass == 1 && !isNext) continue;
            if (pass == 2 && !isDriven) continue;
            // The current edge is red up to the player's progress along the leg.
            const float t = current ? std::min(1.0f, p.s / std::max(1.0f, L.length)) : 1.0f;
            const XMFLOAT4 col = pass == 0 ? kRoad : (pass == 1 ? kNext : kRoute);
            const float width = pass == 0 ? lw * 1.6f : lw * 3.2f;
            const size_t n = e.pts.size();
            for (size_t i = 0; i + 1 < n; ++i)
            {
                const float ta = float(i) / float(n - 1), tb = float(i + 1) / float(n - 1);
                if (pass == 2 && ta >= t) break;
                XMFLOAT2 b = e.pts[i + 1];
                if (pass == 2 && tb > t)
                {
                    const float f = (t - ta) / (tb - ta);
                    b = XMFLOAT2(e.pts[i].x + (b.x - e.pts[i].x) * f, e.pts[i].y + (b.y - e.pts[i].y) * f);
                }
                Line(out, font, P(e.pts[i]), P(b), width, Fade(col, alpha));
            }
            if (current && pass == 2)
            {
                // Player marker at the progress point.
                const float ft = t * float(n - 1);
                const size_t i = std::min(n - 2, static_cast<size_t>(ft));
                const float f = ft - float(i);
                const XMFLOAT2 q(e.pts[i].x + (e.pts[i + 1].x - e.pts[i].x) * f, e.pts[i].y + (e.pts[i + 1].y - e.pts[i].y) * f);
                Disc(out, font, P(q), lw * 4.0f, Fade(kWhite, alpha));
                Disc(out, font, P(q), lw * 2.6f, Fade(kRoute, alpha));
            }
        }
    }
    const float text = std::max(10.0f, w * 0.016f);
    struct Label
    {
        std::string s;
        float x, y, size, align;
        XMFLOAT4 color, plate;
    };
    std::vector<Label> names;
    for (const auto& kv : nodes_)
    {
        const XMFLOAT2 q = P(kv.second);
        int idx = -1;
        for (const CourseLeg& leg : c.Legs())
            if (leg.id == kv.first) idx = leg.index;
        const bool leaf = idx >= 0 && c.Leg(idx).Terminal();
        const bool on = kv.first == "start" ||
                        std::find_if(driven.begin(), driven.end(), [&](const auto& d) { return d.second == kv.first; }) != driven.end();
        Disc(out, font, q, lw * (leaf ? 3.6f : 2.8f), Fade(kWhite, alpha));
        Disc(out, font, q, lw * (leaf ? 2.6f : 1.9f), Fade(on ? kRoute : (leaf ? Col(0.16f, 0.27f, 0.47f, 1) : Col(0.25f, 0.25f, 0.25f, 1)), alpha));
        if (!labels) continue;
        if (kv.first == "start")
            names.push_back({startName_, q.x - lw * 5.0f, q.y - text * 1.6f, text * 1.1f, 1.0f, kWhite, Fade(kPanel, 0.8f)});
        else if (idx >= 0 && leaf)
            names.push_back({c.Leg(idx).name, q.x + lw * 5.0f, q.y - text * 0.6f, text * 1.2f, 0.0f, kWhite, Fade(kPanel, 0.8f)});
        else if (idx >= 0)
        {
            // A stage name sits on a plate of the land's colour above its node; where that plate
            // would stick out of the land or over a lake (North Shore, on the map's top edge at
            // Lake Superior), it moves aside or below the node.
            const std::string& s = c.Leg(idx).name;
            const float tw = TextWidth(font, s, text);
            const struct { float x, y, align; } spots[] = {{q.x, q.y - text * 1.9f, 0.5f},
                                                           {q.x + text * 0.6f, q.y - text * 1.9f, 1.0f},
                                                           {q.x - text * 0.6f, q.y - text * 1.9f, 0.0f},
                                                           {q.x, q.y + text * 0.95f, 0.5f}};
            size_t pick = 0;
            for (size_t k = 0; k < std::size(spots); ++k)
            {
                const float px = spots[k].x - tw * spots[k].align - text * 0.22f, py = spots[k].y - text * 0.02f;
                const float qx = px + tw + text * 0.44f, qy = spots[k].y + text * 0.98f;
                bool fits = true;
                for (const XMFLOAT2& corner : {XMFLOAT2(px, py), XMFLOAT2(qx, py), XMFLOAT2(px, qy), XMFLOAT2(qx, qy)})
                    fits = fits && InTriangles(land_, P, corner) && !InTriangles(lake_, P, corner);
                if (fits)
                {
                    pick = k;
                    break;
                }
            }
            names.push_back({s, spots[pick].x, spots[pick].y, text, spots[pick].align, Col(0.24f, 0.16f, 0.08f, 1),
                             Fade(kLand, 0.92f)});
        }
    }
    // Names last, each on a small plate of its background's colour: the legs' lines pass under
    // them instead of through the letters.
    for (const Label& n : names)
    {
        const float tw = TextWidth(font, n.s, n.size);
        const float px = n.x - tw * n.align - n.size * 0.22f;
        Rect(out, font, px, n.y - n.size * 0.02f, px + tw + n.size * 0.44f, n.y + n.size * 0.98f, Fade(n.plate, alpha));
        Text(out, font, n.s, n.x, n.y, n.size, Fade(n.color, alpha), n.align);
    }
}

// Illustrated map of a view with the route over it. Full view: the medallions are in the
// texture, rings mark the nodes driven (red), the leg's end (gold, pulsing) and the fork's
// options (yellow); progress map: dots for the nodes and small medallions for the leg's end and
// the options.
void RouteMap::DrawArtMap(OverlayFrame& out, const FontAtlas& font, const CourseScene& scene, const std::string& viewName,
                          float x0, float y0, float w, float alpha, double time) const
{
    const RouteArt::View* v = art_ ? art_->GetView(viewName) : nullptr;
    if (!v || v->levels.empty()) return;
    const bool full = viewName == "full";
    art_->DrawView(out, font, viewName, x0, y0, w, alpha);
    const float h = w * v->aspect;
    auto P = [&](XMFLOAT2 q) { return XMFLOAT2(x0 + q.x * w, y0 + q.y * h); };
    auto Pts = [&](const std::vector<XMFLOAT2>& in) {
        std::vector<XMFLOAT2> o;
        o.reserve(in.size());
        for (const XMFLOAT2& q : in) o.push_back(P(q));
        return o;
    };
    const Course& c = scene.GetCourse();
    const Course::Car& p = c.CarState(c.Player());
    const CourseLeg& L = c.Leg(p.leg);
    const float ft = static_cast<float>(time);
    const float pulse = 0.5f + 0.5f * std::sin(ft * 5.0f);
    // Widths from the painted roads (11 texels on the 2560 map, 8 on the progress map).
    const float scale = w / std::max(1.0f, v->levels[0].w);
    const float road = (full ? 11.0f : 8.25f) * scale;
    const float wOut = std::max(4.0f, road * 1.45f), wCore = std::max(2.5f, road * 0.85f);

    const std::string cur = L.id;
    std::vector<std::pair<std::string, std::string>> driven;
    for (size_t i = 0; i < p.route.size(); ++i)
        driven.push_back({i == 0 ? std::string("start") : LegId(c, p.route[i - 1]), LegId(c, p.route[i])});
    const std::string prev = driven.empty() ? std::string("start") : driven.back().first;
    const bool start = time < startScreen && !c.Over();
    std::vector<std::pair<std::string, int>> nexts; // (leg id, arm)
    if (!c.Over() && !start) // the start screen shows the first leg only
        for (int arm = 0; arm < 2; ++arm)
            if (L.arms[arm].child >= 0 && (!p.decided || p.set == arm)) nexts.push_back({c.Leg(L.arms[arm].child).id, arm});

    // Next legs: yellow, marching dashes (the arm chosen brighter).
    for (const auto& nx : nexts)
        if (const RouteArt::Edge* e = v->Find(cur, nx.first))
        {
            const std::vector<XMFLOAT2> q = Pts(e->pts);
            const bool chosen = p.set == nx.second;
            Polyline(out, font, q, wOut, Fade(kInk, alpha * (chosen ? 0.9f : 0.55f)));
            Dashes(out, font, q, road * 2.2f + 3.0f, road * 1.4f + 2.0f, -ft * road * 6.0f, wCore,
                   Fade(kNext, alpha * (chosen ? 1.0f : 0.55f)));
        }
    // Route driven: white edge, red core; the current leg up to the car, the rest of it ahead in
    // yellow dashes; white dashes run along the whole route.
    std::vector<XMFLOAT2> trail;
    XMFLOAT2 car = {};
    bool haveCar = false;
    for (const auto& d : driven)
    {
        const RouteArt::Edge* e = v->Find(d.first, d.second);
        if (!e) continue;
        std::vector<XMFLOAT2> q = Pts(e->pts);
        const bool current = d.first == prev && d.second == cur;
        if (current && !p.finished)
        {
            const float t = start ? 0.0f : std::min(1.0f, p.s / std::max(1.0f, L.length));
            std::vector<XMFLOAT2> head;
            car = AlongPolyline(q, t, &head);
            haveCar = true;
            Polyline(out, font, q, wOut * 0.8f, Fade(kInk, alpha * 0.7f));
            Dashes(out, font, q, road * 1.6f + 2.0f, road * 1.6f + 2.0f, -ft * road * 4.0f, wCore * 0.8f,
                   Fade(kNext, alpha * 0.9f));
            q.swap(head);
        }
        if (q.size() < 2) continue;
        Polyline(out, font, q, wOut, Fade(kWhite, alpha));
        Polyline(out, font, q, wCore, Fade(kRoute, alpha));
        trail.insert(trail.end(), q.begin(), q.end());
    }
    if (trail.size() >= 2)
        Dashes(out, font, trail, road * 1.2f + 1.5f, road * 4.0f + 6.0f, -ft * road * 5.0f, std::max(1.5f, wCore * 0.35f),
               Fade(kWhite, alpha * 0.85f));

    // Nodes.
    for (const auto& kv : v->nodes)
    {
        const XMFLOAT2 q = P(kv.second.p);
        const bool visited = std::find_if(driven.begin(), driven.end(), [&](const auto& d) {
                                 return d.first == kv.first || (d.second == kv.first && kv.first != cur);
                             }) != driven.end();
        const bool target = kv.first == cur;
        const bool option = std::find_if(nexts.begin(), nexts.end(), [&](const auto& n) { return n.first == kv.first; }) !=
                            nexts.end();
        if (full)
        {
            const float r = kv.second.r * w;
            if (target)
                Ring(out, font, q, r * 1.0f, r * (1.12f + 0.08f * pulse), Fade(p.finished ? kGold : kNext, alpha * (0.6f + 0.4f * pulse)));
            else if (visited)
                Ring(out, font, q, r * 0.98f, r * 1.1f, Fade(kRoute, alpha));
            else if (option)
                Ring(out, font, q, r * 0.98f, r * 1.12f, Fade(kNext, alpha * (0.5f + 0.5f * pulse)));
        }
        else
        {
            const float r = std::max(3.0f, w * 0.011f);
            Disc(out, font, q, r * 1.45f, Fade(kInk, alpha));
            Disc(out, font, q, r, Fade(visited || target ? kRoute : Col(0.95f, 0.92f, 0.84f, 1), alpha));
        }
    }
    // Car marker: a pulsing halo, a red dot with a white rim.
    if (haveCar)
    {
        const float r = std::max(4.0f, wOut * 0.9f);
        Disc(out, font, car, r * (1.6f + 0.9f * pulse), Fade(kWhite, alpha * 0.35f * (1.0f - pulse) + 0.1f));
        Disc(out, font, car, r * 1.25f, Fade(kWhite, alpha));
        Disc(out, font, car, r * 0.85f, Fade(kRoute, alpha));
    }
    // Progress map: the leg's end and the options as small medallions.
    if (!full)
    {
        const float r = std::max(11.0f, w * 0.045f);
        std::vector<std::string> show;
        if (!nexts.empty())
            for (const auto& n : nexts) show.push_back(n.first);
        else if (!p.finished)
            show.push_back(cur);
        for (const std::string& id : show)
        {
            auto it = v->nodes.find(id);
            if (it == v->nodes.end()) continue;
            const XMFLOAT2 q = P(it->second.p);
            Ring(out, font, q, r * 0.98f, r * 1.16f, Fade(id == cur ? kNext : kGold, alpha));
            art_->Medal(out, font, id, q, r, alpha);
        }
    }
}

void RouteMap::BuildArtScreens(OverlayFrame& out, const FontAtlas& font, const CourseScene& scene, double time, float W,
                               float H, bool forkPanel) const
{
    const Course& c = scene.GetCourse();
    const Course::Car& p = c.CarState(c.Player());
    const CourseLeg& L = c.Leg(p.leg);
    const float s = H / 1080.0f;
    const float ft = static_cast<float>(time);
    const float pulse = 0.5f + 0.5f * std::sin(ft * 5.0f);
    const bool start = time < startScreen && !c.Over();
    const bool over = c.Over();

    // Fork ahead: a card per road with the medallion of the leg it leads to.
    float cardsLeft = W;
    if (forkPanel)
    {
        const float bw = 520.0f * s, bh = 196.0f * s, gap = 44.0f * s;
        const float y0 = H - 300.0f * s;
        const float r = 72.0f * s;
        cardsLeft = W * 0.5f - gap * 0.5f - bw;
        for (int arm = 0; arm < 2; ++arm)
        {
            const int child = L.arms[arm].child;
            if (child < 0) continue;
            const CourseLeg& n = c.Leg(child);
            const float x0 = arm == 0 ? W * 0.5f - gap * 0.5f - bw : W * 0.5f + gap * 0.5f;
            const bool chosen = p.set == arm;
            const XMFLOAT4 frame = chosen ? (p.decided ? kRoute : kNext) : Col(0.45f, 0.5f, 0.62f, 1);
            const float bt = (chosen ? 4.0f : 2.0f) * s;
            Rect(out, font, x0 + 7 * s, y0 + 9 * s, x0 + bw + 7 * s, y0 + bh + 9 * s, Col(0, 0, 0, 0.35f));
            Rect(out, font, x0, y0, x0 + bw, y0 + bh, kNavy);
            Rect(out, font, x0 - bt, y0 - bt, x0 + bw + bt, y0, frame);
            Rect(out, font, x0 - bt, y0 + bh, x0 + bw + bt, y0 + bh + bt, frame);
            Rect(out, font, x0 - bt, y0, x0, y0 + bh, frame);
            Rect(out, font, x0 + bw, y0, x0 + bw + bt, y0 + bh, frame);
            const XMFLOAT2 mc(arm == 0 ? x0 + 22 * s + r : x0 + bw - 22 * s - r, y0 + bh * 0.5f + 10 * s);
            if (chosen) Ring(out, font, mc, r * 1.0f, r * (1.1f + 0.06f * pulse), Fade(frame, 0.7f + 0.3f * pulse));
            art_->Medal(out, font, n.id, mc, r, 1.0f);
            const float tx = arm == 0 ? mc.x + r + 26 * s : mc.x - r - 26 * s;
            const float align = arm == 0 ? 0.0f : 1.0f;
            const float room = bw - 2 * r - 70 * s;
            float size = 34.0f * s;
            const float tw = TextWidth(font, n.name, size);
            if (tw > room) size *= room / tw;
            Text(out, font, arm == 0 ? "< LEFT" : "RIGHT >", tx, y0 + 18 * s, 22.0f * s, frame, align);
            Text(out, font, n.name, tx, y0 + 54 * s, size, kWhite, align);
            Text(out, font, n.region, tx, y0 + 102 * s, 20.0f * s, kDim, align);
            char buf[32];
            snprintf(buf, sizeof(buf), "STAGE %d", n.stage);
            Text(out, font, buf, tx, y0 + 138 * s, 18.0f * s, kGold, align);
        }
        Text(out, font, p.decided ? "ROAD CHOSEN" : scene.PlayerDrives() ? "FORK AHEAD  -  STEER INTO AN ARM"
                                                                           : "FORK AHEAD  -  LEFT / RIGHT TO CHOOSE", W * 0.5f, y0 - 46.0f * s,
             22.0f * s, p.decided ? kRoute : kNext, 0.5f);
    }

    // Progress map (not over the fork cards).
    if (progressMap && !start && !over)
        if (const RouteArt::View* mv = art_->GetView("mini"))
        {
            float mw = 340.0f * s, mh = mw * mv->aspect;
            if (mh > 340.0f * s)
            {
                mh = 340.0f * s;
                mw = mh / mv->aspect;
            }
            const float margin = 26.0f * s;
            const float x0 = progressTopRight ? W - margin - mw : margin;
            const float y0 = progressTopRight ? 190.0f * s : H - margin - mh;
            if (progressTopRight || !forkPanel || x0 + mw + 24.0f * s < cardsLeft)
            {
                const float b = 4.0f * s;
                Rect(out, font, x0 - b * 2.2f, y0 - b * 2.2f, x0 + mw + b * 2.2f, y0 + mh + b * 2.2f, Fade(kInk, 0.9f));
                Rect(out, font, x0 - b, y0 - b, x0 + mw + b, y0 + mh + b, kGold);
                DrawArtMap(out, font, scene, "mini", x0, y0, mw, 0.96f, time);
            }
        }

    if (!start && !over) return;
    const RouteArt::View* fv = art_->GetView("full");
    if (!fv) return;
    const float a = start ? static_cast<float>(std::min(1.0, (startScreen - time) / 0.8)) : 1.0f;
    Rect(out, font, 0, 0, W, H, Col(0.02f, 0.03f, 0.06f, 0.6f * a));
    if (start)
    {
        // The map as large as fits, a banner under it.
        const float w = std::min(W * 0.95f, H * 0.85f / fv->aspect);
        const float x0 = (W - w) * 0.5f, y0 = H * 0.03f;
        DrawArtMap(out, font, scene, "full", x0, y0, w, a, time);
        const std::string line = "from " + c.StartName() + " to " + goal_ + ": pick a road at every fork";
        const float by = y0 + w * fv->aspect + 14.0f * s;
        const float tw = TextWidth(font, line, 28.0f * s);
        Rect(out, font, W * 0.5f - tw * 0.5f - 28 * s, by, W * 0.5f + tw * 0.5f + 28 * s, by + 50 * s, Fade(kNavy, a));
        Rect(out, font, W * 0.5f - tw * 0.5f - 28 * s, by, W * 0.5f + tw * 0.5f + 28 * s, by + 3 * s, Fade(kGold, a));
        Text(out, font, line, W * 0.5f, by + 9 * s, 28.0f * s, Fade(kWhite, a), 0.5f);
        return;
    }
    // Finish / time out: title band, the map with the route, the legs driven as medallions.
    std::string title = c.Title(), sub;
    if (c.TimeOut())
    {
        title = "TIME OUT";
        sub = "on " + L.name + " - " + c.RouteText(c.Player());
    }
    else
    {
        title = "FINISH  " + L.name;
        sub = "total " + Clock(c.ElapsedAtFinish()) + "  -  route " + c.RouteText(c.Player());
    }
    const float band = 122.0f * s;
    Rect(out, font, 0, 0, W, band, kNavy);
    Rect(out, font, 0, band, W, band + 4 * s, kGold);
    Text(out, font, title, W * 0.5f, 14.0f * s, 54.0f * s, kWhite, 0.5f);
    Text(out, font, sub, W * 0.5f, 78.0f * s, 26.0f * s, kDim, 0.5f);
    const float stripH = 230.0f * s;
    const float avail = H - band - 20 * s - stripH;
    const float w = std::min(W * 0.94f, avail / fv->aspect);
    const float x0 = (W - w) * 0.5f, y0 = band + 14.0f * s;
    DrawArtMap(out, font, scene, "full", x0, y0, w, 1.0f, time);
    // The journey: start and every leg driven.
    std::vector<std::string> ids = {"start"};
    std::vector<std::string> names = {c.StartName()};
    for (int li : p.route)
    {
        ids.push_back(c.Leg(li).id);
        names.push_back(c.Leg(li).name);
    }
    const size_t n = ids.size();
    const float sy = y0 + w * fv->aspect + stripH * 0.42f;
    const float span = std::min(W * 0.84f, float(n) * 300.0f * s);
    const float step = n > 1 ? span / float(n - 1) : 0.0f;
    const float r = std::min(60.0f * s, step * 0.3f);
    const float sx0 = W * 0.5f - span * 0.5f;
    Rect(out, font, 0, sy - r * 1.55f, W, std::min(H, sy + r * 2.5f), Col(0.02f, 0.03f, 0.06f, 0.55f));
    if (n > 1)
    {
        const XMFLOAT2 a0(sx0, sy), a1(sx0 + span, sy);
        Line(out, font, a0, a1, 16.0f * s, kWhite);
        Line(out, font, a0, a1, 10.0f * s, kRoute);
        Dashes(out, font, {a0, a1}, 10.0f * s, 26.0f * s, -ft * 60.0f * s, 3.0f * s, kWhite);
    }
    for (size_t i = 0; i < n; ++i)
    {
        const XMFLOAT2 q(sx0 + step * float(i), sy);
        const bool last = i + 1 == n;
        if (last)
            Ring(out, font, q, r * 1.0f, r * (1.14f + 0.06f * pulse), c.TimeOut() ? kRoute : Fade(kGold, 0.7f + 0.3f * pulse));
        art_->Medal(out, font, ids[i], q, r, 1.0f);
        float size = 20.0f * s;
        const float tw = TextWidth(font, names[i], size);
        if (tw > step * 0.96f && step > 0) size *= step * 0.96f / tw;
        Text(out, font, names[i], q.x, q.y + r * 1.32f, size, last ? kNext : kWhite, 0.5f);
    }
}

bool RouteMap::PreviewPng(const CourseScene& scene, const std::wstring& coursePath, double t, UINT width, UINT height,
                          const std::wstring& png, const std::wstring& artPath)
{
    RouteMap map;
    const size_t slash = coursePath.find_last_of(L"/\\");
    map.Load((slash == std::wstring::npos ? std::wstring() : coursePath.substr(0, slash + 1)) + L"route_map.txt");
    FontAtlas font;
    if (!font.Build(64)) return false;
    RouteArt art;
    if (art.Load(RouteArt::Find(coursePath, artPath)) && art.MergeInto(font)) map.SetArt(&art);
    if (!map.Loaded()) return false;
    OverlayFrame f;
    map.Build(f, font, scene, t, width, height);
    const bool ok = WriteHudPng(f, font, width, height, png);
    if (ok) LogInfo("Course HUD preview (CPU): %s, %zu triangles", WideToUtf8(png).c_str(), f.hud.size() / 3);
    return ok;
}

bool RouteMap::WriteHudPng(const OverlayFrame& f, const FontAtlas& font, UINT width, UINT height, const std::wstring& png)
{
    // Background: a sky-to-ground gradient standing in for the 3D view.
    std::vector<float> img(size_t(width) * height * 3);
    for (UINT y = 0; y < height; ++y)
        for (UINT x = 0; x < width; ++x)
        {
            const float v = float(y) / float(height);
            float* p = &img[(size_t(y) * width + x) * 3];
            p[0] = v < 0.55f ? 0.35f + 0.25f * v : 0.28f;
            p[1] = v < 0.55f ? 0.5f + 0.2f * v : 0.3f;
            p[2] = v < 0.55f ? 0.8f : 0.3f;
        }
    const std::vector<OverlayVertex>& tri = f.hud;
    for (size_t i = 0; i + 2 < tri.size(); i += 3)
    {
        const OverlayVertex& a = tri[i];
        const OverlayVertex& b = tri[i + 1];
        const OverlayVertex& c = tri[i + 2];
        const float area = (b.pos.x - a.pos.x) * (c.pos.y - a.pos.y) - (b.pos.y - a.pos.y) * (c.pos.x - a.pos.x);
        if (std::fabs(area) < 1e-6f) continue;
        const int x0 = std::max(0, int(std::floor(std::min({a.pos.x, b.pos.x, c.pos.x}))));
        const int x1 = std::min(int(width) - 1, int(std::ceil(std::max({a.pos.x, b.pos.x, c.pos.x}))));
        const int y0 = std::max(0, int(std::floor(std::min({a.pos.y, b.pos.y, c.pos.y}))));
        const int y1 = std::min(int(height) - 1, int(std::ceil(std::max({a.pos.y, b.pos.y, c.pos.y}))));
        for (int y = y0; y <= y1; ++y)
            for (int x = x0; x <= x1; ++x)
            {
                const float px = x + 0.5f, py = y + 0.5f;
                const float w0 = ((b.pos.x - px) * (c.pos.y - py) - (b.pos.y - py) * (c.pos.x - px)) / area;
                const float w1 = ((c.pos.x - px) * (a.pos.y - py) - (c.pos.y - py) * (a.pos.x - px)) / area;
                const float w2 = 1.0f - w0 - w1;
                if (w0 < 0.0f || w1 < 0.0f || w2 < 0.0f) continue;
                const float u = a.uv.x * w0 + b.uv.x * w1 + c.uv.x * w2;
                const float v = a.uv.y * w0 + b.uv.y * w1 + c.uv.y * w2;
                // bilinear texel (clamped), times the vertex colour: the HUD shader's plain effect
                const float fu = std::max(0.0f, u * font.width - 0.5f), fv = std::max(0.0f, v * font.height - 0.5f);
                const UINT u0 = std::min(font.width - 1, UINT(fu)), v0 = std::min(font.height - 1, UINT(fv));
                const UINT u1 = std::min(font.width - 1, u0 + 1), v1 = std::min(font.height - 1, v0 + 1);
                const float du = fu - std::floor(fu), dv = fv - std::floor(fv);
                float t[4];
                for (int ch = 0; ch < 4; ++ch)
                {
                    auto at = [&](UINT tu, UINT tv) { return font.rgba[(size_t(tv) * font.width + tu) * 4 + ch] / 255.0f; };
                    t[ch] = (at(u0, v0) * (1 - du) + at(u1, v0) * du) * (1 - dv) + (at(u0, v1) * (1 - du) + at(u1, v1) * du) * dv;
                }
                const float al = t[3] * a.color.w;
                float* p = &img[(size_t(y) * width + x) * 3];
                p[0] += (t[0] * a.color.x - p[0]) * al;
                p[1] += (t[1] * a.color.y - p[1]) * al;
                p[2] += (t[2] * a.color.z - p[2]) * al;
            }
    }
    std::vector<uint8_t> rgba(size_t(width) * height * 4);
    for (size_t i = 0; i < size_t(width) * height; ++i)
    {
        for (int ch = 0; ch < 3; ++ch)
            rgba[i * 4 + ch] = static_cast<uint8_t>(std::min(255.0f, std::max(0.0f, img[i * 3 + ch] * 255.0f + 0.5f)));
        rgba[i * 4 + 3] = 255;
    }
    return Renderer::WritePng(png, rgba, width, height);
}

void RouteMap::Build(OverlayFrame& out, const FontAtlas& font, const CourseScene& scene, double time, UINT width,
                     UINT height) const
{
    if (!Loaded() || font.width == 0) return;
    const Course& c = scene.GetCourse();
    const Course::Car& p = c.CarState(c.Player());
    const float W = float(width), H = float(height);
    const float s = H / 1080.0f;
    const CourseLeg& L = c.Leg(p.leg);
    // Illustrated start / finish screens cover the whole view: no clock or messages under them.
    const bool artScreen = art_ && (time < startScreen || c.Over());

    // Clock, top centre.
    if (!artScreen)
    {
        const double left = c.TimeLeft();
        const bool low = left < 10.0 && !c.Over();
        const bool blink = low && std::fmod(time, 0.5) < 0.25;
        char buf[32];
        snprintf(buf, sizeof(buf), "%d", static_cast<int>(std::ceil(left)));
        Text(out, font, "TIME", W * 0.5f, 14.0f * s, 22.0f * s, kNext, 0.5f);
        Text(out, font, buf, W * 0.5f, 34.0f * s, 64.0f * s, low ? Col(1, 0.25f, 0.2f, blink ? 0.45f : 1.0f) : kWhite, 0.5f);
        // Stage strip: one dot per stage, the current one filled; the leg's name and region, on
        // a panel (the line was faint over a busy 3D background).
        const int stages = 5;
        const float sx = W * 0.5f - (stages - 1) * 18.0f * s, sy = 112.0f * s;
        const float stripW = std::max(TextWidth(font, L.name + "  -  " + L.region, 20.0f * s), (stages - 1) * 36.0f * s + 18.0f * s);
        Rect(out, font, W * 0.5f - stripW * 0.5f - 14.0f * s, 98.0f * s, W * 0.5f + stripW * 0.5f + 14.0f * s, 154.0f * s,
             Fade(kPanel, 0.62f));
        for (int k = 1; k <= stages; ++k)
        {
            const XMFLOAT2 q(sx + (k - 1) * 36.0f * s, sy);
            Disc(out, font, q, 9.0f * s, kWhite);
            Disc(out, font, q, 6.5f * s, k < L.stage ? kRoute : (k == L.stage ? kNext : Col(0.2f, 0.22f, 0.3f, 1)));
        }
        Text(out, font, L.name + "  -  " + L.region, W * 0.5f, 128.0f * s, 20.0f * s, kDim, 0.5f);
    }

    // Checkpoint message.
    const double since = time - c.LastCheckpointTime();
    if (since >= 0.0 && since < 3.0 && !artScreen)
    {
        const float a = static_cast<float>(std::min(1.0, (3.0 - since) / 0.5));
        char buf[64];
        snprintf(buf, sizeof(buf), "CHECKPOINT  +%.0f s", c.LastCheckpointBonus());
        Text(out, font, buf, W * 0.5f, H * 0.26f, 46.0f * s, Fade(kNext, a), 0.5f);
        Text(out, font, L.name + " - " + L.region, W * 0.5f, H * 0.26f + 56.0f * s, 26.0f * s, Fade(kWhite, a), 0.5f);
    }

    // Fork ahead: the two roads and where they lead; the one chosen is highlighted.
    const float lineLen = L.Line(p.set, c.Player()).length;
    const bool forkPanel = L.Fork() && p.detected < 0 && p.s > lineLen - 1100.0f && !c.Over();
    if (art_)
    {
        BuildArtScreens(out, font, scene, time, W, H, forkPanel);
        return;
    }
    if (forkPanel)
    {
        const float bw = 380.0f * s, bh = 92.0f * s, gap = 40.0f * s;
        const float y0 = H - 250.0f * s;
        for (int arm = 0; arm < 2; ++arm)
        {
            const int child = L.arms[arm].child;
            if (child < 0) continue;
            const CourseLeg& n = c.Leg(child);
            const float x0 = arm == 0 ? W * 0.5f - gap * 0.5f - bw : W * 0.5f + gap * 0.5f;
            const bool chosen = p.set == arm;
            const XMFLOAT4 frame = chosen ? (p.decided ? kRoute : kNext) : Col(0.35f, 0.42f, 0.58f, 1);
            const float bt = (chosen ? 4.0f : 2.0f) * s;
            Rect(out, font, x0, y0, x0 + bw, y0 + bh, kPanel);
            Rect(out, font, x0 - bt, y0 - bt, x0 + bw + bt, y0, frame);
            Rect(out, font, x0 - bt, y0 + bh, x0 + bw + bt, y0 + bh + bt, frame);
            Rect(out, font, x0 - bt, y0, x0, y0 + bh, frame);
            Rect(out, font, x0 + bw, y0, x0 + bw + bt, y0 + bh, frame);
            Text(out, font, arm == 0 ? "< LEFT" : "RIGHT >", arm == 0 ? x0 + 14 * s : x0 + bw - 14 * s, y0 + 8 * s, 20.0f * s,
                 frame, arm == 0 ? 0.0f : 1.0f);
            Text(out, font, n.name, arm == 0 ? x0 + 14 * s : x0 + bw - 14 * s, y0 + 32 * s, 30.0f * s, kWhite,
                 arm == 0 ? 0.0f : 1.0f);
            Text(out, font, n.region, arm == 0 ? x0 + 14 * s : x0 + bw - 14 * s, y0 + 66 * s, 18.0f * s, kDim,
                 arm == 0 ? 0.0f : 1.0f);
        }
        Text(out, font, p.decided ? "ROAD CHOSEN" : scene.PlayerDrives() ? "FORK AHEAD  -  STEER INTO AN ARM"
                                                                           : "FORK AHEAD  -  LEFT / RIGHT TO CHOOSE", W * 0.5f, y0 - 40.0f * s,
             22.0f * s, p.decided ? kRoute : kNext, 0.5f);
        // Small map bottom left (the lap HUD's track map is off in course mode): top right it
        // covered the right-hand destination board of the gantry. Narrow enough to stay clear
        // of the boxes.
        const float mw = std::min(340.0f * s, W * 0.5f - bw - gap * 0.5f - 70.0f * s);
        if (mw > 120.0f * s)
        {
            const float mpad = mw * 0.04f, margin = 24.0f * s;
            DrawMap(out, font, scene, margin + mpad, H - margin - mpad - mw * aspect_, mw, 0.92f, false);
        }
    }

    // Start and end screens: the whole map.
    const bool start = time < startScreen;
    if (start || c.Over())
    {
        const float a = start ? static_cast<float>(std::min(1.0, (startScreen - time) / 0.8)) : 1.0f;
        const float w = std::min(W * 0.68f, (H * 0.58f) / aspect_);
        const float x0 = (W - w) * 0.5f, y0 = H * 0.31f;
        const float top = y0 - w * 0.04f; // the panel's top edge
        // Title band on the same panel: the title and its line were hard to read over a busy
        // scene (MAP1's gantry at Monument City).
        Rect(out, font, x0 - w * 0.04f, top - 112.0f * s, x0 + w * 1.04f, top, Fade(kPanel, a));
        DrawMap(out, font, scene, x0, y0, w, a, true);
        std::string title = c.Title(), sub;
        if (c.TimeOut())
        {
            title = "TIME OUT";
            sub = "on " + L.name + " - " + c.RouteText(c.Player());
        }
        else if (p.finished)
        {
            title = "FINISH  " + L.name;
            sub = "total " + Clock(c.ElapsedAtFinish()) + "  -  route " + c.RouteText(c.Player());
        }
        else
        {
            sub = "from " + c.StartName() + " to " + goal_ + ": pick a road at every fork";
        }
        Text(out, font, title, W * 0.5f, top - 100.0f * s, 52.0f * s, Fade(kWhite, a), 0.5f);
        Text(out, font, sub, W * 0.5f, top - 38.0f * s, 26.0f * s, Fade(kDim, a), 0.5f);
    }
}

bool RouteMap::FullMap(const CourseScene& scene, double time) const
{
    return Loaded() && (time < startScreen || scene.GetCourse().Over());
}
