#include "MenuView.h"
#include "MenuPointer.h"

#include "Records.h"
#include "Renderer.h"

#include <cmath>
#include <cstring>
#include <memory>

using namespace DirectX;

namespace
{
XMFLOAT4 Col(float r, float g, float b, float a = 1.0f) { return XMFLOAT4(r, g, b, a); }
XMFLOAT4 A(XMFLOAT4 c, float a) { return XMFLOAT4(c.x, c.y, c.z, c.w * a); }
XMFLOAT4 Mix(XMFLOAT4 a, XMFLOAT4 b, float t)
{
    return XMFLOAT4(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.z + (b.z - a.z) * t, a.w + (b.w - a.w) * t);
}

// Palette: night-blue ink, a hot orange accent (amber at its end), warm white text.
const XMFLOAT4 kInk = Col(0.043f, 0.059f, 0.102f);
const XMFLOAT4 kInk2 = Col(0.075f, 0.098f, 0.153f);
const XMFLOAT4 kAccent = Col(1.0f, 0.353f, 0.122f);
const XMFLOAT4 kAccent2 = Col(1.0f, 0.698f, 0.22f);
const XMFLOAT4 kText = Col(0.957f, 0.945f, 0.918f);
const XMFLOAT4 kDim = Col(0.66f, 0.70f, 0.77f);
const XMFLOAT4 kFaint = Col(0.42f, 0.46f, 0.54f);
const XMFLOAT4 kGood = Col(0.45f, 0.86f, 0.55f);

float Ease(float t)
{
    t = std::clamp(t, 0.0f, 1.0f);
    const float u = 1.0f - t;
    return 1.0f - u * u * u;
}

// ---- Glyph sets from GDI ----------------------------------------------------------------------

struct BuiltSet
{
    std::vector<uint8_t> rgba;
    UINT w = 0, h = 0;
    struct Cell
    {
        int x, y, cw, ch;
        float advance;
    };
    std::vector<Cell> cells;
    MenuView::GlyphSet metrics;
};

// Modern menu text uses one atlas lookup, even for a small label several times
// smaller than the source glyph. Alpha keeps the full-resolution mask for
// shadows. RGB hold 3x3, 5x5 and 7x7 box averages at the same texel centres.
constexpr float kMenuCoverage = 2000.0f; // plus filter radius, see Overlay.hlsl PSHud

void BuildCoverage(BuiltSet& out, const uint8_t* src)
{
    const size_t w = out.w, h = out.h, stride = w + 1;
    out.rgba.assign(w * h * 4, 0);
    // A summed-area table makes all three averages cheap to compute at startup.
    std::vector<uint32_t> sum(stride * (h + 1), 0);
    for (size_t y = 0; y < h; ++y)
    {
        uint32_t row = 0;
        for (size_t x = 0; x < w; ++x)
        {
            const size_t i = (y * w + x) * 4;
            const uint8_t cov = std::max(src[i], std::max(src[i + 1], src[i + 2]));
            out.rgba[i + 3] = cov;
            row += cov;
            sum[(y + 1) * stride + x + 1] = sum[y * stride + x + 1] + row;
        }
    }
    // The padding around each glyph is wider than the largest filter.
    for (size_t radius = 1; radius <= 3; ++radius)
    {
        const size_t side = 2 * radius + 1;
        const uint32_t count = uint32_t(side * side);
        for (size_t y = 0; y + side <= h; ++y)
        {
            const uint32_t* top = &sum[y * stride];
            const uint32_t* bottom = top + side * stride;
            uint8_t* dst = &out.rgba[((y + radius) * w + radius) * 4 + radius - 1];
            for (size_t x = 0; x + side <= w; ++x)
            {
                const uint32_t total = (bottom[x + side] - bottom[x]) - (top[x + side] - top[x]);
                dst[x * 4] = uint8_t((total + count / 2) / count);
            }
        }
    }
}

bool BuildSet(std::initializer_list<const wchar_t*> faces, int weight, int pixelHeight, BuiltSet& out,
              bool withPaths = false)
{
    HDC dc = CreateCompatibleDC(nullptr);
    if (!dc) return false;
    HFONT font = nullptr;
    wchar_t used[LF_FACESIZE] = {};
    for (const wchar_t* face : faces)
    {
        HFONT f = CreateFontW(-pixelHeight, 0, 0, 0, weight, FALSE, FALSE, FALSE, DEFAULT_CHARSET, OUT_TT_PRECIS,
                              CLIP_DEFAULT_PRECIS, ANTIALIASED_QUALITY, DEFAULT_PITCH, face);
        if (!f) continue;
        HGDIOBJ old = SelectObject(dc, f);
        GetTextFaceW(dc, LF_FACESIZE, used);
        SelectObject(dc, old);
        if (_wcsicmp(used, face) == 0)
        {
            font = f;
            break;
        }
        DeleteObject(f);
    }
    if (!font)
    {
        font = CreateFontW(-pixelHeight, 0, 0, 0, weight, FALSE, FALSE, FALSE, DEFAULT_CHARSET, OUT_TT_PRECIS,
                           CLIP_DEFAULT_PRECIS, ANTIALIASED_QUALITY, DEFAULT_PITCH, L"Arial");
        wcscpy_s(used, L"Arial");
    }
    HGDIOBJ oldFont = SelectObject(dc, font);
    TEXTMETRICW tm = {};
    GetTextMetricsW(dc, &tm);
    float cap = 0.0f;
    const UINT otmSize = GetOutlineTextMetricsW(dc, 0, nullptr);
    if (otmSize > 0)
    {
        std::vector<uint8_t> buf(otmSize);
        OUTLINETEXTMETRICW* otm = reinterpret_cast<OUTLINETEXTMETRICW*>(buf.data());
        if (GetOutlineTextMetricsW(dc, otmSize, otm)) cap = float(otm->otmsCapEmHeight);
    }
    if (cap <= 0.0f || cap > float(tm.tmAscent)) cap = 0.72f * float(tm.tmAscent);
    const int pad = pixelHeight / 6 + 2;
    const int rowH = tm.tmHeight + 2 * pad;
    const int atlasW = 2048;
    int x = 0, y = 0;
    out.cells.clear();
    out.metrics.withPaths = withPaths;
    std::wstring chars;
    for (wchar_t ch = 32; ch < 127; ++ch) chars += ch;
    if (withPaths)
        for (wchar_t ch = 160; ch < 256; ++ch) chars += ch;
    for (wchar_t ch : chars)
    {
        SIZE sz = {};
        GetTextExtentPoint32W(dc, &ch, 1, &sz);
        const int cw = sz.cx + 2 * pad;
        if (x + cw > atlasW)
        {
            x = 0;
            y += rowH + 1;
        }
        out.cells.push_back({x, y, cw, rowH, float(sz.cx)});
        x += cw + 1;
    }
    out.w = atlasW;
    out.h = UINT(y + rowH);

    BITMAPINFO bi = {};
    bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth = int(out.w);
    bi.bmiHeader.biHeight = -int(out.h);
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    bi.bmiHeader.biCompression = BI_RGB;
    void* bits = nullptr;
    HBITMAP bmp = CreateDIBSection(dc, &bi, DIB_RGB_COLORS, &bits, nullptr, 0);
    bool ok = bmp != nullptr;
    if (ok)
    {
        HGDIOBJ oldBmp = SelectObject(dc, bmp);
        std::memset(bits, 0, size_t(out.w) * out.h * 4);
        SetBkMode(dc, TRANSPARENT);
        SetTextColor(dc, RGB(255, 255, 255));
        for (size_t i = 0; i < chars.size(); ++i)
        {
            const BuiltSet::Cell& cell = out.cells[i];
            if (chars[i] != ' ') TextOutW(dc, cell.x + pad, cell.y + pad, &chars[i], 1);
        }
        GdiFlush();
        BuildCoverage(out, static_cast<const uint8_t*>(bits));
        SelectObject(dc, oldBmp);
        DeleteObject(bmp);
    }
    out.metrics.lineHeight = float(tm.tmHeight);
    // Leave one texel outside each quad so bilinear samples cannot reach
    // unrelated RGB data at the boundary with the HUD's atlas.
    for (BuiltSet::Cell& cell : out.cells)
    {
        ++cell.x;
        ++cell.y;
        cell.cw -= 2;
        cell.ch -= 2;
    }
    out.metrics.pad = float(pad - 1);
    out.metrics.ascent = float(tm.tmAscent);
    out.metrics.cap = cap;
    out.metrics.face = WideToUtf8(used);
    SelectObject(dc, oldFont);
    DeleteObject(font);
    DeleteDC(dc);
    return ok;
}

std::string Upper(std::string s)
{
    for (char& c : s) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return s;
}
} // namespace

bool MenuView::Init(FontAtlas& font, bool withPaths)
{
    if (font.rgba.empty()) return false;
    BuiltSet disp, body;
    if (!BuildSet({L"Bahnschrift Bold Condensed", L"Bahnschrift SemiBold Condensed", L"Bahnschrift Condensed",
                   L"Bahnschrift", L"Segoe UI Black", L"Arial Black"},
                  FW_BOLD, 112, disp) ||
        !BuildSet({L"Bahnschrift SemiBold", L"Bahnschrift", L"Segoe UI Semibold", L"Segoe UI", L"Arial"}, FW_SEMIBOLD, 52,
                  body, withPaths))
        return false;
    const UINT W = std::max(font.width, std::max(disp.w, body.w));
    const UINT H = font.height + disp.h + body.h;
    if (H > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION) return false;
    std::vector<uint8_t> merged(size_t(W) * H * 4, 0);
    for (UINT y = 0; y < font.height; ++y)
        std::memcpy(&merged[size_t(y) * W * 4], &font.rgba[size_t(y) * font.width * 4], size_t(font.width) * 4);
    for (UINT y = 0; y < disp.h; ++y)
        std::memcpy(&merged[(size_t(font.height) + y) * W * 4], &disp.rgba[size_t(y) * disp.w * 4], size_t(disp.w) * 4);
    for (UINT y = 0; y < body.h; ++y)
        std::memcpy(&merged[(size_t(font.height) + disp.h + y) * W * 4], &body.rgba[size_t(y) * body.w * 4], size_t(body.w) * 4);
    const float ku = float(font.width) / float(W), kv = float(font.height) / float(H);
    for (FontAtlas::Glyph& g : font.glyphs)
    {
        g.u0 *= ku;
        g.u1 *= ku;
        g.v0 *= kv;
        g.v1 *= kv;
    }
    for (FontAtlas::Glyph& g : font.extra)
    {
        g.u0 *= ku;
        g.u1 *= ku;
        g.v0 *= kv;
        g.v1 *= kv;
    }
    auto append = [&](const BuiltSet& set, UINT top, GlyphSet& m) {
        m = set.metrics;
        m.base = font.extra.size();
        for (const BuiltSet::Cell& c : set.cells)
        {
            FontAtlas::Glyph g;
            g.u0 = float(c.x) / float(W);
            g.u1 = float(c.x + c.cw) / float(W);
            g.v0 = float(top + UINT(c.y)) / float(H);
            g.v1 = float(top + UINT(c.y + c.ch)) / float(H);
            g.w = float(c.cw);
            g.h = float(c.ch);
            g.advance = c.advance;
            font.extra.push_back(g);
        }
    };
    append(disp, font.height, display_);
    append(body, font.height + disp.h, body_);
    font.rgba.swap(merged);
    font.width = W;
    font.height = H;
    ready_ = true;
    LogInfo("Menu fonts: %s (%.0f px), %s (%.0f px); overlay texture %ux%u", display_.face.c_str(), display_.lineHeight,
            body_.face.c_str(), body_.lineHeight, W, H);
    return true;
}

// ---- Painter ------------------------------------------------------------------------------------

struct MenuPainter
{
    OverlayFrame& out;
    const FontAtlas& font;
    const MenuView& view;
    float s = 1.0f; // layout scale (1 = 1080 lines)
    XMFLOAT2 solid;

    MenuPainter(OverlayFrame& o, const FontAtlas& f, const MenuView& v) : out(o), font(f), view(v)
    {
        const FontAtlas::Glyph& g = font.Get(char(127));
        solid = XMFLOAT2((g.u0 + g.u1) * 0.5f, (g.v0 + g.v1) * 0.5f);
    }

    void Tri(XMFLOAT2 a, XMFLOAT2 b, XMFLOAT2 c, XMFLOAT4 ca, XMFLOAT4 cb, XMFLOAT4 cc)
    {
        out.hud.push_back({{a.x, a.y, 0}, solid, ca});
        out.hud.push_back({{b.x, b.y, 0}, solid, cb});
        out.hud.push_back({{c.x, c.y, 0}, solid, cc});
    }
    // Corners top-left, top-right, bottom-right, bottom-left.
    void Quad(XMFLOAT2 p0, XMFLOAT2 p1, XMFLOAT2 p2, XMFLOAT2 p3, XMFLOAT4 c0, XMFLOAT4 c1, XMFLOAT4 c2, XMFLOAT4 c3)
    {
        Tri(p0, p1, p3, c0, c1, c3);
        Tri(p1, p2, p3, c1, c2, c3);
    }
    void Rect(float x0, float y0, float x1, float y1, XMFLOAT4 c) { Quad({x0, y0}, {x1, y0}, {x1, y1}, {x0, y1}, c, c, c, c); }
    void HGrad(float x0, float y0, float x1, float y1, XMFLOAT4 l, XMFLOAT4 r)
    {
        Quad({x0, y0}, {x1, y0}, {x1, y1}, {x0, y1}, l, r, r, l);
    }
    void VGrad(float x0, float y0, float x1, float y1, XMFLOAT4 t, XMFLOAT4 b)
    {
        Quad({x0, y0}, {x1, y0}, {x1, y1}, {x0, y1}, t, t, b, b);
    }
    // Parallelogram leaning right by `skew` (top edge shifted), horizontal gradient, with a
    // one-pixel feather on the slanted sides (the overlay has no multisampling).
    void Para(float x0, float y0, float x1, float y1, float skew, XMFLOAT4 l, XMFLOAT4 r)
    {
        Quad({x0 + skew, y0}, {x1 + skew, y0}, {x1, y1}, {x0, y1}, l, r, r, l);
        const float f = 1.2f;
        Quad({x1 + skew, y0}, {x1 + skew + f, y0}, {x1 + f, y1}, {x1, y1}, r, A(r, 0), A(r, 0), r);
        Quad({x0 + skew - f, y0}, {x0 + skew, y0}, {x0, y1}, {x0 - f, y1}, A(l, 0), l, l, A(l, 0));
    }
    void Frame(float x0, float y0, float x1, float y1, float w, XMFLOAT4 c)
    {
        Rect(x0, y0, x1, y0 + w, c);
        Rect(x0, y1 - w, x1, y1, c);
        Rect(x0, y0 + w, x0 + w, y1 - w, c);
        Rect(x1 - w, y0 + w, x1, y1 - w, c);
    }
    void Line(XMFLOAT2 a, XMFLOAT2 b, float w, XMFLOAT4 c)
    {
        const float dx = b.x - a.x, dy = b.y - a.y;
        const float n = std::sqrt(dx * dx + dy * dy);
        if (n < 1e-3f) return;
        const float ox = -dy / n * w * 0.5f, oy = dx / n * w * 0.5f;
        const float ex = dx / n * w * 0.3f, ey = dy / n * w * 0.3f;
        Quad({a.x - ex + ox, a.y - ey + oy}, {b.x + ex + ox, b.y + ey + oy}, {b.x + ex - ox, b.y + ey - oy},
             {a.x - ex - ox, a.y - ey - oy}, c, c, c, c);
    }
    void Disc(XMFLOAT2 c, float r, XMFLOAT4 col, int seg = 24)
    {
        for (int k = 0; k < seg; ++k)
        {
            const float a0 = 6.2831853f * k / seg, a1 = 6.2831853f * (k + 1) / seg;
            Tri(c, {c.x + r * std::cos(a0), c.y + r * std::sin(a0)}, {c.x + r * std::cos(a1), c.y + r * std::sin(a1)}, col, col,
                col);
        }
        // Feathered rim.
        for (int k = 0; k < seg; ++k)
        {
            const float a0 = 6.2831853f * k / seg, a1 = 6.2831853f * (k + 1) / seg;
            const float r1 = r + 1.2f;
            Quad({c.x + r * std::cos(a0), c.y + r * std::sin(a0)}, {c.x + r1 * std::cos(a0), c.y + r1 * std::sin(a0)},
                 {c.x + r1 * std::cos(a1), c.y + r1 * std::sin(a1)}, {c.x + r * std::cos(a1), c.y + r * std::sin(a1)}, col,
                 A(col, 0), A(col, 0), col);
        }
    }

    const FontAtlas::Glyph& G(const MenuView::GlyphSet& set, char c) const
    {
        int k = static_cast<unsigned char>(c);
        if (set.withPaths && k >= 160) return font.extra[set.base + 95 + size_t(k - 160)];
        if (k < 32 || k > 126) k = '?';
        return font.extra[set.base + size_t(k - 32)];
    }
    float Width(const MenuView::GlyphSet& set, const std::string& t, float size, float tracking = 0.0f) const
    {
        const float scale = size / std::max(1.0f, set.lineHeight);
        float w = 0.0f;
        for (char c : t) w += G(set, c).advance * scale + tracking * size;
        return t.empty() ? 0.0f : w - tracking * size;
    }
    // Text with its line box's top at y (size = line height in pixels). align 0 left, 0.5 centre,
    // 1 right; tracking: extra spacing in units of size; skew: italic lean (x per unit of height).
    void Text(const MenuView::GlyphSet& set, const std::string& t, float x, float y, float size, XMFLOAT4 color,
              float align = 0.0f, float tracking = 0.0f, float shadow = 0.55f, float skew = 0.0f)
    {
        const float scale = size / std::max(1.0f, set.lineHeight);
        const float pad = set.pad * scale;
        x -= Width(set, t, size, tracking) * align;
        const float baseline = y + set.ascent * scale;
        for (int pass = shadow > 0.0f ? 0 : 1; pass < 2; ++pass)
        {
            const float off = pass == 0 ? std::max(1.0f, size * 0.045f) : 0.0f;
            const XMFLOAT4 c = pass == 0 ? Col(0, 0, 0, shadow * color.w) : color;
            // A screen pixel covers 1/scale source texels along each axis.
            const float radius = std::clamp((1.0f / scale - 1.0f) * 0.5f, 0.0f, 3.0f);
            const float fx = pass == 0 ? -std::max(2.0f, set.lineHeight * 0.05f) : kMenuCoverage + radius;
            float cx = x;
            for (char ch : t)
            {
                const FontAtlas::Glyph& g = G(set, ch);
                if (ch != ' ')
                {
                    const float x0 = cx - pad + off, y0 = y - pad + off;
                    const float x1 = x0 + g.w * scale, y1 = y0 + g.h * scale;
                    const float k0 = (baseline - y0) * skew, k1 = (baseline - y1) * skew;
                    out.hud.push_back({{x0 + k0, y0, fx}, {g.u0, g.v0}, c});
                    out.hud.push_back({{x1 + k0, y0, fx}, {g.u1, g.v0}, c});
                    out.hud.push_back({{x0 + k1, y1, fx}, {g.u0, g.v1}, c});
                    out.hud.push_back({{x1 + k0, y0, fx}, {g.u1, g.v0}, c});
                    out.hud.push_back({{x1 + k1, y1, fx}, {g.u1, g.v1}, c});
                    out.hud.push_back({{x0 + k1, y1, fx}, {g.u0, g.v1}, c});
                }
                cx += g.advance * scale + tracking * size;
            }
        }
    }
    // Text whose capitals are centred on yc.
    void TextC(const MenuView::GlyphSet& set, const std::string& t, float x, float yc, float size, XMFLOAT4 color,
               float align = 0.0f, float tracking = 0.0f, float shadow = 0.55f, float skew = 0.0f)
    {
        const float scale = size / std::max(1.0f, set.lineHeight);
        Text(set, t, x, yc - (set.ascent - set.cap * 0.5f) * scale, size, color, align, tracking, shadow, skew);
    }
    // Fits text into maxW by shrinking it (down to 70 %), then cutting it with "...".
    std::string Fit(const MenuView::GlyphSet& set, std::string t, float& size, float maxW, float tracking = 0.0f) const
    {
        const float w = Width(set, t, size, tracking);
        if (w <= maxW) return t;
        size = std::max(size * 0.7f, size * maxW / std::max(1.0f, w));
        while (t.size() > 3 && Width(set, t + "...", size, tracking) > maxW) t.pop_back();
        return Width(set, t, size, tracking) > maxW ? t + "..." : t;
    }
};

// ---- Layout -------------------------------------------------------------------------------------

namespace
{
struct Layout
{
    float s, W, H;
    float L, colW, rowsTop, footerTop;
    float panelX0, panelX1;
};

Layout MakeLayout(UINT width, UINT height)
{
    Layout l;
    l.W = float(width);
    l.H = float(height);
    l.s = std::min(l.H / 1080.0f, l.W / 1600.0f);
    // Wider than 16:9: the menu column moves in a little from the left edge.
    const float extra = std::max(0.0f, l.W - l.H * 16.0f / 9.0f);
    l.L = 110.0f * l.s + extra * 0.08f;
    l.colW = 660.0f * l.s;
    l.rowsTop = 262.0f * l.s;
    l.footerTop = l.H - 64.0f * l.s;
    l.panelX1 = l.W - l.L;
    l.panelX0 = l.panelX1 - 600.0f * l.s;
    return l;
}

float RowHeight(const MenuRow& r, float s, bool big)
{
    if (r.kind == MenuRow::Kind::Header) return 46.0f * s;
    if (r.kind == MenuRow::Kind::Info) return 44.0f * s;
    return (big ? 66.0f : 58.0f) * s;
}
} // namespace

void MenuView::Build(OverlayFrame& out, const FontAtlas& font, const Frontend& fe, UINT width, UINT height,
                     bool staticBackdrop, RenderFallback fallback) const
{
    boxes_.clear();
    if (!ready_ || !fe.Active() || font.extra.size() < body_.base + 95) return;
    MenuPainter p(out, font, *this);
    const ScreenId sc = fe.Screen();
    Layout l = MakeLayout(width, height);
    if (sc == ScreenId::Results || sc == ScreenId::Pause) l.colW = 470.0f * l.s; // short actions: room for the table
    const float s = l.s;
    p.s = s;
    const float age = float(fe.Age());
    const float in = Ease(age / 0.35f);

    if (sc == ScreenId::CockpitSetup)
    {
        // A low strip keeps the road and mirrors unobscured. Each fitted
        // mirror occupies one column, with pan and tilt directly adjacent.
        out.hud.clear();
        const auto rows = fe.Rows();
        const int axes = int(rows.size()) - 3;
        const float cx = l.W * 0.5f, top = l.H - 230 * s;
        const float cell = 380 * s, left = cx - cell * float(axes / 2) * 0.5f;
        p.VGrad(0, top - 48 * s, l.W, top, A(kInk, 0), A(kInk, 0.90f));
        p.Rect(0, top, l.W, l.H, A(kInk, 0.90f));
        p.TextC(body_, "PAUSED     /     UP AND DOWN  SELECT      LEFT AND RIGHT  ADJUST      ENTER  CONFIRM      ESC  CANCEL",
                cx, top + 20 * s, 23 * s, kDim, 0.5f, 0.05f);
        for (int i = 0; i < int(rows.size()); ++i)
        {
            const auto& row = rows[size_t(i)];
            const bool active = i == fe.Focus(), axis = i < axes;
            const float x = axis ? left + cell * (0.5f + float(i / 2)) : cx + cell * float(i - axes - 1);
            const float y = top + (axis ? 66 + 55 * (i % 2) : 187) * s;
            const float w = cell * 0.48f, h = 24 * s;
            p.Rect(x - w, y - h, x + w, y + h, active ? kAccent2 : A(kText, 0.085f));
            const auto color = active ? kInk : kText;
            if (axis)
            {
                const float a = x - w + 23 * s, b = x + w - 23 * s;
                p.TextC(display_, "<", a, y, 34 * s, color, 0.5f);
                p.TextC(display_, ">", b, y, 34 * s, color, 0.5f);
                p.TextC(body_, row.label, x, y - 10 * s, 18 * s, color, 0.5f, 0.05f);
                p.TextC(display_, row.value, x, y + 10 * s, 26 * s, color, 0.5f);
                boxes_.push_back({x - w, y - h, x + w, y + h, i, a, b});
            }
            else
            {
                p.TextC(display_, row.label, x, y, 30 * s, color, 0.5f, 0.03f);
                boxes_.push_back({x - w, y - h, x + w, y + h, i, 0, 0});
            }
        }
        return;
    }

    // Backgrounds: the static backdrop, or shades over the 3D scene for legibility.
    if (staticBackdrop && !fe.InRace())
    {
        p.VGrad(0, 0, l.W, l.H, kInk2, kInk);
        for (int k = 0; k < 7; ++k) // large diagonal speed stripes
        {
            const float x = l.W * (0.42f + 0.085f * k);
            const float w = (18.0f + 10.0f * float(k % 3)) * s;
            p.Para(x, 0, x + w, l.H, l.H * 0.35f, A(kAccent, 0.035f + 0.01f * float(k % 2)), A(kAccent2, 0.02f));
        }
    }
    if (sc == ScreenId::Loading)
    {
        p.Rect(0, 0, l.W, l.H, A(kInk, staticBackdrop ? 1.0f : 0.86f));
        const float cx = l.W * 0.5f, cy = l.H * 0.46f;
        p.TextC(display_, "LOADING", cx, cy - 40 * s, 96 * s, kText, 0.5f, 0.04f, 0.6f, 0.18f);
        float size = 30 * s;
        const std::string what = p.Fit(body_, fe.LoadingText(), size, l.W * 0.8f, 0.04f);
        p.TextC(body_, what, cx, cy + 48 * s, size, kDim, 0.5f, 0.04f);
        const float bw = 520 * s, bx = cx - bw * 0.5f, by = cy + 96 * s;
        p.Rect(bx, by, bx + bw, by + 6 * s, A(kText, 0.12f));
        // The window thread fills the bar as the next session loads.
        return;
    }
    if (fe.InRace()) p.Rect(0, 0, l.W, l.H, A(kInk, sc == ScreenId::Results ? 0.62f : 0.5f));
    // Left rail shade, top shade, footer bar.
    const float railEnd = l.L + l.colW + 300.0f * s;
    p.HGrad(0, 0, railEnd, l.H, A(kInk, 0.84f), A(kInk, 0.0f));
    p.VGrad(0, 0, l.W, 230 * s, A(kInk, 0.55f), A(kInk, 0.0f));
    p.VGrad(0, l.footerTop - 40 * s, l.W, l.footerTop, A(kInk, 0.0f), A(kInk, 0.7f));
    p.Rect(0, l.footerTop, l.W, l.H, A(kInk, 0.86f));
    p.Rect(0, l.footerTop, l.W, l.footerTop + 2 * s, A(kAccent, 0.85f));

    const float slide = (1.0f - in) * -40.0f * s;

    // Header.
    const bool title = sc == ScreenId::Title;
    if (title)
    {
        // Title treatment shared with the arcade menu.
        const float x = l.L + slide;
        p.Text(body_, "THE", x + 6 * s, 74 * s, 34 * s, A(kAccent2, in), 0.0f, 0.42f);
        const float big = 150 * s;
        p.Text(display_, "SCREAMER", x, 92 * s, big, A(kText, in), 0.0f, 0.01f, 0.6f, 0.2f);
        const float w = p.Width(display_, "SCREAMER", big, 0.01f);
        const float tx = x + w + 26 * s, ty = 118 * s;
        p.Text(body_, "EXPERIENCE", tx, ty + 8 * s, 40 * s, A(kAccent2, in), 0.0f, 0.12f);
        p.Para(x, 238 * s, x + w * 0.62f, 244 * s, 3 * s, kAccent, A(kAccent2, 0.0f));
    }
    else
    {
        std::string sub = fe.Breadcrumb();
        if (sub.empty()) sub = fe.Subtitle();
        float subSize = 24 * s;
        sub = p.Fit(body_, Upper(sub), subSize, l.colW + 200 * s, 0.12f);
        p.Text(body_, sub, l.L + slide, 88 * s, subSize, A(kAccent2, in), 0.0f, 0.12f);
        float tSize = 86 * s;
        const std::string t = p.Fit(display_, fe.Title(), tSize, l.W - 2 * l.L, 0.01f);
        p.Text(display_, t, l.L + slide - 4 * s, 116 * s, tSize, A(kText, in), 0.0f, 0.01f, 0.6f, 0.12f);
        p.Para(l.L + slide, 214 * s, l.L + slide + 96 * s, 220 * s, 3 * s, kAccent, kAccent2);
    }

    // Rows (scrolled so that the focus stays in view).
    const std::vector<MenuRow> rows = fe.Rows();
    const int focus = fe.Focus();
    const float top = title ? 300 * s : sc == ScreenId::FirstRun ? (fe.SetupOptions() ? 574 : 606) * s : l.rowsTop;
    const float avail = l.footerTop - 24 * s - top;
    std::vector<float> ry(rows.size() + 1, 0.0f);
    for (size_t i = 0; i < rows.size(); ++i) ry[i + 1] = ry[i] + RowHeight(rows[i], s, title);
    float scroll = 0.0f;
    if (ry.back() > avail && focus >= 0 && size_t(focus) < rows.size())
        scroll = std::clamp(ry[size_t(focus)] - avail * 0.5f + RowHeight(rows[size_t(focus)], s, title) * 0.5f, 0.0f,
                            ry.back() - avail);
    const float labelSize = (title ? 46.0f : 40.0f) * s;
    for (size_t i = 0; i < rows.size(); ++i)
    {
        const MenuRow& r = rows[i];
        const float y0 = top + ry[i] - scroll, h = RowHeight(r, s, title), y1 = y0 + h, yc = (y0 + y1) * 0.5f;
        if (y0 < top - 1.0f || y1 > top + avail + 1.0f) continue;
        const float delay = std::clamp(age * 3.0f - float(i) * 0.12f, 0.0f, 1.0f);
        const float e = Ease(delay);
        const float x = l.L + (1.0f - e) * -50.0f * s;
        const float alpha = e;
        const bool sel = int(i) == focus && r.Selectable();
        const float right = l.L + l.colW;
        if (r.kind == MenuRow::Kind::Header)
        {
            p.TextC(body_, Upper(r.label), x, yc + 4 * s, 22 * s, A(kAccent2, alpha), 0.0f, 0.14f);
            p.Rect(x + p.Width(body_, Upper(r.label), 22 * s, 0.14f) + 14 * s, yc + 3 * s, right, yc + 4 * s, A(kAccent2, 0.35f * alpha));
            continue;
        }
        if (r.kind == MenuRow::Kind::Info)
        {
            p.TextC(body_, r.label, x + 18 * s, yc, 22 * s, A(kFaint, alpha), 0.0f, 0.1f);
            float vs = 22 * s;
            const std::string v = p.Fit(body_, r.value, vs, l.colW * 0.62f, 0.06f);
            p.TextC(body_, v, right - 10 * s, yc, vs, A(kDim, alpha), 1.0f, 0.06f);
            continue;
        }
        if (sel)
        {
            // Selection bar from the screen edge, leaning, accent to amber, with speed stripes
            // and a slow sheen.
            const float bx1 = right + 12 * s;
            const float sk = 14 * s;
            p.Para(-20 * s, y0 + 5 * s, bx1, y1 - 5 * s, sk, A(kAccent, alpha), A(kAccent2, alpha));
            for (int k = 0; k < 3; ++k)
            {
                const float sx = bx1 + (14.0f + 13.0f * k) * s;
                p.Para(sx, y0 + 5 * s, sx + (6.0f - k) * s, y1 - 5 * s, sk, A(kAccent2, alpha * (0.8f - 0.25f * k)),
                       A(kAccent2, alpha * (0.8f - 0.25f * k)));
            }
            const float ph = std::fmod(age * 0.45f, 1.0f);
            const float hx = -20 * s + (bx1 + 40 * s) * ph;
            p.Para(hx, y0 + 5 * s, hx + 60 * s, y1 - 5 * s, sk, A(kText, 0.0f), A(kText, 0.16f * alpha));
        }
        const XMFLOAT4 tc = !r.enabled ? A(kFaint, 0.8f * alpha) : sel ? A(kInk, alpha) : A(kText, 0.92f * alpha);
        Box box = {l.L - 20 * s, y0, right + 40 * s, y1, int(i), 0.0f, 0.0f};
        if (r.kind == MenuRow::Kind::Button)
        {
            float ls = labelSize;
            const std::string lab = p.Fit(display_, r.label, ls, l.colW - 150 * s, 0.02f);
            p.TextC(display_, lab, x + 18 * s, yc, ls, tc, 0.0f, 0.02f, sel ? 0.0f : 0.5f, 0.12f);
            if (!r.value.empty())
                p.TextC(body_, r.value, right - 10 * s, yc + 2 * s, 24 * s, sel ? A(kInk, 0.8f * alpha) : A(kDim, alpha), 1.0f, 0.12f,
                        sel ? 0.0f : 0.5f);
        }
        else // Choice, Text, Binding
        {
            p.TextC(body_, Upper(r.label), x + 18 * s, yc, 23 * s, sel ? A(kInk, 0.85f * alpha) : A(kDim, alpha), 0.0f, 0.14f,
                    sel ? 0.0f : 0.5f);
            const float valueRight = right - (r.kind == MenuRow::Kind::Choice ? 36 * s : 10 * s);
            float vs = 34 * s;
            std::string v = r.kind == MenuRow::Kind::Text && sel && std::fmod(age, 1.0f) < 0.55f ? r.value + "_" : r.value;
            v = p.Fit(display_, Upper(v), vs, l.colW * 0.56f, 0.02f);
            const float vw = p.Width(display_, v, vs, 0.02f);
            p.TextC(display_, v, valueRight, yc, vs, r.enabled ? tc : A(kFaint, alpha), 1.0f, 0.02f, sel ? 0.0f : 0.5f, 0.12f);
            if (r.kind == MenuRow::Kind::Choice && r.count > 1 && r.enabled)
            {
                const XMFLOAT4 cc = sel ? A(kInk, alpha) : A(kAccent, 0.85f * alpha);
                const float lx = valueRight - vw - 26 * s, rx = right - 14 * s;
                const float hh = 9 * s;
                p.Tri({lx, yc}, {lx + 11 * s, yc - hh}, {lx + 11 * s, yc + hh}, cc, cc, cc);
                p.Tri({rx, yc}, {rx - 11 * s, yc + hh}, {rx - 11 * s, yc - hh}, cc, cc, cc);
                box.chevL = lx + 6 * s;
                box.chevR = rx - 6 * s;
            }
        }
        boxes_.push_back(box);
    }
    if (scroll > 0.5f) // more rows above / below
    {
        const float cx = l.L + l.colW * 0.5f;
        p.Tri({cx, top - 18 * s}, {cx + 12 * s, top - 6 * s}, {cx - 12 * s, top - 6 * s}, A(kAccent, 0.9f), A(kAccent, 0.9f), A(kAccent, 0.9f));
    }
    if (ry.back() - scroll > avail + 0.5f)
    {
        const float cx = l.L + l.colW * 0.5f, by = top + avail + 4 * s;
        p.Tri({cx, by + 12 * s}, {cx - 12 * s, by}, {cx + 12 * s, by}, A(kAccent, 0.9f), A(kAccent, 0.9f), A(kAccent, 0.9f));
    }

    // ---- Side panels ----
    const float py0 = l.rowsTop;
    auto card = [&](float x0, float y0, float x1, float y1) {
        p.Rect(x0, y0, x1, y1, A(kInk, 0.8f * in));
        p.Rect(x0, y0, x0 + 4 * s, y1, A(kAccent, in));
        p.HGrad(x0 + 4 * s, y0, x1, y0 + 2 * s, A(kAccent, 0.5f * in), A(kAccent, 0.0f));
    };
    auto stat = [&](float x, float y, const std::string& k, const std::string& v, float w) {
        p.Text(body_, k, x, y, 19 * s, A(kFaint, in), 0.0f, 0.14f);
        float vs = 30 * s;
        const std::string vv = p.Fit(display_, v, vs, w, 0.02f);
        p.Text(display_, vv, x, y + 22 * s, vs, A(kText, in), 0.0f, 0.02f);
    };
    auto trackMap = [&](const ContentTrack& t, float x0, float y0, float size) {
        if (t.outline.size() < 3) return;
        std::vector<XMFLOAT2> pts;
        for (const XMFLOAT2& q : t.outline) pts.push_back({x0 + q.x * size, y0 + q.y * size});
        for (size_t i = 0; i < pts.size(); ++i) p.Line(pts[i], pts[(i + 1) % pts.size()], 9 * s, A(kInk, 0.7f * in));
        for (size_t i = 0; i < pts.size(); ++i) p.Line(pts[i], pts[(i + 1) % pts.size()], 4 * s, A(kText, 0.92f * in));
        p.Disc(pts[0], 8 * s, A(kAccent, in));
        p.Disc(pts[0], 3.5f * s, A(kText, in));
    };
    // The title and graphics page share the same device status, including in fullscreen.
    auto fallbackCard = [&](float topY) {
        if (!fallback.lighting && !fallback.upscaling) return;
        const float x0 = l.panelX0, x1 = l.panelX1, pad = 30 * s;
        const int count = int(fallback.lighting != nullptr) + int(fallback.upscaling != nullptr);
        card(x0, topY, x1, topY + (76.0f + count * 30.0f) * s);
        p.Text(body_, "RENDERING STATUS", x0 + pad, topY + 18 * s, 20 * s, A(kAccent2, in), 0.0f, 0.14f);
        float y = topY + 54 * s;
        for (const char* notice : {fallback.lighting, fallback.upscaling})
        {
            if (!notice) continue;
            float fs = 23 * s;
            const auto text = p.Fit(body_, notice, fs, x1 - x0 - 2 * pad);
            p.Text(body_, text, x0 + pad, y, fs, A(kText, in));
            y += 30 * s;
        }
    };
    const ContentIndex* ix = fe.Index();
    auto trackCard = [&](const ContentTrack& t, bool withCar) {
        const float x0 = l.panelX0, x1 = l.panelX1, pad = 30 * s;
        const float y1 = std::min(l.footerTop - 30 * s, py0 + 700 * s);
        card(x0, py0, x1, y1);
        float yy = py0 + 24 * s;
        const std::string game = t.game == "s1" ? "SCREAMER (1995)" : t.game == "s2" ? "SCREAMER 2 (1996)" : "SCREAMER RALLY (1997)";
        p.Text(body_, game, x0 + pad, yy, 20 * s, A(kAccent2, in), 0.0f, 0.14f);
        yy += 28 * s;
        float ts = 54 * s;
        const std::string tt = p.Fit(display_, t.title, ts, x1 - x0 - 2 * pad, 0.01f);
        p.Text(display_, tt, x0 + pad, yy, ts, A(kText, in), 0.0f, 0.01f, 0.5f, 0.12f);
        yy += 58 * s;
        float ss = 21 * s;
        const std::string st = p.Fit(body_, Upper(t.subtitle), ss, x1 - x0 - 2 * pad, 0.06f);
        p.Text(body_, st, x0 + pad, yy, ss, A(kDim, in), 0.0f, 0.06f);
        yy += 40 * s;
        const float mapSize = std::min(x1 - x0 - 2 * pad, y1 - yy - 190 * s);
        if (mapSize > 80 * s)
        {
            trackMap(t, x0 + (x1 - x0 - mapSize) * 0.5f, yy, mapSize);
            yy += mapSize + 18 * s;
        }
        const float cw = (x1 - x0 - 2 * pad) / 3.0f;
        char len[32];
        std::snprintf(len, sizeof(len), "%.2f KM", t.lengthM / 1000.0f);
        stat(x0 + pad, yy, "LENGTH", len, cw - 10 * s);
        stat(x0 + pad + cw, yy, "GRID", std::to_string(std::min(t.grid, 10)) + " CARS", cw - 10 * s);
        stat(x0 + pad + 2 * cw, yy, t.surfaces.empty() ? "SKY" : "SURFACE",
             t.surfaces.empty() ? Upper(t.sky) : Upper(t.surfaces[0].first), cw - 10 * s);
        yy += 70 * s;
        if (withCar && yy + 60 * s < y1)
        {
            const ContentCar* car = fe.DraftCar();
            stat(x0 + pad, yy, "CAR", car ? car->title : "-", cw * 1.4f);
            const std::string rec = fe.RecordText();
            stat(x0 + pad + cw * 1.5f, yy, "BEST LAP", rec.empty() ? "-" : rec, cw * 1.4f);
        }
    };

    switch (sc)
    {
    case ScreenId::FirstRun:
    {
        const SetupReport& setup = fe.Setup();
        const float left = l.L, right = l.W - l.L, widthAvailable = right - left;
        const bool ok = setup.check.status == OriginalStatus::Verified && !setup.Busy() &&
                        (setup.phase == SetupReport::Phase::Result || setup.phase == SetupReport::Phase::Saved ||
                         setup.phase == SetupReport::Phase::PythonReady || setup.phase == SetupReport::Phase::UpscalerReady ||
                         setup.phase == SetupReport::Phase::CpuReady);
        const auto color = A(ok ? kGood : kAccent2, in);
        const bool simple = setup.phase == SetupReport::Phase::Result && !fe.SetupOptions() && !setup.Busy();
        const bool ready = simple && setup.CanRequestInstall();
        const std::string heading = ready ? (setup.existing ? "Ready to update" : "Ready to install")
                                    : simple && setup.source.empty() && setup.check.status == OriginalStatus::NotFound
                                        ? "Find your copy of Screamer" : setup.Heading();
        p.Text(display_, heading, left, 256 * s, 52 * s, color);
        if (setup.Downloading() || (setup.check.total && setup.Busy()))
        {
            const auto& c = setup.check;
            const float fraction = setup.Downloading() ? float(setup.downloaded) / float(setup.DownloadBytes())
                                                       : float(c.checked) / float(c.total);
            const std::string count = setup.Downloading() ? std::to_string(int(fraction * 100)) + "% DOWNLOADED"
                : std::to_string(c.checked) + " / " + std::to_string(c.total) + " ARCHIVES";
            p.Text(body_, count, right, 271 * s, 26 * s, A(kText, in), 1.0f, 0.06f);
            p.Rect(left, 320 * s, right, 324 * s, A(kText, 0.12f * in));
            p.Rect(left, 320 * s, left + widthAvailable * fraction, 324 * s, color);
        }
        float size = 32 * s;
        const std::string advice = p.Fit(body_, fe.SetupAdvice(), size, widthAvailable);
        p.Text(body_, advice, left, 340 * s, size, A(kText, in));
        auto folder = [&](const char* label, const std::wstring& name, float y) {
            p.Text(body_, label, left, y * s, 21 * s, A(kDim, in), 0.0f, 0.12f);
            // The overlay uses a fixed atlas. Escape unsupported UTF-16 units so different
            // folders remain distinguishable. The picker and saved paths stay Unicode.
            std::string path;
            for (wchar_t ch : name)
            {
                if ((ch >= 32 && ch < 127) || (ch >= 160 && ch < 256)) path += char(ch);
                else
                {
                    char code[12];
                    sprintf_s(code, "[%04X]", unsigned(ch));
                    path += code;
                }
            }
            // Keep the leaf visible as well as the drive on long paths.
            const float sizePx = 32 * s;
            const float fit = widthAvailable / std::max(1.0f, p.Width(body_, path, sizePx));
            const float fontSize = sizePx * std::clamp(fit, 0.8f, 1.0f);
            if (fit < 0.8f)
            {
                size_t n = std::min<size_t>(128, path.size() / 2);
                while (n && p.Width(body_, path.substr(0, n) + "..." + path.substr(path.size() - n), fontSize) > widthAvailable)
                    --n;
                path = path.substr(0, n) + "..." + path.substr(path.size() - n);
            }
            p.Text(body_, path, left, (y + 27) * s, fontSize, A(kText, in));
        };
        if (!setup.source.empty()) folder("ORIGINAL GAME", setup.source.wstring(), 406);
        if (ready && !setup.cd.cue.empty())
            p.Text(body_, setup.cd.linked ? "CD music linked" : "CD music found", left, 510 * s, 26 * s, A(kGood, in));
        else if (!simple && !setup.Busy())
            folder("INSTALL LOCATION", setup.destination.empty() ? L"Location unavailable" : setup.destination.wstring(), 494);
        break;
    }
    case ScreenId::Title:
    {
        const float x1 = l.W - l.L, yb = l.footerTop - 30 * s;
        // No content counts on the title screen (owner, 2026-12-04).
        fallbackCard(yb - 226 * s);
        if (fe.NeedsSetup())
            p.Text(body_, "NO SCREAMER CONTENT INSTALLED", x1, yb - 52 * s, 20 * s, A(kDim, in), 1.0f, 0.1f);
        p.Text(body_, "UNOFFICIAL FAN PROJECT - NO AFFILIATION OR ENDORSEMENT", x1, yb - 26 * s, 18 * s, A(kFaint, in), 1.0f, 0.1f);
        break;
    }
    case ScreenId::Game:
    case ScreenId::World:
    {
        const float x0 = l.panelX0, x1 = l.panelX1, pad = 30 * s;
        const std::string gid = fe.DraftGame();
        const ContentGame* g = ix ? ix->Game(gid) : nullptr;
        const float y1 = py0 + (sc == ScreenId::Game ? 157.0f : 112.0f + 48.0f * float(ix ? ix->games.size() : 0) + 100.0f) * s;
        card(x0, py0, x1, y1);
        float yy = py0 + 26 * s;
        if (sc == ScreenId::Game && g)
        {
            p.Text(body_, "THE GAME", x0 + pad, yy, 20 * s, A(kAccent2, in), 0.0f, 0.14f);
            yy += 34 * s;
            const float cw = (x1 - x0 - 2 * pad) / 3.0f;
            stat(x0 + pad, yy, "YEAR", std::to_string(g->year), cw);
            stat(x0 + pad + cw, yy, "TRACKS", std::to_string(g->tracks.size()), cw);
            stat(x0 + pad + 2 * cw, yy, "CARS", std::to_string(g->cars.size()), cw);
        }
        else if (ix)
        {
            p.Text(body_, "EVERYTHING TOGETHER", x0 + pad, yy, 20 * s, A(kAccent2, in), 0.0f, 0.14f);
            yy += 40 * s;
            for (const ContentGame& gg : ix->games)
            {
                p.Text(display_, gg.title, x0 + pad, yy, 32 * s, A(kText, in), 0.0f, 0.02f);
                p.Text(body_, std::to_string(gg.tracks.size()) + " TRACKS  /  " + std::to_string(gg.cars.size()) + " CARS",
                       x1 - pad, yy + 6 * s, 20 * s, A(kDim, in), 1.0f, 0.08f);
                yy += 48 * s;
            }
            p.Text(display_, "WORLD ROUTES", x0 + pad, yy, 32 * s, A(kText, in), 0.0f, 0.02f);
            p.Text(body_, std::to_string(ix->routes.size()) + " ROUTES", x1 - pad, yy + 6 * s, 20 * s, A(kDim, in), 1.0f, 0.08f);
            yy += 64 * s;
            float fs = 18 * s;
            const std::string note = p.Fit(body_, "CARS RACE ON THEIR OWN GAME'S TRACKS FOR NOW", fs, x1 - x0 - 2 * pad, 0.06f);
            p.Text(body_, note, x0 + pad, yy, fs, A(kFaint, in), 0.0f, 0.06f);
        }
        break;
    }
    case ScreenId::RaceSetup:
        if (fe.DraftMode() == "destruction")
        {
            const float x0 = l.panelX0, x1 = l.panelX1, pad = 30 * s;
            const float y1 = std::min(l.footerTop - pad, py0 + 640 * s);
            const int venue = fe.VenueIndex();
            const bool circuit = venue >= 3, playoff = !circuit && fe.PlayoffDraft();
            card(x0, py0, x1, y1);
            p.TextC(body_, circuit ? "COMBAT CIRCUIT" : playoff ? "PLAYOFFS" : "FREE FOR ALL",
                    x0 + pad, py0 + 34*s, 20*s, A(kAccent2, in), 0, 0.14f);
            for (const auto& row : rows)
                if (row.key == "time")
                    p.TextC(body_, row.value, x1 - pad, py0 + 34*s, 20*s, A(kDim, in), 1, 0.08f);
            p.TextC(display_, fe.VenueName(), x0 + pad, py0 + 78*s, 48*s, A(kText, in), 0, 0.02f);
            const float cx = (x0 + x1) * 0.5f, cy = py0 + 273*s;
            const auto road = A(kText, in), hot = A(kAccent, in), guide = A(kFaint, in);
            if (!circuit)
            {
                const auto polar = [&](float angle, float r) {
                    return XMFLOAT2{cx + r*s*std::sin(angle), cy + r*s*std::cos(angle)};
                };
                // Stands, container stacks and slope contours distinguish the three radial starts.
                for (int i = 0; i < 96; ++i)
                {
                    const float a = XM_2PI*i/96, b = XM_2PI*(i+1)/96;
                    p.Line(polar(a, 138), polar(b, 138), 4*s, road);
                    if (venue == 0 && i % 12 < 10)
                        p.Line(polar(a, 150), polar(b, 150), 7*s, guide);
                    if (venue == 2)
                        for (float r : {57.f, 81.f, 93.f, 105.f, 124.f})
                            p.Line(polar(a, r), polar(b, r), 2*s, A(kFaint, in*0.52f));
                }
                if (venue == 1)
                    for (int i = 0; i < 4; ++i)
                    {
                        const float a = i*XM_PIDIV2;
                        for (float r : {108.f, 116.f})
                            p.Line(polar(a - 0.14f, r), polar(a + 0.14f, r), 6*s, A(kAccent2, in));
                    }
                p.Disc({cx, cy}, 6*s, hot);
                const int count = playoff ? 2 : fe.DraftDrivers();
                for (int i = 0; i < count; ++i)
                {
                    const float a = XM_2PI*i/count, r = venue == 1 ? 84.f : 116.f;
                    const auto tint = i ? road : hot;
                    p.Disc(polar(a, r), 8*s, tint);
                    for (int side : {-1, 1})
                        p.Line(polar(a, r-37), polar(a + side*0.13f, r-25), 4*s, tint);
                }
            }
            else if (venue == 3)
            {
                // Rotate both three-quarter turns so the crossing reads horizontally.
                for (int side : {-1, 1})
                {
                    const auto arc = [&](int i) {
                        const float a = XM_PI*(0.75f - i/32.f);
                        return XMFLOAT2{cx + side*(136 + 96*std::cos(a))*s, cy + 96*std::sin(a)*s};
                    };
                    for (int i = 0; i < 48; ++i) p.Line(arc(i), arc(i+1), 9*s, road);
                    p.Line(arc(0), {cx, cy}, 9*s, road);
                    p.Line(arc(48), {cx, cy}, 9*s, road);
                    for (int d : {-1, 1})
                        p.Line({cx + side*232*s, cy - 8*s}, {cx + (side*232 + d*13)*s, cy + 6*s},
                               5*s, A(kAccent2, in));
                }
                p.Disc({cx, cy}, 11*s, hot);
            }
            else
            {
                // The long sweeping line and the two tight bends rejoin before the hairpin.
                const auto map = [&](float x, float y) { return XMFLOAT2{cx + x*s, cy + y*s}; };
                for (int side : {-1, 1})
                {
                    const auto turn = [&](int i) {
                        const float a = XM_PI*i/32;
                        return map(side*(166 + 68*std::sin(a)), 20 - 68*std::cos(a));
                    };
                    for (int i = 0; i < 32; ++i) p.Line(turn(i), turn(i+1), 9*s, road);
                    p.Line(turn(0), map(side*118.f, -48), 9*s, road);
                }
                p.Line(map(-166, 88), map(166, 88), 9*s, road);
                for (int d : {-1, 1}) p.Line(map(-12, 88), map(3, 88+d*13.f), 5*s, A(kAccent2, in));
                for (int side : {-1, 1})
                {
                    const auto path = [&](int i) {
                        const float t = i/48.f, bend = std::sin((side < 0 ? XM_PI : XM_2PI)*t);
                        return map(154*t-77, -48 + side*(15 + (side < 0 ? 34 : 19)*bend*bend));
                    };
                    const auto tint = side < 0 ? road : A(kAccent2, in);
                    p.Line(map(-118, -48), path(0), 9*s, tint);
                    for (int i = 0; i < 48; ++i) p.Line(path(i), path(i+1), 9*s, tint);
                    p.Line(path(48), map(118, -48), 9*s, tint);
                }
                p.Disc(map(118, -48), 11*s, hot);
            }
            const char* rule = circuit ? (fe.QualifyDraft() ? "1 KO REQUIRED TO WIN" : "+10 SEC WITH NO KO") :
                               playoff ? "WIN EACH DUEL TO ADVANCE" : "LAST CAR RUNNING WINS";
            const char* hint = venue == 0 ? "Charge the centre or dodge the first hit." :
                               venue == 1 ? "Use the container stacks for cover." :
                               venue == 2 ? "Dive down the bank to gain speed." :
                               venue == 3 ? "Watch for traffic at the crossing." : "Choose a line and watch the merge.";
            float ruleSize = 32*s, hintSize = 23*s;
            const auto ruleText = p.Fit(display_, rule, ruleSize, x1 - x0 - 2*pad, 0.02f);
            const auto hintText = p.Fit(body_, hint, hintSize, x1 - x0 - 2*pad);
            p.TextC(display_, ruleText, cx, py0 + 461*s, ruleSize, A(kAccent2, in), 0.5f, 0.02f);
            p.TextC(body_, hintText, cx, py0 + 500*s, hintSize, A(kText, in), 0.5f);
            p.Rect(x0 + pad, y1 - 110*s, x1 - pad, y1 - 108*s, A(kFaint, 0.45f*in));
            const auto* car = fe.DraftCar();
            stat(x0 + pad, y1 - 84 * s, "YOUR CAR", car ? car->title : "-", x1 - x0 - 220 * s);
            stat(x1 - 166 * s, y1 - 84 * s, "DRIVERS", std::to_string(fe.DraftDrivers()), 130 * s);
        }
        else if (const ContentTrack* t = fe.DraftTrack()) trackCard(*t, true);
        break;
    case ScreenId::Picker:
    {
        if (focus < 0 || size_t(focus) >= rows.size()) break;
        const std::string key = rows[size_t(focus)].key;
        if (fe.PickerKind() == "track" && key.rfind("pick:", 0) == 0 && ix)
        {
            const size_t k = size_t(std::atoi(key.c_str() + 5));
            if (k < ix->tracks.size()) trackCard(ix->tracks[k], false);
        }
        else if (fe.PickerKind() == "car" && ix)
        {
            const ContentCar* car = ix->Car(key.size() > 5 ? key.substr(5) : std::string());
            if (!car) break;
            const float x0 = l.panelX0, x1 = l.panelX1, pad = 30 * s;
            card(x0, py0, x1, py0 + 300 * s);
            p.Text(body_, "CAR", x0 + pad, py0 + 24 * s, 20 * s, A(kAccent2, in), 0.0f, 0.14f);
            p.Text(display_, car->title, x0 + pad, py0 + 52 * s, 60 * s, A(kText, in), 0.0f, 0.01f, 0.5f, 0.12f);
            p.Text(body_, "MODEL " + Upper(car->part), x0 + pad, py0 + 128 * s, 21 * s, A(kDim, in), 0.0f, 0.08f);
            if (const ContentTrack* t = fe.DraftTrack(); t && fe.DraftMode() != "destruction")
                p.Text(body_, "ON " + t->title, x0 + pad, py0 + 166 * s, 21 * s, A(kDim, in), 0.0f, 0.08f);
            p.Text(body_, "3D CAR PREVIEW: THE GPU TURN", x0 + pad, py0 + 240 * s, 18 * s, A(kFaint, in), 0.0f, 0.08f);
        }
        break;
    }
    case ScreenId::WorldTour:
    {
        const ContentRoute* sel = fe.DraftRoute();
        const float x0 = l.L + l.colW + 70 * s, x1 = l.W - l.L;
        const float mw = x1 - x0;
        const WorldMap& wm = ix ? ix->world : WorldMap();
        const float mh = mw * (wm.Empty() ? 0.55f : wm.aspect);
        const float y0 = py0 - 20 * s;
        const float bottom = std::min(y0 + mh + 210 * s, l.footerTop - 24 * s);
        card(x0 - 24 * s, y0 - 24 * s, x1 + 24 * s, bottom);
        const float scale = std::min(mw, (bottom - y0 - 200 * s) / std::max(0.1f, wm.aspect));
        const float ox = x0 + (mw - scale) * 0.5f;
        auto P = [&](XMFLOAT2 q) { return XMFLOAT2(ox + q.x * scale, y0 + q.y * scale); };
        if (ix)
            for (const WorldMap::Region& rg : wm.regions)
            {
                const ContentRoute* r = ix->Route(rg.id);
                const bool on = sel && r == sel;
                XMFLOAT4 c = r ? Col(r->color[0], r->color[1], r->color[2]) : kDim;
                c = on ? A(c, in) : A(Mix(c, kInk2, 0.62f), in);
                for (size_t i = 0; i + 2 < rg.triangles.size(); i += 3)
                    p.Tri(P(rg.triangles[i]), P(rg.triangles[i + 1]), P(rg.triangles[i + 2]), c, c, c);
                for (const auto& loop : rg.coasts)
                    for (size_t i = 0; i < loop.size(); ++i)
                        p.Line(P(loop[i]), P(loop[(i + 1) % loop.size()]), (on ? 2.4f : 1.2f) * s,
                               A(Col(0.97f, 0.93f, 0.82f), (on ? 0.9f : 0.35f) * in));
                if (on)
                    for (const XMFLOAT2& n : rg.nodes) p.Disc(P(n), 3.2f * s, A(kInk, in), 10);
            }
        if (ix)
            for (const ContentRoute& r : ix->routes)
            {
                const bool on = &r == sel;
                const XMFLOAT2 q = P(r.map);
                p.Disc(q, (on ? 13.0f : 8.0f) * s, A(on ? kAccent : kText, in));
                p.Disc(q, (on ? 6.0f : 4.0f) * s, A(kInk, in));
                if (!on) p.TextC(body_, Upper(r.title), q.x, q.y + 26 * s, 17 * s, A(kText, 0.75f * in), 0.5f, 0.06f);
            }
        if (sel)
        {
            const float ty = y0 + scale * wm.aspect + 18 * s;
            p.Text(display_, Upper(sel->title), x0, ty, 52 * s, A(kText, in), 0.0f, 0.01f, 0.5f, 0.12f);
            float fs = 22 * s;
            const std::string blurb = p.Fit(body_, Upper(sel->blurb), fs, mw, 0.04f);
            p.Text(body_, blurb, x0, ty + 60 * s, fs, A(kDim, in), 0.0f, 0.04f);
            char st[96];
            std::snprintf(st, sizeof(st), "%d STAGES   %d LEGS   %.1f KM", sel->stages, sel->legs, sel->lengthKm);
            p.Text(body_, st, x0, ty + 96 * s, 22 * s, A(kAccent2, in), 0.0f, 0.1f);
        }
        if (wm.Empty())
            p.TextC(body_, "NO WORLD MAP (ROUTES.TXT OF FEAT/WORLD-ROUTES)", x0 + mw * 0.5f, y0 + mh * 0.4f, 22 * s, A(kDim, in), 0.5f, 0.08f);
        break;
    }
    case ScreenId::Multiplayer:
    {
        const float x0 = l.panelX0, x1 = l.panelX1, pad = 30 * s;
        card(x0, py0, x1, py0 + 330 * s);
        const char* lines[] = {"HOST: CHOOSE THE TRACK AND YOUR CAR, THE", "LOBBY OPENS; ENTER OR START BEGINS THE",
                               "COUNTDOWN. THE AI DRIVES THE FREE CARS.", "", "JOIN: TYPE THE HOST'S IP:PORT AND PICK",
                               "THE SAME TRACK (THE TRACK IS CHECKED).", "", "LOCAL TEST: 127.0.0.1:27600"};
        p.Text(body_, "HOW IT WORKS", x0 + pad, py0 + 24 * s, 20 * s, A(kAccent2, in), 0.0f, 0.14f);
        float yy = py0 + 66 * s;
        for (const char* ln : lines)
        {
            float fs = 20 * s;
            const std::string t = p.Fit(body_, ln, fs, x1 - x0 - 2 * pad, 0.04f);
            p.Text(body_, t, x0 + pad, yy, fs, A(kDim, in), 0.0f, 0.04f);
            yy += 30 * s;
        }
        break;
    }
    case ScreenId::OptionsPage:
    {
        if (fe.OptionsPageName() != "graphics") break;
        const float x0 = l.panelX0, x1 = l.panelX1, pad = 30 * s;
        const std::vector<std::wstring> args =
            Frontend::GraphicsPresetArgs(fe.Settings().preset);
        std::vector<std::string> lines;
        std::string line;
        for (size_t i = 0; i < args.size(); ++i)
        {
            std::string a = WideToUtf8(args[i]);
            if (i + 1 < args.size() && args[i + 1].rfind(L"--", 0) != 0) a += " " + WideToUtf8(args[++i]);
            if (!line.empty() && p.Width(body_, line + "   " + a, 19 * s, 0.02f) > x1 - x0 - 2 * pad)
            {
                lines.push_back(line);
                line.clear();
            }
            line += (line.empty() ? "" : "   ") + a;
        }
        if (!line.empty()) lines.push_back(line);
        const float y1 = py0 + (62.0f + 28.0f * float(lines.size()) + 54.0f) * s;
        card(x0, py0, x1, y1);
        p.Text(body_, "QUALITY PRESET: ENGINE OPTIONS",
               x0 + pad, py0 + 24 * s, 20 * s, A(kAccent2, in), 0.0f, 0.14f);
        float yy = py0 + 62 * s;
        for (const std::string& ln : lines)
        {
            p.Text(body_, ln, x0 + pad, yy, 19 * s, A(kDim, in), 0.0f, 0.02f);
            yy += 28 * s;
        }
        p.Text(body_, "USED BY THE RACES STARTED FROM THE MENU", x0 + pad, y1 - 38 * s, 16 * s, A(kFaint, in), 0.0f, 0.06f);
        fallbackCard(y1 + 20 * s);
        break;
    }
    case ScreenId::Results:
    {
        const RaceResultsView& res = fe.Results();
        const float x0 = l.L + l.colW + 100 * s, x1 = l.W - l.L, pad = 28 * s;
        const float maxBottom = l.footerTop - 30 * s;
        const float rh = std::min(48.0f * s, (maxBottom - py0 - 200 * s) / float(std::max<size_t>(1, res.rows.size())));
        const float need = 30 * s + rh * float(res.rows.size()) + 24 * s + (res.lapTimes.empty() ? 0.0f : 40 * s) +
                           (res.bestLap.empty() ? 0.0f : 90 * s) + (res.note.empty() ? 0.0f : 60 * s) + 30 * s;
        const float y1 = std::min(maxBottom, py0 + need);
        card(x0, py0 - 20 * s, x1, y1);
        float yy = py0;
        const float cPos = x0 + pad, cCar = x0 + pad + 90 * s, cBest = x1 - pad, cTime = x1 - pad - 200 * s;
        p.Text(body_, "POS", cPos, yy, 18 * s, A(kFaint, in), 0.0f, 0.14f);
        p.Text(body_, "CAR", cCar, yy, 18 * s, A(kFaint, in), 0.0f, 0.14f);
        p.Text(body_, "TIME", cTime, yy, 18 * s, A(kFaint, in), 1.0f, 0.14f);
        p.Text(body_, "BEST LAP", cBest, yy, 18 * s, A(kFaint, in), 1.0f, 0.14f);
        yy += 30 * s;
        for (size_t i = 0; i < res.rows.size(); ++i)
        {
            const RaceResultsView::Row& r = res.rows[i];
            const float ry0 = yy + rh * float(i), yc = ry0 + rh * 0.5f;
            const float e = Ease(std::clamp(age * 3.0f - float(i) * 0.1f, 0.0f, 1.0f));
            if (r.you) p.Para(x0 + 8 * s, ry0 + 3 * s, x1 - 8 * s, ry0 + rh - 3 * s, 8 * s, A(kAccent, 0.92f * e), A(kAccent2, 0.92f * e));
            else if (i % 2 == 0) p.Rect(x0 + 8 * s, ry0 + 2 * s, x1 - 8 * s, ry0 + rh - 2 * s, A(kText, 0.04f * e));
            const XMFLOAT4 c = r.you ? A(kInk, e) : A(kText, e);
            const float fs = std::min(30.0f * s, rh * 0.62f);
            p.TextC(display_, std::to_string(r.position), cPos + 18 * s, yc, fs, c, 0.5f, 0.0f, r.you ? 0.0f : 0.5f);
            float ns = fs;
            const std::string nm = p.Fit(display_, r.name, ns, cTime - cCar - 160 * s, 0.02f);
            p.TextC(display_, nm, cCar, yc, ns, c, 0.0f, 0.02f, r.you ? 0.0f : 0.5f, 0.12f);
            p.TextC(display_, r.time, cTime, yc, fs, c, 1.0f, 0.02f, r.you ? 0.0f : 0.5f);
            p.TextC(display_, r.best, cBest, yc, fs, r.you ? A(kInk, 0.8f * e) : A(kDim, e), 1.0f, 0.02f, r.you ? 0.0f : 0.5f);
        }
        yy += rh * float(res.rows.size()) + 24 * s;
        if (!res.lapTimes.empty())
        {
            std::string laps;
            for (size_t i = 0; i < res.lapTimes.size(); ++i) laps += (i ? "   " : "") + res.lapTimes[i];
            float fs = 22 * s;
            laps = p.Fit(body_, "YOUR LAPS   " + laps, fs, x1 - x0 - 2 * pad, 0.04f);
            p.Text(body_, laps, x0 + pad, yy, fs, A(kDim, in), 0.0f, 0.04f);
            yy += 40 * s;
        }
        if (!res.bestLap.empty())
        {
            p.Text(body_, "BEST LAP", x0 + pad, yy, 18 * s, A(kFaint, in), 0.0f, 0.14f);
            p.Text(display_, res.bestLap, x0 + pad, yy + 22 * s, 44 * s, A(kText, in), 0.0f, 0.02f);
            p.Text(body_, "RECORD", x0 + pad + 260 * s, yy, 18 * s, A(kFaint, in), 0.0f, 0.14f);
            p.Text(display_, res.record.empty() ? "-" : res.record, x0 + pad + 260 * s, yy + 22 * s, 44 * s, A(kDim, in), 0.0f, 0.02f);
            if (res.newRecord)
            {
                const float bx = x0 + pad + 520 * s, by = yy + 26 * s;
                const float pulse = 0.75f + 0.25f * std::sin(age * 5.0f);
                p.Para(bx, by, bx + 230 * s, by + 40 * s, 10 * s, A(kGood, pulse), A(kGood, pulse));
                p.TextC(display_, res.ghostSaved ? "NEW RECORD + GHOST" : "NEW RECORD", bx + 120 * s, by + 20 * s, 26 * s, kInk, 0.5f, 0.02f, 0.0f);
            }
        }
        if (!res.note.empty())
        {
            float fs = 18 * s;
            const std::string n = p.Fit(body_, Upper(res.note), fs, x1 - x0 - 2 * pad, 0.04f);
            p.Text(body_, n, x0 + pad, y1 - 40 * s, fs, A(kFaint, in), 0.0f, 0.04f);
        }
        break;
    }
    default: break;
    }

    // ---- Footer: the keys (no description of the focused row: owner, 2026-12-04) ----
    {
        const float yc = l.footerTop + 33 * s;
        struct Key
        {
            const char* key;
            const char* what;
        };
        std::vector<Key> keys;
        const MenuRow* fr = focus >= 0 && size_t(focus) < rows.size() ? &rows[size_t(focus)] : nullptr;
        if (fr && fr->kind == MenuRow::Kind::Choice) keys.push_back({"< >", "CHANGE"});
        if (fr && fr->kind == MenuRow::Kind::Text) keys.push_back({"TYPE", "EDIT"});
        if (!fe.BindingControl() && (sc != ScreenId::FirstRun || !fe.Setup().Busy()))
            keys.push_back({"ENTER / A", fr && fr->kind == MenuRow::Kind::Binding ? "REMAP" : "SELECT"});
        const bool pause = fe.InRace() && sc == ScreenId::Pause;
        const bool downloading = sc == ScreenId::FirstRun && fe.Setup().Downloading();
        if (fe.BindingControl()) keys.push_back({"ESC / BACK", "CANCEL"});
        else keys.push_back({pause ? "ESC / START" : "ESC / B", pause ? "RESUME" : downloading ? "CANCEL" : "BACK"});
        float x = l.W - l.L;
        for (auto it = keys.rbegin(); it != keys.rend(); ++it)
        {
            const float ws = p.Width(body_, it->what, 19 * s, 0.1f);
            p.TextC(body_, it->what, x, yc, 19 * s, A(kText, in), 1.0f, 0.1f, 0.0f);
            x -= ws + 12 * s;
            const float kw = p.Width(body_, it->key, 17 * s, 0.06f) + 18 * s;
            p.Rect(x - kw, yc - 14 * s, x, yc + 14 * s, A(kAccent, 0.9f * in));
            p.TextC(body_, it->key, x - kw * 0.5f, yc, 17 * s, A(kInk, in), 0.5f, 0.06f, 0.0f);
            x -= kw + 34 * s;
        }
    }
}

void MenuView::BuildNavigation(OverlayFrame& out, const FontAtlas& font, const Frontend& fe, UINT width, UINT height,
                               MenuPointer& pointer, float x, float y) const
{
    const ScreenId screen = fe.Screen();
    if (!ready_ || !pointer.Matches(screen, width, height)) return;
    MenuPainter p(out, font, *this);
    const float s = MakeLayout(width, height).s;
    p.s = s;
    const bool scene = Frontend::IsS1Scene(screen) || screen == ScreenId::S1PlayAgain;
    const float W = float(width), H = float(height);
    // Keep the shared menu's title and footer clear. In the original scene use
    // the lower corners, clear of the logo, selection arrows and record tables.
    auto arrow = [&](MenuAction action, float cx, float cy, const char* text) {
        const float h = 29 * s, w = (text ? 76 : 34) * s;
        const bool left = action == MenuAction::Back || action == MenuAction::Left;
        const float sign = left ? -1.0f : 1.0f;
        const bool hot = x >= cx - w && x < cx + w && y >= cy - h && y < cy + h;
        pointer.Add(cx - w, cy - h, cx + w, cy + h, action);
        const XMFLOAT4 ink = hot ? kInk : kText;
        p.Rect(cx - w, cy - h, cx + w, cy + h, hot ? kAccent2 : A(kInk, 0.9f));
        p.Rect(cx - w, cy + h - 3 * s, cx + w, cy + h, kAccent2);
        const float tx = cx + sign * (text ? 58 : 14) * s;
        p.Line({tx, cy}, {tx - sign * 12 * s, cy - 12 * s}, 4 * s, ink);
        p.Line({tx, cy}, {tx - sign * 12 * s, cy + 12 * s}, 4 * s, ink);
        p.Line({tx, cy}, {tx - sign * 28 * s, cy}, 4 * s, ink);
        if (text) p.TextC(body_, text, cx - sign * 22 * s, cy, 25 * s, ink, 0.5f, 0.05f);
    };
    if (fe.CanGoBack())
    {
        if (scene) arrow(MenuAction::Back, 96 * s, H - 50 * s, "BACK");
        else arrow(MenuAction::Back, 51 * s, 91 * s, nullptr);
    }
    if (screen == ScreenId::S1Name || screen == ScreenId::S1Track ||
        screen == ScreenId::S1Car || screen == ScreenId::S1Career)
        arrow(MenuAction::Accept, W - 96 * s, H - 50 * s, screen == ScreenId::S1Car ? "START" : "NEXT");
    if (screen == ScreenId::S1Name)
    {
        const float gap = std::max(215 * s, H * 0.23f);
        arrow(MenuAction::Left, W * 0.5f - gap, H * 0.43f, nullptr);
        arrow(MenuAction::Right, W * 0.5f + gap, H * 0.43f, nullptr);
    }
    const auto* hot = pointer.At(x, y);
    if (hot && (hot->event.action == MenuAction::RingLetter ||
                (screen == ScreenId::S1Name && hot->event.action == MenuAction::Click) ||
                ((screen == ScreenId::S1Track || screen == ScreenId::S1Car) && hot->bottom < H - 90 * s)))
        p.Frame(hot->left, hot->top, hot->right, hot->bottom, std::max(1.0f, 3 * s), kAccent2);
}

int MenuView::HitTest(float x, float y, int& part) const
{
    part = 0;
    for (const Box& b : boxes_)
    {
        if (x < b.x0 || x > b.x1 || y < b.y0 || y > b.y1) continue;
        if (b.chevL > 0.0f && std::fabs(x - b.chevL) < 22.0f) part = -1;
        else if (b.chevR > 0.0f && std::fabs(x - b.chevR) < 22.0f) part = 1;
        return b.row;
    }
    return -1;
}

// ---- CPU preview --------------------------------------------------------------------------------

namespace
{
struct Tex
{
    const FontAtlas& f;
    XMFLOAT4 At(float u, float v) const
    {
        const float x = u * float(f.width) - 0.5f, y = v * float(f.height) - 0.5f;
        const int x0 = int(std::floor(x)), y0 = int(std::floor(y));
        const float fx = x - float(x0), fy = y - float(y0);
        auto T = [&](int xi, int yi) {
            xi = std::clamp(xi, 0, int(f.width) - 1);
            yi = std::clamp(yi, 0, int(f.height) - 1);
            const uint8_t* p = &f.rgba[(size_t(yi) * f.width + size_t(xi)) * 4];
            return XMFLOAT4(p[0] / 255.0f, p[1] / 255.0f, p[2] / 255.0f, p[3] / 255.0f);
        };
        const XMFLOAT4 a = T(x0, y0), b = T(x0 + 1, y0), c = T(x0, y0 + 1), d = T(x0 + 1, y0 + 1);
        auto L = [](float p, float q, float t) { return p + (q - p) * t; };
        return XMFLOAT4(L(L(a.x, b.x, fx), L(c.x, d.x, fx), fy), L(L(a.y, b.y, fx), L(c.y, d.y, fx), fy),
                        L(L(a.z, b.z, fx), L(c.z, d.z, fx), fy), L(L(a.w, b.w, fx), L(c.w, d.w, fx), fy));
    }
};
} // namespace

void MenuView::Rasterise(const std::vector<OverlayVertex>& tri, const FontAtlas& font, std::vector<float>& img, UINT width,
                         UINT height)
{
    const Tex tex{font};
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
        const float fx = a.pos.z; // the HUD effect is the same on the three vertices
        const float r = std::fabs(fx);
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
                const XMFLOAT4 col(a.color.x * w0 + b.color.x * w1 + c.color.x * w2, a.color.y * w0 + b.color.y * w1 + c.color.y * w2,
                                   a.color.z * w0 + b.color.z * w1 + c.color.z * w2, a.color.w * w0 + b.color.w * w1 + c.color.w * w2);
                const XMFLOAT4 t = tex.At(u, v);
                float rgb[3], al;
                if (fx < 0.0f) // soft drop shadow (Overlay.hlsl PSHud)
                {
                    float acc = 0.2f * t.w;
                    for (int k = 0; k < 8; ++k)
                    {
                        const float an = k * 0.785398f;
                        acc += 0.1f * tex.At(u + std::cos(an) * r / float(font.width), v + std::sin(an) * r / float(font.height)).w;
                    }
                    rgb[0] = col.x;
                    rgb[1] = col.y;
                    rgb[2] = col.z;
                    al = acc * col.w;
                }
                else if (fx >= kMenuCoverage) // same coverage interpolation as Overlay.hlsl PSHud
                {
                    const float radius = fx - kMenuCoverage;
                    auto weight = [radius](float level) { return std::max(0.0f, 1.0f - std::fabs(radius - level)); };
                    rgb[0] = col.x;
                    rgb[1] = col.y;
                    rgb[2] = col.z;
                    al = (t.w * weight(0) + t.x * weight(1) + t.y * weight(2) + t.z * weight(3)) * col.w;
                }
                else if (fx >= 1000.0f) // palette ramp (Overlay.hlsl PSHud): the grey is a shade of the ramp
                {
                    const float shade = std::clamp(t.x, 0.0f, 1.0f) * 15.0f;
                    const XMFLOAT4 ramp = tex.At(col.x + shade * col.z, col.y);
                    rgb[0] = ramp.x;
                    rgb[1] = ramp.y;
                    rgb[2] = ramp.z;
                    al = t.w * col.w;
                }
                else
                {
                    rgb[0] = t.x * col.x;
                    rgb[1] = t.y * col.y;
                    rgb[2] = t.z * col.z;
                    al = t.w * col.w;
                }
                al = std::clamp(al, 0.0f, 1.0f);
                float* p = &img[(size_t(y) * width + size_t(x)) * 3];
                for (int ch = 0; ch < 3; ++ch) p[ch] += (rgb[ch] - p[ch]) * al;
            }
    }
}

bool MenuView::PreviewPng(const Frontend& fe, UINT width, UINT height, const std::wstring& backdrop, const std::wstring& png,
                          bool staticBackdrop, RenderFallback fallback)
{
    static std::unique_ptr<FontAtlas> font;
    static std::unique_ptr<MenuView> view;
    if (!font)
    {
        font = std::make_unique<FontAtlas>();
        view = std::make_unique<MenuView>();
        if (!font->Build(64) || !view->Init(*font, true)) return false;
    }
    std::vector<float> img(size_t(width) * height * 3);
    std::vector<uint8_t> bg;
    UINT bw = 0, bh = 0;
    if (!staticBackdrop && !backdrop.empty() && ReadImageRgba(backdrop, bg, bw, bh) && bw > 0 && bh > 0)
    {
        // Scaled to cover (bilinear), the 3D view standing behind the menu.
        const float k = std::max(float(width) / float(bw), float(height) / float(bh));
        const float ox = (float(bw) * k - float(width)) * 0.5f, oy = (float(bh) * k - float(height)) * 0.5f;
        for (UINT y = 0; y < height; ++y)
            for (UINT x = 0; x < width; ++x)
            {
                const float sx = (float(x) + 0.5f + ox) / k - 0.5f, sy = (float(y) + 0.5f + oy) / k - 0.5f;
                const int x0 = std::clamp(int(std::floor(sx)), 0, int(bw) - 1), y0 = std::clamp(int(std::floor(sy)), 0, int(bh) - 1);
                const int x1 = std::min(x0 + 1, int(bw) - 1), y1 = std::min(y0 + 1, int(bh) - 1);
                const float fx = std::clamp(sx - float(x0), 0.0f, 1.0f), fy = std::clamp(sy - float(y0), 0.0f, 1.0f);
                for (int ch = 0; ch < 3; ++ch)
                {
                    auto T = [&](int xi, int yi) { return bg[(size_t(yi) * bw + size_t(xi)) * 4 + size_t(ch)] / 255.0f; };
                    const float top = T(x0, y0) + (T(x1, y0) - T(x0, y0)) * fx;
                    const float bot = T(x0, y1) + (T(x1, y1) - T(x0, y1)) * fx;
                    img[(size_t(y) * width + x) * 3 + size_t(ch)] = top + (bot - top) * fy;
                }
            }
    }
    else
    {
        for (UINT y = 0; y < height; ++y)
            for (UINT x = 0; x < width; ++x)
            {
                const float v = float(y) / float(height);
                float* p = &img[(size_t(y) * width + x) * 3];
                p[0] = v < 0.55f ? 0.38f + 0.3f * v : 0.25f;
                p[1] = v < 0.55f ? 0.52f + 0.25f * v : 0.27f;
                p[2] = v < 0.55f ? 0.78f : 0.27f;
            }
    }
    OverlayFrame f;
    view->Build(f, *font, fe, width, height, staticBackdrop, fallback);
    Rasterise(f.hud, *font, img, width, height);
    std::vector<uint8_t> rgba(size_t(width) * height * 4);
    for (size_t i = 0; i < size_t(width) * height; ++i)
    {
        for (int ch = 0; ch < 3; ++ch)
            rgba[i * 4 + size_t(ch)] = static_cast<uint8_t>(std::clamp(img[i * 3 + size_t(ch)] * 255.0f + 0.5f, 0.0f, 255.0f));
        rgba[i * 4 + 3] = 255;
    }
    const bool ok = Renderer::WritePng(png, rgba, width, height);
    if (ok) LogInfo("Menu preview (CPU): %s, %zu triangles", WideToUtf8(png).c_str(), f.hud.size() / 3);
    return ok;
}
