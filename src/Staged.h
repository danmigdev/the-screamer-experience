#pragma once

#include "Scene.h"

#include <memory>

// Content streamed in slots (coast-to-coast course, CourseScene): the renderer holds one
// vertex / index arena with a fixed region per slot, one atlas texture with a 256 x 16384
// page per slot, one HD texture with a region per slot and one BLAS per slot, and copies a
// slot's data in when its generation changes. The scene rebases a slot's data for its region
// (indices + vertex base, atlas addresses + page offset, HD material index + slot base), so
// draws index the arenas directly; it draws a slot only after SetSlotReady() for that
// generation. Slot 0 holds the scene's own Vertices() / Indices() / Atlas() / HdTextures()
// as they are (base 0, page 0, HD region 0): the cars.
struct StageLayout
{
    UINT slots = 0;
    std::vector<uint64_t> vertexBase, vertexCapacity; // per slot, in vertices
    std::vector<uint64_t> indexBase, indexCapacity;   // per slot, in indices
    static constexpr UINT kPageRows = 16384;          // atlas page p = columns 256p .. 256p + 255
    UINT skyRow = 0;                                  // reserved rows in page 0 for the active sky (512)
    UINT hdWidth = 0, hdHeight = 0;                   // HD texture size (0: none)
    std::vector<DirectX::XMUINT2> hdOrigin;           // per slot: origin of its HD region
    std::vector<DirectX::XMUINT2> hdSize;             // per slot: size of its HD region
    static constexpr UINT kHdMaterialsPerSlot = 1024; // HD index = slot * this + material + 1
    // A leg's track is drawn and ray traced as chunks of at most this many triangles: one BLAS
    // each, built one per frame (a 0.7 M triangle BLAS in one frame took ~17 ms of GPU time).
    static constexpr uint32_t kChunkTriangles = 65536;
    size_t maxDraws = 0;                              // TLAS instances
};

struct StageSlotData
{
    uint64_t generation = 0;                        // 0 = empty
    const std::vector<Vertex>* vertices = nullptr;  // rebased for the slot
    const std::vector<uint32_t>* indices = nullptr; // rebased for the slot
    const std::vector<uint8_t>* atlas = nullptr;    // RGBA8, 256 wide
    UINT atlasRows = 0;
    const HdTexturePack* hd = nullptr;              // optional; rects relative to its own image
    std::shared_ptr<const void> owner;              // keeps the data alive while the renderer copies it
    std::vector<MeshRange> meshes;                  // ranges to build acceleration structures for
};

class IStagedContent
{
public:
    virtual ~IStagedContent() = default;
    virtual const StageLayout& Layout() const = 0;
    virtual StageSlotData Slot(UINT slot) const = 0;
    // The renderer has the slot's data of this generation on the GPU (drawable next frame).
    virtual void SetSlotReady(UINT slot, uint64_t generation) = 0;
    // Uploads are spread over frames (one copy band or one BLAS per frame); true = something
    // needed now is missing (e.g. the player's own leg after a long frame): upload everything
    // pending in this frame.
    virtual bool UploadUrgent() const = 0;
    // Active sky panorama (two 256 x 256 RGBA blocks, the .scrm layout) for the reserved rows;
    // the version changes when it does.
    virtual const std::vector<uint8_t>* Sky(uint64_t& version) const = 0;
};
