#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

namespace Opl
{
enum class Chip { OPL2, OPL3 };

struct Write
{
    uint64_t frame; // Stereo frame at the 48 kHz mixer rate.
    uint16_t reg;   // OPL2 uses 0..255. OPL3 also accepts bank 1 at 256..511.
    uint8_t value;
};

// Start with a reset chip. Writes must be in time order, with ties applied in list order.
// A write exactly at the end is allowed and inaudible. Invalid input clears the output.
// Success produces exactly frames * 2 floats, left then right, in [-1, 1].
bool Render(Chip chip, const std::vector<Write>& writes, size_t frames, std::vector<float>& stereo);

// Incremental playback uses the same validation, time base and mix as Render.
class Stream
{
public:
    virtual ~Stream() = default;
    virtual size_t Read(float* stereo, size_t frames) = 0;
    virtual bool Saturated() const = 0; // a chip bus reached the signed 16-bit limit before mixing
    virtual void Reset() = 0;
};
std::unique_ptr<Stream> Start(Chip chip, std::vector<Write> writes, size_t frames);
} // namespace Opl
