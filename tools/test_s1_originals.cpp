// Native setup preflight, using only invented archives and identities.
#include "S1Originals.h"
#include "Common.h"

#include <fstream>

namespace
{
namespace fs = std::filesystem;
int checks = 0, failures = 0;

void Check(bool ok, const char* message)
{
    ++checks;
    if (!ok) { ++failures; std::printf("FAIL: %s\n", message); }
}

void Word(std::string& data, uint32_t value)
{
    data.append(reinterpret_cast<const char*>(&value), 4);
}

std::string Entry(std::string name, uint32_t offset = 0, uint32_t flags = 0)
{
    name.resize(16);
    for (char& c : name) c ^= 0x3a;
    for (uint32_t value : {offset, 8u, 8u, flags}) Word(name, value);
    return name;
}

std::string Archive(const std::string& directory)
{
    std::string data = "Example!" + directory;
    Word(data, uint32_t(directory.size()));
    return data;
}

void Write(const fs::path& path, const std::string& bytes)
{
    std::ofstream out(path, std::ios::binary);
    if (!(out << bytes)) throw std::runtime_error("Cannot write the test archive");
}
} // namespace

int main()
{
    const auto root = fs::temp_directory_path() / ("tse originals " + std::to_string(GetCurrentProcessId()));
    if (!fs::create_directory(root)) return 1;
    const auto valid = Archive(Entry("ITEM.TXT"));
    // SHA256 of the synthetic archive above, computed independently.
    const char* hash = "e8af7c22282d8767d1d5dd5c0b3fdabae37ddd13eb6ae928a1088ee63c03bd3e";
    const std::vector<OriginalArchive> inputs = {{"One/A.DAT", valid.size(), hash}, {"Two/B.DAT", valid.size(), hash}};
    const auto first = root / inputs[0].path, second = root / inputs[1].path;
    const auto inspect = [&] { return CheckOriginals(root, {}, inputs); };

    Check(!OriginalArchives().empty() && CheckOriginals(root).status == OriginalStatus::NotFound,
          "production recipe is embedded and an unrelated folder is not a copy");
    Check(inspect().status == OriginalStatus::NotFound, "none of the archives found");
    fs::create_directory(first.parent_path());
    fs::create_directory(second.parent_path());
    Write(first, valid);
    const auto partial = inspect();
    Check(partial.status == OriginalStatus::Missing && partial.file == inputs[1].path, "missing archive identified");
    Write(second, valid);
    std::vector<size_t> progress;
    const auto complete = CheckOriginals(root, [&](size_t n, size_t total) {
        if (total == inputs.size()) progress.push_back(n);
    }, inputs);
    Check(complete.status == OriginalStatus::Verified && complete.file.empty(), "exact identities verified");
    Check(complete.hashes == std::string(hash) + hash && complete.differences == 0 &&
          complete.MatchesSelection({}) && complete.MatchesSelection(complete.hashes),
          "verified copies can be rechecked with or without a prior selection");
    Check(complete.checked == 2 && complete.total == 2 && progress == std::vector<size_t>{0, 1, 2}, "check progress");

    auto changed = valid;
    changed[0] = 'Z';
    Write(first, changed);
    const auto other = inspect();
    Check(other.status == OriginalStatus::UnknownEdition && other.file == inputs[0].path, "same size, different contents");
    Check(other.differences == 1 && other.hashes.size() == 128 && other.hashes.substr(64) == hash &&
          !other.MatchesSelection({}) && !other.MatchesSelection(complete.hashes) && other.MatchesSelection(other.hashes),
          "unknown edition requires the selected hashes in recipe order");
    Write(first, Archive(Entry("ITEM.TXT") + Entry("")));
    const auto resized = inspect();
    Check(resized.status == OriginalStatus::UnknownEdition && resized.hashes.size() == 128 &&
          !resized.MatchesSelection(other.hashes), "valid replacement of a different size requires a fresh selection");
    Write(second, changed);
    const auto both = inspect();
    Check(both.differences == 2 && both.hashes == resized.hashes.substr(0, 64) + other.hashes.substr(0, 64) &&
          !both.MatchesSelection(resized.hashes), "a change after the first difference also invalidates the selection");
    fs::remove(second);
    const auto incomplete = inspect();
    Check(incomplete.status == OriginalStatus::Missing && incomplete.hashes.empty() &&
          !incomplete.MatchesSelection({}) && !incomplete.MatchesSelection(both.hashes),
          "a missing file takes priority over an edition warning");
    Write(second, "abc");
    Check(inspect().status == OriginalStatus::Damaged, "a truncated file takes priority over an edition warning");
    Write(first, valid);
    const auto reject = [&](const std::string& data, const char* message) {
        Write(second, data);
        const auto result = inspect();
        Check(result.status == OriginalStatus::Damaged && result.file == inputs[1].path, message);
    };
    reject("broken", "bad directory size");
    reject(Archive(Entry("ONE", UINT32_MAX)), "out of range offset");
    reject(Archive(Entry("ONE", 0, 4)), "unknown flags");
    reject(Archive(Entry("ONE") + Entry("TWO")), "overlapping members");
    reject(Archive(Entry("CON.TXT")), "device name");
    reject(Archive(Entry("../ITEM")), "non-flat name");
    reject(Archive(Entry(std::string(16, 'A'))), "unterminated name");
    reject(Archive(Entry("") + Entry("ONE")), "entry after directory terminator");

    Write(second, valid);
    const auto lock = CreateFileW(second.c_str(), GENERIC_READ, 0, nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    Check(lock != INVALID_HANDLE_VALUE && inspect().status == OriginalStatus::Unreadable, "a locked file is unreadable");
    if (lock != INVALID_HANDLE_VALUE) CloseHandle(lock);
    fs::remove(second);
    std::error_code ec;
    fs::create_symlink(first, second, ec);
    if (!ec) Check(inspect().status == OriginalStatus::Unreadable, "reject a symlink to a valid archive");
    fs::remove_all(root);
    std::printf("S1 originals: %d checks, %d failed\n", checks, failures);
    return failures ? 1 : 0;
}
