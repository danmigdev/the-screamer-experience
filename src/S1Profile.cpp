#include "S1Profile.h"

#include "Common.h"
#include "ContentIndex.h"
#include "SaveJson.h"

#include <algorithm>
#include <cctype>
#include <cstdio>

namespace
{
constexpr const char* kFormat = "tse-s1-profile";
// Fields added since (the options) are optional, older files keep the defaults. The difficulty is
// its file's letter (issue #84): the value an older build wrote is not converted, it reads as the default difficulty
// and the rest of the file as before, so the version stays.
constexpr int kVersion = 1;
const char* const kDetail[3] = {"low", "mid", "hi"};

int Pick(const std::string& v, const char* const* names, int count, int fallback)
{
    for (int i = 0; i < count; ++i)
        if (v == names[i]) return i;
    return fallback;
}

// The OPTIONS' difficulty (0..2) of its difficulty file's letter (s1difficulty::File), either case; -1 for anything else.
int DifficultyOfLetter(const Json& v, bool extra)
{
    const std::string& s = v.String(); // empty for a value that is not a string
    if (s.size() != 1) return -1;
    const char c = char(std::toupper(static_cast<unsigned char>(s[0])));
    for (int d = 0; d < (extra ? 4 : 3); ++d)
        if (c == s1difficulty::File(d)) return d;
    return -1;
}
} // namespace

int S1Profile::LapIndex() const
{
    for (int i = 0; i < 4; ++i)
        if (laps == kLaps[i]) return i;
    return 0;
}

void S1Profile::UnlockTracks(int level)
{
    if (level <= tracks || level > kTracks) return;
    tracks = level;
    trackNotice_ = true;
}

void S1Profile::OfferLeagueAwards(int league)
{
    if (league <= 0 || league > s1championship::kLeagues) return;
    const bool finalWin = league == s1championship::kLeagues;
    if (finalWin) offeredBonuses_ = true;
    const int level = finalWin ? kLayouts : kFreshTracks + league;
    if (reverseTracks_ || level <= std::max(tracks, offeredTracks_)) return;
    offeredTracks_ = level;
    offeredNotice_ = true;
}

void S1Profile::SaveCareer(const s1championship::Progress& progress)
{
    championship = progress;
    tracks = std::max(tracks, std::min(kTracks, offeredTracks_));
    if (offeredTracks_ == kLayouts) reverseTracks_ = true;
    offeredTracks_ = 0;
    if (offeredBonuses_)
    {
        UnlockSpecialCar();
        UnlockExtraDifficulty();
        offeredBonuses_ = false;
    }
    trackNotice_ = trackNotice_ || offeredNotice_;
    offeredNotice_ = false;
}

void S1Profile::AwardLeague(int league)
{
    constexpr int finalLeague = kTracks - kFreshTracks + 1;
    if (league < 1 || league > finalLeague) return;
    if (league < finalLeague)
    {
        UnlockTracks(kFreshTracks + league);
        return;
    }
    UnlockReverseTracks();
    UnlockSpecialCar();
    UnlockExtraDifficulty();
}

std::string S1Profile::ToJson() const
{
    Json j = Json::MakeObject();
    j.Set("format", kFormat);
    j.Set("version", kVersion);
    j.Set("attract_track", attractTrack);
    j.Set("detail", kDetail[std::clamp(detail, 0, 2)]);
    j.Set("difficulty", std::string(1, s1difficulty::File(difficulty >= 3 && !extraDifficulty_ ? 0 : difficulty)));
    if (overdrive_) j.Set("overdrive_unlocked", true);
    if (overdrive_ && difficulty == kOverdrive) j.Set("overdrive_selected", true);
    j.Set("laps", kLaps[LapIndex()]);
    j.Set("cd_volume", stereo[0]);
    j.Set("effects_volume", stereo[1]);
    j.Set("fm_volume", stereo[2]);
    j.Set("speech", speech);
    j.Set("music", music);
    if (raceView.key >= 1 && raceView.key <= 4 && raceView.key != S1RaceView{}.key) j.Set("race_view", raceView.key);
    if (raceView.radar >= 0 && raceView.radar <= 3 && raceView.radar != S1RaceView{}.radar) j.Set("radar", raceView.radar);
    j.Set("name", ValidName(name) ? name : std::string(kFreshName));
    j.Set("tracks", std::clamp(tracks, 1, kTracks));
    if (reverseTracks_) j.Set("reverse_tracks", true);
    if (specialCar_) j.Set("special_car", true);
    if (extraDifficulty_) j.Set("extra_difficulty", true);
    if (shortcutDifficulty_ && difficulty == 3) j.Set("selected_extra", true);
    if (trackNotice_) j.Set("track_notice", true);
    j.Set("car", std::clamp(car, 0, kMaxCars - 1));
    // A temporary test override must not turn a reverse selection into a different forward track on disk.
    j.Set("track", track >= 1 && track <= (reverseTracks_ ? kLayouts : kTracks) ? track : 0);
    if (championship.Restorable() && (championship.league || !championship.rows.empty()))
    {
        Json saved = Json::MakeObject(), results = Json::MakeArray();
        saved.Set("league", championship.league);
        for (const auto& result : championship.rows)
        {
            Json row = Json::MakeObject();
            row.Set("position", result.place);
            row.Set("hundredths", result.hundredths);
            results.Push(row);
        }
        saved.Set("results", results);
        j.Set("championship", saved);
    }
    // Increment 5b: the record tables of the tracks that differ from the fresh ones (none: no member, the file as before).
    Json tables = Json::MakeArray();
    for (int t = 1; t <= kLayouts; ++t)
    {
        const S1TrackRecords& r = Records(t);
        if (r.IsFresh()) continue;
        Json table = Json::MakeObject();
        table.Set("track", t);
        for (const char* kind : {"laps", "totals"})
        {
            const bool lapRows = kind[0] == 'l';
            Json rows = Json::MakeArray();
            for (int i = 0; i < s1records::kRows; ++i)
            {
                const S1RecordRow& row = lapRows ? r.laps[i] : r.totals[i];
                Json item = Json::MakeObject();
                item.Set("time", row.time);
                item.Set("name", ValidName(row.name) ? row.name : std::string(kFreshName));
                if (!lapRows) item.Set("replay", std::max(0, row.replay));
                rows.Push(item);
            }
            table.Set(kind, rows);
        }
        tables.Push(table);
    }
    if (tables.Size() > 0) j.Set("records", tables);
    return j.Dump(2);
}

bool S1Profile::ValidName(const std::string& n)
{
    if (n.size() != size_t(kNameLength)) return false;
    for (char c : n)
        if (c < 'A' || c > 'Z') return false;
    return true;
}

bool S1Profile::FromJson(const std::string& text, bool* unknownDifficulty)
{
    if (unknownDifficulty) *unknownDifficulty = false;
    Json j;
    if (!Json::Parse(text, j) || savefile::CheckJson(j, kFormat, kVersion) != savefile::State::Valid) return false;
    Apply(j, unknownDifficulty);
    return true;
}

// Report damaged unlocks or record tables so a save retains the original bytes.
bool S1Profile::Apply(const Json& j, bool* unknownDifficulty)
{
    *this = S1Profile();
    const int n = j["attract_track"].Int(1);
    attractTrack = n >= 1 && n <= kTracks ? n : 1;
    const S1Profile defaults;
    detail = Pick(j["detail"].String(), kDetail, 3, defaults.detail);
    // The difficulty: its file's letter. Anything else is not converted: the default (an increment 2 file has none).
    const int d = DifficultyOfLetter(j["difficulty"], j["extra_difficulty"].Bool());
    difficulty = d >= 0 ? d : defaults.difficulty;
    if (d < 0 && j.Has("difficulty") && unknownDifficulty) *unknownDifficulty = true;
    laps = j["laps"].Int(defaults.laps);
    laps = kLaps[LapIndex()];
    stereo = {j["cd_volume"].Int(75), j["effects_volume"].Int(75), j["fm_volume"].Int(75)};
    for (int& v : stereo) if (v < 0 || v > 100) v = 75;
    speech = j["speech"].IsBool() ? j["speech"].Bool() : defaults.speech;
    music = j["music"].IsBool() ? j["music"].Bool() : defaults.music;
    const double view = j["race_view"].Number(-1), radar = j["radar"].Number(-1);
    if (view >= 1 && view <= 4 && view == int(view)) raceView.key = int(view);
    if (radar >= 0 && radar <= 3 && radar == int(radar)) raceView.radar = int(radar);
    // Increment 4a's fields (optional: an older file keeps the fresh name and three tracks).
    const std::string nm = j["name"].String();
    name = ValidName(nm) ? nm : defaults.name;
    // Json::Int rounds fractions. A damaged level must never open the next track.
    const double level = j["tracks"].Number();
    bool intact = !j.Has("tracks") || (level >= 1 && level <= kTracks && int(level) == level);
    tracks = intact && j.Has("tracks") ? int(level) : defaults.tracks;
    for (const char* key : {"reverse_tracks", "special_car", "extra_difficulty", "track_notice", "selected_extra",
                            "overdrive_unlocked", "overdrive_selected"})
        if (j.Has(key) && !j[key].IsBool()) intact = false;
    reverseTracks_ = tracks == kTracks && j["reverse_tracks"].Bool();
    if (j["reverse_tracks"].Bool() && !reverseTracks_) intact = false;
    specialCar_ = j["special_car"].Bool();
    extraDifficulty_ = j["extra_difficulty"].Bool();
    shortcutDifficulty_ = j["selected_extra"].Bool() && extraDifficulty_ && difficulty == 3;
    overdrive_ = j["overdrive_unlocked"].Bool() && extraDifficulty_ && !shortcutDifficulty_;
    if (overdrive_ && difficulty == 3 && j["overdrive_selected"].Bool()) difficulty = kOverdrive;
    trackNotice_ = j["track_notice"].Bool() && tracks > kFreshTracks;
    // Increment 4b's fields (optional: an older file keeps the first car and no last track).
    const int c = j["car"].Int(defaults.car);
    car = c >= 0 && c < kMaxCars ? c : defaults.car;
    const int r = j["track"].Int(defaults.track);
    track = r >= 0 && r <= (reverseTracks_ ? kLayouts : kTracks) ? r : defaults.track;
    if (j.Has("championship"))
    {
        const auto& saved = j["championship"];
        const auto& results = saved["results"];
        auto number = [](const Json& value) {
            const double v = value.Number(-1);
            return v >= 0 && v <= 599999 && int(v) == v ? int(v) : -1;
        };
        s1championship::Progress read;
        read.league = number(saved["league"]);
        if (results.IsArray() && results.Size() <= s1championship::kRounds)
        {
            for (size_t i = 0; i < results.Size(); ++i)
                read.rows.push_back({number(results[i]["position"]), number(results[i]["hundredths"])});
            if (read.Restorable()) championship = read;
            else intact = false;
        }
        else intact = false;
    }
    // Increment 5b's record tables (optional: an older file keeps the fresh tables). A table with a bad row (no positive
    // time, rows out of order, not five rows) stays fresh; a bad name reads as the fresh name.
    const Json& tables = j["records"];
    if (j.Has("records") && !tables.IsArray()) intact = false;
    bool seen[kLayouts] = {};
    for (size_t k = 0; k < tables.Size(); ++k)
    {
        const Json& table = tables[k];
        const int tr = table["track"].Int(0);
        if (tr < 1 || tr > kLayouts || seen[tr - 1])
        {
            intact = false;
            continue;
        }
        seen[tr - 1] = true;
        S1TrackRecords read;
        bool ok = true;
        for (const char* kind : {"laps", "totals"})
        {
            const bool lapRows = kind[0] == 'l';
            const Json& rows = table[kind];
            if (!rows.IsArray() || rows.Size() != size_t(s1records::kRows))
            {
                ok = false;
                break;
            }
            S1RecordRow* out = lapRows ? read.laps : read.totals;
            for (int i = 0; i < s1records::kRows; ++i)
            {
                S1RecordRow& row = out[i];
                row.time = rows[i]["time"].Number(-1.0);
                const std::string rn = rows[i]["name"].String();
                row.name = ValidName(rn) ? rn : std::string(kFreshName);
                row.replay = lapRows ? 0 : std::max(0, rows[i]["replay"].Int(0));
                if (!(row.time > 0.0) || row.time > 5999.99 || (i > 0 && row.time < out[i - 1].time)) ok = false;
            }
        }
        if (ok) Records(tr) = read;
        else intact = false;
    }
    return intact;
}

bool S1Profile::Load(const std::wstring& path)
{
    Json j;
    if (path.empty() || savefile::ReadJson(path, j, kFormat, kVersion) != savefile::State::Valid)
    {
        *this = S1Profile();
        return false;
    }
    bool unknownDifficulty = false;
    Apply(j, &unknownDifficulty);
    if (unknownDifficulty)
        LogWarn("S1 profile %s: its difficulty is not a difficulty file's letter A, B or C (an older build's value?): the "
                "default, file %c, is used; the rest of the profile is kept",
                WideToUtf8(path).c_str(), s1difficulty::File(difficulty));
    return true;
}

bool S1Profile::Save(const std::wstring& path) const
{
    const std::string text = ToJson();
    return savefile::WriteBytes(path, text.data(), text.size(), [&] {
        Json old;
        const auto state = savefile::ReadJson(path, old, kFormat, kVersion);
        if (state == savefile::State::Valid && !S1Profile().Apply(old, nullptr)) return savefile::State::Damaged;
        return state;
    });
}

std::wstring S1Profile::PathFor(const std::wstring& settingsPath)
{
    if (settingsPath.empty()) return std::wstring();
    const size_t slash = settingsPath.find_last_of(L"/\\");
    return (slash == std::wstring::npos ? std::wstring() : settingsPath.substr(0, slash + 1)) + L"s1_profile.json";
}

int S1TrackNumber(const ContentTrack& t)
{
    if (t.game != "s1" || t.variant != "original" || t.sets.empty()) return 0;
    std::string b = t.base;
    for (char& c : b) c = char(std::toupper(static_cast<unsigned char>(c)));
    const bool reverse = b.size() == 5 && b[4] == 'I';
    if ((!reverse && b.size() != 4) || b.compare(0, 3, "MAP") != 0 || b[3] < '1' || b[3] > '6') return 0;
    return b[3] - '0' + (reverse ? S1Profile::kTracks : 0);
}

const ContentTrack* S1AttractTrack(const ContentIndex& index, int counter, int& number)
{
    number = 0;
    const int start = counter >= 1 && counter <= S1Profile::kTracks ? counter : 1;
    for (int i = 0; i < S1Profile::kTracks; ++i)
    {
        const int want = (start - 1 + i) % S1Profile::kTracks + 1;
        for (const ContentTrack& t : index.tracks)
            if (S1TrackNumber(t) == want)
            {
                number = want;
                return &t;
            }
    }
    return nullptr;
}
