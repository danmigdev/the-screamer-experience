#pragma once

// The original S1 front end's 2D layer on the overlay pass (S1-072): the intro's logos and credit
// lines (src/S1Intro.h gives the timeline) and the placeholder S1 main page (the MENU1H picture, the
// two SCREAMER logo sprites, the user's MENU.TXT items). Everything is drawn from the locally
// generated pack (src/FrontEndPack.h): HD sprites, the original fonts through their palette ramps,
// the HD picture with its side extensions.
//
// Layout: the original 640x400 frame shown at 4:3, scaled by the display height and centred (centred
// items stay centred). Widescreen fills the whole screen (owner decision 2): the SCREAMER logo bands
// continue their speed lines to the real screen edges, the pictures continue with their own side
// extensions, and every slide starts or ends at a real screen edge. Positions were measured on the
// original's screens (docs/plans/20261203_171833_s1_front_inc1_selector_intro.md).

#include "FrontEndPack.h"
#include "S1Championship.h"
#include "S1Intro.h"
#include "S1Menu.h"
#include "S1RaceEnd.h"
#include "S1Stereo.h"

#include <string>
#include <vector>

struct OverlayFrame;
struct FontAtlas;
class MenuPointer;

class S1FrontView
{
public:
    // Decodes what the screens need from the pack (after FrontEndPack::Load): the HD atlas, the logo
    // bands' edge strips and, with picture, the MENU1H picture and its extension.
    // pictureName: the picture to prepare (MENU1H.PCX when none; LOADING in the race's first frames: the track's LOADnH).
    bool Prepare(const FrontEndPack& pack, bool picture, std::string* error, const char* pictureName = nullptr);
    // Appends it all below the overlay texture (after FontAtlas::Build and every other merge that
    // the session makes before: positions are kept, uv are computed from the final texture size).
    bool MergeInto(FontAtlas& font);
    bool Ready() const { return merged_; }

    // The intro at one moment over the attract race.
    void BuildIntro(OverlayFrame& out, const FontAtlas& font, const S1IntroFrame& frame,
                    const std::vector<S1CreditBlock>& blocks, unsigned width, unsigned height) const;
    // The placeholder main page: labels of the rows, the focused one, the enabled ones; hint: a short
    // line of the remaster's own words under the page (empty: none), drawn with the GDI glyphs.
    struct PageRow
    {
        std::string label;
        bool enabled = true;
    };
    void BuildMainPage(OverlayFrame& out, const FontAtlas& font, const std::vector<PageRow>& rows, int focus,
                       const std::string& hint, unsigned width, unsigned height, MenuPointer* pointer = nullptr) const;
    // The original letter-cube menu's 2D layer (increment 3a; the cubes and the picture are the scene's): the two
    // SCREAMER logos sliding in from the real left screen edge at their measured speeds (MENUH.SPR/15, and the band
    // MENUH.SPR/14 with its speed lines to the screen edges), NETWORK NOT FOUND (notFound: the user's words) while
    // lit, and the remaster's hint (empty: none).
    void BuildMenu(OverlayFrame& out, const FontAtlas& font, const S1MenuFrame& frame, const std::string& notFound,
                   const std::string& hint, unsigned width, unsigned height) const;
    // The page picture with its side extensions alone (CPU previews of the 2D layer: the scene draws it on the GPU).
    void BuildPicture(OverlayFrame& out, const FontAtlas& font, unsigned width, unsigned height) const;
    // ENTER YOUR NAME's and TRACK SELECTION's 2D layer (increment 4a; the ring, the maquettes and the picture are the
    // scene's): the title (the user's words in the big menu font), on the ring the three letters at their fixed pitch
    // with the dash under the position being entered, on the row the track's name and the blue arrows towards the
    // other tracks; all through ramp 2 of the screen's own palette (measured). The rows show only what can be raced (owner
    // decision 9): no refusal line.
    // CAR SELECTION's (increment 4b, screen 4): the title, the car's name, its gearbox line, MAX SPEED with the speed and
    // the unit, GRIP and ACCELERATION with their 5-step bars, the arrows; LOADING's (screen 5): the word on the track's
    // picture through its palette.
    struct SelectLayer
    {
        int screen = 2; // 2 the name ring, 3 the track row, 4 the car row, 5 LOADING
        std::string title;
        std::string name;
        int position = 0;
        std::string trackName;
        std::string trackNotice;
        bool left = false, right = false;
        int lit = 0; // the arrow of the last move lit (-1 left, +1 right; measured 0.4 s)
        std::string carName, transmission, maxSpeedLabel, gripLabel, accelLabel;
        int maxSpeed = 0;           // km/h (0: none)
        int grip = -1, accel = -1;  // 0..4 (-1: no bar)
        int loadingTrack = 1;       // LOADING: the track whose picture and palette show (1..6)
    };
    void BuildSelect(OverlayFrame& out, const FontAtlas& font, const SelectLayer& layer, const std::string& hint,
                     unsigned width, unsigned height, MenuPointer* pointer = nullptr) const;
    // LOADING over this view's picture (Prepare with the track's LOADnH): the race's first frames, before its fade-in.
    void BuildLoading(OverlayFrame& out, const FontAtlas& font, int track, const std::string& word, unsigned width,
                      unsigned height) const;

    // Screamer 1's NORMAL GAME race (S1-072 increment 5a), from the race screen's art of the pack (recipes Real-ESRGAN v9 /
    // CPU v10: GAMEH.FNT/0 and GAMEH.SPR/0-3; older packs have none, and nothing is drawn):
    bool HasRaceArt() const { return raceFont_ != nullptr && lights_[0] != nullptr; }
    // The start light sprite (S1StartLight: 0..3) at its measured place (240, 108), the HUD's screen centre.
    void BuildStereo(OverlayFrame& out, const FontAtlas& font, const S1Stereo& panel, unsigned width, unsigned height) const;
    void BuildRaceLights(OverlayFrame& out, const FontAtlas& font, int sprite, unsigned width, unsigned height) const;
    // The end screen's lines (S1EndScreenLines) in the big font through the race palette's ramp 2, each centred.
    void BuildEndScreen(OverlayFrame& out, const FontAtlas& font, const std::vector<S1EndLine>& lines, unsigned width,
                        unsigned height) const;
    // PLAY AGAIN? over the race's 3D picture: the whole screen darkened kDarkenSteps times by kDarken (a display-space
    // multiply, the overlay's black quads), PLAY AGAIN? lit, YES and NO dim but the chosen one while its blink is lit.
    // words: the user's GAME.TXT lines.
    void BuildPlayAgain(OverlayFrame& out, const FontAtlas& font, const std::vector<std::string>& words, const S1PlayAgain& q,
                        unsigned width, unsigned height, MenuPointer* pointer = nullptr) const;
    // The replay's R (S1-072 increment 6, src/S1Replay.h s1replay: measured), while lit: the big font's R through the race
    // palette's ramp kMarkRamp at its cell (kMarkX, kMarkY), the bottom left corner anchored to the left screen edge.
    void BuildReplayMark(OverlayFrame& out, const FontAtlas& font, unsigned width, unsigned height) const;

    // VIEW RECORDS' track screen (S1-072 increment 5b; the track's LOADnH picture is the menu scene's backdrop): the box
    // darkened kBoxSteps times by the race screen's 0.75 (a display-space multiply: black quads after tone mapping, under
    // the texts), the track's name, the two headings and the ten rows (S1RecordLine) at their measured places through the
    // picture's palette, the chosen total lit (src/S1Records.h s1recview).
    struct RecordsLayer
    {
        int track = 1;
        std::string title, totalsHeading, lapsHeading;
        std::vector<std::string> totals, laps;
        int chosen = 0;
    };
    void BuildCareer(OverlayFrame& out, const FontAtlas& font, s1championship::Page page,
                     const s1championship::Progress& progress, bool prompt, unsigned width, unsigned height) const;
    void BuildRecords(OverlayFrame& out, const FontAtlas& font, const RecordsLayer& layer, const std::string& hint,
                      unsigned width, unsigned height, MenuPointer* pointer = nullptr) const;

    // Width of a credit line in the attract font (frame units): glyph advances, without the last spacing.
    float LineWidth(const std::string& text) const;

private:
    std::vector<std::string> champWords_;
    std::string careerPrompt_;
    struct Region
    {
        float u0 = 0, v0 = 0, u1 = 0, v1 = 0;
    };
    Region Rect(unsigned x, unsigned y, unsigned w, unsigned h) const; // texture pixels -> uv
    void Sprite(OverlayFrame& out, const FrontEndSprite& s, float fx, float fy, const S1Frame& f, float alpha = 1.0f) const;
    // A band sprite (speed lines to its two edges) with its strips out to the screen edges at rest
    // (extensions move with it).
    void Band(OverlayFrame& out, const FrontEndSprite& s, int strip, float fx, float fy, float restX, const S1Frame& f) const;
    float Text(OverlayFrame& out, const FrontEndFont& font, int palette, int colour, const std::string& text, float fx,
               float fy, float scale, const S1Frame& f, float alpha = 1.0f) const;
    void Picture(OverlayFrame& out, const S1Frame& f) const;
    void Hint(OverlayFrame& out, const FontAtlas& font, const std::string& hint, unsigned width, unsigned height) const;

    const FrontEndPack* pack_ = nullptr;
    std::vector<uint8_t> atlas_, picture_, extension_;
    unsigned atlasW_ = 0, atlasH_ = 0, pictureW_ = 0, pictureH_ = 0, extensionW_ = 0, extensionH_ = 0;
    int extensionTexels_ = 0;
    // Edge strips of the two logo bands: [band][0 left, 1 right], each kStripW wide, the band's HD height.
    static constexpr unsigned kStripW = 4;
    std::vector<uint8_t> strips_;
    unsigned stripsH_ = 0;
    const FrontEndSprite* bands_[2] = {}; // LOGOH.SPR/2 and MENUH.SPR/14
    // Rows of the merged texture (texture pixels) and its size.
    unsigned atlasY_ = 0, stripsY_ = 0, rampY_ = 0, pictureY_ = 0, extensionY_ = 0;
    mutable unsigned texW_ = 1, texH_ = 1;
    float solidU_ = 0.0f, solidV_ = 0.0f;
    bool merged_ = false;
    const FrontEndFont* attract_ = nullptr; // ATTRH.FNT/0
    const FrontEndFont* menuFont_ = nullptr; // MENUH.FNT/2
    const FrontEndFont* smallFont_ = nullptr; // MENUH.FNT/0 (NETWORK NOT FOUND)
    const FrontEndFont* titleFont_ = nullptr; // MENUH.FNT/3 (the name ring's and the track row's titles)
    const FrontEndFont* smallerFont_ = nullptr; // MENUH.FNT/1 (the car's stats)
    const FrontEndFont* raceFont_ = nullptr;    // GAMEH.FNT/0 (the end screen, PLAY AGAIN?; increment 5a)
    const FrontEndSprite* lights_[4] = {};      // GAMEH.SPR/0-3 (the start lights)
    // A line of the race screen's big font centred as the race screen centres it, through ramp `ramp` of the race palette.
    void RaceLine(OverlayFrame& out, const std::string& text, float y, int ramp, const S1Frame& f) const;
    // VIEW RECORDS' lines (measured on the original's frames): centred on the low set's grid over the advances with their
    // spacing (S1CentredX), each glyph one unit right of its cell; fixed: every character a cell of the widest glyph + 2,
    // the glyph centred in it.
    void RecordsLine(OverlayFrame& out, const FrontEndFont& font, int palette, int ramp, const std::string& text, float y,
                     bool fixed, const S1Frame& f) const;
    int trackPalette_ = -1, pagePalette_ = -1;
    int namePalette_ = -1, rowPalette_ = -1;  // MENU2H.PCX, MENU3H.PCX (the pages' palette stands in when missing)
    int carPalette_ = -1;                     // MENU4H.PCX
    // Width of a line in a font (frame units): glyph advances, without the last spacing.
    static float Width(const FrontEndFont& font, const std::string& text);
};

// --s1-intro-preview DIR: CPU previews of the intro and of the placeholder page from the content's
// pack, at 4:3, 16:10, 16:9 and 21:9 (height --height), over an optional backdrop image. No device.
int RunS1IntroPreview(const std::wstring& dir, const std::wstring& manifest, unsigned height, const std::wstring& backdrop);
