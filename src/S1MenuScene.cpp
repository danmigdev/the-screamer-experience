#include "S1MenuScene.h"

#include "Common.h"
#include "MenuPointer.h"
#include "S1Select.h" // s1car::kSpacing

#include <algorithm>
#include <cmath>
#include <cstring>

using namespace DirectX;

namespace
{
// Bilinear sample of an RGBA8 image at continuous texel coordinates (clamped).
void Bilinear(const std::vector<uint8_t>& img, UINT w, UINT h, float x, float y, uint8_t* out)
{
    x = std::clamp(x, 0.0f, float(w - 1));
    y = std::clamp(y, 0.0f, float(h - 1));
    const UINT x0 = UINT(x), y0 = UINT(y), x1 = std::min(x0 + 1, w - 1), y1 = std::min(y0 + 1, h - 1);
    const float fx = x - float(x0), fy = y - float(y0);
    for (int c = 0; c < 4; ++c)
    {
        auto at = [&](UINT xx, UINT yy) { return float(img[(size_t(yy) * w + xx) * 4 + size_t(c)]); };
        const float v = (at(x0, y0) * (1 - fx) + at(x1, y0) * fx) * (1 - fy) + (at(x0, y1) * (1 - fx) + at(x1, y1) * fx) * fy;
        out[c] = uint8_t(std::clamp(v + 0.5f, 0.0f, 255.0f));
    }
}

const char* const kPictures[4] = {"MENU1H.PCX", "MENU2H.PCX", "MENU3H.PCX", "MENU4H.PCX"};
} // namespace

bool S1MenuScene::LoadPicture(const FrontEndPack& pack, const char* name, ScreenBackdrop& out, std::string* error)
{
    // The picture with its side extensions in one texture, at the picture's HD scale: the left band, the picture (the
    // 4:3 core), the right band.
    const FrontEndPicture* pic = pack.Picture(name);
    if (!pic)
    {
        if (error) *error = std::string("the pack has no ") + name + " picture";
        return false;
    }
    std::vector<uint8_t> core, ext;
    UINT cw = 0, ch = 0, ew = 0, eh = 0;
    if (!pack.LoadPicture(*pic, core, cw, ch, ext, ew, eh, error)) return false;
    const UINT T = UINT(pic->extensionTexels), k = cw / UINT(pic->width); // extension texels per side, HD scale
    const UINT side = T * k, W = cw + 2 * side, H = ch;
    out.rgba.assign(size_t(W) * H * 4, 255);
    for (UINT y = 0; y < H; ++y)
    {
        uint8_t* row = &out.rgba[size_t(y) * W * 4];
        std::memcpy(row + size_t(side) * 4, &core[size_t(y) * cw * 4], size_t(cw) * 4);
        const float sy = (float(y) + 0.5f) / float(k) - 0.5f;
        for (UINT x = 0; x < side; ++x)
        {
            const float sx = (float(x) + 0.5f) / float(k) - 0.5f; // 0 .. T within a band
            Bilinear(ext, ew, eh, std::min(sx, float(T) - 0.5f), sy, row + size_t(x) * 4);
            Bilinear(ext, ew, eh, std::max(float(T) + sx, float(T) - 0.5f), sy, row + size_t(side + cw + x) * 4);
            row[size_t(x) * 4 + 3] = row[size_t(side + cw + x) * 4 + 3] = 255;
        }
    }
    out.width = W;
    out.height = H;
    out.core0 = float(side) / float(W);
    out.core1 = float(side + cw) / float(W);
    return true;
}

bool S1MenuScene::Load(const FrontEndPack& pack, std::string* error)
{
    if (!pack.LoadMenuObjects(objects_, error)) return false;
    const MenuObject* letter = objects_.Find("ALETTER");
    if (!letter)
    {
        if (error) *error = "the pack has no letter cube (ALETTER)";
        return false;
    }
    letters_.assign(letter->variants, MeshRange());
    for (uint32_t v = 0; v < letter->variants; ++v)
    {
        const std::vector<const MenuPart*> parts = objects_.Parts("ALETTER", v);
        if (parts.size() != 1)
        {
            if (error) *error = "the letter cube's frame " + std::to_string(v) + " is not one part";
            return false;
        }
        letters_[v] = {parts[0]->indexStart, parts[0]->indexCount};
    }
    // Keep the maquettes' measured face colours through the unlit menu pass. A moving light
    // would change the original palette as each preview turns. Only the car row gets race lighting.
    size_t modelParts = 0;
    for (int t = 0; t < kTracks; ++t)
    {
        models_[t].clear();
        const std::string name = "AMAP" + std::to_string(t + 1);
        if (!objects_.Find(name)) continue;
        for (const MenuPart* p : objects_.Parts(name, 0))
            if (modelParts < kMaxModelParts)
            {
                models_[t].push_back({p->indexStart, p->indexCount});
                ++modelParts;
            }
    }
    // The screens' pictures: the pages' is required, the name ring's and the track row's fall back to it; the car row's
    // and LOADING's are decoded as the cars load or on first use.
    pack_ = &pack;
    if (!LoadPicture(pack, kPictures[0], pictures_[0], error)) return false;
    pictureNames_[0] = kPictures[0];
    for (int i = 1; i < 3; ++i)
    {
        std::string why;
        if (!LoadPicture(pack, kPictures[i], pictures_[i], &why))
        {
            LogWarn("[s1-menu] %s: %s (the pages' picture stands in)", kPictures[i], why.c_str());
            pictures_[i] = pictures_[0];
        }
        pictureNames_[i] = kPictures[i];
    }
    menuVertices_ = objects_.vertices.size();
    menuIndices_ = objects_.indices.size();
    menuAtlasRows_ = objects_.atlasHeight;
    menuHd_ = objects_.hd;
    screen_ = 1;
    draws_.assign(kMaxCubes + kMaxModelParts + kMaxCarParts, DrawItem());
    wasShown_.assign(draws_.size(), false);
    for (DrawItem& d : draws_)
    {
        d.mesh = letters_[0];
        XMStoreFloat4x4(&d.world, XMMatrixIdentity());
        d.prevWorld = d.world;
        d.tint = XMFLOAT4(1, 1, 1, 1);
        d.flags = kDrawHidden;
    }
    camera_ = CameraFor(S1MenuFrame());
    const ScreenBackdrop& b = pictures_[0];
    LogInfo("[s1-menu] letter cube: %u frames (%zu HD materials tagged); %zu maquette parts; pictures %ux%u with their "
            "extensions (core u %.3f .. %.3f)",
            letter->variants, objects_.hdTagged, modelParts, b.width, b.height, b.core0, b.core1);
    return true;
}

CameraState S1MenuScene::CameraFor(const S1MenuFrame& frame)
{
    CameraState c = {};
    const float m = 1.0f / s1scene::kUnitsPerMetre;
    if (frame.freeCamera)
    {
        // The original's camera block: the view along -z turned by pitch about x, then by yaw about y (the cubes' sense;
        // the engine's rotation about y runs the other way).
        const XMMATRIX r = XMMatrixRotationX(frame.pitch) * XMMatrixRotationY(-frame.yaw);
        XMFLOAT3 f, u;
        XMStoreFloat3(&f, XMVector3TransformNormal(XMVectorSet(0, 0, -1, 0), r));
        XMStoreFloat3(&u, XMVector3TransformNormal(XMVectorSet(0, 1, 0, 0), r));
        // Back up along the view, including the yaw of the moving name ring.
        const float back = s1scene::kEyeBack;
        c.eye = XMFLOAT3((frame.eyeX - back * f.x) * m, (frame.eyeY - back * f.y) * m, (frame.eyeZ - back * f.z) * m);
        c.target = XMFLOAT3(c.eye.x + 10.0f * f.x, c.eye.y + 10.0f * f.y, c.eye.z + 10.0f * f.z);
        c.up = u;
    }
    else
    {
        const float z = (frame.eyeZ + s1scene::kEyeBack) * m;
        c.eye = XMFLOAT3(0.0f, 0.0f, z);
        c.target = XMFLOAT3(0.0f, 0.0f, z - 10.0f);
        // A positive roll turns the picture counter-clockwise: the camera's top leans to its right (world -x).
        c.up = XMFLOAT3(-std::sin(frame.roll), std::cos(frame.roll), 0.0f);
    }
    c.fovY = 2.0f * std::atan(1.0f / s1scene::kFocalRows);
    c.pixelAspect = s1scene::kPixelAspect;
    return c;
}

XMFLOAT4X4 S1MenuScene::CubeWorld(const S1MenuCube& c)
{
    const float m = 1.0f / s1scene::kUnitsPerMetre;
    XMFLOAT4X4 w;
    XMStoreFloat4x4(&w, XMMatrixRotationX(c.rx) * XMMatrixRotationY(-c.ry) * XMMatrixTranslation(c.x * m, c.y * m, c.z * m));
    return w;
}

XMFLOAT4X4 S1MenuScene::ModelWorld(const S1MenuModelPlace& p)
{
    const float m = 1.0f / s1scene::kUnitsPerMetre;
    XMFLOAT4X4 w;
    XMStoreFloat4x4(&w, XMMatrixRotationY(-p.ry) * XMMatrixTranslation(p.x * m, p.y * m, p.z * m));
    return w;
}

XMFLOAT4X4 S1MenuScene::CarWorld(const S1MenuCarPlace& c)
{
    // The race car's model space is the original's at angle 0: nose along -z, y up from the road, in metres.
    const float m = 1.0f / s1scene::kUnitsPerMetre;
    XMFLOAT4X4 w;
    XMStoreFloat4x4(&w, XMMatrixRotationY(-c.ry) * XMMatrixTranslation(c.x * m, c.y * m, c.z * m));
    return w;
}

bool S1MenuScene::CachePicture(int screen, int loadingTrack)
{
    std::string name;
    if (screen == 4) name = kPictures[3];
    else if (screen == 5) name = "LOAD" + std::to_string(std::clamp(loadingTrack, 1, kTracks)) + "H.PCX";
    else if (screen == 6) name = "CHAMP" + std::to_string(std::clamp(loadingTrack, 0, 7)) + "H.PCX";
    if (!name.empty() && pictureNames_[screen - 1] != name && pack_)
    {
        std::string why;
        ScreenBackdrop b;
        if (LoadPicture(*pack_, name.c_str(), b, &why)) pictures_[screen - 1] = std::move(b);
        else
        {
            LogWarn("[s1-menu] %s: %s (the pages' picture stands in)", name.c_str(), why.c_str());
            pictures_[screen - 1] = pictures_[0];
        }
        pictureNames_[screen - 1] = name;
        return true;
    }
    return false;
}

void S1MenuScene::PrepareCarPictures(int loadingTrack)
{
    if (screen_ != 4) CachePicture(4, loadingTrack);
    if (screen_ != 5) CachePicture(5, loadingTrack);
}

void S1MenuScene::ShowPicture(int screen, int loadingTrack)
{
    screen = std::clamp(screen, 1, kScreens);
    const bool changed = CachePicture(screen, loadingTrack);
    if (changed || screen != screen_)
    {
        screen_ = screen;
        ++version_;
    }
}

bool S1MenuScene::AddCars(const S1RaceCars& cars, std::string* error)
{
    // Back to the menu objects alone, then the cars after them: their indices, atlas rows and HD materials moved past
    // the menu's.
    objects_.vertices.resize(menuVertices_);
    objects_.indices.resize(menuIndices_);
    objects_.atlas.resize(size_t(256) * menuAtlasRows_ * 4);
    objects_.atlasHeight = menuAtlasRows_;
    objects_.hd = menuHd_;
    carModels_.clear();
    carsTrack_.clear();
    size_t largest = 0; // the cars drawn at once (kNearCars on each side of the camera's) must fit their slots
    for (const S1RaceCarModel& m : cars.models)
        if (m.present) largest = std::max(largest, 2 + m.wheels.size());
    if (largest * size_t(2 * kNearCars + 1) > kMaxCarParts)
    {
        if (error) *error = "the cars have too many parts for the car row";
        return false;
    }
    const uint32_t vBase = uint32_t(objects_.vertices.size()), iBase = uint32_t(objects_.indices.size());
    const uint32_t rowBase = objects_.atlasHeight;
    const uint32_t hdBase = uint32_t(objects_.hd.rects.size() / 4);
    for (Vertex v : cars.vertices)
    {
        if (IsAtlasPattern(v.pattern & 0xFFu)) v.texBase += rowBase * 256u;
        const uint32_t hd = (v.pattern >> 16) & kHdMaterialMask;
        if (hd) v.pattern = (v.pattern & ~(kHdMaterialMask << 16)) | ((hd + hdBase) << 16);
        objects_.vertices.push_back(v);
    }
    for (uint32_t i : cars.indices) objects_.indices.push_back(i + vBase);
    objects_.atlas.insert(objects_.atlas.end(), cars.atlas.begin(), cars.atlas.end());
    objects_.atlasHeight += cars.atlasRows;
    if (!cars.hd.rects.empty())
    {
        // One HD atlas: the menu's at the top, the cars' below it.
        HdTexturePack& hd = objects_.hd;
        const UINT w = std::max(hd.width, cars.hd.width), top = hd.height, h = hd.height + cars.hd.height;
        std::vector<uint8_t> rgba(size_t(w) * h * 4, 0);
        for (UINT y = 0; y < hd.height; ++y)
            std::memcpy(&rgba[size_t(y) * w * 4], &hd.rgba[size_t(y) * hd.width * 4], size_t(hd.width) * 4);
        for (UINT y = 0; y < cars.hd.height; ++y)
            std::memcpy(&rgba[(size_t(top + y) * w) * 4], &cars.hd.rgba[size_t(y) * cars.hd.width * 4], size_t(cars.hd.width) * 4);
        hd.rgba = std::move(rgba);
        hd.width = w;
        hd.height = h;
        for (size_t k = 0; k < cars.hd.rects.size(); k += 4)
        {
            hd.rects.push_back(cars.hd.rects[k]);
            hd.rects.push_back(cars.hd.rects[k + 1] + top);
            hd.rects.push_back(cars.hd.rects[k + 2]);
            hd.rects.push_back(cars.hd.rects[k + 3]);
        }
        hd.materials = uint32_t(hd.rects.size() / 4);
    }
    auto moved = [&](MeshRange r) { return MeshRange{r.indexStart + iBase, r.indexCount}; };
    carModels_ = cars.models;
    for (S1RaceCarModel& m : carModels_)
    {
        m.body = moved(m.body);
        m.alternate = moved(m.alternate);
        m.glass = moved(m.glass);
        for (S1RaceCarModel::Wheel& w : m.wheels) w.mesh = moved(w.mesh);
    }
    carsTrack_ = cars.track;
    // Every car draw starts hidden (the slots after the cubes and the maquettes).
    for (size_t i = kMaxCubes + kMaxModelParts; i < draws_.size(); ++i)
    {
        draws_[i].flags = kDrawHidden;
        wasShown_[i] = false;
    }
    size_t present = 0;
    for (const S1RaceCarModel& m : carModels_) present += m.present ? 1 : 0;
    LogInfo("[s1-menu] the race cars of %s: %zu models, %zu vertices, %zu triangles, %u atlas rows, %zu HD materials "
            "(%zu vertices tagged)",
            WideToUtf8(cars.track).c_str(), present, cars.vertices.size(), cars.indices.size() / 3, cars.atlasRows,
            cars.hd.rects.size() / 4, cars.hdTagged);
    return true;
}

void S1MenuScene::AddRingTargets(MenuPointer& pointer, unsigned width, unsigned height) const
{
    if (screen_ != 2 || !width || !height) return;
    // Same view and pixel aspect as the renderer. Cover the actual projected
    // vertices, including the drop and tilt of each moving cube.
    const XMMATRIX view = XMMatrixLookAtLH(XMLoadFloat3(&camera_.eye), XMLoadFloat3(&camera_.target),
                                          XMLoadFloat3(&camera_.up));
    const float focal = 0.5f * float(height) / std::tan(0.5f * camera_.fovY);
    struct Letter { float depth, x0, y0, x1, y1; int letter; };
    std::vector<Letter> visible;
    for (int n = 0; n < s1ring::kLetters; ++n)
    {
        if (!wasShown_[n]) continue;
        const DrawItem& d = draws_[n];
        const XMMATRIX transform = XMLoadFloat4x4(&d.world) * view;
        Letter r{1e9f, float(width), float(height), 0.0f, 0.0f, n};
        for (unsigned i = 0; i < d.mesh.indexCount; ++i)
        {
            const auto& v = objects_.vertices[objects_.indices[d.mesh.indexStart + i]];
            XMFLOAT3 p;
            XMStoreFloat3(&p, XMVector3TransformCoord(XMLoadFloat3(&v.pos), transform));
            if (p.z <= 0.0f) continue;
            const float x = 0.5f * float(width) + focal * p.x / (p.z * camera_.pixelAspect);
            const float y = 0.5f * float(height) - focal * p.y / p.z;
            r.depth = std::min(p.z, r.depth);
            r.x0 = std::min(x, r.x0);
            r.y0 = std::min(y, r.y0);
            r.x1 = std::max(x, r.x1);
            r.y1 = std::max(y, r.y1);
        }
        if (r.x0 < r.x1 && r.y0 < r.y1) visible.push_back(r);
    }
    std::sort(visible.begin(), visible.end(), [](const Letter& a, const Letter& b) { return a.depth > b.depth; });
    for (const auto& r : visible) pointer.Add(r.x0, r.y0, r.x1, r.y1, MenuAction::RingLetter, r.letter);
}

void S1MenuScene::Apply(const S1MenuFrame& frame)
{
    camera_ = CameraFor(frame);
    ShowPicture(frame.screen, frame.loadingTrack);
    // Each cube keeps its slot (line, letter) from frame to frame, each maquette part its own: the motion vectors
    // follow them.
    std::vector<bool> now(draws_.size(), false);
    shown_ = 0;
    modelsShown_ = 0;
    carsShown_ = 0;
    auto place = [&](size_t slot, MeshRange mesh, const XMFLOAT4X4& w) {
        DrawItem& d = draws_[slot];
        d.mesh = mesh;
        d.prevWorld = wasShown_[slot] && !frame.cut ? d.world : w;
        d.world = w;
        d.flags = 0;
        d.reflect = 0.0f;
        d.cabin = XMFLOAT4(0, 0, 0, 0);
        d.extra = XMFLOAT4(0, 0, 0, 0);
        now[slot] = true;
    };
    for (const S1MenuCube& c : frame.cubes)
    {
        if (c.slot >= kMaxCubes) continue;
        const unsigned v = c.ch >= 32 && unsigned(c.ch - 32) < letters_.size() ? unsigned(c.ch - 32) : 0u;
        place(c.slot, letters_[v], CubeWorld(c));
        ++shown_;
    }
    for (const S1MenuModelPlace& p : frame.models)
    {
        if (!HasModel(p.track)) continue;
        size_t slot = kMaxCubes;
        for (int t = 0; t + 1 < p.track; ++t) slot += models_[t].size();
        const XMFLOAT4X4 w = ModelWorld(p);
        for (const MeshRange& r : models_[size_t(p.track - 1)]) place(slot++, r, w);
        ++modelsShown_;
    }
    // The race cars: the ones near the camera (the others are out of view: 4000 apart, the camera 1300 in front), each
    // drawn as in the race: the clear-coated body (ray-traced reflections), its glass (the race's glass look), the
    // wheels at rest at their places. A car's slots follow its place in the row (motion vectors across frames).
    size_t carSlot = kMaxCubes + kMaxModelParts;
    const float camera = -frame.eyeX / s1car::kSpacing;
    for (size_t k = 0; k < frame.cars.size(); ++k)
    {
        const S1MenuCarPlace& c = frame.cars[k];
        if (!HasCar(c.model) || std::fabs(float(k) - camera) > float(kNearCars) + 0.5f) continue;
        const S1RaceCarModel& m = carModels_[size_t(c.model)];
        const size_t need = 2 + m.wheels.size();
        if (carSlot + need > draws_.size()) break;
        const XMFLOAT4X4 w = CarWorld(c);
        place(carSlot, c.paint && m.alternate.indexCount ? m.alternate : m.body, w);
        draws_[carSlot].reflect = 1.0f; // clear-coated paint
        draws_[carSlot].cabin = m.cabin;
        ++carSlot;
        place(carSlot, m.glass, w);
        draws_[carSlot].reflect = 1.0f;
        draws_[carSlot].cabin = m.cabin;
        draws_[carSlot].flags = kDrawCarGlass;
        draws_[carSlot].extra = XMFLOAT4(float(c.model), -1.0f, 0.0f, 0.0f); // its wipers parked
        ++carSlot;
        const XMMATRIX world = XMLoadFloat4x4(&w);
        for (const S1RaceCarModel::Wheel& wh : m.wheels)
        {
            XMFLOAT4X4 ww;
            XMStoreFloat4x4(&ww, XMMatrixTranslation(wh.offset.x + wh.displayX, wh.offset.y, wh.offset.z) * world);
            place(carSlot++, wh.mesh, ww);
        }
        ++carsShown_;
    }
    for (size_t i = 0; i < draws_.size(); ++i)
    {
        if (!now[i]) draws_[i].flags = kDrawHidden;
        wasShown_[i] = now[i];
    }
}

void S1MenuScene::Clear()
{
    shown_ = 0;
    modelsShown_ = 0;
    carsShown_ = 0;
    for (size_t i = 0; i < draws_.size(); ++i)
    {
        draws_[i].flags = kDrawHidden;
        wasShown_[i] = false;
    }
}
