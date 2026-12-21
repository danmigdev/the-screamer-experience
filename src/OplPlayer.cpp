#include "OplPlayer.h"
#include "MusicResampler.h"

#ifdef _MSC_VER
#pragma warning(push)
#pragma warning(disable : 4100 4244)
#endif
#include <ymfm_opl.h>
#ifdef _MSC_VER
#pragma warning(pop)
#endif

namespace Opl
{
namespace
{
// Both PC chips run at approximately 14,318,180 / 288 stereo frames per second.
constexpr uint64_t kNativeRate = 49716;

template<class Device>
class Source
{
public:
    Source(const std::vector<Write>& writes, size_t frames) : chip_(port_), writes_(writes), frames_(frames)
    {
        chip_.reset();
    }

    size_t Read(float* out, size_t frames)
    {
        size_t done = 0;
        while (done < frames)
        {
            typename Device::output_data samples[256];
            size_t count = std::min(frames - done, size_t(256));
            while (next_ < writes_.size() && writes_[next_].frame < frames_)
            {
                const auto& w = writes_[next_];
                // Round each absolute time up to the first chip tick at or after the write.
                const uint64_t tick = (w.frame * kNativeRate + kMusicRate - 1) / kMusicRate;
                if (tick > position_)
                {
                    count = std::min(count, size_t(tick - position_));
                    break;
                }
                const uint32_t port = w.reg >= 256 ? 2 : 0;
                chip_.write(port, uint8_t(w.reg));
                chip_.write(port + 1, w.value);
                ++next_;
            }

            chip_.generate(samples, uint32_t(count));
            for (size_t i = 0; i < count; ++i)
            {
                const auto& buses = samples[i].data;
                if constexpr (Device::OUTPUTS == 1)
                {
                    out[0] = out[1] = float(buses[0]) / 32768.0f;
                }
                else
                {
                    // Fold the four OPL3 buses into two stereo pairs with room for both.
                    out[0] = float(buses[0] + buses[2]) / 65536.0f;
                    out[1] = float(buses[1] + buses[3]) / 65536.0f;
                }
                out += 2;
            }
            position_ += count;
            done += count;
        }
        return done;
    }

private:
    ymfm::ymfm_interface port_;
    Device chip_;
    const std::vector<Write>& writes_;
    size_t frames_, next_ = 0;
    uint64_t position_ = 0;
};

template<class Device>
bool RenderChip(const std::vector<Write>& writes, size_t frames, std::vector<float>& stereo)
{
    Source<Device> source(writes, frames);
    MusicResampler<Source<Device>> resampler;
    resampler.Init(int(kNativeRate));
    stereo.resize(frames * 2);
    if (resampler.Process(source, stereo.data(), frames) != frames)
    {
        stereo.clear();
        return false;
    }
    for (float& sample : stereo) sample = std::clamp(sample, -1.0f, 1.0f);
    return true;
}
} // namespace

bool Render(Chip chip, const std::vector<Write>& writes, size_t frames, std::vector<float>& stereo)
{
    stereo.clear();
    if (chip != Chip::OPL2 && chip != Chip::OPL3) return false;
    if (frames > stereo.max_size() / 2 || frames > (UINT64_MAX - kMusicRate) / kNativeRate) return false;
    uint64_t previous = 0;
    for (const auto& w : writes)
    {
        if (w.frame < previous || w.frame > frames || w.reg >= (chip == Chip::OPL2 ? 256 : 512)) return false;
        previous = w.frame;
    }
    if (!frames) return true;
    return chip == Chip::OPL2 ? RenderChip<ymfm::ym3812>(writes, frames, stereo)
                             : RenderChip<ymfm::ymf262>(writes, frames, stereo);
}
} // namespace Opl
