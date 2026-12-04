#pragma once

// Which driving model the local car uses (docs/INSTALLATION.md, "Driving model of S1 races").
//
// An explicit --driving arcade|classic wins (arcade: the development override). Without it, a race
// on an original Screamer 1 track (MAPn, MAPnI) whose content supplies the classic driving data
// (--driving-data: the installed version or its content index adds it) uses the classic S1 model;
// S1 content without that data (generated before it existed) keeps the arcade model and says so
// in one log line; other tracks and network races (multiplayer is frozen) use the arcade model.
// The choice never falls back silently: classic data that does not load stops the race.

#include <string>

enum class DrivingModelKind
{
    Arcade,
    Classic,
    Error, // the request cannot be served (unknown model, classic without data)
};

struct DrivingChoiceInput
{
    std::string requested;  // --driving: "" (not given), "arcade", "classic", or anything else
    bool haveData = false;  // --driving-data FILE given (by the content or by hand)
    bool s1Track = false;   // the race's track file is an original S1 track (DrivingChoiceIsS1Track)
    bool network = false;   // --host / --join
};

struct DrivingChoice
{
    DrivingModelKind model = DrivingModelKind::Arcade;
    bool explicitRequest = false; // chosen with --driving
    bool dataIgnored = false;     // --driving-data was given but the arcade model drives
    std::string reason;           // for the log line ("driving model: arcade (<reason>)") or the error
};

DrivingChoice ChooseDrivingModel(const DrivingChoiceInput& in);

// The upper-case stem of a track file ("C:\x\map1.scrm" -> "MAP1").
std::string DrivingChoiceTrackStem(const std::wstring& trackFile);
// An original S1 track stem: MAP followed by a digit (MAP1..MAP6, MAP1I..MAP6I).
bool DrivingChoiceIsS1Track(const std::string& stem);
