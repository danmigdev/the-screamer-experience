#include "Ghost.h"

#include <cstring>

using namespace DirectX;

namespace
{
constexpr uint32_t kMagic = 0x48474353u; // "SCGH"
constexpr uint32_t kVersion = 1;
constexpr size_t kKeyBytes = 64;
} // namespace

std::wstring GhostFileName(const std::string& key)
{
    std::string f;
    for (char c : key) f += (c == '|' || c == '/' || c == '\\' || c == ':') ? '_' : c;
    return Utf8ToWide(f) + L".ghost";
}

void GhostLap::Clear()
{
    draws_ = 0;
    lapTime_ = 0.0f;
    times_.clear();
    pos_.clear();
    rot_.clear();
}

void GhostLap::Append(float t, const std::vector<XMFLOAT4X4>& worlds)
{
    if (worlds.empty()) return;
    if (draws_ == 0) draws_ = uint32_t(worlds.size());
    if (worlds.size() != draws_) return;
    if (!times_.empty() && t <= times_.back()) return; // paused frames
    times_.push_back(t);
    for (const XMFLOAT4X4& w : worlds)
    {
        XMVECTOR s, r, p;
        XMMatrixDecompose(&s, &r, &p, XMLoadFloat4x4(&w));
        XMFLOAT3 pf;
        XMFLOAT4 rf;
        XMStoreFloat3(&pf, p);
        XMStoreFloat4(&rf, XMQuaternionNormalize(r));
        pos_.push_back(pf);
        rot_.push_back(rf);
    }
}

void GhostLap::Finish(float lapTime)
{
    lapTime_ = lapTime;
    size_t keep = times_.size();
    while (keep > 1 && times_[keep - 1] > lapTime + 1e-4f) --keep;
    // One frame past the line, so the replay reaches the line itself.
    keep = std::min(times_.size(), keep + 1);
    times_.resize(keep);
    pos_.resize(keep * draws_);
    rot_.resize(keep * draws_);
}

bool GhostLap::Sample(float t, std::vector<XMFLOAT4X4>& worlds) const
{
    if (times_.size() < 2 || t < times_.front() || t > times_.back()) return false;
    const size_t hi = size_t(std::upper_bound(times_.begin(), times_.end(), t) - times_.begin());
    const size_t b = std::min(hi, times_.size() - 1), a = b > 0 ? b - 1 : 0;
    const float span = times_[b] - times_[a];
    const float f = span > 1e-6f ? std::clamp((t - times_[a]) / span, 0.0f, 1.0f) : 0.0f;
    worlds.resize(draws_);
    for (uint32_t d = 0; d < draws_; ++d)
    {
        const XMVECTOR p = XMVectorLerp(XMLoadFloat3(&pos_[a * draws_ + d]), XMLoadFloat3(&pos_[b * draws_ + d]), f);
        const XMVECTOR r = XMQuaternionSlerp(XMLoadFloat4(&rot_[a * draws_ + d]), XMLoadFloat4(&rot_[b * draws_ + d]), f);
        XMStoreFloat4x4(&worlds[d], XMMatrixRotationQuaternion(r) * XMMatrixTranslationFromVector(p));
    }
    return true;
}

bool GhostLap::Save(const std::wstring& path, const std::string& key) const
{
    if (times_.size() < 2) return false;
    const std::wstring tmp = path + L".tmp";
    FILE* f = nullptr;
    if (_wfopen_s(&f, tmp.c_str(), L"wb") != 0 || !f) return false;
    char k[kKeyBytes] = {};
    strncpy_s(k, key.c_str(), kKeyBytes - 1);
    const uint32_t frames = uint32_t(times_.size());
    bool ok = std::fwrite(&kMagic, 4, 1, f) == 1 && std::fwrite(&kVersion, 4, 1, f) == 1 &&
              std::fwrite(&draws_, 4, 1, f) == 1 && std::fwrite(&frames, 4, 1, f) == 1 &&
              std::fwrite(&lapTime_, 4, 1, f) == 1 && std::fwrite(k, kKeyBytes, 1, f) == 1 &&
              std::fwrite(times_.data(), sizeof(float), frames, f) == frames &&
              std::fwrite(pos_.data(), sizeof(XMFLOAT3), pos_.size(), f) == pos_.size() &&
              std::fwrite(rot_.data(), sizeof(XMFLOAT4), rot_.size(), f) == rot_.size();
    std::fclose(f);
    ok = ok && MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
    if (!ok) DeleteFileW(tmp.c_str());
    return ok;
}

bool GhostLap::Load(const std::wstring& path, const std::string& key)
{
    Clear();
    FILE* f = nullptr;
    if (_wfopen_s(&f, path.c_str(), L"rb") != 0 || !f) return false;
    uint32_t magic = 0, version = 0, draws = 0, frames = 0;
    float lap = 0.0f;
    char k[kKeyBytes] = {};
    bool ok = std::fread(&magic, 4, 1, f) == 1 && std::fread(&version, 4, 1, f) == 1 && std::fread(&draws, 4, 1, f) == 1 &&
              std::fread(&frames, 4, 1, f) == 1 && std::fread(&lap, 4, 1, f) == 1 && std::fread(k, kKeyBytes, 1, f) == 1;
    ok = ok && magic == kMagic && version == kVersion && draws > 0 && draws < 64 && frames >= 2 && frames < 2000000;
    k[kKeyBytes - 1] = 0;
    if (ok && key != k)
    {
        LogWarn("Ghost %s is of %s, not %s", WideToUtf8(path).c_str(), k, key.c_str());
        ok = false;
    }
    if (ok)
    {
        times_.resize(frames);
        pos_.resize(size_t(frames) * draws);
        rot_.resize(size_t(frames) * draws);
        ok = std::fread(times_.data(), sizeof(float), frames, f) == frames &&
             std::fread(pos_.data(), sizeof(XMFLOAT3), pos_.size(), f) == pos_.size() &&
             std::fread(rot_.data(), sizeof(XMFLOAT4), rot_.size(), f) == rot_.size();
    }
    std::fclose(f);
    if (!ok)
    {
        Clear();
        return false;
    }
    draws_ = draws;
    lapTime_ = lap;
    return true;
}
