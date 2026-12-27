// Invented data only. No calls to the user's default profile location.
#include "Common.h"
#include "ProfileStore.h"
#include "Records.h"
#include "S1Profile.h"
#include "Settings.h"

#include <fstream>
#include <iterator>

namespace fs = std::filesystem;
#define CHECK(expr) do { if (!(expr)) { \
    std::fprintf(stderr, "Profile test failed at line %d: %s\n", __LINE__, #expr); return false; \
} } while (0)

static std::string Bytes(const fs::path& file)
{
    std::ifstream in(file, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

static bool BlockReplacement(ProfileStore& store, const fs::path& file)
{
    // Let the store read current bytes and write its backup, but deny the final rename.
    HANDLE lock = CreateFileW(file.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
    CHECK(lock != INVALID_HANDLE_VALUE);
    const bool saved = store.Save();
    CloseHandle(lock);
    CHECK(!saved && !store.Message().empty());
    return true;
}

static bool Test(const fs::path& dir)
{
    const auto settings = (dir / "settings.json").wstring(), career = (dir / "s1_profile.json").wstring();
    const auto records = (dir / "records.json").wstring();
    FrontendSettings options;
    options.preset = "low";
    CHECK(options.bindings.Assign(DrivingBindings::Throttle, false, 'Q') == DrivingBindings::Result::Assigned);
    S1Profile legacy;
    legacy.name = "XYZ";
    legacy.NextDifficulty();
    legacy.UnlockTracks();
    legacy.UnlockSpecialCar();
    RecordBook book;
    CHECK(book.OfferLap("sample", 33) && book.Save(records) && options.Save(settings) && legacy.Save(career));
    const auto oldSettings = Bytes(settings), oldCareer = Bytes(career), oldRecords = Bytes(records);

    using Status = ProfileStore::Status;
    const ProfileStore::Entry a{"s2", "trial|island|blue|3|lap"}, b{"s2", "trial|island|green|3|lap"}, foreign{"s1", a.id};
    const ProfileStore::Entry total{"s2", "trial|island|blue|3|total"}, local{"s2", "local|island|blue"};
    Json prefs = Json::MakeObject(), race = Json::MakeObject();
    prefs.Set("graphics", "sample");
    prefs.Set("brake", "Z");
    race.Set("difficulty", "middle");
    race.Set("unlock", true);
    race.Set("record", 1234);
    ProfileStore one(dir, "s2", 7, {a, foreign, local});
    ProfileStore other(dir, "s2", 8, {a});
    ProfileStore first(dir, "s1", 7, {foreign});
    CHECK(one.State() == Status::Fresh && other.Save() && first.Save());
    CHECK(!one.Set(b, race) && !one.Set(foreign, race) && !first.Set(a, race));
    CHECK(!one.Set(total, race) && !one.Set(local, race) && !one.SetPreferences(race));
    for (const auto* bad : {R"({"unlock":1})", R"({"difficulty":""})", R"({"record":-1})",
                            R"({"record":0.5})", R"({"record":4294967296})", R"({"camera":"chase"})"})
    {
        Json field;
        CHECK(Json::Parse(bad, field) && !one.Set(a, field));
    }
    CHECK(one.SetPreferences(prefs) && one.Set(a, race) && one.Save());
    const auto file = dir / "slot-s2-7.json", previous = dir / "slot-s2-7.json.previous";
    const auto unrelated = dir / "slot-s1-7.json", second = dir / "slot-s2-8.json";
    const auto valid = Bytes(file), firstBytes = Bytes(unrelated), otherBytes = Bytes(second);
    CHECK(!valid.empty() && !firstBytes.empty() && !otherBytes.empty());
    ProfileStore detached(dir, "s2", 7, {b});
    CHECK(!detached.Find(a) && !detached.Set(a, race) && detached.Preferences().Dump() == prefs.Dump());
    auto otherResult = race;
    otherResult.Set("record", 3456);
    otherResult.Set("unlock", false);
    otherResult.Set("difficulty", "intro");
    CHECK(detached.Set(b, otherResult) && BlockReplacement(detached, file));
    CHECK(Bytes(file) == valid && !fs::exists(previous));
    CHECK(detached.Save() && Bytes(previous) == valid);
    CHECK(!one.Save() && !one.Message().empty()); // Stale session.
    ProfileStore attached(dir, "s2", 7, {a, b, total});
    CHECK(attached.Find(a) && attached.Find(b) && attached.Find(a)->Dump() == race.Dump());
    CHECK(attached.Find(b)->Dump() == otherResult.Dump() && !attached.Find(total));
    CHECK(!attached.Find(foreign) && !other.Find(a) && !first.Find(foreign));
    // Invented event keys exercise storage boundaries only. The caller supplies eligibility.
    const std::vector<ProfileStore::Entry> keys{a, total, {"s2", "trial|island|blue|5|lap"},
                                               {"s2", "practice|island|blue|3|lap"}};
    ProfileStore timed(dir, "s2", 11, keys);
    for (size_t i = 0; i < keys.size(); ++i)
    {
        Json value = Json::MakeObject();
        value.Set("record", 100 + int(i));
        CHECK(timed.Set(keys[i], value));
    }
    CHECK(timed.Save());
    ProfileStore filtered(dir, "s2", 11, {total});
    CHECK(!filtered.Find(a) && !filtered.Set(a, race) && filtered.Find(total));
    CHECK(filtered.Set(total, otherResult) && filtered.Save());
    ProfileStore restored(dir, "s2", 11, keys);
    for (size_t i = 0; i < keys.size(); ++i)
    {
        const auto* entry = restored.Find(keys[i]);
        CHECK(entry && (*entry)["record"].Int() == (i == 1 ? 3456 : 100 + int(i)));
    }
    CHECK(attached.Find(a)->Dump() == race.Dump() && !attached.Find(total));
    CHECK(!ProfileStore(dir, "../s2", 7, {}).Save() && !ProfileStore(dir, "s2", 7, {a, a}).Save());
    const auto complete = Bytes(file);
    CHECK(attached.Set(total, race) && BlockReplacement(attached, file));
    CHECK(Bytes(file) == complete && Bytes(previous) == valid);
    CHECK(SetFileAttributesW(file.c_str(), FILE_ATTRIBUTE_READONLY));
    const bool replaced = attached.Save();
    CHECK(SetFileAttributesW(file.c_str(), FILE_ATTRIBUTE_NORMAL));
    CHECK(!replaced && !attached.Message().empty() && Bytes(file) == complete && Bytes(previous) == valid);
    Json future;
    CHECK(Json::Parse(complete, future));
    future.Set("version", 81);
    std::ofstream(file, std::ios::binary) << future.Dump(0);
    ProfileStore incompatible(dir, "s2", 7, {a});
    CHECK(incompatible.State() == Status::Blocked && !incompatible.Save() && !incompatible.Recover());
    CHECK(!incompatible.Message().empty() && !attached.Save() && Bytes(file) == future.Dump(0));
    std::ofstream(file, std::ios::binary) << otherBytes;
    CHECK(ProfileStore(dir, "s2", 7, {a}).State() == Status::Blocked && Bytes(file) == otherBytes);
    const auto damaged = valid.substr(0, valid.size() / 2);
    std::ofstream(file, std::ios::binary) << damaged;
    ProfileStore repair(dir, "s2", 7, {a});
    CHECK(repair.State() == Status::Recoverable && !repair.Message().empty() && !repair.Save());
    CHECK(SetFileAttributesW(file.c_str(), FILE_ATTRIBUTE_READONLY));
    const bool recovered = repair.Recover();
    CHECK(SetFileAttributesW(file.c_str(), FILE_ATTRIBUTE_NORMAL));
    CHECK(!recovered && !repair.Message().empty() && Bytes(previous) == valid && !fs::exists(dir / "slot-s2-7.json.bak"));
    CHECK(Bytes(file) == damaged && repair.Recover() && Bytes(file) == valid);
    CHECK(Bytes(dir / "slot-s2-7.json.bak") == damaged && Bytes(previous) == valid && repair.Find(a));
    CHECK(fs::remove(file));
    ProfileStore missing(dir, "s2", 7, {a});
    CHECK(missing.State() == Status::Recoverable && !missing.Save() && !fs::exists(file));
    CHECK(missing.Recover() && Bytes(file) == valid && Bytes(previous) == valid);
    CHECK(Bytes(dir / "slot-s2-7.json.bak") == damaged && !fs::exists(dir / "slot-s2-7.json.bak.1"));
    CHECK(repair.SetPreferences(Json::MakeObject()));
    CHECK(SetFileAttributesW(previous.c_str(), FILE_ATTRIBUTE_READONLY));
    const bool saved = repair.Save();
    CHECK(SetFileAttributesW(previous.c_str(), FILE_ATTRIBUTE_NORMAL));
    CHECK(!saved && !repair.Message().empty() && Bytes(file) == valid && Bytes(previous) == valid);
    fs::create_hard_link(file, dir / "slot-s2-12.json");
    CHECK(!ProfileStore(dir, "s2", 7, {a}).Save());
    CHECK(Bytes(unrelated) == firstBytes && Bytes(second) == otherBytes);
    CHECK(Bytes(settings) == oldSettings && Bytes(career) == oldCareer && Bytes(records) == oldRecords);
    FrontendSettings got;
    S1Profile retained;
    RecordBook results;
    CHECK(got.Load(settings) && options == got && retained.Load(career) && retained.name == legacy.name);
    CHECK(retained.HasSpecialCar() && retained.UnlockedTracks() == legacy.UnlockedTracks());
    CHECK(retained.difficulty == legacy.difficulty && results.Load(records) && results.Find("sample"));
    CHECK(results.Find("sample")->bestLap == 33);
    return true;
}

int main()
{
    const auto dir = fs::temp_directory_path() / (L"TSE slot test " + std::to_wstring(GetCurrentProcessId()));
    if (!fs::create_directory(dir)) return 1;
    const bool ok = Test(dir);
    fs::remove_all(dir);
    if (!ok) return 1;
    std::puts("Profile ownership, removal, downgrade and recovery passed");
    return 0;
}
