// No sound card, files or external instruments. Test the mixer-rate PCM itself.
#include "OplPlayer.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace
{
using Opl::Chip;
using Opl::Render;
using Opl::Write;
constexpr size_t rate = 48000;
int checks = 0, failed = 0;

void Check(bool ok, const char* what)
{
    ++checks;
    if (!ok)
    {
        ++failed;
        std::printf("FAILED: %s\n", what);
    }
}

bool Silent(const std::vector<float>& audio, size_t first, size_t end, size_t side)
{
    for (size_t i = first; i < end; ++i)
        if (audio[2 * i + side] != 0.0f) return false;
    return true;
}

// Count periods between interpolated upward zero crossings in the steady part of the note.
double Frequency(const std::vector<float>& audio, size_t side)
{
    size_t count = 0;
    double first = 0.0, last = 0.0;
    for (size_t i = rate / 4; i < 3 * rate / 4; ++i)
    {
        const double a = audio[2 * (i - 1) + side], b = audio[2 * i + side];
        if (a < 0 && b >= 0)
        {
            last = double(i - 1) - a / (b - a);
            if (!count++) first = last;
        }
    }
    return count < 2 ? 0.0 : (count - 1) * double(rate) / (last - first);
}

void TestTone(Chip chip, uint8_t routing)
{
    const bool opl3 = chip == Chip::OPL3;
    std::vector<Write> notes;
    if (opl3) notes.push_back({0, 0x105, 1});
    auto write = [&](size_t when, int reg, uint8_t value) {
        notes.push_back({when, uint16_t(reg + (opl3 ? 0x100 : 0)), value});
    };
    // Carrier only. Block 4, F-number 512 and multiplier one give 128 native samples per cycle.
    write(0, 0x40, 63);
    write(0, 0x23, 0x21);
    write(0, 0x43, 12);
    write(0, 0x63, 0xf0);
    write(0, 0x83, 0x0f);
    write(0, 0xc0, routing);
    write(rate / 8, 0xa0, 150);
    write(rate / 8, 0xa0, 0); // last simultaneous write wins
    write(rate / 8, 0xb0, 0x32);
    write(7 * rate / 8, 0xb0, 0x12);

    std::vector<float> audio, repeat;
    Check(Render(chip, notes, rate, audio), "render accepted");
    Check(audio.size() == rate * 2, "one second stereo");
    if (audio.size() != rate * 2) return;
    Check(Render(chip, notes, rate, repeat) && repeat.size() == audio.size() &&
          !std::memcmp(audio.data(), repeat.data(), audio.size() * sizeof(float)), "bit-identical restart");
    auto stream = Opl::Start(chip, notes, rate);
    Check(stream != nullptr, "stream created");
    if (!stream) return;
    for (size_t block : {size_t(457), size_t(1024)})
    {
        std::fill(repeat.begin(), repeat.end(), 0.0f);
        size_t pos = 0;
        while (pos < rate)
        {
            size_t n = stream->Read(repeat.data() + pos * 2, block);
            if (!n) break;
            pos += n;
        }
        Check(pos == rate && stream->Read(repeat.data(), 1) == 0 && repeat == audio, "stream matches full render");
        Check(!stream->Saturated(), "native bus below full scale");
        stream->Reset();
    }
    write(rate, 0xb0, 0x32);
    Check(Render(chip, notes, rate, repeat) && audio == repeat, "end boundary is silent");
    const size_t side = routing & 0xa0 ? 1 : 0;
    // Leave space for the sinc filter on both sides of the transition.
    Check(Silent(audio, 0, rate / 8 - 16, side) && !Silent(audio, rate / 8, rate / 8 + 50, side), "key-on time");
    Check(!Silent(audio, 7 * rate / 8 - 50, 7 * rate / 8, side) &&
          Silent(audio, 7 * rate / 8 + 1024, rate, side), "key-off time");
    const double hz = Frequency(audio, side);
    std::printf("OPL%d route %02x, %.4f Hz\n", opl3 ? 3 : 2, unsigned(routing), hz);
    Check(std::abs(hz - 49716.0 / 128) < 0.05, "frequency at mixer rate");
    Check(std::all_of(audio.begin(), audio.end(), [](float x) { return std::abs(x) < 1.0f; }), "clean level");
    if (opl3)
        Check(Silent(audio, 0, rate, 1 - side), "only the selected OPL3 output sounds");
    else
    {
        bool mono = true;
        for (size_t i = 0; i < rate; ++i) mono &= audio[2 * i] == audio[2 * i + 1];
        Check(mono, "OPL2 centred");
    }
}

void TestSaturation()
{
    // Nine full-level carriers in phase on one bus saturate at the chip, before stereo folding.
    std::vector<Write> notes = {{0, 0x105, 1}};
    for (unsigned i = 0; i < 9; ++i)
    {
        const unsigned op = (i / 3) * 8 + i % 3;
        notes.push_back({0, uint16_t(0x40 + op), 63});
        notes.push_back({0, uint16_t(0x23 + op), 0x21});
        notes.push_back({0, uint16_t(0x63 + op), 0xf0});
        notes.push_back({0, uint16_t(0xc0 + i), 0x10});
        notes.push_back({0, uint16_t(0xb0 + i), 0x32});
    }
    float buffer[1024];
    auto stream = Opl::Start(Chip::OPL3, std::move(notes), 512);
    Check(stream && stream->Read(buffer, 512) == 512 && stream->Saturated(), "detect native bus saturation");
    if (stream) stream->Reset();
    Check(stream && !stream->Saturated(), "reset clears saturation");
}
} // namespace

int main()
{
    std::vector<float> audio;
    for (Chip chip : {Chip::OPL2, Chip::OPL3})
    {
        Check(Render(chip, {}, 0, audio) && audio.empty(), "zero-length render");
        Check(Render(chip, {}, rate, audio) && audio == std::vector<float>(rate * 2, 0), "reset chip silent");
        Check(Render(chip, {{0, 0x23, 0x21}, {10, 0xa0, 0xff}}, 201, audio) &&
              audio == std::vector<float>(402, 0), "unkeyed voice silent");
        Check(!Render(chip, {{2, 1, 0}, {1, 1, 0}}, 3, audio) && audio.empty(), "unsorted times");
        Check(!Render(chip, {{5, 1, 0}}, 4, audio), "late write");
        Check(!Render(chip, {}, SIZE_MAX, audio), "size overflow");
    }
    Check(!Render(Chip::OPL2, {{0, 0x100, 1}}, 1, audio), "OPL2 register range");
    Check(!Render(Chip::OPL3, {{0, 0x200, 1}}, 1, audio), "OPL3 register range");
    TestTone(Chip::OPL2, 0);
    TestSaturation();
    for (int mask : {0x10, 0x20, 0x40, 0x80}) TestTone(Chip::OPL3, uint8_t(mask));
    std::printf("OPL player: %d checks, %d failed\n", checks, failed);
    return failed ? 1 : 0;
}
