#pragma once

// The original Screamer 1 front end's assets (S1-072), generated locally from the user's own files by
// tools/s1_frontend.py into the content's frontend/ directory and named by its manifest
// S1_frontend.json (format tse-s1-frontend, version 1). Nothing here is original data: this reads
// what the local generation wrote.
//
//   - the HD 2D atlas: logos and menu sprites in their screen palette (RGBA), and the glyphs of the
//     original fonts as SHADES (grey = shade / 15, alpha = coverage), coloured at draw time through a
//     16-entry ramp of a palette (index = colour * 16 + shade);
//   - the palettes (256 colours each) the ramps come from;
//   - the full-screen pictures (HD) with their side extensions;
//   - the menu 3D objects ('SMNU', the engine's Vertex layout) with their HD texture pack ('SCHD' v2);
//   - texts, menu tables, sounds and music as extracted members (read by later increments).
//
// Load checks the manifest and every file it names (sizes; hashes on request), the image and object
// headers and every rectangle, without decoding pixels: the installer uses it too. The decoding
// calls come after it.

#include "Scene.h"

#include <string>
#include <vector>

struct FrontEndSprite
{
    std::string name, bank, role, palette;
    int index = 0, dx = 0, dy = 0, w = 0, h = 0; // original placement offset and size (640x400 set)
    int ax = 0, ay = 0, aw = 0, ah = 0;          // HD rectangle in the atlas
};

struct FrontEndGlyph
{
    int code = 0, width = 0;             // advance = width + the font's spacing (original pixels)
    int ax = 0, ay = 0, aw = 0, ah = 0;  // HD rectangle in the atlas; aw == 0: blank (advance only)
};

struct FrontEndFont
{
    std::string name; // "MENUH.FNT/2"
    int height = 0, first = 0, spacing = 2;
    std::vector<FrontEndGlyph> glyphs; // codes first .. first + count - 1
    const FrontEndGlyph* Find(int code) const
    {
        return code >= first && code < first + int(glyphs.size()) ? &glyphs[size_t(code - first)] : nullptr;
    }
    int Advance(int code) const
    {
        const FrontEndGlyph* g = Find(code);
        return g ? g->width + spacing : 0;
    }
};

struct FrontEndPalette
{
    std::string name;
    uint8_t rgb[256 * 3] = {};
};

struct FrontEndPicture
{
    std::string name, palette;
    std::wstring file, extension; // absolute paths
    int width = 640, height = 400, hdWidth = 0, hdHeight = 0, extensionTexels = 0;
    float maxAspect = 0.0f;
};

struct FrontEndMember
{
    std::string name;
    std::wstring file; // absolute path
};

struct MenuObject
{
    std::string name, palette;
    uint32_t firstPart = 0, partCount = 0, variants = 0, sourceVertices = 0, sourceFaces = 0, triangles = 0;
    float radius = 0.0f; // metres
};

struct MenuPart
{
    std::string name;
    uint32_t object = 0, variant = 0, indexStart = 0, indexCount = 0, flags = 0;
    DirectX::XMFLOAT3 offset = {}; // block position (metres); already added to the vertices
};

// The menu objects of the pack, ready for a scene: vertices in the engine layout (atlas patterns
// tagged with their HD material when the pack has one), the compact original-resolution atlas and
// the HD pack.
struct MenuObjects
{
    std::vector<MenuObject> objects;
    std::vector<MenuPart> parts;
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<uint8_t> atlas; // RGBA8, 256 wide
    UINT atlasWidth = 0, atlasHeight = 0;
    HdTexturePack hd;
    size_t hdTagged = 0;

    const MenuObject* Find(const std::string& name) const;
    // The parts of one variant of an object (the letter cube: variant = character code - 32).
    std::vector<const MenuPart*> Parts(const std::string& object, uint32_t variant) const;
};

class FrontEndPack
{
public:
    static constexpr const char* kFormat = "tse-s1-frontend";
    static constexpr int kVersion = 1;
    static constexpr const char* kManifest = "S1_frontend.json";

    // Reads and checks the manifest and its files (see above). verifyHashes also compares every
    // file's SHA256 with the manifest (the installer compares them with its own inventory instead).
    bool Load(const std::wstring& manifestPath, std::string* error = nullptr, bool verifyHashes = false);

    // Decodes the HD atlas (RGBA8); after Load.
    bool LoadAtlas(std::vector<uint8_t>& rgba, UINT& width, UINT& height, std::string* error = nullptr) const;
    // Reads the menu objects and their HD pack; after Load.
    bool LoadMenuObjects(MenuObjects& out, std::string* error = nullptr) const;
    // Decodes a picture and its side extension; after Load.
    bool LoadPicture(const FrontEndPicture& picture, std::vector<uint8_t>& rgba, UINT& width, UINT& height,
                     std::vector<uint8_t>& extension, UINT& extensionWidth, UINT& extensionHeight,
                     std::string* error = nullptr) const;

    const FrontEndSprite* Sprite(const std::string& name) const;
    const FrontEndFont* Font(const std::string& name) const;
    const FrontEndPalette* Palette(const std::string& name) const;
    int PaletteIndex(const std::string& name) const; // position in Palettes(), -1 = none
    const FrontEndPicture* Picture(const std::string& name) const;
    const FrontEndMember* Text(const std::string& name) const;
    // The lines of a text member (CR LF or LF), without the comment lines ('*').
    std::vector<std::string> TextLines(const std::string& name) const;
    const FrontEndMember* Table(const std::string& name) const; // "MENU.DTR"
    const FrontEndMember* Sound(const std::string& name) const; // "MENU1.RAW"
    // A member's bytes (at most maxBytes); false when it cannot be read.
    static bool ReadMember(const FrontEndMember& member, std::vector<uint8_t>& data, size_t maxBytes = 16u << 20);

    const std::vector<FrontEndSprite>& Sprites() const { return sprites_; }
    const std::vector<FrontEndFont>& Fonts() const { return fonts_; }
    const std::vector<FrontEndPalette>& Palettes() const { return palettes_; }
    const std::vector<FrontEndPicture>& Pictures() const { return pictures_; }
    const std::vector<FrontEndMember>& Sounds() const { return sounds_; }
    const std::vector<FrontEndMember>& Music() const { return music_; }
    const std::vector<FrontEndMember>& Texts() const { return texts_; }
    const std::vector<MenuObject>& MenuObjectList() const { return menuObjects_; }
    // Every file of the pack, relative to the manifest's directory ('/' separators), with its size and SHA256.
    struct File
    {
        std::string path, sha256;
        uint64_t size = 0;
    };
    const std::vector<File>& Files() const { return files_; }
    std::string Method(const std::string& kind) const; // methods.<kind> of the manifest
    UINT AtlasWidth() const { return atlasW_; }
    UINT AtlasHeight() const { return atlasH_; }
    int Scale() const { return scale_; }
    std::string Summary() const; // "32 sprites, 5 fonts (380 glyphs), 21 palettes, 19 pictures, 15 menu objects"

private:
    std::wstring dir_;
    std::wstring atlasFile_, menuFile_, menuHdFile_, menuHdImage_;
    UINT atlasW_ = 0, atlasH_ = 0;
    int scale_ = 0;
    std::vector<std::pair<std::string, std::string>> methods_;
    std::vector<FrontEndSprite> sprites_;
    std::vector<FrontEndFont> fonts_;
    std::vector<FrontEndPalette> palettes_;
    std::vector<FrontEndPicture> pictures_;
    std::vector<FrontEndMember> texts_, tables_, sounds_, music_;
    std::vector<MenuObject> menuObjects_;
    uint32_t menuHdMaterials_ = 0;
    std::vector<File> files_;
};

// Reads the 'SMNU' menu object file (header, tables, index ranges, triangle counts) into out
// (objects, parts, vertices, indices, atlas); false with a message when it is malformed.
bool ReadMenuObjectFile(const std::wstring& path, MenuObjects& out, std::string* error);
// Width and height from a PNG's IHDR (no decoding); false when the file is not a PNG.
bool ReadPngSize(const std::wstring& path, UINT& width, UINT& height);
