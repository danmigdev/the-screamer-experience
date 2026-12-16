#include "GenerationProgress.h"

#include <algorithm>
#include <fstream>
#include <iterator>

namespace Generation
{
namespace fs = std::filesystem;
namespace
{
// Read just the worker's startup announcement, never paths, hashes or other log text.
std::string GpuAnnouncement(const fs::path& log)
{
    std::ifstream input(log);
    char buffer[512];
    for (int i = 0; i < 32 && input.getline(buffer, sizeof(buffer)) && !input.eof(); ++i)
    {
        std::string line(buffer);
        if (line.find("Generation GPU: ") == 0 && line.find(" (Vulkan ") != std::string::npos && line.back() == ')')
            return line;
    }
    return {};
}

// The worker opens each log before launch and writes the import report on success. The
// weights reflect the measured export and image batches. Only observed work moves the bar.
struct Stage
{
    const char* key;
    const char* title;
    int start;
    int end;
};
constexpr Stage kStages[] = {
    {"export", "Building the track", 14, 61},
    {"hd", "Preparing HD textures", 61, 77},
    {"cockpit", "Building the cockpit", 77, 79},
    {"drive", "Preparing driving data", 79, 80},
    {"frontend", "Preparing menus", 80, 86},
    {"cameras", "Preparing cameras", 86, 87},
    {"hud", "Preparing race displays", 87, 89},
};

int Images(const fs::path& directory)
{
    int count = 0;
    for (const auto& file : fs::directory_iterator(directory))
        if (file.path().extension() == ".png" && file.is_regular_file() && file.file_size()) ++count;
    return count;
}

void CountBatch(const fs::path& temp, const std::string& stage, Progress& result, int end)
{
    // The pinned HD worker processes colour and mask as two serial batches.
    // The menu and HUD workers each prepare one input/output pair.
    const bool hd = stage == "hd";
    for (const auto& entry : fs::directory_iterator(temp))
    {
        const auto& dir = entry.path();
        if (dir.filename().wstring().find(hd ? L"schd_" : L"tse_s1fe_") != 0 || !entry.is_directory()) continue;
        const int done = hd ? Images(dir / "rgb_up") + Images(dir / "mask_up") : Images(dir / "out");
        const int total = hd ? Images(dir / "rgb") + Images(dir / "mask") : Images(dir / "in");
        if (total && done <= total)
        {
            result.detail += "  |  " + std::to_string(done) + "/" + std::to_string(total) + " images";
            // Reserve the final point for the stage's own validation.
            result.percent += (end - result.percent - 1) * done / total;
        }
        break;
    }
}

Progress Observe(const fs::path& work, const fs::path& temp)
{
    const auto logs = work / "logs";
    // The transaction publishes each extracted directory by rename, leaving partials hidden.
    constexpr int inputs = 9; // s1_generate.load_recipe requires nine input archives.
    int archives = 0;
    for (const auto& entry : fs::directory_iterator(work / "extract"))
        if (entry.is_directory() && entry.path().filename().native().front() != '.' && archives < inputs) ++archives;
    Progress result{"Extracting game files", std::to_string(archives) + "/" + std::to_string(inputs) + " archives",
                    5 + archives};
    for (size_t i = 0; i < std::size(kStages); ++i)
    {
        const auto& stage = kStages[i];
        const std::string key = stage.key;
        if (!fs::is_regular_file(logs / (key + ".log"))) break;
        result = {stage.title, "Stage " + std::to_string(i + 1) + "/" + std::to_string(std::size(kStages)), stage.start};
        const auto report = logs / (key + "_imports.json");
        if (!fs::is_regular_file(report) || !fs::file_size(report))
        {
            if (fs::is_regular_file(logs / ("upscale_" + key + "_0.log")))
                CountBatch(temp, key, result, stage.end);
            return result;
        }
        result.percent = stage.end;
        if (i + 1 == std::size(kStages)) result.stage = "Checking generated files";
    }
    return result;
}
} // namespace

Observer::Observer(const fs::path& attempt, bool gpu) : attempt_(attempt), gpu_(gpu) {}

Progress Observer::Read()
{
    try
    {
        if (gpu_ && current_.gpu.empty()) current_.gpu = GpuAnnouncement(attempt_ / "generation.log");
        if (work_.empty())
            for (const auto& entry : fs::directory_iterator(attempt_))
                if (entry.path().filename().wstring().find(L".content.generate-") == 0 && entry.is_directory())
                {
                    work_ = entry.path();
                    break;
                }
        if (work_.empty()) return current_;
        auto next = Observe(work_, attempt_ / "temp");
        if (next.percent < current_.percent) return current_;
        // Estimate from observed throughput. Polling while a batch is idle must not move its ETA.
        if (next.percent == current_.percent && next.detail == lastEstimateFor_) return current_;
        const double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - start_).count();
        if (next.percent >= kStages[0].start)
        {
            lastEstimateFor_ = next.detail;
            // Extraction alone is much faster per unit than conversion. Use the first-run
            // measurement until the first conversion completes, then this machine's rate.
            const int seconds = next.percent < kStages[0].end ? 215 :
                                int(elapsed * (100 - next.percent) / (next.percent - 5));
            next.detail += "  |  About " + (seconds >= 60 ? std::to_string((seconds + 30) / 60) + " min"
                                                        : std::to_string(std::max(1, seconds)) + " sec") + " left";
        }
        else next.detail += "  |  Estimating time remaining";
        next.gpu = current_.gpu;
        current_ = next;
    }
    catch (const fs::filesystem_error&)
    {
        // A temporary batch may disappear between listing it and counting its files.
    }
    return current_;
}
} // namespace Generation
