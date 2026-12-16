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
    if (!check(5, "0/9 archives")) return 1;
    fs::rename(inputs / ".sample.extract-partial", inputs / "sample");
    if (!check(6, "1/9 archives")) return 1;

    write(logs / "export.log");
    if (!check(14, "Stage 1/7") || !check(14, "min left") || observer.Read().gpu != announcement) return 1;
    write(logs / "export_imports.json");
    write(logs / "hd.log");
    if (!check(61, "Stage 2/7")) return 1;
    const auto hd = attempt / "temp/schd_example";
    for (const auto* name : {"rgb", "mask", "rgb_up", "mask_up"}) fs::create_directories(hd / name);
    write(hd / "rgb/example.png");
    write(hd / "mask/example.png");
    write(hd / "rgb_up/other.txt");
    write(logs / "upscale_hd_0.log");
    if (!check(61, "0/2 images")) return 1;
    write(hd / "rgb_up/example.png");
    if (!check(68, "1/2 images")) return 1;
    write(hd / "mask_up/example.png");
    if (!check(76, "2/2 images")) return 1;
    fs::remove_all(hd);
    if (!check(76, "2/2 images")) return 1;

    write(logs / "hd_imports.json");
    for (std::string stage : {"cockpit", "drive"})
    {
        write(logs / (stage + ".log"));
        write(logs / (stage + "_imports.json"));
    }
    write(logs / "frontend.log");
    write(logs / "upscale_frontend_0.log");
    const auto menu = attempt / "temp/tse_s1fe_example";
    fs::create_directories(menu / "in");
    fs::create_directory(menu / "out");
    write(menu / "in/example.png");
    if (!check(80, "0/1 images")) return 1;
    write(menu / "out/example.png");
    if (!check(85, "1/1 images")) return 1;
    write(logs / "frontend_imports.json");
    write(logs / "cameras.log");
    if (!check(86, "Stage 6/7")) return 1;
    write(logs / "cameras_imports.json");
    write(logs / "hud.log");
    if (!check(87, "Stage 7/7")) return 1;
    write(logs / "hud_imports.json");
    if (!check(89, "Stage 7/7") || observer.Read().stage != "Checking generated files") return 1;
    fs::remove_all(work);
    if (!check(89, "Stage 7/7")) return 1;
    std::puts("Generation progress checks passed");
    return 0;
}
