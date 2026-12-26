#pragma once

// Terrain blend (tools/terrain_blend.py): soft transitions between ground materials. Blended ground
// vertices carry exact surface tag 4 and, in their colour, the share of the neighbouring material (R)
// and a layer (G, the same on a triangle's three corners); the BLND chunk after the racing lines
// describes each layer. The scene shader (shaders/Scene.hlsl, FetchBlend / TerrainBlend) reads the
// layers as descriptors appended to the HD rectangle table: for a face whose HD material is m, the
// header sits at entry R + 1023 with R = ((m - 1) / 1024) * 1024 (0 for an untagged face), three
// entries per layer below it. A course slot's range is exactly its 1024 HD materials
// (StageLayout::kHdMaterialsPerSlot); a single track pads its table to 1024 entries.

#include "Scene.h"

#include <cstddef>
#include <cstdint>
#include <unordered_map>
#include <vector>

constexpr uint32_t kPatternBlend = kTerrainBlendSurfaceTag << kSurfaceTagShift; // Test with HasTerrainBlend.
constexpr uint32_t kBlendRange = 1024;           // entries per descriptor range (= kHdMaterialsPerSlot)
constexpr uint32_t kBlendMagic = 0x444E4C42u;    // "BLND"

// One BLND record (48 bytes, tools/terrain_blend.py).
struct BlendLayer
{
    uint32_t nbrBase, nbrSize;  // the neighbouring material (sampled with planar uvs)
    uint32_t ownBase, ownSize;  // the face's own material
    uint8_t style, flags, ownClass, nbrClass;
    uint8_t nbrMean[3], edge;   // mean colour of the neighbour, cover share at the boundary (x 255)
    uint8_t ownMean[3], pad;
    float tileU, tileV, phaseX, phaseZ;
    uint8_t uv[4];              // ua, ub, va, vb (0..255, 255 = 256)
};
static_assert(sizeof(BlendLayer) == 48, "BLND record (tools/terrain_blend.py)");

// Styles and ground classes (tools/terrain_blend.py STYLES / CLASSES).
enum BlendStyle : uint8_t { kBlendNone = 0, kBlendDust = 1, kBlendWorn = 2, kBlendPatchy = 3, kBlendSnow = 4 };
constexpr uint8_t kBlendFlagNbrCover = 1; // the neighbouring material covers the face's own
enum GroundClass : uint8_t
{
    kGroundNone = 0, kGroundAsphalt, kGroundConcrete, kGroundGrass, kGroundDirt, kGroundSand, kGroundGravel,
    kGroundRock, kGroundSnow, kGroundMud
};

// Size in bytes of the trailing chunk at data (VEG1, SURF or BLND; 0 if unknown or malformed).
size_t TrailingChunkSize(const uint8_t* data, size_t size);

// The BLND layers among the chunks after the racing lines (data = the first chunk). False if there
// is none or it is malformed.
bool FindBlendChunk(const uint8_t* data, size_t size, std::vector<BlendLayer>& layers);

// Writes the descriptor range of a table of HD rectangles (4 uint32 per entry; entries before
// `materials` are the HD rectangles and stay). The table grows to kBlendRange entries. hdIndex:
// material (texBase << 32 | texSize) -> the value its vertices carry in pattern bits 16..28 (HD
// index + 1, global; missing = no HD), pageOffset: added to the neighbours' atlas addresses (course
// slots). Layers that do not fit above the materials are left out (their faces draw unblended).
// Returns the layers written.
uint32_t WriteBlendDescriptors(std::vector<uint32_t>& rects, uint32_t materials, const std::vector<BlendLayer>& layers,
                               const std::unordered_map<uint64_t, uint32_t>& hdIndex, uint32_t pageOffset,
                               bool pairPatchyLayers = false);

// Physics hook for the unified physics step (not used by the driving models yet): dust or sand
// lying on a road face at the barycentric point (b1, b2) of the triangle (a, b, c), 0..1: the
// share of a dust layer's neighbour, 0 elsewhere. A road model can scale its grip by
// 1 - kBlendDustGripLoss * dust (dusty asphalt near the desert is a little slippery).
constexpr float kBlendDustGripLoss = 0.08f;
float BlendDustAt(const Vertex& a, const Vertex& b, const Vertex& c, float b1, float b2,
                  const std::vector<BlendLayer>& layers);
