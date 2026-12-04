#include "FrontEndDiag.h"

#include "Common.h"
#include "Overlay.h"

#include <cmath>
#include <cstring>

using namespace DirectX;

// ---- Scene ----------------------------------------------------------------------------------

void FrontEndDiagScene::Place(const std::string& object, uint32_t variant, XMFLOAT3 pos, float scale, float spin, float phase,
                              float bob)
{
    Placed p;
    p.firstDraw = draws_.size();
    p.pos = pos, p.scale = scale, p.spin = spin, p.phase = phase, p.bob = bob;
    for (const MenuPart* part : objects_.Parts(object, variant))
    {
        DrawItem d;
        d.mesh.indexStart = part->indexStart;
        d.mesh.indexCount = part->indexCount;
        XMStoreFloat4x4(&d.world, XMMatrixIdentity());
        d.prevWorld = d.world;
        d.tint = XMFLOAT4(1, 1, 1, 1);
        // The cars' paint gets the engine's ray-traced clear coat (an effect of our renderer).
        d.reflect = object.rfind("AAUTO", 0) == 0 ? 0.35f : 0.0f;
        draws_.push_back(d);
    }
    p.drawCount = draws_.size() - p.firstDraw;
    if (p.drawCount) placed_.push_back(p);
}

bool FrontEndDiagScene::Load(const FrontEndPack& pack, std::string* error)
{
    if (!pack.LoadMenuObjects(objects_, error)) return false;
    // A row of letter cubes (variant = character code - 32), bright side towards the camera (+Z).
    const char* word = "SCREAMER";
    const float pitch = 1.75f;
    for (int k = 0; word[k]; ++k)
        Place("ALETTER", uint32_t(word[k] - 32), XMFLOAT3((3.5f - float(k)) * pitch, 3.1f, 0.0f), 0.7f, 0.0f,
              0.55f * float(k), 0.18f);
    // Two cars on turntables (the first and the second paint job) and one track maquette.
    Place("AAUTO00", 0, XMFLOAT3(0.0f, -0.9f, 0.0f), 1.0f, 0.55f, 0.0f, 0.0f);
    Place("ASHADOW", 0, XMFLOAT3(0.0f, -0.92f, 0.0f), 1.0f, 0.55f, 0.0f, 0.0f);
    Place("AAUTO03", 1, XMFLOAT3(6.4f, -0.9f, -1.0f), 0.8f, -0.4f, 1.0f, 0.0f);
    Place("AMAP1", 0, XMFLOAT3(-6.6f, -0.6f, -1.0f), 0.15f, 0.25f, 0.0f, 0.0f);
    if (draws_.empty())
    {
        if (error) *error = "the pack has none of the diagnostic's menu objects";
        return false;
    }
    LogInfo("[s1-front] menu objects: %zu objects, %zu parts, %zu vertices, %zu triangles, atlas %ux%u, HD %u materials "
            "(%zu vertices tagged), %zu draws",
            objects_.objects.size(), objects_.parts.size(), objects_.vertices.size(), objects_.indices.size() / 3,
            objects_.atlasWidth, objects_.atlasHeight, objects_.hd.materials, objects_.hdTagged, draws_.size());
    Update(0.0, CameraMode::Orbit);
    for (DrawItem& d : draws_) d.prevWorld = d.world;
    return true;
}

void FrontEndDiagScene::Update(double t, CameraMode)
{
    const float time = static_cast<float>(t);
    for (const Placed& p : placed_)
    {
        const float yaw = p.spin * time + (p.spin == 0.0f ? 0.35f * std::sin(time * 0.8f + p.phase) : 0.0f);
        const float lift = p.bob * std::sin(time * 2.0f + p.phase);
        const XMMATRIX world = XMMatrixScaling(p.scale, p.scale, p.scale) * XMMatrixRotationY(yaw) *
                               XMMatrixTranslation(p.pos.x, p.pos.y + lift, p.pos.z);
        for (size_t i = p.firstDraw; i < p.firstDraw + p.drawCount; ++i)
        {
            draws_[i].prevWorld = draws_[i].world;
            XMStoreFloat4x4(&draws_[i].world, world);
        }
    }
    camera_.eye = XMFLOAT3(1.5f * std::sin(time * 0.15f), 1.6f, 15.5f);
    camera_.target = XMFLOAT3(0.0f, 0.6f, 0.0f);
    camera_.fovY = 50.0f * 3.14159265f / 180.0f;
    camera_.up = XMFLOAT3(0.0f, 1.0f, 0.0f);
}

// ---- Overlay --------------------------------------------------------------------------------

namespace
{
void Quad(std::vector<OverlayVertex>& v, float x0, float y0, float x1, float y1, float u0, float v0, float u1, float v1,
          XMFLOAT4 c, float effect = 0.0f)
{
    const OverlayVertex a = {{x0, y0, effect}, {u0, v0}, c};
    const OverlayVertex b = {{x1, y0, effect}, {u1, v0}, c};
    const OverlayVertex d = {{x0, y1, effect}, {u0, v1}, c};
    const OverlayVertex e = {{x1, y1, effect}, {u1, v1}, c};
    v.insert(v.end(), {a, b, d, b, e, d});
}

// Vertex z of the overlay shader's ramp mode (shaders/Overlay.hlsl PSHud).
constexpr float kRampMode = 1000.0f;
} // namespace

bool FrontEndDiagOverlay::Prepare(const FrontEndPack& pack, std::string* error)
{
    pack_ = &pack;
    if (!pack.LoadAtlas(atlas_, atlasW_, atlasH_, error)) return false;
    const FrontEndPicture* pic = pack.Picture("MENU1H.PCX");
    if (!pic && !pack.Pictures().empty()) pic = &pack.Pictures().front();
    if (pic)
    {
        std::vector<uint8_t> full;
        UINT w = 0, h = 0;
        if (!pack.LoadPicture(*pic, full, w, h, extension_, extensionW_, extensionH_, error)) return false;
        // Half resolution is plenty for the diagnostic's picture panel (keeps the overlay texture small).
        pictureW_ = w / 2, pictureH_ = h / 2;
        picture_.resize(size_t(pictureW_) * pictureH_ * 4);
        for (UINT y = 0; y < pictureH_; ++y)
            for (UINT x = 0; x < pictureW_; ++x)
                for (int c = 0; c < 4; ++c)
                {
                    const size_t s = (size_t(2 * y) * w + 2 * x) * 4 + c, row = size_t(w) * 4;
                    picture_[(size_t(y) * pictureW_ + x) * 4 + c] =
                        uint8_t((full[s] + full[s + 4] + full[s + row] + full[s + row + 4] + 2) / 4);
                }
    }
    menuLines_ = pack.TextLines("MENU.TXT");
    attractLines_ = pack.TextLines("ATTR.TXT");
    gameLines_ = pack.TextLines("GAME.TXT");
    return true;
}

bool FrontEndDiagOverlay::MergeInto(FontAtlas& font)
{
    if (!pack_ || atlas_.empty() || font.rgba.empty()) return false;
    const UINT palettes = UINT(pack_->Palettes().size());
    const UINT W = std::max({font.width, atlasW_, pictureW_, extensionW_, 256u});
    atlasY_ = font.height;
    rampY_ = atlasY_ + atlasH_ + 2;
    pictureY_ = rampY_ + palettes + 2;
    extensionY_ = pictureY_ + pictureH_ + 2;
    const UINT H = extensionY_ + extensionH_;
    if (W > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION || H > D3D12_REQ_TEXTURE2D_U_OR_V_DIMENSION)
    {
        LogWarn("[s1-front] overlay texture too large (%ux%u)", W, H);
        return false;
    }
    std::vector<uint8_t> merged(size_t(W) * H * 4, 0);
    auto blit = [&](const std::vector<uint8_t>& src, UINT w, UINT h, UINT y0) {
        for (UINT y = 0; y < h; ++y) std::memcpy(&merged[(size_t(y0) + y) * W * 4], &src[size_t(y) * w * 4], size_t(w) * 4);
    };
    blit(font.rgba, font.width, font.height, 0);
    blit(atlas_, atlasW_, atlasH_, atlasY_);
    for (UINT p = 0; p < palettes; ++p)
        for (UINT i = 0; i < 256; ++i)
        {
            uint8_t* t = &merged[(size_t(rampY_ + p) * W + i) * 4];
            std::memcpy(t, &pack_->Palettes()[p].rgb[i * 3], 3);
            t[3] = 255;
        }
    if (!picture_.empty()) blit(picture_, pictureW_, pictureH_, pictureY_);
    if (!extension_.empty())
        for (UINT y = 0; y < extensionH_; ++y)
            for (UINT x = 0; x < extensionW_; ++x)
            {
                std::memcpy(&merged[(size_t(extensionY_ + y) * W + x) * 4], &extension_[(size_t(y) * extensionW_ + x) * 4], 3);
                merged[(size_t(extensionY_ + y) * W + x) * 4 + 3] = 255;
            }
    const float ku = float(font.width) / float(W), kv = float(font.height) / float(H);
    for (FontAtlas::Glyph& g : font.glyphs) g.u0 *= ku, g.u1 *= ku, g.v0 *= kv, g.v1 *= kv;
    for (FontAtlas::Glyph& g : font.extra) g.u0 *= ku, g.u1 *= ku, g.v0 *= kv, g.v1 *= kv;
    font.rgba.swap(merged);
    font.width = W;
    font.height = H;
    width_ = W, height_ = H;
    atlas_.clear();
    atlas_.shrink_to_fit();
    merged_ = true;
    LogInfo("[s1-front] overlay texture %ux%u: HD atlas %ux%u, %u palette ramps, picture %ux%u + extension %ux%u", W, H,
            atlasW_, atlasH_, palettes, pictureW_, pictureH_, extensionW_, extensionH_);
    return true;
}

FrontEndDiagOverlay::Region FrontEndDiagOverlay::Atlas(int x, int y, int w, int h) const
{
    Region r;
    r.u0 = float(x) / float(width_);
    r.u1 = float(x + w) / float(width_);
    r.v0 = float(atlasY_ + UINT(y)) / float(height_);
    r.v1 = float(atlasY_ + UINT(y + h)) / float(height_);
    return r;
}

void FrontEndDiagOverlay::Sprite(OverlayFrame& out, const std::string& name, float x, float y, float scale) const
{
    const FrontEndSprite* s = pack_->Sprite(name);
    if (!s) return;
    const Region r = Atlas(s->ax, s->ay, s->aw, s->ah);
    const float px = x0_ + (x + float(s->dx)) * sx_, py = (y + float(s->dy)) * sy_;
    Quad(out.hud, px, py, px + float(s->w) * scale * sx_, py + float(s->h) * scale * sy_, r.u0, r.v0, r.u1, r.v1,
         XMFLOAT4(1, 1, 1, 1));
}

float FrontEndDiagOverlay::Text(OverlayFrame& out, const std::string& fontName, const std::string& palette, int colour,
                                const std::string& text, float x, float y, float scale) const
{
    const FrontEndFont* font = pack_->Font(fontName);
    const int p = pack_->PaletteIndex(palette);
    if (!font || p < 0) return x;
    // Ramp mode: colour = (u of the ramp's first entry, v of the palette row, u per shade, alpha).
    const XMFLOAT4 ramp((float(colour * 16) + 0.5f) / float(width_), (float(rampY_ + UINT(p)) + 0.5f) / float(height_),
                        1.0f / float(width_), 1.0f);
    float cx = x;
    for (unsigned char c : text)
    {
        const FrontEndGlyph* g = font->Find(c);
        if (!g) continue;
        if (g->aw > 0)
        {
            const Region r = Atlas(g->ax, g->ay, g->aw, g->ah);
            const float px = x0_ + cx * sx_, py = y * sy_;
            Quad(out.hud, px, py, px + float(g->width) * scale * sx_, py + float(font->height) * scale * sy_, r.u0, r.v0, r.u1,
                 r.v1, ramp, kRampMode);
        }
        cx += float(font->Advance(c)) * scale;
    }
    return cx;
}

void FrontEndDiagOverlay::Build(OverlayFrame& out, const FontAtlas& font, double t, UINT width, UINT height) const
{
    if (!merged_) return;
    // The original 640x400 frame shown at 4:3, scaled by the display height and centred; elements
    // anchored to the screen edges use the real edges (x0_ moves them).
    sy_ = float(height) / 400.0f;
    sx_ = float(height) * (4.0f / 3.0f) / 640.0f;
    const float frameX = (float(width) - 640.0f * sx_) * 0.5f;
    const float leftEdge = -frameX / sx_, rightEdge = 640.0f + frameX / sx_; // screen edges in frame units
    const float time = static_cast<float>(t);

    // Developer label (GDI font).
    {
        const char* label = "S1 FRONT-END ASSETS - DEVELOPER DIAGNOSTIC";
        const float s = float(height) / 1800.0f;
        float x = 12.0f;
        for (const char* q = label; *q; ++q)
        {
            const FontAtlas::Glyph& g = font.Get(*q);
            if (*q != ' ')
                Quad(out.hud, x, float(height) - (font.lineHeight + 16.0f) * s, x + g.w * s, float(height) - (font.lineHeight + 16.0f) * s + g.h * s,
                     g.u0, g.v0, g.u1, g.v1, XMFLOAT4(0.85f, 0.9f, 1.0f, 0.85f));
            x += g.advance * s;
        }
    }

    // Top: the main page's two SCREAMER logos sliding in from the real left edge (two speeds).
    x0_ = frameX;
    const float slide = std::min(1.0f, std::fmod(time, 8.0f) / 1.5f);
    const float ease = 1.0f - (1.0f - slide) * (1.0f - slide);
    if (const FrontEndSprite* back = pack_->Sprite("MENUH.SPR/15"))
        Sprite(out, back->name, leftEdge - float(back->w) + ease * (float(back->w) - leftEdge + (640.0f - float(back->w)) * 0.5f), 4.0f, 1.0f);
    if (const FrontEndSprite* band = pack_->Sprite("MENUH.SPR/14"))
    {
        const float target = (640.0f - float(band->w)) * 0.5f;
        const float e2 = std::min(1.0f, ease * 1.6f);
        Sprite(out, band->name, leftEdge - float(band->w) + e2 * (float(band->w) - leftEdge + target), 26.0f, 1.0f);
    }

    // Left edge: the attract logos (half size), anchored to the screen's left edge.
    x0_ = frameX;
    const float lx = leftEdge + 6.0f;
    Sprite(out, "LOGOH.SPR/0", lx, 92.0f, 0.42f);
    Sprite(out, "LOGOH.SPR/1", lx, 200.0f, 0.36f);
    // The first credit line of the user's ATTR.TXT (no text of the original is built into the engine).
    for (const std::string& line : attractLines_)
        if (!line.empty() && line[0] != '#')
        {
            Text(out, "ATTRH.FNT/0", "MAP1.COL", 15, line, lx, 270.0f, 0.55f);
            break;
        }

    // Right edge: the MENU1H picture (half-resolution copy of the HD picture) between its side extensions.
    if (!picture_.empty())
    {
        const float pw = 118.0f, ph = pw * 0.75f * 1.2f;       // 4:3 display aspect in frame units (pixels 1.2 tall)
        const float ext = pw * 0.3f;
        const float px = rightEdge - pw - ext - 8.0f, py = 96.0f;
        const float pu1 = float(pictureW_) / float(width_), pv0 = float(pictureY_) / float(height_),
                    pv1 = float(pictureY_ + pictureH_) / float(height_);
        const float eu = float(extensionW_ / 2) / float(width_), ev0 = float(extensionY_) / float(height_),
                    ev1 = float(extensionY_ + extensionH_) / float(height_);
        const float extTexelFrac = ext / (pw * float(extensionW_ / 2) / 640.0f);  // part of the band shown
        const XMFLOAT4 white(1, 1, 1, 1);
        auto X = [&](float fx) { return frameX + fx * sx_; };
        Quad(out.hud, X(px), py * sy_, X(px + pw), (py + ph) * sy_, 0.0f, pv0, pu1, pv1, white);
        Quad(out.hud, X(px - ext), py * sy_, X(px), (py + ph) * sy_, eu * (1.0f - extTexelFrac), ev0, eu, ev1, white);
        Quad(out.hud, X(px + pw), py * sy_, X(px + pw + ext), (py + ph) * sy_, eu, ev0, eu + eu * extTexelFrac, ev1, white);
        Text(out, "MENUH.FNT/1", "MENU4H.PCX", 2, "MENU1H + EXTENSION", px - ext, py + ph + 4.0f, 0.5f);
    }

    // Bottom: lines of the user's MENU.TXT and GAME.TXT in the original fonts through the menu page's ramps.
    x0_ = frameX;
    auto line = [](const std::vector<std::string>& lines, size_t i) { return i < lines.size() ? lines[i] : std::string(); };
    Text(out, "MENUH.FNT/2", "MENU1H.PCX", 2, line(menuLines_, 0), 140.0f, 266.0f, 0.62f);
    Text(out, "MENUH.FNT/1", "MENU4H.PCX", 3, line(menuLines_, 1), 140.0f, 294.0f, 0.75f);
    Text(out, "MENUH.FNT/0", "MENU4H.PCX", 13, line(menuLines_, 3), 140.0f, 310.0f, 0.75f);
    const bool blink = std::fmod(time, 0.8f) < 0.5f; // a colour switch on a blink timing
    Text(out, "MENUH.FNT/3", "MENU4H.PCX", blink ? 2 : 13, line(gameLines_, 11), 140.0f, 325.0f, 0.5f);
    Text(out, "MENUH.FNT/1", "MENU4H.PCX", 6, line(menuLines_, 4), 330.0f, 294.0f, 0.75f);

    // Car side views and the arrows / bars strip along the bottom edge.
    float x = leftEdge + 8.0f;
    for (int k = 16; k <= 28 && x < rightEdge - 60.0f; ++k)
    {
        Sprite(out, "MENUH.SPR/" + std::to_string(k), x, 362.0f, 0.24f);
        x += 54.0f;
    }
    Sprite(out, "MENUH.SPR/1", rightEdge - 150.0f, 330.0f, 0.4f);
    Sprite(out, "MENUH.SPR/5", rightEdge - 92.0f, 336.0f, 0.6f);
    Sprite(out, "MENUH.SPR/10", rightEdge - 92.0f, 344.0f, 0.6f);
}
