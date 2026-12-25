#include "S1RaceSound.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <sstream>

namespace s1audio
{
using namespace DirectX;
namespace
{
constexpr unsigned kMaxCues = 16;

float Speed(const XMFLOAT3& v) { return XMVectorGetX(XMVector3Length(XMLoadFloat3(&v))); }

// Distances in metres, velocities in m/s. Keep very close passes centred at zero distance.
// A teleported camera must not send the resampler through zero or into an ultrasonic pitch.
struct Spatial
{
    float gain = 1, pan = 0, pitch = 1;
    Spatial(const Frame& f, const Source& source, float reach)
    {
        const XMVECTOR delta = XMVectorSubtract(XMLoadFloat3(&source.position), XMLoadFloat3(&f.listener.position));
        const float distance = XMVectorGetX(XMVector3Length(delta));
        gain = 1 / (1 + distance * distance / (reach * reach));
        if (distance < .001f) return;
        const XMVECTOR dir = XMVectorScale(delta, 1 / distance);
        pan = XMVectorGetX(XMVector3Dot(dir, XMLoadFloat3(&f.right)));
        auto radial = [&](const XMFLOAT3& v) {
            return std::clamp(XMVectorGetX(XMVector3Dot(dir, XMLoadFloat3(&v))), -120.f, 120.f);
        };
        pitch = (343 + radial(f.listener.velocity)) / (343 + radial(source.velocity));
    }
};
}

bool ReadAnimations(const std::string& table, const std::vector<uint8_t>& paths, size_t sampleCount,
                    std::vector<Animation>& result)
{
    result.clear();
    // Little-endian ANM.SPL. As in tools/s1_scenery.py only the centre carries a height.
    std::vector<XMFLOAT3> starts;
    auto word = [&](size_t offset) {
        int32_t n;
        std::memcpy(&n, paths.data() + offset, sizeof(n));
        return n;
    };
    for (size_t offset = 0; offset < paths.size();)
    {
        if (paths.size() - offset < 8 || starts.size() >= 256) return false;
        const int count = word(offset), first = word(offset + 4);
        offset += 8;
        if (count < 1 || count > 4096 || first < 0 || first >= count || size_t(count) > (paths.size() - offset) / 56)
            return false;
        const size_t p = offset + size_t(first) * 56;
        starts.emplace_back(float(word(p + 4)) / 256, float(word(p + 12)) / 256, float(word(p + 8)) / 256);
        offset += size_t(count) * 56;
    }
    std::vector<Animation> parsed;
    std::istringstream input(table);
    std::string line, name;
    bool list = false;
    size_t moving = 0;
    while (std::getline(input, line))
    {
        std::istringstream row(line);
        if (!(row >> name) || name[0] == '*') continue;
        if (!list)
        {
            list = name == "ANIMATIONS";
            continue;
        }
        if (name == "END_LIST")
        {
            result.swap(parsed);
            return !result.empty();
        }
        char f, d, s;
        float speed;
        size_t path, sample;
        std::string extra;
        if (parsed.size() >= 256 || name[0] != 's' || !(row >> f >> speed >> d >> path >> s >> sample) ||
            row >> extra || f != 'f' || d != 'd' || s != 'd' || !std::isfinite(speed) || speed < 0 ||
            path >= starts.size() || sample >= sampleCount) return false;
        parsed.push_back({sample, speed > 0 ? moving++ : SIZE_MAX, starts[path]});
    }
    return false;
}

void CollectImpacts(const std::vector<ContactEvent>& effects, const std::vector<ContactEvent>& classic,
                    std::vector<ContactEvent>& result)
{
    result = effects;
    for (const auto& hit : classic)
        if (hit.type == 0) result.push_back(hit);
}

void Mixer::Load(std::vector<Sample> samples)
{
    Reset();
    commentary_ = {};
    samples_ = std::move(samples);
    choice_.fill(0);
    for (auto& group : takes_) group.clear();
    for (size_t i = 0; i < samples_.size(); ++i)
    {
        const auto call = samples_[i].line;
        if (call > Call::None && call < Call::Count && Has(i)) takes_[size_t(call)].push_back(i);
    }
}

void Mixer::Reset()
{
    loops_.clear();
    cues_.clear();
    impacts_.clear();
    layers_.clear();
    commentary_.Stop();
    speech_ = {};
    gap_ = 0;
}

bool Mixer::Has(size_t row) const { return row < samples_.size() && !samples_[row].pcm.empty(); }

void Mixer::Set(Voice& voice, size_t row, float gain, float pitch, float pan)
{
    if (!Has(row) || !(gain > 0) || !std::isfinite(gain + pitch + pan) || rate_ <= 0)
    {
        voice = {};
        return;
    }
    const auto& r = samples_[row].row;
    if (voice.sample != row) voice.phase = 0;
    voice.sample = row;
    const auto cue = S1TableCue(r);
    gain *= cue.gain;
    pan = std::clamp(pan + cue.pan, -1.f, 1.f);
    voice.left = gain * std::min(1.f, 1 - pan);
    voice.right = gain * std::min(1.f, 1 + pan);
    voice.step = double(SfxMixer::kSourceRate) * cue.pitch * std::clamp(pitch, .01f, 5.f) / rate_;
}

void Mixer::Play(size_t row, float gain, float pan)
{
    if (!Has(row) || !(gain > .001f)) return;
    if (cues_.size() >= kMaxCues) cues_.erase(cues_.begin());
    cues_.emplace_back();
    Set(cues_.back(), row, gain, 1, pan);
}

void Mixer::Update(const Frame& frame, const std::vector<ContactEvent>& contacts)
{
    commentary_.Observe(frame.speech);
    if (!frame.speech.enabled)
    {
        speech_ = {};
        gap_ = 0;
    }
    if (frame.resultOnly)
    {
        loops_.clear();
        layers_.clear();
        cues_.clear();
        return;
    }
    // A trackside listener hears the driver pass too. Keep the driver's
    // tachometer and model, but spatialise the sound from the camera.
    const bool trackside = frame.enhanced && frame.trackside;
    layers_.resize(frame.enhanced ? frame.cars.size() : 0);
    loops_.resize(2 * frame.cars.size() + frame.scenery.size());
    size_t i = 0;
    for (size_t k = 0; k < frame.cars.size(); ++k)
    {
        const auto& car = frame.cars[k];
        Voice& motor = loops_[i++];
        Voice& skid = loops_[i++];
        if (!car.active)
        {
            motor = skid = {};
            if (frame.enhanced) layers_[k] = {};
            continue;
        }
        const bool local = k == frame.driver;
        const Spatial p(frame, car, 15);
        const bool centred = local && !trackside;
        const float pan = centred ? 0 : p.pan;
        // The local tachometer includes gear changes. Remote poses and replay files supply velocity.
        const float rpm = local ? frame.rpm : Speed(car.velocity) / 80;
        size_t row = local ? Motor : Rival;
        if (car.jet && Has(Jet)) row = car.tunnel && Has(JetTunnel) ? JetTunnel : Jet;
        else if (local && car.tunnel && Has(Tunnel)) row = Tunnel;
        const float pitch = float(S1EnginePitch(rpm)) * (centred ? 1 : p.pitch);
        if (frame.enhanced)
        {
            motor = {};
            Engine(frame, k, p.gain, pitch, pan);
        }
        else Set(motor, row, local ? .7f : .22f * p.gain, pitch, pan);
        // Same dry slip range as the skid marks. One voice per car, even with four locked wheels.
        const float slip = std::clamp((car.slip - 2) / 5.5f, 0.f, 1.f);
        Set(skid, Skid, slip * (centred ? 1 : .45f * p.gain), centred ? 1 : p.pitch, pan);
    }
    for (const auto& source : frame.scenery)
    {
        const Spatial p(frame, source, 35);
        Set(loops_[i++], source.sample, .38f * p.gain, p.pitch, p.pan);
    }
    for (const auto& hit : contacts)
    {
        if (hit.type > 2 || hit.carA >= frame.cars.size()) continue;
        const auto a = std::min(hit.carA, hit.carB), b = std::max(hit.carA, hit.carB);
        const bool wall = b == UINT32_MAX;
        const bool local = !trackside && (frame.driver == a || (!wall && frame.driver == b));
        const Spatial p(frame, {hit.position, {}}, 18);
        const float strength = std::max(hit.relSpeed, hit.impulse);
        const float gain = std::clamp(strength / 8, .15f, 1.f) * (local ? 1 : p.gain);
        if (gain < .001f || (hit.type == 2 && strength < .1f)) continue;
        // Two mirrored reports and several solver steps may describe a single impact.
        if (std::any_of(impacts_.begin(), impacts_.end(),
                        [&](const Impact& h) { return h.first == a && h.second == b; })) continue;
        if (impacts_.size() >= 64) break;
        impacts_.push_back({a, b, rate_ / 8});
        Play(wall ? Wall : Crash, gain, local ? 0 : p.pan);
    }
    for (unsigned n = 0; n < std::min(frame.props, kMaxCues); ++n) Play(Prop, 1, 0);
    for (unsigned n = 0; n < std::min(frame.gates, kMaxCues); ++n) Play(Gate, 1, 0);
}

bool Mixer::Render(Voice& voice, bool loop, float* lr, size_t frames, float volume)
{
    if (!Has(voice.sample)) return false;
    const auto& sample = samples_[voice.sample];
    const auto& pcm = sample.pcm;
    const auto& row = sample.row;
    size_t start = 0, end = pcm.size();
    if (loop && row.loopStart >= 0 && row.loopLength > 0 &&
        size_t(row.loopStart) + size_t(row.loopLength) <= end)
    {
        start = size_t(row.loopStart);
        end = start + size_t(row.loopLength);
    }
    for (size_t i = 0; i < frames; ++i)
    {
        const size_t at = size_t(voice.phase);
        const float next = at + 1 < end ? pcm[at + 1] : loop ? pcm[start] : 0;
        const float x = volume * (pcm[at] + (next - pcm[at]) * float(voice.phase - double(at)));
        lr[i * 2] += x * voice.left;
        lr[i * 2 + 1] += x * voice.right;
        voice.phase += voice.step;
        if (voice.phase >= double(end))
        {
            if (!loop) return false;
            voice.phase = double(start) + std::fmod(voice.phase - double(end), double(end - start));
        }
    }
    return true;
}

void Mixer::Speak(float* lr, size_t frames, float volume)
{
    while (frames)
    {
        if (gap_)
        {
            const size_t silent = std::min(frames, gap_);
            gap_ -= silent;
            frames -= silent;
            lr += 2 * silent;
            continue;
        }
        if (speech_.sample == SIZE_MAX)
        {
            if (!commentary_.Pending()) break;
            const size_t line = size_t(commentary_.Next());
            const auto& takes = takes_[line];
            if (takes.empty()) continue;
            const size_t row = takes[choice_[line]++ % takes.size()];
            Set(speech_, row, .95f, 1, 0);
            if (speech_.sample == SIZE_MAX) continue;
        }
        const double left = double(samples_[speech_.sample].pcm.size()) - speech_.phase;
        const size_t n = std::min(frames, size_t(std::ceil(left / speech_.step)));
        const auto rowJustPlayed = speech_.sample;
        if (!Render(speech_, false, lr, n, volume))
        {
            speech_ = {};
            // Both the lap/record and final record/result pairs are closer
            // together than two ordinary calls in the measured races.
            const auto next = commentary_.Front();
            const auto line = samples_[rowJustPlayed].line;
            const bool finalRecord = line == Call::Record && (next == Call::Win || next == Call::Lose);
            gap_ = size_t(rate_) * (finalRecord ? 1 : next == Call::Record ? 3 : 8) / 10;
        }
        frames -= n;
        lr += 2 * n;
    }
}

void Mixer::Mix(float* lr, size_t frames, float volume)
{
    Speak(lr, frames, volume);
    for (auto& group : layers_)
        for (auto& layer : group) RenderLayer(layer, lr, frames, volume);
    for (auto& v : loops_) Render(v, true, lr, frames, volume);
    cues_.erase(std::remove_if(cues_.begin(), cues_.end(), [&](Voice& v) {
        return !Render(v, false, lr, frames, volume);
    }), cues_.end());
    impacts_.erase(std::remove_if(impacts_.begin(), impacts_.end(), [&](Impact& h) {
        h.hold -= int(frames);
        return h.hold <= 0;
    }), impacts_.end());
}
} // namespace s1audio
