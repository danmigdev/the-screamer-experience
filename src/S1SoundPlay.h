#pragma once

// Screamer 1 menu and race effects from the front-end pack into the music player.

#include "Music.h"
#include "S1Sound.h"

#include <string>
#include <vector>

class FrontEndPack;
class ScreamerScene;
class RaceSession;
class DestructionDamage;

struct S1AudioContext
{
    const RaceSession* race = nullptr;
    const DestructionDamage* damage = nullptr;
    bool enhanced = false, interior = false, trackside = false, speech = false, attackLost = false;
    bool replay = false, carnage = false;
    double replayClock = 0;
};

// One bank per S1 track. The audio thread only sees copied source positions and samples.
class S1RaceAudio
{
public:
    bool Load(const FrontEndPack& pack, const std::wstring& track, MusicPlayer& player, unsigned seed);
    void Update(MusicPlayer& player, const ScreamerScene& scene, double time, float dt,
                const std::vector<ContactEvent>& contacts, size_t driver, float rpm, unsigned props,
                unsigned gates, bool running, bool cut, const S1AudioContext& context);

private:
    s1audio::Frame frame_;
    std::vector<s1audio::Animation> sources_;
    std::vector<ContactEvent> impacts_;
    bool listening_ = false;
};

// The pack's MENU1-9.RAW (unsigned 8-bit mono at 11025 Hz) into the player's effects, and MENU.DTR's SOUND_FX table
// into `table`. False with a message when a sample or the table is missing or malformed.
bool LoadS1MenuSounds(const FrontEndPack& pack, MusicPlayer& player, std::vector<S1SoundRow>& table, std::string* error);

// Race and replay sessions reuse the first two effect slots. Load both before playing either cue.
bool LoadS1PropSounds(const FrontEndPack& pack, MusicPlayer& player, std::string* error);
S1SoundCue S1PropCue(bool gate);

// The live race's own engine loop can be available independently of the contact samples.
bool LoadS1EngineSound(const FrontEndPack& pack, MusicPlayer& player, std::string* error);

// --s1-sound-test OUT.wav (no window, no GPU; COM initialised): every action's cue (S1Sfx) played in turn by the music
// player's offline mix over the menu song at full volume (the user's CD image; without it a synthetic full-scale
// stand-in decoded from the test fixture), next to the same mix without the cues. Written to OUT.wav
// and checked: each sounding action is heard (the difference correlates with its sample and is louder than -40 dBFS),
// the silent ones add nothing, nothing clips (no flat tops beyond the music's own), the music goes on under the
// effects (correlation of the two mixes during the effects). Returns the exit code.
int RunS1SoundTest(const MusicOptions& o, const std::wstring& manifest);
