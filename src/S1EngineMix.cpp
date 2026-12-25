#include "S1RaceSound.h"

#include <algorithm>
#include <cmath>

namespace s1audio
{
// Apply the same model-dependent ratios to the engine and exhaust on every
// grid and in replays. The only oscillators are the local PCM recordings.
void Mixer::Engine(const Frame& frame, size_t k, float gain, float pitch, float pan)
{
    using namespace DirectX;
    const auto& car = frame.cars[k];
    const bool local = k == frame.driver, cabin = local && frame.interior;
    const float speed = std::clamp(XMVectorGetX(XMVector3Length(XMLoadFloat3(&car.velocity))) / 80, 0.f, 1.f);
    const float rpm = local ? std::clamp(frame.rpm, 0.f, 1.f) : speed;
    const float load = std::clamp(car.load, 0.f, 1.f);
    const float voice = float((car.model * 7) % 17) / 16;
    const float wear = std::clamp(car.damage, 0.f, 1.f);
    const float limiter = std::clamp((rpm - .955f) * 22, 0.f, 1.f);
    // Keep a remote grid's combined level below the driver's. A trackside
    // listener has no close, centred driver's voice to protect.
    const float crowd = std::sqrt(float(std::max(size_t(1), frame.cars.size())) / 4);
    const bool trackside = frame.trackside || frame.driver == SIZE_MAX;
    gain = local && !trackside ? 1 : gain * (trackside ? .52f : frame.interior ? .19f : .30f) / std::max(1.f, crowd);
    const float throttle = (1 - limiter * .35f) * load;
    const float note = pitch * (.86f + .29f * voice) * (1 - .09f * wear);
    auto layer = [&](size_t n, size_t row, float level, float rate, float filter) {
        Layer& l = layers_[k][n];
        if (row != l.target.sample) l = {};
        Set(l.target, row, 1, rate, pan);
        const float amount = car.disabled ? 0 : level * gain;
        l.target.left *= amount;
        l.target.right *= amount;
        l.filter = filter;
        l.roughness = wear * wear * .8f + limiter * .16f;
        if (l.step == 0) l.step = l.target.step;
    };
    const size_t body = car.jet && Has(Jet) ? Jet : local || !Has(Rival) ? Motor : Rival;
    const float coast = (1 - load) * rpm;
    // Open throttle brightens the intake. The deeper exhaust remains audible
    // when the driver lifts. The transmission follows road speed through shifts.
    layer(0, body, .32f + .24f * throttle + .06f * coast, note, (cabin ? .17f : .31f) + .47f * throttle);
    layer(1, Motor, (cabin ? .11f : .18f) + .16f * load + .10f * coast,
          note * (.56f + .14f * voice), .14f + voice * .15f);
    layer(2, Rival, (cabin ? .16f : .075f) * speed, .75f + speed * 2.15f, .52f);
    // Filter the local tyre recording for the air/road bed. Real wheel slip
    // still drives the separate skid cue in the original effects pass.
    layer(3, Skid, (cabin ? .055f : .12f) * speed * speed, .48f + speed * .42f, .10f);
    layer(4, car.jet && Has(JetTunnel) ? JetTunnel : Tunnel, car.tunnel ? .33f : 0, note * .98f, .45f);
}

void Mixer::RenderLayer(Layer& layer, float* lr, size_t frames, float volume)
{
    Voice& v = layer.target;
    if (!Has(v.sample) || rate_ <= 0) return;
    if (v.left == 0 && v.right == 0 && layer.left < .00001f && layer.right < .00001f)
    {
        layer.left = layer.right = 0;
        return;
    }
    const auto& sample = samples_[v.sample];
    const auto& pcm = sample.pcm;
    const auto& row = sample.row;
    size_t start = 0, end = pcm.size();
    if (row.loopStart >= 0 && row.loopLength > 0 && size_t(row.loopStart) + size_t(row.loopLength) <= end)
    {
        start = size_t(row.loopStart);
        end = start + size_t(row.loopLength);
    }
    // Overlap up to 6 ms at each seam, then carry on after the overlap.
    const size_t overlap = std::min(size_t(SfxMixer::kSourceRate * 6 / 1000), (end - start) / 4);
    const float smooth = 1 - std::exp(-1.f / (.012f * rate_));
    auto read = [&](double position) {
        const size_t i = size_t(position);
        return pcm[i] + (pcm[i + 1 < end ? i + 1 : start] - pcm[i]) * float(position - double(i));
    };
    for (size_t j = 0; j < frames; ++j)
    {
        layer.left += (v.left - layer.left) * smooth;
        layer.right += (v.right - layer.right) * smooth;
        layer.step += (v.step - layer.step) * smooth;
        float x = read(v.phase);
        if (overlap && v.phase >= double(end - overlap))
        {
            const double t = v.phase - double(end - overlap);
            x += (read(double(start) + t) - x) * float(t / double(overlap));
        }
        // A worn engine drops part of a firing cycle. Drive the attenuation
        // from sample phase, so the irregularity speeds up with the motor.
        if (layer.roughness > 0 && (size_t(v.phase) / 217) % 5 == 0) x *= 1 - layer.roughness;
        layer.low += layer.filter * (x - layer.low);
        lr[j * 2] += volume * layer.left * layer.low;
        lr[j * 2 + 1] += volume * layer.right * layer.low;
        v.phase += layer.step;
        if (v.phase >= double(end))
            v.phase = double(start + overlap) + std::fmod(v.phase - double(end), double(end - start - overlap));
    }
}
} // namespace s1audio
