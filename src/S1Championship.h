#pragma once

#include <cstddef>
#include <string>
#include <vector>

// Standings and resume progress. The most recent attempt is shown even on a loss.
// Resume always starts at the last successful boundary.
namespace s1championship
{
constexpr int kLeagues = 4;
constexpr int kRounds = 6;
constexpr int kLaps = 3;
constexpr int kGrid = 10;
constexpr int kWin = 9;

struct League
{
    int target;
    int lastPlace;
    char difficulty;
    int opponents = kGrid - 1;
};

constexpr League Rules(int league)
{
    if (league == 0) return {42, 3, 'A'};
    if (league == 1) return {46, 3, 'B'};
    if (league == 2) return {50, 3, 'C'};
    if (league == 3) return {54, 1, 'E', 1};
    return {};
}

constexpr double kHz = 70.007141;
enum class Page { Welcome, Standings, Next, Lost, Won, Complete };

inline int Picture(Page page, int league)
{
    if (page == Page::Next) return 5;
    if (page == Page::Lost) return 4;
    if (page == Page::Complete) return 6;
    if (page == Page::Won && league == 2) return 7;
    return league;
}

struct Result
{
    int place = 0;
    int hundredths = 0; // zero for expiration, no place for an abandoned race
    int Points() const { return place == 1 ? kWin : place == 2 ? 7 : place == 3 ? 5 : 0; }
    bool Valid() const { return place >= 1 && place <= kGrid && hundredths >= 1 && hundredths <= 599999; }
};

struct Progress
{
    int league = 0;
    std::vector<Result> rows;
    int Track() const { return int(rows.size()) + 1; }
    int Total() const
    {
        int sum = 0;
        for (const auto& row : rows) sum += row.Points();
        return sum;
    }
    bool Valid() const
    {
        if (league < 0 || league >= kLeagues || rows.size() >= kRounds) return false;
        for (const auto& row : rows)
            if (!row.Valid() || !row.Points()) return false;
        return true;
    }
    bool Complete() const
    {
        if (league != kLeagues - 1 || rows.size() != kRounds) return false;
        for (const auto& row : rows)
            if (!row.Valid() || row.place != 1) return false;
        return true;
    }
    bool Restorable() const { return Complete() || Playable(Rules(league)); }
    bool Playable(const League& rules) const
    {
        if (!Valid() || rules.target <= 0 || rules.lastPlace < 1 || rules.lastPlace > 3) return false;
        for (const auto& row : rows)
            if (row.place > rules.lastPlace) return false;
        return Total() + (kRounds - int(rows.size())) * kWin >= rules.target;
    }
};

enum class Outcome { Invalid, Aborted, Lost, Advance, WonLeague, WonAll };

struct Decision
{
    Outcome outcome = Outcome::Invalid;
    Progress standings;
    Progress resume;
};

inline Decision Decide(const Progress& before, const League& rules, Result result)
{
    Decision next{Outcome::Invalid, before, before};
    if (!before.Playable(rules)) return next;
    if (!result.place && !result.hundredths)
    {
        next.outcome = Outcome::Aborted;
        return next;
    }
    const bool expired = result.place == kGrid && !result.hundredths;
    if (!expired && (!result.Valid() || result.place > rules.opponents + 1)) return next;
    next.standings.rows.push_back(result);
    const int left = kRounds - int(next.standings.rows.size());
    if (expired || result.place > rules.lastPlace ||
        next.standings.Total() + left * kWin < rules.target)
    {
        next.outcome = Outcome::Lost;
        return next;
    }
    if (left)
    {
        next.outcome = Outcome::Advance;
        next.resume = next.standings;
    }
    else if (before.league + 1 < kLeagues)
    {
        next.outcome = Outcome::WonLeague;
        next.resume = {before.league + 1, {}};
    }
    else
    {
        next.outcome = Outcome::WonAll;
        next.resume = next.standings;
    }
    return next;
}

// Hidden test input. An empty queue leaves the car in the player's hands.
// A forced finish has an invented duration, independent of the installed tracks.
class TestResults
{
public:
    bool Parse(const std::wstring& text)
    {
        *this = {};
        if (text.empty() || text.size() > 1024) return false;
        std::vector<Result> parsed;
        size_t start = 0;
        for (;;)
        {
            const size_t end = text.find(L',', start);
            const auto part = text.substr(start, end - start);
            if (part == L"escape") parsed.push_back({});
            else if (part == L"timeout") parsed.push_back({kGrid, 0});
            else if (part.size() == 1 && part.front() >= L'1' && part.front() <= L'9')
                parsed.push_back({part.front() - L'0', 12000});
            else if (part == L"10") parsed.push_back({kGrid, 12000});
            else return false;
            if (end == std::wstring::npos) break;
            start = end + 1;
        }
        queue_.swap(parsed);
        return true;
    }

    bool Take(Result& result)
    {
        if (cursor_ >= queue_.size()) return false;
        result = queue_[cursor_++];
        return true;
    }

private:
    std::vector<Result> queue_;
    size_t cursor_ = 0;
};
} // namespace s1championship
