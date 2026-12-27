#include "Records.h"

#include "Common.h"
#include "SaveJson.h"
#include "Settings.h"

#include <cmath>
#include <ctime>
#include <limits>

namespace
{
constexpr const char* kFormat = "openscreamer-records";
constexpr int kVersion = 1;

bool StoredTime(const Json& value)
{
    const double seconds = value.Number(-1);
    return seconds >= 0.0 && seconds <= std::numeric_limits<float>::max();
}

savefile::State ReadBook(const std::wstring& path, Json& j)
{
    const auto state = savefile::ReadJson(path, j, kFormat, kVersion);
    if (state != savefile::State::Valid) return state;
    if (!j["records"].IsObject()) return savefile::State::Damaged;
    for (const auto& m : j["records"].Members())
    {
        const Json& row = m.second;
        const double laps = row["race_laps"].Number(-1);
        if (!row.IsObject() || !StoredTime(row["best_lap"]) || !StoredTime(row["best_race"]) ||
            !(laps >= 0 && laps <= INT_MAX && laps == std::floor(laps)) ||
            !row["date"].IsString() || !row["ghost"].IsString())
            return savefile::State::Damaged;
    }
    return state;
}
} // namespace

std::string FormatLapTime(double seconds)
{
    if (!(seconds > 0.0)) return "-:--.--";
    const double rounded = seconds * 100.0 + 0.5;
    if (rounded >= double(INT_MAX) + 1.0) return "-:--.--";
    const int cs = static_cast<int>(rounded);
    char buf[32];
    std::snprintf(buf, sizeof(buf), "%d:%02d.%02d", cs / 6000, (cs / 100) % 60, cs % 100);
    return buf;
}

std::string RecordBook::Key(const std::wstring& trackFile, int model)
{
    size_t slash = trackFile.find_last_of(L"/\\");
    std::wstring stem = slash == std::wstring::npos ? trackFile : trackFile.substr(slash + 1);
    const size_t dot = stem.find_last_of(L'.');
    if (dot != std::wstring::npos) stem.resize(dot);
    return WideToUtf8(stem) + "|" + std::to_string(model);
}

std::wstring RecordBook::DefaultFile() { return FrontendSettings::Folder() + L"records.json"; }

std::wstring RecordBook::GhostFolder()
{
    const std::wstring dir = FrontendSettings::Folder() + L"ghosts\\";
    CreateDirectoryW(dir.c_str(), nullptr);
    return dir;
}

std::string RecordBook::Now()
{
    const std::time_t t = std::time(nullptr);
    std::tm tm = {};
    localtime_s(&tm, &t);
    char buf[32];
    std::strftime(buf, sizeof(buf), "%Y-%m-%d %H:%M", &tm);
    return buf;
}

bool RecordBook::Load(const std::wstring& path)
{
    records_.clear();
    Json j;
    const auto state = ReadBook(path, j);
    if (state != savefile::State::Valid) return state == savefile::State::Missing;
    for (const auto& m : j["records"].Members())
    {
        LapRecord r;
        r.bestLap = float(m.second["best_lap"].Number());
        r.bestRace = float(m.second["best_race"].Number());
        r.raceLaps = m.second["race_laps"].Int();
        r.date = m.second["date"].String();
        r.ghost = m.second["ghost"].String();
        records_[m.first] = r;
    }
    return true;
}

bool RecordBook::Save(const std::wstring& path) const
{
    Json j = Json::MakeObject();
    j.Set("format", kFormat);
    j.Set("version", kVersion);
    Json recs = Json::MakeObject();
    for (const auto& kv : records_)
    {
        Json r = Json::MakeObject();
        r.Set("best_lap", double(kv.second.bestLap));
        r.Set("best_race", double(kv.second.bestRace));
        r.Set("race_laps", kv.second.raceLaps);
        r.Set("date", kv.second.date);
        r.Set("ghost", kv.second.ghost);
        recs.Set(kv.first, r);
    }
    j.Set("records", recs);
    const std::string text = j.Dump();
    return savefile::WriteBytes(path, text.data(), text.size(), [&] {
        Json old;
        return ReadBook(path, old);
    });
}

const LapRecord* RecordBook::Find(const std::string& key) const
{
    const auto it = records_.find(key);
    return it == records_.end() ? nullptr : &it->second;
}

bool RecordBook::OfferLap(const std::string& key, float lap, const std::string& ghostFile)
{
    if (!std::isfinite(lap) || lap <= 1.0f) return false;
    LapRecord& r = records_[key];
    if (r.bestLap > 0.0f && r.bestLap <= lap) return false;
    r.bestLap = lap;
    r.date = Now();
    // A faster lap without a recording must not advertise the previous lap's ghost.
    r.ghost = ghostFile;
    return true;
}

bool RecordBook::OfferRace(const std::string& key, float time, int laps)
{
    if (!std::isfinite(time) || time <= 1.0f || laps <= 0) return false;
    LapRecord& r = records_[key];
    if (r.bestRace > 0.0f && r.raceLaps == laps && r.bestRace <= time) return false;
    if (r.bestRace > 0.0f && r.raceLaps != laps && r.raceLaps > laps) return false; // keep the longer race
    r.bestRace = time;
    r.raceLaps = laps;
    return true;
}
