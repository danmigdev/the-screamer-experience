#pragma once

#include "Common.h"
#include "Device.h"
#include "Staged.h"

#include <future>
#include <memory>

// GPU side of content streamed in slots (Staged.h, coast-to-coast course): one vertex and
// one index arena in upload heaps with a fixed region per slot, one atlas texture with a
// 256 x 16384 page per slot (Scene.hlsl's AtlasTexel addresses rows past 16383 in the next
// page), one HD texture with a region per slot and one rectangle table, and bottom-level
// acceleration structures per slot mesh. A slot whose generation changes is copied in on a
// worker thread once the frames in flight no longer read its region; the texture copies and
// BLAS builds are recorded into the frame's command list, then the slot is reported ready.
class StageGpu
{
public:
    ~StageGpu();
    // Creates the resources, writes the atlas / HD / rectangle views into heap slots
    // atlasSlot, hdSlot and hdSlot + 1, and uploads every slot that already has data (blocking).
    void Init(Device& device, ID3D12DescriptorHeap* heap, UINT srvStride, UINT atlasSlot, UINT hdSlot,
              IStagedContent& content, bool raytracing);
    // Per frame, before the scene pass.
    void Update(ID3D12GraphicsCommandList* cmd, ID3D12GraphicsCommandList4* cmd4, uint64_t frame);

    const D3D12_VERTEX_BUFFER_VIEW& VertexView() const { return vbView_; }
    const D3D12_INDEX_BUFFER_VIEW& IndexView() const { return ibView_; }
    D3D12_GPU_VIRTUAL_ADDRESS Blas(uint32_t indexStart) const; // 0 = none
    bool HdAvailable() const { return hd_ != nullptr; }

private:
    // One unit of GPU upload work, recorded in one frame.
    struct Step
    {
        enum Kind { Atlas, Hd, Blas } kind = Atlas;
        UINT level = 0, y0 = 0, y1 = 0; // Hd: rows y0..y1 of a mip level
        size_t mesh = 0;                // Blas: index into the job's meshes
    };
    struct Job
    {
        uint64_t generation = 0;
        uint64_t seenFrame = 0;
        bool started = false;
        bool prepared = false; // worker done: the steps below are recorded over the next frames
        StageSlotData data;
        std::future<bool> work;
        ComPtr<ID3D12Resource> atlasStaging, hdStaging;
        UINT atlasRows = 0;
        D3D12_PLACED_SUBRESOURCE_FOOTPRINT hdFootprints[5] = {};
        UINT hdLevels = 0;
        std::vector<uint32_t> rects;
        std::vector<Step> steps;
        size_t next = 0;
    };
    struct Slot
    {
        uint64_t uploaded = 0;
        Job job;
        std::vector<std::pair<uint32_t, ComPtr<ID3D12Resource>>> blas; // index start -> BLAS
    };

    bool PrepareSlot(UINT slot, Job& job); // worker thread: arenas, staging buffers, rects
    void PlanSteps(Job& job) const;        // atlas copy, HD bands of <= 16 MB, one step per BLAS
    void RecordStep(UINT slot, Job& job, const Step& step, ID3D12GraphicsCommandList* cmd,
                    ID3D12GraphicsCommandList4* cmd4, uint64_t frame);
    void FinishSlot(UINT slot, Job& job); // rectangles, slot reported ready
    void RecordSky(ID3D12GraphicsCommandList* cmd, uint64_t frame);
    void Retire(ComPtr<ID3D12Resource> r, uint64_t frame);

    Device* dev_ = nullptr;
    IStagedContent* content_ = nullptr;
    StageLayout layout_;
    bool raytracing_ = false;
    std::vector<Slot> slots_;

    ComPtr<ID3D12Resource> vb_, ib_, atlas_, hd_, rects_;
    uint8_t* vbMapped_ = nullptr;
    uint8_t* ibMapped_ = nullptr;
    uint32_t* rectsMapped_ = nullptr;
    D3D12_VERTEX_BUFFER_VIEW vbView_ = {};
    D3D12_INDEX_BUFFER_VIEW ibView_ = {};
    ComPtr<ID3D12Resource> skyStaging_[Device::kFramesInFlight];
    uint8_t* skyMapped_[Device::kFramesInFlight] = {};
    uint64_t skyVersion_ = UINT64_MAX;
    std::vector<std::pair<uint64_t, ComPtr<ID3D12Resource>>> retired_;
};
