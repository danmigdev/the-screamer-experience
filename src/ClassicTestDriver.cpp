#include "ClassicTestDriver.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sstream>

namespace
{
constexpr double kPi = 3.14159265358979323846;

std::string Trim(const std::string& s)
{
    size_t a = 0, b = s.size();
    while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n')) ++a;
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n')) --b;
    return s.substr(a, b - a);
}

bool Number(const std::string& field, double& v)
{
    const std::string t = Trim(field);
    if (t.empty()) return false;
    char* end = nullptr;
    v = std::strtod(t.c_str(), &end);
    return end && *end == '\0' && std::isfinite(v);
}
} // namespace

double WrapPi(double a)
{
    return std::remainder(a, 2.0 * kPi);
}

// Original: forward (sin h, -cos h), h + = left; engine: forward (sin yaw, cos yaw), yaw + = right.
// sin h = sin yaw and -cos h = cos yaw: h = pi - yaw.
double OriginalHeading(double engineYaw)
{
    return WrapPi(kPi - engineYaw);
}

double EngineYaw(double originalHeading)
{
    return WrapPi(kPi - originalHeading);
}

bool ParseClassicRefPoints(const std::string& text, std::vector<ClassicRefPoint>& out, std::string& error)
{
    out.clear();
    std::istringstream in(text);
    std::string line;
    int lineNo = 0;
    bool header = false;
    while (std::getline(in, line))
    {
        ++lineNo;
        line = Trim(line);
        if (line.empty() || line[0] == '#') continue;
        if (!header)
        {
            if (line.size() >= 3 && static_cast<unsigned char>(line[0]) == 0xEF) line = line.substr(3); // UTF-8 BOM
            if (Trim(line) != "x,z,dir")
            {
                error = "the first line must be the header x,z,dir";
                return false;
            }
            header = true;
            continue;
        }
        std::vector<std::string> fields;
        std::stringstream ls(line);
        std::string f;
        while (std::getline(ls, f, ',')) fields.push_back(f);
        ClassicRefPoint p;
        if (fields.size() != 3 || !Number(fields[0], p.x) || !Number(fields[1], p.z) || !Number(fields[2], p.dir))
        {
            error = "line " + std::to_string(lineNo) + ": expected three numbers x,z,dir";
            return false;
        }
        out.push_back(p);
    }
    if (!header)
    {
        error = "empty file (expected the header x,z,dir)";
        return false;
    }
    if (out.size() < 2)
    {
        error = "fewer than two reference points";
        return false;
    }
    return true;
}

bool LoadClassicRefPoints(const std::wstring& path, std::vector<ClassicRefPoint>& out, std::string& error)
{
    std::ifstream f(path, std::ios::binary);
    if (!f)
    {
        out.clear();
        error = "cannot read the file";
        return false;
    }
    std::stringstream ss;
    ss << f.rdbuf();
    return ParseClassicRefPoints(ss.str(), out, error);
}

ClassicRefCheck CheckClassicRefPoints(const std::vector<ClassicRefPoint>& points)
{
    ClassicRefCheck c;
    const size_t n = points.size();
    if (n < 2) return c;
    // Track order from x and z only: a nearest-neighbour chain. It ends at an end of an open line
    // (or next to its start on a closed loop), so a second chain from there runs the whole line in
    // one direction.
    auto chain = [&](size_t start) {
        std::vector<size_t> order{start};
        std::vector<bool> used(n, false);
        used[start] = true;
        for (size_t k = 1; k < n; ++k)
        {
            const ClassicRefPoint& a = points[order.back()];
            size_t best = n;
            double bestD = 1e300;
            for (size_t j = 0; j < n; ++j)
            {
                if (used[j]) continue;
                const double d2 = (points[j].x - a.x) * (points[j].x - a.x) + (points[j].z - a.z) * (points[j].z - a.z);
                if (d2 < bestD)
                {
                    bestD = d2;
                    best = j;
                }
            }
            used[best] = true;
            order.push_back(best);
        }
        return order;
    };
    const std::vector<size_t> order = chain(chain(0).back());
    std::vector<double> steps(n);
    for (size_t k = 0; k < n; ++k)
    {
        const ClassicRefPoint& a = points[order[k]];
        const ClassicRefPoint& b = points[order[(k + 1) % n]];
        steps[k] = std::hypot(b.x - a.x, b.z - a.z);
    }
    std::vector<double> sorted = steps;
    std::sort(sorted.begin(), sorted.end());
    c.medianStep = sorted[n / 2];
    c.maxStep = sorted.back();
    // A jump (the way back of an open line): a step half again as long as both its neighbours.
    auto jump = [&](size_t k) {
        return n >= 3 && steps[k] > 1.5 * steps[(k + n - 1) % n] && steps[k] > 1.5 * steps[(k + 1) % n];
    };
    // dir of every point against the heading toward its successor, in either direction of the chain.
    auto errors = [&](bool backward, std::vector<std::pair<double, size_t>>& out) {
        out.clear();
        for (size_t k = 0; k < n; ++k)
        {
            const size_t from = backward ? (k + 1) % n : k, to = backward ? k : (k + 1) % n;
            if (jump(k)) continue;
            const ClassicRefPoint& a = points[order[from]];
            const ClassicRefPoint& b = points[order[to]];
            const double toward = std::atan2(b.x - a.x, -(b.z - a.z)); // original convention
            out.emplace_back(std::fabs(WrapPi(a.dir - toward)), order[from]);
        }
    };
    auto median = [](std::vector<std::pair<double, size_t>> v) {
        if (v.empty()) return 1e300;
        std::nth_element(v.begin(), v.begin() + std::ptrdiff_t(v.size() / 2), v.end());
        return v[v.size() / 2].first;
    };
    std::vector<std::pair<double, size_t>> fwd, back;
    errors(false, fwd);
    errors(true, back);
    const std::vector<std::pair<double, size_t>>& e = median(back) < median(fwd) ? back : fwd;
    c.medianError = median(e);
    c.checked = int(e.size());
    for (const auto& [err, row] : e)
    {
        if (err > c.maxError)
        {
            c.maxError = err;
            c.worst = int(row);
        }
        if (err > kRefDirTolerance) ++c.over;
    }
    return c;
}

const char* ClassicTestDriverModeName(ClassicTestDriver::Mode mode)
{
    return mode == ClassicTestDriver::Mode::Taps ? "taps" : "follower";
}

ClassicTestDriver::ClassicTestDriver(Mode mode, std::vector<ClassicRefPoint> points)
    : mode_(mode), points_(std::move(points))
{
}

ClassicTestDriver::Keys ClassicTestDriver::Decide(double xMetres, double zMetres, double engineYaw, float slideFactor)
{
    const uint64_t step = steps_++;
    // Track direction: the nearest reference point's (squared x/z distance, original units).
    const double x = xMetres * kUnitsPerMetre, z = zMetres * kUnitsPerMetre;
    double best = 1e300;
    for (size_t i = 0; i < points_.size(); ++i)
    {
        const double dx = points_[i].x - x, dz = points_[i].z - z;
        const double d2 = dx * dx + dz * dz;
        if (d2 < best)
        {
            best = d2;
            nearest_ = int(i);
        }
    }
    trackDir_ = nearest_ >= 0 ? points_[size_t(nearest_)].dir : 0.0;
    heading_ = OriginalHeading(engineYaw);
    err_ = WrapPi(trackDir_ - heading_);

    Keys k; // Accelerate held, no brake
    bool left = err_ > kFollowBand, right = err_ < -kFollowBand;
    phase_ = Phase::Follow;
    if (mode_ == Mode::Taps)
    {
        if (slideFactor > 0.0f)
        {
            if (!inStretch_)
            {
                inStretch_ = true;
                entryDir_ = trackDir_;
                bendSign_ = 0;
            }
            if (bendSign_ == 0)
            {
                const double turned = WrapPi(trackDir_ - entryDir_);
                if (std::fabs(turned) > kBendStart)
                {
                    bendSign_ = turned > 0.0 ? 1 : -1;
                    cycleStart_ = step;
                }
            }
            if (bendSign_ == 0)
            {
                phase_ = Phase::Wait;
            }
            else
            {
                const double e = err_ * bendSign_;
                const bool towardLeft = bendSign_ > 0;
                left = right = false;
                if (e > kTapLimit)
                {
                    // 0.45 s on / 0.15 s off from the bend's start (at the 20 ms step: 23 steps on, 7 off).
                    const uint64_t ms = ((step - cycleStart_) * kStepMs) % uint64_t(kTapOnMs + kTapOffMs);
                    const bool on = ms < uint64_t(kTapOnMs);
                    phase_ = on ? Phase::TapOn : Phase::TapOff;
                    if (on) (towardLeft ? left : right) = true;
                }
                else if (e < kCounterLimit)
                {
                    phase_ = Phase::Counter;
                    (towardLeft ? right : left) = true;
                }
                else
                {
                    phase_ = Phase::Hold;
                }
            }
        }
        else
        {
            inStretch_ = false;
            bendSign_ = 0;
        }
    }
    k.left = left;
    k.right = right;
    return k;
}
