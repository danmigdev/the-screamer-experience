#pragma once

#include "Scene.h"

class CollisionWorld;

// A racing line resampled at ~1 m with a horizontal frame per sample, for player cars:
// projection of a world position to (distance along the line, lateral offset).
class LineFrame
{
public:
    struct Sample
    {
        DirectX::XMFLOAT3 pos;
        DirectX::XMFLOAT3 fwd;   // horizontal unit tangent
        DirectX::XMFLOAT3 right; // horizontal unit normal, + = right of the travel direction
        float bank = 0.0f;       // rad, + = right side lower
    };
    struct Projection
    {
        float s = 0.0f; // distance along the line, [0, length)
        float d = 0.0f; // lateral offset, + = right
        float y = 0.0f; // line height at s
    };

    void Build(const std::vector<DirectX::XMFLOAT3>& points, const std::vector<float>& bank, bool open = false);
    bool Empty() const { return samples_.empty(); }
    float Length() const { return length_; }
    float Spacing() const { return step_; }
    size_t Count() const { return samples_.size(); }
    const Sample& operator[](size_t i) const { return samples_[open_ ? std::min(i, samples_.size() - 1) : i % samples_.size()]; }

    // Interpolated sample at distance s (wraps on circuits, clamps on open roads).
    Sample At(float s) const;
    // Signed curvature (1/m, + = right-hand turn) at s.
    float Curvature(float s) const;
    // Closest point near sHint (local search over +-window metres); sHint < 0 = global search.
    Projection Project(const DirectX::XMFLOAT3& p, float sHint, float window = 40.0f) const;
    float Wrap(float s) const;

private:
    std::vector<Sample> samples_;
    bool open_ = false;
    float length_ = 0.0f;
    float step_ = 1.0f;
};

// The drivable road around the reference racing line (path 0): its left / right extent per
// line sample, estimated from the track triangles (walking sideways from the line until the
// surface drops, steps up or a wall / fence blocks the way) and never narrower than the
// other racing lines need; plus a uniform XZ grid of the track triangles near the road for
// surface height queries.
class RoadModel
{
public:
    bool Build(const std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, const MeshRange& track,
               const std::vector<std::vector<DirectX::XMFLOAT3>>& lines,
               const std::vector<std::vector<float>>& banks, const std::vector<uint32_t>& fordSheets = {});

    // Streamed course. The scene owns the collision world and installs each new merger in place.
    void BuildOpen(const std::vector<DirectX::XMFLOAT3>& points, const std::vector<float>& bank,
                   const CollisionWorld& world);

    const LineFrame& Line() const { return line_; }
    // Road extent (m, >= 0) left and right of the reference line at s.
    void Extent(float s, float& left, float& right) const;
    // Highest road surface under (x, z) between yBottom and yTop; normal optional.
    bool Height(float x, float z, float yTop, float yBottom, float& y, DirectX::XMFLOAT3* normal = nullptr) const;
    // Surface height with a fallback on the line's banked plane when no triangle is found.
    float SurfaceHeight(float x, float z, float yTop, float yBottom, const LineFrame::Projection& pr) const;

private:
    struct Tri
    {
        DirectX::XMFLOAT3 a, b, c, n;
    };
    bool SegmentHitsWall(const DirectX::XMFLOAT3& p0, const DirectX::XMFLOAT3& p1) const;
    bool CellOf(float x, float z, int& cx, int& cz) const;

    LineFrame line_;
    const CollisionWorld* courseWorld_ = nullptr;
    std::vector<float> left_, right_; // per line sample

    float x0_ = 0, z0_ = 0, cell_ = 4.0f;
    int nx_ = 0, nz_ = 0;
    std::vector<Tri> floors_, walls_;
    std::vector<uint32_t> floorStart_, floorList_; // CSR: per cell
    std::vector<uint32_t> wallStart_, wallList_;
};
