#pragma once

// Lap records of the player's races (quick races and time trials): the best lap per track file
// and car model, saved as JSON (records.json in the settings folder, --records FILE). The key is
// "<track file stem>|<model index in that file>", the same for the engine and the menus.

#include <map>
#include <string>
#include <utility>

struct LapRecord
{
    float bestLap = 0.0f;   // s (0 = none)
    float bestRace = 0.0f;  // s, a finished race (0 = none)
    int raceLaps = 0;       // laps of that race
    std::string date;       // of the best lap, YYYY-MM-DD HH:MM
    std::string ghost;      // ghost file of the best lap (file name in the ghost folder), or empty
};

class RecordBook
{
public:
    bool Load(const std::wstring& path); // a missing file is an empty book (true)
    bool Save(const std::wstring& path) const;
    const LapRecord* Find(const std::string& key) const;
    // Offers a lap: true (and stored) when it beats the record.
    bool OfferLap(const std::string& key, float lap, const std::string& ghostFile = std::string());
    bool OfferRace(const std::string& key, float time, int laps);
    size_t Size() const { return records_.size(); }

    static std::string Key(const std::wstring& trackFile, int model);
    static std::wstring DefaultFile(); // <settings folder>\records.json
    static std::wstring GhostFolder(); // <settings folder>\ghosts\ (created)
    static std::string Now();

private:
    std::map<std::string, LapRecord> records_;
};

// "1:23.45" (or "-:--.--" for none).
std::string FormatLapTime(double seconds);
