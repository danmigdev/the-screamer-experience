#include "ContentPack.h"

#include "ScreamerScene.h"

#include <wincodec.h>

#include <cmath>
#include <cstdarg>
#include <cstring>
#include <fstream>

using namespace DirectX;

namespace
{
constexpr uint32_t kVersion = 1;
constexpr uint32_t kMaxLayers = 256;
constexpr UINT kMaxLayerSize = 4096;
constexpr UINT kSkyW = 512, kSkyH = 256;
constexpr UINT kMaxAtlasHeight = 16384; // D3D12 texture limit (the sky goes into the atlas)
// The engine's speedometer: km/h = m/s * 256 * 340 / 21000 (ScreamerScene.cpp kKmhPerMs).
constexpr float kKmhPerMs = 256.0f * 340.0f / 21000.0f;

std::string Format(const char* fmt, ...)
{
    char buf[1024];
    va_list a;
    va_start(a, fmt);
    vsnprintf(buf, sizeof(buf), fmt, a);
    va_end(a);
    return buf;
}

template <typename T>
T Get(const uint8_t* p)
{
    T v;
    std::memcpy(&v, p, sizeof(T));
    return v;
}

bool Finite(const XMFLOAT3& v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }

// PNG / JPEG bytes -> RGBA8 (straight alpha) with WIC.
bool DecodeImage(const uint8_t* data, size_t size, std::vector<uint8_t>& rgba, UINT& w, UINT& h)
{
    if (size == 0 || size > 0x7FFFFFFFu) return false;
    ComPtr<IWICImagingFactory> factory;
    ComPtr<IWICStream> stream;
    ComPtr<IWICBitmapDecoder> decoder;
    ComPtr<IWICBitmapFrameDecode> frame;
    ComPtr<IWICFormatConverter> converter;
    if (FAILED(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&factory))) ||
        FAILED(factory->CreateStream(&stream)) ||
        FAILED(stream->InitializeFromMemory(const_cast<BYTE*>(data), static_cast<DWORD>(size))) ||
        FAILED(factory->CreateDecoderFromStream(stream.Get(), nullptr, WICDecodeMetadataCacheOnDemand, &decoder)) ||
        FAILED(decoder->GetFrame(0, &frame)) || FAILED(frame->GetSize(&w, &h)))
        return false;
    if (w == 0 || h == 0 || w > 8192 || h > 8192) return false;
    if (FAILED(factory->CreateFormatConverter(&converter)) ||
        FAILED(converter->Initialize(frame.Get(), GUID_WICPixelFormat32bppRGBA, WICBitmapDitherTypeNone, nullptr, 0.0,
                                     WICBitmapPaletteTypeCustom)))
        return false;
    rgba.resize(size_t(w) * h * 4);
    return SUCCEEDED(converter->CopyPixels(nullptr, w * 4, static_cast<UINT>(rgba.size()), rgba.data()));
}

// Bilinear resampling of an RGBA8 image (merging packs of different texture sizes).
std::vector<uint8_t> Resample(const std::vector<uint8_t>& src, UINT sw, UINT sh, UINT dw, UINT dh)
{
    std::vector<uint8_t> out(size_t(dw) * dh * 4);
    for (UINT y = 0; y < dh; ++y)
    {
        const float fy = std::max(0.0f, (float(y) + 0.5f) * float(sh) / float(dh) - 0.5f);
        const UINT y0 = std::min(static_cast<UINT>(fy), sh - 1), y1 = std::min(y0 + 1, sh - 1);
        const float ty = fy - float(y0);
        for (UINT x = 0; x < dw; ++x)
        {
            const float fx = std::max(0.0f, (float(x) + 0.5f) * float(sw) / float(dw) - 0.5f);
            const UINT x0 = std::min(static_cast<UINT>(fx), sw - 1), x1 = std::min(x0 + 1, sw - 1);
            const float tx = fx - float(x0);
            for (UINT c = 0; c < 4; ++c)
            {
                const float a = src[(size_t(y0) * sw + x0) * 4 + c] * (1 - tx) + src[(size_t(y0) * sw + x1) * 4 + c] * tx;
                const float b = src[(size_t(y1) * sw + x0) * 4 + c] * (1 - tx) + src[(size_t(y1) * sw + x1) * 4 + c] * tx;
                out[(size_t(y) * dw + x) * 4 + c] = static_cast<uint8_t>(a * (1 - ty) + b * ty + 0.5f);
            }
        }
    }
    return out;
}

std::vector<std::wstring> DiscoverCarPacks(const std::wstring& trackPack)
{
    const size_t slash = trackPack.find_last_of(L"\\/");
    const std::wstring dir = (slash == std::wstring::npos ? std::wstring(L".") : trackPack.substr(0, slash)) +
                             L"\\..\\cars\\";
    std::vector<std::wstring> out;
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW((dir + L"*.scpk").c_str(), &fd);
    if (h != INVALID_HANDLE_VALUE)
    {
        do
        {
            if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) out.push_back(dir + fd.cFileName);
        } while (FindNextFileW(h, &fd));
        FindClose(h);
    }
    std::sort(out.begin(), out.end());
    return out;
}
} // namespace

// ---- .scpk reader ---------------------------------------------------------------------------

std::string ContentPack::Meta(const char* key) const
{
    auto it = meta.find(key);
    return it == meta.end() ? std::string("?") : it->second;
}

const ContentPack::Part* ContentPack::FindPart(uint32_t kind) const
{
    for (const Part& p : parts)
        if (p.kind == kind) return &p;
    return nullptr;
}

bool ContentPack::Load(const std::wstring& path, std::string& error)
{
    *this = ContentPack{};
    file = path;
    std::ifstream f(path, std::ios::binary);
    if (!f)
    {
        error = "cannot open the file";
        return false;
    }
    const std::vector<uint8_t> data((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    if (data.size() < 16 || std::memcmp(data.data(), "SCPK", 4) != 0)
    {
        error = "not a .scpk content pack (build one with tools/content/pack_build.py)";
        return false;
    }
    const uint32_t version = Get<uint32_t>(&data[4]);
    type = Get<uint32_t>(&data[8]);
    const uint32_t count = Get<uint32_t>(&data[12]);
    if (version != kVersion)
    {
        error = Format("format version %u (this engine reads %u): rebuild it with tools/content/pack_build.py",
                       version, kVersion);
        return false;
    }
    if (type != kTrack && type != kCar)
    {
        error = Format("unknown pack type %u", type);
        return false;
    }

    size_t pos = 16;
    for (uint32_t c = 0; c < count; ++c)
    {
        if (data.size() - pos < 8)
        {
            error = "truncated chunk header";
            return false;
        }
        const std::string tag(reinterpret_cast<const char*>(&data[pos]), 4);
        const uint32_t size = Get<uint32_t>(&data[pos + 4]);
        if (size > data.size() - pos - 8)
        {
            error = "chunk " + tag + " is truncated";
            return false;
        }
        const uint8_t* b = data.data() + pos + 8;
        pos = std::min(data.size(), pos + 8 + size + (4 - size % 4) % 4);
        auto bad = [&](const char* what) {
            error = "chunk " + tag + ": " + what;
            return false;
        };

        if (tag == "META")
        {
            const std::string text(reinterpret_cast<const char*>(b), size);
            size_t s = 0;
            while (s < text.size())
            {
                size_t e = text.find('\n', s);
                if (e == std::string::npos) e = text.size();
                const std::string line = text.substr(s, e - s);
                const size_t eq = line.find('=');
                if (eq != std::string::npos) meta[line.substr(0, eq)] = line.substr(eq + 1);
                s = e + 1;
            }
        }
        else if (tag == "VERT")
        {
            if (size % sizeof(Vertex)) return bad("size is not a multiple of 48");
            vertices.resize(size / sizeof(Vertex));
            std::memcpy(vertices.data(), b, size);
        }
        else if (tag == "INDX")
        {
            if (size % 4) return bad("size is not a multiple of 4");
            indices.resize(size / 4);
            std::memcpy(indices.data(), b, size);
        }
        else if (tag == "PART")
        {
            if (size % 64) return bad("size is not a multiple of 64");
            for (uint32_t k = 0; k < size / 64; ++k)
            {
                const uint8_t* r = b + size_t(k) * 64;
                Part p;
                p.name.assign(reinterpret_cast<const char*>(r), strnlen(reinterpret_cast<const char*>(r), 32));
                p.range.indexStart = Get<uint32_t>(r + 32);
                p.range.indexCount = Get<uint32_t>(r + 36);
                p.kind = Get<uint32_t>(r + 40);
                p.offset = XMFLOAT3(Get<float>(r + 48), Get<float>(r + 52), Get<float>(r + 56));
                p.radius = Get<float>(r + 60);
                parts.push_back(p);
            }
        }
        else if (tag == "TEXS")
        {
            if (size < 8) return bad("too short");
            layerSize = Get<uint32_t>(b);
            const uint32_t n = Get<uint32_t>(b + 4);
            if (n > kMaxLayers) return bad("too many texture layers");
            if (layerSize < 4 || layerSize > kMaxLayerSize || (layerSize & (layerSize - 1)))
                return bad("layer size must be a power of two up to 4096");
            size_t p = 8;
            for (uint32_t k = 0; k < n; ++k)
            {
                if (size - p < 4) return bad("truncated");
                const uint32_t len = Get<uint32_t>(b + p);
                if (len > size - p - 4) return bad("layer truncated");
                std::vector<uint8_t> rgba;
                UINT w = 0, h = 0;
                if (!DecodeImage(b + p + 4, len, rgba, w, h)) return bad("a texture layer cannot be decoded");
                if (w != layerSize || h != layerSize) return bad("a texture layer has the wrong size");
                layers.push_back(std::move(rgba));
                p += 4 + size_t(len) + (4 - len % 4) % 4;
            }
        }
        else if (tag == "CARS")
        {
            if (size < 40) return bad("too short");
            float v[10];
            std::memcpy(v, b, sizeof(v));
            car = CarStats{v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], v[9]};
            hasCar = true;
        }
        else if (tag == "ENVR")
        {
            if (size < 32) return bad("too short");
            fog = XMFLOAT3(Get<float>(b), Get<float>(b + 4), Get<float>(b + 8));
            skyTop = XMFLOAT3(Get<float>(b + 12), Get<float>(b + 16), Get<float>(b + 20));
            laps = Get<uint32_t>(b + 24);
            hasEnvironment = true;
        }
        else if (tag == "SKY_")
        {
            if (size < 4 || Get<uint32_t>(b) > size - 4) return bad("truncated");
            UINT w = 0, h = 0;
            if (!DecodeImage(b + 4, Get<uint32_t>(b), skyRgba, w, h)) return bad("the panorama cannot be decoded");
            if (w != kSkyW || h != kSkyH) skyRgba = Resample(skyRgba, w, h, kSkyW, kSkyH);
        }
        else if (tag == "PATH" || tag == "GRID")
        {
            if (size < 4) return bad("too short");
            const uint32_t n = Get<uint32_t>(b);
            if (n > 1000000 || size != 4 + size_t(n) * 16) return bad("size does not match its point count");
            std::vector<XMFLOAT4> pts(n);
            std::memcpy(pts.data(), b + 4, size_t(n) * 16);
            if (tag == "PATH") paths.push_back(std::move(pts));
            else grid = std::move(pts);
        }
        // Unknown chunks are skipped: newer builders may add some.
    }

    // ---- validation: nothing out of range reaches the renderer ----
    if (vertices.empty() || indices.empty() || indices.size() % 3)
    {
        error = "no geometry, or an index count that is not a multiple of 3";
        return false;
    }
    const uint32_t vcount = static_cast<uint32_t>(vertices.size());
    for (uint32_t i : indices)
        if (i >= vcount)
        {
            error = "index out of range";
            return false;
        }
    for (Vertex& v : vertices)
    {
        if ((v.pattern & 0xFFu) != kPatternPack)
        {
            error = "a vertex is not a pack material (pattern 7)";
            return false;
        }
        v.pattern &= 0x3FFFu; // pattern + depth layer only (no HD-pack tags)
        if (v.texBase != kNoTexture && v.texBase >= layers.size())
        {
            error = "texture layer out of range";
            return false;
        }
        if (!Finite(v.pos) || !Finite(v.normal))
        {
            error = "non-finite vertex";
            return false;
        }
    }
    for (const Part& p : parts)
    {
        if (p.range.indexStart % 3 || p.range.indexCount % 3 || p.range.indexCount == 0 ||
            size_t(p.range.indexStart) + p.range.indexCount > indices.size() || !Finite(p.offset))
        {
            error = "part " + p.name + ": bad index range";
            return false;
        }
    }
    auto countKind = [&](uint32_t kind) {
        size_t n = 0;
        for (const Part& p : parts) n += p.kind == kind;
        return n;
    };
    if (type == kCar)
    {
        if (countKind(kPartBody) != 1 || countKind(kPartWheel) != 4 || !hasCar)
        {
            error = "a car pack needs one body, four wheels and car data";
            return false;
        }
        if (!(car.topSpeed >= 10.0f && car.topSpeed <= 150.0f) || !(car.grip >= 5.0f && car.grip <= 60.0f))
        {
            error = "car data out of range (top speed, grip)";
            return false;
        }
    }
    else
    {
        if (countKind(kPartTrack) != 1)
        {
            error = "a track pack needs exactly one track part";
            return false;
        }
        if (paths.empty() || paths.size() > kMaxSlots || (!grid.empty() && grid.size() != paths.size()))
        {
            error = "a track pack needs 1 to 10 racing lines, one per grid slot";
            return false;
        }
        for (const auto& p : paths)
        {
            if (p.size() < 4)
            {
                error = "racing line with fewer than 4 points";
                return false;
            }
            for (const XMFLOAT4& q : p)
                if (!std::isfinite(q.x) || !std::isfinite(q.y) || !std::isfinite(q.z) || !std::isfinite(q.w))
                {
                    error = "non-finite racing line point";
                    return false;
                }
        }
    }
    return true;
}

// ---- assembling packs into a ScreamerScene -------------------------------------------------------

struct PackLoader
{
    ScreamerScene& s;
    std::vector<ScreamerScene::CarModel> models;
    std::vector<ContentPack::CarStats> stats;
    std::vector<std::pair<UINT, std::vector<uint8_t>>> layers; // (size, RGBA) in global layer order

    // Appends a pack's vertices and indices to the scene; returns the index base.
    uint32_t Append(ContentPack& p)
    {
        const uint32_t layerBase = static_cast<uint32_t>(layers.size());
        for (auto& l : p.layers) layers.push_back({p.layerSize, std::move(l)});
        const uint32_t vbase = static_cast<uint32_t>(s.vertices_.size());
        const uint32_t ibase = static_cast<uint32_t>(s.indices_.size());
        s.vertices_.reserve(s.vertices_.size() + p.vertices.size());
        for (Vertex v : p.vertices)
        {
            if (v.texBase != ContentPack::kNoTexture) v.texBase += layerBase;
            s.vertices_.push_back(v);
        }
        s.indices_.reserve(s.indices_.size() + p.indices.size());
        for (uint32_t i : p.indices) s.indices_.push_back(i + vbase);
        return ibase;
    }

    static MeshRange Range(const ContentPack::Part& part, uint32_t ibase)
    {
        MeshRange r;
        r.indexStart = ibase + part.range.indexStart;
        r.indexCount = part.range.indexCount;
        return r;
    }

    void AddSky(const ContentPack& t)
    {
        s.skyRow_ = 0; // procedural gradient unless the pack brings a panorama
        if (t.skyRgba.empty()) return;
        if (s.atlas_.empty())
        {
            s.atlasW_ = 256;
            s.atlasH_ = 1;
            s.atlas_.assign(256 * 4, 255); // row 0: white (SkyRow 0 means "no panorama")
        }
        if (s.atlasW_ != 256 || s.atlasH_ + 512 > kMaxAtlasHeight)
        {
            LogWarn("Track pack sky: no room in the texture atlas, gradient sky used");
            return;
        }
        // Engine layout: two 256x256 blocks, x 0..255 then x 256..511 (Scene.hlsl PSSky).
        const UINT row = s.atlasH_;
        s.atlas_.resize(size_t(256) * (s.atlasH_ + 512) * 4);
        for (UINT half = 0; half < 2; ++half)
            for (UINT y = 0; y < 256; ++y)
                std::memcpy(&s.atlas_[size_t(row + half * 256 + y) * 256 * 4], &t.skyRgba[(size_t(y) * 512 + half * 256) * 4],
                            256 * 4);
        s.atlasH_ += 512;
        s.skyRow_ = row;
    }

    void MergeTextures()
    {
        if (layers.empty()) return;
        UINT size = 0;
        for (const auto& l : layers) size = std::max(size, l.first);
        PackTextureArray& a = s.packTextures_;
        a.size = size;
        a.layers = static_cast<UINT>(layers.size());
        const size_t bytes = size_t(size) * size * 4;
        a.rgba.resize(bytes * a.layers);
        for (size_t k = 0; k < layers.size(); ++k)
        {
            const auto& l = layers[k];
            if (l.first == size) std::memcpy(&a.rgba[k * bytes], l.second.data(), bytes);
            else std::memcpy(&a.rgba[k * bytes], Resample(l.second, l.first, l.first, size, size).data(), bytes);
        }
        LogInfo("Pack textures: %u layers of %ux%u (%.1f MB without mips)", a.layers, size, size,
                double(a.rgba.size()) / 1048576.0);
    }

    bool Run(const std::wstring& trackPack, std::vector<std::wstring> carPacks, bool packCarsOnly)
    {
        const bool original = !s.models_.empty(); // ScreamerScene::Load ran (game data)
        std::string err;
        if (!trackPack.empty())
        {
            ContentPack t;
            if (!t.Load(trackPack, err))
            {
                LogError("Track pack %s: %s", WideToUtf8(trackPack).c_str(), err.c_str());
                return false;
            }
            if (t.type != ContentPack::kTrack)
            {
                LogError("%s is a car pack: use --car-pack", WideToUtf8(trackPack).c_str());
                return false;
            }
            const uint32_t ibase = Append(t);
            s.track_ = Range(*t.FindPart(ContentPack::kPartTrack), ibase);
            s.paths_.clear();
            for (const auto& src : t.paths)
            {
                ScreamerScene::Path p;
                const size_t n = src.size();
                p.points.resize(n);
                p.bank.resize(n);
                for (size_t k = 0; k < n; ++k)
                {
                    p.points[k] = XMFLOAT3(src[k].x, src[k].y, src[k].z);
                    p.bank[k] = src[k].w;
                }
                p.dist.assign(n + 1, 0.0f);
                for (size_t k = 1; k <= n; ++k)
                    p.dist[k] = p.dist[k - 1] + XMVectorGetX(XMVector3Length(XMLoadFloat3(&p.points[k % n]) -
                                                                             XMLoadFloat3(&p.points[k - 1])));
                p.length = p.dist.back();
                s.paths_.push_back(std::move(p));
            }
            s.fog_ = t.fog;
            s.skyTop_ = t.skyTop;
            AddSky(t);
            LogInfo("Track pack \"%s\" %s by %s (licence %s): %zu vertices, %zu triangles, %zu grid slots, "
                    "%zu textures, lap %.0f m",
                    t.Meta("name").c_str(), t.Meta("version").c_str(), t.Meta("author").c_str(),
                    t.Meta("license").c_str(), t.vertices.size(), t.indices.size() / 3, t.paths.size(),
                    t.layers.size(), s.paths_[0].length);
            if (carPacks.empty() && !original)
            {
                carPacks = DiscoverCarPacks(trackPack);
                LogInfo("Car packs next to the track pack: %zu", carPacks.size());
            }
        }

        for (const std::wstring& path : carPacks)
        {
            ContentPack c;
            if (!c.Load(path, err))
            {
                LogError("Car pack %s: %s", WideToUtf8(path).c_str(), err.c_str());
                return false;
            }
            if (c.type != ContentPack::kCar)
            {
                LogError("%s is a track pack: use --track-pack", WideToUtf8(path).c_str());
                return false;
            }
            const uint32_t ibase = Append(c);
            ScreamerScene::CarModel m;
            for (const ContentPack::Part& part : c.parts)
            {
                const MeshRange r = Range(part, ibase);
                if (part.kind == ContentPack::kPartBody)
                {
                    m.body = r;
                }
                else if (part.kind == ContentPack::kPartWheel)
                {
                    ScreamerScene::Wheel w;
                    w.mesh = r;
                    w.offset = part.offset;
                    w.radius = part.radius > 0.05f ? part.radius : 0.35f;
                    w.front = part.offset.z < 0.0f; // noses face -Z
                    w.spins = true;
                    w.smoke = true;
                    m.wheels.push_back(w);
                }
                else if (part.kind == ContentPack::kPartBrakeLamp ||
                         (part.kind == ContentPack::kPartBoostLamp && m.lamps.indexCount == 0))
                {
                    m.lamps = r;
                    m.lampKind = part.kind;
                }
            }
            m.wheelbase = c.car.wheelbase > 1.0f ? c.car.wheelbase : 2.6f;
            models.push_back(m);
            stats.push_back(c.car);
            LogInfo("Car pack \"%s\" %s by %s (licence %s): %zu triangles, %.2f m long, top speed %.0f km/h, grip %.2f g",
                    c.Meta("name").c_str(), c.Meta("version").c_str(), c.Meta("author").c_str(),
                    c.Meta("license").c_str(), c.indices.size() / 3, c.car.length, c.car.topSpeed * kKmhPerMs,
                    c.car.grip / 9.81f);
        }

        // Car models: pack cars take the first slots (car 0 is the followed car), the
        // original cars the others; or pack cars only.
        if (!models.empty())
        {
            if (packCarsOnly || !original) s.models_ = models;
            else s.models_.insert(s.models_.begin(), models.begin(), models.end());
        }
        else if (packCarsOnly)
        {
            LogError("--pack-cars-only needs at least one car pack");
            return false;
        }
        if (s.models_.empty())
        {
            LogError("No car models: give --car-pack FILE.scpk, put built car packs in cars\\ next to the track "
                     "pack's folder, or load an original track (--track)");
            return false;
        }
        if (s.paths_.empty())
        {
            LogError("No racing lines: give --track-pack or --track");
            return false;
        }

        // One car per racing line (grid slot), up to ten.
        const size_t cars = std::min<size_t>(s.paths_.size(), ContentPack::kMaxSlots);
        s.cars_.assign(cars, ScreamerScene::CarState{});
        s.carPositions_.assign(cars, XMFLOAT3(0, 0, 0));
        for (size_t k = 0; k < cars; ++k)
        {
            ScreamerScene::CarState& c = s.cars_[k];
            const size_t model = k % s.models_.size();
            if (model < stats.size())
            {
                // The pack's tuning, with a slight spread so the cars do not run in lockstep.
                c.topSpeed = stats[model].topSpeed * (1.0f - 0.012f * float(k % 4));
                c.grip = stats[model].grip * (1.0f - 0.01f * float(k % 3));
            }
            else
            {
                c.topSpeed = 60.0f + 1.4f * float((k * 7) % 5) - 0.5f * float(k); // as ScreamerScene::Load
                c.grip = 20.0f + 1.5f * float((k * 3) % 4);
            }
        }
        s.telemetry_.cars = static_cast<int>(cars);
        for (ScreamerScene::CarModel& m : s.models_) s.MeasureTreads(m); // pack wheels: tread width (effects)
        for (size_t k = 0; k < s.models_.size(); ++k)
        {
            // Lamps (lighting / weather) of the pack cars; the original models have theirs from Load.
            ScreamerScene::CarModel& m = s.models_[k];
            if (k >= models.size() || !m.heads.empty() || !m.rears.empty()) continue;
            s.FindLamps(m);
            LogInfo("Pack car model %zu lamps: %zu headlights, %zu rear lamps", k, m.heads.size(), m.rears.size());
        }
        MergeTextures();
        // Collision world and car footprints (feat/physics) from the scene as it is now: Load()
        // built them from the original track and cars, a pack track never runs Load().
        s.BuildCollision();

        // Restart: draws are rebuilt and the race re-simulated on the next Update.
        s.draws_.clear();
        s.carDrawStart_.clear();
        s.simTime_ = -1.0;
        s.firstUpdate_ = true;
        LogInfo("Scene with packs: %zu vertices, %zu triangles, %zu car models (%zu from packs), %zu cars",
                s.vertices_.size(), s.indices_.size() / 3, s.models_.size(), models.size(), cars);
        return true;
    }
};

bool ScreamerScene::LoadPacks(const std::wstring& trackPack, const std::vector<std::wstring>& carPacks,
                              bool packCarsOnly)
{
    PackLoader loader{*this, {}, {}, {}};
    return loader.Run(trackPack, carPacks, packCarsOnly);
}

// ---- --check-pack ----------------------------------------------------------------------------

namespace
{
struct Checker
{
    int problems = 0;
    void Fail(const char* fmt, ...)
    {
        char buf[1024];
        va_list a;
        va_start(a, fmt);
        vsnprintf(buf, sizeof(buf), fmt, a);
        va_end(a);
        LogError("check: %s", buf);
        ++problems;
    }
};

void CheckCarGeometry(const ContentPack& p, Checker& ck)
{
    int front = 0, left = 0;
    for (const ContentPack::Part& part : p.parts)
    {
        if (part.kind != ContentPack::kPartWheel) continue;
        front += part.offset.z < 0.0f;
        left += part.offset.x > 0.0f;
        const float ground = part.offset.y - part.radius;
        if (std::fabs(ground) > 0.06f) ck.Fail("wheel %s: lowest point at y = %.2f m (should touch y = 0)",
                                                part.name.c_str(), ground);
    }
    if (front != 2 || left != 2) ck.Fail("wheels: %d at the front (-Z), %d on the left (+X); expected 2 and 2", front, left);
    const ContentPack::Part* body = p.FindPart(ContentPack::kPartBody);
    XMFLOAT3 lo(1e9f, 1e9f, 1e9f), hi(-1e9f, -1e9f, -1e9f);
    for (uint32_t k = 0; k < body->range.indexCount; ++k)
    {
        const XMFLOAT3& v = p.vertices[p.indices[body->range.indexStart + k]].pos;
        lo = XMFLOAT3(std::min(lo.x, v.x), std::min(lo.y, v.y), std::min(lo.z, v.z));
        hi = XMFLOAT3(std::max(hi.x, v.x), std::max(hi.y, v.y), std::max(hi.z, v.z));
    }
    const float length = hi.z - lo.z, width = hi.x - lo.x;
    LogInfo("  body bounds: x %.2f..%.2f, y %.2f..%.2f, z %.2f..%.2f (length %.2f m, width %.2f m)", lo.x, hi.x, lo.y,
            hi.y, lo.z, hi.z, length, width);
    if (std::fabs(length - p.car.length) > 0.05f * p.car.length) ck.Fail("body length differs from the car data");
    if (length < 2.0f || length > 8.0f) ck.Fail("car length %.2f m out of range", length);
}

void CheckTrackData(const ContentPack& p, Checker& ck)
{
    LogInfo("  environment: fog %.2f %.2f %.2f, sky top %.2f %.2f %.2f, %u laps, sky panorama %s", p.fog.x, p.fog.y,
            p.fog.z, p.skyTop.x, p.skyTop.y, p.skyTop.z, p.laps, p.skyRgba.empty() ? "none (gradient)" : "512x256");
    for (size_t k = 0; k < p.paths.size(); ++k)
    {
        const auto& path = p.paths[k];
        float length = 0.0f, maxStep = 0.0f;
        for (size_t i = 0; i < path.size(); ++i)
        {
            const XMFLOAT4& a = path[i];
            const XMFLOAT4& b = path[(i + 1) % path.size()];
            const float d = std::sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y) + (b.z - a.z) * (b.z - a.z));
            length += d;
            maxStep = std::max(maxStep, d);
        }
        float startGap = 0.0f;
        if (k < p.grid.size())
        {
            const XMFLOAT4& g = p.grid[k];
            startGap = std::sqrt((g.x - path[0].x) * (g.x - path[0].x) + (g.z - path[0].z) * (g.z - path[0].z));
        }
        LogInfo("  slot %zu: path %.0f m, %zu points, max step %.2f m, starts %.2f m from its grid slot (lane %+.1f m)",
                k + 1, length, path.size(), maxStep, startGap, k < p.grid.size() ? p.grid[k].w : 0.0f);
        if (maxStep > 5.0f) ck.Fail("slot %zu: path points %.1f m apart", k + 1, maxStep);
        if (startGap > 0.5f) ck.Fail("slot %zu: path does not start at the grid slot", k + 1);
        if (length < 100.0f) ck.Fail("slot %zu: path only %.0f m long", k + 1, length);
    }
}
} // namespace

int CheckContentPack(const std::wstring& pack, const std::wstring& scrm, const std::wstring& trackPack,
                     const std::vector<std::wstring>& carPacks, double seconds)
{
    if (FAILED(CoInitializeEx(nullptr, COINIT_MULTITHREADED)))
    {
        LogError("COM initialisation failed");
        return 1;
    }
    struct ComScope
    {
        ~ComScope() { CoUninitialize(); }
    } com;
    Checker ck;

    // 1. The pack on its own.
    ContentPack p;
    std::string err;
    if (!p.Load(pack, err))
    {
        LogError("%s: %s", WideToUtf8(pack).c_str(), err.c_str());
        LogError("Check FAILED");
        return 1;
    }
    LogInfo("Pack %s", WideToUtf8(pack).c_str());
    LogInfo("  %s pack \"%s\" (id %s) %s by %s, licence %s, built by %s", p.type == ContentPack::kCar ? "car" : "track",
            p.Meta("name").c_str(), p.Meta("id").c_str(), p.Meta("version").c_str(), p.Meta("author").c_str(),
            p.Meta("license").c_str(), p.Meta("builder").c_str());
    LogInfo("  geometry: %zu vertices, %zu triangles, %zu parts; textures: %zu layers of %ux%u", p.vertices.size(),
            p.indices.size() / 3, p.parts.size(), p.layers.size(), p.layerSize, p.layerSize);
    for (const ContentPack::Part& part : p.parts)
        LogInfo("  part %-20s kind %u, %6u triangles, offset (%.2f, %.2f, %.2f), radius %.2f", part.name.c_str(),
                part.kind, part.range.indexCount / 3, part.offset.x, part.offset.y, part.offset.z, part.radius);
    if (p.type == ContentPack::kCar)
    {
        const ContentPack::CarStats& c = p.car;
        LogInfo("  car: top speed %.0f km/h on the speedometer (%.1f m/s), grip %.2f g, acceleration x%.2f, braking "
                "x%.2f, %.0f kg, %.2f x %.2f x %.2f m, wheelbase %.2f m, track %.2f m",
                c.topSpeed * kKmhPerMs, c.topSpeed, c.grip / 9.81f, c.accel, c.brake, c.mass, c.length, c.width,
                c.height, c.wheelbase, c.track);
        CheckCarGeometry(p, ck);
    }
    else
    {
        CheckTrackData(p, ck);
    }

    // 2. Assembled into a scene, and a race simulated on the CPU (no window, no GPU).
    ScreamerScene scene;
    bool assembled = false;
    if (!scrm.empty() && !scene.Load(scrm)) ck.Fail("cannot load %s", WideToUtf8(scrm).c_str());
    else if (p.type == ContentPack::kTrack) assembled = scene.LoadPacks(pack, carPacks, false);
    else if (!scrm.empty() || !trackPack.empty())
    {
        // A car pack races on the original track (--track), on a contributed track (--track-pack, no game
        // file needed), or on the track pack laid over the original track (both), as a race started with
        // the same options would: the checked car is car 1 (the first grid slot), the --car-pack cars follow.
        std::vector<std::wstring> cars{pack};
        cars.insert(cars.end(), carPacks.begin(), carPacks.end());
        assembled = scene.LoadPacks(trackPack, cars, false);
    }
    else
        LogInfo("No track given (--track FILE.scrm or a track pack): race simulation skipped");
    if (!assembled && (p.type == ContentPack::kTrack || !scrm.empty() || !trackPack.empty()))
        ck.Fail("the pack cannot be assembled into a scene");

    if (assembled)
    {
        const int frames = static_cast<int>(seconds * 60.0);
        float maxKmh = 0.0f, speedAt10 = 0.0f;
        bool finite = true;
        XMFLOAT3 start = {};
        for (int f = 0; f <= frames; ++f)
        {
            scene.Update(f / 60.0, CameraMode::Chase);
            const CarTelemetry& t = scene.Telemetry();
            maxKmh = std::max(maxKmh, t.speedKmh);
            if (f == 600) speedAt10 = t.speedKmh;
            if (f == 0) start = scene.CarPositions()[0];
            for (const XMFLOAT3& q : scene.CarPositions()) finite &= Finite(q);
            for (const DrawItem& d : scene.Draws())
                finite &= std::isfinite(d.world._41) && std::isfinite(d.world._42) && std::isfinite(d.world._43);
        }
        const CarTelemetry& t = scene.Telemetry();
        const XMFLOAT3 end = scene.CarPositions()[0];
        UINT aw = 0, ah = 0;
        scene.Atlas(aw, ah);
        const PackTextureArray* tex = scene.PackTextures();
        LogInfo("Scene: %zu vertices, %zu triangles, %zu draws, %d cars; atlas %ux%u (sky row %u); pack textures %u x %u",
                scene.Vertices().size(), scene.Indices().size() / 3, scene.Draws().size(), t.cars, aw, ah,
                scene.SkyRow(), tex ? tex->layers : 0, tex ? tex->size : 0);
        LogInfo("Race (%.0f s simulated): car 1 at %.0f km/h after 10 s, top %.0f km/h, lap %d, best lap %.2f s, "
                "position %d of %d, %.0f%% of the lap",
                seconds, speedAt10, maxKmh, t.lap, t.bestLap, t.position, t.cars, t.progress * 100.0f);
        if (!finite) ck.Fail("non-finite car positions or transforms during the race");
        if (seconds >= 10.0 && speedAt10 < 60.0f) ck.Fail("car 1 is still slow after 10 s (%.0f km/h)", speedAt10);
        const float moved = std::sqrt((end.x - start.x) * (end.x - start.x) + (end.z - start.z) * (end.z - start.z));
        if (seconds >= 10.0 && moved < 1.0f && t.lap == 1) ck.Fail("car 1 did not move");
        if (scene.Indices().size() % 3) ck.Fail("scene index count");
        for (uint32_t i : scene.Indices())
            if (i >= scene.Vertices().size())
            {
                ck.Fail("scene index out of range");
                break;
            }
    }

    LogInfo("Check %s: %d problem(s)", ck.problems ? "FAILED" : "OK", ck.problems);
    return ck.problems ? 1 : 0;
}
