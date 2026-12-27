#pragma once

// The content index of the front end (tools/content_index.py): the three games' tracks with the
// cars each .scrm carries, the cars, and the world routes, read from one JSON file. Paths in the
// file are relative to it; Load resolves them.

#include <DirectXMath.h>

#include "S1RaceGrid.h"

#include <string>
#include <vector>

class Json;

std::string S1CarPart(int model);

// Direct standalone races can name a scene without a loaded menu index.
bool StandaloneTrackAllowed(const std::wstring& file);

struct ContentCar
{
    std::string id;    // e.g. s1_auto00
    std::string game;  // s1 | s2 | rally
    std::string title; // e.g. CAR 1
    std::string part;  // the body part's name in the .scrm (auto00, s2_11)
};

struct ContentTrack
{
    // One .scrm of the track. Installed S1 sets can omit unfinished models.
    struct CarSet
    {
        std::wstring file;
        std::vector<std::string> cars;
        bool hd = false; // HD texture pack next to it
        std::wstring drivingData; // the classic S1 driving data of the content (installed index); empty: none
        std::wstring cameras;     // the original S1 camera posts of the track (installed index, S1-072); empty: none
        std::wstring hud;         // the race screen's HUD art table, GAME_hud.bin next to the track (S1-072 inc. 5b)
        std::wstring props;       // optional per-layout race props
        // The award body can exist even when it is absent from the player list.
        std::string s1SpecialCar;
        std::vector<int> s1Models;
        int ModelAt(size_t row) const { return row < s1Models.size() ? s1Models[row] : int(row); }
        std::string RecordingCar(int model) const
        {
            for (size_t i = 0; i < cars.size(); ++i)
                if (ModelAt(i) == model) return cars[i];
            return model == s1car::kSpecialModel ? s1SpecialCar : std::string();
        }
    };
    std::string id, game, title, subtitle, variant, base, sky;
    float lengthM = 0.0f;
    int lines = 0; // racing lines = grid size (at most 10 cars)
    int grid = 0;
    std::vector<CarSet> sets;
    std::vector<DirectX::XMFLOAT2> outline; // racing line 0 in a unit box (menu track map)
    std::vector<std::pair<std::string, float>> surfaces; // Rally: surface and share (%)

    // The set carrying a car and the car's model index in it; false when no set has it.
    bool FindCar(const std::string& carId, size_t& set, int& model) const;
    std::vector<std::string> AllCars() const; // every set's cars, first set first, no repeats
};

struct ContentRoute
{
    std::string id, title, blurb;
    std::wstring course;
    DirectX::XMFLOAT2 map = {}; // marker on the world map (map units: x 0..1, y 0..aspect)
    float color[3] = {1, 1, 1};
    int legs = 0, stages = 0;
    float lengthKm = 0.0f;
};

struct ContentGame
{
    std::string id, title, shortName;
    int year = 0;
    std::vector<size_t> tracks; // indices into ContentIndex::tracks
    std::vector<size_t> cars;   // indices into ContentIndex::cars
    std::vector<std::string> modes; // hook: the game's own modes from its menu data (empty for now)
};

// World map of the route picker (routes.txt of feat/world-routes: our own simplified outlines).
struct WorldMap
{
    float aspect = 0.5f;
    struct Region
    {
        std::string id;
        std::vector<DirectX::XMFLOAT2> triangles;
        std::vector<std::vector<DirectX::XMFLOAT2>> coasts; // closed loops
        std::vector<DirectX::XMFLOAT2> nodes;              // the route's stage nodes
    };
    const Region* Find(const std::string& id) const;
    std::vector<Region> regions;
    bool Load(const std::wstring& routesTxt);
    bool Empty() const { return regions.empty(); }
};

class ContentIndex
{
public:
    // Reads the index; false (with a message) when missing or invalid. An empty index is valid.
    bool Load(const std::wstring& path, std::string* error = nullptr);
    // --content-index, else work\content_index.json, else work\agent_frontend\content_index.json
    // (relative to the working directory, then to the executable's repository).
    static std::wstring FindDefault();

    std::wstring path;
    std::vector<ContentGame> games;
    std::vector<ContentTrack> tracks;
    std::vector<ContentCar> cars;
    std::vector<ContentRoute> routes;
    WorldMap world;
    // The original S1 front-end pack's manifest (frontend/S1_frontend.json, installed index key
    // s1_frontend); empty when the content has none.
    std::wstring frontEnd;

    const ContentGame* Game(const std::string& id) const;
    const ContentTrack* Track(const std::string& id) const;
    const ContentCar* Car(const std::string& id) const;
    const ContentRoute* Route(const std::string& id) const;
    int TrackIndex(const std::string& id) const;
    // The classic S1 driving data the index lists for a track file (compared as full paths, case
    // insensitive); empty when the index has none for it.
    std::wstring DrivingDataFor(const std::wstring& trackFile) const;
    // The original S1 camera posts (<track>_cameras.json) the index lists for a track file, compared likewise.
    std::wstring CamerasFor(const std::wstring& trackFile) const;
    // The race screen's HUD art (GAME_hud.bin, the local generation's) the index lists for a track file, compared likewise.
    std::wstring HudFor(const std::wstring& trackFile) const;
    std::wstring PropsFor(const std::wstring& trackFile) const;
    std::string Summary() const; // "3 games, 50 tracks, 32 cars, 5 routes"

private:
    friend struct InstalledS2Reader;
    bool ReadEntries(const std::wstring& file, const Json& data, std::string* error);
};
