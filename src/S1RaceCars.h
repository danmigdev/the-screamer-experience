#pragma once

// The race cars of a track's content for the original Screamer 1's CAR SELECTION (S1-072 increment 4b, owner decision
// 6: the car screen shows the HD race cars, the same models driven in races, not the menu's low-detail models). Read
// from the track's .scrm (only the car models' parts: body, glass, wheels; the race's own lamps stay off) and its HD
// texture pack (only the cars' materials), into a compact set the menu scene appends to its own: vertices in the
// engine's layout with their atlas addresses moved into a compact 256-wide atlas of the cars' original texels, their HD
// materials renumbered into a compact HD atlas (each rectangle with its gutter). The body's normals are smoothed and
// its glass faces split off as in the race (src/ScreamerScene.cpp), so the paint reflects and the glass looks the same.
//
// Pure CPU work with no logging: it runs on a worker thread while the menu shows its other screens (the .scrm and its
// HD atlas are large); the menu scene takes the result on its own thread.

#include "Scene.h"

#include <string>
#include <vector>

struct S1RaceCarModel
{
    bool present = false;
    MeshRange alternate;                      // the same shape with the second paint
    MeshRange body, glass;                    // in S1RaceCars::indices
    DirectX::XMFLOAT4 cabin = {0, 0, 0, 0};   // DrawItem::cabin, from the glass faces
    struct Wheel
    {
        float displayX = 0.0f; // lateral presentation at rest
        MeshRange mesh;
        DirectX::XMFLOAT3 offset = {}; // the wheel's centre in the model (metres; nose -Z, y up from the road)
    };
    std::vector<Wheel> wheels;
    float halfLength = 0.0f, halfWidth = 0.0f, roof = 0.0f; // its extent (m)
};

struct S1RaceCars
{
    std::wstring track; // the .scrm they come from
    std::vector<S1RaceCarModel> models; // by the track's car model index (0 = AUTO00)
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<uint8_t> atlas; // RGBA8, 256 wide: the cars' original texels
    UINT atlasRows = 0;
    HdTexturePack hd;           // the cars' HD materials (empty: the track has no HD pack)
    size_t hdTagged = 0;        // vertices with an HD material
    size_t Parts() const;       // drawn parts of every model (body, glass, wheels)
};

// Reads the car models of a .scrm (format v4/v5, tools/export_track.py) and its HD pack (<stem>_hd.bin / .png, when
// present). false with a message when the file cannot be read or has no car model.
bool LoadS1RaceCars(const std::wstring& scrmPath, S1RaceCars& out, std::string* error);

// The race's smoothing of a car body's normals (body and lamps share one neighbourhood): area-weighted face normals
// across gentle edges, creases over about 35 degrees kept (src/ScreamerScene.cpp uses it for the race's cars).
void SmoothCarNormals(std::vector<Vertex>& vertices, const std::vector<uint32_t>& indices, const MeshRange& a,
                      const MeshRange& b);
