#include "MountainCoverage.h"

#include <cassert>
#include <cstdio>

namespace
{
constexpr int w = 640, h = 480;
using Pixels = std::vector<uint8_t>;
enum class Scene { Alpine, Desert, Sea, Towers, Night, Cloud };

int Crest(int x) { return 352 + std::abs(x % 128 - 64) / 2; }

Pixels Image(Scene scene)
{
    Pixels data(w * h * 4, 255);
    for (int x = 0; x < w; ++x)
    {
        const int edge = scene == Scene::Sea ? 365 : scene == Scene::Towers ? 350 + x / 32 % 2 * 40 : Crest(x);
        for (int y = 0; y < h; ++y)
        {
            uint8_t* p = &data[4 * (y * w + x)];
            auto rgb = [p](uint8_t r, uint8_t g, uint8_t b) {
                p[0] = r;
                p[1] = g;
                p[2] = b;
            };
            rgb(58, 103, 217);
            if (scene == Scene::Night) rgb(3, 5, 23);
            if (y < edge)
            {
                if (y > edge - 24 && y < edge - 12) rgb(194, 216, 251);
                if (scene == Scene::Alpine && !x && y >= edge - 20) rgb(46, 114, 173);
            }
            else if (scene == Scene::Desert || scene == Scene::Towers) rgb(170, 125, 70);
            else if (scene == Scene::Cloud) rgb(181, 207, 252);
            else if (y >= h - 24) rgb(51, 96, 37);
            else if (y >= edge + 8 && y < edge + 11) rgb(252, 252, 252);
            else rgb(46, 114, 173);
        }
    }
    return data;
}

// A soft transition into a rock face should lose the wide band of
// sky-colour spill without flattening the silhouette or extending the
// edit to an isolated high-contrast feature farther up the sky.
void Edge(bool warm, bool soft)
{
    constexpr int width = 2048, height = width * 3 / 4;
    auto crest = [](int x) { return 1130 + std::abs(x % 512 - 256) / 2; };
    const int sky[] = {66, 122, 235};
    const int rock[] = {warm ? 180 : 40, warm ? 132 : 100, warm ? 60 : 142};
    Pixels pixels(4 * width * height, 255);
    auto at = [=](int x, int y) { return 4 * (y * width + x); };
    for (int x = 0; x < width; ++x)
        for (int y = 0; y < height; ++y)
        {
            const int d = y - crest(x);
            const int fraction = soft ? std::clamp(d + 4, 0, 8) : d >= 0 ? 8 : 0;
            for (int c = 0; c < 3; ++c)
                pixels[at(x, y) + c] = uint8_t((sky[c] * (8 - fraction) + rock[c] * fraction) / 8);
        }
    // A landmark inside the sampled band must survive the colour pass.
    const int marker = at(85, crest(85) - 3);
    pixels[marker] = 25;
    pixels[marker + 1] = 210;
    pixels[marker + 2] = 35;
    const auto original = pixels;
    mountain::SetCoverage(pixels, width, height);
    for (int x = 0; x < width; ++x)
    {
        const int edge = crest(x);
        assert(pixels[at(x, edge - 5) + 3] == 0);
        assert(pixels[at(x, edge + 16) + 3] == 255);
        int mixed = 0;
        for (int y = 0; y < height; ++y)
        {
            const int i = at(x, y);
            if (!soft || std::abs(y - edge) > 10 || i == marker)
                for (int c = 0; c < 3; ++c) assert(pixels[i + c] == original[i + c]);
            const int blue = pixels[i + 2];
            if (blue > rock[2] + 18 && blue < sky[2] - 18) ++mixed;
        }
        assert(mixed <= 2);
        // The narrow correction must not turn a clean sky pixel into a peak.
        assert(pixels[at(x, edge - 4) + 3] == 0);
    }
    for (int y = 0; y < height; ++y)
        for (int c = 0; c < 4; ++c)
            assert(pixels[at(0, y) + c] == pixels[at(width / 2, y) + c]);
}

void Check(Scene scene, bool mountainExpected)
{
    const auto rgb = Image(scene);
    auto mask = rgb;
    mountain::SetCoverage(mask, w, h);
    for (size_t i = 0; i < mask.size(); ++i)
    {
        if (i % 4 != 3) assert(mask[i] == rgb[i]);
        else if (!mountainExpected) assert(mask[i] == 0);
    }
    if (!mountainExpected) return;
    auto alpha = [&](int x, int y) { return mask[4 * (y * w + x) + 3]; };
    for (int x = 0; x < w; ++x)
    {
        assert(alpha(x, Crest(x) - 5) == 0);   // sky, also the spike at the seam
        assert(alpha(x, Crest(x) + 9) == 255); // enclosed snow
        assert(alpha(x, 425) == 255);
        if (scene == Scene::Alpine) assert(alpha(x, h - 12) == 0); // treeline
    }
}
}

int main()
{
    Check(Scene::Alpine, true);
    Check(Scene::Desert, true);
    for (bool warm : {false, true})
    {
        Edge(warm, true);
        Edge(warm, false);
    }
    for (Scene s : {Scene::Sea, Scene::Night, Scene::Towers, Scene::Cloud}) Check(s, false);
    Pixels tiny(16 * 12 * 4, 177);
    mountain::SetCoverage(tiny, 16, 12);
    for (size_t i = 0; i < tiny.size(); ++i) assert(tiny[i] == (i % 4 == 3 ? 0 : 177));
    Pixels legacy(128 * 64 * 4, 113);
    const auto saved = legacy;
    mountain::SetCoverage(legacy, 128, 64);
    mountain::SetCoverage(legacy, 128, 96); // truncated
    mountain::SetCoverage(legacy, 1 << 30, 3 << 28);
    assert(saved == legacy);
    std::puts("Mountain coverage passed");
}
