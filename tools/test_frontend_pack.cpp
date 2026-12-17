// Unit tests of the original S1 front-end pack reader (src/FrontEndPack.*) and the content index's
// s1_frontend entry, on a synthetic pack written here: invented palettes, glyphs, sprites, pictures
// and a two-object menu file. Nothing is read from the original files. Build and run with
// tools\test_frontend_pack.bat.

#include "Common.h"
#include "ContentIndex.h"
#include "FrontEndPack.h"
#include "Json.h"

#include <bcrypt.h>
#include <objbase.h>

#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <tuple>

#pragma comment(lib, "bcrypt.lib")

namespace fs = std::filesystem;

namespace
{
int g_failures = 0, g_checks = 0;

void Check(bool ok, const char* fmt, ...)
{
    ++g_checks;
    char text[512];
    va_list args;
    va_start(args, fmt);
    std::vsnprintf(text, sizeof(text), fmt, args);
    va_end(args);
    std::printf("%s %s\n", ok ? "PASS" : "FAIL", text);
    if (!ok) ++g_failures;
}

// ---- Synthetic files --------------------------------------------------------------------------

uint32_t Crc32(const uint8_t* p, size_t n, uint32_t crc = 0xFFFFFFFFu)
{
    for (size_t i = 0; i < n; ++i)
    {
        crc ^= p[i];
        for (int k = 0; k < 8; ++k) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
    }
    return crc;
}

void Be32(std::vector<uint8_t>& out, uint32_t v)
{
    out.insert(out.end(), {uint8_t(v >> 24), uint8_t(v >> 16), uint8_t(v >> 8), uint8_t(v)});
}

void Chunk(std::vector<uint8_t>& png, const char* type, const std::vector<uint8_t>& data)
{
    Be32(png, uint32_t(data.size()));
    std::vector<uint8_t> body(type, type + 4);
    body.insert(body.end(), data.begin(), data.end());
    png.insert(png.end(), body.begin(), body.end());
    Be32(png, Crc32(body.data(), body.size()) ^ 0xFFFFFFFFu);
}

// An RGBA PNG with stored (uncompressed) deflate blocks: enough for WIC, no compression code needed.
void WritePng(const fs::path& path, uint32_t w, uint32_t h, uint8_t seed)
{
    std::vector<uint8_t> raw;
    for (uint32_t y = 0; y < h; ++y)
    {
        raw.push_back(0);
        for (uint32_t x = 0; x < w; ++x) raw.insert(raw.end(), {uint8_t(x * 7 + seed), uint8_t(y * 5), uint8_t(seed), 255});
    }
    std::vector<uint8_t> z = {0x78, 0x01};
    for (size_t o = 0; o < raw.size();)
    {
        const size_t n = std::min<size_t>(65535, raw.size() - o);
        z.push_back(o + n == raw.size() ? 1 : 0);
        z.insert(z.end(), {uint8_t(n), uint8_t(n >> 8), uint8_t(~n), uint8_t(~n >> 8)});
        z.insert(z.end(), raw.begin() + ptrdiff_t(o), raw.begin() + ptrdiff_t(o + n));
        o += n;
    }
    uint32_t a = 1, b = 0;
    for (uint8_t c : raw) a = (a + c) % 65521, b = (b + a) % 65521;
    Be32(z, (b << 16) | a);
    std::vector<uint8_t> png = {137, 80, 78, 71, 13, 10, 26, 10}, ihdr;
    Be32(ihdr, w);
    Be32(ihdr, h);
    ihdr.insert(ihdr.end(), {8, 6, 0, 0, 0});
    Chunk(png, "IHDR", ihdr);
    Chunk(png, "IDAT", z);
    Chunk(png, "IEND", {});
    std::ofstream(path, std::ios::binary).write(reinterpret_cast<const char*>(png.data()), std::streamsize(png.size()));
}

void Put32(std::vector<uint8_t>& d, uint32_t v) { d.insert(d.end(), {uint8_t(v), uint8_t(v >> 8), uint8_t(v >> 16), uint8_t(v >> 24)}); }
void PutF(std::vector<uint8_t>& d, float f)
{
    uint32_t v;
    std::memcpy(&v, &f, 4);
    Put32(d, v);
}
void PutName(std::vector<uint8_t>& d, const char* name)
{
    char n[32] = {};
    std::memcpy(n, name, std::min<size_t>(31, std::strlen(name)));
    d.insert(d.end(), n, n + 32);
}

// Two objects: LETTER (2 variants, one textured quad each) and MAQUETTE (1 variant, one flat triangle).
std::vector<uint8_t> MenuFile(uint32_t triangleOverride = 0, uint32_t badIndex = 0)
{
    std::vector<uint8_t> d = {'S', 'M', 'N', 'U'};
    const uint32_t vertices = 4 + 4 + 3, indices = 6 + 6 + 3, aw = 256, ah = 4;
    for (uint32_t v : {1u, 2u, 3u, vertices, indices, aw, ah}) Put32(d, v);
    PutName(d, "LETTER");
    for (uint32_t v : {0u, 2u, 2u, 4u, 1u, triangleOverride ? triangleOverride : 2u}) Put32(d, v);
    PutF(d, 1.0f);
    Put32(d, 0);
    PutName(d, "MAQUETTE");
    for (uint32_t v : {2u, 1u, 1u, 3u, 1u, 1u}) Put32(d, v);
    PutF(d, 2.0f);
    Put32(d, 0);
    struct P { const char* n; uint32_t obj, var, start, count; };
    for (const P& p : {P{"letter_a", 0, 0, 0, 6}, P{"letter_b", 0, 1, 6, 6}, P{"maquette", 1, 0, 12, 3}})
    {
        PutName(d, p.n);
        for (uint32_t v : {p.obj, p.var, p.start, p.count}) Put32(d, v);
        PutF(d, 0), PutF(d, 0), PutF(d, 0);
        Put32(d, 0);
    }
    auto vertex = [&](float x, float y, uint32_t pattern, uint32_t base) {
        for (float f : {x, y, 0.0f, 0.0f, 0.0f, 1.0f, x * 255.0f, y * 255.0f}) PutF(d, f);
        Put32(d, 0xFF808080u);
        Put32(d, pattern);
        Put32(d, base);
        Put32(d, pattern ? (3u | (3u << 16)) : 0u); // a 4x4 material
    };
    for (uint32_t base : {0u, 4u})
    {
        vertex(0, 0, 5, base), vertex(1, 0, 5, base), vertex(1, 1, 5, base), vertex(0, 1, 5, base);
    }
    vertex(0, 0, 0, 0), vertex(1, 0, 0, 0), vertex(0, 1, 0, 0);
    for (uint32_t first : {0u, 4u})
        for (uint32_t i : {0u, 1u, 2u, 0u, 2u, 3u}) Put32(d, first + i);
    for (uint32_t i : {8u, 9u, badIndex ? badIndex : 10u}) Put32(d, i);
    for (uint32_t i = 0; i < aw * ah; ++i) Put32(d, 0xFF000000u | i);
    return d;
}

std::vector<uint8_t> HdFile(uint32_t count = 2, uint32_t width = 64)
{
    std::vector<uint8_t> d = {'S', 'C', 'H', 'D'};
    for (uint32_t v : {2u, 4u, width, 32u, count}) Put32(d, v);
    for (uint32_t i = 0; i < count; ++i)
        for (uint32_t v : {i * 4u, 3u | (3u << 16), i * 20u, 4u, 16u, 16u, 0x20Cu}) Put32(d, v);
    return d;
}

void WriteBytes(const fs::path& path, const std::vector<uint8_t>& data)
{
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary).write(reinterpret_cast<const char*>(data.data()), std::streamsize(data.size()));
}

std::string Sha256(const fs::path& path)
{
    std::ifstream in(path, std::ios::binary);
    std::vector<char> data((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    BCRYPT_ALG_HANDLE alg = nullptr;
    BCRYPT_HASH_HANDLE h = nullptr;
    unsigned char out[32] = {};
    BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0);
    BCryptCreateHash(alg, &h, nullptr, 0, nullptr, 0, 0);
    BCryptHashData(h, reinterpret_cast<PUCHAR>(data.data()), ULONG(data.size()), 0);
    BCryptFinishHash(h, out, 32, 0);
    BCryptDestroyHash(h);
    BCryptCloseAlgorithmProvider(alg, 0);
    std::string hex;
    for (unsigned char c : out)
    {
        hex += "0123456789abcdef"[c >> 4];
        hex += "0123456789abcdef"[c & 15];
    }
    return hex;
}

std::string Palette(uint8_t seed)
{
    std::string hex;
    for (int i = 0; i < 768; ++i)
    {
        const uint8_t v = uint8_t(i * 3 + seed);
        hex += "0123456789abcdef"[v >> 4];
        hex += "0123456789abcdef"[v & 15];
    }
    return hex;
}

// Writes a complete synthetic pack into dir; before(dir) may change files before the manifest records
// them, edit(manifest) may change the manifest before it is written.
fs::path WritePack(const fs::path& dir, const std::function<void(Json&)>& edit = nullptr,
                   const std::function<void(const fs::path&)>& before = nullptr)
{
    fs::remove_all(dir);
    fs::create_directories(dir / "text");
    WritePng(dir / "S1FE_atlas.png", 64, 48, 1);
    WritePng(dir / "S1FE_pic_P.png", 32, 20, 2);
    WritePng(dir / "S1FE_pic_P_ext.png", 8, 5, 3);
    WritePng(dir / "S1FE_menu_hd.png", 64, 32, 4);
    WriteBytes(dir / "S1FE_menu.smnu", MenuFile());
    WriteBytes(dir / "S1FE_menu_hd.bin", HdFile());
    WriteBytes(dir / "text/MENU.TXT", {'*', ' ', 'c', '\r', '\n', 'O', 'N', 'E', '\r', '\n', 'T', 'W', 'O', '\n'});
    WriteBytes(dir / "sound/S.RAW", std::vector<uint8_t>(64, 128));
    if (before) before(dir);
    Json m = Json::MakeObject();
    m.Set("format", "tse-s1-frontend");
    m.Set("version", 1);
    m.Set("scale", 4);
    Json methods = Json::MakeObject();
    methods.Set("sprites", "realesrgan-x4");
    methods.Set("fonts", "scale4x-shades");
    m.Set("methods", methods);
    Json palettes = Json::MakeArray();
    for (const char* name : {"A.COL", "P.PCX"})
    {
        Json p = Json::MakeObject();
        p.Set("name", name);
        p.Set("rgb", Palette(uint8_t(name[0])));
        palettes.Push(p);
    }
    m.Set("palettes", palettes);
    Json atlas = Json::MakeObject();
    atlas.Set("file", "S1FE_atlas.png");
    atlas.Set("width", 64);
    atlas.Set("height", 48);
    m.Set("atlas", atlas);
    Json sprite = Json::MakeObject(), rect = Json::MakeArray();
    for (int v : {4, 4, 20, 12}) rect.Push(v);
    sprite.Set("name", "BANK.SPR/0"), sprite.Set("bank", "BANK.SPR"), sprite.Set("role", "logo"), sprite.Set("palette", "A.COL");
    sprite.Set("index", 0), sprite.Set("dx", 1), sprite.Set("dy", 2), sprite.Set("w", 5), sprite.Set("h", 3), sprite.Set("rect", rect);
    Json sprites = Json::MakeArray();
    sprites.Push(sprite);
    m.Set("sprites", sprites);
    Json font = Json::MakeObject(), glyphs = Json::MakeArray();
    font.Set("name", "F.FNT/0"), font.Set("file", "F.FNT"), font.Set("index", 0), font.Set("height", 4);
    font.Set("first", 32), font.Set("count", 3), font.Set("spacing", 2);
    const int g[3][6] = {{32, 3, 0, 0, 0, 0}, {33, 2, 30, 20, 8, 16}, {34, 4, 40, 20, 16, 16}};
    for (const auto& row : g)
    {
        Json r = Json::MakeArray();
        for (int v : row) r.Push(v);
        glyphs.Push(r);
    }
    font.Set("glyphs", glyphs);
    Json fonts = Json::MakeArray();
    fonts.Push(font);
    m.Set("fonts", fonts);
    Json pic = Json::MakeObject(), ext = Json::MakeObject();
    pic.Set("name", "P.PCX"), pic.Set("palette", "P.PCX"), pic.Set("width", 8), pic.Set("height", 5);
    pic.Set("file", "S1FE_pic_P.png"), pic.Set("hd_width", 32), pic.Set("hd_height", 20);
    ext.Set("file", "S1FE_pic_P_ext.png"), ext.Set("texels", 4), ext.Set("max_aspect", 2.4);
    pic.Set("extension", ext);
    Json pictures = Json::MakeArray();
    pictures.Push(pic);
    m.Set("pictures", pictures);
    Json objects = Json::MakeArray();
    for (auto [name, tris, variants, parts] : {std::tuple{"LETTER", 2, 2, 2}, std::tuple{"MAQUETTE", 1, 1, 1}})
    {
        Json o = Json::MakeObject();
        o.Set("name", name), o.Set("triangles", tris), o.Set("variants", variants), o.Set("parts", parts), o.Set("palette", "P.PCX");
        objects.Push(o);
    }
    Json mo = Json::MakeObject();
    mo.Set("file", "S1FE_menu.smnu"), mo.Set("hd", "S1FE_menu_hd.bin"), mo.Set("hd_image", "S1FE_menu_hd.png");
    mo.Set("hd_materials", 2), mo.Set("objects", objects);
    m.Set("menu_objects", mo);
    auto member = [](const char* name, const char* file) {
        Json a = Json::MakeArray(), r = Json::MakeObject();
        r.Set("name", name), r.Set("file", file);
        a.Push(r);
        return a;
    };
    m.Set("texts", member("MENU.TXT", "text/MENU.TXT"));
    m.Set("tables", Json::MakeArray());
    m.Set("sounds", member("S.RAW", "sound/S.RAW"));
    m.Set("music", Json::MakeArray());
    Json files = Json::MakeArray();
    for (const auto& e : fs::recursive_directory_iterator(dir))
        if (e.is_regular_file())
        {
            Json f = Json::MakeObject();
            f.Set("path", fs::relative(e.path(), dir).generic_u8string());
            f.Set("size", double(fs::file_size(e.path())));
            f.Set("sha256", Sha256(e.path()));
            files.Push(f);
        }
    m.Set("files", files);
    if (edit) edit(m);
    const fs::path manifest = dir / "S1_frontend.json";
    m.WriteFile(manifest.wstring());
    return manifest;
}

bool Loads(const fs::path& manifest, bool hashes = false, std::string* message = nullptr)
{
    FrontEndPack pack;
    std::string error;
    const bool ok = pack.Load(manifest.wstring(), &error, hashes);
    if (message) *message = error;
    return ok;
}

void TestValidPack(const fs::path& root)
{
    const fs::path manifest = WritePack(root / "valid");
    FrontEndPack pack;
    std::string error;
    const bool loaded = pack.Load(manifest.wstring(), &error, true);
    Check(loaded, "a valid synthetic pack loads (hashes checked): %s", error.c_str());
    Check(pack.Sprites().size() == 1 && pack.Fonts().size() == 1 && pack.Palettes().size() == 2 && pack.Pictures().size() == 1 &&
              pack.MenuObjectList().size() == 2 && pack.Files().size() == 8,
          "tables read: %zu sprites, %zu fonts, %zu palettes, %zu pictures, %zu objects, %zu files", pack.Sprites().size(),
          pack.Fonts().size(), pack.Palettes().size(), pack.Pictures().size(), pack.MenuObjectList().size(), pack.Files().size());
    const FrontEndSprite* s = pack.Sprite("BANK.SPR/0");
    Check(s && s->ax == 4 && s->aw == 20 && s->dx == 1 && s->dy == 2 && s->palette == "A.COL", "sprite rectangle, offset and palette");
    const FrontEndFont* f = pack.Font("F.FNT/0");
    Check(f && f->Find(33) && f->Find(33)->aw == 8 && f->Find(32)->aw == 0 && !f->Find(35), "glyph lookup by code; blank glyph");
    Check(f && f->Advance(34) == 6 && f->Advance(32) == 5, "advance = width + spacing");
    const FrontEndPalette* p = pack.Palette("P.PCX");
    Check(p && p->rgb[0] == uint8_t('P') && p->rgb[1] == uint8_t('P' + 3) && pack.PaletteIndex("P.PCX") == 1, "palette colours decoded");
    const auto lines = pack.TextLines("MENU.TXT");
    Check(lines.size() == 2 && lines[0] == "ONE" && lines[1] == "TWO", "text lines without comments and CR (%zu)", lines.size());
    Check(pack.Method("fonts") == "scale4x-shades" && pack.Method("absent").empty(), "methods recorded");
    std::vector<uint8_t> rgba;
    UINT w = 0, h = 0;
    const bool atlas = pack.LoadAtlas(rgba, w, h, &error);
    Check(atlas && w == 64 && h == 48 && rgba.size() == 64u * 48u * 4u && rgba[4] == 8, "atlas decoded (%ux%u): %s", w, h,
          error.c_str());
    std::vector<uint8_t> ext;
    UINT ew = 0, eh = 0;
    const bool picture = !pack.Pictures().empty() && pack.LoadPicture(pack.Pictures()[0], rgba, w, h, ext, ew, eh, &error);
    Check(picture && w == 32 && h == 20 && ew == 8 && eh == 5, "picture and its extension decoded: %s", error.c_str());
    MenuObjects objects;
    const bool menu = pack.LoadMenuObjects(objects, &error);
    Check(menu, "menu objects load: %s", error.c_str());
    if (!menu) return;
    Check(objects.objects.size() == 2 && objects.vertices.size() == 11 && objects.indices.size() == 15 &&
              objects.atlasWidth == 256 && objects.atlasHeight == 4,
          "menu object tables");
    Check(objects.hdTagged == 8 && objects.hd.materials == 2 && objects.hd.rects.size() == 8,
          "every textured vertex tagged with its HD material (%zu)", objects.hdTagged);
    Check(((objects.vertices[4].pattern >> 16) & kHdMaterialMask) == 2 && (objects.vertices[8].pattern >> 16) == 0,
          "HD index + 1 in pattern bits 16.., flat faces untagged");
    Check((objects.hd.rects[3] >> HdTexturePack::kClassShift) == 0x0C && (objects.hd.rects[3] & 0xFFFF) == 16, "HD class in the rect");
    const auto letterB = objects.Parts("LETTER", 1);
    Check(letterB.size() == 1 && letterB[0]->indexStart == 6 && objects.Parts("LETTER", 2).empty() &&
              objects.Find("MAQUETTE") != nullptr,
          "parts by object and variant");
    Check(objects.objects[0].palette == "P.PCX", "object palette from the manifest");
    Check(pack.Summary().find("1 sprites") != std::string::npos, "summary: %s", pack.Summary().c_str());
}

void TestRejections(const fs::path& root)
{
    struct Case
    {
        const char* name;
        std::function<void(Json&)> edit;
        std::function<void(const fs::path&)> after;   // after the manifest (a stale record)
        std::function<void(const fs::path&)> before = nullptr; // before it (the manifest records the change)
    };
    const Case cases[] = {
        {"another format", [](Json& m) { m.Set("format", "other"); }, nullptr},
        {"another version", [](Json& m) { m.Set("version", 2); }, nullptr},
        {"another scale", [](Json& m) { m.Set("scale", 2); }, nullptr},
        {"a missing file", nullptr, [](const fs::path& d) { fs::remove(d / "sound/S.RAW"); }},
        {"a file of another size", nullptr, [](const fs::path& d) { WriteBytes(d / "text/MENU.TXT", {'X'}); }},
        {"a path outside the pack",
         [](Json& m) {
             Json files = m["files"];
             Json f = Json::MakeObject();
             f.Set("path", "../outside.bin"), f.Set("size", 1.0), f.Set("sha256", std::string(64, '0'));
             files.Push(f);
             m.Set("files", files);
         },
         nullptr},
        {"an unlisted referenced file",
         [](Json& m) {
             Json t = Json::MakeArray(), r = Json::MakeObject();
             r.Set("name", "X"), r.Set("file", "text/X.TXT");
             t.Push(r);
             m.Set("texts", t);
         },
         nullptr},
        {"a sprite outside the atlas",
         [](Json& m) {
             Json s = m["sprites"][0], r = Json::MakeArray();
             for (int v : {50, 4, 20, 12}) r.Push(v);
             s.Set("rect", r);
             Json a = Json::MakeArray();
             a.Push(s);
             m.Set("sprites", a);
         },
         nullptr},
        {"a sprite of another size",
         [](Json& m) {
             Json s = m["sprites"][0];
             s.Set("w", 6);
             Json a = Json::MakeArray();
             a.Push(s);
             m.Set("sprites", a);
         },
         nullptr},
        {"glyph codes out of sequence",
         [](Json& m) {
             Json f = m["fonts"][0];
             f.Set("first", 33);
             Json a = Json::MakeArray();
             a.Push(f);
             m.Set("fonts", a);
         },
         nullptr},
        {"an unknown palette",
         [](Json& m) {
             Json s = m["sprites"][0];
             s.Set("palette", "NONE");
             Json a = Json::MakeArray();
             a.Push(s);
             m.Set("sprites", a);
         },
         nullptr},
        {"a malformed palette",
         [](Json& m) {
             Json p = m["palettes"][0];
             p.Set("rgb", "00ff");
             Json a = Json::MakeArray();
             a.Push(p);
             m.Set("palettes", a);
         },
         nullptr},
        {"a picture extension of another size",
         [](Json& m) {
             Json p = m["pictures"][0], e = p["extension"];
             e.Set("texels", 5);
             p.Set("extension", e);
             Json a = Json::MakeArray();
             a.Push(p);
             m.Set("pictures", a);
         },
         nullptr},
        {"menu objects that lost faces", nullptr, nullptr,
         [](const fs::path& d) { WriteBytes(d / "S1FE_menu.smnu", MenuFile(3)); }},
        {"a menu index outside the vertices", nullptr, nullptr,
         [](const fs::path& d) { WriteBytes(d / "S1FE_menu.smnu", MenuFile(0, 99)); }},
        {"a truncated menu file", nullptr, nullptr,
         [](const fs::path& d) {
             auto data = MenuFile();
             data.resize(data.size() - 4);
             WriteBytes(d / "S1FE_menu.smnu", data);
         }},
        {"a manifest object list that differs",
         [](Json& m) {
             Json mo = m["menu_objects"], o = mo["objects"][1], list = Json::MakeArray();
             list.Push(mo["objects"][0]);
             o.Set("triangles", 7);
             list.Push(o);
             mo.Set("objects", list);
             m.Set("menu_objects", mo);
         },
         nullptr},
        {"an HD rectangle outside its image", nullptr, nullptr,
         [](const fs::path& d) { WriteBytes(d / "S1FE_menu_hd.bin", HdFile(4, 64)); }},
        {"an HD table that differs from the manifest", nullptr, nullptr,
         [](const fs::path& d) { WriteBytes(d / "S1FE_menu_hd.bin", HdFile(1, 64)); }},
    };
    for (const Case& c : cases)
    {
        const fs::path dir = root / "bad";
        const fs::path manifest = WritePack(dir, c.edit, c.before);
        if (c.after) c.after(dir);
        std::string error;
        const bool loaded = Loads(manifest, false, &error);
        Check(!loaded && !error.empty(), "rejected: %s (%s)", c.name, error.c_str());
    }
    // Same size, changed bytes: only the hash check sees it.
    const fs::path manifest = WritePack(root / "hash");
    WriteBytes(root / "hash/sound/S.RAW", std::vector<uint8_t>(64, 1));
    Check(Loads(manifest, false) && !Loads(manifest, true), "a same-size change is caught by the hash check");
    UINT w = 0, h = 0;
    Check(!ReadPngSize((root / "hash/sound/S.RAW").wstring(), w, h), "a non-PNG has no PNG size");
}

void TestContentIndex(const fs::path& root)
{
    const fs::path manifest = WritePack(root / "indexed/frontend");
    const fs::path index = root / "indexed/_tse_index.json";
    Json j = Json::MakeObject();
    j.Set("format", "openscreamer-content-index");
    j.Set("version", 1);
    j.Set("s1_frontend", "frontend/S1_frontend.json");
    j.WriteFile(index.wstring());
    ContentIndex ci;
    std::string error;
    const bool indexed = ci.Load(index.wstring(), &error);
    Check(indexed && !ci.frontEnd.empty() && fs::equivalent(fs::path(ci.frontEnd), manifest),
          "the content index resolves s1_frontend: %s", error.c_str());
    j.Set("s1_frontend", "frontend/missing.json");
    j.WriteFile(index.wstring());
    const bool reloaded = ci.Load(index.wstring(), &error);
    Check(reloaded && ci.frontEnd.empty(), "a missing pack is not offered");
}

void TestSpecialCar(const fs::path& root)
{
    const auto index = root / "bonus-index.json";
    const auto track = root / "bonus.scrm";
    std::ofstream(index) << R"({"format":"openscreamer-content-index","version":1,
        "tracks":[{"id":"test","game":"s1","sets":[{"file":"bonus.scrm","cars":["base"],"driving_data":"drive.json"}]}]})";
    const auto unchanged = Sha256(index);
    auto inspect = [&](unsigned owner, unsigned first, unsigned count, unsigned kind) {
        std::vector<uint8_t> bytes = {'S', 'C', 'R', 'M'};
        for (auto v : {5u, 3u, 6u, 1u, 256u, 1u, 1u}) Put32(bytes, v);
        bytes.resize(60);
        char part[16];
        std::snprintf(part, sizeof(part), "auto%02d", s1car::kSpecialModel);
        PutName(bytes, part);
        for (auto v : {first, count, kind, owner}) Put32(bytes, v);
        bytes.resize(60 + 64 + 3 * 48 + 6 * 4 + 256 * 4);
        WriteBytes(track, bytes);
        ContentIndex ci;
        const bool ok = ci.Load(index.wstring()) && ci.tracks.size() == 1 && ci.tracks.front().sets.size() == 1;
        Check(ok, "the older index still loads");
        return ok ? ci.tracks.front().sets.front() : ContentTrack::CarSet{};
    };
    const auto valid = inspect(s1car::kSpecialModel, 3, 3, 1);
    Check(valid.cars.size() == 1 && valid.RecordingCar(0) == "base" && valid.RecordingCar(1).empty(),
          "the ordinary roster stays unchanged, with no intermediate selectable cars");
    Check(!valid.s1SpecialCar.empty() && valid.RecordingCar(s1car::kSpecialModel) == valid.s1SpecialCar,
          "a body beyond the declared roster retains its file ordinal");
    fs::resize_file(track, 60 + 64);
    ContentIndex truncated;
    Check(truncated.Load(index.wstring()) && truncated.tracks.size() == 1 && truncated.tracks.front().sets.size() == 1 &&
              truncated.tracks.front().sets.front().s1SpecialCar.empty(), "a part table without geometry is unavailable");
    Check(inspect(1, 0, 3, 1).s1SpecialCar.empty(), "a matching part at the wrong ordinal is rejected");
    Check(inspect(s1car::kSpecialModel, 0, 3, 2).s1SpecialCar.empty(), "a wheel alone cannot be selected");
    Check(inspect(s1car::kSpecialModel, 0, 0, 1).s1SpecialCar.empty(), "an empty body is unavailable");
    Check(inspect(s1car::kSpecialModel, 4, 3, 1).s1SpecialCar.empty(), "a body outside the index buffer is unavailable");
    Check(Sha256(index) == unchanged, "discovery leaves the installed index intact");
}
} // namespace

int main()
{
    if (FAILED(CoInitializeEx(nullptr, COINIT_MULTITHREADED))) return 2;
    wchar_t temp[MAX_PATH] = {};
    GetTempPathW(MAX_PATH, temp);
    const fs::path root = fs::path(temp) / (L"tse-frontend-pack-test-" + std::to_wstring(GetCurrentProcessId()));
    fs::create_directories(root);
    TestValidPack(root);
    TestRejections(root);
    TestContentIndex(root);
    TestSpecialCar(root);
    std::error_code ec;
    fs::remove_all(root, ec);
    CoUninitialize();
    std::printf("%d checks, %d failed\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
