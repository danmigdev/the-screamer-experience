#pragma once

// The original Screamer 1 menu scene (S1-072 increment 3a) as a model: where every letter cube of a menu page is and
// how it is turned, where the camera is, how far the picture has faded and where the two logos are, at one moment,
// independent of any device. src/S1MenuScene.* turns it into engine meshes, src/S1FrontView.* draws its 2D layer.
//
// Each menu word is a row of letter cubes, one letter (the space too) per cube. The chosen line shows the cubes'
// bright face, the others are turned half round about the horizontal axis to their dim face. All cubes ripple in
// depth. Changing line, the old line turns away and the new one comes round together; changing a value, the line
// turns a quarter round, takes the new word and comes back. A page flies in from scattered points (two styles that
// alternate); a page opened from outside the menu (after the intro, back from a game screen) also fades in and the
// two SCREAMER logos slide in from the left. Leaving the pages for a game screen, the camera pulls back and rolls
// while the picture fades out. NETWORK NOT FOUND blinks on a free-running clock.
//
// Every number below was measured on the original running under DOSBox (guest-memory reads of the menu's cube
// records and camera, its palette DAC, screenshots of the DOSBox window: docs/plans/
// 20261203_203025_s1_front_inc3a_menu_scene.md); none comes from the original's code. Positions are in the
// original's units (256 per metre), angles in radians, times in seconds.

#include <cstdint>
#include <functional>
#include <map>
#include <string>
#include <vector>

namespace s1scene
{
constexpr float kUnitsPerMetre = 256.0f;
// Camera: on the z axis looking along -z (the first letter of a line is at +x: on the left), the race lens (focal
// 256 px of the 400-line frame, axis at the frame's centre) and the 640x400 frame's tall pixels on a 4:3 screen.
constexpr float kEyeZ = 4100.0f;
// All menu cameras use the race projection's eye behind the camera point along the viewing axis.
// The car silhouettes and the near letter on the name ring expose this offset most clearly.
constexpr float kEyeBack = 128.0f;
constexpr float kFocalRows = 256.0f / 200.0f; // focal over half the frame height
constexpr float kPixelAspect = 1.2f;          // 640x400 shown at 4:3
// Layout: rows 768 apart around y = -608, letters 640 apart around x = 0, cubes 516 wide.
constexpr float kRowPitch = 768.0f;
constexpr float kRowsCentreY = -608.0f;
constexpr float kLetterPitch = 640.0f;
// Turning: 4100 units of 2048 per turn per second (180 degrees in 0.25 s), linear.
constexpr float kTurnRate = 4100.0f / 1024.0f * 3.14159265f;
// Ripple in depth: the other lines 0.670 s with a phase wave over the page, the chosen line 2.675 s all in phase.
constexpr float kRipple = 150.0f;
constexpr double kRipplePeriod = 0.670;
constexpr double kChosenPeriod = 2.675;
constexpr double kRippleX = 1.086e-4; // turns per unit of x
constexpr double kRippleY = 1.198e-4; // turns per unit of y
// Fly-in, "behind": the page as one block coming from far behind, spiralling in and growing.
constexpr double kBehindTime = 0.935;
constexpr double kBehindScalePow = 1.45;
constexpr float kBehindZ = -4450.0f;
constexpr double kBehindZPow = 1.4;
constexpr float kBehindRadius = 1000.0f;
constexpr double kBehindRadiusPow = 0.6;
// Fly-in, "front": each line starts as an arc in front of the page, every cube going straight to its place.
constexpr double kFrontTime = 0.93;
constexpr float kArcSpacing = 381.0f;
constexpr float kArcTurn = 5.3f * 3.14159265f / 180.0f; // per cube
constexpr float kFrontDistMin = 3100.0f, kFrontDistMax = 4700.0f;
constexpr float kFrontZMin = 1300.0f, kFrontZMax = 1650.0f;
constexpr double kFrontHold = 0.05; // part of the time the cubes wait at their start
constexpr double kFrontPow = 1.75;
// A page opened from outside the menu: the picture fades in and the logos slide in.
constexpr double kFadeIn = 1.6;
constexpr double kLogoArrive = 1.063;
constexpr float kLogoSpeed[2] = {700.0f, 1400.0f}; // frame units per second: MENUH.SPR/15, MENUH.SPR/14
constexpr float kLogoRestX[2] = {86.0f, 0.0f};
constexpr float kLogoRestY[2] = {0.0f, 32.0f};
// Leaving the pages for a game screen: pull-back and roll (the picture turns counter-clockwise).
constexpr float kLeaveDistance = 19590.0f;
constexpr double kLeaveTau = 0.523;
constexpr float kRollRate = 180.2f * 3.14159265f / 180.0f;
// NETWORK NOT FOUND: 0.79 s on, 0.50 s off.
constexpr double kBlinkPeriod = 1.288;
constexpr double kBlinkOn = 0.79;
// A page has at most 8 lines of at most 16 letters (MENU.TXT: 15 characters per string).
constexpr int kMaxLines = 8, kMaxLetters = 16;
} // namespace s1scene

// The user's MENU.TXT (comment lines removed, FrontEndPack::TextLines): which of its lines each S1 page shows (the
// lines' order in the user's file, checked against the original's pages; the words are only ever read from the pack).
namespace s1words
{
constexpr size_t kMain = 0;             // the main page's five lines
constexpr size_t kDetail = 5;           // LOW, MID, HI
constexpr size_t kDifficulty = 8;       // three ordinary choices, then the bonus level
constexpr size_t kLaps = 13;            // 3, 5, 10, 25
constexpr size_t kSpeech = 17;          // OFF, ON
constexpr size_t kMusic = 19;           // OFF, ON
constexpr size_t kRecords = 21;         // VIEW RECORDS
constexpr size_t kChampionship = 24;    // NEW, RESUME
constexpr size_t kAttack = 26;          // TIME ATTACK's NEW, RESUME (increment 7a)
constexpr size_t kSpecial = 28;         // SPECIAL MODES' page: TIME ATTACK, CONE CARNAGE, SLALOM (increment 7a)
constexpr size_t kTrackTitle = 45;      // TRACK SELECTION's title (increment 4a)
constexpr size_t kNameTitle = 46;       // ENTER YOUR NAME's title
constexpr size_t kNewTrack = 53;        // TRACK SELECTION's message when a track was unlocked (the championship's)
constexpr size_t kNetworkNotFound = 55; // the main page's message without a network
// CAR SELECTION and LOADING (increment 4b).
constexpr size_t kAutomatic = 37;       // AUTOMATIC TRANSMISSION, then MANUAL TRANSMISSION
constexpr size_t kMaxSpeed = 39;        // MAX SPEED
constexpr size_t kGrip = 40;            // GRIP
constexpr size_t kAcceleration = 41;    // ACCELERATION
constexpr size_t kCarTitle = 44;        // CAR SELECTION's title
constexpr size_t kLoading = 47;         // LOADING
// VIEW RECORDS (increment 5b): the list page's six track names, the records screen's two headings.
constexpr size_t kRecordTracks = 31;    // the six tracks' names (the list's lines, the records screen's title)
constexpr size_t kBestTotal = 42;       // the totals' heading
constexpr size_t kBestLap = 43;         // the laps' heading
} // namespace s1words

// MENU.DTR's typed words. Effects use the original table order and never need the text.
class S1TypedWords
{
public:
    using Handler = std::function<void(size_t row)>; // zero-based row
    bool Load(const std::string& menu);
    bool Type(char ch, const Handler& onMatch, bool repeat = false);
    void Reset() { prefix_.clear(); }

private:
    std::map<std::string, size_t> rows_;
    std::string prefix_;
};

// One letter cube: its character (the cube's letter), place (units) and turn about the horizontal axis (radians;
// 0 = the bright face to the camera, pi = the dim face, a positive turn takes the bright face downwards), then about
// the vertical axis (radians, the original's sense: a positive turn takes the bright face from +z towards -x; the
// name ring, S1-072 increment 4a).
struct S1MenuCube
{
    uint16_t slot = 0; // line x kMaxLetters + letter: the same cube from frame to frame
    unsigned char ch = ' ';
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float rx = 0.0f;
    float ry = 0.0f;
};

// A track maquette of TRACK SELECTION (S1-072 increment 4a): the pack's AMAPn (track 1..6) at a place (units), turned
// about the vertical axis (radians, the same sense as the cubes').
struct S1MenuModelPlace
{
    int track = 1;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float ry = 0.0f;
};

// A car of CAR SELECTION (S1-072 increment 4b): the race car of the chosen track's content, model 0..6 with its paint job
// (0 the first, 1 the second), the row's CARDAT entry, at a place (units), turned about the vertical axis (radians, the
// same sense as the cubes': at 0 the nose points away from the camera).
struct S1MenuCarPlace
{
    int entry = 0, model = 0, paint = 0;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float ry = 0.0f;
};

// The menu scene at one moment.
struct S1MenuFrame
{
    std::vector<S1MenuCube> cubes;
    std::vector<S1MenuModelPlace> models; // the track maquettes (TRACK SELECTION)
    std::vector<S1MenuCarPlace> cars;     // the race cars (CAR SELECTION)
    int loadingTrack = 1;                 // picture number for LOADnH (screen 5) or CHAMPnH (screen 6)
    float eyeZ = s1scene::kEyeZ; // camera point before the projection offset
    float roll = 0.0f;           // radians, positive turns the picture counter-clockwise
    // A camera anywhere (the name ring, the track row): at (eyeX, eyeY, eyeZ), looking along -z turned by pitch about
    // its horizontal axis and then by yaw about the vertical axis, both in the cubes' sense (radians): a cube turned by
    // the same angles shows the camera its bright face; a negative pitch looks down.
    bool freeCamera = false;
    float eyeX = 0.0f, eyeY = 0.0f, yaw = 0.0f, pitch = 0.0f;
    int screen = 1;              // the still picture behind: 1 the pages (MENU1H), 2 the name ring, 3 the track row,
                                 // 4 the car row (MENU4H), 5 LOADING (the track's LOADnH: loadingTrack)
    float picture = 1.0f;        // display level of the page's own fade-in (0 black .. 1)
    double logoTime = 1e9;       // seconds since the logos started to slide in (large: at rest)
    bool notFound = false;       // NETWORK NOT FOUND is lit now
    bool cut = false;            // a new page appeared at once: the picture's history restarts
    bool leaving = false;
};

class S1MenuModel
{
public:
    // A page opens with these lines, the chosen one. outside: from outside the pages (after the intro, back from a
    // game screen: fade-in and logos); entry: how many pages opened before (the two fly-in styles alternate, the
    // first one comes from behind).
    void Open(const std::vector<std::string>& lines, int chosen, bool outside, int entry);
    void Choose(int line);                           // a line change
    void Change(int line, const std::string& text);  // a value change of one line
    void Leave();                                    // the pages are left for a game screen
    void SetNotFound(bool on) { notFound_ = on; }
    void Advance(double dt);

    S1MenuFrame Frame();             // the moment now (clears the cut flag)
    S1MenuFrame At() const;          // the same without side effects
    double Clock() const { return clock_; }
    double PageTime() const { return pageTime_; }
    bool IsOpen() const { return open_; }
    bool CanPoint() const
    {
        return open_ && leaveTime_ < 0.0 && pageTime_ >= (behind_ ? s1scene::kBehindTime : s1scene::kFrontTime) &&
               (!outside_ || pageTime_ >= s1scene::kFadeIn);
    }
    int Chosen() const { return chosen_; }
    size_t Lines() const { return rows_.size(); }
    const std::string& Text(size_t line) const { return rows_[line].text; }
    bool FromBehind() const { return behind_; }
    float Turn(size_t line) const { return rows_[line].rx; }

    // Rest layout (units): row i of n, letter k of a word of length L.
    static float RowY(int i, int n);
    static float LetterX(int k, int length);
    // Client pixels to a visible line, or -1 during a transition or outside the words.
    int HitTest(float x, float y, float width, float height) const;
    // Ripple depth of a cube at time t (other lines; chosen: all in phase).
    static float RippleOther(double t, float x, float y);
    static float RippleChosen(double t, float y);
    // Fly-in shapes (u = 0 .. 1 of the fly-in): the behind block's scale and depth, the front style's remaining
    // share of each cube's way.
    static float BehindScale(double u);
    static float BehindDepth(double u);
    static float FrontRemaining(double u);
    // The pull-back's camera distance and roll t seconds after leaving.
    static float LeaveEyeZ(double t);
    static float LeaveRoll(double t);
    // NETWORK NOT FOUND lit at clock time t.
    static bool BlinkOn(double t);
    // Logo i's left x (frame units) t seconds into its slide, for a screen whose left edge is at frame x `left` and
    // the logo's visible extent `extent` wide from its x (its own width, or with the band's strips): it arrives at
    // kLogoArrive, at its measured speed, and starts no nearer than just past the real left edge.
    static float LogoX(int i, double t, float left, float extent);

private:
    struct Row
    {
        std::string text, pending;
        bool hasPending = false;
        float rx = 0.0f;
        float chosenMix = 0.0f; // 0 the other lines' ripple .. 1 the chosen line's
        // front fly-in start of this line
        float startX = 0.0f, startY = 0.0f, startZ = 0.0f, chord = 0.0f;
    };
    std::vector<Row> rows_;
    int chosen_ = 0;
    bool open_ = false, outside_ = false, behind_ = true, cut_ = false, notFound_ = false;
    double clock_ = 0.0, pageTime_ = 0.0;
    double leaveTime_ = -1.0;
    float behindAngle_ = 0.0f;

    void CubePlace(const Row& r, int row, int k, double t, S1MenuCube& c) const;
};
