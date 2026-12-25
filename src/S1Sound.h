#pragma once

// The original Screamer 1 menu's sounds (S1-072 increment 3b): which of the user's MENU1-9 samples marks each menu
// action, at what level, pitch and pan, and a small mixer that plays them under the music. Pure (no device): the
// music player (src/Music.*) runs the mixer on its own audio thread and in its offline renders; the front end
// (src/Frontend.*) reports the actions.
//
// Measured on the original under DOSBox (S1-072 increment 3b, docs/plans/20261203_215011_s1_front_inc3b_sounds_options.md:
// DOSBox's own recording of its mixer while 88 keys went through the menu pages, the name, track and car screens and
// the records; every sound matched to the samples by cross-correlation), never taken from the original's code:
//   - MENU1 a page opens (OPTIONS, CHAMPIONSHIP's NEW / RESUME, SPECIAL MODES' page, VIEW RECORDS' list, the main page
//     after the intro) and every ESC back to a page; MENU2 the chosen line moves (not at the ends of a list);
//     MENU3 an OPTIONS value changes; MENU4 the pages are left for a screen (NORMAL GAME to the name ring, a track's
//     records screen); MENU5 a record row moves; MENU6 the name's letter position moves; MENU7 a track or a car,
//     left or right; MENU9 a cheat word completed. MENU8 was not heard.
//   - Silent: LEFT and RIGHT on the pages, NETWORK GAME (NETWORK NOT FOUND), the alphabet turning on the name ring,
//     ENTER from the name to the track and from the track to the car screen, ENTER to loading, ESC from the car screen
//     and from the track row (increment 4a, measured again: 19 alphabet keys and a held one silent; ESC on the name ring
//     sounds MENU1 as the main page opens), UP / DOWN and LEFT / RIGHT at the ends (no move).
//   - Every sample at its own rate (11025 Hz: MENU.DTR's pitch 1.0), centred (left = right within 2 %), at the same
//     level as the CD music in the same mix (both about unity: the samples' full scale against the CD's).

#include <cstdint>
#include <string>
#include <vector>

// A menu action that may sound.
enum class S1Sfx : uint8_t
{
    None = 0,
    Page,         // a page opens, or ESC brings one back
    Line,         // the chosen line moves up or down
    Value,        // an OPTIONS value changes
    Leave,        // the pages are left for a screen (an item that starts a game, a track's records screen)
    RecordRow,    // a record row moves (a track's records screen)
    NamePosition, // the name's letter position moves (UP / DOWN on the name ring)
    NameLetter,   // the alphabet turns (LEFT / RIGHT on the name ring): silent in the original
    Pick,         // a track or a car, left or right
    Cheat,        // a cheat word completed
    Count
};
const char* S1SfxName(S1Sfx s);     // "page", "line", ... (tests, logs)
S1Sfx S1SfxFromName(const std::string& name);
// The sample of an action: 1..9 (MENUn.RAW), 0 = silent.
int S1SfxSample(S1Sfx s);

// One row of MENU.DTR's SOUND_FX table (the user's file): name, volume, loop, loop start and length, pitch, pan.
struct S1SoundRow
{
    std::string name; // "menu1" (the row's name without its type letter)
    uint32_t volume = 0, pitch = 0, pan = 0;
    int loop = 0, loopStart = 0, loopLength = 0;
};
// Reads the SOUND_FX list of a .DTR text (CR LF or LF, '*' comment lines, END_LIST); false when there is none or a row
// is malformed. Numbers are typed as in the user's files: x = hex, d = decimal, f = float, s = string.
bool ParseSoundFxTable(const std::string& text, std::vector<S1SoundRow>& rows, std::string* error = nullptr);

// How an action is played: the sample (1..9, 0 = none), its gain (1 = the sample's full scale at the music's full
// scale), its pitch (1 = the sample's own 11025 Hz) and pan (-1 left .. 1 right).
struct S1SoundCue
{
    int sample = 0;
    float gain = 0.0f, pitch = 1.0f, pan = 0.0f;
};
// The cue of an action from its sample's table row (rows in table order: row n - 1 is MENUn). The table's words carry
// flags in their upper bits: volume = low 16 bits / 0x7fff (at most 1), pitch = low 24 bits as 8.16 fixed point, pan =
// low 16 bits as a signed offset from the centre (/ 32768). On the original the menu sounds were measured at full
// level, the sample's own rate and centred, as their rows say. A missing row: those measured values.
S1SoundCue S1SfxCue(S1Sfx s, const std::vector<S1SoundRow>& rows);
S1SoundCue S1TableCue(const S1SoundRow& row);
double S1EnginePitch(float rpm01);
constexpr float kS1MenuLevel = 1.0f; // measured: the menu samples at the CD music's level

// Unsigned 8-bit mono PCM (128 = silence, the user's .RAW samples) as float -1 .. 1 (127 / 128 at most).
std::vector<float> DecodePcmU8(const uint8_t* data, size_t size);

// The effects mixer: up to kMaxVoices samples at once (a new one beyond takes the oldest's place), each resampled
// from 11025 Hz x pitch to the output rate with linear interpolation, panned (linear: centre = the full gain on both
// sides) and added to an interleaved stereo buffer.
class SfxMixer
{
public:
    static constexpr int kSourceRate = 11025;
    static constexpr int kMaxVoices = 8;
    static constexpr int kSamples = 9;
    static constexpr int kEngineSample = 3; // race sessions only, after the two course cues
    explicit SfxMixer(int outputRate = 48000) : rate_(outputRate) {}
    void SetSample(int number, std::vector<float> mono); // 1..9
    bool HasSample(int number) const;
    size_t SampleLength(int number) const;
    void Play(const S1SoundCue& cue);
    // The local engine loops independently of the short cues. A pitch update retains its phase.
    void SetEngine(float rpm01, bool running);
    void StopAll() { voices_.clear(); engineStep_ = enginePos_ = 0.0; }
    // Adds the voices into `lr` (frames x 2), times master; voices that end are dropped.
    void Mix(float* lr, size_t frames, float master);
    size_t Active() const { return voices_.size() + (engineStep_ > 0.0 ? 1 : 0); }
    int Rate() const { return rate_; }

private:
    struct Voice
    {
        int sample = 0;
        double pos = 0.0, step = 1.0;
        float left = 0.0f, right = 0.0f;
    };
    int rate_;
    double engineStep_ = 0.0, enginePos_ = 0.0;
    std::vector<float> samples_[kSamples];
    std::vector<Voice> voices_;
};

// A look-ahead peak limiter for the sum of the music and the effects: it delays the signal by kLookAhead frames and,
// wherever a peak would pass `ceiling`, lowers the gain smoothly (over the look-ahead) so that the peak comes out at
// `target` (a little below: no sample lands on full scale), rising back over kRelease frames. A signal that never passes
// the ceiling (the music alone: the deck keeps it within full scale) comes out unchanged, only delayed.
class PeakLimiter
{
public:
    static constexpr size_t kLookAhead = 96; // 2 ms at 48 kHz
    static constexpr size_t kRelease = 2400; // 50 ms at 48 kHz
    explicit PeakLimiter(float ceiling = 1.0f, float target = 0.98f) : ceiling_(ceiling), target_(target) {}
    // Offline diagnostics may also read the gain applied to each outgoing stereo frame.
    void Process(float* lr, size_t frames, float* gains = nullptr);
    float MinGain() const { return minGain_; } // the lowest gain applied so far (1 = never engaged)

private:
    float ceiling_, target_;
    std::vector<float> delay_ = std::vector<float>(kLookAhead * 2, 0.0f); // the last kLookAhead input frames (ring)
    std::vector<float> need_ = std::vector<float>(kLookAhead, 1.0f);      // their required gains
    size_t head_ = 0;    // the oldest frame of the ring
    size_t pending_ = 0; // frames in the ring that need a gain below 1
    float gain_ = 1.0f, minGain_ = 1.0f;
};

// Music retained in a limited mix relative to an aligned music-only render.
// The two gain arrays describe the mix and the effect-only render, one gain per stereo frame.
double S1MusicRetention(const float* mix, const float* music, const float* effect,
                        const float* mixGains, const float* effectGains, size_t frames);
