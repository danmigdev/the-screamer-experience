#include "S1Sound.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <limits>
#include <sstream>

namespace
{
struct SfxInfo
{
    S1Sfx sfx;
    const char* name;
    int sample;
};
// The measured mapping (see the header).
constexpr SfxInfo kSfx[] = {
    {S1Sfx::None, "none", 0},           {S1Sfx::Page, "page", 1},         {S1Sfx::Line, "line", 2},
    {S1Sfx::Value, "value", 3},         {S1Sfx::Leave, "leave", 4},       {S1Sfx::RecordRow, "record-row", 5},
    {S1Sfx::NamePosition, "name-position", 6}, {S1Sfx::NameLetter, "name-letter", 0}, {S1Sfx::Pick, "pick", 7},
    {S1Sfx::Cheat, "cheat", 9},
};
static_assert(sizeof(kSfx) / sizeof(kSfx[0]) == size_t(S1Sfx::Count), "every action has its row");

std::string Lower(std::string s)
{
    for (char& c : s) c = char(std::tolower(static_cast<unsigned char>(c)));
    return s;
}

// A typed token of the user's .DTR files: x hex, d decimal, f float, s string.
bool Number(const std::string& token, double& value)
{
    if (token.size() < 2) return false;
    const char kind = char(std::tolower(static_cast<unsigned char>(token[0])));
    const std::string body = token.substr(1);
    char* end = nullptr;
    if (kind == 'x') value = double(std::strtoull(body.c_str(), &end, 16));
    else if (kind == 'd') value = double(std::strtoll(body.c_str(), &end, 10));
    else if (kind == 'f') value = std::strtod(body.c_str(), &end);
    else return false;
    return end && *end == '\0';
}
} // namespace

const char* S1SfxName(S1Sfx s)
{
    for (const SfxInfo& i : kSfx)
        if (i.sfx == s) return i.name;
    return "none";
}

S1Sfx S1SfxFromName(const std::string& name)
{
    for (const SfxInfo& i : kSfx)
        if (name == i.name) return i.sfx;
    return S1Sfx::None;
}

int S1SfxSample(S1Sfx s)
{
    for (const SfxInfo& i : kSfx)
        if (i.sfx == s) return i.sample;
    return 0;
}

bool ParseSoundFxTable(const std::string& text, std::vector<S1SoundRow>& rows, std::string* error)
{
    rows.clear();
    std::istringstream in(text);
    std::string line;
    bool inList = false, found = false;
    while (std::getline(in, line))
    {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        std::istringstream words(line);
        std::vector<std::string> w;
        for (std::string x; words >> x;) w.push_back(x);
        if (w.empty() || w[0][0] == '*') continue;
        if (!inList)
        {
            if (w[0] == "SOUND_FX") inList = found = true;
            continue;
        }
        if (w[0] == "END_LIST") break;
        double v[6];
        if (w.size() != 7 || std::tolower(static_cast<unsigned char>(w[0][0])) != 's' || w[0].size() < 2)
        {
            if (error) *error = "SOUND_FX: malformed row '" + line + "'";
            return false;
        }
        for (int k = 0; k < 6; ++k)
            if (!Number(w[size_t(k) + 1], v[k]))
            {
                if (error) *error = "SOUND_FX: malformed value '" + w[size_t(k) + 1] + "'";
                return false;
            }
        S1SoundRow r;
        r.name = Lower(w[0].substr(1));
        r.volume = uint32_t(int64_t(v[0]));
        r.loop = int(v[1]);
        r.loopStart = int(v[2]);
        r.loopLength = int(v[3]);
        r.pitch = uint32_t(int64_t(v[4]));
        r.pan = uint32_t(int64_t(v[5]));
        rows.push_back(r);
    }
    if (!found || rows.empty())
    {
        if (error) *error = "no SOUND_FX list";
        return false;
    }
    return true;
}

S1SoundCue S1TableCue(const S1SoundRow& r)
{
    S1SoundCue c;
    c.gain = std::min(1.0f, float(r.volume & 0xFFFFu) / float(0x7FFF));
    const uint32_t pitch = r.pitch & 0xFFFFFFu;
    c.pitch = pitch ? float(pitch) / 65536.0f : 1.0f;
    c.pan = float(int16_t(uint16_t(r.pan & 0xFFFFu))) / 32768.0f;
    return c;
}

S1SoundCue S1SfxCue(S1Sfx s, const std::vector<S1SoundRow>& rows)
{
    const int sample = S1SfxSample(s);
    if (sample == 0) return {};
    S1SoundCue c = size_t(sample) <= rows.size() ? S1TableCue(rows[size_t(sample) - 1]) : S1SoundCue{0, 1};
    c.sample = sample;
    c.gain *= kS1MenuLevel;
    return c;
}

std::vector<float> DecodePcmU8(const uint8_t* data, size_t size)
{
    std::vector<float> out(size);
    for (size_t i = 0; i < size; ++i) out[i] = (float(data[i]) - 128.0f) / 128.0f;
    return out;
}

void SfxMixer::SetSample(int number, std::vector<float> mono)
{
    if (number == kEngineSample) engineStep_ = enginePos_ = 0.0;
    if (number >= 1 && number <= kSamples) samples_[number - 1] = std::move(mono);
}

bool SfxMixer::HasSample(int number) const { return number >= 1 && number <= kSamples && !samples_[number - 1].empty(); }

size_t SfxMixer::SampleLength(int number) const { return HasSample(number) ? samples_[number - 1].size() : 0; }

void SfxMixer::Play(const S1SoundCue& cue)
{
    if (!HasSample(cue.sample) || cue.gain <= 0.0f) return;
    if (voices_.size() >= size_t(kMaxVoices)) voices_.erase(voices_.begin());
    Voice v;
    v.sample = cue.sample;
    v.step = double(kSourceRate) * double(std::max(cue.pitch, 0.01f)) / double(rate_);
    const float pan = std::clamp(cue.pan, -1.0f, 1.0f);
    v.left = cue.gain * (pan > 0.0f ? 1.0f - pan : 1.0f);
    v.right = cue.gain * (pan < 0.0f ? 1.0f + pan : 1.0f);
    voices_.push_back(v);
}

double S1EnginePitch(float rpm01)
{
    // The measured idle and held grid pitches relative to the source (#170).
    return 0.5 + 1.923 * std::clamp(double(rpm01), 0.0, 1.0);
}

void SfxMixer::SetEngine(float rpm01, bool running)
{
    const double pitch = S1EnginePitch(rpm01);
    engineStep_ = running && HasSample(kEngineSample) && std::isfinite(pitch) && rate_ > 0
                      ? double(kSourceRate) * pitch / double(rate_) : 0.0;
}

void SfxMixer::Mix(float* lr, size_t frames, float master)
{
    if (engineStep_ > 0.0)
    {
        const auto& loop = samples_[kEngineSample - 1];
        const float gain = 0.35f * master;
        for (size_t i = 0; i < frames; ++i)
        {
            const size_t k = size_t(enginePos_);
            const float f = float(enginePos_ - double(k));
            const float next = loop[k + 1 < loop.size() ? k + 1 : 0];
            const float x = (loop[k] + (next - loop[k]) * f) * gain;
            lr[2 * i] += x;
            lr[2 * i + 1] += x;
            enginePos_ += engineStep_;
            if (enginePos_ >= double(loop.size())) enginePos_ = std::fmod(enginePos_, double(loop.size()));
        }
    }
    for (Voice& v : voices_)
    {
        const std::vector<float>& s = samples_[v.sample - 1];
        const double last = double(s.size() - 1);
        const float gl = v.left * master, gr = v.right * master;
        for (size_t i = 0; i < frames && v.pos <= last; ++i)
        {
            const size_t k = size_t(v.pos);
            const float f = float(v.pos - double(k));
            const float a = s[k], b = k + 1 < s.size() ? s[k + 1] : 0.0f;
            const float x = a + (b - a) * f;
            lr[2 * i] += x * gl;
            lr[2 * i + 1] += x * gr;
            v.pos += v.step;
        }
    }
    voices_.erase(std::remove_if(voices_.begin(), voices_.end(),
                                 [this](const Voice& v) { return v.pos > double(samples_[v.sample - 1].size() - 1); }),
                  voices_.end());
}

void PeakLimiter::Process(float* lr, size_t frames, float* gains)
{
    // Ring of the last kLookAhead input frames; slot `head` holds the oldest, the one that leaves now.
    static_assert(kLookAhead > 0, "look-ahead");
    size_t head = head_;
    for (size_t i = 0; i < frames; ++i)
    {
        const float l = lr[2 * i], r = lr[2 * i + 1];
        const float peak = std::max(std::fabs(l), std::fabs(r));
        const float req = peak > ceiling_ ? target_ / peak : 1.0f;
        // The gain the leaving frame may have: for every frame in the window, its required gain reached by a linear
        // ramp over the frames until it leaves (0 for the leaving one itself).
        float allowed = 1.0f;
        if (pending_ > 0)
            for (size_t k = 0; k < kLookAhead; ++k)
            {
                const float q = need_[(head + k) % kLookAhead];
                if (q < 1.0f) allowed = std::min(allowed, q + (1.0f - q) * float(k) / float(kLookAhead));
            }
        gain_ = std::min(gain_ + 1.0f / float(kRelease), allowed);
        if (gains) gains[i] = gain_;
        minGain_ = std::min(minGain_, gain_);
        const float outL = delay_[2 * head] * gain_, outR = delay_[2 * head + 1] * gain_;
        if (need_[head] < 1.0f) --pending_;
        delay_[2 * head] = l;
        delay_[2 * head + 1] = r;
        need_[head] = req;
        if (req < 1.0f) ++pending_;
        head = (head + 1) % kLookAhead;
        lr[2 * i] = std::clamp(outL, -ceiling_, ceiling_);
        lr[2 * i + 1] = std::clamp(outR, -ceiling_, ceiling_);
    }
    head_ = head;
}

double S1MusicRetention(const float* mix, const float* music, const float* effect,
                        const float* mixGains, const float* effectGains, size_t frames)
{
    // A correlated cue can either mask attenuation or look like attenuation.
    // Remove its contribution at the mix's gain before comparing with the reference.
    constexpr double epsilon = std::numeric_limits<float>::epsilon();
    if (!mix || !music || !effect || !mixGains || !effectGains) return 0.0;
    double projection = 0.0, energy = 0.0;
    for (size_t i = 0; i < frames; ++i)
    {
        const double gm = mixGains[i], ge = effectGains[i];
        if (!(gm > epsilon && gm <= 1.0 && ge > epsilon && ge <= 1.0)) return 0.0;
        for (size_t j = 2 * i; j < 2 * i + 2; ++j)
        {
            projection += (mix[j] - effect[j] * gm / ge) * music[j];
            energy += double(music[j]) * music[j];
        }
    }
    // A reference with RMS below full-scale float precision cannot establish a pass.
    if (!std::isfinite(projection) || !std::isfinite(energy) || energy <= 2.0 * double(frames) * epsilon * epsilon) return 0.0;
    return projection / energy;
}
