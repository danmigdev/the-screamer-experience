#pragma once

// Screamer 1's own profile (S1-072): a fresh original-style profile kept in the remaster's profile folder, next to
// settings.json (owner decision 5: the original's CONFIG/CHOICE.DAT is never read). Increment 2 keeps the attract
// rotation in it, increment 3 the original options, increment 4a the player's name and the track unlock level, increment
// 4b the last car and track. The record tables and independent unlock awards are optional.
//
// The attract rotation (measured on the original: a fresh profile's first attract race runs on track 1, each new
// attract on the next track, through all six): attractTrack is the original track number (1..6) of the next attract.
// The remaster offers the installed S1 tracks of that order; a track not installed is passed over, so with MAP1 alone
// every attract runs on MAP1 while the counter still moves on.

#include "S1Records.h"
#include "S1Championship.h"
#include "S1RaceView.h"
#include "S1Stereo.h"

#include <algorithm>
#include <string>
#include <vector>

class ContentIndex;
struct ContentTrack;

struct S1Profile
{
    static constexpr int kTracks = 6; // forward tracks, also the attract and VIEW RECORDS rotation
    static constexpr int kLayouts = 2 * kTracks;
    s1championship::Progress championship;
    int attractTrack = 1; // 1..6
    // The original's OPTIONS (S1-072 increment 3a), with the original's defaults: HI DETAIL, the second difficulty,
    // LAP NUMBER 3, SPEECH ON, MUSIC ON. ENTER steps each to its next value, round (measured): DETAIL 0 LOW, 1 MID,
    // 2 HI; DIFFICULTY the OPTIONS' three regular values and the bonus choice (the file keeps their difficulty files' letters,
    // A / B / C / E: s1difficulty below); laps 3, 5, 10, 25. Their effects (increment 3b) on the S1 sessions started from
    // the S1 pages: Frontend::S1SessionArgs and the namespaces below.
    int detail = 2;
    static constexpr int kOverdrive = 4; // optional remaster step after the earned choice
    int difficulty = 1;
    int laps = 3;
    S1Levels stereo = {75, 75, 75};
    bool speech = true;
    bool music = true;
    S1RaceView raceView;
    static constexpr int kLaps[4] = {3, 5, 10, 25};
    int LapIndex() const; // 0..3
    void NextDetail() { detail = (detail + 1) % 3; }
    void NextDifficulty()
    {
        const int choices = HasOverdrive() ? 5 : HasExtraDifficulty() && (!shortcutDifficulty_ || offeredBonuses_) ? 4 : 3;
        difficulty = difficulty >= choices - 1 ? 0 : difficulty + 1;
        if (shortcutDifficulty_) extraDifficulty_ = shortcutDifficulty_ = false;
    }
    void SelectExtraDifficulty()
    {
        if (!extraDifficulty_ && !offeredBonuses_) shortcutDifficulty_ = true;
        extraDifficulty_ = true;
        difficulty = 3;
    }
    void NextLaps() { laps = kLaps[(LapIndex() + 1) % 4]; }
    // The player's name and the track unlock level (S1-072 increment 4a). The name: three letters A..Z, entered on the
    // ENTER YOUR NAME ring; a fresh profile's is GRA (measured: a fresh copy of the original shows it; none of the
    // user's extracted data files holds it, docs/plans/20261204_002509_s1_front_inc4a_name_track.md). The unlock level:
    // how many forward tracks TRACK SELECTION offers, initially three (owner decision 5). A profile with all six
    // forward tracks still needs the final league award to open the six reverse layouts.
    static constexpr int kNameLength = 3;
    static constexpr const char* kFreshName = "GRA";
    static constexpr int kFreshTracks = 3;
    std::string name = kFreshName;
    int tracks = kFreshTracks; // 1..6

    // Earned awards. The championship and cheats share these operations.
    void UnlockTracks(int level = kTracks);
    // Awards are available immediately, before the next race or normal exit saves them.
    void OfferLeagueAwards(int league);
    void SaveCareer(const s1championship::Progress& progress);
    void UnlockReverseTracks()
    {
        UnlockTracks();
        if (!reverseTracks_) trackNotice_ = true;
        reverseTracks_ = true;
    }
    void SelectForwardTracks()
    {
        UnlockTracks();
        reverseTracks_ = false;
        offeredTracks_ = std::min(offeredTracks_, kTracks);
        if (track > kTracks) track = 0;
    }
    bool TakeTrackNotice()
    {
        const bool pending = trackNotice_ || offeredNotice_;
        trackNotice_ = offeredNotice_ = false;
        return pending;
    }
    void UnlockSpecialCar() { specialCar_ = true; }
    void UnlockExtraDifficulty() { extraDifficulty_ = true; shortcutDifficulty_ = false; }
    void AwardLeague(int league); // 1..4, called on victory only. Awards cannot be lost or earned twice.

    // Effective access. The developer override is never serialized.
    void UnlockAllForSession() { unlockAllForSession_ = true; }
    bool HasReverseTracks() const { return reverseTracks_ || offeredTracks_ == kLayouts || unlockAllForSession_; }
    bool HasSpecialCar() const { return specialCar_ || offeredBonuses_ || unlockAllForSession_; }
    bool HasExtraDifficulty() const { return extraDifficulty_ || offeredBonuses_ || unlockAllForSession_; }
    bool HasOverdrive() const { return overdrive_ || unlockAllForSession_; }
    void CheckOverdriveWin(const S1RaceResult& result)
    {
        // A temporary shortcut or test session must never turn into a permanent award.
        if (difficulty == 3 && extraDifficulty_ && !shortcutDifficulty_ && !unlockAllForSession_ &&
            result.racedRivals && result.finished && !result.timeOver && result.position == 1)
            overdrive_ = true;
    }
    int UnlockedTracks() const { return HasReverseTracks() ? kLayouts : std::clamp(std::max(tracks, offeredTracks_), 1, kTracks); }
    // The last NORMAL GAME race (S1-072 increment 4b; the original keeps the last car): the car (the user's CARDAT.TXT
    // entry, 0.., a fresh profile the first: measured, a fresh copy's car row opens on it) and the track (1..12; 0 = none
    // yet: TRACK SELECTION opens on the settings' last S1 track, as before). Older files have neither: the fresh values.
    static constexpr int kMaxCars = 64;
    int car = 0;
    int track = 0;
    // The record tables (S1-072 increment 5b, src/S1Records.h): per layout, five best laps and five best
    // totals with their names; a fresh profile's are the fresh tables (measured: 03.00.00 and 15.00.00 under GRA). Older
    // files have none: the fresh tables. Only the tracks whose tables differ from the fresh ones are written, so a profile
    // that never entered a record keeps its file as it was.
    S1TrackRecords records[kLayouts];
    S1TrackRecords& Records(int layout) { return records[std::clamp(layout, 1, kLayouts) - 1]; }
    const S1TrackRecords& Records(int layout) const { return records[std::clamp(layout, 1, kLayouts) - 1]; }
    // A valid name: exactly three letters A..Z (anything else reads as the fresh name).
    static bool ValidName(const std::string& n);

    bool Load(const std::wstring& path);       // false: missing or unreadable (a fresh profile stays)
    bool Save(const std::wstring& path) const; // whole file, temporary file + rename
    std::string ToJson() const;
    // false: not a Screamer 1 profile. A difficulty that is not one of the three letters (a value an older build wrote,
    // another file's letter, anything else) is not converted: the default difficulty, the rest of the profile as read,
    // and *unknownDifficulty (when given) set. A file without a difficulty (increment 2's): the default, not reported.
    bool FromJson(const std::string& text, bool* unknownDifficulty = nullptr);
    // s1_profile.json in the folder of the settings file (empty settings path: none).
    static std::wstring PathFor(const std::wstring& settingsPath);

private:
    bool trackNotice_ = false;
    bool offeredNotice_ = false;
    bool shortcutDifficulty_ = false;
    int offeredTracks_ = 0;
    bool offeredBonuses_ = false;
    bool reverseTracks_ = false;
    bool specialCar_ = false;
    bool extraDifficulty_ = false;
    bool overdrive_ = false;
    bool unlockAllForSession_ = false;
    bool Apply(const class Json& j, bool* unknownDifficulty);
};

// DETAIL: how far the game draws (owner decision 7). Measured on the original (S1-072 increment 3b, DOSBox session 2:
// guest memory at the grid of a HI race on MAP1): the game's far depths per level, 27808 / 27808 / 43808 units for
// LOW / MID / HI (256 units per metre: 108.6 / 108.6 / 171.1 m), 43808 in use at HI. They are behavioural constants
// of the original's engine, the same for every track: its programs hold them, no data file does (the user's extracted
// files searched as 16- and 32-bit integers, their negatives, floats and text; evidence in the increment's plan),
// so they are not read through the local generation. The remaster's HI keeps the
// engine's full drawing (the default race unchanged; the original's HI is its farthest level); LOW and MID draw to
// the original's depth, as their meaning in the original.
namespace s1detail
{
constexpr float kUnitsPerMetre = 256.0f;
constexpr float kDepthUnits[3] = {27808.0f, 27808.0f, 43808.0f}; // LOW, MID, HI
// The engine's view distance for a DETAIL level (m along the view axis; 0 = the full drawing).
inline float ViewDistance(int detail) { return detail >= 2 || detail < 0 ? 0.0f : kDepthUnits[detail] / kUnitsPerMetre; }
// HI draws moving objects as far as the track, including in the mirrors.
// LOW omits them. MID uses the same depth in front of and behind the eye.
inline bool ShowsScenery(int detail, float depth)
{
    if (detail == 0) return false;
    const float limit = ViewDistance(detail);
    return limit == 0.0f || (depth >= -limit && depth <= limit);
}
} // namespace s1detail

// The remaster's additional setting uses the same file E for clocks, the grid and old profile readers.
namespace s1difficulty
{
inline char File(int d) { return d <= 0 ? 'A' : d == 1 ? 'B' : d >= 3 ? 'E' : 'C'; }
} // namespace s1difficulty

// The original layout number of an index track: 1..6 for MAPn, 7..12 for MAPnI, else 0.
int S1TrackNumber(const ContentTrack& t);
// The six shared sets of art and music. Keep the layout number for racing, records, ghosts and replays.
inline int S1ForwardTrack(int layout)
{
    return layout > S1Profile::kTracks && layout <= S1Profile::kLayouts ? layout - S1Profile::kTracks : layout;
}
// The attract race's track for the rotation counter: the first installed S1 track at or after `counter` (1..6,
// wrapping); its number in `number`. Null when the index has no S1 track of the original six.
const ContentTrack* S1AttractTrack(const ContentIndex& index, int counter, int& number);
// The counter after an attract on track `number`: the next of the six.
inline int S1NextAttract(int number) { return number % S1Profile::kTracks + 1; }
