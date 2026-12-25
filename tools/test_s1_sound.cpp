// Headless test of the original S1 menu sounds (src/S1Sound.*, S1-072 increment 3b): the action -> sample mapping and
// its level, pitch and pan against the measurements of the original under DOSBox (plan
// docs/plans/20261203_215011_s1_front_inc3b_sounds_options.md), the SOUND_FX table reader, the 8-bit decoding, the
// effects mixer (resampling, pitch, pan, master, voices) and the peak limiter that keeps the music and the effects
// from clipping. Synthetic samples and a synthetic table only. Built and run by tools/test_s1_sound.bat.

#include "S1Sound.h"
#include "S1RaceEnd.h"
#include "Music.h"
#include <fstream>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <limits>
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

void MusicRetention()
{
    // Invented stereo impulses. Render an isolated cue and the sum through
    // separate limiters, with the input and its delayed output in different blocks.
    const auto measure = [](float musicLevel, float cueLevel) {
        constexpr size_t delay = PeakLimiter::kLookAhead;
        const float ref[] = {0.5f, -0.25f};
        std::vector<float> mix(2 * (delay + 1)), fx(mix.size());
        std::vector<float> gm(delay + 1), ge(delay + 1);
        for (size_t i = 0; i < 2; ++i)
        {
            fx[i] = cueLevel * ref[i];
            mix[i] = musicLevel * ref[i] + fx[i];
        }
        PeakLimiter live, sum, cue;
        auto plain = mix;
        live.Process(plain.data(), delay + 1);
        sum.Process(mix.data(), 1, gm.data());
        sum.Process(mix.data() + 2, delay, gm.data() + 1);
        cue.Process(fx.data(), delay + 1, ge.data());
        Check(plain == mix, "observing the gain leaves every output sample unchanged");
        return S1MusicRetention(&mix[2 * delay], ref, &fx[2 * delay], &gm[delay], &ge[delay], 1);
    };
    Near(measure(1.0f, -0.5f), 1.0, 1e-6, "an opposing cue does not count as lost music");
    Near(measure(1.0f, -2.5f), 1.0, 1e-6, "compensate for limiting in the isolated cue");
    Near(measure(0.5f, 1.0f), 0.5, 1e-6, "an aligned cue cannot hide a real drop in the source");
    const double limited = measure(1.0f, 2.0f);
    Near(limited, 0.98 / 1.5, 1e-6, "retention follows the gain of the outgoing frame");
    Check(limited < 0.8, "a loud aligned cue cannot mask excessive limiting");

    // Independent left and right impulses with unequal energy, exactly at the exclusive limit.
    const float ref[] = {0.5f, 0, 0, 0.25f}, mix[] = {0.375f, 0, 0, 0.25f};
    const float silent[4] = {}, unity[] = {1, 1};
    const double boundary = S1MusicRetention(mix, ref, silent, unity, unity, 2);
    Check(boundary == 0.8, "weight stereo frames by music energy", boundary, 0.8);
    for (float x : {0.0f, 1e-10f, std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::infinity()})
    {
        const float invalid[] = {x, x};
        Check(S1MusicRetention(ref, invalid, silent, unity, unity, 1) == 0.0, "reject unusable music reference");
        Check(S1MusicRetention(ref, ref, silent, invalid, unity, 1) == 0.0, "reject unusable mix gain");
        Check(S1MusicRetention(ref, ref, silent, unity, invalid, 1) == 0.0, "reject unusable cue gain");
    }
}

void RaceVoices(const std::wstring& directory)
{
    using namespace s1audio;
    std::vector<uint8_t> paths(64);
    paths[0] = 1;
    paths[13] = 2;
    paths[17] = 3;
    paths[21] = 4;
    std::vector<Animation> sources;
    const std::string list = "ANIMATIONS\nsbell f0 d0 d1\nsbird f4 d0 d0\nEND_LIST\n";
    Check(ReadAnimations(list, paths, 2, sources) && sources.size() == 2 &&
          sources[0].moving == SIZE_MAX && sources[0].sample == 1 && sources[0].fixed.x == 2 &&
          sources[0].fixed.y == 4 && sources[0].fixed.z == 3 && sources[1].moving == 0,
          "fixed sound sources do not consume moving object indices");
    Check(!ReadAnimations(list, paths, 1, sources) && sources.empty(), "reject a missing scenery sample");
    paths.pop_back();
    Check(!ReadAnimations(list, paths, 2, sources) && sources.empty(), "reject a short scenery path");

    // A different invented tone per row. Check the actual PCM written by the capture path.
    constexpr size_t ambient = JetTunnel + 1;
    std::vector<Sample> samples(ambient + 1);
    auto hz = [](size_t r) { return 200.0 + 100.0 * double(r); };
    for (size_t r = 0; r < samples.size(); ++r)
    {
        samples[r].row.volume = 0x7fff;
        samples[r].pcm = Sine(hz(r), .4, .5);
    }
    s1audio::Mixer mix;
    Frame f;
    f.right = {1, 0, 0};
    f.cars.resize(2);
    f.driver = 0;
    f.rpm = .5f / 1.923f;
    std::vector<ContactEvent> hits;
    constexpr size_t frames = kMusicRate / 5;
    auto capture = [&](const wchar_t* name, size_t row, double ratio = 1.0, int channel = 0) {
        auto bank = samples;
        for (size_t j = 0; j < bank.size(); ++j)
            if (j != row && !(row == JetTunnel && j == Jet)) bank[j].pcm.clear();
        mix.Load(std::move(bank));
        mix.Update(f, hits);
        std::vector<float> lr(2 * frames);
        mix.Mix(lr.data(), frames, 1);
        if (!directory.empty())
        {
            const auto path = directory + L"/" + name + L".wav";
            Check(WriteWavStereo16(path, lr), "write synthetic event WAV");
            std::ifstream in(path, std::ios::binary);
            in.seekg(44);
            std::vector<int16_t> pcm(lr.size());
            in.read(reinterpret_cast<char*>(pcm.data()), std::streamsize(2 * pcm.size()));
            Check(bool(in), "complete stereo capture");
            for (size_t j = 0; j < lr.size(); ++j) lr[j] = pcm[j] / 32767.f;
        }
        Check(Peak(lr, channel) > .01, "race cue reached the output");
        Near(ZeroCrossingHz(lr, channel, 0, frames, kMusicRate), hz(row) * ratio, 3.0, "source rate and pitch");
        return lr;
    };
    f.cars[0].active = true;
    capture(L"motor", Motor);
    f.cars[0].tunnel = true;
    capture(L"tunnel", Tunnel);
    f.cars[0].jet = true;
    capture(L"jet-tunnel", JetTunnel);
    f.cars[0].tunnel = false;
    capture(L"jet", Jet);
    f.cars[0].slip = 8;
    capture(L"skid", Skid);
    f.cars[0].slip = 0;
    mix.Update(f, {});
    std::vector<float> quiet(frames * 2);
    mix.Mix(quiet.data(), frames, 1);
    Check(Peak(quiet, 0) == 0, "slip ending stops the skid");
    ContactEvent hit;
    hit.type = 1;
    hit.relSpeed = 8;
    hits = {hit, hit};
    Near(Peak(capture(L"wall", Wall), 0), .5, .001, "one wall impact across substeps");
    hit.type = 0;
    hit.carB = 1;
    const ContactEvent wall = hits.front();
    CollectImpacts({wall}, {hit, wall}, hits);
    Check(hits.size() == 2 && hits[0].type == 1 && hits[1].type == 0, "include classic car hits without repeating walls");
    std::swap(hit.carA, hit.carB);
    hits.push_back(hit);
    Near(Peak(capture(L"crash", Crash), 0), .5, .001, "one crash per pair");
    hits.clear();
    f.props = f.gates = 1;
    const double prop = Peak(capture(L"prop", Prop), 0);
    const double gate = Peak(capture(L"gate", Gate), 0);
    f.props = f.gates = 2;
    Near(Peak(capture(L"two-props", Prop), 0), 2 * prop, .0001, "two props can move in the same frame");
    Near(Peak(capture(L"two-gates", Gate), 0), 2 * gate, .0001, "two awards in one frame");
    f.props = f.gates = 0;
    f.driver = SIZE_MAX;
    f.cars[0].jet = false;
    f.cars[0].position = {10, 0, 0};
    f.cars[0].velocity = {-40, 0, 0};
    const double pitch = S1EnginePitch(.5f);
    const auto nearCar = capture(L"approach", Rival, pitch * 343 / 303, 1);
    Check(Peak(nearCar, 0) == 0, "a source on the right");
    f.cars[0].position.x = -30;
    const auto away = capture(L"depart", Rival, pitch * 343 / 383);
    Check(Peak(away, 1) == 0 && Peak(away, 0) < Peak(nearCar, 1), "a more distant car on the left");
    f.scenery.resize(1);
    f.scenery[0].sample = ambient;
    f.scenery[0].position.z = 5;
    f.listener.velocity.z = 12;
    capture(L"scenery", ambient, 355.0 / 343);
    mix.Reset();
    mix.Mix(quiet.data(), frames, 1);
    Check(Peak(quiet, 0) == 0, "restart clears every voice");
    mix.Update(f, {});
    mix.Mix(quiet.data(), frames, 0);
    Check(Peak(quiet, 0) == 0, "silent at zero gain");
}
void SpeechLights()
{
    using namespace s1audio;
    constexpr Call calls[] = {Call::Three, Call::Two, Call::One, Call::Go};
    for (bool replay : {false, true})
        for (int hz : {30, 60, 90, 120, 144, 240})
        {
            Commentary queue;
            SpeechFrame f;
            f.enabled = true;
            f.replay = replay;
            f.clock = -s1race::kCountdown;
            f.speed = 20;
            int last = -1, seen = 0;
            bool matched = true;
            // Accumulate real frame steps. The double can be just below a whole second.
            for (; f.clock < s1race::kLightStep + 0.1; f.clock += 1.0 / hz)
            {
                const int light = S1StartLight(replay ? f.clock : double(float(f.clock)));
                const Call expected = light >= 0 && light != last ? calls[light] : Call::None;
                queue.Observe(f);
                if (queue.Next() != expected || queue.Pending()) matched = false;
                if (expected != Call::None) ++seen;
                last = light;
            }
            Check(matched && seen == 4, "one voice trigger on each displayed light, none when it vanishes");
        }
}

void SpeechEvents()
{
    using namespace s1audio;
    Commentary queue;
    SpeechFrame f;
    f.clock = -6;
    queue.Observe(f);
    Check(!queue.Pending(), "speech off suppresses the grid");
    f.enabled = true;
    f.laps = 3;
    f.target = 90;
    f.cars = 4;
    f.position = 2;
    auto expect = [&](Call call, const char* what) {
        queue.Observe(f);
        Check(queue.Next() == call, what);
    };
    for (const auto call : {Call::Three, Call::Two, Call::One, Call::Go})
    {
        expect(call, "countdown order");
        expect(Call::None, "no repeat on adjacent frames");
        f.clock += 2;
    }
    f.started = true;
    f.speed = 26;
    ++f.refills;
    expect(Call::None, "the first line does not announce a checkpoint");
    ++f.refills;
    expect(Call::Checkpoint, "checkpoint");
    f.bend = 3;
    expect(Call::Bend, "bend");
    expect(Call::None, "only on entering the marked zone");
    f.lap = 2;
    ++f.refills;
    f.target = 55;
    expect(Call::Lap, "lap first");
    Check(queue.Next() == Call::Record && !queue.Pending(), "lap record second, no duplicate checkpoint");
    f.lap = 3;
    expect(Call::LastLap, "last lap");
    f.position = 1;
    expect(Call::Lead, "taking the lead");
    f.position = 2;
    expect(Call::LostLead, "losing the lead");
    f.lapped = 1;
    expect(Call::Lapped, "lapping a rival");
    f.hitCar = true;
    expect(Call::HitCar, "car contact");
    expect(Call::None, "suppress duplicate impacts");
    f.hitCar = false;
    f.crash = true;
    f.clock = 7;
    expect(Call::Crash, "wall contact");
    f.crash = false;
    f.skidding = true;
    for (int i = 0; i < 5; ++i) { f.clock += .25; queue.Observe(f); }
    Check(queue.Next() == Call::Skid, "sustained skid");
    f.skidding = false;
    for (int i = 0; i < 7; ++i) { f.clock += .25; f.progress -= .01f; queue.Observe(f); }
    Check(queue.Next() == Call::WrongWay, "sustained reverse progress");
    f.position = f.cars;
    expect(Call::LastPlace, "last place");
    f.clock += 45;
    expect(Call::None, "one last-place warning per spell");
    f.remaining = 6;
    f.cones = true;
    expect(Call::Cones, "cone challenge");
    f.remaining = 4;
    expect(Call::Hurry, "low clock");
    f.speed = 0;
    for (int i = 0; i < 32; ++i) { f.clock += .25; queue.Observe(f); }
    Check(queue.Next() == Call::Stopped, "idle after eight seconds");
    f.timeOver = true;
    expect(Call::TimeOver, "time expired");
    expect(Call::None, "one result only");
    queue.Stop();
    SpeechFrame replay;
    replay.enabled = replay.replay = true;
    replay.clock = -6;
    queue.Observe(replay);
    Check(queue.Next() == Call::Three, "instant replay restarts the announcer");
    for (double t : {-4., -2., 0.})
    {
        replay.clock = t;
        queue.Observe(replay);
        queue.Next();
    }
    replay.clock = 2;
    queue.Observe(replay);
    Check(queue.Next() == Call::Checkpoint && queue.Next() == Call::Bend, "instant replay remembers race calls");
    queue = {};
    f.timeOver = false;
    f.cones = false;
    f.speed = 18;
    f.lap = f.laps;
    f.position = 1;
    f.clock = 16;
    expect(Call::None, "being first alone does not prompt a warning");
    f.closeRival = true;
    expect(Call::Pressure, "a close pursuing car");
    f.finished = true;
    f.target -= 1;
    expect(Call::Record, "final record plays before the result");
    Check(queue.Next() == Call::Win, "victory still follows a record");
    f.closeRival = false;
    f.finished = true;
    for (int place : {1, 2, 1})
    {
        queue = {};
        f.position = place;
        expect(f.perfect ? Call::Perfect : place == 1 ? Call::Win : Call::Lose, "win, loss or perfect run");
        if (place == 2) f.perfect = true;
    }
}

void SpeechAudio()
{
    using namespace s1audio;
    constexpr int rate = SfxMixer::kSourceRate;
    s1audio::Mixer mixer(rate);
    std::vector<Sample> bank(8);
    auto clip = [&](size_t i, Call call, float amp) {
        bank[i].line = call;
        bank[i].row.volume = 0x7fff;
        bank[i].pcm.assign(100, amp);
    };
    clip(0, Call::Bend, .1f);
    clip(1, Call::Bend, .2f);
    clip(2, Call::Bend, .3f);
    clip(3, Call::Lap, .4f);
    clip(4, Call::Record, .5f);
    clip(5, Call::Lose, .6f);
    clip(6, Call::Checkpoint, .7f);
    bank[7].line = Call::Checkpoint; // missing second take
    mixer.Load(std::move(bank));
    Frame f;
    f.speech.enabled = f.speech.started = true;
    f.speech.clock = 3;
    f.speech.target = 77;
    f.speech.laps = 4;
    mixer.Update(f, {});
    auto block = [&](size_t frames) {
        std::vector<float> lr(2 * frames);
        mixer.Mix(lr.data(), frames, 1);
        return lr;
    };
    for (int n = 0; n < 4; ++n)
    {
        f.speech.bend = n;
        mixer.Update(f, {});
        auto lr = block(rate);
        Near(lr[0], .095 * (n % 3 + 1), 1e-5, "takes cycle without repeating");
        Check(lr[0] == lr[1] && lr[200] == 0, "mono centred and complete");
    }
    ++f.speech.lap;
    f.speech.target = 70;
    mixer.Update(f, {});
    Near(block(100)[0], .38, 1e-5, "lap sample");
    Check(Peak(block(rate * 3 / 10), 0) == 0, "record pause is 300 ms");
    Near(block(100)[0], .475, 1e-5, "record follows the lap");
    ++f.speech.refills;
    mixer.Update(f, {});
    Check(Peak(block(rate * 8 / 10), 0) == 0, "normal pause is 800 ms");
    Near(block(40)[0], .665, 1e-5, "missing alternate skipped");
    f.speech.position = 2;
    f.speech.finished = f.resultOnly = true;
    mixer.Update(f, {});
    S1RaceEnd end;
    end.Begin(true, 2, 70);
    end.Advance(s1race::kEndHold);
    Check(!end.AskDue(mixer.SpeechPending()), "finish waits for the commentator");
    block(60 + rate * 8 / 10);
    Near(block(100)[0], .57, 1e-5, "result after current phrase ends");
    Check(end.AskDue(mixer.SpeechPending()), "finish released once the queue drains");
    mixer.Reset();
    mixer.Update(f, {});
    block(20);
    f.speech.enabled = false;
    mixer.Update(f, {});
    Check(!mixer.SpeechPending() && Peak(block(100), 0) == 0, "speech off cuts and flushes");
    mixer.Reset();
    f.speech = {};
    f.speech.enabled = true;
    f.speech.clock = -6;
    mixer.Update(f, {});
    Check(Peak(block(100), 0) == 0 && !mixer.SpeechPending(), "missing clips do not delay the race");
}

void TracksideDriver()
{
    using namespace s1audio;
    s1audio::Mixer mixer;
    std::vector<Sample> bank(Motor + 1);
    bank[Motor].row.volume = 0x7fff;
    bank[Motor].pcm = Sine(200, 1, .6);
    mixer.Load(std::move(bank));
    Frame f;
    f.driver = 0;
    f.enhanced = f.trackside = true;
    f.rpm = .5f;
    f.right = {1, 0, 0};
    f.cars.resize(1);
    f.cars[0].active = true;
    f.cars[0].load = .8f;
    constexpr size_t frames = kMusicRate / 5;
    auto pass = [&](float x, float z, float speed) {
        mixer.Reset();
        f.cars[0].position = {x, 0, z};
        f.cars[0].velocity.z = speed;
        mixer.Update(f, {});
        std::vector<float> lr(2 * frames);
        mixer.Mix(lr.data(), frames, 1);
        return lr;
    };
    const auto approaching = pass(0, 10, -30);
    const auto leaving = pass(0, 10, 30);
    auto hz = [&](const auto& lr) { return ZeroCrossingHz(lr, 0, 0, frames, kMusicRate); };
    Check(hz(approaching) > hz(leaving), "live driver's Doppler shift heard from trackside");
    Check(Peak(pass(0, 90, -30), 0) < .1 * Peak(approaching, 0), "driver fades with distance");
    const auto left = pass(-10, 0, 0);
    Check(Peak(left, 0) > .01 && Peak(left, 1) == 0, "driver panned to the left of the camera");
    f.rpm = .8f;
    Check(hz(pass(0, 10, -30)) > hz(approaching), "trackside still uses the driver's tachometer");
    f.trackside = false;
    Check(pass(0, 10, -30) == pass(0, 90, 30), "driver stays centred with the chase camera");
    f.enhanced = false;
    auto original = pass(0, 10, -30);
    f.trackside = true;
    Check(pass(0, 90, 30) == original, "original driver mix is unchanged at trackside");
}

void EnhancedCars()
{
    using namespace s1audio;
    s1audio::Mixer mixer;
    std::vector<Sample> bank(JetTunnel + 1);
    for (size_t i = 0; i < bank.size(); ++i)
    {
        bank[i].row.volume = 0x7fff;
        bank[i].pcm = Sine(120 + i * 19., .137, .65);
    }
    mixer.Load(std::move(bank));
    Frame f;
    f.enhanced = true;
    f.cars.resize(1);
    f.cars[0].active = true;
    f.driver = 0;
    f.rpm = .5f;
    f.right = {1, 0, 0};
    auto render = [&](size_t n = 8192) {
        std::vector<float> lr(2 * n);
        mixer.Update(f, {});
        mixer.Mix(lr.data(), n, 1);
        return lr;
    };
    std::vector<std::vector<float>> fleet;
    for (size_t i = 0; i < 7; ++i)
    {
        mixer.Reset();
        f.cars[0].model = i;
        auto audio = render();
        Check(Peak(audio, 0) > .05 && Peak(audio, 0) < 1, "audible, bounded engine");
        Check(std::find(fleet.begin(), fleet.end(), audio) == fleet.end(), "a distinct engine for every model");
        fleet.push_back(std::move(audio));
    }
    mixer.Reset();
    f.cars[0].load = 1;
    auto full = render();
    Check(Peak(full, 0) > Peak(fleet.back(), 0), "load changes tone and level at constant rpm");
    mixer.Reset();
    f.interior = true;
    Check(render() != full, "camera changes intake and exhaust balance");
    mixer.Reset();
    f.interior = false;
    f.cars[0].damage = .9f;
    Check(render() != full, "mechanical wear changes the running engine");
    f.cars[0].disabled = true;
    render(12000);
    Check(Peak(render(), 0) == 0, "failed engine cuts out");
    mixer.Reset();
    f.cars[0].disabled = false;
    f.cars[0].damage = 0;
    auto a = render();
    f.rpm = .95f;
    f.cars[0].load = 0;
    f.cars[0].tunnel = true;
    auto b = render();
    a.insert(a.end(), b.begin(), b.end());
    double jump = 0;
    for (size_t i = 2; i < a.size(); i += 2) jump = std::max(jump, std::fabs(double(a[i] - a[i - 2])));
    Check(jump < .10, "smooth changes of rpm, load and tunnel", jump, .10);
    mixer.Reset();
    f.driver = SIZE_MAX;
    f.cars[0].position.x = 5;
    f.cars[0].velocity.x = -20;
    auto right = render();
    Check(Peak(right, 1) > .05 && Peak(right, 0) < .001, "rival to the right of a trackside listener");
    f.cars.resize(10, f.cars.front());
    f.driver = 0;
    f.cars[0].load = 1;
    auto crowd = render();
    PeakLimiter limiter;
    limiter.Process(crowd.data(), crowd.size() / 2);
    Check(Peak(crowd, 0) <= 1 && Peak(crowd, 1) <= 1, "crowded grid is peak limited");
    mixer.Reset();
    Check(Peak(render(0), 0) == 0, "zero frame render");
    std::vector<float> quiet(1024);
    mixer.Reset();
    mixer.Mix(quiet.data(), 512, 1);
    Check(Peak(quiet, 0) == 0 && Peak(quiet, 1) == 0, "stopped engine mix clears every layer");
}
} // namespace

int wmain(int argc, wchar_t** argv)
{
    Mapping();
    Table();
    Decode();
    Mixer();
    EngineLoop();
    SpeechLights();
    SpeechEvents();
    SpeechAudio();
    TracksideDriver();
    EnhancedCars();
    RaceVoices(argc > 1 ? argv[1] : L"");
    Limiter();
    MusicRetention();
    std::printf("S1 menu and race sounds: %d checks, %d failed\n", g_checks, g_failed);
    return g_failed == 0 ? 0 : 1;
}
