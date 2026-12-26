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

static bool Test(const fs::path& dir)
{
    const auto settings = (dir / "settings.json").wstring(), career = (dir / "s1_profile.json").wstring();
    const auto records = (dir / "records.json").wstring();
    FrontendSettings options;
    options.preset = "low";
    CHECK(options.bindings.Assign(DrivingBindings::Throttle, false, 'Q') == DrivingBindings::Result::Assigned);
    S1Profile legacy;
    legacy.name = "XYZ";
    legacy.UnlockSpecialCar();
    RecordBook book;
    CHECK(book.OfferLap("sample", 33) && book.Save(records) && options.Save(settings) && legacy.Save(career));
    const auto oldSettings = Bytes(settings), oldCareer = Bytes(career), oldRecords = Bytes(records);

    using Status = ProfileStore::Status;
    const ProfileStore::Entry a{"s2", "trial|island|blue"}, b{"s2", "trial|island|green"}, foreign{"s1", a.id};
    Json prefs = Json::MakeObject(), race = Json::MakeObject();
    prefs.Set("graphics", "sample");
    prefs.Set("brake", "Z");
    race.Set("difficulty", "middle");
    race.Set("unlock", true);
    race.Set("record", 1234);
    ProfileStore one(dir, "s2", 7, {a, foreign});
    ProfileStore other(dir, "s2", 8, {a});
    ProfileStore first(dir, "s1", 7, {foreign});
    CHECK(one.State() == Status::Fresh && other.Save() && first.Save());
    CHECK(!one.Set(b, race) && !one.Set(foreign, race) && !first.Set(a, race));
    CHECK(one.SetPreferences(prefs) && one.Set(a, race) && one.Save());
    const auto file = dir / "slot-s2-7.json", previous = dir / "slot-s2-7.json.previous";
    const auto unrelated = dir / "slot-s1-7.json", second = dir / "slot-s2-8.json";
    const auto valid = Bytes(file), firstBytes = Bytes(unrelated), otherBytes = Bytes(second);
    CHECK(!valid.empty() && !firstBytes.empty() && !otherBytes.empty());
    ProfileStore detached(dir, "s2", 7, {b});
    CHECK(!detached.Find(a) && !detached.Set(a, race) && detached.Preferences().Dump() == prefs.Dump());
    CHECK(detached.Set(b, race) && detached.Save() && Bytes(previous) == valid);
    CHECK(!one.Save() && !one.Message().empty()); // Stale session.
    ProfileStore attached(dir, "s2", 7, {a, b});
    CHECK(attached.Find(a) && attached.Find(b) && attached.Find(a)->Dump() == race.Dump());
    CHECK(!attached.Find(foreign) && !other.Find(a) && !first.Find(foreign));
    CHECK(!ProfileStore(dir, "../s2", 7, {}).Save() && !ProfileStore(dir, "s2", 7, {a, a}).Save());
    const auto complete = Bytes(file);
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
    CHECK(Bytes(file) == damaged && repair.Recover() && Bytes(file) == valid);
    CHECK(Bytes(dir / "slot-s2-7.json.bak") == damaged && Bytes(previous) == valid && repair.Find(a));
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
    CHECK(retained.HasSpecialCar() && results.Load(records) && results.Find("sample"));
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
