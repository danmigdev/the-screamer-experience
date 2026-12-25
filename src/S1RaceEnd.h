#pragma once

// The original Screamer 1's race start lights, end screen and PLAY AGAIN? (S1-072 increment 5a): pure models, independent
// of any device. main.cpp draws them (src/S1FrontView.*) over the classic NORMAL GAME race started from the S1 pages, the
// front end (src/Frontend.*) runs PLAY AGAIN?'s keys; the end camera is src/S1Attract.h's S1EndCamera.
//
// Every rule and number below was measured on the original running under DOSBox (guest memory, its frame buffer, its DAC
// and its own audio recording; docs/plans/20261204_030633_s1_front_inc5a_lights_end_playagain.md). The words are the
// lines of the user's GAME.TXT, read at run time; none comes from the original's code.

#include <string>
#include <vector>

namespace s1race
{
// The start lights: the race's clock starts kCountdown before GO with the race's fade-in; the light sprite changes every
// kLightStep (off, one red, two red, then green at GO) and is gone kLightStep after GO.
constexpr float kCountdown = 6.0f;
constexpr float kLightStep = 2.0f;
constexpr int kLightSprites = 4;
// The end screen: up from the frame the race is over for the car (finished or out of time) for at least kEndHold, ENTER cannot
// cut it short; the race runs on behind it (measured: the race's clock stopped 5.02 s after that frame in both races).
constexpr double kEndHold = 5.02;
// PLAY AGAIN?: the race stops at once (ESC, or the end screen's end); kAskDelay later the question is up over the race's
// 3D picture (no HUD, no end texts) darkened kDarkenSteps times by kDarken each (the radar window's 75 %), the chosen word
// blinking dim / lit every kBlinkHalf from the question's first frame (dim first), YES chosen at first; ENTER leaves
// through a kLeaveFade fade of picture and music (R1), YES into the same race again, NO (or ESC) to the menu.
constexpr double kAskDelay = 0.33;
constexpr float kDarken = 0.75f;
constexpr int kDarkenSteps = 3;
constexpr double kBlinkHalf = 0.16;
constexpr double kLeaveFade = 0.5;
// GAME.TXT's lines (the user's file): POSITION, the ordinals 1ST..10TH, GREAT!, PLAY AGAIN?, YES, NO, TIME OVER.
constexpr size_t kPositionWord = 0, kFirstOrdinal = 1, kGreat = 11, kPlayAgain = 19, kYes = 20, kNo = 21, kTimeOver = 22;
// The big font's lines (frame units of the 640 x 400 screen: the top of the glyph cells), each centred as the race screen
// centres its texts (CentredX). Measured: TIME OVER and "<ordinal> POSITION" at 180, the total time at 240; PLAY AGAIN?
// at 104, YES at 184, NO at 244. The first-place line is at 124 in both measured wins (#136).
constexpr float kEndLineY = 180.0f, kEndTimeY = 240.0f, kGreatY = 124.0f;
constexpr float kAskY = 104.0f, kYesY = 184.0f, kNoY = 244.0f;
// The big font's colours: ramp kLitRamp of the race palette (the end texts, the question, the chosen word lit), the
// other word and the chosen one's dim half through ramp kDimRamp.
constexpr int kLitRamp = 2, kDimRamp = 14;
} // namespace s1race

// The start light sprite of the race clock (s; negative before GO): 0 off, 1 one red, 2 two red, 3 green; -1 none (gone).
int S1StartLight(double raceClock);
// The x of a centred line of width w (frame units, the glyphs' advances): the race screen's centring, on the low-resolution
// set's grid (measured: every end and PLAY AGAIN? line).
float S1CentredX(float width);
// "mm:ss:hh" (minutes, seconds, hundredths, truncated): the race screen's clocks.
std::string S1RaceClockText(double seconds);

// One line of the end screen.
struct S1EndLine
{
    std::string text;
    float y = 0.0f;
};
// The end screen's lines from the user's GAME.TXT lines: finished, GREAT! (first only), "<ordinal> POSITION" and the total
// time; out of time, TIME OVER. Lines the text lacks are left out.
std::vector<S1EndLine> S1EndScreenLines(const std::vector<std::string>& gameText, bool finished, int position, double total);

// The race's end: from the frame the race is over for the car, the end screen for kEndHold, then the question.
class S1RaceEnd
{
public:
    void Begin(bool finished, int position, double total);
    void Advance(double dt);
    bool Active() const { return active_; }
    bool Finished() const { return finished_; }
    int Position() const { return position_; }
    double Total() const { return total_; }
    double Time() const { return time_; }
    // The end screen's hold is over: PLAY AGAIN? is due (asked once).
    bool AskDue(bool commentaryPending = false) const;

private:
    bool active_ = false, finished_ = false;
    int position_ = 0;
    double total_ = 0.0, time_ = 0.0;
};

// PLAY AGAIN?: the race stopped, the question up after kAskDelay, YES / NO, the blink, the way out.
class S1PlayAgain
{
public:
    enum class Choice
    {
        Yes,
        No
    };
    void Open();                 // the race has just stopped (ESC, or the end screen's end)
    bool IsOpen() const { return open_; }
    void Advance(double dt);
    bool Asked() const { return open_ && time_ >= s1race::kAskDelay; } // the question is on screen
    bool Up();                   // YES (false: already there, or not asked yet)
    bool Down();                 // NO
    // ENTER: leaves with the chosen answer; ESC: leaves with NO (measured). False before the question is up or once leaving.
    bool Accept();
    bool Escape();
    Choice Chosen() const { return choice_; }
    bool Leaving() const { return leave_ >= 0.0; }
    bool Left() const { return leave_ >= s1race::kLeaveFade; } // the fade is over: the session ends
    // The picture's and the music's level (1, then down to 0 over the leaving fade).
    float Level() const;
    // The chosen word drawn lit now (the other one and the chosen one's dim half: dim).
    bool LitNow() const;
    double AskTime() const { return time_ - s1race::kAskDelay; } // s since the question appeared (< 0: not yet)
    // The darkening of the 3D picture (a display-space multiply): kDarken ^ kDarkenSteps.
    static float Darkening();

private:
    bool open_ = false;
    double time_ = 0.0, leave_ = -1.0;
    Choice choice_ = Choice::Yes;
};
