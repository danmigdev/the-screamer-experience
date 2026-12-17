#pragma once

#include <chrono>
#include <filesystem>
#include <string>

namespace Generation
{
struct Progress
{
    std::string stage;
    std::string detail;
    int percent = 0;
    std::string gpu;
};

// Each observer follows one private attempt. Only the installer decides whether it succeeded.
class Observer
{
public:
    explicit Observer(const std::filesystem::path& attempt, bool gpu = false);
    Progress Read();

private:
    std::filesystem::path attempt_, work_;
    bool gpu_;
    std::chrono::steady_clock::time_point start_;
    int initialPercent_ = -1;
    std::string estimate_ = "Estimating time remaining";
    Progress current_{"Checking game files", "Estimating time remaining", 5};
};
} // namespace Generation
