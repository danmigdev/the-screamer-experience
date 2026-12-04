#include "RaceHud.h"

#include <cmath>

using namespace DirectX;

namespace
{
float Clamp(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }

void FormatTime(char* buf, size_t n, double t)
{
    if (t <= 0.0)
    {
        snprintf(buf, n, "-:--.--");
        return;
    }
    const int m = int(t / 60.0);
    snprintf(buf, n, "%d:%05.2f", m, t - 60.0 * m);
}

// Same atlas conventions as Overlay.cpp's Hud: glyph quads, glyph 127 is a solid block.
void Quad(std::vector<OverlayVertex>& v, float x0, float y0, float x1, float y1, float u0, float v0, float u1,
          float v1, XMFLOAT4 c)
{
    const OverlayVertex a = {{x0, y0, 0}, {u0, v0}, c};
    const OverlayVertex b = {{x1, y0, 0}, {u1, v0}, c};
    const OverlayVertex d = {{x0, y1, 0}, {u0, v1}, c};
    const OverlayVertex e = {{x1, y1, 0}, {u1, v1}, c};
    v.insert(v.end(), {a, b, d, b, e, d});
}
float TextWidth(const FontAtlas& font, const char* s, float scale)
{
    float w = 0.0f;
    for (const char* p = s; *p; ++p) w += font.Get(*p).advance * scale;
    return w;
}
void Text(OverlayFrame& out, const FontAtlas& font, const char* s, float x, float y, float scale, XMFLOAT4 color)
{
    const float pad = font.Pad() * scale;
    for (int pass = 0; pass < 2; ++pass)
    {
        const float off = pass == 0 ? 3.0f * scale : 0.0f;
        const XMFLOAT4 c = pass == 0 ? XMFLOAT4(0, 0, 0, 0.65f * color.w) : color;
        float cx = x;
        for (const char* p = s; *p; ++p)
        {
            const FontAtlas::Glyph& g = font.Get(*p);
            if (*p != ' ')
                Quad(out.hud, cx - pad + off, y - pad + off, cx - pad + off + g.w * scale, y - pad + off + g.h * scale,
                     g.u0, g.v0, g.u1, g.v1, c);
            cx += g.advance * scale;
        }
    }
}
void TextCentred(OverlayFrame& out, const FontAtlas& font, const char* s, float cx, float y, float scale,
                 XMFLOAT4 color)
{
    Text(out, font, s, cx - TextWidth(font, s, scale) * 0.5f, y, scale, color);
}
void Box(OverlayFrame& out, const FontAtlas& font, float x0, float y0, float x1, float y1, XMFLOAT4 color)
{
    const FontAtlas::Glyph& g = font.Get(char(127));
    const float u = (g.u0 + g.u1) * 0.5f, v = (g.v0 + g.v1) * 0.5f;
    Quad(out.hud, x0, y0, x1, y1, u, v, u, v, color);
}
} // namespace

const char* RaceBannerName(RaceHudInfo::Banner b)
{
    switch (b)
    {
    case RaceHudInfo::Banner::Connecting: return "connecting";
    case RaceHudInfo::Banner::JoinRefused: return "join refused";
    case RaceHudInfo::Banner::WaitingForPlayers: return "waiting for players";
    case RaceHudInfo::Banner::WaitingForHost: return "waiting for the host";
    case RaceHudInfo::Banner::Countdown: return "countdown";
    case RaceHudInfo::Banner::Go: return "go";
    default: return "none";
    }
}

void DrawRaceHud(OverlayFrame& out, const FontAtlas& font, const RaceHudInfo& info, const CameraState& cam, UINT width,
                 UINT height, bool startLights, bool endBanners)
{
    using Banner = RaceHudInfo::Banner;
    if (font.width == 0) return;
    const float s = float(height) / 900.0f;
    const float fs = s * 48.0f / font.lineHeight;
    const float cx = float(width) * 0.5f;
    const XMFLOAT4 white(1, 1, 1, 1), yellow(1.0f, 0.82f, 0.15f, 1.0f), red(0.95f, 0.18f, 0.12f, 1.0f),
        green(0.3f, 1.0f, 0.4f, 1.0f), grey(0.8f, 0.82f, 0.86f, 1.0f);
    const XMFLOAT4 panel(0.02f, 0.03f, 0.06f, 0.5f);
    char buf[128];

    // Centre messages.
    const float my = float(height) * 0.30f;
    switch (info.banner)
    {
    case Banner::JoinRefused: TextCentred(out, font, "JOIN REFUSED", cx, my, fs * 1.0f, red); break;
    case Banner::Connecting: TextCentred(out, font, "CONNECTING TO THE HOST...", cx, my, fs * 0.8f, white); break;
    case Banner::WaitingForPlayers:
        TextCentred(out, font, "WAITING FOR PLAYERS", cx, my, fs * 0.9f, white);
        if (info.autostart > 0)
            snprintf(buf, sizeof(buf), "%d/%d IN - STARTS WITH %d", info.playersIn, info.playersMax, info.autostart);
        else
            snprintf(buf, sizeof(buf), "%d/%d IN - PRESS ENTER TO START", info.playersIn, info.playersMax);
        TextCentred(out, font, buf, cx, my + 70.0f * s, fs * 0.5f, yellow);
        break;
    case Banner::WaitingForHost: TextCentred(out, font, "WAITING FOR THE HOST TO START", cx, my, fs * 0.8f, white); break;
    case Banner::Countdown:
        if (startLights) break; // the original HUD's start lights show it
        snprintf(buf, sizeof(buf), "%d", info.countdown);
        TextCentred(out, font, buf, cx, my - 40.0f * s, fs * (2.6f + 0.8f * info.countdownFrac), yellow);
        break;
    case Banner::Go:
        if (!startLights) TextCentred(out, font, "GO!", cx, my - 40.0f * s, fs * 2.8f, green);
        break;
    default: break;
    }
    if (info.finished && endBanners)
    {
        char t[32];
        FormatTime(t, sizeof(t), info.finishTime);
        TextCentred(out, font, "FINISHED", cx, my, fs * 1.2f, yellow);
        snprintf(buf, sizeof(buf), "POSITION %d   TIME %s", info.finishPosition, t);
        TextCentred(out, font, buf, cx, my + 80.0f * s, fs * 0.55f, white);
    }
    if (info.timeOver && !info.finished && endBanners) TextCentred(out, font, "TIME OVER", cx, my, fs * 1.2f, yellow);
    if (info.hostLost) TextCentred(out, font, "CONNECTION TO THE HOST LOST", cx, my + 140.0f * s, fs * 0.5f, red);

    // Players (multiplayer): top centre.
    if (!info.players.empty())
    {
        std::string line;
        for (const RaceHudInfo::Player& p : info.players)
        {
            char item[48];
            const char* sep = line.empty() ? "" : "   ";
            if (p.you) snprintf(item, sizeof(item), "%sP%d YOU", sep, p.slot + 1);
            else if (p.host) snprintf(item, sizeof(item), "%sP%d HOST %dMS", sep, p.slot + 1, p.pingMs);
            else snprintf(item, sizeof(item), "%sP%d %dMS", sep, p.slot + 1, p.pingMs);
            line += item;
        }
        const float sc = fs * 0.36f;
        const float w = TextWidth(font, line.c_str(), sc);
        Box(out, font, cx - w * 0.5f - 12.0f * s, 14.0f * s, cx + w * 0.5f + 12.0f * s, 56.0f * s, panel);
        Text(out, font, line.c_str(), cx - w * 0.5f, 22.0f * s, sc, grey);
    }

    // Name tags over the other players' cars.
    if (!info.tags.empty())
    {
        const XMMATRIX view =
            XMMatrixLookAtLH(XMLoadFloat3(&cam.eye), XMLoadFloat3(&cam.target), XMVectorSet(0, 1, 0, 0));
        const XMMATRIX proj = XMMatrixPerspectiveFovLH(cam.fovY, float(width) / float(height), 0.1f, 5000.0f);
        const XMMATRIX vp = view * proj;
        for (const RaceHudInfo::Tag& t : info.tags)
        {
            const XMFLOAT3& p = t.pos;
            const XMVECTOR clip = XMVector4Transform(XMVectorSet(p.x, p.y + 1.9f, p.z, 1.0f), vp);
            const float w = XMVectorGetW(clip);
            if (w < 0.5f) continue;
            const float dist = std::sqrt((p.x - cam.eye.x) * (p.x - cam.eye.x) + (p.z - cam.eye.z) * (p.z - cam.eye.z));
            if (dist > 300.0f) continue;
            const float sx = (XMVectorGetX(clip) / w * 0.5f + 0.5f) * float(width);
            const float sy = (0.5f - XMVectorGetY(clip) / w * 0.5f) * float(height);
            snprintf(buf, sizeof(buf), "P%d", t.slot + 1);
            const float sc = fs * 0.45f * Clamp(25.0f / std::max(dist, 1.0f), 0.45f, 1.0f);
            TextCentred(out, font, buf, sx, sy - font.lineHeight * sc, sc, t.slot == 0 ? red : yellow);
        }
    }

    if (info.controlsHint)
    {
        snprintf(buf, sizeof(buf), "ARROWS / WASD DRIVE   SPACE HANDBRAKE   R RESET   %s",
                 info.padConnected ? "GAMEPAD READY" : "");
        TextCentred(out, font, buf, cx, float(height) * 0.62f, fs * 0.32f, grey);
    }
}
