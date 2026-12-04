#include "FrontEndPack.h"

#include "Common.h"
#include "Json.h"

#include <bcrypt.h>

#include <cmath>
#include <cstring>
#include <fstream>
#include <set>
#include <unordered_map>

#pragma comment(lib, "bcrypt.lib")

namespace
{
bool Fail(std::string* error, const std::string& message)
{
    if (error) *error = message;
    return false;
}

std::wstring DirOf(const std::wstring& path)
{
    const size_t slash = path.find_last_of(L"/\\");
    return slash == std::wstring::npos ? std::wstring() : path.substr(0, slash + 1);
}

// A relative path inside the pack: '/' separators, no drive, root, '..' or empty component.
bool SafeRelative(const std::string& p)
{
    if (p.empty() || p.size() > 240 || p.front() == '/' || p.back() == '/') return false;
    size_t start = 0;
    while (start <= p.size())
    {
        const size_t end = p.find('/', start);
        const std::string part = p.substr(start, end == std::string::npos ? std::string::npos : end - start);
        if (part.empty() || part == "." || part == ".." || part.back() == '.' || part.back() == ' ') return false;
        for (unsigned char c : part)
            if (c < 32 || c >= 127 || c == '\\' || c == ':' || c == '*' || c == '?' || c == '"' || c == '<' || c == '>' || c == '|')
                return false;
        if (end == std::string::npos) break;
        start = end + 1;
    }
    return true;
}

std::wstring Join(const std::wstring& dir, const std::string& rel)
{
    std::wstring w = Utf8ToWide(rel);
    for (wchar_t& c : w)
        if (c == L'/') c = L'\\';
    return dir + w;
}

bool FileSize(const std::wstring& path, uint64_t& size)
{
    WIN32_FILE_ATTRIBUTE_DATA a = {};
    if (!GetFileAttributesExW(path.c_str(), GetFileExInfoStandard, &a) || (a.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) ||
        (a.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT))
        return false;
    size = (uint64_t(a.nFileSizeHigh) << 32) | a.nFileSizeLow;
    return true;
}

std::string Sha256(const std::wstring& path)
{
    BCRYPT_ALG_HANDLE alg = nullptr;
    BCRYPT_HASH_HANDLE hash = nullptr;
    std::string result;
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) return result;
    if (BCryptCreateHash(alg, &hash, nullptr, 0, nullptr, 0, 0) >= 0)
    {
        std::ifstream in(path, std::ios::binary);
        std::vector<char> buffer(1 << 16);
        bool ok = bool(in);
        while (ok && in)
        {
            in.read(buffer.data(), std::streamsize(buffer.size()));
            const auto n = in.gcount();
            if (n > 0) ok = BCryptHashData(hash, reinterpret_cast<PUCHAR>(buffer.data()), ULONG(n), 0) >= 0;
        }
        unsigned char bytes[32];
        if (ok && !in.bad() && BCryptFinishHash(hash, bytes, sizeof(bytes), 0) >= 0)
        {
            const char* hex = "0123456789abcdef";
            for (unsigned char b : bytes)
            {
                result += hex[b >> 4];
                result += hex[b & 15];
            }
        }
        BCryptDestroyHash(hash);
    }
    BCryptCloseAlgorithmProvider(alg, 0);
    return result;
}

bool ReadAll(const std::wstring& path, std::vector<uint8_t>& data, uint64_t limit)
{
    uint64_t size = 0;
    if (!FileSize(path, size) || size > limit) return false;
    std::ifstream in(path, std::ios::binary);
    data.resize(size_t(size));
    return in && (size == 0 || in.read(reinterpret_cast<char*>(data.data()), std::streamsize(size)));
}

bool Rect(const Json& x, const Json& y, const Json& w, const Json& h, UINT aw, UINT ah, int* out, bool allowEmpty)
{
    for (const Json* v : {&x, &y, &w, &h})
        if (!v->IsNumber() || v->Number() != std::floor(v->Number()) || v->Number() < 0 || v->Number() > 65536) return false;
    out[0] = x.Int(), out[1] = y.Int(), out[2] = w.Int(), out[3] = h.Int();
    if (out[2] == 0 && out[3] == 0 && allowEmpty) return out[0] == 0 && out[1] == 0;
    return out[2] > 0 && out[3] > 0 && uint64_t(out[0]) + uint64_t(out[2]) <= aw && uint64_t(out[1]) + uint64_t(out[3]) <= ah;
}

uint32_t U32(const std::vector<uint8_t>& d, size_t o)
{
    uint32_t v = 0;
    std::memcpy(&v, &d[o], 4);
    return v;
}

struct HdTable
{
    uint32_t scale = 0, width = 0, height = 0;
    struct Entry
    {
        uint32_t base, size, x, y, w, h, info;
    };
    std::vector<Entry> entries;
};

bool ReadHdTable(const std::wstring& path, HdTable& t, std::string* error)
{
    std::vector<uint8_t> d;
    if (!ReadAll(path, d, 64ull << 20) || d.size() < 24 || std::memcmp(d.data(), "SCHD", 4) != 0 || U32(d, 4) != 2)
        return Fail(error, "menu HD pack: not an SCHD v2 file");
    t.scale = U32(d, 8), t.width = U32(d, 12), t.height = U32(d, 16);
    const uint32_t count = U32(d, 20);
    if (t.scale != 4 || count == 0 || count > kHdMaterialMask || d.size() != 24 + size_t(count) * 28)
        return Fail(error, "menu HD pack: unsupported scale, count or size");
    for (uint32_t i = 0; i < count; ++i)
    {
        HdTable::Entry e;
        std::memcpy(&e, &d[24 + size_t(i) * 28], 28);
        const uint32_t w = ((e.size & 0xFFFFu) + 1) * t.scale, h = ((e.size >> 16) + 1) * t.scale;
        if (e.w != w || e.h != h || uint64_t(e.x) + e.w > t.width || uint64_t(e.y) + e.h > t.height)
            return Fail(error, "menu HD pack: a material rectangle is outside the atlas or of the wrong size");
        t.entries.push_back(e);
    }
    return true;
}
} // namespace

bool ReadPngSize(const std::wstring& path, UINT& width, UINT& height)
{
    std::ifstream in(path, std::ios::binary);
    unsigned char h[24] = {};
    if (!in.read(reinterpret_cast<char*>(h), sizeof(h))) return false;
    const unsigned char sig[8] = {137, 80, 78, 71, 13, 10, 26, 10};
    if (std::memcmp(h, sig, 8) != 0 || std::memcmp(h + 12, "IHDR", 4) != 0) return false;
    width = (UINT(h[16]) << 24) | (UINT(h[17]) << 16) | (UINT(h[18]) << 8) | h[19];
    height = (UINT(h[20]) << 24) | (UINT(h[21]) << 16) | (UINT(h[22]) << 8) | h[23];
    return width > 0 && height > 0 && width <= 16384 && height <= 16384;
}

bool ReadMenuObjectFile(const std::wstring& path, MenuObjects& out, std::string* error)
{
    out = MenuObjects();
    std::vector<uint8_t> d;
    if (!ReadAll(path, d, 256ull << 20) || d.size() < 32 || std::memcmp(d.data(), "SMNU", 4) != 0 || U32(d, 4) != 1)
        return Fail(error, "menu objects: not an SMNU v1 file");
    const uint32_t objects = U32(d, 8), parts = U32(d, 12), vertices = U32(d, 16), indices = U32(d, 20);
    const uint32_t aw = U32(d, 24), ah = U32(d, 28);
    if (objects == 0 || objects > 64 || parts == 0 || parts > 65536 || vertices == 0 || vertices > (4u << 20) ||
        indices == 0 || indices > (16u << 20) || indices % 3 != 0 || aw != 256 || ah == 0 || ah > 16384)
        return Fail(error, "menu objects: unsupported counts");
    const uint64_t expected = 32ull + 64ull * objects + 64ull * parts + 48ull * vertices + 4ull * indices + 4ull * aw * ah;
    if (d.size() != expected) return Fail(error, "menu objects: the file size does not match its tables");
    size_t o = 32;
    for (uint32_t i = 0; i < objects; ++i, o += 64)
    {
        MenuObject m;
        char name[33] = {};
        std::memcpy(name, &d[o], 32);
        m.name = name;
        m.firstPart = U32(d, o + 32), m.partCount = U32(d, o + 36), m.variants = U32(d, o + 40);
        m.sourceVertices = U32(d, o + 44), m.sourceFaces = U32(d, o + 48), m.triangles = U32(d, o + 52);
        std::memcpy(&m.radius, &d[o + 56], 4);
        if (m.name.empty() || m.partCount == 0 || m.variants == 0 || uint64_t(m.firstPart) + m.partCount > parts ||
            !std::isfinite(m.radius))
            return Fail(error, "menu objects: invalid object record " + m.name);
        out.objects.push_back(m);
    }
    for (uint32_t i = 0; i < parts; ++i, o += 64)
    {
        MenuPart p;
        char name[33] = {};
        std::memcpy(name, &d[o], 32);
        p.name = name;
        p.object = U32(d, o + 32), p.variant = U32(d, o + 36), p.indexStart = U32(d, o + 40), p.indexCount = U32(d, o + 44);
        std::memcpy(&p.offset, &d[o + 48], 12);
        p.flags = U32(d, o + 60);
        if (p.object >= objects || i < out.objects[p.object].firstPart ||
            i >= out.objects[p.object].firstPart + out.objects[p.object].partCount ||
            p.variant >= out.objects[p.object].variants || p.indexCount % 3 != 0 ||
            uint64_t(p.indexStart) + p.indexCount > indices)
            return Fail(error, "menu objects: invalid part record " + p.name);
        out.parts.push_back(p);
    }
    out.vertices.resize(vertices);
    std::memcpy(out.vertices.data(), &d[o], size_t(vertices) * sizeof(Vertex));
    o += size_t(vertices) * sizeof(Vertex);
    out.indices.resize(indices);
    std::memcpy(out.indices.data(), &d[o], size_t(indices) * 4);
    o += size_t(indices) * 4;
    out.atlas.assign(d.begin() + ptrdiff_t(o), d.end());
    out.atlasWidth = aw;
    out.atlasHeight = ah;
    for (uint32_t index : out.indices)
        if (index >= vertices) return Fail(error, "menu objects: an index is outside the vertices");
    const uint64_t texels = uint64_t(aw) * ah;
    for (const Vertex& v : out.vertices)
    {
        if (!std::isfinite(v.pos.x) || !std::isfinite(v.pos.y) || !std::isfinite(v.pos.z)) return Fail(error, "menu objects: non-finite vertex");
        const uint32_t pattern = v.pattern & 0xFFu;
        if ((v.pattern >> 16) != 0) return Fail(error, "menu objects: HD tags belong to the loader");
        if (pattern != kPatternFlat && pattern != kPatternAtlas && pattern != kPatternAtlasAlpha)
            return Fail(error, "menu objects: unsupported vertex pattern");
        if (pattern != kPatternFlat &&
            uint64_t(v.texBase) + uint64_t(v.texSize >> 16) * aw + (v.texSize & 0xFFFFu) >= texels)
            return Fail(error, "menu objects: a material is outside the atlas");
    }
    for (size_t i = 0; i < out.objects.size(); ++i)
    {
        const MenuObject& m = out.objects[i];
        uint64_t triangles = 0;
        std::set<uint32_t> variants;
        for (uint32_t k = m.firstPart; k < m.firstPart + m.partCount; ++k)
        {
            if (out.parts[k].object != i) return Fail(error, "menu objects: a part belongs to another object");
            variants.insert(out.parts[k].variant);
            if (out.parts[k].variant == 0) triangles += out.parts[k].indexCount / 3;
        }
        if (triangles != m.triangles || variants.size() != m.variants)
            return Fail(error, "menu objects: " + m.name + " lost faces or variants");
    }
    return true;
}

const MenuObject* MenuObjects::Find(const std::string& name) const
{
    for (const MenuObject& m : objects)
        if (m.name == name) return &m;
    return nullptr;
}

std::vector<const MenuPart*> MenuObjects::Parts(const std::string& object, uint32_t variant) const
{
    std::vector<const MenuPart*> out;
    if (const MenuObject* m = Find(object))
        for (uint32_t k = m->firstPart; k < m->firstPart + m->partCount; ++k)
            if (parts[k].variant == variant) out.push_back(&parts[k]);
    return out;
}

bool FrontEndPack::Load(const std::wstring& manifestPath, std::string* error, bool verifyHashes)
{
    *this = FrontEndPack();
    dir_ = DirOf(manifestPath);
    Json m;
    std::string err;
    uint64_t manifestSize = 0;
    if (!FileSize(manifestPath, manifestSize) || manifestSize > (8ull << 20)) return Fail(error, "front-end manifest missing or oversized");
    if (!Json::ReadFile(manifestPath, m, &err)) return Fail(error, "front-end manifest: " + err);
    if (!m.IsObject() || m["format"].String() != kFormat || m["version"].Int(-1) != kVersion || !m["version"].IsNumber())
        return Fail(error, "front-end manifest: unsupported format or version");
    scale_ = m["scale"].Int();
    if (scale_ != 4) return Fail(error, "front-end manifest: unsupported scale");

    // The pack's files: each present with its size (and hash on request).
    std::set<std::string> listed;
    const Json& files = m["files"];
    if (!files.IsArray() || files.Size() == 0 || files.Size() > 1024) return Fail(error, "front-end manifest: invalid file list");
    for (const Json& f : files.Items())
    {
        File file;
        file.path = f["path"].String();
        file.sha256 = f["sha256"].String();
        const double size = f["size"].Number(-1);
        if (!SafeRelative(file.path) || file.path == kManifest || !listed.insert(file.path).second || size <= 0 ||
            size != std::floor(size) || file.sha256.size() != 64 ||
            file.sha256.find_first_not_of("0123456789abcdef") != std::string::npos)
            return Fail(error, "front-end manifest: invalid file record " + file.path);
        file.size = uint64_t(size);
        uint64_t actual = 0;
        const std::wstring path = Join(dir_, file.path);
        if (!FileSize(path, actual) || actual != file.size) return Fail(error, "front-end pack file missing or changed: " + file.path);
        if (verifyHashes && Sha256(path) != file.sha256) return Fail(error, "front-end pack file changed: " + file.path);
        files_.push_back(file);
    }
    auto member = [&](const Json& v, std::wstring& out) {
        const std::string& rel = v.String();
        if (!listed.count(rel)) return false;
        out = Join(dir_, rel);
        return true;
    };

    for (const auto& kv : m["methods"].Members()) methods_.emplace_back(kv.first, kv.second.String());

    // Palettes.
    for (const Json& p : m["palettes"].Items())
    {
        FrontEndPalette pal;
        pal.name = p["name"].String();
        const std::string& hex = p["rgb"].String();
        if (pal.name.empty() || hex.size() != 768 * 2 || Palette(pal.name)) return Fail(error, "front-end manifest: invalid palette " + pal.name);
        for (size_t i = 0; i < 768; ++i)
        {
            auto nib = [](char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1; };
            const int hi = nib(hex[2 * i]), lo = nib(hex[2 * i + 1]);
            if (hi < 0 || lo < 0) return Fail(error, "front-end manifest: invalid palette colours " + pal.name);
            pal.rgb[i] = uint8_t(hi * 16 + lo);
        }
        palettes_.push_back(pal);
    }
    if (palettes_.empty()) return Fail(error, "front-end manifest: no palettes");

    // The HD atlas, its sprites and glyphs.
    const Json& atlas = m["atlas"];
    UINT pw = 0, ph = 0;
    if (!member(atlas["file"], atlasFile_) || !ReadPngSize(atlasFile_, pw, ph) || pw != UINT(atlas["width"].Int()) ||
        ph != UINT(atlas["height"].Int()))
        return Fail(error, "front-end atlas missing or of another size than the manifest says");
    atlasW_ = pw, atlasH_ = ph;
    for (const Json& s : m["sprites"].Items())
    {
        FrontEndSprite sp;
        sp.name = s["name"].String(), sp.bank = s["bank"].String(), sp.role = s["role"].String(), sp.palette = s["palette"].String();
        sp.index = s["index"].Int(), sp.dx = s["dx"].Int(), sp.dy = s["dy"].Int(), sp.w = s["w"].Int(), sp.h = s["h"].Int();
        const Json& r = s["rect"];
        int rect[4];
        if (sp.name.empty() || !Palette(sp.palette) || sp.w <= 0 || sp.h <= 0 || r.Size() != 4 ||
            !Rect(r[0], r[1], r[2], r[3], atlasW_, atlasH_, rect, false) || rect[2] != sp.w * scale_ || rect[3] != sp.h * scale_)
            return Fail(error, "front-end manifest: invalid sprite " + sp.name);
        sp.ax = rect[0], sp.ay = rect[1], sp.aw = rect[2], sp.ah = rect[3];
        sprites_.push_back(sp);
    }
    for (const Json& f : m["fonts"].Items())
    {
        FrontEndFont font;
        font.name = f["name"].String();
        font.height = f["height"].Int(), font.first = f["first"].Int(), font.spacing = f["spacing"].Int(2);
        const Json& glyphs = f["glyphs"];
        if (font.name.empty() || font.height <= 0 || font.height > 256 || font.first < 0 || glyphs.Size() == 0 ||
            font.first + int(glyphs.Size()) > 256 || f["count"].Int() != int(glyphs.Size()))
            return Fail(error, "front-end manifest: invalid font " + font.name);
        for (size_t k = 0; k < glyphs.Size(); ++k)
        {
            const Json& g = glyphs[k];
            FrontEndGlyph glyph;
            int rect[4];
            glyph.code = g[0].Int(-1), glyph.width = g[1].Int(-1);
            if (g.Size() != 6 || glyph.code != font.first + int(k) || glyph.width < 0 || glyph.width > 256 ||
                !Rect(g[2], g[3], g[4], g[5], atlasW_, atlasH_, rect, true) ||
                (rect[2] && (rect[2] != glyph.width * scale_ || rect[3] != font.height * scale_)))
                return Fail(error, "front-end manifest: invalid glyph in " + font.name);
            glyph.ax = rect[0], glyph.ay = rect[1], glyph.aw = rect[2], glyph.ah = rect[3];
            font.glyphs.push_back(glyph);
        }
        fonts_.push_back(font);
    }
    if (sprites_.empty() || fonts_.empty()) return Fail(error, "front-end manifest: no sprites or fonts");

    // Pictures with their side extensions.
    for (const Json& p : m["pictures"].Items())
    {
        FrontEndPicture pic;
        pic.name = p["name"].String(), pic.palette = p["palette"].String();
        pic.width = p["width"].Int(), pic.height = p["height"].Int();
        pic.hdWidth = p["hd_width"].Int(), pic.hdHeight = p["hd_height"].Int();
        const Json& ext = p["extension"];
        pic.extensionTexels = ext["texels"].Int();
        pic.maxAspect = float(ext["max_aspect"].Number());
        UINT w = 0, h = 0, ew = 0, eh = 0;
        if (pic.name.empty() || !Palette(pic.palette) || !member(p["file"], pic.file) || !member(ext["file"], pic.extension) ||
            !ReadPngSize(pic.file, w, h) || !ReadPngSize(pic.extension, ew, eh) || int(w) != pic.hdWidth ||
            int(h) != pic.hdHeight || pic.hdWidth != pic.width * scale_ || pic.hdHeight != pic.height * scale_ ||
            pic.extensionTexels <= 0 || int(ew) != 2 * pic.extensionTexels || int(eh) != pic.height || !(pic.maxAspect > 1.0f))
            return Fail(error, "front-end manifest: invalid picture " + pic.name);
        pictures_.push_back(pic);
    }

    // Extracted members.
    for (const auto& group : {std::make_pair("texts", &texts_), std::make_pair("tables", &tables_),
                              std::make_pair("sounds", &sounds_), std::make_pair("music", &music_)})
        for (const Json& t : m[group.first].Items())
        {
            FrontEndMember mem;
            mem.name = t["name"].String();
            if (mem.name.empty() || !member(t["file"], mem.file)) return Fail(error, std::string("front-end manifest: invalid ") + group.first + " member " + mem.name);
            group.second->push_back(mem);
        }

    // Menu objects and their HD pack (structure, counts and rectangles; no pixels decoded).
    const Json& mo = m["menu_objects"];
    if (!member(mo["file"], menuFile_) || !member(mo["hd"], menuHdFile_) || !member(mo["hd_image"], menuHdImage_))
        return Fail(error, "front-end manifest: menu object files missing");
    MenuObjects objects;
    if (!ReadMenuObjectFile(menuFile_, objects, &err)) return Fail(error, err);
    const Json& list = mo["objects"];
    if (list.Size() != objects.objects.size()) return Fail(error, "front-end manifest: menu object list differs from the file");
    for (size_t i = 0; i < list.Size(); ++i)
    {
        MenuObject o = objects.objects[i];
        const Json& j = list[i];
        if (j["name"].String() != o.name || j["triangles"].Int(-1) != int(o.triangles) || j["variants"].Int(-1) != int(o.variants) ||
            j["parts"].Int(-1) != int(o.partCount) || !Palette(j["palette"].String()))
            return Fail(error, "front-end manifest: menu object " + o.name + " differs from the file");
        o.palette = j["palette"].String();
        menuObjects_.push_back(o);
    }
    HdTable hd;
    UINT hw = 0, hh = 0;
    if (!ReadHdTable(menuHdFile_, hd, &err)) return Fail(error, err);
    if (!ReadPngSize(menuHdImage_, hw, hh) || hw != hd.width || hh != hd.height || hd.entries.size() != uint32_t(mo["hd_materials"].Int()))
        return Fail(error, "front-end manifest: the menu HD pack differs from its image or the manifest");
    menuHdMaterials_ = uint32_t(hd.entries.size());
    return true;
}

bool FrontEndPack::LoadAtlas(std::vector<uint8_t>& rgba, UINT& width, UINT& height, std::string* error) const
{
    if (!ReadImageRgba(atlasFile_, rgba, width, height) || width != atlasW_ || height != atlasH_)
        return Fail(error, "front-end atlas: cannot decode " + WideToUtf8(atlasFile_));
    return true;
}

bool FrontEndPack::LoadMenuObjects(MenuObjects& out, std::string* error) const
{
    std::string err;
    if (!ReadMenuObjectFile(menuFile_, out, &err)) return Fail(error, err);
    for (size_t i = 0; i < out.objects.size() && i < menuObjects_.size(); ++i) out.objects[i].palette = menuObjects_[i].palette;
    HdTable table;
    if (!ReadHdTable(menuHdFile_, table, &err)) return Fail(error, err);
    HdTexturePack pack;
    if (!ReadImageRgba(menuHdImage_, pack.rgba, pack.width, pack.height) || pack.width != table.width || pack.height != table.height)
        return Fail(error, "menu HD pack: cannot decode its image");
    std::unordered_map<uint64_t, uint32_t> index;
    for (uint32_t i = 0; i < table.entries.size(); ++i)
    {
        const auto& e = table.entries[i];
        index.emplace((uint64_t(e.base) << 32) | e.size, i);
        pack.rects.insert(pack.rects.end(), {e.x, e.y, e.w, e.h | ((e.info & 0xFFu) << HdTexturePack::kClassShift)});
    }
    pack.materials = uint32_t(table.entries.size());
    out.hdTagged = 0;
    for (Vertex& v : out.vertices)
    {
        if (!IsAtlasPattern(v.pattern & 0xFFu)) continue;
        auto it = index.find((uint64_t(v.texBase) << 32) | v.texSize);
        if (it == index.end()) continue;
        v.pattern = (v.pattern & ~(kHdMaterialMask << 16)) | ((it->second + 1) << 16);
        ++out.hdTagged;
    }
    out.hd = std::move(pack);
    return true;
}

bool FrontEndPack::LoadPicture(const FrontEndPicture& picture, std::vector<uint8_t>& rgba, UINT& width, UINT& height,
                               std::vector<uint8_t>& extension, UINT& extensionWidth, UINT& extensionHeight,
                               std::string* error) const
{
    if (!ReadImageRgba(picture.file, rgba, width, height) || int(width) != picture.hdWidth || int(height) != picture.hdHeight)
        return Fail(error, "front-end picture: cannot decode " + picture.name);
    if (!ReadImageRgba(picture.extension, extension, extensionWidth, extensionHeight) ||
        int(extensionWidth) != 2 * picture.extensionTexels || int(extensionHeight) != picture.height)
        return Fail(error, "front-end picture extension: cannot decode " + picture.name);
    return true;
}

const FrontEndSprite* FrontEndPack::Sprite(const std::string& name) const
{
    for (const auto& s : sprites_)
        if (s.name == name) return &s;
    return nullptr;
}

const FrontEndFont* FrontEndPack::Font(const std::string& name) const
{
    for (const auto& f : fonts_)
        if (f.name == name) return &f;
    return nullptr;
}

const FrontEndPalette* FrontEndPack::Palette(const std::string& name) const
{
    const int i = PaletteIndex(name);
    return i < 0 ? nullptr : &palettes_[size_t(i)];
}

int FrontEndPack::PaletteIndex(const std::string& name) const
{
    for (size_t i = 0; i < palettes_.size(); ++i)
        if (palettes_[i].name == name) return int(i);
    return -1;
}

const FrontEndPicture* FrontEndPack::Picture(const std::string& name) const
{
    for (const auto& p : pictures_)
        if (p.name == name) return &p;
    return nullptr;
}

const FrontEndMember* FrontEndPack::Text(const std::string& name) const
{
    for (const auto& t : texts_)
        if (t.name == name) return &t;
    return nullptr;
}

const FrontEndMember* FrontEndPack::Table(const std::string& name) const
{
    for (const auto& t : tables_)
        if (t.name == name) return &t;
    return nullptr;
}

const FrontEndMember* FrontEndPack::Sound(const std::string& name) const
{
    for (const auto& t : sounds_)
        if (t.name == name) return &t;
    return nullptr;
}

bool FrontEndPack::ReadMember(const FrontEndMember& member, std::vector<uint8_t>& data, size_t maxBytes)
{
    return ReadAll(member.file, data, maxBytes);
}

std::vector<std::string> FrontEndPack::TextLines(const std::string& name) const
{
    std::vector<std::string> lines;
    const FrontEndMember* t = Text(name);
    std::vector<uint8_t> data;
    if (!t || !ReadAll(t->file, data, 1u << 20)) return lines;
    std::string line;
    auto flush = [&]() {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.empty() || line[0] != '*') lines.push_back(line);
        line.clear();
    };
    for (uint8_t c : data)
    {
        if (c == '\n') flush();
        else line += char(c);
    }
    if (!line.empty()) flush();
    return lines;
}

std::string FrontEndPack::Method(const std::string& kind) const
{
    for (const auto& kv : methods_)
        if (kv.first == kind) return kv.second;
    return std::string();
}

std::string FrontEndPack::Summary() const
{
    size_t glyphs = 0;
    for (const auto& f : fonts_)
        for (const auto& g : f.glyphs) glyphs += g.aw > 0 ? 1 : 0;
    char text[256];
    std::snprintf(text, sizeof(text),
                  "%zu sprites, %zu fonts (%zu glyphs), %zu palettes, %zu pictures, %zu menu objects (%u HD materials), "
                  "%zu texts, %zu sounds, %zu music files; atlas %ux%u",
                  sprites_.size(), fonts_.size(), glyphs, palettes_.size(), pictures_.size(), menuObjects_.size(),
                  menuHdMaterials_, texts_.size(), sounds_.size(), music_.size(), atlasW_, atlasH_);
    return text;
}
