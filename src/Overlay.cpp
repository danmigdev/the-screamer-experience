#include "Overlay.h"
#include "RaceHud.h" // RaceHudInfo: the race's countdown for the start lights

#include <algorithm>
#include <cmath>
#include <cstring>
#include <cwctype>
#include <fstream>
#include <iterator>

using namespace DirectX;

// ---- Font atlas --------------------------------------------------------------------------

bool FontAtlas::Build(int pixelHeight)
{
    HDC dc = CreateCompatibleDC(nullptr);
    if (!dc) return false;
    HFONT font = CreateFontW(-pixelHeight, 0, 0, 0, FW_HEAVY, TRUE, FALSE, FALSE, DEFAULT_CHARSET,
                             OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS, ANTIALIASED_QUALITY, DEFAULT_PITCH,
                             L"Arial Black");
    HGDIOBJ oldFont = SelectObject(dc, font);
    TEXTMETRICW tm = {};
    GetTextMetricsW(dc, &tm);
    const int pad = pixelHeight / 4 + 2; // italic glyphs overhang their advance
    const int cellW = tm.tmMaxCharWidth + 2 * pad;
    const int cellH = tm.tmHeight + 2 * pad;
    width = 16 * cellW;
    height = 6 * cellH;
    lineHeight = float(tm.tmHeight);

    BITMAPINFO bi = {};
    bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth = int(width);
    bi.bmiHeader.biHeight = -int(height); // top-down
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    bi.bmiHeader.biCompression = BI_RGB;
    void* bits = nullptr;
    HBITMAP bmp = CreateDIBSection(dc, &bi, DIB_RGB_COLORS, &bits, nullptr, 0);
    if (!bmp)
    {
        SelectObject(dc, oldFont);
        DeleteObject(font);
        DeleteDC(dc);
        return false;
    }
    HGDIOBJ oldBmp = SelectObject(dc, bmp);
    std::memset(bits, 0, size_t(width) * height * 4);
    SetBkMode(dc, TRANSPARENT);
    SetTextColor(dc, RGB(255, 255, 255));

    for (int c = 32; c < 128; ++c)
    {
        const int k = c - 32;
        const int cx = (k % 16) * cellW, cy = (k / 16) * cellH;
        Glyph& g = glyphs[k];
        if (c == 127)
        {
            RECT r = {cx + 2, cy + 2, cx + cellW - 2, cy + cellH - 2};
            FillRect(dc, &r, static_cast<HBRUSH>(GetStockObject(WHITE_BRUSH)));
            g.advance = float(cellW);
        }
        else
        {
            wchar_t ch = wchar_t(c);
            TextOutW(dc, cx + pad, cy + pad, &ch, 1);
            SIZE sz = {};
            GetTextExtentPoint32W(dc, &ch, 1, &sz);
            g.advance = float(sz.cx);
        }
        g.u0 = float(cx) / width;
        g.v0 = float(cy) / height;
        g.u1 = float(cx + cellW) / width;
        g.v1 = float(cy + cellH) / height;
        g.w = float(cellW);
        g.h = float(cellH);
    }
    GdiFlush();

    rgba.resize(size_t(width) * height * 4);
    const uint8_t* src = static_cast<const uint8_t*>(bits);
    for (size_t i = 0; i < size_t(width) * height; ++i)
    {
        const uint8_t cov = std::max(src[i * 4 + 0], std::max(src[i * 4 + 1], src[i * 4 + 2]));
        rgba[i * 4 + 0] = rgba[i * 4 + 1] = rgba[i * 4 + 2] = 255;
        rgba[i * 4 + 3] = cov;
    }
    // Glyph quads are drawn from the cell origin, so the advance is measured from the pad.
    for (Glyph& g : glyphs) g.advance += 0.0f;
    padPixels_ = float(pad);

    SelectObject(dc, oldBmp);
    SelectObject(dc, oldFont);
    DeleteObject(bmp);
    DeleteObject(font);
    DeleteDC(dc);
    return true;
}

// ---- HUD ---------------------------------------------------------------------------------

namespace
{
void Quad(std::vector<OverlayVertex>& v, float x0, float y0, float x1, float y1, float u0, float v0, float u1,
          float v1, XMFLOAT4 c)
{
    const OverlayVertex a = {{x0, y0, 0}, {u0, v0}, c};
    const OverlayVertex b = {{x1, y0, 0}, {u1, v0}, c};
    const OverlayVertex d = {{x0, y1, 0}, {u0, v1}, c};
    const OverlayVertex e = {{x1, y1, 0}, {u1, v1}, c};
    v.insert(v.end(), {a, b, d, b, e, d});
}

XMFLOAT4 Shade(XMFLOAT4 c, float a) { return XMFLOAT4(c.x, c.y, c.z, c.w * a); }

void FormatTime(char* buf, size_t n, float t)
{
    if (t <= 0.0f)
    {
        snprintf(buf, n, "-:--.--");
        return;
    }
    const int m = int(t / 60.0f);
    const float s = t - 60.0f * m;
    snprintf(buf, n, "%d:%05.2f", m, s);
}
} // namespace

float Hud::TextWidth(const FontAtlas& font, const char* s, float scale) const
{
    float w = 0.0f;
    for (const char* p = s; *p; ++p) w += font.Get(*p).advance * scale;
    return w;
}

void Hud::Text(OverlayFrame& out, const FontAtlas& font, const char* s, float x, float y, float scale,
               XMFLOAT4 color, bool shadow) const
{
    const float pad = font.Pad() * scale;
    for (int pass = shadow ? 0 : 1; pass < 2; ++pass)
    {
        const float off = pass == 0 ? 2.0f * scale * 1.5f : 0.0f;
        const XMFLOAT4 c = pass == 0 ? XMFLOAT4(0, 0, 0, 0.65f * color.w) : color;
        float cx = x;
        for (const char* p = s; *p; ++p)
        {
            const FontAtlas::Glyph& g = font.Get(*p);
            if (*p != ' ')
                Quad(out.hud, cx - pad + off, y - pad + off, cx - pad + off + g.w * scale,
                     y - pad + off + g.h * scale, g.u0, g.v0, g.u1, g.v1, c);
            cx += g.advance * scale;
        }
    }
}

void Hud::Box(OverlayFrame& out, const FontAtlas& font, float x0, float y0, float x1, float y1, XMFLOAT4 color) const
{
    const FontAtlas::Glyph& g = font.Get(char(127));
    const float u = (g.u0 + g.u1) * 0.5f, v = (g.v0 + g.v1) * 0.5f;
    Quad(out.hud, x0, y0, x1, y1, u, v, u, v, color);
}

void Hud::Build(OverlayFrame& out, const FontAtlas& font, const CarTelemetry& t, const ScreamerScene& scene,
                UINT width, UINT height) const
{
    if (art_ && art_->Ready())
    {
        BuildOriginal(out, t, scene, width, height);
        return;
    }
    const float s = float(height) / 900.0f;       // layout designed for 900 pixels
    const float fs = s * 48.0f / font.lineHeight; // font scale for a ~48 px line at 900 p
    const float m = 24.0f * s;                    // margin
    const XMFLOAT4 white(1.0f, 1.0f, 1.0f, 1.0f), yellow(1.0f, 0.82f, 0.15f, 1.0f), grey(0.75f, 0.78f, 0.82f, 1.0f);
    const XMFLOAT4 red(0.95f, 0.18f, 0.12f, 1.0f); // the original HUD's labels
    const XMFLOAT4 panel(0.02f, 0.03f, 0.06f, 0.45f);
    char buf[64];
    const float rx = float(width) - m;

    // Layout after the original: LAP top left, POSITION top right, times below LAP.
    if (!course)
    {
        Text(out, font, "LAP", m, m * 0.6f, fs * 0.42f, red);
        snprintf(buf, sizeof(buf), "%d/%d", t.lap, t.laps);
        Text(out, font, buf, m, m + 22.0f * s, fs * 1.25f, white);
    }
    Text(out, font, "POSITION", rx - TextWidth(font, "POSITION", fs * 0.42f), m * 0.6f, fs * 0.42f, red);
    snprintf(buf, sizeof(buf), "%d", t.position);
    Text(out, font, buf, rx - TextWidth(font, buf, fs * 1.25f), m + 22.0f * s, fs * 1.25f, white);

    const char* labels[3] = {"TOTAL", "LAP TIME", "BEST LAP"};
    const float times[3] = {t.totalTime, t.lapTime, t.bestLap};
    for (int i = 0; i < (course ? 1 : 3); ++i) // course: the elapsed time only, in the LAP block's place
    {
        const float y = course ? m * 0.6f : m + 112.0f * s + i * 52.0f * s;
        Text(out, font, labels[i], m, y, fs * 0.36f, red);
        FormatTime(buf, sizeof(buf), times[i]);
        Text(out, font, buf, m, y + 20.0f * s, fs * 0.5f, white);
    }

    // Bottom right: speed, gear, rev bar (interior view: the gear only; the dashboard has the rest).
    const float by = float(height) - m;
    if (interior && !scene.UsingS2Instruments())
    {
        snprintf(buf, sizeof(buf), "%d", t.gear);
        Box(out, font, rx - 110.0f * s, by - 120.0f * s, rx + m * 0.5f, by + m * 0.5f, panel);
        Text(out, font, "GEAR", rx - 100.0f * s, by - 110.0f * s, fs * 0.38f, grey);
        Text(out, font, buf, rx - 72.0f * s, by - 88.0f * s, fs * 0.75f, yellow, true);
    }
    else if (!interior)
    {
    Box(out, font, rx - 380.0f * s, by - 190.0f * s, rx + m * 0.5f, by + m * 0.5f, panel);
    snprintf(buf, sizeof(buf), "%d", int(t.speedKmh + 0.5f));
    Text(out, font, buf, rx - 110.0f * s - TextWidth(font, buf, fs * 1.6f), by - 150.0f * s, fs * 1.6f, white);
    Text(out, font, "KM/H", rx - 100.0f * s, by - 92.0f * s, fs * 0.45f, grey);
    snprintf(buf, sizeof(buf), "%d", t.gear);
    Text(out, font, "GEAR", rx - 100.0f * s, by - 150.0f * s, fs * 0.38f, grey);
    Text(out, font, buf, rx - 72.0f * s, by - 128.0f * s, fs * 0.75f, yellow, true);
    const int segments = 20;
    const float barX0 = rx - 360.0f * s, barX1 = rx - 10.0f * s, barY0 = by - 34.0f * s, barY1 = by - 8.0f * s;
    const float segW = (barX1 - barX0) / segments;
    for (int i = 0; i < segments; ++i)
    {
        const float f = float(i) / (segments - 1);
        XMFLOAT4 c = f < 0.6f ? XMFLOAT4(0.25f, 0.95f, 0.35f, 1) : (f < 0.85f ? XMFLOAT4(1.0f, 0.85f, 0.2f, 1) : XMFLOAT4(1.0f, 0.2f, 0.15f, 1));
        const bool lit = f <= t.rpm01;
        Box(out, font, barX0 + i * segW + 1.5f * s, barY0, barX0 + (i + 1) * segW - 1.5f * s, barY1,
            Shade(c, lit ? 1.0f : 0.18f));
    }
    }

    // Bottom left: map of the racing line with the cars.
    const auto& line = scene.MapLine();
    if (!course && line.size() > 8)
    {
        float x0 = 1e9f, x1 = -1e9f, z0 = 1e9f, z1 = -1e9f;
        for (const XMFLOAT3& p : line)
        {
            x0 = std::min(x0, p.x);
            x1 = std::max(x1, p.x);
            z0 = std::min(z0, p.z);
            z1 = std::max(z1, p.z);
        }
        const float size = 230.0f * s;
        const float k = size / std::max(x1 - x0, z1 - z0);
        const float ox = m + (size - (x1 - x0) * k) * 0.5f;
        const float oy = by - size + (size - (z1 - z0) * k) * 0.5f;
        auto map = [&](const XMFLOAT3& p) { return XMFLOAT2(ox + (p.x - x0) * k, oy + (z1 - p.z) * k); };
        Box(out, font, m * 0.5f, by - size - m * 0.5f, m + size + m * 0.5f, by + m * 0.5f, panel);
        const float th = 2.2f * s;
        const size_t step = std::max<size_t>(1, line.size() / 220);
        for (size_t i = 0; i < line.size(); i += step)
        {
            const XMFLOAT2 a = map(line[i]);
            const XMFLOAT2 b = map(line[(i + step) % line.size()]);
            const float dx = b.x - a.x, dy = b.y - a.y;
            const float len = std::sqrt(dx * dx + dy * dy);
            if (len < 1e-3f) continue;
            const float nx = -dy / len * th, ny = dx / len * th;
            const FontAtlas::Glyph& g = font.Get(char(127));
            const float u = (g.u0 + g.u1) * 0.5f, v = (g.v0 + g.v1) * 0.5f;
            const XMFLOAT4 c(0.85f, 0.88f, 0.92f, 0.9f);
            const OverlayVertex q0 = {{a.x + nx, a.y + ny, 0}, {u, v}, c};
            const OverlayVertex q1 = {{b.x + nx, b.y + ny, 0}, {u, v}, c};
            const OverlayVertex q2 = {{a.x - nx, a.y - ny, 0}, {u, v}, c};
            const OverlayVertex q3 = {{b.x - nx, b.y - ny, 0}, {u, v}, c};
            out.hud.insert(out.hud.end(), {q0, q1, q2, q1, q3, q2});
        }
        const auto& cars = scene.CarPositions();
        for (size_t i = cars.size(); i-- > 0;)
        {
            const XMFLOAT2 p = map(cars[i]);
            const float r = (i == 0 ? 7.0f : 5.0f) * s;
            Box(out, font, p.x - r, p.y - r, p.x + r, p.y + r,
                i == 0 ? XMFLOAT4(1.0f, 0.15f, 0.1f, 1.0f) : XMFLOAT4(1.0f, 0.85f, 0.2f, 1.0f));
        }
    }
}

// ---- Original HUD art --------------------------------------------------------------------

bool HudArt::Load(const std::wstring& trackPath, const std::wstring& table)
{
    const size_t slash = trackPath.find_last_of(L"\\/");
    const std::wstring dir = slash == std::wstring::npos ? std::wstring() : trackPath.substr(0, slash + 1);
    std::wstring track = slash == std::wstring::npos ? trackPath : trackPath.substr(slash + 1);
    track = track.substr(0, track.find_last_of(L'.'));
    for (wchar_t& c : track) c = static_cast<wchar_t>(towupper(c));
    std::wstring stem = dir + track + L"_hud";
    if (!table.empty())
    {
        if (table.size() <= 4 || _wcsicmp(table.c_str() + table.size() - 4, L".bin") != 0) return false;
        stem = table.substr(0, table.size() - 4);
    }
    else if (GetFileAttributesW((stem + L".bin").c_str()) == INVALID_FILE_ATTRIBUTES)
        stem = dir + L"GAME_hud";

    std::ifstream f(stem + L".bin", std::ios::binary);
    if (!f)
    {
        LogInfo("No original HUD atlas (%s.bin, tools/hud_assets.py): placeholder HUD", WideToUtf8(stem).c_str());
        return false;
    }
    const std::vector<uint8_t> data((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    auto u32 = [&](size_t o) {
        uint32_t v = 0;
        if (o + 4 <= data.size()) std::memcpy(&v, &data[o], 4);
        return v;
    };
    constexpr size_t kHeader = 24, kRecord = 56;
    const uint32_t w = u32(12), h = u32(16), count = u32(20);
    const uint32_t version = u32(4); // 1 has no radar walls (the radar falls back to the racing line)
    if (data.size() < kHeader || std::memcmp(data.data(), "SHUD", 4) != 0 || version < 1 || version > 2 ||
        count == 0 || count > 4096 || data.size() < kHeader + size_t(count) * kRecord)
    {
        LogWarn("HUD atlas %s.bin: unsupported (re-run tools/hud_assets.py)", WideToUtf8(stem).c_str());
        return false;
    }
    for (uint32_t i = 0; i < count; ++i)
    {
        const size_t o = kHeader + size_t(i) * kRecord;
        char name[25] = {};
        std::memcpy(name, &data[o], 24);
        int32_t v[8];
        std::memcpy(v, &data[o + 24], sizeof(v));
        Element e = {};
        e.ox = float(v[0]);
        e.oy = float(v[1]);
        e.ow = float(v[2]);
        e.oh = float(v[3]);
        names_.push_back(name);
        elements_.push_back(e);
        rects_.push_back({v[4], v[5], v[6], v[7]});
        int font = 0, colour = 0, ch = 0;
        if (sscanf_s(name, "f%dc%d_%d", &font, &colour, &ch) == 3 && font >= 0 && font < 8)
        {
            glyphs_.push_back({(uint32_t(font) << 16) | (uint32_t(colour & 0xFF) << 8) | uint32_t(ch & 0xFF), i});
            maxWidth_[font] = std::max(maxWidth_[font], e.ow);
        }
    }
    std::sort(glyphs_.begin(), glyphs_.end());

    // Radar walls per track: u32 tracks; per track char name[8], u32 n, n x (x0, z0, x1, z1).
    size_t o = kHeader + size_t(count) * kRecord;
    const uint32_t tracks = version >= 2 ? u32(o) : 0;
    o += 4;
    for (uint32_t i = 0; i < tracks && o + 12 <= data.size(); ++i)
    {
        char name[9] = {};
        std::memcpy(name, &data[o], 8);
        const uint32_t n = u32(o + 8);
        o += 12;
        if (n > (data.size() - o) / 16) break;
        if (Utf8ToWide(name) == track)
        {
            walls_.resize(n);
            std::memcpy(walls_.data(), &data[o], size_t(n) * 16);
        }
        o += size_t(n) * 16;
    }

    if (!ReadImageRgba(stem + L".png", rgba_, width_, height_) || width_ != w || height_ != h)
    {
        LogWarn("HUD atlas %s.png missing or wrong size", WideToUtf8(stem).c_str());
        rgba_.clear();
        return false;
    }
    LogInfo("Original HUD atlas v%u: %u elements, %ux%u, %zu radar walls for %s%s", version, count, width_, height_,
            walls_.size(), WideToUtf8(track).c_str(),
            version < 2 ? " (re-run tools/hud_assets.py for the track walls)" : "");
    return true;
}

bool HudArt::MergeInto(FontAtlas& font)
{
    if (rgba_.empty() || font.rgba.empty()) return false;
    const UINT W = std::max(font.width, width_), H = font.height + height_;
    if (W > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION || H > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION)
    {
        LogWarn("HUD atlas too large to merge (%ux%u)", W, H);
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
    for (FontAtlas::Glyph& g : font.extra) // the front end's glyph sets (src/MenuView.cpp)
    {
        g.u0 *= ku;
        g.u1 *= ku;
        g.v0 *= kv;
        g.v1 *= kv;
    }
    for (size_t i = 0; i < elements_.size(); ++i)
    {
        const Rect& r = rects_[i];
        Element& e = elements_[i];
        e.u0 = float(r.ax) / float(W);
        e.u1 = float(r.ax + r.aw) / float(W);
        e.v0 = float(font.height + r.ay) / float(H);
        e.v1 = float(font.height + r.ay + r.ah) / float(H);
    }
    font.rgba.swap(merged);
    font.width = W;
    font.height = H;
    rgba_.clear();
    rgba_.shrink_to_fit();
    merged_ = true;
    return true;
}

const HudArt::Element* HudArt::Find(const char* name) const
{
    for (size_t i = 0; i < names_.size(); ++i)
        if (names_[i] == name) return &elements_[i];
    return nullptr;
}

const HudArt::Element* HudArt::Glyph(int font, int colour, int ch) const
{
    const uint32_t key = (uint32_t(font) << 16) | (uint32_t(colour & 0xFF) << 8) | uint32_t(ch & 0xFF);
    auto it = std::lower_bound(glyphs_.begin(), glyphs_.end(), std::make_pair(key, size_t(0)));
    return it != glyphs_.end() && it->first == key ? &elements_[it->second] : nullptr;
}

float HudArt::MaxGlyphWidth(int font) const { return font >= 0 && font < 8 ? maxWidth_[font] : 0.0f; }

// ---- Original HUD ------------------------------------------------------------------------
//
// The original's race screen (STARTH.EXE: its instruments and radar): positions are
// pixels of the hi-res 640x400 screen, which a VGA monitor shows at 4:3 (pixels 1.2 times
// taller than wide). The layout keeps those proportions at the display height; on wider
// displays the corner groups stay anchored to their corners. Text colours are palette
// ramps baked into the atlas: 1 green, 2 light grey, 5 orange, 7 blue.

namespace
{
constexpr float kPi = 3.14159265f;
constexpr float kOrigW = 640.0f, kOrigH = 400.0f;

// Slight 3D: the corner groups are turned a little towards the screen centre (hinged at the
// outer screen edge, the inner side recedes), with a soft drop shadow and a bevel lit from
// the top left (radii in overlay texels; the atlas is the original x4).
constexpr float kTilt = 12.0f * kPi / 180.0f;
constexpr float kShadowOffset = 1.3f; // original pixels, towards the bottom right
constexpr float kShadowAlpha = 0.6f;
constexpr float kShadowBlur = 5.0f;
constexpr float kBevelText = 2.5f, kBevelBig = 5.5f, kBevelPanel = 3.0f, kBevelSprite = 3.0f;

// Countdown: the game's checkpoint clock (starts at 15 s, time added at each checkpoint).
// The engine has no checkpoints yet: a lap is split in three with a bonus at each split.
constexpr float kCountdownStart = 20.0f, kCheckpointBonus = 16.0f;

enum class Anchor { Left, Centre, Right };

class Painter
{
public:
    Painter(const HudArt& art, std::vector<OverlayVertex>& shadow, std::vector<OverlayVertex>& main, float width,
            float height, bool flat)
        : art_(art), shadow_(shadow), main_(main), W_(width), H_(height), flat_(flat)
    {
        const float h43 = std::min(height, width * 0.75f); // 4:3 frame (letterboxed if narrower)
        sx_ = h43 * (4.0f / 3.0f) / kOrigW;
        sy_ = h43 / kOrigH;
        top_ = (height - h43) * 0.5f;
        white_ = art.Find("white");
        line_ = art.Find("aa_line");
    }
    void SetAnchor(Anchor a) { anchor_ = a; }

    // Original 640x400 position -> display pixels (anchor, then the corner tilt).
    XMFLOAT2 Map(float x, float y) const
    {
        const float Y = top_ + y * sy_;
        if (anchor_ == Anchor::Centre) return XMFLOAT2(W_ * 0.5f + (x - kOrigW * 0.5f) * sx_, Y);
        const bool left = anchor_ == Anchor::Left;
        const float edge = left ? 0.0f : W_;
        const float d = left ? x * sx_ : (kOrigW - x) * sx_; // distance from the outer edge
        if (flat_) return XMFLOAT2(left ? edge + d : edge - d, Y);
        const float D = 1.8f * H_;                            // eye distance
        const float f = D / (D + d * std::sin(kTilt));
        const float lateral = d * std::cos(kTilt) * f;
        const float cy = H_ * 0.5f;
        return XMFLOAT2(left ? edge + lateral : edge - lateral, cy + (Y - cy) * f);
    }

    // Element at original position (x, y), size from the element; cells subdivide large
    // pictures so the tilt stays perspective-correct.
    void Image(const HudArt::Element& e, float x, float y, XMFLOAT4 c, float bevel, int cellsX = 1, int cellsY = 1,
               bool shadow = true)
    {
        if (flat_)
        {
            bevel = 0.0f;
            shadow = false;
        }
        for (int pass = shadow ? 0 : 1; pass < 2; ++pass)
        {
            std::vector<OverlayVertex>& v = pass == 0 ? shadow_ : main_;
            const float off = pass == 0 ? kShadowOffset : 0.0f;
            const XMFLOAT4 col = pass == 0 ? XMFLOAT4(0.0f, 0.0f, 0.0f, kShadowAlpha * c.w) : c;
            const float fx = pass == 0 ? -kShadowBlur : bevel;
            for (int j = 0; j < cellsY; ++j)
                for (int i = 0; i < cellsX; ++i)
                {
                    const float a0 = float(i) / cellsX, a1 = float(i + 1) / cellsX;
                    const float b0 = float(j) / cellsY, b1 = float(j + 1) / cellsY;
                    const float u0 = e.u0 + (e.u1 - e.u0) * a0, u1 = e.u0 + (e.u1 - e.u0) * a1;
                    const float v0 = e.v0 + (e.v1 - e.v0) * b0, v1 = e.v0 + (e.v1 - e.v0) * b1;
                    const XMFLOAT2 p00 = Map(x + off + e.ow * a0, y + off + e.oh * b0);
                    const XMFLOAT2 p10 = Map(x + off + e.ow * a1, y + off + e.oh * b0);
                    const XMFLOAT2 p01 = Map(x + off + e.ow * a0, y + off + e.oh * b1);
                    const XMFLOAT2 p11 = Map(x + off + e.ow * a1, y + off + e.oh * b1);
                    const OverlayVertex q00 = {{p00.x, p00.y, fx}, {u0, v0}, col};
                    const OverlayVertex q10 = {{p10.x, p10.y, fx}, {u1, v0}, col};
                    const OverlayVertex q01 = {{p01.x, p01.y, fx}, {u0, v1}, col};
                    const OverlayVertex q11 = {{p11.x, p11.y, fx}, {u1, v1}, col};
                    v.insert(v.end(), {q00, q10, q01, q10, q11, q01});
                }
        }
    }

    // Antialiased line (tapered from w0 to w1 original pixels) between original positions.
    void Line(float x0, float y0, float x1, float y1, float w0, float w1, XMFLOAT4 c, bool shadow)
    {
        if (!line_) return;
        shadow = shadow && !flat_;
        const float u0 = line_->u0, u1 = line_->u1, vm = (line_->v0 + line_->v1) * 0.5f;
        const float s = 0.5f * (sx_ + sy_);
        for (int pass = shadow ? 0 : 1; pass < 2; ++pass)
        {
            const float off = pass == 0 ? kShadowOffset : 0.0f;
            const XMFLOAT4 col = pass == 0 ? XMFLOAT4(0.0f, 0.0f, 0.0f, 0.45f * c.w) : c;
            const XMFLOAT2 a = Map(x0 + off, y0 + off), b = Map(x1 + off, y1 + off);
            const float dx = b.x - a.x, dy = b.y - a.y, len = std::sqrt(dx * dx + dy * dy);
            if (len < 1e-3f) continue;
            // Half widths in display pixels, plus a pixel for the antialiased rims.
            const float h0 = 0.5f * w0 * s + 0.75f, h1 = 0.5f * w1 * s + 0.75f;
            const float nx = -dy / len, ny = dx / len;
            const OverlayVertex q0 = {{a.x + nx * h0, a.y + ny * h0, 0.0f}, {u0, vm}, col};
            const OverlayVertex q1 = {{a.x - nx * h0, a.y - ny * h0, 0.0f}, {u1, vm}, col};
            const OverlayVertex q2 = {{b.x + nx * h1, b.y + ny * h1, 0.0f}, {u0, vm}, col};
            const OverlayVertex q3 = {{b.x - nx * h1, b.y - ny * h1, 0.0f}, {u1, vm}, col};
            (pass == 0 ? shadow_ : main_).insert((pass == 0 ? shadow_ : main_).end(), {q0, q1, q2, q1, q3, q2});
        }
    }

    void Fill(float x0, float y0, float x1, float y1, XMFLOAT4 c)
    {
        if (!white_) return;
        HudArt::Element e = *white_;
        const float cu = (e.u0 + e.u1) * 0.5f, cv = (e.v0 + e.v1) * 0.5f;
        e.u0 = e.u1 = cu;
        e.v0 = e.v1 = cv;
        e.ow = x1 - x0;
        e.oh = y1 - y0;
        Image(e, x0, y0, c, 0.0f, 4, 4, false);
    }

    // Game text, as the game draws it: proportional glyphs advance width + 2 and are drawn one pixel
    // right; after code 1 the pitch is fixed (widest glyph + 2, glyph centred), code 2 ends it.
    // Characters the font lacks are skipped.
    float TextWidth(int font, int colour, const char* s) const
    {
        bool fixed = false;
        float w = 0.0f;
        for (const char* p = s; *p; ++p)
        {
            const int ch = static_cast<unsigned char>(*p);
            if (ch == 1 || ch == 2)
            {
                fixed = ch == 1;
                continue;
            }
            if (const HudArt::Element* g = art_.Glyph(font, colour, ch))
                w += fixed ? art_.MaxGlyphWidth(font) + 2.0f : g->ow + 2.0f;
        }
        return w;
    }

    void Text(int font, int colour, const char* s, float x, float y, float bevel)
    {
        bool fixed = false;
        const XMFLOAT4 white(1.0f, 1.0f, 1.0f, 1.0f);
        for (const char* p = s; *p; ++p)
        {
            const int ch = static_cast<unsigned char>(*p);
            if (ch == 1 || ch == 2)
            {
                fixed = ch == 1;
                continue;
            }
            const HudArt::Element* g = art_.Glyph(font, colour, ch);
            if (!g) continue;
            if (fixed)
            {
                const float cell = art_.MaxGlyphWidth(font) + 2.0f;
                Image(*g, x + std::floor((cell - g->ow - 1.0f) * 0.5f) + 1.0f, y, white, bevel);
                x += cell;
            }
            else
            {
                Image(*g, x + 1.0f, y, white, bevel);
                x += g->ow + 2.0f;
            }
        }
    }

    // Sprite, as the game draws it: at (x, y) + its (dx, dy), clipped to the rectangle like the
    // game's sprite clip window (the drop shadow is the clipped quad, offset).
    void SpriteClipped(const char* name, float x, float y, float bevel, float cx0, float cy0, float cx1, float cy1)
    {
        const HudArt::Element* e = art_.Find(name);
        if (!e) return;
        const float x0 = x + e->ox, y0 = y + e->oy;
        const float a0 = std::max(0.0f, (cx0 - x0) / e->ow), a1 = std::min(1.0f, (cx1 - x0) / e->ow);
        const float b0 = std::max(0.0f, (cy0 - y0) / e->oh), b1 = std::min(1.0f, (cy1 - y0) / e->oh);
        if (a0 >= a1 || b0 >= b1) return;
        HudArt::Element c = *e;
        c.u0 = e->u0 + (e->u1 - e->u0) * a0;
        c.u1 = e->u0 + (e->u1 - e->u0) * a1;
        c.v0 = e->v0 + (e->v1 - e->v0) * b0;
        c.v1 = e->v0 + (e->v1 - e->v0) * b1;
        c.ow = e->ow * (a1 - a0);
        c.oh = e->oh * (b1 - b0);
        Image(c, x0 + e->ow * a0, y0 + e->oh * b0, XMFLOAT4(1.0f, 1.0f, 1.0f, 1.0f), bevel);
    }

private:
    const HudArt& art_;
    std::vector<OverlayVertex>& shadow_;
    std::vector<OverlayVertex>& main_;
    const HudArt::Element* white_ = nullptr;
    const HudArt::Element* line_ = nullptr;
    float W_, H_, sx_ = 1.0f, sy_ = 1.0f, top_ = 0.0f;
    bool flat_ = false; // no tilt, bevel or shadow: the original look, only upscaled
    Anchor anchor_ = Anchor::Left;
};

// "mm:ss:hh" as the race screen prints its clocks (minutes, seconds, hundredths).
void FormatClock(char* buf, size_t n, float t)
{
    // Truncated like the game's clocks (no rounding); the epsilon keeps 43.05 stored as 43.0499
    // at 43:05.
    const long total = std::max(0L, long(std::floor(double(t) * 100.0 + 1e-3)));
    snprintf(buf, n, "%02ld:%02ld:%02ld", std::min(99L, total / 6000), (total / 100) % 60, total % 100);
}

// Liang-Barsky: clips the segment to the rectangle; false if nothing is left.
bool ClipSegment(float& x0, float& y0, float& x1, float& y1, float rx0, float ry0, float rx1, float ry1)
{
    float t0 = 0.0f, t1 = 1.0f;
    const float dx = x1 - x0, dy = y1 - y0;
    const float p[4] = {-dx, dx, -dy, dy};
    const float q[4] = {x0 - rx0, rx1 - x0, y0 - ry0, ry1 - y0};
    for (int i = 0; i < 4; ++i)
    {
        if (p[i] == 0.0f)
        {
            if (q[i] < 0.0f) return false;
            continue;
        }
        const float r = q[i] / p[i];
        if (p[i] < 0.0f)
            t0 = std::max(t0, r);
        else
            t1 = std::min(t1, r);
        if (t0 > t1) return false;
    }
    const float ax = x0 + dx * t0, ay = y0 + dy * t0;
    x1 = x0 + dx * t1;
    y1 = y0 + dy * t1;
    x0 = ax;
    y0 = ay;
    return true;
}
} // namespace

void Hud::BuildOriginal(OverlayFrame& out, const CarTelemetry& t, const ScreamerScene& scene, UINT width,
                        UINT height, const Arena* arena) const
{
    const HudArt& art = *art_;
    const XMFLOAT4 white(1.0f, 1.0f, 1.0f, 1.0f);
    char buf[64];

    // State follows the race clock (t.clock when TOTAL shows another one: Screamer 1's race); a jump backwards (restart)
    // or a long gap resets it.
    const float now = t.clock >= 0.0f ? t.clock : t.totalTime;
    // The local S1 engine revs while the scene clock, checkpoint display and radar stay on the grid.
    const float needleNow = t.clock >= 0.0f && race_ && race_->raceClock < 0.0f ? race_->raceClock : now;
    const float needleTarget = std::clamp(t.rpm01, 0.0f, 1.0f) * kPi; // rpm / maxrpm * pi, clamped
    float dt = now - clock_;
    float needleDt = needleNow - needleClock_;
    if (clock_ < 0.0f || dt < 0.0f || dt > 1.0f || needleDt < 0.0f || needleDt > 1.0f)
    {
        needle_ = needleTarget;
        segment_ = -1;
        radarCar_ = SIZE_MAX;
        radarHeading_ = false;
        dt = needleDt = 0.0f;
    }
    clock_ = now;
    needleClock_ = needleNow;
    const bool instrumentsShown = !interior && instruments;

    std::vector<OverlayVertex> shadow, main;
    shadow.reserve(4096);
    main.reserve(8192);
    Painter p(art, shadow, main, float(width), float(height), flat_);

    // Start lights: sprite trunc(t) / 2 of 0..3 (off, one red, two red, green) at
    // (240, 108), 16 px right of the centre as in the game; the cars go at green (6 s), the
    // lights go at 8 s. With a player / network race (RaceHudInfo) the game's t is the race
    // clock + 6 s (green at GO); otherwise the engine's race starts at once, so green shows for
    // the first 2 s.
    // Screamer 1's race (lights false): the front-end pack's lights instead (S1FrontView::BuildRaceLights).
    p.SetAnchor(Anchor::Centre);
    if (!lights)
    {
    }
    else if (race_)
    {
        const float game = race_->raceClock + 6.0f;
        if (game < 8.0f)
        {
            const char* const names[4] = {"spr_0", "spr_1", "spr_2", "spr_3"};
            const int light = std::clamp(static_cast<int>(std::floor(game * 0.5f)), 0, 3);
            if (const HudArt::Element* e = art.Find(names[light]))
                p.Image(*e, 240.0f + e->ox, 108.0f + e->oy, white, kBevelSprite);
        }
    }
    else if (t.totalTime < 2.0f)
        if (const HudArt::Element* e = art.Find("spr_3")) p.Image(*e, 240.0f + e->ox, 108.0f + e->oy, white, kBevelSprite);

    if (!arena)
    {
        // Labels (IMPLET_H, drawn every frame). Coast-to-coast course (Hud::course): no laps, so
        // only TOTAL (the route map draws the course clock).
        p.SetAnchor(Anchor::Left);
        for (const char* name : {"lbl_lap", "lbl_total", "lbl_laptime", "lbl_bestlap"})
            if (const HudArt::Element* e = art.Find(name); e && (!course || std::strcmp(name, "lbl_total") == 0))
                p.Image(*e, e->ox, e->oy, white, kBevelText);
        p.SetAnchor(Anchor::Right);
        if (const HudArt::Element* e = art.Find("lbl_position")) p.Image(*e, e->ox, e->oy, white, kBevelText);
    }

    p.SetAnchor(Anchor::Right);
    // Outside-view instruments (IMPRES_H): rev counter, km/h and gear windows, rev needle. The
    // original draws them only outside the car: in the interior view (feat/cockpit) the dashboard
    // has the gauges.
    if (instrumentsShown)
    {
        if (const HudArt::Element* e = art.Find("tacho")) p.Image(*e, e->ox, e->oy, white, kBevelPanel, 8, 6);
        snprintf(buf, sizeof(buf), "\x01%03d", std::clamp(int(t.speedKmh), 0, 999));
        p.Text(2, 7, buf, 542.0f, 374.0f, kBevelText);
        snprintf(buf, sizeof(buf), "\x01%d", std::clamp(t.gear, 0, 9));
        p.Text(2, 1, buf, 608.0f, 374.0f, kBevelText);
    }
    // Rev-counter needle: pivot (542, 336), 60 long, clock angle rpm / maxrpm * pi - 2;
    // three lines from the tip to the pivot and to 1 px either side, in palette colour 0x75.
    // Eased like the game's, with factor 0x5a of its per-frame-rate table: each frame
    // v = target + (v - target) * 0.95 ^ (50 / (fps + 1)), fps = trunc(1 / frame time), about
    // 8 % of the gap left after a second (eased inside the car too: no jump when leaving it).
    if (needleDt > 0.0f)
    {
        const float fps = std::floor(1.0f / needleDt + 1e-3f);
        needle_ = needleTarget + (needle_ - needleTarget) * std::pow(0.95f, 50.0f / (fps + 1.0f));
    }
    const float angle = needle_ - 2.0f;
    if (instrumentsShown)
        p.Line(542.0f, 336.0f, 542.0f + std::sin(angle) * 60.0f, 336.0f - std::cos(angle) * 60.0f, 3.0f, 1.0f,
               XMFLOAT4(0.0f, 0.0f, 158.0f / 255.0f, 1.0f), true);

    if (!arena)
    {
        // Position (font 1, colour 5) under POSITION.
        snprintf(buf, sizeof(buf), "%d", std::clamp(t.position, 0, 99));
        p.Text(1, 5, buf, 552.0f, 22.0f, kBevelBig);

        // Countdown, centred at the top (font 6, colour 2): the lap checkpoints' clock; a course
        // has its own clock (RouteMap).
        if (!course)
        {
            p.SetAnchor(Anchor::Centre);
            const int segment = (std::max(1, t.lap) - 1) * 3 + std::clamp(int(t.progress * 3.0f), 0, 2);
            if (segment_ < 0)
                countdown_ = kCountdownStart;
            else if (segment > segment_)
                countdown_ = std::min(99.0f, countdown_ + kCheckpointBonus * float(segment - segment_));
            segment_ = segment;
            countdown_ = std::max(0.0f, countdown_ - dt);
            if (t.checkpointClock >= 0.0f) countdown_ = t.checkpointClock; // the race's own clock (classic model)
            // Centred as the game centres it, in 320x200 units: x = 2 * ((320 - width / 2) / 2), y = 2 * 16.
            snprintf(buf, sizeof(buf), "%d", int(countdown_));
            const float halfWidth = std::floor(p.TextWidth(6, 2, buf) * 0.5f);
            p.Text(6, 2, buf, 2.0f * std::floor((320.0f - halfWidth) * 0.5f), 32.0f, kBevelBig);
        }

        // Lap "n/" (font 1's ':' is a slash) and the lap count after it (font 4), colour 5.
        p.SetAnchor(Anchor::Left);
        if (!course)
        {
            snprintf(buf, sizeof(buf), "%d:", std::clamp(t.lap, 0, 99));
            p.Text(1, 5, buf, 16.0f, 22.0f, kBevelBig);
            const float lapW = p.TextWidth(1, 5, buf);
            snprintf(buf, sizeof(buf), "%d", std::clamp(t.laps, 0, 99));
            p.Text(4, 5, buf, lapW + 10.0f, 40.0f, kBevelBig);
        }

        // Total, lap and best lap times (font 3, colour 2) under their labels (course: total only).
        const float clocks[3] = {t.totalTime, t.lapTime, t.bestLap};
        for (int i = 0; i < (course ? 1 : 3); ++i)
        {
            FormatClock(buf, sizeof(buf), clocks[i]);
            p.Text(3, 2, buf, 16.0f, 112.0f + 32.0f * float(i), kBevelText);
        }
    }

    p.SetAnchor(Anchor::Left);
    // Radar: window 144x144 at (8, 248) darkened to 75 %, nose up around
    // (80, 320). At zoom 1 a pixel spans 2.67 m. The track's walls (the walls MAPn.MMP
    // lists for the radar) in white; without them two walls either side of the racing line.
    // Opponents: sprite 5 at (78, 318) + offset + (dx, dy), player: sprite 4 at (76, 316),
    // clipped to the window (the game's sprite placement, a few pixels right of and below
    // the walls' centre). The game turns the radar with the car's angle; the engine exposes
    // positions only, so the heading follows the car's motion (the camera's until it moves).
    const auto& line = scene.MapLine();
    const auto& cars = scene.CarPositions();
    const auto& trackWalls = arena ? arena->walls : art.RadarWalls();
    const size_t follow = std::min(scene.followCar_, cars.empty() ? size_t(0) : cars.size() - 1);
    if (!cars.empty())
    {
        const XMFLOAT3 me = cars[follow];
        const float mx = me.x - radarPos_.x, mz = me.z - radarPos_.z, ml = std::sqrt(mx * mx + mz * mz);
        if (follow != radarCar_)
            radarHeading_ = false;
        else if (dt > 0.0f && ml > 0.01f && ml < 20.0f)
        {
            radarDir_ = XMFLOAT2(mx / ml, mz / ml);
            radarHeading_ = true;
        }
        radarPos_ = me;
        radarCar_ = follow;
    }
    if (radarZoom && !cars.empty() && (!trackWalls.empty() || (!arena && line.size() > 8)))
    {
        constexpr float rx0 = 8.0f, ry0 = 248.0f, rx1 = 152.0f, ry1 = 392.0f, cx = 80.0f, cy = 320.0f;
        const float k = arena ? arena->scale : float(radarZoom) * (96.0f * 256.0f / 65536.0f); // original pixels per metre
        constexpr float halfRoad = 5.5f;               // metres either side of the racing line
        p.Fill(rx0, ry0, rx1, ry1, XMFLOAT4(0.0f, 0.0f, 0.0f, 0.25f));
        float fx = radarDir_.x, fz = radarDir_.y;
        if (!radarHeading_)
        {
            const CameraState& cam = scene.Camera();
            fx = cam.target.x - cam.eye.x;
            fz = cam.target.z - cam.eye.z;
            const float fl = std::sqrt(fx * fx + fz * fz);
            fx = fl > 1e-4f ? fx / fl : 0.0f;
            fz = fl > 1e-4f ? fz / fl : 1.0f;
        }
        const XMFLOAT3 me = cars[follow];
        auto toRadar = [&](float wx, float wz) {
            const float dx = wx - me.x, dz = wz - me.z;
            const float right = dx * fz - dz * fx, ahead = dx * fx + dz * fz; // right = up x forward (LH)
            return XMFLOAT2(cx + right * k, cy - ahead * k);
        };
        const XMFLOAT4 wallColour(1.0f, 1.0f, 1.0f, 0.95f);
        auto wall = [&](XMFLOAT2 a, XMFLOAT2 b) {
            if (ClipSegment(a.x, a.y, b.x, b.y, rx0, ry0, rx1, ry1)) p.Line(a.x, a.y, b.x, b.y, 1.0f, 1.0f, wallColour, false);
        };
        if (!trackWalls.empty())
        {
            for (const XMFLOAT4& w : trackWalls) wall(toRadar(w.x, w.y), toRadar(w.z, w.w));
        }
        else
        {
            const size_t n = line.size();
            const size_t step = std::max<size_t>(1, n / 900);
            std::vector<XMFLOAT2> sides[2];
            for (size_t i = 0; i < n; i += step)
            {
                const XMFLOAT3& a = line[(i + n - step) % n];
                const XMFLOAT3& b = line[(i + step) % n];
                float tx = b.x - a.x, tz = b.z - a.z;
                const float tl = std::max(1e-4f, std::sqrt(tx * tx + tz * tz));
                tx /= tl;
                tz /= tl;
                const XMFLOAT3& c = line[i];
                sides[0].push_back(toRadar(c.x + tz * halfRoad, c.z - tx * halfRoad));
                sides[1].push_back(toRadar(c.x - tz * halfRoad, c.z + tx * halfRoad));
            }
            for (const auto& s : sides)
                for (size_t i = 0; i < s.size(); ++i) wall(s[i], s[(i + 1) % s.size()]);
        }
        for (size_t i = 0; i < cars.size(); ++i)
        {
            if (i == follow || (arena && i < 32 && (arena->finished & (1u << i)))) continue;
            const XMFLOAT2 q = toRadar(cars[i].x, cars[i].z);
            p.SpriteClipped("spr_5", q.x - 2.0f, q.y - 2.0f, kBevelSprite, rx0, ry0, rx1, ry1);
        }
        p.SpriteClipped("spr_4", 76.0f, 316.0f, kBevelSprite, rx0, ry0, rx1, ry1);
    }

    out.hud.insert(out.hud.end(), shadow.begin(), shadow.end());
    out.hud.insert(out.hud.end(), main.begin(), main.end());
}

// ---- Smoke -----------------------------------------------------------------------------

float SmokeParticles::Random()
{
    rng_ = rng_ * 1664525u + 1013904223u;
    return float(rng_ >> 8) / float(1u << 24);
}

void SmokeParticles::Update(float dt, const std::vector<SmokeEmitter>& emitters)
{
    if (dt <= 0.0f) return;
    for (Particle& p : particles_)
    {
        p.age += dt;
        const float drag = std::exp(-1.8f * dt);
        p.vel.x *= drag;
        p.vel.y = p.vel.y * drag + 0.5f * dt;
        p.vel.z *= drag;
        p.pos.x += p.vel.x * dt;
        p.pos.y += p.vel.y * dt;
        p.pos.z += p.vel.z * dt;
        p.size += 1.6f * dt;
    }
    particles_.erase(std::remove_if(particles_.begin(), particles_.end(),
                                    [](const Particle& p) { return p.age >= p.life; }),
                     particles_.end());

    for (const SmokeEmitter& e : emitters)
    {
        spawnDebt_ += 55.0f * e.strength * dt;
        while (spawnDebt_ >= 1.0f && particles_.size() < 2500)
        {
            spawnDebt_ -= 1.0f;
            Particle p;
            p.pos = XMFLOAT3(e.pos.x + (Random() - 0.5f) * 0.4f, e.pos.y + Random() * 0.2f,
                             e.pos.z + (Random() - 0.5f) * 0.4f);
            p.vel = XMFLOAT3(e.vel.x * 0.35f + (Random() - 0.5f) * 3.0f, 0.6f + Random() * 1.2f,
                             e.vel.z * 0.35f + (Random() - 0.5f) * 3.0f);
            p.age = 0.0f;
            p.life = 1.3f + Random() * 0.9f;
            p.size = 0.45f + Random() * 0.35f;
            p.alpha = 0.18f + 0.32f * e.strength;
            p.spin = Random() * 6.2832f;
            particles_.push_back(p);
        }
    }
}

void SmokeParticles::Build(OverlayFrame& out, const XMFLOAT3& eye, const XMFLOAT3& target) const
{
    if (particles_.empty()) return;
    const XMVECTOR e = XMLoadFloat3(&eye);
    const XMVECTOR fwd = XMVector3Normalize(XMLoadFloat3(&target) - e);
    const XMVECTOR right = XMVector3Normalize(XMVector3Cross(XMVectorSet(0, 1, 0, 0), fwd));
    const XMVECTOR up = XMVector3Cross(fwd, right);

    std::vector<std::pair<float, size_t>> order;
    order.reserve(particles_.size());
    for (size_t i = 0; i < particles_.size(); ++i)
        order.push_back({XMVectorGetX(XMVector3Dot(XMLoadFloat3(&particles_[i].pos) - e, fwd)), i});
    std::sort(order.begin(), order.end(), [](const auto& a, const auto& b) { return a.first > b.first; });

    for (const auto& o : order)
    {
        if (o.first < 0.3f) continue; // behind the camera
        const Particle& p = particles_[o.second];
        const float life01 = p.age / p.life;
        const float fade = std::pow(1.0f - life01, 1.5f) * std::min(1.0f, p.age / 0.08f);
        const XMFLOAT4 c(0.84f * tint.x, 0.84f * tint.y, 0.86f * tint.z, p.alpha * fade * tint.w);
        const float cs = std::cos(p.spin + p.age * 0.6f) * p.size, sn = std::sin(p.spin + p.age * 0.6f) * p.size;
        const XMVECTOR ax = XMVectorScale(right, cs) + XMVectorScale(up, sn);
        const XMVECTOR ay = XMVectorScale(right, -sn) + XMVectorScale(up, cs);
        const XMVECTOR centre = XMLoadFloat3(&p.pos);
        OverlayVertex v[4];
        const float cx[4] = {-1, 1, -1, 1}, cy[4] = {1, 1, -1, -1};
        for (int k = 0; k < 4; ++k)
        {
            XMStoreFloat3(&v[k].pos, centre + XMVectorScale(ax, cx[k]) + XMVectorScale(ay, cy[k]));
            v[k].uv = XMFLOAT2(cx[k], cy[k]);
            v[k].color = c;
        }
        out.particles.insert(out.particles.end(), {v[0], v[1], v[2], v[1], v[3], v[2]});
    }
}
