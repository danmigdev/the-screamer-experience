#include "S1SoundPlay.h"

#include "Common.h"
#include "FrontEndPack.h"

#include <algorithm>
#include <cmath>
#include <cstdio>

bool LoadS1MenuSounds(const FrontEndPack& pack, MusicPlayer& player, std::vector<S1SoundRow>& table, std::string* error)
{
    const FrontEndMember* dtr = pack.Table("MENU.DTR");
    std::vector<uint8_t> data;
    if (!dtr || !FrontEndPack::ReadMember(*dtr, data, 1u << 20))
    {
        if (error) *error = "the pack has no MENU.DTR";
        return false;
    }
    if (!ParseSoundFxTable(std::string(data.begin(), data.end()), table, error)) return false;
    for (int n = 1; n <= SfxMixer::kSamples; ++n)
    {
        char name[16];
        std::snprintf(name, sizeof(name), "MENU%d.RAW", n);
        const FrontEndMember* m = pack.Sound(name);
        if (!m || !FrontEndPack::ReadMember(*m, data, 8u << 20) || data.empty())
        {
            if (error) *error = std::string("the pack has no ") + name;
            return false;
        }
        player.SetEffectSample(n, DecodePcmU8(data.data(), data.size()));
    }
    return true;
}

bool LoadS1EngineSound(const FrontEndPack& pack, MusicPlayer& player, std::string* error)
{
    const FrontEndMember* m = pack.Sound("AUTOMOTO.RAW");
    std::vector<uint8_t> data;
    if (!m || !FrontEndPack::ReadMember(*m, data, 8u << 20) || data.empty())
    {
        if (error) *error = "missing or unreadable AUTOMOTO.RAW";
        return false;
    }
    player.SetEffectSample(SfxMixer::kEngineSample, DecodePcmU8(data.data(), data.size()));
    return true;
}

bool LoadS1PropSounds(const FrontEndPack& pack, MusicPlayer& player, std::string* error)
{
    const char* names[] = {"HIT_0.RAW", "DOOR.RAW"};
    std::vector<uint8_t> data[2];
    for (int i = 0; i < 2; ++i)
    {
        const FrontEndMember* m = pack.Sound(names[i]);
        if (!m || !FrontEndPack::ReadMember(*m, data[i], 8u << 20) || data[i].empty())
        {
            if (error) *error = std::string("the pack has no ") + names[i];
            return false;
        }
    }
    for (int i = 0; i < 2; ++i)
        player.SetEffectSample(i + 1, DecodePcmU8(data[i].data(), data[i].size()));
    return true;
}

S1SoundCue S1PropCue(bool gate)
{
    // A gate award and a post impact can sound together. Both use the native rate and centre pan.
    return {gate ? 2 : 1, 1.0f};
}

namespace
{
// A synthetic stand-in for the menu song when there is no CD image: chords of sines near full scale (peak 0.97).
bool WriteStandInSong(const std::wstring& path, double seconds)
{
    const size_t n = size_t(seconds * kMusicRate);
    std::vector<float> lr(n * 2);
    const double f[3] = {220.0, 277.18, 329.63};
    for (size_t i = 0; i < n; ++i)
    {
        const double t = double(i) / kMusicRate;
        double l = 0.0, r = 0.0;
        for (int k = 0; k < 3; ++k)
        {
            l += std::sin(6.283185307 * f[k] * t + k);
            r += std::sin(6.283185307 * f[k] * 1.003 * t + 2 * k);
        }
        lr[2 * i] = float(0.97 * l / 3.0);
        lr[2 * i + 1] = float(0.97 * r / 3.0);
    }
    return WriteWavStereo16(path, lr, kMusicRate);
}

double Rms(const std::vector<float>& x, size_t a, size_t b) // frames a..b, both channels
{
    double e = 0.0;
    for (size_t i = 2 * a; i < 2 * b && i < x.size(); ++i) e += double(x[i]) * x[i];
    return std::sqrt(e / std::max<double>(1.0, double(2 * (b - a))));
}

double Db(double rms) { return 20.0 * std::log10(std::max(rms, 1e-9)); }

size_t FlatTops(const std::vector<float>& x, size_t a, size_t b)
{
    size_t runs = 0;
    for (int c = 0; c < 2; ++c)
    {
        int run = 0;
        for (size_t i = a; i < b && 2 * i + c < x.size(); ++i)
        {
            run = std::fabs(x[2 * i + c]) >= 0.9999f ? run + 1 : 0;
            if (run == 3) ++runs;
        }
    }
    return runs;
}
} // namespace

int RunS1SoundTest(const MusicOptions& given, const std::wstring& manifest)
{
    FrontEndPack pack;
    std::string err;
    if (manifest.empty() || !pack.Load(manifest, &err))
    {
        LogError("S1 sound test: no front-end pack (%s)", manifest.empty() ? "none found" : err.c_str());
        return 1;
    }
    MusicOptions o = given;
    o.effects = true;
    o.volume = 1.0f; // the loudest case: the music and the effects at full scale
    o.slot = "menu";
    o.source = MusicOptions::Source::Original;
    o.testWav.clear();
    o.soundTestWav.clear();
    std::wstring standIn;
    {
        MusicPlayer probe;
        probe.StartOffline(o, std::wstring(), false);
        if (!probe.HasMusic())
        {
            wchar_t tmp[MAX_PATH];
            GetTempPathW(MAX_PATH, tmp);
            standIn = std::wstring(tmp) + L"tse_s1_sound_test";
            CreateDirectoryW(standIn.c_str(), nullptr);
            if (!WriteStandInSong(standIn + L"\\menu_stand_in.wav", 30.0))
            {
                LogError("S1 sound test: cannot write the stand-in song");
                return 1;
            }
            o.source = MusicOptions::Source::New;
            o.dir = standIn;
            LogInfo("S1 sound test: no CD image: a synthetic full-scale stand-in song");
        }
        probe.Shutdown();
    }
    MusicPlayer mix, ref, fx; // the menu song with the cues, the same song alone, the cues alone
    MusicOptions alone = o;
    alone.source = MusicOptions::Source::Off;
    std::vector<S1SoundRow> table, table2;
    if (!mix.StartOffline(o, std::wstring(), false) || !ref.StartOffline(o, std::wstring(), false) || !mix.HasMusic() ||
        !fx.StartOffline(alone, std::wstring(), false) || !LoadS1MenuSounds(pack, mix, table, &err) ||
        !LoadS1MenuSounds(pack, fx, table2, &err))
    {
        LogError("S1 sound test: %s", err.empty() ? "no music to play the sounds over" : err.c_str());
        return 1;
    }
    // The actions in turn, 0.6 s apart from the previous sound's end.
    struct Cue
    {
        S1Sfx sfx;
        size_t at = 0, length = 0;
        S1SoundCue cue;
    };
    std::vector<Cue> cues;
    size_t t = size_t(0.6 * kMusicRate);
    for (int k = 1; k < int(S1Sfx::Count); ++k)
    {
        Cue c;
        c.sfx = S1Sfx(k);
        c.cue = S1SfxCue(c.sfx, table);
        c.at = t;
        c.length = c.cue.sample ? size_t(double(mix.SfxSampleLength(c.cue.sample)) * kMusicRate /
                                         (SfxMixer::kSourceRate * std::max(c.cue.pitch, 0.01f)))
                                : size_t(0.5 * kMusicRate);
        cues.push_back(c);
        t += c.length + size_t(0.6 * kMusicRate);
    }
    const size_t total = t + size_t(0.5 * kMusicRate);
    const size_t block = 480; // the live player's 10 ms blocks
    std::vector<float> a(total * 2), b(total * 2), e(total * 2);
    size_t next = 0;
    for (size_t at = 0; at < total; at += block)
    {
        while (next < cues.size() && cues[next].at <= at)
        {
            cues[next].at = at; // a cue starts with the block it was played before
            mix.PlayEffect(cues[next].cue);
            fx.PlayEffect(cues[next].cue);
            ++next;
        }
        const size_t n = std::min(block, total - at);
        mix.RenderOffline(a.data() + 2 * at, n);
        ref.RenderOffline(b.data() + 2 * at, n);
        fx.RenderOffline(e.data() + 2 * at, n);
    }
    const float minGain = mix.MinLimiterGain();
    mix.Shutdown();
    ref.Shutdown();
    fx.Shutdown();
    if (!standIn.empty())
    {
        DeleteFileW((standIn + L"\\menu_stand_in.wav").c_str());
        RemoveDirectoryW(standIn.c_str());
    }

    int failed = 0, checks = 0;
    auto check = [&](bool ok, const char* what, S1Sfx s) {
        ++checks;
        if (!ok)
        {
            ++failed;
            LogError("S1 sound test FAILED: %s (%s)", what, S1SfxName(s));
        }
    };
    float peak = 0.0f;
    for (float x : a) peak = std::max(peak, std::fabs(x));
    const size_t clipped = FlatTops(a, 0, total) > FlatTops(b, 0, total) ? FlatTops(a, 0, total) - FlatTops(b, 0, total) : 0;
    const size_t delay = PeakLimiter::kLookAhead;
    for (const Cue& c : cues)
    {
        const size_t a0 = c.at + delay, a1 = std::min(total, a0 + c.length);
        std::vector<float> diff((a1 - a0) * 2);
        for (size_t i = 0; i < diff.size(); ++i) diff[i] = a[2 * a0 + i] - b[2 * a0 + i];
        const double eff = Rms(diff, 0, a1 - a0), music = Rms(b, a0, a1);
        // The music under the effect: the mix projected on the song alone (1 = the song at its full level).
        double ab = 0.0, bb = 0.0;
        for (size_t i = 2 * a0; i < 2 * a1; ++i)
        {
            ab += double(a[i]) * b[i];
            bb += double(b[i]) * b[i];
        }
        const double under = bb > 0.0 ? ab / bb : 0.0;
        // The left channel's share of the effect's energy (rendered alone: the limiter's work on the music does not
        // enter) against its table row's pan (the user's menu rows are centred, as measured on the original: 0.5).
        double el = 0.0, er = 0.0;
        for (size_t i = 2 * a0; i + 1 < 2 * a1; i += 2)
        {
            el += double(e[i]) * e[i];
            er += double(e[i + 1]) * e[i + 1];
        }
        const double share = el + er > 0.0 ? el / (el + er) : 0.0;
        const double pl = c.cue.pan > 0.0f ? 1.0 - c.cue.pan : 1.0, pr = c.cue.pan < 0.0f ? 1.0 + c.cue.pan : 1.0;
        const double expected = pl * pl + pr * pr > 0.0 ? pl * pl / (pl * pl + pr * pr) : 0.5;
        LogInfo("S1 sound test: %-13s MENU%d at %6.3f s: effect %6.1f dBFS over the music's %6.1f dBFS, music kept x%.3f, "
                "left share %.3f (pan %.3f: %.3f)",
                S1SfxName(c.sfx), c.cue.sample, double(c.at) / kMusicRate, Db(eff), Db(music), under, share, c.cue.pan,
                expected);
        if (c.cue.sample)
        {
            check(Db(eff) > -40.0, "the effect is audible", c.sfx);
            check(under > 0.8, "the music goes on under the effect", c.sfx);
            check(std::fabs(share - expected) < 0.02, "the effect sits at its row's pan", c.sfx);
        }
        else check(eff < 1e-6, "a silent action adds nothing", c.sfx);
    }
    check(clipped == 0, "no clipping (flat tops beyond the music's own)", S1Sfx::None);
    check(peak <= 1.0f, "the mix stays within full scale", S1Sfx::None);
    LogInfo("S1 sound test: %zu cues over %.1f s, peak %.4f, flat tops added %zu, limiter lowest gain %.3f", cues.size(),
            double(total) / kMusicRate, peak, clipped, minGain);
    if (!WriteWavStereo16(given.soundTestWav, a, kMusicRate))
    {
        LogError("S1 sound test: cannot write %s", WideToUtf8(given.soundTestWav).c_str());
        return 1;
    }
    LogInfo("S1 sound test %s: %d checks, %d failed", WideToUtf8(given.soundTestWav).c_str(), checks, failed);
    return failed ? 1 : 0;
}
