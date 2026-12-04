#pragma once

// The original Screamer 1 menu sounds (src/S1Sound.h) from the content's front-end pack into the music player
// (src/Music.h), and the headless check of that path (S1-072 increment 3b).

#include "Music.h"
#include "S1Sound.h"

#include <string>
#include <vector>

class FrontEndPack;

// The pack's MENU1-9.RAW (unsigned 8-bit mono at 11025 Hz) into the player's effects, and MENU.DTR's SOUND_FX table
// into `table`. False with a message when a sample or the table is missing or malformed.
bool LoadS1MenuSounds(const FrontEndPack& pack, MusicPlayer& player, std::vector<S1SoundRow>& table, std::string* error);

// --s1-sound-test OUT.wav (no window, no GPU; COM initialised): every action's cue (S1Sfx) played in turn by the music
// player's offline mix over the menu song at full volume (the user's CD image; without it a synthetic full-scale
// stand-in decoded through the player's "new songs" path), next to the same mix without the cues. Written to OUT.wav
// and checked: each sounding action is heard (the difference correlates with its sample and is louder than -40 dBFS),
// the silent ones add nothing, nothing clips (no flat tops beyond the music's own), the music goes on under the
// effects (correlation of the two mixes during the effects). Returns the exit code.
int RunS1SoundTest(const MusicOptions& o, const std::wstring& manifest);
