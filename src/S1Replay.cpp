#include "S1Replay.h"

#include "KnockProps.h"
#include "S1File.h"
#include "S1Profile.h"

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <compressapi.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <cstring>

#pragma comment(lib, "cabinet.lib")

// A stable FNV-1a fingerprint of the standing instances, including lamp ordering.
// A texture backend change leaves the same world positions and geometry.
uint64_t s1replay::PropSignature(const KnockProps& props, uint32_t layout)
{
    uint64_t hash = 14695981039346656037ull;
    auto add = [&](const auto& value) {
        const auto* bytes = reinterpret_cast<const unsigned char*>(&value);
        for (size_t i = 0; i < sizeof(value); ++i) hash = (hash ^ bytes[i]) * 1099511628211ull;
    };
    // Retain every existing fingerprint. Even an empty replacement layout has its own identity.
    if (PropSet(layout)) add(layout);
    for (size_t i = 0; i < props.Count(); ++i)
    {
        const auto& p = props.Get(i);
        add(p.base);
        add(p.placement);
        add(p.yaw);
        add(p.radius);
        add(p.height);
        add(p.mesh.indexCount);
        add(uint32_t(p.vertices.size()));
        for (const auto& point : p.vertices) add(point);
    }
    return hash ? hash : 1;
}

namespace
{
using namespace s1file;
constexpr char kMagic[8] = {'T', 'S', 'E', 'S', '1', 'R', 'P', 'L'};
static_assert(sizeof(S1ReplayFrame) == 32, "frame record");
static_assert(sizeof(S1ReplayCar) == 148, "car record");
static_assert(sizeof(ContactEvent) == 44, "contact record");
constexpr size_t kLegacyPropBytes = offsetof(S1ReplayProp, offset);
static_assert(kLegacyPropBytes == 24 && sizeof(S1ReplayProp) == 36, "v1 and v2 prop records");
constexpr uint32_t kMaxFrames = 60u * 60u * 60u; // an hour at 60 per second
constexpr uint32_t kMaxCars = 64;
constexpr uint32_t kMaxEvents = 4000000;

savefile::State ReplayState(const std::wstring& path)
{
    // CheckBinary recognises one exact version. A readable v1 recording must
    // never be moved aside as damaged when a new race is saved.
    auto validate = [&] { return S1Replay{}.LoadChecked(path, nullptr); };
    const auto state = savefile::CheckBinary(path, kMagic, sizeof(kMagic), s1replay::kLegacyVersion, validate);
    return state == savefile::State::Newer ? savefile::CheckBinary(path, kMagic, sizeof(kMagic), s1replay::kVersion, validate)
                                           : state;
}

bool WriteReplay(const std::wstring& path, const std::vector<uint8_t>& bytes)
{
    return savefile::WriteBytes(path, bytes.data(), bytes.size(), [&] { return ReplayState(path); });
}

bool ValidLayout(const S1ReplayHeader& h)
{
    return s1replay::ValidPropLayout(h.propLayout) && h.propCount <= 65536 && h.propSignature != 0;
}

bool ValidPose(const S1ReplayProp& p, const S1ReplayHeader& h)
{
    if (p.state > 2 || !std::isfinite(p.angle)) return false;
    for (float v : p.axis)
        if (!std::isfinite(v)) return false;
    if (!h.propLayout) return p.offset.x == 0 && p.offset.y == 0 && p.offset.z == 0;
    return p.index < h.propCount && std::isfinite(p.offset.x) && std::isfinite(p.offset.y) && std::isfinite(p.offset.z);
}

// The parts of a file: the header and the counts, and where the payload starts.
struct Parsed
{
    S1ReplayHeader header;
    uint32_t frames = 0, cars = 0, contacts = 0, props = 0, crc = 0;
    uint64_t raw = 0, packed = 0;
    size_t payload = 0;
};

bool ParseFile(const std::vector<uint8_t>& data, Parsed& out, std::string* error)
{
    Reader r{data.data(), data.size()};
    char magic[8] = {};
    if (!r.Raw(magic, 8) || std::memcmp(magic, kMagic, 8) != 0)
    {
        Fail(error, "not a replay file");
        return false;
    }
    const uint32_t version = r.U32();
    if (!r.ok || (version != s1replay::kLegacyVersion && version != s1replay::kVersion))
    {
        Fail(error, "replay file version " + std::to_string(version) + " (this program reads versions 1 to " +
                        std::to_string(s1replay::kVersion) + ")");
        return false;
    }
    const uint32_t headerBytes = r.U32();
    if (!r.ok || headerBytes > 4096 || r.at + headerBytes > data.size())
    {
        Fail(error, "damaged replay file (header)");
        return false;
    }
    Reader h{data.data() + r.at, headerBytes};
    S1ReplayHeader& hd = out.header;
    hd.track = int(h.U32());
    hd.cars = int(h.U32());
    hd.playerSlot = int(h.U32());
    hd.playerModel = int(h.U32());
    hd.laps = int(h.U32());
    hd.difficulty = int(h.U32());
    hd.finished = h.U32() != 0;
    hd.position = int(h.U32());
    hd.total = h.F64();
    hd.bestLap = h.F64();
    hd.overClock = h.F64();
    hd.trackBytes = h.U64();
    hd.trackId = h.Str();
    hd.trackFile = h.Str();
    hd.carId = h.Str();
    hd.name = h.Str();
    const bool layout = version == s1replay::kVersion;
    // Manual runs extend the sized header before the optional layout and its CRC.
    // Automatic runs retain their byte layout, including old no-prop recordings.
    constexpr size_t layoutBytes = 4 + 4 + 8 + 4; // layout, count, signature, CRC
    if (headerBytes == h.at + 4 + (layout ? layoutBytes : 0))
    {
        if (h.U32() != 1) return false;
        hd.manual = true;
    }
    if (layout)
    {
        hd.propLayout = h.U32();
        hd.propCount = h.U32();
        hd.propSignature = h.U64();
        const uint32_t crc = h.U32();
        if (!h.ok || !ValidLayout(hd) || crc != Crc32(h.p, h.at - 4))
        {
            Fail(error, "damaged replay file (prop layout)");
            return false;
        }
    }
    r.at += headerBytes;
    out.frames = r.U32();
    out.cars = r.U32();
    out.contacts = r.U32();
    out.props = r.U32();
    out.raw = r.U64();
    out.packed = r.U64();
    out.crc = r.U32();
    out.payload = r.at;
    const uint64_t want = uint64_t(out.frames) * sizeof(S1ReplayFrame) + uint64_t(out.frames) * out.cars * sizeof(S1ReplayCar) +
                          uint64_t(out.contacts) * sizeof(ContactEvent) +
                          uint64_t(out.props) * (layout ? sizeof(S1ReplayProp) : kLegacyPropBytes);
    if (!h.ok || h.at != headerBytes || !r.ok || hd.track < 1 || hd.track > S1Profile::kLayouts || hd.cars < 1 || hd.cars > int(kMaxCars) || out.cars != uint32_t(hd.cars) ||
        hd.playerSlot < 0 || hd.playerSlot >= hd.cars || hd.playerModel < 0 || out.frames < 2 || out.frames > kMaxFrames ||
        out.contacts > kMaxEvents || out.props > kMaxEvents || out.raw != want || out.packed == 0 ||
        out.packed != data.size() - out.payload || !std::isfinite(hd.total) || !std::isfinite(hd.bestLap) ||
        !std::isfinite(hd.overClock))
    {
        Fail(error, "damaged replay file (counts)");
        return false;
    }
    return true;
}
} // namespace

// ---- recording -----------------------------------------------------------------------------------------------------

bool S1ReplayProp::Update(uint32_t newState, const DirectX::XMFLOAT3& newAxis, float newAngle,
                          const DirectX::XMFLOAT3& newOffset)
{
    if (state == newState && angle == newAngle && axis[0] == newAxis.x && axis[1] == newAxis.y && axis[2] == newAxis.z &&
        offset.x == newOffset.x && offset.y == newOffset.y && offset.z == newOffset.z) return false;
    state = newState;
    angle = newAngle;
    axis[0] = newAxis.x;
    axis[1] = newAxis.y;
    axis[2] = newAxis.z;
    offset = newOffset;
    return true;
}

void S1Replay::Clear()
{
    header = S1ReplayHeader();
    frames_.clear();
    cars_.clear();
    contacts_.clear();
    props_.clear();
    carCount_ = 0;
    savedBytes = 0;
}

void S1Replay::DropIncomplete()
{
    if (frames_.empty() || cars_.size() == frames_.size() * carCount_) return;
    const S1ReplayFrame& f = frames_.back();
    contacts_.resize(f.firstContact);
    props_.resize(f.firstProp);
    cars_.resize((frames_.size() - 1) * carCount_);
    frames_.pop_back();
}

bool S1Replay::Begin(double clock, double sceneTime, size_t cars)
{
    DropIncomplete();
    if (cars == 0 || cars > kMaxCars || frames_.size() >= kMaxFrames) return false;
    if (frames_.empty()) carCount_ = cars;
    if (cars != carCount_) return false;
    if (!frames_.empty() && clock < frames_.back().clock + s1replay::kMinStep) return false;
    S1ReplayFrame f;
    f.clock = clock;
    f.sceneTime = sceneTime;
    f.firstContact = uint32_t(contacts_.size());
    f.firstProp = uint32_t(props_.size());
    frames_.push_back(f);
    return true;
}

void S1Replay::AddCar(const S1ReplayCar& c)
{
    if (!frames_.empty() && cars_.size() < frames_.size() * carCount_) cars_.push_back(c);
}

void S1Replay::AddContact(const ContactEvent& e)
{
    if (frames_.empty() || contacts_.size() >= kMaxEvents) return;
    contacts_.push_back(e);
    ++frames_.back().contacts;
}

void S1Replay::AddProp(const S1ReplayProp& p)
{
    if (frames_.empty() || props_.size() >= kMaxEvents) return;
    props_.push_back(p);
    ++frames_.back().props;
}

bool S1Replay::Complete() const
{
    return !frames_.empty() && cars_.size() == frames_.size() * carCount_;
}

size_t S1Replay::RawBytes() const
{
    return frames_.size() * sizeof(S1ReplayFrame) + cars_.size() * sizeof(S1ReplayCar) + contacts_.size() * sizeof(ContactEvent) +
           props_.size() * sizeof(S1ReplayProp);
}

// ---- playback ------------------------------------------------------------------------------------------------------

bool S1Replay::Locate(double clock, size_t& a, size_t& b, float& f) const
{
    const size_t n = Complete() ? frames_.size() : (frames_.empty() ? 0 : frames_.size() - 1);
    if (n == 0 || clock < frames_.front().clock)
    {
        a = b = 0;
        f = 0.0f;
        return false;
    }
    if (clock >= frames_[n - 1].clock)
    {
        a = b = n - 1;
        f = 0.0f;
        return true;
    }
    // The last frame at or before the clock.
    size_t lo = 0, hi = n - 1;
    while (hi - lo > 1)
    {
        const size_t mid = (lo + hi) / 2;
        if (frames_[mid].clock <= clock) lo = mid;
        else hi = mid;
    }
    a = lo;
    b = hi;
    const double span = frames_[b].clock - frames_[a].clock;
    f = clock <= frames_[a].clock || span <= 0.0 ? 0.0f : float(std::min(1.0, (clock - frames_[a].clock) / span));
    return true;
}

double S1Replay::SceneTime(double clock) const
{
    size_t a = 0, b = 0;
    float f = 0.0f;
    if (!Locate(clock, a, b, f)) return frames_.empty() ? 0.0 : frames_.front().sceneTime;
    return f <= 0.0f ? frames_[a].sceneTime : frames_[a].sceneTime + (frames_[b].sceneTime - frames_[a].sceneTime) * double(f);
}

S1ReplayCar S1Replay::Blend(const S1ReplayCar& a, const S1ReplayCar& b, float f)
{
    if (f <= 0.0f) return a;
    if (f >= 1.0f) return b;
    S1ReplayCar c = f < 0.5f ? a : b; // flags and line of the nearer frame
    auto mix = [f](float x, float y) { return x + (y - x) * f; };
    for (int i = 0; i < 3; ++i)
    {
        c.pos[i] = mix(a.pos[i], b.pos[i]);
        c.vel[i] = mix(a.vel[i], b.vel[i]);
    }
    auto axis = [&](const float* x, const float* y, float* out) {
        float v[3] = {mix(x[0], y[0]), mix(x[1], y[1]), mix(x[2], y[2])};
        const float len = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
        for (int i = 0; i < 3; ++i) out[i] = len > 1e-6f ? v[i] / len : x[i];
    };
    axis(a.fwd, b.fwd, c.fwd);
    axis(a.right, b.right, c.right);
    axis(a.up, b.up, c.up);
    if (a.path == b.path) c.s = mix(a.s, b.s); // a lap's wrap keeps the nearer frame's
    c.v = mix(a.v, b.v);
    c.latVel = mix(a.latVel, b.latVel);
    c.roll = mix(a.roll, b.roll);
    c.pitch = mix(a.pitch, b.pitch);
    c.steer = mix(a.steer, b.steer);
    c.slip = mix(a.slip, b.slip);
    c.wheelspin = mix(a.wheelspin, b.wheelspin);
    c.aLong = mix(a.aLong, b.aLong);
    c.spinFront = mix(a.spinFront, b.spinFront);
    c.spinRear = mix(a.spinRear, b.spinRear);
    c.throttle = mix(a.throttle, b.throttle);
    c.heave = mix(a.heave, b.heave);
    c.bodyPitch = mix(a.bodyPitch, b.bodyPitch);
    c.bodyRoll = mix(a.bodyRoll, b.bodyRoll);
    for (int i = 0; i < 4; ++i) c.wheelY[i] = mix(a.wheelY[i], b.wheelY[i]);
    c.lean = mix(a.lean, b.lean);
    return c;
}

// ---- the file ------------------------------------------------------------------------------------------------------

bool S1Replay::Save(const std::wstring& path, std::string* error) const
{
    S1Replay copy;
    const S1Replay* self = this;
    if (!Complete())
    {
        copy = *this;
        copy.DropIncomplete();
        self = &copy;
    }
    const S1Replay& r = *self;
    if (r.frames_.size() < 2 || r.carCount_ == 0)
    {
        Fail(error, "nothing recorded");
        return false;
    }
    const bool layout = r.header.propLayout != 0;
    if ((layout && !ValidLayout(r.header)) ||
        std::any_of(r.props_.begin(), r.props_.end(), [&](const S1ReplayProp& p) { return !ValidPose(p, r.header); }))
    {
        Fail(error, "invalid replay prop layout or pose");
        return false;
    }
    // Preserve the original wire format, compression input and CRC for legacy races.
    const size_t omitted = layout ? 0 : r.props_.size() * (sizeof(S1ReplayProp) - kLegacyPropBytes);
    std::vector<uint8_t> raw(r.RawBytes() - omitted);
    size_t at = 0;
    auto put = [&](const void* p, size_t n) {
        if (n) std::memcpy(raw.data() + at, p, n);
        at += n;
    };
    put(r.frames_.data(), r.frames_.size() * sizeof(S1ReplayFrame));
    put(r.cars_.data(), r.cars_.size() * sizeof(S1ReplayCar));
    put(r.contacts_.data(), r.contacts_.size() * sizeof(ContactEvent));
    if (layout) put(r.props_.data(), r.props_.size() * sizeof(S1ReplayProp));
    else for (const auto& p : r.props_) put(&p, kLegacyPropBytes);
    const uint32_t crc = Crc32(raw.data(), raw.size());
    const size_t frameBytes = r.frames_.size() * sizeof(S1ReplayFrame), carBytes = r.cars_.size() * sizeof(S1ReplayCar);
    Pack(raw.data(), frameBytes, sizeof(S1ReplayFrame) / 4);
    Pack(raw.data() + frameBytes, carBytes, r.carCount_ * sizeof(S1ReplayCar) / 4);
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
    const S1ReplayHeader& h = r.header;
    head.U32(uint32_t(h.track));
    head.U32(uint32_t(r.carCount_));
    head.U32(uint32_t(h.playerSlot));
    head.U32(uint32_t(std::max(0, h.playerModel)));
    head.U32(uint32_t(h.laps));
    head.U32(uint32_t(h.difficulty));
    head.U32(h.finished ? 1u : 0u);
    head.U32(uint32_t(h.position));
    head.F64(h.total);
    head.F64(h.bestLap);
    head.F64(h.overClock);
    head.U64(h.trackBytes);
    head.Str(h.trackId);
    head.Str(h.trackFile);
    head.Str(h.carId);
    head.Str(h.name);
    if (h.manual) head.U32(1);
    if (layout)
    {
        head.U32(h.propLayout);
        head.U32(h.propCount);
        head.U64(h.propSignature);
        head.U32(Crc32(head.b.data(), head.b.size()));
    }
    Writer file;
    file.Raw(kMagic, 8);
    file.U32(layout ? s1replay::kVersion : s1replay::kLegacyVersion);
    file.U32(uint32_t(head.b.size()));
    file.Raw(head.b.data(), head.b.size());
    file.U32(uint32_t(r.frames_.size()));
    file.U32(uint32_t(r.carCount_));
    file.U32(uint32_t(r.contacts_.size()));
    file.U32(uint32_t(r.props_.size()));
    file.U64(uint64_t(raw.size()));
    file.U64(uint64_t(packed.size()));
    file.U32(crc);
    file.Raw(packed.data(), packed.size());

    if (!WriteReplay(path, file.b))
    {
        Fail(error, "cannot write the replay file");
        return false;
    }
    const_cast<S1Replay*>(this)->savedBytes = file.b.size();
    return true;
}

bool S1Replay::ReadHeader(const std::wstring& path, S1ReplayHeader& out, std::string* error, bool full)
{
    if (full)
    {
        S1Replay r;
        if (!r.Load(path, error)) return false;
        out = r.header;
        return true;
    }
    bool ok = false;
    const std::vector<uint8_t> data = ReadAll(path, ok);
    if (!ok)
    {
        Fail(error, "no replay file");
        return false;
    }
    Parsed p;
    if (!ParseFile(data, p, error)) return false;
    out = p.header;
    return true;
}

bool S1Replay::Load(const std::wstring& path, std::string* error)
{
    return LoadChecked(path, error) == State::Valid;
}

savefile::State S1Replay::LoadChecked(const std::wstring& path, std::string* error, std::vector<uint8_t>* encoded) try
{
    Clear();
    bool ok = false;
    auto data = ReadAll(path, ok);
    if (!ok)
    {
        Fail(error, "no replay file");
        return State::Unreadable;
    }
    Parsed p;
    if (!ParseFile(data, p, error)) return State::Damaged;
    std::vector<uint8_t> raw;
    const State result = Inflate(data.data() + p.payload, size_t(p.packed), size_t(p.raw), raw);
    if (result != State::Valid)
    {
        Fail(error, result == State::Damaged ? "damaged replay file (data)" : "cannot decompress replay file");
        return result;
    }
    const size_t frameBytes = size_t(p.frames) * sizeof(S1ReplayFrame), carBytes = size_t(p.frames) * p.cars * sizeof(S1ReplayCar);
    Unpack(raw.data(), frameBytes, sizeof(S1ReplayFrame) / 4);
    Unpack(raw.data() + frameBytes, carBytes, size_t(p.cars) * sizeof(S1ReplayCar) / 4);
    if (Crc32(raw.data(), raw.size()) != p.crc)
    {
        Fail(error, "damaged replay file (checksum)");
        return State::Damaged;
    }
    frames_.resize(p.frames);
    cars_.resize(size_t(p.frames) * p.cars);
    contacts_.resize(p.contacts);
    props_.resize(p.props);
    size_t at = 0;
    auto get = [&](void* out, size_t n) {
        if (n) std::memcpy(out, raw.data() + at, n);
        at += n;
    };
    get(frames_.data(), frameBytes);
    get(cars_.data(), carBytes);
    get(contacts_.data(), contacts_.size() * sizeof(ContactEvent));
    if (p.header.propLayout) get(props_.data(), props_.size() * sizeof(S1ReplayProp));
    else for (auto& prop : props_) get(&prop, kLegacyPropBytes); // value-initialised offset stays zero
    carCount_ = p.cars;
    // The frames' order and their events must hold together (a file that passed the checksum but was made wrong).
    bool sane = true;
    size_t nextProp = 0;
    for (size_t i = 0; i < frames_.size() && sane; ++i)
    {
        const S1ReplayFrame& f = frames_[i];
        sane = std::isfinite(f.clock) && std::isfinite(f.sceneTime) && (i == 0 || f.clock > frames_[i - 1].clock) &&
               uint64_t(f.firstContact) + f.contacts <= contacts_.size() && f.firstProp == nextProp &&
               uint64_t(f.firstProp) + f.props <= props_.size();
        nextProp += f.props;
    }
    if (nextProp != props_.size()) sane = false;
    for (const S1ReplayProp& prop : props_)
        if (!ValidPose(prop, p.header)) sane = false;
    for (const S1ReplayCar& c : cars_)
        if (sane && !(std::isfinite(c.pos[0]) && std::isfinite(c.pos[1]) && std::isfinite(c.pos[2]))) sane = false;
    for (const ContactEvent& e : contacts_)
        if (sane && (e.carA >= p.cars || (e.carB != 0xFFFFFFFFu && e.carB >= p.cars))) sane = false;
    if (!sane)
    {
        Clear();
        Fail(error, "damaged replay file (frames)");
        return State::Damaged;
    }
    header = p.header;
    savedBytes = data.size();
    if (encoded) *encoded = std::move(data);
    return State::Valid;
}
catch (const std::bad_alloc&)
{
    Clear();
    Fail(error, "not enough memory to check the replay");
    return State::Unreadable;
}

// ---- the timeline --------------------------------------------------------------------------------------------------

void S1ReplayRun::AfterRace(double firstClock, double lastClock)
{
    phase_ = Phase::FadeOut;
    first_ = firstClock;
    last_ = lastClock;
    clock_ = firstClock;
    time_ = fade_ = leave_ = 0.0;
}

void S1ReplayRun::Kept(double firstClock, double lastClock)
{
    phase_ = Phase::Playing;
    first_ = firstClock;
    last_ = lastClock;
    clock_ = firstClock;
    time_ = fade_ = leave_ = 0.0;
}

bool S1ReplayRun::Advance(double dt)
{
    dt = std::max(0.0, dt);
    switch (phase_)
    {
    case Phase::FadeOut:
        fade_ += dt;
        if (fade_ >= s1replay::kPlaybackDelay - 1e-9)
        {
            phase_ = Phase::Playing;
            clock_ = first_;
            time_ = 0.0;
            return true;
        }
        return false;
    case Phase::Playing:
        time_ += dt;
        clock_ += dt;
        if (clock_ >= last_)
        {
            clock_ = last_;
            phase_ = Phase::Over;
        }
        return false;
    case Phase::Leaving:
        leave_ += dt;
        if (leave_ >= s1replay::kLeaveDelay + s1replay::kLeaveFade - 1e-9) phase_ = Phase::Left;
        return false;
    default: return false;
    }
}

bool S1ReplayRun::Leave()
{
    if (phase_ != Phase::Playing && phase_ != Phase::Over) return false;
    phase_ = Phase::Leaving;
    leave_ = 0.0;
    return true;
}

float S1ReplayRun::Level() const
{
    switch (phase_)
    {
    case Phase::FadeOut:
        if (fade_ >= s1replay::kFadeOut - 1e-9) return 0.0f;
        return float(1.0 - fade_ / s1replay::kFadeOut);
    case Phase::Playing:
    case Phase::Over: return float(std::clamp(time_ / s1replay::kFadeIn, 0.0, 1.0));
    case Phase::Leaving:
    {
        const double into = leave_ - s1replay::kLeaveDelay;
        const double in = std::clamp(time_ / s1replay::kFadeIn, 0.0, 1.0);
        return float(into <= 0.0 ? in : in * std::clamp(1.0 - into / s1replay::kLeaveFade, 0.0, 1.0));
    }
    case Phase::Left: return 0.0f;
    default: return 1.0f;
    }
}

bool S1ReplayRun::MarkLit(double appSeconds) const
{
    if (!Shows()) return false;
    return std::fmod(appSeconds, 2.0 * s1replay::kBlinkHalf) < s1replay::kBlinkHalf;
}

// ---- the kept replays ----------------------------------------------------------------------------------------------

std::wstring s1kept::FileName(const std::wstring& folder, int track, int number)
{
    std::wstring f = folder;
    if (!f.empty() && f.back() != L'\\' && f.back() != L'/') f += L'\\';
    return f + L"s1_replay_t" + std::to_wstring(track) + L"_" + std::to_wstring(number) + L".s1rp";
}

std::wstring s1kept::LastFile(const std::wstring& folder)
{
    std::wstring f = folder;
    if (!f.empty() && f.back() != L'\\' && f.back() != L'/') f += L'\\';
    return f + L"s1_replay_last.s1rp";
}

int s1kept::FreeNumber(const int (&used)[5])
{
    for (int n = 1;; ++n)
        if (std::find(std::begin(used), std::end(used), n) == std::end(used)) return n;
}

int s1kept::Keep(const std::wstring& folder, int track, S1TrackRecords& records, int totalRow, const int (&before)[5],
                 const std::wstring& last)
{
    if (totalRow < 0 || totalRow >= s1records::kRows) return 0;
    records.totals[totalRow].replay = 0;
    if (last.empty()) return 0;
    std::vector<uint8_t> bytes;
    S1Replay replay;
    if (replay.LoadChecked(last, nullptr, &bytes) != State::Valid || replay.header.track != track) return 0;

    // A replay can outlive its row, for example after recovery of a damaged profile.
    // Leave those recordings in place and bound the search in a crowded folder.
    for (int n = 1; n <= 1000; ++n)
    {
        bool used = false;
        for (int i = 0; i < s1records::kRows; ++i) used = used || before[i] == n || records.totals[i].replay == n;
        if (used) continue;
        const std::wstring file = FileName(folder, track, n);
        const auto state = ReplayState(file);
        if (state != savefile::State::Missing && state != savefile::State::Damaged) continue;
        if (!WriteReplay(file, bytes)) return 0;
        records.totals[totalRow].replay = n;
        return n;
    }
    return 0;
}

void s1kept::Prune(const std::wstring& folder, int track, const S1TrackRecords& records, const int (&before)[5])
{
    for (int old : before)
    {
        if (old <= 0) continue;
        bool still = false;
        for (int i = 0; i < s1records::kRows; ++i) still = still || records.totals[i].replay == old;
        if (!still)
        {
            const std::wstring file = FileName(folder, track, old);
            savefile::Remove(file, [&] { return ReplayState(file); });
        }
    }
}
