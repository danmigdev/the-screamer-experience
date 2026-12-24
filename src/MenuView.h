#pragma once

// Drawing of the front end (src/Frontend.*) as HUD triangles of the overlay pass (after the
// upscaler, over the 3D backdrop or the race): our own Remastered style, no game art. Two glyph
// sets of a system font (Bahnschrift, the DIN-like face of Windows; Segoe UI / Arial if missing)
// are merged into the overlay's font texture (FontAtlas::extra); shapes use its solid glyph, so
// the overlay keeps one texture and the existing HUD pipeline draws everything.
//
// PreviewPng rasterises the same triangles on the CPU (bilinear texels, the HUD shader's soft
// shadow and bevel) over a backdrop image or a gradient: the menu screens without a device.

#include "Frontend.h"
#include "Overlay.h"
#include "RenderFallback.h"

#include <string>
#include <vector>

class MenuPointer;

class MenuView
{
public:
    // Builds the menu glyph sets and appends them to the font texture: after FontAtlas::Build,
    // before HudArt::MergeInto and Renderer::InitOverlay.
    bool Init(FontAtlas& font, bool withPaths = false);
    bool Ready() const { return ready_; }

    // The menu of this frame. staticBackdrop: no 3D scene behind (draws its own background).
    void Build(OverlayFrame& out, const FontAtlas& font, const Frontend& fe, UINT width, UINT height,
               bool staticBackdrop, RenderFallback fallback = {}) const;
    // Row under a point of the last Build (-1 none); part: -1 left chevron, 1 right, 0 the row.
    int HitTest(float x, float y, int& part) const;
    void BuildNavigation(OverlayFrame& out, const FontAtlas& font, const Frontend& fe, UINT width, UINT height,
                         MenuPointer& pointer, float x, float y) const;

    // CPU preview of the current screen of `fe` (no device): writes a PNG. backdrop: an image
    // (e.g. a GPU screenshot) scaled to fill, or empty for a gradient.
    static bool PreviewPng(const Frontend& fe, UINT width, UINT height, const std::wstring& backdrop,
                           const std::wstring& png, bool staticBackdrop = false, RenderFallback fallback = {});
    // Rasterises overlay HUD triangles over an RGB float image (shared with other previews).
    static void Rasterise(const std::vector<OverlayVertex>& tri, const FontAtlas& font, std::vector<float>& rgb,
                          UINT width, UINT height);

    struct GlyphSet
    {
        size_t base = 0;        // first glyph in FontAtlas::extra (ASCII 32..126)
        bool withPaths = false; // followed by Latin-1 160..255 for local folder names
        float lineHeight = 0.0f; // atlas pixels
        float pad = 0.0f;
        float ascent = 0.0f, cap = 0.0f; // atlas pixels: baseline from the top, capital height
        std::string face;
    };

private:
    struct Box
    {
        float x0, y0, x1, y1;
        int row;
        float chevL, chevR; // x of the chevrons (0 = none)
    };
    bool ready_ = false;
    GlyphSet display_, body_;
    mutable std::vector<Box> boxes_;
    friend struct MenuPainter;
};
