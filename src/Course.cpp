#include "Course.h"

#include <cmath>
#include <cstdarg>
#include <cstring>
#include <fstream>
#include <sstream>

using namespace DirectX;

namespace
{
std::wstring DirOf(const std::wstring& path)
{
    const size_t k = path.find_last_of(L"\\/");
    return k == std::wstring::npos ? std::wstring() : path.substr(0, k + 1);
}

std::string Rest(std::istringstream& in)
{
    std::string r;
    std::getline(in, r);
    const size_t a = r.find_first_not_of(" \t");
    return a == std::string::npos ? std::string() : r.substr(a);
}

bool ReadPlane(std::istringstream& in, CoursePlane& p)
{
    float x = 0, z = 0, dx = 0, dz = 0;
    in >> x >> z >> dx >> dz;
    if (!in) return false;
    const float n = std::sqrt(dx * dx + dz * dz);
    if (n < 1e-6f) return false;
    p.p = XMFLOAT2(x, z);
    p.dir = XMFLOAT2(dx / n, dz / n);
    p.valid = true;
    return true;
}

// Racing lines at the end of a .scrm v5 (see tools/export_track.py): the header gives the
// sizes of everything before them, so the file is read from there only.
bool ReadScrmLines(const std::wstring& path, std::vector<CourseLine>& out)
{
    std::ifstream f(path, std::ios::binary);
    if (!f) return false;
    char magic[4] = {};
    uint32_t h[8] = {}; // version, vertices, indices, parts, atlasW, atlasH, paths, skyRow
    f.read(magic, 4);
    f.read(reinterpret_cast<char*>(h), sizeof(h));
    if (!f || std::memcmp(magic, "SCRM", 4) != 0 || h[0] != 5) return false;
    const uint64_t skip = 24 + uint64_t(h[3]) * 64 + uint64_t(h[1]) * 48 + uint64_t(h[2]) * 4 +
                          uint64_t(h[4]) * h[5] * 4;
    f.seekg(static_cast<std::streamoff>(4 + sizeof(h) + skip), std::ios::beg);
    for (uint32_t i = 0; i < h[6]; ++i)
    {
        uint32_t n = 0;
        f.read(reinterpret_cast<char*>(&n), 4);
        if (!f || n < 2 || n > 2000000) return false;
        CourseLine line;
        line.pts.resize(n);
        f.read(reinterpret_cast<char*>(line.pts.data()), std::streamsize(n) * 16);
        if (!f) return false;
        line.dist.assign(n, 0.0f);
        for (uint32_t k = 1; k < n; ++k)
        {
            const XMFLOAT4& a = line.pts[k - 1];
            const XMFLOAT4& b = line.pts[k];
            line.dist[k] = line.dist[k - 1] + std::sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y) +
                                                        (b.z - a.z) * (b.z - a.z));
        }
        line.length = line.dist.back();
        out.push_back(std::move(line));
    }
    return true;
}
} // namespace

bool Course::Load(const std::wstring& path)
{
    std::ifstream f(path);
    if (!f)
    {
        LogError("Cannot open course %s", WideToUtf8(path).c_str());
        return false;
    }
    const std::wstring dir = DirOf(path);
    std::string ln;
    CourseLeg* cur = nullptr;
    int lineNo = 0;
    while (std::getline(f, ln))
    {
        ++lineNo;
        std::istringstream in(ln);
        std::string key;
        if (!(in >> key) || key[0] == '#') continue;
        if (key == "course")
        {
            int version = 0;
            in >> version;
            title_ = Rest(in);
            if (version != 1)
            {
                LogError("%s: course version %d, expected 1", WideToUtf8(path).c_str(), version);
                return false;
            }
        }
        else if (key == "start")
        {
            in >> startMap_.x >> startMap_.y;
            startName_ = Rest(in);
        }
        else if (key == "leg")
        {
            CourseLeg leg;
            std::string file;
            in >> leg.index >> leg.id >> leg.stage >> leg.row >> leg.library >> file >> leg.length >> leg.time >>
                leg.sets >> leg.map.x >> leg.map.y;
            if (!in || leg.index != static_cast<int>(legs_.size()) || (leg.sets != 1 && leg.sets != 2))
            {
                LogError("%s:%d: bad leg line", WideToUtf8(path).c_str(), lineNo);
                return false;
            }
            leg.scrm = dir + Utf8ToWide(file);
            legs_.push_back(std::move(leg));
            cur = &legs_.back();
        }
        else if (!cur)
        {
            continue;
        }
        else if (key == "name") cur->name = Rest(in);
        else if (key == "region") cur->region = Rest(in);
        else if (key == "grid") in >> cur->gridStart;
        else if (key == "decision") ReadPlane(in, cur->decision);
        else if (key == "nose") ReadPlane(in, cur->nose);
        else if (key == "finish") ReadPlane(in, cur->finish);
        else if (key == "next")
        {
            int child = -1;
            if (!(in >> child) || cur->Fork() || child <= cur->index || cur->arms[0].child >= 0)
            {
                LogError("%s:%d: next needs one forward successor on a single-set leg", WideToUtf8(path).c_str(), lineNo);
                return false;
            }
            CourseArm& arm = cur->arms[0];
            arm.child = child;
            XMStoreFloat4x4(&arm.childToLeg, XMMatrixIdentity());
            const std::string transform = Rest(in);
            if (!transform.empty() && transform.front() != '#')
            {
                std::istringstream values(transform);
                float m[16];
                for (float& v : m)
                {
                    if (!(values >> v) || !std::isfinite(v))
                    {
                        LogError("%s:%d: next needs a complete 4x4 transform", WideToUtf8(path).c_str(), lineNo);
                        return false;
                    }
                }
                std::string extra;
                if (values >> extra && extra.front() != '#')
                {
                    LogError("%s:%d: excess values after next transform", WideToUtf8(path).c_str(), lineNo);
                    return false;
                }
                std::memcpy(&arm.childToLeg, m, sizeof(m));
            }
        }
        else if (key == "arm")
        {
            std::string side;
            int child = -1;
            float m[16] = {};
            in >> side >> child;
            for (float& v : m) in >> v;
            if (!in || !cur->Fork())
            {
                LogError("%s:%d: bad arm line", WideToUtf8(path).c_str(), lineNo);
                return false;
            }
            CourseArm& arm = cur->arms[side == "right" ? 1 : 0];
            arm.child = child;
            std::memcpy(&arm.childToLeg, m, sizeof(m));
        }
        else if (key == "end") cur = nullptr;
    }
    if (legs_.empty())
    {
        LogError("%s: no legs", WideToUtf8(path).c_str());
        return false;
    }
    size_t points = 0;
    for (CourseLeg& leg : legs_)
    {
        if (!leg.Fork() && !leg.Terminal() &&
            (leg.finish.valid || leg.arms[0].child >= static_cast<int>(legs_.size())))
        {
            LogError("Course leg %s: next must target an existing leg and cannot be combined with finish", leg.id.c_str());
            return false;
        }
        for (CourseArm& a : leg.arms)
            if (a.child >= static_cast<int>(legs_.size())) a.child = -1;
        if (!ReadScrmLines(leg.scrm, leg.lines) || leg.lines.size() < size_t(leg.sets) * kLinesPerSet)
        {
            LogError("Course leg %s: cannot read %d racing lines from %s", leg.id.c_str(), leg.sets * kLinesPerSet,
                     WideToUtf8(leg.scrm).c_str());
            return false;
        }
        for (const CourseLine& l : leg.lines) points += l.pts.size();
    }
    LogInfo("Course \"%s\": %zu legs, %zu racing-line points, start %s", title_.c_str(), legs_.size(), points,
            startName_.c_str());
    for (const CourseLeg& leg : legs_)
        LogInfo("  leg %s %-18s %-5s %6.0f m, %5.1f s on the clock, %s, arms -> %s / %s", leg.id.c_str(),
                leg.name.c_str(), leg.library.c_str(), leg.length, leg.time, leg.Fork() ? "fork" : leg.Terminal() ? "end" : "next",
                leg.arms[0].child >= 0 ? legs_[leg.arms[0].child].id.c_str() : "-",
                leg.arms[1].child >= 0 ? legs_[leg.arms[1].child].id.c_str() : "-");
    return true;
}

int Course::Parent(int leg, int* arm) const
{
    for (const CourseLeg& l : legs_)
        for (int a = 0; a < 2; ++a)
            if (l.arms[a].child == leg)
            {
                if (arm) *arm = a;
                return l.index;
            }
    return -1;
}

int Course::Sibling(int leg, int parent) const
{
    if (parent < 0) return -1;
    const CourseLeg& p = legs_[static_cast<size_t>(parent)];
    if (p.arms[0].child == leg) return p.arms[1].child;
    if (p.arms[1].child == leg) return p.arms[0].child;
    return -1;
}

void Course::Log(double time, int car, const char* fmt, ...)
{
    char buf[512];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    CourseEvent e;
    e.time = time;
    e.car = car;
    e.text = buf;
    events_.push_back(e);
    LogInfo("[course %7.2f s] car %d: %s", time, car, buf);
}

void Course::Start(size_t cars, size_t player, uint32_t seed, const std::string& playerRoute, float clockScale)
{
    cars_.assign(cars, Car{});
    player_ = std::min(player, cars - 1);
    seed_ = seed;
    playerRoute_ = playerRoute;
    clockScale_ = clockScale > 0.0f ? clockScale : 1.0f;
    events_.clear();
    for (size_t k = 0; k < cars; ++k)
    {
        Car& c = cars_[k];
        c.route = {0};
        c.rng = seed * 2654435761u + static_cast<uint32_t>(k) * 40503u + 1u;
        if (legs_[0].Fork()) c.set = ChooseArm(k);
    }
    timeLeft_ = legs_[0].time / clockScale_;
    timeOut_ = false;
    lastBonus_ = 0.0;
    lastCheckpoint_ = -100.0;
    Log(0.0, static_cast<int>(player_), "start at %s on leg %s %s, %.1f s on the clock (seed %u, route %s)",
        startName_.c_str(), legs_[0].id.c_str(), legs_[0].name.c_str(), timeLeft_, seed,
        playerRoute.empty() ? "by choice" : playerRoute.c_str());
}

int Course::ChooseArm(size_t k)
{
    Car& c = cars_[k];
    if (k == player_)
    {
        const size_t fork = static_cast<size_t>(std::count_if(c.route.begin(), c.route.end() - 1,
            [&](int leg) { return legs_[leg].Fork(); }));
        if (fork < playerRoute_.size())
            return (playerRoute_[fork] == 'R' || playerRoute_[fork] == 'r') ? 1 : 0;
        if (c.intent >= 0) return c.intent;
    }
    // AI: seeded per car and leg.
    uint32_t h = c.rng ^ (static_cast<uint32_t>(c.leg) * 0x9E3779B9u);
    h ^= h >> 15;
    h *= 0x2C1B3C6Du;
    h ^= h >> 12;
    h *= 0x297A2D39u;
    h ^= h >> 15;
    return static_cast<int>((h >> 7) & 1u);
}

void Course::SetIntent(size_t k, int arm)
{
    if (k >= cars_.size()) return;
    Car& c = cars_[k];
    if (c.decided || !legs_[c.leg].Fork()) return;
    c.intent = arm;
}

bool Course::Advance(size_t k, float x, float z, float s, double time, bool steerFork)
{
    Car& c = cars_[k];
    const CourseLeg& leg = legs_[static_cast<size_t>(c.leg)];
    c.s = s;
    bool changed = false;
    if (leg.Fork())
    {
        // Before the decision point the two line sets are equal: the player can still change
        // its mind (keys); at the decision point the set locks.
        if (!steerFork && !c.decided && k == player_ && c.intent >= 0 && c.intent != c.set)
        {
            c.set = c.intent;
            changed = true;
        }
        if (!steerFork && !c.decided && leg.decision.valid && leg.decision.Along(x, z) > 0.0f &&
            std::fabs(leg.decision.Side(x, z)) < 40.0f)
        {
            c.decided = true;
            if (k == player_)
            {
                const int arm = ChooseArm(k);
                if (arm != c.set)
                {
                    c.set = arm;
                    changed = true;
                }
            }
            if (k == player_ || k < 3)
                Log(time, static_cast<int>(k), "decision point of %s: %s arm, towards %s", leg.id.c_str(),
                    c.set == 0 ? "left" : "right",
                    leg.arms[c.set].child >= 0 ? legs_[leg.arms[c.set].child].name.c_str() : "(end of the course data)");
        }
        if (c.detected < 0 && leg.nose.valid && leg.nose.Along(x, z) > 0.0f && std::fabs(leg.nose.Side(x, z)) < 40.0f)
        {
            const float side = leg.nose.Side(x, z);
            c.detected = side < 0.0f ? 0 : 1;
            if (steerFork)
            {
                c.decided = true;
                Log(time, static_cast<int>(k), "steered into the %s arm of %s",
                    c.detected == 0 ? "left" : "right", leg.id.c_str());
                if (c.set != c.detected)
                {
                    c.set = c.detected;
                    return true; // project onto the other arm before testing its end
                }
            }
            if (!steerFork && (k == player_ || k < 3 || c.detected != c.set))
                Log(time, static_cast<int>(k), "at the nose of %s on the %s arm (%.1f m %s of the divider)%s",
                    leg.id.c_str(), c.detected == 0 ? "left" : "right", std::fabs(side), side < 0.0f ? "left" : "right",
                    c.detected != c.set ? " - DOES NOT MATCH its line set" : "");
        }
    }
    if (!c.finished && leg.finish.valid && leg.finish.Along(x, z) > 0.0f && std::fabs(leg.finish.Side(x, z)) < 30.0f)
    {
        c.finished = c.stopped = true;
        c.finishTime = time;
        Log(time, static_cast<int>(k), "FINISH at %s (%s) in %.2f s, route %s", leg.name.c_str(), leg.id.c_str(), time,
            RouteText(k).c_str());
    }
    const CourseLine& line = leg.Line(c.set, k);
    if (s >= line.length - 1e-3f && !c.stopped)
    {
        const int child = leg.arms[c.set].child;
        if (child < 0)
        {
            c.finished = c.stopped = true;
            c.finishTime = time;
            Log(time, static_cast<int>(k), "end of leg %s with no next leg in the course data: stopped (%.2f s), route %s",
                leg.id.c_str(), time, RouteText(k).c_str());
            return false;
        }
        const CourseLeg& next = legs_[static_cast<size_t>(child)];
        c.leg = child;
        c.s = s - line.length;
        c.set = 0;
        c.intent = -1;
        c.decided = false;
        c.detected = -1;
        c.route.push_back(child);
        if (next.Fork()) c.set = ChooseArm(k);
        changed = true;
        if (k == player_ && !timeOut_)
        {
            lastBonus_ = next.time / clockScale_;
            lastCheckpoint_ = time;
            timeLeft_ += lastBonus_;
            Log(time, static_cast<int>(k), "CHECKPOINT %s -> %s %s (%s), +%.1f s, %.1f s left", leg.id.c_str(),
                next.id.c_str(), next.name.c_str(), next.region.c_str(), lastBonus_, timeLeft_);
        }
        else if (k < 3)
        {
            Log(time, static_cast<int>(k), "enters %s %s", next.id.c_str(), next.name.c_str());
        }
    }
    return changed;
}

void Course::TickClock(double dt, double time)
{
    if (Over()) return;
    timeLeft_ -= dt;
    if (timeLeft_ <= 0.0)
    {
        timeLeft_ = 0.0;
        timeOut_ = true;
        cars_[player_].stopped = true;
        Log(time, static_cast<int>(player_), "TIME OUT on leg %s %s, %.0f m into it, route %s",
            legs_[cars_[player_].leg].id.c_str(), legs_[cars_[player_].leg].name.c_str(), cars_[player_].s,
            RouteText(player_).c_str());
    }
}

std::string Course::RouteText(size_t k) const
{
    std::string r;
    for (int leg : cars_[k].route)
    {
        if (!r.empty()) r += " > ";
        r += legs_[static_cast<size_t>(leg)].id;
    }
    return r;
}

std::vector<int> Course::WantedLegs() const
{
    const Car& p = cars_[player_];
    std::vector<int> out = {p.leg};
    const CourseLeg& leg = legs_[static_cast<size_t>(p.leg)];
    const int parent = p.route.size() >= 2 ? p.route[p.route.size() - 2] : -1;
    if (parent >= 0 && p.s < kKeepBehind)
    {
        out.push_back(parent);
        const int third = !leg.Fork() && !leg.Terminal() ? leg.arms[0].child : Sibling(p.leg, parent);
        if (third >= 0) out.push_back(third);
    }
    else
    {
        for (const CourseArm& a : leg.arms)
            if (a.child >= 0) out.push_back(a.child);
    }
    return out;
}
