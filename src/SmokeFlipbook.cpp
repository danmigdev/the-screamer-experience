#include "SmokeFlipbook.h"

#include <atomic>
#include <cmath>
#include <random>
#include <thread>
#include <tuple>

namespace
{
constexpr int kNoiseN = 64; // tileable noise volume resolution

float Clamp01(float v) { return v < 0.0f ? 0.0f : (v > 1.0f ? 1.0f : v); }
float Fade(float t) { return t * t * t * (t * (t * 6.0f - 15.0f) + 10.0f); }

uint32_t Hash(uint32_t x)
{
    x ^= x >> 16;
    x *= 0x7feb352dU;
    x ^= x >> 15;
    x *= 0x846ca68bU;
    x ^= x >> 16;
    return x;
}
uint32_t Hash3(int x, int y, int z, uint32_t seed)
{
    return Hash(uint32_t(x) * 73856093u ^ uint32_t(y) * 19349663u ^ uint32_t(z) * 83492791u ^ seed * 2654435761u);
}
int Wrap(int v, int p) { return ((v % p) + p) % p; }

// Tileable gradient (Perlin) noise with lattice period p, about -1..1.
float Perlin(float x, float y, float z, int p, uint32_t seed)
{
    const int xi = int(std::floor(x)), yi = int(std::floor(y)), zi = int(std::floor(z));
    const float fx = x - xi, fy = y - yi, fz = z - zi;
    float r = 0.0f;
    const float u = Fade(fx), v = Fade(fy), w = Fade(fz);
    for (int c = 0; c < 2; ++c)
        for (int b = 0; b < 2; ++b)
            for (int a = 0; a < 2; ++a)
            {
                const uint32_t h = Hash3(Wrap(xi + a, p), Wrap(yi + b, p), Wrap(zi + c, p), seed);
                // 12 edge gradients of the cube.
                static const float g[12][3] = {{1, 1, 0}, {-1, 1, 0}, {1, -1, 0}, {-1, -1, 0}, {1, 0, 1}, {-1, 0, 1},
                                               {1, 0, -1}, {-1, 0, -1}, {0, 1, 1}, {0, -1, 1}, {0, 1, -1}, {0, -1, -1}};
                const float* gr = g[h % 12];
                const float d = gr[0] * (fx - a) + gr[1] * (fy - b) + gr[2] * (fz - c);
                r += d * (a ? u : 1 - u) * (b ? v : 1 - v) * (c ? w : 1 - w);
            }
    return r;
}

// Tileable cellular noise: 1 - distance to the nearest feature point (one per cell), 0..1.
float Worley(float x, float y, float z, int p, uint32_t seed)
{
    const int xi = int(std::floor(x)), yi = int(std::floor(y)), zi = int(std::floor(z));
    float best = 9.0f;
    for (int c = -1; c <= 1; ++c)
        for (int b = -1; b <= 1; ++b)
            for (int a = -1; a <= 1; ++a)
            {
                const int cx = xi + a, cy = yi + b, cz = zi + c;
                const uint32_t h = Hash3(Wrap(cx, p), Wrap(cy, p), Wrap(cz, p), seed);
                const float px = cx + float(h & 1023) / 1023.0f;
                const float py = cy + float((h >> 10) & 1023) / 1023.0f;
                const float pz = cz + float((h >> 20) & 1023) / 1023.0f;
                const float d = (px - x) * (px - x) + (py - y) * (py - y) + (pz - z) * (pz - z);
                best = std::min(best, d);
            }
    return 1.0f - Clamp01(std::sqrt(best));
}

template <typename Fn>
void ParallelFor(int count, Fn&& fn)
{
    const int threads = std::max(1, std::min<int>(count, int(std::thread::hardware_concurrency())));
    std::atomic<int> next{0};
    std::vector<std::thread> pool;
    for (int t = 0; t < threads; ++t)
        pool.emplace_back([&]() {
            for (int i = next++; i < count; i = next++) fn(i);
        });
    for (std::thread& t : pool) t.join();
}

// Two channels over a tileable 64^3 volume: billowy Perlin-Worley (low frequency) and a Worley
// fBm (detail erosion).
struct NoiseVolume
{
    std::vector<float> v; // interleaved pairs

    void Build()
    {
        const int N = kNoiseN;
        v.assign(size_t(N) * N * N * 2, 0.0f);
        ParallelFor(N, [&](int z) {
            for (int y = 0; y < N; ++y)
                for (int x = 0; x < N; ++x)
                {
                    auto at = [&](int f) { return std::make_tuple(x * float(f) / N, y * float(f) / N, z * float(f) / N); };
                    float perlin = 0.0f, amp = 1.0f, norm = 0.0f;
                    for (int o = 0; o < 4; ++o)
                    {
                        const int f = 4 << o;
                        auto [px, py, pz] = at(f);
                        perlin += amp * Perlin(px, py, pz, f, 11u + o);
                        norm += amp;
                        amp *= 0.5f;
                    }
                    perlin = Clamp01(perlin / norm * 0.9f + 0.5f);
                    float w1 = 0.0f;
                    {
                        const float wts[3] = {0.625f, 0.25f, 0.125f};
                        for (int o = 0; o < 3; ++o)
                        {
                            const int f = 4 << o;
                            auto [px, py, pz] = at(f);
                            w1 += wts[o] * Worley(px, py, pz, f, 101u + o);
                        }
                    }
                    float w2 = 0.0f;
                    {
                        const float wts[3] = {0.625f, 0.25f, 0.125f};
                        for (int o = 0; o < 3; ++o)
                        {
                            const int f = 8 << o;
                            auto [px, py, pz] = at(f);
                            w2 += wts[o] * Worley(px, py, pz, f, 201u + o);
                        }
                    }
                    // Perlin-Worley: Perlin remapped by the cellular billows.
                    const float lo = w1 - 1.0f;
                    const float pw = Clamp01((perlin - lo) / (1.0f - lo));
                    const size_t i = ((size_t(z) * N + y) * N + x) * 2;
                    v[i + 0] = pw;
                    v[i + 1] = w2;
                }
        });
    }

    void Sample(float x, float y, float z, float& c0, float& c1) const
    {
        const int N = kNoiseN;
        const int xi = int(std::floor(x)), yi = int(std::floor(y)), zi = int(std::floor(z));
        const float fx = x - xi, fy = y - yi, fz = z - zi;
        c0 = c1 = 0.0f;
        for (int c = 0; c < 2; ++c)
            for (int b = 0; b < 2; ++b)
                for (int a = 0; a < 2; ++a)
                {
                    const size_t i = ((size_t(Wrap(zi + c, N)) * N + Wrap(yi + b, N)) * N + Wrap(xi + a, N)) * 2;
                    const float w = (a ? fx : 1 - fx) * (b ? fy : 1 - fy) * (c ? fz : 1 - fz);
                    c0 += v[i] * w;
                    c1 += v[i + 1] * w;
                }
    }
};

struct Lobe
{
    float x, y, z, r;
};

float SmoothMax(float a, float b, float k)
{
    const float h = std::max(k - std::fabs(a - b), 0.0f) / k;
    return std::max(a, b) + h * h * k * 0.25f;
}

uint8_t ToByte(float v) { return uint8_t(Clamp01(v) * 255.0f + 0.5f); }
} // namespace

void SmokeFlipbook::Generate(UINT spriteSize)
{
    sprite = spriteSize;
    width = tilesX * sprite;
    height = tilesY * sprite;
    const int S = int(sprite), Dsmoke = int(std::max(32u, sprite / 2));

    NoiseVolume noise;
    noise.Build();

    std::vector<std::vector<Lobe>> lobes(variants);
    for (UINT v = 0; v < variants; ++v)
    {
        std::mt19937 rng(1234u + v * 7919u);
        std::uniform_real_distribution<float> u(0.0f, 1.0f);
        if (v >= smokeVariants)
        {
            // Water mist: a wide, low cloud of overlapping lobes filling most of the sprite.
            lobes[v].push_back({0.0f, -0.05f, 0.0f, 0.42f});
            const int n = 9 + int(v % 3);
            for (int i = 0; i < n; ++i)
                lobes[v].push_back({(u(rng) * 2 - 1) * 0.6f, (u(rng) * 2 - 1) * 0.2f - 0.04f, (u(rng) * 2 - 1) * 0.4f,
                                    0.22f + 0.12f * u(rng)});
            continue;
        }
        lobes[v].push_back({0.0f, -0.05f, 0.0f, 0.40f});
        const int n = 7 + int(v % 3);
        for (int i = 0; i < n; ++i)
        {
            float x, y, z, l2;
            do
            {
                x = u(rng) * 2 - 1;
                y = u(rng) * 2 - 1;
                z = u(rng) * 2 - 1;
                l2 = x * x + y * y + z * z;
            } while (l2 > 1.0f || l2 < 0.05f);
            const float l = std::sqrt(l2), d = 0.18f + 0.2f * u(rng);
            lobes[v].push_back({x / l * d, y / l * d * 0.8f + 0.04f, z / l * d, 0.2f + 0.14f * u(rng)});
        }
    }

    a.assign(1, std::vector<uint8_t>(size_t(width) * height * 4, 0));
    b.assign(1, std::vector<uint8_t>(size_t(width) * height * 4, 0));
    // Extinction per unit length (sprite half-size = 1): translucent enough that the billows and
    // wisps show (prototype: work/agent_effects/flipbook_proto.py).
    const float sigmaSmoke = 5.0f;
    // + multiple scattering (water mist: more of it, droplets barely absorb).
    auto transmitSmoke = [](float tau) { return 0.75f * std::exp(-tau) + 0.25f * std::exp(-0.2f * tau); };
    auto transmitWater = [](float tau) { return 0.6f * std::exp(-tau) + 0.4f * std::exp(-0.15f * tau); };

    ParallelFor(int(variants * frames), [&](int tile) {
        const UINT v = UINT(tile) / frames, f = UINT(tile) % frames;
        const bool water = v >= smokeVariants;
        const int D = water ? int(std::max(32u, sprite / 4)) : Dsmoke; // mist: fewer depth slices
        const float sigma = water ? 3.0f : sigmaSmoke;
        auto transmit = [&](float tau) { return water ? transmitWater(tau) : transmitSmoke(tau); };
        const float t = frames > 1 ? float(f) / float(frames - 1) : 0.0f;
        std::vector<float> dens(size_t(S) * S * D, 0.0f);
        const float expand = water ? 1.0f + 0.35f * t : 1.0f + 0.55f * t, grow = water ? 1.0f + 0.25f * t : 1.0f + 0.3f * t;
        const float erosion = water ? 0.65f + 0.3f * t : 0.5f + 0.35f * t;
        const float fade = water ? 1.0f - 0.55f * t : 1.0f - 0.5f * t;
        const float rot = (water ? 0.25f : 0.6f) * t, cr = std::cos(rot), sr = std::sin(rot);
        const float ox = 17.0f * v, oy = 5.0f + (water ? 3.0f : 9.0f) * t + 23.0f * v, oz = 31.0f * v;
        // Noise frequency across the sprite (x, y, z): mist is finer and drawn out along x.
        const float fx = water ? 12.0f : 44.0f, fy = water ? 60.0f : 44.0f, fz = water ? 40.0f : 44.0f;
        for (int z = 0; z < D; ++z)
        {
            const float pz = -1.0f + (z + 0.5f) * 2.0f / D;
            for (int y = 0; y < S; ++y)
            {
                const float py = 1.0f - (y + 0.5f) * 2.0f / S;
                for (int x = 0; x < S; ++x)
                {
                    const float px = -1.0f + (x + 0.5f) * 2.0f / S;
                    float shape = -1.0f;
                    for (const Lobe& l : lobes[v])
                    {
                        const float dx = px - l.x * expand, dy = py - l.y * expand, dz = pz - l.z * expand;
                        const float s = 1.0f - std::sqrt(dx * dx + dy * dy + dz * dz) / (l.r * grow);
                        shape = SmoothMax(shape, s, 0.3f);
                    }
                    if (shape < -0.5f) continue;
                    // Noise domain: turning slowly and rolling upwards with age (several billow
                    // cells across the sprite).
                    const float qx = (px * cr - pz * sr) * fx + ox;
                    const float qy = py * fy - oy;
                    const float qz = (px * sr + pz * cr) * fz + oz;
                    float pw, det, unused;
                    noise.Sample(qx, qy, qz, pw, unused);
                    noise.Sample(qx * 1.7f + 9.0f, qy * 1.7f, qz * 1.7f, unused, det);
                    // Coverage: a broad profile of the lobe cluster. The billow noise decides
                    // where the matter is (cloud remap: only its peaks survive near the edge), the
                    // detail noise erodes the thin parts into wisps, more with age.
                    float cov = Clamp01((shape + 0.5f) / 0.9f);
                    cov = cov * cov * (3.0f - 2.0f * cov);
                    float d;
                    if (water) // mist: soft, the noise only modulates it (fine droplets, no billows)
                    {
                        d = cov * (0.3f + 0.7f * pw);
                        d = Clamp01(d - (1.0f - det) * erosion * (1.0f - d) * 0.8f);
                    }
                    else
                    {
                        d = Clamp01((pw - (1.0f - cov)) / std::max(cov, 0.1f));
                        d = std::pow(d, 1.3f);
                        d = Clamp01(d - (1.0f - det) * erosion * (1.0f - d) * 1.3f);
                    }
                    const float rxy = std::sqrt(px * px + py * py);
                    d *= fade * Clamp01((1.0f - rxy) / 0.12f);
                    dens[(size_t(z) * S + y) * S + x] = d;
                }
            }
        }

        // Light transport: optical depth to the outside along the six axes (prefix sums), view
        // integration front (z = -1) to back.
        const float dxy = 2.0f / S, dz = 2.0f / D;
        std::vector<float> colTotal(size_t(S) * S, 0.0f);
        for (int z = 0; z < D; ++z)
            for (size_t i = 0; i < colTotal.size(); ++i) colTotal[i] += dens[size_t(z) * S * S + i];
        std::vector<float> colDone(size_t(S) * S, 0.0f), tv(size_t(S) * S, 1.0f), accW(size_t(S) * S, 0.0f),
            accZ(size_t(S) * S, 0.0f), acc(size_t(S) * S * 6, 0.0f), tauPX(size_t(S) * S), tauNX(size_t(S) * S),
            tauPY(size_t(S) * S), tauNY(size_t(S) * S);
        for (int z = 0; z < D; ++z)
        {
            const float* sl = &dens[size_t(z) * S * S];
            for (int y = 0; y < S; ++y)
            {
                float run = 0.0f;
                for (int x = 0; x < S; ++x) // light from -x enters at x = 0
                {
                    const float d = sl[y * S + x];
                    tauNX[y * S + x] = sigma * dxy * (run + 0.5f * d);
                    run += d;
                }
                run = 0.0f;
                for (int x = S - 1; x >= 0; --x)
                {
                    const float d = sl[y * S + x];
                    tauPX[y * S + x] = sigma * dxy * (run + 0.5f * d);
                    run += d;
                }
            }
            for (int x = 0; x < S; ++x)
            {
                float run = 0.0f;
                for (int y = 0; y < S; ++y) // row 0 is the top: light from +y
                {
                    const float d = sl[y * S + x];
                    tauPY[y * S + x] = sigma * dxy * (run + 0.5f * d);
                    run += d;
                }
                run = 0.0f;
                for (int y = S - 1; y >= 0; --y)
                {
                    const float d = sl[y * S + x];
                    tauNY[y * S + x] = sigma * dxy * (run + 0.5f * d);
                    run += d;
                }
            }
            const float pz = -1.0f + (z + 0.5f) * 2.0f / D;
            for (int i = 0; i < S * S; ++i)
            {
                const float d = sl[i];
                const float tauFront = sigma * dz * (colDone[i] + 0.5f * d);
                const float tauBack = sigma * dz * (colTotal[i] - colDone[i] - 0.5f * d);
                colDone[i] += d;
                if (d <= 0.0f) continue;
                const float alpha = 1.0f - std::exp(-sigma * d * dz);
                const float w = tv[i] * alpha;
                tv[i] *= 1.0f - alpha;
                accW[i] += w;
                accZ[i] += w * pz;
                float* o = &acc[size_t(i) * 6];
                o[0] += w * transmit(tauPX[i]);
                o[1] += w * transmit(tauNX[i]);
                o[2] += w * transmit(tauPY[i]);
                o[3] += w * transmit(tauNY[i]);
                o[4] += w * transmit(tauFront);
                o[5] += w * transmit(tauBack);
            }
        }

        const UINT tx = UINT(tile) % tilesX, ty = UINT(tile) / tilesX;
        for (int y = 0; y < S; ++y)
            for (int x = 0; x < S; ++x)
            {
                const int i = y * S + x;
                const float eps = 1e-3f;
                const float inv = 1.0f / (accW[i] + eps);
                const float* o = &acc[size_t(i) * 6];
                const size_t p = ((size_t(ty) * sprite + y) * width + tx * sprite + x) * 4;
                for (int k = 0; k < 4; ++k) a[0][p + k] = ToByte((o[k] + eps) * inv);
                b[0][p + 0] = ToByte((o[4] + eps) * inv);
                b[0][p + 1] = ToByte((o[5] + eps) * inv);
                b[0][p + 2] = ToByte(1.0f - tv[i]);
                b[0][p + 3] = ToByte(accW[i] > 1e-4f ? accZ[i] / accW[i] * 0.5f + 0.5f : 0.5f);
            }
    });

    // Mips: opacity averaged, light and depth averaged weighted by opacity (no dark fringes).
    UINT w = width, h = height, s = sprite;
    while (s > 8)
    {
        const UINT nw = w / 2, nh = h / 2;
        std::vector<uint8_t> na(size_t(nw) * nh * 4), nb(size_t(nw) * nh * 4);
        const std::vector<uint8_t>& pa = a.back();
        const std::vector<uint8_t>& pb = b.back();
        for (UINT y = 0; y < nh; ++y)
            for (UINT x = 0; x < nw; ++x)
            {
                float sumA = 0.0f, la[4] = {}, lb[3] = {}, plain[7] = {};
                for (UINT k = 0; k < 4; ++k)
                {
                    const size_t q = ((size_t(y) * 2 + (k >> 1)) * w + x * 2 + (k & 1)) * 4;
                    const float al = pb[q + 2] / 255.0f;
                    sumA += al;
                    for (int c = 0; c < 4; ++c)
                    {
                        la[c] += al * pa[q + c];
                        plain[c] += pa[q + c];
                    }
                    lb[0] += al * pb[q + 0];
                    lb[1] += al * pb[q + 1];
                    lb[2] += al * pb[q + 3];
                    plain[4] += pb[q + 0];
                    plain[5] += pb[q + 1];
                    plain[6] += pb[q + 3];
                }
                const size_t o = (size_t(y) * nw + x) * 4;
                const bool weighted = sumA > 0.02f;
                for (int c = 0; c < 4; ++c)
                    na[o + c] = uint8_t(std::lround(weighted ? la[c] / sumA : plain[c] * 0.25f));
                nb[o + 0] = uint8_t(std::lround(weighted ? lb[0] / sumA : plain[4] * 0.25f));
                nb[o + 1] = uint8_t(std::lround(weighted ? lb[1] / sumA : plain[5] * 0.25f));
                nb[o + 2] = uint8_t(std::lround(sumA * 0.25f * 255.0f));
                nb[o + 3] = uint8_t(std::lround(weighted ? lb[2] / sumA : plain[6] * 0.25f));
            }
        a.push_back(std::move(na));
        b.push_back(std::move(nb));
        w = nw;
        h = nh;
        s /= 2;
    }
}

std::vector<uint8_t> SmokeFlipbook::Preview(float lx, float ly, float lz) const
{
    std::vector<uint8_t> out(size_t(width) * height * 4);
    const float l = std::sqrt(lx * lx + ly * ly + lz * lz);
    lx /= l;
    ly /= l;
    lz /= l;
    for (size_t i = 0; i < size_t(width) * height; ++i)
    {
        const uint8_t* pa = &a[0][i * 4];
        const uint8_t* pb = &b[0][i * 4];
        const float sun = (lx > 0 ? pa[0] : pa[1]) / 255.0f * lx * lx + (ly > 0 ? pa[2] : pa[3]) / 255.0f * ly * ly +
                          (lz > 0 ? pb[0] : pb[1]) / 255.0f * lz * lz;
        const float amb = 0.6f * pa[2] / 255.0f + 0.1f * (pa[0] + pa[1] + pb[0] + pb[1]) / 255.0f;
        const float alpha = pb[2] / 255.0f;
        const float c = 0.85f * sun + 0.3f * amb;
        const float bg = ((i % width) / 16 + (i / width) / 16) % 2 ? 0.35f : 0.45f;
        const float rgb[3] = {c * 0.95f, c * 0.95f, c};
        for (int k = 0; k < 3; ++k) out[i * 4 + k] = ToByte(bg * (1 - alpha) + rgb[k] * alpha);
        out[i * 4 + 3] = 255;
    }
    return out;
}
