// Simulate the worker's directory transactions with invented files. No worker, network or GPU.
#include "GenerationProgress.h"

#include <windows.h>
#include <cstdio>
#include <fstream>

namespace fs = std::filesystem;

int main()
{
    const auto attempt = fs::temp_directory_path() / (L"TSE progress " + std::to_wstring(GetCurrentProcessId()));
    if (!fs::create_directory(attempt)) return 1;
    struct Cleanup
    {
        fs::path dir;
        ~Cleanup() { std::error_code ec; fs::remove_all(dir, ec); }
    } cleanup{attempt};

    Generation::Observer observer(attempt, true);
    auto check = [&](int percent, const char* text) {
        const auto result = observer.Read();
        if (result.percent == percent && result.detail.find(text) != std::string::npos) return true;
        std::printf("Expected %d and %s, got %d %s %s\n", percent, text, result.percent,
                    result.stage.c_str(), result.detail.c_str());
        return false;
    };
    auto write = [](const fs::path& path) { std::ofstream(path) << "sample"; };
    const auto work = attempt / ".content.generate-example", logs = work / "logs", inputs = work / "extract";
    fs::create_directories(attempt / ".other.generate-example/extract/ignored");
    if (!check(5, "Estimating")) return 1;
    const auto log = attempt / "generation.log";
    std::ofstream(log) << "Edition warning: test\nGeneration GPU: Test adapter (Vulkan ";
    if (!observer.Read().gpu.empty()) return 1;
    std::ofstream(log, std::ios::app) << "2)\nprivate worker details\n";
    const std::string announcement = "Generation GPU: Test adapter (Vulkan 2)";
    if (observer.Read().gpu != announcement || !Generation::Observer(attempt).Read().gpu.empty()) return 1;
    fs::remove(log);
    fs::create_directories(inputs / ".sample.extract-partial");
    fs::create_directory(logs);
    write(inputs / ".sample.lock");
    if (!check(5, "0/31 archives")) return 1;
    fs::rename(inputs / ".sample.extract-partial", inputs / "sample");
    if (!check(5, "1/31 archives")) return 1;
    for (int i = 2; i <= 31; ++i) fs::create_directory(inputs / ("sample" + std::to_string(i)));
    if (!check(14, "31/31 archives") || !check(14, "Estimating")) return 1;

    const auto first = logs / "MAP1", second = logs / "MAP2";
    fs::create_directory(first);
    fs::create_directory(second);
    write(first / "export.log");
    write(second / "export.log");
    if (!check(14, "Track 1 geometry") || !check(14, "Track 2 geometry") ||
        !check(14, "Estimating") || observer.Read().gpu != announcement) return 1;
    // The second track finishes exporting first. Only the completed report earns its points.
    write(second / "export_imports.json");
    write(second / "sky.log");
    if (!check(21, "Track 2 sky")) return 1;
    write(second / "sky_imports.json");
    write(second / "cockpit.log");
    write(second / "cockpit_imports.json");
    write(second / "hd.log");
    if (!check(22, "Track 2 HD textures") || !check(22, "About ")) return 1;
    const auto stable = observer.Read().detail;
    if (observer.Read().detail != stable) return 1;
    const auto hd = attempt / "temp/schd_example";
    for (const auto* name : {"rgb", "mask", "rgb_up", "mask_up"}) fs::create_directories(hd / name);
    write(hd / "rgb/example.png");
    write(hd / "mask/example.png");
    write(hd / "rgb_up/other.txt");
    write(second / "upscale_hd_0.log");
    if (!check(22, "0/2 images")) return 1;
    write(hd / "rgb_up/example.png");
    if (!check(23, "1/2 images")) return 1;
    write(hd / "mask_up/example.png");
    if (!check(24, "2/2 images")) return 1;
    // Two open HD logs still share just one inference batch.
    write(first / "export_imports.json");
    write(first / "sky.log");
    write(first / "sky_imports.json");
    write(first / "cockpit.log");
    write(first / "cockpit_imports.json");
    write(first / "hd.log");
    write(first / "upscale_hd_0.log");
    if (!check(32, "2/2 images")) return 1;
    fs::remove_all(hd);
    if (!check(32, "2/2 images")) return 1;

    auto finish = [&](const fs::path& track, const std::string& stage) {
        write(track / (stage + ".log"));
        write(track / (stage + "_imports.json"));
    };
    write(second / "hd_imports.json");
    write(second / "mirrors.log");
    if (observer.Read().detail.find("exterior mirrors") == std::string::npos) return 1;
    write(second / "mirrors_imports.json");
    for (const char* stage : {"drive", "scenery", "cameras"}) finish(second, stage);
    write(second / "hud.log");
    write(second / "upscale_hud_0.log");
    const auto hud = attempt / "temp/tse_s1fe_hud";
    fs::create_directories(hud / "in");
    fs::create_directory(hud / "out");
    write(hud / "in/example.png");
    if (!check(33, "Track 2 race display") || !check(33, "0/1 images")) return 1;
    write(hud / "out/example.png");
    if (!check(33, "1/1 images")) return 1;
    fs::remove_all(hud);
    write(second / "hud_imports.json");
    write(second / "props.log");
    write(second / "upscale_props_0.log");
    for (const auto* name : {"rgb", "mask", "rgb_up", "mask_up"}) fs::create_directories(hd / name);
    write(hd / "rgb/example.png");
    if (!check(33, "Track 2 race props") || !check(33, "0/12 layouts ready") || !check(33, "0/1 images")) return 1;
    write(second / "props_imports.json");
    if (!check(33, "1/12 layouts ready")) return 1;
    write(first / "hd_imports.json");
    for (const char* stage : {"mirrors", "drive", "scenery", "cameras", "hud", "props"}) finish(first, stage);
    if (!check(37, "2/12 layouts ready")) return 1;
    for (int n = 3; n <= 6; ++n)
    {
        const auto track = logs / ("MAP" + std::to_string(n));
        fs::create_directory(track);
        for (const char* stage : {"export", "sky", "cockpit", "hd", "mirrors", "drive", "scenery", "cameras", "hud", "props"}) finish(track, stage);
    }
    if (!check(83, "6/12 layouts ready")) return 1;
    for (int n = 1; n <= 6; ++n)
    {
        const auto layout = logs / ("MAP" + std::to_string(n) + "I");
        fs::create_directory(layout);
        for (const char* stage : {"reverse", "drive", "cameras"}) finish(layout, stage);
    }
    if (!check(86, "12/12 layouts ready")) return 1;
    write(logs / "frontend.log");
    write(logs / "upscale_frontend_0.log");
    const auto menu = attempt / "temp/tse_s1fe_example";
    fs::create_directories(menu / "in");
    fs::create_directory(menu / "out");
    write(menu / "in/example.png");
    if (!check(86, "0/1 images") || observer.Read().stage != "Preparing menus") return 1;
    write(menu / "out/example.png");
    if (!check(88, "1/1 images")) return 1;
    write(logs / "frontend_imports.json");
    if (!check(89, "12/12 layouts ready") || observer.Read().stage != "Checking generated files") return 1;
    fs::remove_all(work);
    if (!check(89, "12/12 layouts ready")) return 1;
    std::puts("Generation progress checks passed");
    return 0;
}
