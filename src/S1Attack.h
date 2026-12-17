#pragma once

// The original Screamer 1's TIME ATTACK (S1-072 increment 7a): pure models, independent of any device. The front end
// (src/Frontend.*) runs the SPECIAL MODES page, TIME ATTACK's NEW / RESUME page and the run's way through the name, track and
// car screens; main.cpp runs the run (the classic race of one lap, alone, the ghost drawn from its recording) and its end;
// src/S1FrontView.* draws the end text.
//
// How the original behaves was measured on it running under DOSBox (guest memory, its frame buffer, its DAC, its own audio
// recording and screenshots of its window; docs/plans/20261204_083627_s1_front_inc7a_time_attack.md), never taken from its
// code. The original's ghost files are neither read nor mirrored: the ghost here is the remaster's own recording of what the
// run drew (the player's car as drawn, frame by frame), in its own file format, kept next to Screamer 1's profile.

#include "S1RaceEnd.h"

#include <array>
#include <cstdint>
#include <string>
#include <vector>

namespace savefile { enum class State; }
struct ContentTrack;

namespace s1attack
{
// The run (measured): one lap, alone, after the normal start lights (s1race::kCountdown), the BEST LAP clock starting at the
// ghost's time (0 without a ghost: no lap takes it); its records are not entered.
constexpr int kLaps = 1;
// The grid (measured, the original's ten places): without a ghost the run starts from place 9 (slot kFirstSlot, the start of
// the ninth racing line); a ghost starts from its own recorded place and the run from the other of the last two places, so
// the two recordings alternate between kFirstSlot and kSecondSlot whenever a run is kept.
constexpr int kFirstSlot = 8, kSecondSlot = 9;
constexpr int kGridCars = 10;
// The end (measured): from the frame the run is over, the end screen's text for s1race::kEndHold in the big font through ramp
// s1race::kLitRamp, centred (S1CentredX) at kEndY; a finished run that beats the ghost (or runs without one) YOU MADE IT!, a
// slower one TRY AGAIN, a run out of time TIME OVER. Then a run that beat it is kept as the track's ghost, the run stops and
// PLAY AGAIN? follows (no replay); YES: the same run again (no LOADING) against the ghost now kept.
constexpr float kEndY = 180.0f;
// GAME.TXT's lines (the user's file): TRY AGAIN, YOU MADE IT!.
constexpr size_t kTryAgain = 13, kMadeIt = 14;
// The ghost's recording: at most one frame per kMinStep of the run's clock; the file's version (anything else is refused).
constexpr double kMinStep = 1.0 / 60.0 - 1e-6;
constexpr uint32_t kVersion = 1;
// "s1_ghost_t<track>.s1gh" in `folder` (the S1 profile's): the track's kept ghost.
std::wstring GhostFile(const std::wstring& folder, int track);
} // namespace s1attack

// One drawn part of the car (body, a wheel, the glass): its world matrix, row-major as the scene holds it.
using S1GhostWorld = std::array<float, 16>;

// What a kept run is and what it needs: the track (number, content id, .scrm name and size), the car (content id and model),
// the grid slot it started from, its time.
struct S1GhostHeader
{
    int track = 0;
    std::string trackId;
    std::string trackFile;
    uint64_t trackBytes = 0;
    std::string carId;
    bool manual = false;
    int carModel = 0;       // the car's model in the .scrm (--player-car)
    int slot = s1attack::kFirstSlot;
    double total = 0.0;     // the run's time (s): from the first crossing of the line to the finish
    std::string name;       // the player's name
};

// A run as drawn: per frame the run's clock, the car's progress round the lap (laps) and its drawn parts.
class S1Ghost
{
public:
    S1GhostHeader header;

    void Clear();
    bool Empty() const { return clocks_.size() < 2; }
    size_t Frames() const { return clocks_.size(); }
    size_t Parts() const { return parts_; }
    double FirstClock() const { return clocks_.empty() ? 0.0 : clocks_.front(); }
    double LastClock() const { return clocks_.empty() ? 0.0 : clocks_.back(); }

    // Recording: a frame at `clock` (at least kMinStep after the last one, else nothing is recorded: false); every frame has
    // the same number of parts.
    bool Append(double clock, float progress, const std::vector<S1GhostWorld>& parts);
    // Playback at `clock`: the parts (at a recorded frame exactly its values; between two frames interpolated) and the
    // progress. False before the first frame and after the last (the ghost is not drawn then).
    bool Sample(double clock, std::vector<S1GhostWorld>& parts, float* progress = nullptr) const;
    float ProgressAt(double clock) const; // the progress at `clock` (before the first frame its first, after the last its last)

    // The file: "TSES1ATK", the version, the header, then the frames compressed (the values XORed with the frame before, the
    // bytes by plane, the system's XPRESS Huffman codec) with a CRC-32 of the raw data. Save writes a temporary file and
    // renames it. Load refuses another format, another version, a damaged or truncated file (a message).
    // When replacing a profile ghost, preserve a run made with incompatible installed content.
    bool Save(const std::wstring& path, std::string* error = nullptr, const ContentTrack* installed = nullptr) const;
    bool Load(const std::wstring& path, std::string* error = nullptr);
    static bool ReadHeader(const std::wstring& path, S1GhostHeader& out, std::string* error = nullptr, bool full = false);
    size_t savedBytes = 0;

private:
    savefile::State LoadChecked(const std::wstring& path, std::string* error);
    std::vector<double> clocks_;
    std::vector<float> progress_;
    std::vector<float> worlds_; // frames x parts x 16
    size_t parts_ = 0;
};

// How a TIME ATTACK run is set up: with or without the kept ghost (its header), the player's grid slot and the BEST LAP
// clock's start.
struct S1AttackPlan
{
    bool ghost = false;
    int ghostSlot = s1attack::kFirstSlot;
    double ghostTotal = 0.0;
    int playerSlot = s1attack::kFirstSlot;
    double lapToBeat = 0.0;
};
S1AttackPlan S1AttackSetUp(bool withGhost, const S1GhostHeader& ghost);
// A finished run beats the ghost when it is faster, or when there is none; a run out of time or left never does.
bool S1AttackBeats(bool finished, double total, bool withGhost, double ghostTotal);
// The run's end text from the user's GAME.TXT lines: YOU MADE IT! (finished, beaten), TRY AGAIN (finished, not beaten), TIME
// OVER (out of time). Lines the text lacks are left out.
std::vector<S1EndLine> S1AttackEndLines(const std::vector<std::string>& gameText, bool finished, bool beaten);
// The HUD's POSITION with a ghost (measured: 2 while the ghost is further round the lap, else 1).
int S1AttackPosition(bool withGhost, float ghostProgress, float progress);
