#include "Installation.h"
#include "ContentIndex.h"
#include "ClassicDriving.h"
#include "FrontEndPack.h"
#include "S1Attract.h"
#include "S1Select.h"
#include "S1Scenery.h"
#include "S1Props.h"
#include "Scene.h"
#include "Common.h"
#include "Json.h"
#include "Music.h"
#include "ToolchainSetup.h"
#ifdef TSE_S2_SETUP
#include "GenerationProcess.h"
#include "S2SetupWindow.h"
#include <atomic>
#include <future>
#endif

#include <bcrypt.h>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <optional>
#include <set>
#include <stdexcept>
#include <cmath>
#include <cstring>
#include <cctype>

#pragma comment(lib, "bcrypt.lib")

#ifdef TSE_S2_SETUP
// Only the installer may decode a verified candidate before it becomes current.
struct InstalledS2Reader
{
    static ContentIndex Read(const std::wstring& file, const Json& data)
    {
        ContentIndex result;
        std::string error;
        if (!result.ReadEntries(file, data, &error))
            throw std::runtime_error("S2 index failed verification. Repair with --install-s2. " + error);
        return result;
    }
};
#endif

namespace
{
namespace fs = std::filesystem;
constexpr double kMaxFileBytes = 8.0 * 1024 * 1024 * 1024;

void Require(bool condition, const std::string& message)
{
    if (!condition) throw std::runtime_error(message);
}

std::string Lower(std::string text)
{
    for (char& c : text) c = char(std::tolower(static_cast<unsigned char>(c)));
    return text;
}

void NoReparse(const fs::path& path)
{
    fs::path part;
    for (const auto& component : fs::absolute(path).lexically_normal())
    {
        part /= component;
        const DWORD attr = GetFileAttributesW(part.c_str());
        Require(attr == INVALID_FILE_ATTRIBUTES || !(attr & FILE_ATTRIBUTE_REPARSE_POINT),
                "Reparse points are not supported in installation paths");
    }
}

fs::path Root(const fs::path& path)
{
    Require(!path.empty(), "An explicit installation/source directory is required");
    const auto absolute = fs::absolute(path).lexically_normal();
    NoReparse(absolute);
    fs::path ancestor = absolute, suffix;
    while (!fs::exists(ancestor))
    {
        Require(ancestor.has_parent_path() && ancestor != ancestor.parent_path(), "Cannot resolve installation path");
        suffix = suffix.empty() ? ancestor.filename() : ancestor.filename() / suffix;
        ancestor = ancestor.parent_path();
    }
    HANDLE handle = CreateFileW(ancestor.c_str(), FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, nullptr);
    Require(handle != INVALID_HANDLE_VALUE, "Cannot resolve existing path ancestor");
    wchar_t buffer[32768];
    const DWORD count = GetFinalPathNameByHandleW(handle, buffer, DWORD(std::size(buffer)), FILE_NAME_NORMALIZED | VOLUME_NAME_DOS);
    CloseHandle(handle);
    Require(count > 0 && count < std::size(buffer), "Cannot normalise filesystem path");
    std::wstring final(buffer, count);
    if (final.rfind(L"\\\\?\\UNC\\", 0) == 0) final = L"\\\\" + final.substr(8);
    else if (final.rfind(L"\\\\?\\", 0) == 0) final = final.substr(4);
    const auto result = (suffix.empty() ? fs::path(final) : fs::path(final) / suffix).lexically_normal();
    NoReparse(result);
    return result;
}

std::string Relative(const Json& value)
{
    Require(value.IsString(), "Expected a relative file path");
    const auto s = value.String();
    Require(!s.empty() && s.size() <= 240 && s.front() != '/' && s.back() != '/', "Invalid relative path");
    size_t start = 0;
    while (start < s.size())
    {
        const size_t end = s.find('/', start);
        const auto part = s.substr(start, end == std::string::npos ? s.size() - start : end - start);
        Require(!part.empty() && part != "." && part != ".." && part.back() != '.' && part.back() != ' ',
                "Unsafe path component");
        for (unsigned char c : part)
            Require(c >= 32 && c < 127 && c != '\\' && c != ':' && c != '*' && c != '?' &&
                    c != '"' && c != '<' && c != '>' && c != '|', "Unsupported path character");
        const auto base = Lower(part.substr(0, part.find('.')));
        const bool numberedDevice = base.size() == 4 && (base.substr(0, 3) == "com" || base.substr(0, 3) == "lpt") &&
                                    base[3] >= '0' && base[3] <= '9';
        Require(base != "con" && base != "prn" && base != "aux" && base != "nul" &&
                base != "conin$" && base != "conout$" && !numberedDevice, "Reserved Windows path");
        if (end == std::string::npos) break;
        start = end + 1;
    }
    return s;
}

std::string ReleaseId(const Json& value)
{
    const auto id = Relative(value);
    Require(id.size() <= 64 && id.find('/') == std::string::npos && id.find("..") == std::string::npos &&
            std::isalnum(static_cast<unsigned char>(id.front())), "Invalid release ID");
    for (unsigned char c : id)
        Require(std::isalnum(c) || c == '.' || c == '-' || c == '_', "Invalid release ID");
    return id;
}

fs::path Child(const fs::path& root, const std::string& relative)
{
    const auto path = root / fs::u8path(Relative(Json(relative)));
    NoReparse(path);
    return path;
}

std::string Hash(const fs::path& path, const std::function<void()>& poll = {})
{
    NoReparse(path);
    Require(fs::is_regular_file(path), "Required file missing: " + path.u8string());
    struct Hasher
    {
        BCRYPT_ALG_HANDLE algorithm = nullptr;
        BCRYPT_HASH_HANDLE hash = nullptr;
        ~Hasher() { if (hash) BCryptDestroyHash(hash); if (algorithm) BCryptCloseAlgorithmProvider(algorithm, 0); }
    } h;
    Require(BCryptOpenAlgorithmProvider(&h.algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) >= 0 &&
            BCryptCreateHash(h.algorithm, &h.hash, nullptr, 0, nullptr, 0, 0) >= 0, "Cannot initialise SHA256");
    std::ifstream input(path, std::ios::binary);
    Require(bool(input), "Cannot read file for SHA256");
    unsigned char buffer[65536];
    while (input)
    {
        if (poll) poll();
        input.read(reinterpret_cast<char*>(buffer), sizeof(buffer));
        const auto count = input.gcount();
        if (count) Require(BCryptHashData(h.hash, buffer, ULONG(count), 0) >= 0, "SHA256 failed");
    }
    Require(!input.bad(), "File read failed");
    unsigned char bytes[32];
    Require(BCryptFinishHash(h.hash, bytes, sizeof(bytes), 0) >= 0, "SHA256 failed");
    const char* hex = "0123456789abcdef";
    std::string result;
    for (unsigned char b : bytes) { result += hex[b >> 4]; result += hex[b & 15]; }
    return result;
}

Json Read(const fs::path& path, const char* format)
{
    NoReparse(path);
    Require(fs::is_regular_file(path) && fs::file_size(path) <= 1024 * 1024, "Missing or oversized manifest: " + path.u8string());
    Json value;
    std::string error;
    Require(Json::ReadFile(path.wstring(), value, &error), "Invalid JSON: " + error);
    const auto schema = value["schema"].Number();
    Require(value.IsObject() && value["format"].String() == format &&
            (schema == 1 || (schema == 2 && value["format"].String() == "tse-local-content")),
            "Unsupported installation manifest");
    return value;
}

std::string Unique()
{
    static unsigned serial = 0;
    return std::to_string(GetCurrentProcessId()) + "-" + std::to_string(GetTickCount64()) + "-" + std::to_string(++serial);
}

void DiscardWrite(const fs::path& temporary, HANDLE original, const std::string& text, DWORD written)
{
    // Another writer may already have taken this name. Verify and dispose
    // through the same exclusive handle, without following a replacement link.
    HANDLE file = CreateFileW(temporary.c_str(), GENERIC_READ | DELETE, 0, nullptr, OPEN_EXISTING,
                              FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (file == INVALID_HANDLE_VALUE) return;
    FILE_ID_INFO expected{}, actual{};
    BY_HANDLE_FILE_INFORMATION info{};
    if (GetFileInformationByHandleEx(original, FileIdInfo, &expected, sizeof(expected)) &&
        GetFileInformationByHandleEx(file, FileIdInfo, &actual, sizeof(actual)) &&
        expected.VolumeSerialNumber == actual.VolumeSerialNumber &&
        !std::memcmp(&expected.FileId, &actual.FileId, sizeof(expected.FileId)) &&
        GetFileInformationByHandle(file, &info) && info.nNumberOfLinks == 1 && !info.nFileSizeHigh &&
        info.nFileSizeLow == written && written <= text.size() &&
        !(info.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)))
    {
        // Truncating and rewriting a file in place can preserve its ID.
        char buffer[4096];
        DWORD offset = 0;
        while (offset < written)
        {
            const DWORD count = std::min<DWORD>(sizeof(buffer), written - offset);
            DWORD got = 0;
            if (!ReadFile(file, buffer, count, &got, nullptr) || got != count ||
                std::memcmp(buffer, text.data() + offset, count)) break;
            offset += count;
        }
        if (offset == written)
        {
            FILE_DISPOSITION_INFO discard{TRUE};
            SetFileInformationByHandle(file, FileDispositionInfo, &discard, sizeof(discard));
        }
    }
    CloseHandle(file);
}

void AtomicWrite(const fs::path& path, const Json& value)
{
    NoReparse(path);
    const auto temporary = path.parent_path() / fs::u8path(".write-" + Unique());
    const auto text = value.Dump(2) + "\n";
    HANDLE file = CreateFileW(temporary.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    Require(file != INVALID_HANDLE_VALUE, "Cannot create transaction metadata");
    DWORD written = 0;
    const bool ok = WriteFile(file, text.data(), DWORD(text.size()), &written, nullptr) &&
                    written == text.size() && FlushFileBuffers(file);
    // Pin the file ID across the close and move without blocking replacement.
    HANDLE original = ReOpenFile(file, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, 0);
    CloseHandle(file);
    const bool published = ok && MoveFileExW(temporary.c_str(), path.c_str(),
                                            MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
    if (original != INVALID_HANDLE_VALUE)
    {
        if (!published) DiscardWrite(temporary, original, text, written);
        CloseHandle(original);
    }
    Require(ok, "Cannot persist transaction metadata; previous version retained");
    Require(published, "Cannot activate transaction metadata; previous version retained");
}

Json Document(const char* format)
{
    Json result = Json::MakeObject();
    result.Set("format", format);
    result.Set("schema", 1);
    return result;
}

struct Lock
{
    HANDLE handle = INVALID_HANDLE_VALUE;
    explicit Lock(const fs::path& root, DWORD disposition = OPEN_ALWAYS)
    {
        const auto path = Child(root, ".install.lock");
        handle = CreateFileW(path.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, disposition,
                             FILE_ATTRIBUTE_NORMAL | FILE_FLAG_DELETE_ON_CLOSE, nullptr);
        Require(handle != INVALID_HANDLE_VALUE, "Another installation operation is active, or the root is not writable");
    }
    ~Lock() { if (handle != INVALID_HANDLE_VALUE) CloseHandle(handle); }
    Lock(const Lock&) = delete;
    Lock& operator=(const Lock&) = delete;
};

struct File
{
    std::string path, hash, role, license;
    uint64_t size = 0;
};

std::vector<File> Files(const Json& list, bool package)
{
    Require(list.IsArray() && list.Size() > 0 && list.Size() <= 512, "Invalid file inventory");
    std::set<std::string> seen;
    std::vector<File> result;
    for (const auto& item : list.Items())
    {
        Require(item.IsObject(), "Invalid file record");
        File f;
        f.path = Relative(item["path"]);
        Require(seen.insert(Lower(f.path)).second, "Duplicate/case-aliased file path");
        f.hash = item["sha256"].String();
        Require(f.hash.size() == 64 && f.hash.find_first_not_of("0123456789abcdef") == std::string::npos, "Invalid SHA256");
        const double size = item["size"].Number(-1);
        Require(item["size"].IsNumber() && size > 0 && size <= kMaxFileBytes && std::floor(size) == size, "Invalid file size");
        f.size = uint64_t(size);
        if (package)
        {
            f.role = item["role"].String();
            f.license = item["license"].String();
            Require(f.role == "runtime" || f.role == "tool" || f.role == "independent", "Original/derived/unknown payloads are not distributable package roles");
            Require(!f.license.empty(), "Package files need explicit licence/provenance review metadata");
            static const std::set<std::string> gameFormats = {".scrm", ".dat", ".3dx", ".mlb", ".unr", ".mmp",
                ".spl", ".pkc", ".bck", ".raw", ".pcx"};
            Require(!gameFormats.count(Lower(fs::u8path(f.path).extension().u8string())),
                    "Original-game formats belong in local content, not distributable packages");
        }
        result.push_back(f);
    }
    return result;
}

struct SetupInstall
{
    const InstallProgress& progress;
    fs::path staging;
    const char* stage = nullptr;
    size_t done = 0, total = 0;

    void Start(const char* name, size_t count)
    {
        stage = name;
        done = 0;
        total = count;
        if (progress) progress(stage, done, total);
    }

    void Next()
    {
        if (progress) progress(stage, ++done, total);
    }
};

void Verify(const fs::path& root, const std::vector<File>& files, SetupInstall* setup = nullptr,
            const std::function<void()>& poll = {})
{
    for (const auto& file : files)
    {
        const auto path = Child(root, file.path);
        Require(fs::is_regular_file(path) && fs::file_size(path) == file.size && Hash(path, poll) == file.hash,
                "Missing, changed or incompatible file: " + file.path);
        if (setup) setup->Next();
    }
}

bool Contains(const std::vector<File>& files, const std::string& path)
{
    return std::any_of(files.begin(), files.end(), [&](const File& f) { return f.path == path; });
}

// The classic S1 driving data of the content (tools/s1_drive_data.py through the local generation):
// optional, so that content generated before it existed stays installable (its S1 races keep the
// arcade model); empty when absent.
std::string DrivingData(const Json& content)
{
    return content["driving_data"].IsNull() ? std::string() : Relative(content["driving_data"]);
}

// The original S1 front-end pack (tools/s1_frontend.py through the local generation, S1-072): optional
// (content generated before it existed stays installable); empty when absent. Its manifest must be
// frontend/S1_frontend.json of the content.
std::string FrontEnd(const Json& content)
{
    return content["frontend"].IsNull() ? std::string() : Relative(content["frontend"]);
}

// The original S1 camera posts of the track (tools/s1_cameras.py through the local generation, S1-072 increment
// 2): optional (content generated before them stays installable; its intro keeps the stand-in view); empty when
// absent. The file must be the track's <stem>_cameras.json.
std::string Cameras(const Json& content)
{
    return content["cameras"].IsNull() ? std::string() : Relative(content["cameras"]);
}

// Schema 1 can omit the HUD or supply the shared GAME_hud.bin. Each schema 2 track has its own radar walls.
std::string Hud(const Json& content)
{
    return content["hud"].IsNull() ? std::string() : Relative(content["hud"]);
}

constexpr const char* kTrackPaths[] = {"track", "hd_table", "hd_texture", "cockpit", "driving_data", "cameras", "hud"};
constexpr const char* kBootstrapPaths[] = {"track", "cockpit", "driving_data", "cameras"};

// Updates keep the existing root tse.exe. Its installed-version envelope stays at schema 1.
bool HasTrackSets(const Json& content)
{
    return content["schema"].Number() == 2 || content["content_schema"].Number() == 2;
}

// This list is the generation's decision about completed rebuilds. The
// presence of a rival mesh or an alternate paint alone says nothing about it.
std::vector<int> ReadyCars(const Json& manifest)
{
    if (!manifest.Has("ready_cars")) return {};
    const auto& list = manifest["ready_cars"];
    Require(list.IsArray() && list.Size() && list.Size() <= s1car::kSpecialModel, "Invalid ready car list");
    std::vector<int> models;
    for (const auto& entry : list.Items())
    {
        const double model = entry.Number(-1);
        Require(model >= 0 && model < s1car::kSpecialModel && std::floor(model) == model &&
                (models.empty() || model > models.back()), "Invalid ready car ordinal or order");
        models.push_back(int(model));
    }
    return models;
}

// Keep the receipt order everywhere, including the default circuit of a direct race.
std::vector<const Json*> TrackRows(const Json& content)
{
    if (!HasTrackSets(content)) return {&content};
    std::vector<const Json*> rows;
    for (const auto& row : content["tracks"].Items()) rows.push_back(&row);
    return rows;
}

void TrackContract(const Json& content, const std::vector<File>& files, bool perTrack)
{
    const auto track = Relative(content["track"]), cockpit = Relative(content["cockpit"]);
    Require(fs::u8path(track).extension() == ".scrm" && fs::u8path(cockpit).extension() == ".bin", "Unsupported track/cockpit types");
    Require(Contains(files, track) && Contains(files, cockpit), "Track/cockpit must be inventoried");
    const auto stem = fs::u8path(track).replace_extension().generic_u8string();
    const auto art = perTrack && stem.back() == 'I' ? stem.substr(0, stem.size() - 1) : stem;
    if (perTrack)
        Require(Relative(content["hd_table"]) == art + "_hd.bin" && Relative(content["hd_texture"]) == art + "_hd.png",
                "The HD table and texture must belong to " + track);
    Require(Contains(files, art + "_hd.bin") && Contains(files, art + "_hd.png"), "Matching HD pair is required");
    if (stem != art)
        Require(content.Has("motion") && !Contains(files, stem + "_hd.bin") && !Contains(files, stem + "_hd.png"),
                "A reversed layout requires its matching scenery and shared HD pair");
    Require(cockpit == stem + "_cockpit.bin", "The cockpit must use the matching track-sidecar name");
    for (const char* key : {"motion", "poses", "props"})
    {
        const auto expected = stem + "_" + key + ".bin";
        const bool present = perTrack && content.Has(key);
        Require(Contains(files, expected) == present, "Sidecar inventory must match track paths");
        if (present) Require(Relative(content[key]) == expected, "Wrong sidecar for " + track);
    }
    const auto drive = DrivingData(content);
    if (!drive.empty())
    {
        Require(drive == stem + "_drive.json", "The classic driving data must use the matching track-sidecar name");
        Require(Contains(files, drive), "The classic driving data must be inventoried");
    }
    const auto cameras = Cameras(content);
    if (!cameras.empty())
    {
        Require(cameras == stem + "_cameras.json", "The S1 camera posts must use the matching track-sidecar name");
        Require(Contains(files, cameras), "The S1 camera posts must be inventoried");
    }
    const auto hud = Hud(content);
    if (!hud.empty())
    {
        const auto prefix = fs::u8path(track).parent_path().generic_u8string();
        const auto dir = prefix.empty() ? std::string() : prefix + "/";
        const auto hudStem = perTrack ? stem + "_hud" : dir + "GAME_hud";
        Require(hud == hudStem + ".bin", "Expected HUD art " + hudStem + ".bin next to the track");
        Require(Contains(files, hud) && Contains(files, hudStem + ".png") && Contains(files, hudStem + ".json"),
                "The HUD art (table, atlas, manifest) must be inventoried");
    }
}

// Earlier bootstraps require fixed-size track rows and compare the entire installed
// index with their own reconstruction. They still verify every inventoried file.
// Restore the optional path only in memory when validating such a version.
Json WithLegacyProps(const Json& row, const Json& manifest, const std::vector<File>& files)
{
    if (!manifest["legacy_props"].Bool()) return row;
    Require(manifest["format"].String() == "tse-installed-version" && !row.Has("props"),
            "Unexpected legacy prop mapping");
    Json result = row;
    const auto path = fs::u8path(Relative(row["track"])).replace_extension().generic_u8string() + "_props.bin";
    if (Contains(files, path)) result.Set("props", path);
    return result;
}

void ContentContract(const Json& content, const std::vector<File>& files)
{
    const bool installed = content["format"].String() == "tse-installed-version";
    Require(!content.Has("content_schema") || (installed && content["content_schema"].Number() == 2),
            "Unsupported installed content schema");
    const bool perTrack = HasTrackSets(content);
    Require(!content.Has("motion") && !content.Has("poses") && !content.Has("props"), "Sidecars belong in the track list");
    if (perTrack)
    {
        const auto& tracks = content["tracks"];
        Require(tracks.IsArray() && tracks.Size() >= 1 && tracks.Size() <= 12, "Expected one to twelve installed tracks");
        if (installed)
        {
            for (const char* key : kBootstrapPaths)
                Require(Relative(content[key]) == Relative(tracks[0][key]), "Bootstrap paths must name the first track");
            Require(!content.Has("hd_table") && !content.Has("hd_texture") && !content.Has("hud"),
                    "HD and HUD paths belong in the installed track list");
        }
        else
            for (const char* key : kTrackPaths)
                Require(!content.Has(key), "Do not mix a single track and a track list");
        const std::string prefix = installed ? "content/" : "";
        std::set<std::string> seen;
        for (const auto& row : tracks.Items())
        {
            // Earlier sets have no scenery files. New sets supply both for every track.
            const bool scenery = tracks[0].Has("motion");
            Require(row.IsObject() && row.Has("motion") == scenery && row.Has("poses") == scenery &&
                    row.Size() == std::size(kTrackPaths) + (scenery ? 2 : 0) + (row.Has("props") ? 1 : 0), "Invalid track entry");
            for (const char* key : kTrackPaths)
                Require(row[key].IsString(), std::string("Missing track path: ") + key);
            const auto track = Relative(row["track"]);
            const auto stem = fs::u8path(track).stem().u8string();
            const bool reverse = stem.size() == 5 && stem[4] == 'I';
            Require((stem.size() == 4 || reverse) && stem.substr(0, 3) == "MAP" && stem[3] >= '1' && stem[3] <= '6' &&
                    track == prefix + stem + ".scrm", "Expected an original MAPn or MAPnI layout");
            Require(seen.insert(stem).second, "Duplicate track: " + track);
        }
        for (const auto& stem : seen)
            Require(seen.count(stem.substr(0, 4)) != 0, "Missing forward track for " + stem);
    }
    else Require(!content.Has("tracks"), "Track lists require content schema 2");
    const auto rows = TrackRows(content);
    for (const auto* row : rows) TrackContract(WithLegacyProps(*row, content, files), files, perTrack);
    const auto front = FrontEnd(content);
    if (!front.empty())
    {
        const auto prefix = fs::u8path(Relative((*rows.front())["track"])).parent_path().generic_u8string();
        Require(front == (prefix.empty() ? std::string() : prefix + "/") + "frontend/" + FrontEndPack::kManifest,
                "The original front-end pack must be frontend/S1_frontend.json of the content");
        Require(Contains(files, front), "The original front-end pack manifest must be inventoried");
    }
}

// Reads the front-end pack with the engine's own reader (format, version, every file, image and object
// header, every rectangle and count) and requires every file it names to be inventoried with the same
// size and SHA256 (the inventory itself is verified against the files). Returns its summary.
std::string FrontEndContent(const fs::path& root, const Json& content, const std::vector<File>& files)
{
    const auto front = FrontEnd(content);
    if (front.empty()) return std::string();
    const auto path = Child(root, front);
    Require(fs::is_regular_file(path), "Missing original front-end pack manifest");
    FrontEndPack pack;
    std::string error;
    Require(pack.Load(path.wstring(), &error), "Unsupported original front-end pack: " + error);
    const auto prefix = fs::u8path(front).parent_path().generic_u8string() + "/";
    for (const auto& f : pack.Files())
    {
        const auto it = std::find_if(files.begin(), files.end(), [&](const File& x) { return x.path == prefix + f.path; });
        Require(it != files.end() && it->hash == f.sha256 && it->size == f.size,
                "The front-end pack names a file the content inventory does not hold: " + f.path);
    }
    return pack.Summary();
}

void Header(const fs::path& path, const char* magic, std::initializer_list<uint32_t> versions)
{
    std::ifstream input(path, std::ios::binary);
    char tag[4] = {}; uint32_t version = 0;
    input.read(tag, 4); input.read(reinterpret_cast<char*>(&version), 4);
    Require(bool(input) && std::equal(tag, tag + 4, magic) &&
            std::find(versions.begin(), versions.end(), version) != versions.end(), "Unsupported asset header: " + path.u8string());
}

struct TrackInfo
{
    uint32_t lines = 0, atlasWidth = 0, atlasHeight = 0, trackIndices = 0;
    double length = 0;
    std::set<int> bodies;
};

// Installed S2 lookup needs only the fixed header and part table. Model
// indices in these sets are the positions in the generated car list.
TrackInfo ReadTrackInfo(const fs::path& path, const std::vector<std::string>& expectedBodies = {})
{
    std::ifstream input(path, std::ios::binary);
    uint32_t header[15] = {};
    input.read(reinterpret_cast<char*>(header), sizeof(header));
    Require(bool(input) && std::memcmp(header, "SCRM", 4) == 0 && (header[1] == 4 || header[1] == 5),
            "Invalid track metadata header");
    Require(header[2] && header[3] && header[4] && header[5] && header[6] && header[5] <= 16384 && header[6] <= 16384 &&
            header[7] > 0 && header[7] <= 64, "Track needs geometry and supported racing lines");
    const uint64_t bytes = fs::file_size(path);
    uint64_t offset = 60ull + uint64_t(header[4])*64 + uint64_t(header[2])*48 + uint64_t(header[3])*4 +
                      uint64_t(header[5])*header[6]*4;
    Require(offset <= bytes && bytes-offset >= 4, "Track buffers exceed the file");
    TrackInfo info;
    info.lines = header[7];
    info.atlasWidth = header[5];
    info.atlasHeight = header[6];
    const bool checkOwners = !expectedBodies.empty();
    Require(header[4] <= (checkOwners ? 4096u : 100000u), "Too many track parts");
    for (uint32_t part = 0; part < header[4]; ++part)
    {
        uint32_t record[16] = {};
        input.read(reinterpret_cast<char*>(record), sizeof(record));
        Require(input && uint64_t(record[8]) + record[9] <= header[3], "Invalid track part range");
        if (!record[10]) info.trackIndices = record[9];
        if (checkOwners && record[10] == 1)
        {
            const auto owner = record[11];
            Require(owner < expectedBodies.size() && info.bodies.insert(int(owner)).second &&
                    record[9] && record[9] % 3 == 0, "Invalid or duplicate S2 model owner");
            const auto& body = expectedBodies[owner];
            Require(body.size() < 32 && !std::memcmp(record, body.c_str(), body.size() + 1),
                    "S2 car order differs from installed model owners");
        }
        else if (record[10] == 1 && record[11] < s1car::kSpecialModel && record[9] && record[9] % 3 == 0)
        {
            const auto name = S1CarPart(int(record[11]));
            if (!std::memcmp(record, name.c_str(), name.size() + 1)) info.bodies.insert(int(record[11]));
        }
    }
    if (checkOwners)
    {
        Require(header[1] == 5 && info.trackIndices && info.bodies.size() == expectedBodies.size(),
                "Incomplete S2 scene or model set");
        return info;
    }
    input.seekg(std::streamoff(offset));
    for (uint32_t line = 0; line < info.lines; ++line)
    {
        uint32_t count = 0;
        input.read(reinterpret_cast<char*>(&count), 4); offset += 4;
        const uint64_t stride = header[1] == 5 ? 16 : 12;
        Require(bool(input) && count >= 4 && count <= 1000000 && offset <= bytes && uint64_t(count)*stride <= bytes-offset,
                "Invalid racing-line extent");
        double first[3] = {}, previous[3] = {};
        for (uint32_t point = 0; point < count; ++point)
        {
            float value[4] = {};
            input.read(reinterpret_cast<char*>(value), std::streamsize(stride));
            Require(bool(input) && std::all_of(value, value+4, [](float x) { return std::isfinite(x); }),
                    "Non-finite or truncated racing line");
            if (line == 0)
            {
                if (point == 0) std::copy(value, value+3, first);
                else
                {
                    double distance = 0;
                    for (int axis = 0; axis < 3; ++axis) distance += std::pow(double(value[axis])-previous[axis], 2);
                    info.length += std::sqrt(distance);
                }
                std::copy(value, value+3, previous);
            }
        }
        if (line == 0)
        {
            double distance = 0;
            for (int axis = 0; axis < 3; ++axis) distance += std::pow(first[axis]-previous[axis], 2);
            info.length += std::sqrt(distance);
        }
        offset += uint64_t(count)*stride;
    }
    Require(std::isfinite(info.length) && info.length > 0 && info.length < 1000000, "Invalid track length");
    return info;
}

// Check the SCKP v2 tables and index ranges without loading a second copy of the scene into memory.
std::set<int> CheckCockpit(const fs::path& path)
{
    std::ifstream input(path, std::ios::binary);
    uint32_t header[7] = {};
    input.read(reinterpret_cast<char*>(header), sizeof(header));
    const uint32_t models = header[2], parts = header[3], vertices = header[4], indices = header[5], rows = header[6];
    Require(input && std::memcmp(header, "SCKP", 4) == 0 && header[1] == 2 &&
            models && models <= 64 && parts && parts <= 4096 && vertices && indices && indices % 3 == 0 && rows <= 16384,
            "Invalid cockpit header");
    const uint64_t partOffset = sizeof(header) + 256ull * models;
    const uint64_t indexOffset = partOffset + 96ull * parts + uint64_t(vertices) * sizeof(Vertex);
    Require(indexOffset + 4ull * indices + 1024ull * rows == fs::file_size(path), "Invalid cockpit buffers");
    // The model table includes padding for skipped ordinals. Only a part
    // with an actual mesh makes the engine mark that cockpit usable.
    std::set<int> cockpits;
    input.seekg(std::streamoff(partOffset));
    for (uint32_t i = 0; i < parts; ++i)
    {
        uint32_t part[24] = {};
        input.read(reinterpret_cast<char*>(part), sizeof(part));
        Require(input && part[8] < models && uint64_t(part[10]) + part[11] <= indices, "Invalid cockpit part");
        if (part[11] && part[11] % 3 == 0) cockpits.insert(int(part[8]));
    }
    input.seekg(std::streamoff(indexOffset));
    uint32_t block[4096];
    for (uint32_t left = indices; left;)
    {
        const auto n = std::min(left, uint32_t(std::size(block)));
        input.read(reinterpret_cast<char*>(block), std::streamsize(n * sizeof(uint32_t)));
        Require(input && std::all_of(block, block + n, [&](uint32_t i) { return i < vertices; }), "Invalid cockpit index");
        left -= n;
    }
    return cockpits;
}

// As in ScreamerScene::LoadHdPack, SCHD v2 adds one info word to each material.
void CheckHdPair(const fs::path& table, const fs::path& texture)
{
    std::ifstream input(table, std::ios::binary);
    uint32_t header[6] = {};
    input.read(reinterpret_cast<char*>(header), sizeof(header));
    const uint32_t version = header[1], scale = header[2], count = header[5];
    const uint32_t stride = version == 2 ? 28 : 24;
    Require(input && std::memcmp(header, "SCHD", 4) == 0 && (version == 1 || version == 2) &&
            scale && count && count <= kHdMaterialMask && fs::file_size(table) == sizeof(header) + count * stride,
            "Invalid HD material table");
    UINT width = 0, height = 0;
    Require(ReadPngSize(texture.wstring(), width, height) && width == header[3] && height == header[4],
            "The HD texture differs from its table");
    for (uint32_t i = 0; i < count; ++i)
    {
        uint32_t material[7] = {};
        input.read(reinterpret_cast<char*>(material), stride);
        const uint32_t size = material[1], w = material[4], h = material[5];
        Require(input && w == uint64_t((size & 0xFFFF) + 1) * scale && h == uint64_t((size >> 16) + 1) * scale &&
                uint64_t(material[2]) + w <= width && uint64_t(material[3]) + h <= height,
                "Invalid HD material rectangle");
    }
}

// The camera posts are read with the engine's own reader (format, version, every post and its close-in code) and
// must belong to the content's track. Returns their summary (empty without them).
std::string CameraPostsContent(const fs::path& root, const Json& content)
{
    const auto cameras = Cameras(content);
    if (cameras.empty()) return std::string();
    const auto path = Child(root, cameras);
    Require(fs::is_regular_file(path) && fs::file_size(path) <= 4ull * 1024 * 1024, "Missing or oversized S1 camera posts");
    S1CameraPosts posts;
    std::string error;
    Require(LoadS1CameraPosts(path.wstring(), posts, error), "Unsupported S1 camera posts: " + error);
    std::string expected = fs::u8path(Relative(content["track"])).stem().u8string();
    for (char& c : expected) c = char(std::toupper(static_cast<unsigned char>(c)));
    Require(posts.track == expected, "The S1 camera posts are for track " + posts.track + ", the content's track is " + expected);
    return posts.Summary();
}

// The per-track HUD manifest binds the table and atlas to each other as well as to the content inventory.
void CheckHudManifest(const fs::path& root, const std::string& hud, const std::vector<File>& files,
                      const std::string& track, UINT width, UINT height, uint32_t count, uint32_t segments)
{
    const auto table = fs::u8path(hud).filename().u8string();
    const auto atlas = fs::u8path(table).replace_extension(".png").u8string();
    const auto path = Child(root, fs::u8path(hud).replace_extension(".json").generic_u8string());
    Json manifest;
    Require(fs::file_size(path) <= 1024 * 1024 && Json::ReadFile(path.wstring(), manifest) &&
            manifest["format"].String() == "tse-s1-hud" && manifest["version"].Number() == 1 &&
            manifest["track"].String() == track && manifest["table"].String() == table &&
            manifest["atlas"]["file"].String() == atlas && manifest["atlas"]["width"].Number() == width &&
            manifest["atlas"]["height"].Number() == height && manifest["scale"].Number() == 4 &&
            manifest["elements"].Number() == count, "The HUD manifest differs from its table for " + track);
    const auto& walls = manifest["radar_walls"];
    Require(walls.IsArray() && walls.Size() == 1 && walls[0]["track"].String() == track &&
            walls[0]["segments"].Number() == segments, "The HUD manifest has different radar walls for " + track);
    const auto members = Files(manifest["files"], false);
    Require(members.size() == 2 && Contains(members, table) && Contains(members, atlas),
            "The HUD manifest must list its table and atlas");
    const auto prefix = hud.substr(0, hud.size() - table.size());
    for (const auto& member : members)
        Require(std::any_of(files.begin(), files.end(), [&](const File& f) {
            return f.path == prefix + member.path && f.size == member.size && f.hash == member.hash;
        }), "The HUD manifest differs from the content inventory for " + member.path);
}

// The HUD art is read as the engine reads it (src/Overlay.cpp HudArt: 'SHUD' version 2, its element table, the radar
// walls), without decoding pixels: every rectangle inside the atlas, the atlas PNG of the table's size, the labels, the
// rev counter and the radar sprites present, the start lights absent (the front-end pack's), the radar walls of the
// content's track. Returns its summary (empty without it).
std::string HudContent(const fs::path& root, const Json& content, const std::vector<File>* perTrackFiles)
{
    const auto hud = Hud(content);
    if (hud.empty()) return std::string();
    const auto path = Child(root, hud);
    Require(fs::is_regular_file(path) && fs::file_size(path) <= 16ull * 1024 * 1024, "Missing or oversized HUD art table");
    std::ifstream input(path, std::ios::binary);
    std::vector<char> data((std::istreambuf_iterator<char>(input)), std::istreambuf_iterator<char>());
    auto u32 = [&](size_t o) {
        Require(o + 4 <= data.size(), "Truncated HUD art table");
        uint32_t v = 0;
        std::memcpy(&v, &data[o], 4);
        return v;
    };
    Require(data.size() >= 24 && std::memcmp(data.data(), "SHUD", 4) == 0 && u32(4) == 2 && u32(8) == 4,
            "Unsupported HUD art table");
    const uint32_t width = u32(12), height = u32(16), count = u32(20);
    Require(count > 0 && count <= 4096 && data.size() >= 24 + size_t(count) * 56 + 4, "Invalid HUD art element table");
    std::set<std::string> names;
    for (uint32_t i = 0; i < count; ++i)
    {
        const size_t o = 24 + size_t(i) * 56;
        names.insert(std::string(&data[o], strnlen(&data[o], 24)));
        int32_t r[4], ow = 0;
        std::memcpy(r, &data[o + 40], sizeof(r));
        std::memcpy(&ow, &data[o + 32], sizeof(ow));
        // A blank glyph (its advance only) has an empty rectangle; every other one lies inside the atlas.
        Require(r[0] >= 0 && r[1] >= 0 && r[2] >= 0 && r[3] > 0 && (r[2] == 0) == (ow == 0) &&
                    uint64_t(r[0]) + r[2] <= width && uint64_t(r[1]) + r[3] <= height,
                "HUD art rectangle outside its atlas");
    }
    for (const char* name : {"lbl_lap", "lbl_position", "lbl_total", "lbl_laptime", "lbl_bestlap", "tacho", "white", "aa_line",
                             "spr_4", "spr_5"})
        Require(names.count(name) == 1, std::string("HUD art without ") + name);
    for (const char* name : {"spr_0", "spr_1", "spr_2", "spr_3"})
        Require(names.count(name) == 0, "The start lights belong to the front-end pack, not to the HUD art");
    size_t o = 24 + size_t(count) * 56;
    Require(u32(o) == 1, "The HUD art must hold the radar walls of its track");
    Require(o + 16 <= data.size(), "Truncated HUD radar walls");
    const std::string walls(&data[o + 4], strnlen(&data[o + 4], 8));
    const uint32_t segments = u32(o + 12);
    Require(segments > 0 && data.size() == o + 16 + size_t(segments) * 16, "Malformed HUD radar walls");
    std::string expected = fs::u8path(Relative(content["track"])).stem().u8string();
    for (char& c : expected) c = char(std::toupper(static_cast<unsigned char>(c)));
    Require(walls == expected, "The HUD radar walls are for track " + walls + ", the content's track is " + expected);
    UINT w = 0, h = 0;
    const auto atlas = Child(root, fs::u8path(hud).replace_extension(".png").generic_u8string());
    Require(ReadPngSize(atlas.wstring(), w, h) && w == width && h == height, "The HUD atlas differs from its table");
    if (perTrackFiles) CheckHudManifest(root, hud, *perTrackFiles, expected, width, height, count, segments);
    return std::to_string(count) + " elements, " + std::to_string(width) + "x" + std::to_string(height) + ", " +
           std::to_string(segments) + " radar walls for " + walls;
}

void TrackHeaders(const fs::path& root, const Json& content, const std::vector<File>* perTrackFiles, Json* report,
                  const std::vector<int>& ready)
{
    const auto track = Relative(content["track"]), cockpit = Relative(content["cockpit"]);
    const auto info = ReadTrackInfo(Child(root, track));
    if (content.Has("props"))
    {
        S1Props props;
        std::string error;
        const auto name = fs::u8path(track).stem().u8string();
        if (!LoadS1Props(Child(root, Relative(content["props"])).wstring(), name,
                         info.atlasWidth, info.atlasHeight, props, error))
            throw std::runtime_error(error);
        if (report)
        {
            report->Set("prop_models", int(props.models.size()));
            report->Set("slalom_gates", int(props.gates.size()));
        }
    }
    if (content.Has("motion"))
    {
        S1Scenery scenery;
        std::vector<S1PoseBlock> poses;
        std::string error;
        const auto name = fs::u8path(track).stem().u8string();
        if (!LoadS1Scenery(Child(root, Relative(content["motion"])).wstring(), name,
                           info.atlasWidth, info.atlasHeight, scenery, error) ||
            !LoadS1Poses(Child(root, Relative(content["poses"])).wstring(), name, info.trackIndices, poses, error))
            throw std::runtime_error(error);
        if (report)
        {
            report->Set("moving_objects", int(scenery.objects.size()));
            report->Set("pose_blocks", int(poses.size()));
        }
    }
    if (perTrackFiles)
    {
        const auto cockpits = CheckCockpit(Child(root, cockpit));
        for (int model : ready)
        {
            Require(info.bodies.count(model), track + " lacks the body for " + S1CarPart(model));
            Require(cockpits.count(model), track + " lacks the cockpit for " + S1CarPart(model));
        }
        CheckHdPair(Child(root, Relative(content["hd_table"])), Child(root, Relative(content["hd_texture"])));
    }
    else
    {
        const auto stem = fs::u8path(track).replace_extension().generic_u8string();
        Header(Child(root, cockpit), "SCKP", {2});
        Header(Child(root, stem + "_hd.bin"), "SCHD", {1, 2});
        unsigned char png[8] = {};
        std::ifstream image(Child(root, stem + "_hd.png"), std::ios::binary);
        image.read(reinterpret_cast<char*>(png), sizeof(png));
        const unsigned char expected[] = {137, 80, 78, 71, 13, 10, 26, 10};
        Require(bool(image) && std::equal(std::begin(png), std::end(png), std::begin(expected)), "Invalid HD image signature");
    }
    // The driving data is read with the engine's own reader (format, supported version, complete
    // records) and must belong to the content's track.
    const auto drive = DrivingData(content);
    if (!drive.empty())
    {
        const auto path = Child(root, drive);
        Require(fs::is_regular_file(path) && fs::file_size(path) <= 64ull * 1024 * 1024, "Missing or oversized classic driving data");
        ClassicDriveData data;
        std::string error;
        Require(LoadClassicDriveData(path.wstring(), data, error), "Unsupported classic driving data: " + error);
        std::string expected = fs::u8path(track).stem().u8string();
        for (char& c : expected) c = char(std::toupper(static_cast<unsigned char>(c)));
        Require(data.track == expected, "The classic driving data is for track " + data.track + ", the content's track is " + expected);
        for (int model : ready)
            Require(data.Find(model, true) != nullptr, track + " lacks automatic driving data for " + S1CarPart(model));
    }
    const auto cameras = CameraPostsContent(root, content);
    const auto hud = HudContent(root, content, perTrackFiles);
    if (!report) return;
    if (perTrackFiles)
    {
        report->Set("track", track);
        report->Set("driving_data", drive);
    }
    if (!cameras.empty())
    {
        Json cams = Json::MakeObject();
        cams.Set("file", Cameras(content));
        cams.Set("summary", cameras);
        report->Set("cameras", cams);
    }
    if (!hud.empty())
    {
        Json art = Json::MakeObject();
        art.Set("file", Hud(content));
        art.Set("summary", hud);
        report->Set("hud", art);
    }
}

// The optional report is for --install-check only. Never persist it in current.json.
void ContentHeaders(const fs::path& root, const Json& content, const std::vector<File>& files, Json* report = nullptr)
{
    const auto ready = ReadyCars(content);
    if (!ready.empty())
    {
        Require(HasTrackSets(content), "Ready cars require a track list");
        const auto evidence = content["format"].String() == "tse-installed-version" ? "content/generation.json" : "generation.json";
        if (Contains(files, evidence))
            Require(ReadyCars(Read(Child(root, evidence), "tse-generation-evidence")) == ready,
                    "Ready cars differ from the generation evidence");
        if (report) report->Set("ready_cars", content["ready_cars"]);
    }
    const auto frontend = FrontEndContent(root, content, files);
    if (report && !frontend.empty())
    {
        Json front = Json::MakeObject();
        front.Set("manifest", FrontEnd(content));
        front.Set("summary", frontend);
        report->Set("frontend", front);
    }
    if (!HasTrackSets(content))
    {
        TrackHeaders(root, content, nullptr, report, ready);
        return;
    }
    Json tracks = Json::MakeArray();
    for (const auto& row : content["tracks"].Items())
    {
        Json details = Json::MakeObject();
        TrackHeaders(root, WithLegacyProps(row, content, files), &files, report ? &details : nullptr, ready);
        if (report) tracks.Push(details);
    }
    if (report) report->Set("tracks", tracks);
}

fs::path Executable()
{
    wchar_t exe[32768];
    DWORD length = GetModuleFileNameW(nullptr, exe, DWORD(std::size(exe)));
    Require(length > 0 && length < std::size(exe), "Cannot locate native bootstrap");
    return fs::path(exe);
}

void CopyBootstrap(const fs::path& root, const fs::path& exe, const std::string& expected)
{
    const auto copy = Child(root, ".bootstrap-" + Unique());
    fs::copy_file(exe, copy, fs::copy_options::none);
    try
    {
        Require(Hash(copy) == expected, "Bootstrap copy failed validation");
        const auto bootstrap = Child(root, "tse.exe");
        Require(MoveFileExW(copy.c_str(), bootstrap.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0,
                "Cannot replace the launcher. Close the game and retry with the same build.");
    }
    catch (...)
    {
        std::error_code ec;
        fs::remove(copy, ec);
        throw;
    }
}

// Old launchers compare the installed index with one containing only model zero.
// The writer lock covers both replacements. A retry trusts the new executable
// only if it also matches this build, never just a digest from a pending file.
void UpdateBootstrap(const fs::path& root, const fs::path& exe, const std::string& ownHash, const Json& content)
{
    const auto marker = Child(root, "installation.json");
    auto metadata = Read(marker, "tse-install-root");
    const auto recorded = metadata["bootstrap_sha256"].String();
    const auto installed = Hash(Child(root, "tse.exe"));
    const auto pending = Child(root, ".bootstrap-pending.json");
    if (fs::exists(pending))
    {
        const auto transaction = Read(pending, "tse-bootstrap-pending");
        const auto previous = transaction["previous_sha256"].String();
        Require(previous.size() == 64 && previous.find_first_not_of("0123456789abcdef") == std::string::npos &&
                previous != ownHash && transaction["bootstrap_sha256"].String() == ownHash &&
                ((recorded == previous && (installed == previous || installed == ownHash)) ||
                 (recorded == ownHash && installed == ownHash)),
                "Invalid launcher update. Retry with the original update build.");
    }
    else
    {
        Require(installed == recorded, "Installation bootstrap is missing or changed");
        const auto ready = ReadyCars(content);
        if (installed == ownHash || ready.empty() || ready.back() == 0) return;
        auto transaction = Document("tse-bootstrap-pending");
        transaction.Set("previous_sha256", recorded);
        transaction.Set("bootstrap_sha256", ownHash);
        AtomicWrite(pending, transaction);
    }
    if (installed != ownHash) CopyBootstrap(root, exe, ownHash);
    if (recorded != ownHash)
    {
        metadata.Set("bootstrap_sha256", ownHash);
        AtomicWrite(marker, metadata);
    }
    fs::remove(pending);
}

void Init(const fs::path& root, const fs::path& exe, const Json& content, const std::string& setupHash = {})
{
    const auto marker = Child(root, "installation.json");
    const auto bootstrap = Child(root, "tse.exe");
    const auto ownHash = Hash(exe);
    Require(setupHash.empty() || setupHash == ownHash, "Setup engine changed during installation");
    if (fs::exists(marker))
    {
        UpdateBootstrap(root, exe, ownHash, content);
        return;
    }
    const auto pending = Child(root, ".installation-pending.json");
    const bool recovering = fs::exists(pending);
    Json transaction = recovering ? Read(pending, "tse-initialisation-pending") : Document("tse-initialisation-pending");
    for (const auto& item : fs::directory_iterator(root))
    {
        const auto name = item.path().filename().u8string();
        const bool internal = name == ".installation-pending.json" || name == "tse.exe" ||
                              name.rfind(".write-", 0) == 0 || name.rfind(".bootstrap-", 0) == 0;
        Require(name == ".install.lock" || (recovering && internal && fs::is_regular_file(item.path())),
                "Refusing to initialise a non-empty unrelated directory");
        NoReparse(item.path());
    }
    if (!recovering)
    {
        transaction.Set("bootstrap_sha256", ownHash);
        AtomicWrite(pending, transaction);
    }
    const auto expected = transaction["bootstrap_sha256"].String();
    Require(expected.size() == 64 && expected.find_first_not_of("0123456789abcdef") == std::string::npos,
            "Invalid pending bootstrap identity");
    if (!fs::is_regular_file(bootstrap) || Hash(bootstrap) != expected)
    {
        Require(ownHash == expected, "Resume initialisation with the original bootstrap build");
        CopyBootstrap(root, exe, expected);
    }
    auto metadata = Document("tse-install-root");
    metadata.Set("bootstrap_sha256", expected);
    metadata.Set("indexed_props", ownHash == expected);
    AtomicWrite(marker, metadata);
    fs::remove(pending);
    if (ownHash != expected) UpdateBootstrap(root, exe, ownHash, content);
}

Json Ref(const fs::path& root, const std::string& id)
{
    const auto receipt = Read(Child(root, "staged/" + ReleaseId(Json(id)) + ".json"), "tse-staged-version");
    Require(receipt["version"]["id"].String() == id, "Staged version receipt mismatch");
    return receipt["version"];
}

Json MakeIndex(const fs::path& content, const Json& manifest, bool legacyProps = false);

Json ValidateVersionAt(const fs::path& dir, const Json& ref, SetupInstall* setup = nullptr, Json* report = nullptr)
{
    Require(ref.IsObject(), "No version is active");
    const auto id = ReleaseId(ref["id"]);
    const auto path = Child(dir, "version.json");
    Require(Hash(path) == ref["sha256"].String(), "Installed version manifest changed");
    const auto version = Read(path, "tse-installed-version");
    Require(version["release"].String() == id && version["profile_schema"].IsNumber() &&
            version["profile_schema"].Number() == 1, "Incompatible installed/profile schema");
    const auto files = Files(version["files"], false);
    Require(version["engine"].String() == "runtime/bin/tse.exe" && Contains(files, "runtime/bin/tse.exe"), "Installed engine is not inventoried");
    ContentContract(version, files);
    const auto index = Relative(version["content_index"]);
    Require(Contains(files, index), "Installed content index is not inventoried");
    Verify(dir, files, setup);
    ContentHeaders(dir, version, files, report);
    if (HasTrackSets(version))
    {
        Json installed;
        const auto indexPath = Child(dir, index);
        Require(index == "content/_tse_index.json" && fs::file_size(indexPath) <= 1024 * 1024 &&
                Json::ReadFile(indexPath.wstring(), installed) &&
                installed.Dump(2) == MakeIndex(Child(dir, "content"), version).Dump(2),
                "The installed index differs from the track list");
    }
    return version;
}

Json ValidateVersion(const fs::path& root, const Json& ref, Json* report = nullptr)
{
    Require(ref.IsObject(), "No version is active");
    return ValidateVersionAt(Child(root, "versions/" + ReleaseId(ref["id"])), ref, nullptr, report);
}

void CopyFiles(const fs::path& source, const fs::path& destination, const std::vector<File>& files,
               const std::string& prefix, Json& inventory, SetupInstall* setup)
{
    for (const auto& f : files)
    {
        const auto target = Child(destination, prefix + f.path);
        fs::create_directories(target.parent_path());
        fs::copy_file(Child(source, f.path), target, fs::copy_options::none);
        Require(fs::file_size(target) == f.size && Hash(target) == f.hash, "Copied file did not verify");
        Json row = Json::MakeObject();
        row.Set("path", prefix + f.path);
        row.Set("sha256", f.hash);
        row.Set("size", double(f.size));
        if (!f.role.empty()) { row.Set("role", f.role); row.Set("license", f.license); }
        inventory.Push(row);
        if (setup) setup->Next();
    }
}

// CARDAT pairs the automatic and manual entry. Keep the neutral fallback for
// missing names and non-ASCII text in the original code page.
std::string InstalledCarTitle(const std::vector<S1CarStats>& cars, int model)
{
    const std::string neutral = "CAR " + std::to_string(model + 1);
    const size_t entry = 2 * size_t(model);
    if (entry >= cars.size() || cars[entry].name.empty()) return neutral;
    const std::string& name = cars[entry].name;
    const bool printable = std::all_of(name.begin(), name.end(), [](char c) { return c >= 0x20 && c < 0x7F; });
    return printable ? name : neutral;
}

// The installed index lives inside content/. Its paths are relative to that directory, unlike version.json.
// Each circuit gets its own set, sharing the ready models and original front-end pack.
Json MakeIndex(const fs::path& content, const Json& manifest, bool legacyProps)
{
    const bool installed = manifest["format"].String() == "tse-installed-version";
    const bool perTrack = HasTrackSets(manifest);
    auto relative = [&](const std::string& path) {
        return installed && !path.empty() ? path.substr(sizeof("content/") - 1) : path;
    };
    const auto frontEnd = relative(FrontEnd(manifest));
    Json index = Json::MakeObject();
    index.Set("format", "openscreamer-content-index");
    index.Set("version", 1);
    Json cars = Json::MakeArray(), carIds = Json::MakeArray();
    std::vector<S1CarStats> titles;
    if (!frontEnd.empty())
    {
        FrontEndPack pack;
        std::string error;
        Require(pack.Load(Child(content, frontEnd).wstring(), &error), "Unsupported original front-end pack: " + error);
        titles = S1CarStatsFrom(pack.TextLines("CARDAT.TXT"));
    }
    auto ready = ReadyCars(manifest);
    if (ready.empty()) ready.push_back(0); // Keep the exact index of older installations.
    for (int model : ready)
    {
        const auto part = S1CarPart(model);
        Json car = Json::MakeObject();
        car.Set("id", "s1_" + part); car.Set("game", "s1"); car.Set("title", InstalledCarTitle(titles, model));
        car.Set("part", part);
        cars.Push(car); carIds.Push("s1_" + part);
    }
    Json tracks = Json::MakeArray(), trackIds = Json::MakeArray();
    for (const auto* row : TrackRows(manifest))
    {
        const auto track = relative(Relative((*row)["track"]));
        const auto info = ReadTrackInfo(Child(content, track));
        const auto base = fs::u8path(track).stem().u8string();
        const auto id = perTrack ? "s1_" + Lower(base) : "s1_installed";
        Json sets = Json::MakeArray(), set = Json::MakeObject();
        set.Set("file", track); set.Set("cars", carIds); set.Set("hd", true);
        if (ready.back() != int(ready.size()) - 1) set.Set("s1_models", manifest["ready_cars"]);
        if (!DrivingData(*row).empty()) set.Set("driving_data", relative(DrivingData(*row)));
        if (!Cameras(*row).empty()) set.Set("cameras", relative(Cameras(*row)));
        if (!Hud(*row).empty()) set.Set("hud", relative(Hud(*row)));
        if (!legacyProps && row->Has("props")) set.Set("props", relative(Relative((*row)["props"])));
        sets.Push(set);
        Json entry = Json::MakeObject();
        entry.Set("id", id); entry.Set("game", "s1");
        entry.Set("title", perTrack ? "TRACK " + base.substr(3) : "INSTALLED S1 CIRCUIT");
        entry.Set("base", base); entry.Set("variant", "original");
        entry.Set("sky", "day"); entry.Set("sets", sets);
        entry.Set("lines", int(info.lines)); entry.Set("grid", int(std::min(info.lines, 10u)));
        entry.Set("length_m", info.length);
        tracks.Push(entry);
        trackIds.Push(id);
    }
    Json games = Json::MakeArray(), game = Json::MakeObject();
    game.Set("id", "s1"); game.Set("title", "SCREAMER (1995)"); game.Set("short", "SCREAMER");
    game.Set("year", 1995); game.Set("tracks", trackIds); game.Set("cars", carIds); game.Set("modes", Json::MakeArray());
    games.Push(game);
    index.Set("games", games); index.Set("tracks", tracks); index.Set("cars", cars);
    index.Set("routes", Json::MakeArray()); index.Set("world_map", Json());
    // The original S1 front end's assets (S1-072), when the content has them.
    if (!frontEnd.empty()) index.Set("s1_frontend", frontEnd);
    return index;
}

bool Within(const fs::path& path, const fs::path& root)
{
    auto p = path.begin();
    for (auto r = root.begin(); r != root.end(); ++r, ++p)
        if (p == path.end() || Lower(p->u8string()) != Lower(r->u8string())) return false;
    return true;
}

void PublishReceipt(const fs::path& root, const Json& ref)
{
    Json receipt = Document("tse-staged-version");
    receipt.Set("version", ref);
    fs::create_directories(Child(root, "staged"));
    AtomicWrite(Child(root, "staged/" + ReleaseId(ref["id"]) + ".json"), receipt);
}

void ActivateLocked(const fs::path& root, const std::string& id, bool rollback, const Json* verified);

void Stage(const fs::path& root, const fs::path& packageRoot, const fs::path& contentRoot,
           const fs::path& originalsRoot, SetupInstall* setup = nullptr)
{
    const auto packageHash = Hash(Child(packageRoot, "package.json"));
    const auto contentHash = Hash(Child(contentRoot, "content.json"));
    const auto package = Read(Child(packageRoot, "package.json"), "tse-package");
    const auto content = Read(Child(contentRoot, "content.json"), "tse-local-content");
    const auto id = ReleaseId(package["release"]);
    Require(package["engine"].String() == "bin/tse.exe" && package["profile_schema"].IsNumber() &&
            package["profile_schema"].Number() == 1, "Unsupported engine/profile contract");
    Require(content["recipe"].IsObject() && !content["recipe"]["id"].String().empty() &&
            !content["recipe"]["version"].String().empty(), "Local content needs a versioned generation receipt");
    const auto runtimeFiles = Files(package["files"], true);
    const auto contentFiles = Files(content["files"], false);
    const auto originals = Files(content["originals"], false);
    const auto engine = std::find_if(runtimeFiles.begin(), runtimeFiles.end(),
                                    [](const File& f) { return f.path == "bin/tse.exe"; });
    Require(engine != runtimeFiles.end(), "Package engine is not inventoried");
    Require(!Contains(contentFiles, "_tse_index.json"), "Reserved generated index path");
    ContentContract(content, contentFiles);
    if (setup) setup->Start("Checking files", runtimeFiles.size() + contentFiles.size() + originals.size());
    Verify(packageRoot, runtimeFiles, setup);
    Verify(contentRoot, contentFiles, setup);
    ContentHeaders(contentRoot, content, contentFiles);
    Verify(originalsRoot, originals, setup);
    // Input trees must never be targets, including through ancestor relationships.
    for (const auto& source : {packageRoot, contentRoot, originalsRoot})
    {
        Require(!Within(root, source) && !Within(source, root), "Installation root must be separate from input trees");
    }
    // Setup can build and validate the entire version in its private workspace before
    // it touches the destination. Maintenance staging retains its resumable transaction.
    std::optional<Lock> lock;
    if (!setup)
    {
        fs::create_directories(root);
        lock.emplace(root);
        Init(root, Executable(), content);
    }
    const auto target = Child(root, "versions/" + id);
    const bool receipted = fs::exists(Child(root, "staged/" + id + ".json"));
    if (!setup && fs::exists(target) && !receipted)
    {
        const auto pending = Read(Child(target, ".stage-receipt.json"), "tse-staged-version");
        const auto ref = pending["version"];
        Require(ref["id"].String() == id, "Interrupted stage has a different identity");
        const auto version = ValidateVersion(root, ref);
        Require(version["package_manifest_sha256"].String() == packageHash &&
                version["content_manifest_sha256"].String() == contentHash, "Resume staging with the original input manifests");
        const auto installed = Files(version["files"], false);
        Require(installed.size() == runtimeFiles.size() + contentFiles.size() + 1, "Interrupted inventory differs from inputs");
        for (const auto& group : {std::make_pair(std::string("runtime/"), &runtimeFiles),
                                 std::make_pair(std::string("content/"), &contentFiles)})
            for (const auto& expected : *group.second)
                Require(std::any_of(installed.begin(), installed.end(), [&](const File& f) {
                    return f.path == group.first + expected.path && f.hash == expected.hash && f.size == expected.size;
                }), "Interrupted version does not match the reviewed input inventory");
        Json index;
        Require(Json::ReadFile(Child(target, "content/_tse_index.json").wstring(), index) &&
                index.Dump(2) == MakeIndex(Child(target, "content"), content, version["legacy_props"].Bool()).Dump(2),
                "Interrupted content index differs from inputs");
        Require(Hash(Child(packageRoot, "package.json")) == packageHash && Hash(Child(contentRoot, "content.json")) == contentHash,
                "Input manifests changed during recovery");
        PublishReceipt(root, ref);
        Json result = Document("tse-install-result");
        result.Set("staged", id); result.Set("activated", false); result.Set("recovered", true);
        std::printf("%s\n", result.Dump(2).c_str());
        return;
    }
    Require(!fs::exists(target) && !receipted, "Version IDs are immutable; stage a new release ID");
    const auto staging = setup ? setup->staging : Child(root, ".staging/" + id + "-" + Unique());
    Require(fs::create_directories(staging), "Cannot create unique staging directory");
    Json inventory = Json::MakeArray();
    if (setup) setup->Start("Copying files", runtimeFiles.size() + contentFiles.size());
    CopyFiles(packageRoot, staging, runtimeFiles, "runtime/", inventory, setup);
    CopyFiles(contentRoot, staging, contentFiles, "content/", inventory, setup);
    const auto indexPath = Child(staging, "content/_tse_index.json");
    const auto marker = Child(root, "installation.json");
    const auto& tracksIn = content["tracks"].Items();
    const bool legacyProps = std::any_of(tracksIn.begin(), tracksIn.end(), [](const Json& row) { return row.Has("props"); }) &&
                             fs::exists(marker) && !Read(marker, "tse-install-root")["indexed_props"].Bool();
    AtomicWrite(indexPath, MakeIndex(Child(staging, "content"), content, legacyProps));
    Json indexRecord = Json::MakeObject();
    indexRecord.Set("path", "content/_tse_index.json");
    indexRecord.Set("sha256", Hash(indexPath));
    indexRecord.Set("size", double(fs::file_size(indexPath)));
    inventory.Push(indexRecord);
    Json version = Document("tse-installed-version");
    version.Set("release", id);
    version.Set("profile_schema", 1);
    version.Set("engine", "runtime/bin/tse.exe");
    if (content.Has("ready_cars")) version.Set("ready_cars", content["ready_cars"]);
    if (HasTrackSets(content))
    {
        version.Set("content_schema", 2);
        if (legacyProps) version.Set("legacy_props", true);
        Json tracks = Json::MakeArray();
        for (const auto& source : content["tracks"].Items())
        {
            Json row = Json::MakeObject();
            for (const char* key : kTrackPaths) row.Set(key, "content/" + Relative(source[key]));
            for (const char* key : {"motion", "poses"})
                if (source.Has(key)) row.Set(key, "content/" + Relative(source[key]));
            if (source.Has("props") && !legacyProps) row.Set("props", "content/" + Relative(source["props"]));
            tracks.Push(row);
        }
        // An older bootstrap validates these paths and every inventoried hash. Its optional HUD
        // field would require GAME_hud.bin, so leave the per-track HUD selection to the index.
        for (const char* key : kBootstrapPaths) version.Set(key, tracks[0][key]);
        version.Set("tracks", tracks);
        if (!FrontEnd(content).empty()) version.Set("frontend", "content/" + FrontEnd(content));
    }
    else
    {
        version.Set("track", "content/" + Relative(content["track"]));
        version.Set("cockpit", "content/" + Relative(content["cockpit"]));
        if (!DrivingData(content).empty()) version.Set("driving_data", "content/" + DrivingData(content));
        if (!FrontEnd(content).empty()) version.Set("frontend", "content/" + FrontEnd(content));
        if (!Cameras(content).empty()) version.Set("cameras", "content/" + Cameras(content));
        if (!Hud(content).empty()) version.Set("hud", "content/" + Hud(content));
    }
    version.Set("content_index", "content/_tse_index.json");
    version.Set("files", inventory);
    version.Set("recipe", content["recipe"]);
    version.Set("originals", content["originals"]);
    Require(Hash(Child(packageRoot, "package.json")) == packageHash &&
            Hash(Child(contentRoot, "content.json")) == contentHash, "Input manifest changed during staging");
    if (setup) setup->Start("Verifying installation", originals.size() + inventory.Size());
    Verify(originalsRoot, originals, setup);
    version.Set("package_manifest_sha256", packageHash);
    version.Set("content_manifest_sha256", contentHash);
    AtomicWrite(Child(staging, "version.json"), version);
    if (!setup) Verify(staging, Files(inventory, false));
    Json ref = Json::MakeObject();
    ref.Set("id", id);
    ref.Set("sha256", Hash(Child(staging, "version.json")));
    Json receipt = Document("tse-staged-version");
    receipt.Set("version", ref);
    AtomicWrite(Child(staging, ".stage-receipt.json"), receipt);
    if (setup)
    {
        ValidateVersionAt(staging, ref, setup);
        // After this last cancellation point only the bootstrap, a same-volume directory
        // rename and the two small metadata publications remain, under one writer lock.
        setup->Start("Activating version", 1);
        fs::create_directories(root);
        lock.emplace(root, CREATE_NEW);
        // The setup host can be tse-setup.exe. Use its sibling engine checked
        // against the private setup inventory, never an arbitrary staged runtime.
        Init(root, Child(Root(Executable().parent_path()), "tse.exe"), content, engine->hash);
        Require(!fs::exists(Child(root, "staged/" + id + ".json")), "Version ID already staged");
    }
    fs::create_directories(target.parent_path());
    Require(MoveFileExW(staging.c_str(), target.c_str(), MOVEFILE_WRITE_THROUGH) != 0, "Cannot finalise staged version");
    if (!setup) ValidateVersion(root, ref);
    PublishReceipt(root, ref);
    if (setup)
    {
        ActivateLocked(root, id, false, &ref);
        return;
    }
    Json result = Document("tse-install-result");
    result.Set("staged", id);
    result.Set("activated", false);
    std::printf("%s\n", result.Dump(2).c_str());
}

void ActivateLocked(const fs::path& root, const std::string& id, bool rollback, const Json* verified)
{
    const auto statePath = Child(root, "current.json");
    Json old = fs::exists(statePath) ? Read(statePath, "tse-active-version") : Document("tse-active-version");
    const auto next = rollback ? old["previous"] : Ref(root, id);
    if (verified)
        Require(next["sha256"].String() == (*verified)["sha256"].String() &&
                Hash(Child(root, "versions/" + id + "/version.json")) == next["sha256"].String(),
                "The installed version changed before activation");
    else
    {
        const auto version = ValidateVersion(root, next);
        const auto exe = Executable();
        UpdateBootstrap(root, exe, Hash(exe), version);
    }
    const bool sameId = old["current"].IsObject() && old["current"]["id"].String() == next["id"].String();
    if (sameId && old["current"]["sha256"].String() == next["sha256"].String())
    {
        std::printf("%s\n", old.Dump(2).c_str());
        return;
    }
    Json state = Document("tse-active-version");
    state.Set("current", next);
    state.Set("previous", sameId ? old["previous"] : old["current"]);
    AtomicWrite(statePath, state);
    std::printf("%s\n", state.Dump(2).c_str());
}

void Activate(const fs::path& root, const std::string& id, bool rollback)
{
    Read(Child(root, "installation.json"), "tse-install-root");
    Lock lock(root);
    ActivateLocked(root, id, rollback, nullptr);
}

std::wstring Quote(const std::wstring& value)
{
    std::wstring out = L"\"";
    size_t slashes = 0;
    for (wchar_t c : value)
    {
        if (c == L'\\') { ++slashes; continue; }
        out.append(c == L'"' ? slashes * 2 + 1 : slashes, L'\\');
        slashes = 0;
        out += c;
    }
    out.append(slashes * 2, L'\\');
    return out + L"\"";
}

int Launch(const fs::path& root, int argc, wchar_t** argv)
{
    const auto metadata = Read(Child(root, "installation.json"), "tse-install-root");
    const auto state = Read(Child(root, "current.json"), "tse-active-version");
    const auto version = ValidateVersion(root, state["current"]);
    const auto dir = Child(root, "versions/" + ReleaseId(state["current"]["id"]));
    const auto exe = Child(dir, Relative(version["engine"]));
    const auto profile = Child(root, "profiles/default");
    // Screamer 1's own profile (s1_profile.json, src/S1Profile.h) lives next to the settings.
    for (const auto& name : {"settings.json", "records.json", "ghosts", "s1_profile.json"}) Child(profile, name);
    fs::create_directories(profile / "ghosts");
    // The engine takes the track's classic driving data from this version's content index (also
    // for a direct race on the installed track); the menus pass it to their races.
    const bool perTrack = HasTrackSets(version);
    if (perTrack)
        LogInfo("Installation: version %s has %zu S1 tracks with classic driving data, camera posts and HUD art",
                ReleaseId(state["current"]["id"]).c_str(), version["tracks"].Size());
    else if (DrivingData(version).empty())
        LogInfo("Installation: version %s has no classic S1 driving data (older content): its S1 races use the arcade model",
                ReleaseId(state["current"]["id"]).c_str());
    else
        LogInfo("Installation: version %s plays S1 races with the classic driving model (data %s)",
                ReleaseId(state["current"]["id"]).c_str(), DrivingData(version).c_str());
    if (!FrontEnd(version).empty())
        LogInfo("Installation: version %s has the original S1 front-end assets (%s)", ReleaseId(state["current"]["id"]).c_str(),
                FrontEnd(version).c_str());
    if (!perTrack && !Cameras(version).empty())
        LogInfo("Installation: version %s has the original S1 camera posts (%s)", ReleaseId(state["current"]["id"]).c_str(),
                Cameras(version).c_str());
    if (!Hud(version).empty())
        LogInfo("Installation: version %s has the original race screen's HUD art (%s)", ReleaseId(state["current"]["id"]).c_str(),
                Hud(version).c_str());
    std::vector<std::wstring> args = {exe.wstring(), L"--content-index", Child(dir, Relative(version["content_index"])).wstring()};
    // The menu harness writes synthetic saves. Only pass a test path if the caller supplied one.
    if (std::find(argv + 1, argv + argc, std::wstring(L"--menu-test")) == argv + argc)
        args.insert(args.end(), {L"--settings", (profile / "settings.json").wstring(), L"--records", (profile / "records.json").wstring(),
                                 L"--ghost-dir", (profile / "ghosts").wstring()});
    // Resolve an explicit override before CreateProcess switches to the version
    // directory. The recorded path is already absolute, even if the CD moved.
    std::wstring cue = Utf8ToWide(metadata["music_cue"].String());
    std::vector<std::wstring> forwarded;
    for (int i = 1; i < argc; ++i)
    {
        if (std::wstring(argv[i]) == L"--music-cue")
        {
            Require(i + 1 < argc, "--music-cue requires a file");
            cue = fs::absolute(argv[++i]).lexically_normal().wstring();
        }
        else forwarded.emplace_back(argv[i]);
    }
    if (!cue.empty()) args.insert(args.end(), {L"--music-cue", cue});
    if (forwarded.empty()) args.push_back(L"--menu");
    else
    {
        // An explicit track should pick up its own cockpit instead of the default circuit's.
        if (!perTrack || std::find(forwarded.begin(), forwarded.end(), L"--track") == forwarded.end())
        {
            args.insert(args.end(), {L"--track", Child(dir, Relative(version["track"])).wstring(),
                                    L"--cockpit", Child(dir, Relative(version["cockpit"])).wstring()});
        }
        args.insert(args.end(), forwarded.begin(), forwarded.end());
    }
    std::wstring command;
    for (const auto& arg : args) { if (!command.empty()) command += L' '; command += Quote(arg); }
    STARTUPINFOW startup = {}; startup.cb = sizeof(startup);
    PROCESS_INFORMATION process = {};
    Require(CreateProcessW(exe.c_str(), command.data(), nullptr, nullptr, FALSE, 0, nullptr, dir.c_str(), &startup, &process) != 0,
            "Cannot start the selected TSE version");
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(process.hProcess, &code);
    CloseHandle(process.hProcess);
    return int(code);
}

struct Options
{
    std::wstring operation, argument, root, content, originals, archives, resources;
#ifdef TSE_S2_SETUP
    std::wstring tier, gpuOverlay, selection;
#endif
};

Options Parse(int argc, wchar_t** argv)
{
    Options out;
    auto take = [&](int& i) { Require(i + 1 < argc, "Installation option requires a value"); return std::wstring(argv[++i]); };
    for (int i = 1; i < argc; ++i)
    {
        const std::wstring a = argv[i];
        if (a == L"--install-root") out.root = take(i);
        else if (a == L"--local-content") out.content = take(i);
        else if (a == L"--originals") out.originals = take(i);
#ifdef TSE_S2_SETUP
        else if (a == L"--s2-gpu-overlay") out.gpuOverlay = take(i);
        else if (a == L"--s2-select")
        {
            Require(out.selection.empty(), "Choose just one S2 installation");
            out.selection = take(i);
            Require(!out.selection.empty(), "Choose a listed relative installation root");
        }
        else if (a == L"--s2-tier")
        {
            out.tier = take(i);
            Require(out.tier == L"cpu" || out.tier == L"offline-hd" || out.tier == L"gpu", "Choose cpu, offline-hd or gpu");
        }
        else if (a == L"--install-s2" || a == L"--install-s2-ui" || a == L"--install-s2-check" ||
                 a == L"--install-s2-cancel" || a == L"--install-s2-detach")
        {
            Require(out.operation.empty(), "Choose one installation operation");
            out.operation = a;
        }
#endif
        else if (a == L"--python-archives")
        {
            out.archives = take(i);
            Require(!out.archives.empty(), "Choose a directory with the four Python archives");
        }
        else if (a == L"--realesrgan-files")
        {
            out.resources = take(i);
            Require(!out.resources.empty(), "Choose a directory with the four Upscayl files");
        }
        else if (a == L"--install-stage" || a == L"--install-activate" || a == L"--install-music-cue")
        {
            Require(out.operation.empty(), "Choose one installation operation");
            out.operation = a; out.argument = take(i);
        }
        else if (a == L"--install-generated" || a == L"--install-rollback" || a == L"--install-status" || a == L"--install-check" ||
                 a == L"--install-python" || a == L"--install-realesrgan")
        {
            Require(out.operation.empty(), "Choose one installation operation"); out.operation = a;
        }
        else throw std::runtime_error("Unknown installation option");
    }
    Require(!out.operation.empty(), "Choose an installation operation");
    Require(out.archives.empty() || out.operation == L"--install-python", "--python-archives needs --install-python");
    Require(out.resources.empty() || out.operation == L"--install-realesrgan", "--realesrgan-files needs --install-realesrgan");
#ifdef TSE_S2_SETUP
    Require(out.gpuOverlay.empty() || (out.tier == L"gpu" &&
            (out.operation == L"--install-s2" || out.operation == L"--install-s2-ui")),
            "--s2-gpu-overlay requires S2 setup with --s2-tier gpu");
    Require(out.selection.empty() || ((out.operation == L"--install-s2" || out.operation == L"--install-s2-ui") &&
            !out.originals.empty()), "--s2-select requires S2 setup with --originals");
    if (out.operation == L"--install-s2-ui") return out;
    Require(out.tier.empty() || out.operation == L"--install-s2", "--s2-tier requires --install-s2 or --install-s2-ui");
    if (out.operation.rfind(L"--install-s2", 0) == 0)
    {
        Require(!out.root.empty(), "S2 setup requires an explicit --install-root");
        if (out.operation == L"--install-s2")
            Require(!out.originals.empty(), "S2 setup requires --originals");
        else
            Require(out.originals.empty() && out.content.empty(), "Use --install-root alone for this S2 operation");
    }
#endif
    if (out.operation == L"--install-python" || out.operation == L"--install-realesrgan")
        Require(out.root.empty() && out.content.empty() && out.originals.empty(), "Tools use their own per-user folder");
    if (out.operation == L"--install-generated")
        Require(!out.root.empty() && !out.content.empty() && !out.originals.empty(),
                "--install-generated needs --install-root, --local-content and --originals");
    return out;
}
#ifdef TSE_S2_SETUP
#include "InstalledS2.inl"
#endif

// A GOG installation can have DATA and GFX under SCREAMER with a sibling cd folder.
// Never scan a whole drive, descend recursively or choose between two playable discs.
fs::path FindSetupCd(const fs::path& source)
{
    if (source.empty()) return {};
    const auto originals = Root(source);
    std::vector<fs::path> folders{originals / L"cd"};
    if (originals != originals.root_path()) folders.push_back(originals);
    if (!_wcsicmp(originals.filename().c_str(), L"SCREAMER"))
        folders.push_back(originals.parent_path() / L"cd");
    fs::path match;
    for (const auto& dir : folders)
    {
        std::error_code ec;
        if (!fs::is_directory(dir, ec)) continue;
        NoReparse(dir);
        size_t entries = 0;
        for (const auto& entry : fs::directory_iterator(dir))
        {
            if (++entries > 512) return {};
            const auto& file = entry.path();
            if (_wcsicmp(file.extension().c_str(), L".cue") || !CanUseSetupCd(file.wstring())) continue;
            if (!match.empty()) return {};
            match = file;
        }
    }
    return match;
}

void StoreCue(const fs::path& root, const fs::path& cue)
{
    // The caller holds the installation lock. Updates and rollback retain this setting.
    const auto marker = Child(root, "installation.json");
    auto metadata = Read(marker, "tse-install-root");
    metadata.Set("music_cue", cue.u8string());
    AtomicWrite(marker, metadata);
}
} // namespace

#ifdef TSE_S2_SETUP
S2MenuProbe InstalledS2MenuProbe(const ContentIndex& index)
{
    if (index.path.empty() || !index.Game("s1")) return {};
    try
    {
        // Anchor at the running installed engine. Never look for installations
        // alongside an arbitrary --content-index supplied by the caller.
        const auto exe = Executable();
        const auto version = exe.parent_path().parent_path().parent_path();
        if (version.parent_path().filename() != L"versions" ||
            _wcsicmp(exe.c_str(), (version / L"runtime/bin/tse.exe").make_preferred().c_str()) ||
            _wcsicmp(fs::absolute(index.path).lexically_normal().c_str(),
                     (version / L"content/_tse_index.json").make_preferred().c_str())) return {};
        auto check = std::make_shared<S2SelectorCheck>();
        check->version = version;
        return [check](S2MenuQuery query) { return check->Status(query); };
    }
    catch (const std::exception&) { return {}; }
}

bool LoadInstalledS2Index(const std::wstring& file, ContentIndex& index, std::string* error)
{
    try
    {
        const auto path = Root(file);
        Require(path.filename() == L"content-index.json", "Invalid S2 installation index");
        index = LoadSelectedS2(path.parent_path()).index;
        return true;
    }
    catch (const std::exception& e)
    {
        if (error) *error = e.what();
        return false;
    }
}
#endif

std::wstring ResolveS1PropsPath(const ContentIndex* index, const std::wstring& trackFile)
{
    if (trackFile.empty()) return {};
    try
    {
        const auto track = fs::absolute(trackFile).lexically_normal();
        const auto stem = track.stem().wstring();
        if ((stem.size() != 4 && !(stem.size() == 5 && towupper(stem[4]) == L'I')) ||
            _wcsnicmp(stem.c_str(), L"MAP", 3) || stem[3] < L'1' || stem[3] > L'6' ||
            _wcsicmp(track.extension().c_str(), L".scrm")) return {};
        const auto sibling = track.parent_path() / (stem + L"_props.bin");
        if (!index)
        {
            NoReparse(sibling);
            return fs::is_regular_file(sibling) ? sibling.wstring() : std::wstring();
        }
        // Only an S1 set in this index may request an installed sidecar.
        bool listed = false;
        for (const auto& t : index->tracks)
            if (t.game == "s1")
                for (const auto& set : t.sets)
                    if (!_wcsicmp(fs::absolute(set.file).lexically_normal().c_str(), track.c_str()))
                    {
                        listed = true;
                        if (!set.props.empty())
                        {
                            if (_wcsicmp(fs::absolute(set.props).lexically_normal().c_str(), sibling.c_str())) return {};
                            NoReparse(sibling);
                            return sibling.wstring();
                        }
                    }
        if (!listed || index->path.empty()) return {};
        const auto content = track.parent_path(), dir = content.parent_path();
        const auto indexFile = content / "_tse_index.json";
        if (content.filename() != "content" || dir.parent_path().filename() != "versions" ||
            _wcsicmp(fs::absolute(index->path).lexically_normal().c_str(), indexFile.c_str())) return {};

        // Older roots can inventory a new file without understanding a new index key.
        // Authenticate the staged version, this exact index and the matching sidecar.
        const auto path = Child(dir, "version.json");
        const auto version = Read(path, "tse-installed-version");
        if (!version["legacy_props"].Bool()) return {};
        const auto id = ReleaseId(version["release"]);
        if (dir.filename().u8string() != id || Hash(path) != Ref(dir.parent_path().parent_path(), id)["sha256"].String())
            return {};
        const auto files = Files(version["files"], false);
        const auto name = "content/" + sibling.filename().u8string();
        std::vector<File> selected;
        for (const auto& f : files)
            if (f.path == "content/_tse_index.json" || f.path == name) selected.push_back(f);
        if (selected.size() != 2) return {};
        Verify(dir, selected);
        return sibling.wstring();
    }
    catch (const std::exception&)
    {
        return {};
    }
}

SetupCd CheckSetupCd(const fs::path& root, const fs::path& originals)
{
    SetupCd cd;
    try
    {
        if (!root.empty() && fs::is_regular_file(Child(root, "installation.json")))
        {
            const auto metadata = Read(Child(root, "installation.json"), "tse-install-root");
            cd.installed = true;
            const auto saved = Utf8ToWide(metadata["music_cue"].String());
            // An existing manual choice may be a partial disc accepted by the playback deck.
            if (!saved.empty() && CanReadCdImage(saved)) return {saved, true, true};
        }
        cd.cue = FindSetupCd(originals);
    }
    catch (const std::exception&) {} // Optional media must not block source verification.
    return cd;
}

bool InstallGeneratedContent(const fs::path& destination, const fs::path& generated, const fs::path& source,
                             const InstallProgress& progress, const fs::path& chosenCue)
{
    const auto root = Root(destination), content = Root(generated), originals = Root(source);
    const auto bin = Root(Executable().parent_path());
    Require(fs::is_directory(content) && fs::is_directory(originals), "Missing generated content or original files");
    const auto id = "setup-" + Unique();
    // Keep cancellation and interruption private to this generation attempt. On a
    // different source drive build beside the destination so publication is a rename.
    const auto parent = content.root_name() == root.root_name() ? content.parent_path() : root.parent_path();
    const auto work = Child(parent, ".tse-" + id);
    for (const auto& input : {content, originals, bin})
    {
        Require(!Within(root, input) && !Within(input, root), "Installation root must be separate from input trees");
        Require(!Within(work, input) && !Within(input, work), "Installation workspace overlaps an input tree");
    }
    Require(!Within(work, root) && !Within(root, work), "Installation workspace overlaps the destination");
    Require(fs::create_directories(work), "Cannot create a private installation workspace");
    struct Cleanup
    {
        fs::path path;
        ~Cleanup() { std::error_code ec; fs::remove_all(path, ec); }
    } cleanup{work};

    // A setup host can share the release's bin directory. The sole executable in
    // this local package is always tse.exe, never the host or arbitrary sibling DLLs.
    const auto package = Child(work, "package");
    Json files = Json::MakeArray();
    for (const char* name : {"bin/tse.exe", "LICENSE", "THIRD_PARTY_NOTICES.md", "bin/nvngx_dlss.license.txt",
                             "licenses/nvidia-streamline/license.txt", "licenses/nvidia-streamline/3rd-party-licenses.md",
                             "licenses/ymfm/LICENSE"})
    {
        const std::string path(name);
        const bool engine = path == "bin/tse.exe";
        const auto from = path.rfind("bin/", 0) == 0 ? Child(bin, path.substr(4)) : Child(bin.parent_path(), path);
        if (!engine && !fs::exists(from)) continue;
        const auto to = Child(package, path);
        fs::create_directories(to.parent_path());
        const auto hash = Hash(from);
        fs::copy_file(from, to, fs::copy_options::none);
        Json row = Json::MakeObject();
        row.Set("path", path);
        row.Set("role", engine ? "runtime" : "independent");
        row.Set("license", engine ? "PolyForm Noncommercial 1.0.0" : "Release licence and notices");
        row.Set("sha256", hash);
        row.Set("size", double(fs::file_size(from)));
        files.Push(row);
    }
    Json manifest = Document("tse-package");
    manifest.Set("release", id);
    manifest.Set("profile_schema", 1);
    manifest.Set("engine", "bin/tse.exe");
    manifest.Set("files", files);
    AtomicWrite(Child(package, "package.json"), manifest);
    SetupInstall setup{progress, Child(work, "version")};
    Stage(root, package, content, originals, &setup);

    // Generation can take minutes. Recheck the disc and the saved preference under
    // the writer lock. Losing optional audio cannot turn activation into a failure.
    try
    {
        Lock lock(root);
        const auto cd = CheckSetupCd(root, chosenCue.empty() ? originals : fs::path{});
        if (cd.linked) return true;
        const auto& cue = chosenCue.empty() ? cd.cue : chosenCue;
        if (cue.empty() || !CanUseSetupCd(cue.wstring())) return false;
        StoreCue(root, cue);
        return true;
    }
    catch (const std::exception&)
    {
        std::fprintf(stderr, "CD music could not be linked. Choose the CUE file again in setup.\n");
        return false;
    }
}

void SetInstalledMusicCue(const fs::path& root, const fs::path& file)
{
    const auto cue = fs::absolute(file).lexically_normal();
    Require(Lower(cue.extension().u8string()) == ".cue" && CanReadCdImage(cue.wstring()),
            "Choose a readable CUE file with its audio BIN");
    // Keep the setting outside the active version so updates and rollback preserve it.
    Lock lock(root);
    StoreCue(root, cue);
}

bool HandleInstallation(int argc, wchar_t** argv, int& exitCode)
{
    bool requested = false;
    for (int i = 1; i < argc; ++i)
        if (std::wstring(argv[i]).rfind(L"--install-", 0) == 0 || !wcscmp(argv[i], L"--python-archives") ||
            !wcscmp(argv[i], L"--realesrgan-files")) requested = true;
    const auto ownRoot = fs::path(GetExecutableDir());
    const bool installed = fs::exists(ownRoot / "installation.json") || fs::exists(ownRoot / "current.json") ||
                           fs::exists(ownRoot / "versions") || fs::exists(ownRoot / ".installation-pending.json");
    if (!requested && !installed) return false;
    try
    {
        if (!requested)
        {
            exitCode = Launch(Root(ownRoot), argc, argv);
        }
        else
        {
            const auto opt = Parse(argc, argv);
#ifdef TSE_S2_SETUP
            if (opt.operation == L"--install-s2-ui")
            {
                exitCode = RunS2SetupWindow({opt.root, opt.originals, opt.tier, opt.content, opt.gpuOverlay, opt.selection},
                    [](const S2Request& input, const S2Feedback& feedback) {
                        Options request;
                        request.operation = L"--install-s2";
                        request.originals = input.originals;
                        request.content = input.content;
                        request.gpuOverlay = input.gpuOverlay;
                        request.selection = input.selection;
                        request.tier = input.tier;
                        InstallS2(Root(input.root), request, {feedback});
                    });
                return true;
            }
#endif
            if (opt.operation == L"--install-python" || opt.operation == L"--install-realesrgan")
            {
                if (opt.operation == L"--install-python")
                {
                    const auto python = ToolchainSetup::Install(ToolchainSetup::Tool::Python, opt.archives) / L"python.exe";
                    std::printf("Private Python ready: %s\n", python.u8string().c_str());
                }
                else
                {
                    const auto root = ToolchainSetup::Install(ToolchainSetup::Tool::RealEsrgan, opt.resources);
                    std::printf("Real-ESRGAN ready: %s\n", root.u8string().c_str());
                }
                std::fflush(stdout);
                exitCode = 0;
                return true;
            }
            const auto root = Root(opt.root.empty() ? ownRoot : fs::path(opt.root));
#ifdef TSE_S2_SETUP
            if (opt.operation.rfind(L"--install-s2", 0) == 0) InstallS2(root, opt);
            else
#endif
            if (opt.operation == L"--install-stage") Stage(root, Root(opt.argument), Root(opt.content), Root(opt.originals));
            else if (opt.operation == L"--install-generated")
            {
                InstallGeneratedContent(root, opt.content, opt.originals, [](const char* stage, size_t done, size_t total) {
                    std::fprintf(stderr, "%s %zu/%zu\n", stage, done, total);
                });
                std::fflush(stdout);
            }
            else if (opt.operation == L"--install-activate") Activate(root, ReleaseId(Json(WideToUtf8(opt.argument))), false);
            else if (opt.operation == L"--install-music-cue") SetInstalledMusicCue(root, opt.argument);
            else if (opt.operation == L"--install-rollback") Activate(root, "", true);
            else
            {
                const auto metadata = Read(Child(root, "installation.json"), "tse-install-root");
                const auto statePath = Child(root, "current.json");
                Json state = fs::exists(statePath) ? Read(statePath, "tse-active-version") : Document("tse-active-version");
                const auto& cue = metadata["music_cue"].String();
                if (!cue.empty()) state.Set("music_cue", cue);
                if (opt.operation == L"--install-check")
                {
                    const auto current = state["current"];
                    ValidateVersion(root, current, &state);
                    if (!cue.empty()) state.Set("music_readable", CanReadCdImage(Utf8ToWide(cue)));
                }
                std::printf("%s\n", state.Dump(2).c_str());
                // Short status queries can exit before a redirected report reaches the caller.
                std::fflush(stdout);
            }
            exitCode = 0;
        }
    }
    catch (const std::exception& e)
    {
        LogError("Installation: %s", e.what());
        if (argc == 1) MessageBoxW(nullptr, Utf8ToWide(std::string("TSE cannot start this installation.\n\n") + e.what()).c_str(),
                                  L"The Screamer Experience", MB_OK | MB_ICONERROR);
        exitCode = 1;
    }
    return true;
}
