// Headless test of the original S1 menu sounds (src/S1Sound.*, S1-072 increment 3b): the action -> sample mapping and
// its level, pitch and pan against the measurements of the original under DOSBox (plan
// docs/plans/20261203_215011_s1_front_inc3b_sounds_options.md), the SOUND_FX table reader, the 8-bit decoding, the
// effects mixer (resampling, pitch, pan, master, voices) and the peak limiter that keeps the music and the effects
// from clipping. Synthetic samples and a synthetic table only. Built and run by tools/test_s1_sound.bat.

#include "S1Sound.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

namespace
{
int g_checks = 0, g_failed = 0;

void Check(bool ok, const char* what, double got = 0.0, double want = 0.0)
{
    ++g_checks;
    if (!ok)
    {
        ++g_failed;
        std::printf("FAILED: %s (got %.5f, want %.5f)\n", what, got, want);
    }
}

void Near(double got, double want, double tol, const char* what) { Check(std::fabs(got - want) <= tol, what, got, want); }

// A synthetic SOUND_FX table in the user's format, between other lists: nine invented rows, each with its own volume,
// loop words, pitch and pan (flags in the upper bits of row 9).
const char* kTable = "CHEATS\r\n*\tcheat_name\r\n\r\n\tsABCDE\r\nEND_LIST\r\n\r\n"
                     "SOUND_FX\r\n*\tname\tvolume\tloop\tloop_start\tloop_leng\tpitch\tpan\r\n\r\n"
                     "\tsmenu1\tx00007000\td0\td12\td0\tx0000f000\tx01001000\r\n"
                     "\tsmenu2\tx00006000\td0\td0\td4\tx00011000\tx0100f000\r\n"
                     "\tsmenu3\tx00007fff\td1\td0\td0\tx00012000\tx01000800\r\n"
                     "\tsmenu4\tx00005000\td0\td3\td0\tx0000e000\tx0100f800\r\n"
                     "\tsmenu5\tx00004000\td0\td0\td0\tx00010800\tx02002000\r\n"
                     "\tsmenu6\tx00007800\td0\td0\td9\tx0000f800\tx0100e000\r\n"
                     "\tsmenu7\tx00003fff\td0\td0\td0\tx00018000\tx01004000\r\n"
                     "\tsmenu8\tx00002000\td2\td0\td0\tx00014000\tx01000400\r\n"
                     "\tsmenu9\tx10007fff\td-1\td0\td0\tx10010000\tx0100c000\r\n"
                     "END_LIST\r\n\r\nCD_TRACKS\r\n\td1\r\nEND_LIST\r\n";

std::vector<float> Sine(double hz, double seconds, double amp, int rate = SfxMixer::kSourceRate)
{
    std::vector<float> s(size_t(seconds * rate));
    for (size_t i = 0; i < s.size(); ++i) s[i] = float(amp * std::sin(6.283185307 * hz * double(i) / rate));
    return s;
}

double ZeroCrossingHz(const std::vector<float>& lr, int channel, size_t a, size_t b, int rate)
{
    size_t n = 0;
    for (size_t i = a + 1; i < b; ++i)
        if ((lr[2 * (i - 1) + channel] < 0.0f) != (lr[2 * i + channel] < 0.0f)) ++n;
    return double(n) / 2.0 / (double(b - a) / rate);
}

double Peak(const std::vector<float>& lr, int channel)
{
    double p = 0.0;
    for (size_t i = channel; i < lr.size(); i += 2) p = std::max(p, double(std::fabs(lr[i])));
    return p;
}

void Mapping()
{
    // Measured (DOSBox sessions 1 and 2 of increment 3b): the sample of every action.
    const struct
    {
        S1Sfx sfx;
        int sample;
        const char* name;
    } want[] = {{S1Sfx::Page, 1, "page"},          {S1Sfx::Line, 2, "line"},
                {S1Sfx::Value, 3, "value"},        {S1Sfx::Leave, 4, "leave"},
                {S1Sfx::RecordRow, 5, "record-row"}, {S1Sfx::NamePosition, 6, "name-position"},
                {S1Sfx::NameLetter, 0, "name-letter"}, {S1Sfx::Pick, 7, "pick"},
                {S1Sfx::Cheat, 9, "cheat"},        {S1Sfx::None, 0, "none"}};
    for (const auto& w : want)
    {
        Check(S1SfxSample(w.sfx) == w.sample, (std::string("the measured sample of ") + w.name).c_str(), S1SfxSample(w.sfx), w.sample);
        Check(std::string(S1SfxName(w.sfx)) == w.name && S1SfxFromName(w.name) == w.sfx, (std::string("name round trip: ") + w.name).c_str());
    }
    bool menu8 = false;
    for (int k = 0; k < int(S1Sfx::Count); ++k) menu8 = menu8 || S1SfxSample(S1Sfx(k)) == 8;
    Check(!menu8, "MENU8 belongs to no measured action");
    Check(S1SfxFromName("bogus") == S1Sfx::None, "an unknown name is no action");
}

void Table()
{
    std::vector<S1SoundRow> rows;
    std::string err;
    Check(ParseSoundFxTable(kTable, rows, &err) && rows.size() == 9, "the SOUND_FX list reads (nine rows)", double(rows.size()), 9);
    if (rows.size() != 9) return;
    Check(rows[0].name == "menu1" && rows[8].name == "menu9", "row names without their type letter");
    Check(rows[0].volume == 0x7000 && rows[0].pitch == 0xf000 && rows[0].pan == 0x01001000 && rows[0].loop == 0,
          "row values (hex and decimal words)");
    Check(rows[8].loop == -1 && rows[8].volume == 0x10007fffu, "a negative decimal and a flagged word");
    // Each action's cue takes its measured sample's row: volume, pitch and pan (the invented rows 1 to 6).
    const struct
    {
        S1Sfx sfx;
        double gain, pitch, pan;
    } expect[] = {{S1Sfx::Page, 0x7000 / double(0x7fff), 0.9375, 0.125},
                  {S1Sfx::Line, 0x6000 / double(0x7fff), 1.0625, -0.125},
                  {S1Sfx::Value, 1.0, 1.125, 0.0625},
                  {S1Sfx::Leave, 0x5000 / double(0x7fff), 0.875, -0.0625},
                  {S1Sfx::RecordRow, 0x4000 / double(0x7fff), 1.03125, 0.25},
                  {S1Sfx::NamePosition, 0x7800 / double(0x7fff), 0.96875, -0.25}};
    for (const auto& x : expect)
    {
        const S1SoundCue c = S1SfxCue(x.sfx, rows);
        Check(c.sample == S1SfxSample(x.sfx) && std::fabs(c.gain - kS1MenuLevel * x.gain) < 1e-6 &&
                  std::fabs(c.pitch - x.pitch) < 1e-6 && std::fabs(c.pan - x.pan) < 1e-6,
              (std::string("the cue of ") + S1SfxName(x.sfx) + " from its row").c_str());
    }
    Near(kS1MenuLevel, 1.0, 0.0, "the menu sounds at the music's level (measured: both about unity in DOSBox's mix)");
    // The words' low bits: volume / 0x7fff, pitch 8.16, pan signed from the centre (an invented row 7, flags on row 9).
    const S1SoundCue pick = S1SfxCue(S1Sfx::Pick, rows);
    Near(pick.gain, 0x3fff / double(0x7fff), 1e-6, "volume from the low 16 bits");
    Near(pick.pitch, 1.5, 1e-6, "pitch as 8.16 fixed point");
    Near(pick.pan, 0.5, 1e-6, "pan from the centre");
    const S1SoundCue cheat = S1SfxCue(S1Sfx::Cheat, rows);
    Check(cheat.gain == 1.0f && cheat.pitch == 1.0f && cheat.pan == -0.5f, "flags in the upper bits are ignored");
    Check(S1SfxCue(S1Sfx::NameLetter, rows).sample == 0, "a silent action has no cue");
    const S1SoundCue none = S1SfxCue(S1Sfx::Page, {});
    Check(none.sample == 1 && none.gain == kS1MenuLevel && none.pitch == 1.0f && none.pan == 0.0f, "no table: the measured values");
    // Malformed input.
    Check(!ParseSoundFxTable("CHEATS\r\nEND_LIST\r\n", rows, &err), "no SOUND_FX list: refused");
    Check(!ParseSoundFxTable("SOUND_FX\r\n\tsmenu1\tx7fff\td0\r\nEND_LIST\r\n", rows, &err), "a short row: refused");
    Check(!ParseSoundFxTable("SOUND_FX\r\n\tsmenu1\tq7fff\td0\td0\td0\tx10000\tx0\r\nEND_LIST\r\n", rows, &err), "a bad word: refused");
}

void Decode()
{
    const uint8_t raw[4] = {128, 0, 255, 192};
    const std::vector<float> f = DecodePcmU8(raw, 4);
    Check(f.size() == 4 && f[0] == 0.0f && f[1] == -1.0f && f[2] == 127.0f / 128.0f && f[3] == 0.5f,
          "unsigned 8-bit: 128 silence, 0 = -1, 255 = 127/128");
}

void Mixer()
{
    // A synthetic 1000 Hz tone of 0.5 s at 11025 Hz as MENU2 (the line sound).
    SfxMixer m(48000);
    m.SetSample(2, Sine(1000.0, 0.5, 0.8));
    Check(m.HasSample(2) && !m.HasSample(3) && m.SampleLength(2) == 5512, "a sample is set", double(m.SampleLength(2)), 5512);
    S1SoundCue c;
    c.sample = 2, c.gain = 1.0f, c.pitch = 1.0f, c.pan = 0.0f;
    m.Play(c);
    std::vector<float> out(48000 * 2, 0.0f);
    m.Mix(out.data(), 48000, 1.0f);
    Check(m.Active() == 0, "the voice ends with its sample");
    size_t last = 0;
    for (size_t i = 0; i < 48000; ++i)
        if (out[2 * i] != 0.0f) last = i;
    Near(double(last), 0.5 * 48000, 10.0, "resampled to 48 kHz: 0.5 s long (the sample's own 11025 Hz)");
    Near(ZeroCrossingHz(out, 0, 1000, 23000, 48000), 1000.0, 5.0, "pitch 1: the tone stays at 1000 Hz");
    Near(Peak(out, 0), 0.8, 0.01, "gain 1: the sample's own level");
    double diff = 0.0;
    for (size_t i = 0; i < 48000; ++i) diff = std::max(diff, double(std::fabs(out[2 * i] - out[2 * i + 1])));
    Check(diff == 0.0, "centred: left = right (measured on the original)", diff, 0.0);
    // Pitch 2: an octave up, half as long. Pan right. Master volume.
    std::fill(out.begin(), out.end(), 0.0f);
    c.pitch = 2.0f, c.pan = 1.0f;
    m.Play(c);
    m.Mix(out.data(), 48000, 0.5f);
    Near(ZeroCrossingHz(out, 1, 1000, 11000, 48000), 2000.0, 10.0, "pitch 2: an octave up");
    Near(Peak(out, 0), 0.0, 0.0, "pan right: nothing on the left");
    Near(Peak(out, 1), 0.4, 0.01, "master 0.5 halves the level");
    // Voices: at most kMaxVoices, a new one takes the oldest's place; StopAll.
    c.pitch = 1.0f, c.pan = 0.0f;
    for (int k = 0; k < SfxMixer::kMaxVoices + 3; ++k) m.Play(c);
    Check(m.Active() == size_t(SfxMixer::kMaxVoices), "at most kMaxVoices sounds at once", double(m.Active()), SfxMixer::kMaxVoices);
    m.StopAll();
    Check(m.Active() == 0, "StopAll");
    c.sample = 5; // no such sample
    m.Play(c);
    Check(m.Active() == 0, "a missing sample does not play");
    // Mixing adds: two voices, twice the level.
    std::fill(out.begin(), out.end(), 0.0f);
    c.sample = 2;
    m.Play(c);
    m.Play(c);
    m.Mix(out.data(), 4800, 1.0f);
    Near(Peak(out, 0), 1.6, 0.02, "two sounds add up");
}

void EngineLoop()
{
    SfxMixer m;
    m.SetEngine(1.0f, true);
    Check(m.Active() == 0, "missing engine sample is silent");
    m.SetSample(SfxMixer::kEngineSample, Sine(200.0, 0.04, 0.8));
    std::vector<float> out(48000 * 2);
    auto measure = [&](float rpm, bool run) {
        std::fill(out.begin(), out.end(), 0.0f);
        for (size_t i = 0; i < 48000; i += 480)
        {
            m.SetEngine(rpm, run);
            m.Mix(out.data() + 2 * i, 480, 0.5f);
        }
        return ZeroCrossingHz(out, 0, 1000, 47000, 48000);
    };
    Near(measure(0.0f, true), 100.0, 2.0, "idle loops at half the source pitch");
    Near(Peak(out, 1), 0.14, 0.002, "the loop shares the effects master");
    Near(measure(0.5f, true), 292.3, 2.0, "partial pedal with continuous phase");
    Near(measure(1.0f, true), 484.6, 2.0, "full revs before green");
    Near(measure(0.0f, true), 100.0, 2.0, "release returns to idle");
    m.SetSample(1, {0.5f});
    for (int i = 0; i <= SfxMixer::kMaxVoices; ++i) m.Play({1, 1.0f});
    Near(measure(1.0f, true), 484.6, 2.0, "short cues cannot evict the loop");
    Check(m.Active() == 1, "the engine survives the cues");
    measure(1.0f, false);
    Check(Peak(out, 0) == 0.0 && Peak(out, 1) == 0.0 && !m.Active(), "engine is silent while paused");
    m.SetEngine(1.0f, true);
    m.StopAll();
    Check(!m.Active(), "StopAll also stops the engine");
}

void Limiter()
{
    const size_t L = PeakLimiter::kLookAhead;
    // A signal inside full scale comes out unchanged, delayed by the look-ahead.
    {
        PeakLimiter lim;
        std::vector<float> in(48000 * 2);
        for (size_t i = 0; i < 48000; ++i)
        {
            in[2 * i] = float(0.999 * std::sin(6.283185307 * 220.0 * i / 48000.0));
            in[2 * i + 1] = float(-1.0 * std::sin(6.283185307 * 330.0 * i / 48000.0));
        }
        std::vector<float> out = in;
        lim.Process(out.data(), 24000);
        lim.Process(out.data() + 48000, 24000);
        double worst = 0.0;
        for (size_t i = L; i < 48000; ++i)
            worst = std::max({worst, double(std::fabs(out[2 * i] - in[2 * (i - L)])), double(std::fabs(out[2 * i + 1] - in[2 * (i - L) + 1]))});
        Check(worst == 0.0 && lim.MinGain() == 1.0f, "within full scale: unchanged, only delayed by the look-ahead", worst, 0.0);
    }
    // The music near full scale and an effect at full scale on top: no sample beyond full scale, no flat tops, the
    // music still there under the effect, the gain back to 1 after it.
    {
        PeakLimiter lim;
        const size_t n = 48000;
        std::vector<float> music(n * 2), sum(n * 2);
        for (size_t i = 0; i < n; ++i)
        {
            const float m = float(0.9 * std::sin(6.283185307 * 220.0 * i / 48000.0));
            const float e = i >= 12000 && i < 24000 ? float(0.9 * std::sin(6.283185307 * 1250.0 * i / 48000.0)) : 0.0f;
            music[2 * i] = music[2 * i + 1] = m;
            sum[2 * i] = sum[2 * i + 1] = m + e;
        }
        std::vector<float> out = sum;
        for (size_t at = 0; at < n; at += 480) lim.Process(out.data() + 2 * at, std::min<size_t>(480, n - at));
        size_t flat = 0;
        int run = 0;
        for (size_t i = 0; i < n; ++i)
        {
            run = std::fabs(out[2 * i]) >= 0.9999f ? run + 1 : 0;
            if (run == 3) ++flat;
        }
        Check(Peak(out, 0) <= 0.98 + 1e-6, "the limited sum peaks at the target, below full scale", Peak(out, 0), 0.98);
        Check(flat == 0, "no flat tops (no clipping)", double(flat), 0.0);
        Check(lim.MinGain() < 0.7f && lim.MinGain() > 0.45f, "the limiter engaged while both played", lim.MinGain(), 0.55);
        double ab = 0.0, bb = 0.0;
        for (size_t i = 12000 + L; i < 24000 + L; ++i)
        {
            ab += double(out[2 * i]) * music[2 * (i - L)];
            bb += double(music[2 * (i - L)]) * music[2 * (i - L)];
        }
        Check(ab / bb > 0.5, "the music goes on under the effect", ab / bb, 0.5);
        double after = 0.0;
        for (size_t i = 24000 + L + PeakLimiter::kRelease + 200; i < n; ++i)
            after = std::max(after, double(std::fabs(out[2 * i] - music[2 * (i - L)])));
        Check(after < 1e-6, "the gain is back to 1 after the effect (release)", after, 0.0);
    }
}
} // namespace

int main()
{
    Mapping();
    Table();
    Decode();
    Mixer();
    EngineLoop();
    Limiter();
    std::printf("S1 menu sounds: %d checks, %d failed\n", g_checks, g_failed);
    return g_failed == 0 ? 0 : 1;
}
