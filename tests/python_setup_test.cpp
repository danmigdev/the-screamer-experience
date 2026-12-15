// Exercise the downloader's size and digest checks on invented local files. No interpreter or network.
#include "PythonSetup.h"
#include <windows.h>
#include <cstdio>
#include <fstream>
#include <stdexcept>

namespace fs = std::filesystem;

int main()
{
    const auto dir = fs::temp_directory_path() / (L"TSE Python test " + std::to_wstring(GetCurrentProcessId()));
    if (!fs::create_directory(dir)) return 1;
    struct Cleanup
    {
        fs::path dir;
        ~Cleanup() { std::error_code ec; fs::remove_all(dir, ec); }
    } cleanup{dir};

    const PythonSetup::Resource sample{"sample", L"https://example.invalid/packages/test.whl", 3,
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"}; // SHA-256 of abc
    auto rejected = [&](const char* reason) {
        try { PythonSetup::FetchVerified(sample, dir); }
        catch (const std::runtime_error& e) { return std::string(e.what()).find(reason) != std::string::npos; }
        return false;
    };
    if (!rejected("Missing")) return 1;
    const auto path = dir / "test.whl";
    std::ofstream(path, std::ios::binary) << "ab";
    if (!rejected("size mismatch")) return 1;
    std::ofstream(path, std::ios::binary) << "abcd";
    if (!rejected("size mismatch")) return 1;
    std::ofstream(path, std::ios::binary) << "abd";
    if (!rejected("SHA-256 mismatch")) return 1;
    std::ofstream(path, std::ios::binary) << "abc";
    const auto valid = PythonSetup::FetchVerified(sample, dir);
    if (std::string(valid.begin(), valid.end()) != "abc") return 1;
    std::puts("Python archives: missing, truncated, oversized, changed and valid checks passed");
    return 0;
}
