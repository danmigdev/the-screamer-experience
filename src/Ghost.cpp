#include "Ghost.h"
#include "SaveFile.h"

#include <cmath>
#include <cstring>
#include <io.h>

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
    if (times_.size() < 2 || key.size() >= kKeyBytes) return false;
    char k[kKeyBytes] = {};
    strncpy_s(k, key.c_str(), kKeyBytes - 1);
    const uint32_t frames = uint32_t(times_.size());
    auto write = [&](FILE* f) {
        return std::fwrite(&kMagic, 4, 1, f) == 1 && std::fwrite(&kVersion, 4, 1, f) == 1 &&
               std::fwrite(&draws_, 4, 1, f) == 1 && std::fwrite(&frames, 4, 1, f) == 1 &&
               std::fwrite(&lapTime_, 4, 1, f) == 1 && std::fwrite(k, kKeyBytes, 1, f) == 1 &&
               std::fwrite(times_.data(), sizeof(float), frames, f) == frames &&
               std::fwrite(pos_.data(), sizeof(XMFLOAT3), pos_.size(), f) == pos_.size() &&
               std::fwrite(rot_.data(), sizeof(XMFLOAT4), rot_.size(), f) == rot_.size();
    };
    return savefile::Write(path, write, [&] { return GhostLap().Read(path, key); });
}

bool GhostLap::Load(const std::wstring& path, const std::string& key)
{
    return Read(path, key) == savefile::State::Valid;
}

savefile::State GhostLap::Read(const std::wstring& path, const std::string& key)
{
    using savefile::State;
    Clear();
    FILE* f = nullptr;
    const errno_t err = _wfopen_s(&f, path.c_str(), L"rb");
    if (err) return err == ENOENT ? State::Missing : State::Unreadable;
    uint32_t magic = 0, version = 0, draws = 0, frames = 0;
    float lap = 0.0f;
    char k[kKeyBytes] = {};
    const bool header = std::fread(&magic, 4, 1, f) == 1 && magic == kMagic && std::fread(&version, 4, 1, f) == 1;
    if (header && version > kVersion)
    {
        std::fclose(f);
        return State::Newer;
    }
    bool ok = header && version == kVersion && std::fread(&draws, 4, 1, f) == 1 && std::fread(&frames, 4, 1, f) == 1 &&
              std::fread(&lap, 4, 1, f) == 1 && std::fread(k, kKeyBytes, 1, f) == 1 && k[kKeyBytes - 1] == 0;
    if (ok && key != k)
    {
        LogWarn("Ghost %s is of %s, not %s", WideToUtf8(path).c_str(), k, key.c_str());
        std::fclose(f);
        return State::Unreadable;
    }
    // Reject truncated files before using their counts to allocate the pose arrays.
    const auto size = _filelengthi64(_fileno(f)), start = _ftelli64(f);
    ok = ok && draws > 0 && draws < 64 && frames >= 2 && frames < 2000000 && std::isfinite(lap) &&
         start >= 0 && uint64_t(size - start) == frames * (sizeof(float) + draws * (sizeof(XMFLOAT3) + sizeof(XMFLOAT4)));
    if (ok)
    {
        try
        {
            times_.resize(frames);
            pos_.resize(size_t(frames) * draws);
            rot_.resize(size_t(frames) * draws);
        }
        catch (const std::bad_alloc&)
        {
            std::fclose(f);
            Clear();
            return State::Unreadable;
        }
        ok = std::fread(times_.data(), sizeof(float), frames, f) == frames &&
             std::fread(pos_.data(), sizeof(XMFLOAT3), pos_.size(), f) == pos_.size() &&
             std::fread(rot_.data(), sizeof(XMFLOAT4), rot_.size(), f) == rot_.size();
        for (size_t i = 0; ok && i < times_.size(); ++i)
            ok = std::isfinite(times_[i]) && (i == 0 || times_[i] > times_[i - 1]);
        for (size_t i = 0; ok && i < pos_.size(); ++i)
        {
            const float norm = XMVectorGetX(XMVector4LengthSq(XMLoadFloat4(&rot_[i])));
            ok = norm > 0 && std::isfinite(norm) && std::isfinite(XMVectorGetX(XMVector3LengthSq(XMLoadFloat3(&pos_[i]))));
        }
    }
    const bool failed = size < 0 || start < 0 || std::ferror(f);
    std::fclose(f);
    if (!ok)
    {
        Clear();
        return failed ? State::Unreadable : State::Damaged;
    }
    draws_ = draws;
    lapTime_ = lap;
    return State::Valid;
}
