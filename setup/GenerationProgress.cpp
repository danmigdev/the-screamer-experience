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

// Each circuit uses a shared graphics archive and one data archive per direction.
constexpr int kTracks = 6;
constexpr int kInputs = 7 + 4 * kTracks;
constexpr int kConversionStart = 14;

// Each worker opens its stage log before launch and writes its import report on success.
// Average the measured weights across tracks so completion order and worker count do not matter.
struct Stage
{
    const char* key;
    const char* title;
    int weight;
};
constexpr Stage kTrackStages[] = {
    {"export", "geometry", 46},
    {"sky", "sky", 1},
    {"cockpit", "cockpit", 1},
    {"hd", "HD textures", 16},
    {"mirrors", "exterior mirrors", 0},
    {"drive", "driving data", 1},
    {"scenery", "moving scenery", 1},
    {"cameras", "cameras", 1},
    {"hud", "race display", 1},
    {"props", "race props", 1},
};
constexpr Stage kReverseStages[] = {
    {"reverse", "reverse layout", 1},
    {"drive", "reverse driving data", 1},
    {"cameras", "reverse cameras", 1},
};
constexpr int kMenuWeight = 3;

int Images(const fs::path& directory)
{
    int count = 0;
    for (const auto& file : fs::directory_iterator(directory))
        if (file.path().extension() == ".png" && file.is_regular_file() && file.file_size()) ++count;
    return count;
}

int CountBatch(const fs::path& temp, bool hd, std::string& detail, int weight)
{
    // The track and prop HD workers process colour and mask as two serial batches.
    // The menu and HUD workers each prepare one input/output pair.
    if (!fs::is_directory(temp)) return 0;
    for (const auto& entry : fs::directory_iterator(temp))
    {
        const auto& dir = entry.path();
        if (dir.filename().wstring().find(hd ? L"schd_" : L"tse_s1fe_") != 0 || !entry.is_directory()) continue;
        const int done = hd ? Images(dir / "rgb_up") + Images(dir / "mask_up") : Images(dir / "out");
        const int total = hd ? Images(dir / "rgb") + Images(dir / "mask") : Images(dir / "in");
        if (total && done <= total)
        {
            detail += "  |  " + std::to_string(done) + "/" + std::to_string(total) + " images";
            // Reserve the final point for the stage's own validation.
            return (weight - 1) * done / total;
        }
        break;
    }
    return 0;
}

bool Complete(const fs::path& logs, const std::string& key)
{
    const auto report = logs / (key + "_imports.json");
    return fs::is_regular_file(report) && fs::file_size(report);
}

Progress Observe(const fs::path& work, const fs::path& temp)
{
    const auto logs = work / "logs";
    int ready = 0, points = 0;
    std::string activity;
    bool started = false, countedHd = false, countedHud = false;
    for (int n = 1; n <= kTracks; ++n)
    {
        const auto inspect = [&](const fs::path& track, const auto& stages) {
            size_t finished = 0;
            for (const auto& stage : stages)
            {
                const std::string key = stage.key;
                if (!fs::is_regular_file(track / (key + ".log"))) break;
                started = true;
                if (Complete(track, key))
                {
                    points += stage.weight;
                    ++finished;
                    continue;
                }
                activity += "  |  Track " + std::to_string(n) + " " + stage.title;
                // Inference is serialized. The shared temporary batch may still be visible
                // while a previous job is finishing its own validation.
                const bool hd = key == "hd" || key == "props";
                if ((hd || key == "hud") && fs::is_regular_file(track / ("upscale_" + key + "_0.log")))
                {
                    bool& counted = hd ? countedHd : countedHud;
                    if (!counted) points += CountBatch(temp, hd, activity, stage.weight);
                    counted = true;
                }
                break;
            }
            if (finished == std::size(stages)) ++ready;
        };
        const auto stem = "MAP" + std::to_string(n);
        inspect(logs / stem, kTrackStages);
        inspect(logs / (stem + "I"), kReverseStages);
    }
    if (!started)
    {
        // The transaction publishes each extracted directory by rename, leaving partials hidden.
        int archives = 0;
        for (const auto& entry : fs::directory_iterator(work / "extract"))
            if (entry.is_directory() && entry.path().filename().native().front() != '.' && archives < kInputs) ++archives;
        return {"Extracting game files", std::to_string(archives) + "/" + std::to_string(kInputs) + " archives",
                5 + (kConversionStart - 5) * archives / kInputs};
    }
    Progress result{"Preparing tracks", std::to_string(ready) + "/" + std::to_string(2 * kTracks) + " layouts ready" + activity,
                    kConversionStart + points / kTracks};
    if (ready != 2 * kTracks || !fs::is_regular_file(logs / "frontend.log")) return result;
    result.stage = "Preparing menus";
    if (Complete(logs, "frontend"))
    {
        result.percent += kMenuWeight;
        result.stage = "Checking generated files";
    }
    else if (fs::is_regular_file(logs / "upscale_frontend_0.log"))
        result.percent += CountBatch(temp, false, result.detail, kMenuWeight);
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
        // Extraction is much faster per point. Time only conversion, and wait for measured
        // progress before estimating. Polling an idle batch must not change its ETA.
        if (next.percent >= kConversionStart && initialPercent_ < 0)
        {
            initialPercent_ = next.percent;
            start_ = std::chrono::steady_clock::now();
        }
        else if (initialPercent_ >= 0 && next.percent > current_.percent)
        {
            const double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - start_).count();
            const int seconds = int(elapsed * (100 - next.percent) / (next.percent - initialPercent_));
            estimate_ = "About " + (seconds >= 60 ? std::to_string((seconds + 30) / 60) + " min"
                                                   : std::to_string(std::max(1, seconds)) + " sec") + " left";
        }
        next.detail += "  |  " + estimate_;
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
