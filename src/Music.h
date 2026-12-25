#pragma once

// Music from the user's original CD image (raw 16-bit 44.1 kHz audio sectors), the HMP songs
// and instrument banks in the S1 pack.
// A mixer resamples to 48 kHz (windowed sinc), crossfades between songs, applies volume, mute and
// pause, and feeds one XAudio2 voice from its own thread. The CD track the original game plays
// for each map comes from its executable (MENU.DTR CD_TRACKS, see docs/plans/*_soundtrack.md).

#include "Common.h"
#include "MusicResampler.h"
#include "S1Stereo.h"
#include "S1Sound.h"
#include "S1RaceSound.h"

#include <atomic>
#include <memory>
#include <mutex>
#include <thread>

class FrontEndPack;

struct MusicOptions
{
    enum class Source { Auto, Original, Off, SoundTest };
    Source source = Source::Auto; // Auto prefers CD, then S1 FM. Scripted runs default to off.
    float volume = 0.8f;          // 0..1
    float crossfade = 3.0f;       // seconds between songs (and when a song loops)
    bool repeatAll = false;       // false: repeat the race's own song like the original game
    std::wstring soundTestInput;  // Private fixture path supplied only by the offline sound check.
    std::string slot;             // --music-slot: title | menu | map1..map6 (default: the track's own)
    std::wstring cue;             // CD image (default game\Screamer\cd\Screamer.cue)
    std::wstring testWav;         // --music-test: mix to this WAV headless and exit
    std::wstring oplTestWav;      // --opl-test: a synthetic tone with no content or audio device
    std::wstring fmTestWav;       // --fm-test: verify and write one complete no-CD song
    const FrontEndPack* front = nullptr; // available during initialisation, owned by the session
    double testSeconds = 20.0;
    double playTestSeconds = 0.0; // --music-play-test: play to the audio device headless and exit
    double fromEnd = 0.0;         // --music-from-end: start the first song this long before its end
    // The session also plays effects (the original S1 menu sounds, src/S1Sound.h; set by main for the S1 sessions):
    // the player runs even without music, with 10 ms blocks (40 ms queued) instead of 50 ms ones.
    bool effects = false;
    std::wstring soundTestWav;    // --s1-sound-test OUT.wav: the S1 menu sounds over the menu song, headless
    bool HeadlessTest() const
    {
        return !testWav.empty() || !oplTestWav.empty() || !fmTestWav.empty() || playTestSeconds > 0.0 || !soundTestWav.empty();
    }
};

// Parses the music option at argv[i] (advancing i past its value); false if it is not one.
bool ParseMusicArg(int argc, wchar_t** argv, int& i, MusicOptions& o);

// Check the cue sheet and the audio extents in its BIN without starting playback.
bool CanReadCdImage(const std::wstring& cue);
// Setup links a local CUE/BIN pair only when every required song is readable.
bool CanUseSetupCd(const std::wstring& cue);

// Usage lines, a string literal so that it joins PrintUsage's list.
#define MUSIC_USAGE \
    "  --music original|off     original CD or local FM without a CD, or none\n" \
    "  --music-volume V         0..1 or 0..100 (default 0.8)\n" \
    "  --music-cue FILE         override the installed or default CD image for this run\n" \
    "  --music-slot SLOT        title|menu|map1..map6: that screen's playlist instead of the track's own\n" \
    "  --music-crossfade S      seconds between songs (default 3)\n" \
    "  --music-repeat one|all   one: loop the track's own song like the original (default); all: playlist\n" \
    "  --music-test OUT.wav     headless: decode and mix 20 s (--music-test-seconds S) to a WAV, no window/GPU\n" \
    "  --opl-test OUT.wav       headless: render a synthetic OPL2 tone at 48 kHz, no game files\n" \
    "  --fm-test OUT.wav        headless: verify one FM loop (--s1-front FILE and --music-slot SLOT, no CD)\n" \
    "  --music-play-test S      headless: play S seconds to the default audio device\n" \
    "  --music-from-end S       start the first song S seconds before its end (to hear it loop)\n" \
    "  --s1-sound-test OUT.wav  headless: the original S1 menu sounds (the content's pack) over the menu song, checked\n" \
    "  Mute with OEM 3 + M in local S1 races, M elsewhere. N next song, + / - volume, P pause\n"
// --music-test / --music-play-test: no window, no GPU. COM must be initialised. Returns the exit code.
int RunMusicTest(const MusicOptions& o, const std::wstring& track);
// Interleaved stereo float (-1..1) as a 16-bit PCM WAV file at `rate`.
bool WriteWavStereo16(const std::wstring& path, const std::vector<float>& lr, int rate = kMusicRate);

class MusicDeck;

// Music of a race: starts with it, follows the game pause, keys M (mute), N (next song),
// + / - (volume). Everything audio (Media Foundation, XAudio2) lives on the player's thread.
class MusicPlayer
{
public:
    MusicPlayer();
    ~MusicPlayer();
    // track: the .scrm being raced (MAPn picks the playlist); empty = test scene (title music).
    // scriptedRun: --frames / --seconds runs, where the default is no music.
    bool Start(const MusicOptions& o, const std::wstring& track, bool scriptedRun);
    // Load the playlist while the loading screen is visible. No device, playback or
    // offline clock until StartPrepared at the countdown or the start of the replay.
    void Prepare(const MusicOptions& o, const std::wstring& track, bool scriptedRun);
    bool StartPrepared(bool offline);
    void Update(bool paused); // the music pauses with the game
    void OnKey(UINT vk);
    void RestartRace(); // replay or retry on the same course, with the current audio device
    void RaceFinished(); // crossfade to the menu music (for a race with a finish line)
    // A level over the volume for fades that move picture and sound together (the S1 intro): 0..1.
    void SetFade(float level);
    void SetLevels(const S1Levels& levels);
    S1Stereo OpenStereo();
    void CloseStereo(const S1Stereo& panel);
    void Shutdown();
    bool Active() const { return thread_.joinable() || offline_; }

    // Effects (MusicOptions::effects): the samples (1..9, mono float at 11025 Hz) and the cues to play, mixed under the
    // music on the player's thread at the music's master volume (the shared setting, squared as the music's: the
    // original's balance, measured), through a peak limiter so that nothing clips. The music's fades (SetFade) and its
    // mute key do not touch them.
    void SetEffectSample(int number, std::vector<float> mono);
    void PlayEffect(const S1SoundCue& cue);
    void SetEngine(float rpm01, bool running);
    bool SpeechPending();
    void LoadRaceSounds(std::vector<s1audio::Sample> samples);
    void RaceSounds(const s1audio::Frame& frame, const std::vector<ContactEvent>& contacts, bool running);
    // Offline: no audio device; the caller pulls the mix (--audio-capture recordings, the sound test). Same options and
    // mix as Start.
    bool StartOffline(const MusicOptions& o, const std::wstring& track, bool scriptedRun);
    // Optional diagnostic output: the applied limiter gain for each stereo output frame.
    void RenderOffline(float* lr, size_t frames, float* limiterGains = nullptr);
    float MinLimiterGain();  // the limiter's lowest gain so far (1 = it never engaged)
    bool HasMusic() const { return music_; } // after Start / StartOffline: the deck has music to play
    size_t SfxSampleLength(int number);      // frames of an effect sample (11025 Hz), 0 = none

private:
    void ThreadMain();
    void ApplyControls();                     // under mutex_: volume, mute, pause, next song, the race's finish
    // Under mutex_: the deck, then the effects and the limiter.
    void RenderMix(float* lr, size_t frames, float* limiterGains = nullptr);

    std::unique_ptr<MusicDeck> deck_;
    std::thread thread_;
    std::mutex mutex_;
    std::atomic<bool> quit_{false};
    std::atomic<bool> ready_{false};
    HANDLE event_ = nullptr;
    float volume_ = 0.8f;
    float fade_ = 1.0f;
    S1Levels levels_ = {100, 100, 100};
    bool ejected_ = false;
    int stereoSelection_ = -1;
    bool muted_ = false;
    bool paused_ = false;
    bool restart_ = false;
    bool next_ = false;
    bool finish_ = false;
    bool music_ = false;   // the deck has music to play (else only the effects)
    bool effects_ = false;
    bool offline_ = false;
    bool mf_ = false;      // offline: Media Foundation started here
    SfxMixer sfx_{kMusicRate};
    s1audio::Mixer raceMix_{kMusicRate};
    ULONGLONG soundTick_ = 0;
    PeakLimiter limiter_;
};
