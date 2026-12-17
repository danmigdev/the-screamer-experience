// Headless test of Screamer 1's TIME ATTACK models (S1-072 increment 7a: src/S1Attack.*), on invented data (no original data:
// the words, the car's parts and its run are made up here): the ghost's recording (the 1/60 s floor, a fixed number of parts),
// its playback (a recorded frame exactly, interpolation between frames, nothing before the first frame or after the last, the
// progress), its file (save and load bit for bit, its compression, the refusals: another format, another version, a damaged or
// truncated file, a header that lies, a missing file), the run's set-up (the grid places alternating between the last two, the
// BEST LAP clock at the ghost's time or 0), beaten or not, the end texts, POSITION against the ghost, and the BEST LAP clock
// at 0 that no lap takes (src/S1Records.h, measured).
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include "S1Attack.h"
#include "S1File.h"
#include "S1Records.h"
#include "S1Recording.h"

#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>
#include <windows.h>

namespace
{
int g_checks = 0, g_failed = 0;

void Check(bool ok, const char* what, const std::string& detail = std::string())
{
    ++g_checks;
    if (!ok)
    {
        ++g_failed;
        std::printf("FAILED: %s %s\n", what, detail.c_str());
    }
}

std::wstring TempDir()
{
    wchar_t tmp[MAX_PATH];
    GetTempPathW(MAX_PATH, tmp);
    std::wstring d = std::wstring(tmp) + L"tse_s1_attack_test_" + std::to_wstring(GetCurrentProcessId());
    CreateDirectoryW(d.c_str(), nullptr);
    return d;
}

// An invented run: a car of `parts` parts driving round a circle for `frames` frames of 1/60 s from -6 s.
S1Ghost MakeRun(int frames, size_t parts)
{
    S1Ghost g;
    g.header.track = 3;
    g.header.trackId = "test-track";
    g.header.trackFile = "TEST.scrm";
    g.header.trackBytes = 654321;
    g.header.carId = "test-car";
    g.header.carModel = 2;
    g.header.slot = s1attack::kSecondSlot;
    g.header.total = 47.25;
    g.header.name = "ABC";
    std::vector<S1GhostWorld> w(parts);
    for (int f = 0; f < frames; ++f)
    {
        const double clock = -6.0 + f / 60.0;
        const float a = 0.01f * float(f);
        for (size_t p = 0; p < parts; ++p)
        {
            S1GhostWorld& m = w[p];
            m.fill(0.0f);
            m[0] = std::cos(a), m[2] = -std::sin(a), m[5] = 1.0f, m[8] = std::sin(a), m[10] = std::cos(a), m[15] = 1.0f;
            m[12] = 100.0f * std::cos(a) + float(p), m[13] = 0.5f * float(p), m[14] = 100.0f * std::sin(a);
        }
        Check(g.Append(clock, 0.001f * float(f), w), "a frame is recorded");
    }
    return g;
}

void TestRecording()
{
    S1Ghost g = MakeRun(120, 4);
    Check(g.Frames() == 120 && g.Parts() == 4, "120 frames of 4 parts");
    Check(std::fabs(g.FirstClock() + 6.0) < 1e-9 && std::fabs(g.LastClock() - (-6.0 + 119.0 / 60.0)) < 1e-9, "its clocks");
    std::vector<S1GhostWorld> w(4);
    Check(!g.Append(g.LastClock() + 0.005, 0.0f, w), "a frame closer than 1/60 s to the last is not recorded");
    std::vector<S1GhostWorld> three(3);
    Check(!g.Append(g.LastClock() + 1.0, 0.0f, three), "every frame has the same number of parts");
    Check(!g.Append(g.LastClock() + 1.0, 0.0f, {}), "a frame of no parts is not recorded");
    Check(g.Frames() == 120, "nothing was added");
}

void TestPlayback()
{
    const S1Ghost g = MakeRun(120, 4);
    std::vector<S1GhostWorld> w;
    float progress = -1.0f;
    Check(!g.Sample(-6.1, w), "nothing before the first frame");
    Check(!g.Sample(g.LastClock() + 0.01, w), "nothing after the last frame (the ghost is not drawn)");
    // A recorded frame exactly.
    const double at = -6.0 + 37.0 / 60.0;
    Check(g.Sample(at, w, &progress) && w.size() == 4, "a recorded frame");
    const float a = 0.37f;
    Check(w[2][12] == 100.0f * std::cos(a) + 2.0f && w[2][14] == 100.0f * std::sin(a) && w[2][0] == std::cos(a), "its values exactly");
    Check(progress == 0.001f * 37.0f, "its progress exactly");
    Check(g.Sample(g.FirstClock(), w) && g.Sample(g.LastClock(), w), "the first and the last frames");
    // Between two frames: interpolated.
    std::vector<S1GhostWorld> lo, hi;
    g.Sample(-6.0 + 10.0 / 60.0, lo);
    g.Sample(-6.0 + 11.0 / 60.0, hi);
    Check(g.Sample(-6.0 + 10.5 / 60.0, w, &progress), "between two frames");
    Check(std::fabs(w[1][12] - 0.5f * (lo[1][12] + hi[1][12])) < 1e-4f && std::fabs(progress - 0.0105f) < 1e-6f, "half way");
    Check(std::fabs(g.ProgressAt(-100.0) - 0.0f) < 1e-9f && std::fabs(g.ProgressAt(100.0) - 0.119f) < 1e-6f,
          "the progress before the first frame and after the last");
}

void Corrupt(const std::wstring& file, long at, int whence, const unsigned char* bytes, size_t n)
{
    FILE* f = nullptr;
    if (_wfopen_s(&f, file.c_str(), L"r+b") != 0 || !f) return;
    std::fseek(f, at, whence);
    std::fwrite(bytes, 1, n, f);
    std::fclose(f);
}

void TestRegeneration()
{
    const std::wstring dir = TempDir();
    const std::wstring file = s1attack::GhostFile(dir, 3), backup = file + L".bak";
    ContentTrack track;
    track.id = "test-track";
    track.sets.resize(1);
    auto& set = track.sets.front();
    set.file = dir + L"\\test.scrm";
    set.cars = {"other", "spare", "test-car"};
    std::ofstream(std::filesystem::path(set.file), std::ios::binary) << "first";
    S1Ghost run = MakeRun(8, 2);
    auto& h = run.header;
    h.trackBytes = 5;
    auto match = [&] { return CheckS1Recording(&track, h, h.carModel); };
    {
        auto special = h;
        special.carModel = s1car::kSpecialModel;
        special.carId = "bonus";
        set.s1SpecialCar = special.carId;
        Check(CheckS1Recording(&track, special, special.carModel) == S1Mismatch::None,
              "extra car at its original model index can play a ghost");
        Check(CheckS1Recording(&track, special, 1) == S1Mismatch::Car, "the second row is not a model ordinal");
        set.s1SpecialCar.clear();
        Check(CheckS1Recording(&track, special, special.carModel) == S1Mismatch::Car,
              "a pack without the extra body rejects the saved run");
    }
    Check(match() == S1Mismatch::None && run.Save(file, nullptr, &track), "matching file regardless of folder or case");
    bool ok = false;
    const auto first = s1file::ReadAll(file, ok);
    Check(ok && !first.empty(), "the original run is readable");
    h.trackBytes = 0;
    Check(!run.Save(file, nullptr, &track) && s1file::ReadAll(file, ok) == first && !std::filesystem::exists(backup),
          "incomplete new track metadata cannot displace the playable ghost");
    h.trackBytes = 5;
    track.id = "different";
    Check(match() == S1Mismatch::Track, "same name and size on another track");
    track.id = h.trackId;
    std::ofstream(std::filesystem::path(set.file), std::ios::binary) << "longer";
    Check(match() == S1Mismatch::Track && s1file::ReadAll(file, ok) == first && !std::filesystem::exists(backup),
          "inspection after regeneration leaves the old run in place");
    std::ofstream(std::filesystem::path(set.file), std::ios::binary) << "first";
    Check(match() == S1Mismatch::None, "restoring compatible content makes the old run usable again");
    std::ofstream(std::filesystem::path(set.file), std::ios::binary) << "longer";
    h.trackBytes = 6;
    Check(run.Save(file, nullptr, &track) && s1file::ReadAll(backup, ok) == first, "track change preserves original bytes");
    const auto second = s1file::ReadAll(file, ok);
    set.cars.pop_back();
    Check(match() == S1Mismatch::Car, "missing model slot");
    set.cars.push_back("changed");
    Check(match() == S1Mismatch::Car, "another car at the recorded model");
    h.carId = "changed";
    Check(run.Save(file, nullptr, &track) && s1file::ReadAll(backup + L".1", ok) == second &&
              s1file::ReadAll(backup, ok) == first, "a car change keeps both previous recordings");
    h.carModel = 0;
    h.carId = "other";
    S1Ghost latest;
    Check(run.Save(file, nullptr, &track) && latest.Load(file) && latest.header.carId == h.carId &&
              !std::filesystem::exists(backup + L".2"), "changing the player's car with compatible content replaces normally");
    DeleteFileW(file.c_str());
    DeleteFileW(backup.c_str());
    DeleteFileW((backup + L".1").c_str());
    DeleteFileW(set.file.c_str());
    RemoveDirectoryW(dir.c_str());
}

void TestFile()
{
    const std::wstring dir = TempDir();
    const std::wstring file = s1attack::GhostFile(dir, 3);
    const std::wstring name = L"\\s1_ghost_t3.s1gh";
    Check(file.size() > name.size() && file.substr(file.size() - name.size()) == name, "the track's ghost file name");
    Check(s1attack::GhostFile(dir, 12) != s1attack::GhostFile(dir, 6), "last reversed ghost is distinct");
    const S1Ghost g = MakeRun(600, 6);
    std::string err;
    S1Ghost manual = MakeRun(120, 6), readManual;
    manual.header.manual = true;
    const auto second = s1attack::GhostFile(dir, 2);
    Check(manual.Save(second, &err) && readManual.Load(second, &err) && readManual.header.manual &&
          readManual.header.carModel == manual.header.carModel, "manual ghost preserves its paint and model", err);
    std::filesystem::remove(second);
    Check(g.Save(file, &err), "saved", err);
    Check(g.savedBytes > 0 && g.savedBytes < 600u * 6u * 64u, "compressed", std::to_string(g.savedBytes));
    S1Ghost back;
    Check(back.Load(file, &err), "loaded", err);
    Check(back.Frames() == g.Frames() && back.Parts() == g.Parts(), "the same frames and parts");
    bool same = true;
    std::vector<S1GhostWorld> a, b;
    float pa = 0.0f, pb = 0.0f;
    for (int f = 0; f < 600 && same; ++f)
    {
        const double clock = -6.0 + f / 60.0;
        same = g.Sample(clock, a, &pa) && back.Sample(clock, b, &pb) && pa == pb &&
               std::memcmp(a.data(), b.data(), a.size() * sizeof(S1GhostWorld)) == 0;
    }
    Check(same, "every frame bit for bit");
    Check(back.header.track == 3 && back.header.trackId == "test-track" && back.header.trackFile == "TEST.scrm" &&
              back.header.trackBytes == 654321 && back.header.carId == "test-car" && back.header.carModel == 2 &&
              back.header.slot == s1attack::kSecondSlot && back.header.total == 47.25 && back.header.name == "ABC",
          "the header");
    S1GhostHeader h;
    Check(S1Ghost::ReadHeader(file, h, &err) && h.total == 47.25 && h.slot == s1attack::kSecondSlot, "the header alone", err);
    Check(S1Ghost::ReadHeader(file, h, &err, true), "the header with the whole file checked", err);
    // Refusals.
    const std::wstring spoilt = dir + L"\\spoilt.s1gh";
    const std::wstring backup = spoilt + L".bak";
    auto fresh = [&]() { CopyFileW(file.c_str(), spoilt.c_str(), FALSE); };
    fresh();
    Corrupt(spoilt, 0, SEEK_SET, reinterpret_cast<const unsigned char*>("XXXX"), 4);
    Check(!back.Load(spoilt, &err) && err == "not a ghost file", "another format is refused", err);
    fresh();
    const unsigned char two[4] = {2, 0, 0, 0};
    Corrupt(spoilt, 8, SEEK_SET, two, 4);
    Check(!back.Load(spoilt, &err) && err.find("version 2") != std::string::npos, "another version is refused", err);
    Check(!S1Ghost::ReadHeader(spoilt, h, &err) && err.find("version") != std::string::npos, "... by its header too", err);
    bool read = false;
    const auto future = s1file::ReadAll(spoilt, read);
    Check(read && !g.Save(spoilt) && s1file::ReadAll(spoilt, read) == future && !std::filesystem::exists(backup),
          "saving leaves the newer ghost untouched");
    fresh();
    const unsigned char bad[4] = {0x7F, 0x5A, 0xA5, 0x13};
    Corrupt(spoilt, -12, SEEK_END, bad, 4);
    Check(!back.Load(spoilt, &err) && err.find("damaged") != std::string::npos, "damaged data are refused", err);
    Check(S1Ghost::ReadHeader(spoilt, h, &err), "... the header alone still reads (VIEW checks it fully)");
    Check(!S1Ghost::ReadHeader(spoilt, h, &err, true), "... the full check refuses it");
    const auto damaged = s1file::ReadAll(spoilt, read);
    Check(read && g.Save(spoilt) && back.Load(spoilt) && s1file::ReadAll(backup, read) == damaged,
          "a replacement preserves the damaged payload even with a readable header");
    Check(g.Save(spoilt) && !std::filesystem::exists(backup + L".1"), "ordinary saves make no further backups");
    std::filesystem::resize_file(spoilt, 0);
    Check(!back.Load(spoilt) && back.Empty() && g.Save(spoilt) && back.Load(spoilt) &&
              std::filesystem::exists(backup + L".1") && std::filesystem::file_size(backup + L".1") == 0 &&
              s1file::ReadAll(backup, read) == damaged,
          "the empty ghost is kept separately from the previous backup");
    DeleteFileW((backup + L".1").c_str());
    DeleteFileW(backup.c_str());
    {
        // Truncated.
        S1Ghost tmp;
        bool ok = false;
        FILE* f = nullptr;
        std::vector<uint8_t> all;
        if (_wfopen_s(&f, file.c_str(), L"rb") == 0 && f)
        {
            std::fseek(f, 0, SEEK_END);
            all.resize(size_t(std::ftell(f)));
            std::fseek(f, 0, SEEK_SET);
            ok = std::fread(all.data(), 1, all.size(), f) == all.size();
            std::fclose(f);
        }
        if (ok && _wfopen_s(&f, spoilt.c_str(), L"wb") == 0 && f)
        {
            std::fwrite(all.data(), 1, all.size() / 2, f);
            std::fclose(f);
        }
        Check(!tmp.Load(spoilt, &err) && err.find("damaged") != std::string::npos, "a truncated file is refused", err);
    }
    fresh();
    // A header that lies: another track number beyond 1..12, a slot off the grid.
    const unsigned char invalidLayout[4] = {13, 0, 0, 0};
    Corrupt(spoilt, 16, SEEK_SET, invalidLayout, 4);
    Check(!back.Load(spoilt, &err) && err.find("damaged") != std::string::npos, "a track beyond 1..12 is refused", err);
    fresh();
    const unsigned char forty[4] = {40, 0, 0, 0};
    Corrupt(spoilt, 24, SEEK_SET, forty, 4);
    Check(!back.Load(spoilt, &err), "a grid slot off the grid is refused", err);
    DeleteFileW(spoilt.c_str());
    Check(!back.Load(spoilt, &err) && err == "no ghost file", "a missing file", err);
    Check(back.Empty(), "a refused file leaves no ghost");
    S1Ghost none;
    Check(!none.Save(spoilt, &err), "nothing recorded: nothing saved", err);
    Check(g.Save(spoilt) && back.Load(spoilt) && !std::filesystem::exists(backup), "a missing ghost starts fresh");
    HANDLE lock = CreateFileW(spoilt.c_str(), GENERIC_READ, FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
    Check(lock != INVALID_HANDLE_VALUE && !g.Save(spoilt), "an unreadable ghost cannot be replaced");
    if (lock != INVALID_HANDLE_VALUE) CloseHandle(lock);
    Check(back.Load(spoilt) && !std::filesystem::exists(backup), "the unreadable ghost stayed in place");
    DeleteFileW(spoilt.c_str());
    DeleteFileW(file.c_str());
    RemoveDirectoryW(dir.c_str());
}

void TestRun()
{
    // Without a ghost: alone from place 9, the BEST LAP clock at 0 (measured).
    S1GhostHeader g;
    S1AttackPlan p = S1AttackSetUp(false, g);
    Check(!p.ghost && p.playerSlot == s1attack::kFirstSlot && p.playerSlot == 8 && p.lapToBeat == 0.0, "no ghost: place 9, 0");
    // With a ghost from place 9: the run from place 10, the clock at the ghost's time; and the other way round.
    g.slot = 8;
    g.total = 39.5;
    p = S1AttackSetUp(true, g);
    Check(p.ghost && p.ghostSlot == 8 && p.playerSlot == 9 && p.lapToBeat == 39.5, "a ghost from place 9: the run from place 10");
    g.slot = p.playerSlot;
    g.total = 37.25;
    p = S1AttackSetUp(true, g);
    Check(p.ghostSlot == 9 && p.playerSlot == 8, "a ghost from place 10: the run from place 9");
    Check(p.ghost && p.lapToBeat == g.total, "the faster second run supplies the next target");
    const auto fresh = S1AttackSetUp(false, g);
    Check(!fresh.ghost && fresh.lapToBeat == 0.0 && fresh.playerSlot == 8, "NEW starts alone after two kept runs");
    // Kept runs alternate: a run kept from place 10 becomes the ghost there, the next run from place 9.
    g.slot = p.playerSlot;
    Check(S1AttackSetUp(true, g).playerSlot == 9, "the two recordings alternate between the last two places");
    // Beaten or not.
    Check(S1AttackBeats(true, 40.0, false, 0.0), "a finished run without a ghost beats it");
    Check(S1AttackBeats(true, 39.0, true, 39.5), "a faster run beats the ghost");
    Check(!S1AttackBeats(true, 39.5, true, 39.5), "an equal time does not");
    Check(!S1AttackBeats(true, 41.0, true, 39.5), "a slower one does not");
    Check(!S1AttackBeats(false, 20.0, true, 39.5) && !S1AttackBeats(false, 0.0, false, 0.0), "a run out of time or left never does");
    // The end texts (invented words in GAME.TXT's places).
    std::vector<std::string> words(25);
    for (size_t i = 0; i < words.size(); ++i) words[i] = "W" + std::to_string(i);
    std::vector<S1EndLine> l = S1AttackEndLines(words, true, true);
    Check(l.size() == 1 && l[0].text == "W14" && l[0].y == s1attack::kEndY, "beaten: GAME.TXT 14 (YOU MADE IT!) at 180");
    l = S1AttackEndLines(words, true, false);
    Check(l.size() == 1 && l[0].text == "W13" && l[0].y == s1attack::kEndY, "slower: GAME.TXT 13 (TRY AGAIN)");
    l = S1AttackEndLines(words, false, false);
    Check(l.size() == 1 && l[0].text == "W22", "out of time: TIME OVER (GAME.TXT 22)");
    Check(S1AttackEndLines(std::vector<std::string>(5), true, true).empty(), "a text without the line: nothing");
    // POSITION against the ghost.
    Check(S1AttackPosition(true, 0.6f, 0.5f) == 2 && S1AttackPosition(true, 0.4f, 0.5f) == 1, "2 while the ghost leads");
    Check(S1AttackPosition(false, 0.9f, 0.1f) == 1, "alone: 1");
    // The BEST LAP clock at 0 (no ghost): no lap takes it (measured); at a ghost's time a faster lap does.
    S1RaceClocks c;
    c.Start(0.0, 1);
    c.Line(5.0);
    c.Line(45.0);
    Check(c.LapToBeat() == 0.0 && c.Finished() && c.FinishTotal() == 40.0, "the clock at 0 stays at 0");
    S1RaceClocks d;
    d.Start(39.5, 1);
    d.Line(5.0);
    d.Line(43.0);
    Check(d.LapToBeat() == 38.0, "a faster lap than the ghost's takes the clock");
}
} // namespace

int main()
{
    TestRecording();
    TestPlayback();
    TestFile();
    TestRegeneration();
    TestRun();
    std::printf("S1 time attack: %d checks, %d failed\n", g_checks, g_failed);
    return g_failed ? 1 : 0;
}
