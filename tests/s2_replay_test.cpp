// Invented engine poses and pack bytes only. No installation or player profile.
#include "S2Replay.h"
#include "S1File.h"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <limits>

namespace fs = std::filesystem;
using namespace s2replay;
using Args = std::vector<std::wstring>;

#define CHECK(expr) do { if (!(expr)) { \
    std::fprintf(stderr, "S2 replay test failed at line %d: %s\n", __LINE__, #expr); return false; \
} } while (0)

static std::string Bytes(const fs::path& path)
{
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

static bool Writable(const std::wstring& file)
{
    const HANDLE handle = CreateFileW(file.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr,
                                      OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (handle == INVALID_HANDLE_VALUE) return false;
    CloseHandle(handle);
    return true;
}

static S1Replay Example(int frames)
{
    S1Replay poses;
    for (int i = 0; i < frames; ++i)
    {
        const double clock = (i - 3) / 60.0;
        if (!poses.Begin(clock, std::max(0.0, clock), 2)) return {};
        for (int k = 0; k < 2; ++k)
        {
            S1ReplayCar c;
            c.fwd[2] = c.up[1] = c.right[0] = 1;
            c.pos[0] = float(i) + 10.25f * k;
            c.steer = 0.125f * k;
            c.path = k;
            c.wheelY[2] = 0.125f;
            c.flags = S1ReplayCar::kSprung;
            poses.AddCar(c);
        }
        if (i == 4)
        {
            ContactEvent event;
            event.carA = 1;
            event.carB = 0;
            event.normal.x = 1.0f;
            event.impulse = 2.5f;
            poses.AddContact(event);
            event.carB = UINT32_MAX;
            event.type = 1;
            poses.AddContact(event);
            event.type = 2;
            poses.AddContact(event);
            event.carB = 0;
            poses.AddContact(event);
            S1ReplayProp prop;
            prop.state = 1;
            prop.offset.z = 1.75f;
            poses.AddProp(prop);
        }
    }
    return poses;
}

static bool Test(const fs::path& folder)
{
    const auto pack = (folder / "test.scrm").wstring();
    const auto file = (folder / "sample.s2rp").wstring();
    const auto broken = (folder / "broken.s2rp").wstring();
    const auto records = folder / "records.json";
    std::ofstream(records) << "unrelated sentinel";
    std::ofstream(fs::path(pack)) << "test pack A";
    const auto sample = Example(11);
    const Identity owner{3, 1, 2, sample.LastClock()};
    std::string error;
    CHECK(!SaveNew(records.wstring(), pack, owner, sample, error));
    CHECK(!SaveNew(file, pack, owner, S1Replay{}, error) && !fs::exists(file));
    CHECK(SaveNew(file, pack, owner, sample, error) && error.empty());
    const auto valid = Bytes(file);
    CHECK(!valid.empty() && !SaveNew(file, pack, owner, sample, error) && Bytes(file) == valid);
    Recording parsed;
    CHECK(Open(file, pack, parsed, error) && error.empty() && Same(sample, parsed.poses));
    CHECK(parsed.player.model == 3 && parsed.player.slot == 1 && parsed.player.laps == 2);
    CHECK(parsed.poses.Car(0, 1).pos[0] == 10.25f && parsed.poses.Car(10, 1).pos[0] == 20.25f);
    CHECK(parsed.poses.Contacts(4)->impulse == 2.5f && parsed.poses.Props(4)->offset.z == 1.75f);
    CHECK(Open(file, pack, parsed, error) && Same(sample, parsed.poses));
    std::ofstream(fs::path(pack)) << "test pack B";
    CHECK(!Open(file, pack, parsed, error) && parsed.poses.Empty() && !error.empty());
    std::ofstream(fs::path(pack)) << "test pack A";

    auto reject = [&](std::string bytes, bool recalculate) {
        if (recalculate)
        {
            const auto crc = s1file::Crc32(reinterpret_cast<const uint8_t*>(bytes.data()), bytes.size() - 4);
            std::memcpy(bytes.data() + bytes.size() - 4, &crc, 4);
        }
        std::ofstream(fs::path(broken), std::ios::binary) << bytes;
        error.clear();
        return !Open(broken, pack, parsed, error) && parsed.poses.Empty() && !error.empty() && Bytes(broken) == bytes;
    };
    CHECK(reject(valid.substr(0, 5), false));
    CHECK(reject(valid.substr(0, valid.size() - 1), false));
    CHECK(reject(valid + "extra", true));
    auto change = [&](size_t offset, const auto& value, bool crc = true) {
        auto bytes = valid;
        std::memcpy(bytes.data() + offset, &value, sizeof(value));
        return reject(bytes, crc);
    };
    // These are byte offsets in the new developer format, including a valid CRC for structural tests.
    constexpr size_t firstFrame = 72;
    constexpr size_t firstCar = firstFrame + sizeof(S1ReplayFrame);
    CHECK(change(0, uint32_t(0)) && change(8, uint32_t(77)));
    CHECK(change(44, uint32_t(42)) && change(48, uint32_t(2)) && change(52, uint32_t(0)));
    CHECK(change(56, 32.0) && change(64, uint32_t(0)) && change(68, UINT32_MAX));
    CHECK(change(firstFrame, 1.25) && change(firstFrame + 8, 1.0));
    CHECK(change(firstFrame + 20, UINT32_MAX));
    CHECK(change(firstCar, std::numeric_limits<float>::quiet_NaN()));
    CHECK(change(firstCar + offsetof(S1ReplayCar, path), UINT32_MAX));
    CHECK(change(firstCar + offsetof(S1ReplayCar, flags), UINT32_MAX));
    const float parallel[] = {1, 0, 0}, coplanar[] = {0.6f, 0, 0.8f};
    CHECK(change(firstCar + offsetof(S1ReplayCar, up), parallel));
    CHECK(change(firstCar + offsetof(S1ReplayCar, up), coplanar));
    constexpr size_t event = firstFrame + 5 * (sizeof(S1ReplayFrame) + 2 * sizeof(S1ReplayCar));
    CHECK(change(event + offsetof(ContactEvent, carB), uint32_t(1))); // self-contact
    CHECK(change(event + offsetof(ContactEvent, type), uint32_t(1))); // two cars labelled as a wall impact
    CHECK(change(event + sizeof(ContactEvent) + offsetof(ContactEvent, type), uint32_t(0)));
    CHECK(change(event + 3 * sizeof(ContactEvent) + offsetof(ContactEvent, carB), uint32_t(1)));
    CHECK(change(firstCar, 104.25f, false));
    CHECK(!S1Replay::ReadHeader(file, parsed.poses.header));

    Request request;
    const Args base{L"--track", pack, L"--s2-replay", file};
    auto command = [&](const Args& extra) {
        Args args = base;
        args.insert(args.end(), extra.begin(), extra.end());
        return Prepare(args, request, error);
    };
    auto refused = [&] {
        return !error.empty() && !request.packGuard && request.playback.poses.Empty() &&
               !request.verify && request.args.empty() && request.output.empty() && Writable(pack);
    };
    CHECK(command({L"--verify-s2-replay"}) && request.verify && Same(sample, request.playback.poses));
    CHECK(error.empty() && !Writable(pack));
    CHECK(!command({L"--verify-s2-replay", L"--player-slot", L"0"}) && refused());
    CHECK(!command({L"--frames", L"12"}) && refused());
    CHECK(!Prepare({L"--track", pack, L"--s2-replay", broken}, request, error) && refused());
    CHECK(command({L"--frames", L"1"}) && error.empty() && !Writable(pack));
    CHECK(request.playback.poses.Car(0, 1).pos[0] == 10.25f);
    CHECK(command({L"--player-car", L"3", L"--player-slot", L"1", L"--frames", L"11"}) && !request.verify);
    CHECK(request.playback.poses.Car(10, 1).pos[0] == 20.25f);
    CHECK(!command({L"--player-slot", L"0"}) && !command({L"--player-car", L"4"}));
    CHECK(!command({L"--laps", L"1"}) && !command({L"--opponents", L"9"}));
    CHECK(!command({L"--player"}) && !command({L"--host", L"1"}) && !command({L"--frames", L"12"}));
    CHECK(!command({L"--s2-replay-out", broken}) && !command({L"--records", records.wstring()}));
    CHECK(!command({L"--s2-replay", broken}) && !command({L"--sim-only", L"1801"}));
    CHECK(!Prepare({L"--track", pack, L"--s2-replay-out", file, L"--autopilot", L"--sim-only", L"60"}, request, error) &&
          refused());
    const auto output = (folder / "new.s2rp").wstring();
    const auto script = (folder / "input script.txt").wstring();
    std::ofstream(fs::path(script)) << "0 1 0 0\n";
    auto capture = [&](const Args& drivers) {
        Args args{L"--track", pack, L"--s2-replay-out", output, L"--sim-only", L"60"};
        args.insert(args.end(), drivers.begin(), drivers.end());
        return Prepare(args, request, error);
    };
    CHECK(capture({L"--autopilot"}) && request.output == output);
    CHECK(!capture({}) && refused());
    CHECK(!capture({L"--input-script", script, L"--autopilot"}) && refused());
    CHECK(!command({L"--input-script", script}) && refused());
    CHECK(!capture({L"--input-script", script, L"--records", records.wstring()}) && refused());
    const auto trace = folder / "existing.csv";
    std::ofstream(trace) << "previous trial";
    CHECK(!capture({L"--input-script", script, L"--trace", trace.wstring()}) && refused());
    CHECK(Bytes(trace) == "previous trial");
    CHECK(capture({L"--input-script", script}) && request.output == output && !Writable(pack));
    const auto& args = request.args;
    const auto input = std::find(args.begin(), args.end(), L"--input-script");
    CHECK(input != args.end() && input + 1 != args.end() && input[1] == script);
    CHECK(std::count(args.begin(), args.end(), L"--verify-s2-replay") == 1 &&
          std::count(args.begin(), args.end(), L"--autopilot") == 0 && !fs::exists(output));
    CHECK(command({L"--verify-s2-replay"}) && error.empty() && Same(sample, request.playback.poses));
    const auto extended = Example(60 * 600 + 1);
    const auto longFile = (folder / "long.s2rp").wstring();
    CHECK(SaveNew(longFile, pack, {4, 0, 3, extended.LastClock()}, extended, error));
    CHECK(Open(longFile, pack, parsed, error) && parsed.poses.Frames() == 36001 && Same(extended, parsed.poses));
    CHECK(Bytes(pack) == "test pack A" && Bytes(records) == "unrelated sentinel" && Bytes(file) == valid &&
          !fs::exists(file + L".bak"));
    return true;
}

int main()
{
    const auto dir = fs::temp_directory_path() / (L"TSE S2 replay " + std::to_wstring(GetCurrentProcessId()));
    if (!fs::create_directory(dir)) return 1;
    const bool ok = Test(dir);
    fs::remove_all(dir);
    if (!ok) return 1;
    std::puts("S2 diagnostic recording, identity, timeline, re-entry and refusal tests passed");
    return 0;
}
