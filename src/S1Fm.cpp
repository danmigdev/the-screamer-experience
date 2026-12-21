#include "S1Fm.h"
#include "MusicResampler.h"

#include <array>
#include <charconv>
#include <cstring>
#include <sstream>

namespace S1Fm
{
bool ReadOrder(const std::string& table, std::vector<int>& order)
{
    order.clear();
    std::istringstream input(table);
    std::vector<int> slots;
    bool reading = false;
    for (std::string line; std::getline(input, line);)
    {
        std::istringstream words(line);
        std::string token;
        if (!(words >> token) || token[0] == '*') continue;
        if (!reading) { reading = token == "CD_TRACKS"; continue; }
        if (token == "END_LIST")
        {
            order.swap(slots);
            return !order.empty();
        }
        do
        {
            if (token[0] == '*') break;
            if (token[0] != 'd') return false;
            int n = 0;
            const auto end = token.data() + token.size();
            const auto parsed = std::from_chars(token.data() + 1, end, n);
            if (parsed.ec != std::errc{} || parsed.ptr != end || n < 1 || n > 99 || slots.size() == 128) return false;
            slots.push_back(n);
        } while (words >> token);
    }
    return false;
}

namespace
{
using Bytes = std::vector<uint8_t>;

uint16_t U16(const Bytes& data, size_t i) { return uint16_t(data[i] | data[i + 1] << 8); }
uint32_t U32(const Bytes& data, size_t i) { return U16(data, i) | uint32_t(U16(data, i + 2)) << 16; }

struct Instrument
{
    const uint8_t* patch = nullptr;
    uint8_t pitch = 0;
};
using Bank = std::array<Instrument, 128>;

bool ReadBank(const Bytes& data, Bank& bank)
{
    if (data.size() < 28 || U16(data, 0) != 0 || std::memcmp(data.data() + 2, "ADLIB-", 6)) return false;
    const size_t names = U32(data, 12), patches = U32(data, 16);
    if (names < 28 || names >= patches || patches > data.size() || (patches - names) % 12) return false;
    const size_t count = (patches - names) / 12;
    // Some writers store the highest index instead of the count. Both extents must agree.
    const size_t stored = U16(data, 10);
    if (!count || count > bank.size() || data.size() - patches != 30 * count ||
        (stored != count && stored + 1 != count) || U16(data, 8) > count) return false;
    for (size_t i = 0; i < count; ++i)
    {
        const size_t row = names + i * 12;
        const size_t index = U16(data, row);
        if (index >= count || data[row + 2] > 127) return false;
        bank[i] = {data.data() + patches + 30 * index, data[row + 2]};
    }
    return true;
}

struct Event
{
    uint32_t tick;
    uint8_t status, a, b;
};

bool ReadTrack(const Bytes& data, size_t pos, size_t end, uint32_t limit, std::vector<Event>& events, uint32_t& last)
{
    uint32_t tick = 0;
    while (pos < end)
    {
        // HMP stores least-significant groups first. The high bit marks the final group.
        uint32_t delta = 0;
        for (unsigned shift = 0;; shift += 7)
        {
            if (pos == end || shift >= 28) return false;
            const uint8_t part = data[pos++];
            delta |= uint32_t(part & 127) << shift;
            if (part & 128) break;
        }
        if (delta > limit - tick || end - pos < 2) return false;
        tick += delta;
        const uint8_t status = data[pos++], a = data[pos++];
        if (status == 0xff)
        {
            // The supported revision's tracks end with an empty end-of-track event.
            if (a != 0x2f || pos + 1 != end || data[pos] != 0) return false;
            last = std::max(last, tick);
            return true;
        }
        if (status < 0x80 || status >= 0xf0 || a >= 128) return false;
        uint8_t b = 0;
        if (status < 0xc0 || status >= 0xe0)
        {
            if (pos == end || data[pos] >= 128) return false;
            b = data[pos++];
        }
        if (events.size() == 250000) return false;
        events.push_back({tick, status, a, b});
    }
    return false;
}

bool ReadTracks(const Bytes& data, std::vector<Event>& events, uint32_t& rate, uint32_t& last)
{
    size_t pos = 0x388;
    if (data.size() < pos || std::memcmp(data.data(), "HMIMIDIP013195", 14)) return false;
    const size_t extent = U32(data, 0x20);
    const uint32_t count = U32(data, 0x30);
    rate = U32(data, 0x38);
    if (!count || count > 32 || !rate || rate > 10000 || extent < pos || extent > data.size()) return false;
    if (extent != data.size() && (data.size() - extent != count ||
        std::any_of(data.begin() + extent, data.end(), [](uint8_t v) { return v != 0; }))) return false;
    for (uint32_t i = 0; i < count; ++i)
    {
        if (extent - pos < 12 || U32(data, pos) != i) return false;
        const size_t length = U32(data, pos + 4);
        if (length < 16 || length > extent - pos ||
            !ReadTrack(data, pos + 12, pos + length, rate * 600, events, last)) return false;
        pos += length;
    }
    if (pos != extent || !last) return false;
    std::stable_sort(events.begin(), events.end(), [](const Event& a, const Event& b) { return a.tick < b.tick; });
    return true;
}

struct Channel
{
    int program = 0, volume = 127, pan = 64, bend = 0, modulation = 0;
};

struct Voice
{
    int channel = -1, key = 0, velocity = 0, pitch = 0;
    size_t age = 0;
    const uint8_t* patch = nullptr;
};

// Each bank of nine two-operator channels has three groups of three modulators.
// The corresponding carriers are three registers above them.
struct Synth
{
    Song& song;
    const Bank& melodic;
    const Bank& drums;
    Channel channels[16] = {};
    Voice voices[18] = {};
    uint64_t frame = 0;
    size_t serial = 0;

    void Write(int reg, int value)
    {
        song.writes.push_back({frame, uint16_t(reg), uint8_t(value)});
    }

    void Program(int i, bool start, bool keyOn)
    {
        const Voice& v = voices[i];
        const Channel& ch = channels[v.channel];
        const int base = i >= 9 ? 256 : 0;
        const int n = i % 9;
        const int reg = base + n;
        const bool additive = !v.patch[14];
        const int pan = ch.pan < 32 ? 0x10 : ch.pan > 95 ? 0x20 : 0x30;
        if (keyOn)
        {
            Write(0xc0 + reg, pan | ((v.patch[4] & 7) << 1) | int(additive));
            const double level = (v.velocity * ch.volume) / (127.0 * 127.0);
            // OPL total level is in 0.75 dB steps. Leave 12 dB for overlapping voices.
            const int loss = level > 0 ? 16 + int(std::lround(-20.0 * std::log10(level) / 0.75)) : 63;
            for (int op = 0; op < 2; ++op)
            {
                const int slot = base + (n / 3) * 8 + n % 3 + op * 3;
                const uint8_t* p = v.patch + 2 + 13 * op;
                Write(0x20 + slot, (p[9] ? 128 : 0) | (p[10] || ch.modulation >= 64 ? 64 : 0) |
                      (p[5] ? 32 : 0) | (p[11] ? 16 : 0) | (p[1] & 15));
                const int atten = (op || additive) ? loss : 0;
                Write(0x40 + slot, ((p[0] & 3) << 6) | std::min(63, (p[8] & 63) + atten));
                if (!start) continue;
                Write(0x60 + slot, ((p[3] & 15) << 4) | (p[6] & 15));
                Write(0x80 + slot, ((p[4] & 15) << 4) | (p[7] & 15));
                Write(0xe0 + slot, v.patch[28 + op] & 7);
            }
        }
        const double hz = 440.0 * std::exp2((v.pitch - 69 + ch.bend / 4096.0) / 12.0);
        int block = 0;
        double fnum = hz * 1048576.0 / 49716.0;
        while (fnum >= 1023.5 && block < 7) { fnum *= 0.5; ++block; }
        const int pitch = std::clamp(int(std::lround(fnum)), 1, 1023);
        Write(0xa0 + reg, pitch & 255);
        Write(0xb0 + reg, (keyOn ? 32 : 0) | (block << 2) | (pitch >> 8));
    }

    bool Apply(const Event& e)
    {
        const int channel = e.status & 15, type = e.status >> 4;
        Channel& ch = channels[channel];
        if (type == 9 && e.b)
        {
            int chosen = -1;
            for (int i = 0; i < 18; ++i)
                if (voices[i].channel < 0 && (chosen < 0 || voices[i].age < voices[chosen].age)) chosen = i;
            if (chosen < 0) return false; // never steal a sounding note
            const bool percussion = channel == 9;
            const Instrument& sound = percussion ? drums[e.a] : melodic[ch.program];
            if (!sound.patch) return false;
            voices[chosen] = {channel, e.a, e.b, percussion ? sound.pitch : e.a, ++serial, sound.patch};
            Program(chosen, true, true);
            ++song.notes;
            song.maxVoices = std::max(song.maxVoices, song.notes - song.releases);
        }
        else if (type == 8 || type == 9)
        {
            int chosen = -1;
            for (int i = 0; i < 18; ++i)
                if (voices[i].channel == channel && voices[i].key == e.a &&
                    (chosen < 0 || voices[i].age < voices[chosen].age)) chosen = i;
            if (chosen < 0) return false;
            Program(chosen, false, false);
            voices[chosen].channel = -1;
            voices[chosen].age = ++serial;
            ++song.releases;
        }
        else if (type == 12) ch.program = e.a;
        else
        {
            if (type == 14) ch.bend = (e.b << 7) + e.a - 8192;
            else if (type == 11 && e.a == 7) ch.volume = e.b;
            else if (type == 11 && e.a == 10) ch.pan = e.b;
            else if (type == 11 && e.a == 1) ch.modulation = e.b;
            else return true; // pressure, bank and effect sends have no dedicated OPL controls
            for (int i = 0; i < 18; ++i)
                if (voices[i].channel == channel) Program(i, false, true);
        }
        return song.writes.size() <= 1000000;
    }
};
} // namespace

bool Compile(const Bytes& hmp, const Bytes& melodic, const Bytes& drum, Song& song, std::string& error)
{
    song = {};
    error.clear();
    Bank instruments = {}, percussion = {};
    if (!ReadBank(melodic, instruments) || !ReadBank(drum, percussion))
    {
        error = "invalid HMI instrument bank";
        return false;
    }
    std::vector<Event> events;
    uint32_t rate = 0, last = 0;
    if (!ReadTracks(hmp, events, rate, last))
    {
        error = "invalid or unsupported HMP tracks";
        return false;
    }
    Song result;
    Synth synth{result, instruments, percussion};
    synth.Write(0x105, 1); // enable OPL3 before addressing the second bank
    for (const Event& event : events)
    {
        synth.frame = (uint64_t(event.tick) * kMusicRate + rate / 2) / rate;
        if (!synth.Apply(event))
        {
            error = "unmatched note, missing patch or OPL capacity exceeded";
            return false;
        }
    }
    if (!result.notes || result.notes != result.releases)
    {
        error = "empty song or unreleased notes";
        return false;
    }
    result.frames = size_t((uint64_t(last) * kMusicRate + rate / 2) / rate);
    song = std::move(result);
    return true;
}
} // namespace S1Fm
