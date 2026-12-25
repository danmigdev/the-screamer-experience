#pragma once

// The original Screamer 1's replay (S1-072 increment 6): pure models, independent of any device. The scene records and
// shows the frames (src/ScreamerReplay.cpp), main.cpp runs the replay after a finished NORMAL GAME race and the kept
// replays of VIEW RECORDS, the front end (src/Frontend.*) keeps a race's replay with the total it enters, src/S1FrontView.*
// draws the blinking R.
//
// How the original behaves was measured on it running under DOSBox (guest memory, its frame buffer, its DAC and its own
// audio recording; docs/plans/20261204_062618_s1_front_inc6_replay.md), never taken from its code. The original re-runs the
// race from its recorded controls; the remaster records what it draws instead (the plan gives the evidence: the race's
// simulation steps follow the frame times, and a kept replay must survive later changes of the driving model, the AI and
// the contacts). The file is the remaster's own format; the original's replay files are never read.

#include "Contacts.h"
#include "S1Records.h"

#include <cstdint>
#include <string>
#include <vector>

namespace savefile { enum class State; }
class KnockProps;

namespace s1replay
{
// After a finished race the end screen's kEndHold (S1RaceEnd) ends with the race stopped, the picture and the music fade
// out over kFadeOut and stay black for kBlack. The replay begins with the lights on the grid and fades in over kFadeIn
// (measured: the DAC's linear 0.5 s out, about 0.1 s black, 0.5 s in).
constexpr double kFadeOut = 0.5;
constexpr double kBlack = 0.1;
constexpr double kPlaybackDelay = kFadeOut + kBlack;
constexpr double kFadeIn = 0.5;
// What it shows (measured): the whole race again from its first frame (the start lights on the grid at their steps), the
// player's car filmed from the replay posts (S1ReplayCamera), no instruments, clocks, laps, position or radar; from the
// recorded end of the race the end screen's lines over it (S1EndScreenLines, as the race had them) to its last frame.
// ENTER does nothing, ESC opens PLAY AGAIN?; at its last frame it stops and PLAY AGAIN? follows as after ESC (the question
// s1race::kAskDelay later). A race out of time or left with ESC has no replay.
// The R (measured: GAMEH.FNT face kMarkFace's R through ramp kMarkRamp of the race palette, its cell at (kMarkX, kMarkY) of
// the 640 x 400 frame, the glyph one unit right of it; lit kBlinkHalf, off kBlinkHalf, variable phase). It sits in the bottom
// left corner: anchored to the left screen edge on wide screens (owner decision 2, as the HUD's corner groups).
constexpr float kMarkX = 16.0f, kMarkY = 340.0f;
constexpr int kMarkFace = 0, kMarkRamp = 6;
constexpr double kBlinkHalf = 1.28;
constexpr const char* kMark = "R";
// A kept replay played from VIEW RECORDS: ENTER on its row shows the track's LOADING picture at once (as CAR SELECTION's),
// held while the replay loads, its 0.5 s fade-out, then the replay fades in over kFadeIn; ESC, or its last frame, stops it
// at once, kLeaveDelay later its picture and music fade out over kLeaveFade, then the track's records screen fades in (its
// own 0.5 s) with the menu song. Measured: the fade-out 0.32-0.35 s after the stop, the 0.5 s linear fade.
constexpr double kLeaveDelay = 0.33;
constexpr double kLeaveFade = 0.5;
// The recording: at most one frame per kMinStep of the race's clock (the window may draw faster); the playback samples
// between them.
constexpr double kMinStep = 1.0 / 60.0 - 1e-6;
// Keep writing v1 for races without a generated layout. v2 identifies the complete
// ordered prop list and adds a world-space displacement to each changed pose.
constexpr uint32_t kLegacyVersion = 1, kVersion = 2;
constexpr uint32_t kNormalProps = 1, kCarnageProps = 2, kSlalomProps = 3;
constexpr uint32_t kFirstAlternateProps = 4, kSecondAlternateProps = 5;

constexpr uint32_t NormalPropLayout(unsigned choice)
{
    return choice == 0 ? kNormalProps : choice == 1 ? kFirstAlternateProps : choice == 2 ? kSecondAlternateProps : 0;
}

constexpr unsigned PropSet(uint32_t layout)
{
    return layout == kFirstAlternateProps ? 1 : layout == kSecondAlternateProps ? 2 : 0;
}

constexpr bool ValidPropLayout(uint32_t layout)
{
    return layout == kNormalProps || layout == kCarnageProps || layout == kSlalomProps || PropSet(layout) != 0;
}

uint64_t PropSignature(const KnockProps& props, uint32_t layout);
} // namespace s1replay

// One car of one recorded frame: what the scene draws it from (ScreamerScene::CaptureReplay), stored as the scene holds it
// (32-bit floats, no rounding): played back at a recorded frame, every draw is the race's to the bit.
struct S1ReplayCar
{
    float pos[3] = {}, fwd[3] = {}, right[3] = {}, up[3] = {}; // the chassis frame (world, m)
    float vel[3] = {};                                         // a car driven from outside: its velocity (m/s)
    float s = 0, v = 0, latVel = 0;                            // racing line distance (m), speed, sideways speed (m/s)
    float roll = 0, pitch = 0, steer = 0, slip = 0, wheelspin = 0, aLong = 0;
    float spinFront = 0, spinRear = 0, throttle = 0;
    float heave = 0, bodyPitch = 0, bodyRoll = 0; // the body on its springs over the chassis
    float wheelY[4] = {};                         // the wheel centres' heights over the chassis
    float lean = 1;                               // the share of the acceleration lean drawn (close to another car: less)
    uint32_t path = 0;
    uint32_t flags = 0; // kExternal | kBraking | kThrust | kSprung
    static constexpr uint32_t kExternal = 1, kBraking = 2, kThrust = 4, kSprung = 8;
};

// A knock-over prop that moved this frame. The first 24 bytes are exactly the v1 record.
struct S1ReplayProp
{
    uint32_t index = 0, state = 0;
    float axis[3] = {};
    float angle = 0;
    DirectX::XMFLOAT3 offset = {}; // metres from the standing base, in world axes

    // False when the previous recorded pose still applies.
    bool Update(uint32_t newState, const DirectX::XMFLOAT3& newAxis, float newAngle, const DirectX::XMFLOAT3& newOffset);
};

// One recorded frame: the race's clock, the scene's time, and where its contacts and props are.
struct S1ReplayFrame
{
    double clock = 0.0;     // the race clock (s; negative on the grid)
    double sceneTime = 0.0; // the scene's time (s; 0 on the grid)
    uint32_t firstContact = 0, contacts = 0;
    uint32_t firstProp = 0, props = 0;
};

// What the replay needs to set the scene up as the race had it, and what it was (the records' row, VIEW RECORDS' checks).
struct S1ReplayHeader
{
    int track = 0;                // the original layout number (1..12)
    std::string trackId;          // the content index's track id
    std::string trackFile;        // the race's .scrm (file name only)
    uint64_t trackBytes = 0;      // its size (a different file of the same name is not this replay's track)
    std::string carId;            // the player's car (the content index's id)
    int cars = 0;                 // cars in the race (opponents + 1)
    int playerSlot = 0;           // the player's grid slot
    bool manual = false;
    int playerModel = 0;          // the player's car model (--player-car)
    int laps = 0;
    int difficulty = 1;
    bool finished = false;
    int position = 0;
    double total = 0.0, bestLap = 0.0;
    double overClock = 0.0;       // the race clock when the race was over for the player (the end screen's lines from it)
    std::string name;             // the player's name
    uint32_t propLayout = 0;      // zero for v1, otherwise one of the layout IDs above
    uint32_t propCount = 0;       // all generated entries, including the preceding lamps
    uint64_t propSignature = 0;   // stable standing geometry, independent of HD quality

    bool MatchesProps(uint32_t layout, size_t count, uint64_t signature) const
    {
        return propLayout == layout &&
               (!layout || (s1replay::ValidPropLayout(layout) && propCount == count && propSignature == signature));
    }
};

// A recorded race: the frames and everything they draw.
class S1Replay
{
public:
    S1ReplayHeader header;

    void Clear();
    bool Empty() const { return frames_.size() < 2; }
    size_t Frames() const { return frames_.size(); }
    size_t CarCount() const { return carCount_; }
    double FirstClock() const { return frames_.empty() ? 0.0 : frames_.front().clock; }
    double LastClock() const { return frames_.empty() ? 0.0 : frames_.back().clock; }
    double Length() const { return LastClock() - FirstClock(); }
    const S1ReplayFrame& Frame(size_t i) const { return frames_[i]; }
    const S1ReplayCar& Car(size_t frame, size_t car) const { return cars_[frame * carCount_ + car]; }
    const ContactEvent* Contacts(size_t frame) const { return contacts_.data() + frames_[frame].firstContact; }
    const S1ReplayProp* Props(size_t frame) const { return props_.data() + frames_[frame].firstProp; }

    // Recording: the next frame (its clock after the last one's by at least kMinStep, else nothing is recorded: false).
    bool Begin(double clock, double sceneTime, size_t cars);
    void AddCar(const S1ReplayCar& c);
    void AddContact(const ContactEvent& e);
    void AddProp(const S1ReplayProp& p);
    // A frame is complete when it has every car (a frame left short is dropped by the next Begin and by Save).
    bool Complete() const;

    // Playback: the recorded frames a, b around `clock` and the share f of the way from a to b (0 at a recorded frame:
    // its values exactly). False before the first frame; after the last, a = b = the last.
    bool Locate(double clock, size_t& a, size_t& b, float& f) const;
    // A seek backwards rebuilds the scene from the standing pose. A jump forwards
    // visits every intervening event once, including translation-only changes.
    template<class Reset, class Contact, class Prop>
    void ApplyEvents(size_t frame, long long& shown, Reset reset, Contact contact, Prop prop) const
    {
        if (frame >= frames_.size()) return;
        if (shown < 0 || size_t(shown) > frame)
        {
            reset();
            shown = -1;
        }
        for (size_t i = size_t(shown + 1); i <= frame; ++i)
        {
            const auto& f = frames_[i];
            for (uint32_t j = 0; j < f.contacts; ++j) contact(contacts_[f.firstContact + j]);
            for (uint32_t j = 0; j < f.props; ++j) prop(props_[f.firstProp + j]);
        }
        shown = static_cast<long long>(frame);
    }

    // The scene's time at `clock` (interpolated between the frames).
    double SceneTime(double clock) const;
    // A car between two frames: positions and every value interpolated, the frame's axes interpolated and normalised,
    // the flags and the line of the nearer frame; f = 0 (or 1) returns the frame itself, bit for bit.
    static S1ReplayCar Blend(const S1ReplayCar& a, const S1ReplayCar& b, float f);

    // The file: the header, then the frames, cars, contacts and props, compressed (an XOR of each value with the same car's
    // one frame earlier, the bytes by plane, the system's XPRESS Huffman codec), with a CRC-32 of the raw data. Save writes a
    // temporary file and renames it. Load accepts the legacy and current versions and rejects damaged or truncated files.
    bool Save(const std::wstring& path, std::string* error = nullptr) const;
    bool Load(const std::wstring& path, std::string* error = nullptr);
    // Saving distinguishes unreadable files from damaged ones. Keeping a replay copies the exact bytes checked.
    savefile::State LoadChecked(const std::wstring& path, std::string* error, std::vector<uint8_t>* encoded = nullptr);
    // The header alone (fast: VIEW RECORDS checks its rows), with the same refusals; full: the whole file is read and
    // checked (its CRC) too.
    static bool ReadHeader(const std::wstring& path, S1ReplayHeader& out, std::string* error = nullptr, bool full = false);
    // Bytes the recording takes in memory (raw) and in its last save (file).
    size_t RawBytes() const;
    size_t savedBytes = 0;

private:
    std::vector<S1ReplayFrame> frames_;
    std::vector<S1ReplayCar> cars_;
    std::vector<ContactEvent> contacts_;
    std::vector<S1ReplayProp> props_;
    size_t carCount_ = 0;
    void DropIncomplete();
};

// The replay's timeline in a session: after a finished race (the end screen's end: the race stopped, the fade-out, then the
// replay fading in), or a kept replay (black until the scene is ready, then the fade-in). Its clock is the race's clock of
// the recording (from the first frame's). The R blinks on the application's independent clock.
class S1ReplayRun
{
public:
    enum class Phase
    {
        None,
        FadeOut, // the race's picture fades out and stays black briefly
        Playing, // the replay (fading in over its first kFadeIn)
        Over,    // the last frame has been shown (what follows: the caller's)
        Leaving, // a kept replay left with ESC: stopped, then the fade-out
        Left     // the fade-out is over: the session ends
    };
    // After a race: the end screen is over (fade out, then play). A kept replay: play at once.
    void AfterRace(double firstClock, double lastClock);
    void Kept(double firstClock, double lastClock);
    // One frame of dt seconds. Returns true on the frame the replay (re)starts from its first frame.
    bool Advance(double dt);
    // ESC in a kept replay: the picture stops, then the fade-out (false: not playing, or already leaving).
    bool Leave();
    Phase GetPhase() const { return phase_; }
    bool Active() const { return phase_ != Phase::None; }
    bool Shows() const { return phase_ == Phase::Playing || phase_ == Phase::Over || phase_ == Phase::Leaving || phase_ == Phase::Left; }
    double Clock() const { return clock_; }   // the replay's race clock
    double Time() const { return time_; }     // s since the replay started
    // The picture's and the music's level: the race's fade-out, the replay's fade-in, the way out's fade-out.
    float Level() const;
    // The R's phase carries across replays, independent of the recorded clock.
    bool MarkLit(double appSeconds) const;

private:
    Phase phase_ = Phase::None;
    double first_ = 0.0, last_ = 0.0, clock_ = 0.0, time_ = 0.0, fade_ = 0.0, leave_ = 0.0;
};

// The kept replays of Screamer 1's profile (K3): when a race's total enters a track's table, its replay is kept as a
// numbered file in the profile's folder and linked to the row (S1RecordRow::replay); a row that leaves the table takes its
// file with it after the profile is saved. Unlinked recordings keep their numbers.
namespace s1kept
{
// "s1_replay_t<track>_<n>.s1rp" in `folder` (the S1 profile's).
std::wstring FileName(const std::wstring& folder, int track, int number);
// The race's temporary replay (kept until the next race): "s1_replay_last.s1rp".
std::wstring LastFile(const std::wstring& folder);
// The first number (1..) no total row of these uses.
int FreeNumber(const int (&used)[5]);
// After a race's total entered `records` (totalRow: its row, -1 none; before: the totals' replay numbers before the entry):
// the race's replay `last` is copied to a new numbered file and linked to the row. Returns the number kept (0 for none).
int Keep(const std::wstring& folder, int track, S1TrackRecords& records, int totalRow, const int (&before)[5],
         const std::wstring& last);
// Only after saving the profile, retire recordings belonging to rows that have left the table.
void Prune(const std::wstring& folder, int track, const S1TrackRecords& records, const int (&before)[5]);
} // namespace s1kept
