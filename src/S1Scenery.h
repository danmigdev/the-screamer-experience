#pragma once

#include "Scene.h"

// The art, sky and sky profile use the same stem for either direction.
// Return the file name without directory or extension.
std::wstring S1TrackArtStem(const std::wstring& trackPath);

// SMOT v1 holds the moving models in the track's vertex format. The path is in linked
// order, in metres. Only its node centres carry a height. Both handles are (x, z).
struct S1SceneryNode
{
    DirectX::XMFLOAT3 pos;
    DirectX::XMFLOAT2 in, out;
};

struct S1SceneryObject
{
    uint32_t indexStart = 0, indexCount = 0;
    float speed = 0.0f; // m/s
    std::vector<S1SceneryNode> nodes;
    std::vector<double> arcLength; // cumulative XZ metres at each piece boundary, including the closing point
};

struct S1Scenery
{
    std::string track;
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;   // relative to the first vertex in this file
    std::vector<uint8_t> extraRows; // RGBA8 frame tables directly after the SCRM atlas
    std::vector<S1SceneryObject> objects;
};

// Validate against the SCRM dimensions before appending any other textures.
// On failure out is empty and error describes the failed check.
bool LoadS1Scenery(const std::wstring& path, const std::string& expectedTrack, uint32_t atlasWidth,
                    uint32_t atlasHeight, S1Scenery& out, std::string& error);

// Sample a loaded object from absolute scene time, including the starting grid.
// Returns a world position in metres and the horizontal unit direction of travel.
bool SampleS1Scenery(const S1SceneryObject& object, double elapsedSeconds,
                     DirectX::XMFLOAT3& position, DirectX::XMFLOAT3& tangent);

// SPOS v1 reuses a span of the SCRM track mesh. Transforms operate on row
// vectors in metres. The inverse undoes the original placement and swaps Y/Z.
struct S1PoseBlock
{
    uint32_t indexStart = 0, indexCount = 0; // relative to the track part
    DirectX::XMFLOAT4X3 toLocal;
    std::vector<DirectX::XMFLOAT4X3> frames; // local to world, including the first pose
};

// trackIndexCount includes the classic track geometry, excluding all car parts.
bool LoadS1Poses(const std::wstring& path, const std::string& expectedTrack, uint32_t trackIndexCount,
                 std::vector<S1PoseBlock>& out, std::string& error);

// Fractional frame in the looping sequence, or -1 for an empty block or invalid time.
double S1PoseFrameAt(size_t count, double elapsedSeconds);

// Sample at render time. The original animation option holds the preceding key.
bool SampleS1Pose(const S1PoseBlock& block, double elapsedSeconds, DirectX::XMFLOAT4X4& world,
                  bool originalAnim = false);
