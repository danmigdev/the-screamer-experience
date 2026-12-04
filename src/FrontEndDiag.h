#pragma once

// Developer-only diagnostic of the original S1 front-end assets (S1-072 increment 0): proves that the
// locally generated pack (src/FrontEndPack.*) loads and draws on the GPU. It is not a game screen:
//   - the scene pass renders menu 3D objects from the pack with their HD textures (a row of letter
//     cubes, two cars on turntables, a track maquette), with the engine's lighting, ray-traced
//     shadows and post effects;
//   - the overlay pass draws the HD atlas (logos, menu sprites, car side views), text in the original
//     fonts coloured through the palette ramps (the overlay shader's ramp mode), and one HD picture
//     with its side extensions.
// Started with --s1-front-diag (the pack from --s1-front FILE or the content index).

#include "FrontEndPack.h"
#include "Scene.h"

#include <string>
#include <vector>

struct OverlayFrame;
struct FontAtlas;

class FrontEndDiagScene : public IScene
{
public:
    bool Load(const FrontEndPack& pack, std::string* error);
    void Update(double t, CameraMode cameraMode) override;

    const std::vector<Vertex>& Vertices() const override { return objects_.vertices; }
    const std::vector<uint32_t>& Indices() const override { return objects_.indices; }
    const std::vector<DrawItem>& Draws() const override { return draws_; }
    const CameraState& Camera() const override { return camera_; }
    const std::vector<uint8_t>* Atlas(UINT& width, UINT& height) const override
    {
        width = objects_.atlasWidth;
        height = objects_.atlasHeight;
        return &objects_.atlas;
    }
    const HdTexturePack* HdTextures() const override { return objects_.hd.rects.empty() ? nullptr : &objects_.hd; }
    // The original objects are unlit art (their textures carry the shading); shadows still darken them.
    bool Unlit() const override { return true; }
    DirectX::XMFLOAT3 FogColor() const override { return DirectX::XMFLOAT3(0.05f, 0.09f, 0.16f); }
    DirectX::XMFLOAT3 SkyTop() const override { return DirectX::XMFLOAT3(0.02f, 0.05f, 0.12f); }
    float FogDensity() const override { return 0.0f; }

    const MenuObjects& Objects() const { return objects_; }

private:
    struct Placed
    {
        size_t firstDraw = 0, drawCount = 0;
        DirectX::XMFLOAT3 pos = {};
        float scale = 1.0f, spin = 0.0f, phase = 0.0f, bob = 0.0f;
    };
    void Place(const std::string& object, uint32_t variant, DirectX::XMFLOAT3 pos, float scale, float spin, float phase,
               float bob);

    MenuObjects objects_;
    std::vector<DrawItem> draws_;
    std::vector<Placed> placed_;
    CameraState camera_ = {};
};

// The overlay half of the diagnostic: merges the pack's atlas, the palette ramps and one picture
// into the overlay texture (after the GDI glyphs, as HudArt does) and builds the overlay each frame.
class FrontEndDiagOverlay
{
public:
    bool Prepare(const FrontEndPack& pack, std::string* error); // decodes the atlas and the picture
    bool MergeInto(FontAtlas& font);                           // after FontAtlas::Build
    void Build(OverlayFrame& out, const FontAtlas& font, double t, UINT width, UINT height) const;

private:
    struct Region
    {
        float u0 = 0, v0 = 0, u1 = 0, v1 = 0;
    };
    Region Atlas(int x, int y, int w, int h) const;
    void Sprite(OverlayFrame& out, const std::string& name, float x, float y, float scale) const;
    float Text(OverlayFrame& out, const std::string& font, const std::string& palette, int colour, const std::string& text,
               float x, float y, float scale) const;

    const FrontEndPack* pack_ = nullptr;
    std::vector<uint8_t> atlas_, picture_, extension_;
    UINT atlasW_ = 0, atlasH_ = 0, pictureW_ = 0, pictureH_ = 0, extensionW_ = 0, extensionH_ = 0;
    // Positions in the merged texture.
    UINT width_ = 0, height_ = 0, atlasY_ = 0, rampY_ = 0, pictureY_ = 0, extensionY_ = 0;
    std::vector<std::string> menuLines_, attractLines_, gameLines_;
    // The layout of the frame (set by Build): original 640x400 units -> display pixels.
    mutable float sx_ = 1.0f, sy_ = 1.0f, x0_ = 0.0f;
    bool merged_ = false;
};
