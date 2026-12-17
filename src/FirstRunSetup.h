#pragma once

#include "Common.h"
#include "Installation.h"
#include "S1Originals.h"

#include <atomic>
#include <future>

class Frontend;

struct SetupReport
{
    enum class Phase { Search, Browse, Retry, Result, Confirm, Saved, SaveFailed, PickerFailed,
                       PythonDownload, PythonReady, PythonFailed, UpscalerDownload, UpscalerReady,
                       UpscalerFailed, CpuReady, QualitySaveFailed };
    Phase phase = Phase::Search;
    OriginalCheck check;
    std::filesystem::path source, destination;
    SetupCd cd;
    bool pickingCd = false, pickedCd = false;
    std::string cdError;
    void ChooseCd(const std::filesystem::path& file);
    bool existing = false, changingSource = false, nvidia = false;
    size_t downloaded = 0;
    bool cancelDownload = false;
    std::string downloadError;

    bool Downloading() const { return phase == Phase::PythonDownload || phase == Phase::UpscalerDownload; }
    void BeginDownload(Phase download)
    {
        phase = download;
        downloaded = 0;
        cancelDownload = false;
        downloadError.clear();
    }
    bool CanRequestInstall() const
    {
        return phase == Phase::Result && check.status == OriginalStatus::Verified &&
               !source.empty() && !destination.empty();
    }
    bool NeedsConfirmation() const { return existing || changingSource; }
    bool CanPickAndInstall() const
    {
        return phase == Phase::Result && !check.CanTry() && !existing && !destination.empty();
    }
    bool CanGenerate() const { return phase == Phase::CpuReady || phase == Phase::UpscalerReady; }
    size_t DownloadBytes() const;
    bool CanChooseQuality() const
    {
        return phase == Phase::PythonReady || phase == Phase::UpscalerReady || phase == Phase::UpscalerFailed ||
               phase == Phase::CpuReady || phase == Phase::QualitySaveFailed;
    }
    bool Busy() const { return pickingCd || phase == Phase::Search || phase == Phase::Browse || phase == Phase::Retry || Downloading(); }
    std::string Heading() const;
    std::string Advice() const;
};

// Each candidate can be the game folder itself or the parent used by a GOG installation.
SetupReport CheckSetupFolders(const std::vector<std::filesystem::path>& folders,
                              const std::function<void(size_t, size_t)>& progress = {});

// The CPU-only progress process waits for this engine to release the GPU before starting work.
bool StartGenerationSetup(const SetupReport& report, LUID adapter, bool autoStart);

// The menu thread keeps pumping messages while the shell picker or the file check runs.
class SetupJob
{
public:
    // Closing the window also cancels a download before the future joins.
    ~SetupJob() { cancel_ = true; }
    void Update(Frontend& fe, HWND owner, bool nvidia);

private:
    std::atomic<size_t> checked_{0};
    std::atomic<bool> cancel_{false};
    std::future<SetupReport> result_; // joined before the progress counter is destroyed
};
