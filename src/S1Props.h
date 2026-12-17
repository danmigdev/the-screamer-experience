#pragma once

#include "Scene.h"

#include <array>
#include <string>
#include <vector>

// SPRP stores metre coordinates. The model's local origin is the centre of its footprint.
// Layout and model indices retain the source file order, including unsupported placements.
struct S1PropPlacement
{
    DirectX::XMFLOAT3 base;
    float yaw = 0.0f; // radians around +Y
    uint32_t model = 0;
    bool supported = false; // no road below this source point means no placement in the scene
};

struct S1PropGate
{
    DirectX::XMFLOAT2 centre; // XZ
    float radius = 0.0f;
    uint32_t bonus = 0; // source marker award in seconds
    uint32_t first = 0, second = 0; // indices in slalom
};

struct S1Props
{
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<MeshRange> models;
    std::vector<S1PropPlacement> normal, carnage, slalom;
    std::vector<S1PropGate> gates;
    std::array<float, 5> seconds = {}; // v2 and later, special checkpoint awards in difficulty file order
    HdTexturePack hd;
    uint32_t modelSetSize = 0; // v3 rows per model column, zero for legacy files
    unsigned selectedSet = 0;
};

// Fast menu capability check. Installation and scene load validate the complete payload.
bool HasSpecialProps(const std::wstring& path);

// Call for a present sidecar. A legacy track without one needs no setup.
// Validates the local material indices against both the original and the HD atlas.
bool LoadS1Props(const std::wstring& path, const std::string& expectedTrack, uint32_t atlasWidth,
                 uint32_t atlasHeight, S1Props& out, std::string& error);

// Call once after the track HD pack loads, before any blend descriptors. Appends the
// sidecar tiles, rebases HD material indices in props.vertices and consumes props.hd.
// An empty track HD pack selects the original texels for the props too.
bool AttachS1PropHd(S1Props& props, HdTexturePack& track, std::string& error);

// Before scene construction, choose regular models (0) or an alternate column (1 or 2).
// An unavailable choice leaves the layout unchanged. Special layouts always use the first column.
bool SelectS1PropSet(S1Props& props, unsigned choice);
