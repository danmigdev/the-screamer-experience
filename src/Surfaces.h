#pragma once

// Road surfaces of a track (feat/physics-data): the SURF chunk of the .scrm (tools/surfaces.py).
// A surface table (unified class, grips per tyre type normalised to dry asphalt with slicks =
// 1.0, bumpiness, smoke, sounds, the original game's ROAD KINDS id) and a surface entry per
// triangle of the track part, with a per-material fallback. Loaded and logged only: the vehicle
// model (next step) reads it; nothing uses it yet.

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

// Unified surface classes (tools/surfaces.py CLASSES, same order).
enum class SurfaceClass : uint8_t
{
    None, Asphalt, AsphaltWet, AsphaltBroken, AsphaltSnowy, Concrete, Cobbles, CobblesIcy, Gravel, Dirt,
    HardEarth, Grass, GrassWet, GrassDirt, Mud, Sand, Snow, Wood, Water, Rock, Metal, Count
};

enum SurfaceFlags : uint8_t
{
    kSurfaceRoad = 1,     // carriageway
    kSurfaceVerge = 2,    // beside it, drivable (grass, mud, borders, river ford)
    kSurfaceCovered = 4,  // tunnel / gallery: dry in rain
    kSurfaceOffroad = 8,  // scenery floor or ground fill
    kSurfaceRough = 16,   // Screamer 1 rough piece (grass physics in the original)
    kSurfaceDerived = 32, // grips of the class (no original numbers)
};

struct SurfaceEntry
{
    SurfaceClass cls = SurfaceClass::None;
    uint8_t flags = 0;
    uint8_t smoke = 0;      // bit 0 smoke colour 1, bit 1 colour 2, bit 2 dust only when fast
    uint8_t dispersion = 0;
    uint8_t rollSound = 0;  // 0 none, n = TIRESn
    uint8_t skidSound = 0;  // 0 none, n = SKIDn
    uint8_t bump = 0;       // 0..4 (wheel height noise)
    int8_t kind = -1;       // the game's ROAD KINDS id, -1 = derived from the material
    float grip[3] = {};     // slick, rain, snow (dry asphalt slick = 1.0)
    float gripRaw[3] = {};  // the original values (0 when derived)
    std::string name;
};

struct SurfaceData
{
    uint32_t game = 0;        // 0 unspecified, 1 Screamer, 2 Screamer 2, 3 Screamer Rally
    uint32_t defaultTyre = 0; // 0 slick, 1 rain, 2 snow
    uint32_t trackStart = 0, trackTriangles = 0;
    bool perFace = false;     // faceIds match the loaded track part
    std::vector<SurfaceEntry> entries;
    std::vector<uint8_t> faceIds; // entry per track-part triangle
    std::vector<uint64_t> materialKeys; // texBase << 32 | texSize, sorted
    std::vector<uint16_t> materialEntries;

    bool Empty() const { return entries.empty(); }
    // Entry of a track-part triangle (index into the part, not the global index array);
    // falls back to the material when the per-face ids do not match the track part.
    uint8_t EntryOfTriangle(uint32_t tri, uint32_t texBase, uint32_t texSize) const;
    uint8_t EntryOfMaterial(uint32_t texBase, uint32_t texSize) const;
};

const char* SurfaceClassName(SurfaceClass c);

// Parses a SURF chunk at data (size bytes left in the file). used = the chunk's size. Returns
// false if the bytes are not a readable version-1 chunk.
bool ParseSurfaceChunk(const uint8_t* data, size_t size, SurfaceData& out, size_t& used);

// One log line per entry: class, flags, grips, bumpiness, smoke, sounds, triangle count.
void LogSurfaceTable(const SurfaceData& s);
