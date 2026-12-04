#pragma once

// The original Screamer 1 intro (the attract sequence, S1-072 increment 1) as a timeline: what is on
// screen at a given time, independent of any device. A live AI race runs behind it (main.cpp); over it
// the credit blocks of the user's ATTR.TXT come and go, the first three with their logos, and the whole
// picture fades in at the start and out at the end or when the player skips.
//
// Every number below was measured on the original running under DOSBox (palette DAC recordings and
// screenshots, see docs/plans/20261203_171833_s1_front_inc1_selector_intro.md); none comes from the
// original's code. The timeline only says how far each slide has gone; S1FrontView turns that into
// positions for the real screen edges (the slides start and end at the edges of a widescreen too).

#include <string>
#include <vector>

namespace s1intro
{
// Seconds; frame units are the original 640x400 H set.
constexpr double kFadeIn = 0.5;          // picture (and sound) up at the start: 0.47-0.49 s measured
constexpr double kFadeOut = 1.0;         // to black at the end and on a skip: 0.95-1.0 s measured
constexpr double kBlockPeriod = 5.04;    // one credit block: 95.73 s over 19 blocks
constexpr double kLineIn = 1.63;         // credit lines slide in from the right, cubic ease-out
constexpr double kLeaveAt = 3.47;        // after its block's start, a block slides out to the left ...
constexpr double kLeave = 0.70;          // ... with a quadratic ease-in
constexpr double kGraffitiLead = 0.31;   // the second logo starts before its block's lines
constexpr double kGraffitiIn = 1.20;     //   and slides in from the left (cubic ease-out)
constexpr double kScreamerLead = 0.27;   // the third logo, likewise,
constexpr double kScreamerIn = 2.05;     //   and stays to the end
constexpr double kMenuFadeIn = 1.6;      // the main page fades in after the intro: 1.56-1.6 s measured
constexpr float kLinePitch = 40.0f;      // credit rows, frame units
} // namespace s1intro

enum class S1Logo
{
    Virgin,   // the first block's logo (LOGOH.SPR/0)
    Graffiti, // the second block's (LOGOH.SPR/1)
    Screamer, // from the third block to the end (LOGOH.SPR/2)
};

// The original 640x400 frame on a width x height display: shown at 4:3, scaled by the display
// height, centred. On a wider screen the real edges lie outside the frame (left < 0, right > 640).
struct S1Frame
{
    float sx = 1.0f, sy = 1.0f; // display pixels per frame unit (sx: 640 units span 4:3 of the height)
    float x0 = 0.0f;            // display x of frame x = 0
    float left = 0.0f, right = 640.0f; // the real screen edges in frame units
    static S1Frame For(unsigned width, unsigned height);
    float X(float fx) const { return x0 + fx * sx; }
    float Y(float fy) const { return fy * sy; }
};

namespace s1intro
{
// Measured positions (frame units) of the logos at rest: centred 2 units left of the middle.
inline float LogoX(int spriteWidth) { return (640.0f - float(spriteWidth)) * 0.5f - 2.0f; }
inline float LogoY(S1Logo which) { return which == S1Logo::Graffiti ? 57.0f : 8.0f; }
// Where a credit line is drawn (left x) for its block's slide state: in, the block's leftmost line
// starts exactly at the right screen edge; out, its rightmost line ends exactly at the left edge.
float LineX(float restX, float in, float out, float blockMinX, float blockMaxRight, const S1Frame& f);
// Where a logo is drawn (left x): it slides in from, and out to, the place where its right end
// (extentRight: its own, or the end of its band's extension) touches the left screen edge.
float LogoSlideX(float restX, float extentRight, float in, float out, const S1Frame& f);
} // namespace s1intro

// One credit block: its lines in order (empty lines keep their row; only drawn lines are listed).
struct S1CreditLine
{
    std::string text;
    int row = 0; // row in the block (y = row x s1intro::kLinePitch)
};
struct S1CreditBlock
{
    std::vector<S1CreditLine> lines;
};

// The blocks of ATTR.TXT's lines (comment lines already removed, FrontEndPack::TextLines): split at
// lines starting with '#'; the text after the last '#' is not a block. Trailing spaces and CRs are trimmed.
std::vector<S1CreditBlock> ParseCreditBlocks(const std::vector<std::string>& lines);

// What the intro shows at one moment.
struct S1IntroFrame
{
    double time = 0.0;
    float picture = 0.0f; // display-space level of the whole frame, 0 black .. 1 full (fades)
    float music = 0.0f;   // music level, follows the picture
    bool raceRunning = false; // the cars move (from the moment the picture is fully up)
    double raceTime = 0.0;    // the race clock: 0 until then
    struct Element
    {
        int block = 0;
        float in = 0.0f;  // part of the slide-in still to go: 1 at its start edge, 0 at rest
        float out = 0.0f; // part of the slide-out done: 0 at rest, 1 past the left edge
    };
    struct Logo : Element
    {
        S1Logo which = S1Logo::Virgin;
    };
    std::vector<Element> blocks; // credit blocks on screen (their lines move together)
    std::vector<Logo> logos;
    bool skipping = false; // a skip fade runs
    bool ending = false;   // the end fade runs
    bool done = false;     // black: the main page takes over
};

class S1IntroTimeline
{
public:
    // blocks: number of credit blocks (19 in the original).
    void Reset(size_t blocks);
    void Advance(double dt); // real seconds
    // ESC / ENTER / SPACE / a pad button: fade out from the current level at the fade rate. Ignored
    // once a fade-out runs. Returns true when it started one.
    bool Skip();
    S1IntroFrame Frame() const { return At(time_); }
    S1IntroFrame At(double t) const;
    double Time() const { return time_; }
    bool Done() const { return At(time_).done; }
    // The end fade's start (block count x period) and the moment the picture is black.
    double EndTime() const { return double(blocks_) * s1intro::kBlockPeriod; }
    double BlackAt() const;
    // Start of block k (its lines begin to slide in).
    static double BlockStart(size_t k) { return double(k) * s1intro::kBlockPeriod; }

private:
    size_t blocks_ = 0;
    double time_ = 0.0;
    double skipAt_ = -1.0;     // time of the skip (< 0: none)
    float skipFrom_ = 1.0f;    // picture level when it was pressed
};

// The block's slide state at time t (shared by the timeline and the tests).
S1IntroFrame::Element S1CreditBlockState(size_t block, double t);
