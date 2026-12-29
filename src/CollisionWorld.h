#pragma once

#include "Scene.h"

struct SurfaceData;

// Static collision geometry of a track, built once from the track mesh at load:
//  - the drivable surface (faces flatter than ~53 deg), for the height and tilt under the wheels;
//  - the walls (steeper faces: barriers, guard rails, buildings, tunnel walls, pillars, objects),
//    alpha-tested faces only where their texels are mostly opaque; not the seam skirts lying on
//    the road, nor what the original drivers go through: faces the racing lines cross at car
//    height and materials crossed that often (light shafts of street lamps).
// Only faces near the racing lines are kept; both sets are indexed by a uniform grid in xz.
class CollisionWorld
{
public:
    struct BuildInput
    {
        const std::vector<Vertex>* vertices = nullptr;
        const std::vector<uint32_t>* indices = nullptr;
        MeshRange range;                          // the track mesh
        const std::vector<uint8_t>* atlas = nullptr; // RGBA8, 256 texels wide (alpha-tested faces)
        UINT atlasW = 0, atlasH = 0;
        std::vector<DirectX::XMFLOAT3> keepNear;  // racing line points
        std::vector<const std::vector<DirectX::XMFLOAT3>*> lines; // racing lines (closed polylines)
        float radius = 40.0f;                     // faces farther than this (xz) are dropped
        bool openLines = false;                   // the lines do not close (coast-to-coast legs)
        const SurfaceData* surfaceData = nullptr; // optional SURF tags for this mesh, used only during Build
    };
    void Build(const BuildInput& in);
    // The faces of several worlds, each placed by its transform (row vectors, model -> world: a
    // course leg in the world), in one world with its own grids (feat/coast-to-coast: the
    // collision world of the legs loaded now).
    void Merge(const std::vector<std::pair<const CollisionWorld*, DirectX::XMFLOAT4X4>>& parts);
    bool Empty() const { return walls_.empty() && surfaces_.empty(); }

    // Road height at (x, z): of the faces above/below that point, the one closest to yRef
    // within [yRef - 2.5, yRef + 1.5] (so bridges overhead and roads below are ignored).
    // normal (optional): upward unit normal of that face. When requested before
    // Build, entry is its aligned S2 SURF entry, or -1 without an observation.
    void TraceSurfaceEntries() { traceSurfaceEntries_ = true; }
    bool HasSurfaceEntries() const { return !surfaceEntries_.empty(); }
    bool SurfaceHeight(float x, float z, float yRef, float& y, DirectX::XMFLOAT3* normal = nullptr,
                       int* entry = nullptr) const;
    // Follow the floor through the entire short move, even where another level
    // would be nearer at the far end. Return its height at the destination.
    // At a break, report the direction of the last supported edge if known.
    bool ContinueSurface(DirectX::XMFLOAT3 from, float x, float z, float& height, DirectX::XMFLOAT2& edge) const;
    // The lowest flat face over (x, z) between yLo and yHi (a roof, a bridge deck or an overhang
    // above the road); false if none.
    bool SurfaceAbove(float x, float z, float yLo, float yHi, float& y) const;
    // Lighting only. The sampling point is at road height.
    bool CoveredRoad(DirectX::XMFLOAT3 p) const;

    // Repeated height queries in a small area (the tread of a tyre): the surface faces whose
    // bounds overlap [xa, xb] x [za, zb], then SurfaceHeight among them only.
    void GatherSurface(float xa, float za, float xb, float zb, std::vector<uint32_t>& out) const;
    bool SurfaceHeightIn(const std::vector<uint32_t>& faces, float x, float z, float yRef, float& y) const;
    // The highest of those faces at (x, z) within [yLo, yHi] (a tyre stands on the top layer: a
    // kerb or a pavement over the road that runs on under it), faces larger than maxArea (m^2)
    // left out (terrain planes the road dips under: MAP2 has a large one just over the road).
    bool SurfaceTopIn(const std::vector<uint32_t>& faces, float x, float z, float yLo, float yHi, float maxArea,
                      float& y) const;

    // Exact lower-cylinder support over clipped road triangles, including a kerb between
    // tread samples. Origin is the wheel's pivot projected onto the chassis plane.
    bool TyreSupport(DirectX::XMFLOAT3 origin, DirectX::XMFLOAT3 axle, DirectX::XMFLOAT3 up,
                     DirectX::XMFLOAT3 forward, float x0, float x1, float radius, float& height) const;

    // Overlap beyond the contact allowance along the wheel's up axis, for display only.
    // By default only small seams count. A kerb can have a larger support range.
    // Pass a bottom vertex to also settle small gaps on a supported, rounded shoulder.
    float TreadOverlap(const DirectX::XMFLOAT4X4& wheel, const std::vector<DirectX::XMFLOAT3>& tread,
                       float x0, float x1, float radius, float allowance = 0, float kerb = 0,
                       const DirectX::XMFLOAT3* bottom = nullptr) const;

    // A car's collision box standing on its road plane.
    struct Box
    {
        DirectX::XMFLOAT3 base;            // centre of the footprint at road level (world)
        DirectX::XMFLOAT3 right, up, fwd;  // orthonormal; up = road normal under the car
        float halfW = 0.9f, halfL = 2.2f;  // footprint half extents (m)
        float clearance = 0.22f;           // faces below this height above the road do not touch the body (kerbs, seams)
        float height = 1.2f;               // roof height above the road
    };
    struct WallContact
    {
        DirectX::XMFLOAT3 dir;   // unit push direction for the car (in its road plane), away from the wall
        float depth = 0.0f;      // penetration along dir (m)
        DirectX::XMFLOAT3 point; // contact point on the car (world)
    };
    // Candidate wall faces around a box (indices into the wall set), for repeated tests.
    void GatherWalls(const Box& box, float margin, std::vector<uint32_t>& out) const;
    // Deepest contact of the box with the given wall faces; false if it touches none.
    bool DeepestWallContact(const Box& box, const std::vector<uint32_t>& candidates, WallContact& out) const;

    // Deepest overlap (m) of a convex outline standing on the box's road plane (points x across,
    // z along, relative to box.base; the box's clearance..height band) with the given wall
    // faces: the smallest move that clears each face, the largest over the faces. 0 = none.
    float OutlineWallDepth(const Box& box, const std::vector<DirectX::XMFLOAT2>& outline,
                           const std::vector<uint32_t>& candidates) const;

    // Distance along a ray (unit dir) to the first wall face; maxDist when there is none.
    float RayWall(DirectX::XMFLOAT3 origin, DirectX::XMFLOAT3 dir, float maxDist) const;

    // Room across the road in a slab (a box: base on a racing line, fwd along it, halfL half the
    // slab's length, clearance..height the band of the car bodies): distance from the base to
    // the nearest wall part on its left and on its right, at most maxDist. Thin objects between
    // two slabs are not missed (no ray sampling); faces across the base are ignored.
    void SideRoom(const Box& slab, float maxDist, float& left, float& right) const;

    struct Stats
    {
        size_t surfaceFaces = 0, wallFaces = 0, alphaOpenFaces = 0, skirtFaces = 0, cells = 0;
        size_t crossedFaces = 0, passableFaces = 0, passableMaterials = 0; // driven through
        double buildMs = 0.0;
    };
    const Stats& GetStats() const { return stats_; }
    // Sorted index-buffer offsets of visual water sheets above a solid ford.
    const std::vector<uint32_t>& FordSheets() const { return fordSheets_; }

private:
    struct Grid
    {
        float x0 = 0.0f, z0 = 0.0f, cell = 4.0f;
        int nx = 0, nz = 0;
        std::vector<uint32_t> start; // nx * nz + 1 (CSR)
        std::vector<uint32_t> items;
        bool CellRange(float xa, float za, float xb, float zb, int& i0, int& k0, int& i1, int& k1) const;
    };
    struct WallFace
    {
        DirectX::XMFLOAT3 a, b, c;
        DirectX::XMFLOAT3 n; // unit face normal (either side)
        bool s2LineCrossing = false;
    };
    struct SurfaceFace
    {
        DirectX::XMFLOAT3 a, b, c;
        DirectX::XMFLOAT3 n; // upward unit normal
    };
    struct RoofFace { DirectX::XMFLOAT3 a, b, c; };

    template <class Face>
    static void BuildGrid(Grid& g, const std::vector<Face>& faces, const Grid& shape);
    template <class Face>
    static bool LowestAbove(const Grid& grid, const std::vector<Face>& faces, float x, float z,
                            float yLo, float yHi, float& y);
    bool NearestSurface(float x, float z, float yRef, float& y, uint32_t& face) const;
    void Query(const Grid& g, float xa, float za, float xb, float zb, std::vector<uint32_t>& out) const;

    bool SupportedLip(const Box& box, float top, float x0, float z0, float x1, float z1) const;

    std::vector<WallFace> walls_;
    std::vector<SurfaceFace> surfaces_;
    bool traceSurfaceEntries_ = false;
    std::vector<uint8_t> surfaceEntries_; // aligned with retained faces only during wheel tracing
    std::vector<uint8_t> coveredRoad_; // S2 lighting only, aligned with the retained floors
    std::vector<RoofFace> roofs_;
    Grid roofGrid_;
    std::vector<uint32_t> fordSheets_;
    Grid wallGrid_, surfaceGrid_;
    mutable std::vector<uint32_t> stamp_; // de-duplication of faces spanning several cells
    mutable std::vector<uint32_t> scratch_;
    mutable uint32_t stampId_ = 0;
    Stats stats_;
};
