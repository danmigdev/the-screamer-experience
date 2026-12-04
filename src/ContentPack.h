#pragma once

#include "Scene.h"

#include <map>

// Contributed content packs (.scpk): original cars and tracks under their own licences, kept
// apart from the game data. Written by tools/content/pack_build.py from a contributor pack
// (pack.json + glTF models, docs/CONTRIBUTING_CONTENT.md); the format is described in
// tools/content/scpk.py. The original .scrm format and its loader are not involved.
//
// Engine space as in .scrm: left-handed, +Y up, metres, car noses towards -Z, front faces
// clockwise. Every vertex uses kPatternPack (texBase = texture layer, texSize = material flags).
struct ContentPack
{
    enum Type : uint32_t
    {
        kTrack = 1,
        kCar = 2,
    };
    enum PartKind : uint32_t
    {
        kPartTrack = 0,
        kPartBody = 1,
        kPartWheel = 3,     // rotates about its X axis, front wheels steer; vertices around `offset`
        kPartBrakeLamp = 4, // lit copy of the brake lamps, drawn while braking
        kPartBoostLamp = 5, // drawn while accelerating hard
    };
    struct Part
    {
        std::string name;
        MeshRange range; // in this pack's index list
        uint32_t kind = 0;
        DirectX::XMFLOAT3 offset = {};
        float radius = 0.0f;
    };
    struct CarStats
    {
        float topSpeed, grip, accel, brake, mass; // m/s (simulation units), m/s^2, scales, kg
        float length, width, height, wheelbase, track; // m
    };
    static constexpr uint32_t kNoTexture = 0xFFFFFFFFu;
    static constexpr uint32_t kMaxSlots = 10; // cars in a race (ScreamerScene kMaxCars)

    uint32_t type = 0;
    std::wstring file;
    std::map<std::string, std::string> meta; // id, name, version, author, license, description, builder
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    std::vector<Part> parts;
    UINT layerSize = 0;
    std::vector<std::vector<uint8_t>> layers; // RGBA8, layerSize x layerSize each
    bool hasCar = false;
    CarStats car = {};
    bool hasEnvironment = false;
    DirectX::XMFLOAT3 fog = {0.72f, 0.80f, 0.88f};
    DirectX::XMFLOAT3 skyTop = {0.22f, 0.42f, 0.78f};
    uint32_t laps = 3;
    std::vector<uint8_t> skyRgba; // 512x256 panorama in the engine layout, empty = none
    std::vector<std::vector<DirectX::XMFLOAT4>> paths; // per grid slot: x, y, z, bank
    std::vector<DirectX::XMFLOAT4> grid;               // x, y, z, lateral offset

    // Reads and validates a pack. Textures are decoded with WIC: COM must be initialised.
    bool Load(const std::wstring& path, std::string& error);
    std::string Meta(const char* key) const;
    const Part* FindPart(uint32_t kind) const;
};

// --check-pack: loads and validates a pack, assembles it into a ScreamerScene with the given
// original track (.scrm, optional) and car packs, and simulates a race on the CPU. Creates no
// window and no GPU device. Prints a report; returns the process exit code (0 = OK).
// trackPack (--track-pack, optional) is the track a car pack races on without any game file;
// it is not used when the checked pack is itself a track.
int CheckContentPack(const std::wstring& pack, const std::wstring& scrm, const std::wstring& trackPack,
                     const std::vector<std::wstring>& carPacks, double seconds);
