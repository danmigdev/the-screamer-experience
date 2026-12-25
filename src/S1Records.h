#pragma once

// The original Screamer 1's race clocks and record tables (S1-072 increment 5b): pure models, independent of any device.
// src/Race.cpp runs the clocks of the classic NORMAL GAME race started from the S1 pages, Screamer 1's profile
// (src/S1Profile.*) keeps the tables, the front end (src/Frontend.*) enters a finished race and shows VIEW RECORDS, the
// HUD (src/Overlay.cpp) and src/S1FrontView.* draw them.
//
// Every rule and number below was measured on the original running under DOSBox (guest memory, its frame buffer, its DAC
// and its own audio recording; docs/plans/20261204_043930_s1_front_inc5b_hud_records.md), never taken from its code.

#include <string>
#include <vector>

namespace s1records
{
// Per track: kRows best laps and kRows best totals, each with a three-letter name. A fresh profile's rows are kFreshLap
// and kFreshTotal seconds under the fresh name (measured: a fresh copy of the original shows 5 x 03.00.00 and
// 5 x 15.00.00 under GRA on every track's records screen; its memory holds the six tracks' tables so).
constexpr int kTracks = 6;
constexpr int kRows = 5;
constexpr double kFreshLap = 180.0;
constexpr double kFreshTotal = 900.0;
constexpr const char* kFreshName = "GRA";
// Only a race of kTotalLaps laps enters its total (LAP NUMBER's first value; the others enter the best lap only).
constexpr int kTotalLaps = 3;
} // namespace s1records

// VIEW RECORDS' track screen (measured on the original's displayed frames, frame units of the 640 x 400 screen): the
// track's LOADnH picture; the box kBox (x0, y0, x1, y1) darkened kBoxSteps times by the race screen's 0.75 (measured x 0.553:
// 0.7435 per application); every line centred by the race screen's rule (S1CentredX on the advances, the glyphs one unit
// right of their cells) in the picture's palette: the track's name (MENU.TXT's word) in MENUH.FNT face kTitleFace at
// kTitleY, the headings (face kHeadingFace) at kTotalsY and kLapsY, the rows (face kRowFace, fixed pitch: the widest glyph
// + 2) "<n>. <name> <mm.ss.hh> <R>" of kRowCells cells from kTotalRowsY / kLapRowsY, kRowPitch apart; ramp kTextRamp, the
// chosen total kChosenRamp. The picture fades in over kFadeIn (after the pages' 0.5 s leave); ESC: black at once, the list
// page fades in from outside.
namespace s1recview
{
constexpr float kBox[4] = {96.0f, 72.0f, 548.0f, 392.0f};
constexpr int kBoxSteps = 2;
constexpr int kTitleFace = 3, kHeadingFace = 0, kRowFace = 1;
constexpr float kTitleY = 4.0f, kTotalsY = 80.0f, kLapsY = 240.0f, kTotalRowsY = 120.0f, kLapRowsY = 280.0f, kRowPitch = 20.0f;
constexpr int kRowCells = 17;
constexpr int kTextRamp = 0, kChosenRamp = 1;
constexpr double kFadeIn = 0.5;
} // namespace s1recview

// One row of a table: the time (s), the name, and the replay kept with it (a total; 0 = none, the "R" of VIEW RECORDS;
// increment 6 keeps the replays).
struct S1RecordRow
{
    double time = 0.0;
    std::string name;
    int replay = 0;
};

// One track's tables, fastest first; a default one holds the fresh rows.
struct S1TrackRecords
{
    S1RecordRow laps[s1records::kRows] = {{s1records::kFreshLap, s1records::kFreshName, 0},
                                          {s1records::kFreshLap, s1records::kFreshName, 0},
                                          {s1records::kFreshLap, s1records::kFreshName, 0},
                                          {s1records::kFreshLap, s1records::kFreshName, 0},
                                          {s1records::kFreshLap, s1records::kFreshName, 0}};
    S1RecordRow totals[s1records::kRows] = {{s1records::kFreshTotal, s1records::kFreshName, 0},
                                            {s1records::kFreshTotal, s1records::kFreshName, 0},
                                            {s1records::kFreshTotal, s1records::kFreshName, 0},
                                            {s1records::kFreshTotal, s1records::kFreshName, 0},
                                            {s1records::kFreshTotal, s1records::kFreshName, 0}};
    static S1TrackRecords Fresh() { return S1TrackRecords(); }
    bool IsFresh() const;
    // A new time goes in above the first row it is not slower than (the rows below move down, the last one drops out).
    // Returns its row (0..), or -1 when it is slower than every row.
    int EnterLap(double seconds, const std::string& name);
    int EnterTotal(double seconds, const std::string& name, int replay = 0);
    double LapRecord() const { return laps[0].time; } // the track's lap record: the BEST LAP clock's start
};

// How a NORMAL GAME race ended for the records and for PLAY AGAIN?'s next race.
struct S1RaceResult
{
    bool finished = false;  // the laps done (not out of time, not left with ESC)
    int laps = 0;           // the race's LAP NUMBER
    double total = 0.0;     // the total time (s): from the first crossing of the line to the finish
    double bestLap = 0.0;   // this race's best lap (s; 0 = none)
    double lapToBeat = 0.0; // the BEST LAP clock when the race ended (s)
    int position = 0;
    bool timeOver = false;
    bool racedRivals = false; // a human race against opponents with the clock running
};

// The race's entry into a track's tables (after PLAY AGAIN? is answered): a finished race only; its best lap always, its
// total only in a kTotalLaps race; both under the profile's name. lapRow / totalRow: the rows taken (-1 none).
void S1EnterResult(S1TrackRecords& records, const S1RaceResult& race, const std::string& name, int* lapRow = nullptr,
                   int* totalRow = nullptr);
// The BEST LAP clock of the race PLAY AGAIN?'s YES starts: after a finished race that race's best lap (measured: the
// clock shows it even when it is slower than the record), otherwise the clock as it stood.
double S1NextLapToBeat(const S1RaceResult& race);

// "mm.ss.hh" as VIEW RECORDS prints a time (minutes, seconds, hundredths, truncated, two digits each).
std::string S1RecordTimeText(double seconds);
// A row of VIEW RECORDS: "<n>. <name> <time> <R>", kRowCells characters (the last a blank without a kept replay).
std::string S1RecordLine(int row, const S1RecordRow& r);

// The race screen's clocks of a NORMAL GAME race (measured on the original, increment 5b): TOTAL and LAP TIME stay at
// zero until the car first crosses the line (the grid lies behind it: about 5.3 s after GO on the first track), then
// run from it; each later crossing (after the lap's markers) completes a lap: LAP TIME starts again, the lap is checked
// against the BEST LAP clock (it starts at the track's lap record and takes every faster lap; at 0, TIME ATTACK without a
// ghost, nothing takes it: increment 7a, measured). The race over for the car
// (the last lap done, or out of time and stopped): TOTAL, LAP TIME, POSITION and the lap count stop where they are (the
// finish leaves LAP TIME at zero: it starts again at the line). Times are race-clock seconds.
class S1RaceClocks
{
public:
    void Start(double lapToBeat, int laps);
    // The car crossed the line at race clock t. Returns the lap just completed (s), or 0 for the first crossing.
    double Line(double t);
    // The race is over for the car at race clock t (out of time; the finish calls it itself) at position `position`.
    void Over(double t, int position);
    bool Started() const { return started_; }       // the first crossing happened
    int LapsDone() const { return lapsDone_; }
    bool Finished() const { return lapsDone_ >= laps_ && laps_ > 0; }
    bool IsOver() const { return over_; }
    double Total(double now) const;
    double LapTime(double now) const;
    double LapToBeat() const { return lapToBeat_; }
    double BestLap() const { return bestLap_; }    // this race's best lap (0: none yet)
    double FinishTotal() const { return Finished() ? lastLine_ - firstLine_ : 0.0; }
    int Lap() const;                                // the lap the HUD shows (1..laps)
    int Position(int live) const { return over_ && position_ > 0 ? position_ : live; }
    void SetFinishPosition(int position) { if (over_ && position_ <= 0) position_ = position; }

private:
    double lapToBeat_ = s1records::kFreshLap, bestLap_ = 0.0;
    double firstLine_ = 0.0, lastLine_ = 0.0, overAt_ = 0.0;
    int laps_ = 3, lapsDone_ = 0, position_ = 0;
    bool started_ = false, over_ = false;
};
