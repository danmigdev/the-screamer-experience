#include "S1Records.h"

#include <algorithm>
#include <cmath>
#include <cstdio>

bool S1TrackRecords::IsFresh() const
{
    const S1TrackRecords f = Fresh();
    for (int i = 0; i < s1records::kRows; ++i)
        if (laps[i].time != f.laps[i].time || laps[i].name != f.laps[i].name || laps[i].replay != 0 ||
            totals[i].time != f.totals[i].time || totals[i].name != f.totals[i].name || totals[i].replay != 0)
            return false;
    return true;
}

namespace
{
int Enter(S1RecordRow (&rows)[s1records::kRows], double seconds, const std::string& name, int replay)
{
    if (!(seconds > 0.0)) return -1;
    for (int i = 0; i < s1records::kRows; ++i)
        if (seconds <= rows[i].time)
        {
            for (int k = s1records::kRows - 1; k > i; --k) rows[k] = rows[k - 1];
            rows[i] = {seconds, name, replay};
            return i;
        }
    return -1;
}
} // namespace

int S1TrackRecords::EnterLap(double seconds, const std::string& name) { return Enter(laps, seconds, name, 0); }

int S1TrackRecords::EnterTotal(double seconds, const std::string& name, int replay)
{
    return Enter(totals, seconds, name, replay);
}

void S1EnterResult(S1TrackRecords& records, const S1RaceResult& race, const std::string& name, int* lapRow, int* totalRow)
{
    if (lapRow) *lapRow = -1;
    if (totalRow) *totalRow = -1;
    if (!race.finished) return;
    const int l = race.bestLap > 0.0 ? records.EnterLap(race.bestLap, name) : -1;
    const int t = race.laps == s1records::kTotalLaps && race.total > 0.0 ? records.EnterTotal(race.total, name) : -1;
    if (lapRow) *lapRow = l;
    if (totalRow) *totalRow = t;
}

double S1NextLapToBeat(const S1RaceResult& race)
{
    return race.finished && race.bestLap > 0.0 ? race.bestLap : race.lapToBeat;
}

std::string S1RecordTimeText(double seconds)
{
    // Truncated to the hundredth like the race clocks; the epsilon keeps 43.05 stored as 43.0499 at 43.05.
    const long total = std::max(0L, long(std::floor(std::max(0.0, seconds) * 100.0 + 1e-3)));
    char buf[24];
    std::snprintf(buf, sizeof(buf), "%02ld.%02ld.%02ld", std::min(99L, total / 6000), (total / 100) % 60, total % 100);
    return buf;
}

std::string S1RecordLine(int row, const S1RecordRow& r)
{
    // Measured: 17 fixed cells, the R of a kept replay in the last one (blank without).
    char buf[48];
    std::snprintf(buf, sizeof(buf), "%d. %-3.3s %s %s", row + 1, r.name.c_str(), S1RecordTimeText(r.time).c_str(),
                  r.replay > 0 ? "R" : " ");
    return buf;
}

// ---- The race clocks -----------------------------------------------------------------------------------------------

void S1RaceClocks::Start(double lapToBeat, int laps)
{
    *this = S1RaceClocks();
    lapToBeat_ = lapToBeat;
    laps_ = std::max(1, laps);
}

double S1RaceClocks::Line(double t)
{
    if (over_) return 0.0;
    if (!started_)
    {
        started_ = true;
        firstLine_ = lastLine_ = t;
        return 0.0;
    }
    const double lap = t - lastLine_;
    lastLine_ = t;
    ++lapsDone_;
    if (bestLap_ <= 0.0 || lap < bestLap_) bestLap_ = lap;
    // Every faster lap takes the BEST LAP clock; at 0 nothing is to be beaten (S1 TIME ATTACK without a ghost, increment
    // 7a, measured: the clock stays at 00:00:00 after the finished lap).
    if (lap < lapToBeat_) lapToBeat_ = lap;
    if (Finished())
    {
        over_ = true;
        overAt_ = t;
    }
    return lap;
}

void S1RaceClocks::Over(double t, int position)
{
    if (!over_)
    {
        over_ = true;
        overAt_ = t;
    }
    if (position_ <= 0) position_ = position;
}

double S1RaceClocks::Total(double now) const
{
    if (!started_) return 0.0;
    return std::max(0.0, (over_ ? overAt_ : now) - firstLine_);
}

double S1RaceClocks::LapTime(double now) const
{
    if (!started_) return 0.0;
    return std::max(0.0, (over_ ? overAt_ : now) - lastLine_);
}

int S1RaceClocks::Lap() const { return std::min(lapsDone_ + 1, laps_); }
