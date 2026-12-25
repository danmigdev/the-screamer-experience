#pragma once

// The original Screamer 1 menu scene on the engine (S1-072 increments 3a, 4a and 4b): the scene kind the renderer draws
// for the S1 menu screens. Its meshes are the letter cube of the user's pack (ALETTER, one part per character, with its
// HD texture), the track maquettes (AMAP1-6, flat-coloured faces) and, once they are added (AddCars), the race cars of
// the chosen track's content with their HD textures (CAR SELECTION, owner decision 6), placed every frame from the menu
// models (src/S1Menu.h: the pages; src/S1Select.h: the name ring, the track row, the car row); its camera is the
// original's menu camera (lens, tall pixels; on the pages the pull-back and roll, on the name ring and the rows a camera
// anywhere); behind it, fixed to the screen, the screen's still picture (MENU1H for the pages, MENU2H for the name ring,
// MENU3H for the track row, MENU4H for the car row, the track's LOADnH for LOADING) with its side extensions (the
// renderer's screen backdrop, drawn by the sky pass). The textures and the faces' colours carry the original's lighting:
// the scene is drawn in the original's unlit look, with no fog and no sky; on the car row the renderer adds its
// ray-traced shadows and the paint's reflections, as on the race's cars (main.cpp switches them for that screen).

#include "FrontEndPack.h"
#include "S1Menu.h"
#include "S1RaceCars.h"
#include "Scene.h"

#include <algorithm>
#include <string>
#include <vector>

class MenuPointer;

class S1MenuScene : public IScene
{
public:
    static constexpr size_t kMaxCubes = size_t(s1scene::kMaxLines) * s1scene::kMaxLetters;
    static constexpr int kTracks = 6;        // AMAP1 .. AMAP6
    static constexpr size_t kMaxModelParts = 64; // all the maquettes' parts together
    static constexpr size_t kMaxCarParts = 160;  // the drawn cars' parts together (body, glass, wheels)
    static constexpr int kNearCars = 2;          // cars drawn on each side of the camera's (the others out of view)

    // The letter cube, the maquettes and the three pictures from the pack (after FrontEndPack::Load). The maquettes are
    // optional (a pack without them: TRACK SELECTION shows the names and arrows only).
    bool Load(const FrontEndPack& pack, std::string* error);
    // Decode the car row and its next LOADING picture while waiting for the race models.
    // Only Apply changes the visible picture or requests an upload.
    void PrepareCarPictures(int loadingTrack);
    // Adds the race cars of a track's content (src/S1RaceCars.h) to the scene's geometry, atlas and HD pack; the renderer
    // then uploads the scene again (Renderer::ReloadScene). Cars added before (another track's) are replaced.
    bool AddCars(const S1RaceCars& cars, std::string* error);
    bool HasCars() const { return !carModels_.empty(); }
    const std::wstring& CarsTrack() const { return carsTrack_; }
    bool HasCar(int model) const { return model >= 0 && size_t(model) < carModels_.size() && carModels_[size_t(model)].present; }
    // Places the cubes, the maquettes, the cars and the camera of one frame, and picks the screen's picture. A cut (a
    // new page or screen appeared at once) gives no motion this frame. The motion vectors come from the previous Apply.
    void Apply(const S1MenuFrame& frame);
    void AddRingTargets(MenuPointer& pointer, unsigned width, unsigned height) const;
    // Nothing but the picture (another screen covers the pages).
    void Clear();

    void Update(double, CameraMode) override {}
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
    const ScreenBackdrop* Backdrop() const override
    {
        const ScreenBackdrop& b = pictures_[size_t(std::clamp(screen_, 1, kScreens) - 1)];
        return b.rgba.empty() ? nullptr : &b;
    }
    bool Unlit() const override { return true; }
    float FogDensity() const override { return 0.0f; }
    DirectX::XMFLOAT3 FogColor() const override { return DirectX::XMFLOAT3(0.0f, 0.0f, 0.0f); }

    size_t Shown() const { return shown_; }
    size_t ModelsShown() const { return modelsShown_; }
    size_t CarsShown() const { return carsShown_; }
    bool HasModel(int track) const { return track >= 1 && track <= kTracks && !models_[size_t(track - 1)].empty(); }
    const ScreenBackdrop& Picture() const { return pictures_[0]; }
    int Screen() const { return screen_; }
    // Counts the picture changes: main.cpp uploads the picture again when it moves on (Renderer::RefreshBackdrop).
    uint32_t BackdropVersion() const { return version_; }
    // The camera of a frame (also for tests): the original's eye on the z axis, its roll, its lens; or a camera anywhere.
    static CameraState CameraFor(const S1MenuFrame& frame);
    // The world matrix of one cube (metres), of one maquette, of one car.
    static DirectX::XMFLOAT4X4 CubeWorld(const S1MenuCube& c);
    static DirectX::XMFLOAT4X4 ModelWorld(const S1MenuModelPlace& m);
    static DirectX::XMFLOAT4X4 CarWorld(const S1MenuCarPlace& c);
    static constexpr int kScreens = 6; // MENU1H through MENU4H, LOADnH and CHAMPnH

private:
    MenuObjects objects_;
    std::vector<MeshRange> letters_;          // per character code - 32 (the cube's texture frame)
    std::vector<MeshRange> models_[kTracks];  // the parts of AMAP1 .. AMAP6
    std::vector<DrawItem> draws_;             // kMaxCubes cubes, kMaxModelParts maquette parts, kMaxCarParts car parts
    std::vector<bool> wasShown_;
    CameraState camera_ = {};
    ScreenBackdrop pictures_[kScreens];
    std::string pictureNames_[kScreens];      // what each picture slot holds (the lazy ones: MENU4H, LOADnH)
    const FrontEndPack* pack_ = nullptr;
    int screen_ = 1;
    uint32_t version_ = 0;
    size_t shown_ = 0, modelsShown_ = 0, carsShown_ = 0;
    // The cars (AddCars): the menu objects' own sizes before them, each model's ranges in the scene's buffers.
    size_t menuVertices_ = 0, menuIndices_ = 0;
    UINT menuAtlasRows_ = 0;
    HdTexturePack menuHd_;
    std::vector<S1RaceCarModel> carModels_;
    std::wstring carsTrack_;

    bool LoadPicture(const FrontEndPack& pack, const char* name, ScreenBackdrop& out, std::string* error);
    bool CachePicture(int screen, int loadingTrack);
    void ShowPicture(int screen, int loadingTrack);
};
