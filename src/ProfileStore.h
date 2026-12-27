#pragma once

#include "Json.h"

#include <filesystem>
#include <set>

// Optional slots only. S1's existing default profile retains its own serializers.
// The game supplies stable IDs including all eligible mode/layout/car distinctions.
class ProfileStore
{
public:
    struct Entry { std::string game, id; };
    enum class Status { Fresh, Ready, Recoverable, Blocked };

    ProfileStore(const std::filesystem::path& folder, std::string game, unsigned slot,
                 const std::vector<Entry>& eligible);
    Status State() const { return state_; }
    const std::string& Message() const { return message_; }
    static bool ValidCamera(const std::string& camera);
    const Json& Preferences() const { return document_["preferences"]; }
    bool SetPreferences(const Json& preferences);
    // A local session owns a camera only. Game rules supply the eligible
    // keys for unlocks, difficulty IDs and integer records separately.
    const Json* Find(const Entry& entry) const;
    bool Set(const Entry& entry, const Json& progress);
    bool Save();
    bool Recover(); // Explicit confirmation only. Preserves the damaged file.

private:
    bool Writable() const { return state_ == Status::Ready || state_ == Status::Fresh; }
    bool Allowed(const Entry& entry) const;
    bool Publish(bool repair);
    std::wstring path_;
    std::string game_, original_, previous_, message_;
    unsigned slot_;
    bool missing_ = false;
    std::set<std::string> eligible_;
    Status state_ = Status::Blocked;
    Json document_;
};
