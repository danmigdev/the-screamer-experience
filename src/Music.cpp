#include "Music.h"
#include "OplPlayer.h"
#include "FrontendPack.h"
#include "S1Fm.h"

#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <xaudio2.h>

#include <chrono>
#include <cmath>
#include <cstring>
#include <cwctype>
#include <filesystem>
#include <fstream>
#include <map>
#include <sstream>

// Windows components for output (XAudio2 2.9) and file decoding (Media Foundation).
#pragma comment(lib, "xaudio2.lib")
#pragma comment(lib, "mfplat.lib")
#pragma comment(lib, "mfreadwrite.lib")
#pragma comment(lib, "mfuuid.lib")

namespace
{
constexpr int kRate = kMusicRate;        // mix rate
constexpr size_t kBlock = 2400;     // frames per XAudio2 buffer (50 ms)
constexpr int kBuffers = 4;         // queued buffers (200 ms)
constexpr int kCdRate = 44100;
constexpr int kCdFramesPerSector = 588; // 2352-byte raw sector = 588 stereo 16-bit frames

// Slots: what the original game plays where. STARTH.EXE reads MENU.DTR's CD_TRACKS (1 2 5 3 4 6 7 1)
// and plays CD track entry + 1: entry 0 title / attract mode, 1 menus, 2 + n MAP(n + 1).
const char* const kSlots[] = {"title", "menu", "map1", "map2", "map3", "map4", "map5", "map6"};
const int kCdTrackOfSlot[] = {2, 3, 6, 4, 5, 7, 8, 2};
constexpr int kSlotCount = 8;

int SlotIndex(const std::string& slot)
{
    for (int i = 0; i < kSlotCount; ++i)
        if (slot == kSlots[i]) return i;
    return 0;
}

// --------------------------------------------------------------------------------- paths

bool FileExists(const std::wstring& p)
{
    const DWORD a = GetFileAttributesW(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

bool DirExists(const std::wstring& p)
{
    const DWORD a = GetFileAttributesW(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

std::wstring Parent(const std::wstring& p)
{
    const size_t k = p.find_last_of(L"\\/");
    return k == std::wstring::npos ? L"." : p.substr(0, k);
}

std::wstring Join(const std::wstring& a, const std::wstring& b)
{
    if (a.empty() || a == L".") return b;
    const wchar_t last = a.back();
    return a + ((last == L'\\' || last == L'/') ? L"" : L"\\") + b;
}

std::wstring Lower(std::wstring s)
{
    for (auto& c : s) c = static_cast<wchar_t>(std::towlower(c));
    return s;
}

std::wstring FileName(const std::wstring& p)
{
    const size_t k = p.find_last_of(L"\\/");
    return k == std::wstring::npos ? p : p.substr(k + 1);
}

// A default data path is looked up relative to the working directory, to the source tree above
// the executable (build\<config>\bin) and to the tree above the raced track (work\MAPn.scrm).
std::wstring FindDefault(const std::wstring& rel, const std::wstring& track, bool dir)
{
    std::vector<std::wstring> roots = {L"", Parent(Parent(Parent(GetExecutableDir())))};
    if (!track.empty()) roots.push_back(Parent(Parent(track)));
    for (const auto& r : roots)
    {
        const std::wstring p = Join(r, rel);
        if (dir ? DirExists(p) : FileExists(p)) return p;
    }
    return {};
}

// "work\MAP3.scrm" -> "map3"; anything else -> "title".
std::string SlotOfTrack(const std::wstring& track)
{
    const std::wstring name = Lower(FileName(track));
    for (size_t k = name.find(L"map"); k != std::wstring::npos; k = name.find(L"map", k + 1))
        if (k + 3 < name.size() && name[k + 3] >= L'1' && name[k + 3] <= L'6')
            return std::string("map") + static_cast<char>('0' + (name[k + 3] - L'0'));
    return "title";
}

// --------------------------------------------------------------------------------- sources

class PcmSource
{
public:
    virtual ~PcmSource() = default;
    virtual int Rate() const = 0;
    // Interleaved stereo float; fewer than `frames` only at the end.
    virtual size_t Read(float* lr, size_t frames) = 0;
    virtual double Duration() const = 0; // seconds, < 0 if unknown
    virtual bool Seek(double seconds) = 0;
    virtual bool Loops() const { return false; }
    const std::string& Name() const { return name_; }

protected:
    std::string name_;
};

class FmSource : public PcmSource
{
public:
    bool Open(const std::string& name, S1Fm::Song song, bool loop)
    {
        name_ = name;
        frames_ = song.frames;
        loop_ = loop;
        stream_ = Opl::Start(Opl::Chip::OPL3, std::move(song.writes), frames_);
        return stream_ && frames_ != 0;
    }

    int Rate() const override { return kRate; }
    bool Saturated() const { return stream_->Saturated(); }
    bool Loops() const override { return loop_; }
    double Duration() const override { return double(frames_) / kRate; }
    bool Seek(double seconds) override
    {
        if (seconds < 0 || seconds > Duration()) return false;
        stream_->Reset();
        float scratch[2048];
        size_t left = position_ = size_t(std::llround(seconds * kRate));
        while (left)
        {
            const size_t n = stream_->Read(scratch, std::min(left, size_t(1024)));
            if (!n) return false;
            left -= n;
        }
        return true;
    }
    size_t Read(float* out, size_t frames) override
    {
        if (!loop_) return stream_->Read(out, frames);
        size_t done = 0;
        while (done < frames)
        {
            if (position_ == frames_)
            {
                stream_->Reset();
                position_ = 0;
            }
            float* block = out + done * 2;
            const size_t n = stream_->Read(block, frames - done);
            if (!n) break;
            // Some release tails are still sounding when the chip resets. Taper one millisecond
            // on either side of the wrap without moving an event or changing the loop period.
            constexpr size_t ramp = kRate / 1000;
            if (position_ < ramp || frames_ - position_ - n < ramp)
                for (size_t i = 0; i < n; ++i)
                {
                    const size_t p = position_ + i;
                    const size_t edge = std::min(p, frames_ - 1 - p);
                    if (edge >= ramp) continue;
                    const float gain = float(edge) / ramp;
                    block[2 * i] *= gain;
                    block[2 * i + 1] *= gain;
                }
            position_ += n;
            done += n;
        }
        return done;
    }

private:
    std::unique_ptr<Opl::Stream> stream_;
    size_t frames_ = 0, position_ = 0;
    bool loop_ = false;
};

struct CueTrack
{
    int number = 0;
    bool audio = false;
    int64_t pregap = -1, start = -1, end = 0; // sectors, end exclusive
};

// A discovered sheet is external and can change between setup and playback.
// Check both files again on every load. Never follow links out of the selected folder.
bool LocalCdFile(const std::filesystem::path& file)
{
    if (!file.is_absolute() || file.root_name().native().size() != 2) return false;
    auto part = file.root_path();
    const UINT drive = GetDriveTypeW(part.c_str());
    if (drive != DRIVE_FIXED && drive != DRIVE_REMOVABLE && drive != DRIVE_CDROM && drive != DRIVE_RAMDISK) return false;
    DWORD attr = INVALID_FILE_ATTRIBUTES;
    for (const auto& component : file.relative_path())
    {
        const auto& name = component.native();
        if (name.empty() || name.back() == L'.' || name.back() == L' ' ||
            name.find_first_of(L":*?\"<>|") != std::wstring::npos ||
            std::any_of(name.begin(), name.end(), [](wchar_t c) { return c < 32; })) return false;
        auto base = Lower(name.substr(0, name.find(L'.')));
        while (!base.empty() && base.back() == L' ') base.pop_back();
        if (base == L"con" || base == L"prn" || base == L"aux" || base == L"nul" || base == L"conin$" ||
            base == L"conout$" || (base.size() == 4 && (base.substr(0, 3) == L"com" || base.substr(0, 3) == L"lpt") &&
                                    iswdigit(base[3]))) return false;
        part /= component;
        attr = GetFileAttributesW(part.c_str());
        if (attr == INVALID_FILE_ATTRIBUTES || (attr & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DEVICE))) return false;
    }
    return !(attr & FILE_ATTRIBUTE_DIRECTORY);
}

struct CdImage
{
    std::wstring bin;
    std::vector<CueTrack> tracks;

    bool Load(const std::wstring& cuePath, bool setup = false)
    {
        namespace fs = std::filesystem;
        const fs::path path(cuePath);
        if (setup && (!path.is_absolute() || _wcsicmp(path.extension().c_str(), L".cue"))) return false;
        std::error_code ec;
        const auto cue = fs::absolute(path, ec).lexically_normal();
        if (ec || !LocalCdFile(cue)) return false;
        std::ifstream f(cue, std::ios::binary | std::ios::ate);
        const int64_t size = f.tellg();
        if (size <= 0 || size > 64 * 1024) return false;
        std::string sheet(size_t(size), '\0');
        if (!f.seekg(0).read(sheet.data(), size) || sheet.find('\0') != std::string::npos) return false;
        std::istringstream lines(sheet);
        if (sheet.compare(0, 3, "\xef\xbb\xbf") == 0) lines.seekg(3);
        std::string line;
        int lastIndex = -1;
        int64_t lastSector = -1;
        while (std::getline(lines, line))
        {
            std::istringstream ss(line);
            std::string word, extra;
            ss >> word;
            for (auto& c : word) c = static_cast<char>(toupper(static_cast<unsigned char>(c)));
            if (word == "FILE")
            {
                // This reader addresses raw sectors in a single binary image.
                // A second FILE resets the cue's offsets to a different file.
                if (!bin.empty()) return false;
                std::string name, type;
                ss >> std::ws;
                if (ss.peek() == '"')
                {
                    ss.get();
                    std::getline(ss, name, '"');
                }
                else ss >> name;
                if (name.empty() || name.find_first_of("/\\:") != std::string::npos ||
                    !(ss >> type) || _stricmp(type.c_str(), "BINARY") != 0 || (ss >> extra)) return false;
                const auto sibling = cue.parent_path() / Utf8ToWide(name);
                if ((setup && _wcsicmp(sibling.extension().c_str(), L".bin")) || !LocalCdFile(sibling)) return false;
                bin = sibling.wstring();
            }
            else if (word == "TRACK")
            {
                CueTrack t;
                std::string type;
                if (bin.empty() || !(ss >> t.number >> type) || (ss >> extra) || t.number <= 0 || t.number > 99 ||
                    (!tracks.empty() && t.number <= tracks.back().number)) return false;
                t.audio = !_stricmp(type.c_str(), "AUDIO");
                if (setup && !t.audio && _stricmp(type.c_str(), "MODE1/2352") && _stricmp(type.c_str(), "MODE2/2352"))
                    return false;
                tracks.push_back(t);
                lastIndex = -1;
            }
            else if (word == "INDEX")
            {
                int n = 0, m = 0, s = 0, fr = 0;
                char c1 = 0, c2 = 0;
                if (tracks.empty() || !(ss >> n >> m >> c1 >> s >> c2 >> fr) || c1 != ':' || c2 != ':' ||
                    (ss >> extra) || n <= lastIndex || n > 99 || (n > 1 && lastIndex < 1) ||
                    m < 0 || s < 0 || s >= 60 || fr < 0 || fr >= 75) return false;
                const int64_t sector = (int64_t(m) * 60 + s) * 75 + fr;
                if (sector < lastSector) return false;
                lastSector = sector;
                lastIndex = n;
                if (n == 0) tracks.back().pregap = sector;
                if (n == 1) tracks.back().start = sector;
            }
        }
        if (bin.empty() || tracks.empty()) return false;
        // A directory entry alone does not mean the player can open the audio.
        std::ifstream image(bin, std::ios::binary | std::ios::ate);
        if (!image) return false;
        const int64_t bytes = image.tellg();
        if (bytes <= 0 || bytes % (kCdFramesPerSector * 4) != 0) return false;
        const int64_t total = bytes / (kCdFramesPerSector * 4);
        if (lastSector >= total) return false;
        for (size_t i = 0; i < tracks.size(); ++i)
        {
            auto& t = tracks[i];
            if (!setup && t.start < 0) t.start = t.pregap;
            t.end = total;
            if (i + 1 < tracks.size())
            {
                const auto& next = tracks[i + 1];
                t.end = next.pregap >= 0 ? next.pregap : next.start;
            }
            if (t.start < 0 || t.start >= t.end || t.end > total) return false;
        }
        // A manual playback override can still play a partial disc. During setup
        // probe each mapped track so an unrelated audio disc cannot pass on one song.
        if (!setup)
        {
            for (int number : kCdTrackOfSlot)
                if (Find(number)) return true;
            return false;
        }
        for (int number : kCdTrackOfSlot)
        {
            const auto* t = Find(number);
            char sector[kCdFramesPerSector * 4];
            if (!t || !image.seekg(t->start * kCdFramesPerSector * 4).read(sector, sizeof(sector))) return false;
        }
        return true;
    }

    const CueTrack* Find(int number) const
    {
        for (const auto& t : tracks)
            if (t.number == number && t.audio && t.end > t.start) return &t;
        return nullptr;
    }

    int AudioTracks() const
    {
        int n = 0;
        for (const auto& t : tracks) n += t.audio ? 1 : 0;
        return n;
    }
};

// A CD audio track read straight from the image: raw sectors are 16-bit little-endian stereo PCM
// at 44.1 kHz. The digital silence before and after the music is skipped.
class CdTrackSource : public PcmSource
{
public:
    ~CdTrackSource() override
    {
        if (file_ != INVALID_HANDLE_VALUE) CloseHandle(file_);
    }

    bool Open(const CdImage& cd, int number)
    {
        const CueTrack* t = cd.Find(number);
        if (!t) return false;
        file_ = CreateFileW(cd.bin.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_FLAG_SEQUENTIAL_SCAN, nullptr);
        if (file_ == INVALID_HANDLE_VALUE) return false;
        first_ = t->start * kCdFramesPerSector;
        last_ = t->end * kCdFramesPerSector;
        TrimSilence();
        pos_ = first_;
        char buf[64];
        snprintf(buf, sizeof(buf), "CD track %02d", number);
        name_ = buf;
        return last_ > first_;
    }

    int Rate() const override { return kCdRate; }
    double Duration() const override { return double(last_ - first_) / kCdRate; }

    bool Seek(double seconds) override
    {
        pos_ = std::clamp(first_ + int64_t(seconds * kCdRate), first_, last_);
        return true;
    }

    size_t Read(float* lr, size_t frames) override
    {
        const size_t n = static_cast<size_t>(std::min<int64_t>(int64_t(frames), last_ - pos_));
        if (n == 0) return 0;
        const size_t got = ReadRaw(pos_, n);
        for (size_t i = 0; i < got * 2; ++i) lr[i] = raw_[i] * (1.0f / 32768.0f);
        pos_ += int64_t(got);
        return got;
    }

private:
    size_t ReadRaw(int64_t frame, size_t n)
    {
        raw_.resize(n * 2);
        LARGE_INTEGER at;
        at.QuadPart = frame * 4;
        DWORD read = 0;
        if (!SetFilePointerEx(file_, at, nullptr, FILE_BEGIN) ||
            !ReadFile(file_, raw_.data(), static_cast<DWORD>(n * 4), &read, nullptr))
            return 0;
        return read / 4;
    }

    // A 10 ms block holds sound when at least 64 of its samples are above about -66 dBFS. The
    // music starts / ends where 0.5 s of such blocks in a row start / end: the silence after
    // the tracks of the user's image holds two 20-30 ms bursts of near-full-scale noise (about
    // 2.3 s and 6.5 s after the music), loud clicks that are skipped with the silence.
    bool Active(int64_t frame)
    {
        constexpr size_t kBlockFrames = kCdRate / 100;
        const size_t got = ReadRaw(frame, kBlockFrames);
        size_t n = 0;
        for (size_t i = 0; i < got * 2; ++i) n += std::abs(int(raw_[i])) > 16 ? 1 : 0;
        return n >= 64;
    }

    void TrimSilence()
    {
        constexpr int64_t kBlockFrames = kCdRate / 100;
        constexpr int kRun = 50; // 0.5 s
        int run = 0;
        const int64_t headLimit = std::min(last_ - kBlockFrames, first_ + int64_t(20) * kCdRate);
        for (int64_t f = first_; f < headLimit; f += kBlockFrames)
        {
            run = Active(f) ? run + 1 : 0;
            if (run == kRun)
            {
                first_ = f - (kRun - 1) * kBlockFrames;
                break;
            }
        }
        run = 0;
        const int64_t tailLimit = std::max(first_, last_ - int64_t(30) * kCdRate);
        for (int64_t e = last_; e - kBlockFrames >= tailLimit; e -= kBlockFrames)
        {
            run = Active(e - kBlockFrames) ? run + 1 : 0;
            if (run == kRun)
            {
                last_ = e + (kRun - 1) * kBlockFrames;
                break;
            }
        }
    }

    HANDLE file_ = INVALID_HANDLE_VALUE;
    int64_t first_ = 0, last_ = 0, pos_ = 0; // frames in the image
    std::vector<int16_t> raw_;
};

// Any file Media Foundation decodes (FLAC, WAV, MP3, AAC / M4A, WMA), as float or 16/24/32-bit PCM.
// Exact length of a FLAC file from its STREAMINFO block (total samples / sample rate), or -1.
// Media Foundation's MF_PD_DURATION for FLAC is an estimate (0.8 s short on a 3:55 file), which
// would start the end-to-start crossfade of a loop-cut song early and off the beat.
static double FlacDuration(const std::wstring& path)
{
    std::ifstream f(path, std::ios::binary);
    unsigned char h[26] = {};
    if (!f.read(reinterpret_cast<char*>(h), sizeof(h)) || std::memcmp(h, "fLaC", 4) != 0 || (h[4] & 0x7F) != 0) return -1.0;
    const unsigned char* s = h + 18; // after the block header and the block / frame size fields
    const uint32_t rate = uint32_t(s[0]) << 12 | uint32_t(s[1]) << 4 | uint32_t(s[2]) >> 4;
    const uint64_t total = uint64_t(s[3] & 0x0F) << 32 | uint64_t(s[4]) << 24 | uint64_t(s[5]) << 16 | uint64_t(s[6]) << 8 | s[7];
    return rate && total ? double(total) / rate : -1.0;
}

class MfSource : public PcmSource
{
public:
    bool Open(const std::wstring& path)
    {
        if (FAILED(MFCreateSourceReaderFromURL(path.c_str(), nullptr, &reader_))) return false;
        reader_->SetStreamSelection(static_cast<DWORD>(MF_SOURCE_READER_ALL_STREAMS), FALSE);
        reader_->SetStreamSelection(static_cast<DWORD>(MF_SOURCE_READER_FIRST_AUDIO_STREAM), TRUE);
        for (const GUID& sub : {MFAudioFormat_Float, MFAudioFormat_PCM})
        {
            ComPtr<IMFMediaType> t;
            if (FAILED(MFCreateMediaType(&t))) return false;
            t->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
            t->SetGUID(MF_MT_SUBTYPE, sub);
            if (SUCCEEDED(reader_->SetCurrentMediaType(static_cast<DWORD>(MF_SOURCE_READER_FIRST_AUDIO_STREAM), nullptr, t.Get())))
                break;
        }
        if (!ReadFormat()) return false;
        PROPVARIANT v;
        PropVariantInit(&v);
        if (SUCCEEDED(reader_->GetPresentationAttribute(static_cast<DWORD>(MF_SOURCE_READER_MEDIASOURCE), MF_PD_DURATION, &v)) &&
            v.vt == VT_UI8)
            duration_ = double(v.uhVal.QuadPart) / 1e7;
        PropVariantClear(&v);
        const std::wstring lower = Lower(path);
        if (lower.size() > 5 && lower.compare(lower.size() - 5, 5, L".flac") == 0)
        {
            const double exact = FlacDuration(path);
            if (exact > 0.0) duration_ = exact;
        }
        name_ = WideToUtf8(FileName(path));
        return true;
    }

    int Rate() const override { return rate_; }
    double Duration() const override { return duration_; }

    bool Seek(double seconds) override
    {
        PROPVARIANT v;
        PropVariantInit(&v);
        v.vt = VT_I8;
        v.hVal.QuadPart = LONGLONG(seconds * 1e7);
        const bool ok = SUCCEEDED(reader_->SetCurrentPosition(GUID_NULL, v));
        PropVariantClear(&v);
        pending_.clear();
        pendingPos_ = 0;
        eof_ = false;
        seekTo_ = ok ? seconds : -1.0; // decoders seek to a frame start: trim to the exact sample
        return ok;
    }

    size_t Read(float* lr, size_t frames) override
    {
        size_t done = 0;
        while (done < frames)
        {
            const size_t have = (pending_.size() - pendingPos_) / 2;
            if (have > 0)
            {
                const size_t n = std::min(have, frames - done);
                std::memcpy(lr + done * 2, pending_.data() + pendingPos_, n * 2 * sizeof(float));
                pendingPos_ += n * 2;
                done += n;
                continue;
            }
            pending_.clear();
            pendingPos_ = 0;
            if (eof_) break;
            DWORD flags = 0;
            LONGLONG ts = 0;
            ComPtr<IMFSample> sample;
            const HRESULT hr = reader_->ReadSample(static_cast<DWORD>(MF_SOURCE_READER_FIRST_AUDIO_STREAM), 0, nullptr, &flags, &ts, &sample);
            if (FAILED(hr) || (flags & MF_SOURCE_READERF_ENDOFSTREAM) || (flags & MF_SOURCE_READERF_ERROR)) eof_ = true;
            if ((flags & MF_SOURCE_READERF_CURRENTMEDIATYPECHANGED) && !ReadFormat()) eof_ = true;
            if (sample)
            {
                Append(sample.Get());
                if (seekTo_ >= 0.0)
                {
                    const size_t n = pending_.size() / 2;
                    const long long skip = std::llround((seekTo_ - double(ts) / 1e7) * rate_);
                    if (skip >= static_cast<long long>(n))
                        pending_.clear(); // the whole buffer is before the target
                    else
                    {
                        if (skip > 0) pendingPos_ = size_t(skip) * 2;
                        seekTo_ = -1.0;
                    }
                }
            }
        }
        return done;
    }

private:
    bool ReadFormat()
    {
        ComPtr<IMFMediaType> cur;
        if (FAILED(reader_->GetCurrentMediaType(static_cast<DWORD>(MF_SOURCE_READER_FIRST_AUDIO_STREAM), &cur))) return false;
        GUID sub = {};
        cur->GetGUID(MF_MT_SUBTYPE, &sub);
        float_ = sub == MFAudioFormat_Float;
        if (!float_ && sub != MFAudioFormat_PCM) return false;
        channels_ = MFGetAttributeUINT32(cur.Get(), MF_MT_AUDIO_NUM_CHANNELS, 2);
        rate_ = static_cast<int>(MFGetAttributeUINT32(cur.Get(), MF_MT_AUDIO_SAMPLES_PER_SECOND, kRate));
        bits_ = MFGetAttributeUINT32(cur.Get(), MF_MT_AUDIO_BITS_PER_SAMPLE, float_ ? 32 : 16);
        return channels_ >= 1 && rate_ > 0 && (float_ ? bits_ == 32 : (bits_ == 16 || bits_ == 24 || bits_ == 32));
    }

    float SampleAt(const BYTE* p) const
    {
        if (float_)
        {
            float f;
            std::memcpy(&f, p, 4);
            return f;
        }
        if (bits_ == 16)
        {
            int16_t s;
            std::memcpy(&s, p, 2);
            return s * (1.0f / 32768.0f);
        }
        if (bits_ == 24) return float(int32_t(uint32_t(p[0]) << 8 | uint32_t(p[1]) << 16 | uint32_t(p[2]) << 24)) * (1.0f / 2147483648.0f);
        int32_t s;
        std::memcpy(&s, p, 4);
        return float(s) * (1.0f / 2147483648.0f);
    }

    void Append(IMFSample* sample)
    {
        ComPtr<IMFMediaBuffer> buf;
        BYTE* p = nullptr;
        DWORD len = 0;
        if (FAILED(sample->ConvertToContiguousBuffer(&buf)) || FAILED(buf->Lock(&p, nullptr, &len))) return;
        const UINT32 bytes = bits_ / 8, frame = bytes * channels_;
        const size_t n = frame ? len / frame : 0;
        const size_t base = pending_.size();
        pending_.resize(base + n * 2);
        for (size_t i = 0; i < n; ++i)
        {
            const BYTE* f = p + i * frame;
            pending_[base + 2 * i] = SampleAt(f);
            pending_[base + 2 * i + 1] = SampleAt(channels_ > 1 ? f + bytes : f);
        }
        buf->Unlock();
    }

    ComPtr<IMFSourceReader> reader_;
    bool float_ = true;
    UINT32 channels_ = 2, bits_ = 32;
    int rate_ = kRate;
    double duration_ = -1.0;
    double seekTo_ = -1.0;
    bool eof_ = false;
    std::vector<float> pending_;
    size_t pendingPos_ = 0;
};

} // namespace

bool CanReadCdImage(const std::wstring& cue)
{
    return CdImage().Load(cue);
}

bool CanUseSetupCd(const std::wstring& cue)
{
    return CdImage().Load(cue, true);
}

// ------------------------------------------------------------------------------------- deck

struct Song
{
    bool original = false;
    int number = 0;
    std::wstring path;
};

// Playlists, sources, crossfades and the mix (48 kHz stereo float). Not thread-safe by itself:
// MusicPlayer serialises the calls; the headless test calls it directly.
class MusicDeck
{
public:
    bool Init(const MusicOptions& o, const std::wstring& track, bool scripted)
    {
        opt_ = o;
        opt_.front = nullptr;
        volume_ = o.volume;
        slot_ = SlotOfTrack(track);
        // --music-slot: the playlist of a screen that is not the track's own (the S1 intro plays the
        // title song over its attract race, the S1 menus the menu song).
        if (!o.slot.empty())
        {
            bool known = false;
            for (const char* k : kSlots) known = known || o.slot == k;
            if (known) slot_ = o.slot;
            else LogWarn("Music: unknown slot %s (title, menu, map1..map6)", o.slot.c_str());
        }
        std::wstring cue = o.cue.empty() ? FindDefault(L"game\\Screamer\\cd\\Screamer.cue", track, false) : o.cue;
        if (!cue.empty() && cd_.Load(cue))
            cdOk_ = true;
        else if (o.cue.empty() && o.front && (o.source == MusicOptions::Source::Original ||
                 (o.source == MusicOptions::Source::Auto && !scripted)) && LoadFm(*o.front))
            fmOk_ = true;
        else if (o.source == MusicOptions::Source::Original ||
                 (o.source == MusicOptions::Source::Auto && (!scripted || !o.cue.empty())))
        {
            // The front end creates a new deck for each session in the same process.
            static std::once_flag warned;
            std::call_once(warned, [] {
                LogWarn("Music: CD image not found or unreadable. Open the downloaded setup to choose a CUE file.");
            });
        }
        const std::wstring dir = o.dir.empty() ? FindDefault(L"work\\agent_music\\new\\selected", track, true) : o.dir;
        if (!dir.empty()) ListFiles(dir);
        mode_ = o.source;
        if (mode_ == MusicOptions::Source::Auto)
            mode_ = scripted ? MusicOptions::Source::Off
                             : (cdOk_ || fmOk_ ? MusicOptions::Source::Original
                                      : (!files_.empty() ? MusicOptions::Source::New : MusicOptions::Source::Off));
        if (mode_ == MusicOptions::Source::New && files_.empty())
        {
            LogWarn("Music: no music files in %s%s", dir.empty() ? "work\\agent_music\\new\\selected" : WideToUtf8(dir).c_str(),
                    cdOk_ ? "; playing the CD tracks instead" : "");
            mode_ = cdOk_ ? MusicOptions::Source::Original : MusicOptions::Source::Off;
        }
        if (mode_ == MusicOptions::Source::Original && !cdOk_ && !fmOk_) mode_ = MusicOptions::Source::Off;
        if (fmOk_) LogInfo("Music: FM from local HMP and instrument banks, playlist '%s'", slot_.c_str());
        else if (mode_ == MusicOptions::Source::Original)
            LogInfo("Music: original CD tracks from %s (%d audio tracks), playlist '%s'", WideToUtf8(cd_.bin).c_str(),
                    cd_.AudioTracks(), slot_.c_str());
        else if (mode_ == MusicOptions::Source::New)
            LogInfo("Music: %zu new songs from %s, playlist '%s'", files_.size(), WideToUtf8(dir).c_str(), slot_.c_str());
        return mode_ != MusicOptions::Source::Off;
    }

    const std::string& Slot() const { return slot_; }
    double FromEnd() const { return opt_.fromEnd; }
    bool HasNew() const { return !files_.empty(); }
    bool HasOriginal() const { return cdOk_ || fmOk_; }
    bool HasFm() const { return fmOk_; }

    bool TestFm(const std::wstring& wav)
    {
        if (!fmOk_)
        {
            LogError("FM test requires an S1 pack and no CD image");
            return false;
        }
        auto source = OpenFm(fmOrder_[SlotIndex(slot_)]);
        if (!source || !source->Loops()) return false;
        const size_t frames = size_t(std::llround(source->Duration() * kRate));
        std::vector<float> pcm(frames * 2);
        if (source->Read(pcm.data(), frames) != frames) return false;
        float peak = 0;
        for (float sample : pcm) peak = std::max(peak, std::abs(sample));
        if (!(peak > 0 && peak < 1) || source->Saturated())
        {
            LogError("FM test: silent or clipped song (peak %.6f, chip saturated %d)", peak, int(source->Saturated()));
            return false;
        }
        for (size_t side = 0; side < 2; ++side)
            if (pcm[side] != 0.0f || pcm[(frames - 1) * 2 + side] != 0.0f) return false;
        float check[2048];
        for (size_t i = 0; i < frames;)
        {
            const size_t n = std::min(frames - i, size_t(1024));
            if (source->Read(check, n) != n || std::memcmp(check, pcm.data() + 2 * i, n * 2 * sizeof(float))) return false;
            i += n;
        }
        LogInfo("FM test: %zu frames, peak %.6f, identical second loop", frames, peak);
        return WriteWavStereo16(wav, pcm);
    }

    void UseSource(MusicOptions::Source s) { mode_ = s; }

    // Plays the slot's playlist from its first song; seekFromEnd > 0 starts that many seconds
    // before the end of the song (tests).
    void PlaySlot(const std::string& slot, double fade, double seekFromEnd = 0.0)
    {
        slot_ = slot;
        list_ = Playlist(slot);
        index_ = 0;
        if (list_.empty())
        {
            LogWarn("Music: empty playlist for %s", slot.c_str());
            return;
        }
        StartSong(fade, seekFromEnd);
    }

    void Next(bool manual)
    {
        if (list_.empty()) return;
        if (manual || opt_.repeatAll) index_ = (index_ + 1) % list_.size();
        StartSong(opt_.crossfade, 0.0);
    }

    void FadeOutAll(float seconds)
    {
        for (auto& v : voices_) SetRamp(*v, 0.0f, seconds);
        list_.clear();
    }

    void SetVolume(float v) { volume_ = std::clamp(v, 0.0f, 1.0f); }
    void SetMuted(bool m) { muted_ = m; }
    void SetPaused(bool p) { paused_ = p; }

    // Splits the block where the current song reaches its handover point (a crossfade before its
    // end), so the next song, or the same one when it loops, starts on that exact sample: a song
    // cut a whole number of bars plus the crossfade long (tools/music_check.py) then loops on the
    // beat whatever the buffer size.
    void Render(float* out, size_t frames)
    {
        while (frames > 0)
        {
            size_t n = frames;
            if (!list_.empty() && current_ && !current_->handedOver && !current_->src->Loops() && !(paused_ && pauseGain_ <= 0.0f))
            {
                const double d = current_->src->Duration();
                const double left = std::ceil((d - opt_.crossfade - current_->played) * kRate - 1e-6);
                if (d > 0.0 && left >= 1.0 && left < double(n)) n = size_t(left);
            }
            RenderBlock(out, n);
            out += 2 * n;
            frames -= n;
        }
    }

    void RenderBlock(float* out, size_t frames)
    {
        std::fill(out, out + frames * 2, 0.0f);
        const float rampStep = 1.0f / (0.05f * kRate); // 50 ms for volume, mute and pause
        if (paused_ && pauseGain_ <= 0.0f) return; // paused: the songs do not advance
        tmp_.resize(frames * 2);
        for (auto& v : voices_)
        {
            const size_t got = v->resampler.Process(*v->src, tmp_.data(), frames);
            for (size_t i = 0; i < got; ++i)
            {
                if (v->gain != v->target)
                    v->gain = v->gain < v->target ? std::min(v->target, v->gain + v->step) : std::max(v->target, v->gain - v->step);
                out[2 * i] += tmp_[2 * i] * v->gain;
                out[2 * i + 1] += tmp_[2 * i + 1] * v->gain;
            }
            v->played += double(got) / kRate;
            if (got < frames) v->ended = true;
        }
        for (size_t i = 0; i < frames; ++i)
        {
            const float want = muted_ ? 0.0f : volume_ * volume_; // squared: closer to perceived loudness
            master_ = master_ < want ? std::min(want, master_ + rampStep) : std::max(want, master_ - rampStep);
            const float pw = paused_ ? 0.0f : 1.0f;
            pauseGain_ = pauseGain_ < pw ? std::min(pw, pauseGain_ + rampStep) : std::max(pw, pauseGain_ - rampStep);
            const float g = master_ * pauseGain_;
            out[2 * i] = std::clamp(out[2 * i] * g, -1.0f, 1.0f);
            out[2 * i + 1] = std::clamp(out[2 * i + 1] * g, -1.0f, 1.0f);
        }
        // The current song hands over to the next one a crossfade before its end; songs that
        // ended or faded out are dropped.
        if (!list_.empty() && current_ && !current_->handedOver && !current_->src->Loops())
        {
            const double d = current_->src->Duration();
            if (current_->ended || (d > 0.0 && current_->played + 0.5 / kRate >= d - opt_.crossfade)) Next(false);
        }
        voices_.erase(std::remove_if(voices_.begin(), voices_.end(),
                                     [](const std::unique_ptr<Voice>& v) {
                                         return v->ended || (v->target == 0.0f && v->gain == 0.0f);
                                     }),
                      voices_.end());
        if (std::none_of(voices_.begin(), voices_.end(), [this](const std::unique_ptr<Voice>& v) { return v.get() == current_; }))
            current_ = nullptr;
        if (!list_.empty() && voices_.empty()) Next(false);
    }

    void Close()
    {
        voices_.clear();
        current_ = nullptr;
        list_.clear();
    }

private:
    struct Voice
    {
        std::unique_ptr<PcmSource> src;
        MusicResampler<PcmSource> resampler;
        float gain = 0.0f, target = 1.0f, step = 1.0f;
        double played = 0.0;
        bool ended = false;
        bool handedOver = false;
    };

    static void SetRamp(Voice& v, float target, float seconds)
    {
        v.target = target;
        v.step = seconds > 0.0f ? 1.0f / (seconds * kRate) : 1.0f;
    }

    void ListFiles(const std::wstring& dir)
    {
        WIN32_FIND_DATAW fd;
        HANDLE h = FindFirstFileW(Join(dir, L"*").c_str(), &fd);
        if (h == INVALID_HANDLE_VALUE) return;
        do
        {
            if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
            const std::wstring name = Lower(fd.cFileName);
            for (const wchar_t* ext : {L".flac", L".wav", L".mp3", L".m4a", L".aac", L".wma"})
            {
                const size_t n = wcslen(ext);
                if (name.size() > n && name.compare(name.size() - n, n, ext) == 0)
                {
                    files_.push_back(Join(dir, fd.cFileName));
                    break;
                }
            }
        } while (FindNextFileW(h, &fd));
        FindClose(h);
        std::sort(files_.begin(), files_.end(), [](const std::wstring& a, const std::wstring& b) { return Lower(a) < Lower(b); });
        // Optional playlist.txt: "map1 = song_a.flac, song_b.flac" per line.
        std::ifstream f(Join(dir, L"playlist.txt"));
        std::string line;
        while (std::getline(f, line))
        {
            const size_t eq = line.find('=');
            if (line.empty() || line[0] == '#' || eq == std::string::npos) continue;
            std::string slot = line.substr(0, eq);
            slot.erase(std::remove_if(slot.begin(), slot.end(), [](char c) { return std::isspace(static_cast<unsigned char>(c)) != 0; }),
                       slot.end());
            std::stringstream ss(line.substr(eq + 1));
            std::string item;
            while (std::getline(ss, item, ','))
            {
                item.erase(0, item.find_first_not_of(" \t"));
                item.erase(item.find_last_not_of(" \t\r") + 1);
                if (!item.empty()) playlistFile_[slot].push_back(Join(dir, Utf8ToWide(item)));
            }
        }
    }

    bool LoadFm(const FrontEndPack& pack)
    {
        const auto* table = pack.Table("MENU.DTR");
        std::vector<uint8_t> data;
        if (!table || !FrontEndPack::ReadMember(*table, data, 1 << 20) ||
            !S1Fm::ReadOrder(std::string(data.begin(), data.end()), fmOrder_) || fmOrder_.size() != kSlotCount)
        {
            LogWarn("Music: missing or invalid FM song order in MENU.DTR");
            return false;
        }
        auto member = [&](const std::string& name) {
            if (fmData_.count(name)) return true;
            const auto& files = pack.Music();
            const auto entry = std::find_if(files.begin(), files.end(), [&](const FrontEndMember& m) { return m.name == name; });
            if (entry != files.end() && FrontEndPack::ReadMember(*entry, fmData_[name], 1 << 20)) return true;
            LogWarn("Music: missing or unreadable %s", name.c_str());
            return false;
        };
        if (!member("MELODIC.BNK") || !member("DRUM.BNK")) return false;
        for (int id : fmOrder_)
            if (!member("MUSIC" + std::to_string(id) + ".HMP")) return false;
        return true;
    }

    // The slot's own songs first, then the others (all slots' songs once each).
    std::vector<Song> Playlist(const std::string& slot) const
    {
        std::vector<Song> out;
        if (mode_ == MusicOptions::Source::Original)
        {
            const int* order = fmOk_ ? fmOrder_.data() : kCdTrackOfSlot;
            const int own = order[SlotIndex(slot)];
            out.push_back({true, own, {}});
            for (int i = 2; i < kSlotCount; ++i) // races, then menu and title
            {
                const int t = order[i];
                if (std::none_of(out.begin(), out.end(), [t](const Song& s) { return s.number == t; })) out.push_back({true, t, {}});
            }
            for (int t : {order[1], order[0]})
                if (std::none_of(out.begin(), out.end(), [t](const Song& s) { return s.number == t; })) out.push_back({true, t, {}});
        }
        else if (mode_ == MusicOptions::Source::New)
        {
            auto it = playlistFile_.find(slot);
            if (it != playlistFile_.end())
                for (const auto& p : it->second) out.push_back({false, 0, p});
            const std::wstring prefix = Utf8ToWide(slot);
            for (const auto& p : files_)
            {
                const std::wstring n = Lower(FileName(p));
                const bool mine = n.compare(0, prefix.size(), prefix) == 0 && n.size() > prefix.size() &&
                                  !iswdigit(n[prefix.size()]);
                if (mine && std::none_of(out.begin(), out.end(), [&](const Song& s) { return s.path == p; }))
                    out.push_back({false, 0, p});
            }
            for (const auto& p : files_)
                if (std::none_of(out.begin(), out.end(), [&](const Song& s) { return s.path == p; })) out.push_back({false, 0, p});
        }
        return out;
    }

    std::unique_ptr<FmSource> OpenFm(int number)
    {
        const std::string name = "MUSIC" + std::to_string(number) + ".HMP";
        S1Fm::Song song;
        std::string error;
        if (!S1Fm::Compile(fmData_.at(name), fmData_.at("MELODIC.BNK"), fmData_.at("DRUM.BNK"), song, error))
        {
            LogWarn("Music: %s: %s", name.c_str(), error.c_str());
            return nullptr;
        }
        LogInfo("Music: %s, %zu notes, %zu releases, %zu voices", name.c_str(), song.notes, song.releases, song.maxVoices);
        auto source = std::make_unique<FmSource>();
        if (source->Open(name, std::move(song), !opt_.repeatAll)) return source;
        return nullptr;
    }

    std::unique_ptr<PcmSource> Open(const Song& s)
    {
        if (s.original && fmOk_) return OpenFm(s.number);
        if (s.original)
        {
            auto c = std::make_unique<CdTrackSource>();
            if (c->Open(cd_, s.number)) return c;
            LogWarn("Music: cannot read CD track %d", s.number);
            return nullptr;
        }
        auto m = std::make_unique<MfSource>();
        if (m->Open(s.path)) return m;
        LogWarn("Music: cannot decode %s", WideToUtf8(s.path).c_str());
        return nullptr;
    }

    void StartSong(double fade, double seekFromEnd)
    {
        for (size_t tries = 0; tries < list_.size(); ++tries)
        {
            auto src = Open(list_[index_]);
            if (!src)
            {
                if (fmOk_ && list_[index_].original) break; // a bad local song must not silently change the slot
                index_ = (index_ + 1) % list_.size();
                continue;
            }
            auto v = std::make_unique<Voice>();
            v->src = std::move(src);
            v->resampler.Init(v->src->Rate());
            if (seekFromEnd > 0.0 && v->src->Duration() > seekFromEnd)
            {
                v->played = v->src->Duration() - seekFromEnd;
                v->src->Seek(v->played);
            }
            const float f = static_cast<float>(std::max(0.05, fade));
            v->gain = 0.0f;
            SetRamp(*v, 1.0f, f);
            for (auto& old : voices_) SetRamp(*old, 0.0f, f);
            if (current_) current_->handedOver = true;
            LogInfo("Music: %s (%.2f s, %d Hz)%s", v->src->Name().c_str(), v->src->Duration(), v->src->Rate(),
                    fade > 0.1 ? ", crossfade" : "");
            current_ = v.get();
            voices_.push_back(std::move(v));
            return;
        }
        LogWarn("Music: nothing playable in the playlist");
        list_.clear();
    }

    MusicOptions opt_;
    MusicOptions::Source mode_ = MusicOptions::Source::Off;
    CdImage cd_;
    bool cdOk_ = false;
    bool fmOk_ = false;
    std::vector<int> fmOrder_;
    std::map<std::string, std::vector<uint8_t>> fmData_;
    std::vector<std::wstring> files_;
    std::map<std::string, std::vector<std::wstring>> playlistFile_;
    std::string slot_ = "title";
    std::vector<Song> list_;
    size_t index_ = 0;
    std::vector<std::unique_ptr<Voice>> voices_;
    Voice* current_ = nullptr;
    std::vector<float> tmp_;
    float volume_ = 0.8f, master_ = 0.0f, pauseGain_ = 1.0f;
    bool muted_ = false, paused_ = false;
};

// ------------------------------------------------------------------------------------- options

bool ParseMusicArg(int argc, wchar_t** argv, int& i, MusicOptions& o)
{
    const std::wstring a = argv[i];
    auto value = [&](std::wstring& out) {
        if (i + 1 >= argc) return false;
        out = argv[++i];
        return true;
    };
    std::wstring v;
    if (a == L"--music" && value(v))
    {
        if (v == L"original") o.source = MusicOptions::Source::Original;
        else if (v == L"new") o.source = MusicOptions::Source::New;
        else if (v == L"off") o.source = MusicOptions::Source::Off;
        else LogWarn("--music %s: expected original, new or off", WideToUtf8(v).c_str());
    }
    else if (a == L"--music-volume" && value(v))
    {
        const float f = static_cast<float>(_wtof(v.c_str()));
        o.volume = std::clamp(f > 1.0f ? f / 100.0f : f, 0.0f, 1.0f); // 0..1 or 0..100
    }
    else if (a == L"--music-dir" && value(v)) o.dir = v;
    else if (a == L"--music-slot" && value(v)) o.slot = WideToUtf8(v);
    else if (a == L"--music-cue" && value(v)) o.cue = v;
    else if (a == L"--music-crossfade" && value(v)) o.crossfade = std::max(0.0f, static_cast<float>(_wtof(v.c_str())));
    else if (a == L"--music-repeat" && value(v)) o.repeatAll = v == L"all";
    else if (a == L"--music-test" && value(v)) o.testWav = v;
    else if (a == L"--opl-test" && value(v)) o.oplTestWav = v;
    else if (a == L"--fm-test" && value(v)) o.fmTestWav = v;
    else if (a == L"--music-test-seconds" && value(v)) o.testSeconds = std::max(1.0, _wtof(v.c_str()));
    else if (a == L"--music-play-test" && value(v)) o.playTestSeconds = std::max(1.0, _wtof(v.c_str()));
    else if (a == L"--music-from-end" && value(v)) o.fromEnd = std::max(0.0, _wtof(v.c_str()));
    else if (a == L"--s1-sound-test" && value(v)) o.soundTestWav = v;
    else return false;
    return true;
}

// ------------------------------------------------------------------------------------- player

namespace
{
struct VoiceCallback : IXAudio2VoiceCallback
{
    HANDLE event = nullptr;
    void STDMETHODCALLTYPE OnBufferEnd(void*) override { SetEvent(event); }
    void STDMETHODCALLTYPE OnStreamEnd() override {}
    void STDMETHODCALLTYPE OnVoiceProcessingPassEnd() override {}
    void STDMETHODCALLTYPE OnVoiceProcessingPassStart(UINT32) override {}
    void STDMETHODCALLTYPE OnBufferStart(void*) override {}
    void STDMETHODCALLTYPE OnLoopEnd(void*) override {}
    void STDMETHODCALLTYPE OnVoiceError(void*, HRESULT) override {}
};
} // namespace

MusicPlayer::MusicPlayer() = default;

MusicPlayer::~MusicPlayer() { Shutdown(); }

bool MusicPlayer::Start(const MusicOptions& o, const std::wstring& track, bool scriptedRun)
{
    deck_ = std::make_unique<MusicDeck>();
    music_ = deck_->Init(o, track, scriptedRun);
    effects_ = o.effects;
    if (!music_ && !effects_) // no music and no effects: no player
    {
        deck_.reset();
        return false;
    }
    volume_ = o.volume;
    event_ = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    quit_ = false;
    thread_ = std::thread([this] { ThreadMain(); });
    return true;
}

bool MusicPlayer::StartOffline(const MusicOptions& o, const std::wstring& track, bool scriptedRun)
{
    mf_ = SUCCEEDED(MFStartup(MF_VERSION, MFSTARTUP_LITE)); // new songs are decoded by Media Foundation
    deck_ = std::make_unique<MusicDeck>();
    music_ = deck_->Init(o, track, scriptedRun);
    effects_ = o.effects;
    volume_ = o.volume;
    offline_ = true;
    if (music_) deck_->PlaySlot(deck_->Slot(), 0.1, deck_->FromEnd());
    return music_ || effects_;
}

void MusicPlayer::RestartRace()
{
    std::lock_guard<std::mutex> lock(mutex_);
    sfx_.StopAll();
    limiter_ = PeakLimiter{};
    next_ = finish_ = false;
    restart_ = music_;
}

void MusicPlayer::ApplyControls()
{
    // Keep decoder work on the playback thread. The live device keeps its queue and
    // we reuse the race's playlist and samples instead of starting another player.
    if (restart_)
    {
        deck_->Close();
        deck_->PlaySlot(deck_->Slot(), 0.1, deck_->FromEnd());
        restart_ = false;
    }
    deck_->SetVolume(volume_ * fade_);
    deck_->SetMuted(muted_);
    deck_->SetPaused(paused_);
    if (next_) deck_->Next(true);
    if (finish_ && music_) deck_->PlaySlot("menu", 3.0);
    next_ = finish_ = false;
}

void MusicPlayer::RenderMix(float* lr, size_t frames)
{
    deck_->Render(lr, frames); // silence when the deck has no music
    if (!effects_) return;     // a session without effects: the music exactly as before
    // The effects at the music's master level (the shared volume, squared like the music's), whatever its fades.
    sfx_.Mix(lr, frames, volume_ * volume_);
    limiter_.Process(lr, frames);
}

void MusicPlayer::RenderOffline(float* lr, size_t frames)
{
    if (!offline_ || !deck_)
    {
        std::fill(lr, lr + frames * 2, 0.0f);
        return;
    }
    std::lock_guard<std::mutex> lock(mutex_);
    ApplyControls();
    RenderMix(lr, frames);
}

void MusicPlayer::SetEffectSample(int number, std::vector<float> mono)
{
    std::lock_guard<std::mutex> lock(mutex_);
    sfx_.SetSample(number, std::move(mono));
}

void MusicPlayer::PlayEffect(const S1SoundCue& cue)
{
    std::lock_guard<std::mutex> lock(mutex_);
    if (effects_) sfx_.Play(cue);
}

void MusicPlayer::SetEngine(float rpm01, bool running)
{
    std::lock_guard<std::mutex> lock(mutex_);
    if (effects_) sfx_.SetEngine(rpm01, running);
}

size_t MusicPlayer::SfxSampleLength(int number)
{
    std::lock_guard<std::mutex> lock(mutex_);
    return sfx_.SampleLength(number);
}

float MusicPlayer::MinLimiterGain()
{
    std::lock_guard<std::mutex> lock(mutex_);
    return limiter_.MinGain();
}

void MusicPlayer::ThreadMain()
{
    // Everything audio lives on this thread: COM, Media Foundation, XAudio2, the decoders.
    const bool com = SUCCEEDED(CoInitializeEx(nullptr, COINIT_MULTITHREADED));
    const bool mf = SUCCEEDED(MFStartup(MF_VERSION, MFSTARTUP_LITE));
    ComPtr<IXAudio2> xa;
    IXAudio2MasteringVoice* master = nullptr;
    IXAudio2SourceVoice* voice = nullptr;
    VoiceCallback cb;
    cb.event = event_;
    WAVEFORMATEX wf = {};
    wf.wFormatTag = WAVE_FORMAT_IEEE_FLOAT;
    wf.nChannels = 2;
    wf.nSamplesPerSec = kRate;
    wf.wBitsPerSample = 32;
    wf.nBlockAlign = 8;
    wf.nAvgBytesPerSec = kRate * 8;
    bool ok = mf && SUCCEEDED(XAudio2Create(&xa, 0, XAUDIO2_DEFAULT_PROCESSOR)) && SUCCEEDED(xa->CreateMasteringVoice(&master)) &&
              SUCCEEDED(xa->CreateSourceVoice(&voice, &wf, 0, XAUDIO2_DEFAULT_FREQ_RATIO, &cb));
    if (!ok) LogWarn("Music: no audio output (XAudio2 / default device unavailable)");
    // A session with effects (the S1 menu sounds) renders 10 ms blocks, so that a sound follows its key within about
    // 40 ms; the other sessions keep their 50 ms blocks.
    const size_t block = effects_ ? kBlock / 5 : kBlock;
    std::vector<float> bufs[kBuffers];
    for (auto& b : bufs) b.resize(block * 2);
    if (ok)
    {
        if (music_)
        {
            std::lock_guard<std::mutex> lock(mutex_);
            deck_->PlaySlot(deck_->Slot(), 0.1, deck_->FromEnd());
        }
        voice->Start();
    }
    ready_ = true;
    int next = 0;
    int64_t fadeFrames = -1;
    while (ok)
    {
        XAUDIO2_VOICE_STATE st = {};
        voice->GetState(&st, XAUDIO2_VOICE_NOSAMPLESPLAYED);
        if (quit_ && fadeFrames < 0)
        {
            std::lock_guard<std::mutex> lock(mutex_);
            deck_->FadeOutAll(0.25f);
            fadeFrames = kRate / 4 + int64_t(block);
        }
        while (st.BuffersQueued < UINT32(kBuffers) && fadeFrames != 0)
        {
            {
                std::lock_guard<std::mutex> lock(mutex_);
                ApplyControls();
                RenderMix(bufs[next].data(), block);
            }
            XAUDIO2_BUFFER b = {};
            b.AudioBytes = UINT32(block * 8);
            b.pAudioData = reinterpret_cast<const BYTE*>(bufs[next].data());
            voice->SubmitSourceBuffer(&b);
            next = (next + 1) % kBuffers;
            ++st.BuffersQueued;
            if (fadeFrames > 0) fadeFrames = std::max<int64_t>(0, fadeFrames - int64_t(block));
        }
        if (fadeFrames == 0 && st.BuffersQueued == 0) break; // the fade-out has played
        WaitForSingleObject(event_, fadeFrames == 0 ? 20 : (effects_ ? 20 : 100));
    }
    if (voice)
    {
        voice->Stop();
        voice->FlushSourceBuffers();
        voice->DestroyVoice();
    }
    if (master) master->DestroyVoice();
    xa.Reset();
    {
        std::lock_guard<std::mutex> lock(mutex_);
        deck_->Close();
    }
    if (mf) MFShutdown();
    if (com) CoUninitialize();
}

void MusicPlayer::Update(bool paused)
{
    if (!deck_) return;
    std::lock_guard<std::mutex> lock(mutex_);
    paused_ = paused;
}

void MusicPlayer::OnKey(UINT vk)
{
    if (!deck_) return;
    std::lock_guard<std::mutex> lock(mutex_);
    switch (vk)
    {
    case 'M':
        muted_ = !muted_;
        LogInfo("Music %s", muted_ ? "muted" : "on");
        break;
    case 'N': next_ = true; break;
    case VK_OEM_PLUS:
    case VK_ADD:
    case VK_OEM_MINUS:
    case VK_SUBTRACT:
        volume_ = std::clamp(volume_ + ((vk == VK_OEM_PLUS || vk == VK_ADD) ? 0.1f : -0.1f), 0.0f, 1.0f);
        volume_ = std::round(volume_ * 10.0f) / 10.0f;
        LogInfo("Music volume %d%%", int(std::lround(volume_ * 100.0f)));
        break;
    default: break;
    }
}

void MusicPlayer::SetFade(float level)
{
    std::lock_guard<std::mutex> lock(mutex_); // also before Start: the first block already has it
    fade_ = std::clamp(level, 0.0f, 1.0f);
}

void MusicPlayer::RaceFinished()
{
    if (!deck_) return;
    std::lock_guard<std::mutex> lock(mutex_);
    finish_ = true;
}

void MusicPlayer::Shutdown()
{
    if (offline_ && deck_)
    {
        deck_->Close();
        offline_ = false;
    }
    if (mf_)
    {
        MFShutdown();
        mf_ = false;
    }
    if (thread_.joinable())
    {
        quit_ = true;
        SetEvent(event_);
        thread_.join();
    }
    if (event_)
    {
        CloseHandle(event_);
        event_ = nullptr;
    }
    deck_.reset();
}

// ------------------------------------------------------------------------------------- tests

bool WriteWavStereo16(const std::wstring& path, const std::vector<float>& lr, int rate)
{
    std::ofstream f(path, std::ios::binary);
    if (!f) return false;
    const uint32_t dataBytes = uint32_t(lr.size() * 2);
    auto u32 = [&](uint32_t v) { f.write(reinterpret_cast<const char*>(&v), 4); };
    auto u16 = [&](uint16_t v) { f.write(reinterpret_cast<const char*>(&v), 2); };
    f.write("RIFF", 4);
    u32(36 + dataBytes);
    f.write("WAVEfmt ", 8);
    u32(16);
    u16(1);
    u16(2);
    u32(uint32_t(rate));
    u32(uint32_t(rate) * 4);
    u16(4);
    u16(16);
    f.write("data", 4);
    u32(dataBytes);
    std::vector<int16_t> pcm(lr.size());
    for (size_t i = 0; i < lr.size(); ++i) pcm[i] = int16_t(std::lround(std::clamp(lr[i], -1.0f, 1.0f) * 32767.0f));
    f.write(reinterpret_cast<const char*>(pcm.data()), std::streamsize(pcm.size() * 2));
    return bool(f);
}

namespace
{
bool WriteWav16(const std::wstring& path, const std::vector<float>& lr) { return WriteWavStereo16(path, lr, kRate); }

// 20 s (default): the track's original song from 8 s before its end (the end of a song hands over
// to the next with a crossfade), the new music at 45% of the run, volume 50% at 70%, pause at 80%
// for 5% of the run, then resume.
int MixTest(const MusicOptions& opt, const std::wstring& track)
{
    MusicOptions o = opt;
    if (o.source == MusicOptions::Source::Auto || o.source == MusicOptions::Source::Off) o.source = MusicOptions::Source::Original;
    MusicDeck deck;
    if (!deck.Init(o, track, false)) return 1;
    const bool both = deck.HasOriginal() && deck.HasNew();
    const size_t total = size_t(o.testSeconds * kRate);
    std::vector<float> mix(total * 2);
    deck.PlaySlot(deck.Slot(), 0.1, 8.0);
    const size_t tNew = size_t(0.45 * double(total)), tVol = size_t(0.70 * double(total)), tPause = size_t(0.80 * double(total)),
                 tResume = size_t(0.85 * double(total));
    const size_t block = 480; // 10 ms
    for (size_t at = 0; at < total; at += block)
    {
        if (at <= tNew && tNew < at + block && both)
        {
            deck.UseSource(MusicOptions::Source::New);
            deck.PlaySlot(deck.Slot(), o.crossfade);
        }
        if (at <= tVol && tVol < at + block) deck.SetVolume(o.volume * 0.5f);
        if (at <= tPause && tPause < at + block) deck.SetPaused(true);
        if (at <= tResume && tResume < at + block) deck.SetPaused(false);
        deck.Render(mix.data() + at * 2, std::min(block, total - at));
    }
    deck.Close();
    // Per-second level, the largest sample step (a click shows as an outlier), clipped samples.
    double maxStep = 0.0;
    size_t maxStepAt = 0, clipped = 0;
    for (size_t i = 1; i < total; ++i)
        for (int c = 0; c < 2; ++c)
        {
            const double s = std::abs(double(mix[2 * i + c]) - mix[2 * (i - 1) + c]);
            if (s > maxStep)
            {
                maxStep = s;
                maxStepAt = i;
            }
            clipped += std::abs(mix[2 * i + c]) >= 0.999f ? 1 : 0;
        }
    std::string levels;
    int silentSeconds = 0;
    for (size_t s = 0; s + kRate <= total; s += kRate)
    {
        double e = 0.0;
        for (size_t i = s * 2; i < (s + kRate) * 2; ++i) e += double(mix[i]) * mix[i];
        const double dbfs = 10.0 * std::log10(std::max(e / (kRate * 2.0), 1e-12));
        char b[16];
        snprintf(b, sizeof(b), " %.0f", dbfs);
        levels += b;
        silentSeconds += dbfs < -50.0 ? 1 : 0;
    }
    LogInfo("Music test: %.1f s, RMS dBFS per second:%s", o.testSeconds, levels.c_str());
    LogInfo("Music test: largest sample step %.3f at %.3f s, clipped samples %zu, silent seconds %d (pause expected)", maxStep,
            double(maxStepAt) / kRate, clipped, silentSeconds);
    if (!both) LogWarn("Music test: only %s available", deck.HasFm() ? "FM" : deck.HasOriginal() ? "the CD tracks" : "new music");
    if (!WriteWav16(o.testWav, mix))
    {
        LogError("Cannot write %s", WideToUtf8(o.testWav).c_str());
        return 1;
    }
    LogInfo("Music test written to %s", WideToUtf8(o.testWav).c_str());
    return silentSeconds <= 2 ? 0 : 1;
}

int PlayTest(const MusicOptions& opt, const std::wstring& track)
{
    MusicOptions o = opt;
    if (o.source == MusicOptions::Source::Auto) o.source = MusicOptions::Source::Original;
    MusicPlayer p;
    if (!p.Start(o, track, false)) return 1;
    const auto t0 = std::chrono::steady_clock::now();
    bool switched = false;
    for (;;)
    {
        const double t = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        if (t >= o.playTestSeconds) break;
        if (!switched && t >= o.playTestSeconds * 0.5)
        {
            p.OnKey('N');
            switched = true;
        }
        Sleep(20);
    }
    p.Shutdown();
    LogInfo("Music play test: %.1f s", o.playTestSeconds);
    return 0;
}
} // namespace

int RunMusicTest(const MusicOptions& o, const std::wstring& track)
{
    if (!o.fmTestWav.empty())
    {
        MusicDeck deck;
        return deck.Init(o, track, false) && deck.TestFm(o.fmTestWav) ? 0 : 1;
    }
    if (!o.oplTestWav.empty())
    {
        // A single carrier near 440 Hz, with a quarter second of quiet at either end.
        const std::vector<Opl::Write> writes = {
            {0, 0x40, 63}, {0, 0x23, 0x21}, {0, 0x43, 12}, {0, 0x63, 0xf0}, {0, 0x83, 0x0f},
            {0, 0xa0, 0x44}, {kRate / 4, 0xb0, 0x32}, {3 * kRate / 4, 0xb0, 0x12}};
        std::vector<float> pcm;
        if (!Opl::Render(Opl::Chip::OPL2, writes, kRate, pcm) || !WriteWavStereo16(o.oplTestWav, pcm))
        {
            LogError("Cannot write OPL test to %s", WideToUtf8(o.oplTestWav).c_str());
            return 1;
        }
        return 0;
    }
    if (!o.testWav.empty())
    {
        if (FAILED(MFStartup(MF_VERSION, MFSTARTUP_LITE)))
        {
            LogError("Media Foundation unavailable");
            return 1;
        }
        const int rc = MixTest(o, track);
        MFShutdown();
        return rc;
    }
    return PlayTest(o, track);
}
