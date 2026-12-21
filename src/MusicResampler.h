#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

constexpr int kMusicRate = 48000; // the player's mix rate

// Source rate -> 48 kHz: windowed-sinc interpolation (32 taps, Kaiser beta 8, 256 phases with
// linear interpolation between them), cutoff at 92% of the lower Nyquist frequency.
template<class Source>
class MusicResampler
{
public:
    void Init(int srcRate)
    {
        pass_ = srcRate == kMusicRate;
        step_ = double(srcRate) / kMusicRate;
        buf_.assign(size_t(kHalf) * 2, 0.0f); // history before the first sample
        avail_ = kHalf;
        pos_ = kHalf;
        endPos_ = 1e300;
        eof_ = false;
        if (pass_) return;
        const double fc = 0.92 * std::min(1.0, double(kMusicRate) / srcRate);
        table_.resize(size_t(kPhases + 1) * kTaps);
        for (int p = 0; p <= kPhases; ++p)
        {
            double sum = 0.0;
            for (int k = 0; k < kTaps; ++k)
            {
                const double t = (k - (kHalf - 1)) - double(p) / kPhases; // tap distance from the read position
                const double x = 3.14159265358979323846 * fc * t;
                const double sinc = std::abs(x) < 1e-9 ? 1.0 : std::sin(x) / x;
                const double w = t / (kHalf + 0.5);
                const double win = std::abs(w) >= 1.0 ? 0.0 : BesselI0(8.0 * std::sqrt(1.0 - w * w)) / BesselI0(8.0);
                table_[size_t(p) * kTaps + k] = float(fc * sinc * win);
                sum += fc * sinc * win;
            }
            for (int k = 0; k < kTaps; ++k) table_[size_t(p) * kTaps + k] = float(table_[size_t(p) * kTaps + k] / sum);
        }
    }

    // Writes up to n frames; fewer only when the source has ended.
    size_t Process(Source& src, float* out, size_t n)
    {
        if (pass_) return src.Read(out, n);
        for (size_t o = 0; o < n; ++o)
        {
            if (pos_ >= endPos_) return o;
            int64_t i = int64_t(pos_);
            while (i + kHalf >= avail_ && Fill(src)) {}
            if (i + kHalf >= avail_) return o;
            const double pf = (pos_ - double(i)) * kPhases;
            const int p = std::min(int(pf), kPhases - 1);
            const float t = float(pf - p);
            const float* h0 = &table_[size_t(p) * kTaps];
            const float* h1 = h0 + kTaps;
            const float* x = &buf_[size_t(i - (kHalf - 1)) * 2];
            float l = 0.0f, r = 0.0f;
            for (int k = 0; k < kTaps; ++k)
            {
                const float h = h0[k] + t * (h1[k] - h0[k]);
                l += h * x[2 * k];
                r += h * x[2 * k + 1];
            }
            out[2 * o] = l;
            out[2 * o + 1] = r;
            pos_ += step_;
            i = int64_t(pos_);
            if (i > 8192 + kHalf) // drop consumed history
            {
                const int64_t drop = i - kHalf;
                buf_.erase(buf_.begin(), buf_.begin() + size_t(drop) * 2);
                avail_ -= drop;
                pos_ -= double(drop);
                endPos_ -= double(drop);
            }
        }
        return n;
    }

private:
    static constexpr int kHalf = 16, kTaps = 32, kPhases = 256;

    static double BesselI0(double x)
    {
        double sum = 1.0, term = 1.0;
        for (int k = 1; k < 30; ++k)
        {
            term *= (x / (2.0 * k)) * (x / (2.0 * k));
            sum += term;
        }
        return sum;
    }

    bool Fill(Source& src)
    {
        if (eof_) return false;
        constexpr size_t chunk = 2048;
        const size_t base = buf_.size();
        buf_.resize(base + chunk * 2);
        const size_t got = src.Read(buf_.data() + base, chunk);
        buf_.resize(base + got * 2);
        avail_ += int64_t(got);
        if (got < chunk)
        {
            eof_ = true;
            endPos_ = double(avail_); // past the last real frame
            buf_.resize(buf_.size() + size_t(kHalf + 1) * 2, 0.0f);
            avail_ += kHalf + 1;
        }
        return true;
    }

    bool pass_ = true;
    double step_ = 1.0, pos_ = 0.0, endPos_ = 1e300;
    int64_t avail_ = 0;
    bool eof_ = false;
    std::vector<float> buf_, table_;
};
