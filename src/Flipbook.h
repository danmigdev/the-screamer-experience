#pragma once

#include "Common.h"
#include "Scene.h"

#include <unordered_map>
#include <vector>

// Flipbooks (tools/flipbook.py): the original's animated scenery textures. The exporter writes a
// frame table row per animated material at the end of the atlas ('ANM1', frame-0 texBase,
// texSize, frame count, then each frame's texBase - frame 0's) and marks the faces: vertex colour
// alpha kFlipbookAlpha, RGB = table row - texBase / 256 (16 bits) | (count - 1) << 16. The shader
// samples adjacent frames from the global clock (Scene.hlsl FlipbookFrames).

constexpr uint32_t kFlipbookMagic = 0x314D4E41u; // 'ANM1'
constexpr uint32_t kFlipbookAlpha = 253u;
constexpr uint32_t kHdInfoFrames = 0x4000u; // SCHD v2 info: the frames follow this entry (tools/hd_textures.py)

struct FlipbookTable
{
    uint32_t base = 0, size = 0; // frame 0 (the faces' texBase, texSize)
    uint32_t row = 0;            // atlas row of the table
    uint32_t count = 0;          // frames in the sequence (repeats included)
};

inline uint64_t FlipbookKey(uint32_t base, uint32_t size) { return (uint64_t(base) << 32) | size; }

// A flipbook face: an atlas pattern without baked shading, its colour alpha the mark.
inline bool IsFlipbookVertex(const Vertex& v)
{
    const uint32_t p = v.pattern & 0xFFu;
    return (p == kPatternAtlas || p == kPatternAtlasAlpha) && (v.pattern & 0x4000u) == 0 &&
           (v.color >> 24) == kFlipbookAlpha;
}

// The tables of a 256-wide atlas, by (frame-0 texBase, texSize).
std::unordered_map<uint64_t, FlipbookTable> FindFlipbooks(const std::vector<uint8_t>& atlas, UINT atlasW, UINT atlasH);

uint32_t FlipbookColour(const FlipbookTable& t);

// --original-anim: the waterfall sheets (kPatternWaterfall) back to the original's faces, alpha
// tested and run as the flipbook their table describes. Returns the vertices changed.
size_t RestoreOriginalAnimation(std::vector<Vertex>& vertices, const std::unordered_map<uint64_t, FlipbookTable>& tables);

// The low 14 bits of the original animation clock, normalized to [0,1).
// Multiplication by a frame count gives both the frame and the blend weight.
float FlipbookPhaseAt(double t);
// The original's frame at time t (s) of a sequence of `count` frames.
uint32_t FlipbookFrameAt(uint32_t count, double t);
