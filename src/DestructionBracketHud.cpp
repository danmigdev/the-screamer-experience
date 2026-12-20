#include "DestructionPlayoffs.h"
#include "Overlay.h"

#include <algorithm>
#include <cmath>
#include <string>

namespace
{
using Colour = DirectX::XMFLOAT4;
const Colour white{1,1,1,1}, orange{1,0.54f,0.08f,1}, green{0.37f,1,0.63f,1};
const Colour muted{0.64f,0.72f,0.81f,1}, line{0.23f,0.31f,0.40f,1};
const Colour ink{0.018f,0.029f,0.047f,0.95f}, card{0.074f,0.105f,0.148f,1};
const Colour selected{0.23f,0.13f,0.055f,1}, advanced{0.048f,0.165f,0.149f,1};

std::string Name(int slot)
{
    return slot == 0 ? "YOU" : "DRIVER " + std::to_string(slot + 1);
}
} // namespace

// Keep the bracket in a centred 1280 by 720 safe area. The scene and
// gameplay overlays have already been submitted when this panel opens.
struct DestructionBracketPainter
{
    OverlayFrame& out;
    const FontAtlas& font;
    float unit, left, top;
    Hud hud;

    void Rect(float x, float y, float w, float h, Colour colour) const
    {
        hud.Box(out, font, left+x*unit, top+y*unit, left+(x+w)*unit, top+(y+h)*unit, colour);
    }

    // Align the centre of each line vertically, including the dense first
    // column of a sixteen-slot draw. Leave extra room for wide system fonts.
    void Label(const std::string& text, float x, float y, float size, float width, Colour colour,
               float align = 0) const
    {
        float scale = size * unit / font.lineHeight;
        const float span = hud.TextWidth(font, text.c_str(), scale);
        if (span > width * unit) scale *= width * unit / span;
        hud.Text(out, font, text.c_str(), left + x*unit - align * std::min(span, width*unit),
                 top + y*unit - font.lineHeight*scale*0.5f, scale, colour, false);
    }

    void Pair(const destruction::Duel& duel, float x, float y, float w, float row, bool next, bool final) const
    {
        if (next) Rect(x-2, y-row-2, w+4, 2*row+4, orange);
        for (int i = 0; i < 2; ++i)
        {
            const int slot = i ? duel.second : duel.first;
            const bool won = slot >= 0 && duel.winner == slot;
            const bool bye = i && duel.bye;
            const bool faded = slot < 0 || (duel.winner >= 0 && !won);
            const float edge = y + (i-1)*row;
            const float centre = edge + 0.5f*row;
            const float size = std::min(31.0f, row*0.81f);
            Rect(x, edge, w, row, next ? selected : won ? advanced : card);
            Rect(x, edge, 4, row, slot == 0 ? orange : won ? green : line);
            const auto name = slot >= 0 ? Name(slot) : bye ? "BYE" : "-";
            const auto colour = faded ? muted : won ? green : slot == 0 ? orange : white;
            Label(name, x+14, centre, size, w*0.61f, colour);
            if (won && !duel.bye)
                Label(final ? "CHAMPION" : "WON", x+w-11, centre, size*0.78f, w*0.29f, green, 1);
        }
        Rect(x+4, y-0.5f, w-4, 1, ink);
    }

    void Draw(const destruction::Playoffs& bracket, bool after) const
    {
        const auto rounds = bracket.RoundCount();
        const auto* next = bracket.Next();
        const auto* previous = bracket.Previous();
        const int champion = bracket.Champion();
        const bool finished = champion >= 0;
        const float width = 750.0f + 134.0f * float(rounds-1);
        const float field = 144.0f + 40.0f * float(bracket.RoundSize(0));
        const float height = field + 202;
        const float x = 640-width/2, y = 360-height/2;
        const float start = x+27, end = x+width-27;
        const float middle = y+137+field/2;
        Rect(x, y, width, height, ink);
        Rect(x, y, width, 4, finished ? green : orange);
        Label("DESTRUCTION   /   PLAYOFFS", start, y+27, 21, width*0.42f, muted);
        std::string status = std::to_string(bracket.Entrants()) + " DRIVERS";
        if (!finished && !bracket.PlayerAlive()) status += "     YOU ARE OUT   /   SPECTATING";
        else if (next) status += next->HasPlayer() ? "     YOUR DUEL" : "     WATCHING";
        Label(status, end, y+27, 19, width*0.47f, white, 1);

        const std::string title = finished ? "CHAMPION" : "NEXT DUEL";
        const std::string names = finished ? Name(champion) : Name(next->first) + "   VS   " + Name(next->second);
        Label(title, start, y+70, 25, 143, finished ? green : orange);
        Label(names, start+160, y+69, 37, width-455, white);
        if (bracket.Rematch())
            Label(next->tie == destruction::Duel::Tie::DoubleFailure ? "DOUBLE KO   /   REMATCH" : "TIED DAMAGE   /   REMATCH",
                  end, y+70, 20, 215, orange, 1);
        else if (previous && after && previous->onDamage)
            Label(Name(previous->winner) + " WINS ON DAMAGE", end, y+70, 20, 215, green, 1);
        else if (previous && after && !finished)
            Label(previous->winner == 0 ? "YOU ADVANCE" : Name(previous->winner) + " ADVANCES",
                  end, y+70, 20, 215, green, 1);
        Rect(start, y+96, end-start, 1, line);

        const float gap = 48;
        const float w = std::min(420.0f, (end-start - gap*float(rounds-1)) / float(rounds));
        const float firstX = 640 - (w*float(rounds) + gap*float(rounds-1))/2;
        const float row = std::min(50.0f, (field/float(bracket.RoundSize(0)) - 9)/2);
        const char* headers[] = {"FINAL", "SEMIFINALS", "QUARTERFINALS", "FIRST ROUND"};
        for (size_t r = 0; r < rounds; ++r)
        {
            const float column = firstX + float(r)*(w+gap);
            const size_t count = bracket.RoundSize(r);
            const float pitch = field / float(count);
            Label(headers[rounds-r-1], column+w/2, y+118, 18, w, next && next->round == r ? orange : muted, 0.5f);
            for (size_t m = 0; m < count; ++m)
            {
                const auto* duel = bracket.At(r, m);
                const float cy = middle + (float(m)+0.5f-float(count)/2)*pitch;
                Pair(*duel, column, cy, w, row, duel == next, count == 1);
                if (count == 1) continue;
                // Every match joins its winner's actual row in the next
                // round. A bye connects without adding a win marker.
                const float dest = cy + (m%2 ? -1 : 1)*(pitch-row)/2;
                const float elbow = column+w+gap/2;
                const Colour path = duel->winner < 0 ? line : duel->winner == 0 ? orange : green;
                Rect(column+w, cy-1, gap/2, 2, path);
                Rect(elbow-1, std::min(cy, dest)-1, 2, std::abs(dest-cy)+2, path);
                Rect(elbow, dest-1, gap/2, 2, path);
            }
        }
        Rect(start, y+height-54, end-start, 1, line);
        const char* prompt = !after ? "STARTING AUTOMATICALLY" :
                             finished ? "ENTER / A   NEW TOURNAMENT" : "ENTER / A   CONTINUE";
        Label(prompt, start, y+height-27, 23, width-265, after ? orange : muted);
        Label("Q / B   MENU", end, y+height-27, 21, 180, white, 1);
    }
};

namespace destruction
{
void BuildBracket(OverlayFrame& out, const FontAtlas& font, UINT width, UINT height,
                  const Playoffs& bracket, bool after)
{
    if (!font.width || !font.lineHeight || !width || !height || !bracket.RoundCount() ||
        (!bracket.Next() && bracket.Champion() < 0)) return;
    const float unit = std::min(width/1280.f, height/720.f);
    const DestructionBracketPainter view{out, font, unit, width*0.5f-640*unit, height*0.5f-360*unit, {}};
    view.Draw(bracket, after);
}
} // namespace destruction
