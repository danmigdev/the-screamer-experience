#pragma once

#include <algorithm>
#include <cstdint>
#include <cmath>
#include <cstdlib>
#include <vector>

namespace mountain
{
// Follow a single continuous face in each column. White snow can join
// two pieces of rock, but a white cloud cannot start or extend a ridge.
struct Face
{
    int start = -1, last = -1, top = 0, depth = 0;

    void Sample(int y, bool rock, bool snow, int maxGap)
    {
        if (rock)
        {
            if (start < 0 || y - last > maxGap) start = y;
            last = y;
            if (y + 1 - start > depth)
            {
                top = start;
                depth = y + 1 - start;
            }
        }
        else if (!snow) start = -1;
    }
};

inline bool Ridge(const std::vector<Face>& faces, int h, int step)
{
    // Reject short roof lines, level water and vertical building edges.
    const int w = int(faces.size());
    int broad = 0, slopes = 0, peak = h, valley = 0;
    for (int x = 0; x < w; ++x)
    {
        const Face& a = faces[x];
        const Face& b = faces[(x + step) % w];
        if (a.depth < h / 16) continue;
        ++broad;
        peak = std::min(peak, a.top);
        valley = std::max(valley, a.top);
        const int change = std::abs(a.top - b.top);
        if (b.depth >= h / 16 && change >= std::max(1, step / 3) && change <= 3 * step) ++slopes;
    }
    return broad > w / 2 && slopes > w / 8 && valley - peak > h / 32;
}

// Recover a fractional crest in the resampler's mixed band. Project
// each pixel onto a local sky-to-rock gradient and sum its coverage.
inline void CleanCrest(std::vector<uint8_t>& rgba, const std::vector<Face>& faces, int h, int step)
{
    if (step < 4) return;
    const int w = int(faces.size());
    std::vector<float> edge(w), blend(w), centre(w);
    std::vector<int> air(w, -1);
    for (int x = 0; x < w; ++x)
    {
        const Face& f = faces[x];
        if (f.depth < 4 * step || f.top < 2 * step || f.top + step >= h) continue;
        // A steep cliff can leave blue spill above the slope-limited
        // profile. Walk through that connected fringe to clean sky.
        air[x] = f.top - 2 * step;
        const int stop = std::max(0, f.top - 6 * step);
        const uint8_t* sky = &rgba[4 * (air[x] * w + x)];
        const int blue = rgba[4 * (stop * w + x) + 2];
        while (air[x] > stop && (sky[2] < blue - 12 || sky[2] <= sky[0] + 12))
        {
            sky -= 4 * w;
            --air[x];
        }
        const uint8_t* stone = &rgba[4 * ((f.top + step) * w + x)];
        if (sky[2] <= sky[0] + 12 || sky[2] <= sky[1] + 4) continue;
        int range = 0;
        for (int c = 0; c < 3; ++c) range += (stone[c] - sky[c]) * (stone[c] - sky[c]);
        if (range < 24 * 24) continue;
        float coverage = 0, mixed = 0;
        for (int i = 1; i < f.top + step - air[x]; ++i)
        {
            const uint8_t* p = sky + 4 * w * i;
            int along = 0;
            for (int c = 0; c < 3; ++c) along += (p[c] - sky[c]) * (stone[c] - sky[c]);
            const float a = std::clamp(float(along) / float(range), 0.0f, 1.0f);
            coverage += a;
            mixed += 4 * a * (1 - a);
        }
        edge[x] = float(f.top) + std::clamp(float(step) - coverage - 0.5f, -float(step), 0.0f);
        blend[x] = std::clamp((mixed - 1) / float(step / 2), 0.0f, 1.0f);
    }

    // Follow the slope through neighbouring columns. Reject unrelated
    // faces and keep original rock, sky and snow outside this band.
    for (int x = 0; x < w; ++x)
    {
        centre[x] = float(faces[x].top);
        if (air[x] < 0) continue;
        // A bright layer of cloud can touch the rock. Keep clear sky
        // samples unshaded even when the fitted edge is slightly higher.
        float outside = centre[x] - 0.5f * float(step);
        for (int dy = -step / 2; dy <= step / 2; ++dy)
        {
            const int y = faces[x].top + dy;
            const uint8_t* p = &rgba[4 * (y * w + x)];
            if (p[2] > 232 && p[2] > p[1] && p[2] - p[1] > p[1] - p[0] + 4)
                outside = float(y);
        }
        float weighted = 0, total = 0;
        for (int dx = -step; dx <= step; ++dx)
        {
            const int j = (x + dx + w) % w;
            if (std::abs(edge[x] - edge[j]) > float(2 * step)) continue;
            const float weight = blend[j] * float(step + 1 - std::abs(dx));
            weighted += weight * edge[j];
            total += weight;
        }
        if (total > 0) centre[x] += blend[x] * std::min(weighted / total - centre[x], 0.0f);
        centre[x] = std::max(outside, centre[x]);
    }
    // Limit both sides around the wrap after estimating fractional height.
    for (int direction : {-1, 1})
    {
        float bound = 0;
        for (int i = 0; i < 2 * w; ++i)
        {
            float& y = centre[direction > 0 ? i % w : w - 1 - i % w];
            y = bound = std::max(y, bound - 2.0f);
        }
    }
    for (int x = 0; x < w; ++x)
    {
        if (air[x] < 0) continue;
        const int start = air[x], height = faces[x].top + step - start;
        uint8_t* sky = &rgba[4 * (start * w + x)];
        const uint8_t* stone = sky + 4 * w * height;
        for (int i = 1; i < height; ++i)
        {
            uint8_t* p = sky + 4 * w * i;
            // Keep saturated foliage and isolated bright markings intact.
            if (p[1] > std::max(p[0], p[2]) + 16 || p[0] > std::max(p[1], p[2]) + 96) continue;
            const float t = std::clamp(0.5f + 2.0f * (float(start + i) - centre[x]) / float(step), 0.0f, 1.0f);
            const float a = t * t * (3 - 2 * t);
            const float strength = blend[x] * std::min(1.0f, 2 * float(std::min(i, height - i)) / float(step));
            for (int c = 0; c < 3; ++c)
            {
                const float target = sky[c] + a * (stone[c] - sky[c]);
                p[c] = uint8_t(p[c] + strength * (target - p[c]) + 0.5f);
            }
        }
        // Keep the outside half of the reconstructed transition clear.
        // On the inside, shade the recovered rock up to the actual edge.
        for (int i = height - 2 * step; i < height + step; ++i)
        {
            uint8_t& alpha = sky[4 * w * i + 3];
            const float t = std::clamp(2.0f * (float(start + i) - centre[x]) / float(step), 0.0f, 1.0f);
            const float restored = 255 * t * t * (3 - 2 * t);
            alpha = uint8_t(std::max(float(alpha), restored) + 0.5f);
        }
    }
}

// Only the extended HD dome reserves alpha for the terrain detail pass.
inline void SetCoverage(std::vector<uint8_t>& rgba, int w, int h)
{
    if (w <= 0 || h <= 0 || 3LL * w != 4LL * h || rgba.size() != 4ULL * w * h) return;
    for (size_t i = 3; i < rgba.size(); i += 4) rgba[i] = 0;
    if (w < 64 || w > 8192) return; // under-resolved or beyond LoadSkyHd's size limit
    int light = 0;
    for (int x = 0; x < w; ++x)
    {
        const uint8_t* p = &rgba[4 * ((h / 2) * w + x)];
        light += p[0] + 2 * p[1] + p[2];
    }
    if (light < 128 * w) return; // painted night

    std::vector<Face> warm(w), cool(w);
    for (int y = h * 2 / 3; y < h; ++y)
    {
        const uint8_t* p = &rgba[4 * y * w];
        for (int x = 0; x < w; ++x, p += 4)
        {
            // Warm stone or a cool gradient nearly linear through green.
            // Open blue and lit cloud edges bend more sharply towards blue.
            const int rg = int(p[0]) - p[1], gb = int(p[1]) - p[2];
            warm[x].Sample(y, rg > 8 && gb > 8, false, 1);
            cool[x].Sample(y, rg < -8 && gb < -8 && 10 * rg <= 9 * gb && p[2] < 244,
                           p[0] > 112 && p[1] > 144 && p[2] > 192, 1 + h / 96);
        }
    }

    const int step = std::max(1, w / 512);
    const bool arid = Ridge(warm, h, step);
    if (!arid && !Ridge(cool, h, step)) return;
    auto& faces = arid ? warm : cool;

    // Trim narrow spikes inward on both sides of the wrap. Two sweeps
    // in each direction propagate the bound through the seam.
    for (int direction : {-1, 1})
    {
        int upper = 0, lower = h;
        for (int i = 0; i < 2 * w; ++i)
        {
            Face& f = faces[direction > 0 ? i % w : w - 1 - i % w];
            if (f.depth <= 0)
            {
                upper = 0;
                lower = h;
                continue;
            }
            upper = std::max(f.top, upper - 2);
            lower = std::min(f.top + f.depth, lower + 2);
            f.top = upper;
            f.depth = lower - upper;
        }
    }
    // Leave half a panorama texel untouched at the silhouette, then
    // feather over the next texels inside the face.
    const int margin = step / 2, feather = 2 * step - margin;
    for (int x = 0; x < w; ++x)
    {
        const Face& face = faces[x];
        for (int i = margin; i < face.depth - margin; ++i)
        {
            const int inset = std::min(i, face.depth - 1 - i) - margin;
            rgba[4 * ((face.top + i) * w + x) + 3] = uint8_t(255 * std::min(feather, inset) / feather);
        }
    }
    CleanCrest(rgba, faces, h, step);
}
}
