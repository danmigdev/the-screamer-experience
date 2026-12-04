#pragma once

#include "Overlay.h"

// What the race (src/Race.cpp) adds to the HUD, as plain data. The drawing below is separate so
// that another HUD (e.g. the original game's HUD art) can show the same information in its own
// style: it only needs RaceSession::HudInfo().
struct RaceHudInfo
{
    enum class Banner : uint8_t
    {
        None,
        Connecting,        // client: waiting for the host's answer
        JoinRefused,       // client: session full or different track
        WaitingForPlayers, // host lobby: playersIn / playersMax, autostart (0 = press Enter)
        WaitingForHost,    // client lobby
        Countdown,         // countdown seconds left, countdownFrac 1 -> 0 within each second
        Go,                // the first 1.2 s of the race
    };
    Banner banner = Banner::None;
    int countdown = 0;
    float countdownFrac = 0.0f;
    float raceClock = 0.0f; // race clock (s): negative during the countdown (frozen in the lobby), 0 = GO
    int playersIn = 0, playersMax = 0, autostart = 0;
    bool finished = false; // local player crossed the line of the last lap
    bool timeOver = false; // classic model: the checkpoint clock ran out and the car has stopped
    int finishPosition = 0;
    double finishTime = 0.0;
    bool hostLost = false;     // client: the host went away (shown for a few seconds)
    bool controlsHint = false; // single player, during the countdown
    bool padConnected = false;
    struct Player
    {
        int slot;   // car index; shown as P(slot + 1)
        bool you;   // the local player
        bool host;  // the host's own car (slot 0)
        int pingMs; // round trip
    };
    std::vector<Player> players; // multiplayer only: the humans in the session
    struct Tag
    {
        int slot;
        DirectX::XMFLOAT3 pos; // world position of the car (road contact point)
    };
    std::vector<Tag> tags; // name tags over the other players' cars
};

const char* RaceBannerName(RaceHudInfo::Banner b);

// Draws the race information over the scene with the overlay font (pixel space). startLights:
// the HUD shows the countdown with the original start lights (Hud::SetRace), so the countdown
// digits and the GO! banner are left out. endBanners false: the race's end is drawn by another
// screen (Screamer 1's end screen, S1-072 increment 5a), so FINISHED and TIME OVER are left out.
void DrawRaceHud(OverlayFrame& out, const FontAtlas& font, const RaceHudInfo& info, const CameraState& camera,
                 UINT width, UINT height, bool startLights = false, bool endBanners = true);
