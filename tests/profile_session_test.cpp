// Real settings and content-index parsing with invented, isolated slots. No race or GPU.
#include "Common.h"
#include "ProfileSession.h"
#include "Json.h"

#include <filesystem>
#include <fstream>
#include <iterator>

namespace fs = std::filesystem;
using Args = std::vector<std::wstring>;

#define CHECK(expr) do { if (!(expr)) { \
    std::fprintf(stderr, "Profile command failed at line %d: %s\n", __LINE__, #expr); return false; \
} } while (0)

static std::string Bytes(const fs::path& file)
{
    std::ifstream in(file, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

static bool Test(const fs::path& dir)
{
    const auto index = dir / "index.json", file = dir / "slot-s2-7.json";
    const auto legacy = dir / "settings.json", records = dir / "records.json";
    std::ofstream(legacy) << "previous settings";
    std::ofstream(records) << "previous records";
    std::ofstream(dir / "island.scrm") << "invented index target";
    std::ofstream(dir / "harbour.scrm") << "invented index target";
    const std::string contents = R"({
        "format":"openscreamer-content-index",
        "games":[{"id":"s2","tracks":["island"],"cars":["red","blue","other"]},
                 {"id":"s1","tracks":["harbour"],"cars":["gold"]}],
        "tracks":[{"id":"island","game":"s2","sets":[{"file":"island.scrm","cars":["red","blue","gold"]}]},
                  {"id":"harbour","game":"s1","sets":[{"file":"harbour.scrm","cars":["gold"],"driving_data":"drive.json"}]}],
        "cars":[{"id":"red","game":"s2"},{"id":"blue","game":"s2"},
                {"id":"other","game":"s2"},{"id":"gold","game":"s1"}]
    })";
    std::ofstream(index) << contents;
    const Args base{L"--profile-root", dir.wstring(), L"--profile-slot", L"7", L"--content-index", index.wstring(),
                    L"--profile-game", L"s2", L"--profile-track", L"island", L"--profile-car", L"blue"};
    profiles::Session out;
    auto run = [&](Args args, const Args& rest) {
        args.insert(args.end(), rest.begin(), rest.end());
        return profiles::Prepare(args, out);
    };
    CHECK(run(base, {L"--profile-show"}) && !fs::exists(file) && out.raceArgs.empty());
    CHECK(!run(base, {L"--profile-show", L"--paused"}) && !fs::exists(file));
    CHECK(!run(base, {L"--autopilot", L"--paused"}));
    CHECK(!run(base, {L"--player", L"--music", L"original"}));
    CHECK(run(base, {L"--player", L"--paused", L"--music", L"off"}) && !fs::exists(file));
    const Args paused{L"--paused", L"--music", L"off"};
    CHECK(std::search(out.raceArgs.begin(), out.raceArgs.end(), paused.begin(), paused.end()) != out.raceArgs.end());
    CHECK(!run(base, {L"--profile-recover"}) && !out.message.empty());
    CHECK(!run(base, {L"--profile-set", L"--profile-key", L"accelerate=P"}) && !fs::exists(file));
    CHECK(!run(base, {L"--profile-set", L"--profile-vsync", L"off", L"--profile-vsync", L"on"}));
    CHECK(!run(base, {L"--profile-set", L"--profile-vsync", L"on", L"--player"}));
    CHECK(!run(base, {L"--profile-set", L"--profile-vsync", L"off", L"--records", records.wstring()}));
    CHECK(!run(base, {L"--player", L"--settings", legacy.wstring()}));
    CHECK(!run(base, {L"--player", L"--sim-only", L"0"}));
    CHECK(!run(base, {L"--player", L"--track", L"other.scrm"}) && out.raceArgs.empty());
    for (const auto* bad : {L"-1", L"1x", L"4294967296", L"../7"})
    {
        auto args = base;
        args[3] = bad;
        CHECK(!run(args, {L"--profile-show"}));
    }
    for (const auto* wrong : {L"other", L"gold", L"absent", L"blue|island"})
    {
        auto args = base;
        args[11] = wrong;
        CHECK(!run(args, {L"--profile-set", L"--profile-camera", L"orbit"}) && !fs::exists(file));
    }
    CHECK(run(base, {L"--profile-set", L"--profile-key", L"accelerate=Q", L"--profile-pad", L"brake=LB",
                     L"--profile-camera", L"interior", L"--profile-vsync", L"off", L"--profile-fullscreen", L"on"}));
    const auto first = Bytes(file);
    CHECK(!first.empty() && out.raceArgs.empty());
    CHECK(run(base, {L"--autopilot", L"--sim-only", L"3"}));
    const Args race{L"--content-index", index.wstring(), L"--track", (dir / "island.scrm").wstring(), L"--player",
                    L"--player-car", L"1", L"--camera", L"interior", L"--autopilot", L"--sim-only", L"3",
                    L"--no-vsync", L"--fullscreen"};
    CHECK(out.raceArgs == race && Bytes(file) == first);
    CHECK(out.settings.bindings.keys[DrivingBindings::Throttle] == 'Q' &&
          out.settings.bindings.pad[DrivingBindings::Brake] == DrivingBindings::LB);
    CHECK(!out.settings.vsync && out.settings.fullscreen);
    auto alternate = base;
    alternate[11] = L"red";
    Json info;
    CHECK(run(alternate, {L"--profile-show"}) && Json::Parse(out.message, info));
    CHECK(info["camera"].String() == "chase" && !out.settings.vsync);
    CHECK(run(alternate, {L"--profile-set", L"--profile-camera", L"orbit"}));
    CHECK(run(base, {L"--profile-show"}) && Json::Parse(out.message, info) && info["camera"].String() == "interior");
    const auto second = Bytes(file);
    const auto previous = dir / "slot-s2-7.json.previous";
    CHECK(second != first && Bytes(previous) == first);
    alternate = base;
    alternate[3] = L"8";
    CHECK(run(alternate, {L"--profile-show"}) && out.settings.vsync && out.settings.bindings.keys[0] != 'Q');
    CHECK(run(alternate, {L"--profile-set", L"--profile-key", L"accelerate=Z", L"--profile-camera", L"static"}));
    const auto neighbour = Bytes(dir / "slot-s2-8.json");
    CHECK(!neighbour.empty() && Bytes(file) == second);
    alternate = base;
    alternate[7] = L"s1";
    alternate[9] = L"harbour";
    alternate[11] = L"gold";
    CHECK(run(alternate, {L"--player"}) && out.drivingData == (dir / "drive.json").wstring());
    CHECK(run(base, {L"--player"}) && out.drivingData.empty());
    // A local S2 start cannot request timed modes or the shared records and ghost files.
    CHECK(!run(base, {L"--player", L"--time-trial"}) && out.raceArgs.empty());
    CHECK(!run(base, {L"--player", L"--ghost", L"on"}) && out.raceArgs.empty());
    CHECK(!run(base, {L"--player", L"--ghost-dir", (dir / "ghosts").wstring()}) && out.raceArgs.empty());
    CHECK(!run(base, {L"--player", L"--records", records.wstring()}) && out.raceArgs.empty());
    CHECK(Bytes(file) == second && Bytes(previous) == first && Bytes(records) == "previous records");
    CHECK(run(alternate, {L"--profile-set", L"--profile-camera", L"orbit"}) && out.settings.vsync);
    const auto sibling = Bytes(dir / "slot-s1-7.json");
    CHECK(!sibling.empty() && Bytes(file) == second);
    CHECK(run(base, {L"--profile-show"}) && !out.settings.vsync && out.settings.fullscreen);
    CHECK(out.settings.bindings.keys[0] == 'Q' && out.settings.bindings.pad[DrivingBindings::Brake] == DrivingBindings::LB);
    Json invalid;
    CHECK(Json::Parse(contents, invalid));
    invalid.Set("s2_install", 9);
    std::ofstream(index) << invalid.Dump();
    CHECK(!run(base, {L"--player"}) && out.raceArgs.empty());
    std::ofstream(index) << contents;
    fs::rename(dir / "island.scrm", dir / "removed.scrm");
    CHECK(!run(base, {L"--player"}) && Bytes(file) == second);
    CHECK(!run(base, {L"--profile-set", L"--profile-vsync", L"on"}) && Bytes(previous) == first);
    fs::rename(dir / "removed.scrm", dir / "island.scrm");
    CHECK(run(base, {L"--profile-show"}) && Json::Parse(out.message, info) && info["camera"].String() == "interior");

    // Neither an edit to the selected camera nor a change elsewhere may mask a bad slot.
    auto invalidCamera = first;
    const auto at = invalidCamera.find("\"interior\"");
    CHECK(at != std::string::npos);
    invalidCamera.replace(at, 10, "\"unknown\"");
    std::ofstream(file, std::ios::binary) << invalidCamera;
    CHECK(!run(base, {L"--profile-set", L"--profile-camera", L"orbit"}) && out.message.find("camera") != std::string::npos);
    alternate = base;
    alternate[11] = L"red";
    CHECK(!run(alternate, {L"--profile-set", L"--profile-vsync", L"on"}));
    CHECK(Bytes(file) == invalidCamera && Bytes(previous) == first);

    CHECK(Json::Parse(second, invalid));
    Json preferences = invalid["preferences"], local = preferences["local"];
    local.Set("controls", Json::MakeObject());
    preferences.Set("local", local);
    invalid.Set("preferences", preferences);
    std::ofstream(file, std::ios::binary) << invalid.Dump(0);
    CHECK(!run(base, {L"--profile-set", L"--profile-key", L"accelerate=Z"}) && !out.message.empty());
    CHECK(Bytes(file) == invalid.Dump(0) && Bytes(previous) == first);
    const auto partial = second.substr(0, second.size() / 2);
    std::ofstream(file, std::ios::binary) << partial;
    CHECK(!run(base, {L"--player"}) && out.message.find("--profile-recover") != std::string::npos);
    CHECK(!run(base, {L"--profile-set", L"--profile-key", L"accelerate=E"}) && Bytes(file) == partial);
    // Validate the backup before restoring anything and report the recovered camera, even in a fresh process.
    std::ofstream(previous, std::ios::binary) << invalidCamera;
    CHECK(!run(base, {L"--profile-recover"}) && out.message.find("camera") != std::string::npos);
    CHECK(Bytes(file) == partial && Bytes(previous) == invalidCamera && !fs::exists(dir / "slot-s2-7.json.bak"));
    std::ofstream(previous, std::ios::binary) << first;
    CHECK(run(base, {L"--profile-recover"}) && Bytes(file) == first && Bytes(dir / "slot-s2-7.json.bak") == partial);
    CHECK(Json::Parse(out.message, info) && info["camera"].String() == "interior" && info.Has("message"));
    CHECK(Json::Parse(first, invalid));
    invalid.Set("version", 97);
    std::ofstream(file, std::ios::binary) << invalid.Dump(0);
    CHECK(!run(base, {L"--profile-recover"}) && !out.message.empty() && Bytes(file) == invalid.Dump(0));
    CHECK(Bytes(dir / "slot-s2-8.json") == neighbour && Bytes(previous) == first);
    CHECK(Bytes(dir / "slot-s1-7.json") == sibling);
    CHECK(Bytes(legacy) == "previous settings" && Bytes(records) == "previous records" && !fs::exists(dir / "ghosts"));
    return true;
}

int main()
{
    const auto dir = fs::temp_directory_path() / (L"TSE explicit slots " + std::to_wstring(GetCurrentProcessId()));
    if (!fs::create_directory(dir)) return 1;
    const bool ok = Test(dir);
    fs::remove_all(dir);
    if (!ok) return 1;
    std::puts("Profile commands, content membership, settings and recovery passed");
    return 0;
}
