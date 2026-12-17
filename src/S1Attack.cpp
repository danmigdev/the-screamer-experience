#include "S1Attack.h"

#include "S1File.h"
#include "S1Profile.h"
#include "S1Recording.h"

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <compressapi.h>

#include <algorithm>
#include <cmath>
#include <cstring>

#pragma comment(lib, "cabinet.lib")

namespace
{
using namespace s1file;
constexpr char kMagic[8] = {'T', 'S', 'E', 'S', '1', 'A', 'T', 'K'};
constexpr uint32_t kMaxFrames = 60u * 60u * 60u; // an hour at 60 per second
constexpr uint32_t kMaxParts = 64;

struct Parsed
{
    S1GhostHeader header;
    uint32_t frames = 0, parts = 0, crc = 0;
    uint64_t raw = 0, packed = 0;
    size_t payload = 0;
};

uint64_t RawBytes(uint64_t frames, uint64_t parts)
{
    return frames * sizeof(double) + frames * sizeof(float) + frames * parts * 16u * sizeof(float);
}

bool ParseFile(const std::vector<uint8_t>& data, Parsed& out, std::string* error)
{
    Reader r{data.data(), data.size()};
    char magic[8] = {};
    if (!r.Raw(magic, 8) || std::memcmp(magic, kMagic, 8) != 0)
    {
        Fail(error, "not a ghost file");
        return false;
    }
    const uint32_t version = r.U32();
    if (!r.ok || version != s1attack::kVersion)
    {
        Fail(error, "ghost file version " + std::to_string(version) + " (this program reads version " +
                        std::to_string(s1attack::kVersion) + ")");
        return false;
    }
    const uint32_t headerBytes = r.U32();
    if (!r.ok || headerBytes > 4096 || r.at + headerBytes > data.size())
    {
        Fail(error, "damaged ghost file (header)");
        return false;
    }
    Reader h{data.data() + r.at, headerBytes};
    S1GhostHeader& hd = out.header;
    hd.track = int(h.U32());
    hd.carModel = int(h.U32());
    hd.slot = int(h.U32());
    hd.total = h.F64();
    hd.trackBytes = h.U64();
    hd.trackId = h.Str();
    hd.trackFile = h.Str();
    hd.carId = h.Str();
    hd.name = h.Str();
    if (headerBytes == h.at + 4)
    {
        if (h.U32() != 1) return false;
        hd.manual = true;
    }
    if (h.at != headerBytes) return false;
    r.at += headerBytes;
    out.frames = r.U32();
    out.parts = r.U32();
    out.raw = r.U64();
    out.packed = r.U64();
    out.crc = r.U32();
    out.payload = r.at;
    if (!h.ok || !r.ok || hd.track < 1 || hd.track > S1Profile::kLayouts || hd.carModel < 0 || hd.slot < 0 || hd.slot >= s1attack::kGridCars ||
        !std::isfinite(hd.total) || hd.total <= 0.0 || out.frames < 2 || out.frames > kMaxFrames || out.parts < 1 ||
        out.parts > kMaxParts || out.raw != RawBytes(out.frames, out.parts) || out.packed == 0 ||
        out.payload + out.packed != data.size())
    {
        Fail(error, "damaged ghost file (counts)");
        return false;
    }
    return true;
}

float Lerp(float a, float b, float f) { return a + (b - a) * f; }
} // namespace

std::wstring s1attack::GhostFile(const std::wstring& folder, int track)
{
    return folder + L"\\s1_ghost_t" + std::to_wstring(std::clamp(track, 1, S1Profile::kLayouts)) + L".s1gh";
}

// ---- recording and playback ----------------------------------------------------------------------------------------

void S1Ghost::Clear()
{
    header = S1GhostHeader();
    clocks_.clear();
    progress_.clear();
    worlds_.clear();
    parts_ = 0;
    savedBytes = 0;
}

bool S1Ghost::Append(double clock, float progress, const std::vector<S1GhostWorld>& parts)
{
    if (parts.empty() || parts.size() > kMaxParts || clocks_.size() >= kMaxFrames || !std::isfinite(clock)) return false;
    if (clocks_.empty()) parts_ = parts.size();
    if (parts.size() != parts_) return false;
    if (!clocks_.empty() && clock < clocks_.back() + s1attack::kMinStep) return false;
    clocks_.push_back(clock);
    progress_.push_back(progress);
    for (const S1GhostWorld& w : parts) worlds_.insert(worlds_.end(), w.begin(), w.end());
    return true;
}

bool S1Ghost::Sample(double clock, std::vector<S1GhostWorld>& parts, float* progress) const
{
    parts.clear();
    const size_t n = clocks_.size();
    if (n < 2 || clock < clocks_.front() || clock > clocks_.back()) return false;
    // The last frame at or before the clock.
    size_t a = 0, b = n - 1;
    while (b - a > 1)
    {
        const size_t mid = (a + b) / 2;
        if (clocks_[mid] <= clock) a = mid;
        else b = mid;
    }
    if (clocks_[b] <= clock) a = b;
    const float f = a == b || clock <= clocks_[a] ? 0.0f : float((clock - clocks_[a]) / (clocks_[b] - clocks_[a]));
    parts.resize(parts_);
    for (size_t p = 0; p < parts_; ++p)
    {
        const float* x = worlds_.data() + (a * parts_ + p) * 16;
        const float* y = worlds_.data() + (b * parts_ + p) * 16;
        // At a recorded frame its values exactly; between two (at most 1/60 s apart) every element interpolated.
        for (int i = 0; i < 16; ++i) parts[p][size_t(i)] = f == 0.0f ? x[i] : Lerp(x[i], y[i], f);
    }
    if (progress) *progress = f == 0.0f ? progress_[a] : Lerp(progress_[a], progress_[b], f);
    return true;
}

float S1Ghost::ProgressAt(double clock) const
{
    if (clocks_.empty()) return 0.0f;
    if (clock <= clocks_.front()) return progress_.front();
    if (clock >= clocks_.back()) return progress_.back();
    std::vector<S1GhostWorld> unused;
    float p = 0.0f;
    Sample(clock, unused, &p);
    return p;
}

// ---- the file ------------------------------------------------------------------------------------------------------

bool S1Ghost::Save(const std::wstring& path, std::string* error, const ContentTrack* installed) const
{
    const size_t n = clocks_.size();
    if (n < 2 || parts_ == 0)
    {
        Fail(error, "nothing recorded");
        return false;
    }
    // The content may have changed since the race started. A recording that cannot be
    // used with the current installation must never displace a playable one.
    if (installed && CheckS1Recording(installed, header, header.carModel) != S1Mismatch::None)
    {
        Fail(error, "the new ghost does not match the installed track or car");
        return false;
    }
    std::vector<uint8_t> raw(size_t(RawBytes(n, parts_)));
    size_t at = 0;
    auto put = [&](const void* p, size_t k) {
        if (k) std::memcpy(raw.data() + at, p, k);
        at += k;
    };
    put(clocks_.data(), n * sizeof(double));
    put(progress_.data(), n * sizeof(float));
    put(worlds_.data(), worlds_.size() * sizeof(float));
    const uint32_t crc = Crc32(raw.data(), raw.size());
    const size_t clockBytes = n * sizeof(double), progressBytes = n * sizeof(float);
    Pack(raw.data(), clockBytes, 2);
    Pack(raw.data() + clockBytes, progressBytes, 1);
    Pack(raw.data() + clockBytes + progressBytes, worlds_.size() * sizeof(float), parts_ * 16);
    COMPRESSOR_HANDLE c = nullptr;
    if (!CreateCompressor(COMPRESS_ALGORITHM_XPRESS_HUFF, nullptr, &c))
    {
        Fail(error, "no compressor");
        return false;
    }
    SIZE_T need = 0;
    Compress(c, raw.data(), raw.size(), nullptr, 0, &need);
    std::vector<uint8_t> packed(need ? need : raw.size() + 1024);
    SIZE_T got = 0;
    const BOOL ok = Compress(c, raw.data(), raw.size(), packed.data(), packed.size(), &got);
    CloseCompressor(c);
    if (!ok || got == 0)
    {
        Fail(error, "compression failed");
        return false;
    }
    packed.resize(got);

    Writer head;
    head.U32(uint32_t(header.track));
    head.U32(uint32_t(std::max(0, header.carModel)));
    head.U32(uint32_t(header.slot));
    head.F64(header.total);
    head.U64(header.trackBytes);
    head.Str(header.trackId);
    head.Str(header.trackFile);
    head.Str(header.carId);
    head.Str(header.name);
    if (header.manual) head.U32(1);
    Writer file;
    file.Raw(kMagic, 8);
    file.U32(s1attack::kVersion);
    file.U32(uint32_t(head.b.size()));
    file.Raw(head.b.data(), head.b.size());
    file.U32(uint32_t(n));
    file.U32(uint32_t(parts_));
    file.U64(uint64_t(raw.size()));
    file.U64(uint64_t(packed.size()));
    file.U32(crc);
    file.Raw(packed.data(), packed.size());
    auto inspect = [&] {
        return savefile::CheckBinary(path, kMagic, sizeof(kMagic), s1attack::kVersion, [&] {
            S1Ghost previous;
            const State state = previous.LoadChecked(path, nullptr);
            if (state != State::Valid || !installed) return state;
            const auto& h = previous.header;
            return h.track == header.track && CheckS1Recording(installed, h, h.carModel) == S1Mismatch::None
                       ? State::Valid : State::Incompatible;
        });
    };
    if (!savefile::WriteBytes(path, file.b.data(), file.b.size(), inspect))
    {
        Fail(error, "cannot write the ghost file");
        return false;
    }
    const_cast<S1Ghost*>(this)->savedBytes = file.b.size();
    return true;
}

bool S1Ghost::ReadHeader(const std::wstring& path, S1GhostHeader& out, std::string* error, bool full)
{
    if (full)
    {
        S1Ghost g;
        if (!g.Load(path, error)) return false;
        out = g.header;
        return true;
    }
    bool ok = false;
    const std::vector<uint8_t> data = ReadAll(path, ok);
    if (!ok)
    {
        Fail(error, "no ghost file");
        return false;
    }
    Parsed p;
    if (!ParseFile(data, p, error)) return false;
    out = p.header;
    return true;
}

bool S1Ghost::Load(const std::wstring& path, std::string* error)
{
    return LoadChecked(path, error) == State::Valid;
}

savefile::State S1Ghost::LoadChecked(const std::wstring& path, std::string* error) try
{
    Clear();
    bool ok = false;
    const std::vector<uint8_t> data = ReadAll(path, ok);
    if (!ok)
    {
        Fail(error, "no ghost file");
        return State::Unreadable;
    }
    Parsed p;
    if (!ParseFile(data, p, error)) return State::Damaged;
    std::vector<uint8_t> raw;
    const State result = Inflate(data.data() + p.payload, size_t(p.packed), size_t(p.raw), raw);
    if (result != State::Valid)
    {
        Fail(error, result == State::Damaged ? "damaged ghost file (data)" : "cannot decompress ghost file");
        return result;
    }
    const size_t n = p.frames, clockBytes = n * sizeof(double), progressBytes = n * sizeof(float);
    const size_t worldBytes = n * p.parts * 16 * sizeof(float);
    Unpack(raw.data(), clockBytes, 2);
    Unpack(raw.data() + clockBytes, progressBytes, 1);
    Unpack(raw.data() + clockBytes + progressBytes, worldBytes, size_t(p.parts) * 16);
    if (Crc32(raw.data(), raw.size()) != p.crc)
    {
        Fail(error, "damaged ghost file (checksum)");
        return State::Damaged;
    }
    clocks_.resize(n);
    progress_.resize(n);
    worlds_.resize(n * p.parts * 16);
    std::memcpy(clocks_.data(), raw.data(), clockBytes);
    std::memcpy(progress_.data(), raw.data() + clockBytes, progressBytes);
    std::memcpy(worlds_.data(), raw.data() + clockBytes + progressBytes, worldBytes);
    parts_ = p.parts;
    // The frames must follow one another and every value be a number (a file that passed the checksum but was made wrong).
    bool sane = true;
    for (size_t i = 0; i < n && sane; ++i) sane = std::isfinite(clocks_[i]) && std::isfinite(progress_[i]) && (i == 0 || clocks_[i] > clocks_[i - 1]);
    for (size_t i = 0; i < worlds_.size() && sane; ++i) sane = std::isfinite(worlds_[i]);
    if (!sane)
    {
        Clear();
        Fail(error, "damaged ghost file (frames)");
        return State::Damaged;
    }
    header = p.header;
    savedBytes = data.size();
    return State::Valid;
}
catch (const std::bad_alloc&)
{
    Clear();
    Fail(error, "not enough memory to check the ghost");
    return State::Unreadable;
}

// ---- the run -------------------------------------------------------------------------------------------------------

S1AttackPlan S1AttackSetUp(bool withGhost, const S1GhostHeader& ghost)
{
    S1AttackPlan p;
    p.ghost = withGhost;
    if (!withGhost) return p; // the run alone from place 9, the BEST LAP clock at 0 (measured)
    p.ghostSlot = ghost.slot == s1attack::kSecondSlot ? s1attack::kSecondSlot : s1attack::kFirstSlot;
    p.ghostTotal = ghost.total;
    p.playerSlot = p.ghostSlot == s1attack::kFirstSlot ? s1attack::kSecondSlot : s1attack::kFirstSlot;
    p.lapToBeat = ghost.total;
    return p;
}

bool S1AttackBeats(bool finished, double total, bool withGhost, double ghostTotal)
{
    if (!finished || !(total > 0.0)) return false;
    return !withGhost || total < ghostTotal;
}

std::vector<S1EndLine> S1AttackEndLines(const std::vector<std::string>& text, bool finished, bool beaten)
{
    auto line = [&](size_t i) { return i < text.size() ? text[i] : std::string(); };
    std::vector<S1EndLine> out;
    const std::string word = !finished ? line(s1race::kTimeOver) : beaten ? line(s1attack::kMadeIt) : line(s1attack::kTryAgain);
    if (!word.empty()) out.push_back({word, s1attack::kEndY});
    return out;
}

int S1AttackPosition(bool withGhost, float ghostProgress, float progress)
{
    return withGhost && ghostProgress > progress ? 2 : 1;
}
