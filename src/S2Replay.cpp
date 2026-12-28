#include "S2Replay.h"

#include "S1File.h"

#include <bcrypt.h>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <limits>
#include <map>
#include <set>

#pragma comment(lib, "bcrypt.lib")

namespace s2replay
{
namespace
{
namespace fs = std::filesystem;
constexpr char kMagic[] = "TSES2RPL";
constexpr uint32_t kVersion = 1;
constexpr size_t kMaxBytes = 256u * 1024u * 1024u;
constexpr size_t kMaxFrames = 60 * kMaxSeconds + 1;
constexpr size_t kMaxEvents = 1000000;
using Digest = std::array<unsigned char, 32>;

// The v1 Windows stream writes these fixed-layout records, without padding, at float precision.
static_assert(sizeof(S1ReplayFrame) == 32 && sizeof(S1ReplayCar) == 148 &&
              sizeof(ContactEvent) == 44 && sizeof(S1ReplayProp) == 36);

bool Fingerprint(const std::wstring& path, Digest& result)
{
    struct Hasher
    {
        BCRYPT_ALG_HANDLE alg = nullptr;
        BCRYPT_HASH_HANDLE hash = nullptr;
        ~Hasher()
        {
            if (hash) BCryptDestroyHash(hash);
            if (alg) BCryptCloseAlgorithmProvider(alg, 0);
        }
    } h;
    if (BCryptOpenAlgorithmProvider(&h.alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0 ||
        BCryptCreateHash(h.alg, &h.hash, nullptr, 0, nullptr, 0, 0) < 0) return false;
    std::ifstream in(path, std::ios::binary);
    std::vector<unsigned char> data(65536);
    bool any = false;
    while (in)
    {
        in.read(reinterpret_cast<char*>(data.data()), data.size());
        const auto count = ULONG(in.gcount());
        if (count && BCryptHashData(h.hash, data.data(), count, 0) < 0) return false;
        any = any || count != 0;
    }
    return any && in.eof() && !in.bad() && BCryptFinishHash(h.hash, result.data(), ULONG(result.size()), 0) >= 0;
}

bool Failure(std::string& error, const char* message)
{
    error = message;
    return false;
}

bool Owner(const Identity& p, size_t count)
{
    return count > 0 && count <= kMaxCars && p.slot >= 0 && size_t(p.slot) < count &&
           p.model >= 0 && p.model < 16 && p.laps > 0 && p.laps <= 99 &&
           std::isfinite(p.finish) && p.finish > 0 && p.finish <= kMaxSeconds;
}

template<size_t N>
bool Finite(const void* data)
{
    float values[N];
    std::memcpy(values, data, sizeof(values));
    for (float v : values)
        if (!std::isfinite(v) || std::abs(v) > 1e8f) return false;
    return true;
}

bool Valid(const S1ReplayCar& c, size_t cars)
{
    static_assert(offsetof(S1ReplayCar, path) == 35 * sizeof(float));
    if (!Finite<35>(&c) || c.path >= cars || c.flags & ~15u) return false;
    const auto axis = [](const float* v) {
        const float length2 = v[0] * v[0] + v[1] * v[1] + v[2] * v[2];
        return length2 > 0.25f && length2 < 4.0f;
    };
    if (!axis(c.fwd) || !axis(c.right) || !axis(c.up)) return false;
    // Three nonzero axes can still collapse onto the same plane.
    const auto& f = c.fwd;
    const auto& r = c.right;
    const auto& u = c.up;
    const float volume = f[0] * (r[1] * u[2] - r[2] * u[1]) +
                         f[1] * (r[2] * u[0] - r[0] * u[2]) +
                         f[2] * (r[0] * u[1] - r[1] * u[0]);
    return std::abs(volume) > std::numeric_limits<float>::epsilon();
}

bool Valid(const ContactEvent& contact, size_t cars)
{
    const bool wall = contact.carB == UINT32_MAX;
    // A scrape can involve either target. An impact identifies which one.
    return contact.carA < cars && contact.carA != contact.carB && (wall || contact.carB < cars) &&
           (contact.type == 2 || contact.type == (wall ? 1u : 0u)) && Finite<8>(&contact.position);
}

bool Valid(const S1ReplayProp& prop)
{
    return prop.index < 65536 && prop.state <= 2 && Finite<7>(&prop.axis);
}

bool Decode(const std::vector<uint8_t>& bytes, const Digest& pack, Recording& out, std::string& error)
{
    s1file::Reader reader{bytes.data(), bytes.size()};
    char magic[8]{};
    if (!reader.Raw(magic, 8) || std::memcmp(magic, kMagic, 8))
        return Failure(error, "Not a TSE S2 replay or incomplete header.");
    const auto version = reader.U32();
    if (!reader.ok || version != kVersion) return Failure(error, "Unsupported S2 replay version.");
    if (bytes.size() < 80) return Failure(error, "Truncated S2 replay header.");
    reader.n -= 4;
    uint32_t checksum = 0;
    std::memcpy(&checksum, bytes.data() + reader.n, 4);
    if (checksum != s1file::Crc32(bytes.data(), reader.n))
        return Failure(error, "S2 replay is incomplete or damaged.");
    Digest digest{};
    if (!reader.Raw(digest.data(), digest.size()) || pack != digest)
        return Failure(error, "S2 replay requires the exact recorded track and car pack.");
    auto& p = out.player;
    p.model = int(reader.U32());
    p.slot = int(reader.U32());
    p.laps = int(reader.U32());
    p.finish = reader.F64();
    const size_t count = reader.U32(), frames = reader.U32();
    if (!reader.ok || !Owner(p, count) || frames < 2 || frames > kMaxFrames ||
        frames * (sizeof(S1ReplayFrame) + count * sizeof(S1ReplayCar)) > reader.n - reader.at)
        return Failure(error, "Invalid S2 replay grid or frame count.");
    auto& poses = out.poses;
    poses.header.playerSlot = p.slot;
    poses.header.playerModel = p.model;
    poses.header.cars = int(count);
    size_t contacts = 0, props = 0;
    for (size_t i = 0; i < frames; ++i)
    {
        S1ReplayFrame f;
        if (!reader.Raw(&f, sizeof(f)) || f.firstContact != contacts || f.firstProp != props ||
            f.contacts > kMaxEvents - contacts || f.props > kMaxEvents - props ||
            !std::isfinite(f.clock) || !std::isfinite(f.sceneTime) || f.sceneTime != std::max(0.0, f.clock) ||
            (i == 0 ? f.clock > 0 || f.clock < -60 : std::abs(f.clock - poses.LastClock() - 1.0 / 60) > 1e-7 ||
                        f.sceneTime < poses.Frame(i - 1).sceneTime) ||
            !poses.Begin(f.clock, f.sceneTime, count))
            return Failure(error, "Invalid S2 replay timeline.");
        for (size_t k = 0; k < count; ++k)
        {
            S1ReplayCar c;
            if (!reader.Raw(&c, sizeof(c)) || !Valid(c, count)) return Failure(error, "Invalid S2 replay car pose.");
            poses.AddCar(c);
        }
        for (uint32_t j = 0; j < f.contacts; ++j)
        {
            ContactEvent e;
            if (!reader.Raw(&e, sizeof(e)) || !Valid(e, count)) return Failure(error, "Invalid S2 replay contact.");
            poses.AddContact(e);
        }
        for (uint32_t j = 0; j < f.props; ++j)
        {
            S1ReplayProp prop;
            if (!reader.Raw(&prop, sizeof(prop)) || !Valid(prop)) return Failure(error, "Invalid S2 replay prop.");
            poses.AddProp(prop);
        }
        contacts += f.contacts;
        props += f.props;
    }
    if (!poses.Complete() || reader.at != reader.n || p.finish > poses.LastClock() ||
        poses.LastClock() - p.finish > 1.0 / 60 + 1e-6)
        return Failure(error, "S2 replay does not end at the recorded finish.");
    return true;
}
}

bool Same(const S1Replay& a, const S1Replay& b)
{
    if (!a.Complete() || !b.Complete() || a.Frames() != b.Frames() || a.CarCount() != b.CarCount()) return false;
    for (size_t i = 0; i < a.Frames(); ++i)
    {
        const auto& f = a.Frame(i);
        if (std::memcmp(&f, &b.Frame(i), sizeof(f)) ||
            std::memcmp(&a.Car(i, 0), &b.Car(i, 0), a.CarCount() * sizeof(S1ReplayCar)) ||
            (f.contacts && std::memcmp(a.Contacts(i), b.Contacts(i), f.contacts * sizeof(ContactEvent))) ||
            (f.props && std::memcmp(a.Props(i), b.Props(i), f.props * sizeof(S1ReplayProp)))) return false;
    }
    return true;
}

bool SaveNew(const std::wstring& file, const std::wstring& pack, const Identity& player,
             const S1Replay& poses, std::string& error)
{
    error.clear();
    if (fs::path(file).extension() != L".s2rp" || GetFileAttributesW(file.c_str()) != INVALID_FILE_ATTRIBUTES ||
        GetLastError() != ERROR_FILE_NOT_FOUND)
        return Failure(error, "Choose a new .s2rp file in an existing folder. Existing recordings are never replaced.");
    if (!poses.Complete() || poses.Empty() || poses.Frames() > kMaxFrames || !Owner(player, poses.CarCount()) ||
        poses.RawBytes() > kMaxBytes - 128) return Failure(error, "Incomplete or oversized S2 replay.");
    Digest digest{};
    if (!Fingerprint(pack, digest)) return Failure(error, "Cannot identify the S2 track and car pack.");
    s1file::Writer writer;
    writer.b.reserve(poses.RawBytes() + 128);
    writer.Raw(kMagic, 8);
    writer.U32(kVersion);
    writer.Raw(digest.data(), digest.size());
    writer.U32(player.model);
    writer.U32(player.slot);
    writer.U32(player.laps);
    writer.F64(player.finish);
    writer.U32(uint32_t(poses.CarCount()));
    writer.U32(uint32_t(poses.Frames()));
    for (size_t i = 0; i < poses.Frames(); ++i)
    {
        const auto& frame = poses.Frame(i);
        writer.Raw(&frame, sizeof(frame));
        writer.Raw(&poses.Car(i, 0), poses.CarCount() * sizeof(S1ReplayCar));
        if (frame.contacts) writer.Raw(poses.Contacts(i), frame.contacts * sizeof(ContactEvent));
        if (frame.props) writer.Raw(poses.Props(i), frame.props * sizeof(S1ReplayProp));
    }
    writer.U32(s1file::Crc32(writer.b.data(), writer.b.size()));
    {
        Recording check;
        if (!Decode(writer.b, digest, check, error) || !Same(poses, check.poses)) return false;
    }
    // Missing forces a no-replace rename even if another writer wins after our initial check.
    if (!savefile::WriteBytes(file, writer.b.data(), writer.b.size(), [] { return savefile::State::Missing; }))
        return Failure(error, "Cannot publish a new S2 replay. Check the path and available space.");
    return true;
}

bool Open(const std::wstring& file, const std::wstring& pack, Recording& result, std::string& error)
{
    error.clear();
    result = {};
    std::ifstream input(file, std::ios::binary | std::ios::ate);
    const std::streamoff length = input.tellg();
    if (length <= 0 || length > std::streamoff(kMaxBytes)) return Failure(error, "Missing, empty or oversized S2 replay.");
    std::vector<uint8_t> bytes(static_cast<size_t>(length));
    input.seekg(0);
    if (!input.read(reinterpret_cast<char*>(bytes.data()), length) || input.peek() != EOF)
        return Failure(error, "Cannot read the complete S2 replay.");
    Digest digest{};
    if (!Fingerprint(pack, digest)) return Failure(error, "Cannot verify the S2 track and car pack.");
    Recording parsed;
    if (!Decode(bytes, digest, parsed, error)) return false;
    result = std::move(parsed);
    return true;
}

bool Prepare(const std::vector<std::wstring>& args, Request& out, std::string& error)
{
    error.clear();
    out = {};
    // A refused selection must release the pack and leave no partial playback or output.
    Request result;
    const std::set<std::wstring> flags = {L"--player", L"--autopilot", L"--verify-s2-replay", L"--no-hd",
        L"--no-hud", L"--force-raster", L"--no-streamline", L"--no-vsync"};
    const std::set<std::wstring> values = {L"--track", L"--player-car", L"--player-slot", L"--opponents", L"--laps",
        L"--s2-replay", L"--s2-replay-out", L"--sim-only", L"--music", L"--camera", L"--frames", L"--screenshot",
        L"--width", L"--height", L"--trace", L"--input-script"};
    std::map<std::wstring, std::wstring> options;
    for (size_t i = 0; i < args.size(); ++i)
    {
        const auto& key = args[i];
        if (options.count(key)) return Failure(error, "Duplicate S2 replay option.");
        if (flags.count(key)) options.emplace(key, L"");
        else
        {
            if (!values.count(key) || i + 1 >= args.size() || args[i + 1].empty() || args[i + 1].rfind(L"--", 0) == 0)
                return Failure(error, "Unsupported or incomplete S2 replay option. Use a direct local run.");
            options.emplace(key, args[++i]);
        }
    }
    const bool save = options.count(L"--s2-replay-out") != 0;
    if (save == bool(options.count(L"--s2-replay")) || !options.count(L"--track"))
        return Failure(error, "Choose one S2 replay mode and provide the exact --track pack.");
    auto number = [&](const wchar_t* name, unsigned low, unsigned high) {
        if (!options.count(name)) return true;
        const auto& s = options.at(name);
        if (s.size() > 6 || s.find_first_not_of(L"0123456789") != std::wstring::npos) return false;
        const unsigned n = unsigned(_wtoi(s.c_str()));
        return n >= low && n <= high;
    };
    if (!number(L"--player-car", 0, 15) || !number(L"--player-slot", 0, kMaxCars - 1) ||
        !number(L"--opponents", 0, kMaxCars - 1) || !number(L"--laps", 1, 99) ||
        !number(L"--sim-only", 1, kMaxSeconds) || !number(L"--frames", 1, unsigned(kMaxFrames)) ||
        !number(L"--width", 64, 8192) || !number(L"--height", 64, 8192))
        return Failure(error, "Invalid numeric S2 replay option.");
    if (options.count(L"--music") && options.at(L"--music") != L"off")
        return Failure(error, "Local S2 replay diagnostics run with music off.");
    if (options.count(L"--camera"))
    {
        const auto& view = options.at(L"--camera");
        if (view != L"chase" && view != L"static" && view != L"interior" && view != L"orbit")
            return Failure(error, "Unknown S2 diagnostic camera.");
    }
    // Keep the bytes bound to the identity stable between hashing, scene load and the last frame.
    const HANDLE lock = CreateFileW(options.at(L"--track").c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr,
                                    OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (lock == INVALID_HANDLE_VALUE) return Failure(error, "Cannot hold the S2 track pack open for reading.");
    result.packGuard.reset(lock, CloseHandle);
    BY_HANDLE_FILE_INFORMATION info{};
    if (!GetFileInformationByHandle(lock, &info) ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)))
        return Failure(error, "Expected a regular local S2 pack.");
    options[L"--music"] = L"off";
    const auto fresh = [](const std::wstring& file, const wchar_t* extension) {
        const auto name = fs::path(file);
        return name.extension() == extension && name.filename().native().find(L':') == std::wstring::npos &&
               GetFileAttributesW(file.c_str()) == INVALID_FILE_ATTRIBUTES && GetLastError() == ERROR_FILE_NOT_FOUND;
    };
    if (save)
    {
        result.output = options.at(L"--s2-replay-out");
        if (options.count(L"--autopilot") == options.count(L"--input-script") ||
            !options.count(L"--sim-only") || options.count(L"--frames") ||
            options.count(L"--screenshot") || !fresh(result.output, L".s2rp") ||
            (options.count(L"--trace") && !fresh(options.at(L"--trace"), L".csv")))
            return Failure(error, "Capture needs either --autopilot or --input-script FILE, --sim-only N and a new .s2rp destination. Use a fresh .csv for traces.");
        options[L"--verify-s2-replay"] = L"";
        options.erase(L"--s2-replay-out");
    }
    else
    {
        result.verify = options.count(L"--verify-s2-replay") || options.count(L"--sim-only");
        if (options.count(L"--player") || options.count(L"--autopilot") || options.count(L"--input-script") ||
            options.count(L"--trace") ||
            (result.verify && (options.count(L"--frames") || options.count(L"--screenshot"))) ||
            (options.count(L"--screenshot") && (!options.count(L"--frames") || !fresh(options.at(L"--screenshot"), L".png"))))
            return Failure(error, "Playback cannot start another race. For a rendered still use --frames N --screenshot NEW.png.");
        auto& recording = result.playback;
        if (!Open(options.at(L"--s2-replay"), options.at(L"--track"), recording, error)) return false;
        const auto match = [&](const wchar_t* name, int value) {
            if (options.count(name) && _wtoi(options.at(name).c_str()) != value) return false;
            options[name] = std::to_wstring(value);
            return true;
        };
        if (!match(L"--player-car", recording.player.model) || !match(L"--player-slot", recording.player.slot) ||
            !match(L"--opponents", int(recording.poses.CarCount() - 1)) || !match(L"--laps", recording.player.laps))
            return Failure(error, "S2 replay car, slot, grid or lap count does not match the request.");
        if (options.count(L"--frames") && size_t(_wtoi(options.at(L"--frames").c_str())) > recording.poses.Frames())
            return Failure(error, "Requested frame exceeds this S2 recording.");
        options.erase(L"--s2-replay");
        options.erase(L"--verify-s2-replay");
        if (result.verify) options[L"--sim-only"] = L"1"; // The headless player traverses the whole recording.
        options[L"--no-hud"] = L"";
    }
    for (const auto& pair : options)
    {
        result.args.push_back(pair.first);
        if (!pair.second.empty()) result.args.push_back(pair.second);
    }
    out = std::move(result);
    return true;
}
}
