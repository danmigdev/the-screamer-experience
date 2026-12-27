// Real save paths with invented data and no access to the player's profile.
#include "Ghost.h"
#include "Json.h"
#include "Records.h"
#include "S1Profile.h"
#include "Settings.h"

#include <filesystem>
#include <fstream>
#include <iterator>
#include <limits>

namespace fs = std::filesystem;

#define CHECK(expr) do { if (!(expr)) { \
    std::fprintf(stderr, "Save test failed at line %d: %s\n", __LINE__, #expr); return false; \
} } while (0)

static std::string Bytes(const fs::path& file)
{
    std::ifstream in(file, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

template<class Save, class Load>
bool Exercise(const std::wstring& file, Save save, Load load, bool emptyBook = false)
{
    const auto backup = file + L".bak";
    CHECK(load() == emptyBook && !fs::exists(file));
    CHECK(save() && load() && save() && !fs::exists(backup));
    const auto valid = Bytes(file);
    CHECK(!valid.empty());

    // Deny reads but allow renaming. An I/O error cannot mean "missing".
    HANDLE lock = CreateFileW(file.c_str(), GENERIC_READ, FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
    CHECK(lock != INVALID_HANDLE_VALUE);
    const bool replaced = save();
    CloseHandle(lock);
    CHECK(!replaced && Bytes(file) == valid && !fs::exists(backup));

    const auto damaged = valid.substr(0, valid.size() / 2);
    std::ofstream(fs::path(file), std::ios::binary) << damaged;
    CHECK(!load() && Bytes(file) == damaged && !fs::exists(backup));
    CHECK(save() && load() && Bytes(backup) == damaged);
    CHECK(save() && !fs::exists(backup + L".1"));

    // Simulate truncation of the same file. The previous backup must survive.
    fs::resize_file(file, 0);
    CHECK(!load() && fs::file_size(file) == 0);
    CHECK(save() && load() && fs::file_size(backup + L".1") == 0 && Bytes(backup) == damaged);

    auto newer = valid;
    if (fs::path(file).extension() == ".ghost")
    {
        newer.resize(8); // No assumption about the future payload after the magic and version.
        newer[4] = 77;
    }
    else
    {
        Json j;
        CHECK(Json::Parse(valid, j));
        j.Set("version", 77);
        newer = j.Dump();
    }
    std::ofstream(fs::path(file), std::ios::binary) << newer;
    CHECK(!save() && Bytes(file) == newer); // Changed on disk after the last successful load.
    CHECK(!load() && !save() && Bytes(file) == newer && !fs::exists(backup + L".2"));
    return true;
}

static bool RecordUpdates(const fs::path& dir)
{
    const auto path = (dir / "results.json").wstring(), career = (dir / "career.json").wstring();
    S1Profile player;
    player.name = "ABC";
    player.UnlockTracks();
    CHECK(player.Save(career));
    const auto before = Bytes(career);
    std::ofstream(dir / "first.ghost") << "earlier recording";
    RecordBook book;
    CHECK(book.OfferLap("sample|1", 25.0f, "first.ghost"));
    CHECK(book.OfferRace("sample|1", 82.0f, 3));
    CHECK(book.OfferLap("sample|2", 28.0f, "other.ghost") && book.Save(path));
    const auto original = Bytes(path);
    for (float lap : {25.0f, 26.0f})
    {
        CHECK(!book.OfferLap("sample|1", lap, "ignored.ghost"));
        CHECK(!book.OfferRace("sample|1", lap + 57.0f, 3));
    }
    CHECK(book.Save(path) && Bytes(path) == original);
    // A faster lap can come from a session with no ghost recording.
    CHECK(book.OfferLap("sample|1", 23.5f) && book.Save(path));
    RecordBook reopened;
    CHECK(reopened.Load(path) && reopened.Size() == 2);
    const auto* best = reopened.Find("sample|1");
    CHECK(best && best->bestLap == 23.5f && best->ghost.empty());
    CHECK(best->bestRace == 82.0f && best->raceLaps == 3);
    for (float invalid : {0.0f, -2.0f, 1.0f, std::numeric_limits<float>::quiet_NaN(),
                          std::numeric_limits<float>::infinity()})
    {
        CHECK(!reopened.OfferLap("empty", invalid, "invalid.ghost"));
        CHECK(!reopened.OfferRace("empty", invalid, 3));
    }
    CHECK(!reopened.OfferRace("empty", 82.0f, 0) && !reopened.Find("empty"));
    CHECK(FormatLapTime(65.25) == "1:05.25" && FormatLapTime(1e100) == FormatLapTime(0));
    CHECK(reopened.OfferLap("sample|1", 22.0f, "next.ghost"));
    CHECK(reopened.OfferRace("sample|1", 73.0f, 3) && reopened.Save(path));
    CHECK(book.Load(path) && book.Size() == 2);
    best = book.Find("sample|1");
    CHECK(best && best->bestLap == 22.0f && best->ghost == "next.ghost" && best->bestRace == 73.0f);
    const auto* other = book.Find("sample|2");
    CHECK(other && other->bestLap == 28.0f && other->ghost == "other.ghost");
    // A numeric token may overflow the stored type or round to a different lap count.
    const auto valid = Bytes(path);
    for (const auto& damage : {std::pair{"best_lap", "1e500"}, {"best_race", "1e100"},
                               {"best_lap", "-2"}, {"race_laps", "3.25"}, {"race_laps", "1e100"}})
    {
        auto broken = valid;
        const auto key = broken.find(std::string("\"") + damage.first + "\"");
        CHECK(key != std::string::npos);
        const auto start = broken.find(':', key) + 1;
        broken.replace(start, broken.find(',', start) - start, damage.second);
        std::ofstream(fs::path(path), std::ios::binary) << broken;
        CHECK(!reopened.Load(path) && reopened.Size() == 0 && Bytes(path) == broken);
    }
    const auto damaged = Bytes(path);
    CHECK(book.Save(path) && Bytes(path + L".bak") == damaged && Bytes(path) == valid);
    CHECK(Bytes(career) == before && Bytes(dir / "first.ghost") == "earlier recording");
    return true;
}

static bool ProfileFolders(const fs::path& dir)
{
    const auto roaming = dir / "roaming";
    CHECK(fs::create_directory(roaming) && SetEnvironmentVariableW(L"APPDATA", roaming.c_str()));
    const auto old = roaming / "OpenScreamerRTX", current = roaming / "TheScreamerExperience";
    const auto folder = current.wstring() + L"\\";

    // A new profile is created only once. An old profile arriving later stays separate.
    CHECK(FrontendSettings::Folder() == folder && fs::is_directory(current) && !fs::exists(old));
    std::ofstream(current / "settings.json") << "current";
    CHECK(FrontendSettings::DefaultFile() == folder + L"settings.json" && Bytes(current / "settings.json") == "current");
    CHECK(fs::create_directories(old / "extra" / "nested"));
    std::ofstream(old / "settings.json") << "previous";
    std::ofstream(old / "settings.json.bak") << "backup";
    std::ofstream(old / "extra" / "nested" / "sample") << "retained";
    CHECK(FrontendSettings::Folder() == folder && Bytes(current / "settings.json") == "current");
    CHECK(!fs::exists(current / "extra") && !fs::exists(current / "settings.json.bak"));
    CHECK(Bytes(old / "settings.json") == "previous");

    // Leave only the old profile and deny its rename until the next lookup.
    fs::rename(current, dir / "parked");
    HANDLE lock = CreateFileW(old.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr,
                              OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, nullptr);
    CHECK(lock != INVALID_HANDLE_VALUE);
    const auto fallback = FrontendSettings::Folder();
    CloseHandle(lock);
    CHECK(fallback == old.wstring() + L"\\" && !fs::exists(current) && Bytes(old / "settings.json") == "previous");
    CHECK(RecordBook::DefaultFile() == folder + L"records.json" && !fs::exists(old));
    CHECK(Bytes(current / "settings.json") == "previous" && Bytes(current / "settings.json.bak") == "backup");
    CHECK(Bytes(current / "extra" / "nested" / "sample") == "retained");
    CHECK(RecordBook::GhostFolder() == folder + L"ghosts\\" && fs::is_directory(current / "ghosts"));
    return true;
}

static bool Test(const fs::path& dir)
{
    const auto settings = (dir / "settings.json").wstring();
    FrontendSettings options, readOptions;
    FrontendSettings legacy;
    CHECK(legacy.FromJson(R"({"audio":{"music":"new","music_volume":37}})"));
    CHECK(legacy.music == "off" && legacy.musicVolume == 37);
    CHECK(legacy.FromJson(R"({"audio":{"music":"original"}})") && legacy.music == "original");
    const auto cockpitFile = (dir / "cockpit.json").wstring();
    options.cockpit[17].steps = {1, -2, 3, -4, 5, -6, 7, -8};
    options.cockpit[23].steps[CockpitAdjustment::Height] = -1;
    CHECK(options.Save(cockpitFile) && readOptions.Load(cockpitFile) && readOptions == options);
    CHECK(readOptions.cockpit.at(17).steps == options.cockpit.at(17).steps);
    CHECK(readOptions.cockpit.at(23).steps[CockpitAdjustment::Height] == -1);
    CHECK(readOptions.FromJson(R"({"game":{"cockpit":[
        {"model":17,"steps":[0,1.5,-12,1,13,2,null,"3"]},
        {"model":-1,"steps":[1,1,1,1,1,1,1,1]},
        {"model":20,"steps":[2,1]}]}})"));
    CHECK(readOptions.cockpit.size() == 1);
    CockpitAdjustment repaired;
    repaired.steps[CockpitAdjustment::CentreY] = 1;
    repaired.steps[CockpitAdjustment::LeftY] = 2;
    CHECK(readOptions.cockpit.at(17).steps == repaired.steps);
    CHECK(readOptions.FromJson(R"({"game":{"hud":"flat"}})") && readOptions.cockpit.empty());
    options = {};
    using B = DrivingBindings;
    const auto bindingsFile = (dir / "bindings.json").wstring();
    CHECK(options.bindings.Assign(B::Throttle, false, 'Q') == B::Result::Assigned);
    CHECK(options.bindings.Assign(B::GearDown, true, B::RB) == B::Result::Assigned);
    CHECK(options.Save(bindingsFile) && readOptions.Load(bindingsFile) && readOptions == options);
    CHECK(readOptions.bindings.pad[B::GearUp] == B::LB && readOptions.bindings.keys[B::Throttle] == 'Q');
    CHECK(readOptions.FromJson(R"({"controls":{"accelerate":{"key":40,"pad":"RT"}}})"));
    CHECK(readOptions.bindings.keys == B{}.keys); // duplicate primary
    CHECK(readOptions.FromJson(R"({"controls":{"accelerate":{"key":69,"pad":"INVALID"}}})"));
    CHECK(readOptions.bindings.pad == B{}.pad && readOptions.bindings.keys == B{}.keys);
    CHECK(readOptions.FromJson(R"({"controls":{"accelerate":{"key":69.4,"pad":"A"}}})"));
    CHECK(readOptions.bindings.keys == B{}.keys);
    CHECK(readOptions.FromJson(R"({"controls":{"pad_deadzone":0.2}})"));
    CHECK(readOptions.bindings.keys == B{}.keys && readOptions.bindings.pad == B{}.pad);
    options = {};
    options.padDeadzone = 0.32f;
    const auto padFile = (dir / "pad.json").wstring();
    CHECK(options.Save(padFile) && readOptions.Load(padFile) && readOptions.padDeadzone == options.padDeadzone);
    CHECK(readOptions.FromJson(R"({"controls":{"pad_deadzone":0.95}})") && readOptions.padDeadzone == 0.60f);
    CHECK(readOptions.FromJson(R"({"assists":{"steering":true,"braking":true}})"));
    CHECK(readOptions.steeringAssist && !readOptions.s1SteeringAssist && !readOptions.s1BrakingAssist);
    CHECK(readOptions.bindings.Assign(B::Left, true, B::RightNeg) == B::Result::Assigned);
    CHECK(readOptions.bindings.Assign(B::Right, true, B::RightPos) == B::Result::Assigned);
    readOptions.padDeadzone = 0.36f;
    readOptions.s1BrakingAssist = true;
    CHECK(readOptions.Save(bindingsFile) && options.Load(bindingsFile) && options == readOptions);
    CHECK(options.bindings.pad[B::Right] == B::RightPos && options.padDeadzone == 0.36f);
    CHECK(options.steeringAssist && !options.s1SteeringAssist && options.s1BrakingAssist);
    options = {};
    options.musicVolume = 31;
    CHECK(Exercise(settings, [&] { return options.Save(settings); }, [&] { return readOptions.Load(settings); }));
    CHECK(readOptions == FrontendSettings());
    const auto assists = (dir / "assists.json").wstring();
    std::ofstream(fs::path(assists)) << R"({"assists":{"steering":true,"braking":true,"traction":true}})";
    CHECK(readOptions.Load(assists) && !readOptions.s1SteeringAssist && !readOptions.s1BrakingAssist);
    for (int mask = 0; mask < 4; ++mask)
    {
        readOptions.s1SteeringAssist = (mask & 1) != 0;
        readOptions.s1BrakingAssist = (mask & 2) != 0;
        FrontendSettings savedOptions;
        CHECK(readOptions.Save(assists) && savedOptions.Load(assists) && savedOptions == readOptions);
        CHECK(savedOptions.steeringAssist && savedOptions.brakingAssist && savedOptions.tractionControl);
        CHECK(savedOptions.s1SteeringAssist == readOptions.s1SteeringAssist &&
              savedOptions.s1BrakingAssist == readOptions.s1BrakingAssist);
    }
    CHECK(readOptions.FromJson(R"({"assists":{"s1_braking":"yes","s1_steering":1}})") &&
          !readOptions.s1BrakingAssist && !readOptions.s1SteeringAssist);
    const auto snippet = (dir / "snippet.json").wstring();
    std::ofstream(fs::path(snippet)) << R"({"audio":{"music_volume":37}})";
    CHECK(readOptions.Load(snippet) && readOptions.musicVolume == 37);
    CHECK(readOptions.Save(snippet) && !fs::exists(snippet + L".bak"));
    const auto blocked = (dir / "blocked.json").wstring();
    std::ofstream(fs::path(blocked)) << "broken";
    CHECK(SetFileAttributesW(blocked.c_str(), FILE_ATTRIBUTE_READONLY));
    const bool saved = options.Save(blocked);
    CHECK(SetFileAttributesW(blocked.c_str(), FILE_ATTRIBUTE_NORMAL));
    CHECK(!saved && Bytes(blocked) == "broken" && !fs::exists(blocked + L".bak"));

    const auto records = (dir / "records.json").wstring();
    RecordBook book, readBook;
    CHECK(book.OfferLap("sample", 17.5f));
    CHECK(Exercise(records, [&] { return book.Save(records); }, [&] { return readBook.Load(records); }, true));
    CHECK(readBook.Size() == 0);

    const auto profile = (dir / "profile.json").wstring();
    S1Profile player, readPlayer;
    player.name = "XYZ";
    CHECK(Exercise(profile, [&] { return player.Save(profile); }, [&] { return readPlayer.Load(profile); }));
    CHECK(readPlayer.ToJson() == S1Profile().ToJson());
    const auto partial = (dir / "partial.json").wstring();
    const std::string badTable = R"({"format":"tse-s1-profile","name":"XYZ","records":[{"track":1,"laps":[]}]})";
    std::ofstream(fs::path(partial)) << badTable;
    CHECK(readPlayer.Load(partial) && readPlayer.name == "XYZ");
    CHECK(readPlayer.Save(partial) && Bytes(partial + L".bak") == badTable);
    const auto awards = (dir / "awards.json").wstring();
    const std::string badAward = R"({"format":"tse-s1-profile","tracks":4,"special_car":true,"extra_difficulty":1})";
    std::ofstream(fs::path(awards)) << badAward;
    CHECK(readPlayer.Load(awards) && readPlayer.HasSpecialCar() && !readPlayer.HasExtraDifficulty());
    readPlayer.UnlockAllForSession();
    CHECK(readPlayer.Save(awards) && Bytes(awards + L".bak") == badAward);
    CHECK(readPlayer.Load(awards) && readPlayer.UnlockedTracks() == 4 && readPlayer.HasSpecialCar() &&
          !readPlayer.HasExtraDifficulty());

    const auto ghost = (dir / "lap.ghost").wstring();
    GhostLap lap, readLap;
    DirectX::XMFLOAT4X4 pose;
    DirectX::XMStoreFloat4x4(&pose, DirectX::XMMatrixIdentity());
    lap.Append(0.0f, {pose});
    lap.Append(3.0f, {pose});
    lap.Finish(3.0f);
    CHECK(Exercise(ghost, [&] { return lap.Save(ghost, "sample"); }, [&] { return readLap.Load(ghost, "sample"); }));
    CHECK(readLap.Empty());

    const auto other = (dir / "other.ghost").wstring();
    CHECK(lap.Save(other, "another"));
    const auto original = Bytes(other);
    CHECK(!readLap.Load(other, "sample") && !lap.Save(other, "sample"));
    CHECK(Bytes(other) == original && !fs::exists(other + L".bak"));

    // Break the final rotation without changing the file size or its header.
    auto badPose = original;
    badPose.replace(badPose.size() - sizeof(float), sizeof(float), sizeof(float), '\xff');
    std::ofstream(fs::path(other), std::ios::binary) << badPose;
    CHECK(!readLap.Load(other, "another") && readLap.Empty());
    CHECK(lap.Save(other, "another") && Bytes(other + L".bak") == badPose && Bytes(other) == original);
    return true;
}

int main()
{
    const auto dir = fs::temp_directory_path() / (L"TSE save test " + std::to_wstring(GetCurrentProcessId()));
    if (!fs::create_directory(dir)) return 1;
    const bool ok = ProfileFolders(dir) && RecordUpdates(dir) && Test(dir);
    fs::remove_all(dir);
    if (!ok) return 1;
    std::puts("Player saves passed (profile migration, settings, records, S1 profile and ghost laps)");
    return 0;
}
