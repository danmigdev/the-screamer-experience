// Headless test of Screamer 1's replay models (S1-072 increment 6: src/S1Replay.*, the replay camera of src/S1Attract.*),
// on invented data (no original data): the recording (frames, cars, contacts, props; the 1/60 s floor), the file (save and
// load bit for bit, its compression, the refusals: another format, another version, a damaged or truncated file, a header
// that lies), the playback (a recorded frame exactly, interpolation between frames), the replay's timeline (the race's
// fade-out, the fade-in, the end, the way out of a kept replay, the R's 1.28 s blink), the replay camera (the nearest replay
// post, 1500 units, a cut at the start and at every post change, none otherwise) and the kept replays' lifecycle (a
// numbered file per total, the file of a row that leaves the table deleted).
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include "KnockProps.h"
#include "S1Attract.h"
#include "S1File.h"
#include "S1Profile.h"
#include "S1Records.h"
#include "S1Replay.h"
#include "S1RaceGrid.h"

#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <string>
#include <vector>
#include <windows.h>

using namespace DirectX;

namespace
{
int g_checks = 0, g_failed = 0;

void Check(bool ok, const char* what, const std::string& detail = std::string())
{
    ++g_checks;
    if (!ok)
    {
        ++g_failed;
        std::printf("FAILED: %s %s\n", what, detail.c_str());
    }
}

std::wstring TempDir()
{
    wchar_t tmp[MAX_PATH];
    GetTempPathW(MAX_PATH, tmp);
    std::wstring d = std::wstring(tmp) + L"tse_s1_replay_test_" + std::to_wstring(GetCurrentProcessId());
    CreateDirectoryW(d.c_str(), nullptr);
    return d;
}

bool Exists(const std::wstring& f) { return GetFileAttributesW(f.c_str()) != INVALID_FILE_ATTRIBUTES; }

void WriteFixture(const std::wstring& path, const std::vector<uint8_t>& bytes)
{
    std::ofstream out(std::filesystem::path(path), std::ios::binary);
    out.write(reinterpret_cast<const char*>(bytes.data()), std::streamsize(bytes.size()));
    out.close();
    Check(bool(out), "the test fixture was written");
}

// An invented race: cars driving circles of their own, a contact now and then, a prop that falls.
S1Replay MakeRace(int frames, size_t cars)
{
    S1Replay r;
    r.header.track = 2;
    r.header.trackId = "test-track";
    r.header.trackFile = "TEST.scrm";
    r.header.trackBytes = 123456;
    r.header.carId = "test-car";
    r.header.cars = int(cars);
    r.header.playerSlot = int(cars) - 1;
    r.header.playerModel = 1;
    r.header.laps = 3;
    r.header.finished = true;
    r.header.position = 4;
    r.header.total = 98.76;
    r.header.bestLap = 31.5;
    r.header.overClock = -6.0 + (frames - 30) / 60.0;
    r.header.name = "ABC";
    for (int f = 0; f < frames; ++f)
    {
        const double clock = -6.0 + f / 60.0;
        Check(r.Begin(clock, std::max(0.0, clock), cars), "a frame begins");
        for (size_t k = 0; k < cars; ++k)
        {
            S1ReplayCar c;
            const float a = 0.01f * float(f) + 0.7f * float(k);
            c.pos[0] = 100.0f * std::cos(a) + float(k);
            c.pos[1] = 0.5f * std::sin(3.0f * a);
            c.pos[2] = 100.0f * std::sin(a);
            c.fwd[0] = -std::sin(a);
            c.fwd[2] = std::cos(a);
            c.right[0] = std::cos(a);
            c.right[2] = std::sin(a);
            c.up[1] = 1.0f;
            c.vel[0] = c.fwd[0] * 40.0f;
            c.vel[2] = c.fwd[2] * 40.0f;
            c.s = 3.3f * float(f);
            c.v = 40.0f + float(k);
            c.steer = 0.1f * std::sin(a);
            c.spinFront = -0.5f * float(f);
            c.spinRear = -0.52f * float(f);
            c.heave = 0.01f * std::sin(a * 7.0f);
            for (int i = 0; i < 4; ++i) c.wheelY[i] = 0.3f + 0.001f * float(i + f % 5);
            c.lean = 1.0f;
            c.path = uint32_t(k);
            c.flags = S1ReplayCar::kSprung | (f % 50 < 10 ? S1ReplayCar::kBraking : 0u) | (k + 1 == cars ? S1ReplayCar::kExternal : 0u);
            r.AddCar(c);
        }
        if (f % 97 == 3)
        {
            ContactEvent e;
            e.carA = uint32_t(f % cars);
            e.position = XMFLOAT3(1.0f, 2.0f, float(f));
            e.normal = XMFLOAT3(0, 0, 1);
            e.relSpeed = 3.5f;
            e.type = 1;
            r.AddContact(e);
        }
        if (f > 200 && f < 230)
        {
            S1ReplayProp p;
            p.index = 7;
            p.state = 1;
            p.axis[0] = 1.0f;
            p.angle = 0.05f * float(f - 200);
            r.AddProp(p);
        }
    }
    return r;
}

bool SameCar(const S1ReplayCar& a, const S1ReplayCar& b) { return std::memcmp(&a, &b, sizeof(S1ReplayCar)) == 0; }

void TestRecording()
{
    S1Replay r = MakeRace(600, 10);
    Check(!r.Empty() && r.Frames() == 600 && r.CarCount() == 10 && r.Complete(), "600 frames of 10 cars recorded");
    Check(std::fabs(r.Length() - 599.0 / 60.0) < 1e-9, "its length on the race clock");
    // A window drawing faster than 60 per second: the frames closer than 1/60 s are not recorded.
    Check(!r.Begin(r.LastClock() + 0.004, 10.0, 10), "a frame 4 ms after the last is not recorded");
    Check(!r.Begin(r.LastClock() + 0.02, 10.0, 9), "a frame of another car count is refused");
    Check(r.Frames() == 600, "nothing was added");
    // A frame left short (fewer cars than the race) is dropped.
    S1Replay s = MakeRace(10, 3);
    s.Begin(s.LastClock() + 1.0 / 60.0, 1.0, 3);
    S1ReplayCar c;
    s.AddCar(c);
    Check(!s.Complete(), "a frame left short is not complete");
    s.Begin(s.LastClock() + 2.0 / 60.0, 1.0, 3);
    Check(s.Frames() == 11, "the short frame is dropped by the next one", std::to_string(s.Frames()));
}

void TestPlayback()
{
    S1Replay r = MakeRace(240, 4);
    size_t a = 0, b = 0;
    float f = 0.0f;
    Check(!r.Locate(-7.0, a, b, f), "nothing before the first frame");
    Check(r.Locate(r.Frame(37).clock, a, b, f) && a == 37 && f == 0.0f, "a recorded clock is that frame exactly");
    const S1ReplayCar exact = S1Replay::Blend(r.Car(a, 2), r.Car(b, 2), f);
    Check(SameCar(exact, r.Car(37, 2)), "a recorded frame is drawn bit for bit");
    Check(r.Locate(0.5 * (r.Frame(40).clock + r.Frame(41).clock), a, b, f) && a == 40 && b == 41 && std::fabs(f - 0.5f) < 1e-4f,
          "between two frames: the share of the way");
    const S1ReplayCar mid = S1Replay::Blend(r.Car(40, 1), r.Car(41, 1), 0.5f);
    Check(std::fabs(mid.pos[0] - 0.5f * (r.Car(40, 1).pos[0] + r.Car(41, 1).pos[0])) < 1e-4f, "the place interpolated");
    const float len = std::sqrt(mid.fwd[0] * mid.fwd[0] + mid.fwd[1] * mid.fwd[1] + mid.fwd[2] * mid.fwd[2]);
    Check(std::fabs(len - 1.0f) < 1e-5f, "the axes stay unit vectors");
    Check(r.Locate(100.0, a, b, f) && a == 239 && b == 239, "after the last frame: the last");
    Check(r.SceneTime(-3.0) == 0.0 && std::fabs(r.SceneTime(r.Frame(100).clock) - r.Frame(100).sceneTime) < 1e-12,
          "the scene's time at a clock");
    Check(r.Frame(3).contacts == 1 && r.Contacts(3)[0].relSpeed == 3.5f, "a frame's contacts");
    Check(r.Frame(210).props == 1 && r.Props(210)[0].index == 7 && r.Frame(150).props == 0, "a frame's props");
}

void TestFile()
{
    const std::wstring dir = TempDir();
    const std::wstring path = dir + L"\\race.s1rp";
    S1Replay r = MakeRace(1800, 10); // 30 s
    r.header.difficulty = 'E' - 'A';
    std::string err;
    r.header.manual = true;
    S1Replay manual;
    const auto second = dir + L"\\manual.s1rp";
    Check(r.Save(second, &err) && manual.Load(second, &err) && manual.header.manual &&
          manual.header.playerModel == r.header.playerModel, "manual replay preserves its paint and model", err);
    std::filesystem::remove(second);
    r.header.manual = false;
    Check(r.Save(path, &err), "the replay is written", err);
    Check(r.savedBytes > 0 && r.savedBytes < r.RawBytes() / 2, "it is compressed to less than half",
          std::to_string(r.savedBytes) + " of " + std::to_string(r.RawBytes()));
    std::printf("replay file: %zu frames x %zu cars, raw %zu bytes, file %zu bytes (%.2f MB per minute)\n", r.Frames(), r.CarCount(),
                r.RawBytes(), r.savedBytes, double(r.savedBytes) / 1048576.0 / (r.Length() / 60.0));
    S1Replay q;
    Check(q.Load(path, &err), "it reads back", err);
    bool same = q.Frames() == r.Frames() && q.CarCount() == r.CarCount();
    for (size_t f = 0; same && f < r.Frames(); ++f)
    {
        same = std::memcmp(&q.Frame(f), &r.Frame(f), sizeof(S1ReplayFrame)) == 0;
        for (size_t k = 0; same && k < r.CarCount(); ++k) same = SameCar(q.Car(f, k), r.Car(f, k));
        for (uint32_t i = 0; same && i < r.Frame(f).contacts; ++i)
            same = std::memcmp(&q.Contacts(f)[i], &r.Contacts(f)[i], sizeof(ContactEvent)) == 0;
        for (uint32_t i = 0; same && i < r.Frame(f).props; ++i) same = std::memcmp(&q.Props(f)[i], &r.Props(f)[i], sizeof(S1ReplayProp)) == 0;
    }
    Check(same, "every frame, car, contact and prop bit for bit");
    const S1ReplayHeader& h = q.header;
    Check(h.difficulty == r.header.difficulty, "the kept difficulty survives a later profile change");
    const auto rivals = s1car::RivalGrid(size_t(h.cars), size_t(h.playerSlot), size_t(h.playerModel), char('A' + h.difficulty));
    Check(rivals.size() == size_t(h.cars), "one body per grid slot on the highest difficulty");
    for (size_t k = 0; k < rivals.size(); ++k)
        Check(rivals[k].model == size_t(k == size_t(h.playerSlot) ? h.playerModel : s1car::kSpecialModel) &&
              !rivals[k].alternate, "highest difficulty preserves the player and gives every rival the single-paint special");
    const auto duel = s1car::RivalGrid(2, 1, 0, 'E', true);
    Check(duel.size() == 2 && duel[0].model == s1car::kSpecialModel && !duel[0].alternate &&
          duel[1].model == 0 && duel[1].alternate, "the duel keeps the chosen manual");
    Check(s1car::RivalGrid(1, 0, 0, 'E').empty() && s1car::RivalGrid(10, 9, 0, 0).empty() &&
          s1car::RivalGrid(4, 4, 1, 'E').empty(), "solo ghosts, direct race and invalid slots keep the default roster");
    const auto middle = s1car::RivalGrid(4, 1, 0, 'A', true);
    Check(middle.size() == 4 && middle[0].model == 0 && !middle[0].alternate &&
              middle[1].model == 0 && middle[1].alternate && middle[2].model == 1 && !middle[2].alternate &&
              middle[3].model == 1 && middle[3].alternate, "deal opponents around the player's starting slot");
    Check(s1car::RivalGrid(2, 1, s1car::kSpecialModel, 'B', true).empty() &&
              s1car::RivalGrid(s1car::kFreshCars + 1, 0, 0, 'B').empty(), "reject impossible grids");
    for (size_t choice = 0; choice <= s1car::kFreshCars; ++choice)
    {
        const auto grid = s1car::RivalGrid(10, 9, choice / 2, 'C', choice % 2 != 0);
        bool ordered = grid.size() == 10;
        for (size_t k = 0; k < grid.size(); ++k)
        {
            const size_t entry = 2 * grid[k].model + size_t(grid[k].alternate);
            if (k == 9) ordered = ordered && entry == choice;
            else ordered = ordered && entry == (k < choice ? k : k + 1) && grid[k].model != s1car::kSpecialModel;
        }
        Check(ordered, "ordinary grid skips only the selected entry and excludes the special from opponents");
    }
    Check(h.track == 2 && h.trackId == "test-track" && h.trackFile == "TEST.scrm" && h.trackBytes == 123456 && h.carId == "test-car" &&
              h.cars == 10 && h.playerSlot == 9 && h.playerModel == 1 && h.laps == 3 && h.finished && h.position == 4 &&
              h.total == 98.76 && h.bestLap == 31.5 && h.overClock == r.header.overClock && h.name == "ABC",
          "the header reads back");
    S1ReplayHeader quick;
    Check(S1Replay::ReadHeader(path, quick, &err) && quick.total == 98.76, "the header alone", err);
    Check(S1Replay::ReadHeader(path, quick, &err, true), "the whole file checked", err);

    // Refusals: never a crash, always a message.
    bool read = false;
    const auto bytes = s1file::ReadAll(path, read);
    Check(read && bytes.size() > 40, "the replay is present before corruption");
    Check(read && bytes.size() > 8 && bytes[8] == 1 && q.header.MatchesProps(0, 0, 0) &&
              !q.header.MatchesProps(s1replay::kNormalProps, 1, 1) && q.Props(210)[0].offset.x == 0,
          "legacy recordings stay at version 1 with zero displacement");
    Check(q.Save(path, &err) && s1file::ReadAll(path, read) == bytes && !Exists(path + L".bak"),
          "a valid v1 loads and saves byte-identically without being moved aside");
    if (!read || bytes.size() <= 40) return;
    // The compressed block follows the variable header, four counts, two lengths and the checksum.
    s1file::Reader reader{bytes.data(), bytes.size(), 12};
    const size_t payload = 16 + reader.U32() + 4 * 4 + 2 * 8 + 4;
    std::vector<uint8_t> raw;
    Check(payload < bytes.size() && s1file::Inflate(bytes.data() + payload, bytes.size() - payload, 1u << 30, raw) ==
              savefile::State::Damaged && raw.capacity() == 0,
          "a forged output length is rejected before allocating the declared buffer");
    HANDLE lock = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
    Check(lock != INVALID_HANDLE_VALUE && q.LoadChecked(path, nullptr) == savefile::State::Unreadable && !r.Save(path),
          "an unreadable replay cannot be replaced");
    if (lock != INVALID_HANDLE_VALUE) CloseHandle(lock);
    Check(s1file::ReadAll(path, read) == bytes && !Exists(path + L".bak"), "the unreadable file stayed in place");
    struct Spoil
    {
        const char* what;
        size_t at;
        uint8_t value;
        bool truncate;
        bool headerSees;
    } spoils[] = {{"another format", 0, 'X', false, true},
                  {"an older version", 8, 0, false, true},
                  {"a newer version", 8, 2, false, true},
                  {"a damaged header", 16, 0xFF, false, false},
                  {"a damaged byte of the data", bytes.size() - 40, 0x5A, false, false},
                  {"a truncated file", bytes.size() / 2, 0, true, true}};
    for (const Spoil& s : spoils)
    {
        std::vector<uint8_t> b = bytes;
        if (s.truncate) b.resize(s.at);
        else if (s.at < b.size()) b[s.at] ^= (s.value ? s.value : 0x01);
        if (std::string(s.what) == "an older version") b[8] = 0;
        WriteFixture(path, b);
        S1Replay bad;
        err.clear();
        Check(!bad.Load(path, &err) && !err.empty() && bad.Empty(), s.what, "was read");
        S1ReplayHeader hh;
        if (s.headerSees) Check(!S1Replay::ReadHeader(path, hh, &err), s.what, "passed the header check");
        Check(!S1Replay::ReadHeader(path, hh, &err, true), s.what, "passed the full check");
    }
    // Not a file at all, an empty one, random bytes.
    DeleteFileW(path.c_str());
    S1Replay none;
    Check(!none.Load(path, &err), "a missing file");
    const std::wstring backup = path + L".bak";
    Check(r.Save(path) && none.Load(path) && !Exists(backup), "a missing replay starts fresh");
    std::filesystem::resize_file(path, 0);
    Check(!none.Load(path, &err), "an empty file");
    Check(r.Save(path) && none.Load(path) && Exists(backup) && std::filesystem::file_size(backup) == 0,
          "the empty replay is backed up");
    DeleteFileW(backup.c_str());
    auto future = bytes;
    future.resize(12);
    future[8] = s1replay::kVersion + 1;
    WriteFixture(path, future);
    Check(!r.Save(path) && s1file::ReadAll(path, read) == future && !Exists(backup),
          "a newer replay header prevents replacement even without a prior load");
    auto damaged = bytes;
    damaged[bytes.size() - 40] ^= 0x5A;
    WriteFixture(path, damaged);
    Check(S1Replay::ReadHeader(path, quick) && !none.Load(path) && r.Save(path) && none.Load(path) &&
              s1file::ReadAll(backup, read) == damaged,
          "the damaged payload with a readable header is backed up");
    Check(r.Save(path) && !Exists(backup + L".1"), "ordinary saves make no further backups");
    DeleteFileW(backup.c_str());
    std::vector<uint8_t> noise(5000);
    for (size_t i = 0; i < noise.size(); ++i) noise[i] = uint8_t(i * 2654435761u >> 13);
    WriteFixture(path, noise);
    Check(!none.Load(path, &err), "random bytes");
    DeleteFileW(path.c_str());
    S1Replay empty;
    Check(!empty.Save(path, &err), "nothing recorded: no file");
}

// Damage the final prop's displacement while keeping the compressed block and
// checksum valid, so rejection tests the pose validator itself.
bool CorruptOffset(std::vector<uint8_t>& file, size_t counts)
{
    s1file::Reader reader{file.data(), file.size(), counts};
    const size_t frames = reader.U32(), cars = reader.U32();
    reader.at += 8; // contacts and props
    const size_t expected = size_t(reader.U64());
    const size_t payload = reader.at + 12; // packed size and checksum
    std::vector<uint8_t> raw;
    if (s1file::Inflate(file.data() + payload, file.size() - payload, expected, raw) != savefile::State::Valid) return false;
    const float bad = std::numeric_limits<float>::infinity();
    std::memcpy(raw.data() + raw.size() - sizeof(bad), &bad, sizeof(bad));

    COMPRESSOR_HANDLE c = nullptr;
    if (!CreateCompressor(COMPRESS_ALGORITHM_XPRESS_HUFF, nullptr, &c)) return false;
    std::vector<uint8_t> packed(raw.size() + 1024);
    SIZE_T got = 0;
    const BOOL ok = Compress(c, raw.data(), raw.size(), packed.data(), packed.size(), &got);
    CloseCompressor(c);
    if (!ok) return false;
    const size_t frameBytes = frames * sizeof(S1ReplayFrame), stride = cars * sizeof(S1ReplayCar);
    s1file::Unpack(raw.data(), frameBytes, sizeof(S1ReplayFrame) / 4);
    s1file::Unpack(raw.data() + frameBytes, frames * stride, stride / 4);
    s1file::Writer out;
    out.Raw(file.data(), reader.at);
    out.U64(got);
    out.U32(s1file::Crc32(raw.data(), raw.size()));
    out.Raw(packed.data(), got);
    file.swap(out.b);
    return true;
}

void TestLayoutProps()
{
    const auto path = TempDir() + L"\\layout.s1rp";
    S1Replay race = MakeRace(2, 1);
    // Some tracks have no supported placements. The replacement choice must still survive a round trip.
    const KnockProps empty;
    const auto normal = s1replay::PropSignature(empty, s1replay::kNormalProps);
    Check(normal == 14695981039346656037ull && s1replay::PropSignature(empty, s1replay::kCarnageProps) == normal &&
              s1replay::PropSignature(empty, s1replay::kSlalomProps) == normal, "original fingerprints unchanged");
    Check(s1replay::NormalPropLayout(0) == s1replay::kNormalProps && !s1replay::NormalPropLayout(3) &&
              !s1replay::PropSet(s1replay::kCarnageProps) && !s1replay::PropSet(s1replay::kSlalomProps),
          "only ordinary layouts can select a replacement column");
    for (unsigned choice : {1u, 2u})
    {
        const auto id = s1replay::NormalPropLayout(choice);
        const auto other = s1replay::NormalPropLayout(3 - choice);
        const auto signature = s1replay::PropSignature(empty, id);
        const auto different = s1replay::PropSignature(empty, other);
        race.header.manual = choice == 2;
        race.header.propLayout = id;
        race.header.propSignature = signature;
        S1Replay loaded;
        S1ReplayHeader header;
        Check(signature != normal && signature != different && race.Save(path) && S1Replay::ReadHeader(path, header) &&
                  header.manual == race.header.manual &&
                  s1replay::PropSet(header.propLayout) == choice && loaded.Load(path) &&
                  loaded.header.MatchesProps(id, 0, signature) && !loaded.header.MatchesProps(id, 0, different) &&
                  !loaded.header.MatchesProps(other, 0, signature) &&
                  !loaded.header.MatchesProps(s1replay::kNormalProps, 0, signature),
              "replacement layout, fingerprint and column agree on reload");
    }
    race.header.propLayout = s1replay::kSlalomProps;
    race.header.manual = false;
    race.header.propCount = 5;
    race.header.propSignature = 0x1234567887654321ull;
    S1ReplayHeader untouched;
    Check(race.Save(path) && S1Replay::ReadHeader(path, untouched, nullptr, true) &&
              untouched.MatchesProps(s1replay::kSlalomProps, 5, race.header.propSignature),
          "a layout with no hits still identifies its standing props");
    race.header.propLayout = 99;
    Check(!race.Save(path) && !race.header.MatchesProps(99, 5, race.header.propSignature), "unknown layout refused");
    race.header.propLayout = s1replay::kSlalomProps;
    S1ReplayProp seen;
    seen.index = 4;
    const XMFLOAT3 axis(0, 0, 1), firstOffset(0.125f, 0.25f, -0.5f), lastOffset(-1.25f, 2.75f, 5);
    const float spin = 6.0f * XM_2PI + 0.75f;
    auto append = [&](const XMFLOAT3& offset) {
        Check(race.Begin(race.LastClock() + 0.05, 0.0, 1), "begin a prop frame");
        race.AddCar(S1ReplayCar{});
        if (seen.Update(1, axis, spin, offset)) race.AddProp(seen);
    };
    append(firstOffset);
    append(firstOffset);
    append(lastOffset);
    Check(race.Frame(2).props == 1 && race.Frame(3).props == 0 && race.Frame(4).props == 1,
          "a displacement alone records a new pose and a repeated frame does not");
    std::string err;
    Check(race.Save(path, &err), "save translated props", err);
    S1ReplayHeader quick;
    Check(S1Replay::ReadHeader(path, quick, &err) && quick.MatchesProps(s1replay::kSlalomProps, 5, race.header.propSignature),
          "the header identifies a kept replay before the scene is built", err);
    Check(!quick.MatchesProps(0, 0, 0) && !quick.MatchesProps(s1replay::kNormalProps, 5, quick.propSignature) &&
              !quick.MatchesProps(quick.propLayout, 6, quick.propSignature) && !quick.MatchesProps(quick.propLayout, 5, 1),
          "missing, different, resized or reordered layouts cannot receive the recorded poses");
    S1Replay replay;
    Check(replay.Load(path, &err), "load translated poses", err);
    if (replay.Frames() != 5) return;
    Check(replay.Props(4)[0].angle == spin && !std::memcmp(&replay.Props(4)[0], &seen, sizeof(seen)),
          "multiple turns and every world displacement component survive a round trip");

    long long shown = -1;
    S1ReplayProp pose;
    int resets = 0, updates = 0;
    auto seek = [&](size_t i) {
        replay.ApplyEvents(i, shown, [&] { pose = {}; ++resets; }, [](const ContactEvent&) {},
                           [&](const S1ReplayProp& p) { pose = p; ++updates; });
    };
    seek(4);
    Check(resets == 1 && updates == 2 && !std::memcmp(&pose, &seen, sizeof(seen)), "skipping frames applies both moves");
    seek(4);
    Check(updates == 2 && resets == 1, "holding the frame does not apply the translations twice");
    seek(3);
    Check(resets == 2 && updates == 3 && !std::memcmp(&pose.offset, &firstOffset, sizeof(firstOffset)), "rewind restores the earlier move");
    seek(0);
    Check(resets == 3 && updates == 3 && pose.state == 0 && pose.angle == 0 &&
              pose.offset.x == 0 && pose.offset.y == 0 && pose.offset.z == 0, "rewind before first hit restores standing pose");
    seek(4);
    Check(updates == 5 && !std::memcmp(&pose, &seen, sizeof(seen)), "playing forward again restores the final world offset");

    bool read = false;
    const auto bytes = s1file::ReadAll(path, read);
    Check(read && bytes[8] == 2 && replay.Save(path) && !Exists(path + L".bak"), "v2 saves over a valid v2");
    if (!read) return;
    s1file::Reader reader{bytes.data(), bytes.size(), 12};
    const size_t size = reader.U32();
    const size_t end = 16 + size;
    auto corrupt = bytes;
    corrupt[end - 5] ^= 1;
    WriteFixture(path, corrupt);
    Check(!S1Replay::ReadHeader(path, quick, &err), "header check covers the layout signature");

    // A caller can forge compatible checksums. Check the index against the actual recorded count.
    corrupt = bytes;
    const uint32_t count = 4;
    std::memcpy(corrupt.data() + end - 16, &count, sizeof(count));
    const auto crc = s1file::Crc32(corrupt.data() + 16, size - 4);
    std::memcpy(corrupt.data() + end - 4, &crc, sizeof(crc));
    WriteFixture(path, corrupt);
    Check(S1Replay::ReadHeader(path, quick) && !replay.Load(path, &err) && replay.Empty(), "out-of-range prop index refused");

    corrupt = bytes;
    Check(CorruptOffset(corrupt, end), "build a valid compressed block with an infinite displacement");
    WriteFixture(path, corrupt);
    Check(S1Replay::ReadHeader(path, quick) && !replay.Load(path, &err) && replay.Empty() &&
              err.find("frames") != std::string::npos, "nonfinite displacement rejected after the checksum passes");

    WriteFixture(path, bytes);
    append(XMFLOAT3(0, std::numeric_limits<float>::quiet_NaN(), 0));
    Check(!race.Save(path) && s1file::ReadAll(path, read) == bytes, "never save a nonfinite offset over a valid replay");
    race.Clear();
    Check(race.header.propLayout == 0 && race.header.propSignature == 0 && race.header.propCount == 0, "clear removes layout");
    S1Replay legacy = MakeRace(3, 1);
    Check(legacy.Save(path) && replay.Load(path) && !replay.header.propLayout && !Exists(path + L".bak"),
          "a legacy race may replace a v2 without a spurious damaged-file backup");
    DeleteFileW(path.c_str());
}

void TestRun()
{
    // The fade and black hold precede the replay only after a race.
    S1ReplayRun run;
    Check(!run.Active() && run.Level() == 1.0f, "no replay at first");
    run.AfterRace(-6.0, 4.0);
    Check(run.GetPhase() == S1ReplayRun::Phase::FadeOut && run.Level() == 1.0f && !run.Shows(), "the race's picture fades out first");
    bool started = false;
    int frames = 0;
    while (!started && frames < 100)
    {
        started = run.Advance(1.0 / 60.0);
        ++frames;
        if (frames == 15) Check(std::fabs(run.Level() - 0.5f) < 0.02f, "half way through the fade-out");
        if (frames >= 30 && frames < 36)
            Check(run.Active() && !run.Shows() && run.Level() == 0.0f && run.Time() == 0.0 &&
                  run.Clock() == -6.0 && !run.MarkLit(0.0) && !run.Leave(), "stopped at black before the replay");
    }
    Check(started && frames == 36, "the replay starts after the fade and 0.1 s of black", std::to_string(frames));
    Check(run.Shows() && run.Clock() == -6.0 && run.Level() == 0.0f, "from the race's first frame, black");
    for (int i = 0; i < 15; ++i) run.Advance(1.0 / 60.0);
    Check(std::fabs(run.Level() - 0.5f) < 0.02f, "fading in over 0.5 s");
    Check(std::fabs(run.Clock() - (-6.0 + 15.0 / 60.0)) < 1e-9, "its clock runs on the race's");
    // The R blinks independently of the recording, including when a kept replay starts in the dark half.
    S1ReplayRun mark;
    mark.Kept(0.0, 100.0);
    int changes = 0;
    bool lit = mark.MarkLit(0.0);
    Check(mark.Shows() && lit && !mark.MarkLit(1.28) && mark.MarkLit(2.56), "the R follows application time");
    mark.Kept(-6.0, 100.0);
    Check(!mark.MarkLit(1.9) && mark.Time() == 0.0 && mark.Clock() == -6.0, "starting playback keeps the blink phase");
    double lastChange = 0.0;
    double halves = 0.0;
    for (int i = 1; i <= 60 * 20; ++i)
    {
        mark.Advance(1.0 / 60.0);
        const bool current = mark.MarkLit(i / 60.0);
        if (current != lit)
        {
            ++changes;
            halves = mark.Time() - lastChange;
            lastChange = mark.Time();
            lit = current;
        }
    }
    Check(changes == 15 && std::fabs(halves - 1.28) < 0.02, "the R blinks every 1.28 s", std::to_string(changes));
    // The end, and a kept replay's way out.
    S1ReplayRun kept;
    kept.Kept(-6.0, -5.0);
    for (int i = 0; i < 61; ++i) kept.Advance(1.0 / 60.0);
    Check(kept.GetPhase() == S1ReplayRun::Phase::Over && kept.Clock() == -5.0 && kept.Shows(), "it stops on its last frame");
    Check(kept.Leave(), "its end leaves it (as ESC)");
    Check(!kept.Leave(), "once");
    for (int i = 0; i < 19; ++i) kept.Advance(1.0 / 60.0);
    Check(kept.Level() == 1.0f, "still for 0.33 s");
    for (int i = 0; i < 15; ++i) kept.Advance(1.0 / 60.0);
    Check(kept.Level() < 0.6f && kept.Level() > 0.4f, "then fading out", std::to_string(kept.Level()));
    for (int i = 0; i < 16; ++i) kept.Advance(1.0 / 60.0);
    Check(kept.GetPhase() == S1ReplayRun::Phase::Left && kept.Level() == 0.0f, "left after 0.33 + 0.5 s");
    S1ReplayRun esc;
    esc.AfterRace(0.0, 10.0);
    Check(!esc.Leave(), "no way out during the race's fade-out");
    Check(!esc.Advance(0.57) && esc.Level() == 0.0f && !esc.Advance(0.0) && !esc.Shows(), "pause during black");
    Check(esc.Advance(0.03) && esc.Shows() && esc.Clock() == 0.0, "fractional steps end at the same playback boundary");

    // Interrupt a kept recording halfway through the fade-in, before its final frame.
    S1ReplayRun interrupted;
    interrupted.Kept(-2.0, 18.0);
    interrupted.Advance(s1replay::kFadeIn * 0.5);
    const double heldClock = interrupted.Clock(), heldTime = interrupted.Time();
    const float heldLevel = interrupted.Level();
    Check(heldLevel == 0.5f && interrupted.Leave() && !interrupted.Leave(), "one exit during the fade-in");
    interrupted.Advance(s1replay::kLeaveDelay);
    Check(interrupted.Level() == heldLevel && interrupted.Clock() == heldClock && interrupted.Time() == heldTime,
          "the leave delay keeps the partially lit frame and both playback clocks still");
    interrupted.Advance(0.5 * s1replay::kLeaveFade);
    Check(std::fabs(interrupted.Level() - 0.25f) < 1e-6f && interrupted.Clock() == heldClock,
          "leaving fades from the interrupted level without flashing back to full brightness");
    interrupted.Advance(0.5 * s1replay::kLeaveFade);
    Check(interrupted.GetPhase() == S1ReplayRun::Phase::Left && interrupted.Level() == 0.0f,
          "the interrupted recording leaves on time");
    interrupted.Kept(2.0, 5.0);
    Check(interrupted.Clock() == 2.0 && interrupted.Time() == 0.0 && interrupted.Level() == 0.0f &&
          !interrupted.MarkLit(1.9) && interrupted.MarkLit(2.7), "a second kept recording resets only its local clocks");
}

void TestCamera()
{
    // Posts every 100 m beside a straight road along +z; a car driving along it.
    std::vector<S1CameraPost> posts;
    for (int i = 0; i < 20; ++i)
    {
        S1CameraPost p;
        p.id = i;
        p.pos = XMFLOAT3(12.0f, 4.0f, 100.0f * float(i));
        posts.push_back(p);
    }
    S1ReplayCamera cam;
    cam.Reset(posts);
    Check(cam.Ready(), "the camera is ready with posts");
    int cuts = 0, starts = 0, wrong = 0, away = 0, postChanges = 0, last = -1;
    for (int i = 0; i < 60 * 40; ++i)
    {
        const XMFLOAT3 car(0.0f, 0.0f, 30.0f + 40.0f * float(i) / 60.0f);
        const S1AttractShot& s = cam.Update(car, i == 0 || i == 600);
        if (s.cut && std::string(s.why) == "start") ++starts;
        if (s.cut) ++cuts;
        if (last >= 0 && s.post != last)
        {
            ++postChanges;
            if (!s.cut) ++wrong;
        }
        if (last >= 0 && s.post == last && s.cut && i != 600) ++wrong;
        last = s.post;
        // The nearest post in plan, 1500 units from the car toward it.
        int best = 0;
        for (size_t p = 1; p < posts.size(); ++p)
            if (std::hypot(posts[p].pos.x - car.x, posts[p].pos.z - car.z) < std::hypot(posts[size_t(best)].pos.x - car.x, posts[size_t(best)].pos.z - car.z))
                best = int(p);
        if (s.post != best) ++wrong;
        const float d = std::sqrt((s.eye.x - car.x) * (s.eye.x - car.x) + (s.eye.y - car.y) * (s.eye.y - car.y) + (s.eye.z - car.z) * (s.eye.z - car.z));
        if (std::fabs(d - s1end::kEndReach) > 1e-3f) ++away;
    }
    Check(starts == 2 && wrong == 0 && away == 0 && postChanges > 10 && cuts == postChanges + 2,
          "every post change a cut, the starts cuts, none otherwise, 1500 units from the car",
          std::to_string(cuts) + " cuts, " + std::to_string(postChanges) + " post changes, " + std::to_string(wrong) + " wrong, " +
              std::to_string(away) + " away");
    Check(cam.Cuts() == postChanges, "its count of post changes");
}

void TestKept()
{
    const std::wstring dir = TempDir();
    const std::wstring last = s1kept::LastFile(dir);
    Check(s1kept::FileName(L"C:\\x", 3, 2) == L"C:\\x\\s1_replay_t3_2.s1rp", "the numbered file's name");
    const int none[5] = {0, 0, 0, 0, 0};
    const int some[5] = {1, 3, 0, 2, 0};
    Check(s1kept::FreeNumber(none) == 1 && s1kept::FreeNumber(some) == 4, "the first free number");
    for (int n = 1; n <= 8; ++n) DeleteFileW(s1kept::FileName(dir, 1, n).c_str());
    S1Replay r = MakeRace(30, 2);
    std::string err;
    r.header.track = 12;
    S1TrackRecords other;
    Check(r.Save(last, &err) && !s1kept::Keep(dir, 6, other, 0, none, last),
          "the paired courses cannot take each other's replay", err);
    S1Replay reverse;
    Check(reverse.Load(last, &err) && reverse.header.track == 12, "last reversed layout round trip", err);
    r.header.track = 1;
    Check(r.Save(last, &err), "the race's replay written", err);
    // Six races: each total enters the table; the sixth pushes the slowest out with its file.
    S1TrackRecords rec;
    const double totals[6] = {300.0, 250.0, 280.0, 260.0, 240.0, 270.0};
    for (int i = 0; i < 6; ++i)
    {
        int before[5];
        for (int k = 0; k < 5; ++k) before[k] = rec.totals[k].replay;
        S1RaceResult race;
        race.finished = true;
        race.laps = 3;
        race.total = totals[i];
        race.bestLap = 80.0;
        int lapRow = -1, totalRow = -1;
        S1EnterResult(rec, race, "ABC", &lapRow, &totalRow);
        const int kept = s1kept::Keep(dir, 1, rec, totalRow, before, last);
        Check(totalRow >= 0 && kept > 0 && rec.totals[totalRow].replay == kept && Exists(s1kept::FileName(dir, 1, kept)),
              "a total that enters keeps its replay", std::to_string(i));
        if (i == 5) Check(Exists(s1kept::FileName(dir, 1, before[4])), "the displaced file survives until the profile commits");
        s1kept::Prune(dir, 1, rec, before);
    }
    int files = 0, linked = 0;
    for (int n = 1; n <= 8; ++n) files += Exists(s1kept::FileName(dir, 1, n)) ? 1 : 0;
    for (int k = 0; k < 5; ++k) linked += rec.totals[k].replay > 0 ? 1 : 0;
    Check(files == 5 && linked == 5, "five rows, five files: the row that left took its file", std::to_string(files));
    // A slower total than every row: nothing kept, nothing deleted.
    int before[5];
    for (int k = 0; k < 5; ++k) before[k] = rec.totals[k].replay;
    S1RaceResult slow;
    slow.finished = true;
    slow.laps = 3;
    slow.total = 999.0;
    int lapRow = -1, totalRow = -1;
    S1EnterResult(rec, slow, "ABC", &lapRow, &totalRow);
    Check(totalRow < 0 && s1kept::Keep(dir, 1, rec, totalRow, before, last) == 0, "a slow total keeps nothing");
    files = 0;
    for (int n = 1; n <= 8; ++n) files += Exists(s1kept::FileName(dir, 1, n)) ? 1 : 0;
    Check(files == 5, "and deletes nothing");
    // Without the race's replay file: the row has no R.
    DeleteFileW(last.c_str());
    for (int k = 0; k < 5; ++k) before[k] = rec.totals[k].replay;
    S1RaceResult fast;
    fast.finished = true;
    fast.laps = 3;
    fast.total = 100.0;
    S1EnterResult(rec, fast, "ABC", &lapRow, &totalRow);
    Check(totalRow == 0 && s1kept::Keep(dir, 1, rec, totalRow, before, last) == 0 && rec.totals[0].replay == 0,
          "no replay recorded: no R");
    Check(Exists(s1kept::FileName(dir, 1, before[4])), "no deletion before the profile commits even with a missing replay");
    s1kept::Prune(dir, 1, rec, before);
    files = 0;
    for (int n = 1; n <= 8; ++n) files += Exists(s1kept::FileName(dir, 1, n)) ? 1 : 0;
    Check(files == 4, "the row pushed out still takes its file", std::to_string(files));
    for (int n = 1; n <= 8; ++n) DeleteFileW(s1kept::FileName(dir, 1, n).c_str());
    RemoveDirectoryW(dir.c_str());
}

void TestKeptProtection()
{
    const std::wstring dir = TempDir();
    const std::wstring last = s1kept::LastFile(dir);
    const auto slot = [&](int n) { return s1kept::FileName(dir, 2, n); };
    Check(MakeRace(30, 2).Save(last), "the latest race is available");
    bool read = false;
    const auto original = s1file::ReadAll(last, read);
    if (!read || original.size() <= 40) return;
    auto future = original, damaged = original;
    future[8] = s1replay::kVersion + 1;
    damaged.resize(damaged.size() / 2);
    WriteFixture(slot(1), future);
    WriteFixture(slot(2), original);
    WriteFixture(slot(3), damaged);
    S1TrackRecords records;
    const int none[5] = {};
    Check(s1kept::Keep(dir, 2, records, 0, none, last) == 3 && records.totals[0].replay == 3 &&
              s1file::ReadAll(slot(1), read) == future && s1file::ReadAll(slot(2), read) == original &&
              s1file::ReadAll(slot(3) + L".bak", read) == damaged && s1file::ReadAll(slot(3), read) == original,
          "keeping a replay skips newer and unlinked recordings and backs up a damaged slot");
    WriteFixture(slot(4), damaged);
    const int dropped[5] = {1, 2, 3, 4};
    s1kept::Prune(dir, 2, records, dropped);
    Check(s1file::ReadAll(slot(1), read) == future && !Exists(slot(2)) && Exists(slot(3)) &&
              s1file::ReadAll(slot(4) + L".bak", read) == damaged,
          "dropping rows preserves newer and damaged files and retires only their valid old recordings");
    for (int n = 1; n <= 4; ++n)
    {
        DeleteFileW(slot(n).c_str());
        DeleteFileW((slot(n) + L".bak").c_str());
    }
    DeleteFileW(last.c_str());
    RemoveDirectoryW(dir.c_str());
}

// A profile of increment 5b (its records' rows carry no replay: 0) reads and writes back unchanged; a row's replay number
// survives the round trip.
void TestProfile()
{
    S1Profile old;
    old.name = "XYZ";
    S1RaceResult race;
    race.finished = true;
    race.laps = 3;
    race.total = 111.25;
    race.bestLap = 36.5;
    S1EnterResult(old.Records(1), race, old.name);
    const std::string text = old.ToJson();
    Check(text.find("\"replay\": 0") != std::string::npos, "a 5b profile's totals carry replay 0", text.substr(0, 200));
    S1Profile read;
    Check(read.FromJson(text), "a 5b profile reads");
    Check(read.ToJson() == text, "and writes back unchanged");
    Check(read.Records(1).totals[0].replay == 0 && read.Records(1).totals[0].time == 111.25, "its rows, no R");
    read.Records(1).totals[0].replay = 3;
    S1Profile again;
    Check(again.FromJson(read.ToJson()) && again.Records(1).totals[0].replay == 3, "a row's replay number kept");
}
} // namespace

int main()
{
    std::setvbuf(stdout, nullptr, _IONBF, 0); // every line out at once (a crash keeps what came before it)
    const struct
    {
        const char* name;
        void (*run)();
    } tests[] = {{"recording", TestRecording}, {"playback", TestPlayback}, {"file", TestFile}, {"layout props", TestLayoutProps}, {"run", TestRun},
                 {"camera", TestCamera},       {"kept", TestKept},         {"protection", TestKeptProtection},
                 {"profile", TestProfile}};
    for (const auto& t : tests)
    {
        std::printf("-- %s\n", t.name);
        t.run();
    }
    std::printf("%d checks, %d failed\n", g_checks, g_failed);
    return g_failed ? 1 : 0;
}
