#include "S1FrontView.h"

#include "Common.h"
#include "MenuView.h"
#include "MenuPointer.h"
#include "Overlay.h"
#include "Renderer.h"
#include "S1Profile.h"
#include "S1Replay.h"
#include "S1Select.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>

using namespace DirectX;

namespace
{
// Vertex z of the overlay shader's palette-ramp mode (shaders/Overlay.hlsl PSHud).
constexpr float kRampMode = 1000.0f;

// The track palette and the colour of the credit lines (ATTRH glyph shades through ramp 2: measured,
// mean error 3-5 / 255 on three lines of the original's screens).
constexpr const char* kTrackPalette = "MAP1.COL";
constexpr int kCreditColour = 2;
// The main page: its picture's palette; the chosen item in the grey-to-white ramp, the others in the
// blue ramp of the page (the original's cubes show their bright front or their dim blue back).
constexpr const char* kPagePalette = "MENU1H.PCX";
constexpr int kChosenColour = 15, kOtherColour = 10;
// Main page layout (nav_01_main_menu): logo sprites, the rows' centres, the letter-cube pitch.
constexpr float kPageLogoX = 86.0f, kPageLogoY = 0.0f, kPageBandX = 0.0f, kPageBandY = 32.0f;
constexpr float kRowY0 = 142.0f, kRowPitch = 48.75f, kLetterPitch = 40.0f, kRowScale = 0.75f;
// NETWORK NOT FOUND (measured on the original's screen: MENUH.FNT/0 at y 380, centred on x 320, ramp 2 of the page).
constexpr float kNotFoundY = 380.0f, kNotFoundCentre = 320.0f;
constexpr int kNotFoundColour = 2;
// ENTER YOUR NAME and TRACK SELECTION (increment 4a, measured on the original's screens, frame units): the title in
// MENUH.FNT/3 centred on x 320 at the top; the name's three letters in MENUH.FNT/2, each centred in its cell of a
// fixed 45-unit pitch (the first cell's centre at x 284), the dash ('-' of the same font) under the position being
// entered; the track's name in MENUH.FNT/2 centred low on the screen; the blue arrows (MENUH.SPR/0 left, /1 right) at
// the screen's sides. Every word through ramp 2 of the screen's own palette (MENU2H, MENU3H).
constexpr float kTitleY = 4.0f; // 3 in increment 4a (screenshots); 4 on the exact displayed frames (increment 4b)
constexpr float kNameY = 152.0f, kNameX0 = 284.0f, kNamePitch = 45.0f, kDashY = 177.0f;
constexpr float kTrackNameY = 324.0f; // 323 in increment 4a; 324 on the exact displayed frames (increment 4b)
constexpr float kArrowY = 200.0f, kRightArrowInset = 640.0f - 477.0f, kLeftArrowInset = 17.0f;
constexpr int kSelectColour = 2;
// CAR SELECTION (increment 4b, measured on the original's displayed frames under DOSBox, frame units): the title and
// the arrows as on the track row (the same places); the car's name in MENUH.FNT/0 centred under the title; AUTOMATIC /
// MANUAL TRANSMISSION in MENUH.FNT/0 centred under the car; MAX SPEED, GRIP and ACCELERATION in MENUH.FNT/1 at x 161,
// 18 rows apart; the speed and "KMH" at x 353; the 5-step bars (MENUH.SPR/4-8 GRIP, /9-13 ACCELERATION: the value's
// lit steps) at x 352 on the GRIP and ACCELERATION rows; every word through ramp 2 of MENU4H's palette.
constexpr float kCarNameY = 66.0f, kTransmissionY = 290.0f;
constexpr float kStatsX = 161.0f, kMaxSpeedY = 330.0f, kGripY = 348.0f, kAccelY = 366.0f, kSpeedX = 353.0f;
constexpr float kBarX = 352.0f, kGripBarY = 350.0f, kAccelBarY = 368.0f;
constexpr const char* kSpeedUnit = "KMH"; // the original's unit after MAX SPEED (its program's word: no data file holds it)
// LOADING (increment 4b): the word in MENUH.FNT/3 centred on the track's picture, through ramp 0 of its palette.
constexpr float kLoadingY = 160.0f;
constexpr int kLoadingColour = 0;

void Quad(std::vector<OverlayVertex>& v, float x0, float y0, float x1, float y1, float u0, float v0, float u1, float v1,
          XMFLOAT4 c, float effect = 0.0f)
{
    const OverlayVertex a = {{x0, y0, effect}, {u0, v0}, c};
    const OverlayVertex b = {{x1, y0, effect}, {u1, v0}, c};
    const OverlayVertex d = {{x0, y1, effect}, {u0, v1}, c};
    const OverlayVertex e = {{x1, y1, effect}, {u1, v1}, c};
    v.insert(v.end(), {a, b, d, b, e, d});
}

// Kind of a texel of a logo band's edge column: transparent, a light or a dark line colour (neutral),
// or a colour of the letters.
enum class EdgeKind { Clear, Light, Dark, Colour };
EdgeKind Classify(const uint8_t* p)
{
    const int lo = std::min({p[0], p[1], p[2]}), hi = std::max({p[0], p[1], p[2]});
    if (p[3] < 60) return EdgeKind::Clear;
    if (lo > 170 && hi - lo < 80) return EdgeKind::Light;
    if (hi < 90) return EdgeKind::Dark;
    return EdgeKind::Colour;
}

// The speed lines of a logo band (light lines with their dark companions) cross it from edge to edge;
// the big letters behind them are cut by the edges and carry slices of their own. A row continues past
// the band when both edge columns show a line there and, in at least one of them, the line borders
// transparency (a letter slice is bordered by the letter's colour on both sides). The rows next to a
// continued line keep their partly transparent texels (the line's antialiased edge). out: per row,
// whether it continues (owner decision 2: the speed lines go on to the real screen edges).
std::vector<bool> ContinuedRows(const std::vector<uint8_t>& atlas, unsigned atlasW, const FrontEndSprite& b)
{
    const int h = b.ah;
    std::vector<EdgeKind> k[2];
    for (int side = 0; side < 2; ++side)
    {
        const unsigned col = unsigned(b.ax + (side == 0 ? 1 : b.aw - 2)); // inside the outermost original pixel
        for (int y = 0; y < h; ++y) k[side].push_back(Classify(&atlas[(size_t(b.ay + y) * atlasW + col) * 4]));
    }
    auto line = [](EdgeKind e) { return e == EdgeKind::Light || e == EdgeKind::Dark; };
    std::vector<bool> keep(size_t(h), false);
    for (int y0 = 0; y0 < h;)
    {
        int y1 = y0;
        if (!line(k[0][size_t(y0)]) || !line(k[1][size_t(y0)]))
        {
            ++y0;
            continue;
        }
        while (y1 + 1 < h && line(k[0][size_t(y1 + 1)]) && line(k[1][size_t(y1 + 1)])) ++y1;
        bool free = false;
        for (int side = 0; side < 2; ++side)
        {
            const EdgeKind above = y0 > 0 ? k[side][size_t(y0 - 1)] : EdgeKind::Clear;
            const EdgeKind below = y1 + 1 < h ? k[side][size_t(y1 + 1)] : EdgeKind::Clear;
            free = free || above == EdgeKind::Clear || below == EdgeKind::Clear;
        }
        if (free)
            for (int y = std::max(0, y0 - 1); y <= std::min(h - 1, y1 + 1); ++y) keep[size_t(y)] = true;
        y0 = y1 + 1;
    }
    return keep;
}
} // namespace

bool S1FrontView::Prepare(const FrontEndPack& pack, bool picture, std::string* error, const char* pictureName)
{
    pack_ = &pack;
    champWords_ = pack.TextLines("CHAMP.TXT");
    const auto menu = pack.TextLines("MENU.TXT");
    careerPrompt_ = menu.size() > 56 ? menu[56] : std::string();
    attract_ = pack.Font("ATTRH.FNT/0");
    menuFont_ = pack.Font("MENUH.FNT/2"); // the face nearest the letter cubes; else the bank's first
    smallFont_ = pack.Font("MENUH.FNT/0");
    for (const FrontEndFont& f : pack.Fonts())
        if (!menuFont_ && f.name.rfind("MENUH.FNT/", 0) == 0) menuFont_ = &f;
    trackPalette_ = pack.PaletteIndex(kTrackPalette);
    pagePalette_ = pack.PaletteIndex(kPagePalette);
    if (!attract_ || !menuFont_ || trackPalette_ < 0 || pagePalette_ < 0)
    {
        if (error) *error = "the pack lacks the attract or menu font or their palettes";
        return false;
    }
    titleFont_ = pack.Font("MENUH.FNT/3");
    if (!titleFont_) titleFont_ = menuFont_;
    namePalette_ = pack.PaletteIndex("MENU2H.PCX");
    rowPalette_ = pack.PaletteIndex("MENU3H.PCX");
    carPalette_ = pack.PaletteIndex("MENU4H.PCX");
    if (namePalette_ < 0) namePalette_ = pagePalette_;
    if (rowPalette_ < 0) rowPalette_ = pagePalette_;
    if (carPalette_ < 0) carPalette_ = pagePalette_;
    smallerFont_ = pack.Font("MENUH.FNT/1");
    if (!smallerFont_) smallerFont_ = smallFont_;
    // The race screen's art (increment 5a; packs of the recipes before v9 / CPU v10 have none).
    raceFont_ = pack.Font("GAMEH.FNT/0");
    for (int k = 0; k < 4; ++k) lights_[k] = pack.Sprite("GAMEH.SPR/" + std::to_string(k));
    if (!pack.LoadAtlas(atlas_, atlasW_, atlasH_, error)) return false;
    bands_[0] = pack.Sprite("LOGOH.SPR/2");
    bands_[1] = pack.Sprite("MENUH.SPR/14");
    stripsH_ = 0;
    for (const FrontEndSprite* b : bands_)
        if (b) stripsH_ = std::max(stripsH_, unsigned(b->ah));
    strips_.assign(size_t(8 * kStripW) * std::max(1u, stripsH_) * 4, 0);
    for (int band = 0; band < 2; ++band)
    {
        const FrontEndSprite* b = bands_[band];
        if (!b || b->aw < 4 || unsigned(b->ax + b->aw) > atlasW_ || unsigned(b->ay + b->ah) > atlasH_) continue;
        const std::vector<bool> keep = ContinuedRows(atlas_, atlasW_, *b);
        for (int side = 0; side < 2; ++side)
        {
            const unsigned col = unsigned(b->ax + (side == 0 ? 1 : b->aw - 2));
            const unsigned x0 = unsigned(band * 2 + side) * 2 * kStripW;
            for (int y = 0; y < b->ah; ++y)
            {
                uint8_t t[4] = {0, 0, 0, 0};
                const uint8_t* p = &atlas_[(size_t(b->ay + y) * atlasW_ + col) * 4];
                if (keep[size_t(y)] && Classify(p) != EdgeKind::Colour) std::memcpy(t, p, 4);
                for (unsigned x = 0; x < kStripW; ++x) std::memcpy(&strips_[(size_t(y) * 8 * kStripW + x0 + x) * 4], t, 4);
            }
        }
    }
    if (picture)
    {
        const char* const name = pictureName ? pictureName : "MENU1H.PCX";
        const FrontEndPicture* pic = pack.Picture(name);
        if (!pic)
        {
            if (error) *error = std::string("the pack has no ") + name + " picture";
            return false;
        }
        if (!pack.LoadPicture(*pic, picture_, pictureW_, pictureH_, extension_, extensionW_, extensionH_, error)) return false;
        extensionTexels_ = pic->extensionTexels;
    }
    return true;
}

bool S1FrontView::MergeInto(FontAtlas& font)
{
    if (!pack_ || atlas_.empty() || font.rgba.empty()) return false;
    const unsigned palettes = unsigned(pack_->Palettes().size());
    const unsigned W = std::max({font.width, atlasW_, pictureW_, extensionW_, 256u, 8 * kStripW});
    atlasY_ = font.height;
    stripsY_ = atlasY_ + atlasH_ + 2;
    rampY_ = stripsY_ + stripsH_ + 2;
    pictureY_ = rampY_ + palettes + 2;
    extensionY_ = pictureY_ + pictureH_ + (pictureH_ ? 2 : 0);
    const unsigned H = extensionY_ + extensionH_;
    if (W > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION || H > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION)
    {
        LogWarn("[s1-front] overlay texture too large (%ux%u)", W, H);
        return false;
    }
    std::vector<uint8_t> merged(size_t(W) * H * 4, 0);
    auto blit = [&](const std::vector<uint8_t>& src, unsigned w, unsigned h, unsigned y0, bool opaque) {
        for (unsigned y = 0; y < h; ++y)
        {
            uint8_t* d = &merged[(size_t(y0) + y) * W * 4];
            std::memcpy(d, &src[size_t(y) * w * 4], size_t(w) * 4);
            if (opaque)
                for (unsigned x = 0; x < w; ++x) d[x * 4 + 3] = 255;
        }
    };
    blit(font.rgba, font.width, font.height, 0, false);
    blit(atlas_, atlasW_, atlasH_, atlasY_, false);
    if (stripsH_) blit(strips_, 8 * kStripW, stripsH_, stripsY_, false);
    for (unsigned p = 0; p < palettes; ++p)
        for (unsigned i = 0; i < 256; ++i)
        {
            uint8_t* t = &merged[(size_t(rampY_ + p) * W + i) * 4];
            std::memcpy(t, &pack_->Palettes()[p].rgb[i * 3], 3);
            t[3] = 255;
        }
    if (!picture_.empty()) blit(picture_, pictureW_, pictureH_, pictureY_, true);
    if (!extension_.empty()) blit(extension_, extensionW_, extensionH_, extensionY_, true);
    // The glyphs merged before keep their texels: only their uv follow the new size.
    const float ku = float(font.width) / float(W), kv = float(font.height) / float(H);
    for (FontAtlas::Glyph& g : font.glyphs) g.u0 *= ku, g.u1 *= ku, g.v0 *= kv, g.v1 *= kv;
    for (FontAtlas::Glyph& g : font.extra) g.u0 *= ku, g.u1 *= ku, g.v0 *= kv, g.v1 *= kv;
    font.rgba.swap(merged);
    font.width = W;
    font.height = H;
    atlas_.clear();
    atlas_.shrink_to_fit();
    picture_.clear();
    picture_.shrink_to_fit();
    merged_ = true;
    LogInfo("[s1-front] overlay texture %ux%u: HD atlas %ux%u, band strips %u rows, %u palette ramps, picture %ux%u + "
            "extension %ux%u",
            W, H, atlasW_, atlasH_, stripsH_, palettes, pictureW_, pictureH_, extensionW_, extensionH_);
    return true;
}

S1FrontView::Region S1FrontView::Rect(unsigned x, unsigned y, unsigned w, unsigned h) const
{
    Region r;
    r.u0 = float(x) / float(texW_);
    r.u1 = float(x + w) / float(texW_);
    r.v0 = float(y) / float(texH_);
    r.v1 = float(y + h) / float(texH_);
    return r;
}

void S1FrontView::Sprite(OverlayFrame& out, const FrontEndSprite& s, float fx, float fy, const S1Frame& f, float alpha) const
{
    const Region r = Rect(unsigned(s.ax), atlasY_ + unsigned(s.ay), unsigned(s.aw), unsigned(s.ah));
    Quad(out.hud, f.X(fx), f.Y(fy), f.X(fx + float(s.w)), f.Y(fy + float(s.h)), r.u0, r.v0, r.u1, r.v1,
         XMFLOAT4(1, 1, 1, alpha));
}

void S1FrontView::Band(OverlayFrame& out, const FrontEndSprite& s, int strip, float fx, float fy, float restX, const S1Frame& f) const
{
    // Strips: as wide as the screen leaves at rest on each side; they travel with the band.
    const float leftW = restX - f.left, rightW = f.right - (restX + float(s.w));
    const float v0 = float(stripsY_) / float(texH_), v1 = float(stripsY_ + unsigned(s.ah)) / float(texH_);
    const XMFLOAT4 white(1, 1, 1, 1);
    if (leftW > 0.01f && stripsH_)
    {
        const float u = (float(unsigned(strip * 2) * 2 * kStripW) + 0.5f * float(kStripW)) / float(texW_);
        Quad(out.hud, f.X(fx - leftW), f.Y(fy), f.X(fx), f.Y(fy + float(s.h)), u, v0, u, v1, white);
    }
    if (rightW > 0.01f && stripsH_)
    {
        const float u = (float(unsigned(strip * 2 + 1) * 2 * kStripW) + 0.5f * float(kStripW)) / float(texW_);
        Quad(out.hud, f.X(fx + float(s.w)), f.Y(fy), f.X(fx + float(s.w) + rightW), f.Y(fy + float(s.h)), u, v0, u, v1, white);
    }
    Sprite(out, s, fx, fy, f);
}

float S1FrontView::Text(OverlayFrame& out, const FrontEndFont& font, int palette, int colour, const std::string& text, float fx,
                        float fy, float scale, const S1Frame& f, float alpha) const
{
    // Ramp mode: colour = (u of the ramp's first entry, v of the palette's row, u per shade, alpha).
    const XMFLOAT4 ramp((float(colour * 16) + 0.5f) / float(texW_), (float(rampY_ + unsigned(palette)) + 0.5f) / float(texH_),
                        1.0f / float(texW_), alpha);
    float x = fx;
    for (unsigned char c : text)
    {
        const FrontEndGlyph* g = font.Find(c);
        if (!g) continue;
        if (g->aw > 0)
        {
            const Region r = Rect(unsigned(g->ax), atlasY_ + unsigned(g->ay), unsigned(g->aw), unsigned(g->ah));
            Quad(out.hud, f.X(x), f.Y(fy), f.X(x + float(g->width) * scale), f.Y(fy + float(font.height) * scale), r.u0, r.v0,
                 r.u1, r.v1, ramp, kRampMode);
        }
        x += float(font.Advance(c)) * scale;
    }
    return x;
}

float S1FrontView::LineWidth(const std::string& text) const
{
    if (!attract_) return 0.0f;
    float w = 0.0f;
    bool any = false;
    for (unsigned char c : text)
        if (attract_->Find(c))
        {
            w += float(attract_->Advance(c));
            any = true;
        }
    return any ? w - float(attract_->spacing) : 0.0f;
}

void S1FrontView::BuildIntro(OverlayFrame& out, const FontAtlas& font, const S1IntroFrame& frame,
                             const std::vector<S1CreditBlock>& blocks, unsigned width, unsigned height) const
{
    if (!merged_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    static const char* const kLogoSprites[] = {"LOGOH.SPR/0", "LOGOH.SPR/1", "LOGOH.SPR/2"};
    for (const S1IntroFrame::Logo& l : frame.logos)
    {
        const FrontEndSprite* s = pack_->Sprite(kLogoSprites[int(l.which)]);
        if (!s) continue;
        const float restX = s1intro::LogoX(s->w), y = s1intro::LogoY(l.which);
        if (l.which == S1Logo::Screamer && s == bands_[0])
        {
            // The band and its speed-line extensions travel as one piece.
            const float right = std::max(f.right, restX + float(s->w));
            Band(out, *s, 0, s1intro::LogoSlideX(restX, right, l.in, l.out, f), y, restX, f);
        }
        else
            Sprite(out, *s, s1intro::LogoSlideX(restX, restX + float(s->w), l.in, l.out, f), y, f);
    }
    for (const S1IntroFrame::Element& e : frame.blocks)
    {
        if (e.block < 0 || size_t(e.block) >= blocks.size()) continue;
        const S1CreditBlock& b = blocks[size_t(e.block)];
        float minX = 1e9f, maxRight = -1e9f;
        std::vector<float> rest(b.lines.size());
        for (size_t i = 0; i < b.lines.size(); ++i)
        {
            const float w = LineWidth(b.lines[i].text);
            rest[i] = 320.0f - 0.5f * w;
            minX = std::min(minX, rest[i]);
            maxRight = std::max(maxRight, rest[i] + w);
        }
        for (size_t i = 0; i < b.lines.size(); ++i)
            Text(out, *attract_, trackPalette_, kCreditColour, b.lines[i].text, s1intro::LineX(rest[i], e.in, e.out, minX, maxRight, f),
                 float(b.lines[i].row) * s1intro::kLinePitch, 1.0f, f);
    }
}

void S1FrontView::Picture(OverlayFrame& out, const S1Frame& f) const
{
    if (!pictureW_ || !extensionW_) return;
    const XMFLOAT4 white(1, 1, 1, 1);
    const Region core = Rect(0, pictureY_, pictureW_, pictureH_);
    Quad(out.hud, f.X(0.0f), f.Y(0.0f), f.X(640.0f), f.Y(400.0f), core.u0, core.v0, core.u1, core.v1, white);
    // Side extensions (original resolution, one texel per frame unit): the left band's outer edge is
    // its column 0, its seam column T; the right band's seam is column T, its outer edge 2T.
    const float T = float(extensionTexels_);
    const float ev0 = float(extensionY_) / float(texH_), ev1 = float(extensionY_ + extensionH_) / float(texH_);
    auto U = [&](float col) { return col / float(texW_); };
    if (f.left < 0.0f)
    {
        const float a = std::max(f.left, -T);
        Quad(out.hud, f.X(a), f.Y(0.0f), f.X(0.0f), f.Y(400.0f), U(T + a), ev0, U(T), ev1, white);
        if (f.left < -T) // past the extension (wider than its maximum aspect): its outer column
            Quad(out.hud, f.X(f.left), f.Y(0.0f), f.X(a), f.Y(400.0f), U(0.5f), ev0, U(0.5f), ev1, white);
    }
    if (f.right > 640.0f)
    {
        const float b = std::min(f.right, 640.0f + T);
        Quad(out.hud, f.X(640.0f), f.Y(0.0f), f.X(b), f.Y(400.0f), U(T), ev0, U(T + (b - 640.0f)), ev1, white);
        if (f.right > 640.0f + T)
            Quad(out.hud, f.X(b), f.Y(0.0f), f.X(f.right), f.Y(400.0f), U(2.0f * T - 0.5f), ev0, U(2.0f * T - 0.5f), ev1, white);
    }
}

void S1FrontView::BuildMainPage(OverlayFrame& out, const FontAtlas& font, const std::vector<PageRow>& rows, int focus,
                                const std::string& hint, unsigned width, unsigned height, MenuPointer* pointer) const
{
    if (!merged_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    Picture(out, f);
    if (const FrontEndSprite* logo = pack_->Sprite("MENUH.SPR/15")) Sprite(out, *logo, kPageLogoX, kPageLogoY, f);
    if (bands_[1]) Band(out, *bands_[1], 1, kPageBandX, kPageBandY, kPageBandX, f);
    // The items as flat text on the letter cubes' grid (the 3D cube scene is a later increment).
    for (size_t i = 0; i < rows.size(); ++i)
    {
        const std::string& label = rows[i].label;
        const float cy = kRowY0 + kRowPitch * float(i);
        const float top = cy - 0.5f * float(menuFont_->height) * kRowScale;
        const float x0 = 320.0f - 0.5f * kLetterPitch * float(label.size());
        const int colour = int(i) == focus ? kChosenColour : kOtherColour;
        const float alpha = rows[i].enabled ? 1.0f : 0.45f;
        if (pointer && rows[i].enabled)
            pointer->Add(f.X(x0), f.Y(cy - 0.5f * kRowPitch), f.X(640.0f - x0), f.Y(cy + 0.5f * kRowPitch),
                         MenuAction::Click, int(i));
        for (size_t k = 0; k < label.size(); ++k)
        {
            const FrontEndGlyph* g = menuFont_->Find(static_cast<unsigned char>(label[k]));
            if (!g || g->aw == 0) continue;
            const float gx = x0 + kLetterPitch * float(k) + 0.5f * (kLetterPitch - float(g->width) * kRowScale);
            Text(out, *menuFont_, pagePalette_, colour, std::string(1, label[k]), gx, top, kRowScale, f, alpha);
        }
    }
    Hint(out, font, hint, width, height);
}

void S1FrontView::Hint(OverlayFrame& out, const FontAtlas& font, const std::string& hint, unsigned width, unsigned height) const
{
    if (hint.empty()) return; // the remaster's own words, in the system font, small at the bottom
    const float s = float(height) / 2300.0f;
    float w = 0.0f;
    for (char c : hint) w += font.Get(c).advance * s;
    float x = 0.5f * (float(width) - w);
    const float y = float(height) - (font.lineHeight + 22.0f) * s;
    for (char c : hint)
    {
        const FontAtlas::Glyph& g = font.Get(c);
        if (c != ' ')
        {
            Quad(out.hud, x, y, x + g.w * s, y + g.h * s, g.u0, g.v0, g.u1, g.v1, XMFLOAT4(0, 0, 0, 0.8f), -3.0f);
            Quad(out.hud, x, y, x + g.w * s, y + g.h * s, g.u0, g.v0, g.u1, g.v1, XMFLOAT4(0.82f, 0.88f, 1.0f, 0.9f));
        }
        x += g.advance * s;
    }
}

void S1FrontView::BuildMenu(OverlayFrame& out, const FontAtlas& font, const S1MenuFrame& frame, const std::string& notFound,
                            const std::string& hint, unsigned width, unsigned height) const
{
    if (!merged_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    // The logos: in from the real left edge at 700 and 1400 units/s, both at rest 1.063 s after the page opened.
    if (const FrontEndSprite* logo = pack_->Sprite("MENUH.SPR/15"))
        Sprite(out, *logo, S1MenuModel::LogoX(0, frame.logoTime, f.left, float(logo->w)), s1scene::kLogoRestY[0], f);
    if (bands_[1])
    {
        const float rest = s1scene::kLogoRestX[1];
        const float right = std::max(f.right, rest + float(bands_[1]->w)); // the band and its strips to the right edge
        Band(out, *bands_[1], 1, S1MenuModel::LogoX(1, frame.logoTime, f.left, right - rest), s1scene::kLogoRestY[1], rest, f);
    }
    if (frame.notFound && smallFont_ && !notFound.empty())
    {
        float w = 0.0f;
        for (unsigned char c : notFound) w += float(smallFont_->Advance(c));
        w -= float(smallFont_->spacing);
        Text(out, *smallFont_, pagePalette_, kNotFoundColour, notFound, kNotFoundCentre - 0.5f * w, kNotFoundY, 1.0f, f);
    }
    Hint(out, font, hint, width, height);
}

void S1FrontView::BuildPicture(OverlayFrame& out, const FontAtlas& font, unsigned width, unsigned height) const
{
    if (!merged_) return;
    texW_ = font.width;
    texH_ = font.height;
    Picture(out, S1Frame::For(width, height));
}

void S1FrontView::BuildLoading(OverlayFrame& out, const FontAtlas& font, int track, const std::string& word, unsigned width,
                               unsigned height) const
{
    if (!merged_) return;
    texW_ = font.width;
    texH_ = font.height;
    Picture(out, S1Frame::For(width, height));
    SelectLayer l;
    l.screen = 5;
    l.loadingTrack = S1ForwardTrack(track);
    l.title = word;
    BuildSelect(out, font, l, "", width, height);
}

// ---- Screamer 1's NORMAL GAME race (S1-072 increment 5a) ----------------------------------------------------------

// The start lights (measured on the original's displayed frames: GAMEH.SPR/0-3 at (240, 108), the sprite's own offset 0).
constexpr float kLightsX = 240.0f, kLightsY = 108.0f;

void S1FrontView::RaceLine(OverlayFrame& out, const std::string& text, float y, int ramp, const S1Frame& f) const
{
    if (!raceFont_ || text.empty()) return;
    // The race screen draws each glyph one pixel right of its cell (measured: the lines' ink matched exactly so).
    Text(out, *raceFont_, trackPalette_, ramp, text, S1CentredX(Width(*raceFont_, text)) + 1.0f, y, 1.0f, f);
}

void S1FrontView::BuildStereo(OverlayFrame& out, const FontAtlas& font, const S1Stereo& panel,
                              unsigned width, unsigned height) const
{
    if (!merged_ || !raceFont_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    const auto& white = font.Get(char(127));
    const float u = (white.u0 + white.u1) * 0.5f, v = (white.v0 + white.v1) * 0.5f;
    const XMFLOAT4 red(1.0f, 0.15f, 0.08f, 1.0f);
    auto bar = [&](float x, float y, float w, float h, XMFLOAT4 colour) {
        Quad(out.hud, f.X(x), f.Y(y), f.X(x+w), f.Y(y+h), u, v, u, v, colour);
    };
    for (int i = 0; i < s1race::kDarkenSteps; ++i)
        Quad(out.hud, 0, 0, float(width), float(height), u, v, u, v, XMFLOAT4(0, 0, 0, 1-s1race::kDarken));
    auto label = [&](const std::string& text, float x, float y, float scale, bool bright) {
        Text(out, *raceFont_, trackPalette_, bright ? s1race::kLitRamp : s1race::kDimRamp, text, x, y, scale, f);
    };
    if (const auto* art = pack_->Sprite("CDFRONTH.PKC"))
    {
        Sprite(out, *art, 0, 0, f);
        constexpr int sprites[] = {7, 8, 9, 10, 57, 58, 61};
        constexpr int left[] = {117, 165, 225, 273, 333, 333, 434};
        if (const auto* b = pack_->Sprite("GAMEH.SPR/" + std::to_string(sprites[panel.focus])))
            Sprite(out, *b, float(left[panel.focus]), panel.focus < 4 ? 194.0f : 196.0f, f);
    }
    else
    {
        // Earlier packs still expose every control without a regenerated atlas.
        bar(55, 80, 530, 152, XMFLOAT4(0.06f, 0.07f, 0.085f, 0.97f));
        label("RACE AUDIO", 116, 91, 0.48f, true);
        constexpr const char* names[] = {"PLAY", "OUT", "PREV", "NEXT", "VOL-", "VOL+", "MODE"};
        for (int i = 0; i < S1Stereo::Count; ++i)
            label(names[i], float(S1Stereo::x[i]-19), 201, 0.25f, panel.focus == i);
    }
    bar(float(S1Stereo::x[panel.focus]-18), 226, 36, 2, red);
    const bool lit = int(panel.elapsed * 3.0) % 2 == 0;
    if (panel.numbers.empty() || panel.ejected)
        label(panel.ejected ? "EJECT" : "NO TRACK", 136, 136, 0.39f, true);
    else
    {
        const int start = (panel.selected / 8) * 8;
        for (int n = start; n < std::min(int(panel.numbers.size()), start + 8); ++n)
            if (n != panel.selected || lit)
                label(std::to_string(panel.numbers[n]), 133.0f + (n-start)*32, 136, 0.34f, n == panel.selected);
    }
    constexpr const char* bus[] = {"CD", "FX", "FM"};
    for (int i = 0; i < 3; ++i)
    {
        const float x = 132.0f + 89 * i;
        label(bus[i], x, 162, 0.27f, panel.channel == i);
        for (int k = 0; k < 20; ++k)
            bar(x + 26 + k * 2.8f, 164, 2, 10, k*5 < panel.levels[i] ? red : XMFLOAT4(.18f,.12f,.1f,1));
        if (panel.channel == i) bar(x, 179, 80, 1, red);
    }
    Hint(out, font, "LEFT / RIGHT   SELECT     ENTER   USE     UP / DOWN   VOLUME     ESC   RETURN", width, height);
}

void S1FrontView::BuildRaceLights(OverlayFrame& out, const FontAtlas& font, int sprite, unsigned width, unsigned height) const
{
    if (!merged_ || sprite < 0 || sprite > 3 || !lights_[sprite]) return;
    texW_ = font.width;
    texH_ = font.height;
    const FrontEndSprite& s = *lights_[sprite];
    Sprite(out, s, kLightsX + float(s.dx), kLightsY + float(s.dy), S1Frame::For(width, height));
}

void S1FrontView::BuildEndScreen(OverlayFrame& out, const FontAtlas& font, const std::vector<S1EndLine>& lines, unsigned width,
                                 unsigned height) const
{
    if (!merged_ || !raceFont_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    for (const S1EndLine& l : lines) RaceLine(out, l.text, l.y, s1race::kLitRamp, f);
}

void S1FrontView::BuildReplayMark(OverlayFrame& out, const FontAtlas& font, unsigned width, unsigned height) const
{
    if (!merged_ || !raceFont_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    // A corner group (owner decision 2): from the real left screen edge; the glyph one unit right of its cell (measured).
    Text(out, *raceFont_, trackPalette_, s1replay::kMarkRamp, s1replay::kMark, f.left + s1replay::kMarkX + 1.0f, s1replay::kMarkY,
         1.0f, f);
}

void S1FrontView::BuildPlayAgain(OverlayFrame& out, const FontAtlas& font, const std::vector<std::string>& words,
                                 const S1PlayAgain& q, unsigned width, unsigned height, MenuPointer* pointer) const
{
    if (!merged_) return;
    texW_ = font.width;
    texH_ = font.height;
    // The darkening: kDarkenSteps black quads of alpha 1 - kDarken over the whole screen, each a display-space multiply by
    // kDarken (the overlay is composed after tone mapping, as the radar window's darkening).
    const FontAtlas::Glyph& solid = font.Get(char(127));
    const float su = 0.5f * (solid.u0 + solid.u1), sv = 0.5f * (solid.v0 + solid.v1);
    for (int i = 0; i < s1race::kDarkenSteps; ++i)
        Quad(out.hud, 0.0f, 0.0f, float(width), float(height), su, sv, su, sv, XMFLOAT4(0.0f, 0.0f, 0.0f, 1.0f - s1race::kDarken));
    if (!raceFont_) return;
    const S1Frame f = S1Frame::For(width, height);
    auto word = [&](size_t i) { return i < words.size() ? words[i] : std::string(); };
    const bool yes = q.Chosen() == S1PlayAgain::Choice::Yes, lit = q.LitNow();
    RaceLine(out, word(s1race::kPlayAgain), s1race::kAskY, s1race::kLitRamp, f);
    RaceLine(out, word(s1race::kYes), s1race::kYesY, yes && lit ? s1race::kLitRamp : s1race::kDimRamp, f);
    RaceLine(out, word(s1race::kNo), s1race::kNoY, !yes && lit ? s1race::kLitRamp : s1race::kDimRamp, f);
    if (pointer && q.Asked() && !q.Leaving())
    {
        pointer->Enable();
        for (int i = 0; i < 2; ++i)
        {
            const float w = Width(*raceFont_, word(i == 0 ? s1race::kYes : s1race::kNo));
            const float x = S1CentredX(w), y = i == 0 ? s1race::kYesY : s1race::kNoY;
            pointer->Add(f.X(x), f.Y(y), f.X(x + w), f.Y(y + float(raceFont_->height)), MenuAction::Click, i);
        }
    }
}

// ---- VIEW RECORDS (S1-072 increment 5b) ----------------------------------------------------------------------------

void S1FrontView::RecordsLine(OverlayFrame& out, const FrontEndFont& font, int palette, int ramp, const std::string& text,
                              float y, bool fixed, const S1Frame& f) const
{
    if (text.empty()) return;
    int widest = 0;
    for (const FrontEndGlyph& g : font.glyphs) widest = std::max(widest, g.width);
    const float cell = float(widest + font.spacing);
    float advances = 0.0f;
    for (unsigned char c : text) advances += fixed ? cell : float(font.Advance(c));
    float x = S1CentredX(advances);
    for (unsigned char c : text)
    {
        const FrontEndGlyph* g = font.Find(c);
        if (fixed)
        {
            if (g && g->width > 0)
                Text(out, font, palette, ramp, std::string(1, char(c)), x + std::floor((cell - float(g->width) - 1.0f) * 0.5f) + 1.0f, y,
                     1.0f, f);
            x += cell;
        }
        else
        {
            if (g) Text(out, font, palette, ramp, std::string(1, char(c)), x + 1.0f, y, 1.0f, f);
            x += float(font.Advance(c));
        }
    }
}

void S1FrontView::BuildCareer(OverlayFrame& out, const FontAtlas& font, s1championship::Page page,
                              const s1championship::Progress& progress, bool prompt, unsigned width, unsigned height) const
{
    using namespace s1championship;
    if (!merged_ || !smallFont_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    const int pal = pack_->PaletteIndex("CHAMP" + std::to_string(s1championship::Picture(page, progress.league)) + "H.PCX");
    const int palette = pal >= 0 ? pal : pagePalette_;
    auto word = [&](size_t i) { return i < champWords_.size() ? champWords_[i] : std::string(); };
    auto centre = [&](const FrontEndFont& face, const std::string& text, int y, int ramp = 2) {
        float w = 0;
        for (unsigned char c : text) w += float(face.Advance(c));
        Text(out, face, palette, ramp, text, S1CentredX(w - 1) + 1, float(y), 1.0f, f);
    };
    if (page == Page::Standings)
    {
        const auto& solid = font.Get(char(127));
        const float u = (solid.u0 + solid.u1) * 0.5f, v = (solid.v0 + solid.v1) * 0.5f;
        for (int i = 0; i < s1recview::kBoxSteps; ++i)
            Quad(out.hud, f.X(32), f.Y(72), f.X(608), f.Y(344), u, v, u, v, XMFLOAT4(0, 0, 0, 1 - s1race::kDarken));
        centre(*menuFont_, word(12 + progress.league * 2), 4);
        auto at = [&](const std::string& text, int x, int y) {
            Text(out, *smallFont_, palette, 15, text, float(x), float(y), 1.0f, f);
        };
        auto cells = [&](const std::string& text, int x, int y) {
            for (unsigned char c : text)
            {
                at(std::string(1, char(c)), x + (20 - int(smallFont_->Advance(c))) / 2, y);
                x += 20;
            }
        };
        auto two = [](int value) { return std::to_string(100 + value % 100).substr(1); };
        at(word(2), 57, 96);
        at(word(0), 177, 96);
        at(word(4), 341, 96);
        at(word(6), 493, 96);
        for (int i = 0; i < kRounds; ++i)
        {
            const int y = 124 + i * 28;
            const Result* r = size_t(i) < progress.rows.size() ? &progress.rows[i] : nullptr;
            const int t = r ? r->hundredths : 0;
            at("-" + std::to_string(i + 1) + "-", 77, y);
            cells(r ? std::to_string(r->place) : "-", 177, y);
            cells(r ? two(t / 6000) + "." + two(t / 100 % 60) + "." + two(t) : "--.--.--", 281, y);
            cells(r ? std::to_string(r->Points()) : "-", 533, y);
        }
        at(word(10), 315, 300);
        at(":", 504, 300);
        cells(two(progress.Total()), 514, 300);
        centre(*smallFont_, word(8) + ":" + std::to_string(Rules(progress.league).target), 348, 15);
    }
    else if (page == Page::Complete)
    {
        centre(*menuFont_, word(50), 64);
        centre(*menuFont_, word(51), 102);
        centre(*menuFont_, word(55), 254);
        centre(*menuFont_, word(56), 292);
    }
    else if (page == Page::Lost || page == Page::Won)
    {
        const int first = page == Page::Lost ? 58 : 32 + 4 * progress.league;
        const int lines = page == Page::Won && progress.league == 2 ? 6 : 3;
        for (int i = 0; i < lines; ++i) centre(*menuFont_, word(first + i), 64 + 38 * i);
    }
    else
    {
        const int first = page == Page::Next ? 47 : 20 + progress.league * 3;
        centre(*titleFont_, word(first), 64);
        centre(*titleFont_, word(first + 1), 124);
    }
    if (prompt) centre(*smallFont_, careerPrompt_, 380);
}

void S1FrontView::BuildRecords(OverlayFrame& out, const FontAtlas& font, const RecordsLayer& l, const std::string& hint,
                               unsigned width, unsigned height, MenuPointer* pointer) const
{
    if (!merged_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    // The box: kBoxSteps black quads of alpha 1 - kDarken, each a display-space multiply by kDarken (as PLAY AGAIN?'s).
    const FontAtlas::Glyph& solid = font.Get(char(127));
    const float su = 0.5f * (solid.u0 + solid.u1), sv = 0.5f * (solid.v0 + solid.v1);
    for (int i = 0; i < s1recview::kBoxSteps; ++i)
        Quad(out.hud, f.X(s1recview::kBox[0]), f.Y(s1recview::kBox[1]), f.X(s1recview::kBox[2]), f.Y(s1recview::kBox[3]), su, sv,
             su, sv, XMFLOAT4(0.0f, 0.0f, 0.0f, 1.0f - s1race::kDarken));
    const int pal = pack_->PaletteIndex("LOAD" + std::to_string(std::clamp(l.track, 1, 6)) + "H.PCX");
    const int palette = pal >= 0 ? pal : pagePalette_;
    if (titleFont_) RecordsLine(out, *titleFont_, palette, s1recview::kTextRamp, l.title, s1recview::kTitleY, false, f);
    if (smallFont_)
    {
        RecordsLine(out, *smallFont_, palette, s1recview::kTextRamp, l.totalsHeading, s1recview::kTotalsY, false, f);
        RecordsLine(out, *smallFont_, palette, s1recview::kTextRamp, l.lapsHeading, s1recview::kLapsY, false, f);
    }
    if (smallerFont_)
    {
        int widest = 0;
        for (const auto& g : smallerFont_->glyphs) widest = std::max(widest, g.width);
        for (size_t i = 0; i < l.totals.size(); ++i)
        {
            const float top = s1recview::kTotalRowsY + s1recview::kRowPitch * float(i);
            const float w = float(widest + smallerFont_->spacing) * float(l.totals[i].size());
            const float x = S1CentredX(w);
            if (pointer) pointer->Add(f.X(x), f.Y(top), f.X(x + w), f.Y(top + s1recview::kRowPitch),
                                      MenuAction::Click, int(i));
            RecordsLine(out, *smallerFont_, palette, int(i) == l.chosen ? s1recview::kChosenRamp : s1recview::kTextRamp, l.totals[i],
                        top, true, f);
        }
        for (size_t i = 0; i < l.laps.size(); ++i)
            RecordsLine(out, *smallerFont_, palette, s1recview::kTextRamp, l.laps[i], s1recview::kLapRowsY + s1recview::kRowPitch * float(i),
                        true, f);
    }
    Hint(out, font, hint, width, height);
}

float S1FrontView::Width(const FrontEndFont& font, const std::string& text)
{
    float w = 0.0f;
    bool any = false;
    for (unsigned char c : text)
        if (font.Find(c))
        {
            w += float(font.Advance(c));
            any = true;
        }
    return any ? w - float(font.spacing) : 0.0f;
}

void S1FrontView::BuildSelect(OverlayFrame& out, const FontAtlas& font, const SelectLayer& s, const std::string& hint,
                              unsigned width, unsigned height, MenuPointer* pointer) const
{
    if (!merged_) return;
    texW_ = font.width;
    texH_ = font.height;
    const S1Frame f = S1Frame::For(width, height);
    if (s.screen == 5)
    {
        // LOADING over the track's picture (the scene's backdrop, or this view's picture in the race's first frames).
        const int pal = pack_->PaletteIndex("LOAD" + std::to_string(std::clamp(s.loadingTrack, 1, 6)) + "H.PCX");
        if (titleFont_ && !s.title.empty())
            Text(out, *titleFont_, pal >= 0 ? pal : pagePalette_, kLoadingColour, s.title,
                 320.0f - 0.5f * Width(*titleFont_, s.title), kLoadingY, 1.0f, f);
        Hint(out, font, hint, width, height);
        return;
    }
    const int palette = s.screen == 4 ? carPalette_ : s.screen == 3 ? rowPalette_ : namePalette_;
    if (titleFont_ && !s.title.empty())
        Text(out, *titleFont_, palette, kSelectColour, s.title, 320.0f - 0.5f * Width(*titleFont_, s.title), kTitleY, 1.0f, f);
    if (s.screen == 4)
    {
        // The car's name, its gearbox, its stats; the arrows towards the other cars (as on the track row).
        auto centred = [&](const FrontEndFont* font0, const std::string& t, float y, int colour) {
            if (font0 && !t.empty()) Text(out, *font0, palette, colour, t, 320.0f - 0.5f * Width(*font0, t), y, 1.0f, f);
        };
        centred(smallFont_, s.carName, kCarNameY, kSelectColour);
        centred(smallFont_, s.transmission, kTransmissionY, kSelectColour);
        if (smallerFont_)
        {
            const FrontEndFont& sf = *smallerFont_;
            if (!s.maxSpeedLabel.empty()) Text(out, sf, palette, kSelectColour, s.maxSpeedLabel, kStatsX, kMaxSpeedY, 1.0f, f);
            if (s.maxSpeed > 0)
                Text(out, sf, palette, kSelectColour, std::to_string(s.maxSpeed) + " " + kSpeedUnit, kSpeedX, kMaxSpeedY, 1.0f, f);
            if (!s.gripLabel.empty()) Text(out, sf, palette, kSelectColour, s.gripLabel, kStatsX, kGripY, 1.0f, f);
            if (!s.accelLabel.empty()) Text(out, sf, palette, kSelectColour, s.accelLabel, kStatsX, kAccelY, 1.0f, f);
        }
        if (s.grip >= 0 && s.grip <= 4)
            if (const FrontEndSprite* b = pack_->Sprite("MENUH.SPR/" + std::to_string(4 + s.grip))) Sprite(out, *b, kBarX, kGripBarY, f);
        if (s.accel >= 0 && s.accel <= 4)
            if (const FrontEndSprite* b = pack_->Sprite("MENUH.SPR/" + std::to_string(9 + s.accel))) Sprite(out, *b, kBarX, kAccelBarY, f);
    }
    else if (s.screen == 2)
    {
        // The name: each letter centred in its cell; the dash under the position being entered.
        for (size_t i = 0; i < s.name.size(); ++i)
        {
            const std::string ch(1, s.name[i]);
            const float cx = kNameX0 + kNamePitch * float(i);
            if (pointer)
                pointer->Add(f.X(cx - 0.5f * kNamePitch), f.Y(kNameY), f.X(cx + 0.5f * kNamePitch),
                             f.Y(kNameY + float(menuFont_->height)), MenuAction::Click, int(i));
            Text(out, *menuFont_, palette, kSelectColour, ch, cx - 0.5f * Width(*menuFont_, ch), kNameY, 1.0f, f);
        }
        if (s.position >= 0 && size_t(s.position) < s.name.size())
        {
            const float cx = kNameX0 + kNamePitch * float(s.position);
            Text(out, *menuFont_, palette, kSelectColour, "-", cx - 0.5f * Width(*menuFont_, "-"), kDashY, 1.0f, f);
        }
    }
    else
    {
        if (smallerFont_ && !s.trackNotice.empty())
            Text(out, *smallerFont_, palette, 2, s.trackNotice, 177.0f, 64.0f, 1.0f, f);
        if (!s.trackName.empty())
            Text(out, *menuFont_, palette, kSelectColour, s.trackName, 320.0f - 0.5f * Width(*menuFont_, s.trackName),
                 kTrackNameY, 1.0f, f);
    }
    if (s.screen == 3 || s.screen == 4)
    {
        // Keep the original insets from the real screen edges, including while a pressed arrow lights up.
        auto arrow = [&](const char* key, float x, MenuAction action) {
            if (const FrontEndSprite* a = pack_->Sprite(key))
            {
                Sprite(out, *a, x, kArrowY, f);
                if (pointer) pointer->Add(f.X(x), f.Y(kArrowY), f.X(x + float(a->w)), f.Y(kArrowY + float(a->h)), action);
            }
        };
        if (s.left) arrow(s.lit < 0 ? "MENUH.SPR/2" : "MENUH.SPR/0", f.left + kLeftArrowInset, MenuAction::Left);
        if (s.right) arrow(s.lit > 0 ? "MENUH.SPR/3" : "MENUH.SPR/1", f.right - kRightArrowInset, MenuAction::Right);
        const FrontEndFont* face = s.screen == 3 ? menuFont_ : smallFont_;
        if (pointer && face)
        {
            const float half = 0.5f * Width(*face, s.screen == 3 ? s.trackName : s.carName);
            const float top = s.screen == 3 ? kTrackNameY : kCarNameY;
            pointer->Add(f.X(320.0f - half), f.Y(top), f.X(320.0f + half), f.Y(top + float(face->height)), MenuAction::Accept);
        }
    }
    Hint(out, font, hint, width, height);
}

// ---- CPU previews -----------------------------------------------------------------------------

namespace
{
void Backdrop(std::vector<float>& img, unsigned w, unsigned h, const std::vector<uint8_t>& bg, unsigned bw, unsigned bh)
{
    for (unsigned y = 0; y < h; ++y)
        for (unsigned x = 0; x < w; ++x)
        {
            float* p = &img[(size_t(y) * w + x) * 3];
            if (!bg.empty())
            {
                // Scaled to cover, nearest (the 3D race behind the overlay).
                const float k = std::max(float(w) / float(bw), float(h) / float(bh));
                const float sx = (float(x) + 0.5f + (float(bw) * k - float(w)) * 0.5f) / k;
                const float sy = (float(y) + 0.5f + (float(bh) * k - float(h)) * 0.5f) / k;
                const size_t i = (size_t(std::clamp(int(sy), 0, int(bh) - 1)) * bw + size_t(std::clamp(int(sx), 0, int(bw) - 1))) * 4;
                for (int c = 0; c < 3; ++c) p[c] = bg[i + size_t(c)] / 255.0f;
            }
            else
            {
                // A neutral sky over a road: something behind the sprites' edges.
                const float v = float(y) / float(h);
                p[0] = v < 0.62f ? 0.30f + 0.25f * v : 0.22f;
                p[1] = v < 0.62f ? 0.42f + 0.25f * v : 0.23f;
                p[2] = v < 0.62f ? 0.66f + 0.10f * v : 0.24f;
            }
        }
}

bool WritePreview(const std::wstring& path, std::vector<float>& img, unsigned w, unsigned h, float level)
{
    std::vector<uint8_t> rgba(size_t(w) * h * 4);
    for (size_t i = 0; i < size_t(w) * h; ++i)
    {
        for (int c = 0; c < 3; ++c)
            rgba[i * 4 + size_t(c)] = uint8_t(std::clamp(img[i * 3 + size_t(c)] * level * 255.0f + 0.5f, 0.0f, 255.0f));
        rgba[i * 4 + 3] = 255;
    }
    return Renderer::WritePng(path, rgba, w, h);
}
} // namespace

int RunS1IntroPreview(const std::wstring& dir, const std::wstring& manifest, unsigned height, const std::wstring& backdrop)
{
    FrontEndPack pack;
    std::string err;
    if (manifest.empty() || !pack.Load(manifest, &err))
    {
        LogError("[s1-intro] no front-end pack (%s): pass --s1-front FILE or --content-index FILE", err.c_str());
        return 1;
    }
    S1FrontView view;
    FontAtlas font;
    if (!view.Prepare(pack, true, &err) || !font.Build(64) || !view.MergeInto(font))
    {
        LogError("[s1-intro] %s", err.c_str());
        return 1;
    }
    const std::vector<S1CreditBlock> blocks = ParseCreditBlocks(pack.TextLines("ATTR.TXT"));
    S1IntroTimeline timeline;
    timeline.Reset(blocks.size());
    std::vector<uint8_t> bg;
    unsigned bw = 0, bh = 0;
    if (!backdrop.empty() && !ReadImageRgba(backdrop, bg, bw, bh)) LogWarn("[s1-intro] cannot read the backdrop image");
    CreateDirectoryW(dir.c_str(), nullptr);
    std::ofstream layout(dir + L"\\layout.txt");
    layout << "S1 intro CPU preview: " << blocks.size() << " credit blocks, end fade at " << timeline.EndTime() << " s\n";
    struct Aspect
    {
        const char* name;
        float ratio;
    };
    const Aspect aspects[] = {{"4x3", 4.0f / 3.0f}, {"16x10", 16.0f / 10.0f}, {"16x9", 16.0f / 9.0f}, {"21x9", 64.0f / 27.0f}};
    // Moments that match the DOSBox evidence (seconds after the attract's fade-in started).
    const double times[] = {0.14, 0.30, 2.0, 4.14, 5.14, 6.14, 7.0, 9.14, 10.14, 11.14, 13.0, 18.0, 95.0, 96.2};
    int written = 0, wanted = 0;
    for (const Aspect& a : aspects)
    {
        const unsigned h = height, w = (unsigned(std::lround(float(height) * a.ratio)) + 1u) & ~1u;
        const S1Frame f = S1Frame::For(w, h);
        layout << a.name << " " << w << "x" << h << ": screen edges " << f.left << " .. " << f.right << " frame units\n";
        for (double t : times)
        {
            ++wanted;
            const S1IntroFrame fr = timeline.At(t);
            std::vector<float> img(size_t(w) * h * 3);
            Backdrop(img, w, h, bg, bw, bh);
            OverlayFrame out;
            view.BuildIntro(out, font, fr, blocks, w, h);
            MenuView::Rasterise(out.hud, font, img, w, h);
            wchar_t name[96];
            swprintf_s(name, L"\\intro_%hs_t%06.2f.png", a.name, t);
            if (WritePreview(dir + name, img, w, h, fr.picture)) ++written;
            layout << "  t " << t << ": picture " << fr.picture << ", blocks";
            for (const S1IntroFrame::Element& e : fr.blocks) layout << " [" << e.block << " in " << e.in << " out " << e.out << "]";
            layout << ", logos";
            for (const S1IntroFrame::Logo& l : fr.logos) layout << " [" << int(l.which) << " in " << l.in << " out " << l.out << "]";
            layout << "\n";
        }
        ++wanted;
        std::vector<S1FrontView::PageRow> rows;
        const std::vector<std::string> menu = pack.TextLines("MENU.TXT");
        for (size_t i = 0; i < 5; ++i) rows.push_back({i < menu.size() ? menu[i] : std::string(), i == 0 || i == 2});
        std::vector<float> img(size_t(w) * h * 3, 0.0f);
        OverlayFrame out;
        view.BuildMainPage(out, font, rows, 0, "Interim: the remaster's quick race on the S1 tracks", w, h);
        MenuView::Rasterise(out.hud, font, img, w, h);
        wchar_t name[96];
        swprintf_s(name, L"\\page_%hs.png", a.name);
        if (WritePreview(dir + name, img, w, h, 1.0f)) ++written;
        // The letter-cube menu's 2D layer over its picture (increment 3a; the cubes are the GPU scene's): the logos
        // sliding in from the real left edge (0.25 s, 0.6 s, at rest), NETWORK NOT FOUND lit at rest.
        const std::string notFound = s1words::kNetworkNotFound < menu.size() ? menu[s1words::kNetworkNotFound] : "0123";
        for (double t : {0.25, 0.6, 1.063})
        {
            ++wanted;
            S1MenuFrame mf;
            mf.logoTime = t;
            mf.notFound = t > 1.0;
            std::vector<float> mimg(size_t(w) * h * 3, 0.0f);
            OverlayFrame mo;
            view.BuildPicture(mo, font, w, h);
            view.BuildMenu(mo, font, mf, notFound, "", w, h);
            MenuView::Rasterise(mo.hud, font, mimg, w, h);
            swprintf_s(name, L"\\menu2d_%hs_t%.3f.png", a.name, t);
            if (WritePreview(dir + name, mimg, w, h, 1.0f)) ++written;
            layout << a.name << " menu 2D at " << t << " s: logo x " << S1MenuModel::LogoX(0, t, f.left, 485.0f) << ", band x "
                   << S1MenuModel::LogoX(1, t, f.left, f.right) << "\n";
        }
        // ENTER YOUR NAME's and TRACK SELECTION's 2D layer (increment 4a) over black: the title, the fresh name with
        // the dash under its first letter; the first track's name with both arrows.
        const std::vector<std::string> names = S1TrackNames(pack.TextLines("TRACKDAT.TXT"));
        // CAR SELECTION's and LOADING's (increment 4b): the first car of the user's CARDAT.TXT with its stats, both arrows;
        // LOADING (over black: the picture is the scene's).
        const std::vector<S1CarStats> cars = S1CarStatsFrom(pack.TextLines("CARDAT.TXT"));
        for (int screen : {2, 3, 4, 5})
        {
            ++wanted;
            S1FrontView::SelectLayer sl;
            sl.screen = screen;
            const size_t title = screen == 2 ? s1words::kNameTitle : screen == 3 ? s1words::kTrackTitle
                               : screen == 4 ? s1words::kCarTitle : s1words::kLoading;
            sl.title = title < menu.size() ? menu[title] : std::string();
            sl.name = S1Profile::kFreshName;
            sl.trackName = names.empty() ? std::string() : names[0];
            sl.left = sl.right = true;
            if (!cars.empty())
            {
                sl.carName = cars[0].name;
                const size_t gear = s1words::kAutomatic + (cars[0].manual ? 1 : 0);
                sl.transmission = gear < menu.size() ? menu[gear] : std::string();
                sl.maxSpeed = cars[0].maxSpeed;
                sl.grip = cars[0].grip;
                sl.accel = cars[0].accel;
            }
            sl.maxSpeedLabel = s1words::kMaxSpeed < menu.size() ? menu[s1words::kMaxSpeed] : std::string();
            sl.gripLabel = s1words::kGrip < menu.size() ? menu[s1words::kGrip] : std::string();
            sl.accelLabel = s1words::kAcceleration < menu.size() ? menu[s1words::kAcceleration] : std::string();
            sl.loadingTrack = 1;
            std::vector<float> simg(size_t(w) * h * 3, 0.0f);
            OverlayFrame so;
            view.BuildSelect(so, font, sl, "", w, h);
            MenuView::Rasterise(so.hud, font, simg, w, h);
            const char* kind = screen == 2 ? "name" : screen == 3 ? "track" : screen == 4 ? "car" : "loading";
            swprintf_s(name, L"\\select2d_%hs_%hs.png", kind, a.name);
            if (WritePreview(dir + name, simg, w, h, 1.0f)) ++written;
        }
    }
    LogInfo("[s1-intro] CPU previews: %d of %d written to %s", written, wanted, WideToUtf8(dir).c_str());
    return written == wanted ? 0 : 1;
}
