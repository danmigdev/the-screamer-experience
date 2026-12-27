#include "ProfileStore.h"

#include "SaveFile.h"

bool ProfileStore::ValidCamera(const std::string& camera)
{
    return camera == "chase" || camera == "static" || camera == "orbit" || camera == "interior";
}

namespace
{
using savefile::State;
constexpr size_t kLimit = 1024 * 1024;
constexpr size_t kEntries = 1024;

bool ValidId(const std::string& id)
{
    return !id.empty() && id.size() <= 160 &&
           id.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.|:") == std::string::npos;
}

bool ValidPreferences(const Json& prefs)
{
    return prefs.IsObject() && !prefs.Has("unlock") && !prefs.Has("difficulty") &&
           !prefs.Has("record") && !prefs.Has("camera");
}

bool ValidProgress(const std::string& id, const Json& value)
{
    if (!value.IsObject()) return false;
    // A developer start establishes catalogue membership, never career eligibility.
    if (id.rfind("local|", 0) == 0)
        return value.Size() == 1 && ProfileStore::ValidCamera(value["camera"].String());
    for (const auto& field : value.Members())
    {
        if (field.first == "unlock" && field.second.IsBool()) continue;
        if (field.first == "difficulty" && ValidId(field.second.String())) continue;
        const double n = field.second.Number(-1);
        if (field.first == "record" && n >= 0 && n <= UINT_MAX && n == unsigned(n)) continue;
        return false;
    }
    return true;
}

bool Folder(const std::filesystem::path& folder)
{
    if (!folder.is_absolute() || folder.root_name().native().size() != 2) return false;
    const auto drive = GetDriveTypeW(folder.root_path().c_str());
    if (drive != DRIVE_FIXED && drive != DRIVE_REMOVABLE && drive != DRIVE_RAMDISK) return false;
    for (auto dir = folder; dir != dir.root_path(); dir = dir.parent_path())
    {
        const DWORD attr = GetFileAttributesW(dir.c_str());
        if (attr == INVALID_FILE_ATTRIBUTES || !(attr & FILE_ATTRIBUTE_DIRECTORY) || (attr & FILE_ATTRIBUTE_REPARSE_POINT))
            return false;
    }
    return true;
}

// Keep the comparison, backup and replacement together across simultaneous local launches.
struct WriteLock
{
    HANDLE mutex = CreateMutexW(nullptr, FALSE, L"Local\\TheScreamerExperience.ProfileSlots");
    DWORD wait = mutex ? WaitForSingleObject(mutex, 3000) : WAIT_FAILED;
    bool Held() const { return wait == WAIT_OBJECT_0 || wait == WAIT_ABANDONED; }
    ~WriteLock()
    {
        if (Held()) ReleaseMutex(mutex);
        if (mutex) CloseHandle(mutex);
    }
};

State Read(const std::wstring& path, std::string& bytes)
{
    HANDLE file = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                              FILE_FLAG_OPEN_REPARSE_POINT, nullptr);
    if (file == INVALID_HANDLE_VALUE)
        return GetLastError() == ERROR_FILE_NOT_FOUND ? State::Missing : State::Unreadable;
    BY_HANDLE_FILE_INFORMATION info{};
    bool ok = GetFileInformationByHandle(file, &info) && info.nNumberOfLinks == 1 &&
              !(info.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)) &&
              !info.nFileSizeHigh && info.nFileSizeLow <= kLimit;
    if (ok)
    {
        bytes.resize(info.nFileSizeLow);
        DWORD got = 0;
        ok = ReadFile(file, bytes.data(), info.nFileSizeLow, &got, nullptr) && got == info.nFileSizeLow;
    }
    CloseHandle(file);
    return ok ? State::Valid : State::Unreadable;
}

State Decode(const std::string& bytes, const std::string& game, unsigned slot, Json& value,
             std::string* message = nullptr)
{
    Json j;
    if (!Json::Parse(bytes, j)) return State::Damaged;
    if (j["format"].String() != "tse-player-slot" || j["version"].Number() != 1 ||
        j["game"].String() != game || j["slot"].Number(-1) != slot) return State::Incompatible;
    // Reject ambiguous duplicate fields and encodings this writer does not produce.
    if (j.Size() != 6 || !ValidPreferences(j["preferences"]) || !j["entries"].IsObject() ||
        j["entries"].Size() > kEntries || j.Dump(0) != bytes) return State::Incompatible;
    for (const auto& pair : j["entries"].Members())
        if (!ValidId(pair.first) || !ValidProgress(pair.first, pair.second))
        {
            if (message) *message = "Incompatible camera or progress in the save or backup. Both files were left untouched.";
            return State::Incompatible;
        }
    value = std::move(j);
    return State::Valid;
}

bool Replace(const std::wstring& path, const std::string& bytes, const std::string& expected, State before, bool damaged)
{
    return savefile::WriteBytes(path, bytes.data(), bytes.size(), [&] {
        std::string current;
        if (!Folder(std::filesystem::path(path).parent_path()) || Read(path, current) != before || current != expected)
            return State::Unreadable;
        return damaged ? State::Damaged : before;
    });
}
}

ProfileStore::ProfileStore(const std::filesystem::path& folder, std::string game, unsigned slot,
                           const std::vector<Entry>& eligible) : game_(std::move(game)), slot_(slot)
{
    message_ = "Cannot open this profile. Check the game, profile folder and available entries.";
    if ((game_ != "s1" && game_ != "s2") || !Folder(folder)) return;
    for (const auto& e : eligible)
        if (e.game == game_ && (!ValidId(e.id) || !eligible_.insert(e.id).second || eligible_.size() > kEntries)) return;
    path_ = (folder / ("slot-" + game_ + "-" + std::to_string(slot) + ".json")).wstring();
    message_ = "This save or backup is unreadable or incompatible. Keep it and use a compatible version.";
    const auto current = Read(path_, original_);
    const auto backup = Read(path_ + L".previous", previous_);
    Json old;
    if (backup == savefile::State::Unreadable || current == savefile::State::Unreadable ||
        (backup == savefile::State::Valid && Decode(previous_, game_, slot, old, &message_) != savefile::State::Valid)) return;
    if (current == savefile::State::Missing && backup == savefile::State::Missing)
    {
        document_ = Json::MakeObject();
        document_.Set("format", "tse-player-slot");
        document_.Set("version", 1);
        document_.Set("game", game_);
        document_.Set("slot", double(slot));
        document_.Set("preferences", Json::MakeObject());
        document_.Set("entries", Json::MakeObject());
        state_ = Status::Fresh;
    }
    else
    {
        missing_ = current == savefile::State::Missing;
        const auto decoded = missing_ ? savefile::State::Missing : Decode(original_, game_, slot, document_, &message_);
        if (decoded == savefile::State::Incompatible) return;
        if (decoded != savefile::State::Valid)
        {
            if (backup != savefile::State::Valid) return;
            message_ = "This save is missing or damaged. Restore the previous save to continue.";
            document_ = std::move(old);
            state_ = Status::Recoverable;
            return;
        }
        state_ = Status::Ready;
    }
    message_.clear();
}

bool ProfileStore::Allowed(const Entry& entry) const
{
    return state_ != Status::Blocked && entry.game == game_ && eligible_.count(entry.id);
}

const Json* ProfileStore::Find(const Entry& entry) const
{
    const auto& entries = document_["entries"];
    return Allowed(entry) && entries.Has(entry.id) ? &entries[entry.id] : nullptr;
}

bool ProfileStore::Set(const Entry& entry, const Json& progress)
{
    if (!Writable() || !Allowed(entry) || !ValidProgress(entry.id, progress)) return false;
    auto entries = document_["entries"];
    if (entries.Size() >= kEntries && !entries.Has(entry.id)) return false;
    entries.Set(entry.id, progress);
    document_.Set("entries", std::move(entries));
    return true;
}

bool ProfileStore::SetPreferences(const Json& preferences)
{
    if (!Writable() || !ValidPreferences(preferences)) return false;
    document_.Set("preferences", preferences);
    return true;
}

bool ProfileStore::Save() { return Writable() && Publish(false); }
bool ProfileStore::Recover() { return state_ == Status::Recoverable && Publish(true); }

bool ProfileStore::Publish(bool repair)
{
    using File = savefile::State;
    message_ = "Could not save this profile. Check available space and reload before trying again.";
    WriteLock lock;
    if (!lock.Held()) return false;
    const auto bytes = document_.Dump(0);
    Json check;
    if (bytes.size() > kLimit || Decode(bytes, game_, slot_, check) != File::Valid) return false;
    const auto expected = state_ == Status::Fresh || missing_ ? File::Missing : File::Valid;
    const auto existingBackup = previous_.empty() ? File::Missing : File::Valid;
    const auto backupPath = path_ + L".previous";
    std::string disk, backup;
    if (!Folder(std::filesystem::path(path_).parent_path()) || Read(path_, disk) != expected || disk != original_ ||
        Read(backupPath, backup) != existingBackup || backup != previous_) return false;
    if (state_ == Status::Ready && bytes == original_) { message_.clear(); return true; }
    const bool rotate = state_ == Status::Ready;
    if (rotate)
    {
        if (GetFileAttributesW(path_.c_str()) & FILE_ATTRIBUTE_READONLY) return false;
        if (!Replace(backupPath, original_, previous_, existingBackup, false)) return false;
    }
    if (!Replace(path_, bytes, original_, expected, repair && !missing_))
    {
        // A primary can be readable but held open against replacement.
        // Do not discard an older recovery point on that failed update.
        if (rotate)
        {
            const bool restored = existingBackup == File::Valid
                ? Replace(backupPath, previous_, original_, File::Valid, false)
                : Folder(std::filesystem::path(path_).parent_path()) &&
                  Read(path_, disk) == File::Valid && disk == original_ &&
                  Read(backupPath, backup) == File::Valid && backup == original_ && DeleteFileW(backupPath.c_str());
            if (!restored)
                message_ = "Could not update this profile or restore its earlier backup. Keep both files and reload.";
        }
        return false;
    }
    if (rotate) previous_ = original_;
    original_ = bytes;
    state_ = Status::Ready;
    missing_ = false;
    message_ = repair ? "Previous profile restored." : "";
    return true;
}
