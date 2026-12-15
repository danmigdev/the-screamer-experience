#pragma once

#include "Common.h"
#include "S1Originals.h"

#include <atomic>
#include <future>

class Frontend;

struct SetupReport
{
    enum class Phase { Search, Browse, Retry, Result, Confirm, Saved, SaveFailed, PickerFailed };
    Phase phase = Phase::Search;
    OriginalCheck check;
    std::filesystem::path source, destination;
    bool existing = false;

    bool Busy() const { return phase == Phase::Search || phase == Phase::Browse || phase == Phase::Retry; }
    std::string Heading() const;
    std::string Advice() const;
};

// Each candidate can be the game folder itself or the parent used by a GOG installation.
SetupReport CheckSetupFolders(const std::vector<std::filesystem::path>& folders,
                              const std::function<void(size_t, size_t)>& progress = {});

// The menu thread keeps pumping messages while the shell picker or the file check runs.
class SetupJob
{
public:
    void Update(Frontend& fe, HWND owner);

private:
    std::atomic<size_t> checked_{0};
    std::future<SetupReport> result_; // joined before the progress counter is destroyed
};
