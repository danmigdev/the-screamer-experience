// Headless test of the original S1 intro's timeline and layout (src/S1Intro.*): credit block parsing,
// block order and timing, the fades, the race start, the skip and the end, the slides from and to the
// real screen edges. The expected values are the measurements of the original under DOSBox (plan
// docs/plans/20261203_171833_s1_front_inc1_selector_intro.md). Synthetic credit text only.
// Built and run by tools/test_s1_intro.bat.

#include "S1Intro.h"

#include <cmath>
#include <cstdio>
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
        std::printf("FAILED: %s (got %.4f, want %.4f)\n", what, got, want);
    }
}

void Near(double got, double want, double tol, const char* what) { Check(std::fabs(got - want) <= tol, what, got, want); }

void Parsing()
{
    // Rows count from the block's first line (empty lines keep their row); '#' ends a block; the part
    // after the last '#' is a block only when it shows something; trailing blanks and CRs are trimmed.
    const std::vector<std::string> lines = {"", "", "ALPHA  \r", "#", "B", "   ", "C D", "#", ""};
    std::vector<S1CreditBlock> b = ParseCreditBlocks(lines);
    Check(b.size() == 2, "two blocks", double(b.size()), 2);
    if (b.size() == 2)
    {
        Check(b[0].lines.size() == 1 && b[0].lines[0].text == "ALPHA" && b[0].lines[0].row == 2, "block 0: ALPHA on row 2");
        Check(b[1].lines.size() == 2 && b[1].lines[0].row == 0 && b[1].lines[1].row == 2 && b[1].lines[1].text == "C D",
              "block 1: rows 0 and 2, a line of spaces is empty");
    }
    b = ParseCreditBlocks({"X", "#", "Y"});
    Check(b.size() == 2 && b[1].lines.size() == 1 && b[1].lines[0].text == "Y", "a last block without '#' that shows text");
    Check(ParseCreditBlocks({}).empty(), "no text, no block");
}

void FadesAndRace()
{
    S1IntroTimeline t;
    t.Reset(19);
    Near(t.EndTime(), 95.73, 0.1, "the credits end 95.73 s after the fade-in starts (measured)");
    Near(t.BlackAt(), t.EndTime() + 1.0, 1e-9, "the end fade lasts 1 s");
    Near(t.At(0.0).picture, 0.0, 1e-6, "black at the start");
    Near(t.At(0.25).picture, 0.5, 1e-6, "fade-in linear over 0.5 s");
    Near(t.At(0.5).picture, 1.0, 1e-6, "picture fully up at 0.5 s");
    Near(t.At(40.0).picture, 1.0, 1e-6, "full during the credits");
    Near(t.At(t.EndTime() + 0.25).picture, 0.75, 1e-6, "end fade linear");
    Check(t.At(t.EndTime() + 0.25).ending, "end fade flagged");
    Check(!t.At(t.BlackAt() - 0.01).done && t.At(t.BlackAt()).done, "done when black");
    Check(!t.At(0.49).raceRunning && t.At(0.5).raceRunning, "cars set off when the picture is fully up");
    Near(t.At(1.25).raceTime, 0.75, 1e-9, "race clock from 0.5 s");
    Near(t.At(0.3).music, t.At(0.3).picture, 1e-9, "the music follows the picture");
}

void BlocksInOrder()
{
    S1IntroTimeline t;
    t.Reset(19);
    // Sweep at 60 Hz: every block shows in order, alone, for kLeaveAt + kLeave seconds.
    std::vector<double> first(19, -1.0), last(19, -1.0);
    int prev = -1;
    bool order = true, alone = true;
    for (int i = 0; i <= int(100.0 * 60); ++i)
    {
        const double tt = i / 60.0;
        const S1IntroFrame f = t.At(tt);
        if (f.blocks.size() > 1) alone = false;
        for (const S1IntroFrame::Element& e : f.blocks)
        {
            if (first[size_t(e.block)] < 0.0) first[size_t(e.block)] = tt;
            last[size_t(e.block)] = tt;
            if (e.block < prev) order = false;
            prev = e.block;
        }
    }
    Check(order, "credit blocks in their file order");
    Check(alone, "one credit block at a time");
    for (size_t k = 0; k < 19; ++k)
    {
        Near(first[k], 5.04 * double(k), 1.0 / 60.0 + 1e-9, "block start = 5.04 s x index (measured period)");
        Near(last[k] - first[k], 3.47 + 0.70, 2.0 / 60.0, "a block shows 4.17 s (in, rest, out)");
    }
    // Slides of the lines, against the original (offsets in 640x400 units, distances of those lines).
    Near(S1CreditBlockState(1, 5.14).in * 445.0, 350.0, 25.0, "block 1 lines at 5.14 s: +350 px (q1d t038)");
    Near(S1CreditBlockState(1, 5.37).in * 445.0, 208.0, 25.0, "block 1 lines at 5.37 s: +208 px (q1l t039)");
    Near(S1CreditBlockState(1, 6.14).in * 445.0, 9.0, 10.0, "block 1 lines at 6.14 s: +9 px (q1d t039)");
    Near(S1CreditBlockState(2, 11.14).in * 433.0, 16.0, 10.0, "block 2 lines at 11.14 s: +16 px (q1d t044)");
    Near(S1CreditBlockState(1, 9.14).out * 444.0, 344.0, 25.0, "block 1 lines leaving at 9.14 s: -344 px (q1d t042)");
    Near(S1CreditBlockState(0, 4.14).out * 416.0, 404.0, 25.0, "block 0 lines leaving at 4.14 s: -404 px (q1d t037)");
    Check(S1CreditBlockState(1, 8.37).out == 0.0f && S1CreditBlockState(1, 8.37).in < 0.001f, "block 1 at rest at 8.37 s (q1l t042)");
    // Slides are monotonic.
    bool mono = true;
    for (int i = 1; i < 600; ++i)
    {
        const S1IntroFrame::Element a = S1CreditBlockState(3, 15.0 + (i - 1) / 100.0), b = S1CreditBlockState(3, 15.0 + i / 100.0);
        if (b.in > a.in || b.out < a.out) mono = false;
    }
    Check(mono, "slide-in only lands, slide-out only leaves");
}

void Logos()
{
    S1IntroTimeline t;
    t.Reset(19);
    auto find = [](const S1IntroFrame& f, S1Logo w) -> const S1IntroFrame::Logo* {
        for (const S1IntroFrame::Logo& l : f.logos)
            if (l.which == w) return &l;
        return nullptr;
    };
    const S1IntroFrame f0 = t.At(0.14);
    Check(find(f0, S1Logo::Virgin) && find(f0, S1Logo::Virgin)->in == 0.0f, "the Virgin logo at rest from the start (q1d t033)");
    Check(!find(t.At(4.18), S1Logo::Virgin), "the Virgin logo gone with its block (q1d t037)");
    const S1IntroFrame::Logo* g = find(t.At(5.14), S1Logo::Graffiti);
    Check(g != nullptr, "the Graffiti logo slides in during block 1");
    if (g) Near(g->in * 551.0, 158.0, 12.0, "Graffiti at 5.14 s: -158 px (q1d t038)");
    g = find(t.At(5.37), S1Logo::Graffiti);
    if (g) Near(g->in * 551.0, 56.0, 12.0, "Graffiti at 5.37 s: -56 px (q1l t039)");
    g = find(t.At(9.14), S1Logo::Graffiti);
    Check(g != nullptr, "Graffiti still partly on screen at 9.14 s (q1d t042)");
    if (g) Near(g->out * 551.0, 436.0, 40.0, "Graffiti leaving at 9.14 s: -436 px (q1d t042)");
    Check(!find(t.At(9.0), S1Logo::Screamer), "no SCREAMER logo before block 2");
    const S1IntroFrame::Logo* s = find(t.At(10.14), S1Logo::Screamer);
    Check(s != nullptr, "SCREAMER logo sliding in at 10.14 s (q1d t043)");
    if (s) Near(s->in * 638.0, 378.0, 12.0, "SCREAMER at 10.14 s: -378 px (q1d t043)");
    s = find(t.At(11.14), S1Logo::Screamer);
    if (s) Near(s->in * 638.0, 28.0, 8.0, "SCREAMER at 11.14 s: -28 px (q1d t044)");
    s = find(t.At(94.0), S1Logo::Screamer);
    Check(s && s->in == 0.0f && s->out == 0.0f, "SCREAMER logo stays to the end");
    // Fewer blocks: the logos of missing blocks do not show.
    S1IntroTimeline two;
    two.Reset(2);
    Check(!find(two.At(30.0), S1Logo::Screamer) && !find(two.At(10.5), S1Logo::Screamer), "no third logo without a third block");
}

void Skip()
{
    S1IntroTimeline t;
    t.Reset(19);
    t.Advance(2.0);
    Check(t.Skip(), "ESC / ENTER / SPACE / pad starts the skip fade");
    Check(!t.Skip(), "a second key does not restart it");
    Near(t.At(2.5).picture, 0.5, 1e-6, "skip fade linear over 1 s");
    Check(t.At(2.5).skipping, "skip flagged");
    Check(!t.At(2.99).done && t.At(3.0).done, "black 1 s after the key");
    Near(t.BlackAt(), 3.0, 1e-9, "black at 3 s");
    // During the fade-in: from the level reached, at the same rate.
    S1IntroTimeline early;
    early.Reset(19);
    early.Advance(0.25);
    Check(early.Skip(), "skip during the fade-in");
    Near(early.BlackAt(), 0.75, 1e-9, "from half up: black 0.5 s later");
    Near(early.At(0.5).picture, 0.25, 1e-6, "no further fade-in once skipped");
    // During the end fade: ignored (the sequence is leaving anyway).
    S1IntroTimeline late;
    late.Reset(19);
    late.Advance(late.EndTime() + 0.3);
    Check(!late.Skip(), "keys ignored during the end fade");
    Near(late.BlackAt(), late.EndTime() + 1.0, 1e-9, "the end fade keeps its time");
}

void Layout()
{
    const S1Frame w = S1Frame::For(1920, 1080);
    Near(w.sy, 2.7, 1e-5, "16:9 frame: rows scaled by the height");
    Near(w.sx, 2.25, 1e-5, "16:9 frame: 4:3 of the height for 640 units");
    Near(w.left, -106.6667, 1e-3, "16:9 left edge in frame units");
    Near(w.right, 746.6667, 1e-3, "16:9 right edge in frame units");
    const S1Frame q = S1Frame::For(1440, 1080);
    Near(q.left, 0.0, 1e-4, "4:3 left edge");
    Near(q.right, 640.0, 1e-4, "4:3 right edge");
    Near(s1intro::LogoX(200), 218.0, 1e-6, "Virgin logo x 218 (measured)");
    Near(s1intro::LogoX(466), 85.0, 1e-6, "Graffiti logo x 85 (measured)");
    Near(s1intro::LogoX(640), -2.0, 1e-6, "SCREAMER logo x -2 (measured)");
    Near(s1intro::LogoY(S1Logo::Graffiti), 57.0, 1e-6, "Graffiti logo y 57 (measured)");
    Near(s1intro::LogoY(S1Logo::Virgin), 8.0, 1e-6, "Virgin and SCREAMER y 8 (measured)");
    const S1Frame u = S1Frame::For(2520, 1080); // 21:9
    // A block of two lines: rest x 195 (width 249) and 307 (width 26).
    Near(s1intro::LineX(195.0f, 1.0f, 0.0f, 195.0f, 444.0f, u), u.right, 1e-3, "the leftmost line starts at the right screen edge");
    Near(s1intro::LineX(307.0f, 1.0f, 0.0f, 195.0f, 444.0f, u) - 307.0f, u.right - 195.0, 1e-3, "lines move together");
    Near(s1intro::LineX(195.0f, 0.0f, 1.0f, 195.0f, 444.0f, u) + 249.0f, u.left, 1e-3, "the rightmost line leaves past the left edge");
    Near(s1intro::LineX(195.0f, 0.0f, 0.0f, 195.0f, 444.0f, u), 195.0, 1e-6, "at rest");
    Near(s1intro::LogoSlideX(85.0f, 551.0f, 1.0f, 0.0f, u) + 466.0f, u.left, 1e-3, "a logo starts just past the left edge");
    Near(s1intro::LogoSlideX(85.0f, 551.0f, 0.0f, 1.0f, u) + 466.0f, u.left, 1e-3, "and leaves to it");
    Near(s1intro::LogoSlideX(-2.0f, u.right, 1.0f, 0.0f, u) + (u.right + 2.0f), u.left, 1e-3,
         "the SCREAMER band with its extensions starts past the left edge");
}
} // namespace

int main()
{
    Parsing();
    FadesAndRace();
    BlocksInOrder();
    Logos();
    Skip();
    Layout();
    std::printf("S1 intro timeline: %d checks, %d failed\n", g_checks, g_failed);
    return g_failed ? 1 : 0;
}
