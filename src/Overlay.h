#pragma once

#include "Common.h"
#include "ScreamerScene.h"

#include <string>
#include <utility>

// Geometry drawn after upscaling, at display resolution: smoke particles (world space, soft
// against the scene depth) and the HUD (pixel space). Built on the CPU every frame.

struct OverlayVertex
{
    DirectX::XMFLOAT3 pos; // world (particles) or pixels (HUD; z = effect: 0 plain, > 0 bevel
                           // radius, < 0 soft shadow blur radius, in overlay texels)
    DirectX::XMFLOAT2 uv;  // overlay texture uv (HUD) or -1..1 quad corner (particles)
    DirectX::XMFLOAT4 color;
};

struct OverlayFrame
{
    std::vector<OverlayVertex> particles; // triangles, back to front
    std::vector<OverlayVertex> hud;       // triangles
    std::vector<OverlayVertex> rain;      // rain streaks (WeatherFx.h), alpha blended
    std::vector<OverlayVertex> glows;     // lamp glow sprites (WeatherFx.h), additive
};

// Glyph atlas rasterised from a system font with GDI (white glyphs, alpha = coverage).
struct FontAtlas
{
    UINT width = 0, height = 0;
    std::vector<uint8_t> rgba;
    struct Glyph
    {
        float u0, v0, u1, v1; // atlas uv
        float w, h;           // cell size in pixels
        float advance;        // pixels
    };
    Glyph glyphs[96] = {}; // ASCII 32..127; 127 is a solid block for panels and bars
    float lineHeight = 0.0f;
    // Further glyph sets merged into the same texture (the front end's fonts, src/MenuView.cpp);
    // HudArt::MergeInto rescales their uv with the glyphs above.
    std::vector<Glyph> extra;

    bool Build(int pixelHeight);
    const Glyph& Get(char c) const
    {
        const int k = static_cast<unsigned char>(c);
        return glyphs[(k < 32 || k > 127) ? 0 : k - 32];
    }
    float Pad() const { return padPixels_; }

private:
    float padPixels_ = 0.0f;
};

// The game's own HUD graphics, upscaled x4 by tools/hud_assets.py into GAME_hud.png +
// GAME_hud.bin (generated locally next to the tracks): IMPLET_H labels, the IMPRES_H rev
// counter, the GAMEH.FNT glyphs in the race screen's colours and the GAMEH.SPR sprites.
// MergeInto appends the atlas to the font texture, so the overlay keeps a single texture.
class HudArt
{
public:
    struct Element
    {
        float u0, v0, u1, v1; // overlay texture uv (valid after MergeInto)
        float ox, oy;         // original placement: screen position (640x400) or sprite offset
        float ow, oh;         // original size in pixels
    };

    // A set can name its own HUD table. Standalone tracks can also use the legacy shared table.
    bool Load(const std::wstring& trackPath, const std::wstring& table = {});
    bool MergeInto(FontAtlas& font); // after FontAtlas::Build, before Renderer::InitOverlay
    bool Ready() const { return merged_; }

    const Element* Find(const char* name) const;
    const Element* Glyph(int font, int colour, int ch) const;
    float MaxGlyphWidth(int font) const; // fixed-pitch cell = widest glyph + 2
    // The track's walls as the game's radar draws them (MAPn.MMP): x0, z0, x1, z1 in metres.
    const std::vector<DirectX::XMFLOAT4>& RadarWalls() const { return walls_; }

private:
    struct Rect { int ax, ay, aw, ah; };
    UINT width_ = 0, height_ = 0;
    std::vector<uint8_t> rgba_;
    std::vector<std::string> names_;
    std::vector<Element> elements_;
    std::vector<Rect> rects_;
    std::vector<std::pair<uint32_t, size_t>> glyphs_; // (font << 16 | colour << 8 | char, element)
    std::vector<DirectX::XMFLOAT4> walls_;
    float maxWidth_[8] = {};
    bool merged_ = false;
};

struct RaceHudInfo; // src/RaceHud.h

class Hud
{
public:
    // Interior view: the cockpit's own gauges show speed and revs, so the speed / rev panel is
    // left out (the original game drew its outside-view tachometer only outside the car).
    bool interior = false;
    int radarZoom = 1; // 0 off, 1..3 magnification in the original window
    void Build(OverlayFrame& out, const FontAtlas& font, const CarTelemetry& t, const ScreamerScene& scene,
               UINT width, UINT height) const;
    // Original HUD (faithful layout, upscaled art); without it Build draws the GDI HUD.
    void SetArt(const HudArt* art) { art_ = art; }
    bool OriginalArt() const { return art_ != nullptr; }
    // Original HUD without the slight 3D (tilt, bevel, drop shadow).
    void SetFlat(bool flat) { flat_ = flat; }
    // Player / network race (feat/multiplayer, RaceSession::HudInfo()) of this frame, or
    // nullptr: the original start lights follow its countdown instead of the scene time.
    void SetRace(const RaceHudInfo* race) { race_ = race; }

    bool course = false; // coast-to-coast: no lap counter, lap times or track map (RouteMap draws the course)
    // Screamer 1's NORMAL GAME race (S1-072 increment 5b): instruments false leaves the outside-view rev counter, km/h and
    // gear out (measured: gone once the end camera has arrived at its post); lights false leaves the start lights to the
    // front-end pack's art (S1FrontView::BuildRaceLights: one source and one drawing path for them).
    bool instruments = true;
    bool lights = true;

private:
    friend class DestructionMatch;
    friend struct DestructionBracketPainter;
    struct Arena
    {
        const std::vector<DirectX::XMFLOAT4>& walls;
        uint32_t finished;
        float scale;
    };
    void BuildOriginal(OverlayFrame& out, const CarTelemetry& t, const ScreamerScene& scene, UINT width,
                       UINT height, const Arena* arena = nullptr) const;
    const HudArt* art_ = nullptr;
    const RaceHudInfo* race_ = nullptr;
    bool flat_ = false;
    // Original HUD state, advanced by the race clock: eased rev needle, checkpoint countdown,
    // radar heading (direction of the followed car's motion).
    mutable float clock_ = -1.0f;
    mutable float needleClock_ = 0.0f;
    mutable float needle_ = 0.0f;
    mutable int segment_ = -1;
    mutable float countdown_ = 0.0f;
    mutable DirectX::XMFLOAT3 radarPos_ = {};
    mutable DirectX::XMFLOAT2 radarDir_ = {0.0f, 1.0f};
    mutable size_t radarCar_ = SIZE_MAX;
    mutable bool radarHeading_ = false;

    void Text(OverlayFrame& out, const FontAtlas& font, const char* s, float x, float y, float scale,
              DirectX::XMFLOAT4 color, bool shadow = true) const;
    float TextWidth(const FontAtlas& font, const char* s, float scale) const;
    void Box(OverlayFrame& out, const FontAtlas& font, float x0, float y0, float x1, float y1,
             DirectX::XMFLOAT4 color) const;
};

class SmokeParticles
{
public:
    void Reset() { particles_.clear(); }
    void Update(float dt, const std::vector<SmokeEmitter>& emitters);
    void Build(OverlayFrame& out, const DirectX::XMFLOAT3& eye, const DirectX::XMFLOAT3& target) const;
    size_t Count() const { return particles_.size(); }
    // Colour / alpha multiplier (lighting / weather: darker at night, spray more transparent).
    DirectX::XMFLOAT4 tint = {1.0f, 1.0f, 1.0f, 1.0f};

private:
    struct Particle
    {
        DirectX::XMFLOAT3 pos, vel;
        float age, life, size, alpha, spin;
    };
    std::vector<Particle> particles_;
    float spawnDebt_ = 0.0f;
    uint32_t rng_ = 1234567u;
    float Random();
};
