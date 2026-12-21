#include "OplPlayer.h"
#include "MusicResampler.h"
#include <optional>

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

    bool Saturated() const { return saturated_; }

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
                for (auto sample : buses)
                    if (sample >= 32767 || sample <= -32768) saturated_ = true;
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
    bool saturated_ = false;
};

template<class Device>
class ChipStream final : public Stream
{
public:
    ChipStream(std::vector<Write> writes, size_t frames) : writes_(std::move(writes)), frames_(frames) { Reset(); }

    bool Saturated() const override { return source_->Saturated(); }

    void Reset() override
    {
        source_.emplace(writes_, frames_);
        resampler_.Init(int(kNativeRate));
        left_ = frames_;
    }

    size_t Read(float* stereo, size_t frames) override
    {
        const size_t n = resampler_.Process(*source_, stereo, std::min(frames, left_));
        for (size_t i = 0; i < n * 2; ++i) stereo[i] = std::clamp(stereo[i], -1.0f, 1.0f);
        left_ -= n;
        return n;
    }

private:
    std::vector<Write> writes_;
    size_t frames_, left_ = 0;
    std::optional<Source<Device>> source_;
    MusicResampler<Source<Device>> resampler_;
};
} // namespace

std::unique_ptr<Stream> Start(Chip chip, std::vector<Write> writes, size_t frames)
{
    if (chip != Chip::OPL2 && chip != Chip::OPL3) return nullptr;
    if (frames > (UINT64_MAX - kMusicRate) / kNativeRate) return nullptr;
    uint64_t previous = 0;
    for (const auto& w : writes)
    {
        if (w.frame < previous || w.frame > frames || w.reg >= (chip == Chip::OPL2 ? 256 : 512)) return nullptr;
        previous = w.frame;
    }
    if (chip == Chip::OPL2) return std::make_unique<ChipStream<ymfm::ym3812>>(std::move(writes), frames);
    return std::make_unique<ChipStream<ymfm::ymf262>>(std::move(writes), frames);
}

bool Render(Chip chip, const std::vector<Write>& writes, size_t frames, std::vector<float>& stereo)
{
    stereo.clear();
    auto stream = Start(chip, writes, frames);
    if (!stream || frames > stereo.max_size() / 2) return false;
    stereo.resize(frames * 2);
    return stream->Read(stereo.data(), frames) == frames;
}
} // namespace Opl
