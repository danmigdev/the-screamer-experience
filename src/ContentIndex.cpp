#include "ContentIndex.h"

#include "Common.h"
#include "Json.h"
#ifdef TSE_S2_SETUP
#include "Installation.h"
#endif

#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <sstream>

using namespace DirectX;

std::string S1CarPart(int model)
{
    char name[16];
    std::snprintf(name, sizeof(name), "auto%02d", model);
    return name;
}

bool StandaloneTrackAllowed(const std::wstring& file)
{
    // Check the part table before starting a split child or opening a lobby.
    // s2_export.add_cars prefixes every vehicle draw, even in a renamed pack.
    // Scenery names and the file name carry no roster information.
    std::ifstream input(file, std::ios::binary);
    uint32_t header[15] = {};
    input.read(reinterpret_cast<char*>(header), sizeof(header));
    if (!input || std::memcmp(header, "SCRM", 4) || (header[1] != 4 && header[1] != 5) ||
        !header[4] || header[4] > 100000) return false;
    for (uint32_t i = 0; i < header[4]; ++i)
    {
        uint32_t part[16] = {};
        input.read(reinterpret_cast<char*>(part), sizeof(part));
        if (!input) return false;
        const uint32_t kind = part[10];
        if (kind >= 1 && kind <= 5 && !std::memcmp(part, "s2_", 3)) return false;
    }
    return true;
}

namespace
{
std::wstring DirOf(const std::wstring& path)
{
    const size_t slash = path.find_last_of(L"/\\");
    return slash == std::wstring::npos ? std::wstring() : path.substr(0, slash + 1);
}

// Relative paths of the index are relative to the index file; '/' becomes '\'.
std::wstring Resolve(const std::wstring& dir, const std::string& rel)
{
    std::wstring w = Utf8ToWide(rel);
    for (wchar_t& c : w)
        if (c == L'/') c = L'\\';
    const bool absolute = w.size() > 1 && (w[1] == L':' || (w[0] == L'\\' && w[1] == L'\\'));
    std::wstring joined = absolute ? w : dir + w;
    wchar_t full[MAX_PATH * 2];
    const DWORD n = GetFullPathNameW(joined.c_str(), DWORD(std::size(full)), full, nullptr);
    return n > 0 && n < std::size(full) ? std::wstring(full, n) : joined;
}

std::wstring FullPath(const std::wstring& p)
{
    wchar_t full[MAX_PATH * 2];
    const DWORD n = GetFullPathNameW(p.c_str(), DWORD(std::size(full)), full, nullptr);
    return n > 0 && n < std::size(full) ? std::wstring(full, n) : p;
}

bool Exists(const std::wstring& p)
{
    const DWORD a = GetFileAttributesW(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

// Inspect just the SCRM part table. Old installed indexes are inventoried
// and cannot be rewritten when a profile grants access to the extra model.
std::string SpecialCar(const ContentTrack::CarSet& set, const ContentIndex& index)
{
    constexpr size_t model = s1car::kSpecialModel;
    if (set.drivingData.empty() || set.cars.empty()) return {};
    const auto part = S1CarPart(s1car::kSpecialModel);
    std::string id = "s1_" + part;
    if (set.cars.size() > model)
    {
        const ContentCar* car = index.Car(set.cars[model]);
        if (!car || car->part != part) return {};
        id = car->id;
    }
    std::ifstream input(set.file, std::ios::binary | std::ios::ate);
    const std::streamoff bytes = input.tellg();
    input.seekg(0);
    uint32_t header[15] = {};
    input.read(reinterpret_cast<char*>(header), sizeof(header));
    if (!input || std::memcmp(header, "SCRM", 4) || (header[1] != 4 && header[1] != 5) ||
        !header[2] || header[4] > 100000 || header[5] != 256 || !header[6]) return {};
    const uint64_t buffers = 60ull + 64ull * header[4] + 48ull * header[2] + 4ull * header[3] + 1024ull * header[6];
    if (bytes < 0 || uint64_t(bytes) < buffers) return {};
    for (uint32_t i = 0; i < header[4]; ++i)
    {
        uint32_t record[16] = {};
        input.read(reinterpret_cast<char*>(record), sizeof(record));
        if (!input) return {};
        if (record[10] == 1 && record[11] == model && record[9] && record[9] % 3 == 0 &&
            uint64_t(record[8]) + record[9] <= header[3] && !std::memcmp(record, part.c_str(), part.size() + 1))
            return id;
    }
    return {};
}

// A route can be offered only when all its branches have been exported.
bool HasCourseAssets(const std::wstring& course)
{
    std::ifstream file(course);
    std::string line;
    bool hasLegs = false;
    const std::wstring dir = DirOf(course);
    while (std::getline(file, line))
    {
        std::istringstream in(line);
        std::string key;
        if (!(in >> key) || key != "leg") continue;
        int index, stage, row;
        std::string id, library, asset;
        if (!(in >> index >> id >> stage >> row >> library >> asset) || !Exists(Resolve(dir, asset)))
            return false;
        hasLegs = true;
    }
    return hasLegs;
}
} // namespace

bool ContentTrack::FindCar(const std::string& carId, size_t& set, int& model) const
{
    for (size_t s = 0; s < sets.size(); ++s)
        for (size_t m = 0; m < sets[s].cars.size(); ++m)
            if (sets[s].cars[m] == carId)
            {
                set = s;
                model = sets[s].ModelAt(m);
                return true;
            }
    return false;
}

std::vector<std::string> ContentTrack::AllCars() const
{
    std::vector<std::string> out;
    for (const CarSet& s : sets)
        for (const std::string& c : s.cars)
            if (std::find(out.begin(), out.end(), c) == out.end()) out.push_back(c);
    return out;
}

const WorldMap::Region* WorldMap::Find(const std::string& id) const
{
    for (const Region& r : regions)
        if (r.id == id) return &r;
    return nullptr;
}

bool WorldMap::Load(const std::wstring& routesTxt)
{
    regions.clear();
    std::ifstream f(routesTxt);
    if (!f) return false;
    std::string ln;
    auto region = [&](const std::string& id) -> Region& {
        for (Region& r : regions)
            if (r.id == id) return r;
        regions.push_back(Region{id, {}, {}, {}});
        return regions.back();
    };
    while (std::getline(f, ln))
    {
        std::istringstream in(ln);
        std::string key, id;
        if (!(in >> key) || key[0] == '#') continue;
        if (key == "aspect") in >> aspect;
        else if (key == "land" && in >> id)
        {
            Region& r = region(id);
            for (int k = 0; k < 3; ++k)
            {
                XMFLOAT2 p;
                if (in >> p.x >> p.y) r.triangles.push_back(p);
            }
            r.triangles.resize(r.triangles.size() / 3 * 3);
        }
        else if (key == "coast" && in >> id)
        {
            std::vector<XMFLOAT2> loop;
            XMFLOAT2 p;
            while (in >> p.x >> p.y) loop.push_back(p);
            if (loop.size() >= 3) region(id).coasts.push_back(std::move(loop));
        }
        else if (key == "node" && in >> id)
        {
            XMFLOAT2 p;
            if (in >> p.x >> p.y) region(id).nodes.push_back(p);
        }
    }
    return !regions.empty();
}

std::wstring ContentIndex::FindDefault()
{
    const wchar_t* candidates[] = {L"work\\content_index.json", L"work\\agent_frontend\\content_index.json"};
    for (const wchar_t* c : candidates)
        if (Exists(c)) return Resolve(L"", WideToUtf8(c));
    // Next to the executable's repository: build\<config>\bin\..\..\..\work
    const std::wstring exe = GetExecutableDir();
    for (const wchar_t* c : candidates)
    {
        const std::wstring p = Resolve(exe + L"\\..\\..\\..\\", WideToUtf8(c));
        if (Exists(p)) return p;
    }
    return std::wstring();
}

bool ContentIndex::Load(const std::wstring& file, std::string* error)
{
    Json j;
    std::string err;
    if (!Json::ReadFile(file, j, &err))
    {
        if (error) *error = WideToUtf8(file) + ": " + err;
        return false;
    }
    if (j["format"].String() != "openscreamer-content-index")
    {
        if (error) *error = WideToUtf8(file) + ": not a content index (tools/content_index.py)";
        return false;
    }
    const auto versions = std::filesystem::absolute(file).lexically_normal().parent_path().parent_path();
    if (j.Has("s2_install") || (!_wcsicmp(versions.filename().c_str(), L"versions") &&
                                !_wcsicmp(versions.parent_path().filename().c_str(), L"s2-local")))
    {
        if (j["s2_install"].Number() != 1)
        {
            if (error) *error = "Invalid installed S2 index";
            return false;
        }
#ifdef TSE_S2_SETUP
        return LoadInstalledS2Index(file, *this, error);
#else
        if (error) *error = "This build cannot verify a staged S2 installation";
        return false;
#endif
    }
    return ReadEntries(file, j, error);
}

bool ContentIndex::ReadEntries(const std::wstring& file, const Json& j, std::string* error)
{
    path = file;
    const std::wstring dir = DirOf(file);
    cars.clear();
    tracks.clear();
    games.clear();
    routes.clear();
    // The original S1 front-end pack (S1-072, src/FrontEndPack.*): its manifest, when the content has one.
    frontEnd.clear();
    if (!j["s1_frontend"].String().empty())
    {
        const std::wstring manifest = Resolve(dir, j["s1_frontend"].String());
        if (Exists(manifest)) frontEnd = manifest;
    }
    for (const Json& c : j["cars"].Items())
        cars.push_back({c["id"].String(), c["game"].String(), c["title"].String(), c["part"].String()});
    for (const Json& t : j["tracks"].Items())
    {
        ContentTrack tr;
        tr.id = t["id"].String();
        tr.game = t["game"].String();
        tr.title = t["title"].String();
        tr.subtitle = t["subtitle"].String();
        tr.variant = t["variant"].String("original");
        tr.base = t["base"].String();
        tr.sky = t["sky"].String("day");
        tr.lengthM = float(t["length_m"].Number());
        tr.lines = t["lines"].Int();
        tr.grid = t["grid"].Int(std::min(tr.lines, 10));
        for (const Json& s : t["sets"].Items())
        {
            ContentTrack::CarSet cs;
            if (s["file"].String().empty()) continue;
            cs.file = Resolve(dir, s["file"].String());
            if (!Exists(cs.file)) continue;
            cs.hd = s["hd"].Bool();
            // Kept even if the file is missing: the race then refuses to start instead of silently
            // driving another model.
            if (!s["driving_data"].String().empty()) cs.drivingData = Resolve(dir, s["driving_data"].String());
            // The original S1 camera posts (S1-072 increment 2): the attract cameras; a missing file keeps the
            // intro's stand-in view (the engine says so).
            if (!s["cameras"].String().empty()) cs.cameras = Resolve(dir, s["cameras"].String());
            // The race screen's HUD art (S1-072 increment 5b): GAME_hud.bin next to the track (installed index).
            if (!s["hud"].String().empty()) cs.hud = Resolve(dir, s["hud"].String());
            if (!s["props"].String().empty()) cs.props = Resolve(dir, s["props"].String());
            for (const Json& c : s["cars"].Items()) cs.cars.push_back(c.String());
            if (tr.game == "s1")
            {
                // Partial exports can renumber parts. Only the installed sparse list
                // overrides the original position-based contract.
                if (s.Has("s1_models"))
                {
                    const auto& models = s["s1_models"];
                    bool valid = models.IsArray() && models.Size() == cs.cars.size() && models.Size() > 0;
                    for (size_t i = 0; valid && i < cs.cars.size(); ++i)
                    {
                        const double model = models[i].Number(-1);
                        const auto* car = Car(cs.cars[i]);
                        valid = model >= 0 && model < s1car::kSpecialModel && int(model) == model &&
                                (i == 0 || model > cs.s1Models.back()) && car && car->part == S1CarPart(int(model));
                        if (valid) cs.s1Models.push_back(int(model));
                    }
                    if (!valid)
                    {
                        if (error) *error = "Invalid S1 car model mapping in " + tr.id;
                        return false;
                    }
                }
                cs.s1SpecialCar = SpecialCar(cs, *this);
            }
            tr.sets.push_back(std::move(cs));
        }
        for (const Json& p : t["outline"].Items())
            if (p.Size() >= 2) tr.outline.push_back(XMFLOAT2(float(p[0].Number()), float(p[1].Number())));
        for (const Json& s : t["surfaces"].Items())
            if (s.Size() >= 2) tr.surfaces.push_back({s[0].String(), float(s[1].Number())});
        if (!tr.id.empty() && !tr.sets.empty()) tracks.push_back(std::move(tr));
    }
    for (const Json& r : j["routes"].Items())
    {
        ContentRoute ro;
        ro.id = r["id"].String();
        ro.title = r["title"].String();
        ro.blurb = r["blurb"].String();
        ro.course = Resolve(dir, r["course"].String());
        if (!HasCourseAssets(ro.course)) continue;
        ro.map = XMFLOAT2(float(r["map"][0].Number()), float(r["map"][1].Number()));
        for (int k = 0; k < 3; ++k) ro.color[k] = float(r["color"][size_t(k)].Number(255.0)) / 255.0f;
        ro.legs = r["legs"].Int();
        ro.stages = r["stages"].Int();
        ro.lengthKm = float(r["length_km"].Number());
        routes.push_back(std::move(ro));
    }
    for (const Json& g : j["games"].Items())
    {
        ContentGame game;
        game.id = g["id"].String();
        game.title = g["title"].String();
        game.shortName = g["short"].String();
        game.year = g["year"].Int();
        for (const Json& t : g["tracks"].Items())
        {
            const int k = TrackIndex(t.String());
            if (k >= 0) game.tracks.push_back(size_t(k));
        }
        for (const Json& c : g["cars"].Items())
            for (size_t k = 0; k < cars.size(); ++k)
                if (cars[k].id == c.String()) game.cars.push_back(k);
        for (const Json& m : g["modes"].Items()) game.modes.push_back(m.String());
        games.push_back(std::move(game));
    }
    world = WorldMap();
    if (!j["world_map"].String().empty()) world.Load(Resolve(dir, j["world_map"].String()));
    return true;
}

const ContentGame* ContentIndex::Game(const std::string& id) const
{
    for (const ContentGame& g : games)
        if (g.id == id) return &g;
    return nullptr;
}

const ContentTrack* ContentIndex::Track(const std::string& id) const
{
    const int k = TrackIndex(id);
    return k >= 0 ? &tracks[size_t(k)] : nullptr;
}

int ContentIndex::TrackIndex(const std::string& id) const
{
    for (size_t k = 0; k < tracks.size(); ++k)
        if (tracks[k].id == id) return int(k);
    return -1;
}

const ContentCar* ContentIndex::Car(const std::string& id) const
{
    for (const ContentCar& c : cars)
        if (c.id == id) return &c;
    return nullptr;
}

const ContentRoute* ContentIndex::Route(const std::string& id) const
{
    for (const ContentRoute& r : routes)
        if (r.id == id) return &r;
    return nullptr;
}

std::string ContentIndex::Summary() const
{
    char buf[128];
    std::snprintf(buf, sizeof(buf), "%zu games, %zu tracks, %zu cars, %zu routes", games.size(), tracks.size(), cars.size(),
                  routes.size());
    return buf;
}

std::wstring ContentIndex::DrivingDataFor(const std::wstring& trackFile) const
{
    if (trackFile.empty()) return std::wstring();
    const std::wstring want = FullPath(trackFile);
    for (const ContentTrack& t : tracks)
        for (const ContentTrack::CarSet& s : t.sets)
            if (!s.drivingData.empty() && _wcsicmp(FullPath(s.file).c_str(), want.c_str()) == 0) return s.drivingData;
    return std::wstring();
}

std::wstring ContentIndex::PropsFor(const std::wstring& trackFile) const
{
    if (trackFile.empty()) return std::wstring();
    const std::wstring want = FullPath(trackFile);
    for (const ContentTrack& t : tracks)
        for (const ContentTrack::CarSet& s : t.sets)
            if (!s.props.empty() && _wcsicmp(FullPath(s.file).c_str(), want.c_str()) == 0) return s.props;
    return std::wstring();
}

std::wstring ContentIndex::HudFor(const std::wstring& trackFile) const
{
    if (trackFile.empty()) return std::wstring();
    const std::wstring want = FullPath(trackFile);
    for (const ContentTrack& t : tracks)
        for (const ContentTrack::CarSet& s : t.sets)
            if (!s.hud.empty() && _wcsicmp(FullPath(s.file).c_str(), want.c_str()) == 0) return s.hud;
    return std::wstring();
}

std::wstring ContentIndex::CamerasFor(const std::wstring& trackFile) const
{
    if (trackFile.empty()) return std::wstring();
    const std::wstring want = FullPath(trackFile);
    for (const ContentTrack& t : tracks)
        for (const ContentTrack::CarSet& s : t.sets)
            if (!s.cameras.empty() && _wcsicmp(FullPath(s.file).c_str(), want.c_str()) == 0) return s.cameras;
    return std::wstring();
}
